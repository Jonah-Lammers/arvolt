"""
Service: Lead storage

Persists offer requests to a local SQLite database.  The path can be
overridden with SOLARCHECK_DB (used by the tests).
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "leads.db"

# The CHECK constraint still lists the legacy rooftop/wind types so existing
# databases stay compatible; the API only accepts 'solar_farm' now.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL,
    phone         TEXT,
    address       TEXT,
    lat           REAL,
    lng           REAL,
    interest_type TEXT NOT NULL
                  CHECK (interest_type IN ('solar_household', 'solar_farm', 'wind_farm')),
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def _db_path() -> Path:
    return Path(os.getenv("SOLARCHECK_DB", DEFAULT_DB_PATH))


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(_SCHEMA)
    return conn


def save_lead(
    *,
    name: str,
    email: str,
    phone: str | None,
    address: str | None,
    lat: float | None,
    lng: float | None,
    interest_type: str,
) -> int:
    """Insert a lead and return its id."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO leads (name, email, phone, address, lat, lng, interest_type) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (name, email, phone, address, lat, lng, interest_type),
        )
        return cur.lastrowid
