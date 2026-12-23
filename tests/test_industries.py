"""Industries (app/industries.py, app/services/industries.py)."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.employers import set_industry, set_type, tag_employers
from app.industries import INDUSTRIES, IndustryVerdict, client_industry, industry_prompt
from app.llm import LLMUnavailable
from app.models import Base, Company, Employer, Job
from app.services.industries import industry_stats, read_industries
from app.services.jobs import JobFilters, industry_counts, search_jobs

NOW = datetime.now(timezone.utc)
BANK_CLIENT = "Dla naszego klienta z branży bankowej poszukujemy Java Developera. Dla naszego klienta pracujemy od lat."
PHARMA_CLIENT = "We are looking for a Data Engineer for our client, a global pharmaceutical company."
PLAIN = "We build robots for warehouses. Join our team."


def test_client_industry():
    assert client_industry(BANK_CLIENT) == "finance"
    assert client_industry(PHARMA_CLIENT) == "health"
    assert client_industry("Our client is looking for a Senior Python Engineer.") is None
    assert client_industry("Projekt dla wiodącego operatora telekomunikacyjnego.") == "telecom"
    assert client_industry(PLAIN) is None
    assert client_industry("We serve clients worldwide in aviation, defence and automotive.") is None
    assert client_industry("Visiting clients abroad, willingness to travel 50%.") is None
    assert client_industry("Wspieramy klientów we wdrożeniach produkcyjnych.") is None
    assert client_industry(None) is None


def test_prompt_keeps_start_and_end():
    text = "About us: we make banking software. " + "x " * 3000 + "Benefits: a bank holiday."
    prompt = industry_prompt("Acme", text)
    assert "Company: Acme" in prompt and "About us" in prompt and "bank holiday" in prompt and len(prompt) < 2300


class FakeBackend:
    name = "fake:model"

    def __init__(self, answers=None, problem=None, unavailable_after=None):
        self.answers = answers or {}
        self.problem = problem
        self.unavailable_after = unavailable_after
        self.calls = []

    def check(self):
        return self.problem

    def structured(self, system, user, schema):
        assert schema is IndustryVerdict
        self.calls.append(user)
        if self.unavailable_after is not None and len(self.calls) > self.unavailable_after:
            raise LLMUnavailable("Ollama isn't running")
        name = user.splitlines()[0].removeprefix("Company: ")
        return IndustryVerdict(industry=self.answers.get(name, "other"))


@pytest.fixture()
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        board = Company(name="JustJoin.it", provider="justjoin", board_id="all")
        listed = Company(name="Revolut", provider="greenhouse", board_id="revolut", category="Fintech")
        s.add_all([board, listed])
        s.flush()
        jobs = [("1", board, "EPAM Systems", BANK_CLIENT), ("2", board, "EPAM Systems", PHARMA_CLIENT),
                ("3", board, "EPAM Systems", PLAIN), ("4", board, "RoboCorp", PLAIN), ("5", board, "RoboCorp", PLAIN),
                ("6", listed, None, PLAIN), ("7", board, "Shopsy", PLAIN)]
        s.add_all([Job(company_id=c.id, external_id=e, provider=c.provider, title=f"Engineer {e}", url=f"u{e}",
                       employer=emp, description=d, first_seen_at=NOW, last_seen_at=NOW) for e, c, emp, d in jobs])
        s.commit()
        tag_employers(s)
        yield s


def industries(session):
    return dict(session.execute(select(Job.external_id, Job.industry)).all())


def test_tagging_gives_consultancies_and_listed_companies_an_industry(session):
    employers = {e.name: (e.industry, e.industry_by) for e in session.scalars(select(Employer))}
    assert employers["EPAM Systems"] == ("it_services", "type")
    assert employers["Revolut"] == ("finance", "list")
    assert employers["RoboCorp"] == employers["Shopsy"] == (None, None)
    assert industries(session) == {"1": "finance", "2": "health", "3": "it_services", "4": None, "5": None,
                                   "6": "finance", "7": None}
    assert industry_stats(session)["pending"] == 2


def test_ai_reads_the_rest_biggest_first(session):
    backend = FakeBackend({"RoboCorp": "robotics", "Shopsy": "retail"})
    run = read_industries(session, backend=backend)
    assert run.read == 2 and backend.calls[0].startswith("Company: RoboCorp")
    assert industries(session)["4"] == industries(session)["5"] == "robotics"
    assert industries(session)["7"] == "retail"
    assert industry_stats(session)["pending"] == 0
    assert read_industries(session, backend=FakeBackend()).read == 0

    tag_employers(session)
    assert industries(session)["4"] == "robotics"


def test_stops_when_the_model_goes_away(session):
    with pytest.raises(LLMUnavailable):
        read_industries(session, backend=FakeBackend(problem="Ollama isn't running"))
    run = read_industries(session, backend=FakeBackend(unavailable_after=1))
    assert run.read == 1 and run.stopped and industry_stats(session)["pending"] == 1


def test_your_choice_is_kept(session):
    robo = session.scalar(select(Employer).where(Employer.name == "RoboCorp"))
    assert set_industry(session, robo, "manufacturing") == 2
    tag_employers(session)
    assert (robo.industry, robo.industry_by) == ("manufacturing", "you")
    with pytest.raises(ValueError):
        set_industry(session, robo, "space")

    epam = session.scalar(select(Employer).where(Employer.name == "EPAM Systems"))
    set_type(session, epam, None)
    assert (epam.industry, epam.industry_by) == (None, None)
    assert industries(session)["1"] is None


def test_filter_and_counts(session):
    filters = JobFilters(industries=["finance"])
    jobs, total = search_jobs(session, filters)
    assert total == 2 and {j.external_id for j in jobs} == {"1", "6"}
    counts = industry_counts(session, filters)
    assert counts["finance"] == 2 and counts["health"] == 1 and counts["unknown"] == 3
    assert set(INDUSTRIES) >= {"finance", "health", "robotics", "construction", "it_services"}
