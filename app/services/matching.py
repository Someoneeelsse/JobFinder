"""Score jobs against your profile."""
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field, replace
from typing import Callable

from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.salary import salary_points
from app.fields import OTHER
from app.llm import LLMBackend, LLMError, LLMUnavailable, get_backend
from app.models import Company, Job, JobAdjustment, JobFactsRow, JobMark, JobMatch, JobReviewRow, Profile, utcnow
from app.schemas import CandidateProfile, JobChecks, JobFacts
from app.services.facts import (FACTS_SYSTEM, FACTS_VERSION, ProfileView, checks_from_facts,
                                facts_json, job_countries, job_prompt, needs_facts,
                                MAX_FACT_FAILURES)
from app.services.jobs import EMPLOYER_GROUPS, JobFilters, country_condition, employer_condition, filtered_query
from app.services.profile import get_profile_row, load_profile

COMMIT_EVERY = 10

SCORER_VERSION = "facts-6"


def is_current(model: str | None) -> bool:
    """Whether a stored score was made by the current scoring method."""
    return bool(model) and model.endswith(SCORER_VERSION)


def current_scores(row: Profile):
    """SQL condition: scores that count, i.e. made by the current method against the current version of the profile."""
    return and_(JobMatch.profile_id == row.id, JobMatch.score.is_not(None),
                JobMatch.profile_hash == row.profile_hash, JobMatch.model.like(f"%{SCORER_VERSION}"))


_ROLE_BASE = {"yes": 74, "partly": 45, "no": 8}
_SKILLS = {"strong": 12, "partial": 0, "weak": -15}
SKILL_POINTS = (-15, 20)
THIN_POSTING_CAP = 75
MAIN_MISSING_CAP = 0
DOMAIN_BONUS = 5
FULL_EVIDENCE = 4
JUNIOR_YEARS = 2
SENIOR_AS_MID_YEARS = 3
_LEVELS = ["intern", "junior", "mid", "senior", "staff", "principal"]


_TITLE_LEVELS = [
    ("manager", re.compile(r"\b(engineering manager|head of|director|vp|vice president|chief|cto)\b", re.I)),
    ("principal", re.compile(r"\b(principal|distinguished|fellow)\b", re.I)),
    ("staff", re.compile(r"\bstaff\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?|lead|architect)\b", re.I)),
    ("junior", re.compile(r"\b(junior|jr\.?|graduate|trainee|early career|entry level|new grad)\b", re.I)),
    ("intern", re.compile(r"\b(interns?|internships?)\b|\b(praktyk|staż)\w*", re.I)),
]
ENGINEERING_FIELDS = {"software", "data", "it", "hardware"}


def title_level(title: str) -> str | None:
    """The seniority a job title states outright ("Staff Engineer" -> staff), if any."""
    for level, pattern in _TITLE_LEVELS:
        if pattern.search(title or ""):
            return level
    return None


def _checked_level(model_level: str, title: str) -> str:
    stated = title_level(title)
    if stated is None:
        return model_level
    if model_level == "manager":
        return model_level
    if stated == "manager" or model_level == "unclear":
        return stated
    if stated in _LEVELS and model_level in _LEVELS and _LEVELS.index(stated) > _LEVELS.index(model_level):
        return stated
    return model_level


