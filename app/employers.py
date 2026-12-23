"""Who is hiring: a product company for itself, a consultancy (outsourcing, software house, body leasing: you work on
client projects), or a recruitment agency (hiring for a client).
"""
import re
import threading
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.connectors.base import name_slug
from app.connectors.boards import BOARD_PROVIDERS
from app.contracts import contract_for
from app.duplicates import group_duplicates
from app.salary import monthly_salary
from app.industries import CATEGORY_INDUSTRY, INDUSTRIES, IT_SERVICES, job_industry
from app.models import Company, Employer, Job

RULES_VERSION = "employers-19"
TYPES = ("consultancy", "agency")

CONSULTANCIES = (
    "4soft", "infolet", "itfs", "blazity", "tameshi", "mindpal", "upvanta", "onthespotdevelopment", "shimi",
    "dooklife", "decerto", "rublon", "incubly", "valoraoutcomes", "lumicode", "pirxey", "itsg", "itsgglobal",
    "axiansit", "dpssoftware", "clurgo", "dahliamatic", "fireuppro", "sorigo", "klientjustjoinit", "momentum",
    "randlab", "sigmasoftware", "devheroes", "softeq", "speednet", "intent", "peopletrust", "fibertide", "altimetrik",
    "xiag", "algoteque", "onwelo", "fromwithdev", "concentrix", "nortal", "deviniti", "cgi", "beshapingthefuture",
    "kubo", "kolomolo", "kyndryl", "primaris", "bytamic", "econsulting", "graylightimaging", "smartsystems", "qodeca",
    "tqlo", "oksoft", "accenture", "capgemini", "epam", "deloitte", "pwc", "kpmg", "ernstyoung", "sii", "luxoft", "globallogic",
    "endava", "thoughtworks", "softserve", "ciklum", "intellias", "griddynamics", "dataart", "netguru", "stxnext",
    "10clouds", "polcode", "softwaremind", "sollers", "britenet", "bluesoft", "objectivity", "futureprocessing",
    "itransition", "scalac", "virtuslab", "spyrosoft", "avenga", "lingaro", "inetum", "atos", "soprasteria",
    "cognizant", "infosys", "tataconsultancy", "wipro", "hcltech", "techmahindra", "ltimindtree", "nagarro",
    "globant", "emergentsoftware", "redbadger", "equalexperts", "yld", "nesssolution", "neontri", "billennium",
    "sygnity", "transitiontechnologies", "appsilon", "deepsenseai", "itelence", "softwareplant", "miquido",
    "boldare", "monterail", "tsh", "thesoftwarehouse", "kainos", "valtech", "publicissapient", "slalom",
    "unit8", "xebia", "devoteam", "sopra", "altkom", "asseco", "comtegra", "yardcorporate", "ideamotive",
    "svitla", "webellian", "simplicity", "teamconnect", "detroitlabs", "ideo", "b3consulting", "agileengine",
    "n-ix", "nix", "softteco", "andersen", "itcraft", "codete", "10pearls", "sombra", "elitex", "innowise",
    "scnsoft", "sciencesoft", "itrex", "vention", "leobit", "intetics", "dataroots", "craftware", "xsolve", "astek",
    "nexiomanagement",
    "infoplus", "acaisoft", "actdigital", "alten", "altimi", "apreel", "bakkenb", "bigbinary", "cf", "capco",
    "cloudfide", "cobrick", "codilime", "collabora", "connectis", "consid", "devapo", "developmentseed", "devsdata",
    "espeo", "fabrity", "formidable", "framna", "fujitsu", "integratedsolutions", "itfactory", "itrellis", "jlabs",
    "jitteam", "kungfuai", "kyotu", "margo", "n7mobile", "ninjaneers", "numberly", "octotechnology", "powermedia",
    "reaktor", "remodevs", "reply", "sahaj", "scalo", "seitenbau", "sertis", "snowdog", "strv", "tooploox", "truss",
    "univio", "youriteams", "nexapp", "axabee", "cloudatus", "h2b", "itlt", "optiveum", "sni", "techtree",
)
AGENCIES = (
    "antal", "hays", "michaelpage", "pagepersonnel", "randstad", "adecco", "manpower", "experis", "devire",
    "harveynash", "roberthalf", "robertwalters", "computerfutures", "sthree", "huxley", "gigroup", "grafton",
    "hrk", "talentalpha", "squareoneresources", "crestt", "itkontrakt", "emagine", "ework", "itds", "cyclad",
    "linkgroup", "beinit", "nexttechnologyprofessionals", "edgeonesolutions", "4itsolutions", "inhire",
    "hireit", "hunteris", "goodcompany", "conexus", "spectrum", "jobbit",
    "awareson", "comm1t", "dcg", "redglobal", "codetalent", "time4it", "rits", "ritsprofessionalservices",
    "b2bnetwork", "weploy", "veritahr", "levelwork", "teamquest", "strategicsiq",
    "jobsolutions", "aloistechnologies", "ntiative", "gorecruitment", "blackbird", "angra", "hrodigital",
    "dawidwierciak", "talenthunter", "intrec", "wingedit", "jobfinder", "dev4hire", "uniquepeople", "getittogether",
    "itleasingteam", "braverit", "gsservices", "digatuspersonal",
)

