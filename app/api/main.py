"""JSON API for the website (web/), on top of the same services the CLI uses."""
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import func, select

import threading

from app import employers
from app.api.tasks import Task, tasks
from app.catalog import CATEGORIES, KNOWN_COMPANIES, category_for, find_known, seed_companies
from app.config import settings
from app.connectors.workday import board_id_from_url as workday_board_id_from_url
from app.database import get_session, init_db
from app.fields import FIELDS, OTHER
from app.industries import INDUSTRIES
from app.llm import get_backend
from app.locations import COUNTRY_NAMES, flag
from app.models import MARK_STATUSES, Company, Employer, Job, JobFactsRow, JobMark, JobMatch
from app.schemas import CandidateProfile, JobFacts
from app.services.companies import open_job_counts, remove_companies, set_active
from app.services.detection import PROVIDERS, BoardDetector, name_from_board_id, parse_board_url
from app.services.ingestion import CONNECTORS, IngestionService, group_errors
from app.services.jobs import (
    MATCH_SORT, UNKNOWN_COUNTRY, JobFilters, contract_counts, country_counts, employer_type_counts, field_counts, get_matches, industry_counts, salary_counts,
    plain_text, search_jobs,
)
from app.services import boardfinder, coverage as coverage_service, discovery, review
from app.services import industries as industry_service
from app.services.facts import ProfileView, advice, facts_brief, load_facts
from app.services.feedback import mark_agreement
from app.services.marks import get_marks, set_mark
from app.services.matching import is_current, match_stats, rematch, score_pending, scope_stats
from app.services.profile import (
    SENIORITY, CVReadError, cv_text_from_file, extract_profile, get_profile_row, load_profile, profile_hash,
    save_profile,
)
from app.services.stats import cache, data_version

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"

