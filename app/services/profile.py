"""Your candidate profile: build it from a CV with the language model, store it."""
import hashlib
import io
import json
import re
from datetime import date
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.fields import FIELDS, fields_for_roles
from app.llm import LLMBackend, get_backend
from app.locations import COUNTRY_NAMES, parse_location
from app.models import Profile, utcnow
from app.schemas import CandidateProfile, CVBasics, CVHistory, CVSkills, Experience

MAX_CV_CHARS = 20000
SENIORITY = ("intern", "junior", "mid", "senior", "staff", "principal", "manager")
PREFERENCE_FIELDS = ("roles_wanted", "job_fields", "roles_to_avoid", "preferred_countries", "remote", "open_to_relocation",
                     "min_salary", "expected_salary", "domains", "deal_breakers", "notes")

RULES = """You read a CV and copy facts from it into JSON.
Rules:
- Use only facts that are written in the CV. Never guess or add anything that isn't there.
- If something isn't in the CV, leave that field empty ("" or []).
- Copy names of companies, schools, skills and certificates exactly as they are written.
Answer with JSON only."""

STEPS = (
    ("Basics, education, languages", CVBasics, """Fill in:
- headline: the candidate's own title line from the top of the CV, e.g. "Software Engineer — Java & Python".
- summary: 1-3 sentences that sum up the profile / summary section, written in third person.
- seniority: exactly one of intern, junior, mid, senior, staff, principal, manager. Under 2 years of
  experience is junior, 2-5 years is mid, 5-9 years is senior.
- languages: spoken languages with level, e.g. "Polish (native)", "English (fluent)". Not programming languages.
- education: each degree with degree, school, start (YYYY), end (YYYY).
- certifications: each one as "Name — Issuer (Year)"."""),
    ("Work history and projects", CVHistory, """Fill in:
- experience: every job in the work experience section, newest first, with
  title, company,
  location = the city written next to that company. It says where the JOB is, not where the candidate lives,
  start and end as YYYY-MM (end = "present" if it's the current job),
  highlights = the bullet points of that job, each shortened to one line, at most 5.
- projects: entries of the projects section (own or startup projects, not jobs), with
  name, description (one sentence), stack (the technologies listed for it)."""),
    ("Skills and target roles", CVSkills, """Fill in:
- core_skills: up to 12 skills or technologies the candidate is strongest in: listed in the skills section
  and used in their recent jobs. Strongest first. Short names, e.g. "Java", "Python", "Docker".
- secondary_skills: up to 15 other skills or technologies that are written in the CV.
- roles_wanted: 3-6 job titles this person would realistically apply for next, based on their title and
  recent jobs, e.g. "Backend Engineer"."""),
)


class CVReadError(ValueError):
    pass


def clean_cv_text(text: str) -> str:
    """One space between words, no trailing spaces, at most one blank line in a row."""
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text(extraction_mode="layout") or "")
            except Exception:
                pages.append(page.extract_text() or "")
        text = "\n".join(pages)
    except (PdfReadError, ValueError) as exc:
        raise CVReadError(f"Couldn't read the PDF: {exc}") from exc
    if not text.strip():
        raise CVReadError("The PDF has no text layer (probably a scan). Paste the text instead.")
    return clean_cv_text(text)


def cv_text_from_file(name: str, data: bytes) -> str:
    if name.lower().endswith(".pdf"):
        return pdf_to_text(data)
    return clean_cv_text(data.decode("utf-8", errors="replace"))


_SECTION = re.compile(r"^(profile|summary|about( me)?|experience|work experience|employment|skills|"
                      r"technical skills|education|projects)\b", re.I)


def home_location(cv_text: str) -> tuple[str, list[str]]:
    """Where the candidate lives, from the contact lines at the top of the CV."""
    for line in cv_text.splitlines()[:12]:
        if _SECTION.match(line.strip()):
            break
        for part in re.split(r"\s*[·•|]\s*|\s{2,}|\s+[-–—]\s+", line):
            part = part.strip(" ,")
            if not part or "@" in part or "http" in part or "www." in part or re.search(r"\.\w{2,}$", part):
                continue
            if sum(ch.isdigit() for ch in part) > 3:
                continue
            codes, _remote = parse_location(part)
            if codes:
                return part, sorted(codes)
    return "", []


def _key(text: str) -> str:
    return re.sub(r"[^0-9a-z+#]", "", text.lower())


