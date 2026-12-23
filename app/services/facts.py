"""Job facts: what a job asks for, read once per job by the model, then matched to a profile in code."""
import json
import re
from dataclasses import dataclass

from sqlalchemy import and_, func, or_

from app.config import settings
from app.models import Job, JobFactsRow
from app.schemas import CandidateProfile, JobChecks, JobFacts
from app.services.jobs import plain_text

FACTS_VERSION = "facts-2"

FACTS_SYSTEM = """You read job postings and write down facts about the job itself. You are not judging any candidate.
Postings may be in English or Polish. Most of the text is about the company and benefits: find the parts that say
what the job needs (Requirements, What we expect, Your profile, Wymagania, Oczekujemy, Kogo szukamy) and what is
only a plus (Nice to have, Bonus points, Preferred, A plus, Mile widziane, Docenimy, Dodatkowym atutem).

- work_kind:
  "engineering" = hands-on building or running software or systems: developers, DevOps/SRE/platform/cloud
  engineers, data and ML engineers, test automation, security engineers, embedded/firmware, integration engineers
  who write code.
  "adjacent" = technical but not mainly building: pre-sales and solutions architects, sales/support/customer
  engineers, implementation consultants (ERP, CRM), developer relations, IT administration and helpdesk (incl.
  Microsoft 365 / Teams administration), technical writers.
  "management" = leads people: engineering manager, team lead with reports, head of, director, VP, studio manager.
  "other" = not engineering: sales, marketing, finance and accounting, HR, recruiting, procurement, legal, design,
  customer service, construction and manufacturing engineers, operations.
- specialty: backend, fullstack (backend and frontend both), frontend, mobile, devops (incl. SRE, platform, cloud,
  infrastructure), data (data engineering, analytics), ml (machine learning, AI), qa (incl. test automation),
  security, embedded (incl. firmware, hardware, IoT devices), systems (C/C++, low-level, engines, compilers),
  it (IT administration, support), other.
- seniority: the level asked for.
  0. "manager" if the job leads people (Engineering Manager, Team Lead with reports, Head of, Director, VP,
     Studio Manager), whatever else the title says.
  1. The title decides when it names a level: Intern/Internship/Staż/Praktyki -> intern; Junior/Młodszy -> junior;
     Mid/Regular/Specjalista -> mid; Senior/Starszy/Ekspert -> senior; Lead/Staff -> staff; Principal -> principal.
     Two levels in the title ("Junior/Mid", "Mid/Senior", "Specjalista/Starszy Specjalista") -> the lower one.
  2. Otherwise the years asked: 0-1 junior, 2-4 mid, 5-7 senior, 8+ staff.
  3. "unclear" only if neither the title nor the years say anything.
- min_years: a number of years of experience WRITTEN in the posting: the smallest one it requires (for the lower
  level when it lists several), e.g. "3+ years" -> 3, "minimum 2-3 lata" -> 2, "co najmniej 5 lat" -> 5,
  "Ideally 8 to 11 years" -> 8. Never work it out from the level or the title: a "Senior" posting that writes no
  number of years has min_years null. "First experience" or no number at all -> null.
- must_have_skills: up to 10 REQUIRED technologies, only from the requirements part: programming languages,
  frameworks, databases, cloud platforms, infrastructure and tools. Short names like "Java", "Spring Boot",
  "PostgreSQL", "AWS", "Kubernetes", "React".
  * When the posting offers a choice ("Python, Kotlin or similar", "one of FastAPI, Flask, Django", "Azure or GCP",
    "e.g. Terraform, Ansible", "Java or another language"), write the options as ONE item joined with " / ":
    "Python / Kotlin", "FastAPI / Flask / Django", "Azure / GCP", "Terraform / Ansible". Never split a choice into
    separate items: each item must be something the job truly requires.
  * Technologies listed only as a plus go to nice_to_have_skills, not here.
  * Leave out: soft skills, spoken languages, degrees, methodologies (Agile, Scrum), office and desk tools (MS
    Office, Excel, Teams, Jira, Confluence, IDEs), and vague words ("software", "AI", "programming", "cloud
    services", "a modern backend language").
  * Technologies only mentioned in the company story, the team's stack ("we use…") or the benefits are not
    requirements unless the requirements part asks for them.
- nice_to_have_skills: up to 8 technologies listed as a plus, written the same way.
- remote: "remote" (fully remote, 100% zdalnie, remote within a country), "hybrid" (some days in the office, praca
  hybrydowa), "onsite" (stacjonarna, on-site), or "unclear" if the posting doesn't say.
- allowed_regions: where the person must live or be allowed to work, only if the posting says so, as ISO country
  codes or one of "EU", "Europe", "EMEA", "Americas", "APAC", "Worldwide".
  Examples: "Remote, AMER" -> ["Americas"]; "Remote (US only)" -> ["US"]; "Warsaw, Poland" -> ["PL"];
  "only residents of Poland or Romania" -> ["PL", "RO"]. Empty if the posting doesn't limit it.
- required_languages: spoken languages the posting explicitly requires ("English B2", "fluent Polish", "język
  pracy: polski"). A posting being written in Polish doesn't make Polish required. Empty if none are stated.
- summary: one short sentence saying what the job is, e.g. "Backend Java developer on a payments platform".

Example. Posting: "Mid Python Developer. Wymagania: min. 3 lata doświadczenia z Pythonem, znajomość jednego z
frameworków: FastAPI, Flask lub Django, PostgreSQL, Docker, Git, Jira. Mile widziane: Kubernetes, AWS. Język
angielski B2. Praca hybrydowa (2 dni w biurze w Warszawie)."
Answer: work_kind "engineering", specialty "backend", seniority "mid", min_years 3,
must_have_skills ["Python", "FastAPI / Flask / Django", "PostgreSQL", "Docker", "Git"],
nice_to_have_skills ["Kubernetes", "AWS"], remote "hybrid", allowed_regions ["PL"], required_languages ["English"].

Example. Posting: "Senior Solutions Architect (pre-sales). 5+ years in a customer-facing role; 3 years with a
programming language such as Python, Java or C#; experience with AWS, Azure or GCP. Hybrid in Warsaw."
Answer: work_kind "adjacent", specialty "other", seniority "senior", min_years 5,
must_have_skills ["Python / Java / C#", "AWS / Azure / GCP"], remote "hybrid", allowed_regions ["PL"].
A third posting, "Senior Backend Engineer. Strong Java and Kubernetes skills.", gives min_years null.

Only use what the posting says. Answer with JSON only."""


