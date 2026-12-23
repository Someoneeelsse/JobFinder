from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base, Company, Job
from app.services.jobs import (
    UNKNOWN_COUNTRY, JobFilters, backfill_location_fields, country_counts, search_jobs,
)

NOW = datetime.now(timezone.utc)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        acme = Company(name="Acme", provider="greenhouse", board_id="acme")
        paused = Company(name="Sleepy", provider="lever", board_id="sleepy", is_active=False)
        s.add_all([acme, paused])
        s.flush()

        def job(ext, title, location, company=acme, active=True, days_old=0):
            return Job(company_id=company.id, external_id=ext, provider=company.provider, title=title,
                       url=f"https://x/{ext}", location=location, is_active=active,
                       first_seen_at=NOW - timedelta(days=days_old), last_seen_at=NOW)

        s.add_all([
            job("1", "Backend Engineer", "Berlin, Germany"),
            job("2", "Data Scientist", "Remote - USA", days_old=10),
            job("3", "Frontend Engineer", "Warsaw, Poland; Remote"),
            job("4", "Office Manager", "Hybrid"),
            job("5", "Closed Engineer", "Berlin, Germany", active=False),
            job("6", "Paused Engineer", "Berlin, Germany", company=paused),
        ])
        s.commit()
        assert backfill_location_fields(s) == 6
        assert backfill_location_fields(s) == 0
        yield s


def titles(session, **kw):
    jobs, total = search_jobs(session, JobFilters(**kw), limit=50)
    assert total == len(jobs)
    return sorted(j.title for j in jobs)


def test_only_open_jobs_of_active_companies(session):
    assert titles(session) == ["Backend Engineer", "Data Scientist", "Frontend Engineer", "Office Manager"]


def test_country_remote_text_and_date_filters(session):
    assert titles(session, countries=["DE"]) == ["Backend Engineer"]
    assert titles(session, countries=["DE", "PL"]) == ["Backend Engineer", "Frontend Engineer"]
    assert titles(session, countries=[UNKNOWN_COUNTRY]) == ["Office Manager"]
    assert titles(session, remote_only=True) == ["Data Scientist", "Frontend Engineer"]
    assert titles(session, text="engineer") == ["Backend Engineer", "Frontend Engineer"]
    assert titles(session, text="acme", countries=["US"]) == ["Data Scientist"]
    assert titles(session, posted_within_days=7) == ["Backend Engineer", "Frontend Engineer", "Office Manager"]


def test_country_counts_ignore_the_country_filter(session):
    counts = country_counts(session, JobFilters(countries=["DE"], remote_only=True))
    assert counts == {"US": 1, "PL": 1}
    assert country_counts(session, JobFilters())[UNKNOWN_COUNTRY] == 1


def test_pagination_and_sort(session):
    first, total = search_jobs(session, JobFilters(sort="Title A–Z"), limit=2, offset=0)
    second, _ = search_jobs(session, JobFilters(sort="Title A–Z"), limit=2, offset=2)
    assert total == 4
    assert [j.title for j in first + second] == ["Backend Engineer", "Data Scientist",
                                                 "Frontend Engineer", "Office Manager"]
