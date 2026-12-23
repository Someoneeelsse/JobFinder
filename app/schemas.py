from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class JobListing(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    external_id: str
    title: str
    url: str
    location: str | None = None
    department: str | None = None
    employment_type: str | None = None
    description: str | None = None
    posted_at: datetime | None = None
    posted_at_approximate: bool = False
    apply_url: str | None = None
    employer: str | None = None
    salary: str | None = None


class JobDetails(BaseModel):
    """Extra fields a connector can fetch per job when the listing lacks them."""
    model_config = ConfigDict(str_strip_whitespace=True)

    description: str | None = None
    location: str | None = None
    employment_type: str | None = None
    posted_at: datetime | None = None


class _Model(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class Experience(_Model):
    title: str = ""
    company: str = ""
    location: str = ""
    start: str = ""
    end: str = ""
    highlights: list[str] = Field(default_factory=list)


class Project(_Model):
    name: str = ""
    description: str = ""
    stack: list[str] = Field(default_factory=list)


class Education(_Model):
    degree: str = ""
    school: str = ""
    start: str = ""
    end: str = ""


class CandidateProfile(_Model):
    """What jobs are scored against. Built from a CV, then reviewed by you."""
    headline: str = ""
    summary: str = ""
    location: str = ""
    years_experience: int | None = None
    seniority: str = ""
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    core_skills: list[str] = Field(default_factory=list)
    secondary_skills: list[str] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    roles_wanted: list[str] = Field(default_factory=list)
    job_fields: list[str] = Field(default_factory=list)
    roles_to_avoid: list[str] = Field(default_factory=list)
    preferred_countries: list[str] = Field(default_factory=list)
    remote: str = "any"
    search_status: str = "active"
    open_to_relocation: bool = False
    min_salary: str = ""
    expected_salary: int | None = Field(default=None, ge=0)
    domains: list[str] = Field(default_factory=list)
    deal_breakers: list[str] = Field(default_factory=list)
    notes: str = ""


class CVBasics(_Model):
    headline: str = ""
    summary: str = ""
    seniority: str = ""
    languages: list[str] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)


class CVHistory(_Model):
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)


class CVSkills(_Model):
    core_skills: list[str] = Field(default_factory=list)
    secondary_skills: list[str] = Field(default_factory=list)
    roles_wanted: list[str] = Field(default_factory=list)


class JobFacts(_Model):
    """What a job asks for, read once per job by the model (app/services/facts.py). Nothing here depends on who reads
    the job: matching it to a profile is done in code.
    """
    work_kind: Literal["engineering", "adjacent", "management", "other"]
    specialty: Literal["backend", "fullstack", "frontend", "mobile", "devops", "data", "ml", "qa", "security",
                       "embedded", "systems", "it", "other"]
    seniority: Literal["intern", "junior", "mid", "senior", "staff", "principal", "manager", "unclear"]
    min_years: int | None = None
    must_have_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    remote: Literal["remote", "hybrid", "onsite", "unclear"] = "unclear"
    allowed_regions: list[str] = Field(default_factory=list)
    required_languages: list[str] = Field(default_factory=list)
    summary: str = ""


class ReviewVerdict(_Model):
    """The AI's second opinion on one match (app/services/review.py)."""
    adjustment: int = 0
    reason: str = ""
    why: str = ""
    stress: str = ""


class JobChecks(_Model):
    """What the model answers about one job, as plain facts; app/services/matching.py turns them into the score. Small
    models judge facts far better than they calibrate a number.
    """
    role_match: Literal["yes", "partly", "no"]
    seniority_required: Literal["intern", "junior", "mid", "senior", "staff", "principal", "manager", "unclear"]
    skills_match: Literal["strong", "partial", "weak"]
    location_ok: Literal["yes", "no", "unclear"]
    language_ok: bool = True
    required_skills: list[str] = Field(default_factory=list)
    dealbreaker: str = ""
    reasons: str = ""
    concerns: str = ""
    skills_share: float | None = None
    main_missing: bool = False
    concrete_skills: int | None = None
    domain: str = ""
    min_years: int | None = None