def job_prompt(job: Job) -> str:
    remote = {True: "yes", False: "not stated"}.get(job.is_remote, "unknown")
    lines = [f"Job title: {job.title}", f"Company: {job.employer or job.company.name}",
             f"Location: {job.location or 'not given'} (remote: {remote})"]
    if job.salary:
        lines.append(f"Salary: {job.salary}")
    if job.department:
        lines.append(f"Team: {job.department}")
    if job.employment_type:
        lines.append(f"Type: {job.employment_type}")
    description = " ".join(plain_text(job.description).split())
    limit = settings.score_description_chars
    if len(description) > limit:
        description = description[:limit] + " …"
    lines.append(f"\nDescription:\n{description}")
    return "\n".join(lines)


def load_facts(row: JobFactsRow | None) -> JobFacts | None:
    if row is None or not row.data:
        return None
    return JobFacts.model_validate_json(row.data)


def facts_are_current():
    """SQL condition (on a JobFactsRow joined to Job): facts read from the job as it is now."""
    return and_(JobFactsRow.data.is_not(None), same_job_and_version())


MAX_FACT_FAILURES = 3


def same_job_and_version():
    """SQL condition: the JobFactsRow was read from the job as it is now, with today's prompt."""
    return and_(JobFactsRow.version == FACTS_VERSION,
                func.coalesce(JobFactsRow.job_hash, "") == func.coalesce(Job.content_hash, ""))


def given_up():
    """SQL condition: reading this job's facts failed MAX_FACT_FAILURES times in a row (e.g. the model keeps timing out
    on it); it's skipped until the job or the facts prompt changes.
    """
    return and_(JobFactsRow.data.is_(None), func.coalesce(JobFactsRow.failures, 0) >= MAX_FACT_FAILURES,
                same_job_and_version())


