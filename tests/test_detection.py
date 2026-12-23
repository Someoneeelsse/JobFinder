import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.catalog import KNOWN_COMPANIES, companies_in, find_known, seed_companies
from app.connectors.workday import parse_board_id
from app.models import Base, Company
from app.services.detection import BoardDetector, candidate_slugs, parse_board_url


@pytest.mark.parametrize("url, expected", [
    ("https://boards.greenhouse.io/stripe", ("greenhouse", "stripe")),
    ("https://job-boards.greenhouse.io/anthropic/jobs/123", ("greenhouse", "anthropic")),
    ("job-boards.eu.greenhouse.io/monzo", ("greenhouse", "monzo")),
    ("https://boards.greenhouse.io/embed/job_board?for=figma&b=x", ("greenhouse", "figma")),
    ("https://boards-api.greenhouse.io/v1/boards/lyft/jobs", ("greenhouse", "lyft")),
    ("https://jobs.lever.co/palantir/abc-123", ("lever", "palantir")),
    ("https://api.lever.co/v0/postings/spotify?mode=json", ("lever", "spotify")),
    ("https://jobs.ashbyhq.com/openai/some-job-id", ("ashby", "openai")),
    ("https://api.ashbyhq.com/posting-api/job-board/notion", ("ashby", "notion")),
    ("https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite",
     ("workday", "nvidia.wd5/NVIDIAExternalCareerSite")),
    ("https://intel.wd1.myworkdayjobs.com/External/job/US-Santa-Clara/Engineer_JR1",
     ("workday", "intel.wd1/External")),
    ("https://sec.wd3.myworkdayjobs.com/wday/cxs/sec/Samsung_Careers/jobs",
     ("workday", "sec.wd3/Samsung_Careers")),
    ("https://nvidia.wd5.myworkdayjobs.com/", None),
    ("https://stripe.com/jobs", None),
    ("https://jobs.lever.co/", None),
])
def test_parse_board_url(url, expected):
    assert parse_board_url(url) == expected


def test_candidate_slugs():
    slugs = candidate_slugs("Scale AI, Inc.")
    assert slugs[0] == "scaleai"
    assert "scale-ai" in slugs and "scale" in slugs
    assert "grafanalabs" in candidate_slugs("Grafana Labs")
    assert "grafana" in candidate_slugs("Grafana Labs")
    assert len(slugs) == len(set(slugs))
    assert candidate_slugs("   ") == []


def _fake_client(boards):
    def handler(request: httpx.Request):
        url = str(request.url)
        for (provider, slug), count in boards.items():
            jobs = [{"id": i} for i in range(count)]
            if provider == "greenhouse" and f"/boards/{slug}/jobs" in url:
                return httpx.Response(200, json={"jobs": jobs})
            if provider == "lever" and f"/postings/{slug}?" in url:
                return httpx.Response(200, json=jobs)
            if provider == "ashby" and url.endswith(f"/job-board/{slug}"):
                return httpx.Response(200, json={"jobs": jobs})
        return httpx.Response(404, json={"error": "not found"})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_detect_prefers_exact_slug_and_skips_empty_boards():
    client = _fake_client({
        ("ashby", "acme"): 12,
        ("greenhouse", "acme"): 0,
        ("greenhouse", "acmehq"): 40,
    })
    with BoardDetector(client=client) as detector:
        hits = detector.detect("Acme")
    assert [(h.provider, h.board_id) for h in hits] == [("ashby", "acme"), ("greenhouse", "acmehq")]
    assert hits[0].job_count == 12


def test_detect_from_url_trusts_empty_board():
    client = _fake_client({("lever", "acme"): 0})
    with BoardDetector(client=client) as detector:
        best = detector.detect_best("https://jobs.lever.co/acme")
    assert (best.provider, best.board_id, best.job_count) == ("lever", "acme", 0)


def test_detect_nothing_found():
    with BoardDetector(client=_fake_client({})) as detector:
        assert detector.detect_best("Nonexistent Co") is None


def test_catalog_is_valid():
    total = len(KNOWN_COMPANIES)
    assert total == 108
    from app.services.ingestion import CONNECTORS
    assert {c.provider for c in KNOWN_COMPANIES} <= set(CONNECTORS)
    assert len({(c.provider, c.board_id) for c in KNOWN_COMPANIES}) == total
    assert len({c.name.lower() for c in KNOWN_COMPANIES}) == total
    assert all(c.category == "AI" for c in companies_in(["ai"]))
    for c in KNOWN_COMPANIES:
        if c.provider == "workday":
            parse_board_id(c.board_id)


def test_find_known():
    assert find_known("nvidia").board_id == "nvidia.wd5/NVIDIAExternalCareerSite"
    assert find_known("Scale-AI").name == "Scale AI"
    assert find_known("Not A Company") is None


def test_seed_is_idempotent():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Company(name="Stripe (manual)", provider="greenhouse", board_id="stripe"))
        session.commit()
        first = seed_companies(session)
        second = seed_companies(session)
        total = len(KNOWN_COMPANIES)
        assert len(first["added"]) == total - 1 and first["skipped"] == 1
        assert second["added"] == [] and second["skipped"] == total
        assert len(session.scalars(select(Company)).all()) == total


def test_names_from_board_ids():
    from app.services.detection import name_from_board_id
    assert name_from_board_id("scale-ai") == "Scale Ai"
    assert name_from_board_id("nvidia.wd5/Site") == "Nvidia"
    assert name_from_board_id("eu/olx") == "Olx"
