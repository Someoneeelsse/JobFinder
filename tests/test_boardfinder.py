"""The Common Crawl board finder (app/services/boardfinder.py), without network."""
import json

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, Company
from app.services import boardfinder

API = "https://index.example/CC-MAIN-TEST-index"


def index_server(fail_first: int = 0):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= fail_first:
            return httpx.Response(504)
        if request.url.path.endswith("collinfo.json"):
            return httpx.Response(200, json=[{"id": "CC-MAIN-TEST", "cdx-api": API}])
        params = request.url.params
        if params.get("showNumPages"):
            return httpx.Response(200, json={"pages": 1 if params["url"] in ("job-boards.greenhouse.io/*", "*.teamtailor.com") else 0})
        lines = {
            "job-boards.greenhouse.io/*": ["https://job-boards.greenhouse.io/acme/jobs/1", "https://job-boards.greenhouse.io/acme/jobs/2",
                                           "https://job-boards.greenhouse.io/globex", "https://job-boards.greenhouse.io/embed/job_app"],
            "*.teamtailor.com": ["https://initech.teamtailor.com/jobs/12-dev", "https://www.teamtailor.com/en/pricing"],
        }[params["url"]]
        return httpx.Response(200, text="\n".join(json.dumps({"url": u}) for u in lines))

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        s.add(Company(name="Globex", provider="greenhouse", board_id="globex"))
        s.commit()
        yield s


def test_collect_keeps_distinct_boards_and_resumes(monkeypatch):
    monkeypatch.setattr(boardfinder.time, "sleep", lambda _: None)
    client, calls = index_server(fail_first=2)
    result = boardfinder.collect(client=client, pause=0)
    assert (result["boards"], result["new"]) == (3, 3)
    assert set(boardfinder.load_state()["boards"]) == {"greenhouse|acme", "greenhouse|globex", "teamtailor|initech"}
    before = calls["n"]
    assert boardfinder.collect(client=client, pause=0)["new"] == 0
    assert calls["n"] == before + 1


def test_collect_gives_up_politely(monkeypatch):
    monkeypatch.setattr(boardfinder.time, "sleep", lambda _: None)
    client, _ = index_server(fail_first=1000)
    with pytest.raises(boardfinder.IndexUnavailable):
        boardfinder.collect(client=client, pause=0)


def test_check_and_follow(session, monkeypatch):
    monkeypatch.setattr(boardfinder.time, "sleep", lambda _: None)
    boardfinder.collect(client=index_server()[0], pause=0)
    results = {
        "acme": {"name": "Acme", "jobs": 10, "it_jobs": 6, "countries": {"PL": 4, "DE": 2}, "error": None},
        "initech": {"name": "Initech", "jobs": 3, "it_jobs": 0, "countries": {}, "error": None},
    }
    monkeypatch.setattr(boardfinder, "check_board", lambda provider, board_id: {
        "provider": provider, "board_id": board_id, "checked": "now", **results[board_id]})

    assert boardfinder.check(session) == {"checked": 2, "with_it_jobs": 1}
    state = boardfinder.status(session, ["PL"])
    assert (state["boards"], state["checked"], state["to_check"], state["matches"]) == (3, 2, 0, 1)
    assert state["results"][0]["name"] == "Acme" and state["results"][0]["in_countries"] == 4
    assert boardfinder.status(session, ["FR"])["matches"] == 0

    assert boardfinder.follow(session, ["greenhouse|acme"])["added"] == ["Acme"]
    acme = session.scalar(select(Company).where(Company.board_id == "acme"))
    assert (acme.provider, acme.source) == ("greenhouse", boardfinder.SOURCE)
    assert boardfinder.status(session, ["PL"])["results"][0]["followed"] is True
