"""Employer discovery and coverage (app/services/discovery.py, app/services/coverage.py)."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import importer
from app.models import Base, Company, Job
from app.services import discovery
from app.services.coverage import cities_in, city_name, coverage
from app.services.jobs import backfill_location_fields

NOW = datetime.now(timezone.utc)


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        board = Company(name="JustJoin.it", provider="justjoin", board_id="java")
        allegro = Company(name="Allegro", provider="allegro", board_id="allegro")
        s.add_all([board, allegro])
        s.flush()

        def job(ext, company, employer=None, location="Warsaw, Poland", field="software"):
            return Job(company_id=company.id, external_id=ext, provider=company.provider, title="Engineer",
                       url=f"https://x/{ext}", location=location, employer=employer, job_field=field,
                       content_hash=ext, first_seen_at=NOW, last_seen_at=NOW)

        s.add_all([
            job("1", board, "Allegro sp. z o.o."), job("2", board, "Acme Software"), job("3", board, "Acme software"),
            job("4", board, "Globex", "Kraków, Poland"), job("5", allegro, None, "Warszawa, Polska"),
            job("6", allegro, None, "Berlin, Germany"), job("7", allegro, None, "Warsaw, Poland", field="sales"),
        ])
        s.commit()
        backfill_location_fields(s)
        yield s


def test_employer_names_are_merged_and_followed_ones_skipped(session):
    assert discovery.name_key("Allegro sp. z o.o.") == discovery.name_key("allegro") == "allegro"
    assert discovery.board_employers(session) == [("Acme Software", 2), ("Allegro sp. z o.o.", 1), ("Globex", 1)]
    assert discovery.candidates(session) == [("Acme Software", 2), ("Globex", 1)]


def test_discover_then_follow(session, monkeypatch):
    def fake_detect(entries, name, refresh=False, on_progress=None, **_):
        assert all(e.url == "" for e in entries)
        results = {e.name.lower(): importer.ImportResult(name=e.name, url="") for e in entries}
        if "acme software" in results:
            results["acme software"].provider, results["acme software"].board_id = "greenhouse", "acme"
            results["acme software"].job_count = 12
            earlier = {r.name.lower(): r for r in importer.load_checked(name)}
            importer._save(importer.import_files(name)[0], {**earlier, **results})
        return list(results.values())

    monkeypatch.setattr(discovery, "detect_entries", fake_detect)
    assert len(discovery.discover(session)) == 2
    state = discovery.status(session)
    assert (state["employers"], state["checked"], state["not_found"], state["to_check"]) == (3, 2, 1, 0)
    assert state["found"] == [{"name": "Acme Software", "provider": "greenhouse", "board_id": "acme", "open_jobs": 12,
                               "board_jobs": 2, "confirmed": True, "followed": False}]
    assert discovery.discover(session) == []

    assert discovery.follow(session, ["Acme Software"])["added"] == ["Acme Software"]
    acme = session.scalar(select(Company).where(Company.board_id == "acme"))
    assert (acme.provider, acme.source, acme.notes) == ("greenhouse", discovery.SOURCE, None)
    assert discovery.status(session)["found"][0]["followed"] is True


def test_city_names():
    assert city_name("Warszawa") == city_name("warsaw") == "Warsaw"
    assert [city_name(x) for x in ("Poland", "Remote", "CA", "Remote (US only)")] == [None] * 4
    assert cities_in("US, MA, Wilmington", "US") == ["Wilmington"]
    assert cities_in("Warsaw/Cracow, Poland", "PL") == ["Warsaw", "Kraków"]
    assert cities_in("GB-London", "GB") == ["London"]
    assert cities_in("Berlin, Germany; Warsaw, Poland", "PL") == ["Warsaw"]


def test_coverage_counts_it_jobs_by_country_and_city(session):
    result = coverage(session)
    by_code = {c["code"]: c for c in result["countries"]}
    assert result["total"] == 6
    assert (by_code["PL"]["jobs"], by_code["PL"]["companies"], by_code["PL"]["from_boards"]) == (5, 2, 4)
    assert by_code["PL"]["cities"] == [{"name": "Warsaw", "jobs": 4}, {"name": "Kraków", "jobs": 1}]
    assert coverage(session, it_only=False)["total"] == 7
