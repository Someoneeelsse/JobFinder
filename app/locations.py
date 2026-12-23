"""Turn free-text job locations into country codes and a remote flag."""
import re
from functools import lru_cache

COUNTRY_NAMES: dict[str, str] = {
    "US": "United States", "CA": "Canada", "MX": "Mexico", "BR": "Brazil", "AR": "Argentina",
    "CL": "Chile", "CO": "Colombia", "PE": "Peru", "UY": "Uruguay", "CR": "Costa Rica",
    "GB": "United Kingdom", "IE": "Ireland", "DE": "Germany", "FR": "France", "NL": "Netherlands",
    "BE": "Belgium", "LU": "Luxembourg", "CH": "Switzerland", "AT": "Austria", "ES": "Spain",
    "PT": "Portugal", "IT": "Italy", "SE": "Sweden", "NO": "Norway", "DK": "Denmark",
    "FI": "Finland", "IS": "Iceland", "PL": "Poland", "CZ": "Czechia", "SK": "Slovakia",
    "HU": "Hungary", "RO": "Romania", "BG": "Bulgaria", "GR": "Greece", "HR": "Croatia",
    "RS": "Serbia", "SI": "Slovenia", "EE": "Estonia", "LV": "Latvia", "LT": "Lithuania",
    "UA": "Ukraine", "TR": "Turkey", "AM": "Armenia", "KW": "Kuwait", "IL": "Israel", "AE": "United Arab Emirates",
    "SA": "Saudi Arabia", "QA": "Qatar", "EG": "Egypt", "MA": "Morocco", "NG": "Nigeria",
    "KE": "Kenya", "ZA": "South Africa", "IN": "India", "PK": "Pakistan", "BD": "Bangladesh",
    "LK": "Sri Lanka", "SG": "Singapore", "MY": "Malaysia", "TH": "Thailand", "VN": "Vietnam",
    "ID": "Indonesia", "PH": "Philippines", "CN": "China", "HK": "Hong Kong", "TW": "Taiwan",
    "KR": "South Korea", "JP": "Japan", "AU": "Australia", "NZ": "New Zealand",
}

_ALPHA3 = {
    "USA": "US", "CAN": "CA", "MEX": "MX", "BRA": "BR", "ARG": "AR", "CHL": "CL", "COL": "CO",
    "PER": "PE", "URY": "UY", "CRI": "CR", "GBR": "GB", "IRL": "IE", "DEU": "DE", "FRA": "FR",
    "NLD": "NL", "BEL": "BE", "LUX": "LU", "CHE": "CH", "AUT": "AT", "ESP": "ES", "PRT": "PT",
    "ITA": "IT", "SWE": "SE", "NOR": "NO", "DNK": "DK", "FIN": "FI", "ISL": "IS", "POL": "PL",
    "CZE": "CZ", "SVK": "SK", "HUN": "HU", "ROU": "RO", "BGR": "BG", "GRC": "GR", "HRV": "HR",
    "SRB": "RS", "ARM": "AM", "KWT": "KW", "SVN": "SI", "EST": "EE", "LVA": "LV", "LTU": "LT", "UKR": "UA", "TUR": "TR",
    "ISR": "IL", "ARE": "AE", "SAU": "SA", "QAT": "QA", "EGY": "EG", "MAR": "MA", "NGA": "NG",
    "KEN": "KE", "ZAF": "ZA", "IND": "IN", "PAK": "PK", "BGD": "BD", "LKA": "LK", "SGP": "SG",
    "MYS": "MY", "THA": "TH", "VNM": "VN", "IDN": "ID", "PHL": "PH", "CHN": "CN", "HKG": "HK",
    "TWN": "TW", "KOR": "KR", "JPN": "JP", "AUS": "AU", "NZL": "NZ",
}

_ALIASES = {
    "united states of america": "US", "u.s.a.": "US", "u.s.": "US",
    "new mexico": "US", "new south wales": "AU", "new england": "US",
    "united kingdom": "GB", "great britain": "GB", "britain": "GB", "england": "GB",
    "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "deutschland": "DE", "the netherlands": "NL", "holland": "NL", "czech republic": "CZ",
    "korea": "KR", "republic of korea": "KR", "uae": "AE", "emirates": "AE",
    "türkiye": "TR", "turkiye": "TR", "viet nam": "VN", "méxico": "MX", "brasil": "BR",
    "españa": "ES", "polska": "PL", "österreich": "AT", "schweiz": "CH", "suisse": "CH",
}

