"""Board finder: find companies by their job boards, using Common Crawl."""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.fields import classify_job
from app.importer import ImportResult, add_found
from app.locations import parse_location
from app.models import Company
from app.services.coverage import IT_FIELDS
from app.services.detection import name_from_board_id, parse_board_url

INDEX_LIST = "https://index.commoncrawl.org/collinfo.json"
SOURCES = [
    ("greenhouse", "boards.greenhouse.io/*"),
    ("greenhouse", "job-boards.greenhouse.io/*"),
    ("greenhouse", "job-boards.eu.greenhouse.io/*"),
    ("lever", "jobs.lever.co/*"),
    ("lever", "jobs.eu.lever.co/*"),
    ("ashby", "jobs.ashbyhq.com/*"),
    ("teamtailor", "*.teamtailor.com"),
    ("recruitee", "*.recruitee.com"),
    ("smartrecruiters", "jobs.smartrecruiters.com/*"),
    ("smartrecruiters", "careers.smartrecruiters.com/*"),
    ("personio", "*.jobs.personio.de"),
    ("personio", "*.jobs.personio.com"),
    ("traffit", "*.traffit.com"),
    ("bamboohr", "*.bamboohr.com"),
]
SOURCE = "Found in Common Crawl"
NOT_BOARDS = {"embed", "jobs", "js", "api", "www", "app", "careers", "static", "assets", "admin", "help", "support"}
_PLACEHOLDER = re.compile(r"\b(lorem ipsum|vape tattooed|gentrify|lumbersexual|flexitarian)\b", re.I)
_lock = threading.Lock()

ProgressCallback = Callable[[int, int, str], None]


def _path() -> Path:
    return Path(settings.state_dir) / "boardfinder.json"


def load_state() -> dict:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"crawl": None, "pages": {}, "boards": {}}


def _save(state: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def key(provider: str, board_id: str) -> str:
    return f"{provider}|{board_id}"


class IndexUnavailable(Exception):
    pass


def _patient_get(client: httpx.Client, url: str, params: dict, tries: int = 10,
                 should_stop: Callable[[], bool] | None = None) -> httpx.Response:
    for attempt in range(tries):
        if should_stop and should_stop():
            raise IndexUnavailable("Stopped by request")
        try:
            response = client.get(url, params=params)
            if response.status_code == 200:
                return response
            if response.status_code == 404:
                return response
        except httpx.HTTPError:
            pass
        time.sleep(min(60, 8 * (attempt + 1)))
    raise IndexUnavailable("The Common Crawl index is overloaded right now; try again later (progress is kept).")


def boards_in(text: str, provider: str) -> set[tuple[str, str]]:
    """Distinct (provider, board id) pairs in an index page."""
    found = set()
    for url in re.findall(r'"url":\s*"([^"]+)"', text):
        parsed = parse_board_url(url)
        if parsed and parsed[0] == provider and parsed[1].split("/")[-1].lower() not in NOT_BOARDS:
            found.add(parsed)
    return found


def collect(on_progress: ProgressCallback | None = None, should_stop: Callable[[], bool] | None = None,
            client: httpx.Client | None = None, pause: float = 2.0) -> dict:
    """Read the latest crawl's index for every job system; returns {"pages", "boards", "new"}."""
    own = client is None
    client = client or httpx.Client(timeout=240, headers={"User-Agent": f"JobFinder board finder ({settings.user_agent})"})
    try:
        with _lock:
            state = load_state()
        crawl = _patient_get(client, INDEX_LIST, {}, should_stop=should_stop).json()[0]
        if state.get("crawl") != crawl["id"]:
            state["crawl"], state["pages"] = crawl["id"], {}
        api = crawl["cdx-api"]

        def save():
            with _lock:
                state["boards"] = {**state["boards"], **load_state().get("boards", {})}
                _save(state)

        def label_total():
            return sum(v for k, v in state["pages"].items() if k.endswith("|pages") and isinstance(v, int))

        new = done = 0
        skipped: list[str] = []
        for provider, pattern in SOURCES:
            try:
                count_key = f"{pattern}|pages"
                if count_key not in state["pages"]:
                    response = _patient_get(client, api, {"url": pattern, "output": "json", "showNumPages": "true"},
                                            tries=6, should_stop=should_stop)
                    state["pages"][count_key] = response.json().get("pages", 0) if response.status_code == 200 else 0
                    save()
                    time.sleep(pause)
                for page in range(state["pages"][count_key]):
                    if state["pages"].get(f"{pattern}|{page}"):
                        continue
                    response = _patient_get(client, api, {"url": pattern, "output": "json", "fl": "url", "page": page},
                                            should_stop=should_stop)
                    for found_provider, board_id in boards_in(response.text, provider):
                        k = key(found_provider, board_id)
                        if k not in state["boards"]:
                            state["boards"][k] = {"provider": found_provider, "board_id": board_id, "checked": None}
                            new += 1
                    state["pages"][f"{pattern}|{page}"] = True
                    save()
                    done += 1
                    if on_progress:
                        on_progress(done, max(done, label_total()), f"{pattern} page {page + 1}")
                    time.sleep(pause)
            except IndexUnavailable:
                if should_stop and should_stop():
                    raise
                skipped.append(pattern)

        pages = label_total()
        done_pages = sum(1 for k, v in state["pages"].items() if not k.endswith("|pages") and v is True)
        if skipped and not new and not done:
            raise IndexUnavailable("The Common Crawl index is overloaded right now; try again later (progress is kept).")
        return {"pages": pages, "pages_done": done_pages, "boards": len(state["boards"]), "new": new,
                "skipped": skipped}
    finally:
        if own:
            client.close()


def _board_name(provider: str, board_id: str, connector) -> str:
    if connector.company_name:
        return connector.company_name
    if provider == "greenhouse":
        try:
            name = connector.client.get(f"https://boards-api.greenhouse.io/v1/boards/{board_id}").json().get("name")
            if name:
                return name
        except (httpx.HTTPError, ValueError):
            pass
    return name_from_board_id(board_id.split("/")[-1])


def check_board(provider: str, board_id: str) -> dict:
    """Read one board's open jobs: totals, IT jobs, and IT jobs per country."""
    from app.services.ingestion import CONNECTORS

    connector = CONNECTORS[provider]()
    result = {"provider": provider, "board_id": board_id, "checked": datetime.now(timezone.utc).isoformat()}
    try:
        jobs = connector.fetch_jobs(board_id)
        sample = " ".join((j.description or "")[:2000] for j in jobs[:5])
        if _PLACEHOLDER.search(sample):
            return {**result, "name": board_id, "jobs": 0, "it_jobs": 0, "countries": {}, "error": "sample content"}
        countries: dict[str, int] = {}
        it_jobs = 0
        for job in jobs:
            if classify_job(job.title, job.department) not in IT_FIELDS:
                continue
            it_jobs += 1
            for code in parse_location(job.location)[0]:
                countries[code] = countries.get(code, 0) + 1
        return {**result, "name": _board_name(provider, board_id, connector), "jobs": len(jobs), "it_jobs": it_jobs,
                "countries": countries, "error": None}
    except Exception as exc:
        return {**result, "name": board_id, "jobs": 0, "it_jobs": 0, "countries": {}, "error": str(exc)[:200]}
    finally:
        connector.close()


def followed(session: Session) -> set[str]:
    return {key(p, b) for p, b in session.execute(select(Company.provider, Company.board_id))}


def check(session: Session, limit: int = 500, workers: int = 6, on_progress: ProgressCallback | None = None,
          should_stop: Callable[[], bool] | None = None) -> dict:
    """Check up to ``limit`` boards not checked yet (and not followed)."""
    skip = followed(session)
    session.commit()
    with _lock:
        state = load_state()
    todo = [b for k, b in state["boards"].items() if not b.get("checked") and k not in skip][:limit]
    results, done = [], 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(check_board, b["provider"], b["board_id"]) for b in todo]
        try:
            for future in futures:
                result = future.result()
                results.append(result)
                done += 1
                if on_progress:
                    on_progress(done, len(todo), f"{result['name']}: {result['it_jobs']} IT jobs")
                if done % 25 == 0:
                    _merge(results)
                if should_stop and should_stop():
                    break
        finally:
            for future in futures:
                future.cancel()
            _merge(results)
    return {"checked": len(results), "with_it_jobs": sum(1 for r in results if r["it_jobs"])}


