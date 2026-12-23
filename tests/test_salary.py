"""Salaries as PLN per month and expected salary in matching (app/salary.py)."""
from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.employers import tag_employers
from app.models import Base, Company, Job, JobFactsRow, JobMatch
from app.salary import monthly_salary, salary_points
from app.schemas import CandidateProfile, JobFacts
from app.services.facts import FACTS_VERSION
from app.services.jobs import JobFilters, salary_counts, search_jobs
from app.services.matching import rematch
from app.services.profile import get_profile_row, profile_hash, save_profile

NOW = datetime.now(timezone.utc)


def test_monthly_salary():
    assert monthly_salary("22,700–25,200 PLN/month") == (22700, 25200)
    assert monthly_salary("22,700–25,200 PLN/month", "b2b") == (18160, 20160)
    assert monthly_salary("150–180 PLN/hour") == (20160, 24192)
    assert monthly_salary("252,000 PLN/year") == (21000, 21000)
    assert monthly_salary("5,000 EUR/month") == (21250, 21250)
    assert monthly_salary("0–4,900 PLN/month") == (4900, 4900)
    assert monthly_salary("100–125 PLN/month") == (13440, 16800)
    assert monthly_salary("128,800–239,200 PLN/month") == (10733, 19933)
    assert monthly_salary("700–800 EUR/day", "b2b") == (49980, 57120)
    assert monthly_salary("3,500–4,500 PLN/month", "b2b") == (2800, 3600)
    assert monthly_salary("2 PLN/month") is None
    assert monthly_salary("1,000 XYZ/month") is None and monthly_salary(None) is None
    assert monthly_salary("Competitive salary") is None


def test_salary_points():
    assert salary_points(15000, 18000, 20000)[0] == -15
    assert "below your 20,000" in salary_points(15000, 18000, 20000)[2]
    assert salary_points(18000, 24000, 20000) == (0, "Pays up to 24,000 PLN/month", "")
    assert salary_points(21000, 24000, 20000)[0] == 5
    assert salary_points(None, None, 20000) == (0, "", "")
    assert salary_points(15000, 18000, None) == (0, "", "")


def facts():
    return JobFacts(work_kind="engineering", specialty="backend", seniority="mid", must_have_skills=["Python"],
                    remote="onsite", summary="Backend work")


def test_matching_filter_and_sort():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        board = Company(name="JustJoin.it", provider="justjoin", board_id="all")
        s.add(board)
        s.flush()
        pay = {"1": "12,000–16,000 PLN/month", "2": "18,000–26,000 PLN/month", "3": "24,000–30,000 PLN/month", "4": None}
        for ext, salary in pay.items():
            job = Job(company_id=board.id, external_id=ext, provider="justjoin", title=f"Python Developer {ext}",
                      url=f"u{ext}", employer="Acme", description="Python", salary=salary, location="Warsaw, Poland",
                      countries="PL", first_seen_at=NOW, last_seen_at=NOW, content_hash=f"h{ext}")
            s.add(job)
            s.flush()
            s.add(JobFactsRow(job_id=job.id, data=facts().model_dump_json(), model="fake", job_hash=f"h{ext}",
                              version=FACTS_VERSION))
        s.commit()
        tag_employers(s)
        profile = CandidateProfile(headline="Python dev", core_skills=["Python"], seniority="mid",
                                   preferred_countries=["PL"])
        row = save_profile(s, profile)
        rematch(s)
        before = dict(s.execute(select(Job.external_id, JobMatch.score).join(JobMatch)).all())

        salaried = profile.model_copy(update={"expected_salary": 20000})
        assert profile_hash(salaried) == profile_hash(profile)
        save_profile(s, salaried)
        rematch(s, force=True)
        after = dict(s.execute(select(Job.external_id, JobMatch.score).join(JobMatch)).all())
        assert after["1"] == before["1"] - 15 and after["2"] == before["2"] and after["3"] == before["3"] + 5
        assert after["4"] == before["4"]
        concerns = s.scalar(select(JobMatch.concerns).join(Job).where(Job.external_id == "1"))
        assert "Pays at most 16,000 PLN/month, below your 20,000" in concerns

        jobs, total = search_jobs(s, JobFilters(min_salary=20000))
        assert {j.external_id for j in jobs} == {"2", "3"}
        jobs, _ = search_jobs(s, JobFilters(sort="Salary"))
        assert [j.external_id for j in jobs] == ["3", "2", "1", "4"]
        assert salary_counts(s, JobFilters(), 20000) == {"expected": 20000, "stated": 3, "pays": 2}
        assert get_profile_row(s).profile_hash == row.profile_hash