def _in_cv(value: str, cv_key: str) -> bool:
    key = _key(value)
    return bool(key) and key in cv_key


def _unique(items: list[str], skip: set[str] = frozenset()) -> list[str]:
    seen, out = set(skip), []
    for item in items:
        key = _key(item)
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def _month(value: str, end: bool) -> tuple[int, int] | None:
    value = value.strip().lower()
    if value in ("present", "now", "current", "today", "ongoing"):
        today = date.today()
        return today.year, today.month
    match = re.fullmatch(r"(\d{4})(?:[-/.](\d{1,2}))?", value)
    if not match:
        return None
    year, month = int(match.group(1)), match.group(2)
    return year, int(month) if month else (12 if end else 1)


def years_from_experience(jobs: list[Experience]) -> int | None:
    """Total years in jobs, counting overlapping jobs once."""
    spans = []
    for job in jobs:
        start, end = _month(job.start, False), _month(job.end or "present", True)
        if start and end and end >= start:
            spans.append((start[0] * 12 + start[1], end[0] * 12 + end[1] + 1))
    if not spans:
        return None
    months, current_end = 0, None
    for start, end in sorted(spans):
        if current_end is not None and start < current_end:
            start = current_end
        if end > start:
            months += end - start
            current_end = end
    return months // 12


def _seniority_for(years: int | None) -> str:
    if years is None:
        return ""
    return "junior" if years < 2 else "mid" if years < 5 else "senior" if years < 9 else "staff"


StepCallback = Callable[[int, int, str], None]


def extract_profile(cv_text: str, backend: LLMBackend | None = None, on_step: StepCallback | None = None,
                    keep: CandidateProfile | None = None) -> CandidateProfile:
    """Build a profile from CV text. ``keep``: a current profile whose preferences (target roles, countries, remote,
    salary, deal-breakers, notes) are kept.
    """
    text = clean_cv_text(cv_text)
    if not text:
        raise CVReadError("The CV text is empty.")
    text = text[:MAX_CV_CHARS]
    backend = backend or get_backend()

    location, countries = home_location(text)
    fact = (f"Fact from the CV header (do not change): the candidate lives in {location}.\n\n"
            if location else "")
    results = []
    for i, (label, schema, fields) in enumerate(STEPS, start=1):
        if on_step:
            on_step(i, len(STEPS), label)
        results.append(backend.structured(f"{RULES}\n\n{fields}", f"{fact}CV:\n\n{text}", schema))
    basics, history, skills = results
    return _assemble(text, location, countries, basics, history, skills, keep)


def _assemble(text: str, location: str, countries: list[str], basics: CVBasics, history: CVHistory,
              skills: CVSkills, keep: CandidateProfile | None) -> CandidateProfile:
    cv_key = _key(text)
    grounded = lambda items: [i for i in items if _in_cv(i, cv_key)]

    experience = []
    for job in history.experience:
        if not (_in_cv(job.company, cv_key) or _in_cv(job.title, cv_key)):
            continue
        experience.append(job.model_copy(update={
            "location": job.location if _in_cv(job.location, cv_key) else "",
            "highlights": [h for h in job.highlights if h.strip()][:6],
        }))
    projects = [p.model_copy(update={"stack": _unique(grounded(p.stack))})
                for p in history.projects if _in_cv(p.name, cv_key)]
    education = [e for e in basics.education if _in_cv(e.school, cv_key) or _in_cv(e.degree, cv_key)]
    certifications = [c for c in basics.certifications if _in_cv(re.split(r"\s+[—–-]\s+|\s*\(", c)[0], cv_key)]
    languages = [lang for lang in basics.languages if _in_cv(lang.split("(")[0], cv_key)]

    core = _unique(grounded(skills.core_skills))[:12]
    secondary = _unique(grounded(skills.secondary_skills), skip={_key(s) for s in core})[:20]

    years = years_from_experience(experience)
    seniority = basics.seniority.strip().lower()
    if years is not None and seniority not in ("manager", "principal"):
        seniority = _seniority_for(years)
    elif seniority not in SENIORITY:
        seniority = ""

    profile = CandidateProfile(
        headline=basics.headline, summary=basics.summary, location=location, years_experience=years,
        seniority=seniority, experience=experience, projects=projects, core_skills=core,
        secondary_skills=secondary, education=education, certifications=_unique(certifications),
        languages=_unique(languages), roles_wanted=_unique(skills.roles_wanted)[:8],
        preferred_countries=countries,
    )
    profile.job_fields = fields_for_roles([*profile.roles_wanted, profile.headline,
                                           *(job.title for job in experience)])
    if keep is not None:
        kept = {name: getattr(keep, name) for name in PREFERENCE_FIELDS if getattr(keep, name) not in ("", [], None)}
        if "remote" in kept and kept["remote"] == "any":
            kept.pop("remote")
        profile = profile.model_copy(update=kept)
    return profile