_AGENCY_NAME = re.compile(r"\b(recruit\w*|rekrut\w*|staffing|personnel|headhunt\w*|executive search|talent (?:partners|"
                          r"solutions|group)|hr (?:consult\w*|services)|agencja (?:pracy|zatrudnienia))\b", re.I)
_CONSULTANCY_NAME = re.compile(r"\b(consult\w*|konsult\w*|software house|outsourc\w*|it services)\b", re.I)
_HIRING_FOR_CLIENT = re.compile(
    r"\b(on behalf of (?:our|a) client|(?:we are|we're) (?:recruiting|hiring|looking) for (?:our|a) client|"
    r"our client (?:is looking|is seeking|is hiring|seeks))\b|rekrutujemy dla|poszukujemy dla (?:naszego )?klienta|"
    r"nasz klient (?:poszukuje|szuka)|dla naszego klienta poszukujemy", re.I)
_CLIENT_PROJECTS = re.compile(
    r"\b(for (?:one of )?our clients?|our clients? (?:in|from)|client projects?|body[- ]?leasing|staff augmentation|"
    r"outstaffing)\b|dla (?:naszego|naszych) klient|na rzecz (?:naszego )?klienta|dla klienta z bran|"
    r"projekt(?:u|ów|ach)? (?:dla|u) klient"
    r"|\b(?:creates?|builds?|delivers?|develops?) (?:award-winning |custom |high-quality )?(?:software|solutions|"
    r"products) for (?:fortune 500|global|leading|its|our) (?:brands|clients|customers|companies|enterprises)"
    r"|\b(?:custom software development|software development (?:company|services|partner)|software outsourcing|"
    r"nearshore (?:software|development|delivery)|(?:digital|technology|it) consultancy|engineering services company|"
    r"dedicated (?:development )?teams? for)\b", re.I)
_SUFFIX = re.compile(r"\b(sp\.? ?z\.? ?o\.? ?o\.?|s\.?a\.?|gmbh|ltd|llc|inc|plc|b\.?v\.?|ag|s\.?r\.?l\.?|"
                     r"poland|polska|group|grupa|systems)\b\.?", re.I)

MIN_SHARE = 0.3
MIN_POSTINGS = 2
TEXT_CHARS = 8000


def name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _SUFFIX.sub("", (name or "").lower()))


_LIST_SUFFIX = re.compile(r"(group|grupa|systems|polska|poland)$")


def _known(key: str, names: tuple[str, ...]) -> bool:
    return any(key == n or key == _LIST_SUFFIX.sub("", n) or (len(n) >= 5 and key.startswith(n)) for n in names)


def classify_name(name: str) -> tuple[str | None, str | None]:
    """(type, how) from the employer's name alone: how is "list" or "name"."""
    key = name_key(name)
    if not key:
        return None, None
    if _known(key, AGENCIES):
        return "agency", "list"
    if _AGENCY_NAME.search(name) or "firma rekrutacyjna" in name.lower():
        return "agency", "name"
    if _known(key, CONSULTANCIES):
        return "consultancy", "list"
    if _CONSULTANCY_NAME.search(name):
        return "consultancy", "name"
    return None, None


def type_from_name(name: str) -> str | None:
    return classify_name(name)[0]


