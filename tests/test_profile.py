from app.schemas import CandidateProfile, CVBasics, CVHistory, CVSkills, Education, Experience, Project
from app.services.profile import (
    clean_cv_text, extract_profile, home_location, profile_text, years_from_experience,
)

CV = """Jane  Kowalska

Software  Engineer  —  Java  &  Python

Gdynia,  Poland  ·  jane@example.com  ·  +48  500  100  200  ·  jane.dev

Profile
Engineer with 3+ years in Java and Python.

Technical  Skills
Java 21 · Spring Boot · Python · FastAPI · Docker

Experience
System  Engineer  /  Developer   Jan 2025 — Present
Fjord  Controls  ·  Trondheim
– Built Java modules.

System Engineer   Aug 2023 — Nov 2024
Nordic Systems · Trondheim
– Wrote Python tooling.

Selected Projects
Beacon   Building management platform
Stack: Java 21 · React · Docker

Education
Bachelor in Automation and Robotics 2020 — 2023
Gdańsk University of Technology

Languages
Polish (native) · English (fluent)
"""


class ScriptedBackend:
    """Returns canned answers per extraction step, including made-up facts the code must drop."""
    name = "scripted"

    def __init__(self):
        self.calls = []

    def check(self):
        return None

    def structured(self, system, user, schema):
        self.calls.append((system, user, schema))
        if schema is CVBasics:
            return CVBasics(headline="Software Engineer — Java & Python", seniority="senior",
                            languages=["Polish (native)", "English (fluent)", "German (C1)"],
                            education=[Education(degree="Bachelor in Automation and Robotics",
                                                 school="Gdańsk University of Technology",
                                                 start="2020", end="2023"),
                                       Education(degree="PhD", school="MIT")],
                            certifications=["AWS Solutions Architect — Amazon (2024)"])
        if schema is CVHistory:
            return CVHistory(
                experience=[
                    Experience(title="System Engineer / Developer", company="Fjord Controls",
                               location="Trondheim", start="2025-01", end="present", highlights=["Built Java modules."]),
                    Experience(title="System Engineer", company="Nordic Systems", location="Trondheim",
                               start="2023-08", end="2024-11"),
                    Experience(title="CTO", company="Google", location="Oslo", start="2020-01", end="2021-01"),
                ],
                projects=[Project(name="Beacon", description="BMS platform", stack=["Java 21", "React", "Rust"]),
                          Project(name="Imaginary", description="x")])
        return CVSkills(core_skills=["Java", "Python", "Kotlin", "java"], secondary_skills=["Docker", "Java", "Go"],
                        roles_wanted=["Backend Engineer"])


def test_clean_text_and_home_location_from_the_contact_line():
    text = clean_cv_text(CV)
    assert "Software Engineer — Java & Python" in text and "  " not in text
    assert home_location(text) == ("Gdynia, Poland", ["PL"])
    assert home_location("Jane Doe\nEngineer\njane@x.com\n\nExperience\nDev · Acme · Bergen, Norway") == ("", [])


def test_extraction_keeps_only_what_the_cv_says():
    backend = ScriptedBackend()
    profile = extract_profile(CV, backend=backend)

    assert len(backend.calls) == 3
    assert all("lives in Gdynia, Poland" in user for _system, user, _schema in backend.calls)
    assert profile.location == "Gdynia, Poland"
    assert profile.preferred_countries == ["PL"]
    assert [j.company for j in profile.experience] == ["Fjord Controls", "Nordic Systems"]
    assert profile.experience[0].location == "Trondheim"
    assert [p.name for p in profile.projects] == ["Beacon"]
    assert profile.projects[0].stack == ["Java 21", "React"]
    assert profile.core_skills == ["Java", "Python"]
    assert profile.secondary_skills == ["Docker"]
    assert profile.languages == ["Polish (native)", "English (fluent)"]
    assert [e.school for e in profile.education] == ["Gdańsk University of Technology"]
    assert profile.certifications == []
    assert profile.notes == ""
    assert profile.years_experience == 3 and profile.seniority == "mid"
    assert profile.job_fields == ["software", "it"]


def test_reextracting_keeps_your_preferences():
    mine = CandidateProfile(roles_wanted=["Java Developer"], roles_to_avoid=["Sales"], remote="hybrid_ok",
                            preferred_countries=["PL", "DE"], notes="No gambling", headline="old")
    profile = extract_profile(CV, backend=ScriptedBackend(), keep=mine)
    assert profile.headline == "Software Engineer — Java & Python"
    assert (profile.roles_wanted, profile.roles_to_avoid, profile.remote, profile.preferred_countries,
            profile.notes) == (["Java Developer"], ["Sales"], "hybrid_ok", ["PL", "DE"], "No gambling")


def test_years_count_overlapping_jobs_once():
    jobs = [Experience(start="2020-01", end="2021-12"), Experience(start="2021-01", end="2022-12"),
            Experience(start="bad", end="")]
    assert years_from_experience(jobs) == 3
    assert years_from_experience([]) is None


def test_profile_text_for_the_scoring_prompt():
    profile = extract_profile(CV, backend=ScriptedBackend())
    text = profile_text(profile)
    assert "Lives in: Gdynia, Poland" in text
    assert "- System Engineer / Developer at Fjord Controls (Trondheim), 2025-01 – present" in text
    assert "Countries they can work in: Poland (PL)" in text


def test_old_saved_profiles_load_without_model_written_notes():
    from app.models import Profile
    from app.services.profile import load_profile

    old = '{"headline": "x", "core_skills": ["Python"], "notes": "Currently based in Bergen"}'
    profile = load_profile(Profile(data=old))
    assert profile.core_skills == ["Python"] and profile.notes == ""
    new = CandidateProfile(notes="My own note").model_dump_json()
    assert load_profile(Profile(data=new)).notes == "My own note"
