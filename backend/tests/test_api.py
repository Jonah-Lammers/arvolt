import os
import sqlite3


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_root_serves_frontend(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]


# ── Solar ────────────────────────────────────────────────────────
def test_solar_offline_uses_fallback(client):
    res = client.post("/api/solar/analyze", json={"address": "Musterstraße 1, Berlin", "roof_area_m2": 100})
    assert res.status_code == 200
    data = res.json()
    assert data["data_source"] == "fallback"
    assert data["panel_count"] == 44              # 75 m² / 1.7 m²
    assert data["peak_power_kwp"] == 17.6
    assert data["energy_kwh_per_year"] == 17.6 * 950


def test_solar_rejects_negative_roof(client):
    res = client.post("/api/solar/analyze", json={"address": "Berlin", "roof_area_m2": -5})
    assert res.status_code == 422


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
        "name": "X", "email": "not-an-email", "interest_type": "solar_household",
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
