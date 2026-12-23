"""SolidJobs (app/connectors/solidjobs.py), with fake HTTP."""
import json

import httpx
import pytest

from app.config import settings
from app.connectors.solidjobs import SolidJobsConnector, looks_it, offer_ids


def posting(title, employer="Scalo", valid="2099-01-01T00:00:00+01:00", kind="CONTRACTOR"):
    return {
        "@context": "https://schema.org", "@type": "JobPosting", "title": title, "datePosted": "2026-11-20",
        "validThrough": valid, "employmentType": kind, "description": "<p>Build things in Java.</p>",
        "hiringOrganization": {"@type": "Organization", "name": employer, "sameAs": "https://scalo.pl"},
        "jobLocation": {"@type": "Place", "address": {"addressLocality": "Warszawa", "addressCountry": "PL"}},
        "baseSalary": {"@type": "MonetaryAmount", "currency": "PLN",
                       "value": {"minValue": 20000, "maxValue": 26000, "unitText": "MONTH"}},
    }


def page(data):
    return f'<html><script type="application/ld+json">{json.dumps(data)}</script></html>'


def sitemap(urls):
    return "<urlset>" + "".join(f"<url><loc>{u}</loc><lastmod>2026-11-20</lastmod></url>" for u in urls) + "</urlset>"


JAVA = "https://solid.jobs/offer/40001/scalo-java-developer"
ACCOUNTING = "https://solid.jobs/offer/40002/tauron-specjalista-ds-ksiegowosci"
OLD = "https://solid.jobs/offer/39000/acme-python-developer"


def test_addresses():
    assert set(offer_ids(sitemap([JAVA, ACCOUNTING, "https://solid.jobs/blog/x"]))) == {"40001", "40002"}
    assert looks_it(JAVA) and not looks_it(ACCOUNTING)
    assert not looks_it("https://solid.jobs/offer/1/level-work-mechanik-linii-produkcyjnych-m-k")
    assert looks_it("https://solid.jobs/offer/2/acme-embedded-software-engineer")


@pytest.fixture
def connector(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "state_dir", str(tmp_path))
    monkeypatch.setattr(settings, "solidjobs_delay_seconds", 0)
    state = {"urls": [JAVA, ACCOUNTING, OLD], "read": []}
    pages = {JAVA: posting("Java Developer"), ACCOUNTING: posting("Księgowa", "Tauron", kind="FULL_TIME"),
             OLD: posting("Python Developer", "Acme", valid="2020-01-01T00:00:00+01:00")}

    def handler(request: httpx.Request):
        url = str(request.url)
        if url.endswith("sitemap-offers.xml"):
            return httpx.Response(200, text=sitemap(state["urls"]))
        state["read"].append(url)
        return httpx.Response(200, text=page(pages[url]))

    c = SolidJobsConnector()
    c.client = httpx.Client(transport=httpx.MockTransport(handler))
    return c, state


def test_reads_it_offers_once_and_drops_closed_ones(connector):
    c, state = connector
    jobs = c.fetch_jobs("it")
    assert [j.external_id for j in jobs] == ["40001"]
    job = jobs[0]
    assert (job.employer, job.salary, job.employment_type, job.location) == (
        "Scalo", "20,000–26,000 PLN/month", "Contractor", "Warszawa, Poland")
    assert ACCOUNTING not in state["read"] and len(state["read"]) == 2

    state["read"].clear()
    assert len(c.fetch_jobs("it")) == 1 and state["read"] == []

    state["urls"] = [ACCOUNTING]
    assert c.fetch_jobs("it") == [] and c.last_fetch_complete is True
    assert [j.title for j in c.fetch_jobs("all")] == ["Księgowa"]


def test_page_limit(connector, monkeypatch):
    c, state = connector
    monkeypatch.setattr(settings, "solidjobs_pages_per_run", 1)
    c.fetch_jobs("all")
    assert c.pending_pages == 2 and state["read"] == [ACCOUNTING]


def test_known_consultancies_are_left_out_unread(connector):
    c, state = connector
    c.skip_rules = {"scalo": True}
    assert c.fetch_jobs("it") == [] and state["read"] == [OLD] and c.skipped_offers == 1
