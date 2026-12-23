import argparse
from sqlalchemy import select
from app.catalog import CATEGORIES, companies_in, find_known, seed_companies
from app.database import init_db, get_session
from app.models import Company
from app.services.companies import open_job_counts, remove_companies, set_active
from app.services.detection import BoardDetector, name_from_board_id, parse_board_url
from app.services.ingestion import IngestionService, group_errors


def main():
    parser = argparse.ArgumentParser(description="AI Job Hunter ingestion CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch-all", aliases=["fetch"], help="Fetch new jobs from every active company and job board")
    fetch.add_argument("--until-done", action="store_true",
                       help="Keep going, round after round, with only the boards that have more to read "
                            "(JustJoin and SolidJobs pages, job descriptions) until they're done")
    fetch.add_argument("--rounds", type=int, default=10, help="With --until-done: at most this many rounds (default 10)")
    one = sub.add_parser("fetch-company")
    one.add_argument("--company-id", type=int, required=True)

    seed = sub.add_parser("seed-known", help="Add the built-in catalog of well-known tech companies")
    seed.add_argument("--category", action="append", choices=CATEGORIES,
                      help="Only seed this category (repeatable). Default: all.")
    sub.add_parser("list-known", help="Show the built-in company catalog")

    backup = sub.add_parser("backup", help="Database and state folder in one zip, to move to another computer")
    backup.add_argument("--upload", action="store_true",
                        help="Also put it on your GitHub repository's 'data' release (needs gh)")
    restore = sub.add_parser("restore", help="Put a backup's database and state folder in place")
    restore.add_argument("file", nargs="?", help="The backup zip (default: download it with --download)")
    restore.add_argument("--download", action="store_true", help="Get the newest backup from the 'data' release")
    restore.add_argument("--force", action="store_true", help="Replace an existing database (kept as .before-restore)")

    imp = sub.add_parser("import-list", help="Find job boards for a markdown list of companies")
    imp.add_argument("path", help="File with lines like '- [Name](https://careers.url) | Location | Notes'")
    imp.add_argument("--add", action="store_true", help="Add every company whose board was found")
    imp.add_argument("--refresh", action="store_true", help="Ignore cached results and check everything again")
    imp.add_argument("--include-unverified", action="store_true",
                     help="With --add: also add name guesses that couldn't be confirmed")
    imp.add_argument("--source", help="List name shown on the added companies (default: from the file name)")

    tf = sub.add_parser("test-feed", help="Try a company feed from company_feeds.json without saving anything")
    tf.add_argument("name", help="Feed name, e.g. allegro")

    disc = sub.add_parser("discover", help="Find the own job systems of employers seen on job boards (JustJoin.it)")
    disc.add_argument("--limit", type=int, default=200, help="Employers to check this run, most jobs first")
    disc.add_argument("--add", action="store_true", help="Follow the confirmed ones right away")
    bf = sub.add_parser("find-boards", help="Find company job boards in the Common Crawl index, then check them")
    bf.add_argument("--collect", action="store_true", help="Read the index for board addresses (slow, resumable)")
    bf.add_argument("--check", type=int, default=0, metavar="N", help="Check N boards not checked yet")
    bf.add_argument("--countries", default="", help="Show boards with IT jobs in these countries, e.g. PL,DE")
    sub.add_parser("list-companies", help="Show monitored companies with their ids")
    for command, text in (("pause", "Stop fetching these companies (keeps their jobs)"),
                          ("resume", "Start fetching paused companies again")):
        p = sub.add_parser(command, help=text)
        p.add_argument("company_ids", type=int, nargs="+", metavar="ID")
    remove = sub.add_parser("remove", help="Delete companies and their stored jobs")
    remove.add_argument("company_ids", type=int, nargs="+", metavar="ID")
    remove.add_argument("--yes", action="store_true", help="Actually delete (otherwise only shows what would go)")

    detect = sub.add_parser("detect", help="Auto-detect a company's Greenhouse/Lever/Ashby/Workday board")
    detect.add_argument("name", help="Company name or careers-page URL")
    detect.add_argument("--add", action="store_true", help="Register the best match as a company")

    pi = sub.add_parser("profile-import", help="Build your profile from a CV (PDF or text) with the AI model")
    pi.add_argument("path", help="CV file: .pdf, .txt or .md")
    sc = sub.add_parser("score", help="Score new or changed jobs against your profile")
    sc.add_argument("--limit", type=int, help="Score at most this many jobs (default: SCORE_MAX_PER_RUN)")
    sc.add_argument("--only", choices=("all", "direct", "consultancy"), default="all",
                    help="Read only jobs at direct employers, or only at consultancies (default: all)")
    rv = sub.add_parser("review", help="AI second opinion with your CV on the best matches")
    rv.add_argument("--limit", type=int, default=None, help="How many (default REVIEW_PER_RUN)")
    ind = sub.add_parser("industries", help="The AI reads the industry of employers that have none yet")
    ind.add_argument("--limit", type=int, default=None, help="Read at most this many employers")
    sub.add_parser("daily", help="fetch-all, then industries, score and review (for a scheduled task)")
    args = parser.parse_args()

    if args.command in ("backup", "restore"):
        run_backup_command(args)
        return

    if args.command == "list-known":
        for entry in companies_in():
            print(f"{entry.category:28} {entry.name:20} {entry.provider:11} {entry.board_id}")
        return

    if args.command == "detect":
        known = find_known(args.name)
        with BoardDetector() as detector:
            if known:
                hit = detector.probe(known.provider, known.board_id)
                hits = [hit] if hit else []
                print(f"{known.name} is in the built-in catalog.")
            else:
                hits = detector.detect(args.name)
        if not hits:
            raise SystemExit(f"No public job board found for {args.name!r}. "
                             "For Workday sites, pass the careers URL (…myworkdayjobs.com/…).")
        for hit in hits:
            print(f"{hit.provider:11} {hit.board_id:24} {hit.job_count} open jobs")
        if args.add:
            best = hits[0]
            init_db()
            with get_session() as session:
                if session.scalar(select(Company).where(Company.provider == best.provider,
                                                        Company.board_id == best.board_id)):
                    print("Already registered.")
                else:
                    is_url = "." in args.name and parse_board_url(args.name) is not None
                    if known:
                        name = known.name
                    elif is_url:
                        name = name_from_board_id(best.board_id)
                    else:
                        name = args.name
                    session.add(Company(name=name, provider=best.provider, board_id=best.board_id))
                    session.commit()
                    print(f"Added {name} ({best.provider}/{best.board_id}).")
        return

    if args.command == "import-list":
        import_list(args)
        return

    if args.command == "find-boards":
        find_boards(args)
        return
    if args.command == "discover":
        discover_employers(args)
        return
    if args.command == "test-feed":
        test_feed(args.name)
        return

    init_db()
    if args.command in ("profile-import", "score", "review", "daily", "industries"):
        run_matching_command(args)
        return
    with get_session() as session:
        if args.command in ("list-companies", "pause", "resume", "remove"):
            manage_companies(session, args)
            return
        if args.command == "seed-known":
            result = seed_companies(session, companies_in(args.category))
            print(f"Added {len(result['added'])} companies, skipped {result['skipped']} already registered.")
            return
        service = IngestionService(session)
        if args.command in ("fetch-all", "fetch"):
            fetch_all(session, rounds=max(1, args.rounds) if args.until_done else 1)
            return
        else:
            company = session.scalar(select(Company).where(Company.id == args.company_id))
            if company is None:
                raise SystemExit(f"Company {args.company_id} not found")
            result = service.fetch_company(company)
        print(result)


