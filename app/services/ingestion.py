"""Sync each company's job board into the database."""
import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.models import Company, Job
from app.connectors.base import BaseConnector, RateLimited
from app.connectors.boards import BOARD_PROVIDERS
from app.connectors.greenhouse import GreenhouseConnector
from app.connectors.lever import LeverConnector
from app.connectors.ashby import AshbyConnector
from app.connectors.workday import WorkdayConnector
from app.connectors.custom import AmazonConnector, EightfoldConnector
from app.connectors.feeds import FeedConnector
from app.connectors.justjoin import JustJoinConnector
from app.connectors.solidjobs import SolidJobsConnector
from app.connectors.more_ats import (
    BambooHRConnector, PersonioConnector, PinpointConnector, RecruiteeConnector, SmartRecruitersConnector,
    TeamtailorConnector, TraffitConnector, WorkableConnector,
)
from app.schemas import JobListing
from app.services.jobs import refresh_job_field, refresh_location_fields

CONNECTORS = {
    "greenhouse": GreenhouseConnector,
    "lever": LeverConnector,
    "ashby": AshbyConnector,
    "workday": WorkdayConnector,
    "eightfold": EightfoldConnector,
    "amazon": AmazonConnector,
    "feed": FeedConnector,
    "justjoin": JustJoinConnector,
    "solidjobs": SolidJobsConnector,
    "atlassian": FeedConnector,
    "nordea": FeedConnector,
    "allegro": FeedConnector,
    "teamtailor": TeamtailorConnector,
    "workable": WorkableConnector,
    "recruitee": RecruiteeConnector,
    "smartrecruiters": SmartRecruitersConnector,
    "traffit": TraffitConnector,
    "pinpoint": PinpointConnector,
    "bamboohr": BambooHRConnector,
    "personio": PersonioConnector,
}

_db_write_lock = threading.Lock()

ProgressCallback = Callable[[int, int, str, dict], None]


def listing_hash(listing: JobListing) -> str:
    """Fingerprint of the fields a listing provides. Approximate dates are left out because "Posted 5 Days Ago" is
    recomputed every run.
    """
    posted = None if listing.posted_at_approximate or not listing.posted_at else listing.posted_at.isoformat()
    payload = [listing.title, listing.url, listing.location, listing.department,
               listing.employment_type, listing.description, posted]
    if listing.employer or listing.salary:
        payload += [listing.employer, listing.salary]
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest()


def group_errors(errors: list[dict]) -> list[tuple[str, list[str]]]:
    """Fold fetch_all's per-company errors into (message, companies), biggest group first, so "Workday paused" for 25
    companies shows as one line instead of 25.
    """
    import re

    groups: dict[str, list[str]] = {}
    for item in errors:
        for message in item["errors"]:
            key = re.sub(r"\b\d+ (description\(s\)|job\(s\))", r"some \1", message)
            groups.setdefault(key, []).append(item["company"])
    return sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))


def _empty_result(errors: list | None = None) -> dict:
    return {"new": 0, "updated": 0, "unchanged": 0, "closed": 0, "described": 0, "errors": errors or [],
            "more": False, "skipped": 0}


