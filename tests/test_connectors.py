from app.connectors.greenhouse import GreenhouseConnector
from app.connectors.lever import LeverConnector
from app.connectors.ashby import AshbyConnector


class FakeConnector:
    def __init__(self, payload):
        self.payload = payload

    def get_json(self, url):
        return self.payload


def test_greenhouse_normalization():
    connector = GreenhouseConnector.__new__(GreenhouseConnector)
    connector.get_json = lambda url: {"jobs": [{
        "id": 123, "title": "Python Engineer", "absolute_url": "https://example.com/job/123",
        "location": {"name": "Oslo"}, "departments": [{"name": "Engineering"}],
        "updated_at": "2025-01-02T10:00:00Z", "content": "Build things"
    }]}
    jobs = connector.fetch_jobs("example")
    assert len(jobs) == 1
    assert jobs[0].external_id == "123"
    assert jobs[0].location == "Oslo"
    assert jobs[0].department == "Engineering"


def test_lever_normalization():
    connector = LeverConnector.__new__(LeverConnector)
    connector.get_json = lambda url: [{
        "id": "abc", "text": "Data Analyst", "hostedUrl": "https://example.com/abc",
        "categories": {"location": "Remote", "team": "Data", "commitment": "Full-time"},
        "descriptionPlain": "Analyze data", "createdAt": 1735812000000
    }]
    jobs = connector.fetch_jobs("example")
    assert jobs[0].title == "Data Analyst"
    assert jobs[0].location == "Remote"
    assert jobs[0].employment_type == "Full-time"


def test_ashby_normalization():
    connector = AshbyConnector.__new__(AshbyConnector)
    connector.get_json = lambda url: {"jobs": [{
        "id": "xyz", "title": "ML Engineer", "jobUrl": "https://example.com/xyz",
        "location": "Bergen", "department": "AI", "employmentType": "FullTime",
        "publishedAt": "2025-01-02T10:00:00Z"
    }]}
    jobs = connector.fetch_jobs("example")
    assert jobs[0].title == "ML Engineer"
    assert jobs[0].location == "Bergen"
    assert jobs[0].department == "AI"