def score_from_checks(checks: JobChecks, profile: CandidateProfile, title: str = "",
                      field: str | None = None) -> tuple[int, str]:
    """The score for a job's checks, and plain-language concerns found by the rules. ``title`` and ``field`` (the job's
    field of work) correct two common model mistakes.
    """
    notes = []
    role = checks.role_match
    if role == "no" and field in ENGINEERING_FIELDS:
        role = "partly"
    if checks.skills_share is None:
        skill_points = _SKILLS[checks.skills_match]
    else:
        low, high = SKILL_POINTS
        skill_points = low + (high - low) * checks.skills_share
        if skill_points > 0 and checks.concrete_skills is not None:
            skill_points *= min(1.0, (checks.concrete_skills + 2) / (FULL_EVIDENCE + 2))
        skill_points = round(skill_points)
        if checks.main_missing:
            notes.append("Built on a language/platform you don't list")
        if checks.skills_share >= 0.6 and checks.skills_match != "strong":
            skill_points = min(skill_points, MAIN_MISSING_CAP)
    score = _ROLE_BASE[role] + skill_points
    if checks.domain:
        score += DOMAIN_BONUS
    candidate = profile.seniority if profile.seniority in _LEVELS else "mid"
    level = _checked_level(checks.seniority_required, title)
    if level == "senior" and checks.min_years and checks.min_years <= SENIOR_AS_MID_YEARS:
        level = "mid"
    if level == "manager":
        if profile.seniority != "manager":
            score = min(score, 15)
            notes.append("A people-management role")
    elif level in _LEVELS:
        gap = _LEVELS.index(level) - _LEVELS.index(candidate)
        entry_level = gap == -1 and level == "junior" and (checks.min_years or 0) < JUNIOR_YEARS
        score += -10 if entry_level else {0: 0, 1: -12, -1: -3}.get(gap, -35 if gap >= 2 else -40)
        if gap >= 1:
            notes.append(f"Asks for {level} level (you: {candidate})")
        elif gap <= -2:
            notes.append(f"An internship (you: {candidate})" if level == "intern" else
                         f"Two levels below you (you: {candidate})")
        elif entry_level:
            notes.append(f"An entry-level role (you: {candidate})")
    if checks.location_ok == "no":
        score = min(score, 20)
        notes.append("Location doesn't work for you")
    elif checks.location_ok == "unclear":
        score -= 8
    if not checks.language_ok:
        score = min(score, 15)
        notes.append("Needs a language you don't speak")
    if checks.dealbreaker.strip():
        score = min(score, 10)
        notes.append(f"Deal-breaker: {checks.dealbreaker.strip()}")
    if checks.concrete_skills is not None and checks.concrete_skills < 2 and score > THIN_POSTING_CAP:
        score = THIN_POSTING_CAP
        notes.append("The posting says little about the stack")
    if checks.concerns.strip():
        notes.append(checks.concerns.strip())
    return max(0, min(100, score)), " · ".join(notes)


def verdict_for(score: int) -> str:
    """Score bands decide the verdict, so the two never disagree."""
    if score >= 85:
        return "strong"
    if score >= 70:
        return "good"
    if score >= 50:
        return "maybe"
    return "poor"


def candidate_query(profile: CandidateProfile):
    """Jobs worth showing to the model at all."""
    dismissed = select(JobMark.job_id).where(JobMark.user_id.is_(None), JobMark.status == "dismissed")
    query = (
        select(Job)
        .join(Company)
        .where(Job.is_active.is_(True), Company.is_active.is_(True),
               Job.description.is_not(None), Job.description != "",
               Job.id.not_in(dismissed), Job.duplicate_of.is_(None))
    )

    countries = [c.strip().upper() for c in profile.preferred_countries if c.strip()]
    remote_ok_anywhere = or_(Job.countries == "", Job.countries.is_(None))
    if profile.remote == "remote_only":
        query = query.where(Job.is_remote.is_(True))
        if countries:
            query = query.where(or_(country_condition(countries), remote_ok_anywhere))
    elif countries:
        query = query.where(or_(country_condition(countries),
                                and_(Job.is_remote.is_(True), remote_ok_anywhere)))

    if profile.job_fields:
        query = query.where(or_(Job.job_field.in_([*profile.job_fields, OTHER]), Job.job_field.is_(None)))

    for word in profile.roles_to_avoid:
        word = word.strip()
        if word:
            query = query.where(not_(Job.title.ilike(f"%{word}%")))
    return query


def scope_query(scope: JobFilters):
    """Jobs you picked yourself (e.g. Poland + two fields + some companies): replaces the profile's countries and
    fields. Dismissed jobs and jobs without a description stay out.
    """
    filters = replace(scope, profile_id=None, min_score=None, sort="Newest first")
    return filtered_query(filters).where(Job.description.is_not(None), Job.description != "")


def _pending_query(profile: CandidateProfile, row: Profile, scope: JobFilters | None = None, who: str = "all"):
    query = needs_facts(scope_query(scope) if scope is not None else candidate_query(profile))
    if who in EMPLOYER_GROUPS:
        query = query.where(employer_condition(EMPLOYER_GROUPS[who]))
    return query


