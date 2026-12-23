"""Pausing and removing monitored companies."""
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models import Company, Employer, Job, JobMark, JobMatch


def open_job_counts(session: Session) -> dict[int, int]:
    rows = session.execute(
        select(Job.company_id, func.count()).where(Job.is_active.is_(True)).group_by(Job.company_id)
    ).all()
    return dict(rows)


def set_active(session: Session, company_ids: list[int], active: bool) -> int:
    """Pause (active=False) or resume companies. Paused companies are skipped when fetching and their jobs are hidden,
    but nothing is deleted.
    """
    if not company_ids:
        return 0
    result = session.execute(update(Company).where(Company.id.in_(company_ids)).values(is_active=active))
    session.commit()
    return result.rowcount


def remove_companies(session: Session, company_ids: list[int]) -> dict:
    """Delete companies together with their stored jobs, scores and marks."""
    if not company_ids:
        return {"companies": 0, "jobs": 0}
    job_ids = select(Job.id).where(Job.company_id.in_(company_ids))
    session.execute(delete(JobMatch).where(JobMatch.job_id.in_(job_ids)))
    session.execute(delete(JobMark).where(JobMark.job_id.in_(job_ids)))
    jobs = session.execute(delete(Job).where(Job.company_id.in_(company_ids))).rowcount
    session.execute(update(Employer).where(Employer.company_id.in_(company_ids)).values(company_id=None))
    companies = session.execute(delete(Company).where(Company.id.in_(company_ids))).rowcount
    session.commit()
    return {"companies": companies, "jobs": jobs}