SORT_KEYS = {"match": MATCH_SORT, "newest": "Newest first", "posted": "Recently posted",
             "company": "Company A–Z", "title": "Title A–Z", "salary": "Salary"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with get_session() as session:
        rematch(session)
    if employers.needs_tagging():
        threading.Thread(target=_tag_employers, name="tag-employers", daemon=True).start()
    yield


app = FastAPI(title="Job Hunter", lifespan=lifespan)

_DEMO_BLOCKED = ("/api/fetch", "/api/scoring", "/api/profile/extract", "/api/industries", "/api/review",
                 "/api/discovery", "/api/boards", "/api/catalog", "/api/companies")


@app.middleware("http")
async def demo_guard(request, call_next):
    if (settings.demo_mode and request.method == "POST" and request.url.path.startswith(_DEMO_BLOCKED)
            and request.url.path != "/api/scoring/preview"):
        return JSONResponse({"detail": "This is the demo with made-up jobs: fetching, AI scoring and "
                                       "adding companies are off. Run it without --demo for the real thing."},
                            status_code=403)
    return await call_next(request)


def _tag_employers() -> dict | None:
    try:
        with get_session() as session:
            return employers.tag_employers(session)
    except Exception as exc:
        print(f"Tagging employers failed: {exc}")
        return None


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _csv(value: str | None) -> list[str]:
    return [v for v in (value or "").split(",") if v]


@app.get("/api/overview")
def overview():
    with get_session() as session:
        version = data_version(session)

        def compute():
            open_job = (Job.is_active.is_(True), Company.is_active.is_(True))
            total, companies = session.execute(
                select(func.count(), func.count(func.distinct(Job.company_id))).select_from(Job).join(Company)
                .where(*open_job)).one()
            stats = match_stats(session)
            last_fetch = session.scalar(select(func.max(Company.last_fetched_at)))
            active = session.scalar(select(func.count()).select_from(Company).where(Company.is_active.is_(True)))
            return {
                "open_jobs": total, "hiring_companies": companies, "active_companies": active,
                "last_fetch": _iso(last_fetch), "strong_matches": stats.strong,
                "strong_threshold": settings.strong_min_score,
                "scoring": {**asdict(stats), "estimate_seconds": stats.estimate_seconds()},
            }

        result = cache.get(("overview", version), compute)
        shortlist = dict(session.execute(
            select(JobMark.status, func.count()).where(JobMark.user_id.is_(None)).group_by(JobMark.status)).all())
    return {**result, "marks": {s: shortlist.get(s, 0) for s in MARK_STATUSES},
            "tasks": {k: (t.as_dict() if (t := tasks.running(k)) else None) for k in ("fetch", "score", "extract", "review", "industries")}}


def _filters(session, text, countries, remote, companies, posted, fields, min_score, status, sort,
             employer_types: str = "", contracts: str = "", industries: str = "", pays: bool = False) -> JobFilters:
    row = get_profile_row(session)
    profile = load_profile(row) if pays else None
    return JobFilters(
        employer_types=[k for k in _csv(employer_types) if k in ("product", "consultancy", "agency")],
        contracts=[c for c in _csv(contracts) if c in ("uop", "b2b")],
        industries=[i for i in _csv(industries) if i in INDUSTRIES],
        min_salary=profile.expected_salary if profile else None,
        text=text or "", countries=_csv(countries), remote_only=remote,
        company_ids=[int(c) for c in _csv(companies) if c.isdigit()],
        posted_within_days=posted or None, fields=_csv(fields),
        sort=SORT_KEYS.get(sort, MATCH_SORT if row else "Newest first"),
        profile_id=row.id if row else None, min_score=min_score or None, status=status or "all",
    )


@app.get("/api/jobs")
def list_jobs(text: str = "", countries: str = "", remote: bool = False, companies: str = "",
              posted: int = 0, fields: str = "", min_score: int = 0, status: str = "all",
              sort: str = "", employers: str = "", contracts: str = "", industries: str = "",
              pays: bool = False, page: int = Query(0, ge=0),
              size: int = Query(30, ge=1, le=100)):
    with get_session() as session:
        filters = _filters(session, text, countries, remote, companies, posted, fields, min_score, status, sort,
                           employers, contracts, industries, pays)
        jobs, total = search_jobs(session, filters, limit=size, offset=page * size)
        ids = [j.id for j in jobs]
        matches = get_matches(session, filters.profile_id, ids)
        marks = get_marks(session, ids)
        row = get_profile_row(session)
        current_hash = row.profile_hash if row else None
        briefs = _briefs(session, ids, row)
        reviews = review.current_reviews(session, row, ids)
        groups = _duplicates(session, ids)
        items = [{**_job_summary(job, matches.get(job.id), marks.get(job.id), current_hash, briefs.get(job.id),
                                 reviews.get(job.id)), "also": _also(groups.get(job.id))} for job in jobs]
    return {"total": total, "page": page, "size": size, "items": items}


def _duplicates(session, ids: list[int]) -> dict[int, list]:
    if not ids:
        return {}
    found: dict[int, list] = {}
    for main, job_id, location, url, company in session.execute(
            select(Job.duplicate_of, Job.id, Job.location, Job.url, Company.name).join(Company)
            .where(Job.duplicate_of.in_(ids), Job.is_active.is_(True))):
        found.setdefault(main, []).append({"id": job_id, "location": location, "url": url, "source": company})
    return found


def _also(postings: list | None) -> dict | None:
    if not postings:
        return None
    return {"count": len(postings), "sources": sorted({p["source"] for p in postings}), "postings": postings[:40]}


def _briefs(session, ids: list[int], row) -> dict[int, dict]:
    if not ids:
        return {}
    profile = load_profile(row)
    view = ProfileView(profile) if profile else None
    rows = session.execute(select(JobFactsRow.job_id, JobFactsRow.data)
                           .where(JobFactsRow.job_id.in_(ids), JobFactsRow.data.is_not(None))).all()
    return {job_id: facts_brief(JobFacts.model_validate_json(data), view) for job_id, data in rows}


def _job_summary(job: Job, match: JobMatch | None, mark: str | None, current_hash: str | None,
                 brief: dict | None = None, job_review=None) -> dict:
    stale = match is not None and (bool(current_hash and match.profile_hash != current_hash)
                                   or not is_current(match.model))
    return {
        "id": job.id, "title": job.title, "company": job.employer or job.company.name, "company_id": job.company_id,
        "via": job.company.name if job.employer else None, "salary": job.salary,
        "location": job.location, "url": job.url,
        "apply_url": job.apply_url if job.apply_url and job.apply_url != job.url else None,
        "department": job.department, "employment_type": job.employment_type,
        "field": job.job_field or OTHER, "is_remote": bool(job.is_remote),
        "countries": [c for c in (job.countries or "").split(",") if c],
        "posted_at": _iso(job.posted_at), "first_seen_at": _iso(job.first_seen_at),
        "mark": mark,
        "employer_type": job.employer_type,
        "employer_id": job.employer_id,
        "contract": job.contract,
        "industry": job.industry,
        "brief": brief,
        "match": None if match is None else {
            "score": match.score, "verdict": match.verdict, "reasons": match.reasons, "concerns": match.concerns,
            "model": match.model,
            "stale": stale,
            "base_score": match.base_score if match.base_score is not None else match.score,
            "label": None if stale else advice(match.score, brief["fits_role"] if brief else True),
            "review": None if job_review is None else {
                "adjustment": job_review.adjustment, "reason": job_review.reason, "why": job_review.why,
                "stress": job_review.stress, "model": job_review.model,
            },
        },
    }


@app.get("/api/jobs/facets")
def job_facets(text: str = "", countries: str = "", remote: bool = False, companies: str = "",
               posted: int = 0, fields: str = "", min_score: int = 0, status: str = "all", employers: str = "",
               contracts: str = "", industries: str = "", pays: bool = False):
    with get_session() as session:
        filters = _filters(session, text, countries, remote, companies, posted, fields, min_score, status, "",
                           employers, contracts, industries, pays)
        version = data_version(session)

        def compute():
            by_country = country_counts(session, filters)
            by_field = field_counts(session, filters)
            by_employer = employer_type_counts(session, filters)
            by_contract = contract_counts(session, filters)
            by_industry = industry_counts(session, filters)
            profile = load_profile(get_profile_row(session))
            salary = salary_counts(session, filters, profile.expected_salary if profile else None)
            company_rows = session.execute(select(Company.id, Company.name).where(Company.is_active.is_(True))
                                           .order_by(Company.name)).all()
            return {
                "countries": [{"code": code, "label": "Unknown location" if code == UNKNOWN_COUNTRY else
                               COUNTRY_NAMES.get(code, code), "flag": "" if code == UNKNOWN_COUNTRY else flag(code),
                               "count": n} for code, n in by_country.most_common()],
                "fields": [{"code": code, "label": label, "count": by_field.get(code, 0)}
                           for code, label in FIELDS.items()],
                "companies": [{"id": cid, "name": name} for cid, name in company_rows],
                "employer_types": {kind: by_employer.get(kind, 0) for kind in ("product", "consultancy", "agency")},
                "contracts": {kind: by_contract.get(kind, 0) for kind in ("uop", "b2b", "unknown")},
                "industries": [{"code": code, "label": label, "count": by_industry.get(code, 0)}
                               for code, label in INDUSTRIES.items()],
                "salary": salary,
            }

        key = ("facets", version, repr(asdict(filters)))
        return cache.get(key, compute)


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: int):
    with get_session() as session:
        job = session.get(Job, job_id)
        if job is None:
            raise HTTPException(404, "Job not found")
        row = get_profile_row(session)
        match = get_matches(session, row.id if row else None, [job_id]).get(job_id)
        mark = get_marks(session, [job_id]).get(job_id)
        detail = _job_summary(job, match, mark, row.profile_hash if row else None,
                              _briefs(session, [job_id], row).get(job_id),
                              review.current_reviews(session, row, [job_id]).get(job_id))
        detail["also"] = _also(_duplicates(session, [job_id]).get(job_id))
        detail["description"] = plain_text(job.description)[:20000]
        detail["last_seen_at"] = _iso(job.last_seen_at)
        facts = load_facts(session.get(JobFactsRow, job_id))
        detail["facts"] = facts.model_dump() if facts else None
        employer = session.get(Employer, job.employer_id) if job.employer_id else None
        detail["employer"] = None if employer is None else {
            "id": employer.id, "name": employer.name, "type": employer.type, "decided_by": employer.decided_by,
            "industry": employer.industry, "industry_by": employer.industry_by}
    return detail


