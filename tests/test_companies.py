from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, Company, Job
from app.services.companies import open_job_counts, remove_companies, set_active


def make_db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    a = Company(name="A", provider="greenhouse", board_id="a")
    b = Company(name="B", provider="lever", board_id="b")
    session.add_all([a, b])
    session.flush()
    session.add_all([Job(company_id=c.id, external_id=f"{c.name}{i}", provider=c.provider, title="t", url="u",
                         is_active=i != 2) for c in (a, b) for i in range(3)])
    session.commit()
    return session, a, b


def test_pause_and_resume_keep_jobs():
    session, a, b = make_db()
    assert set_active(session, [a.id], False) == 1
    assert session.get(Company, a.id).is_active is False
    assert session.query(Job).count() == 6
    set_active(session, [a.id], True)
    assert session.get(Company, a.id).is_active is True


def test_remove_deletes_company_and_its_jobs_only():
    session, a, b = make_db()
    assert open_job_counts(session) == {a.id: 2, b.id: 2}
    assert remove_companies(session, [a.id]) == {"companies": 1, "jobs": 3}
    assert [c.name for c in session.scalars(select(Company))] == ["B"]
    assert session.query(Job).count() == 3
    assert remove_companies(session, []) == {"companies": 0, "jobs": 0}
