"""Battery storage rating of a Flurstück selection (services/storage.py)."""

import geopandas as gpd
import pytest
from shapely.geometry import Point, box

from services.report import facts
from services.storage import assess_storage

CRS = "EPSG:3035"
FIELD = gpd.GeoSeries([box(0, 0, 200, 100)], crs=CRS)          # 2 ha


def _substation(x, name="Neukammer", kv=110.0):
    return gpd.GeoDataFrame({"name": [name], "voltage_kv": [kv]}, geometry=[Point(x, 50)], crs=CRS)


@pytest.mark.parametrize("x, ha, restricted, rating", [
    (700, 2.0, 0.0, "good"),      # 0.5 km
    (700, 0.5, 0.0, "low"),       # too small even for a battery
    (700, 2.0, 0.8, "ok"),        # close, but mostly in a Landschaftsschutzgebiet
    (2_200, 2.0, 0.0, "ok"),      # 2 km
    (5_200, 2.0, 0.0, "low"),     # 5 km
])
def test_rating(x, ha, restricted, rating):
    result = assess_storage(FIELD, ha, _substation(x), restricted)
    assert result["storage_rating"] == rating


def test_distance_is_measured_from_the_land_itself():
    result = assess_storage(FIELD, 2.0, _substation(700))
    assert result["storage_km"] == 0.5
    assert (result["storage_substation"], result["storage_kv"]) == ("Neukammer", 110.0)


def test_nearest_of_several_substations():
    subs = gpd.GeoDataFrame({"name": ["Fern", None], "voltage_kv": [380.0, 110.0]},
                            geometry=[Point(9_000, 50), Point(250, 50)], crs=CRS)
    result = assess_storage(FIELD, 2.0, subs)
    assert result["storage_km"] == 0.1
    assert result["storage_substation"] is None


def test_no_substations():
    empty = gpd.GeoDataFrame({"name": [], "voltage_kv": []}, geometry=[], crs=CRS)
    assert assess_storage(FIELD, 2.0, empty)["storage_rating"] == "low"


def test_report_mentions_storage_only_when_interesting():
    base = {"grid_km": 0.5, "eeg_pct": 0, "ba_pct": 0, "block_ha": 12, "suitable_ha": 3}
    titles = [t for _, t, _ in facts({**base, "storage_rating": "good", "storage_km": 0.5})]
    assert "Batteriespeicher" in titles
    titles = [t for _, t, _ in facts({**base, "storage_rating": "low", "storage_km": 6.0})]
    assert "Batteriespeicher" not in titles
