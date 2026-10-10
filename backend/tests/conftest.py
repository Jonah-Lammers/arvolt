import os
import sys
from pathlib import Path

import pytest

# Must be set before any service module is imported
os.environ["SOLARCHECK_OFFLINE"] = "1"
# Never send real mail from tests: an empty value wins over backend/.env
# (load_dotenv does not override variables that are already set)
os.environ["SMTP_HOST"] = ""
os.environ["ADMIN_PASSWORD"] = ""

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SOLARCHECK_DB", str(tmp_path / "leads.db"))
    monkeypatch.setenv("MAIL_OUTBOX", str(tmp_path / "outbox"))
    from fastapi.testclient import TestClient
    from main import app
    with TestClient(app) as c:
        yield c