_CITIES = {
    "US": "san francisco|sf|south san francisco|bay area|silicon valley|palo alto|mountain view|"
          "menlo park|sunnyvale|san jose|santa clara|cupertino|redwood city|san mateo|foster city|"
          "fremont|oakland|berkeley|los angeles|santa monica|playa vista|hawthorne|irvine|"
          "san diego|seattle|sea|bellevue|redmond|kirkland|new york|new york city|nyc|ny|brooklyn|"
          "boston|chicago|austin|dallas|houston|denver|boulder|atlanta|miami|washington dc|"
          "washington d.c.|dc|arlington|reston|ashburn|pittsburgh|philadelphia|raleigh|durham|"
          "charlotte|nashville|salt lake city|phoenix|minneapolis|detroit|columbus|starbase|"
          "bastrop|cape canaveral|mcgregor|vandenberg|memphis|woodinville|gloucester|wilmington|"
          "hillsboro|chandler|folsom|boise|manassas|secaucus|el segundo|lehi|st. louis|kansas city|indianapolis|"
          "madison|ann arbor|san antonio|orlando|tampa|las vegas|sacramento|novi",
    "CA": "toronto|vancouver|montreal|montréal|ottawa|waterloo|calgary|edmonton|quebec city|"
          "ontario|quebec|québec|british columbia|alberta|manitoba|nova scotia|saskatchewan",
    "GB": "london|manchester|edinburgh|glasgow|bristol|belfast|leeds|birmingham|oxford|reading|slough",
    "IE": "dublin|cork|galway|limerick",
    "DE": "berlin|munich|münchen|hamburg|frankfurt|cologne|köln|stuttgart|düsseldorf|hesse|bavaria",
    "FR": "paris|lyon|grenoble|sophia antipolis|toulouse|pantin",
    "NL": "amsterdam|rotterdam|utrecht|eindhoven|the hague",
    "CH": "zurich|zürich|geneva|lausanne|basel",
    "AT": "vienna|wien|graz|linz",
    "ES": "madrid|barcelona|valencia|malaga|málaga",
    "PT": "lisbon|lisboa|porto",
    "IT": "milan|milano|rome|turin",
    "SE": "stockholm|gothenburg|malmö|malmo",
    "NO": "oslo|bergen|trondheim",
    "DK": "copenhagen|aarhus",
    "FI": "helsinki|espoo",
    "PL": "warsaw|warszawa|krakow|kraków|wroclaw|wrocław|gdansk|gdańsk|poznan|poznań|łódź|lodz|gdynia|sopot|"
          "katowice|lublin|szczecin|bydgoszcz|białystok|bialystok|rzeszów|rzeszow|toruń|torun|"
          "częstochowa|czestochowa|sosnowiec|gliwice|opole|kielce|olsztyn|legnica|tarnów|tarnow|"
          "zielona góra|piotrków trybunalski|bielsko-biała|bielsko-biala",
    "CZ": "prague|praha|brno|ostrava|olomouc|plzeň|plzen|hradec králové|české budějovice|jihlava|liberec",
    "RO": "bucharest|cluj-napoca|cluj",
    "HU": "budapest",
    "EE": "tallinn",
    "LT": "vilnius",
    "UA": "kyiv|kiev|lviv",
    "RS": "belgrade|novi sad",
    "IS": "reykjavik|reykjavík",
    "IL": "tel aviv|tel aviv-yafo|herzliya|haifa|jerusalem|petah tikva|rehovot|ra'anana|raanana",
    "AE": "dubai|abu dhabi",
    "SA": "riyadh|jeddah",
    "IN": "bangalore|bengaluru|hyderabad|pune|chennai|mumbai|gurgaon|gurugram|noida|delhi|"
          "new delhi|kolkata|ahmedabad",
    "SG": "singapore",
    "JP": "tokyo|osaka|kyoto|yokohama|minato|nagasaki|kumamoto|hiroshima",
    "KR": "seoul|bundang|pangyo",
    "CN": "shanghai|beijing|shenzhen|hangzhou|guangzhou|suzhou|chengdu",
    "HK": "hong kong",
    "TW": "taipei|hsinchu|tainan",
    "AU": "sydney|melbourne|brisbane|perth|canberra",
    "NZ": "auckland|wellington",
    "BR": "são paulo|sao paulo|rio de janeiro|florianópolis",
    "MX": "mexico city|ciudad de méxico|guadalajara|monterrey",
    "CO": "bogotá|bogota|medellín|medellin",
    "AR": "buenos aires",
    "PH": "manila|cavite|cebu",
}

