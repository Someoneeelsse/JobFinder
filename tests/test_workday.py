from datetime import datetime, timezone

import httpx
import pytest

from app.connectors.workday import (
    WorkdayConnector, jobs_api_url, parse_board_id, parse_job_details, parse_posted_on,
)
from app.services.detection import BoardDetector

NOW = datetime(2026, 11, 16, 15, 30, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def no_pacing(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "workday_min_interval_seconds", 0.0)


def test_parse_board_id():
    assert parse_board_id("nvidia.wd5/NVIDIAExternalCareerSite") == ("nvidia", "wd5", "NVIDIAExternalCareerSite")
    assert parse_board_id("https://intel.wd1.myworkdayjobs.com/en-US/External") == ("intel", "wd1", "External")
    assert jobs_api_url("intel.wd1/External") == "https://intel.wd1.myworkdayjobs.com/wday/cxs/intel/External/jobs"
    with pytest.raises(ValueError):
        parse_board_id("nvidia")


@pytest.mark.parametrize("text, days", [
    ("Posted Today", 0), ("Posted Yesterday", 1), ("Posted 5 Days Ago", 5), ("Posted 1 Day Ago", 1),
])
def test_parse_posted_on(text, days):
    assert (datetime(2026, 11, 16, tzinfo=timezone.utc) - parse_posted_on(text, NOW)).days == days


def test_parse_posted_on_vague():
    assert parse_posted_on("Posted 30+ Days Ago", NOW) is None
    assert parse_posted_on(None, NOW) is None


def _workday_transport(total, rate_limit_first=False):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if rate_limit_first and calls["n"] == 1:
            return httpx.Response(429)
        body = request.read()
        import json
        data = json.loads(body)
        offset, limit = data["offset"], data["limit"]
        postings = [{
            "title": f"Engineer {i}", "externalPath": f"/job/Remote/Engineer_JR{i}",
            "locationsText": "Remote", "postedOn": "Posted Today", "bulletFields": [f"JR{i}"],
        } for i in range(offset, min(offset + limit, total))]
        return httpx.Response(200, json={"total": total if offset == 0 else 0, "jobPostings": postings})
    return httpx.MockTransport(handler), calls


def test_fetch_jobs_paginates_and_dedupes(monkeypatch):
    transport, calls = _workday_transport(total=45)
    connector = WorkdayConnector.__new__(WorkdayConnector)
    connector.client = httpx.Client(transport=transport)
    jobs = connector.fetch_jobs("acme.wd5/External")
    assert len(jobs) == 45 and calls["n"] == 3
    assert jobs[0].url == "https://acme.wd5.myworkdayjobs.com/External/job/Remote/Engineer_JR0"
    assert jobs[0].external_id == "/job/Remote/Engineer_JR0"
    assert jobs[0].location == "Remote" and jobs[0].posted_at is not None


def test_fetch_retries_on_rate_limit(monkeypatch):
    monkeypatch.setattr("app.connectors.workday.time.sleep", lambda s: None)
    transport, calls = _workday_transport(total=3, rate_limit_first=True)
    connector = WorkdayConnector.__new__(WorkdayConnector)
    connector.client = httpx.Client(transport=transport)
    assert len(connector.fetch_jobs("acme.wd5/External")) == 3
    assert calls["n"] == 2


def test_detector_probes_workday_url():
    transport, _ = _workday_transport(total=120)
    with BoardDetector(client=httpx.Client(transport=transport)) as detector:
        best = detector.detect_best("https://acme.wd5.myworkdayjobs.com/en-US/External")
    assert (best.provider, best.board_id, best.job_count) == ("workday", "acme.wd5/External", 120)


DETAIL_PAYLOAD = {"jobPostingInfo": {
    "jobDescription": "<p><span>We are looking for a </span>Senior Engineer<span>.</span></p>"
                      "<ul><li>Build&nbsp;things</li><li>Ship them</li></ul>",
    "location": "US, CA, Santa Clara", "additionalLocations": ["US, Remote"],
    "startDate": "2026-11-15", "timeType": "Full time",
}}


def test_parse_job_details():
    details = parse_job_details(DETAIL_PAYLOAD)
    assert "Senior Engineer" in details.description and "<" not in details.description
    assert "Build things" in details.description and "Ship them" in details.description
    assert details.location == "US, CA, Santa Clara; US, Remote"
    assert details.employment_type == "Full time"
    assert details.posted_at == datetime(2026, 11, 15, tzinfo=timezone.utc)


def test_fetch_details_requests_job_path_and_handles_missing():
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if "Gone" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(200, json=DETAIL_PAYLOAD)

    connector = WorkdayConnector.__new__(WorkdayConnector)
    connector.client = httpx.Client(transport=httpx.MockTransport(handler))
    details = connector.fetch_details("acme.wd5/External", "/job/Remote/Engineer_JR1")
    assert seen[0] == "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/job/Remote/Engineer_JR1"
    assert details.employment_type == "Full time"
    assert connector.fetch_details("acme.wd5/External", "/job/Remote/Gone_JR2") is None


def test_persistent_429_starts_cooldown_and_later_calls_skip_network(monkeypatch):
    from app.connectors.base import RateLimited
    from app.connectors.workday import cooldown
    monkeypatch.setattr("app.connectors.workday.time.sleep", lambda s: None)
    calls = {"n": 0}

    def always_429(request):
        calls["n"] += 1
        return httpx.Response(429, text="<html>Cloudflare</html>")

    connector = WorkdayConnector.__new__(WorkdayConnector)
    connector.client = httpx.Client(transport=httpx.MockTransport(always_429))
    with pytest.raises(RateLimited, match="paused until"):
        connector.fetch_jobs("acme.wd5/External")
    assert calls["n"] == 3 and cooldown.until("acme.wd5.myworkdayjobs.com") is not None

    with pytest.raises(RateLimited, match="acme.wd5 paused until"):
        connector.fetch_jobs("acme.wd5/External")
    assert calls["n"] == 3
    with pytest.raises(RateLimited):
        connector.fetch_jobs("other.wd1/Careers")
    assert calls["n"] == 6 and set(cooldown.blocked()) == {"acme.wd5.myworkdayjobs.com", "other.wd1.myworkdayjobs.com"}

    cooldown.clear()
    assert cooldown.until("acme.wd5.myworkdayjobs.com") is None


def test_a_cloudflare_challenge_pauses_every_workday_site_at_once(monkeypatch):
    from app.connectors.base import RateLimited
    from app.connectors.workday import ALL_SITES, cooldown
    monkeypatch.setattr("app.connectors.workday.time.sleep", lambda s: None)
    calls = {"n": 0}

    def challenge(request):
        calls["n"] += 1
        return httpx.Response(429, headers={"cf-mitigated": "challenge"}, text="<html>Just a moment</html>")

    connector = WorkdayConnector.__new__(WorkdayConnector)
    connector.client = httpx.Client(transport=httpx.MockTransport(challenge))
    try:
        with pytest.raises(RateLimited, match="All Workday sites paused until"):
            connector.fetch_jobs("acme.wd5/External")
        assert calls["n"] == 1
        assert ALL_SITES in cooldown.blocked()
        with pytest.raises(RateLimited, match="All Workday sites paused until"):
            connector.fetch_jobs("other.wd1/Careers")
        assert calls["n"] == 1
    finally:
        cooldown.clear()


CISCO_LIKE = [
    {"facetParameter": "jobFamilyGroup", "values": [{"descriptor": "Engineering", "id": "eng", "count": 900}]},
    {"facetParameter": "locationMainGroup", "values": [{"facetParameter": "locations", "values": [
        {"descriptor": "Krakow, Poland", "id": "krk", "count": 46},
        {"descriptor": "Gdansk, Poland", "id": "gda", "count": 1},
        {"descriptor": "Indianapolis, Indiana, US", "id": "ind", "count": 8},
    ]}]},
]
COUNTRY_LIKE = [
    {"facetParameter": "locationCountry", "values": [
        {"descriptor": "Poland", "id": "pl", "count": 60}, {"descriptor": "Germany", "id": "de", "count": 30}]},
    {"facetParameter": "locations", "values": [{"descriptor": "Warsaw, Poland", "id": "waw", "count": 20}]},
]


def test_country_facets_from_the_sites_own_filters():
    from app.connectors.workday import country_facets
    assert country_facets(CISCO_LIKE, {"PL"}) == {"locations": ["krk", "gda"]}
    assert country_facets(COUNTRY_LIKE, {"PL"}) == {"locationCountry": ["pl"]}
    assert country_facets(COUNTRY_LIKE, {"FR"}) == {}
    assert country_facets(CISCO_LIKE[:1], {"PL"}) is None


def test_fetch_asks_only_for_the_wanted_countries(monkeypatch):
    import json
    from app.config import settings
    monkeypatch.setattr(settings, "workday_countries", "PL")
    bodies = []

    def handler(request):
        body = json.loads(request.read())
        bodies.append(body)
        if not body["appliedFacets"]:
            return httpx.Response(200, json={"total": 5000, "jobPostings": [], "facets": CISCO_LIKE})
        return httpx.Response(200, json={"total": 2 if body["offset"] == 0 else 0, "jobPostings": [
            {"title": "Java Dev", "externalPath": "/job/Krakow/Java_1", "locationsText": "Krakow, Poland"},
            {"title": "SRE", "externalPath": "/job/Gdansk/SRE_2", "locationsText": "Gdansk, Poland"}]})

    connector = WorkdayConnector.__new__(WorkdayConnector)
    connector.client = httpx.Client(transport=httpx.MockTransport(handler))
    jobs = connector.fetch_jobs("cisco.wd5/Cisco_Careers")
    assert [j.title for j in jobs] == ["Java Dev", "SRE"] and connector.last_fetch_complete
    assert len(bodies) == 2 and bodies[1]["appliedFacets"] == {"locations": ["krk", "gda"]}

    monkeypatch.setattr(settings, "workday_countries", "FR")
    bodies.clear()
    assert connector.fetch_jobs("cisco.wd5/Cisco_Careers") == [] and len(bodies) == 1
