"""Company feeds from company_feeds.json, driven through FeedConnector with fake HTTP."""
import json
from pathlib import Path

import httpx
import pytest

from app.config import settings
from app.connectors.feeds import FeedConnector, field, get_path, parse_date
from app.locations import parse_location
from app.services.detection import BoardDetector

FEEDS = Path(__file__).resolve().parents[1] / "company_feeds.json"


@pytest.fixture(autouse=True)
def real_feeds(monkeypatch):
    monkeypatch.setattr(settings, "feeds_file", str(FEEDS))


def make(routes):
    def handler(request):
        url = str(request.url)
        for part, body in routes.items():
            if part in url:
                body = body(url) if callable(body) else body
                return httpx.Response(200, text=body) if isinstance(body, str) else httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    connector = FeedConnector()
    connector.client = httpx.Client(transport=httpx.MockTransport(handler))
    return connector


def test_field_helpers():
    item = {"a": {"b": [{"c": "x"}]}, "city": "Kraków", "country": "Poland", "tags": ["  A  b ", "C"], "empty": ""}
    assert get_path(item, "a.b.0.c") == "x" and get_path(item, "a.z.0") is None
    assert field(item, "={city}, {country}") == "Kraków, Poland"
    assert field(item, "={city}, {missing}") == "Kraków"
    assert field(item, "tags") == "A b; C"
    assert field(item, ["empty", "city"]) == "Kraków"
    assert parse_date(1784721682, "unix").year == 2026
    assert parse_date("2026-11-09 12:21 PM", "%Y-%m-%d %I:%M %p").hour == 12
    assert parse_date("garbage", "iso") is None


def test_allegro_feed_paging_country_apply_and_details():
    def page(url):
        n = int(url.split("page=")[1])
        offers = {1: [{"id": "1", "name": "Data Analyst", "url": "https://careers.allegro.eu/job-invite/1?locale=en_US",
                       "team": "Data & AI", "location": "Warszawa, Fabryka Norblina", "brand": "Allegro sp. z o.o.",
                       "contract": "Employee", "releaseDate": 1784721682}],
                  2: [{"id": "2", "name": "Logistický operátor", "url": "u2", "team": "", "location": "Ostředek",
                       "brand": "Allegro Retail a.s.", "contract": "Employee"}]}[n]
        return {"offers": offers, "max_pages": 2, "results_count": 2}

    detail = '<div><span itemprop="description"><p>Your <b>main</b> tasks:</p><ul><li>SQL</li></ul></span></div>'
    c = make({"wp-json/api/v1/offer": page, "job-invite/1": detail})
    jobs = c.fetch_jobs("allegro")
    assert [j.title for j in jobs] == ["Data Analyst", "Logistický operátor"] and c.last_fetch_complete
    assert jobs[0].location == "Warszawa, Fabryka Norblina, Poland" and jobs[1].location == "Ostředek, Czechia"
    assert set(parse_location(jobs[1].location)[0]) == {"CZ"}
    assert jobs[0].apply_url == jobs[0].url and jobs[0].posted_at.year == 2026 and jobs[1].department is None
    assert c.supports_details and c.company_name == "Allegro"
    assert c.fetch_details("allegro", "1").description == "Your main tasks:\n\n• SQL"


def test_nordea_feed_pages_from_zero_and_unescapes_links():
    def page(url):
        if "page=0" in url:
            return {"count": 2, "results": [
                {"nid": "1", "title": "Sales Manager", "location_name": "Italy, Milano", "category_name": "Sales",
                 "created": "2026-11-13", "url": "https://www.nordea.com/en/positions/sales-manager",
                 "field_ad_url": "https://careers.nordea.com/job/1/?feedId=4&amp;amp;utm_source=CareerSite"},
                {"nid": "2", "title": "Developer", "location_name": "Poland, Gdynia", "created": "2026-11-10",
                 "url": "https://www.nordea.com/en/positions/developer"}]}
        return {"count": 2, "results": []}

    c = make({"jobs-list": page})
    jobs = c.fetch_jobs("nordea")
    assert [j.title for j in jobs] == ["Sales Manager", "Developer"] and c.last_fetch_complete
    assert jobs[0].apply_url == "https://careers.nordea.com/job/1/?feedId=4&utm_source=CareerSite"
    assert not c.supports_details


def test_atlassian_feed_single_request_and_template_description():
    c = make({"careers/listings": [{
        "id": 27339, "title": "Account Executive", "category": "Sales",
        "locations": ["Manila - Philippines -   Manila,  1634 Philippines", "Remote - APAC - Remote"],
        "portalJobPost": {"portalUrl": "https://careers-apac-atlassian.icims.com/jobs/27339/job",
                          "updatedDate": "2026-11-09 12:21 PM"},
        "applyUrl": "https://careers-apac-atlassian.icims.com/jobs/27339/job?mode=apply",
        "overview": "<p>Hi</p>", "responsibilities": "<ul><li>Sell</li></ul>", "qualifications": "",
    }]})
    job = c.fetch_jobs("atlassian")[0]
    assert job.location == "Manila - Philippines - Manila, 1634 Philippines; Remote - APAC - Remote"
    assert job.description == "Hi\n\n• Sell" and job.apply_url.endswith("mode=apply")
    assert job.posted_at.day == 9


def test_offset_paging_json_ld_details_and_remote(tmp_path, monkeypatch):
    feeds = {"acme": {
        "list": {"url": "https://acme.example/api/jobs?offset={offset}", "paging": {"type": "offset", "size": 2},
                 "items": "data.jobs", "total": "data.total"},
        "base_url": "https://acme.example",
        "fields": {"id": "slug", "title": "title", "url": "path", "location": "={city}, {country}",
                   "remote": "isRemote"},
        "details": {"url": "https://acme.example/jobs/{id}", "json_ld": True},
    }}
    path = tmp_path / "feeds.json"
    path.write_text(json.dumps(feeds), encoding="utf-8")
    monkeypatch.setattr(settings, "feeds_file", str(path))

    def jobs(url):
        offset = int(url.split("offset=")[1])
        rows = [{"slug": f"j{i}", "title": f"Job {i}", "path": f"/jobs/j{i}", "city": "Gdańsk", "country": "Poland",
                 "isRemote": i == 0} for i in range(offset, min(offset + 2, 3))]
        return {"data": {"jobs": rows, "total": 3}}

    page = ('<script type="application/ld+json">{"@type": "JobPosting", "description": "<p>Ship <b>it</b></p>",'
            ' "datePosted": "2026-10-01"}</script>')
    c = make({"api/jobs": jobs, "/jobs/j0": page})
    result = c.fetch_jobs("acme")
    assert [j.external_id for j in result] == ["j0", "j1", "j2"]
    assert result[0].url == "https://acme.example/jobs/j0" and result[0].location == "Gdańsk, Poland; Remote"
    assert result[1].location == "Gdańsk, Poland"
    details = c.fetch_details("acme", "j0")
    assert details.description == "Ship it" and details.posted_at.month == 10


def test_unknown_feed_is_a_clear_error():
    with pytest.raises(ValueError, match="No feed named"):
        make({}).fetch_jobs("does-not-exist")


def test_detector_counts_feeds(monkeypatch):
    monkeypatch.setattr(FeedConnector, "count", lambda self, board_id: 305)
    with BoardDetector(client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))) as d:
        hit = d.probe("atlassian", "atlassian")
    assert (hit.provider, hit.job_count) == ("atlassian", 305)
