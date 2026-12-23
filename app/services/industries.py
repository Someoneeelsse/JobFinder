"""The AI reads each direct employer's industry once (app/industries.py has the list)."""
import time
from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.employers import update_job_industries
from app.industries import INDUSTRY_SYSTEM, IndustryVerdict, industry_prompt
from app.llm import LLMBackend, LLMError, LLMUnavailable, get_backend
from app.models import Employer, Job


def pending_query():
    """Employers with open jobs whose industry nobody has decided yet."""
    return (select(Employer).where(Employer.industry_by.is_(None), Employer.jobs > 0)
            .order_by(Employer.jobs.desc(), Employer.id))


def industry_stats(session: Session) -> dict:
    by = dict(session.execute(select(Employer.industry_by, func.count()).where(Employer.jobs > 0)
                              .group_by(Employer.industry_by)).all())
    return {"pending": by.get(None, 0), "ai": by.get("ai", 0), "list": by.get("list", 0),
            "type": by.get("type", 0), "you": by.get("you", 0)}


@dataclass
class IndustryRun:
    read: int = 0
    failed: int = 0
    seconds: float = 0.0
    stopped: str | None = None
    errors: list[str] = field(default_factory=list)


def _posting(session: Session, employer: Employer) -> str:
    return session.scalar(
        select(Job.description).where(Job.employer_id == employer.id, Job.is_active.is_(True),
                                      Job.description.is_not(None))
        .order_by(func.length(Job.description).desc()).limit(1)) or ""


def read_industries(session: Session, limit: int | None = None, backend: LLMBackend | None = None,
                    on_progress: Callable[[int, int, Employer], None] | None = None,
                    should_stop: Callable[[], bool] | None = None) -> IndustryRun:
    backend = backend or get_backend()
    problem = backend.check()
    if problem:
        raise LLMUnavailable(problem)
    query = pending_query()
    if limit is not None:
        query = query.limit(max(0, limit))
    employers = session.scalars(query).all()
    run, started = IndustryRun(), time.monotonic()
    for done, employer in enumerate(employers, start=1):
        if should_stop and should_stop():
            run.stopped = "Stopped"
            break
        try:
            verdict = backend.structured(INDUSTRY_SYSTEM, industry_prompt(employer.name, _posting(session, employer)),
                                         IndustryVerdict)
        except LLMError as exc:
            run.failed += 1
            if len(run.errors) < 5:
                run.errors.append(f"{employer.name}: {exc}")
            if isinstance(exc, LLMUnavailable):
                run.stopped = str(exc)
                break
        else:
            if employer.industry_by is None:
                employer.industry, employer.industry_by = verdict.industry, "ai"
                update_job_industries(session, employer)
                session.commit()
            run.read += 1
        if on_progress:
            on_progress(done, len(employers), employer)
    run.seconds = time.monotonic() - started
    return run
