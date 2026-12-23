"""Workday career sites (``*.myworkdayjobs.com``) via the public CXS JSON API."""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.connectors.base import BaseConnector, RateLimited
from app.locations import parse_location
from app.schemas import JobDetails, JobListing

PAGE_SIZE = 20
_BOARD_RE = re.compile(r"^(?P<tenant>[a-z0-9-]+)\.(?P<instance>wd\d+)/(?P<site>[A-Za-z0-9_-]+)$", re.I)


_LOCALE_RE = re.compile(r"^[a-z]{2}(-[A-Za-z]{2})?$")


def board_id_from_url(url: str) -> str | None:
    """``https://nvidia.wd5.myworkdayjobs.com/en-US/Site/job/...`` -> ``nvidia.wd5/Site``."""
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    match = re.match(r"^([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com$", host)
    if not match:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if parts[:2] == ["wday", "cxs"]:
        parts = parts[3:]
    elif parts and _LOCALE_RE.match(parts[0]):
        parts = parts[1:]
    if not parts or parts[0] in ("job", "details"):
        return None
    return f"{match.group(1)}.{match.group(2)}/{parts[0]}"


def parse_board_id(board_id: str) -> tuple[str, str, str]:
    """Split ``tenant.wdN/site`` (or a myworkdayjobs URL) into its parts."""
    if "myworkdayjobs.com" in board_id:
        board_id = board_id_from_url(board_id) or board_id
    match = _BOARD_RE.match(board_id.strip())
    if not match:
        raise ValueError(
            f"Invalid Workday board id {board_id!r}; expected 'tenant.wdN/site', "
            "e.g. 'nvidia.wd5/NVIDIAExternalCareerSite'"
        )
    return match["tenant"].lower(), match["instance"].lower(), match["site"]


def jobs_api_url(board_id: str) -> str:
    tenant, instance, site = parse_board_id(board_id)
    return f"https://{tenant}.{instance}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"


class _HostThrottle:

    def __init__(self):
        self._lock = threading.Lock()
        self._next_slot: dict[str, float] = {}

    def wait(self, host: str) -> None:
        interval = settings.workday_min_interval_seconds
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next_slot.get(host, 0.0))
            self._next_slot[host] = start + interval
        if start > now:
            time.sleep(start - now)

    def back_off(self, host: str, seconds: float) -> None:
        with self._lock:
            self._next_slot[host] = max(self._next_slot.get(host, 0.0), time.monotonic() + seconds)


_throttle = _HostThrottle()


def _host_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return "myworkdayjobs.com" if host.endswith(".myworkdayjobs.com") else host


def _retry_after(response: httpx.Response, attempt: int) -> float:
    try:
        return min(float(response.headers.get("retry-after", "")), 60.0)
    except ValueError:
        return 2.0 * 2 ** attempt


ALL_SITES = "*"


class _Cooldown:

    def __init__(self):
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return Path(settings.state_dir) / "workday_cooldown.json"

    def blocked(self) -> dict[str, datetime]:
        """Site hosts cooling down right now, with their end times."""
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            ends = {host: datetime.fromisoformat(value) for host, value in raw.items()}
        except (OSError, ValueError, AttributeError):
            return {}
        now = datetime.now(timezone.utc)
        return {host: end for host, end in ends.items() if end > now}

    def until(self, host: str) -> datetime | None:
        blocked = self.blocked()
        ends = [end for end in (blocked.get(host), blocked.get(ALL_SITES)) if end]
        return max(ends) if ends else None

    def trip(self, host: str, hours: float | None = None) -> datetime:
        with self._lock:
            ends = self.blocked()
            ends[host] = datetime.now(timezone.utc) + timedelta(hours=hours or settings.workday_cooldown_hours)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps({h: e.isoformat() for h, e in ends.items()}), encoding="utf-8")
            except OSError:
                pass
            return ends[host]

    def clear(self) -> None:
        try:
            self.path.unlink()
        except OSError:
            pass


cooldown = _Cooldown()


def _paused_error(host: str, until: datetime) -> RateLimited:
    if cooldown.blocked().get(ALL_SITES):
        return RateLimited(f"All Workday sites paused until {until.astimezone():%a %H:%M}: Workday's bot protection "
                           "(Cloudflare) flagged this computer, and asking again earlier only keeps the block going")
    local = until.astimezone().strftime("%H:%M")
    site = host.removesuffix(".myworkdayjobs.com")
    return RateLimited(f"Workday site {site} paused until {local}: it rate-limited us, and retrying "
                       "earlier would only keep the block going")


def _with_backoff(send, url: str, retries: int = 2) -> httpx.Response:
    host = _host_of(url)
    site = (urlparse(url).hostname or "").lower()
    workday_site = host == "myworkdayjobs.com"
    if workday_site and (until := cooldown.until(site)):
        raise _paused_error(site, until)
    for attempt in range(retries + 1):
        _throttle.wait(host)
        response = send()
        if response.status_code != 429:
            return response
        if workday_site and response.headers.get("cf-mitigated") == "challenge":
            raise _paused_error(site, cooldown.trip(ALL_SITES, settings.workday_challenge_hours))
        if attempt < retries:
            _throttle.back_off(host, _retry_after(response, attempt))
    if workday_site:
        raise _paused_error(site, cooldown.trip(site))
    raise RateLimited("Rate-limited; try again later")