def classify(name: str, descriptions: list[str]) -> tuple[str | None, str | None]:
    """(type, how): consultancy, agency or None (a product company), and what decided it."""
    by_name = classify_name(name)
    if by_name[0]:
        return by_name
    texts = [d[:TEXT_CHARS] for d in descriptions if d]
    hiring = sum(1 for t in texts if _HIRING_FOR_CLIENT.search(t))
    projects = sum(1 for t in texts if _CLIENT_PROJECTS.search(t))
    client = max(hiring, projects)
    if not texts or client < MIN_POSTINGS or client / len(texts) < MIN_SHARE:
        return None, None
    return ("agency" if hiring >= projects else "consultancy"), "wording"


def employer_type(name: str, descriptions: list[str]) -> str | None:
    return classify(name, descriptions)[0]


_tagging = threading.Lock()


def tag_employers(session: Session) -> dict:
    """Fill the employers table from the open jobs and link every job to its employer."""
    with _tagging:
        rows = session.execute(
            select(Job.id, Job.employer, Company.id, Company.name, Company.provider, Job.description,
                   Job.employer_id, Job.employer_type, Job.employment_type, Job.contract, Job.industry,
                   Job.salary, Job.salary_low, Job.salary_high)
            .join(Company).where(Job.is_active.is_(True))
        ).all()
        followed = {name_key(name): cid for cid, name, provider in session.execute(
            select(Company.id, Company.name, Company.provider)) if provider not in BOARD_PROVIDERS}
        categories = dict(session.execute(select(Company.id, Company.category).where(Company.category.is_not(None))).all())
        groups: dict[str, dict] = defaultdict(lambda: {"name": None, "texts": [], "jobs": []})
        contracts: dict[str | None, list[int]] = defaultdict(list)
        salaries: dict[tuple, list[int]] = defaultdict(list)
        for (job_id, employer, company_id, company, provider, description, current_id, current_type,
             employment_type, current_contract, current_industry, salary, low, high) in rows:
            contract = contract_for(provider, employment_type, description)
            if contract != current_contract:
                contracts[contract].append(job_id)
            monthly = monthly_salary(salary, contract) or (None, None)
            if monthly != (low, high):
                salaries[monthly].append(job_id)
            name = employer or company
            key = name_key(name) or name.lower()
            group = groups[key]
            group["name"] = group["name"] or name
            group["texts"].append(description or "")
            group["jobs"].append((job_id, current_id, current_type, description, current_industry))
        existing = {e.key: e for e in session.scalars(select(Employer))}
        counts = {"consultancy": 0, "agency": 0}
        for key, group in groups.items():
            employer = existing.get(key)
            if employer is None:
                employer = Employer(key=key, name=group["name"][:300])
                session.add(employer)
                existing[key] = employer
            employer.company_id = employer.company_id or followed.get(key)
            if employer.decided_by != "you":
                employer.type, employer.decided_by = classify(employer.name, group["texts"])
            employer.jobs = len(group["jobs"])
            set_default_industry(employer, categories.get(employer.company_id))
            if employer.type:
                counts[employer.type] += 1
        for key, company_id in followed.items():
            if key and key not in existing:
                name = session.get(Company, company_id).name
                employer = Employer(key=key, name=name[:300], company_id=company_id, jobs=0)
                employer.type, employer.decided_by = classify_name(name)
                set_default_industry(employer, categories.get(company_id))
                session.add(employer)
                existing[key] = employer
        session.flush()

        updates: dict[tuple[int, str | None], list[int]] = defaultdict(list)
        industries: dict[str | None, list[int]] = defaultdict(list)
        for key, group in groups.items():
            employer = existing[key]
            for job_id, current_id, current_type, description, current_industry in group["jobs"]:
                if current_id != employer.id or current_type != employer.type:
                    updates[(employer.id, employer.type)].append(job_id)
                industry = job_industry(employer.type, employer.industry, description)
                if industry != current_industry:
                    industries[industry].append(job_id)
        changed = 0
        for (employer_id, kind), ids in updates.items():
            for start in range(0, len(ids), 900):
                session.query(Job).filter(Job.id.in_(ids[start:start + 900])).update(
                    {Job.employer_id: employer_id, Job.employer_type: kind}, synchronize_session=False)
            changed += len(ids)
        for contract, ids in contracts.items():
            for start in range(0, len(ids), 900):
                session.query(Job).filter(Job.id.in_(ids[start:start + 900])).update(
                    {Job.contract: contract}, synchronize_session=False)
        for (low, high), ids in salaries.items():
            for start in range(0, len(ids), 900):
                session.query(Job).filter(Job.id.in_(ids[start:start + 900])).update(
                    {Job.salary_low: low, Job.salary_high: high}, synchronize_session=False)
        for industry, ids in industries.items():
            for start in range(0, len(ids), 900):
                session.query(Job).filter(Job.id.in_(ids[start:start + 900])).update(
                    {Job.industry: industry}, synchronize_session=False)
        duplicates = group_duplicates(session, name_key)
        session.commit()
        _marker().write_text(RULES_VERSION, encoding="utf-8")
        return {"employers": counts, "changed": changed, "contracts": sum(len(v) for v in contracts.values()),
                "industries": sum(len(v) for v in industries.values()),
                "salaries": sum(len(v) for v in salaries.values()), "duplicates": duplicates}