def run_backup_command(args):
    from pathlib import Path

    from app.backup import BackupError, download, make_backup, restore_backup, upload
    try:
        if args.command == "backup":
            path = make_backup()
            print(f"Backup: {path} ({path.stat().st_size / 1e6:.0f} MB)")
            if args.upload:
                upload(path)
                print("Uploaded to the 'data' release of your GitHub repository.")
            return
        if args.download:
            path = download()
            print(f"Downloaded {path} ({path.stat().st_size / 1e6:.0f} MB)")
        elif args.file:
            path = Path(args.file)
        else:
            raise BackupError("Give the backup zip, or --download to get it from GitHub.")
        for what in restore_backup(path, force=args.force):
            print(f"Restored {what}")
    except BackupError as exc:
        raise SystemExit(str(exc))


def fetch_all(session, rounds: int = 1):
    """Fetch every active company; with ``rounds`` > 1, then fetch again only the ones that still have pages or
    descriptions to read, until none do or the rounds run out.
    """
    def progress(done, total, name, r):
        note = f" ({len(r['errors'])} warning(s))" if r["errors"] else ""
        more = " · more to read" if r.get("more") else ""
        more += f" · skipped {r['skipped']} at consultancies/agencies" if r.get("skipped") else ""
        print(f"[{done:>3}/{total}] {name:20} new {r['new']:>4} · changed {r['updated']:>4} · "
              f"unchanged {r['unchanged']:>4} · closed {r['closed']:>3} · "
              f"described {r['described']:>3}{more}{note}", flush=True)

    service = IngestionService(session)
    result = service.fetch_all(on_progress=progress)
    for round_no in range(2, rounds + 1):
        if not result["more"]:
            break
        print(f"\nRound {round_no}: {len(result['more'])} board(s) have more to read", flush=True)
        more = service.fetch_all(company_ids=result["more"], on_progress=progress)
        for key in ("new", "updated", "unchanged", "closed", "described"):
            result[key] += more[key]
        result["errors"] += more["errors"]
        result["more"] = more["more"]
    if rounds > 1 and result["more"]:
        print(f"\nStopped after {rounds} rounds; {len(result['more'])} board(s) still have more to read.")
    try:
        from app.employers import tag_employers
        tagged = tag_employers(session)
        print(f"Tagged {tagged['employers']['consultancy']} consultancies and {tagged['employers']['agency']} agencies.")
    except Exception as exc:
        print(f"Tagging employers failed: {exc}")
    print(f"\nTotal: {result['new']} new · {result['updated']} changed · {result['unchanged']} unchanged · "
          f"{result['closed']} closed · {result['described']} descriptions fetched")
    for message, companies in group_errors(result["errors"]):
        names = ", ".join(companies[:10]) + (f" and {len(companies) - 10} more" if len(companies) > 10 else "")
        print(f"  ! {len(companies)} × {message}\n      {names}")


