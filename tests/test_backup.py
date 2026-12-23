import sqlite3
import zipfile

import pytest

from app import backup
from app.config import settings


@pytest.fixture
def place(tmp_path, monkeypatch):
    def at(folder):
        folder.mkdir(exist_ok=True)
        monkeypatch.setattr(settings, "database_url", f"sqlite:///{folder / 'job_hunter.db'}")
        monkeypatch.setattr(settings, "state_dir", str(folder / "state"))
        return folder
    return at


def test_backup_and_restore_on_another_computer(tmp_path, place):
    here = place(tmp_path / "here")
    db = sqlite3.connect(here / "job_hunter.db")
    db.execute("create table jobs (title text)")
    db.execute("insert into jobs values ('Python Developer')")
    db.commit()
    db.close()
    (here / "state").mkdir()
    (here / "state" / "justjoin_offers.json").write_text("{}")
    (here / "state" / "workday_cooldown.json").write_text("{}")

    zip_path = backup.make_backup(tmp_path / "b.zip")
    assert set(zipfile.ZipFile(zip_path).namelist()) == {
        "job_hunter.db", ".job_hunter_state/justjoin_offers.json"}

    there = place(tmp_path / "there")
    backup.restore_backup(zip_path)
    restored = sqlite3.connect(there / "job_hunter.db")
    assert restored.execute("select title from jobs").fetchall() == [("Python Developer",)]
    restored.close()
    assert (there / "state" / "justjoin_offers.json").exists()

    with pytest.raises(backup.BackupError, match="--force"):
        backup.restore_backup(zip_path)
    backup.restore_backup(zip_path, force=True)
    assert (there / "job_hunter.db.before-restore").exists()


def test_only_sqlite(monkeypatch):
    monkeypatch.setattr(settings, "database_url", "postgresql://x/y")
    with pytest.raises(backup.BackupError, match="SQLite"):
        backup.make_backup()


def test_upload_refuses_a_public_repository(tmp_path, monkeypatch):
    import subprocess
    from app import backup
    calls = []

    def fake_gh(*args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="PUBLIC\n", stderr="")

    monkeypatch.setattr(backup, "_gh", fake_gh)
    zip_path = tmp_path / "b.zip"
    zip_path.write_bytes(b"x")
    with pytest.raises(backup.BackupError, match="isn't private"):
        backup.upload(zip_path)
    assert all(args[0] == "repo" for args in calls)