def post_jobs_page(client: httpx.Client, url: str, offset: int, limit: int = PAGE_SIZE,
                   retries: int = 2, facets: dict | None = None) -> httpx.Response:
    """POST one page of the job list, optionally filtered by facets ({parameter: [ids]})."""
    body = {"appliedFacets": facets or {}, "limit": limit, "offset": offset, "searchText": ""}
    return _with_backoff(lambda: client.post(url, json=body), url, retries)


_BLOCK_TAGS = ["p", "div", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "table",
               "section", "article", "blockquote", "pre"]


def html_to_text(html: str | None) -> str | None:
    """HTML -> readable plain text: line breaks at block elements and <br>, but inline tags (<b>, <span>, <a>) stay
    inside their sentence.
    """
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for li in soup.find_all("li"):
        li.insert(0, "• ")
        li.insert_before("\n")
    for block in soup.find_all(_BLOCK_TAGS):
        block.insert_before("\n")
        block.insert_after("\n")
    text = soup.get_text()
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() or None


_LOCATION_FACET = re.compile(r"locat|countr|region", re.I)


def country_facets(facets: list | None, countries: set[str]) -> dict[str, list[str]] | None:
    """The filter that keeps only jobs in ``countries``, built from a site's own facets."""
    matches: dict[str, list[tuple[str, int]]] = {}
    has_locations = False

    def walk(values, parameter):
        nonlocal has_locations
        for value in values or []:
            if not isinstance(value, dict):
                continue
            inner = value.get("facetParameter")
            if inner and value.get("values"):
                walk(value["values"], inner)
                continue
            if not _LOCATION_FACET.search(parameter or "") or not value.get("id"):
                continue
            has_locations = True
            if parse_location(value.get("descriptor"))[0] & countries:
                matches.setdefault(parameter, []).append((value["id"], value.get("count") or 0))

    for facet in facets or []:
        if isinstance(facet, dict):
            walk(facet.get("values"), facet.get("facetParameter"))
    if not matches:
        return {} if has_locations else None
    parameter = max(matches, key=lambda p: sum(count for _, count in matches[p]))
    return {parameter: [value_id for value_id, _ in matches[parameter]]}


def wanted_countries() -> set[str]:
    return {c.strip().upper() for c in settings.workday_countries.split(",") if c.strip()}


def parse_job_details(payload: dict) -> JobDetails:
    info = payload.get("jobPostingInfo") or {}
    locations = [info.get("location"), *(info.get("additionalLocations") or [])]
    start = info.get("startDate")
    try:
        posted_at = datetime.fromisoformat(start).replace(tzinfo=timezone.utc) if start else None
    except ValueError:
        posted_at = None
    return JobDetails(
        description=html_to_text(info.get("jobDescription")),
        location="; ".join(loc for loc in locations if loc) or None,
        employment_type=info.get("timeType"),
        posted_at=posted_at,
    )


def parse_posted_on(text: str | None, now: datetime | None = None) -> datetime | None:
    """Turn 'Posted Today' / 'Posted Yesterday' / 'Posted 5 Days Ago' into a date."""
    if not text:
        return None
    now = now or datetime.now(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    lowered = text.lower()
    if "today" in lowered:
        return today
    if "yesterday" in lowered:
        return today - timedelta(days=1)
    if "+" in lowered:
        return None
    match = re.search(r"(\d+)\s+day", lowered)
    return today - timedelta(days=int(match.group(1))) if match else None


class WorkdayConnector(BaseConnector):
    max_workers = 3
    supports_details = True

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        tenant, instance, site = parse_board_id(board_id)
        url = jobs_api_url(board_id)
        site_root = f"https://{tenant}.{instance}.myworkdayjobs.com/{site}"

        first = self._page(url, 0)
        facets = None
        if countries := wanted_countries():
            facets = country_facets(first.get("facets"), countries)
            if facets == {}:
                self.last_fetch_complete = True
                return []
            if facets:
                first = self._page(url, 0, facets)
        reported = first.get("total") or 0
        total = min(reported, settings.workday_max_jobs)
        postings = list(first.get("jobPostings") or [])

        offsets = range(PAGE_SIZE, total, PAGE_SIZE)
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            for page in pool.map(lambda off: self._page(url, off, facets), offsets):
                postings.extend(page.get("jobPostings") or [])

        now = datetime.now(timezone.utc)
        results, seen = [], set()
        for item in postings:
            path = item.get("externalPath")
            if not path or path in seen:
                continue
            seen.add(path)
            results.append(JobListing(
                external_id=path,
                title=item.get("title") or "Untitled role",
                url=site_root + path,
                apply_url=site_root + path + "/apply",
                location=item.get("locationsText"),
                posted_at=parse_posted_on(item.get("postedOn"), now),
                posted_at_approximate=True,
            ))
        self.last_fetch_complete = reported < settings.workday_max_jobs and len(results) >= 0.95 * reported
        return results

    def fetch_details(self, board_id: str, external_id: str) -> JobDetails | None:
        tenant, instance, site = parse_board_id(board_id)
        url = f"https://{tenant}.{instance}.myworkdayjobs.com/wday/cxs/{tenant}/{site}{external_id}"
        response = _with_backoff(lambda: self.client.get(url), url)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return parse_job_details(response.json())

    def _page(self, url: str, offset: int, facets: dict | None = None) -> dict:
        response = post_jobs_page(self.client, url, offset, facets=facets)
        response.raise_for_status()
        return response.json()
