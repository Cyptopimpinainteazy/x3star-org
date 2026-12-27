"""Test environment: fixed config, no live Redis, throwaway SQLite file."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)  # main.py mounts ./static and ./templates relative to the working directory

# Redis points at a closed port on purpose: a route that reaches Redis fails loudly
# instead of touching real data.
os.environ["REDIS_URL"] = "redis://127.0.0.1:1"
os.environ["SITE_DOMAIN"] = "example.test"
os.environ["ADMIN_SECRET"] = "test-admin-secret-0123456789"
os.environ["SECURE_COOKIES"] = "0"  # TestClient speaks plain http
os.environ["CASHOUTS_ENABLED"] = "0"
os.environ["SOCIAL_DB_PATH"] = str(ROOT / "data" / "test-social.db")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture()
def db_path():
    """A fresh SQLite file for each test."""
    path = Path(os.environ["SOCIAL_DB_PATH"])
    path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
    return path


@pytest.fixture()
def client(db_path):
    import main  # imported only after the environment above is set

    return TestClient(main.app)
