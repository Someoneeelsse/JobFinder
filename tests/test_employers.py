"""Consultancy / agency tags (app/employers.py)."""
from datetime import datetime, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.employers import employer_for_company, employer_type, needs_tagging, set_type, tag_employers, type_from_name
from app.models import Base, Company, Employer, Job
from app.services.jobs import JobFilters, employer_type_counts, search_jobs

NOW = datetime.now(timezone.utc)
CLIENT_PL = "Dla naszego klienta z branży bankowej poszukujemy Java Developera. Proces rekrutacji: 2 etapy."
HIRING_EN = "Our client is looking for a Senior Python Engineer to join their team."
PRODUCT = "We build payments. We don't accept CVs from recruitment agencies. Our client-facing team is great."


def test_names():
    assert type_from_name("EPAM Systems") == type_from_name("Capgemini Polska") == "consultancy"
    assert type_from_name("Antal Sp. z o.o.") == type_from_name("emagine Polska") == "agency"
    assert type_from_name("Acme Consulting") == "consultancy"
    assert type_from_name("Link Group") == type_from_name("Gi Group") == "agency"
    assert type_from_name("Be in IT to butikowa firma rekrutacyjna IT.") == "agency"
    assert type_from_name("Allegro") is None and type_from_name("Siili") is None


def test_wording_needs_several_postings_and_a_share():
    assert employer_type("Acme", [PRODUCT] * 5) is None
    assert employer_type("Acme", [CLIENT_PL]) is None
    assert employer_type("Acme", [CLIENT_PL, CLIENT_PL, PRODUCT]) == "consultancy"
    assert employer_type("Acme", [HIRING_EN, HIRING_EN, PRODUCT]) == "agency"
    assert employer_type("Acme", [CLIENT_PL, CLIENT_PL] + [PRODUCT] * 10) is None
    about = "AgileEngine-like: Acme is an Inc. 5000 company that creates award-winning software for Fortune 500 brands."
    assert employer_type("Acme", [about, about]) == "consultancy"
    assert type_from_name("AgileEngine") == "consultancy"
    assert employer_type("Acme", ["We create software for our own marketplace."] * 3) is None


def test_tagging_and_filtering():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        board = Company(name="JustJoin.it", provider="justjoin", board_id="all")
        own = Company(name="Allegro", provider="allegro", board_id="allegro")
        session.add_all([board, own])
        session.flush()
        jobs = [("1", board, "EPAM Systems", PRODUCT), ("2", board, "Edge One Solutions", HIRING_EN),
                ("3", board, "Edge One Solutions", HIRING_EN), ("4", own, None, PRODUCT)]
        session.add_all([Job(company_id=c.id, external_id=e, provider=c.provider, title=f"Engineer {e}", url=f"u{e}",
                             employer=emp, description=d, first_seen_at=NOW, last_seen_at=NOW) for e, c, emp, d in jobs])
        session.commit()

        assert needs_tagging()
        result = tag_employers(session)
        assert result == {"employers": {"consultancy": 1, "agency": 1}, "changed": 4, "contracts": 0, "industries": 3, "salaries": 0,
                          "duplicates": 0} and not needs_tagging()
        employers = {e.name: e for e in session.scalars(select(Employer))}
        assert {n: (e.type, e.decided_by, e.jobs) for n, e in employers.items()} == {
            "EPAM Systems": ("consultancy", "list", 1), "Edge One Solutions": ("agency", "list", 2),
            "Allegro": (None, None, 1)}
        assert employers["Allegro"].company_id == own.id and employers["EPAM Systems"].company_id is None
        assert dict(session.execute(select(Job.external_id, Job.employer_type)).all()) == {
            "1": "consultancy", "2": "agency", "3": "agency", "4": None}
        assert tag_employers(session)["changed"] == 0

        def titles(*kinds):
            return sorted(j.external_id for j in search_jobs(session, JobFilters(employer_types=list(kinds)), 20)[0])

        assert titles("product") == ["4"]
        assert titles("consultancy", "agency") == ["1", "2", "3"]
        assert employer_type_counts(session, JobFilters()) == {"product": 1, "consultancy": 1, "agency": 2}

        assert set_type(session, employers["EPAM Systems"], None) == 1
        tag_employers(session)
        assert (employers["EPAM Systems"].type, employers["EPAM Systems"].decided_by) == (None, "you")
        assert titles("product") == ["1", "4"]

        acme = Company(name="Acme Consulting", provider="greenhouse", board_id="acme")
        session.add(acme)
        session.commit()
        row = employer_for_company(session, acme)
        assert (row.type, row.decided_by, row.company_id) == ("consultancy", "name", acme.id)


def test_board_skip_rules():
    from app.employers import board_skip_rules
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    session.add_all([Employer(key="capgemini", name="Capgemini Polska", type="consultancy"),
                     Employer(key="hays", name="Hays", type="agency"),
                     Employer(key="allegro", name="Allegro", type=None),
                     Employer(key="link", name="Link", type="consultancy"),
                     Employer(key="link2", name="LINK", type=None)])
    session.commit()
    rules = board_skip_rules(session)
    assert rules["capgemini-polska"] and rules["hays"]
    assert rules["allegro"] is False and rules["link"] is False
