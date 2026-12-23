from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import settings
from app.demo import JOBS, seed
from app.models import Base, Job, JobMatch


def test_demo_scores_made_up_jobs_with_the_real_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "state_dir", str(tmp_path / "state"))
    engine = create_engine(f"sqlite:///{tmp_path / 'demo.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        assert seed(session) == len(JOBS)
        scores = {job.title: score for job, score in session.execute(select(Job, JobMatch.score).join(JobMatch))}
        assert len(scores) == len(JOBS)
        assert scores["Python Backend Engineer (Mid)"] >= 85
        assert scores["Junior QA Tester"] < 30
        agency = session.scalar(select(Job).where(Job.title.like("Java Developer (our client%")))
        assert agency.employer_type == "agency"
