import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.importer import (
    IMPORT_SOURCE, ImportResult, ListEntry, _board_links, add_found, detect_entry, parse_list,
)
from app.models import Base, Company
from app.services.detection import Detection

LIST = """# Heading that is ignored
- [Zapier](https://zapier.com/jobs/) | Remote | Recruiter interview, take-home project
- [Adyen](https://www.adyen.com) | Amsterdam, NL | Take-home assignment
- [Zapier](https://duplicate.example) | dup
- [Direct](https://jobs.lever.co/direct-co) | Berlin
not a list line
"""


def test_parse_list():
    entries = parse_list(LIST)
    assert [e.name for e in entries] == ["Zapier", "Adyen", "Direct"]
    assert entries[0].url == "https://zapier.com/jobs/" and entries[0].locations == "Remote"
    assert entries[0].notes == "Recruiter interview, take-home project"


def test_board_links_from_page():
    page = ('<a href="https://boards.greenhouse.io/acme">Jobs</a> <script src="https://boards.greenhouse.io/embed/js">'
            '</script> <a href="https://jobs.eu.lever.co/acme/123">x</a> <a href="https://example.com">y</a>')
    assert _board_links(page) == [("greenhouse", "acme"), ("lever", "eu/acme")]


class FakeDetector:
    def __init__(self, boards, board_names=None):
        self.boards = boards
        self.probed = []
        names = board_names or {}

        def handler(request):
            slug = str(request.url).split("/boards/")[-1].split("/")[0]
            if str(request.url).endswith(f"/boards/{slug}"):
                return httpx.Response(200, json={"name": names.get(slug, "")})
            return httpx.Response(200, json={"jobs": []})
        self.client = httpx.Client(transport=httpx.MockTransport(handler))

    def probe(self, provider, board):
        self.probed.append((provider, board))
        count = self.boards.get((provider, board))
        return Detection(provider, board, count) if count is not None else None


def page_client(html_by_url):
    def handler(request):
        html = html_by_url.get(str(request.url))
        return httpx.Response(200, text=html) if html is not None else httpx.Response(404, text="")
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_detect_prefers_page_links_over_name_guess():
    entry = ListEntry("Acme", "https://acme.com/careers")
    client = page_client({"https://acme.com/careers": '<a href="https://jobs.ashbyhq.com/acme-inc">Open roles</a>'})
    detector = FakeDetector({("ashby", "acme-inc"): 12, ("greenhouse", "acme"): 99})
    result = detect_entry(entry, detector, client)
    assert (result.provider, result.board_id, result.job_count, result.method) == ("ashby", "acme-inc", 12, "page")
    assert ("greenhouse", "acme") not in detector.probed


def test_detect_falls_back_to_name_and_reports_other_systems():
    entry = ListEntry("Grafana Labs", "https://grafana.com/careers")
    client = page_client({"https://grafana.com/careers": '<iframe src="https://apply.workable.com/x"></iframe>'})
    detector = FakeDetector({("greenhouse", "grafanalabs"): 140, ("lever", "grafana-labs"): 0},
                            board_names={"grafanalabs": "Grafana Labs"})
    result = detect_entry(entry, detector, client)
    assert (result.provider, result.board_id, result.method) == ("greenhouse", "grafanalabs", "name")
    assert result.verified and result.other_ats == ["workable"]


def test_name_guess_for_a_different_company_is_unconfirmed():
    entry = ListEntry("Able", "https://able.co/careers")
    detector = FakeDetector({("greenhouse", "able"): 5}, board_names={"able": "Able Health Inc"})
    result = detect_entry(entry, detector, page_client({}))
    assert result.found and result.verified
    detector = FakeDetector({("greenhouse", "able"): 5}, board_names={"able": "Totally Other Co"})
    assert detect_entry(entry, detector, page_client({})).verified is False


def test_detect_nothing_found():
    result = detect_entry(ListEntry("Nobody", "https://nobody.example"), FakeDetector({}), page_client({}))
    assert not result.found and result.page_status == "404"