def _count(session: Session, query) -> int:
    return session.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0


@dataclass
class MatchStats:
    has_profile: bool
    candidates: int = 0
    pending: int = 0
    scored: int = 0
    strong: int = 0
    seconds_per_job: float | None = None
    pending_by_employer: dict[str, int] = field(default_factory=dict)

    def estimate_seconds(self, jobs: int | None = None) -> float | None:
        if self.seconds_per_job is None:
            return None
        return self.seconds_per_job * (self.pending if jobs is None else jobs)


def scope_stats(session: Session, scope: JobFilters) -> dict:
    """How many jobs a chosen scope holds and how many of them still need scoring."""
    row = get_profile_row(session)
    profile = load_profile(row)
    if profile is None:
        return {"has_profile": False, "jobs": 0, "pending": 0, "estimate_seconds": None}
    pending = _count(session, _pending_query(profile, row, scope))
    seconds = match_stats_speed(session)
    return {"has_profile": True, "jobs": _count(session, scope_query(scope)), "pending": pending,
            "estimate_seconds": seconds * pending if seconds else None}


def match_stats_speed(session: Session) -> float | None:
    """Recent average seconds to read one job's facts, or None before the first run."""
    recent = session.scalars(
        select(JobFactsRow.duration_ms).where(JobFactsRow.duration_ms.is_not(None), JobFactsRow.data.is_not(None))
        .order_by(JobFactsRow.read_at.desc()).limit(50)
    ).all()
    if not recent:
        return None
    return sum(recent) / len(recent) / 1000 / max(1, settings.score_concurrency)


def match_stats(session: Session) -> MatchStats:
    row = get_profile_row(session)
    profile = load_profile(row)
    if profile is None:
        return MatchStats(has_profile=False)
    current = current_scores(row)
    open_job = select(Job.id).join(Company).where(Job.is_active.is_(True), Company.is_active.is_(True))
    stats = MatchStats(
        has_profile=True,
        candidates=_count(session, candidate_query(profile)),
        pending=_count(session, _pending_query(profile, row)),
        scored=session.scalar(select(func.count()).select_from(JobMatch)
                              .where(current, JobMatch.job_id.in_(open_job))) or 0,
        strong=session.scalar(select(func.count()).select_from(JobMatch)
                              .where(current, JobMatch.job_id.in_(open_job),
                                     JobMatch.score >= settings.strong_min_score)) or 0,
    )
    stats.seconds_per_job = match_stats_speed(session)
    stats.pending_by_employer = {who: _count(session, _pending_query(profile, row, who=who)) for who in EMPLOYER_GROUPS}
    return stats


class NoProfile(Exception):
    pass


@dataclass
class ScoreRun:
    scored: int = 0
    failed: int = 0
    given_up: int = 0
    stopped: str | None = None
    errors: list[str] = field(default_factory=list)
    seconds: float = 0.0


ProgressCallback = Callable[[int, int, Job, "JobMatch | None"], None]


REVIEW_VERSION = "review-1"


def current_review_adjustments(session: Session, row: Profile) -> dict[int, tuple[int, str | None]]:
    """{job id: (points, reason)} of AI reviews made for this profile version and these job texts."""
    return {job_id: (points, reason) for job_id, points, reason in session.execute(
        select(JobReviewRow.job_id, JobReviewRow.adjustment, JobReviewRow.reason).join(Job, Job.id == JobReviewRow.job_id)
        .where(JobReviewRow.profile_id == row.id, JobReviewRow.profile_hash == row.profile_hash,
               JobReviewRow.version == REVIEW_VERSION, JobReviewRow.error.is_(None),
               func.coalesce(JobReviewRow.job_hash, "") == func.coalesce(Job.content_hash, ""))
    ).all()}


def your_adjustments(session: Session) -> dict[int, tuple[int, str | None]]:
    """{job id: (points, note)} you set yourself on single jobs."""
    return {job_id: (points, note) for job_id, points, note in session.execute(
        select(JobAdjustment.job_id, JobAdjustment.points, JobAdjustment.note)
        .where(JobAdjustment.user_id.is_(None), JobAdjustment.points != 0)).all()}


