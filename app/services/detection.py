"""Auto-detect which public ATS board (Greenhouse / Lever incl. EU / Ashby / Workday) a company uses."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.config import settings
from app.connectors import workday
from app.connectors.base import RateLimited
from app.connectors.lever import lever_api_url

PROVIDERS = ("greenhouse", "lever", "ashby")

PROBE_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
}

_URL_PATTERNS = [
    (re.compile(r"^(?:job-boards|boards)(?:\.eu)?\.greenhouse\.io$"), "greenhouse"),
    (re.compile(r"^boards-api\.greenhouse\.io$"), "greenhouse"),
    (re.compile(r"^jobs(?:\.eu)?\.lever\.co$"), "lever"),
    (re.compile(r"^api(?:\.eu)?\.lever\.co$"), "lever"),
    (re.compile(r"^jobs\.ashbyhq\.com$"), "ashby"),
    (re.compile(r"^api\.ashbyhq\.com$"), "ashby"),
]

_LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation", "co",
    "company", "gmbh", "plc", "sa", "ag", "technologies", "technology", "labs", "hq",
}


@dataclass(frozen=True)
class Detection:
    provider: str
    board_id: str
    job_count: int


_SUBDOMAIN_ATS = [
    (re.compile(r"^([a-z0-9-]+)\.teamtailor\.com$"), "teamtailor"),
    (re.compile(r"^([a-z0-9-]+)\.recruitee\.com$"), "recruitee"),
    (re.compile(r"^([a-z0-9-]+)\.traffit\.com$"), "traffit"),
    (re.compile(r"^([a-z0-9-]+)\.pinpointhq\.com$"), "pinpoint"),
    (re.compile(r"^([a-z0-9-]+)\.bamboohr\.com$"), "bamboohr"),
    (re.compile(r"^([a-z0-9-]+)\.jobs\.personio\.(?:de|com)$"), "personio"),
]
_PATH_ATS = [
    (re.compile(r"^apply\.workable\.com$"), "workable"),
    (re.compile(r"^(?:jobs|careers)\.smartrecruiters\.com$"), "smartrecruiters"),
]
_NOT_ACCOUNTS = {"www", "app", "api", "careers", "career", "jobs", "help", "support", "status", "blog",
                 "static", "assets", "cdn", "j", "embed", "widget", "en", "pl", "de"}


def parse_board_url(url: str) -> tuple[str, str] | None:
    """Return (provider, board_id) for a public ATS URL, or None if unrecognised."""
    low = url.lower()
    if any(h in low for h in ("teamtailor.com", "recruitee.com", "traffit.com", "pinpointhq.com", "bamboohr.com",
                              "personio.", "workable.com", "smartrecruiters.com")):
        parsed = urlparse(url if "://" in url else "https://" + url)
        host = (parsed.hostname or "").lower()
        parts = [p for p in parsed.path.split("/") if p]
        for pattern, provider in _SUBDOMAIN_ATS:
            match = pattern.match(host)
            if match and match.group(1) not in _NOT_ACCOUNTS:
                return provider, match.group(1)
        for pattern, provider in _PATH_ATS:
            if pattern.match(host) and parts and parts[0].lower() not in _NOT_ACCOUNTS:
                return provider, parts[0]
        return None
    if "myworkdayjobs.com" in low:
        board_id = workday.board_id_from_url(url)
        return ("workday", board_id) if board_id else None
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    parts = [p for p in parsed.path.split("/") if p]
    for pattern, provider in _URL_PATTERNS:
        if not pattern.match(host):
            continue
        if host.startswith("boards-api.greenhouse"):
            if len(parts) >= 3 and parts[1] == "boards":
                return provider, parts[2]
            return None
        if provider == "lever":
            site = (parts[2] if len(parts) >= 3 else None) if host.startswith("api") else (parts[0] if parts else None)
            if not site:
                return None
            return provider, (f"eu/{site}" if ".eu." in host else site)
        if host == "api.ashbyhq.com":
            return (provider, parts[2]) if len(parts) >= 3 else None
        if host.endswith("greenhouse.io") and parts and parts[0] == "embed":
            match = re.search(r"(?:^|&)for=([^&]+)", parsed.query)
            return (provider, match.group(1)) if match else None
        return (provider, parts[0]) if parts else None
    return None


def name_from_board_id(board_id: str) -> str:
    """Readable company name guess from a slug: 'scale-ai' -> 'Scale Ai', 'nvidia.wd5/Site' -> 'Nvidia'."""
    board_id = board_id.removeprefix("eu/")
    return re.split(r"[./]", board_id)[0].replace("-", " ").replace("_", " ").title()


def candidate_slugs(name: str) -> list[str]:
    """Generate plausible board slugs for a company name, most likely first."""
    cleaned = re.sub(r"[^a-z0-9\s.\-&]", " ", name.lower()).replace("&", " and ")
    words = [w for w in re.split(r"[\s.\-]+", cleaned) if w]
    if not words:
        return []
    core = [w for w in words if w not in _LEGAL_SUFFIXES] or words

    candidates = []
    for base in (core, words):
        candidates += ["".join(base), "-".join(base)]
    if len(core) > 1:
        candidates.append(core[0])
    joined = "".join(core)
    candidates += [joined + "hq", joined + "inc", joined + "jobs", joined + "careers"]
    if joined.endswith("ai") and len(joined) > 2:
        candidates.append(joined[:-2])
    else:
        candidates.append(joined + "ai")

    seen, ordered = set(), []
    for slug in candidates:
        if slug and slug not in seen:
            seen.add(slug)
            ordered.append(slug)
    return ordered


class BoardDetector:
    def __init__(self, client: httpx.Client | None = None, max_workers: int = 8):
        self._owns_client = client is None
        self.client = client or httpx.Client(
            timeout=settings.http_timeout_seconds,
            headers={"User-Agent": settings.user_agent, "Accept": "application/json"},
            follow_redirects=True,
        )
        self.max_workers = max_workers

    def close(self):
        if self._owns_client:
            self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def probe(self, provider: str, slug: str) -> Detection | None:
        """Return a Detection if the board exists on this provider, else None."""
        if provider == "workday":
            return self._probe_workday(slug)
        if provider not in PROBE_URLS:
            return self._probe_custom(provider, slug)
        url = lever_api_url(slug) if provider == "lever" else PROBE_URLS[provider].format(slug=slug)
        try:
            response = self.client.get(url)
        except httpx.HTTPError:
            return None
        if response.status_code != 200:
            return None
        try:
            payload = response.json()
        except ValueError:
            return None
        if provider == "lever":
            if not isinstance(payload, list):
                return None
            jobs = payload
        else:
            if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                return None
            jobs = payload["jobs"]
        return Detection(provider=provider, board_id=slug, job_count=len(jobs))

    def _probe_workday(self, board_id: str) -> Detection | None:
        try:
            response = workday.post_jobs_page(self.client, workday.jobs_api_url(board_id), 0, limit=1)
            payload = response.json() if response.status_code == 200 else None
        except (ValueError, httpx.HTTPError, RateLimited):
            return None
        if not isinstance(payload, dict) or "jobPostings" not in payload:
            return None
        return Detection(provider="workday", board_id=board_id, job_count=payload.get("total") or 0)

    def _probe_custom(self, provider: str, board_id: str) -> Detection | None:
        from app.services.ingestion import CONNECTORS
        connector_cls = CONNECTORS.get(provider)
        if connector_cls is None or not hasattr(connector_cls, "count"):
            return None
        connector = connector_cls()
        connector.quick = True
        try:
            return Detection(provider=provider, board_id=board_id, job_count=connector.count(board_id))
        except Exception:
            return None
        finally:
            connector.close()

    def detect(
        self,
        name_or_url: str,
        providers: tuple[str, ...] = PROVIDERS,
        include_empty: bool = False,
    ) -> list[Detection]:
        """Find boards for a company name (or careers URL), best match first."""
        parsed = parse_board_url(name_or_url) if "." in name_or_url else None
        if parsed:
            pairs = [parsed]
            include_empty = True
        else:
            pairs = [(p, s) for s in candidate_slugs(name_or_url) for p in providers]
            if "lever" in providers:
                pairs += [("lever", f"eu/{s}") for s in candidate_slugs(name_or_url)]

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            results = list(pool.map(lambda ps: self.probe(*ps), pairs))

        hits = [r for r in results if r and (include_empty or r.job_count > 0)]
        def bare(slug: str) -> str:
            return slug[3:] if slug.startswith("eu/") else slug

        slug_rank = {}
        for _, slug in pairs:
            slug_rank.setdefault(bare(slug), len(slug_rank))
        hits.sort(key=lambda d: (slug_rank.get(bare(d.board_id), len(slug_rank)), -d.job_count))
        return hits

    def detect_best(self, name_or_url: str, **kwargs) -> Detection | None:
        hits = self.detect(name_or_url, **kwargs)
        return hits[0] if hits else None