def run_matching_command(args):
    from pathlib import Path

    from app.llm import LLMError
    from app.services.facts import MAX_FACT_FAILURES
    from app.services.matching import NoProfile, match_stats, rematch, score_pending
    from app.services.profile import CVReadError, cv_text_from_file, extract_profile, save_profile

    with get_session() as session:
        if args.command == "profile-import":
            path = Path(args.path)
            if not path.exists():
                raise SystemExit(f"File not found: {path}")
            try:
                text = cv_text_from_file(path.name, path.read_bytes())
                print(f"Read {len(text):,} characters. Asking the model to extract your profile…", flush=True)
                profile = extract_profile(text)
            except (CVReadError, LLMError) as exc:
                raise SystemExit(str(exc))
            save_profile(session, profile, cv_text=text)
            rematch(session)
            print(profile.model_dump_json(indent=2))
            print("\nSaved. Review and correct it on the Profile page before scoring.")
            return

        if args.command == "daily":
            fetch_all(session)
            print()

        if args.command in ("industries", "daily"):
            from app.industries import INDUSTRIES
            from app.services.industries import industry_stats, read_industries

            print(f"{industry_stats(session)['pending']:,} employers have no industry yet.", flush=True)

            def industry_read(done, total, employer):
                print(f"[{done:>4}/{total}] {INDUSTRIES.get(employer.industry or '', 'failed'):<28} {employer.name}",
                      flush=True)

            try:
                run = read_industries(session, limit=getattr(args, "limit", None), on_progress=industry_read)
            except LLMError as exc:
                raise SystemExit(str(exc))
            print(f"\nRead {run.read} industries in {run.seconds:.0f} s, {run.failed} failed.")
            for error in run.errors:
                print(f"  ! {error}")
            if run.stopped and args.command == "industries":
                raise SystemExit(run.stopped)
            print()
            if args.command == "industries":
                return

        if args.command in ("score", "daily"):
            stats = match_stats(session)
            if stats.has_profile:
                by = stats.pending_by_employer
                print(f"{stats.candidates:,} jobs pass the pre-filter, {stats.pending:,} need reading "
                      f"({by.get('direct', 0):,} at direct employers, {by.get('consultancy', 0):,} at consultancies).",
                      flush=True)

            def progress(done, total, job, match):
                result = f"{match.score:>3}" if match else "ERR"
                print(f"[{done:>4}/{total}] {result}  {job.title[:60]} · {job.company.name}", flush=True)

            try:
                run = score_pending(session, limit=getattr(args, "limit", None), on_progress=progress,
                                    who=getattr(args, "only", "all"))
            except (NoProfile, LLMError) as exc:
                raise SystemExit(str(exc))
            per_job = run.seconds / max(1, run.scored + run.failed)
            print(f"\nScored {run.scored} jobs in {run.seconds:.0f} s ({per_job:.1f} s per job), "
                  f"{run.failed} failed.")
            for error in run.errors:
                print(f"  ! {error}")
            if run.given_up:
                print(f"  {run.given_up} job(s) failed {MAX_FACT_FAILURES} times and won't be tried again "
                      "unless their posting changes.")
            if run.stopped:
                raise SystemExit(run.stopped)
            print()

        if args.command in ("review", "daily"):
            from app.services.review import review_pending

            def reviewed(done, total, job, r):
                change = f"{r.adjustment:+d}" if r.adjustment else " ±0"
                print(f"[{done:>3}/{total}] {change:>4}  {job.title[:60]}  {r.reason or ''}"[:160], flush=True)

            try:
                run = review_pending(session, limit=getattr(args, "limit", None), on_progress=reviewed)
            except (NoProfile, LLMError) as exc:
                raise SystemExit(str(exc))
            print(f"\nReviewed {run.reviewed} best matches in {run.seconds:.0f} s: {run.raised} raised, "
                  f"{run.lowered} lowered, {run.failed} failed.")
            for error in run.errors:
                print(f"  ! {error}")
            print()


