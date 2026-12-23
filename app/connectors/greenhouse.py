from datetime import datetime
from app.connectors.base import BaseConnector
from app.schemas import JobListing


class GreenhouseConnector(BaseConnector):
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        payload = self.get_json(
            f"https://boards-api.greenhouse.io/v1/boards/{board_id}/jobs?content=true"
        )
        results = []
        for item in payload.get("jobs", []):
            location = (item.get("location") or {}).get("name")
            results.append(JobListing(
                external_id=str(item["id"]),
                title=item.get("title") or "Untitled role",
                url=item.get("absolute_url") or "",
                location=location,
                department=", ".join(d.get("name", "") for d in item.get("departments", []) if d.get("name")) or None,
                description=item.get("content"),
                posted_at=_parse_date(item.get("updated_at")),
            ))
        return results


def _parse_date(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
