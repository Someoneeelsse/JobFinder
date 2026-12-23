"""Import a markdown list of companies and find their job boards."""
from __future__ import annotations

import csv
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

import httpx

from app.catalog import find_known
from app.config import settings
from app.services.detection import BoardDetector, Detection, candidate_slugs, parse_board_url

_LINE = re.compile(r"^\s*[-*]\s*\[(?P<name>[^\]]+)\]\((?P<url>[^)\s]+)\)\s*(?:\|\s*(?P<loc>[^|]*))?(?:\|\s*(?P<notes>.*))?$")
_URL = re.compile(r"https?://[^\s\"'<>()\\]+", re.I)
_SUPPORTED_HOSTS = re.compile(r"greenhouse\.io|lever\.co|ashbyhq\.com|myworkdayjobs\.com|teamtailor\.com|"
                              r"recruitee\.com|traffit\.com|pinpointhq\.com|bamboohr\.com|jobs\.personio\.|"
                              r"apply\.workable\.com|smartrecruiters\.com", re.I)
_OTHER_ATS = {
    "workable": r"apply\.workable\.com", "teamtailor": r"\.teamtailor\.com", "bamboohr": r"\.bamboohr\.com",
    "recruitee": r"\.recruitee\.com", "personio": r"\.jobs\.personio\.", "smartrecruiters": r"smartrecruiters\.com",
    "pinpoint": r"\.pinpointhq\.com", "rippling": r"ats\.rippling\.com", "breezy": r"\.breezy\.hr",
    "jobvite": r"jobs\.jobvite\.com", "icims": r"\.icims\.com", "homerun": r"\.homerun\.co",
}
_OTHER_RE = {name: re.compile(pattern, re.I) for name, pattern in _OTHER_ATS.items()}

IMPORT_SOURCE = "Hiring without whiteboards"


@dataclass
class ListEntry:
    name: str
    url: str
    locations: str = ""
    notes: str = ""


@dataclass
class ImportResult:
    name: str
    url: str
    locations: str = ""
    notes: str = ""
    provider: str | None = None
    board_id: str | None = None
    job_count: int = 0
    method: str | None = None
    other_ats: list[str] = field(default_factory=list)
    page_status: str | None = None
    verified: bool = True

    @property
    def found(self) -> bool:
        return bool(self.provider and self.board_id)


def parse_list(text: str) -> list[ListEntry]:
    entries, seen = [], set()
    for line in text.splitlines():
        match = _LINE.match(line.strip())
        if not match:
            continue
        name = match["name"].strip()
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        entries.append(ListEntry(name=name, url=match["url"].strip(),
                                 locations=(match["loc"] or "").strip(), notes=(match["notes"] or "").strip()))
    return entries


def _board_links(text: str) -> list[tuple[str, str]]:
    pairs = []
    for url in _URL.findall(text):
        if not _SUPPORTED_HOSTS.search(url):
            continue
        parsed = parse_board_url(url.rstrip(".,;"))
        if parsed and parsed not in pairs and parsed[1].lower() not in {"embed", "jobs", "js", "api"}:
            pairs.append(parsed)
    return pairs[:6]


def detect_entry(entry: ListEntry, detector: BoardDetector, page_client: httpx.Client) -> ImportResult:
    result = ImportResult(**asdict(entry))
    candidates: list[tuple[str, str, str]] = []

    direct = parse_board_url(entry.url)
    if direct:
        candidates.append((*direct, "url"))

    if entry.url:
        try:
            response = page_client.get(entry.url)
            result.page_status = str(response.status_code)
            page = f"{entry.url} {response.url} {response.text[:2_000_000]}"
            candidates += [(p, b, "page") for p, b in _board_links(page)]
            result.other_ats = [name for name, rx in _OTHER_RE.items() if rx.search(page)]
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            result.page_status = type(exc).__name__

    best: Detection | None = None
    best_method = None
    for provider, board_id, method in candidates:
        hit = detector.probe(provider, board_id)
        if hit and (best is None or hit.job_count > best.job_count):
            best, best_method = hit, method

    if best is None or best.job_count == 0:
        name_hits = []
        for slug in _guess_slugs(entry):
            for provider, board in [("greenhouse", slug), ("lever", slug), ("lever", f"eu/{slug}"), ("ashby", slug),
                                    *((p, slug) for p in NAME_GUESS_PROVIDERS)]:
                hit = detector.probe(provider, board)
                if hit and hit.job_count > 0:
                    name_hits.append(hit)
        if name_hits:
            best = max(name_hits, key=lambda h: h.job_count)
            best_method = "name"

    if best is not None:
        result.provider, result.board_id, result.job_count, result.method = (
            best.provider, best.board_id, best.job_count, best_method)
        if best_method == "name":
            result.verified = _confirm_board(detector.client, entry, best.provider, best.board_id)
    return result


NAME_GUESS_PROVIDERS = ("teamtailor", "recruitee", "smartrecruiters", "traffit", "bamboohr", "personio")


