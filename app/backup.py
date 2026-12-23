"""Move JobFinder to another computer: the database (jobs, your profile, marks, scores, adjustments, companies) and the
state folder (JustJoin/SolidJobs page caches, pauses) in one zip, kept as a file on a GitHub release of your
(private) repository rather than in git.
"""
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from datetime import date
from pathlib import Path

from app.config import settings

RELEASE_TAG = "data"
ASSET = "jobfinder-data.zip"
DB_NAME = "job_hunter.db"
NOT_MOVED = {"workday_cooldown.json"}


class BackupError(Exception):
    pass


def database_path() -> Path:
    url = settings.database_url
    if not url.startswith("sqlite:///"):
        raise BackupError("Backups cover the SQLite database only (DATABASE_URL is something else).")
    return Path(url.removeprefix("sqlite:///"))


def make_backup(target: Path | None = None) -> Path:
    """Write a consistent copy of the database (safe while the web app runs) and the state folder into a zip; returns
    its path.
    """
    db = database_path()
    if not db.exists():
        raise BackupError(f"No database at {db}")
    target = target or Path("backups") / f"jobfinder-{date.today():%Y-%m-%d}.zip"
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / DB_NAME
        source, dest = sqlite3.connect(db), sqlite3.connect(copy)
        try:
            source.backup(dest)
            dest.execute("VACUUM")
        finally:
            source.close()
            dest.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.write(copy, DB_NAME)
            state = Path(settings.state_dir)
            if state.is_dir():
                for path in sorted(state.rglob("*")):
                    if path.is_file() and path.name not in NOT_MOVED:
                        zf.write(path, Path(".job_hunter_state") / path.relative_to(state))
    return target


def restore_backup(source: Path, force: bool = False) -> list[str]:
    """Put a backup's database and state folder in place. Anything already there is kept next to it as ``*.before-
    restore`` (with ``force``); returns what was restored.
    """
    db, state = database_path(), Path(settings.state_dir)
    if db.exists() and not force:
        raise BackupError(f"{db} already exists. Stop the web app and add --force to replace it "
                          f"(the current one is kept as {db.name}.before-restore).")
    with zipfile.ZipFile(source) as zf:
        names = zf.namelist()
        if DB_NAME not in names:
            raise BackupError(f"{source} has no {DB_NAME}")
        for old in (db, Path(f"{db}-wal"), Path(f"{db}-shm"), state):
            if old.exists():
                backup = old.with_name(old.name + ".before-restore")
                if backup.is_dir():
                    shutil.rmtree(backup)
                elif backup.exists():
                    backup.unlink()
                try:
                    old.rename(backup)
                except PermissionError:
                    raise BackupError(f"{old} is in use: stop the web app (and any fetch or score) first.")
        db.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(DB_NAME) as src, open(db, "wb") as out:
            shutil.copyfileobj(src, out)
        for name in names:
            if name.startswith(".job_hunter_state/") and not name.endswith("/"):
                path = state / Path(name).relative_to(".job_hunter_state")
                path.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(name) as src, open(path, "wb") as out:
                    shutil.copyfileobj(src, out)
    return [str(db), f"{state}/ ({sum(n.startswith('.job_hunter_state/') for n in names)} files)"]


def _gh(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["gh", *args], capture_output=True, text=True)
    except FileNotFoundError:
        raise BackupError("GitHub CLI (gh) isn't installed: https://cli.github.com, then `gh auth login`.")


def upload(path: Path) -> None:
    """Replace the backup on the repository's "data" release (created the first time)."""
    seen = _gh("repo", "view", "--json", "visibility", "--jq", ".visibility")
    if seen.returncode != 0:
        raise BackupError(seen.stderr.strip() or "Couldn't check the repository on GitHub.")
    if seen.stdout.strip().upper() != "PRIVATE":
        raise BackupError("This repository isn't private, and the backup holds your CV and database. Upload it to a "
                          "private repository instead (run the command from a clone of one), or copy the zip yourself.")
    if _gh("release", "view", RELEASE_TAG).returncode != 0:
        made = _gh("release", "create", RELEASE_TAG, "--title", "JobFinder data",
                   "--notes", "Database backup for `python -m app.cli restore --download`. Not code.")
        if made.returncode != 0:
            raise BackupError(made.stderr.strip())
    with tempfile.TemporaryDirectory() as tmp:
        named = Path(tmp) / ASSET
        shutil.copyfile(path, named)
        done = _gh("release", "upload", RELEASE_TAG, str(named), "--clobber")
    if done.returncode != 0:
        raise BackupError(done.stderr.strip())


def download(folder: Path = Path("backups")) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    done = _gh("release", "download", RELEASE_TAG, "--pattern", ASSET, "--dir", str(folder), "--clobber")
    if done.returncode != 0:
        raise BackupError(done.stderr.strip() or "Download failed")
    return folder / ASSET
