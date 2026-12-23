from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.connectors.base import BaseConnector
from app.models import Base, Company, Job
from app.schemas import JobDetails, JobListing
from app.services import ingestion
from app.services.ingestion import IngestionService

EXACT = datetime(2026, 11, 10, tzinfo=timezone.utc)
APPROX = datetime(2026, 11, 12, tzinfo=timezone.utc)


class FakeConnector(BaseConnector):
    supports_details = True
    listings: list = []
    detail_calls: list = []
    gone: set = set()

    def __init__(self):
        pass

    def close(self):
        pass

    def fetch_jobs(self, board_id):
        return list(self.listings)

    def fetch_details(self, board_id, external_id):
        FakeConnector.detail_calls.append(external_id)
        if external_id in self.gone:
            return None
        if external_id == "boom":
            raise RuntimeError("HTTP 500")
        return JobDetails(description=f"About {external_id}", location="Oslo; Remote",
                          employment_type="Full time", posted_at=EXACT)


def listing(external_id, **kw):
    return JobListing(external_id=external_id, title=f"Job {external_id}", url=f"https://x/{external_id}",
                      location="2 Locations", posted_at=APPROX, posted_at_approximate=True, **kw)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setitem(ingestion.CONNECTORS, "fake", FakeConnector)
    FakeConnector.listings, FakeConnector.detail_calls, FakeConnector.gone = [], [], set()
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = Company(name="Acme", provider="fake", board_id="acme")
        session.add(company)
        session.commit()
        yield session, company


def jobs_by_id(session):
    return {j.external_id: j for j in session.scalars(select(Job))}


def test_new_jobs_get_details_once_and_keep_them(env):
    session, company = env
    FakeConnector.listings = [listing("a"), listing("b")]
    result = IngestionService(session).fetch_company(company)
    assert result == {"new": 2, "updated": 0, "unchanged": 0, "closed": 0, "described": 2, "errors": [],
                      "more": False, "skipped": 0}
    job = jobs_by_id(session)["a"]
    assert job.description == "About a" and job.location == "Oslo; Remote"
    assert job.employment_type == "Full time" and job.posted_at.date() == EXACT.date()

    FakeConnector.detail_calls = []
    result = IngestionService(session).fetch_company(company)
    assert result["unchanged"] == 2 and result["updated"] == 0 and result["described"] == 0
    assert FakeConnector.detail_calls == []
    job = jobs_by_id(session)["a"]
    assert job.description == "About a" and job.location == "Oslo; Remote"
    assert job.posted_at.date() == EXACT.date()


def test_detail_limit_spreads_work_over_runs(env, monkeypatch):
    session, company = env
    monkeypatch.setattr(settings, "detail_fetch_limit", 2)
    FakeConnector.listings = [listing(str(i)) for i in range(5)]
    runs = [IngestionService(session).fetch_company(company) for _ in range(3)]
    assert [(r["described"], r["more"]) for r in runs] == [(2, True), (2, True), (1, False)]
    assert all(j.description for j in jobs_by_id(session).values())


@pytest.mark.parametrize("pending, slowed_down, more", [(0, False, False), (3, False, True), (3, True, False)])
def test_boards_with_pages_left_say_so_unless_asked_to_slow_down(env, monkeypatch, pending, slowed_down, more):
    session, company = env
    monkeypatch.setattr(FakeConnector, "pending_pages", pending)
    monkeypatch.setattr(FakeConnector, "slowed_down", slowed_down)
    FakeConnector.listings = [listing("a")]
    assert IngestionService(session).fetch_company(company)["more"] is more


def test_fetch_until_done_repeats_only_boards_with_more(monkeypatch, capsys):
    from app import cli
    calls = []

    class Service:
        def __init__(self, session):
            pass

        def fetch_all(self, company_ids=None, on_progress=None):
            calls.append(company_ids)
            more = {None: [1, 2], (1, 2): [2]}.get(tuple(company_ids) if company_ids else None, [])
            return {"new": 1, "updated": 0, "unchanged": 0, "closed": 0, "described": 5, "errors": [], "more": more}

    monkeypatch.setattr(cli, "IngestionService", Service)
    monkeypatch.setattr("app.employers.tag_employers", lambda s: {"employers": {"consultancy": 0, "agency": 0}})
    cli.fetch_all(None, rounds=10)
    assert calls == [None, [1, 2], [2]]
    assert "Total: 3 new" in capsys.readouterr().out

    calls.clear()
    cli.fetch_all(None, rounds=2)
    assert calls == [None, [1, 2]]
    assert "still have more to read" in capsys.readouterr().out


def test_detail_failures_and_removed_jobs(env):
    session, company = env
    FakeConnector.listings = [listing("ok"), listing("boom"), listing("gone")]
    FakeConnector.gone = {"gone"}
    result = IngestionService(session).fetch_company(company)
    assert result["new"] == 3 and result["described"] == 1
    assert len(result["errors"]) == 1 and "HTTP 500" in result["errors"][0]
    jobs = jobs_by_id(session)
    assert jobs["gone"].is_active is False
    assert jobs["boom"].description is None and jobs["boom"].is_active


def test_detail_fetch_disabled(env, monkeypatch):
    session, company = env
    monkeypatch.setattr(settings, "detail_fetch_limit", 0)
    FakeConnector.listings = [listing("a")]
    assert IngestionService(session).fetch_company(company)["described"] == 0
    assert FakeConnector.detail_calls == []


class PlainConnector(BaseConnector):
    """Like Greenhouse: descriptions come with the list, no detail fetching."""
    listings: list = []
    complete = True

    def __init__(self):
        self.last_fetch_complete = PlainConnector.complete

    def close(self):
        pass

    def fetch_jobs(self, board_id):
        return list(self.listings)