def _guess_slugs(entry: ListEntry) -> list[str]:
    from urllib.parse import urlparse

    name = re.sub(r"\b(poland|polska|group|grupa)\b", "", entry.name, flags=re.I)
    slugs = candidate_slugs(name)[:2]
    if not _ATS_LINK.match(entry.url.lower()):
        host_parts = [p for p in (urlparse(entry.url).hostname or "").lower().split(".")
                      if p not in ("www", "careers", "career", "kariera", "jobs", "corporate", "inside", "group")]
        if len(host_parts) >= 2 and len(host_parts[0]) > 2:
            slugs.append(host_parts[0])
    return list(dict.fromkeys(s for s in slugs if s))


def _connector_identity(provider: str, board_id: str) -> tuple[str, str]:
    from app.services.ingestion import CONNECTORS

    connector_cls = CONNECTORS.get(provider)
    if connector_cls is None:
        return "", ""
    connector = connector_cls()
    try:
        jobs = connector.fetch_jobs(board_id)
    except Exception:
        return "", ""
    finally:
        connector.close()
    text = " ".join(f"{j.url} {(j.description or '')[:3000]}" for j in jobs[:8])
    return connector.company_name or "", text


def _norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _confirm_board(client: httpx.Client, entry: ListEntry, provider: str, board_id: str) -> bool:
    from app.connectors.lever import lever_api_url

    board_name, board_site, text = "", "", ""
    try:
        if provider == "greenhouse":
            board_name = client.get(f"https://boards-api.greenhouse.io/v1/boards/{board_id}").json().get("name", "")
            jobs = client.get(f"https://boards-api.greenhouse.io/v1/boards/{board_id}/jobs?content=true").json()
            text = " ".join(j.get("absolute_url", "") + " " + (j.get("content") or "")[:4000]
                            for j in jobs.get("jobs", [])[:5])
        elif provider == "ashby":
            page = client.get(f"https://jobs.ashbyhq.com/{board_id}").text
            site = re.search(r'"publicWebsite"\s*:\s*"([^"]+)"', page)
            name = re.search(r'"name"\s*:\s*"([^"]+)",\s*"publicWebsite"', page)
            board_site = site.group(1) if site else ""
            board_name = name.group(1) if name else ""
            jobs = client.get(f"https://api.ashbyhq.com/posting-api/job-board/{board_id}").json().get("jobs", [])
            text = " ".join((j.get("descriptionPlain") or "")[:4000] for j in jobs[:5])
        elif provider == "lever":
            jobs = client.get(lever_api_url(board_id)).json()
            text = " ".join((j.get("descriptionPlain") or "")[:4000] for j in jobs[:5])
        else:
            board_name, text = _connector_identity(provider, board_id)
    except (httpx.HTTPError, ValueError, AttributeError):
        return False
    if not (board_name or board_site or text):
        return False
    if _PLACEHOLDER.search(text):
        return False

    company = "" if _ATS_LINK.match(entry.url.lower()) else _site_domain(entry.url)
    name = _norm(entry.name)
    if board_site:
        site = _site_domain(board_site)
        if _same_company_domain(company, site):
            return True
        if not company or company.split(".")[0] == site.split(".")[0]:
            return bool(name) and _norm(board_name) == name
        return False
    if company and any(_same_company_domain(company, _site_domain(link))
                       for link in _URL.findall(text) if not _ATS_LINK.match(link.lower())):
        return True
    if board_name and name and (_norm(board_name) in name or name in _norm(board_name)):
        return True
    if not company:
        return False
    lowered = _ATS_LINK.sub(" ", text.lower())
    word = company.split(".")[0]
    return company in lowered or (len(word) >= 6 and word in _norm(lowered))


_PLACEHOLDER = re.compile(r"\b(lorem ipsum|vape tattooed|gentrify|lumbersexual|flexitarian|head of dei)\b", re.I)

_TWO_LEVEL_SUFFIXES = {"co.uk", "com.pl", "com.br", "co.jp", "com.au", "co.in", "com.mx", "co.nz", "com.tr", "co.za"}