def set_your_adjustment(session: Session, job_id: int, points: int, note: str | None = None) -> None:
    """Move one job's score by ``points`` from now on (0 removes it), then re-score it."""
    row = session.scalar(select(JobAdjustment).where(JobAdjustment.user_id.is_(None), JobAdjustment.job_id == job_id))
    if points == 0:
        if row is not None:
            session.delete(row)
    else:
        row = row or JobAdjustment(job_id=job_id)
        row.points, row.note = points, note
        session.add(row)
    session.flush()
    session.query(JobMatch).filter(JobMatch.job_id == job_id).update({JobMatch.score: None},
                                                                      synchronize_session=False)
    session.commit()
    rematch(session)


def with_adjustment(base: int, adjustment: int | None) -> int:
    return max(0, min(100, base + (adjustment or 0)))


def _store_match(session: Session, existing: dict[int, JobMatch], row: Profile, view: ProfileView,
                 job: Job, facts: JobFacts, facts_model: str | None,
                 adjustments: dict[int, tuple[int, str | None]] | None = None,
                 yours: dict[int, tuple[int, str | None]] | None = None) -> JobMatch:
    checks = checks_from_facts(facts, view, job_countries(job), bool(job.is_remote), job.title,
                               (job.description or "")[:6000])
    base, concerns = score_from_checks(checks, view.profile, job.title, job.job_field)
    points, pay, low_pay = salary_points(job.salary_low, job.salary_high, view.profile.expected_salary)
    base = max(0, min(100, base + points))
    concerns = " · ".join(c for c in (low_pay, concerns) if c)
    reasons = ". ".join(r for r in (checks.reasons, pay) if r)
    from app.services.review import kept_adjustment
    review_points, review_reason = (adjustments or {}).get(job.id) or (0, None)
    score = with_adjustment(base, kept_adjustment(review_points, review_reason, concerns, view.cv))
    your_points, your_note = (yours or {}).get(job.id) or (0, None)
    if your_points:
        score = with_adjustment(score, your_points)
        reasons = ". ".join(r for r in (reasons, f"Your adjustment {your_points:+d}" + (f": {your_note}" if your_note else "")) if r)
    match = existing.get(job.id)
    if match is None:
        match = JobMatch(profile_id=row.id, job_id=job.id)
        session.add(match)
        existing[job.id] = match
    match.score, match.base_score, match.verdict = score, base, verdict_for(score)
    match.reasons, match.concerns = reasons or None, concerns or None
    match.model = f"{facts_model or 'model'} · {SCORER_VERSION}"
    match.job_hash, match.profile_hash = job.content_hash, row.profile_hash
    match.scored_at, match.duration_ms, match.error = utcnow(), None, None
    return match


def rematch(session: Session, row: Profile | None = None, profile: CandidateProfile | None = None,
            force: bool = False) -> int:
    """Match every open job whose facts are read to the profile, where the stored match is missing or outdated (new
    profile, changed job, new rules), or all of them with ``force`` (e.g. a new expected salary). Code only: seconds
    for thousands.
    """
    row = row or get_profile_row(session)
    profile = profile or load_profile(row)
    if profile is None:
        return 0
    stale = or_(JobMatch.id.is_(None), JobMatch.score.is_(None),
                func.coalesce(JobMatch.profile_hash, "") != row.profile_hash,
                func.coalesce(JobMatch.job_hash, "") != func.coalesce(Job.content_hash, ""),
                not_(func.coalesce(JobMatch.model, "").like(f"%{SCORER_VERSION}")))
    rows = session.execute(
        select(Job, JobFactsRow.data, JobFactsRow.model, JobMatch)
        .join(JobFactsRow, JobFactsRow.job_id == Job.id)
        .outerjoin(JobMatch, and_(JobMatch.job_id == Job.id, JobMatch.profile_id == row.id))
        .where(Job.is_active.is_(True), JobFactsRow.data.is_not(None), *([] if force else [stale]))
    ).all()
    existing = {match.job_id: match for _, _, _, match in rows if match is not None}
    view = ProfileView(profile, row.cv_text)
    adjustments = current_review_adjustments(session, row) if rows else {}
    yours = your_adjustments(session) if rows else {}
    for job, data, model, _ in rows:
        _store_match(session, existing, row, view, job, JobFacts.model_validate_json(data), model, adjustments, yours)
    session.commit()
    return len(rows)


