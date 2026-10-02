import pytest

from services import analysis_service as svc
from services.geo_data import geo

needs_data = pytest.mark.skipif(not geo.has_vector_data, reason="geodata not downloaded")


# ── Pure helpers ─────────────────────────────────────────────────
def test_linear_scale_clamps():
    assert svc._linear_scale(800, 900, 1200) == 0.0
    assert svc._linear_scale(1050, 900, 1200) == 0.5
    assert svc._linear_scale(1300, 900, 1200) == 1.0


@pytest.mark.parametrize("area_m2, expected", [
    (10_000, 0.4), (49_999, 0.4), (50_000, 0.7), (100_000, 1.0),
])
def test_parcel_size_score(area_m2, expected):
    assert svc._parcel_size_score(area_m2) == expected


def test_classify():
    assert svc._classify(0.7) == "high"
    assert svc._classify(0.4) == "medium"
    assert svc._classify(0.39) == "low"


# ── Pipeline on real data ────────────────────────────────────────
@needs_data
def test_rural_area_has_scored_parcels():
    res = svc.analyze_pv_suitability(48.54, 12.15, 10)   # near Landshut
    assert res["n_parcels"] > 1
    features = res["parcels_geojson"]["features"]
    props = [f["properties"] for f in features]

    # Every parcel ≥ 1 ha and carries its own land-use class
    assert all(p["area_ha"] >= 1.0 for p in props)
    assert all(p["landuse_code"] for p in props)

    # Scores are per parcel, not one global value
    assert len({p["parcel_score"] for p in props}) > 1
    assert 0 < res["overall_score"] <= 1


@needs_data
def test_city_centre_has_no_parcels():
    res = svc.analyze_pv_suitability(52.52, 13.40, 3)    # Berlin Mitte
    assert res["n_parcels"] == 0
    assert res["parcels_geojson"] is None
    assert res["rating"] == "low"


@needs_data
def test_landscape_protection_is_penalised_not_excluded():
    res = svc.analyze_pv_suitability(54.40, 13.40, 5)    # Rügen, large LSG share
    lsg = next(f for f in res["factors"] if f["name"].startswith("Landscape protection"))
    assert lsg["score"] < 1.0
    assert res["n_parcels"] > 0
