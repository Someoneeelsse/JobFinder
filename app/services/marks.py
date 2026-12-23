"""Your own labels on jobs: saved, applied, dismissed."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MARK_STATUSES, JobMark, utcnow


def get_marks(session: Session, job_ids: list[int]) -> dict[int, str]:
    if not job_ids:
        return {}
    rows = session.execute(
        select(JobMark.job_id, JobMark.status).where(JobMark.user_id.is_(None), JobMark.job_id.in_(job_ids))
    ).all()
    return dict(rows)


def set_mark(session: Session, job_id: int, status: str | None) -> None:
    """Set a job's status, or clear it with None."""
    if status is not None and status not in MARK_STATUSES:
        raise ValueError(f"Unknown status {status!r}")
    mark = session.scalars(select(JobMark).where(JobMark.user_id.is_(None), JobMark.job_id == job_id)).first()
    if status is None:
        if mark is not None:
            session.delete(mark)
    elif mark is None:
        session.add(JobMark(job_id=job_id, status=status))
    else:
        mark.status = status
        mark.updated_at = utcnow()
    session.commit()
