"""Numbers that only change when the data does, cached by a cheap "data version"."""
import threading
from collections import OrderedDict
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Company, Employer, Job, JobMark, JobMatch, Profile


def data_version(session: Session) -> tuple:
    return (
        tuple(session.execute(select(func.count(), func.max(Company.last_fetched_at), func.max(Company.id))
                              .where(Company.is_active.is_(True))).one()),
        tuple(session.execute(select(func.count(), func.max(JobMatch.scored_at))).one()),
        tuple(session.execute(select(func.count(), func.max(JobMark.updated_at))).one()),
        session.scalar(select(func.max(Profile.profile_hash))),
        session.scalar(select(func.count(Job.employer_type))),
        session.scalar(select(func.count(Job.contract))),
        session.scalar(select(func.count(Job.industry))),
        session.scalar(select(func.max(Employer.updated_at))),
    )


class VersionedCache:
    """A small LRU cache whose keys include the data version."""

    def __init__(self, size: int = 64):
        self._items: OrderedDict = OrderedDict()
        self._size = size
        self._lock = threading.Lock()

    def get(self, key: Any, compute: Callable[[], Any]) -> Any:
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
        value = compute()
        with self._lock:
            self._items[key] = value
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return value

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


cache = VersionedCache()