_US_STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california",
    "CO": "colorado", "CT": "connecticut", "DE": "delaware", "FL": "florida", "GA": "georgia",
    "HI": "hawaii", "ID": "idaho", "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas",
    "KY": "kentucky", "LA": "louisiana", "ME": "maine", "MD": "maryland", "MA": "massachusetts",
    "MI": "michigan", "MN": "minnesota", "MS": "mississippi", "MO": "missouri", "MT": "montana",
    "NE": "nebraska", "NV": "nevada", "NH": "new hampshire", "NJ": "new jersey",
    "NM": "new mexico", "NY": "new york", "NC": "north carolina", "ND": "north dakota",
    "OH": "ohio", "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania", "RI": "rhode island",
    "SC": "south carolina", "SD": "south dakota", "TN": "tennessee", "TX": "texas", "UT": "utah",
    "VT": "vermont", "VA": "virginia", "WA": "washington", "WV": "west virginia",
    "WI": "wisconsin", "WY": "wyoming", "DC": "district of columbia",
}

_REMOTE_RE = re.compile(r"\b(remote|distributed|anywhere|work from home|wfh|home[- ]office|home[- ]based)\b", re.I)


def _words_regex(phrases) -> re.Pattern:
    alternatives = sorted({p for p in phrases if p}, key=len, reverse=True)
    body = "|".join(re.escape(p) for p in alternatives)
    return re.compile(rf"(?<![\w]){'(?:' + body + ')'}(?![\w])", re.I)


def _build_name_table() -> dict[str, str | None]:
    table: dict[str, str | None] = {name.lower(): code for code, name in COUNTRY_NAMES.items()}
    table.update(_ALIASES)
    table["usa"] = "US"
    for code, cities in _CITIES.items():
        for city in cities.split("|"):
            table.setdefault(city, code)
    return table


_NAME_TABLE = _build_name_table()
_NAME_RE = _words_regex(_NAME_TABLE)
_ALPHA3_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(_ALPHA3) + r")(?![A-Za-z])")
_PREFIX_RE = re.compile(r"(?<![A-Za-z])(US|USA|UK)(?![A-Za-z])")
_STATE_NAME_RE = _words_regex(_US_STATES.values())
_STATE_CODE_RE = re.compile(
    r"(?:^|[,\-–]\s*|\s)(" + "|".join(_US_STATES) + r")(?=\s*(?:[,;)\-–]|$|\s+\d|\s+USA?\b))", re.I
)


def _segment_countries(segment: str) -> set[str]:
    found: set[str] = set()
    for match in _NAME_RE.finditer(segment):
        code = _NAME_TABLE.get(match.group(0).lower())
        if code:
            found.add(code)
    found.update(_ALPHA3[m.group(1)] for m in _ALPHA3_RE.finditer(segment))
    found.update("GB" if m.group(1) == "UK" else "US" for m in _PREFIX_RE.finditer(segment))
    if not found and (_STATE_NAME_RE.search(segment) or _STATE_CODE_RE.search(segment)):
        found.add("US")
    return found


@lru_cache(maxsize=20000)
def parse_location(text: str | None) -> tuple[frozenset[str], bool]:
    """Return (country codes, is_remote) for a free-text location."""
    if not text:
        return frozenset(), False
    cleaned = text.replace("�", ";").replace("•", ";").replace("|", ";").replace("·", ";")
    countries: set[str] = set()
    for segment in re.split(r"[;\n]", cleaned):
        if segment.strip():
            countries |= _segment_countries(segment)
    return frozenset(countries), bool(_REMOTE_RE.search(text))


def encode_countries(codes) -> str:
    """Stored form: ",DE,US," so a LIKE '%,US,%' filter matches whole codes; "" = unknown."""
    return f",{','.join(sorted(codes))}," if codes else ""


def flag(code: str) -> str:
    """Emoji flag for an ISO alpha-2 code ("US" -> 🇺🇸)."""
    if len(code) != 2 or not code.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in code.upper())

