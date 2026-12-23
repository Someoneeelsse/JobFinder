import httpx
import pytest

from app.connectors.base import RateLimited
from app.connectors.more_ats import (
    BambooHRConnector, PersonioConnector, PinpointConnector, RecruiteeConnector, SmartRecruitersConnector,
    TeamtailorConnector, TraffitConnector, WorkableConnector,
)


def make(cls, routes):
    def handler(request):
        url = str(request.url)
        for part, body in routes.items():
            if part in url:
                body = body(url) if callable(body) else body
                if isinstance(body, httpx.Response):
                    return body
                if isinstance(body, str):
                    return httpx.Response(200, text=body)
                return httpx.Response(200, json=body)
        return httpx.Response(404, json={})
    connector = cls.__new__(cls)
    connector.client = httpx.Client(transport=httpx.MockTransport(handler))
    return connector


TEAMTAILOR_RSS = """<?xml version="1.0"?><rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel>
<title>Spacelift</title><item><title>Platform Engineer</title>
<description>&lt;p&gt;Build &lt;b&gt;infra&lt;/b&gt;&lt;/p&gt;</description>
<pubDate>Tue, 27 Oct 2026 15:11:19 +0100</pubDate><link>https://careers.spacelift.io/jobs/1-platform</link>
<remoteStatus>fully</remoteStatus><guid>abc-1</guid>
<tt:locations><tt:location><tt:name>Warsaw office</tt:name><tt:city>Warsaw</tt:city><tt:country>Poland</tt:country>
</tt:location></tt:locations><tt:department>Engineering</tt:department></item></channel></rss>"""


def test_teamtailor():
    c = make(TeamtailorConnector, {"spacelift.teamtailor.com/jobs.rss": TEAMTAILOR_RSS})
    job = c.fetch_jobs("spacelift")[0]
    assert (job.external_id, job.title, job.department) == ("abc-1", "Platform Engineer", "Engineering")
    assert job.location == "Warsaw, Poland; Remote" and job.description == "Build infra"
    assert job.posted_at.year == 2026 and c.company_name == "Spacelift"


def test_workable_list_and_details():
    c = make(WorkableConnector, {
        "/api/v1/widget/accounts/netguru": {"name": "Netguru", "jobs": [{
            "title": "Python Dev", "shortcode": "ABC123", "url": "https://apply.workable.com/j/ABC123",
            "telecommuting": True, "department": "Engineering", "employment_type": "Full-time",
            "published_on": "2026-11-01", "locations": [{"city": "Poznań", "region": "Wielkopolskie",
                                                        "country": "Poland", "hidden": False}]}]},
        "/api/v2/accounts/netguru/jobs/ABC123": {"description": "<p>Code</p>", "requirements": "<ul><li>Python</li></ul>"},
    })
    job = c.fetch_jobs("netguru")[0]
    assert job.location == "Poznań, Wielkopolskie, Poland; Remote" and job.description is None
    assert c.company_name == "Netguru"
    assert c.fetch_details("netguru", "ABC123").description == "Code\n\n• Python"


def test_recruitee():
    c = make(RecruiteeConnector, {"11bitstudios.recruitee.com/api/offers/": {"offers": [{
        "id": 7, "title": "Animator", "careers_url": "https://11bitstudios.recruitee.com/o/animator",
        "company_name": "11 bit studios", "published_at": "2026-11-09 15:11:23 UTC", "remote": False,
        "locations": [{"city": "Warszawa", "country": "Poland"}], "department": "Art",
        "employment_type_code": "fulltime_permanent", "description": "<p>Animate</p>", "requirements": "<p>Maya</p>"}]}})
    job = c.fetch_jobs("11bitstudios")[0]
    assert job.location == "Warszawa, Poland" and job.employment_type == "fulltime permanent"
    assert job.description == "Animate\n\nMaya" and job.posted_at.day == 9 and c.company_name == "11 bit studios"


