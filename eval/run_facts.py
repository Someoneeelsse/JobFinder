"""Measure how well a model reads job postings, against hand-checked facts."""
import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

from app.llm import LLMError, OllamaBackend
from app.schemas import JobFacts
from app.services import facts as F

HERE = Path(__file__).parent


def user_prompt(p: dict, chars: int) -> str:
    """The same message app.services.facts.job_prompt builds, from a saved posting."""
    lines = [f"Job title: {p['title']}", f"Company: {p['company']}",
             f"Location: {p['location'] or 'not given'} (remote: not stated)"]
    if p.get("salary"):
        lines.append(f"Salary: {p['salary']}")
    text = p["description"]
    if len(text) > chars:
        text = F.trim_description(text, chars) if hasattr(F, "trim_description") else text[:chars] + " …"
    lines.append(f"\nDescription:\n{text}")
    return "\n".join(lines)


def system_prompt(name: str) -> str:
    if name == "current":
        return F.FACTS_SYSTEM
    return (HERE / "prompts" / f"{name}.txt").read_text(encoding="utf-8")


def _keys(skill: str) -> set[str]:
    return set(F._alternatives(skill))


def _match(skill: str, group: str) -> bool:
    options = {F.skill_key(o) for o in group.split("|")}
    keys = _keys(skill)
    return bool(keys & options) or any(k.startswith(o + " ") or o.startswith(k + " ") for k in keys for o in options)


def _concrete(skills: list[str]) -> list[str]:
    return F._concrete(skills)


def score_one(pred: dict, gold: dict) -> dict:
    facts = JobFacts.model_validate(pred)
    level = F._level(facts)
    must = _concrete(facts.must_have_skills)
    gold_must = [g for g in gold["must"] if F._useful([g.split("|")[0]])]
    gold_nice = gold["nice"]
    found = [g for g in gold_must if any(_match(s, g) for s in must + _concrete(facts.nice_to_have_skills))]
    right = [s for s in must if any(_match(s, g) for g in gold_must)]
    as_nice = [s for s in must if s not in right and any(_match(s, g) for g in gold_nice)]
    wrong = [s for s in must if s not in right and s not in as_nice]
    split = [g for g in gold_must if "|" in g and sum(_match(s, g) for s in must) >= 2]
    langs = sorted(x.strip().lower() for x in facts.required_languages)
    return {
        "kind": facts.work_kind in gold["kind"],
        "specialty": facts.specialty in gold["specialty"],
        "level": "any" in gold["level"] or level in gold["level"],
        "years": facts.min_years in gold["years"],
        "remote": facts.remote in gold["remote"],
        "langs": any(langs == sorted(x.lower() for x in ok) for ok in gold["langs"]),
        "must_found": (len(found), len(gold_must)),
        "must_right": (len(right), len(must)),
        "must_wrong": wrong, "must_nice": as_nice, "split": split,
        "missed": [g for g in gold_must if g not in found],
    }


def report(run: dict, gold: dict, verbose: bool = False) -> dict:
    rows = {jid: score_one(pred, gold[jid]) for jid, pred in run["answers"].items() if pred and jid in gold}
    n = len(rows)
    out = {f: sum(r[f] for r in rows.values()) / n for f in ("kind", "specialty", "level", "years", "remote", "langs")}
    found = sum(r["must_found"][0] for r in rows.values()), sum(r["must_found"][1] for r in rows.values())
    right = sum(r["must_right"][0] for r in rows.values()), sum(r["must_right"][1] for r in rows.values())
    out["skills_recall"] = found[0] / max(1, found[1])
    out["skills_precision"] = right[0] / max(1, right[1])
    out["split_groups"] = sum(len(r["split"]) for r in rows.values())
    out["nice_as_must"] = sum(len(r["must_nice"]) for r in rows.values())
    out["failed"] = sum(1 for p in run["answers"].values() if not p)
    out["avg_seconds"] = sum(run["seconds"].values()) / max(1, len(run["seconds"]))
    print(f"\n{run['label']}  ({n} postings, {out['failed']} failed, {out['avg_seconds']:.1f} s each)")
    for f in ("kind", "specialty", "level", "years", "remote", "langs"):
        print(f"  {f:10} {out[f]:6.0%}")
    print(f"  skills found   {out['skills_recall']:6.0%}  ({found[0]}/{found[1]} required skills)")
    print(f"  skills right   {out['skills_precision']:6.0%}  ({right[0]}/{right[1]} named must-haves)")
    print(f"  'one of' split {out['split_groups']:4}   plus-skills named as must-haves {out['nice_as_must']}")
    if verbose:
        for jid, r in rows.items():
            bad = [f for f in ("kind", "specialty", "level", "years", "remote", "langs") if not r[f]]
            if bad or r["missed"] or r["must_wrong"] or r["split"]:
                a = run["answers"][jid]
                print(f"  #{jid}: wrong {bad} | level={a['seniority']} years={a.get('min_years')} remote={a['remote']} "
                      f"langs={a['required_languages']} | missed {r['missed']} | extra {r['must_wrong']} | split {r['split']}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", default="current", help="'current' (the code's prompt) or a file in eval/prompts")
    ap.add_argument("--model", default=None)
    ap.add_argument("--think", action="store_true")
    ap.add_argument("--chars", type=int, default=4000)
    ap.add_argument("--ctx", type=int, default=None)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--score", help="score a saved run instead of running")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    gold = {k: v for k, v in json.loads((HERE / "gold.json").read_text(encoding="utf-8")).items() if k[0] != "_"}
    if args.score:
        report(json.loads(Path(args.score).read_text(encoding="utf-8")), gold, args.verbose)
        return
    postings = json.loads((HERE / "postings.json").read_text(encoding="utf-8"))[: args.limit]
    backend = OllamaBackend(model=args.model, think=args.think, num_ctx=args.ctx)
    system = system_prompt(args.prompt)
    label = f"{args.prompt} · {backend.name} · {args.chars} chars" + (f" · ctx {args.ctx}" if args.ctx else "")
    run = {"label": label, "answers": {}, "seconds": {}, "errors": {}}
    out = HERE / "runs" / (re.sub(r"[^\w.-]+", "_", label) + f"_{datetime.now():%H%M}.json")
    for i, p in enumerate(postings, 1):
        started = time.monotonic()
        try:
            answer = backend.structured(system, user_prompt(p, args.chars), JobFacts)
            run["answers"][str(p["id"])] = answer.model_dump()
        except LLMError as exc:
            run["answers"][str(p["id"])] = None
            run["errors"][str(p["id"])] = str(exc)
        run["seconds"][str(p["id"])] = time.monotonic() - started
        print(f"[{i}/{len(postings)}] {p['title'][:60]} ({run['seconds'][str(p['id'])]:.0f} s)", flush=True)
        out.write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
    report(run, gold, args.verbose)
    print(f"saved {out}")


if __name__ == "__main__":
    main()
