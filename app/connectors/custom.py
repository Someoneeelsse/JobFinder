"""Connectors for company careers APIs too complex for a feed definition (simpler ones live in company_feeds.json, see
app/connectors/feeds.py).
"""
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode

from app.connectors.base import BaseConnector
from app.connectors.workday import html_to_text
from app.schemas import JobDetails, JobListing


def _parse_day(value: str | None, fmt: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(" ".join(value.split()), fmt).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


class AmazonConnector(BaseConnector):
    PAGE = 100
    MAX_RESULTS = 10_000

    def _url(self, board_id: str, offset: int, limit: int) -> str:
        params = [(k, v) for k, v in parse_qsl(board_id, keep_blank_values=True)
                  if k not in ("offset", "result_limit")]
        params += [("result_limit", limit), ("offset", offset), ("sort", "recent")]
        return "https://www.amazon.jobs/en/search.json?" + urlencode(params)

    def count(self, board_id: str) -> int:
        return int(self.get_json(self._url(board_id, 0, 1)).get("hits") or 0)

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        first = self.get_json(self._url(board_id, 0, self.PAGE))
        hits = int(first.get("hits") or 0)
        items = list(first.get("jobs") or [])
        offset = self.PAGE
        while offset < min(hits, self.MAX_RESULTS):
            page = self.get_json(self._url(board_id, offset, self.PAGE)).get("jobs") or []
            if not page:
                break
            items.extend(page)
            offset += self.PAGE
        self.last_fetch_complete = hits < self.MAX_RESULTS and len(items) >= 0.95 * hits

        results = []
        for item in items:
            parts = [item.get("description"),
                     "Basic qualifications:\n" + item["basic_qualifications"] if item.get("basic_qualifications") else None,
                     "Preferred qualifications:\n" + item["preferred_qualifications"]
                     if item.get("preferred_qualifications") else None]
            html = "<br/><br/>".join(p for p in parts if p)
            results.append(JobListing(
                external_id=str(item.get("id_icims") or item.get("id")),
                title=item.get("title") or "Untitled role",
                url="https://www.amazon.jobs" + (item.get("job_path") or ""),
                apply_url=item.get("url_next_step"),
                location=item.get("normalized_location") or item.get("location"),
                department=item.get("job_category"),
                employment_type=item.get("job_schedule_type"),
                description=html_to_text(html.replace("<br/>", "<br>")),
                posted_at=_parse_day(item.get("posted_date"), "%B %d, %Y"),
            ))
        return results


class EightfoldConnector(BaseConnector):
    PAGE = 10
    supports_details = True
    max_workers = 3

    @staticmethod
    def _split(board_id: str) -> tuple[str, str]:
        host, _, domain = board_id.partition("/")
        if not host or not domain:
            raise ValueError(f"Eightfold board id must be 'host/domain', got {board_id!r}")
        return host, domain

    def _page(self, board_id: str, start: int, num: int) -> dict:
        host, domain = self._split(board_id)
        return self.get_json(f"https://{host}/api/apply/v2/jobs?domain={domain}&start={start}&num={num}"
                             "&sort_by=timestamp")

    def count(self, board_id: str) -> int:
        return int(self._page(board_id, 0, 1).get("count") or 0)

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        first = self._page(board_id, 0, self.PAGE)
        total = int(first.get("count") or 0)
        items = list(first.get("positions") or [])
        start = len(items)
        while start < total:
            page = self._page(board_id, start, self.PAGE).get("positions") or []
            if not page:
                break
            items.extend(page)
            start += len(page)
        self.last_fetch_complete = len(items) >= 0.95 * total

        results = []
        for item in items:
            locations = item.get("locations") or [item.get("location")]
            location = "; ".join(loc for loc in locations if loc)
            if item.get("work_location_option") == "remote" and "remote" not in location.lower():
                location = f"{location}; Remote" if location else "Remote"
            created = item.get("t_create")
            results.append(JobListing(
                external_id=str(item["id"]),
                title=item.get("name") or "Untitled role",
                url=item.get("canonicalPositionUrl") or "",
                location=location or None,
                department=item.get("department"),
                description=html_to_text(item.get("job_description")) if item.get("job_description") else None,
                posted_at=datetime.fromtimestamp(int(created), tz=timezone.utc) if created else None,
            ))
        return results

    def fetch_details(self, board_id: str, external_id: str) -> JobDetails | None:
        host, domain = self._split(board_id)
        response = self.client.get(f"https://{host}/api/apply/v2/jobs/{external_id}?domain={domain}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        data = response.json()
        return JobDetails(description=html_to_text(data.get("job_description")))