def test_smartrecruiters_paging_and_details():
    def page(url):
        offset = int(url.split("offset=")[1])
        return {"totalFound": 150, "content": [{
            "id": str(i), "name": f"Courier {i}", "company": {"identifier": "InPost", "name": "InPost"},
            "releasedDate": "2026-11-16T08:29:05.748Z",
            "location": {"city": "Kraków", "country": "pl", "fullLocation": "Kraków, , Poland", "remote": False},
            "typeOfEmployment": {"label": "Full-time"}, "department": {}, "function": {"label": "Logistics"},
        } for i in range(offset, min(offset + 100, 150))]}
    c = make(SmartRecruitersConnector, {"/postings/5": {"jobAd": {"sections": {
        "jobDescription": {"text": "<p>Deliver</p>"}, "qualifications": {"text": "<p>License</p>"}}}},
        "/postings?limit=100": page})
    jobs = c.fetch_jobs("inpost")
    assert len(jobs) == 150 and c.last_fetch_complete and c.company_name == "InPost"
    assert jobs[0].url == "https://jobs.smartrecruiters.com/InPost/0" and jobs[0].location == "Kraków, Poland"
    assert jobs[0].department == "Logistics"
    assert c.fetch_details("inpost", "5").description == "Deliver\n\nLicense"


def test_traffit():
    c = make(TraffitConnector, {"stxnext.traffit.com/public/job_posts/published": [{
        "url": "https://stxnext.traffit.com/public/an/979", "id": 714, "valid_start": "2026-09-21 12:35:31",
        "advert": {"name": "Delivery Manager", "locations": [{"locality": "Poznań", "country": "Polska", "iso": "pl"}],
                   "values": [{"field_id": "description", "value": "<p>Lead</p>"},
                              {"field_id": "requirements", "value": "<p>Praca zdalna możliwa</p>"}]}}]})
    job = c.fetch_jobs("stxnext")[0]
    assert (job.external_id, job.title) == ("714", "Delivery Manager")
    assert job.location == "Poznań, Polska; Remote" and job.posted_at.month == 9


def test_pinpoint_bamboohr_personio():
    pin = make(PinpointConnector, {"postings.json": {"data": [{
        "id": "1", "title": "Engineer", "url": "https://x.pinpointhq.com/en/postings/1", "workplace_type": "remote",
        "location": {"city": "Gdańsk", "name": "Gdańsk office"}, "job": {"department": {"name": "Tech"}},
        "employment_type_text": "Full Time", "description": "<p>Hi</p>"}]}})
    job = pin.fetch_jobs("x")[0]
    assert job.location == "Gdańsk; Remote" and job.department == "Tech"

    bamboo = make(BambooHRConnector, {
        "/careers/list": {"result": [{"id": "162", "jobOpeningName": "QA", "departmentLabel": "QA",
                                      "employmentStatusLabel": "Full-Time", "location": {"city": "Kraków"},
                                      "atsLocation": {"country": "Poland"}, "isRemote": None}]},
        "/careers/162/detail": {"result": {"jobOpening": {"description": "<p>Test</p>", "datePosted": "2026-10-01"}}},
    })
    job = bamboo.fetch_jobs("miquido")[0]
    assert job.url == "https://miquido.bamboohr.com/careers/162" and job.location == "Kraków, Poland"
    details = bamboo.fetch_details("miquido", "162")
    assert details.description == "Test" and details.posted_at.month == 10

    xml = """<?xml version="1.0"?><workzag-jobs><position><id>9</id><subcompany>Acme GmbH</subcompany>
    <office>Berlin</office><additionalOffices><office>Warsaw</office></additionalOffices><department>Tech</department>
    <name>Backend Dev</name><jobDescriptions><jobDescription><name>Your role</name><value>&lt;p&gt;Go&lt;/p&gt;</value>
    </jobDescription></jobDescriptions><employmentType>permanent</employmentType><schedule>full-time</schedule>
    <createdAt>2026-11-11T17:43:42+00:00</createdAt></position></workzag-jobs>"""
    personio = make(PersonioConnector, {"acme.jobs.personio.de/xml": xml})
    job = personio.fetch_jobs("acme")[0]
    assert job.location == "Berlin; Warsaw" and job.url == "https://acme.jobs.personio.de/job/9"
    assert "Your role" in job.description and "Go" in job.description and personio.company_name == "Acme GmbH"


def test_rate_limit_retries_then_gives_up(monkeypatch):
    monkeypatch.setattr("app.connectors.base.time.sleep", lambda s: None)
    calls = {"n": 0}

    def limited(url):
        calls["n"] += 1
        return httpx.Response(429, headers={"retry-after": "1"})

    c = make(RecruiteeConnector, {"recruitee.com": limited})
    with pytest.raises(RateLimited):
        c.fetch_jobs("acme")
    assert calls["n"] == 3
    c.quick = True
    calls["n"] = 0
    with pytest.raises(RateLimited):
        c.fetch_jobs("acme")
    assert calls["n"] == 1
