from datetime import datetime, timezone

import httpx

from app.connectors.custom import AmazonConnector, EightfoldConnector
from app.connectors.lever import LeverConnector, lever_api_url
from app.services.detection import parse_board_url


def make(cls, routes):
    """Connector whose HTTP calls are answered from {url-substring: json}."""
    calls = []

    def handler(request):
        url = str(request.url)
        calls.append(url)
        for part, payload in routes.items():
            if part in url:
                return httpx.Response(200, json=payload(url) if callable(payload) else payload)
        return httpx.Response(404, json={})

    connector = cls.__new__(cls)
    connector.client = httpx.Client(transport=httpx.MockTransport(handler))
    return connector, calls


def test_lever_eu_urls():
    assert lever_api_url("xtb") == "https://api.lever.co/v0/postings/xtb?mode=json"
    assert lever_api_url("eu/xtb") == "https://api.eu.lever.co/v0/postings/xtb?mode=json"
    assert parse_board_url("https://jobs.eu.lever.co/xtb/02b4ab88") == ("lever", "eu/xtb")
    assert parse_board_url("https://api.eu.lever.co/v0/postings/xtb?mode=json") == ("lever", "eu/xtb")
    assert parse_board_url("https://jobs.lever.co/palantir/abc") == ("lever", "palantir")


def test_lever_marks_remote_workplace():
    connector, calls = make(LeverConnector, {"api.eu.lever.co/v0/postings/xtb": [
        {"id": "1", "text": "Dev", "hostedUrl": "https://jobs.eu.lever.co/xtb/1",
         "categories": {"location": "Warsaw"}, "workplaceType": "remote"}]})
    jobs = connector.fetch_jobs("eu/xtb")
    assert jobs[0].location == "Warsaw; Remote"
    assert "api.eu.lever.co" in calls[0]


def test_amazon_pages_until_hits_and_keeps_query():
    def page(url):
        offset = int(url.split("offset=")[1].split("&")[0])
        return {"hits": 150, "jobs": [{
            "id_icims": str(i), "title": f"SDE {i}", "job_path": f"/en/jobs/{i}/sde",
            "normalized_location": "Gdansk, Pomeranian Voivodeship, POL", "job_category": "Software Development",
            "job_schedule_type": "full-time", "posted_date": "November  4, 2026",
            "description": "Build<br/>things", "basic_qualifications": "- Python",
        } for i in range(offset, min(offset + 100, 150))]}

    connector, calls = make(AmazonConnector, {"search.json": page})
    jobs = connector.fetch_jobs("category[]=software-development")
    assert len(jobs) == 150 and len(calls) == 2
    assert all("category%5B%5D=software-development" in c for c in calls)
    assert jobs[0].url == "https://www.amazon.jobs/en/jobs/0/sde"
    assert jobs[0].posted_at == datetime(2026, 11, 4, tzinfo=timezone.utc)
    assert "Build" in jobs[0].description and "Basic qualifications" in jobs[0].description
    assert connector.last_fetch_complete


def test_amazon_capped_results_are_partial():
    connector, _ = make(AmazonConnector, {"search.json": {"hits": 10000, "jobs": []}})
    connector.fetch_jobs("")
    assert connector.last_fetch_complete is False


def test_eightfold_list_and_details():
    def page(url):
        start = int(url.split("start=")[1].split("&")[0])
        return {"count": 12, "positions": [{
            "id": 100 + i, "name": f"Engineer {i}", "locations": ["Los Gatos,California,United States of America"],
            "department": "Data", "work_location_option": "remote" if i == 0 else "onsite",
            "canonicalPositionUrl": f"https://explore.jobs.netflix.net/careers/job/{100 + i}",
            "t_create": 1721692800, "job_description": "",
        } for i in range(start, min(start + 10, 12))]}

    connector, calls = make(EightfoldConnector, {
        "/api/apply/v2/jobs/100?": {"job_description": "<p>Great <b>job</b></p>"},
        "/api/apply/v2/jobs?": page,
    })
    jobs = connector.fetch_jobs("explore.jobs.netflix.net/netflix.com")
    assert len(jobs) == 12 and jobs[0].description is None
    assert jobs[0].location.endswith("; Remote") and not jobs[1].location.endswith("Remote")
    assert connector.supports_details
    assert connector.fetch_details("explore.jobs.netflix.net/netflix.com", "100").description == "Great job"
