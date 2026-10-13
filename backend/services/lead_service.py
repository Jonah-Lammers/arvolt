"""
Service: Lead storage

Persists offer requests to a local SQLite database.  The path can be
overridden with SOLARCHECK_DB (used by the tests).
"""

from __future__ import annotations

import json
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

# Columns added after the first release — created on demand so existing
# databases are migrated in place.
_ADDED_COLUMNS = {
    "role":        "TEXT",        # owner | tenant | other
    "parcel_json": "TEXT",        # selected parcel: key figures + GeoJSON geometry
    "consent_at":  "TIMESTAMP",   # when the user agreed to share data with developers
    "status":      "TEXT NOT NULL DEFAULT 'neu'",   # see STATUSES
    "notes":       "TEXT",        # internal notes (admin page)
    "notified_at": "TIMESTAMP",   # when the e-mails went out
    "mail_error":  "TEXT",        # last error while sending, if any
}

# Pipeline of a lead, as shown on the admin page
STATUSES = {
    "neu": "Neu",
    "kontaktiert": "Kontaktiert",
    "weitergeleitet": "An Projektierer weitergeleitet",
    "abgeschlossen": "Abgeschlossen",
    "abgelehnt": "Nicht geeignet / abgelehnt",
}


_REPORTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS report_requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    email       TEXT NOT NULL,
    fsks        TEXT,                     -- JSON list of Flurstückskennzeichen
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    sent_at     TIMESTAMP,
    error       TEXT
);
"""


def _db_path() -> Path:
    return Path(os.getenv("SOLARCHECK_DB", DEFAULT_DB_PATH))


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(_SCHEMA)
    conn.execute(_REPORTS_SCHEMA)
    existing = {row[1] for row in conn.execute("PRAGMA table_info(leads)")}
    for column, sql_type in _ADDED_COLUMNS.items():
        if column not in existing:
            conn.execute(f"ALTER TABLE leads ADD COLUMN {column} {sql_type}")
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
    role: str | None = None,
    parcel: dict | None = None,
    consent: bool = False,
) -> int:
    """Insert a lead and return its id."""
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO leads (name, email, phone, address, lat, lng, interest_type, "
            "role, parcel_json, consent_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? THEN CURRENT_TIMESTAMP END)",
            (
                name, email, phone, address, lat, lng, interest_type,
                role, json.dumps(parcel) if parcel else None, consent,
            ),
        )
        return cur.lastrowid


_COLUMNS = ("id, name, email, phone, address, lat, lng, interest_type, created_at, "
            "role, parcel_json, consent_at, status, notes, notified_at, mail_error")


def _row_to_dict(row: tuple) -> dict:
    lead = dict(zip([c.strip() for c in _COLUMNS.split(",")], row))
    lead["parcel"] = json.loads(lead.pop("parcel_json")) if lead["parcel_json"] else None
    return lead


def get_lead(lead_id: int) -> dict | None:
    with closing(_connect()) as conn:
        row = conn.execute(f"SELECT {_COLUMNS} FROM leads WHERE id = ?", (lead_id,)).fetchone()
    return _row_to_dict(row) if row else None


def list_leads() -> list[dict]:
    """All leads, newest first."""
    with closing(_connect()) as conn:
        rows = conn.execute(f"SELECT {_COLUMNS} FROM leads ORDER BY id DESC").fetchall()
    return [_row_to_dict(r) for r in rows]


def update_lead(lead_id: int, *, status: str | None = None, notes: str | None = None) -> dict | None:
    """Change status and/or notes; returns the updated lead (None if unknown)."""
    if status is not None and status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    with closing(_connect()) as conn, conn:
        if status is not None:
            conn.execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id))
        if notes is not None:
            conn.execute("UPDATE leads SET notes = ? WHERE id = ?", (notes, lead_id))
    return get_lead(lead_id)


def record_notification(lead_id: int, error: str | None = None) -> None:
    """Remember whether the e-mails for a lead went out."""
    with closing(_connect()) as conn, conn:
        if error:
            conn.execute("UPDATE leads SET mail_error = ? WHERE id = ?", (error[:500], lead_id))
        else:
            conn.execute("UPDATE leads SET notified_at = CURRENT_TIMESTAMP, mail_error = NULL "
                         "WHERE id = ?", (lead_id,))


# ---------------------------------------------------------------------------
# PDF report requests ("Bericht per E-Mail") — kept to document delivery
# ---------------------------------------------------------------------------
def save_report_request(email: str) -> int:
    with closing(_connect()) as conn, conn:
        return conn.execute("INSERT INTO report_requests (email) VALUES (?)", (email,)).lastrowid


def record_report(request_id: int, *, fsks: list[str] | None = None, error: str | None = None) -> None:
    with closing(_connect()) as conn, conn:
        if error:
            conn.execute("UPDATE report_requests SET error = ? WHERE id = ?", (error[:500], request_id))
        else:
            conn.execute("UPDATE report_requests SET sent_at = CURRENT_TIMESTAMP, fsks = ?, error = NULL "
                         "WHERE id = ?", (json.dumps(fsks or []), request_id))


def list_report_requests(limit: int = 200) -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute("SELECT id, email, fsks, created_at, sent_at, error FROM report_requests "
                            "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(zip(("id", "email", "fsks", "created_at", "sent_at", "error"), r))
            | {"fsks": json.loads(r[2]) if r[2] else []} for r in rows]


REPORT_RETENTION_DAYS = 180       # promised in the Datenschutzerklärung (section "Flächenbericht")


def purge_old_report_requests(days: int = REPORT_RETENTION_DAYS) -> int:
    """Delete report requests older than `days`; returns how many were removed."""
    if not _db_path().exists():              # nothing stored yet — don't create the database
        return 0
    with closing(_connect()) as conn, conn:
        return conn.execute("DELETE FROM report_requests WHERE created_at < datetime('now', ?)",
                            (f"-{days} days",)).rowcount
