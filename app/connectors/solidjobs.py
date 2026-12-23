"""SolidJobs (solid.jobs), a Polish job board with salaries on every offer."""
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.connectors.base import BaseConnector, skip_offer
from app.connectors.justjoin import _date, parse_offer_page
from app.fields import OTHER, classify_job
from app.schemas import JobListing

SITEMAP = "https://solid.jobs/sitemap-offers.xml"
IT_FIELDS = ("software", "data", "it", "hardware")
_OFFER = re.compile(r"https://solid\.jobs/offer/(\d+)/([^/?#\s]+)")
_cache_lock = threading.Lock()


def offer_ids(xml: str) -> dict[str, tuple[str, str]]:
    """{offer id: (page url, lastmod)} from the offers sitemap."""
    offers = {}
    for loc, lastmod in re.findall(r"<url>\s*<loc>\s*([^<\s]+)\s*</loc>(?:\s*<lastmod>\s*([^<\s]*)\s*</lastmod>)?", xml):
        found = _OFFER.match(loc)
        if found:
            offers[found.group(1)] = (loc, lastmod or "")
    return offers


_NOT_IT = re.compile(r"\b(mechanik\w*|elektryk\w*|elektromonter\w*|monter\w*|spawacz\w*|magazyn\w*|kierowc\w*|"
                     r"operator\w* (?:maszyn|wozka|linii|produkcji)|pracownik\w* produkcji|produkcj\w*|tokarz\w*|"
                     r"slusarz\w*|lakiernik\w*|kasjer\w*|sprzedaw\w*|ksiegow\w*)\b", re.I)


def looks_it(url: str) -> bool:
    """IT (or unclear) going by the employer + title words in the address."""
    found = _OFFER.match(url)
    words = found.group(2).replace("-", " ") if found else url
    return not _NOT_IT.search(words) and classify_job(words) in (*IT_FIELDS, OTHER)


def _closed(valid_through: str | None) -> bool:
    when = _date(valid_through)
    if when is None:
        return False
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return when < datetime.now(timezone.utc)


class SolidJobsConnector(BaseConnector):
    def __init__(self):
        super().__init__()
        self.client.headers["Accept"] = "text/html,application/xml;q=0.9,*/*;q=0.8"

    @staticmethod
    def _cache_path() -> Path:
        return Path(settings.state_dir) / "solidjobs_offers.json"

    def _load_cache(self) -> dict:
        try:
            return json.loads(self._cache_path().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_cache(self, cache: dict) -> None:
        path = self._cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def _offers(self, board_id: str) -> dict[str, tuple[str, str]]:
        offers = offer_ids(self.get(SITEMAP).text)
        if (board_id or "it").strip().lower() != "all":
            offers = {oid: v for oid, v in offers.items() if looks_it(v[0])}
        return offers

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        offers = self._offers(board_id)
        kept = {oid: v for oid, v in offers.items()
                if not skip_offer(v[0].rstrip("/").rsplit("/", 1)[-1], self.skip_rules)}
        self.skipped_offers, offers = len(offers) - len(kept), kept
        with _cache_lock:
            cache = self._load_cache()
            todo = [oid for oid, (_, mod) in offers.items()
                    if oid not in cache or (mod and cache[oid].get("lastmod") != mod)]
            todo.sort(key=int, reverse=True)
            read = 0
            for oid in todo[:max(0, settings.solidjobs_pages_per_run)]:
                if read:
                    time.sleep(settings.solidjobs_delay_seconds)
                response = self.client.get(offers[oid][0])
                read += 1
                if response.status_code in (403, 429):
                    self.slowed_down = True
                    break
                if response.status_code >= 400:
                    continue
                parsed = parse_offer_page(response.text)
                if parsed:
                    cache[oid] = {**parsed, "lastmod": offers[oid][1], "url": offers[oid][0]}
            for oid in [o for o in cache if o not in offers]:
                cache.pop(oid)
            self._save_cache(cache)

        listings = []
        for oid, (url, _) in offers.items():
            data = cache.get(oid)
            if not data or _closed(data.get("valid_through")):
                continue
            listings.append(JobListing(
                external_id=oid, title=data["title"], url=url, apply_url=url,
                location=data.get("location"), employment_type=data.get("employment_type"),
                description=data.get("description"), posted_at=_date(data.get("posted_at")),
                employer=data.get("employer"), salary=data.get("salary"),
            ))
        self.last_fetch_complete = True
        self.pending_pages = max(0, len(todo) - read)
        return listings

    def count(self, board_id: str) -> int:
        return len(self._offers(board_id))