def test_feed(name: str):
    import time
    from collections import Counter

    from app.connectors.feeds import FeedConnector, load_feeds
    from app.locations import parse_location

    if name not in load_feeds():
        raise SystemExit(f"No feed named {name!r}. Available: {', '.join(sorted(load_feeds())) or '(none)'}")
    connector = FeedConnector()
    try:
        started = time.time()
        jobs = connector.fetch_jobs(name)
        print(f"{name}: {len(jobs)} jobs in {time.time() - started:.1f}s"
              f"{'' if connector.last_fetch_complete else ' (fewer than the feed says it has!)'}")
        if not jobs:
            print("No jobs: check list.url, list.items and paging.")
            return
        empty = Counter(f for j in jobs for f in ("location", "department", "posted_at", "apply_url", "description")
                        if not getattr(j, f))
        if empty:
            print("Empty fields:", ", ".join(f"{f} {n}/{len(jobs)}" for f, n in empty.most_common()))
        placed = sum(1 for j in jobs if parse_location(j.location)[0])
        print(f"Country recognised for {placed}/{len(jobs)} locations")
        for job in jobs[:5]:
            print(f"\n- {job.title}\n  {job.location} | {job.department} | posted {job.posted_at}\n"
                  f"  open:  {job.url}\n  apply: {job.apply_url}")
        if connector.supports_details and not jobs[0].description:
            details = connector.fetch_details(name, jobs[0].external_id)
            text = (details.description if details else None) or "(nothing found: check details.selector)"
            print(f"\nDescription of the first job (from its page):\n{text[:600]}")
    finally:
        connector.close()


def import_list(args):
    from collections import Counter
    from pathlib import Path

    from app.importer import add_found, import_files, run_import, source_for

    path = Path(args.path)
    if not path.exists():
        raise SystemExit(f"File not found: {path}")

    def progress(done, total, r):
        if r.found or done % 50 == 0 or done == total:
            hit = f"{r.provider}/{r.board_id} ({r.job_count} jobs, via {r.method})" if r.found else "-"
            print(f"[{done:>4}/{total}] {r.name[:28]:28} {hit}", flush=True)

    results = run_import(path, refresh=args.refresh, on_progress=progress)
    found = [r for r in results if r.found]
    print(f"\n{len(results)} companies: job board found for {len(found)} "
          f"({sum(r.job_count for r in found):,} open jobs)")
    print("  by provider:", dict(Counter(r.provider for r in found).most_common()))
    print("  found via:  ", dict(Counter(r.method for r in found).most_common()))
    doubtful = [r for r in found if not r.verified]
    if doubtful:
        print(f"  unconfirmed name guesses ({len(doubtful)}), not added unless --include-unverified:")
        for r in doubtful:
            print(f"    - {r.name}: {r.provider}/{r.board_id} ({r.job_count} jobs), check {r.url}")
    unsupported = Counter(a for r in results if not r.found for a in r.other_ats)
    if unsupported:
        print("  not found, but their page uses:", dict(unsupported.most_common()))
    print(f"  review: {import_files(path)[1]}")

    if args.add:
        init_db()
        with get_session() as session:
            source = args.source or source_for(path)
            outcome = add_found(session, results, source=source, include_unverified=args.include_unverified)
        print(f"\nAdded {len(outcome['added'])} companies from '{source}' "
              f"({outcome['skipped']} already monitored, {len(outcome['unverified'])} unconfirmed skipped).")
    else:
        print("\nNothing added yet. Re-run with --add to add the companies that were found.")


