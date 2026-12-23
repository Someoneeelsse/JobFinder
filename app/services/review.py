"""AI review: a second opinion, with your CV, on your best matches."""
import re
import time
from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.llm import LLMBackend, LLMError, LLMUnavailable, get_review_backend
from app.models import Company, Job, JobFactsRow, JobMark, JobMatch, JobReviewRow, Profile, utcnow
from app.schemas import CandidateProfile, JobFacts, ReviewVerdict
from app.services.facts import ProfileView, checks_from_facts, job_countries, job_prompt
from app.services.matching import (REVIEW_VERSION, NoProfile, current_scores, title_level, verdict_for,
                                   with_adjustment)
from app.services.profile import get_profile_row, load_profile, profile_text

REVIEW_SYSTEM = """You are an experienced tech recruiter giving ONE candidate a second opinion on ONE job.
Rules already scored the job from its facts; that score, its reasons and concerns are below. Read the
full posting and the candidate's CV, and correct the score only for what the rules can't see:
- raise it ONLY when the CV shows one of the skills listed under "Missing" (in a job, a project or a
  certificate) although it isn't in the candidate's skill list. The skills under "You have" are already
  counted: never raise for those. A similar tool is not the same tool. Never raise a job below the
  candidate's level (intern, junior for a mid or senior candidate);
- lower it for real problems the rules missed: security clearance or citizenship, mandatory relocation
  or travel, on-call shifts, the role is mostly sales, support or management, a contract through an
  agency, a required degree or certificate they lack.

- adjustment: a whole number from -15 to 15; 0 when nothing clearly changes the picture (most jobs).
- reason: one short sentence naming the specific evidence: for a raise, the missing skill and where the CV
  shows it; for a cut, the requirement in the posting. Empty when the adjustment is 0.
- why: 2-3 sentences on why this job fits or doesn't fit THIS candidate, naming concrete items from
  the CV and the posting.
- stress: 1-2 sentences on what the candidate should put first when applying (specific experience or
  projects from the CV).
Use only what the CV and the posting say; never invent experience or tools. Answer with JSON only."""


def review_prompt(profile: CandidateProfile, cv_text: str | None, job: Job, match: JobMatch) -> str:
    cv = " ".join((cv_text or "").split())[:settings.review_cv_chars]
    parts = [
        "Candidate profile:\n" + profile_text(profile),
        f"Candidate CV (excerpt):\n{cv}" if cv else "",
        f"Rules' score: {match.base_score if match.base_score is not None else match.score}/100",
        f"Reasons: {match.reasons or '-'}",
        f"Concerns: {match.concerns or '-'}",
        "Job posting:\n" + job_prompt(job),
    ]
    return "\n\n".join(p for p in parts if p)


def ruled_out(facts: JobFacts | None, view: ProfileView, job: Job) -> bool:
    """Jobs the rules exclude for hard reasons: the review may lower them, never raise them."""
    if facts is None:
        return False
    checks = checks_from_facts(facts, view, job_countries(job), bool(job.is_remote))
    manager = facts.work_kind == "management" or title_level(job.title) == "manager"
    return (checks.location_ok == "no" or not checks.language_ok or bool(checks.dealbreaker)
            or facts.work_kind == "other" or (manager and view.profile.seniority != "manager"))


def missing_skills(concerns: str | None) -> list[str]:
    """The must-haves the rules found missing ("… · Missing: Kafka, GCP")."""
    found = re.search(r"Missing: ([^·]+)", concerns or "")
    return [x.strip() for x in found.group(1).split(",") if x.strip()] if found else []


def _mentions(text: str, name: str) -> bool:
    return bool(name) and re.search(rf"(?<![\w+#]){re.escape(name)}(?![\w+#])", text, re.I) is not None


def safe_adjustment(verdict: ReviewVerdict, blocked: bool, missing: list[str] | None = None, cv: str = "") -> int:
    """The model's adjustment after the safeguards (the model can't be trusted on its own: in tests it claimed tools
    the CV doesn't mention): - a reason is required, and at most REVIEW_MAX_ADJUSTMENT points either way; - a raise
    needs evidence the code can check: the reason names a must-have the rules found missing AND that skill appears
    in the CV. At most 5 points per such skill; - jobs the rules ruled out can only go down.
    """
    reason = verdict.reason.strip()
    if not reason:
        return 0
    limit = max(0, settings.review_max_adjustment)
    adjustment = max(-limit, min(limit, verdict.adjustment))
    if adjustment > 0:
        shown = _shown_skills(reason, missing, cv)
        if blocked or not shown:
            return 0
        adjustment = min(adjustment, 5 * shown)
    return adjustment


def _shown_skills(reason: str, missing: list[str] | None, cv: str) -> int:
    names = {part.strip() for skill in (missing or []) for part in re.split(r"[/,]| or ", skill) if part.strip()}
    return sum(1 for n in names if _mentions(reason, n) and _mentions(cv, n))


def kept_adjustment(adjustment: int, reason: str | None, concerns: str | None, cv: str) -> int:
    """A stored review's points under the current rules. A raise was given for must-haves the rules had missed; once
    the rules credit a skill themselves, keeping the review's points for it would count it twice. So a raise stands
    only for skills the rules still find missing (5 points each). Cuts stay as they are.
    """
    if adjustment <= 0:
        return adjustment
    return min(adjustment, 5 * _shown_skills(reason or "", missing_skills(concerns), cv))


def _current_review(row: Profile):
    return and_(JobReviewRow.job_id == Job.id, JobReviewRow.profile_id == row.id,
                JobReviewRow.profile_hash == row.profile_hash, JobReviewRow.version == REVIEW_VERSION,
                JobReviewRow.error.is_(None),
                func.coalesce(JobReviewRow.job_hash, "") == func.coalesce(Job.content_hash, ""))