def score_pending(session: Session, limit: int | None = None, backend: LLMBackend | None = None,
                  on_progress: ProgressCallback | None = None,
                  should_stop: Callable[[], bool] | None = None, scope: JobFilters | None = None,
                  who: str = "all") -> ScoreRun:
    """Read the facts of up to ``limit`` jobs that need it (capped by SCORE_MAX_PER_RUN) and match each one right away:
    jobs in your profile's search, or in ``scope`` when you picked the jobs yourself; ``who`` keeps only direct
    employers or consultancies. Jobs whose facts are already read are (re)matched first, instantly.
    """
    row = get_profile_row(session)
    profile = load_profile(row)
    if profile is None:
        raise NoProfile("Create your profile first (Profile page, or `python -m app.cli profile-import`).")
    backend = backend or get_backend()
    problem = backend.check()
    if problem:
        raise LLMUnavailable(problem)
    rematch(session, row, profile)

    cap = settings.score_max_per_run if limit is None else min(limit, settings.score_max_per_run)
    jobs = session.scalars(_pending_query(profile, row, scope, who).options(selectinload(Job.company)).limit(cap)).all()
    ids = [j.id for j in jobs]
    facts_rows = {f.job_id: f for f in session.scalars(select(JobFactsRow).where(JobFactsRow.job_id.in_(ids)))} \
        if jobs else {}
    matches = {m.job_id: m for m in session.scalars(
        select(JobMatch).where(JobMatch.profile_id == row.id, JobMatch.job_id.in_(ids)))} if jobs else {}
    yours = your_adjustments(session) if jobs else {}
    prompts = {job.id: job_prompt(job) for job in jobs}
    session.commit()

    view = ProfileView(profile, row.cv_text)
    run = ScoreRun()
    started = time.monotonic()

    def call(job_id: int):
        t0 = time.monotonic()
        try:
            return backend.structured(FACTS_SYSTEM, prompts[job_id], JobFacts), None, time.monotonic() - t0
        except LLMError as exc:
            return None, exc, time.monotonic() - t0

    pool = ThreadPoolExecutor(max_workers=max(1, settings.score_concurrency))
    try:
        futures = {pool.submit(call, job.id): job for job in jobs}
        for done, future in enumerate(as_completed(futures), start=1):
            job = futures[future]
            facts, error, seconds = future.result()
            stored = facts_rows.get(job.id)
            if stored is None:
                stored = JobFactsRow(job_id=job.id)
                session.add(stored)
                facts_rows[job.id] = stored
            same = stored.version == FACTS_VERSION and stored.job_hash == job.content_hash and stored.data is None
            stored.version, stored.model, stored.job_hash = FACTS_VERSION, backend.name, job.content_hash
            stored.read_at = utcnow()
            match = None
            if facts is not None:
                stored.data, stored.error, stored.duration_ms = facts_json(facts), None, int(seconds * 1000)
                stored.failures = None
                match = _store_match(session, matches, row, view, job, facts, backend.name, yours=yours)
                run.scored += 1
            else:
                stored.data, stored.error, stored.duration_ms = None, str(error), None
                if not isinstance(error, LLMUnavailable):
                    stored.failures = ((stored.failures or 0) if same else 0) + 1
                    if stored.failures >= MAX_FACT_FAILURES:
                        run.given_up += 1
                run.failed += 1
                if len(run.errors) < 5:
                    run.errors.append(f"{job.title}: {error}")
            if done % COMMIT_EVERY == 0:
                session.commit()
            if on_progress:
                on_progress(done, len(jobs), job, match)

            if isinstance(error, LLMUnavailable):
                run.stopped = str(error)
            elif should_stop and should_stop():
                run.stopped = "Stopped by request"
            if run.stopped:
                for pending in futures:
                    pending.cancel()
                break
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        session.commit()
    run.seconds = time.monotonic() - started
    return run
