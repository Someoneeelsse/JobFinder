"""The website's JSON API, against a temporary database and a fake AI model."""
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.database as database
from app.llm import set_backend
from app.models import Company, Job
from app.schemas import CandidateProfile, JobFacts
from app.services.stats import cache
from tests.test_matching import facts_for

NOW = datetime.now(timezone.utc)


class FakeBackend:
    name = "fake:model"

    def check(self):
        return None

    def structured(self, system, user, schema):
        if schema is not JobFacts:
            return schema()
        return facts_for(90 if "Backend" in user else 40)


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine, autoflush=False, expire_on_commit=False))
    cache.clear()
    set_backend(FakeBackend())
    from app.api.main import app

    with TestClient(app) as c:
        with database.get_session() as s:
            acme = Company(name="Acme", provider="greenhouse", board_id="acme")
            s.add(acme)
            s.flush()
            for ext, title, location in (("1", "Backend Engineer", "Warsaw, Poland"),
                                         ("2", "Recruiter", "Warsaw, Poland"),
                                         ("3", "Frontend Engineer", "Berlin, Germany")):
                s.add(Job(company_id=acme.id, external_id=ext, provider="greenhouse", title=title,
                          url=f"https://x/{ext}", location=location, description="<p>Build things</p>",
                          content_hash=f"h{ext}", first_seen_at=NOW - timedelta(days=int(ext)), last_seen_at=NOW))
            s.commit()
        database.init_db()
        yield c
    set_backend(None)


def wait_for(client, task):
    for _ in range(200):
        task = client.get(f"/api/tasks/{task['id']}").json()
        if task["state"] != "running":
            return task
        time.sleep(0.02)
    raise AssertionError("task didn't finish")


def test_jobs_filters_and_details(client):
    data = client.get("/api/jobs").json()
    assert data["total"] == 3
    assert [j["title"] for j in data["items"]] == ["Backend Engineer", "Recruiter", "Frontend Engineer"]
    assert data["items"][0]["field"] == "software" and data["items"][0]["countries"] == ["PL"]
    assert client.get("/api/jobs?countries=PL&fields=software").json()["total"] == 1
    assert client.get("/api/jobs?text=front").json()["items"][0]["title"] == "Frontend Engineer"

    facets = client.get("/api/jobs/facets?countries=PL").json()
    assert {c["code"]: c["count"] for c in facets["countries"]} == {"PL": 2, "DE": 1}
    assert {f["code"]: f["count"] for f in facets["fields"] if f["count"]} == {"software": 1, "hr": 1}

    job_id = data["items"][0]["id"]
    detail = client.get(f"/api/jobs/{job_id}").json()
    assert detail["description"] == "Build things"
    assert client.get("/api/jobs/999999").status_code == 404


def test_marks(client):
    job_id = client.get("/api/jobs").json()["items"][0]["id"]
    assert client.put(f"/api/jobs/{job_id}/mark", json={"status": "saved"}).json()["mark"] == "saved"
    assert client.get("/api/jobs?status=saved").json()["total"] == 1
    assert client.get("/api/overview").json()["marks"]["saved"] == 1
    client.put(f"/api/jobs/{job_id}/mark", json={"status": "dismissed"})
    assert client.get("/api/jobs").json()["total"] == 2
    assert client.put(f"/api/jobs/{job_id}/mark", json={"status": "bogus"}).status_code == 422
    client.put(f"/api/jobs/{job_id}/mark", json={"status": None})
    assert client.get("/api/jobs").json()["total"] == 3


def test_profile_and_scoring(client):
    assert client.get("/api/profile").json()["profile"] is None
    assert client.post("/api/scoring", json={}).status_code == 400

    profile = CandidateProfile(headline="Dev", preferred_countries=["PL"], job_fields=["software"], core_skills=["Python"])
    assert client.put("/api/profile", json={"profile": profile.model_dump()}).json()["changed"] is True
    assert client.put("/api/profile", json={"profile": profile.model_dump()}).json()["changed"] is False
    assert client.get("/api/profile").json()["profile"]["headline"] == "Dev"

    status = client.get("/api/scoring").json()
    assert (status["candidates"], status["pending"], status["problem"]) == (1, 1, None)
    assert status["marks"]["agreement"] is None and status["marks"]["misses"] == []
    task = wait_for(client, client.post("/api/scoring", json={"limit": 10}).json())
    assert task["state"] == "done" and task["result"]["scored"] == 1

    jobs = client.get("/api/jobs?sort=match").json()["items"]
    assert jobs[0]["match"]["score"] == 91 and jobs[0]["match"]["stale"] is False
    facts = client.get(f"/api/jobs/{jobs[0]['id']}").json()["facts"]
    assert facts["must_have_skills"] == ["Python", "Python 3", "Py"] and facts["specialty"] == "backend"
    assert jobs[0]["brief"]["skills"] == [{"name": s, "have": True} for s in ("Python", "Python 3", "Py")]
    assert (jobs[0]["match"]["label"], jobs[0]["match"]["base_score"], jobs[0]["match"]["review"]) == ("strong_apply", 91, None)
    assert client.get("/api/review").json()["to_review"] == 1
    assert client.get("/api/overview").json()["strong_matches"] == 1

    saved = client.put("/api/profile", json={"profile": {**profile.model_dump(), "core_skills": []}}).json()
    assert saved["rematched"] == 1
    match = client.get("/api/jobs?sort=match").json()["items"][0]["match"]
    assert (match["score"], match["stale"]) == (59, False)


