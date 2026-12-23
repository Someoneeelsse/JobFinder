import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    """Keep files like the Workday cooldown out of the real project folder."""
    monkeypatch.setattr(settings, "state_dir", str(tmp_path / "state"))