def needs_facts(query):
    """The jobs of ``query`` whose facts are missing or out of date, except ones given up on; never-tried first, newest
    first.
    """
    return (
        query.outerjoin(JobFactsRow, JobFactsRow.job_id == Job.id)
        .where(or_(JobFactsRow.job_id.is_(None), and_(~facts_are_current(), ~given_up())))
        .order_by(JobFactsRow.error.is_not(None), func.coalesce(Job.posted_at, Job.first_seen_at).desc(),
                  Job.id.desc())
    )


_EUROPE = {"GB", "IE", "DE", "FR", "NL", "BE", "LU", "CH", "AT", "ES", "PT", "IT", "SE", "NO", "DK", "FI", "IS",
           "PL", "CZ", "SK", "HU", "RO", "BG", "GR", "HR", "RS", "SI", "EE", "LV", "LT", "UA", "CY", "MT", "BA",
           "ME", "MK", "AL", "MD"}
_EU = _EUROPE - {"GB", "CH", "NO", "IS", "UA", "RS", "BA", "ME", "MK", "AL", "MD"}
_AMERICAS = {"US", "CA", "MX", "BR", "AR", "CL", "CO", "PE", "UY", "CR"}
_APAC = {"IN", "SG", "JP", "KR", "CN", "HK", "TW", "AU", "NZ", "PH", "VN", "TH", "MY", "ID"}
_REGIONS: dict[str, set[str] | None] = {
    "eu": _EU, "eea": _EU | {"NO", "IS"}, "europe": _EUROPE, "emea": _EUROPE | {"AE", "IL", "ZA", "EG", "TR", "SA"},
    "cet": _EUROPE, "americas": _AMERICAS, "amer": _AMERICAS, "north america": {"US", "CA", "MX"},
    "latam": _AMERICAS - {"US", "CA"}, "apac": _APAC, "asia": _APAC,
    "worldwide": None, "global": None, "anywhere": None, "remote": None,
}


def region_codes(region: str) -> set[str] | None | bool:
    """Country codes a region stands for; None = anywhere; False = not understood."""
    text = region.strip()
    if text.lower() in _REGIONS:
        return _REGIONS[text.lower()]
    if len(text) == 2 and text.isalpha():
        return {text.upper()}
    return False


_TARGETS = [
    (re.compile(r"full.?stack", re.I), {"fullstack", "backend"}),
    (re.compile(r"back.?end|\bjava\b|python|node|golang|\.net|c#|ruby|php|software (engineer|developer)|"
                r"\bdeveloper\b|programmer", re.I), {"backend", "fullstack"}),
    (re.compile(r"devops|\bsre\b|site reliability|platform|cloud|infrastructure|system(s)? (engineer|admin)", re.I),
     {"devops"}),
    (re.compile(r"front.?end|\breact\b|angular|\bvue\b", re.I), {"frontend"}),
    (re.compile(r"mobile|android|\bios\b|flutter", re.I), {"mobile"}),
    (re.compile(r"data (engineer|analyst|scientist)|\betl\b|analytics", re.I), {"data"}),
    (re.compile(r"machine learning|\bml\b|\bai\b|deep learning", re.I), {"ml"}),
    (re.compile(r"\bqa\b|test|quality", re.I), {"qa"}),
    (re.compile(r"security|pentest", re.I), {"security"}),
    (re.compile(r"embedded|firmware|hardware", re.I), {"embedded"}),
    (re.compile(r"\bc\+\+|systems programmer|low.level", re.I), {"systems"}),
    (re.compile(r"it (support|admin)|helpdesk|service desk", re.I), {"it"}),
]
_ENGINEERING = {"backend", "fullstack", "frontend", "mobile", "devops", "data", "ml", "qa", "security", "embedded",
                "systems"}


def target_specialties(profile: CandidateProfile) -> set[str]:
    texts = [*profile.roles_wanted, profile.headline]
    found = {s for pattern, specialties in _TARGETS for text in texts if pattern.search(text or "")
             for s in specialties}
    return found or set(_ENGINEERING)


