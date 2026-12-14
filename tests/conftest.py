import datetime as dt
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "setup"))

from bullion.config import Client, Project  # noqa: E402
from bullion.source import Context  # noqa: E402


@pytest.fixture
def project():
    return Project(project_id="bullion-data", location="US", region="us-central1",
                   default_secrets={"meta_organic": "meta-system-user-token", "bing": "bing-webmaster-api-key"},
                   lookback_days=3)


@pytest.fixture
def make_ctx(project, monkeypatch):
    def _make(key, settings, sources=None, secrets=None):
        for name, value in (secrets or {}).items():
            monkeypatch.setenv(name.upper().replace("-", "_"), value)
        client = Client("acme", "Acme", "America/Los_Angeles", {}, sources or {key: settings})
        today = dt.date(2026, 12, 14)
        return Context(project, client, key, settings, today - dt.timedelta(days=3),
                       today - dt.timedelta(days=1), today)
    return _make
