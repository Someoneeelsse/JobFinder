"""Company job feeds defined in configuration instead of code."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from app.config import settings
from app.connectors.base import BaseConnector
from app.connectors.workday import html_to_text
from app.schemas import JobDetails, JobListing

MAX_PAGES = 200


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_feeds() -> dict:
    path = Path(settings.feeds_file)
    if not path.exists():
        return {}
    data = _load(str(path), path.stat().st_mtime)
    return {k: v for k, v in data.items() if not k.startswith("_")}


def get_path(item, path: str):
    """Walk "a.b.0.c" through dicts/lists; returns None when anything is missing."""
    value = item
    for part in path.split("."):
        if value is None:
            return None
        if isinstance(value, list):
            value = value[int(part)] if part.isdigit() and int(part) < len(value) else None
        elif isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


def _as_text(value) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, list):
        parts = [_as_text(v) for v in value]
        return "; ".join(" ".join(p.split()) for p in parts if p) or None
    return str(value)


def field(item, spec) -> str | None:
    if not spec:
        return None
    if isinstance(spec, list):
        return next((v for v in (field(item, s) for s in spec) if v), None)
    if spec.startswith("="):
        out = re.sub(r"\{([^}]+)\}", lambda m: _as_text(get_path(item, m.group(1))) or "", spec[1:])
        out = re.sub(r"(,\s*)+$|^(,\s*)+", "", out.strip())
        return out or None
    return _as_text(get_path(item, spec))


def parse_date(value, fmt: str | None) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        if fmt == "unix":
            return datetime.fromtimestamp(int(float(value)), tz=timezone.utc)
        if fmt == "unix_ms":
            return datetime.fromtimestamp(int(float(value)) / 1000, tz=timezone.utc)
        if fmt and fmt != "iso":
            parsed = datetime.strptime(" ".join(str(value).split()), fmt)
        else:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError, OverflowError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


class FeedConnector(BaseConnector):
    """Reads a company feed described in company_feeds.json; board id = the feed's name."""
    max_workers = 3

    def __init__(self):
        super().__init__()
        self._definition: dict | None = None

    @property
    def supports_details(self) -> bool:
        return bool((self._definition or {}).get("details"))

    def definition(self, board_id: str) -> dict:
        feeds = load_feeds()
        if board_id not in feeds:
            raise ValueError(f"No feed named {board_id!r} in {settings.feeds_file}")
        self._definition = feeds[board_id]
        return self._definition


    def fetch_items(self, board_id: str, limit_pages: int | None = None) -> tuple[list[dict], int | None]:
        spec = self.definition(board_id)["list"]
        paging = spec.get("paging") or {"type": "none"}
        kind = paging.get("type", "none")
        items, total = [], None

        def get(url):
            data = self.get_json(url)
            page_items = get_path(data, spec["items"]) if spec.get("items") else data
            return data, page_items if isinstance(page_items, list) else []

        if kind == "none":
            data, items = get(spec["url"])
            total = _int(get_path(data, spec["total"])) if spec.get("total") else None
            return items, total

        size = int(paging.get("size", 0) or 0)
        number = int(paging.get("start", 1 if kind == "page" else 0))
        for count in range(limit_pages or MAX_PAGES):
            url = spec["url"].format(page=number, offset=number)
            data, page_items = get(url)
            if spec.get("total") and total is None:
                total = _int(get_path(data, spec["total"]))
            if not page_items:
                break
            items.extend(page_items)
            if total is not None and len(items) >= total:
                break
            max_pages = _int(get_path(data, paging["max_pages"])) if paging.get("max_pages") else None
            if kind == "page":
                if max_pages is not None and count + 1 >= max_pages:
                    break
                number += 1
            else:
                number += size or len(page_items)
        return items, total

    def count(self, board_id: str) -> int:
        items, total = self.fetch_items(board_id, limit_pages=1)
        return total if total is not None else len(items)

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        definition = self.definition(board_id)
        items, total = self.fetch_items(board_id)
        if total:
            self.last_fetch_complete = len(items) >= 0.95 * total
        self.company_name = definition.get("company")
        fields = definition.get("fields") or {}
        date_format = definition.get("posted_at_format", "iso")
        results, seen = [], set()
        for item in items:
            external_id = field(item, fields.get("id")) or field(item, fields.get("url"))
            if not external_id or external_id in seen:
                continue
            seen.add(external_id)
            description = field(item, fields.get("description"))
            remote_flag = field(item, fields.get("remote"))
            location = _add_country(field(item, fields.get("location")), item, definition.get("location_suffix"))
            if remote_flag and remote_flag.lower() not in ("false", "0", "no", "onsite", "on-site") \
                    and "remote" not in (location or "").lower():
                location = f"{location}; Remote" if location else "Remote"
            results.append(JobListing(
                external_id=external_id,
                title=field(item, fields.get("title")) or "Untitled role",
                url=_absolute(field(item, fields.get("url")) or "", definition),
                apply_url=_absolute(field(item, fields.get("apply_url")), definition),
                location=location,
                department=field(item, fields.get("department")),
                employment_type=field(item, fields.get("employment_type")),
                description=html_to_text(description) if description and "<" in description else description,
                posted_at=parse_date(get_path(item, fields["posted_at"]) if fields.get("posted_at") else None,
                                     date_format),
            ))
        return results


    def fetch_details(self, board_id: str, external_id: str) -> JobDetails | None:
        details = (self._definition or self.definition(board_id)).get("details")
        if not details:
            return None
        url = details["url"].format(id=external_id)
        response = self.client.get(url, headers={"Accept": "text/html,application/json"})
        if response.status_code == 404:
            return None
        response.raise_for_status()
        if details.get("json"):
            text = _as_text(get_path(response.json(), details["json"]))
            return JobDetails(description=html_to_text(text) if text and "<" in text else text)
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(response.text, "html.parser")
        if details.get("json_ld"):
            for script in soup.find_all("script", type="application/ld+json"):
                try:
                    data = json.loads(script.string or "")
                except ValueError:
                    continue
                for node in data if isinstance(data, list) else [data]:
                    if isinstance(node, dict) and node.get("@type") == "JobPosting":
                        return JobDetails(description=html_to_text(node.get("description")),
                                          posted_at=parse_date(node.get("datePosted"), "iso"))
            return JobDetails()
        element = soup.select_one(details["selector"]) if details.get("selector") else None
        return JobDetails(description=html_to_text(str(element)) if element else None)


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _absolute(url: str | None, definition: dict) -> str | None:
    if not url:
        return None
    while "&amp;" in url:
        url = url.replace("&amp;", "&")
    base = definition.get("base_url")
    return base.rstrip("/") + "/" + url.lstrip("/") if base and not url.startswith("http") else url


def _add_country(location: str | None, item: dict, rule: dict | None) -> str | None:
    if not rule:
        return location
    country = rule.get("default")
    for r in rule.get("rules", []):
        if re.search(r["matches"], _as_text(get_path(item, r["field"])) or ""):
            country = r["value"]
            break
    if not country:
        return location
    return f"{location}, {country}" if location else country
