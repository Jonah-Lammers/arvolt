"""
Terrain from a synthetic DEM tile: a plane with known slope and aspect,
written in the Copernicus tile layout (1° × 1°, EPSG:4326).
"""

import math

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Point

from services import analysis_service as svc
from services.lease import estimate_lease
from services.terrain import Terrain, tile_name

LAT, LON = 52, 10            # tile covering 52–53 °N, 10–11 °E
PX = 0.0025                  # ~280 m × 170 m cells — coarse is fine for a plane


def _write_tile(directory, slope_deg: float, uphill: str) -> None:
    """Plane rising towards `uphill` ("north" → terrain faces south)."""
    n = int(1 / PX)
    lats = LAT + 1 - (np.arange(n) + 0.5) * PX          # row centres, north → south
    lons = LON + (np.arange(n) + 0.5) * PX
    grid_lat, grid_lon = np.meshgrid(lats, lons, indexing="ij")
    north_m = (grid_lat - LAT) * 111_320
    east_m = (grid_lon - LON) * 111_320 * np.cos(np.radians(grid_lat))
    rise = math.tan(math.radians(slope_deg))
    distance = {"north": north_m, "south": -north_m, "east": east_m}[uphill]
    elevation = (100 + rise * distance).astype("float32")

    path = directory / f"{tile_name(LAT, LON)}.tif"
    with rasterio.open(
        path, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32",
        crs="EPSG:4326", transform=from_origin(LON, LAT + 1, PX, PX),
    ) as dst:
        dst.write(elevation, 1)


def _parcel() -> gpd.GeoDataFrame:
    """A ~1 km² square in the middle of the tile, in EPSG:3035."""
    centre = gpd.GeoSeries([Point(10.5, 52.5)], crs="EPSG:4326").to_crs("EPSG:3035")
    return gpd.GeoDataFrame(geometry=centre.buffer(500, cap_style="square"), crs="EPSG:3035")


@pytest.mark.parametrize("uphill, expected_aspect", [("north", 180), ("south", 0), ("east", 270)])
def test_slope_and_aspect_of_a_plane(tmp_path, uphill, expected_aspect):
    _write_tile(tmp_path, slope_deg=6, uphill=uphill)
    stats = Terrain(tmp_path).parcel_terrain(_parcel()).iloc[0]

    assert stats["slope_deg"] == pytest.approx(6, abs=0.5)
    diff = (stats["aspect_deg"] - expected_aspect + 180) % 360 - 180
    assert abs(diff) < 10
    assert stats["steep_share"] == 0


def test_steep_share(tmp_path):
    _write_tile(tmp_path, slope_deg=20, uphill="north")
    stats = Terrain(tmp_path).parcel_terrain(_parcel()).iloc[0]
    assert stats["slope_deg"] > 15
    assert stats["steep_share"] == 1


def test_no_tile_gives_nan(tmp_path):
    stats = Terrain(tmp_path).parcel_terrain(_parcel()).iloc[0]
    assert stats.isna().all()


# ── Scoring ──────────────────────────────────────────────────────
@pytest.mark.parametrize("slope, expected", [(0, 1.0), (3, 1.0), (9, 0.5), (15, 0.0)])
def test_slope_score(slope, expected):
    assert svc._slope_score(slope) == expected


def test_aspect_only_matters_on_slopes():
    assert svc._aspect_score(0, 1) == 1.0          # flat field "facing" north
    assert svc._aspect_score(180, 12) == 1.0       # south slope
    assert svc._aspect_score(90, 12) == 0.5        # east slope
    assert svc._aspect_score(0, 12) == 0.0         # north slope


def test_unknown_terrain_uses_placeholders():
    assert svc._slope_score(float("nan")) == svc.PLACEHOLDER_SLOPE
    assert svc._aspect_score(float("nan"), float("nan")) == svc.PLACEHOLDER_ASPECT


def test_north_slope_lowers_lease():
    flat = estimate_lease(area_ha=10, eeg_share=0, grid_score=0)
    north = estimate_lease(area_ha=10, eeg_share=0, grid_score=0, terrain_score=0)
    assert north["lease_high_eur_ha"] < flat["lease_high_eur_ha"]
