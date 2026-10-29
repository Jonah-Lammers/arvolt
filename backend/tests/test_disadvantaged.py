"""Benachteiligte Gebiete: coverage per state and area lookup."""

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from services import disadvantaged as mod
from services.geo_data import METRIC_CRS


def _make(tmp_path, monkeypatch, touched):
    path = tmp_path / "ba.gpkg"
    gpd.GeoDataFrame({"state": ["NW"]}, geometry=[box(0, 0, 1000, 1000)], crs=METRIC_CRS) \
        .to_file(path, layer="areas", driver="GPKG")
    gpd.GeoDataFrame(pd.DataFrame({"state": ["NW"], "attribution": ["© LWK NRW"], "note": ["b)"]}),
                     geometry=[None], crs=METRIC_CRS).to_file(path, layer="coverage", driver="GPKG")
    monkeypatch.setattr(mod, "PATH", path)
    monkeypatch.setattr(mod.cadastre, "states_for", lambda geom: touched)
    return mod.DisadvantagedAreas()


def test_covered_only_where_every_touched_state_has_data(tmp_path, monkeypatch):
    ba = _make(tmp_path, monkeypatch, ["NW"])
    assert ba.states == ["NW"] and ba.covered(box(0, 0, 10, 10))
    ba = _make(tmp_path, monkeypatch, ["NW", "NI"])        # search area across a state border
    assert not ba.covered(box(0, 0, 10, 10))


def test_areas_are_read_by_bounding_box(tmp_path, monkeypatch):
    ba = _make(tmp_path, monkeypatch, ["NW"])
    assert len(ba.areas((500, 500, 600, 600))) == 1
    assert len(ba.areas((5000, 5000, 6000, 6000))) == 0
    assert ba.attribution(["NW"]) == ["© LWK NRW"]


def test_missing_file_means_not_covered(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "PATH", tmp_path / "missing.gpkg")
    ba = mod.DisadvantagedAreas()
    assert not ba.available and not ba.covered(box(0, 0, 1, 1)) and ba.areas((0, 0, 1, 1)) is None


def test_gaps_inside_a_covered_state_are_not_covered(tmp_path, monkeypatch):
    ba = _make(tmp_path, monkeypatch, ["NW"])
    gpd.GeoDataFrame({"state": ["NW"]}, geometry=[box(2000, 2000, 3000, 3000)], crs=METRIC_CRS) \
        .to_file(mod.PATH, layer="gaps", driver="GPKG")
    assert ba.covered(box(0, 0, 10, 10))
    assert not ba.covered(box(1900, 1900, 2100, 2100))
