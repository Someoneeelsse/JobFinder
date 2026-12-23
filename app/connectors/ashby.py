from datetime import datetime
from app.connectors.base import BaseConnector
from app.schemas import JobListing


class AshbyConnector(BaseConnector):
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        payload = self.get_json(
            f"https://api.ashbyhq.com/posting-api/job-board/{board_id}?includeCompensation=true"
        )
        results = []
        for item in payload.get("jobs", []):
            posted = item.get("publishedAt")
            results.append(JobListing(
                external_id=str(item.get("id") or item.get("jobUrl")),
                title=item.get("title") or "Untitled role",
                url=item.get("jobUrl") or item.get("applyUrl") or "",
                apply_url=item.get("applyUrl"),
                location=item.get("location"),
                department=item.get("department") or item.get("team"),
                employment_type=item.get("employmentType"),
                description=item.get("descriptionPlain") or item.get("descriptionHtml"),
                posted_at=_parse_date(posted),
            ))
        return results


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
