"""Matching a job's facts to a profile, in code (app/services/facts.py)."""
from app.schemas import CandidateProfile, JobFacts
from app.services.facts import checks_from_facts, profile_skills, region_codes, skill_coverage, target_specialties
from app.services.matching import score_from_checks

ME = CandidateProfile(headline="Software Engineer", seniority="mid", roles_wanted=["Java Backend Developer", "DevOps"],
                      core_skills=["Java 21", "Python", "Docker", "Kubernetes", "React"],
                      secondary_skills=["Spring Boot", "PostgreSQL", "AWS", "GitHub Actions"],
                      languages=["Polish (native)", "English (fluent)"], preferred_countries=["PL"])


def facts(**changes) -> JobFacts:
    base = dict(work_kind="engineering", specialty="backend", seniority="mid",
                must_have_skills=["Java", "Spring", "Kubernetes", "Docker"], allowed_regions=["PL"], summary="Backend Java developer")
    return JobFacts(**{**base, **changes})


def score(f: JobFacts, title="Engineer", field="software") -> int:
    return score_from_checks(checks_from_facts(f, ME, title=title), ME, title, field)[0]


def test_regions_and_country_codes():
    assert "PL" in region_codes("EU")
    assert region_codes("PL") == {"PL"} and region_codes("Worldwide") is None
    assert region_codes("Mars") is False


def test_where_you_can_work():
    assert checks_from_facts(facts(allowed_regions=["EU"]), ME).location_ok == "yes"
    assert checks_from_facts(facts(allowed_regions=["Americas"]), ME).location_ok == "no"
    assert checks_from_facts(facts(allowed_regions=["US"]), ME).location_ok == "no"
    assert checks_from_facts(facts(allowed_regions=[]), ME, {"PL"}).location_ok == "yes"
    assert checks_from_facts(facts(allowed_regions=[], remote="remote"), ME).location_ok == "unclear"
    assert checks_from_facts(facts(allowed_regions=[]), ME, {"DE"}).location_ok == "no"


def test_skills_with_versions_aliases_and_implied_knowledge():
    known = profile_skills(ME)
    assert {"java", "spring boot", "sql", "ci/cd", "cloud", "containers"} <= known
    c = skill_coverage(facts(must_have_skills=["Java/Kotlin", "Spring", "K8s", "Go"]), known)
    assert (c.level, c.have, c.missing, c.share, c.main_missing) == (
        "strong", ["Java/Kotlin", "Spring", "K8s"], ["Go"], 0.75, False)
    assert skill_coverage(facts(must_have_skills=["Software", "AI"]), known).level == "partial"
    c = skill_coverage(facts(must_have_skills=["Java", "Git", "SQL", "Agile", "CI/CD", "HTML", "MCP"]), known,
                       "built mcp servers for claude")
    assert (c.share, c.missing, c.concrete) == (1.0, [], 3)
    c = skill_coverage(facts(must_have_skills=[".NET", "Vue.js", "TypeScript", "Azure", "Docker"]), known | {"typescript", "azure"})
    assert c.main_missing and c.level == "partial"


def test_roles_levels_and_languages():
    assert target_specialties(ME) >= {"backend", "fullstack", "devops"}
    assert score(facts()) == 94
    assert score(facts(seniority="senior")) == 82
    assert score(facts(seniority="unclear", min_years=8)) == 59
    assert score(facts(), title="Staff Engineer") == 59
    assert score(facts(specialty="mobile")) == 65
    assert score(facts(work_kind="adjacent")) == 45
    assert score(facts(work_kind="other"), field="business") <= 20
    assert score(facts(work_kind="management")) == 15
    assert score(facts(required_languages=["German"])) == 15
    assert score(facts(required_languages=["English"])) == 94
    assert score(facts(must_have_skills=["Java", "Go", "Rust", "Kafka"])) == 74 - 6
    assert score(facts(must_have_skills=["Java"])) == 75
    assert [score(facts(must_have_skills=["Java", "Spring", "Docker", "Kubernetes"][:n])) for n in (2, 3, 4)] == [
        87, 91, 94]
    assert score(facts(must_have_skills=["Pega", "Java", "Spring", "Docker"])) < 70
    assert score(facts(), title="FinOps Cloud Engineer") < 70
    assert score(facts(seniority="junior", min_years=0)) == 84
    assert score(facts(seniority="junior", min_years=2)) == 94
    assert score(facts(), title="Demo Architect") == 82
    domain = ME.model_copy(update={"domains": ["building automation"]})
    assert score_from_checks(checks_from_facts(facts(), domain, title="Java dev for building automation"), domain)[0] == 99


