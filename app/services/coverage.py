"""Coverage: where the jobs you follow are, by country and city, so gaps are easy to see."""
import re
import unicodedata
from collections import Counter, defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.locations import COUNTRY_NAMES, flag, parse_location
from app.models import Company, Job
from app.connectors.boards import BOARD_PROVIDERS

IT_FIELDS = ("software", "data", "it", "hardware")
TOP_CITIES = 12

_REMOTE = re.compile(r"\b(remote|anywhere|work from home|zdaln\w*)\b", re.I)
_COUNTRY_WORDS = {name.lower() for name in COUNTRY_NAMES.values()} | {c.lower() for c in COUNTRY_NAMES} | {
    "polska", "deutschland", "usa", "uk", "united states of america", "europe", "emea", "eu", "hybrid", "on-site",
    "onsite", "office", "multiple locations", "various locations"}
_CITY_NAMES = {
    "warszawa": "Warsaw", "warsaw": "Warsaw", "krakow": "Kraków", "cracow": "Kraków", "wroclaw": "Wrocław",
    "gdansk": "Gdańsk", "poznan": "Poznań", "lodz": "Łódź", "katowice": "Katowice", "gdynia": "Gdynia",
    "szczecin": "Szczecin", "lublin": "Lublin", "bialystok": "Białystok", "rzeszow": "Rzeszów", "torun": "Toruń",
    "bydgoszcz": "Bydgoszcz", "sopot": "Sopot", "gliwice": "Gliwice", "munchen": "Munich", "munich": "Munich",
    "koln": "Cologne", "cologne": "Cologne", "praha": "Prague", "prague": "Prague", "wien": "Vienna",
    "vienna": "Vienna", "lisboa": "Lisbon", "lisbon": "Lisbon", "new york city": "New York", "nyc": "New York",
    "sf": "San Francisco", "bengaluru": "Bangalore", "bangalore": "Bangalore",
}


def _plain(text: str) -> str:
    text = text.replace("ł", "l").replace("Ł", "L")
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)).lower().strip()


def city_name(token: str) -> str | None:
    """A cleaned-up city name, or None when the token isn't a city ("Poland", "Remote", "CA")."""
    token = re.sub(r"\(.*?\)|[()]", "", token)
    token = re.sub(r"^[A-Z]{2}-", "", token.strip())
    token = re.split(r"\s+-\s+|-(?=[A-Z])", token)[0]
    token = token.strip(" -–.")
    key = _plain(token)
    if (len(key) <= 2 or key in _COUNTRY_WORDS or _REMOTE.search(token) or any(ch.isdigit() for ch in key)
            or re.search(r"\bonly\b", key)):
        return None
    return _CITY_NAMES.get(key, token[:1].upper() + token[1:])


def cities_in(location: str | None, code: str) -> list[str]:
    """The cities a job's location names in one country."""
    found: list[str] = []
    for segment in re.split(r"[;|\n•·]", location or ""):
        countries, _ = parse_location(segment)
        if countries and countries != {code}:
            continue
        for token in segment.split(","):
            names = [city_name(part) for part in token.split("/")]
            names = [n for n in names if n]
            if names:
                found += [n for n in names if n not in found]
                break
    return found


def coverage(session: Session, it_only: bool = True) -> dict:
    query = (select(Job.countries, Job.location, Job.company_id, Job.is_remote, Company.provider)
             .join(Company).where(Job.is_active.is_(True), Company.is_active.is_(True), Job.duplicate_of.is_(None)))
    if it_only:
        query = query.where(Job.job_field.in_(IT_FIELDS))
    jobs: Counter = Counter()
    remote: Counter = Counter()
    from_boards: Counter = Counter()
    companies: dict[str, set] = defaultdict(set)
    cities: dict[str, Counter] = defaultdict(Counter)
    total = no_country = 0
    for countries, location, company_id, is_remote, provider in session.execute(query):
        total += 1
        codes = [c for c in (countries or "").split(",") if c]
        if not codes:
            no_country += 1
            continue
        for code in codes:
            jobs[code] += 1
            companies[code].add(company_id)
            remote[code] += bool(is_remote)
            from_boards[code] += provider in BOARD_PROVIDERS
            for city in cities_in(location, code) if len(codes) <= 3 else []:
                cities[code][city] += 1
    return {
        "it_only": it_only, "total": total, "no_country": no_country,
        "countries": [{
            "code": code, "label": COUNTRY_NAMES.get(code, code), "flag": flag(code), "jobs": n,
            "companies": len(companies[code]), "remote": remote[code], "from_boards": from_boards[code],
            "cities": [{"name": name, "jobs": count} for name, count in cities[code].most_common(TOP_CITIES)],
        } for code, n in jobs.most_common()],
    }