def _merge(results: list[dict]) -> None:
    with _lock:
        state = load_state()
        for r in results:
            state["boards"][key(r["provider"], r["board_id"])] = r
        _save(state)


def status(session: Session, countries: list[str] | None = None, min_jobs: int = 1, limit: int = 300) -> dict:
    """Progress so far, and checked boards with IT jobs in ``countries`` (any country if empty)."""
    state = load_state()
    skip = followed(session)
    boards = list(state.get("boards", {}).values())
    pages = state.get("pages", {})
    total_pages = sum(v for k, v in pages.items() if k.endswith("|pages") and isinstance(v, int))
    done_pages = sum(1 for k, v in pages.items() if not k.endswith("|pages") and v is True)
    by_system: dict[str, int] = {}
    for b in boards:
        by_system[b["provider"]] = by_system.get(b["provider"], 0) + 1
    wanted = [c.upper() for c in countries or []]
    matches = []
    for b in boards:
        if not b.get("checked") or b.get("error") or not b.get("it_jobs"):
            continue
        in_wanted = sum(b["countries"].get(c, 0) for c in wanted) if wanted else b["it_jobs"]
        if in_wanted < min_jobs:
            continue
        matches.append({"key": key(b["provider"], b["board_id"]), "name": b["name"], "provider": b["provider"],
                        "board_id": b["board_id"], "jobs": b["jobs"], "it_jobs": b["it_jobs"], "in_countries": in_wanted,
                        "countries": dict(sorted(b["countries"].items(), key=lambda kv: -kv[1])[:4]),
                        "followed": key(b["provider"], b["board_id"]) in skip})
    matches.sort(key=lambda m: (m["followed"], -m["in_countries"], -m["it_jobs"]))
    return {
        "crawl": state.get("crawl"), "pages": total_pages, "pages_done": done_pages,
        "boards": len(boards), "by_system": by_system,
        "checked": sum(1 for b in boards if b.get("checked")),
        "to_check": sum(1 for b in boards if not b.get("checked") and key(b["provider"], b["board_id"]) not in skip),
        "with_it_jobs": sum(1 for b in boards if b.get("it_jobs")),
        "matches": len(matches), "results": matches[:limit],
    }


def follow(session: Session, keys: list[str]) -> dict:
    """Follow the chosen boards as companies."""
    state = load_state()
    picked = [state["boards"][k] for k in keys if k in state.get("boards", {})]
    results = [ImportResult(name=b.get("name") or name_from_board_id(b["board_id"].split("/")[-1]), url="", provider=b["provider"],
                            board_id=b["board_id"], job_count=b.get("jobs", 0), method="crawl", verified=True)
               for b in picked]
    return add_found(session, results, source=SOURCE)