_ALIASES = {
    "js": "javascript", "ecmascript": "javascript", "ts": "typescript", "k8s": "kubernetes",
    "postgres": "postgresql", "golang": "go", "nodejs": "node", "amazon web services": "aws",
    "google cloud": "gcp", "google cloud platform": "gcp", "microsoft azure": "azure", "ms azure": "azure",
    "springboot": "spring boot", "c sharp": "c#", "dotnet": ".net", "rest": "rest api", "rest apis": "rest api",
    "restful": "rest api", "restful api": "rest api", "restful apis": "rest api", "apis": "rest api",
    "cicd": "ci/cd", "ci cd": "ci/cd", "ci/cd pipelines": "ci/cd", "gh actions": "github actions",
    "react native": "react native", "reactjs": "react", "vuejs": "vue", "angularjs": "angular", "py": "python",
    "unit testing": "testing", "automated testing": "testing", "test automation": "testing",
    "unit test": "testing", "unit tests": "testing",
    "containerisation": "containerization", "orchestration": "container orchestration",
    "container orchestration platforms": "container orchestration",
}
_IMPLIES = {
    "postgresql": {"sql", "relational databases", "databases"}, "mysql": {"sql", "databases"},
    "sqlite": {"sql", "databases"}, "influxdb": {"databases", "time series databases"},
    "aws": {"cloud"}, "azure": {"cloud"}, "gcp": {"cloud"},
    "github actions": {"ci/cd", "github"}, "gitlab ci": {"ci/cd"}, "jenkins": {"ci/cd"},
    "docker": {"containers", "containerization", "linux"},
    "kubernetes": {"containers", "container orchestration", "linux"},
    "spring boot": {"spring", "microservices", "rest api", "spring framework", "spring core", "spring mvc",
                    "spring data", "spring data jpa"},
    "java": {"jvm", "object oriented programming", "oop"},
    "typescript": {"javascript"}, "express": {"rest api"},
    "fastapi": {"rest api", "microservices", "uvicorn", "gunicorn", "pydantic", "starlette", "asgi", "openapi",
                "swagger"},
    "pytest": {"testing"}, "playwright": {"testing", "end-to-end testing"},
    "prometheus": {"monitoring", "observability"}, "grafana": {"monitoring", "observability"},
    "git": {"version control"}, "terraform": {"infrastructure as code", "iac"},
    "pyspark": {"spark", "big data"}, "pandas": {"data analysis"},
    "react": {"html", "css", "html5", "css3", "javascript", "frontend"}, "three": {"webgl", "javascript"},
    "node": {"javascript", "npm"}, "nginx": {"reverse proxy", "web servers"},
    "websockets": {"websocket", "real-time"}, "claude code": {"ai tools", "ai-assisted development", "llm"},
}


def skill_key(skill: str) -> str:
    key = skill.strip().lower()
    key = re.sub(r"\s*\(.*?\)", "", key)
    key = re.sub(r"\s+v?\d+(\.\d+)*\+?$", "", key)
    key = re.sub(r"\.js$|js$", "", key) if key not in ("js", "nodejs", "reactjs", "vuejs") else key
    key = key.strip(" .-")
    return _ALIASES.get(key, key)


_WHOLE = {"ci/cd", "tcp/ip", "pl/sql", "i/o", "ui/ux", "a/b testing"}


def _alternatives(skill: str) -> list[str]:
    if skill_key(skill) in _WHOLE:
        return [skill_key(skill)]
    parts = re.split(r"\s*/\s*|\s*,\s*|\s+or\s+|\s+and/or\s+", skill)
    return [k for k in (skill_key(p) for p in parts) if k]


def profile_skills(profile: CandidateProfile) -> set[str]:
    keys = {k for skill in (*profile.core_skills, *profile.secondary_skills) for k in _alternatives(skill)}
    for key in list(keys):
        keys |= _IMPLIES.get(key, set())
    return keys


def _knows(requirement: str, known: set[str]) -> bool:
    options = _alternatives(requirement)
    return any(o in known or any(k.startswith(o + " ") for k in known) for o in options)


_VAGUE = {"software", "programming", "coding", "development", "engineering", "it", "ai", "technology",
          "computer science", "english"}
_GENERIC = {"git", "github", "gitlab", "version control", "sql", "rest api", "agile", "scrum", "kanban", "jira",
            "confluence", "code review", "english", "polish", "html", "css", "html5", "css3", "json", "xml", "testing",
            "unit tests", "databases", "relational databases", "microservices", "oop", "object oriented programming",
            "design patterns", "problem solving", "communication", "teamwork", "documentation", "cloud",
            "intellij idea", "maven", "gradle", "npm", "debugging", "software design", "clean code",
            "windows", "microsoft windows", "microsoft office", "ms office", "office", "excel", "ms excel", "word", "outlook", "powerpoint", "teams", "microsoft teams", "ms teams", "slack",
            "zoom", "intellij", "visual studio code", "vs code", "vscode", "eclipse", "postman", "notion"}
