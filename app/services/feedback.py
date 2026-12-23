"""How well do the AI scores agree with your own marks?"""
from dataclasses import asdict, dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company, Job, JobMark, JobMatch
from app.services.matching import current_scores
from app.services.profile import get_profile_row

WANTED = ("saved", "applied", "interview", "offer", "rejected")
GOOD = 70
MIN_PAIRS = 3


@dataclass
class Miss:
    job_id: int
    title: str
    company: str
    mark: str
    score: int


@dataclass
class MarkAgreement:
    wanted: int = 0
    wanted_good: int = 0
    dismissed: int = 0
    dismissed_good: int = 0
    unscored: int = 0
    agreement: float | None = None
    misses: list[Miss] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def agreement(wanted: list[int], dismissed: list[int]) -> float | None:
    """Share of (wanted, dismissed) pairs where the wanted job scored higher; ties count half."""
    if not wanted or not dismissed:
        return None
    wins = sum(1.0 if w > d else 0.5 if w == d else 0.0 for w in wanted for d in dismissed)
    return wins / (len(wanted) * len(dismissed))


def mark_agreement(session: Session, misses: int = 5) -> MarkAgreement:
    row = get_profile_row(session)
    result = MarkAgreement()
    marks = session.execute(
        select(JobMark.job_id, JobMark.status, Job.title, Company.name)
        .join(Job, Job.id == JobMark.job_id).join(Company, Company.id == Job.company_id)
        .where(JobMark.user_id.is_(None))
    ).all()
    if row is None or not marks:
        result.unscored = len(marks)
        return result
    scores = dict(session.execute(
        select(JobMatch.job_id, JobMatch.score).where(
            current_scores(row), JobMatch.job_id.in_([m.job_id for m in marks]))
    ).all())

    wanted, dismissed, wrong = [], [], []
    for job_id, status, title, company in marks:
        score = scores.get(job_id)
        if score is None:
            result.unscored += 1
            continue
        if status in WANTED:
            wanted.append(score)
            if score < GOOD:
                wrong.append((GOOD - score, Miss(job_id, title, company, status, score)))
        else:
            dismissed.append(score)
            if score >= GOOD:
                wrong.append((score - GOOD + 1, Miss(job_id, title, company, status, score)))

    result.wanted, result.dismissed = len(wanted), len(dismissed)
    result.wanted_good = sum(s >= GOOD for s in wanted)
    result.dismissed_good = sum(s >= GOOD for s in dismissed)
    if len(wanted) >= MIN_PAIRS and len(dismissed) >= MIN_PAIRS:
        result.agreement = agreement(wanted, dismissed)
    result.misses = [m for _, m in sorted(wrong, key=lambda x: -x[0])[:misses]]
    return result
