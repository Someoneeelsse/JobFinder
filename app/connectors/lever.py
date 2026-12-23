from datetime import datetime
from app.connectors.base import BaseConnector
from app.schemas import JobListing


def lever_api_url(board_id: str) -> str:
    """Lever runs a separate EU instance; its boards are stored as "eu/<site>"."""
    if board_id.startswith("eu/"):
        return f"https://api.eu.lever.co/v0/postings/{board_id[3:]}?mode=json"
    return f"https://api.lever.co/v0/postings/{board_id}?mode=json"


class LeverConnector(BaseConnector):
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        payload = self.get_json(lever_api_url(board_id))
        results = []
        for item in payload:
            categories = item.get("categories") or {}
            created_at = item.get("createdAt")
            posted_at = datetime.fromtimestamp(created_at / 1000).astimezone() if created_at else None
            location = categories.get("location")
            if item.get("workplaceType") == "remote" and location and "remote" not in location.lower():
                location = f"{location}; Remote"
            results.append(JobListing(
                external_id=str(item.get("id") or item.get("hostedUrl")),
                title=item.get("text") or "Untitled role",
                url=item.get("hostedUrl") or item.get("applyUrl") or "",
                apply_url=item.get("applyUrl"),
                location=location,
                department=categories.get("department") or categories.get("team"),
                employment_type=categories.get("commitment"),
                description=item.get("descriptionPlain") or item.get("description"),
                posted_at=posted_at,
            ))
        return results
