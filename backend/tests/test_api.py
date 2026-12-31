import json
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
        "consent": True,
    })
    assert res.status_code == 200
    with sqlite3.connect(os.environ["SOLARCHECK_DB"]) as conn:
        rows = conn.execute("SELECT name, email, interest_type, lat FROM leads").fetchall()
    assert rows == [("Test Person", "test@example.com", "solar_farm", 52.6)]


def test_lead_rejects_invalid_email(client):
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "not-an-email", "consent": True,
    })
    assert res.status_code == 422


def test_lead_defaults_to_solar_farm(client):
    res = client.post("/api/leads/submit", json={"name": "X", "email": "x@example.com", "consent": True})
    assert res.status_code == 200
    with sqlite3.connect(os.environ["SOLARCHECK_DB"]) as conn:
        assert conn.execute("SELECT interest_type FROM leads").fetchone() == ("solar_farm",)


def test_lead_rejects_rooftop_interest(client):
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "x@example.com", "interest_type": "solar_household", "consent": True,
    })
    assert res.status_code == 422


def test_lead_rejects_unknown_interest(client):
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "x@example.com", "interest_type": "nuclear", "consent": True,
    })
    assert res.status_code == 422


def test_lead_requires_consent(client):
    for body in ({"name": "X", "email": "x@example.com"},
                 {"name": "X", "email": "x@example.com", "consent": False}):
        assert client.post("/api/leads/submit", json=body).status_code == 422


def test_lead_stores_role_parcel_and_consent_time(client):
    parcel = {
        "parcel_id": 12, "area_ha": 18.4, "parcel_score": 0.81, "grid_km": 1.2,
        "eeg_pct": 78, "lease_low_eur_ha": 2400, "lease_high_eur_ha": 3600,
        "geometry": {"type": "Polygon", "coordinates": [[[12.0, 52.0], [12.01, 52.0], [12.0, 52.01], [12.0, 52.0]]]},
    }
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "x@example.com", "role": "owner", "parcel": parcel, "consent": True,
    })
    assert res.status_code == 200
    with sqlite3.connect(os.environ["SOLARCHECK_DB"]) as conn:
        role, parcel_json, consent_at = conn.execute(
            "SELECT role, parcel_json, consent_at FROM leads").fetchone()
    assert role == "owner"
    assert json.loads(parcel_json)["area_ha"] == 18.4
    assert consent_at is not None


def test_lead_rejects_unknown_role(client):
    res = client.post("/api/leads/submit", json={
        "name": "X", "email": "x@example.com", "role": "investor", "consent": True,
    })
    assert res.status_code == 422


def test_old_database_is_migrated(client):
    # A database created before role/parcel/consent existed
    path = os.environ["SOLARCHECK_DB"]
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE leads (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
                     "email TEXT NOT NULL, phone TEXT, address TEXT, lat REAL, lng REAL, "
                     "interest_type TEXT NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        conn.execute("INSERT INTO leads (name, email, interest_type) VALUES ('Old', 'o@example.com', 'solar_farm')")
    res = client.post("/api/leads/submit", json={"name": "New", "email": "n@example.com", "role": "tenant", "consent": True})
    assert res.status_code == 200
    with sqlite3.connect(path) as conn:
        rows = conn.execute("SELECT name, role FROM leads ORDER BY id").fetchall()
    assert rows == [("Old", None), ("New", "tenant")]


# ── Geocode ──────────────────────────────────────────────────────
def test_geocode_offline_returns_404(client):
    assert client.get("/api/geocode", params={"q": "Berlin"}).status_code == 404


def test_legal_pages_are_served_and_linked(client):
    for page in ("/impressum.html", "/datenschutz.html"):
        res = client.get(page)
        assert res.status_code == 200
        assert "Impressum" in res.text and "Datenschutz" in res.text
    start = client.get("/").text
    assert 'href="impressum.html"' in start and 'href="datenschutz.html"' in start


def test_aerial_tile_routes_validate_input(client):
    # Out of range or below the aerial zoom → 404 without calling any state service
    assert client.get("/api/tiles/luftbild/11/1/1.webp").status_code == 404
    assert client.get("/api/tiles/luftbild/14/99999/1.webp").status_code == 404
    # Tests run offline: the composited layer reports itself unavailable
    assert client.get("/api/tiles/luftbild/14/8553/5397.webp").status_code == 503
    assert client.get("/api/tiles/sentinel/15/1/1.jpg").status_code == 404
    assert client.get("/api/tiles/sentinel/6/33/21.jpg").status_code == 503


def test_start_page_has_share_preview_and_structured_data(client):
    import json
    import re

    page = client.get("/").text
    for tag in ('property="og:title"', 'property="og:image"', 'name="twitter:card"', 'rel="canonical"'):
        assert tag in page
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    data = json.loads(blocks[0])
    faq = next(item for item in data if item["@type"] == "FAQPage")
    # structured FAQ must match the visible FAQ (Google requires it)
    start = page.index('<div class="faq')
    faq_section = page[start:page.index('</section>', start)]
    assert len(faq["mainEntity"]) == faq_section.count("<summary>")
    assert client.get("/robots.txt").status_code == 200
    assert client.get("/sitemap.xml").status_code == 200
    assert client.get("/img/og-image.jpg").status_code == 200


def test_pages_are_revalidated_but_assets_are_not(client):
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert client.get("/impressum.html").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/css/style.css").headers


def test_legal_pages_take_operator_details_from_the_environment(client, monkeypatch):
    monkeypatch.setenv("OPERATOR_NAME", "Erika <Muster>")
    monkeypatch.setenv("OPERATOR_PHONE", "")
    page = client.get("/impressum.html").text
    assert "Erika &lt;Muster&gt;" in page and "[[OPERATOR_NAME]]" not in page
    assert "[[OPERATOR_PHONE]]" in page
