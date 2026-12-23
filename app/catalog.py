"""Built-in catalog of well-known tech companies and their public ATS boards."""
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company


@dataclass(frozen=True)
class KnownCompany:
    name: str
    provider: str
    board_id: str
    category: str


def _c(category, *rows):
    return [KnownCompany(name, provider, board_id, category) for name, provider, board_id in rows]


KNOWN_COMPANIES: list[KnownCompany] = [
    *_c("AI",
        ("Anthropic", "greenhouse", "anthropic"),
        ("OpenAI", "ashby", "openai"),
        ("Scale AI", "greenhouse", "scaleai"),
        ("Cohere", "ashby", "cohere"),
        ("Perplexity", "ashby", "perplexity"),
        ("ElevenLabs", "ashby", "elevenlabs"),
        ("Harvey", "ashby", "harvey"),
        ("Cursor", "ashby", "cursor")),
    *_c("Fintech",
        ("Stripe", "greenhouse", "stripe"),
        ("Coinbase", "greenhouse", "coinbase"),
        ("Robinhood", "greenhouse", "robinhood"),
        ("Affirm", "greenhouse", "affirm"),
        ("Brex", "greenhouse", "brex"),
        ("Ramp", "ashby", "ramp"),
        ("Plaid", "ashby", "plaid"),
        ("Block", "greenhouse", "block")),
    *_c("Cloud & Data",
        ("Databricks", "greenhouse", "databricks"),
        ("Snowflake", "ashby", "snowflake"),
        ("Cloudflare", "greenhouse", "cloudflare"),
        ("Datadog", "greenhouse", "datadog"),
        ("MongoDB", "greenhouse", "mongodb"),
        ("Elastic", "greenhouse", "elastic"),
        ("ClickHouse", "ashby", "clickhouse"),
        ("Fivetran", "greenhouse", "fivetran")),
    *_c("Developer Tools & Security",
        ("GitLab", "greenhouse", "gitlab"),
        ("Twilio", "greenhouse", "twilio"),
        ("Vercel", "greenhouse", "vercel"),
        ("Okta", "greenhouse", "okta"),
        ("Supabase", "ashby", "supabase"),
        ("1Password", "ashby", "1password")),
    *_c("Enterprise & Productivity",
        ("Figma", "greenhouse", "figma"),
        ("Notion", "ashby", "notion"),
        ("Asana", "greenhouse", "asana"),
        ("HubSpot", "greenhouse", "hubspotjobs"),
        ("Linear", "ashby", "linear"),
        ("Intercom", "greenhouse", "intercom"),
        ("Palantir", "lever", "palantir")),
    *_c("Consumer",
        ("Airbnb", "greenhouse", "airbnb"),
        ("Reddit", "greenhouse", "reddit"),
        ("Pinterest", "greenhouse", "pinterest"),
        ("Lyft", "greenhouse", "lyft"),
        ("Discord", "greenhouse", "discord"),
        ("Dropbox", "greenhouse", "dropbox"),
        ("Duolingo", "greenhouse", "duolingo"),
        ("Instacart", "greenhouse", "instacart"),
        ("Roblox", "greenhouse", "roblox"),
        ("Spotify", "lever", "spotify")),
    *_c("Autonomy & Space",
        ("Waymo", "greenhouse", "waymo"),
        ("SpaceX", "greenhouse", "spacex"),
        ("Zoox", "lever", "zoox")),
    *_c("Semiconductors & Hardware",
        ("NVIDIA", "workday", "nvidia.wd5/NVIDIAExternalCareerSite"),
        ("Intel", "workday", "intel.wd1/External"),
        ("Broadcom", "workday", "broadcom.wd1/External_Career"),
        ("Micron", "workday", "micron.wd1/External"),
        ("Applied Materials", "workday", "amat.wd1/External"),
        ("Analog Devices", "workday", "analogdevices.wd1/External"),
        ("Samsung", "workday", "sec.wd3/Samsung_Careers"),
        ("Sony", "workday", "sonyglobal.wd1/SonyGlobalCareers"),
        ("HP", "workday", "hp.wd5/ExternalCareerSite"),
        ("Cisco", "workday", "cisco.wd5/Cisco_Careers"),
        ("Motorola Solutions", "workday", "motorolasolutions.wd5/Careers")),
    *_c("Enterprise & Productivity",
        ("Adobe", "workday", "adobe.wd5/external_experienced"),
        ("Workday", "workday", "workday.wd5/Workday"),
        ("Red Hat", "workday", "redhat.wd5/jobs"),
        ("Accenture", "workday", "accenture.wd103/AccentureCareers")),
    *_c("Fintech",
        ("PayPal", "workday", "paypal.wd1/jobs"),
        ("Mastercard", "workday", "mastercard.wd1/CorporateCareers"),
        ("Visa", "workday", "visa.wd5/Visa")),
    *_c("Developer Tools & Security",
        ("CrowdStrike", "workday", "crowdstrike.wd5/crowdstrikecareers")),
    *_c("Consumer",
        ("Snap", "workday", "snapchat.wd1/snap"),
        ("eBay", "workday", "ebay.wd5/apply"),
        ("Zillow", "workday", "zillow.wd5/Zillow_Group_External")),
    *_c("Cloud & Data",
        ("Equinix", "workday", "equinix.wd1/External")),
    *_c("Fintech",
        ("SumUp", "greenhouse", "sumup"),
        ("XTB", "lever", "eu/xtb"),
        ("Remitly", "workday", "remitly.wd5/remitly_careers"),
        ("Nordea", "nordea", "nordea")),
    *_c("Consumer",
        ("Allegro", "allegro", "allegro")),
    *_c("Enterprise & Productivity",
        ("Veeva Systems", "lever", "veeva"),
        ("Atlassian", "atlassian", "atlassian")),
    *_c("Consumer",
        ("Netflix", "eightfold", "explore.jobs.netflix.net/netflix.com")),
    *_c("Cloud & Data",
        ("Amazon", "amazon", "category[]=software-development")),
    *_c("Gaming",
        ('11 bit studios', 'recruitee', '11bitstudios'),
        ('People Can Fly', 'smartrecruiters', 'PeopleCanFly'),
        ('Bloober Team', 'traffit', 'blooberteam'),
        ('Huuuge Games', 'recruitee', 'huuuge'),
        ('Ten Square Games', 'recruitee', 'tensquaregames'),
        ('CI Games', 'teamtailor', 'cigames')),
    *_c("Health",
        ('Docplanner', 'ashby', 'docplanner'),
        ('Infermedica', 'traffit', 'infer')),
    *_c("Consumer",
        ('Brainly', 'ashby', 'brainly'),
        ('InPost', 'smartrecruiters', 'inpost')),
    *_c("Enterprise & Productivity",
        ('Text', 'lever', 'text'),
        ('Survicate', 'traffit', 'survicate'),
        ('Kontakt.io', 'ashby', 'kontakt')),
    *_c("Developer Tools & Security",
        ('Spacelift', 'teamtailor', 'spacelift'),
        ('Vercom', 'traffit', 'vercom')),
    *_c("AI",
        ('Zowie', 'ashby', 'zowie'),
        ('Deepsense.ai', 'teamtailor', 'deepsense')),
    *_c("IT Services & Consulting",
        ('STX Next', 'traffit', 'stxnext'),
        ('Polcode', 'traffit', 'polcode'),
        ('Lingaro', 'lever', 'lingarogroup'),
        ('Appsilon', 'teamtailor', 'appsilon-1739358905')),
    *_c("Fintech",
        ('Autopay', 'traffit', 'autopay')),
    *_c("Job board",
        ("JustJoin.it", "justjoin", "java,python,devops,javascript,admin"),
        ("SolidJobs", "solidjobs", "it")),
    *_c("Marketing & AdTech",
        ('Equativ', 'lever', 'equativ'),
        ('RTB House', 'greenhouse', 'rtbhouse')),
]