def _site_domain(url: str) -> str:
    from urllib.parse import urlparse

    host = (urlparse(url if "://" in url else "https://" + url).hostname or "").lower().strip(".")
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in _TWO_LEVEL_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _same_company_domain(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    name_a, _, tld_a = a.partition(".")
    name_b, _, tld_b = b.partition(".")
    country_variant = {tld_a, tld_b} <= {"com", *(t for t in (tld_a, tld_b) if len(t) == 2 or "." in t)}
    return name_a == name_b and country_variant


_ATS_LINK = re.compile(r"https?://[^\s\"'<>]*(?:greenhouse\.io|lever\.co|ashbyhq\.com|myworkdayjobs\.com|"
                       r"teamtailor\.com|recruitee\.com|smartrecruiters\.com|traffit\.com|pinpointhq\.com|"
                       r"bamboohr\.com|personio\.(?:de|com)|workable\.com)[^\s\"'<>]*")


def import_files(list_path: Path | str) -> tuple[Path, Path]:
    """Where an import remembers checked companies, and where it writes its review report."""
    folder = Path(settings.state_dir) / "imports"
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(list_path).stem.split(".")[0]
    return folder / f"{stem}.json", folder / f"{stem}.csv"


def load_checked(name: str) -> list[ImportResult]:
    """What an earlier run under this name found (e.g. "discovered-employers")."""
    cache_path, _ = import_files(name)
    try:
        rows = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [ImportResult(**{f: v for f, v in row.items() if f in ImportResult.__dataclass_fields__}) for row in rows]


def run_import(list_path: Path, refresh: bool = False, workers: int = 12,
               on_progress: Callable[[int, int, ImportResult], None] | None = None) -> list[ImportResult]:
    return detect_entries(parse_list(list_path.read_text(encoding="utf-8")), list_path, refresh, workers, on_progress)


def detect_entries(entries: list[ListEntry], name: Path | str, refresh: bool = False, workers: int = 12,
                   on_progress: Callable[[int, int, ImportResult], None] | None = None) -> list[ImportResult]:
    """Find the job board of each entry. Results are remembered under ``name`` in the state folder, so a later run only
    checks new entries (``refresh`` checks everything again).
    """
    cache_path, report_path = import_files(name)
    cached: dict[str, dict] = {}
    if cache_path.exists() and not refresh:
        cached = {row["name"].lower(): row for row in json.loads(cache_path.read_text(encoding="utf-8"))}

    needs_check = [row for row in cached.values() if row.get("method") == "name" and "verified" not in row]
    if needs_check:
        with BoardDetector() as detector, ThreadPoolExecutor(max_workers=workers) as pool:
            checks = pool.map(lambda row: _confirm_board(detector.client, ListEntry(row["name"], row["url"]),
                                                         row["provider"], row["board_id"]), needs_check)
            for row, ok in zip(needs_check, checks):
                row["verified"] = ok

    todo = [e for e in entries if e.name.lower() not in cached]
    results: dict[str, ImportResult] = {
        k: ImportResult(**{f: v for f, v in row.items() if f in ImportResult.__dataclass_fields__})
        for k, row in cached.items()
    }

    page_client = httpx.Client(timeout=15, follow_redirects=True, headers={
        "User-Agent": f"Mozilla/5.0 (compatible; {settings.user_agent})", "Accept": "text/html,*/*"})
    try:
        with BoardDetector() as detector, ThreadPoolExecutor(max_workers=workers) as pool:
            for done, result in enumerate(pool.map(lambda e: detect_entry(e, detector, page_client), todo), 1):
                results[result.name.lower()] = result
                if on_progress:
                    on_progress(done, len(todo), result)
                if done % 25 == 0:
                    _save(cache_path, results)
    finally:
        page_client.close()
        _save(cache_path, results)

    ordered = [results[e.name.lower()] for e in entries if e.name.lower() in results]
    write_report(ordered, report_path)
    return ordered


def source_for(list_path: Path) -> str:
    """The list name stored on companies added from a file: "design_studios.md" -> "Design studios". The whiteboard
    list keeps its established name (the Companies page has a switch for it).
    """
    stem = Path(list_path).stem.split(".")[0]
    if "whiteboard" in stem.lower():
        return IMPORT_SOURCE
    return stem.replace("_", " ").replace("-", " ").strip().capitalize() or IMPORT_SOURCE


def add_found(session, results: list[ImportResult], source: str = IMPORT_SOURCE,
              include_unverified: bool = False) -> dict:
    """Register every found board that isn't monitored yet (matched on provider + board). Name guesses that couldn't be
    confirmed are skipped unless include_unverified. The list's name goes into ``source``; the industry (category)
    comes from the built-in catalog when the company is in it, otherwise it's left empty ("Other").
    """
    from sqlalchemy import select

    from app.models import Company

    existing = set(session.execute(select(Company.provider, Company.board_id)).all())
    added, unverified = [], []
    for r in results:
        if not r.found:
            continue
        if not r.verified and not include_unverified:
            unverified.append(r.name)
            continue
        if (r.provider, r.board_id) in existing:
            continue
        notes = " | ".join(part for part in (r.locations, r.notes) if part) or None
        session.add(Company(name=r.name, provider=r.provider, board_id=r.board_id, source=source,
                            category=known.category if (known := find_known(r.name)) else None,
                            website=r.url, notes=notes))
        existing.add((r.provider, r.board_id))
        added.append(r.name)
    session.commit()
    return {"added": added, "unverified": unverified,
            "skipped": sum(r.found for r in results) - len(added) - len(unverified)}


def _save(path: Path, results: dict[str, ImportResult]) -> None:
    path.write_text(json.dumps([asdict(r) for r in results.values()], indent=1, ensure_ascii=False),
                    encoding="utf-8")


def write_report(results: list[ImportResult], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["company", "provider", "board_id", "open_jobs", "found_via", "confirmed",
                         "other_job_systems", "page_status", "careers_url", "locations"])
        for r in results:
            writer.writerow([r.name, r.provider or "", r.board_id or "", r.job_count or "", r.method or "",
                             ("yes" if r.verified else "NO") if r.found else "",
                             " ".join(r.other_ats), r.page_status or "", r.url, r.locations])
