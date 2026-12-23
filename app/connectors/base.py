import re
import time
import unicodedata
from abc import ABC, abstractmethod

import httpx

from app.config import settings
from app.schemas import JobDetails, JobListing


def name_slug(name: str | None) -> str:
    """An employer name as job boards put it at the start of an offer's address: "Capgemini Polska" -> "capgemini-
    polska", "Łódzka Spółka" -> "lodzka-spolka".
    """
    text = unicodedata.normalize("NFKD", (name or "").lower().replace("ł", "l"))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def skip_offer(slug: str, rules: dict[str, bool] | None) -> bool:
    """Whether an offer whose address starts with an employer's name slug is one to skip. ``rules`` maps name slugs to
    True (skip: consultancy or agency) or False (direct). The longest matching name wins, so a direct "link-group"
    isn't skipped for a consultancy "link".
    """
    if not rules:
        return False
    for end in reversed([i for i, ch in enumerate(slug) if ch == "-"]):
        if slug[:end] in rules:
            return rules[slug[:end]]
    return False


class RateLimited(Exception):
    """The provider keeps refusing requests (HTTP 429); stop and retry on a later run."""


class BaseConnector(ABC):
    supports_details = False
    last_fetch_complete = True
    pending_pages = 0
    slowed_down = False
    skip_rules: dict[str, bool] | None = None
    skipped_offers = 0
    company_name: str | None = None

    def __init__(self):
        self.client = httpx.Client(
            timeout=settings.http_timeout_seconds,
            headers={"User-Agent": settings.user_agent, "Accept": "application/json"},
            follow_redirects=True,
        )

    def close(self):
        self.client.close()

    quick = False

    def get(self, url: str, retries: int | None = None, **kwargs) -> httpx.Response:
        """GET that waits and retries on HTTP 429, then raises RateLimited."""
        retries = (0 if self.quick else 2) if retries is None else retries
        for attempt in range(retries + 1):
            response = self.client.get(url, **kwargs)
            if response.status_code != 429:
                response.raise_for_status()
                return response
            if attempt < retries:
                try:
                    wait = min(float(response.headers.get("retry-after", "")), 30.0)
                except ValueError:
                    wait = 3.0 * (attempt + 1)
                time.sleep(wait)
        raise RateLimited(f"{self.__class__.__name__.removesuffix('Connector')} is rate-limiting requests; "
                          "try again later")

    def get_json(self, url: str):
        return self.get(url).json()

    @abstractmethod
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        raise NotImplementedError

    def fetch_details(self, board_id: str, external_id: str) -> JobDetails | None:
        """Fetch per-job details (description etc.). None if the job is gone."""
        raise NotImplementedError

    def count(self, board_id: str) -> int:
        """Number of open jobs (used to verify a board exists). Defaults to a full fetch."""
        return len(self.fetch_jobs(board_id))
