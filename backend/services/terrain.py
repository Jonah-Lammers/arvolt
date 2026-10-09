"""
Terrain (slope / aspect) per parcel from the Copernicus DEM.

DEM tiles (1° × 1°, EPSG:4326, ~30 m) live in data/raster/dem/ —
download them with scripts/download_dem.py.

Per request only the parcels' bounding box is processed:
  1. Reproject the covering tile(s) onto a 30 m grid in EPSG:3035
     (bilinear; GDAL reads only the needed blocks of each COG)
  2. Slope and aspect from the elevation gradient
  3. Rasterise the parcel interiors onto the same grid and aggregate:
       slope_deg    median slope of the cells
       aspect_deg   direction the parcel faces overall (0 = N, 180 = S),
                    from the mean gradient vector
       steep_share  share of cells steeper than STEEP_DEG

The Copernicus DEM is a surface model: hedgerows and tree lines — which
stand exactly on field boundaries — show up as steep "slopes".  Sampling
only the parcel interior (EDGE_M inside the boundary) and using the
median instead of the mean removes most of that noise (Münsterland test
area: 4.3° → 2.5°), while real hillsides are barely affected.
"""

from __future__ import annotations

import logging
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_bounds

logger = logging.getLogger(__name__)

DEM_DIR = Path(__file__).resolve().parent.parent / "data" / "raster" / "dem"
METRIC_CRS = "EPSG:3035"
CELL_M = 30.0
STEEP_DEG = 15.0
EDGE_M = 30.0                 # ignore this strip along the parcel boundary

_COLUMNS = ["slope_deg", "aspect_deg", "steep_share"]


def tile_name(lat: int, lon: int) -> str:
    """Copernicus GLO-30 tile name for the 1° cell with lower-left corner (lat, lon)."""
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"


class Terrain:
    def __init__(self, dem_dir: Path = DEM_DIR) -> None:
        self.dem_dir = dem_dir

    @property
    def available(self) -> bool:
        return self.dem_dir.is_dir() and any(self.dem_dir.glob("*.tif"))

    def tile_count(self) -> int:
        return len(list(self.dem_dir.glob("*.tif"))) if self.dem_dir.is_dir() else 0

    def _tiles_for(self, west: float, south: float, east: float, north: float) -> list[Path]:
        paths = []
        for lat in range(math.floor(south), math.floor(north) + 1):
            for lon in range(math.floor(west), math.floor(east) + 1):
                path = self.dem_dir / f"{tile_name(lat, lon)}.tif"
                if path.exists():
                    paths.append(path)
        return paths

    def _elevation_grid(self, bounds: tuple[float, float, float, float]):
        """Elevation on a 30 m EPSG:3035 grid covering `bounds`, or None."""
        xmin, ymin, xmax, ymax = bounds
        width = max(3, math.ceil((xmax - xmin) / CELL_M))
        height = max(3, math.ceil((ymax - ymin) / CELL_M))
        transform = from_origin(xmin, ymax, CELL_M, CELL_M)

        tiles = self._tiles_for(*transform_bounds(METRIC_CRS, "EPSG:4326", *bounds))
        if not tiles:
            return None, transform

        elevation = np.full((height, width), np.nan, dtype="float32")
        for path in tiles:
            part = np.full_like(elevation, np.nan)
            with rasterio.open(path) as src:
                reproject(
                    source=rasterio.band(src, 1),
                    destination=part,
                    dst_transform=transform,
                    dst_crs=METRIC_CRS,
                    dst_nodata=np.nan,
                    resampling=Resampling.bilinear,
                )
            elevation = np.where(np.isnan(elevation), part, elevation)
        return elevation, transform

    def parcel_terrain(self, parcels: gpd.GeoDataFrame) -> pd.DataFrame:
        """slope_deg, aspect_deg, steep_share per parcel (NaN where unknown)."""
        result = pd.DataFrame(np.nan, index=parcels.index, columns=_COLUMNS)
        if parcels.empty or not self.available:
            return result

        xmin, ymin, xmax, ymax = parcels.total_bounds
        pad = 2 * CELL_M
        elevation, transform = self._elevation_grid((xmin - pad, ymin - pad, xmax + pad, ymax + pad))
        if elevation is None:
            return result

        # Gradient: rows run southwards, columns eastwards
        d_row, d_col = np.gradient(elevation, CELL_M)
        dz_east, dz_north = d_col, -d_row
        slope = np.degrees(np.arctan(np.hypot(dz_east, dz_north)))

        # Interior of each parcel; narrow parcels keep their full shape
        interiors = [
            inner if not inner.is_empty else geom
            for inner, geom in zip(parcels.geometry.buffer(-EDGE_M), parcels.geometry)
        ]
        labels = rasterize(
            ((geom, i + 1) for i, geom in enumerate(interiors)),
            out_shape=elevation.shape, transform=transform, fill=0, dtype="int32",
        )
        valid = (labels > 0) & np.isfinite(slope)
        ids = labels[valid]
        n = len(parcels) + 1

        def per_parcel(values):
            return np.bincount(ids, weights=values[valid], minlength=n)[1:]

        count = np.bincount(ids, minlength=n)[1:].astype(float)
        median_slope = (
            pd.Series(slope[valid]).groupby(ids).median()
            .reindex(range(1, n)).to_numpy()
        )
        with np.errstate(invalid="ignore", divide="ignore"):
            steep = per_parcel((slope > STEEP_DEG).astype(float)) / count
            gx = per_parcel(dz_east) / count
            gy = per_parcel(dz_north) / count
        # The terrain faces downhill: opposite of the gradient
        aspect = np.degrees(np.arctan2(-gx, -gy)) % 360

        result["slope_deg"] = np.round(median_slope, 1)
        result["aspect_deg"] = np.round(aspect, 0)
        result["steep_share"] = np.round(steep, 2)
        result.loc[count == 0, _COLUMNS] = np.nan
        return result


# Module-level singleton
terrain = Terrain()
