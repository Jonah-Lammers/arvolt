"""
Infrastructure logic (grid distance, EEG/BauGB corridors, parcel cutting)
tested on small synthetic geometries in EPSG:3035 — no data files needed.
"""

import geopandas as gpd
import pytest
from shapely.geometry import LineString, Point, box

from services import analysis_service as svc
from services.geo_data import METRIC_CRS, geo


def _gdf(rows: list[dict], columns: tuple[str, ...] = ()) -> gpd.GeoDataFrame:
    if not rows:
        return gpd.GeoDataFrame(
            {c: [] for c in columns}, geometry=gpd.GeoSeries([], crs=METRIC_CRS),
        )
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=METRIC_CRS)


def _infra(roads=(), railways=(), substations=()) -> svc.Infrastructure:
    """Build an Infrastructure without reading files."""
    infra = object.__new__(svc.Infrastructure)
    infra.available = True
    infra.roads = _gdf(list(roads), ("highway",))
    infra.railways = _gdf(list(railways), ("usage",))
    infra.substations = _gdf(list(substations), ("name", "voltage_kv"))
    return infra


# A 2 km × 1 km field; a motorway runs along its southern edge (y = 0)
FIELD = box(0, 0, 2_000, 1_000)
MOTORWAY = {"highway": "motorway", "geometry": LineString([(-500, 0), (2_500, 0)])}


@pytest.mark.parametrize("km, expected", [
    (None, 0.0), (0.5, 1.0), (2.0, 1.0), (7.0, 0.5), (12.0, 0.0), (30.0, 0.0),
])
def test_grid_score(km, expected):
    assert svc._grid_score(km) == expected


def test_eeg_share_along_motorway():
    infra = _infra(roads=[MOTORWAY])
    parcels = _gdf([{"geometry": FIELD}])
    share = svc._share_within(parcels, infra.eeg_zone())
    assert share.iloc[0] == pytest.approx(0.5, abs=0.01)     # 500 m of 1 000 m depth


def test_industrial_rail_is_not_an_eeg_corridor():
    infra = _infra(railways=[
        {"usage": "industrial", "geometry": LineString([(-500, 0), (2_500, 0)])},
    ])
    assert infra.eeg_zone() is None or infra.eeg_zone().is_empty


def test_baugb_only_for_main_lines():
    branch = {"usage": "branch", "geometry": LineString([(-500, 0), (2_500, 0)])}
    main = {"usage": "main", "geometry": LineString([(-500, 1_000), (2_500, 1_000)])}
    infra = _infra(railways=[branch, main])
    parcels = _gdf([{"geometry": FIELD}])

    eeg = svc._share_within(parcels, infra.eeg_zone()).iloc[0]
    baugb = svc._share_within(parcels, infra.baugb_zone()).iloc[0]
    assert eeg == pytest.approx(1.0, abs=0.01)       # both lines count for EEG
    assert baugb == pytest.approx(0.2, abs=0.01)     # only the main line, 200 m


def test_road_cuts_field_into_two_parcels():
    road = {"highway": "secondary", "geometry": LineString([(1_000, -100), (1_000, 1_100)])}
    infra = _infra(roads=[road])
    candidate = _gdf([{"landuse_code": "211", "geometry": FIELD}])

    pieces, note = svc._cut_by_infrastructure(candidate, infra)
    parcels, _ = svc._build_parcels(pieces, note)
    assert len(parcels) == 2
    assert (parcels["landuse_code"] == "211").all()


def test_nearest_substation():
    infra = _infra(substations=[
        {"name": "Near", "voltage_kv": 110.0, "geometry": Point(1_000, 4_000)},   # 3 km north
        {"name": "Far", "voltage_kv": 380.0, "geometry": Point(1_000, 20_000)},
    ])
    parcels = _gdf([{"geometry": FIELD}])
    nearest = infra.nearest_substation(parcels).iloc[0]
    assert nearest["substation_name"] == "Near"
    assert nearest["grid_km"] == 3.0


def test_no_substation_in_range():
    infra = _infra(substations=[
        {"name": "Remote", "voltage_kv": 110.0, "geometry": Point(0, 60_000)},
    ])
    parcels = _gdf([{"geometry": FIELD}])
    assert infra.nearest_substation(parcels).iloc[0]["grid_km"] is None


# ── Real data (skipped until prepare_osm.py has run) ─────────────
@pytest.mark.skipif(
    not (geo.has_vector_data and geo.has_infrastructure),
    reason="geodata or OSM infrastructure not available",
)
def test_rural_area_with_infrastructure():
    res = svc.analyze_pv_suitability(48.54, 12.15, 10)       # near Landshut, A92
    props = [f["properties"] for f in res["parcels_geojson"]["features"]]
    assert any(p["grid_km"] is not None for p in props)
    assert any(p["eeg_pct"] > 0 for p in props)
    assert res["substations_geojson"] is not None
