"""A demo database: made-up companies, jobs and a candidate, scored by the real matching rules."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.industries import INDUSTRIES
from app.models import Company, Employer, Job, JobFactsRow, JobMark
from app.schemas import CandidateProfile, Education, Experience, JobFacts, JobListing, Project

PROFILE = CandidateProfile(
    headline="Backend Engineer — Python & Java",
    summary="Backend engineer with 4 years building Python and Java services, APIs and the cloud setup they run on.",
    location="Kraków, Poland",
    years_experience=4,
    seniority="mid",
    experience=[
        Experience(title="Backend Engineer", company="Riverstone Payments", location="Kraków",
                   start="2023-03", end="present",
                   highlights=["Built FastAPI services for card payments.", "Moved deployments to Kubernetes."]),
        Experience(title="Software Developer", company="Bluefield Systems", location="Katowice",
                   start="2021-09", end="2023-02", highlights=["Java/Spring Boot APIs for logistics customers."]),
    ],
    projects=[Project(name="Weatherline", description="Sensor data pipeline with live dashboards",
                      stack=["Python", "FastAPI", "PostgreSQL", "React"])],
    core_skills=["Python", "FastAPI", "Java", "Spring Boot", "PostgreSQL", "Docker", "Kubernetes"],
    secondary_skills=["AWS", "Terraform", "React", "TypeScript", "Redis", "GitHub Actions", "Grafana", "Linux"],
    education=[Education(degree="BSc Computer Science", school="AGH University of Krakow", start="2017", end="2021")],
    languages=["Polish (native)", "English (fluent)"],
    roles_wanted=["Backend Engineer", "Python Developer", "Java Developer", "Platform Engineer"],
    job_fields=["software", "it"],
    preferred_countries=["PL"],
    remote="any",
    expected_salary=18000,
    domains=["payments", "IoT"],
)

CV_TEXT = """Alex Nowak — Backend Engineer (Python & Java) · Kraków, Poland · alex@example.com
A fictional candidate for the JobFinder demo."""

COMPANIES = [
    ("Northwind Logistics", "greenhouse", None, "logistics"), ("Pixelforge Games", "lever", None, "gaming"),
    ("Verdant Energy", "ashby", None, "energy"), ("Brightpath Bank", "workday", None, "finance"),
    ("Orbital Labs", "teamtailor", None, "aerospace"), ("Kestrel Health", "greenhouse", None, "health"),
    ("Tidewater Retail", "smartrecruiters", None, "retail"), ("Cobalt Cloud", "ashby", None, "software"),
    ("Lumen Analytics", "lever", None, "ai_data"), ("Harbor Mobility", "recruitee", None, "automotive"),
    ("Acme Software House", "greenhouse", "consultancy", "it_services"),
    ("TalentBridge Recruitment", "lever", "agency", "other"),
]

_J = JobFacts
JOBS = [
    ("Northwind Logistics", "Python Backend Engineer (Mid)", "Kraków, Poland; Remote", "18,000–24,000 PLN/month",
     "Permanent", 1, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=3,
                        must_have_skills=["Python", "FastAPI", "PostgreSQL", "Docker"],
                        nice_to_have_skills=["Kubernetes", "AWS"], remote="hybrid", allowed_regions=["PL"],
                        summary="Python/FastAPI services for route planning and warehouse tracking.")),
    ("Northwind Logistics", "Senior Java Engineer — Shipments", "Kraków, Poland", "24,000–30,000 PLN/month",
     "Permanent", 4, _J(work_kind="engineering", specialty="backend", seniority="senior", min_years=6,
                        must_have_skills=["Java", "Spring Boot", "Kafka", "PostgreSQL"], remote="hybrid",
                        allowed_regions=["PL"], summary="Event-driven Java services for shipment tracking.")),
    ("Verdant Energy", "Software Engineer — Smart Grid IoT", "Gdańsk, Poland; Remote", "17,000–22,000 PLN/month",
     "Permanent", 2, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=2,
                        must_have_skills=["Python", "MQTT", "PostgreSQL", "Docker"],
                        nice_to_have_skills=["Grafana", "InfluxDB"], remote="remote", allowed_regions=["PL"],
                        summary="Collects and processes IoT readings from energy meters.")),
    ("Verdant Energy", "Platform Engineer (Kubernetes)", "Remote, Poland", "19,000–25,000 PLN/month",
     "Permanent", 6, _J(work_kind="engineering", specialty="devops", seniority="mid", min_years=3,
                        must_have_skills=["Kubernetes", "Terraform", "AWS", "Linux"],
                        nice_to_have_skills=["Python", "Grafana"], remote="remote", allowed_regions=["PL"],
                        summary="Runs the Kubernetes platform and Terraform for all product teams.")),
    ("Brightpath Bank", "Java Developer — Payments", "Warszawa, Poland", "16,000–21,000 PLN/month",
     "Permanent", 3, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=3,
                        must_have_skills=["Java", "Spring Boot", "Oracle", "REST"], remote="hybrid",
                        allowed_regions=["PL"], required_languages=["Polish", "English"],
                        summary="Payment APIs for retail banking.")),
    ("Brightpath Bank", "Mainframe COBOL Developer", "Warszawa, Poland", None, "Permanent", 9,
     _J(work_kind="engineering", specialty="backend", seniority="senior", min_years=5,
        must_have_skills=["COBOL", "z/OS", "DB2"], remote="onsite", allowed_regions=["PL"],
        summary="Maintains core banking batch jobs on the mainframe.")),
    ("Orbital Labs", "Fullstack Engineer — Mission Control", "Kraków, Poland; Remote", "18,000–23,000 PLN/month",
     "Permanent", 1, _J(work_kind="engineering", specialty="fullstack", seniority="mid", min_years=3,
                        must_have_skills=["Python", "React", "TypeScript", "PostgreSQL"],
                        nice_to_have_skills=["Docker"], remote="hybrid", allowed_regions=["PL"],
                        summary="Web tools that plan and monitor satellite passes.")),
    ("Orbital Labs", "Embedded C++ Engineer", "Kraków, Poland", None, "Permanent", 12,
     _J(work_kind="engineering", specialty="embedded", seniority="mid", min_years=3,
        must_have_skills=["C++", "RTOS", "Embedded Linux"], remote="onsite", allowed_regions=["PL"],
        summary="Flight software for small satellites.")),
    ("Kestrel Health", "Backend Developer (Python/Django)", "Wrocław, Poland; Remote", "15,000–19,000 PLN/month",
     "Permanent", 5, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=2,
                        must_have_skills=["Python", "Django", "PostgreSQL"], nice_to_have_skills=["Celery"],
                        remote="remote", allowed_regions=["PL"], summary="Booking and patient-record APIs.")),
    ("Kestrel Health", "iOS Developer", "Wrocław, Poland", None, "Permanent", 8,
     _J(work_kind="engineering", specialty="mobile", seniority="mid", min_years=3, must_have_skills=["Swift", "iOS"],
        remote="hybrid", allowed_regions=["PL"], summary="The patient app for iPhone.")),
    ("Tidewater Retail", "Senior Python Engineer — Pricing", "Poznań, Poland; Remote", "130–160 PLN/hour",
     "B2B", 2, _J(work_kind="engineering", specialty="backend", seniority="senior", min_years=5,
                  must_have_skills=["Python", "FastAPI", "Redis", "AWS"], remote="remote", allowed_regions=["PL"],
                  summary="Real-time pricing services for 900 stores.")),
    ("Tidewater Retail", "Junior QA Tester", "Poznań, Poland", "7,000–9,000 PLN/month", "Permanent", 3,
     _J(work_kind="engineering", specialty="qa", seniority="junior", min_years=0,
        must_have_skills=["Manual testing", "Jira"], remote="onsite", allowed_regions=["PL"],
        summary="Manual testing of the shop website.")),
    ("Cobalt Cloud", "Site Reliability Engineer", "Remote, Poland", "20,000–27,000 PLN/month", "Permanent", 1,
     _J(work_kind="engineering", specialty="devops", seniority="mid", min_years=3,
        must_have_skills=["Linux", "Kubernetes", "Prometheus", "Python"], nice_to_have_skills=["Go"],
        remote="remote", allowed_regions=["PL"], summary="Keeps a multi-region cloud platform reliable.")),
    ("Cobalt Cloud", "Go Backend Engineer", "Remote, Poland", "20,000–26,000 PLN/month", "Permanent", 7,
     _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=3,
        must_have_skills=["Go", "gRPC", "Kubernetes"], remote="remote", allowed_regions=["PL"],
        summary="Control-plane services written in Go.")),
    ("Lumen Analytics", "Data Engineer", "Warszawa, Poland; Remote", "17,000–22,000 PLN/month", "Permanent", 4,
     _J(work_kind="engineering", specialty="data", seniority="mid", min_years=3,
        must_have_skills=["Python", "Spark", "Airflow", "SQL"], remote="hybrid", allowed_regions=["PL"],
        summary="Batch and streaming pipelines for retail analytics.")),
    ("Lumen Analytics", "Engineering Manager", "Warszawa, Poland", None, "Permanent", 10,
     _J(work_kind="management", specialty="backend", seniority="manager", min_years=8,
        must_have_skills=["People management"], remote="hybrid", allowed_regions=["PL"],
        summary="Leads two backend teams.")),
    ("Harbor Mobility", "Java/Kotlin Backend Engineer", "Gdynia, Poland; Remote", "16,000–22,000 PLN/month",
     "Permanent", 2, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=3,
                        must_have_skills=["Java", "Kotlin", "Spring Boot", "PostgreSQL"], remote="hybrid",
                        allowed_regions=["PL"], summary="Ticketing and fleet services for public transport.")),
    ("Harbor Mobility", "Frontend Developer (React)", "Gdynia, Poland", "14,000–18,000 PLN/month", "Permanent", 6,
     _J(work_kind="engineering", specialty="frontend", seniority="mid", min_years=2,
        must_have_skills=["React", "TypeScript", "CSS"], remote="hybrid", allowed_regions=["PL"],
        summary="The rider web app.")),
    ("Pixelforge Games", "Backend Engineer — Live Services", "Katowice, Poland", "16,000–21,000 PLN/month",
     "Permanent", 3, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=3,
                        must_have_skills=["Java", "Redis", "Kubernetes"], nice_to_have_skills=["Kafka"],
                        remote="hybrid", allowed_regions=["PL"], summary="Matchmaking and player-data services.")),
    ("Pixelforge Games", "Unity Gameplay Programmer", "Katowice, Poland", None, "Permanent", 11,
     _J(work_kind="engineering", specialty="other", seniority="mid", min_years=3, must_have_skills=["C#", "Unity"],
        remote="onsite", allowed_regions=["PL"], summary="Gameplay features for a mobile RPG.")),
    ("Pixelforge Games", "Python Tools Developer", "Berlin, Germany", "€5,000–6,000/month", "Permanent", 5,
     _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=2,
        must_have_skills=["Python", "Qt"], remote="onsite", allowed_regions=["DE"],
        summary="Build and content tools for game designers.")),
    ("Acme Software House", "Python Developer for a fintech client", "Remote, Poland", "140–170 PLN/hour", "B2B",
     1, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=3,
           must_have_skills=["Python", "FastAPI", "AWS"], remote="remote", allowed_regions=["PL"],
           summary="Body leasing to a fintech client.")),
    ("TalentBridge Recruitment", "Java Developer (our client: an insurer)", "Łódź, Poland", "18,000–23,000 PLN/month",
     "Permanent", 2, _J(work_kind="engineering", specialty="backend", seniority="mid", min_years=3,
                        must_have_skills=["Java", "Spring Boot"], remote="hybrid", allowed_regions=["PL"],
                        summary="Recruiting for an insurance company.")),
]

MARKS = {"Python Backend Engineer (Mid)": "applied", "Software Engineer — Smart Grid IoT": "saved",
         "Mainframe COBOL Developer": "dismissed"}


def _description(facts: JobFacts) -> str:
    years = f"<li>{facts.min_years}+ years of commercial experience</li>" if facts.min_years else ""
    must = "".join(f"<li>{skill}</li>" for skill in facts.must_have_skills)
    nice = "".join(f"<li>{skill}</li>" for skill in facts.nice_to_have_skills)
    return (f"<p>{facts.summary} (A fictional job for the JobFinder demo.)</p>"
            f"<h3>What we expect</h3><ul>{years}{must}</ul>"
            + (f"<h3>Nice to have</h3><ul>{nice}</ul>" if nice else "")
            + "<h3>We offer</h3><ul><li>Private medical care</li><li>Learning budget</li></ul>")


def is_seeded(session: Session) -> bool:
    return bool(session.scalar(select(func.count()).select_from(Job)))


def seed(session: Session) -> int:
    """Fill an empty database with the demo; returns the number of jobs."""
    from app.employers import set_industry, set_type, tag_employers
    from app.services.facts import FACTS_VERSION, facts_json
    from app.services.ingestion import IngestionService
    from app.services.matching import rematch
    from app.services.profile import save_profile

    class _Listed:
        last_fetch_complete = True
        supports_details = False

    now = datetime.now(timezone.utc)
    companies = {}
    for name, provider, _, industry in COMPANIES:
        company = Company(name=name, provider=provider, board_id=name.lower().replace(" ", "-"),
                          category=INDUSTRIES[industry], last_fetched_at=now)
        session.add(company)
        companies[name] = company
    session.commit()

    service = IngestionService(session)
    facts_by_title = {}
    for name, company in companies.items():
        listings = [JobListing(external_id=f"demo-{i}", title=title, url=f"https://example.com/jobs/demo-{i}",
                               location=location, employment_type=contract, salary=salary,
                               description=_description(facts), posted_at=now - timedelta(days=days))
                    for i, (owner, title, location, salary, contract, days, facts) in enumerate(JOBS)
                    if owner == name]
        service._upsert(session, company, _Listed(), listings)
        facts_by_title.update({title: facts for owner, title, *_rest, facts in JOBS if owner == name})
    session.commit()

    tag_employers(session)
    for name, _, kind, industry in COMPANIES:
        employer = session.scalar(select(Employer).where(Employer.company_id == companies[name].id))
        if employer is not None:
            set_industry(session, employer, industry)
            if kind:
                set_type(session, employer, kind)

    jobs = session.scalars(select(Job)).all()
    for job in jobs:
        session.add(JobFactsRow(job_id=job.id, data=facts_json(facts_by_title[job.title]),
                                job_hash=job.content_hash, version=FACTS_VERSION, model="demo"))
        if job.title in MARKS:
            session.add(JobMark(job_id=job.id, status=MARKS[job.title]))
    session.commit()

    save_profile(session, PROFILE, cv_text=CV_TEXT)
    rematch(session)
    return len(jobs)
