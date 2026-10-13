import geopandas as gpd
import pytest
from shapely.geometry import box

from services.cadastre import _normalise, parse_fsk


@pytest.mark.parametrize("fsk, expected", [
    ("05504217300034______", {"gemarkung_nr": "055042", "flur": 173, "number": "34"}),
    ("105223005004200001__", {"gemarkung_nr": "105223", "flur": 5, "number": "420/1"}),
    ("142970___00184____00", {"gemarkung_nr": "142970", "flur": None, "number": "184"}),   # SN, no Flur
    ("08774000000818000000", {"gemarkung_nr": "087740", "flur": None, "number": "818"}),   # BW, Flur 000
    ("11000619400471____",   {"gemarkung_nr": "110006", "flur": 194, "number": "471"}),    # BE, 18 chars
])
def test_parse_fsk(fsk, expected):
    assert parse_fsk(fsk) == expected


def _gdf(**cols):
    return gpd.GeoDataFrame(cols, geometry=[box(400000, 5780000, 400100, 5780100)], crs="EPSG:25832")


def test_normalise_inspire():
    out = _normalise(_gdf(nationalCadastralReference=["05504217300034______"], areaValue=[10000.0]), "NW", "inspire")
    row = out.iloc[0]
    assert row["fsk"] == "05504217300034"
    assert (row["flur"], row["number"], row["area_ha"]) == (173, "34", 1.0)
    assert row["gemarkung"] is None
    assert out.crs.to_epsg() == 3035


def test_normalise_saxony_keeps_gemarkung_name():
    out = _normalise(_gdf(flstkennz=["142970___00184____00"], gemarkung=["Steina"], flaeche=[2500]), "SN", "ave")
    assert out.iloc[0]["gemarkung"] == "Steina"
    assert out.iloc[0]["area_ha"] == 0.25


def test_normalise_berlin():
    out = _normalise(_gdf(fsko=["11000619400471____"], namgmk=["Kreuzberg"], afl=[7163.0]), "BE", "be")
    row = out.iloc[0]
    assert (row["gemarkung"], row["flur"], row["number"]) == ("Kreuzberg", 194, "471")


def test_parcels_endpoint_rejects_large_view(client):
    res = client.get("/api/cadastre/parcels", params={"west": 7.0, "south": 52.0, "east": 8.0, "north": 52.5})
    assert res.status_code == 400


def test_assess_offline_reports_unavailable(client):
    res = client.post("/api/cadastre/assess", json={"lat": 52.167, "lng": 7.905})
    assert res.status_code == 200
    assert res.json()["status"] in ("unavailable", "outside")


def test_native_converts_numpy_for_json():
    import json
    import numpy as np
    from services.flurstueck_service import _native

    data = _native({"ok": np.bool_(True), "ha": np.float64(1.5), "n": np.int64(3),
                    "missing": np.nan, "nested": [np.float32(2.0)], "text": "x"})
    assert json.dumps(data) == '{"ok": true, "ha": 1.5, "n": 3, "missing": null, "nested": [2.0], "text": "x"}'


def test_assess_accepts_several_points(client):
    res = client.post("/api/cadastre/assess", json={"points": [{"lat": 52.167, "lng": 7.905},
                                                               {"lat": 52.168, "lng": 7.906}]})
    assert res.status_code == 200
    assert res.json()["status"] in ("unavailable", "outside")


def test_assess_requires_a_point(client):
    assert client.post("/api/cadastre/assess", json={}).status_code == 422
    too_many = [{"lat": 52.0, "lng": 8.0}] * 21
    assert client.post("/api/cadastre/assess", json={"points": too_many}).status_code == 422


def test_selection_title():
    from services.flurstueck_service import _selection_title
    one = {"gemarkung": "Nauen", "flur": 25, "number": "51"}
    assert _selection_title([one]) == "Gemarkung Nauen, Flur 25, Flurstück 51"
    assert _selection_title([one, {**one, "number": "50"}]) == "2 Flurstücke in der Gemarkung Nauen"
    assert _selection_title([one, {**one, "gemarkung": "Lietzow"}]) == "2 Flurstücke"


def test_selection_far_apart_is_rejected(monkeypatch):
    from shapely.geometry import box
    from services import flurstueck_service as fs

    plots = {
        (52.0, 8.0): {"fsk": "A", "geometry": box(0, 0, 100, 100), "area_ha": 1.0},
        (52.1, 8.1): {"fsk": "B", "geometry": box(9000, 0, 9100, 100), "area_ha": 1.0},
    }
    monkeypatch.setattr(fs.cadastre, "parcel_at", lambda lat, lng: (plots[(lat, lng)], "NW"))
    monkeypatch.setattr(fs.svc, "score_area", lambda *a: pytest.fail("must not run the analysis"))
    out = fs.assess_flurstuecke(list(plots))
    assert out["status"] == "too_far" and out["max_km"] == fs.MAX_SELECTION_KM