def _period(start: str, end: str) -> str:
    return f"{start or '?'} – {end or 'present'}" if (start or end) else ""


def profile_text(profile: CandidateProfile, max_highlights: int = 3) -> str:
    """A compact, readable version for prompts (shorter than JSON, same facts)."""
    lines = []

    def add(label, value):
        if value not in ("", [], None):
            lines.append(f"{label}: {', '.join(value) if isinstance(value, list) else value}")

    add("Headline", profile.headline)
    add("Lives in", profile.location)
    if profile.years_experience is not None or profile.seniority:
        add("Experience", " · ".join(x for x in (
            f"{profile.years_experience} years" if profile.years_experience is not None else "",
            profile.seniority) if x))
    add("Summary", profile.summary)
    if profile.experience:
        lines.append("Work history:")
        for job in profile.experience:
            where = f" ({job.location})" if job.location else ""
            when = f", {_period(job.start, job.end)}" if (job.start or job.end) else ""
            lines.append(f"- {job.title} at {job.company}{where}{when}")
            for highlight in job.highlights[:max_highlights]:
                lines.append(f"    · {highlight}")
    if profile.projects:
        lines.append("Projects:")
        for project in profile.projects:
            stack = f" [{', '.join(project.stack)}]" if project.stack else ""
            lines.append(f"- {project.name}: {project.description}{stack}")
    add("Core skills", profile.core_skills)
    add("Other skills", profile.secondary_skills)
    add("Education", [f"{e.degree}, {e.school}" + (f" ({e.end})" if e.end else "") for e in profile.education])
    add("Certifications", profile.certifications)
    add("Languages", profile.languages)
    lines.append("")
    lines.append("What the candidate is looking for:")
    add("Target roles", profile.roles_wanted)
    add("Fields of work", [FIELDS.get(code, code) for code in profile.job_fields])
    add("Countries they can work in",
        [f"{COUNTRY_NAMES.get(c, c)} ({c})" for c in profile.preferred_countries] or "anywhere")
    add("Remote", {"remote_only": "remote only", "hybrid_ok": "hybrid or remote", "onsite_ok": "on-site is fine",
                   "any": "any"}.get(profile.remote, profile.remote))
    if profile.open_to_relocation:
        add("Relocation", "open to relocating")
    add("Expected salary", f"{profile.expected_salary:,} PLN/month (UoP gross)" if profile.expected_salary
        else profile.min_salary)
    add("Deal-breakers", profile.deal_breakers)
    add("Other notes", profile.notes)
    return "\n".join(lines)


CODE_ONLY_FIELDS = {"search_status", "expected_salary", "domains"}


def profile_hash(profile: CandidateProfile) -> str:
    """Changes when something that affects the AI's reading changes. Your job-search status doesn't, and nor does your
    expected salary (matching applies it in code, see matching.rematch), so changing them never makes AI reviews
    outdated.
    """
    canonical = json.dumps(profile.model_dump(exclude=CODE_ONLY_FIELDS), sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(canonical.encode("utf-8")).hexdigest()


def get_profile_row(session: Session) -> Profile | None:
    return session.scalars(select(Profile).where(Profile.user_id.is_(None)).order_by(Profile.id)).first()


def load_profile(row: Profile | None) -> CandidateProfile | None:
    if row is None or not row.data or row.data == "{}":
        return None
    profile = CandidateProfile.model_validate_json(row.data)
    if '"experience"' not in row.data:
        profile = profile.model_copy(update={"notes": ""})
    return profile


def save_profile(session: Session, profile: CandidateProfile, cv_text: str | None = None) -> Profile:
    row = get_profile_row(session)
    if row is None:
        row = Profile()
        session.add(row)
    row.data = profile.model_dump_json()
    row.profile_hash = profile_hash(profile)
    if cv_text is not None:
        row.cv_text = cv_text
    row.updated_at = utcnow()
    session.commit()
    return row

