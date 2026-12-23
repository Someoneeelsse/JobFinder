"""The AI review of the best matches (app/services/review.py), with a fake model."""
from sqlalchemy import select

from app.config import settings
from app.models import Job, JobMatch, JobReviewRow
from app.schemas import CandidateProfile, JobFacts, ReviewVerdict
from app.services.facts import ProfileView, advice
from app.services.matching import rematch, score_pending
from app.services.profile import get_profile_row, load_profile, save_profile
from app.services.review import review_pending, review_stats, ruled_out, safe_adjustment
from tests.test_matching import FakeBackend, session


class FakeReviewer:
    name = "fake:reviewer"

    def __init__(self, verdicts):
        self.verdicts = verdicts
        self.prompts = []

    def check(self):
        return None

    def structured(self, system, user, schema):
        assert schema is ReviewVerdict
        self.prompts.append(user)
        title = next(t for t in self.verdicts if t in user)
        return self.verdicts[title]


def scored(session):
    score_pending(session, backend=FakeBackend(scores={"Backend Engineer": 90, "Data Engineer": 74}))
    return {m.job.title: m for m in session.scalars(select(JobMatch))}


def test_labels():
    assert [advice(s) for s in (90, 85, 72, 60, 40)] == ["strong_apply", "strong_apply", "apply", "reach", "skip"]
    assert advice(60, role_fits=False) == "skip" and advice(None) is None


def test_adjustments_are_capped_reasoned_and_never_raise_ruled_out_jobs(monkeypatch):
    monkeypatch.setattr(settings, "review_max_adjustment", 15)
    missing, cv = ["Kafka", "GCP", "Maven"], "Built an event pipeline with Kafka and Java at Acme. Deployed on GCP."
    assert safe_adjustment(ReviewVerdict(adjustment=30, reason="Kafka and GCP in the Acme project"), False, missing, cv) == 10
    assert safe_adjustment(ReviewVerdict(adjustment=30, reason="Kafka in the Acme project"), False, missing, cv) == 5
    assert safe_adjustment(ReviewVerdict(adjustment=10, reason="Maven shown in the CV"), False, missing, cv) == 0
    assert safe_adjustment(ReviewVerdict(adjustment=10, reason="Strong Java 21 and Spring"), False, missing, cv) == 0
    assert safe_adjustment(ReviewVerdict(adjustment=10, reason="Kafka in a project"), False, [], cv) == 0
    assert safe_adjustment(ReviewVerdict(adjustment=-40, reason="clearance"), blocked=False) == -15
    assert safe_adjustment(ReviewVerdict(adjustment=10, reason=""), blocked=False) == 0
    assert safe_adjustment(ReviewVerdict(adjustment=10, reason="Kafka"), True, missing, cv) == 0
    assert safe_adjustment(ReviewVerdict(adjustment=-10, reason="x"), blocked=True) == -10

    me = ProfileView(CandidateProfile(seniority="mid", preferred_countries=["PL"], languages=["English"]))
    job = Job(title="Engineer", countries=",PL,", is_remote=False)
    facts = dict(work_kind="engineering", specialty="backend", seniority="mid", allowed_regions=["PL"])
    assert not ruled_out(JobFacts(**facts), me, job)
    assert ruled_out(JobFacts(**{**facts, "allowed_regions": ["US"]}), me, job)
    assert ruled_out(JobFacts(**facts, required_languages=["German"]), me, job)
    assert ruled_out(JobFacts(**{**facts, "work_kind": "management"}), me, job)
    assert ruled_out(JobFacts(**facts), me, Job(title="Head of Engineering", countries=",PL,"))


def test_review_moves_scores_and_keeps_both(session, monkeypatch):
    monkeypatch.setattr(settings, "review_min_score", 70)
    matches = scored(session)
    assert (matches["Backend Engineer"].score, matches["Data Engineer"].score) == (91, 74)
    assert review_stats(session)["to_review"] == 2
    matches["Data Engineer"].concerns = "Missing: Kafka"
    row = get_profile_row(session)
    row.cv_text = "Jane Doe. Python developer. Acme: built a Kafka event pipeline."
    session.commit()

    reviewer = FakeReviewer({
        "Backend Engineer": ReviewVerdict(adjustment=-20, reason="Requires security clearance", why="w", stress="s"),
        "Data Engineer": ReviewVerdict(adjustment=6, reason="Kafka in the Acme project", why="Fits", stress="Lead with Kafka"),
    })
    run = review_pending(session, backend=reviewer)
    assert (run.reviewed, run.raised, run.lowered) == (2, 1, 1)
    assert "Candidate profile" in reviewer.prompts[0] and "Job posting" in reviewer.prompts[0]
    backend_job, data_job = matches["Backend Engineer"], matches["Data Engineer"]
    assert (backend_job.base_score, backend_job.score, backend_job.verdict) == (91, 76, "good")
    assert (data_job.base_score, data_job.score) == (74, 79)
    row = session.scalar(select(JobReviewRow).where(JobReviewRow.job_id == data_job.job_id))
    assert (row.reason, row.stress) == ("Kafka in the Acme project", "Lead with Kafka")
    assert review_stats(session)["to_review"] == 0 and review_pending(session, backend=reviewer).reviewed == 0

    data_job.model, data_job.score = "old", 1
    session.commit()
    rematch(session)
    assert "Kafka" not in (data_job.concerns or "")
    assert (data_job.base_score, data_job.score) == (74, 74)

    profile = load_profile(get_profile_row(session))
    save_profile(session, profile.model_copy(update={"headline": "Senior Python dev"}))
    rematch(session)
    assert (data_job.base_score, data_job.score) == (74, 74)
    assert review_stats(session)["to_review"] == 2


def test_a_raise_stops_counting_once_the_rules_credit_the_skill():
    from app.services.review import kept_adjustment
    cv = "Built CI/CD with GitHub Actions; DevOps for Kubernetes clusters"
    reason = "CV shows CI/CD and DevOps"
    assert kept_adjustment(10, reason, "Missing: Kotlin, CI/CD, DevOps", cv) == 10
    assert kept_adjustment(15, reason, "Missing: Kotlin, Kafka", cv) == 0
    assert kept_adjustment(15, reason, "Missing: Kotlin, DevOps", cv) == 5
    assert kept_adjustment(-10, "Needs C++", "Missing: Kotlin", cv) == -10
