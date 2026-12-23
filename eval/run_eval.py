"""How well does AI scoring agree with hand-judged scores? Read-only: the database isn't changed."""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import get_session
from app.llm import get_backend
from app.models import Job, JobMark, JobMatch
from app.schemas import JobFacts
from app.services.facts import (
    FACTS_SYSTEM, FACTS_VERSION, checks_from_facts, facts_json, job_countries, job_prompt)
from app.services.feedback import GOOD, WANTED, agreement, mark_agreement
from app.services.matching import score_from_checks, verdict_for
from app.services.profile import get_profile_row, load_profile

REFERENCE = Path(__file__).with_name("reference.json")
FACTS_CACHE = Path(__file__).with_name(".facts_cache.json")
REFRESH = False


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    result = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            result[order[k]] = (i + j) / 2
        i = j + 1
    return result


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else 0.0


def report(rows, title):
    refs = [r["ref"] for r in rows]
    got = [r["got"] for r in rows]
    mae = sum(abs(a - b) for a, b in zip(refs, got)) / len(rows)
    same = sum(verdict_for(a) == verdict_for(b) for a, b in zip(refs, got))
    false_good = [r for r in rows if r["ref"] < 50 and r["got"] >= 70]
    missed = [r for r in rows if r["ref"] >= 70 and r["got"] < 50]
    print(f"\n== {title} ({len(rows)} jobs)")
    print(f"average error {mae:5.1f} points · rank agreement {spearman(refs, got):.2f} · "
          f"same verdict {same}/{len(rows)} · poor scored as good {len(false_good)} · good scored as poor {len(missed)}")
    for r in sorted(rows, key=lambda r: -abs(r["ref"] - r["got"]))[:8]:
        print(f"  ref {r['ref']:3} got {r['got']:3}  {r['title'][:60]}  {r.get('why', '')[:90]}")


def report_marks(rows, title):
    """rows: {"mark", "got", "title"}."""
    wanted = [r["got"] for r in rows if r["mark"] in WANTED]
    dismissed = [r["got"] for r in rows if r["mark"] not in WANTED]
    pairs = agreement(wanted, dismissed)
    print(f"\n== {title} ({len(wanted)} saved/applied, {len(dismissed)} dismissed)")
    print(f"saved/applied scored {GOOD}+: {sum(s >= GOOD for s in wanted)}/{len(wanted)} · "
          f"dismissed scored {GOOD}+: {sum(s >= GOOD for s in dismissed)}/{len(dismissed)} · "
          f"pairwise agreement {'n/a' if pairs is None else f'{pairs:.2f}'} (1.0 perfect, 0.5 coin toss)")
    wrong = [r for r in rows if (r["mark"] in WANTED) != (r["got"] >= GOOD)]
    for r in sorted(wrong, key=lambda r: -abs(r["got"] - GOOD))[:8]:
        print(f"  {r['mark']:9} got {r['got']:3}  {r['title'][:60]}  {r.get('why', '')[:90]}")


