from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import settings
from app.llm import LLMError, LLMUnavailable
from app.models import Base, Company, Job, JobFactsRow, JobMatch
from app.schemas import CandidateProfile, JobChecks, JobFacts
from app.services.companies import remove_companies
from app.services.jobs import JobFilters, backfill_location_fields, get_matches, search_jobs
from app.services.marks import get_marks, set_mark
from app.services.facts import MAX_FACT_FAILURES
from app.services.matching import candidate_query, match_stats, rematch, score_pending, verdict_for
from app.services.profile import extract_profile, load_profile, get_profile_row, save_profile

NOW = datetime.now(timezone.utc)


class FakeBackend:
    name = "fake:model"

    def __init__(self, scores=None, fail=(), unavailable_after=None, problem=None):
        self.scores = scores or {}
        self.fail = set(fail)
        self.unavailable_after = unavailable_after
        self.problem = problem
        self.calls = []

    def check(self):
        return self.problem

    def structured(self, system, user, schema):
        self.calls.append((system, user))
        if schema is not JobFacts:
            return schema(core_skills=["Python"]) if "core_skills" in schema.model_fields else schema()
        title = user.splitlines()[0].removeprefix("Job title: ")
        if self.unavailable_after is not None and len(self.calls) > self.unavailable_after:
            raise LLMUnavailable("Ollama isn't running")
        if title in self.fail:
            raise LLMError("bad output")
        score = self.scores.get(title, 40)
        return facts_for(score).model_copy(update={"summary": f"About {title}"})


def facts_for(score: int) -> JobFacts:
    """A job's facts that, matched to the test profiles (which know Python), score roughly this."""
    base = dict(work_kind="engineering", specialty="backend", seniority="mid", allowed_regions=["PL"])
    if score >= 85:
        return JobFacts(**base, must_have_skills=["Python", "Python 3", "Py"])
    if score >= 70:
        return JobFacts(**base)
    if score >= 50:
        return JobFacts(**{**base, "specialty": "mobile"}, must_have_skills=["Python"])
    return JobFacts(**{**base, "work_kind": "adjacent"}, must_have_skills=["Haskell"])


def checks_for(score: int) -> JobChecks:
    """Model answers that the scoring rules turn into roughly this score."""
    if score >= 85:
        return JobChecks(role_match="yes", seniority_required="mid", skills_match="strong", location_ok="yes",
                         reasons="Fits")
    if score >= 70:
        return JobChecks(role_match="yes", seniority_required="mid", skills_match="partial", location_ok="yes",
                         reasons="Fits")
    if score >= 50:
        return JobChecks(role_match="partly", seniority_required="mid", skills_match="strong", location_ok="yes",
                         reasons="Partly")
    return JobChecks(role_match="partly", seniority_required="mid", skills_match="weak", location_ok="yes",
                     reasons="Weak")


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        acme = Company(name="Acme", provider="greenhouse", board_id="acme")
        paused = Company(name="Sleepy", provider="lever", board_id="sleepy", is_active=False)
        s.add_all([acme, paused])
        s.flush()

        def job(ext, title, location, company=acme, active=True, description="Build things in Python.", days=0):
            return Job(company_id=company.id, external_id=ext, provider=company.provider, title=title,
                       url=f"https://x/{ext}", location=location, is_active=active, description=description,
                       content_hash=f"h{ext}", first_seen_at=NOW - timedelta(days=days), last_seen_at=NOW)

        s.add_all([
            job("1", "Backend Engineer", "Warsaw, Poland"),
            job("2", "Data Engineer", "Remote", days=1),
            job("3", "Frontend Engineer", "Berlin, Germany", days=2),
            job("4", "Sales Manager", "Krakow, Poland", days=3),
            job("5", "Python Developer", "Remote - USA", days=4),
            job("6", "No Description Engineer", "Warsaw, Poland", description=None),
            job("7", "Closed Engineer", "Warsaw, Poland", active=False),
            job("8", "Paused Engineer", "Warsaw, Poland", company=paused),
        ])
        s.commit()
        backfill_location_fields(s)
        save_profile(s, CandidateProfile(headline="Python dev", preferred_countries=["PL"], core_skills=["Python"],
                                         roles_to_avoid=["Sales"]))
        yield s


