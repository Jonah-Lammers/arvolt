import os
import sys
from pathlib import Path

import pytest

# Must be set before any service module is imported
os.environ["SOLARCHECK_OFFLINE"] = "1"

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SOLARCHECK_DB", str(tmp_path / "leads.db"))
    from fastapi.testclient import TestClient
    from main import app
    with TestClient(app) as c:
        yield c