def stored_marks():
    with get_session() as session:
        result = mark_agreement(session, misses=8)
    pairs = "n/a" if result.agreement is None else f"{result.agreement:.2f}"
    print(f"\n== stored scores vs your marks ({result.wanted} saved/applied, {result.dismissed} dismissed, "
          f"{result.unscored} marked but not scored now)")
    print(f"saved/applied scored {GOOD}+: {result.wanted_good}/{result.wanted} · "
          f"dismissed scored {GOOD}+: {result.dismissed_good}/{result.dismissed} · pairwise agreement {pairs}")
    for m in result.misses:
        print(f"  {m.mark:9} got {m.score:3}  {m.title[:60]} ({m.company})")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stored", action="store_true", help="compare the scores already in the database")
    parser.add_argument("--marks", action="store_true", help="use your saved/applied/dismissed marks as the reference")
    parser.add_argument("--refresh", action="store_true", help="read the jobs' facts again instead of using the cache")
    args = parser.parse_args()
    global REFRESH
    REFRESH = args.refresh
    if args.marks and args.stored:
        stored_marks()
        return
    if args.marks:
        with get_session() as session:
            marks = dict(session.execute(select(JobMark.job_id, JobMark.status)
                                         .where(JobMark.user_id.is_(None))).all())
        if not marks:
            print("No marked jobs yet: save, apply to or dismiss some jobs in the app first.")
            return
        score_live({job_id: {"mark": status} for job_id, status in marks.items()},
                   lambda rows, title: report_marks(rows, title + " vs your marks"))
        return
    reference = {j["id"]: j["score"] for j in json.loads(REFERENCE.read_text(encoding="utf-8"))["jobs"]}

    with get_session() as session:
        row = get_profile_row(session)
        profile = load_profile(row)
        jobs = {j.id: j for j in session.scalars(select(Job).where(Job.id.in_(reference))
                                                  .options(selectinload(Job.company)))}
        missing = set(reference) - set(jobs)
        if missing:
            print(f"(skipping {len(missing)} reference jobs no longer in the database)")
        if args.stored:
            stored = {m.job_id: m for m in session.scalars(select(JobMatch).where(
                JobMatch.profile_id == row.id, JobMatch.job_id.in_(reference), JobMatch.score.is_not(None)))}
            rows = [{"ref": reference[i], "got": stored[i].score, "title": jobs[i].title} for i in jobs if i in stored]
            report(rows, "stored scores")
            return
    score_live({job_id: {"ref": score} for job_id, score in reference.items()}, report)


def score_live(targets: dict[int, dict], report_fn):
    """Score the given jobs now. targets: job id -> extra fields for each row."""
    with get_session() as session:
        profile = load_profile(get_profile_row(session))
        jobs = {j.id: j for j in session.scalars(select(Job).where(Job.id.in_(targets))
                                                  .options(selectinload(Job.company)))}
        missing = set(targets) - set(jobs)
        if missing:
            print(f"(skipping {len(missing)} jobs no longer in the database)")
        prompts = {i: job_prompt(j) for i, j in jobs.items()}

    try:
        cache = {} if REFRESH else json.loads(FACTS_CACHE.read_text(encoding="utf-8")).get(FACTS_VERSION, {})
    except (OSError, ValueError):
        cache = {}
    backend = None
    rows, started = [], time.monotonic()
    for n, (job_id, prompt) in enumerate(prompts.items(), start=1):
        if str(job_id) in cache:
            facts = JobFacts.model_validate(cache[str(job_id)])
        else:
            backend = backend or get_backend()
            facts = backend.structured(FACTS_SYSTEM, prompt, JobFacts)
            cache[str(job_id)] = json.loads(facts_json(facts))
            FACTS_CACHE.write_text(json.dumps({FACTS_VERSION: cache}, ensure_ascii=False, indent=1), encoding="utf-8")
        job = jobs[job_id]
        checks = checks_from_facts(facts, profile, job_countries(job), bool(job.is_remote))
        score, concerns = score_from_checks(checks, profile, job.title, job.job_field)
        why = (f"{facts.work_kind[:3]}/{facts.specialty}/{checks.seniority_required}/{checks.skills_match}/"
               f"loc:{checks.location_ok}{'' if checks.language_ok else '/lang'}")
        row = {**targets[job_id], "got": score, "title": job.title, "why": why}
        rows.append(row)
        expected = f"ref {row['ref']:3}" if "ref" in row else f"{row['mark']:9}"
        print(f"[{n:2}/{len(prompts)}] {expected} got {score:3}  {why:48} {job.title[:45]}", flush=True)
    name = backend.name if backend else "cached facts"
    report_fn(rows, f"{name}, facts-based scoring ({time.monotonic() - started:.0f} s)")


if __name__ == "__main__":
    main()