def candidate_titles(session, **changes):
    profile = load_profile(get_profile_row(session)).model_copy(update=changes)
    return sorted(j.title for j in session.scalars(candidate_query(profile)))


def test_prefilter_by_country_remote_title_and_description(session):
    assert candidate_titles(session) == ["Backend Engineer", "Data Engineer"]
    assert candidate_titles(session, roles_to_avoid=[]) == ["Backend Engineer", "Data Engineer", "Sales Manager"]
    assert candidate_titles(session, remote="remote_only") == ["Data Engineer"]
    assert candidate_titles(session, preferred_countries=[]) == [
        "Backend Engineer", "Data Engineer", "Frontend Engineer", "Python Developer"]
    assert candidate_titles(session, open_to_relocation=True) == candidate_titles(session)


def test_prefilter_by_field_of_work(session):
    from app.services.jobs import backfill_job_fields

    assert backfill_job_fields(session) == 8
    assert backfill_job_fields(session) == 0
    assert candidate_titles(session, job_fields=["software"]) == ["Backend Engineer"]
    assert candidate_titles(session, job_fields=["software", "data"]) == ["Backend Engineer", "Data Engineer"]
    assert candidate_titles(session, job_fields=[]) == ["Backend Engineer", "Data Engineer"]
    job = session.scalar(select(Job).where(Job.title == "Data Engineer"))
    job.job_field = "other"
    session.commit()
    assert candidate_titles(session, job_fields=["software"]) == ["Backend Engineer", "Data Engineer"]

    jobs, _ = search_jobs(session, JobFilters(fields=["software"]), limit=50)
    assert sorted(j.title for j in jobs) == ["Backend Engineer", "Frontend Engineer", "No Description Engineer",
                                             "Python Developer"]


def test_dismissed_jobs_are_not_candidates(session):
    backend_job = session.scalar(select(Job).where(Job.title == "Backend Engineer"))
    set_mark(session, backend_job.id, "dismissed")
    assert candidate_titles(session) == ["Data Engineer"]
    set_mark(session, backend_job.id, None)
    assert candidate_titles(session) == ["Backend Engineer", "Data Engineer"]


def test_score_then_only_changed_jobs_are_rescored(session):
    backend = FakeBackend(scores={"Backend Engineer": 90, "Data Engineer": 60})
    run = score_pending(session, backend=backend)
    assert (run.scored, run.failed, run.stopped) == (2, 0, None)
    matches = {m.job.title: m for m in session.scalars(select(JobMatch))}
    assert matches["Backend Engineer"].score == 91 and matches["Backend Engineer"].verdict == "strong"
    assert matches["Data Engineer"].verdict == "maybe"
    assert matches["Backend Engineer"].model == "fake:model · facts-6"
    assert "Python dev" not in backend.calls[0][0]
    assert match_stats(session).pending == 0

    assert score_pending(session, backend=backend).scored == 0

    old = session.scalar(select(JobMatch).join(Job).where(Job.title == "Backend Engineer"))
    old.model, old.score = "fake:model", 1
    session.commit()
    calls = len(backend.calls)
    assert rematch(session) == 1 and len(backend.calls) == calls
    assert session.get(JobMatch, old.id).score == 91

    job = session.scalar(select(Job).where(Job.title == "Data Engineer"))
    job.content_hash = "changed"
    session.commit()
    assert score_pending(session, backend=backend).scored == 1
    assert len(session.scalars(select(JobMatch)).all()) == 2

    profile = load_profile(get_profile_row(session))
    save_profile(session, profile.model_copy(update={"core_skills": []}))
    assert match_stats(session).pending == 0
    assert rematch(session) == 2
    backend_match = session.scalar(select(JobMatch).join(Job).where(Job.title == "Backend Engineer"))
    assert backend_match.score == 59 and backend_match.concerns == (
        "Built on a language/platform you don't list · Missing: Python, Python 3, Py")