_PRIMARY = {"java", "python", "typescript", "javascript", "go", "rust", "ruby", "php", "c#", ".net", "net", "c++", "c",
            "kotlin", "scala", "swift", "elixir", "erlang", "node", "dart", "flutter", "r", "perl", "groovy", "clojure",
            "haskell", "objective-c", "vue", "angular", "react", "svelte", "asp.net", "asp.net core", "django", "rails",
            "ruby on rails", "laravel", "symfony", "abap", "pega", "mendix", "outsystems", "salesforce", "apex", "sap",
            "servicenow", "webcon", "sharepoint", "power platform", "uipath", "blue prism", "dynamics 365", "cobol"}
_SPECIALIST = {"pega", "mendix", "outsystems", "salesforce", "apex", "sap", "abap", "servicenow", "webcon",
               "sharepoint", "power platform", "uipath", "blue prism", "dynamics 365", "nokia flowone", "flowone"}
_SPECIALIST_TITLE = re.compile(r"\b(finops|network (?:automation )?engineer|pega|mendix|sap|salesforce|servicenow|"
                               r"webcon|outsystems|abap|sharepoint|uipath)\b", re.IGNORECASE)


def _useful(skills: list[str]) -> list[str]:
    return [s for s in skills if skill_key(s) not in _VAGUE and not set(_alternatives(s)) <= _GENERIC]


_NOT_TECH = re.compile(r"\b(degree|bachelor|master|diploma|experience|knowledge|understanding|familiarity|"
                       r"skills?|ability|years?|background|mindset|proficiency)\b|’s|'s", re.I)


def _known_keys() -> set[str]:
    keys = set(_ALIASES) | set(_ALIASES.values()) | _GENERIC | _WHOLE | set(_IMPLIES)
    for implied in _IMPLIES.values():
        keys |= implied
    return keys


_KNOWN = _known_keys()


def is_concept(skill: str) -> bool:
    """A must-have the model wrote that isn't a technology: "distributed systems", "order routing", "incident
    response", "Bachelor's degree in Computer Science". Small models list these despite the prompt, and as "missing
    skills" they pull scores down. Technologies are names ("Java", "AWS", "Node.js", "C#") or ones the code already
    knows; concepts are plain lowercase phrases.
    """
    if _NOT_TECH.search(skill) or len(skill.split()) > 5:
        return True
    return all(not re.search(r"[A-Z0-9+#.]", part) and skill_key(part) not in _KNOWN
               for part in re.split(r"\s*/\s*|\s*,\s*|\s+or\s+", skill) if part.strip())


def _concrete(skills: list[str]) -> list[str]:
    return [s for s in _useful(skills) if not is_concept(s)]


@dataclass
class Coverage:
    level: str
    have: list[str]
    missing: list[str]
    share: float | None
    main_missing: bool
    concrete: int


def skill_coverage(facts: JobFacts, known: set[str], cv: str = "") -> Coverage:
    """How much of a job's stack you have. Generic asks (Git, SQL, REST, Agile) don't count; a skill counts as known
    when it's in your profile or named in your CV.
    """
    wanted = _concrete(facts.must_have_skills) or _concrete(facts.nice_to_have_skills)
    if not wanted:
        return Coverage("partial", [], [], None, False, 0)
    have = [s for s in wanted if _knows(s, known) or _in_cv(s, cv)]
    missing = [s for s in wanted if s not in have]
    share = len(have) / len(wanted)
    primaries = [s for s in facts.must_have_skills if set(_alternatives(s)) & _PRIMARY][:2]
    main_missing = bool(primaries) and not any(_knows(s, known) or _in_cv(s, cv) for s in primaries)
    level = "strong" if share >= 0.6 else "partial" if share >= 0.3 else "weak"
    if main_missing and level == "strong":
        level = "partial"
    return Coverage(level, have, missing, share, main_missing, len(wanted))


def _in_cv(skill: str, cv: str) -> bool:
    if not cv:
        return False
    return any(len(o) >= 3 and re.search(rf"(?<![\w]){re.escape(o)}(?![\w])", cv) for o in _alternatives(skill))


