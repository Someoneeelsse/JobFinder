"""The contract a job offers (app/contracts.py)."""
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.contracts import contract_for
from app.employers import tag_employers
from app.models import Base, Company, Job
from app.services.jobs import JobFilters, contract_counts, search_jobs


def test_justjoin_states_it():
    assert contract_for("justjoin", "Full Time", "") == "uop"
    assert contract_for("justjoin", "Contractor", "") == "b2b"
    assert contract_for("justjoin", "Full Time, Contractor", "") == "both"
    assert contract_for("greenhouse", "Full-time", "") is None


def test_wording_in_postings():
    assert contract_for("greenhouse", None, "This position is offered as a B2B contract.") == "b2b"
    assert contract_for("lever", None, "Forma współpracy: B2B lub umowa o pracę") == "both"
    assert contract_for("ashby", None, "We offer an employment contract (UoP).") == "uop"
    for text in ("Build our B2B SaaS platform", "Exposure to B2B invoicing workflows", "focuses on B2B growth"):
        assert contract_for("greenhouse", None, text) is None


def test_tagging_and_filter():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as session:
        board = Company(name="JustJoin.it", provider="justjoin", board_id="all")
        session.add(board)
        session.flush()
        for ext, kinds in (("1", "Full Time"), ("2", "Contractor"), ("3", "Full Time, Contractor"), ("4", None)):
            session.add(Job(company_id=board.id, external_id=ext, provider="justjoin", title="Dev", url=ext,
                            employer=f"Acme {ext}", employment_type=kinds, first_seen_at=now, last_seen_at=now))
        session.commit()
        assert tag_employers(session)["contracts"] == 3

        def ids(*contracts):
            return sorted(j.external_id for j in search_jobs(session, JobFilters(contracts=list(contracts)), 10)[0])

        assert ids("uop") == ["1", "3"] and ids("b2b") == ["2", "3"] and ids("uop", "b2b") == ["1", "2", "3"]
        assert contract_counts(session, JobFilters()) == {"uop": 2, "b2b": 2, "unknown": 1}
