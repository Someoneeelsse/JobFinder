"""JustJoin.it, the largest Polish IT job board."""
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.connectors.base import BaseConnector, skip_offer
from app.locations import COUNTRY_NAMES
from app.schemas import JobListing

SITEMAP = "https://justjoin.it/sitemaps/active-jobs.xml"
OFFER_PREFIX = "https://justjoin.it/job-offer/"
CATEGORIES = ("javascript", "html", "php", "ruby", "python", "java", "net", "scala", "c", "mobile", "testing",
              "devops", "admin", "ux", "pm", "game", "analytics", "security", "data", "go", "support", "erp",
              "architecture", "ai", "other")
DEFAULT_CATEGORIES = "java,python,devops,javascript,admin"

_cache_lock = threading.Lock()


def offer_category(slug: str) -> str:
    """The category word at the end of an offer's address (an 8-character id may follow)."""
    parts = slug.rstrip("/").split("-")
    if len(parts) > 1 and re.fullmatch(r"[0-9a-f]{8}", parts[-1]):
        parts = parts[:-1]
    return parts[-1]


def _salary(base) -> str | None:
    items = base if isinstance(base, list) else [base] if base else []
    texts = []
    for item in items:
        if not isinstance(item, dict):
            continue
        value = item.get("value") or {}
        low, high = value.get("minValue"), value.get("maxValue")
        if low is None and high is None:
            continue
        unit = str(value.get("unitText") or "").lower()
        span = f"{low:,.0f}–{high:,.0f}" if low is not None and high is not None and low != high else f"{(low or high):,.0f}"
        text = f"{span} {item.get('currency') or ''}".strip() + (f"/{unit}" if unit else "")
        if text not in texts:
            texts.append(text)
    return " · ".join(texts[:3]) or None


def _location(posting: dict) -> str | None:
    places = posting.get("jobLocation") or []
    places = places if isinstance(places, list) else [places]
    names = []
    for place in places:
        address = (place or {}).get("address") or {}
        city = address.get("addressLocality")
        country = address.get("addressCountry")
        if isinstance(country, str):
            country = COUNTRY_NAMES.get(country.strip().upper(), country.strip())
        else:
            country = None
        text = ", ".join(x for x in (city, country) if x)
        if text and text not in names:
            names.append(text)
    if str(posting.get("jobLocationType", "")).upper() == "TELECOMMUTE":
        names.append("Remote")
    return "; ".join(names) or None


def _unclear_contract(data: dict) -> bool:
    kinds = (data.get("employment_type") or "").lower()
    return "contracts" not in data and "full time" in kinds and "contractor" in kinds


