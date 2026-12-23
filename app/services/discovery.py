"""Employer discovery: the employers seen on job boards you follow (e.g. JustJoin.it) are leads. For each one not
followed yet, find its own job system by name (Greenhouse, Lever, Ashby, Teamtailor, Recruitee, …) with the same
checks as a company list (app/importer.py), so you can follow it directly: direct apply links, full descriptions,
and its jobs in other countries too.
"""
import re
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.connectors.boards import BOARD_PROVIDERS
from app.importer import ImportResult, ListEntry, add_found, detect_entries, load_checked
from app.models import Company, Job

CHECKED = "discovered-employers"
SOURCE = "Found on a job board"
_SUFFIX = re.compile(r"\b(sp\.? ?z\.? ?o\.? ?o\.?|s\.?a\.?|gmbh|ltd|llc|inc|plc|b\.?v\.?|ag|s\.?r\.?l\.?|"
                     r"poland|polska|group|grupa)\b\.?", re.I)


def clean_name(name: str) -> str:
    """The name without its company-type ending: "Antal Sp. z o.o." -> "Antal"."""
    return re.sub(r"\s+", " ", _SUFFIX.sub("", name)).strip(" ,.-") or name


def name_key(name: str) -> str:
    """"Allegro sp. z o.o." and "allegro" -> "allegro"."""
    return re.sub(r"[^a-z0-9]", "", _SUFFIX.sub("", name.lower()))


def board_employers(session: Session) -> list[tuple[str, int]]:
    """(employer, open jobs) on the job boards you follow, most jobs first."""
    rows = session.execute(
        select(Job.employer, func.count()).join(Company)
        .where(Company.provider.in_(BOARD_PROVIDERS), Company.is_active.is_(True), Job.is_active.is_(True),
               Job.employer.is_not(None), Job.employer != "")
        .group_by(Job.employer).order_by(func.count().desc(), Job.employer)
    ).all()
    merged: dict[str, list] = {}
    for employer, jobs in rows:
        key = name_key(employer)
        if key:
            merged.setdefault(key, [employer, 0])[1] += jobs
    return sorted(((name, jobs) for name, jobs in merged.values()), key=lambda r: -r[1])


def followed_keys(session: Session) -> set[str]:
    return {name_key(n) for n in session.scalars(select(Company.name))}


def candidates(session: Session) -> list[tuple[str, int]]:
    """Employers on job boards that you don't follow directly yet."""
    followed = followed_keys(session)
    return [(name, jobs) for name, jobs in board_employers(session) if name_key(name) not in followed]


def discover(session: Session, limit: int = 200, refresh: bool = False,
             on_progress: Callable[[int, int, ImportResult], None] | None = None) -> list[ImportResult]:
    """Look for the job systems of up to ``limit`` employers not checked before, most jobs first."""
    checked = {name_key(r.name) for r in load_checked(CHECKED)} if not refresh else set()
    todo = [(name, jobs) for name, jobs in candidates(session) if name_key(name) not in checked][:limit]
    entries = [ListEntry(name=clean_name(name), url="", notes=f"{jobs} open jobs on job boards") for name, jobs in todo]
    session.commit()
    return detect_entries(entries, CHECKED, refresh=refresh, on_progress=on_progress)


def status(session: Session) -> dict:
    """What discovery knows: employers still to check, and what earlier runs found."""
    board_jobs = dict(board_employers(session))
    followed = followed_keys(session)
    waiting = [name for name in board_jobs if name_key(name) not in followed]
    results = load_checked(CHECKED)
    checked = {name_key(r.name) for r in results}
    found = []
    for r in results:
        if not r.found:
            continue
        jobs = next((n for name, n in board_jobs.items() if name_key(name) == name_key(r.name)), 0)
        found.append({
            "name": r.name, "provider": r.provider, "board_id": r.board_id, "open_jobs": r.job_count,
            "board_jobs": jobs, "confirmed": r.verified, "followed": name_key(r.name) in followed,
        })
    found.sort(key=lambda f: (f["followed"], not f["confirmed"], -f["board_jobs"], -f["open_jobs"]))
    return {
        "boards": sorted(set(session.scalars(select(Company.name).where(Company.provider.in_(BOARD_PROVIDERS))))),
        "employers": len(board_jobs),
        "to_check": sum(1 for name in waiting if name_key(name) not in checked),
        "checked": len(results),
        "not_found": sum(1 for r in results if not r.found),
        "found": found,
    }


def follow(session: Session, names: list[str]) -> dict:
    """Follow the found job systems of these employers (confirmed or not: you chose them)."""
    wanted = {name_key(n) for n in names}
    picked = [r for r in load_checked(CHECKED) if r.found and name_key(r.name) in wanted]
    for r in picked:
        r.notes = ""
    return add_found(session, picked, source=SOURCE, include_unverified=True)