def _level(facts: JobFacts) -> str:
    level = facts.seniority
    years = facts.min_years
    if years is not None and (level in ("unclear", "junior", "mid") or (level == "intern" and years >= 2)):
        by_years = "junior" if years <= 1 else "mid" if years <= 4 else "senior" if years <= 7 else "staff"
        order = ["intern", "junior", "mid", "senior", "staff"]
        if level == "unclear" or order.index(by_years) > order.index(level):
            level = by_years
    return level


def _location(facts: JobFacts, profile: CandidateProfile, countries: set[str], is_remote: bool) -> str:
    wanted = {c.strip().upper() for c in profile.preferred_countries if c.strip()}
    remote = facts.remote == "remote" or (is_remote and facts.remote == "unclear")
    if profile.remote == "remote_only" and facts.remote == "onsite":
        return "no"
    if not wanted:
        return "yes"
    allowed: set[str] = set()
    anywhere = understood = False
    for region in facts.allowed_regions:
        codes = region_codes(region)
        if codes is False:
            continue
        understood = True
        if codes is None:
            anywhere = True
        else:
            allowed |= codes
    if understood:
        return "yes" if anywhere or wanted & allowed else "no"
    if wanted & countries:
        return "yes"
    if remote:
        return "unclear"
    return "no" if countries else "unclear"


_LANGUAGE_ALIASES = {"español": "spanish", "espanol": "spanish", "castellano": "spanish", "castilian": "spanish",
                     "polski": "polish", "angielski": "english", "inglés": "english", "ingles": "english",
                     "norsk": "norwegian", "bokmål": "norwegian", "deutsch": "german", "français": "french",
                     "francais": "french", "niemiecki": "german", "hiszpański": "spanish", "català": "catalan"}


def _language_name(text: str) -> str:
    name = re.split(r"[\s(,-]", text.strip().lower(), maxsplit=1)[0]
    return _LANGUAGE_ALIASES.get(name, name)


_STOPWORDS = {
    "english": {"the", "and", "with", "you", "our", "will", "for", "your", "are", "experience"},
    "spanish": {"el", "los", "las", "del", "para", "con", "una", "que", "experiencia", "conocimientos", "equipo"},
    "french": {"le", "les", "des", "pour", "avec", "une", "nous", "vous", "expérience", "équipe"},
    "german": {"der", "die", "und", "mit", "für", "wir", "sie", "eine", "erfahrung", "kenntnisse"},
    "italian": {"il", "gli", "della", "per", "con", "una", "che", "esperienza", "conoscenza", "nostro"},
    "portuguese": {"os", "das", "para", "com", "uma", "que", "experiência", "conhecimento", "você", "nosso"},
    "dutch": {"het", "een", "van", "voor", "met", "wij", "jij", "ervaring", "kennis", "onze"},
}


def posting_language(text: str) -> str | None:
    """The language a posting is mainly written in, when it clearly isn't English. A posting in Spanish expects you to
    work in Spanish even when it never says so.
    """
    words = re.findall(r"[a-zà-ÿ]+", text[:4000].lower())
    if len(words) < 80:
        return None
    counts = {lang: sum(w in stop for w in words) for lang, stop in _STOPWORDS.items()}
    lang = max((k for k in counts if k != "english"), key=counts.get)
    return lang if counts[lang] >= 15 and counts[lang] > 1.5 * counts["english"] else None


class ProfileView:
    """What matching needs from a profile, worked out once for many jobs."""

    def __init__(self, profile: CandidateProfile, cv_text: str | None = None):
        self.profile = profile
        self.targets = target_specialties(profile)
        self.skills = profile_skills(profile)
        self.spoken = {_language_name(lang) for lang in profile.languages}
        self.cv = " ".join((cv_text or "").lower().split())
        self.domains = [d.strip().lower() for d in profile.domains if len(d.strip()) >= 3]


