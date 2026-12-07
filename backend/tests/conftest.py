"""Shared fixtures: put backend/ on the path; an API client on a scratch copy of the app DB."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


@pytest.fixture(scope="session")
def client():
    from app import config

    if not config.APP_DB.exists():
        pytest.skip("data/lotlens_app.db not built (run: make data train app-db)")
    tmp = Path(tempfile.mkdtemp(prefix="lotlens_test_"))
    os.environ["LOTLENS_RUNTIME_DB"] = str(tmp / "runtime.db")
    config.RUNTIME_DB = tmp / "runtime.db"
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c