CATEGORIES: list[str] = list(dict.fromkeys(c.category for c in KNOWN_COMPANIES))


_BY_BOARD = {(c.provider, c.board_id.lower()): c for c in KNOWN_COMPANIES}


def category_for(provider: str, board_id: str, own: str | None = None) -> str:
    """A company's own category if set (e.g. from an import), else its catalog category, else "Other"."""
    if own:
        return own
    known = _BY_BOARD.get((provider, board_id.lower()))
    return known.category if known else "Other"


def find_known(name: str) -> KnownCompany | None:
    """Case/punctuation-insensitive catalog lookup by company name."""
    key = re.sub(r"[^a-z0-9]", "", name.lower())
    return next((c for c in KNOWN_COMPANIES if re.sub(r"[^a-z0-9]", "", c.name.lower()) == key), None)


def companies_in(categories: list[str] | None = None) -> list[KnownCompany]:
    if not categories:
        return list(KNOWN_COMPANIES)
    wanted = {c.lower() for c in categories}
    return [c for c in KNOWN_COMPANIES if c.category.lower() in wanted]


def seed_companies(session: Session, entries: list[KnownCompany] | None = None) -> dict:
    """Insert catalog companies that aren't registered yet. Safe to run repeatedly."""
    entries = KNOWN_COMPANIES if entries is None else entries
    existing = set(session.execute(select(Company.provider, Company.board_id)).all())
    added = []
    for entry in entries:
        if (entry.provider, entry.board_id) in existing:
            continue
        session.add(Company(name=entry.name, provider=entry.provider, board_id=entry.board_id))
        existing.add((entry.provider, entry.board_id))
        added.append(entry.name)
    session.commit()
    return {"added": added, "skipped": len(entries) - len(added)}