class MarkBody(BaseModel):
    status: Literal["saved", "applied", "interview", "offer", "rejected", "dismissed"] | None = None


@app.put("/api/jobs/{job_id}/mark")
def mark_job(job_id: int, body: MarkBody):
    with get_session() as session:
        if session.get(Job, job_id) is None:
            raise HTTPException(404, "Job not found")
        set_mark(session, job_id, body.status)
    return {"id": job_id, "mark": body.status}


@app.get("/api/profile")
def get_profile():
    with get_session() as session:
        row = get_profile_row(session)
        profile = load_profile(row)
        return {
            "profile": profile.model_dump() if profile else None,
            "cv_text": row.cv_text if row else None,
            "updated_at": _iso(row.updated_at) if row else None,
            "options": {
                "seniority": list(SENIORITY),
                "remote": {"any": "Any", "remote_only": "Remote only", "hybrid_ok": "Hybrid or remote",
                           "onsite_ok": "On-site is fine"},
                "fields": {k: v for k, v in FIELDS.items() if k != OTHER},
                "countries": [{"code": c, "label": COUNTRY_NAMES[c], "flag": flag(c)}
                              for c in sorted(COUNTRY_NAMES, key=lambda c: COUNTRY_NAMES[c])],
            },
        }


class SaveProfileBody(BaseModel):
    profile: CandidateProfile
    cv_text: str | None = None