def test_add_found_skips_existing_and_keeps_metadata():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(Company(name="Old", provider="greenhouse", board_id="acme"))
        session.commit()
        results = [
            ImportResult("Acme", "https://acme.com", provider="greenhouse", board_id="acme", job_count=3),
            ImportResult("Zapier", "https://zapier.com/jobs/", locations="Remote", notes="Take-home",
                         provider="ashby", board_id="zapier", job_count=10),
            ImportResult("Ghost", "https://ghost.example"),
            ImportResult("Maybe", "https://maybe.example", provider="lever", board_id="maybe", job_count=2,
                         method="name", verified=False),
        ]
        assert add_found(session, results) == {"added": ["Zapier"], "unverified": ["Maybe"], "skipped": 1}
        zapier = session.scalar(select(Company).where(Company.name == "Zapier"))
        assert (zapier.source, zapier.category) == (IMPORT_SOURCE, None)
        assert zapier.notes == "Remote | Take-home" and zapier.website == "https://zapier.com/jobs/"
        assert add_found(session, results, include_unverified=True)["added"] == ["Maybe"]
        maybe = session.scalar(select(Company).where(Company.name == "Maybe"))
        assert maybe.category is None
        stripe = add_found(session, [ImportResult("Stripe", "https://stripe.com/jobs", provider="greenhouse",
                                                  board_id="stripe", job_count=5)])
        assert stripe["added"] == ["Stripe"]
        assert session.scalar(select(Company).where(Company.name == "Stripe")).category == "Fintech"


def ashby_client(org_name, website, descriptions=("We build things",)):
    def handler(request):
        url = str(request.url)
        if url.startswith("https://jobs.ashbyhq.com/"):
            return httpx.Response(200, text=f'<script>{{"name":"{org_name}","publicWebsite":"{website}"}}</script>')
        if "posting-api/job-board" in url:
            return httpx.Response(200, json={"jobs": [{"descriptionPlain": d} for d in descriptions]})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


import pytest

from app.importer import _confirm_board


@pytest.mark.parametrize("entry, org, website, expected", [
    (ListEntry("Ramp Network", "https://ramp.network/careers"), "Ramp", "https://ramp.com", False),
    (ListEntry("Doctolib", "https://about.doctolib.fr"), "Doctolib", "https://careers.doctolib.com/", True),
    (ListEntry("Docplanner", "https://docplanner.tech/careers"), "Docplanner", "https://www.docplanner.com", True),
    (ListEntry("Nubank", "https://nubank.workable.com"), "Nubank", "https://nubank.com.br", True),
    (ListEntry("Snyk", "https://snyk.io/jobs"), "Snyk", "https://snyk.io/", True),
    (ListEntry("Applied", "https://www.beapplied.com"), "Applied Intuition", "https://www.appliedintuition.com", False),
])
def test_confirm_with_ashby_website(entry, org, website, expected):
    assert _confirm_board(ashby_client(org, website), entry, "ashby", "x") is expected


def test_confirm_ignores_links_on_the_job_system_itself(monkeypatch):
    monkeypatch.setattr("app.importer._connector_identity", lambda provider, board: (
        "", "https://swmansion.pinpointhq.com/en/postings/1 Vape tattooed gentrify pug"))
    assert _confirm_board(None, ListEntry("Software Mansion", "https://swmansion.com/careers"),
                          "pinpoint", "swmansion") is False
    monkeypatch.setattr("app.importer._connector_identity", lambda provider, board: (
        "", "https://careers.spacelift.io/jobs/1-platform Build infra"))
    assert _confirm_board(None, ListEntry("Spacelift", "https://spacelift.io/careers"),
                          "teamtailor", "spacelift") is True


def test_source_name_comes_from_the_list_file():
    from pathlib import Path

    from app.importer import source_for

    assert source_for(Path("hiring_without_whiteboards.md")) == IMPORT_SOURCE
    assert source_for(Path("Downloads/design_studios.md")) == "Design studios"
