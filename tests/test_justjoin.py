"""JustJoin.it connector, against canned sitemap and offer pages (no network)."""
import json

import httpx
import pytest

from app.config import settings
from app.connectors.justjoin import JustJoinConnector, offer_category, parse_offer_page

POSTING = {
    "@context": "https://schema.org/", "@type": "JobPosting",
    "title": "Senior DevOps Engineer – Infrastructure Oriented",
    "hiringOrganization": {"@type": "Organization", "name": "Link Group"},
    "jobLocation": {"@type": "Place", "address": {"addressCountry": "pl", "addressLocality": "Warszawa"}},
    "jobLocationType": "TELECOMMUTE",
    "employmentType": ["FULL_TIME", "CONTRACTOR"],
    "datePosted": "2026-11-18T09:05:08.4714522Z",
    "baseSalary": {"@type": "MonetaryAmount", "currency": "PLN",
                   "value": {"@type": "QuantitativeValue", "unitText": "MONTH", "minValue": 32000, "maxValue": 40000}},
    "description": "<p>Terraform, Kubernetes, AWS.</p>",
}


def page(posting=POSTING):
    return f'<html><script type="application/ld+json">{json.dumps(posting)}</script></html>'


def sitemap(slugs):
    urls = "".join(f"<url><loc>https://justjoin.it/job-offer/{s}</loc><lastmod>2026-11-1{i}T10:00:00Z</lastmod></url>"
                   for i, s in enumerate(slugs))
    return f'<?xml version="1.0"?><urlset>{urls}</urlset>'


def test_parse_offer_page():
    data = parse_offer_page(page())
    assert data["title"] == "Senior DevOps Engineer – Infrastructure Oriented"
    assert data["employer"] == "Link Group"
    assert data["location"] == "Warszawa, Poland; Remote"
    assert data["salary"] == "32,000–40,000 PLN/month"
    assert data["employment_type"] == "Full Time, Contractor"
    assert parse_offer_page("<html>no data</html>") is None


def test_offer_category():
    assert offer_category("link-group-senior-devops-engineer-warszawa-devops") == "devops"
    assert offer_category("fibertide-senior-sre-wroclaw-architecture-232b83ef") == "architecture"


@pytest.fixture
def connector(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "state_dir", str(tmp_path))
    monkeypatch.setattr(settings, "justjoin_delay_seconds", 0)
    state = {"slugs": ["acme-java-dev-warszawa-java", "acme-pm-warszawa-pm", "beta-python-dev-krakow-python"],
             "pages": []}

    def handler(request: httpx.Request):
        url = str(request.url)
        if url.endswith("active-jobs.xml"):
            return httpx.Response(200, text='<sitemapindex><sitemap><loc>https://justjoin.it/sm/part0.xml</loc></sitemap></sitemapindex>')
        if url.endswith("part0.xml"):
            return httpx.Response(200, text=sitemap(state["slugs"]))
        slug = url.rsplit("/", 1)[-1]
        state["pages"].append(slug)
        return httpx.Response(200, text=page({**POSTING, "title": f"Title of {slug}"}))

    c = JustJoinConnector()
    c.client = httpx.Client(transport=httpx.MockTransport(handler))
    return c, state


def test_reads_only_chosen_categories_and_only_new_pages(connector, monkeypatch):
    c, state = connector
    jobs = c.fetch_jobs("java,python")
    assert sorted(j.external_id for j in jobs) == ["acme-java-dev-warszawa-java", "beta-python-dev-krakow-python"]
    job = next(j for j in jobs if "java" in j.external_id)
    assert (job.employer, job.salary, job.department) == ("Link Group", "32,000–40,000 PLN/month", "Java")
    assert len(state["pages"]) == 2

    state["pages"].clear()
    assert len(c.fetch_jobs("java,python")) == 2
    assert state["pages"] == []

    state["slugs"] = ["acme-java-dev-warszawa-java"]
    assert [j.external_id for j in c.fetch_jobs("java,python")] == ["acme-java-dev-warszawa-java"]
    assert c.last_fetch_complete is True


def test_page_limit_per_fetch(connector, monkeypatch):
    c, state = connector
    monkeypatch.setattr(settings, "justjoin_pages_per_run", 1)
    assert len(c.fetch_jobs("all")) == 1 and c.pending_pages == 2
    assert len(c.fetch_jobs("all")) == 2
    assert len(c.fetch_jobs("all")) == 3


def test_contract_comes_from_the_salary_labels_not_the_structured_data():
    from app.connectors.justjoin import contract_labels
    from app.contracts import contract_for
    b2b_only = '<span>15 000 - 20 000</span><span class="x">Net per month - B2B</span>'
    both = '<span>Gross per month - Permanent</span><span>Net per hour - B2B</span>'
    mandate = '<span class="y">Gross per month - Mandate</span>'
    assert contract_labels(b2b_only) == ["B2B"]
    assert contract_labels(both) == ["Permanent", "B2B"]
    assert contract_labels(mandate) == ["Mandate contract"]
    assert contract_for("justjoin", "B2B", "") == "b2b"
    assert contract_for("justjoin", "Permanent, B2B", "") == "both"


def test_known_consultancies_and_agencies_are_left_out_unread(connector):
    c, state = connector
    c.skip_rules = {"acme": True, "beta": False}
    assert [j.external_id for j in c.fetch_jobs("all")] == ["beta-python-dev-krakow-python"]
    assert state["pages"] == ["beta-python-dev-krakow-python"] and c.skipped_offers == 2


def test_skip_offer_and_name_slug():
    from app.connectors.base import name_slug, skip_offer
    assert name_slug("Capgemini Polska") == "capgemini-polska"
    assert name_slug("Łódzka Spółka S.A.") == "lodzka-spolka-s-a"
    rules = {"link": True, "link-group": False, "sii-polska": True}
    assert skip_offer("link-senior-java-warszawa-java", rules)
    assert not skip_offer("link-group-senior-devops-engineer-warszawa-devops", rules)
    assert skip_offer("sii-polska-java-developer-gdansk-java", rules)
    assert not skip_offer("siili-java-developer-gdansk-java", rules)
    assert not skip_offer("anything", None)