def test_extract_needs_text_and_runs_as_a_task(client):
    assert client.post("/api/profile/extract", data={"text": "  "}).status_code == 400
    task = wait_for(client, client.post("/api/profile/extract", data={"text": "Jane\nPython developer"}).json())
    assert task["state"] == "done" and task["result"]["cv_text"].startswith("Jane")


def test_companies(client):
    items = client.get("/api/companies").json()["items"]
    assert [(c["name"], c["open_jobs"]) for c in items] == [("Acme", 3)]
    company_id = items[0]["id"]
    assert client.post("/api/companies/action", json={"ids": [company_id], "action": "pause"}).json()["changed"] == 1
    assert client.get("/api/jobs").json()["total"] == 0
    client.post("/api/companies/action", json={"ids": [company_id], "action": "resume"})
    assert client.post("/api/companies", json={"name": "Acme", "provider": "greenhouse",
                                               "board_id": "acme"}).status_code == 409
    added = client.post("/api/companies", json={"name": "Other", "provider": "lever", "board_id": "other"}).json()
    assert added["provider"] == "lever"
    removed = client.post("/api/companies/action", json={"ids": [company_id], "action": "remove"}).json()
    assert removed["removed"] == {"companies": 1, "jobs": 3}
    assert len(client.get("/api/catalog").json()["items"]) > 0


def test_scoring_a_chosen_scope(client):
    profile = CandidateProfile(headline="Dev", preferred_countries=["PL"], job_fields=["software"], core_skills=["Python"])
    client.put("/api/profile", json={"profile": profile.model_dump()})
    assert client.get("/api/scoring").json()["search"] == {"countries": ["PL"], "fields": ["software"]}

    preview = client.post("/api/scoring/preview", json={"countries": ["PL"]}).json()
    assert (preview["jobs"], preview["pending"]) == (2, 2)
    assert client.post("/api/scoring/preview", json={"fields": ["software"]}).json()["pending"] == 2
    company_id = client.get("/api/companies").json()["items"][0]["id"]
    assert client.post("/api/scoring/preview", json={"companies": [company_id]}).json()["jobs"] == 3

    task = wait_for(client, client.post("/api/scoring", json={"scope": {"countries": ["PL"]}}).json())
    assert task["result"]["scored"] == 2
    titles = {j["title"] for j in client.get("/api/jobs").json()["items"] if j["match"]}
    assert titles == {"Backend Engineer", "Recruiter"}
    assert client.post("/api/scoring/preview", json={"countries": ["PL"]}).json()["pending"] == 0


def test_coverage_and_discovery(client):
    cover = client.get("/api/coverage").json()
    assert cover["it_only"] is True and cover["total"] == 2
    assert {c["code"] for c in cover["countries"]} == {"PL", "DE"}
    assert client.get("/api/coverage?all_fields=true").json()["total"] == 3
    state = client.get("/api/discovery").json()
    assert (state["employers"], state["found"], state["task"]) == (0, [], None)
    assert client.post("/api/discovery", json={"limit": 10}).status_code == 400
    assert client.post("/api/discovery/follow", json={"names": []}).status_code == 400


def test_change_employer_type(client):
    from app import employers
    from app.models import Employer, Job

    with database.get_session() as session:
        employers.tag_employers(session)
        job = session.scalar(select(Job).where(Job.title == "Backend Engineer"))
        employer_id = job.employer_id
    detail = client.get(f"/api/jobs/{job.id}").json()
    assert detail["employer"]["name"] == "Acme" and detail["employer_type"] is None
    facets = client.get("/api/jobs/facets").json()
    assert facets["contracts"] == {"uop": 0, "b2b": 0, "unknown": 3} and "contract" in detail
    assert client.get("/api/jobs?contracts=uop").json()["total"] == 0
    changed = client.put(f"/api/employers/{employer_id}/type", json={"type": "consultancy"}).json()
    assert (changed["type"], changed["decided_by"], changed["jobs"]) == ("consultancy", "you", 3)
    assert client.get(f"/api/jobs/{job.id}").json()["employer_type"] == "consultancy"
    company = client.get("/api/companies").json()["items"][0]
    assert (company["employer_type"], company["employer_decided_by"]) == ("consultancy", "you")
    assert client.put(f"/api/companies/{company['id']}/type", json={"type": "product"}).json()["type"] is None
    assert client.put(f"/api/employers/{employer_id}/type", json={"type": "nonsense"}).status_code == 422
    with database.get_session() as session:
        assert session.get(Employer, employer_id).decided_by == "you"


def test_my_jobs_statuses_and_search_status(client):
    from app.models import Job
    from app.services.profile import profile_hash

    profile = CandidateProfile(headline="Dev", preferred_countries=["PL"])
    assert profile_hash(profile) == profile_hash(profile.model_copy(update={"search_status": "not_looking"}))
    with database.get_session() as session:
        job_id = session.scalar(select(Job.id).where(Job.title == "Backend Engineer"))
    for status in ("saved", "applied", "interview", "offer", "rejected"):
        assert client.put(f"/api/jobs/{job_id}/mark", json={"status": status}).status_code == 200
        assert [j["id"] for j in client.get(f"/api/jobs?status={status}").json()["items"]] == [job_id]
    assert [j["id"] for j in client.get("/api/jobs?status=mine").json()["items"]] == [job_id]
    assert client.get("/api/overview").json()["marks"]["rejected"] == 1
    assert client.put(f"/api/jobs/{job_id}/mark", json={"status": "hired?"}).status_code == 422
