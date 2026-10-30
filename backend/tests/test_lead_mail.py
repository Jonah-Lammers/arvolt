"""E-mails for new leads and the admin area (mails go to the outbox in tests)."""

import base64
import json
import sqlite3
from email import policy
from email.parser import BytesParser

import pytest

FLURSTUECK = {
    "kind": "flurstueck",
    "fsk": "123456026001190002",
    "title": "Gemarkung Lietzow, Flur 6, Flurstück 227",
    "area_ha": 48.92,
    "suitable_ha": 47.91,
    "parcel_score": 0.75,
    "capacity_mwp": 47.9,
    "landuse_label": "Ackerland",
    "grid_km": 0.5,
    "substation_name": "Neukammer",
    "eeg_pct": 0,
    "lease_low_eur_ha": 2000,
    "lease_high_eur_ha": 3000,
    "storage_rating": "good",
    "storage_km": 0.5,
    "geometry": {"type": "Polygon", "coordinates": [[[12.8, 52.6], [12.81, 52.6], [12.81, 52.61], [12.8, 52.6]]]},
}


def _lead(**extra):
    return {"name": "Anna Bauer", "email": "anna@example.com", "phone": "0171 123",
            "role": "owner", "consent": True, "lat": 52.6, "lng": 12.8,
            "address": "Nauen", "parcel": FLURSTUECK} | extra


def _outbox(tmp_path):
    files = sorted((tmp_path / "outbox").glob("*.eml"))
    return [BytesParser(policy=policy.default).parsebytes(f.read_bytes()) for f in files]


def _text(msg):
    return msg.get_body(preferencelist=("plain",)).get_content()


def test_new_lead_sends_admin_notification_and_confirmation(client, tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_ADMIN", "betreiber@example.com")
    monkeypatch.setenv("MAIL_FROM", "absender@example.com")

    res = client.post("/api/leads/submit", json=_lead())
    assert res.status_code == 200
    assert "anna@example.com" in res.json()["message"]

    admin, owner = _outbox(tmp_path)
    assert admin["To"] == "betreiber@example.com"
    assert "anna@example.com" in admin["Reply-To"]             # answering reaches the landowner
    assert admin["Subject"].startswith("Neue Anfrage #1: Gemarkung Lietzow, Flur 6, Flurstück 227")
    body = _text(admin)
    assert "0171 123" in body and "Eigentümer/in" in body
    assert "2.000 – 3.000 € pro Hektar und Jahr" in body
    assert "Batteriespeicher" in body and "0,5 km bis zum Umspannwerk" in body
    assert "123456026001190002" in body
    attachment = next(admin.iter_attachments())
    assert attachment.get_filename() == "anfrage-1.geojson"
    geo = json.loads(attachment.get_content() if isinstance(attachment.get_content(), str)
                     else attachment.get_content().decode())
    assert geo["features"][0]["geometry"]["type"] == "Polygon"

    assert "anna@example.com" in owner["To"]
    assert owner["Reply-To"] == "betreiber@example.com"
    assert "Ihre Anfrage ist eingegangen" in owner["Subject"]
    assert "Guten Tag Anna Bauer" in _text(owner)
    assert owner.get_body(preferencelist=("html",)) is not None

    with sqlite3.connect(tmp_path / "leads.db") as conn:
        notified, error, status = conn.execute(
            "SELECT notified_at, mail_error, status FROM leads").fetchone()
    assert notified is not None and error is None and status == "neu"


def test_user_input_is_escaped_in_html_and_headers(client, tmp_path):
    client.post("/api/leads/submit", json=_lead(name="<b>Eve</b>\r\nBcc: x@evil.test"))
    admin, owner = _outbox(tmp_path)
    html = owner.get_body(preferencelist=("html",)).get_content()
    assert "<b>Eve</b>" not in html and "&lt;b&gt;Eve&lt;/b&gt;" in html
    assert owner["Bcc"] is None and admin["Bcc"] is None


def test_lead_without_parcel_is_mailed(client, tmp_path):
    client.post("/api/leads/submit", json={"name": "X", "email": "x@example.com", "consent": True,
                                          "address": "Erfurt"})
    admin, owner = _outbox(tmp_path)
    assert "Gebiet um Erfurt" in admin["Subject"]
    assert not list(admin.iter_attachments())


def test_mail_failure_is_recorded_and_lead_kept(client, tmp_path, monkeypatch):
    from services import mailer

    def broken(msg):
        raise OSError("connection refused")
    monkeypatch.setattr(mailer, "send", broken)

    assert client.post("/api/leads/submit", json=_lead()).status_code == 200
    with sqlite3.connect(tmp_path / "leads.db") as conn:
        name, notified, error = conn.execute("SELECT name, notified_at, mail_error FROM leads").fetchone()
    assert name == "Anna Bauer" and notified is None
    assert "connection refused" in error


def test_honeypot_stores_nothing(client, tmp_path):
    res = client.post("/api/leads/submit", json=_lead(website="http://spam.example"))
    assert res.status_code == 200                     # bots see a normal answer
    assert not (tmp_path / "leads.db").exists()
    assert _outbox(tmp_path) == []


def test_smtp_settings_are_used(monkeypatch):
    from services import lead_mail, mailer

    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            sent["server"] = (host, port)
        def __enter__(self):
            return self
        def __exit__(self, *exc):
            return False
        def starttls(self, context):
            sent["tls"] = True
        def login(self, user, password):
            sent["login"] = (user, password)
        def send_message(self, msg):
            sent["to"] = msg["To"]

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.mail.me.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "me@icloud.com")
    monkeypatch.setenv("SMTP_PASSWORD", "app-pw")
    monkeypatch.delenv("MAIL_ADMIN", raising=False)
    monkeypatch.delenv("MAIL_FROM", raising=False)

    cfg = mailer.config()
    assert cfg.sender == cfg.admin == "me@icloud.com"     # defaults to the login
    lead = {"id": 1, "name": "A", "email": "a@example.com", "phone": None, "role": None,
            "consent_at": None, "created_at": "2026-10-10 08:00:00", "lat": None, "lng": None,
            "address": None, "parcel": None}
    assert mailer.send(lead_mail.admin_notification(lead, cfg)) == "sent"
    assert sent == {"server": ("smtp.mail.me.com", 587), "tls": True,
                    "login": ("me@icloud.com", "app-pw"), "to": "me@icloud.com"}


