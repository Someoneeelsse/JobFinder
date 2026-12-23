import pytest

from app.fields import FIELDS, OTHER, classify_job, fields_for_roles


@pytest.mark.parametrize("title, department, field", [
    ("Senior Backend Engineer (Java)", "", "software"),
    ("Salesforce Developer", "", "software"),
    ("System Engineer / Full-Stack Developer", "", "software"),
    ("Programista Java", "", "software"),
    ("Senior Data Scientist", "Data Science", "data"),
    ("AI Automation Engineer", "", "data"),
    ("Senior Infrastructure Engineer", "Engineering", "it"),
    ("BMS Engineer", "", "hardware"),
    ("Propulsion Technician", "", "hardware"),
    ("IT Field Service Technician II", "", "it"),
    ("Senior IT Automation Engineer", "", "it"),
    ("IT Recruiter", "", "hr"),
    ("Robotics SDE, Safe Autonomy", "Software Development", "software"),
    ("Vertriebsmitarbeiter*in (m/w/d)", "", "sales"),
    ("Automatyk / Programista PLC", "", "software"),
    ("Senior Product Designer", "", "product"),
    ("Product Lead - Infrastructure", "Product", "product"),
    ("Technical Program Manager", "Engineering", "pm"),
    ("Sales Engineer", "", "sales"),
    ("Strategic Account Executive, Poland", "Sales", "sales"),
    ("Przedstawiciel handlowy", "", "sales"),
    ("CRM Campaign Manager", "", "marketing"),
    ("Customer Success Manager", "", "support"),
    ("Regional Director, AI Deployment", "Customer Success", "support"),
    ("Technical Recruiter", "", "hr"),
    ("Workday Specialist", "People", "hr"),
    ("Senior Legal Counsel", "Operations", "finance"),
    ("Księgowa", "", "finance"),
    ("Magazynier", "", "operations"),
    ("Kierowca kat. C", "", "operations"),
    ("Engineer", "Sales", "sales"),
    ("Engineer", "", "software"),
    ("Reporter, News", "Editorial", OTHER),
    (None, None, OTHER),
])
def test_classify(title, department, field):
    assert classify_job(title, department) == field


def test_every_rule_points_to_a_known_field():
    from app.fields import _BROAD, _RULES
    assert {f for f, _ in _RULES + _BROAD} <= set(FIELDS)


def test_fields_for_roles():
    assert fields_for_roles(["Backend Engineer", "Python Developer", "Data Engineer", "Wizard"]) == [
        "software", "data"]