def test_failures_are_stored_and_retried(session):
    run = score_pending(session, backend=FakeBackend(fail={"Data Engineer"}))
    assert (run.scored, run.failed) == (1, 1)
    failed = session.scalar(select(JobFactsRow).where(JobFactsRow.data.is_(None)))
    assert failed.error == "bad output"
    assert match_stats(session).pending == 1
    assert score_pending(session, backend=FakeBackend()).scored == 1
    assert session.scalar(select(JobFactsRow).where(JobFactsRow.data.is_(None))) is None
    assert len(session.scalars(select(JobMatch)).all()) == 2


def test_job_is_given_up_after_repeated_failures_until_it_changes(session):
    failing = FakeBackend(fail={"Data Engineer"})
    for attempt in range(1, MAX_FACT_FAILURES + 1):
        run = score_pending(session, backend=failing)
        assert run.failed == 1 and run.given_up == (1 if attempt == MAX_FACT_FAILURES else 0)
    row = session.scalar(select(JobFactsRow).where(JobFactsRow.data.is_(None)))
    assert row.failures == MAX_FACT_FAILURES
    assert match_stats(session).pending == 0
    assert score_pending(session, backend=failing).failed == 0

    job = session.scalar(select(Job).where(Job.title == "Data Engineer"))
    job.content_hash = "changed"
    session.commit()
    assert match_stats(session).pending == 1
    assert score_pending(session, backend=FakeBackend()).scored == 1
    assert session.get(JobFactsRow, job.id).failures is None


def test_ollama_being_down_doesnt_count_as_a_failure(session):
    score_pending(session, backend=FakeBackend(unavailable_after=0))
    assert all(not row.failures for row in session.scalars(select(JobFactsRow)))


def test_run_stops_when_backend_goes_away(session):
    run = score_pending(session, backend=FakeBackend(unavailable_after=1))
    assert run.scored == 1
    assert run.stopped == "Ollama isn't running"
    with pytest.raises(LLMUnavailable):
        score_pending(session, backend=FakeBackend(problem="Ollama isn't running"))


def test_limit(session):
    assert score_pending(session, backend=FakeBackend(), limit=1).scored == 1
    assert match_stats(session).pending == 1


def test_read_only_direct_employers_or_only_consultancies(session):
    data = session.scalar(select(Job).where(Job.title == "Data Engineer"))
    data.employer_type = "agency"
    session.commit()
    assert match_stats(session).pending_by_employer == {"direct": 1, "consultancy": 1}

    run = score_pending(session, backend=FakeBackend(), who="direct")
    assert run.scored == 1
    assert match_stats(session).pending_by_employer == {"direct": 0, "consultancy": 1}
    assert score_pending(session, backend=FakeBackend(), who="consultancy").scored == 1
    assert match_stats(session).pending == 0


def test_verdict_bands():
    assert [verdict_for(s) for s in (95, 85, 84, 70, 69, 50, 49, 0)] == [
        "strong", "strong", "good", "good", "maybe", "maybe", "poor", "poor"]


def test_job_search_by_score_and_status(session):
    score_pending(session, backend=FakeBackend(scores={"Backend Engineer": 90, "Data Engineer": 60}))
    pid = get_profile_row(session).id

    def titles(**kw):
        jobs, total = search_jobs(session, JobFilters(profile_id=pid, **kw), limit=50)
        assert total == len(jobs)
        return [j.title for j in jobs]

    best = titles(sort="Best match")
    assert best[:2] == ["Backend Engineer", "Data Engineer"]
    assert len(best) == 6
    assert titles(min_score=70) == ["Backend Engineer"]

    backend_job = session.scalar(select(Job).where(Job.title == "Backend Engineer"))
    set_mark(session, backend_job.id, "saved")
    assert titles(status="saved") == ["Backend Engineer"]
    set_mark(session, backend_job.id, "dismissed")
    assert "Backend Engineer" not in titles()
    assert titles(status="dismissed") == ["Backend Engineer"]
    assert get_marks(session, [backend_job.id]) == {backend_job.id: "dismissed"}
    assert set(get_matches(session, pid, [backend_job.id])) == {backend_job.id}

    jobs, _ = search_jobs(session, JobFilters(sort="Best match"), limit=50)
    assert len(jobs) == 5


