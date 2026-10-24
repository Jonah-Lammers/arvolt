"""PDF report ("Flächenbericht"): content, e-mail delivery and abuse limits."""

from email import policy
from email.parser import BytesParser

import pypdf
import pytest

SQUARE = {"type": "Polygon", "coordinates": [[[12.830, 52.585], [12.833, 52.585], [12.833, 52.587],
                                              [12.830, 52.587], [12.830, 52.585]]]}
NEXT = {"type": "Polygon", "coordinates": [[[12.833, 52.585], [12.836, 52.585], [12.836, 52.587],
                                            [12.833, 52.587], [12.833, 52.585]]]}

ASSESSMENT = {
    "status": "ok", "state": "BB", "state_name": "Brandenburg", "count": 2,
    "fsk": "12345602500051", "fsks": ["12345602500051", "12345602500050"],
    "title": "2 Flurstücke in der Gemarkung Nauen", "area_ha": 9.74,
    "geometry": SQUARE, "attribution": ["© GeoBasis-DE/LGB, dl-de/by-2-0"],
    "specific_yield_kwh_per_kwp": 1080,
    "parcels": [
        {"fsk": "12345602500051", "title": "…", "number": "51", "gemarkung": "Nauen", "flur": 25,
         "area_ha": 6.44, "suitable_ha": 6.34, "suitable_pct": 98, "geometry": SQUARE},
        {"fsk": "12345602500050", "title": "…", "number": "50", "gemarkung": "Nauen", "flur": 25,
         "area_ha": 3.30, "suitable_ha": 3.20, "suitable_pct": 97, "geometry": NEXT},
    ],
    "suitable": True, "suitable_ha": 9.54, "suitable_pct": 98, "parcel_score": 0.76, "rating": "high",
    "block_ha": 382.8, "capacity_mwp": 9.5, "eeg_pct": 3, "baugb_pct": 0, "restricted_pct": 0,
    "grid_km": 0.5, "substation_name": "Neukammer", "substation_kv": 110, "slope_deg": 0.5,
    "aspect_deg": 180, "landuse_label": "Ackerland",
    "lease_low_eur_ha": 2000, "lease_high_eur_ha": 3000, "lease_low_total": 19100, "lease_high_total": 28600,
    "standalone": True,
}


def _pdf_text(data: bytes) -> str:
    import io
    text = " ".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(data)).pages)
    return " ".join(text.split())            # ignore line breaks from wrapping


def test_report_contains_key_figures():
    from services.report import build_report

    data = build_report(ASSESSMENT)          # offline: map drawn on a plain background
    assert data.startswith(b"%PDF")
    text = _pdf_text(data)
    for expected in ("2 Flurstücke in der Gemarkung Nauen", "76/100", "9,5 ha", "19.100–28.600 €",
                     "2.000–3.000 €", "nicht abgezinst",
                     "Neukammer", "12345602500050", "Nächste Schritte"):
        assert expected in text, expected


def test_report_for_unsuitable_land_lists_reasons():
    from services.report import build_report

    d = {**ASSESSMENT, "suitable": False, "reasons": ["Laut Liegenschaftskataster (ALKIS) wird die Fläche "
                                                     "überwiegend anders genutzt: Wald 80 %."]}
    text = _pdf_text(build_report(d))
    assert "Nicht geeignet" in text and "Wald 80" in text


@pytest.fixture
def fake_assessment(monkeypatch):
    from routers import report

    monkeypatch.setattr(report, "assess_flurstuecke", lambda points: ASSESSMENT)
    report.limiter._hits.clear()


def test_report_is_mailed_as_pdf(client, tmp_path, fake_assessment):
    res = client.post("/api/report", json={"points": [{"lat": 52.585, "lng": 12.83}], "email": "bauer@example.com"})
    assert res.status_code == 200 and "bauer@example.com" in res.json()["message"]

    (eml,) = sorted((tmp_path / "outbox").glob("*.eml"))
    msg = BytesParser(policy=policy.default).parsebytes(eml.read_bytes())
    assert msg["To"] == "bauer@example.com"
    assert "Flächenbericht" in msg["Subject"]
    (attachment,) = list(msg.iter_attachments())
    assert attachment.get_filename() == "Arvolt-Flaechenbericht.pdf"
    assert attachment.get_content().startswith(b"%PDF")

    import sqlite3
    with sqlite3.connect(tmp_path / "leads.db") as conn:
        sent_at, error = conn.execute("SELECT sent_at, error FROM report_requests").fetchone()
    assert sent_at and error is None


def test_report_is_rate_limited_per_address(client, fake_assessment):
    body = {"points": [{"lat": 52.585, "lng": 12.83}], "email": "viel@example.com"}
    codes = [client.post("/api/report", json=body).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_report_honeypot_sends_nothing(client, tmp_path, fake_assessment):
    res = client.post("/api/report", json={"points": [{"lat": 52.585, "lng": 12.83}],
                                           "email": "x@example.com", "website": "spam"})
    assert res.status_code == 200
    assert not list((tmp_path / "outbox").glob("*.eml"))


def test_report_validates_input(client):
    assert client.post("/api/report", json={"points": [], "email": "a@example.com"}).status_code == 422
    assert client.post("/api/report", json={"points": [{"lat": 52, "lng": 12}], "email": "kaputt"}).status_code == 422


def test_old_report_requests_are_purged(client, tmp_path):
    import sqlite3
    from services.lead_service import purge_old_report_requests, save_report_request

    save_report_request("neu@example.com")
    old = save_report_request("alt@example.com")
    with sqlite3.connect(tmp_path / "leads.db") as conn:
        conn.execute("UPDATE report_requests SET created_at = datetime('now', '-200 days') WHERE id = ?", (old,))
    assert purge_old_report_requests() == 1
    with sqlite3.connect(tmp_path / "leads.db") as conn:
        assert [r[0] for r in conn.execute("SELECT email FROM report_requests")] == ["neu@example.com"]