class IngestionService:
    def __init__(self, session: Session, session_factory: Callable[[], Session] | None = None):
        self.session = session
        self.session_factory = session_factory or sessionmaker(
            bind=session.get_bind(), autoflush=False, expire_on_commit=False
        )


    def fetch_company(self, company: Company) -> dict:
        return self._sync(self.session, company)

    def _sync(self, session: Session, company: Company) -> dict:
        result = self._sync_board(session, company)
        try:
            with _db_write_lock:
                company.last_fetched_at = datetime.now(timezone.utc)
                company.last_error = " · ".join(result["errors"])[:1000] or None
                session.commit()
        except Exception:
            session.rollback()
        return result

    def _sync_board(self, session: Session, company: Company) -> dict:
        connector_cls = CONNECTORS.get(company.provider.lower())
        if not connector_cls:
            return _empty_result([f"Unsupported provider: {company.provider}"])

        connector = connector_cls()
        if settings.boards_direct_only and company.provider.lower() in BOARD_PROVIDERS:
            connector.skip_rules = self._skip_rules(session)
        try:
            try:
                listings = connector.fetch_jobs(company.board_id)
            except Exception as exc:
                return _empty_result([str(exc)])

            try:
                with _db_write_lock:
                    result = self._upsert(session, company, connector, listings)
            except Exception as exc:
                session.rollback()
                return _empty_result([str(exc)])

            if connector.supports_details and settings.detail_fetch_limit > 0:
                described, errors = self._fetch_missing_details(session, company, connector)
                result["described"] = described
                result["errors"].extend(errors)
            result["skipped"] = connector.skipped_offers
            result["more"] = not connector.slowed_down and (
                connector.pending_pages > 0
                or (settings.detail_fetch_limit > 0 and result["described"] >= settings.detail_fetch_limit))
            return result
        finally:
            connector.close()

    def _upsert(self, session: Session, company: Company, connector: BaseConnector,
                listings: list[JobListing]) -> dict:
        result = _empty_result()
        now = datetime.now(timezone.utc)
        existing = {job.external_id: job for job in session.scalars(
            select(Job).where(Job.company_id == company.id)
        )}
        seen: set[str] = set()

        for listing in listings:
            if listing.external_id in seen:
                continue
            seen.add(listing.external_id)
            digest = listing_hash(listing)
            job = existing.get(listing.external_id)

            if job is None:
                job = Job(
                    company_id=company.id,
                    external_id=listing.external_id,
                    provider=company.provider,
                    title=listing.title,
                    url=listing.url,
                    apply_url=listing.apply_url,
                    location=listing.location,
                    department=listing.department,
                    employment_type=listing.employment_type,
                    description=listing.description,
                    posted_at=listing.posted_at,
                    employer=listing.employer,
                    salary=listing.salary,
                    content_hash=digest,
                    first_seen_at=now,
                    last_seen_at=now,
                    is_active=True,
                )
                refresh_location_fields(job)
                refresh_job_field(job)
                session.add(job)
                result["new"] += 1
                continue

            job.last_seen_at = now
            reopened = not job.is_active
            job.is_active = True
            if job.content_hash == digest and not reopened:
                if listing.apply_url and job.apply_url != listing.apply_url:
                    job.apply_url = listing.apply_url
                result["unchanged"] += 1
                continue

            self._apply_listing(job, listing, connector)
            job.content_hash = digest
            result["updated"] += 1

        if listings and connector.last_fetch_complete:
            for external_id, job in existing.items():
                if external_id not in seen and job.is_active:
                    job.is_active = False
                    result["closed"] += 1

        session.commit()
        return result

    @staticmethod
    def _apply_listing(job: Job, listing: JobListing, connector: BaseConnector) -> None:
        job.title = listing.title
        job.url = listing.url
        job.apply_url = listing.apply_url or job.apply_url
        enriched = connector.supports_details and job.description is not None
        if not enriched:
            job.location = listing.location
            refresh_location_fields(job)
            job.employment_type = listing.employment_type or job.employment_type
        job.department = listing.department or job.department
        job.employer = listing.employer or job.employer
        job.salary = listing.salary or job.salary
        refresh_job_field(job)
        if listing.description is not None:
            job.description = listing.description
        if listing.posted_at and not (enriched or (listing.posted_at_approximate and job.posted_at)):
            job.posted_at = listing.posted_at

    def _fetch_missing_details(self, session: Session, company: Company,
                               connector: BaseConnector) -> tuple[int, list[str]]:
        with _db_write_lock:
            targets = session.execute(
                select(Job.id, Job.external_id, Job.title)
                .where(Job.company_id == company.id, Job.is_active.is_(True), Job.description.is_(None))
                .order_by(Job.first_seen_at.desc(), Job.id.desc())
                .limit(settings.detail_fetch_limit)
            ).all()
            session.commit()
        if not targets:
            return 0, []

        board_id, provider = company.board_id, company.provider
        rate_limited = threading.Event()

        def fetch(target):
            if rate_limited.is_set():
                return target, None, None, True
            try:
                return target, connector.fetch_details(board_id, target.external_id), None, False
            except RateLimited:
                rate_limited.set()
                return target, None, None, True
            except Exception as exc:
                return target, None, exc, False

        workers = getattr(connector, "max_workers", 3)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(fetch, targets))

        described, skipped, failures = 0, 0, []
        with _db_write_lock:
            for target, details, error, was_skipped in results:
                if was_skipped:
                    skipped += 1
                    continue
                if error is not None:
                    failures.append(f"{target.title}: {error}")
                    continue
                job = session.get(Job, target.id)
                if job is None:
                    continue
                if details is None:
                    job.is_active = False
                    continue
                if details.description:
                    job.description = details.description
                    described += 1
                job.location = details.location or job.location
                refresh_location_fields(job)
                job.employment_type = details.employment_type or job.employment_type
                job.posted_at = details.posted_at or job.posted_at
            session.commit()

        errors = []
        if skipped:
            errors.append(f"Rate-limited by {provider}; {skipped} description(s) postponed to the next run")
        if failures:
            errors.append(f"Could not fetch details for {len(failures)} job(s), e.g. {failures[0]}")
        return described, errors


    def fetch_all(self, company_ids: list[int] | None = None,
                  on_progress: ProgressCallback | None = None) -> dict:
        """Sync all active companies (or the given ids) in parallel."""
        query = select(Company).where(Company.is_active.is_(True))
        if company_ids:
            query = query.where(Company.id.in_(company_ids))
        companies = [(c.id, c.name, c.provider.lower()) for c in self.session.scalars(query)]
        self.session.commit()

        totals = _empty_result()
        totals["companies"] = len(companies)
        totals["more"] = []
        if not companies:
            return totals

        with ThreadPoolExecutor(max_workers=max(1, settings.workday_parallel_sites)) as workday_pool, \
                ThreadPoolExecutor(max_workers=max(1, settings.fetch_concurrency)) as other_pool:
            futures = {}
            for company_id, name, provider in companies:
                pool = workday_pool if provider == "workday" else other_pool
                futures[pool.submit(self._sync_in_new_session, company_id)] = (company_id, name)

            for done, future in enumerate(as_completed(futures), start=1):
                company_id, name = futures[future]
                try:
                    result = future.result()
                except Exception as exc:
                    result = _empty_result([str(exc)])
                for key in ("new", "updated", "unchanged", "closed", "described", "skipped"):
                    totals[key] += result.get(key, 0)
                if result["errors"]:
                    totals["errors"].append({"company": name, "errors": result["errors"]})
                if result.get("more"):
                    totals["more"].append(company_id)
                if on_progress:
                    on_progress(done, len(futures), name, result)
        return totals

    def _skip_rules(self, session: Session) -> dict[str, bool]:
        with _db_write_lock:
            if getattr(self, "_rules", None) is None:
                from app.employers import board_skip_rules
                self._rules = board_skip_rules(session)
                session.commit()
            return self._rules

    def _sync_in_new_session(self, company_id: int) -> dict:
        session = self.session_factory()
        try:
            company = session.get(Company, company_id)
            session.commit()
            if company is None:
                return _empty_result([f"Company {company_id} not found"])
            return self._sync(session, company)
        finally:
            session.close()