def set_default_industry(employer: Employer, category: str | None) -> None:
    """The industry when you haven't set one: IT services for consultancies, else the import list's category. Otherwise
    it's left for the AI (or kept, if the AI already read it).
    """
    if employer.industry_by == "you":
        return
    if employer.type:
        employer.industry, employer.industry_by = IT_SERVICES, "type"
    elif category in CATEGORY_INDUSTRY:
        employer.industry, employer.industry_by = CATEGORY_INDUSTRY[category], "list"
    elif employer.industry_by in ("type", "list"):
        employer.industry, employer.industry_by = None, None


def update_job_industries(session: Session, employer: Employer) -> int:
    """Give an employer's jobs its industry (or their client's); returns how many changed."""
    changed = 0
    for job in session.scalars(select(Job).where(Job.employer_id == employer.id)):
        industry = job_industry(employer.type, employer.industry, job.description)
        if job.industry != industry:
            job.industry = industry
            changed += 1
    return changed


def set_industry(session: Session, employer: Employer, industry: str) -> int:
    """Your own choice for an employer's industry, kept from now on. Returns the jobs updated."""
    if industry not in INDUSTRIES:
        raise ValueError(f"Unknown industry {industry!r}")
    employer.industry, employer.industry_by = industry, "you"
    changed = update_job_industries(session, employer)
    session.commit()
    return changed


def board_skip_rules(session: Session) -> dict[str, bool]:
    """For JustJoin and SolidJobs (BOARDS_DIRECT_ONLY): each known employer's name as it starts an offer's address ->
    True to skip its offers (consultancy or agency), False to read them. Employers not known yet are read, so they
    can be tagged. If two employers share a name slug and one is a product company, it's read.
    """
    rows = list(session.execute(select(Employer.name, Employer.type)))
    rows += session.execute(select(Job.employer, Employer.type).join(Employer, Employer.id == Job.employer_id)
                            .where(Job.employer.is_not(None)).distinct())
    rules: dict[str, bool] = {}
    for name, kind in rows:
        slug = name_slug(name)
        if len(slug) >= 2:
            rules[slug] = rules.get(slug, True) and kind in TYPES
    return rules


def set_type(session: Session, employer: Employer, kind: str | None) -> int:
    """Your own choice for an employer's type (None = product company); rules keep it from now on. Returns the number
    of its jobs updated.
    """
    if kind not in (None, *TYPES):
        raise ValueError(f"Unknown type {kind!r}")
    employer.type, employer.decided_by = kind, "you"
    changed = session.query(Job).filter(Job.employer_id == employer.id).update(
        {Job.employer_type: kind}, synchronize_session=False)
    category = session.scalar(select(Company.category).where(Company.id == employer.company_id))         if employer.company_id else None
    set_default_industry(employer, category)
    update_job_industries(session, employer)
    session.commit()
    return changed


def employer_for_company(session: Session, company: Company) -> Employer:
    """The employer row of a company you follow (made on the spot if it has none yet)."""
    employer = session.scalar(select(Employer).where(Employer.company_id == company.id))
    if employer is None:
        key = name_key(company.name) or company.name.lower()
        employer = session.scalar(select(Employer).where(Employer.key == key))
        if employer is None:
            employer = Employer(key=key, name=company.name[:300], jobs=0)
            employer.type, employer.decided_by = classify_name(company.name)
            session.add(employer)
        employer.company_id = company.id
        session.flush()
    return employer
def _marker() -> Path:
    path = Path(settings.state_dir) / "employer_types_version.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def needs_tagging() -> bool:
    """True when the rules changed since the last full tagging (or it never ran)."""
    try:
        return _marker().read_text(encoding="utf-8").strip() != RULES_VERSION
    except OSError:
        return True
