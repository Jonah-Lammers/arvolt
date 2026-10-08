import os
import sqlite3


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_root_serves_frontend(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]


# ── Leads ────────────────────────────────────────────────────────
def test_lead_is_persisted(client):
    res = client.post("/api/leads/submit", json={
        "name": "Test Person",
        "email": "test@example.com",
        "address": "Nauen",
        "lat": 52.6,
        "lng": 12.88,
        "interest_type": "solar_farm",
    })
    assert res.status_code == 200
    with sqlite3.connect(os.environ["SOLARCHECK_DB"]) as conn:
        rows = conn.execute("SELECT name, email, interest_type, lat FROM leads").fetchall()
    assert rows == [("Test Person", "test@example.com", "solar_farm", 52.6)]


def test_lead_rejects_invalid_email(client):
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "not-an-email",
    })
    assert res.status_code == 422


def test_lead_defaults_to_solar_farm(client):
    res = client.post("/api/leads/submit", json={"name": "X", "email": "x@example.com"})
    assert res.status_code == 200
    with sqlite3.connect(os.environ["SOLARCHECK_DB"]) as conn:
        assert conn.execute("SELECT interest_type FROM leads").fetchone() == ("solar_farm",)


def test_lead_rejects_rooftop_interest(client):
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "x@example.com", "interest_type": "solar_household",
    })
    assert res.status_code == 422


def test_lead_rejects_unknown_interest(client):
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "x@example.com", "interest_type": "nuclear",
    })
    assert res.status_code == 422


# ── Geocode ──────────────────────────────────────────────────────
def test_geocode_offline_returns_404(client):
    assert client.get("/api/geocode", params={"q": "Berlin"}).status_code == 404
