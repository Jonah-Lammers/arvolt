import geopandas as gpd
import pytest
from shapely.geometry import Point, box

from services import analysis_service as svc
from services.alkis_landuse import LandUseResult, classify
from services.geo_data import LANDUSE_LABELS, LANDUSE_SCORES, METRIC_CRS


@pytest.mark.parametrize("nutzart, bez, expected", [
    ("Landwirtschaft", "Ackerland", "211"),
    ("Landwirtschaft", "Grünland", "231"),
    ("Landwirtschaft", "Brachland", "ALK_BRACHE"),
    ("Landwirtschaft", None, "ALK_LW"),                 # Saxony: no detail
    ("Landwirtschaft", "Obstplantage", None),           # special crops excluded
    ("Landwirtschaft", "Weingarten", None),
    ("Tagebau, Grube, Steinbruch", None, "131"),
    ("Halde", None, "132"),
    ("Unland/Vegetationslose Fläche", None, "ALK_UNLAND"),
    ("Unland/Vegetationslose Fläche", "Gewässerbegleitfläche", None),
    ("Wald", "Laubholz", None),
    ("Weg", "Begleitfläche Weg", None),
    ("Wohnbaufläche", None, None),
    (None, None, None),
])
def test_classify(nutzart, bez, expected):
    assert classify(nutzart, bez) == expected


def test_every_alkis_code_has_score_and_label():
    for code in {"211", "231", "ALK_BRACHE", "ALK_LW", "131", "132", "ALK_UNLAND"}:
        assert code in LANDUSE_SCORES and code in LANDUSE_LABELS


def test_landuse_candidate_merges_alkis_and_corine(monkeypatch):
    """Western half covered by ALKIS, eastern half falls back to CORINE."""
    circle = Point(0, 0).buffer(1_000)
    west = box(-1_000, -1_000, 0, 1_000).intersection(circle)
    east = box(0, -1_000, 1_000, 1_000).intersection(circle)

    alkis_field = gpd.GeoDataFrame({"landuse_code": ["211"]}, geometry=[west.buffer(-50)], crs=METRIC_CRS)
    monkeypatch.setattr(svc.alkis_landuse, "candidate_land", lambda geom: LandUseResult(
        candidate=alkis_field, covered=west, states=["NW"], attribution=["© NRW"]))

    corine = gpd.GeoDataFrame({"class_code": ["211", "211"]},
                              geometry=[box(-1_000, -1_000, 1_000, 1_000), Point(5, 5).buffer(1)], crs=METRIC_CRS)
    candidate, factor, attribution = svc._landuse_candidate(corine, circle, radius_km=1)

    assert attribution == ["© NRW"]
    # ALKIS part (west minus 50 m inset) + CORINE part (whole east half)
    assert candidate.area.sum() == pytest.approx(alkis_field.area.sum() + east.area, rel=0.01)
    assert candidate.area.sum() <= circle.area
    assert "ALKIS" in factor["comment"] and "CORINE" in factor["comment"]


def test_large_radius_uses_corine_only(monkeypatch):
    def fail(geom):
        raise AssertionError("ALKIS must not be queried for large radii")
    monkeypatch.setattr(svc.alkis_landuse, "candidate_land", fail)
    circle = Point(0, 0).buffer(1_000)
    corine = gpd.GeoDataFrame({"class_code": ["211"]}, geometry=[circle], crs=METRIC_CRS)
    _, factor, attribution = svc._landuse_candidate(corine, circle, radius_km=svc.ALKIS_MAX_RADIUS_KM + 1)
    assert attribution == [] and "CORINE" in factor["comment"]


def test_composition_lists_main_uses(monkeypatch):
    from services.alkis_landuse import alkis_landuse
    parcel = box(0, 0, 100, 100)
    land = gpd.GeoDataFrame({
        "oid": ["a", "b", "c"],
        "nutzart": ["Wald", "Landwirtschaft", "Weg"],
        "bez": ["Laubholz", "Ackerland", None],
        "landuse_code": [None, "211", None],
    }, geometry=[box(0, 0, 70, 100), box(70, 0, 98, 100), box(98, 0, 100, 100)], crs=METRIC_CRS)
    monkeypatch.setattr(alkis_landuse, "objects", lambda geom: (land, parcel, ["NW"]))

    uses = alkis_landuse.composition(parcel)
    assert [label for label, _ in uses] == ["Laubholz", "Ackerland"]     # Weg (2 %) is below 5 %
    assert uses[0][1] == pytest.approx(0.70)


def test_tile_request_is_retried_after_dropped_connection(monkeypatch):
    import httpx
    from services import alkis_landuse as mod

    calls = []

    class Resp:
        status_code = 200
        content = b"<wfs:FeatureCollection/>"
        text = ""
        def raise_for_status(self):
            pass

    def flaky_get(url, params):
        calls.append(url)
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return Resp()

    monkeypatch.setattr(mod, "RETRY_PAUSE_S", 0)
    service = mod.AlkisLandUse()
    monkeypatch.setattr(service._client, "get", flaky_get)
    tile = service._fetch_tile("NW", 1, 1)
    assert len(calls) == 2 and tile.empty
