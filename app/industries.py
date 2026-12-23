"""Industries: what a company does (banking, medicine, robotics…), one per employer."""
import re
from typing import Literal

from pydantic import BaseModel, Field

INDUSTRIES: dict[str, str] = {
    "finance": "Banking & Finance",
    "health": "Healthcare & Medicine",
    "robotics": "Robotics & Automation",
    "manufacturing": "Manufacturing & Engineering",
    "automotive": "Automotive & Mobility",
    "construction": "Construction & Real Estate",
    "energy": "Energy & Utilities",
    "telecom": "Telecom",
    "logistics": "Logistics & Transport",
    "retail": "E-commerce & Retail",
    "software": "Software & SaaS",
    "ai_data": "AI & Data",
    "security": "Cybersecurity",
    "hardware": "Hardware & Semiconductors",
    "gaming": "Gaming & Entertainment",
    "media": "Media & Marketing",
    "education": "Education",
    "travel": "Travel & Hospitality",
    "aerospace": "Aerospace & Defence",
    "public": "Public Sector",
    "it_services": "IT Services & Consulting",
    "other": "Other",
}
IT_SERVICES = "it_services"

CATEGORY_INDUSTRY = {
    "Fintech": "finance",
    "IT Services & Consulting": "it_services",
    "Enterprise & Productivity": "software",
    "Marketing & AdTech": "media",
    "Cloud & Data": "ai_data",
    "AI": "ai_data",
    "Education": "education",
    "Media & Publishing": "media",
    "Travel & Mobility": "travel",
    "Health": "health",
    "Gaming": "gaming",
    "Semiconductors & Hardware": "hardware",
}


class IndustryVerdict(BaseModel):
    industry: Literal[tuple(INDUSTRIES)] = Field(
        description="The one industry the company works in")


INDUSTRY_SYSTEM = """You sort companies into industries for a job search site.
Answer with the ONE industry the company itself works in: what it sells or does, not what the
job is. A bank hiring a Java developer is "finance"; a hospital-software maker is "health"; a
robot maker is "robotics"; an online shop is "retail". Pick "software" only for companies whose
product is software for other businesses (SaaS, tools). Pick "it_services" ONLY for software
houses, outsourcing and IT consulting that build software for clients; a company selling its own
products or online services is never "it_services". A company with several businesses gets its
biggest one (an online marketplace with a cloud arm is "retail"). Rockets, satellites, aircraft
and defence are "aerospace". Pick "other" only when nothing fits.

Industries:
""" + "\n".join(f"- {key}: {label}" for key, label in INDUSTRIES.items())


def industry_prompt(name: str, posting: str, chars: int = 2000) -> str:
    """The employer's name and the start and end of one posting, where "about us" usually is."""
    text = re.sub(r"\s+", " ", posting or "").strip()
    if len(text) > chars:
        text = text[:chars * 2 // 3] + " … " + text[-chars // 3:]
    return f"Company: {name}\n\nOne of its job postings:\n{text or '(no text)'}"


_CLIENT = re.compile(
    r"\b(?:client|customer(?!-)|klient\w*|projekt\w* dla|project for|"
    r"for (?:a|an|one of the|our) (?:leading|largest|global|international|major|well[- ]known|biggest|top|renowned)|"
    r"dla (?:jednego z )?(?:wiodąc\w*|najwięk\w*|międzynarodow\w*|globaln\w*|renomowan\w*))",
    re.IGNORECASE)
_WINDOW = 140
_CLIENT_INDUSTRY = [
    ("finance", r"\bbank|bankow|financial (?:institution|services|sector)|insurance|ubezpiecze|fintech|"
                r"sektor\w* finansow|branż\w* finansow|payments? (?:provider|company)"),
    ("health", r"pharma|farmac|healthcare|medical|medtech|medycz|biotech|life ?science|hospital|szpital"),
    ("automotive", r"automotive|motoryzac|car manufacturer|vehicle|samochod"),
    ("energy", r"\benerg|utilit|oil (?:and|&) gas|power grid|nuclear"),
    ("telecom", r"telecom|telekomunik|mobile operator|operator\w* komórkow"),
    ("retail", r"e-?commerce|retail|handl\w* detal|online shop"),
    ("logistics", r"logistic|logisty|shipping|freight|airline|railway|kolej"),
    ("aerospace", r"aerospace|aviation|lotnic|space industry|satellite|defen[cs]e|obronn|military|wojsk"),
    ("public", r"public sector|government|administracj\w* publiczn"),
    ("manufacturing", r"manufactur|industrial (?:company|client|sector)|branż\w* przemysł|firm\w* produkcyjn"),
    ("gaming", r"gaming|gamedev|video games?|gier"),
    ("media", r"\bmedia\b|advertis|broadcast"),
    ("travel", r"travel (?:industry|company|sector|agency)|hotel|touris|turysty"),
    ("robotics", r"robot"),
]
_CLIENT_INDUSTRY_RE = [(key, re.compile(pattern, re.IGNORECASE)) for key, pattern in _CLIENT_INDUSTRY]


def client_industry(description: str | None) -> str | None:
    """The client's industry when a consultancy's posting names it, else None."""
    if not description:
        return None
    for match in _CLIENT.finditer(description[:6000]):
        window = description[match.start():match.start() + _WINDOW]
        found = {key for key, pattern in _CLIENT_INDUSTRY_RE if pattern.search(window)}
        if len(found) == 1:
            return found.pop()
    return None


def job_industry(employer_type: str | None, employer_industry: str | None, description: str | None) -> str | None:
    """A job's industry: the client's for consultancy work when the posting names it, else the employer's."""
    if employer_type:
        return client_industry(description) or employer_industry
    return employer_industry