def pending_query(row: Profile):
    """Best current matches not reviewed yet: highest rules' score first."""
    dismissed = select(JobMark.job_id).where(JobMark.user_id.is_(None), JobMark.status == "dismissed")
    reviewed = select(JobReviewRow.id).where(_current_review(row))
    base = func.coalesce(JobMatch.base_score, JobMatch.score)
    return (
        select(Job, JobMatch).join(Company).join(JobMatch, JobMatch.job_id == Job.id)
        .where(current_scores(row), Job.is_active.is_(True), Company.is_active.is_(True),
               base >= settings.review_min_score, Job.id.not_in(dismissed), ~reviewed.exists())
        .order_by(base.desc(), Job.id.desc())
    )


@dataclass
class ReviewRun:
    reviewed: int = 0
    raised: int = 0
    lowered: int = 0
    failed: int = 0
    stopped: str | None = None
    errors: list[str] = field(default_factory=list)
    seconds: float = 0.0


def review_pending(session: Session, limit: int | None = None, backend: LLMBackend | None = None,
                   on_progress: Callable[[int, int, Job, JobReviewRow], None] | None = None,
                   should_stop: Callable[[], bool] | None = None) -> ReviewRun:
    """Review up to ``limit`` (REVIEW_PER_RUN) of the best matches not reviewed yet."""
    row = get_profile_row(session)
    profile = load_profile(row)
    if profile is None:
        raise NoProfile("Create your profile first.")
    backend = backend or get_review_backend()
    problem = backend.check()
    if problem:
        raise LLMUnavailable(problem)

    limit = settings.review_per_run if limit is None else limit
    pairs = session.execute(pending_query(row).options(selectinload(Job.company)).limit(max(0, limit))).all()
    ids = [job.id for job, _ in pairs]
    facts = {job_id: JobFacts.model_validate_json(data) for job_id, data in session.execute(
        select(JobFactsRow.job_id, JobFactsRow.data).where(JobFactsRow.job_id.in_(ids), JobFactsRow.data.is_not(None)))
    } if ids else {}
    existing = {r.job_id: r for r in session.scalars(
        select(JobReviewRow).where(JobReviewRow.profile_id == row.id, JobReviewRow.job_id.in_(ids)))} if ids else {}
    view = ProfileView(profile, row.cv_text)
    cv_evidence = row.cv_text or " ".join([*profile.core_skills, *profile.secondary_skills, *profile.certifications,
                                           *(h for e in profile.experience for h in e.highlights)])
    run, started = ReviewRun(), time.monotonic()

    for done, (job, match) in enumerate(pairs, start=1):
        prompt = review_prompt(profile, row.cv_text, job, match)
        t0 = time.monotonic()
        review = existing.get(job.id) or JobReviewRow(profile_id=row.id, job_id=job.id)
        if review.id is None:
            session.add(review)
        review.profile_hash, review.job_hash, review.version = row.profile_hash, job.content_hash, REVIEW_VERSION
        review.model, review.reviewed_at = backend.name, utcnow()
        try:
            verdict = backend.structured(REVIEW_SYSTEM, prompt, ReviewVerdict)
        except LLMError as exc:
            review.error, review.adjustment, review.duration_ms = str(exc), 0, None
            run.failed += 1
            if len(run.errors) < 5:
                run.errors.append(f"{job.title}: {exc}")
            session.commit()
            if isinstance(exc, LLMUnavailable):
                run.stopped = str(exc)
                break
            continue
        base = match.base_score if match.base_score is not None else match.score
        adjustment = safe_adjustment(verdict, ruled_out(facts.get(job.id), view, job), missing_skills(match.concerns),
                                     cv_evidence)
        review.adjustment = adjustment
        review.reason = verdict.reason.strip() if adjustment else None
        review.why, review.stress = verdict.why.strip() or None, verdict.stress.strip() or None
        review.error, review.duration_ms = None, int((time.monotonic() - t0) * 1000)
        match.base_score = base
        match.score = with_adjustment(base, adjustment)
        match.verdict = verdict_for(match.score)
        run.reviewed += 1
        run.raised += adjustment > 0
        run.lowered += adjustment < 0
        session.commit()
        if on_progress:
            on_progress(done, len(pairs), job, review)
        if should_stop and should_stop():
            run.stopped = "Stopped by request"
            break
    run.seconds = time.monotonic() - started
    return run


def review_stats(session: Session) -> dict:
    row = get_profile_row(session)
    if load_profile(row) is None:
        return {"has_profile": False, "to_review": 0, "reviewed": 0, "raised": 0, "lowered": 0,
                "min_score": settings.review_min_score, "model": None}
    to_review = session.scalar(select(func.count()).select_from(pending_query(row).subquery())) or 0
    current = session.execute(
        select(JobReviewRow.adjustment).join(Job, Job.id == JobReviewRow.job_id).where(_current_review(row))
    ).scalars().all()
    backend = get_review_backend()
    return {"has_profile": True, "to_review": to_review, "reviewed": len(current),
            "raised": sum(a > 0 for a in current), "lowered": sum(a < 0 for a in current),
            "min_score": settings.review_min_score, "model": backend.name}


def current_reviews(session: Session, row: Profile | None, job_ids: list[int]) -> dict[int, JobReviewRow]:
    if row is None or not job_ids:
        return {}
    return {r.job_id: r for r in session.scalars(
        select(JobReviewRow).join(Job, Job.id == JobReviewRow.job_id)
        .where(_current_review(row), JobReviewRow.job_id.in_(job_ids)))}