# ---------------------------------------------------------------------------
# Admin area
# ---------------------------------------------------------------------------
def _auth(user="admin", password="geheim"):
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def test_admin_disabled_without_password(client):
    assert client.get("/api/admin/leads", headers=_auth()).status_code == 503


@pytest.fixture
def admin_client(client, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "geheim")
    return client


def test_admin_requires_correct_password(admin_client):
    assert admin_client.get("/admin").status_code == 401
    assert admin_client.get("/admin", headers=_auth(password="falsch")).status_code == 401
    page = admin_client.get("/admin", headers=_auth())
    assert page.status_code == 200 and "Anfragen" in page.text


def test_admin_lists_and_updates_leads(admin_client):
    admin_client.post("/api/leads/submit", json=_lead())
    data = admin_client.get("/api/admin/leads", headers=_auth()).json()
    lead = data["leads"][0]
    assert lead["name"] == "Anna Bauer" and lead["status"] == "neu"
    assert lead["parcel"]["has_geometry"] and "geometry" not in lead["parcel"]
    assert "weitergeleitet" in data["statuses"]

    res = admin_client.patch(f"/api/admin/leads/{lead['id']}", headers=_auth(),
                             json={"status": "kontaktiert", "notes": "Rückruf Freitag"})
    assert res.json() == {"status": "kontaktiert", "notes": "Rückruf Freitag"}
    assert admin_client.patch(f"/api/admin/leads/{lead['id']}", headers=_auth(),
                              json={"status": "quatsch"}).status_code == 422
    assert admin_client.patch("/api/admin/leads/999", headers=_auth(), json={"notes": "x"}).status_code == 404

    geo = admin_client.get(f"/api/admin/leads/{lead['id']}/geojson", headers=_auth())
    assert geo.status_code == 200 and geo.json()["features"][0]["properties"]["fsk"] == FLURSTUECK["fsk"]


def test_admin_resend(admin_client, tmp_path):
    admin_client.post("/api/leads/submit", json=_lead())
    assert len(_outbox(tmp_path)) == 2
    assert admin_client.post("/api/admin/leads/1/resend", headers=_auth()).status_code == 200
    assert len(_outbox(tmp_path)) == 4


def test_several_flurstuecke_are_listed(client, tmp_path):
    parcel = FLURSTUECK | {"title": "3 Flurstücke in der Gemarkung Nauen",
                           "fsks": ["120000000000510000", "120000000000500000", "120000000000430000"]}
    assert client.post("/api/leads/submit", json=_lead(parcel=parcel)).status_code == 200
    admin, owner = _outbox(tmp_path)
    assert "3 Flurstücke in der Gemarkung Nauen" in admin["Subject"]
    body = _text(admin)
    assert "3 Flurstücke:" in body and "120000000000430000" in body