def checks_from_facts(facts: JobFacts, profile: CandidateProfile | ProfileView, countries: set[str] = frozenset(),
                      is_remote: bool = False, title: str = "", text: str = "") -> JobChecks:
    """A job's facts against a profile, as the checks the scoring rules use."""
    view = profile if isinstance(profile, ProfileView) else ProfileView(profile)
    profile = view.profile
    if facts.work_kind == "other":
        role = "no"
    elif facts.work_kind in ("adjacent", "management"):
        role = "partly"
    else:
        role = "yes" if facts.specialty in view.targets | {"other"} else "partly"
    level = "manager" if facts.work_kind == "management" else _level(facts)

    about = " ".join([title, facts.summary, *facts.must_have_skills]).lower()
    domain = next((d for d in view.domains if re.search(rf"(?<![\w]){re.escape(d)}s?(?![\w])", about)), "")
    if domain and role == "partly" and facts.work_kind == "engineering" and facts.specialty in ("embedded", "systems"):
        role = "yes"

    coverage = skill_coverage(facts, view.skills, view.cv)
    skills, have, missing = coverage.level, coverage.have, coverage.missing
    platforms = {k for s in facts.must_have_skills[:3] for k in _alternatives(s)} & _SPECIALIST
    specialist = bool(platforms - view.skills) or bool(_SPECIALIST_TITLE.search(title) and not any(
        _SPECIALIST_TITLE.search(r) for r in view.profile.roles_wanted))
    if specialist and role == "yes":
        role = "partly"
    if facts.work_kind != "engineering" and skills == "strong":
        skills = "partial"

    needed = {_language_name(lang) for lang in facts.required_languages}
    written_in = posting_language(plain_text(text)) if text else None
    if written_in and written_in != "polish":
        needed.add(written_in)
    language_ok = not view.spoken or needed <= view.spoken

    stack = " ".join([facts.summary, *facts.must_have_skills]).lower()
    dealbreaker = next((d for d in profile.deal_breakers if d.strip() and d.strip().lower() in stack), "")

    reasons = facts.summary.rstrip(".")
    if have:
        reasons += (". " if reasons else "") + "You have: " + ", ".join(have[:6])
    if domain:
        reasons += f". Your background: {domain}"
    return JobChecks(
        skills_share=coverage.share, main_missing=coverage.main_missing, concrete_skills=coverage.concrete,
        domain=domain, min_years=facts.min_years,
        role_match=role, seniority_required=level, skills_match=skills,
        location_ok=_location(facts, profile, set(countries), is_remote), language_ok=language_ok,
        required_skills=facts.must_have_skills[:8], dealbreaker=dealbreaker,
        reasons=reasons, concerns=("Missing: " + ", ".join(missing[:4])) if missing else "",
    )


LABELS = ("strong_apply", "apply", "reach", "skip")


def fits_role(facts: JobFacts | dict | None, view: ProfileView | None) -> bool:
    """Hands-on engineering in a specialty the profile wants (unknown = yes)."""
    if facts is None:
        return True
    kind = facts["work_kind"] if isinstance(facts, dict) else facts.work_kind
    specialty = facts["specialty"] if isinstance(facts, dict) else facts.specialty
    if kind != "engineering":
        return False
    return view is None or specialty in view.targets | {"other"}


def advice(score: int | None, role_fits: bool = True) -> str | None:
    """What to do with a match: strong_apply (85+), apply (70+), reach (50+, your kind of role but a stretch: a level
    up or skills missing), otherwise skip.
    """
    if score is None:
        return None
    if score >= 85:
        return "strong_apply"
    if score >= 70:
        return "apply"
    if score >= 50 and role_fits:
        return "reach"
    return "skip"


def facts_brief(facts: JobFacts, view: ProfileView | None) -> dict:
    """The facts a job card shows: must-have skills (each marked when you have it), level, years, remote and region
    limits.
    """
    musts = [x for x in facts.must_have_skills if skill_key(x) not in _VAGUE]
    return {
        "work_kind": facts.work_kind, "specialty": facts.specialty, "seniority": _level(facts),
        "min_years": facts.min_years, "remote": facts.remote, "regions": facts.allowed_regions[:3],
        "languages": facts.required_languages[:3], "summary": facts.summary,
        "skills": [{"name": x, "have": view is not None and _knows(x, view.skills)} for x in musts[:8]],
        "fits_role": fits_role(facts, view),
    }


def job_countries(job: Job) -> set[str]:
    return {c for c in (job.countries or "").split(",") if c}


def facts_json(facts: JobFacts) -> str:
    return json.dumps(facts.model_dump(), ensure_ascii=False)