def test_implied_skills_and_desk_tools():
    known = profile_skills(ME.model_copy(update={"secondary_skills": [*ME.secondary_skills, "FastAPI"]}))
    c = skill_coverage(facts(must_have_skills=["Java", "Spring Data", "Spring Framework", "Uvicorn", "Pydantic",
                                               "OpenAPI/Swagger", "Linux"]), known)
    assert c.missing == [] and c.share == 1.0
    c = skill_coverage(facts(must_have_skills=["Java", "Docker", "JUnit", "Windows", "Microsoft Office", "Teams"]),
                       known)
    assert (c.missing, c.concrete) == (["JUnit"], 3)


def test_levels_from_years_and_titles():
    assert score(facts(seniority="senior", min_years=3)) == 94
    assert score(facts(seniority="senior", min_years=5)) == 82
    assert score(facts(), title="Senior Engineer") == 82
    assert score(facts(seniority="intern", min_years=2), title="Intermediate Backend Engineer") == 94
    assert score(facts(seniority="unclear"), title="2027 Summer Intern, Software Engineer") == 54
    assert score(facts(seniority="intern", min_years=0)) == 54
    assert score(facts(seniority="unclear", min_years=0), title="Junior Engineer - Early Career") == 84


def test_background_makes_an_iot_job_your_kind_of_role():
    domain = ME.model_copy(update={"domains": ["IoT", "building automation"]})
    iot = facts(specialty="embedded", summary="IoT platform for buildings")
    assert score_from_checks(checks_from_facts(iot, domain, title="Inżynier IoT"), domain)[0] == 99
    assert score(iot) < 70
    other = checks_from_facts(facts(), domain, title="People Systems Engineer",
                              text="We love building automations for HR")
    assert other.domain == ""


def test_reasons_and_concerns_name_skills():
    checks = checks_from_facts(facts(must_have_skills=["Java", "Go"]), ME)
    assert checks.reasons == "Backend Java developer. You have: Java"
    assert checks.concerns == "Missing: Go"


def test_concepts_the_model_lists_as_skills_dont_count():
    from app.services.facts import is_concept
    for concept in ("order routing", "low-latency systems", "distributed systems", "incident response",
                    "modern backend language", "Bachelor’s degree in Computer Science", "5 years of Java experience"):
        assert is_concept(concept), concept
    for tech in ("Java", "AWS", "Node.js", "C#", "CI/CD", "Python / Kotlin", "Spring Boot", "terraform",
                 "containerization", "relational databases"):
        assert not is_concept(tech), tech


def test_a_posting_written_in_spanish_needs_spanish():
    from app.services.facts import posting_language
    spanish = ("Buscamos un desarrollador con experiencia en Python para unirse a nuestro equipo. "
               "Trabajarás con los equipos de producto y las herramientas del día a día, para que la "
               "experiencia de los usuarios sea la mejor. Conocimientos de Docker y Kubernetes. ") * 4
    english = ("We are looking for a developer with experience in Python to join our team. You will work "
               "with the product teams and the tools you need, and your ideas will shape the platform. ") * 4
    assert posting_language(spanish) == "spanish"
    assert posting_language(english) is None
    assert posting_language("Short text") is None