def manage_companies(session, args):
    counts = open_job_counts(session)
    if args.command == "list-companies":
        for c in session.scalars(select(Company).order_by(Company.name)):
            state = "active" if c.is_active else "paused"
            print(f"{c.id:>4}  {c.name:20} {c.provider:11} {state:7} {counts.get(c.id, 0):>5} open jobs")
        return

    companies = session.scalars(select(Company).where(Company.id.in_(args.company_ids))).all()
    missing = set(args.company_ids) - {c.id for c in companies}
    if missing:
        raise SystemExit(f"Unknown company id(s): {', '.join(map(str, sorted(missing)))} "
                         "(see `python -m app.cli list-companies`)")
    names = ", ".join(c.name for c in companies)
    ids = [c.id for c in companies]

    if args.command in ("pause", "resume"):
        set_active(session, ids, args.command == "resume")
        print(f"{'Resumed' if args.command == 'resume' else 'Paused'}: {names}")
        return

    jobs = sum(counts.get(i, 0) for i in ids)
    if not args.yes:
        print(f"Would remove {names} and delete their stored jobs (about {jobs} open). "
              "This can't be undone; re-run with --yes to do it, or use `pause` to keep the jobs.")
        return
    removed = remove_companies(session, ids)
    print(f"Removed {removed['companies']} companies and {removed['jobs']} stored jobs: {names}")

def discover_employers(args):
    from app.services import discovery

    init_db()
    with get_session() as session:
        waiting = discovery.candidates(session)
        print(f"{len(waiting)} employers on job boards you don't follow yet; checking up to {args.limit}.", flush=True)

        def progress(done, total, r):
            hit = f"{r.provider}/{r.board_id} ({r.job_count} jobs){'' if r.verified else ' unconfirmed'}" if r.found else "-"
            print(f"[{done:>4}/{total}] {r.name[:34]:34} {hit}", flush=True)

        results = discovery.discover(session, limit=args.limit, on_progress=progress)
        found = [r for r in results if r.found]
        confirmed = [r for r in found if r.verified]
        print(f"\nChecked {len(results)}: found {len(found)} job systems, {len(confirmed)} confirmed.")
        if args.add and confirmed:
            outcome = discovery.follow(session, [r.name for r in confirmed])
            print(f"Following {len(outcome['added'])} more companies.")
        elif confirmed:
            print("Re-run with --add to follow the confirmed ones, or pick them on the Companies page (Discover).")


def find_boards(args):
    from app.services import boardfinder

    init_db()
    if args.collect:
        print("Reading the Common Crawl index (it's often slow; progress is kept)…", flush=True)
        try:
            r = boardfinder.collect(on_progress=lambda done, total, label: print(f"[{done}/{total}] {label}", flush=True))
            print(f"{r['boards']} boards known ({r['new']} new); {r['pages_done']} of {r['pages']} index pages read.")
            if r["skipped"]:
                print(f"  The index kept failing for {', '.join(r['skipped'])}: run --collect again later.")
        except boardfinder.IndexUnavailable as exc:
            print(exc)
    with get_session() as session:
        if args.check:
            r = boardfinder.check(session, limit=args.check,
                                  on_progress=lambda done, total, label: print(f"[{done}/{total}] {label}", flush=True))
            print(f"Checked {r['checked']} boards; {r['with_it_jobs']} have IT jobs.")
        countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
        state = boardfinder.status(session, countries, limit=40)
    print(f"\n{state['boards']} boards known, {state['checked']} checked, {state['to_check']} to check.")
    where = ", ".join(countries) or "any country"
    print(f"{state['matches']} not-followed boards with IT jobs in {where}:")
    for m in state["results"]:
        if not m["followed"]:
            print(f"  {m['in_countries']:>4}  {m['name'][:40]:40} {m['provider']}/{m['board_id']}")


if __name__ == "__main__":
    main()
