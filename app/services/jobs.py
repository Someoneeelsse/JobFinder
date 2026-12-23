"""Querying stored jobs: filters, country facets, and derived fields (location, field of work)."""
import html
from pathlib import Path
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, defer, selectinload

from app.config import settings
from app.connectors.workday import html_to_text
from app.fields import RULES_VERSION, classify_job
from app.locations import encode_countries, parse_location
from app.models import Company, Job, JobMark, JobMatch

UNKNOWN_COUNTRY = "??"

SORTS = {
    "Newest first": (Job.first_seen_at.desc(), Job.id.desc()),
    "Recently posted": (func.coalesce(Job.posted_at, Job.first_seen_at).desc(), Job.id.desc()),
    "Company A–Z": (Company.name.asc(), Job.title.asc()),
    "Title A–Z": (Job.title.asc(),),
    "Salary": (Job.salary_high.desc().nulls_last(), Job.salary_low.desc().nulls_last(), Job.id.desc()),
    "Best match": (JobMatch.score.desc().nulls_last(), Job.first_seen_at.desc(), Job.id.desc()),
}
MATCH_SORT = "Best match"
STATUS_FILTERS = ("all", "saved", "applied", "interview", "offer", "rejected", "saved_or_applied", "mine",
                  "dismissed")


@dataclass
class JobFilters:
    text: str = ""
    countries: list[str] = field(default_factory=list)
    remote_only: bool = False
    company_ids: list[int] = field(default_factory=list)
    posted_within_days: int | None = None
    sort: str = "Newest first"
    fields: list[str] = field(default_factory=list)
    profile_id: int | None = None
    min_score: int | None = None
    status: str = "all"
    hide_dismissed: bool = True
    employer_types: list[str] = field(default_factory=list)
    contracts: list[str] = field(default_factory=list)
    industries: list[str] = field(default_factory=list)
    min_salary: int | None = None


def plain_text(description: str | None) -> str:
    """Descriptions arrive as plain text, HTML, or HTML-escaped HTML (Greenhouse)."""
    if not description:
        return ""
    text = html.unescape(description) if "&lt;" in description else description
    if "<" in text and ">" in text:
        text = html_to_text(text) or ""
    return text


def country_condition(codes: list[str]):
    """SQL condition: the job is in any of these countries (UNKNOWN_COUNTRY = not placed)."""
    conditions = []
    for code in codes:
        if code == UNKNOWN_COUNTRY:
            conditions.append(or_(Job.countries == "", Job.countries.is_(None)))
        else:
            conditions.append(Job.countries.like(f"%,{code},%"))
    return or_(*conditions)


def refresh_location_fields(job: Job) -> None:
    """Recompute countries / is_remote after job.location changed."""
    codes, remote = parse_location(job.location)
    job.countries = encode_countries(codes)
    job.is_remote = remote


def refresh_job_field(job: Job) -> None:
    """Recompute the job's field after its title or department changed."""
    job.job_field = classify_job(job.title, job.department)


def backfill_job_fields(session: Session, batch_size: int = 5000) -> int:
    """Sort jobs into fields: those never sorted, or all of them after the rules changed (app/fields.py RULES_VERSION,
    remembered in the state folder).
    """
    marker = Path(settings.state_dir) / "job_fields_version.txt"
    try:
        current = marker.read_text(encoding="utf-8").strip()
    except OSError:
        current = ""
    query = select(Job) if current != RULES_VERSION else select(Job).where(Job.job_field.is_(None))
    updated, last_id = 0, 0
    while True:
        jobs = session.scalars(query.where(Job.id > last_id).order_by(Job.id).limit(batch_size)).all()
        if not jobs:
            break
        for job in jobs:
            refresh_job_field(job)
        session.commit()
        updated += len(jobs)
        last_id = jobs[-1].id
    if current != RULES_VERSION:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(RULES_VERSION, encoding="utf-8")
    return updated


def backfill_location_fields(session: Session, batch_size: int = 2000) -> int:
    """Fill countries/is_remote for jobs stored before these columns existed."""
    updated = 0
    while True:
        jobs = session.scalars(select(Job).where(Job.countries.is_(None)).limit(batch_size)).all()
        if not jobs:
            return updated
        for job in jobs:
            refresh_location_fields(job)
        session.commit()
        updated += len(jobs)


def _base_query(filters: JobFilters, include_countries: bool = True):
    query = (
        select(Job)
        .join(Company)
        .where(Job.is_active.is_(True), Company.is_active.is_(True))
    )
    if filters.status in ("all", ""):
        query = query.where(Job.duplicate_of.is_(None))
    text = filters.text.strip()
    if text:
        pattern = f"%{text}%"
        query = query.where(or_(Job.title.ilike(pattern), Company.name.ilike(pattern), Job.employer.ilike(pattern),
                                Job.department.ilike(pattern), Job.location.ilike(pattern)))
    if filters.remote_only:
        query = query.where(Job.is_remote.is_(True))
    if filters.company_ids:
        query = query.where(Job.company_id.in_(filters.company_ids))
    if filters.posted_within_days:
        since = datetime.now(timezone.utc) - timedelta(days=filters.posted_within_days)
        query = query.where(func.coalesce(Job.posted_at, Job.first_seen_at) >= since)
    if filters.fields:
        query = query.where(Job.job_field.in_(filters.fields))
    if filters.employer_types:
        query = query.where(employer_condition(filters.employer_types))
    if filters.industries:
        query = query.where(Job.industry.in_(filters.industries))
    if filters.min_salary:
        query = query.where(Job.salary_high >= filters.min_salary)
    if filters.contracts:
        wanted = {c for c in filters.contracts if c in ("uop", "b2b")}
        query = query.where(Job.contract.in_([*wanted, "both"]))
    if include_countries and filters.countries:
        query = query.where(country_condition(filters.countries))

    if filters.profile_id is not None:
        from app.services.matching import SCORER_VERSION

        query = query.outerjoin(JobMatch, (JobMatch.job_id == Job.id) & (JobMatch.profile_id == filters.profile_id)
                                & JobMatch.model.like(f"%{SCORER_VERSION}"))
        if filters.min_score:
            query = query.where(JobMatch.score >= filters.min_score)

    def marked(*statuses):
        return select(JobMark.job_id).where(JobMark.user_id.is_(None), JobMark.status.in_(statuses))

    if filters.status == "dismissed":
        query = query.where(Job.id.in_(marked("dismissed")))
    elif filters.status in ("saved", "applied", "interview", "offer", "rejected"):
        query = query.where(Job.id.in_(marked(filters.status)))
    elif filters.status in ("saved_or_applied", "mine"):
        query = query.where(Job.id.in_(marked("saved", "applied", "interview", "offer", "rejected")))
    elif filters.hide_dismissed:
        query = query.where(Job.id.not_in(marked("dismissed")))
    return query


