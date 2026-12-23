"""The same job on several sources or cities (app/duplicates.py)."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.duplicates import title_key
from app.employers import tag_employers
from app.models import Base, Company, Job
from app.services.jobs import JobFilters, backfill_location_fields, search_jobs

NOW = datetime.now(timezone.utc)


def test_title_key():
    assert title_key("Python Developer (k/m/n)") == title_key("python developer") == "python developer"
    assert title_key("Senior Python Developer") != title_key("Python Developer")


def test_one_job_per_group_own_site_first():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        own = Company(name="HelloFresh", provider="greenhouse", board_id="hellofresh")
        board = Company(name="JustJoin.it", provider="justjoin", board_id="all")
        session.add_all([own, board])
        session.flush()

        def job(ext, company, title, location, employer=None, days=0):
            return Job(company_id=company.id, external_id=ext, provider=company.provider, title=title, url=ext,
                       employer=employer, location=location, first_seen_at=NOW - timedelta(days=days), last_seen_at=NOW)

        session.add_all([
            job("own", own, "Senior Backend Engineer", "Warsaw, Poland"),
            job("board", board, "Senior Backend Engineer (k/m/n)", "Warszawa, Poland", employer="HelloFresh", days=3),
            job("city1", board, "PHP Developer", "Gdańsk, Poland", employer="Teamquest", days=1),
            job("city2", board, "PHP Developer", "Bytom, Poland", employer="Teamquest"),
            job("berlin", own, "Senior Backend Engineer", "Berlin, Germany"),
        ])
        session.commit()
        backfill_location_fields(session)

        assert tag_employers(session)["duplicates"] == 2
        main = dict(session.execute(select(Job.external_id, Job.duplicate_of)).all())
        ids = dict(session.execute(select(Job.external_id, Job.id)).all())
        assert main["board"] == ids["own"]
        assert main["city2"] == ids["city1"] and main["city1"] is None
        assert main["berlin"] is None
        shown = sorted(j.external_id for j in search_jobs(session, JobFilters(), 20)[0])
        assert shown == ["berlin", "city1", "own"]
        assert tag_employers(session)["duplicates"] == 0
