"""Connectors for job systems common with European (and Polish) companies."""
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from app.connectors.base import BaseConnector
from app.connectors.workday import html_to_text
from app.schemas import JobDetails, JobListing


def _iso(value) -> datetime | None:
    if not value:
        return None
    text = str(value).strip().replace(" UTC", "+00:00").replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text.replace(" ", "T", 1) if "T" not in text and " " in text else text)
    except ValueError:
        try:
            parsed = datetime.strptime(text[:10], "%Y-%m-%d")
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _join(*parts) -> str:
    seen = []
    for part in parts:
        part = (part or "").strip() if isinstance(part, str) else part
        if part and part not in seen:
            seen.append(part)
    return ", ".join(seen)


def _with_remote(location: str, remote: bool) -> str | None:
    if remote and "remote" not in (location or "").lower():
        return f"{location}; Remote" if location else "Remote"
    return location or None


def _html(*chunks) -> str | None:
    html = "".join(c for c in chunks if c)
    return html_to_text(html) if html else None


class TeamtailorConnector(BaseConnector):
    NS = {"tt": "https://teamtailor.com/locations"}

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        root = ET.fromstring(self.get(f"https://{board_id}.teamtailor.com/jobs.rss").content)
        channel = root.find("channel")
        self.company_name = (channel.findtext("title") or "").strip() or None if channel is not None else None
        results = []
        for item in root.iter("item"):
            places = []
            for loc in item.findall("tt:locations/tt:location", self.NS):
                places.append(_join(loc.findtext("tt:city", "", self.NS) or loc.findtext("tt:name", "", self.NS),
                                    loc.findtext("tt:country", "", self.NS)))
            remote = (item.findtext("remoteStatus") or "").lower() in ("fully", "remote")
            pub = item.findtext("pubDate")
            try:
                posted = parsedate_to_datetime(pub) if pub else None
            except (TypeError, ValueError):
                posted = None
            results.append(JobListing(
                external_id=item.findtext("guid") or item.findtext("link") or "",
                title=item.findtext("title") or "Untitled role",
                url=item.findtext("link") or "",
                location=_with_remote("; ".join(p for p in places if p), remote),
                department=item.findtext("tt:department", None, self.NS) or None,
                description=_html(item.findtext("description")),
                posted_at=posted,
            ))
        return results


class WorkableConnector(BaseConnector):
    supports_details = True
    max_workers = 2

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        data = self.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{board_id}?details=true")
        self.company_name = data.get("name")
        results = []
        for job in data.get("jobs", []):
            locations = job.get("locations") or [{"city": job.get("city"), "region": job.get("state"),
                                                  "country": job.get("country")}]
            place = "; ".join(_join(loc.get("city"), loc.get("region"), loc.get("country"))
                              for loc in locations if not loc.get("hidden"))
            results.append(JobListing(
                external_id=str(job.get("shortcode") or job.get("url")),
                title=job.get("title") or "Untitled role",
                url=job.get("url") or job.get("shortlink") or "",
                apply_url=job.get("application_url"),
                location=_with_remote(place, bool(job.get("telecommuting"))),
                department=job.get("department") or None,
                employment_type=job.get("employment_type") or None,
                description=_html(job.get("description")),
                posted_at=_iso(job.get("published_on") or job.get("created_at")),
            ))
        return results

    def fetch_details(self, board_id: str, external_id: str) -> JobDetails | None:
        response = self.client.get(f"https://apply.workable.com/api/v2/accounts/{board_id}/jobs/{external_id}")
        if response.status_code == 404:
            return None
        if response.status_code == 429:
            from app.connectors.base import RateLimited
            raise RateLimited("Workable is rate-limiting requests")
        response.raise_for_status()
        data = response.json()
        return JobDetails(description=_html(data.get("description"), data.get("requirements"), data.get("benefits")))


class RecruiteeConnector(BaseConnector):
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        offers = self.get_json(f"https://{board_id}.recruitee.com/api/offers/").get("offers", [])
        results = []
        for offer in offers:
            self.company_name = self.company_name or offer.get("company_name")
            places = [_join(loc.get("city"), loc.get("country")) for loc in offer.get("locations") or []]
            place = "; ".join(p for p in places if p) or offer.get("location") or _join(offer.get("city"),
                                                                                         offer.get("country"))
            results.append(JobListing(
                external_id=str(offer.get("id")),
                title=offer.get("title") or "Untitled role",
                url=offer.get("careers_url") or "",
                apply_url=offer.get("careers_apply_url"),
                location=_with_remote(place, bool(offer.get("remote"))),
                department=offer.get("department") or None,
                employment_type=(offer.get("employment_type_code") or "").replace("_", " ") or None,
                description=_html(offer.get("description"), offer.get("requirements")),
                posted_at=_iso(offer.get("published_at")),
            ))
        return results