def plain(external_id, title=None, description="Build things"):
    return JobListing(external_id=external_id, title=title or f"Job {external_id}",
                      url=f"https://x/{external_id}", location="Oslo", description=description)


@pytest.fixture
def plain_env(monkeypatch):
    monkeypatch.setitem(ingestion.CONNECTORS, "plain", PlainConnector)
    PlainConnector.listings, PlainConnector.complete = [], True
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        company = Company(name="Plain", provider="plain", board_id="plain")
        session.add(company)
        session.commit()
        yield session, company


def test_unchanged_jobs_are_skipped_and_changes_detected(plain_env):
    session, company = plain_env
    PlainConnector.listings = [plain("a"), plain("b")]
    assert IngestionService(session).fetch_company(company)["new"] == 2

    PlainConnector.listings = [plain("a"), plain("b", title="Job b (Senior)")]
    result = IngestionService(session).fetch_company(company)
    assert (result["unchanged"], result["updated"], result["new"]) == (1, 1, 0)
    assert jobs_by_id(session)["b"].title == "Job b (Senior)"


def test_jobs_missing_from_list_are_closed_and_can_reopen(plain_env):
    session, company = plain_env
    PlainConnector.listings = [plain("a"), plain("b")]
    IngestionService(session).fetch_company(company)

    PlainConnector.listings = [plain("a")]
    assert IngestionService(session).fetch_company(company)["closed"] == 1
    assert jobs_by_id(session)["b"].is_active is False

    PlainConnector.listings = [plain("a"), plain("b")]
    result = IngestionService(session).fetch_company(company)
    assert result["updated"] == 1 and jobs_by_id(session)["b"].is_active is True


def test_partial_or_empty_list_does_not_close_jobs(plain_env):
    session, company = plain_env
    PlainConnector.listings = [plain("a"), plain("b")]
    IngestionService(session).fetch_company(company)

    PlainConnector.listings, PlainConnector.complete = [plain("a")], False
    assert IngestionService(session).fetch_company(company)["closed"] == 0

    PlainConnector.listings, PlainConnector.complete = [], True
    assert IngestionService(session).fetch_company(company)["closed"] == 0
    assert all(j.is_active for j in jobs_by_id(session).values())


def test_rate_limit_postpones_remaining_details(env, monkeypatch):
    from app.connectors.base import RateLimited
    session, company = env
    monkeypatch.setattr(FakeConnector, "max_workers", 1, raising=False)

    def limited(self, board_id, external_id):
        if external_id != "3":
            raise RateLimited("429")
        return JobDetails(description="About 3")

    monkeypatch.setattr(FakeConnector, "fetch_details", limited)
    FakeConnector.listings = [listing(str(i)) for i in range(4)]
    result = IngestionService(session).fetch_company(company)
    assert result["described"] == 1
    assert any("postponed" in e and "3 description" in e for e in result["errors"])


def test_fetch_all_runs_companies_in_parallel(tmp_path, monkeypatch):
    """Real file-based SQLite with threads, like the app."""
    import threading, time
    monkeypatch.setitem(ingestion.CONNECTORS, "plain", SlowConnector)
    SlowConnector.active = SlowConnector.peak = 0
    engine = create_engine(f"sqlite:///{tmp_path / 'jobs.db'}", connect_args={"check_same_thread": False, "timeout": 30})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        session.add_all([Company(name=f"C{i}", provider="plain", board_id=f"c{i}") for i in range(6)])
        session.commit()
        seen = []
        totals = IngestionService(session, factory).fetch_all(on_progress=lambda d, t, n, r: seen.append((d, t)))
        assert totals["new"] == 6 * 25 and totals["errors"] == [] and totals["companies"] == 6
        assert sorted(seen) == [(i, 6) for i in range(1, 7)]
        assert SlowConnector.peak > 1
        assert session.query(Job).count() == 150


class SlowConnector(BaseConnector):
    import threading as _t
    lock = _t.Lock()
    active = peak = 0

    def __init__(self):
        pass

    def close(self):
        pass

    def fetch_jobs(self, board_id):
        import time
        with SlowConnector.lock:
            SlowConnector.active += 1
            SlowConnector.peak = max(SlowConnector.peak, SlowConnector.active)
        time.sleep(0.2)
        with SlowConnector.lock:
            SlowConnector.active -= 1
        return [plain(f"{board_id}-{i}") for i in range(25)]


def test_schema_upgrade_adds_new_columns(tmp_path):
    from sqlalchemy import inspect, text
    from app.database import add_missing_columns
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE jobs DROP COLUMN content_hash"))
    assert add_missing_columns(engine) == ["jobs.content_hash"]
    assert "content_hash" in {c["name"] for c in inspect(engine).get_columns("jobs")}
    assert add_missing_columns(engine) == []


def test_group_errors_folds_identical_messages():
    from app.services.ingestion import group_errors
    errors = [
        {"company": "NVIDIA", "errors": ["Workday paused until 15:00: it rate-limited us"]},
        {"company": "Intel", "errors": ["Workday paused until 15:00: it rate-limited us"]},
        {"company": "Netflix", "errors": ["Rate-limited by eightfold; 12 description(s) postponed to the next run"]},
        {"company": "Allegro", "errors": ["Rate-limited by eightfold; 3 description(s) postponed to the next run"]},
        {"company": "Acme", "errors": ["Unsupported provider: x"]},
    ]
    groups = group_errors(errors)
    assert groups[0] == ("Rate-limited by eightfold; some description(s) postponed to the next run", ["Netflix", "Allegro"]) \
        or groups[0][1] == ["NVIDIA", "Intel"]
    assert dict(groups)["Workday paused until 15:00: it rate-limited us"] == ["NVIDIA", "Intel"]
    assert len(groups) == 3