def filtered_query(filters: JobFilters):
    """Open jobs of active companies matching the filters (no ordering)."""
    return _base_query(filters)


def search_jobs(session: Session, filters: JobFilters, limit: int = 25, offset: int = 0) -> tuple[list[Job], int]:
    query = _base_query(filters)
    total = session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    sort = filters.sort
    if sort == MATCH_SORT and filters.profile_id is None:
        sort = "Newest first"
    order = SORTS.get(sort, SORTS["Newest first"])
    query = query.options(defer(Job.description), selectinload(Job.company))
    jobs = session.scalars(query.order_by(*order).limit(limit).offset(offset)).all()
    return jobs, total or 0


def country_counts(session: Session, filters: JobFilters) -> Counter:
    """Jobs per country under the current filters, ignoring the country filter itself (so the menu keeps showing the
    other countries you could add).
    """
    query = _base_query(filters, include_countries=False).with_only_columns(Job.countries)
    counts: Counter = Counter()
    for (value,) in session.execute(query):
        codes = [c for c in (value or "").split(",") if c]
        if not codes:
            counts[UNKNOWN_COUNTRY] += 1
        for code in codes:
            counts[code] += 1
    return counts


def get_matches(session: Session, profile_id: int | None, job_ids: list[int]) -> dict[int, JobMatch]:
    """Successful scores for these jobs, by job id."""
    if profile_id is None or not job_ids:
        return {}
    rows = session.scalars(select(JobMatch).where(
        JobMatch.profile_id == profile_id, JobMatch.job_id.in_(job_ids), JobMatch.score.is_not(None)))
    return {m.job_id: m for m in rows}


EMPLOYER_GROUPS = {"direct": ["product"], "consultancy": ["consultancy", "agency"]}


def employer_condition(types: list[str]):
    """Jobs whose employer is one of ``types``; "product" means a direct employer (no type)."""
    kinds = [k for k in types if k != "product"]
    conditions = [Job.employer_type.in_(kinds)] if kinds else []
    if "product" in types:
        conditions.append(Job.employer_type.is_(None))
    return or_(*conditions)


def employer_type_counts(session: Session, filters: JobFilters) -> Counter:
    """Jobs per employer type under the current filters, ignoring that filter itself."""
    from dataclasses import replace

    query = _base_query(replace(filters, employer_types=[])).with_only_columns(Job.employer_type, func.count()) \
        .group_by(Job.employer_type).order_by(None)
    return Counter({kind or "product": n for kind, n in session.execute(query)})


def contract_counts(session: Session, filters: JobFilters) -> Counter:
    """Jobs offering each contract under the current filters, ignoring that filter itself."""
    from dataclasses import replace

    query = (_base_query(replace(filters, contracts=[])).with_only_columns(Job.contract, func.count())
             .group_by(Job.contract).order_by(None))
    raw = Counter({kind or "unknown": n for kind, n in session.execute(query)})
    return Counter({"uop": raw["uop"] + raw["both"], "b2b": raw["b2b"] + raw["both"], "unknown": raw["unknown"]})


def industry_counts(session: Session, filters: JobFilters) -> Counter:
    """Jobs per industry under the current filters, ignoring that filter itself."""
    from dataclasses import replace

    query = (_base_query(replace(filters, industries=[])).with_only_columns(Job.industry, func.count())
             .group_by(Job.industry).order_by(None))
    return Counter({kind or "unknown": n for kind, n in session.execute(query)})


def salary_counts(session: Session, filters: JobFilters, expected: int | None) -> dict:
    """Jobs stating a salary, and those paying ``expected``, ignoring the salary filter itself."""
    from dataclasses import replace

    query = _base_query(replace(filters, min_salary=None)).with_only_columns(
        func.count(Job.salary_high), func.count(Job.salary_high).filter(Job.salary_high >= (expected or 0))).order_by(None)
    stated, pays = session.execute(query).one()
    return {"expected": expected, "stated": stated, "pays": pays if expected else 0}


def field_counts(session: Session, filters: JobFilters) -> Counter:
    """Jobs per field of work under the current filters, ignoring the field filter itself."""
    from dataclasses import replace

    query = _base_query(replace(filters, fields=[])).with_only_columns(Job.job_field, func.count()) \
        .group_by(Job.job_field).order_by(None)
    return Counter({code or "other": n for code, n in session.execute(query)})