@app.put("/api/profile")
def put_profile(body: SaveProfileBody):
    with get_session() as session:
        row = get_profile_row(session)
        before = load_profile(row)
        code_changed = before is not None and any(
            getattr(before, f) != getattr(body.profile, f) for f in ("expected_salary", "domains"))
        changed = row is None or row.profile_hash != profile_hash(body.profile) or code_changed
        save_profile(session, body.profile, cv_text=body.cv_text)
        rematched = rematch(session, force=code_changed) if changed else 0
    return {"saved": True, "changed": changed, "rematched": rematched}


@app.post("/api/profile/extract")
async def start_extract(file: UploadFile | None = File(None), text: str = Form("")):
    try:
        cv_text = cv_text_from_file(file.filename or "cv", await file.read()) if file else text
    except CVReadError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not cv_text.strip():
        raise HTTPException(400, "Upload a CV or paste its text.")
    with get_session() as session:
        keep = load_profile(get_profile_row(session))

    def work(task: Task):
        task.progress(0, 3, "Starting the model…")
        profile = extract_profile(cv_text, keep=keep, on_step=lambda i, n, label: task.progress(i - 1, n, label))
        task.progress(3, 3, "Done")
        return {"profile": profile.model_dump(), "cv_text": cv_text}

    return tasks.start("extract", work).as_dict()