def _date(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")[:32]) if value else None
    except ValueError:
        return None


_CONTRACT_LABEL = re.compile(r">(?:Net|Gross)[^<]{0,40}?- ?(B2B|Permanent|Mandate|Specific|Contract|Intern)[^<]{0,30}<")
_CONTRACT_NAMES = {"B2B": "B2B", "Permanent": "Permanent", "Mandate": "Mandate contract",
                   "Specific": "Specific-task contract", "Contract": "Specific-task contract", "Intern": "Internship"}


def contract_labels(html: str) -> list[str]:
    """The contracts an offer page names next to its salaries, e.g. ["B2B", "Permanent"]."""
    found = []
    for kind in _CONTRACT_LABEL.findall(html):
        name = _CONTRACT_NAMES[kind]
        if name not in found:
            found.append(name)
    return found


def parse_offer_page(html: str) -> dict | None:
    """The JobPosting data of an offer page, as plain fields; None if there is none."""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "JobPosting" and item.get("title"):
                types = item.get("employmentType")
                return {
                    "title": item["title"],
                    "employer": ((item.get("hiringOrganization") or {}).get("name") or "").strip() or None,
                    "location": _location(item),
                    "salary": _salary(item.get("baseSalary")),
                    "employment_type": ", ".join(str(t).replace("_", " ").title()
                                                 for t in (types if isinstance(types, list) else [types]) if t)
                    or None,
                    "description": item.get("description"),
                    "posted_at": item.get("datePosted"),
                    "valid_through": item.get("validThrough"),
                    "employer_url": (item.get("hiringOrganization") or {}).get("sameAs") or None,
                    "contracts": contract_labels(html),
                }
    return None


class JustJoinConnector(BaseConnector):
    def __init__(self):
        super().__init__()
        self.client.headers["Accept"] = "text/html,application/xml;q=0.9,*/*;q=0.8"


    def _sitemap_offers(self) -> dict[str, str]:
        index = self.get(SITEMAP).text
        parts = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", index)
        offers: dict[str, str] = {}
        for part in parts:
            xml = self.get(part).text
            for loc, lastmod in re.findall(r"<url>\s*<loc>\s*([^<\s]+)\s*</loc>(?:\s*<lastmod>\s*([^<\s]*)\s*</lastmod>)?",
                                           xml):
                if loc.startswith(OFFER_PREFIX):
                    offers[loc[len(OFFER_PREFIX):].strip("/")] = lastmod or ""
        return offers

    @staticmethod
    def wanted_categories(board_id: str) -> set[str] | None:
        """None = all categories."""
        words = {w.strip().lower() for w in (board_id or DEFAULT_CATEGORIES).split(",") if w.strip()}
        return None if not words or "all" in words else words


    @staticmethod
    def _cache_path() -> Path:
        return Path(settings.state_dir) / "justjoin_offers.json"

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


    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        offers = self._sitemap_offers()
        wanted = self.wanted_categories(board_id)
        if wanted is not None:
            offers = {slug: mod for slug, mod in offers.items() if offer_category(slug) in wanted}
        kept = {slug: mod for slug, mod in offers.items() if not skip_offer(slug, self.skip_rules)}
        self.skipped_offers, offers = len(offers) - len(kept), kept

        with _cache_lock:
            cache = self._load_cache()
            todo = [slug for slug, mod in offers.items()
                    if slug not in cache or (mod and cache[slug].get("lastmod") != mod)]
            todo.sort(key=lambda slug: offers[slug], reverse=True)
            todo += sorted((slug for slug in offers if slug not in todo and _unclear_contract(cache[slug])),
                           key=lambda slug: offers[slug], reverse=True)
            read = 0
            for slug in todo[:max(0, settings.justjoin_pages_per_run)]:
                if read:
                    time.sleep(settings.justjoin_delay_seconds)
                response = self.client.get(OFFER_PREFIX + slug)
                read += 1
                if response.status_code in (403, 429):
                    self.slowed_down = True
                    break
                if response.status_code == 404:
                    continue
                if response.status_code >= 400:
                    continue
                parsed = parse_offer_page(response.text)
                if parsed:
                    cache[slug] = {**parsed, "lastmod": offers[slug]}
            for slug in [s for s in cache if s not in offers and (wanted is None or offer_category(s) in wanted)]:
                cache.pop(slug)
            self._save_cache(cache)

        listings = []
        for slug in offers:
            data = cache.get(slug)
            if not data:
                continue
            listings.append(JobListing(
                external_id=slug,
                title=data["title"],
                url=OFFER_PREFIX + slug,
                apply_url=OFFER_PREFIX + slug,
                location=data.get("location"),
                department=offer_category(slug).title(),
                employment_type=", ".join(data["contracts"]) if data.get("contracts") else data.get("employment_type"),
                description=data.get("description"),
                posted_at=_date(data.get("posted_at")),
                employer=data.get("employer"),
                salary=data.get("salary"),
            ))
        self.last_fetch_complete = True
        self.pending_pages = max(0, len(todo) - read)
        return listings

    def count(self, board_id: str) -> int:
        offers = self._sitemap_offers()
        wanted = self.wanted_categories(board_id)
        return sum(1 for slug in offers if wanted is None or offer_category(slug) in wanted)