class SmartRecruitersConnector(BaseConnector):
    PAGE = 100
    supports_details = True
    max_workers = 3

    def count(self, board_id: str) -> int:
        return int(self.get_json(f"https://api.smartrecruiters.com/v1/companies/{board_id}/postings?limit=1")
                   .get("totalFound") or 0)

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        items, offset, total = [], 0, None
        while total is None or offset < total:
            data = self.get_json(f"https://api.smartrecruiters.com/v1/companies/{board_id}/postings"
                                 f"?limit={self.PAGE}&offset={offset}")
            total = int(data.get("totalFound") or 0)
            page = data.get("content") or []
            if not page:
                break
            items.extend(page)
            offset += self.PAGE
        self.last_fetch_complete = len(items) >= 0.95 * (total or 0)

        results = []
        for item in items:
            company = item.get("company") or {}
            self.company_name = self.company_name or company.get("name")
            loc = item.get("location") or {}
            place = _join(loc.get("city"), (loc.get("fullLocation") or "").split(",")[-1].strip()
                          or (loc.get("country") or "").upper())
            results.append(JobListing(
                external_id=str(item.get("id")),
                title=item.get("name") or "Untitled role",
                url=f"https://jobs.smartrecruiters.com/{company.get('identifier') or board_id}/{item.get('id')}",
                location=_with_remote(place, bool(loc.get("remote"))),
                department=(item.get("department") or {}).get("label")
                or (item.get("function") or {}).get("label"),
                employment_type=(item.get("typeOfEmployment") or {}).get("label"),
                posted_at=_iso(item.get("releasedDate")),
            ))
        return results

    def fetch_details(self, board_id: str, external_id: str) -> JobDetails | None:
        response = self.client.get(f"https://api.smartrecruiters.com/v1/companies/{board_id}/postings/{external_id}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        sections = ((response.json().get("jobAd") or {}).get("sections") or {})
        return JobDetails(description=_html(*((sections.get(k) or {}).get("text") for k in
                                              ("jobDescription", "qualifications", "additionalInformation"))))


class TraffitConnector(BaseConnector):
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        posts = self.get_json(f"https://{board_id}.traffit.com/public/job_posts/published")
        results = []
        for post in posts if isinstance(posts, list) else []:
            advert = post.get("advert") or {}
            values = {v.get("field_id"): v.get("value") for v in advert.get("values") or []}
            places = []
            for loc in advert.get("locations") or []:
                places.append(_join(loc.get("locality"), (loc.get("country") or loc.get("iso") or "").upper()
                                    if len(loc.get("country") or "") <= 3 else loc.get("country")))
            if not places and values.get("geolocation"):
                try:
                    geo = json.loads(values["geolocation"])
                    places.append(_join(geo.get("locality"), geo.get("country")))
                except (ValueError, TypeError):
                    pass
            description = _html(values.get("description"), values.get("responsibilities"),
                                values.get("requirements"), values.get("benefits"))
            remote = "zdaln" in (description or "").lower()[:4000] or "remote" in " ".join(places).lower()
            results.append(JobListing(
                external_id=str(post.get("id")),
                title=advert.get("name") or "Untitled role",
                url=post.get("url") or "",
                apply_url=post.get("application_form"),
                location=_with_remote("; ".join(p for p in places if p), remote),
                description=description,
                posted_at=_iso(post.get("valid_start")),
            ))
        return results


class PinpointConnector(BaseConnector):
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        postings = self.get_json(f"https://{board_id}.pinpointhq.com/postings.json").get("data", [])
        results = []
        for post in postings:
            loc = post.get("location") or {}
            job = post.get("job") or {}
            remote = (post.get("workplace_type") or "") == "remote"
            results.append(JobListing(
                external_id=str(post.get("id")),
                title=post.get("title") or "Untitled role",
                url=post.get("url") or "",
                location=_with_remote(_join(loc.get("city") or loc.get("name"), loc.get("province")), remote),
                department=(job.get("department") or {}).get("name"),
                employment_type=post.get("employment_type_text"),
                description=_html(post.get("description"), post.get("key_responsibilities"),
                                  post.get("skills_knowledge_expertise"), post.get("benefits")),
            ))
        return results


class BambooHRConnector(BaseConnector):
    supports_details = True
    max_workers = 3

    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        openings = self.get_json(f"https://{board_id}.bamboohr.com/careers/list").get("result", [])
        results = []
        for job in openings:
            loc = job.get("location") or {}
            ats = job.get("atsLocation") or {}
            place = _join(loc.get("city") or ats.get("city"), loc.get("state") or ats.get("state"),
                          ats.get("country"))
            results.append(JobListing(
                external_id=str(job.get("id")),
                title=job.get("jobOpeningName") or "Untitled role",
                url=f"https://{board_id}.bamboohr.com/careers/{job.get('id')}",
                location=_with_remote(place, bool(job.get("isRemote"))),
                department=job.get("departmentLabel"),
                employment_type=job.get("employmentStatusLabel"),
            ))
        return results

    def fetch_details(self, board_id: str, external_id: str) -> JobDetails | None:
        response = self.client.get(f"https://{board_id}.bamboohr.com/careers/{external_id}/detail")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        opening = ((response.json().get("result") or {}).get("jobOpening") or {})
        return JobDetails(description=_html(opening.get("description")), posted_at=_iso(opening.get("datePosted")))


class PersonioConnector(BaseConnector):
    def fetch_jobs(self, board_id: str) -> list[JobListing]:
        root = ET.fromstring(self.get(f"https://{board_id}.jobs.personio.de/xml?language=en").content)
        results = []
        for pos in root.iter("position"):
            self.company_name = self.company_name or pos.findtext("subcompany")
            offices = [pos.findtext("office")] + [o.text for o in pos.findall("additionalOffices/office")]
            descriptions = "".join(f"<h3>{d.findtext('name') or ''}</h3>{d.findtext('value') or ''}"
                                   for d in pos.findall("jobDescriptions/jobDescription"))
            job_id = pos.findtext("id")
            results.append(JobListing(
                external_id=str(job_id),
                title=pos.findtext("name") or "Untitled role",
                url=f"https://{board_id}.jobs.personio.de/job/{job_id}",
                location="; ".join(o for o in offices if o) or None,
                department=pos.findtext("department") or None,
                employment_type=_join(pos.findtext("employmentType"), pos.findtext("schedule")) or None,
                description=_html(descriptions),
                posted_at=_iso(pos.findtext("createdAt")),
            ))
        return results
