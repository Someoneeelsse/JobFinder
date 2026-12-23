"""The same job listed more than once: on several sources (a company's own careers page and JustJoin.it), or once per
city (an employer posting "PHP Developer" for 33 towns).
"""
import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.boards import BOARD_PROVIDERS
from app.models import Company, Job

_GENDER = re.compile(r"\((?:[^)]{0,14})\)|\b(?:k/m(?:/n)?|m/k(?:/n)?|m/f(?:/d)?|f/m(?:/d)?|m/w/d)\b", re.I)


def title_key(title: str) -> str:
    """"Python Developer (k/m/n)" and "python developer" -> "python developer"."""
    return re.sub(r"[^\w]+", " ", _GENDER.sub(" ", (title or "").lower())).strip()


def _rank(provider: str) -> int:
    return BOARD_PROVIDERS.index(provider) + 1 if provider in BOARD_PROVIDERS else 0


def group_duplicates(session: Session, employer_key) -> int:
    """Point every duplicate at its group's representative; returns how many jobs changed. ``employer_key`` turns an
    employer name into its key (app/employers.py name_key).
    """
    rows = session.execute(
        select(Job.id, Job.title, Job.employer, Company.name, Company.provider, Job.countries, Job.first_seen_at,
               Job.duplicate_of).join(Company).where(Job.is_active.is_(True), Company.is_active.is_(True))
    ).all()
    groups: dict[tuple, list] = defaultdict(list)
    for job_id, title, employer, company, provider, countries, first_seen, current in rows:
        key = (employer_key(employer or company) or (employer or company).lower(), title_key(title), countries or "")
        groups[key].append((_rank(provider), first_seen.isoformat() if first_seen else "", job_id, current))
    changes: dict[int | None, list[int]] = defaultdict(list)
    for members in groups.values():
        members.sort()
        main = members[0][2]
        for _, _, job_id, current in members:
            wanted = None if job_id == main else main
            if current != wanted:
                changes[wanted].append(job_id)
    changed = 0
    for wanted, ids in changes.items():
        for start in range(0, len(ids), 900):
            session.query(Job).filter(Job.id.in_(ids[start:start + 900])).update(
                {Job.duplicate_of: wanted}, synchronize_session=False)
        changed += len(ids)
    return changed