def test_extract_and_remove_company_cleans_up(session):
    profile = extract_profile("Jane Doe\n\n\n\nPython developer", backend=FakeBackend())
    assert profile.core_skills == ["Python"]
    score_pending(session, backend=FakeBackend())
    acme = session.scalar(select(Company).where(Company.name == "Acme"))
    set_mark(session, session.scalar(select(Job.id).where(Job.title == "Frontend Engineer")), "saved")
    remove_companies(session, [acme.id])
    assert session.scalars(select(JobMatch)).all() == []
    assert get_marks(session, list(range(1, 10))) == {}


def test_score_rules():
    from app.services.matching import score_from_checks, title_level

    me = CandidateProfile(seniority="mid")

    def score(title="", field="software", **checks):
        base = {"role_match": "yes", "seniority_required": "mid", "skills_match": "strong", "location_ok": "yes"}
        return score_from_checks(JobChecks(**{**base, **checks}), me, title, field)

    assert score()[0] == 86 and score(skills_match="partial")[0] == 74
    assert score(seniority_required="senior")[0] == 74
    assert score(seniority_required="staff")[0] == 51
    assert score("Staff Software Engineer", seniority_required="senior")[0] == 51
    s, concerns = score("Senior Engineering Manager")
    assert s == 15 and "people-management" in concerns
    s, concerns = score(location_ok="no")
    assert s == 20 and "Location" in concerns
    assert score(language_ok=False)[0] == 15
    assert score(dealbreaker="Gambling")[0] == 10
    assert score(role_match="no", field="software")[0] == 57
    assert score(role_match="no", field="sales")[0] == 20
    assert [title_level(t) for t in ("Staff Engineer", "Principal Engineer", "Head of Data", "Senior Dev",
                                     "Junior QA", "Software Engineer")] == [
        "staff", "principal", "manager", "senior", "junior", None]


def test_agreement_with_marks(session):
    from app.services.feedback import agreement, mark_agreement

    assert agreement([], [10]) is None
    assert agreement([80, 60], [50, 60]) == 0.875

    assert mark_agreement(session).wanted == 0
    titles = {"Backend Engineer": 90, "Data Engineer": 74, "Frontend Engineer": 74}
    score_pending(session, backend=FakeBackend(scores=titles))
    ids = {j.title: j.id for j in session.scalars(select(Job))}
    set_mark(session, ids["Backend Engineer"], "saved")
    set_mark(session, ids["Data Engineer"], "dismissed")
    set_mark(session, ids["Sales Manager"], "dismissed")

    result = mark_agreement(session)
    assert (result.wanted, result.wanted_good, result.dismissed, result.dismissed_good, result.unscored) == (1, 1, 1, 1, 1)
    assert result.agreement is None
    assert [m.title for m in result.misses] == ["Data Engineer"]

    save_profile(session, CandidateProfile(headline="Go dev", preferred_countries=["PL"]))
    assert mark_agreement(session).unscored == 3


def test_your_adjustment_moves_a_score_and_survives_rescoring(session):
    from app.services.matching import rematch, set_your_adjustment
    score_pending(session, backend=FakeBackend(scores={"Backend Engineer": 90, "Data Engineer": 60}))
    match = next(m for m in session.scalars(select(JobMatch)) if m.job.title == "Data Engineer")
    before = match.score
    set_your_adjustment(session, match.job_id, 5, "worth a try")
    session.refresh(match)
    assert match.score == min(100, before + 5) and "Your adjustment +5" in match.reasons
    rematch(session, force=True)
    session.refresh(match)
    assert match.score == min(100, before + 5)
    set_your_adjustment(session, match.job_id, 0)
    session.refresh(match)
    assert match.score == before