@app.get("/api/scoring")
def scoring_status():
    with get_session() as session:
        version = data_version(session)
        stats = cache.get(("match_stats", version), lambda: match_stats(session))
        marks = cache.get(("mark_agreement", version), lambda: mark_agreement(session).as_dict())
        profile = load_profile(get_profile_row(session))
    search = {"countries": profile.preferred_countries, "fields": profile.job_fields} if profile else None
    backend = get_backend()
    key = ("llm-check", int(datetime.now().timestamp() // 20))
    problem = cache.get(key, backend.check)
    return {**asdict(stats), "estimate_seconds": stats.estimate_seconds(), "model": backend.name,
            "problem": problem, "search": search, "marks": marks, "task": (t.as_dict() if (t := tasks.latest("score")) else None)}


class ScopeBody(BaseModel):
    """Jobs picked by hand for scoring (same filters as the Jobs page). Empty = all open jobs."""
    text: str = ""
    countries: list[str] = []
    fields: list[str] = []
    companies: list[int] = []
    employers: list[str] = []
    contracts: list[str] = []
    industries: list[str] = []
    remote: bool = False
    posted: int = 0
    status: str = "all"

    def filters(self) -> JobFilters:
        return JobFilters(employer_types=self.employers, contracts=self.contracts, industries=self.industries,
                          text=self.text, countries=self.countries, fields=self.fields, company_ids=self.companies,
                          remote_only=self.remote, posted_within_days=self.posted or None, status=self.status)


@app.post("/api/scoring/preview")
def scoring_preview(scope: ScopeBody):
    """How many jobs a scope holds, how many still need scoring, and roughly how long that takes."""
    with get_session() as session:
        return scope_stats(session, scope.filters())


class ScoreBody(BaseModel):
    limit: int | None = None
    scope: ScopeBody | None = None
    who: Literal["all", "direct", "consultancy"] = "all"


@app.post("/api/scoring")
def start_scoring(body: ScoreBody):
    scope = body.scope.filters() if body.scope else None
    if tasks.running("review"):
        raise HTTPException(409, "The AI review is running: wait until it finishes (both use the same model).")
    if tasks.running("industries"):
        raise HTTPException(409, "The AI is reading industries: wait until it finishes (both use the same model).")

    def work(task: Task):
        with get_session() as session:
            run = score_pending(
                session, limit=body.limit, scope=scope, who=body.who,
                on_progress=lambda done, total, job, match: task.progress(
                    done, total, f"{match.score if match else 'failed'} · {job.title}"),
                should_stop=lambda: task.stop_requested)
        return {"scored": run.scored, "failed": run.failed, "given_up": run.given_up, "stopped": run.stopped, "errors": run.errors,
                "seconds": round(run.seconds, 1)}

    with get_session() as session:
        if load_profile(get_profile_row(session)) is None:
            raise HTTPException(400, "Save your profile first.")
    return tasks.start("score", work).as_dict()


class FetchBody(BaseModel):
    company_ids: list[int] | None = None


@app.post("/api/fetch")
def start_fetch(body: FetchBody):
    def work(task: Task):
        with get_session() as session:
            totals = IngestionService(session).fetch_all(
                company_ids=body.company_ids or None,
                on_progress=lambda done, total, name, result: task.progress(done, total, name))
        task.label = "Tagging consultancies and agencies"
        _tag_employers()
        return {**{k: totals[k] for k in ("companies", "new", "updated", "unchanged", "closed", "described")},
                "warnings": [{"message": m, "companies": c} for m, c in group_errors(totals["errors"])]}

    return tasks.start("fetch", work).as_dict()


@app.get("/api/tasks/{task_id}")
def task_status(task_id: str):
    task = tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    return task.as_dict()


@app.post("/api/tasks/{task_id}/stop")
def stop_task(task_id: str):
    task = tasks.get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    task.stop_requested = True
    return task.as_dict()


def _jobs_by_country(session) -> dict[int, dict[str, int]]:
    result: dict[int, dict[str, int]] = {}
    for company_id, countries in session.execute(select(Job.company_id, Job.countries).where(Job.is_active.is_(True))):
        per = result.setdefault(company_id, {})
        for code in (countries or "").split(","):
            if code:
                per[code] = per.get(code, 0) + 1
    return result


@app.get("/api/companies")
def list_companies():
    with get_session() as session:
        counts = open_job_counts(session)
        by_country = cache.get(("jobs_by_country", data_version(session)), lambda: _jobs_by_country(session))
        own = {e.company_id: e for e in session.scalars(select(Employer).where(Employer.company_id.is_not(None)))}
        companies = session.scalars(select(Company).order_by(Company.name)).all()
        hiring_in: dict[str, int] = {}
        for c in companies:
            if c.is_active:
                for code in by_country.get(c.id, {}):
                    hiring_in[code] = hiring_in.get(code, 0) + 1
        return {
            "providers": sorted(CONNECTORS),
            "categories": list(CATEGORIES),
            "countries": [{"code": code, "label": COUNTRY_NAMES.get(code, code), "flag": flag(code), "companies": n}
                          for code, n in sorted(hiring_in.items(), key=lambda kv: -kv[1])],
            "items": [{
                "id": c.id, "name": c.name, "provider": c.provider, "board_id": c.board_id,
                "category": category_for(c.provider, c.board_id, c.category), "is_active": c.is_active,
                "open_jobs": counts.get(c.id, 0), "jobs_by_country": by_country.get(c.id, {}),
                "last_fetched_at": _iso(c.last_fetched_at),
                "last_error": c.last_error, "notes": c.notes, "website": c.website, "source": c.source,
                "employer_type": None if c.provider in employers.BOARD_PROVIDERS else (
                    own[c.id].type if c.id in own else employers.type_from_name(c.name)),
                "employer_decided_by": own[c.id].decided_by if c.id in own else None,
                "is_board": c.provider in employers.BOARD_PROVIDERS,
            } for c in companies],
        }


class CompanyActionBody(BaseModel):
    ids: list[int]
    action: Literal["pause", "resume", "remove"]


@app.post("/api/companies/action")
def company_action(body: CompanyActionBody):
    if not body.ids:
        raise HTTPException(400, "Pick at least one company.")
    with get_session() as session:
        if body.action == "remove":
            return {"removed": remove_companies(session, body.ids)}
        return {"changed": set_active(session, body.ids, body.action == "resume")}


class AddCompanyBody(BaseModel):
    name: str
    provider: str | None = None
    board_id: str | None = None


@app.post("/api/companies")
def add_company(body: AddCompanyBody):
    name, board_id, provider = body.name.strip(), (body.board_id or "").strip(), body.provider
    if not name:
        raise HTTPException(400, "Enter a company name or careers URL.")
    if provider == "workday" and "myworkdayjobs.com" in board_id:
        board_id = workday_board_id_from_url(board_id) or board_id
    if not provider:
        known = find_known(name)
        with BoardDetector() as detector:
            if known:
                best = detector.probe(known.provider, known.board_id)
            elif board_id:
                best = next((hit for hit in (detector.probe(p, board_id) for p in (*PROVIDERS, "workday")) if hit),
                            None)
            else:
                best = detector.detect_best(name)
        if best is None:
            raise HTTPException(404, f"No public job board found for “{name}”. For Workday companies paste the "
                                     "careers URL (…myworkdayjobs.com/…), or choose the provider yourself.")
        provider, board_id = best.provider, best.board_id
        parsed = parse_board_url(name) if "." in name else None
        if known:
            name = known.name
        elif parsed:
            name = name_from_board_id(parsed[1])
    elif provider not in CONNECTORS:
        raise HTTPException(400, f"Unknown provider {provider!r}")
    elif not board_id:
        raise HTTPException(400, "Enter the board identifier, or use auto-detect.")

    with get_session() as session:
        if session.scalar(select(Company).where(Company.provider == provider, Company.board_id == board_id)):
            raise HTTPException(409, f"{name} ({provider}/{board_id}) is already monitored.")
        company = Company(name=name, provider=provider, board_id=board_id)
        session.add(company)
        session.commit()
        return {"id": company.id, "name": name, "provider": provider, "board_id": board_id}


@app.get("/api/catalog")
def catalog():
    with get_session() as session:
        registered = {(c.provider, c.board_id) for c in session.scalars(select(Company))}
    return {"categories": list(CATEGORIES), "items": [
        {"name": k.name, "category": k.category, "provider": k.provider}
        for k in KNOWN_COMPANIES if (k.provider, k.board_id) not in registered]}


class CatalogBody(BaseModel):
    names: list[str]


@app.post("/api/catalog")
def add_from_catalog(body: CatalogBody):
    chosen = [k for k in KNOWN_COMPANIES if k.name in set(body.names)]
    with get_session() as session:
        result = seed_companies(session, chosen)
    return {"added": len(result["added"]), "skipped": result["skipped"]}


class EmployerTypeBody(BaseModel):
    type: Literal["product", "consultancy", "agency"]


@app.put("/api/employers/{employer_id}/type")
def set_employer_type(employer_id: int, body: EmployerTypeBody):
    """Your own choice for an employer; the rules never change it afterwards."""
    with get_session() as session:
        employer = session.get(Employer, employer_id)
        if employer is None:
            raise HTTPException(404, "Employer not found")
        jobs = employers.set_type(session, employer, None if body.type == "product" else body.type)
        return {"id": employer.id, "type": employer.type, "decided_by": employer.decided_by, "jobs": jobs}


@app.put("/api/companies/{company_id}/type")
def set_company_type(company_id: int, body: EmployerTypeBody):
    with get_session() as session:
        company = session.get(Company, company_id)
        if company is None:
            raise HTTPException(404, "Company not found")
        if company.provider in employers.BOARD_PROVIDERS:
            raise HTTPException(400, "A job board lists many employers: set the type on a job instead.")
        employer = employers.employer_for_company(session, company)
        jobs = employers.set_type(session, employer, None if body.type == "product" else body.type)
        return {"id": employer.id, "type": employer.type, "decided_by": employer.decided_by, "jobs": jobs}


class IndustryBody(BaseModel):
    industry: str


@app.put("/api/employers/{employer_id}/industry")
def set_employer_industry(employer_id: int, body: IndustryBody):
    """Your own choice of an employer's industry; kept from then on."""
    if body.industry not in INDUSTRIES:
        raise HTTPException(400, "Unknown industry")
    with get_session() as session:
        employer = session.get(Employer, employer_id)
        if employer is None:
            raise HTTPException(404, "Employer not found")
        jobs = employers.set_industry(session, employer, body.industry)
        return {"id": employer.id, "industry": employer.industry, "industry_by": employer.industry_by, "jobs": jobs}


@app.get("/api/industries")
def industries_status():
    with get_session() as session:
        return {**industry_service.industry_stats(session),
                "task": (t.as_dict() if (t := tasks.latest("industries")) else None)}


class IndustriesBody(BaseModel):
    limit: int | None = None


@app.post("/api/industries")
def start_industries(body: IndustriesBody):
    """The AI reads the industry of employers that have none yet (runs in the background)."""
    if tasks.running("score") or tasks.running("review"):
        raise HTTPException(409, "The AI is busy reading jobs: start this when it finishes (they share the model).")

    def work(task: Task):
        with get_session() as session:
            run = industry_service.read_industries(
                session, limit=body.limit,
                on_progress=lambda done, total, e: task.progress(done, total, f"{INDUSTRIES.get(e.industry or '', '?')} · {e.name}"),
                should_stop=lambda: task.stop_requested)
        return {"read": run.read, "failed": run.failed, "stopped": run.stopped, "errors": run.errors,
                "seconds": round(run.seconds, 1)}

    return tasks.start("industries", work).as_dict()


@app.get("/api/coverage")
def coverage(all_fields: bool = False):
    """Open jobs and hiring companies per country (IT fields unless all_fields), top cities."""
    with get_session() as session:
        key = ("coverage", data_version(session), all_fields)
        return cache.get(key, lambda: coverage_service.coverage(session, it_only=not all_fields))


@app.get("/api/discovery")
def discovery_status():
    with get_session() as session:
        return {**discovery.status(session),
                "task": (t.as_dict() if (t := tasks.latest("discover")) else None)}


class DiscoverBody(BaseModel):
    limit: int = 200


@app.post("/api/discovery")
def start_discovery(body: DiscoverBody):
    """Look for the own job systems of employers seen on job boards (runs in the background)."""
    with get_session() as session:
        if not discovery.candidates(session):
            raise HTTPException(400, "No employers to check: follow a job board (e.g. JustJoin.it) and fetch it first.")

    def work(task: Task):
        with get_session() as session:
            results = discovery.discover(
                session, limit=max(1, min(body.limit, 1000)),
                on_progress=lambda done, total, r: task.progress(
                    done, total, f"{r.name}: {r.provider + '/' + r.board_id if r.found else 'nothing found'}"))
        return {"checked": len(results), "found": sum(r.found for r in results),
                "confirmed": sum(r.found and r.verified for r in results)}

    return tasks.start("discover", work).as_dict()


class FollowBody(BaseModel):
    names: list[str]


@app.post("/api/discovery/follow")
def follow_discovered(body: FollowBody):
    if not body.names:
        raise HTTPException(400, "Pick at least one employer.")
    with get_session() as session:
        result = discovery.follow(session, body.names)
    return {"added": len(result["added"]), "skipped": result["skipped"]}


@app.get("/api/review")
def review_status():
    with get_session() as session:
        return {**review.review_stats(session), "task": (t.as_dict() if (t := tasks.latest("review")) else None)}


class ReviewBody(BaseModel):
    limit: int | None = None


@app.post("/api/review")
def start_review(body: ReviewBody):
    """A second opinion with your CV on the best matches not reviewed yet (runs in the background)."""
    if tasks.running("score") or tasks.running("industries"):
        raise HTTPException(409, "The AI is busy reading: start the review when that finishes (they share the model).")
    with get_session() as session:
        if load_profile(get_profile_row(session)) is None:
            raise HTTPException(400, "Save your profile first.")

    def work(task: Task):
        with get_session() as session:
            run = review.review_pending(
                session, limit=body.limit,
                on_progress=lambda done, total, job, r: task.progress(
                    done, total, f"{'+' if r.adjustment > 0 else ''}{r.adjustment or '±0'} · {job.title}"),
                should_stop=lambda: task.stop_requested)
        return {"reviewed": run.reviewed, "raised": run.raised, "lowered": run.lowered, "failed": run.failed,
                "stopped": run.stopped, "errors": run.errors, "seconds": round(run.seconds, 1)}

    return tasks.start("review", work).as_dict()


@app.get("/api/boards")
def boards_status(countries: str = "", min_jobs: int = Query(1, ge=1)):
    with get_session() as session:
        return {**boardfinder.status(session, _csv(countries), min_jobs),
                "tasks": {k: (t.as_dict() if (t := tasks.latest(k)) else None) for k in ("crawl", "boardcheck")}}


@app.post("/api/boards/collect")
def start_collect():
    """Read the Common Crawl index for job board addresses (slow, patient, resumable)."""
    def work(task: Task):
        return boardfinder.collect(on_progress=task.progress, should_stop=lambda: task.stop_requested)

    return tasks.start("crawl", work).as_dict()


class BoardCheckBody(BaseModel):
    limit: int = 500


@app.post("/api/boards/check")
def start_board_check(body: BoardCheckBody):
    """Read the open jobs of boards not checked yet: IT jobs and their countries."""
    def work(task: Task):
        with get_session() as session:
            return boardfinder.check(session, limit=max(1, min(body.limit, 5000)), on_progress=task.progress,
                                     should_stop=lambda: task.stop_requested)

    return tasks.start("boardcheck", work).as_dict()


class BoardFollowBody(BaseModel):
    keys: list[str]


@app.post("/api/boards/follow")
def follow_boards(body: BoardFollowBody):
    if not body.keys:
        raise HTTPException(400, "Pick at least one board.")
    with get_session() as session:
        result = boardfinder.follow(session, body.keys)
    return {"added": len(result["added"]), "skipped": result["skipped"]}


if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def website(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        file = WEB_DIST / path
        if path and file.is_file() and WEB_DIST in file.resolve().parents:
            return FileResponse(file)
        return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})
