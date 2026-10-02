"""
Singleton GeoData loader for Freiflächen-PV suitability analysis.

Loads vector layers into memory at import time (fast lookups at request time).
Stores raster file paths only — rasterio reads windowed tiles per request.

DATA FILES
──────────
    backend/data/
      vector/
        protected_areas.gpkg     ← Naturschutz, FFH, Natura 2000
        landuse.gpkg             ← CORINE / ALKIS land cover
      raster/
        pvout.tif                ← Global Solar Atlas PVOUT (kWh/kWp)
        slope.tif                ← Pre-computed from DEM (degrees)
        aspect.tif               ← Pre-computed from DEM (degrees)

All vector geometries are normalised to EPSG:3035 (ETRS89-LAEA, metric)
at load time.  The pipeline never calls .to_crs() at request time.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import geopandas as gpd

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
VECTOR_DIR = DATA_DIR / "vector"
RASTER_DIR = DATA_DIR / "raster"

METRIC_CRS = "EPSG:3035"

_VECTOR_FILES = {
    "protected": "protected_areas.gpkg",
    "landuse":   "landuse.gpkg",
}

_RASTER_FILES = {
    "pvout":  "pvout.tif",
    "slope":  "slope.tif",
    "aspect": "aspect.tif",
}

# Land-cover classes considered suitable for ground-mounted PV.
# Keyed by CORINE level-3 codes.  Extend as needed for ALKIS.
SUITABLE_LANDUSE_CODES: set[str] = {
    "211",   # Non-irrigated arable land (Ackerland)
    "231",   # Pastures (Grünland)
    "321",   # Natural grasslands
    "333",   # Sparsely vegetated areas
    "131",   # Mineral extraction sites (Abbauflächen — often reused)
    "132",   # Dump sites
    "133",   # Construction sites
    "142",   # Sport and leisure facilities (edge case — included for MVP)
}


# ---------------------------------------------------------------------------
# Vector loader
# ---------------------------------------------------------------------------
def _load_vector(name: str) -> gpd.GeoDataFrame:
    """Load a vector file from VECTOR_DIR, reproject to METRIC_CRS."""
    filename = _VECTOR_FILES[name]

    # Try .gpkg first, then fall back to .geojson in root data dir
    path = VECTOR_DIR / filename
    if not path.exists():
        fallback = DATA_DIR / filename.replace(".gpkg", ".geojson")
        if fallback.exists():
            path = fallback
        else:
            logger.warning("Vector file missing: %s — using empty GeoDataFrame", path)
            return gpd.GeoDataFrame(geometry=[], crs=METRIC_CRS)

    logger.info("Loading %s from %s", name, path)
    gdf = gpd.read_file(path)

    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    if gdf.crs.to_epsg() != 3035:
        gdf = gdf.to_crs(METRIC_CRS)

    return gdf


# ---------------------------------------------------------------------------
# Raster path resolver
# ---------------------------------------------------------------------------
def _resolve_raster(name: str) -> Path | None:
    """Return the path to a raster file, or None if missing."""
    path = RASTER_DIR / _RASTER_FILES[name]
    if path.exists():
        logger.info("Raster found: %s", path)
        return path
    logger.warning("Raster file missing: %s — scoring will use placeholder", path)
    return None


# ---------------------------------------------------------------------------
# Singleton container
# ---------------------------------------------------------------------------
@dataclass
class GeoData:
    """Holds preloaded vector data and raster paths for the application."""

    # Vector layers (loaded into memory at startup)
    protected: gpd.GeoDataFrame = field(default_factory=lambda: gpd.GeoDataFrame())
    landuse:   gpd.GeoDataFrame = field(default_factory=lambda: gpd.GeoDataFrame())

    # Raster paths (read windowed at request time via rasterio)
    pvout_path:  Path | None = None
    slope_path:  Path | None = None
    aspect_path: Path | None = None

    loaded: bool = False

    def load_all(self) -> None:
        """Load every dataset from disk (call once at startup)."""
        self.protected = _load_vector("protected")
        self.landuse   = _load_vector("landuse")

        self.pvout_path  = _resolve_raster("pvout")
        self.slope_path  = _resolve_raster("slope")
        self.aspect_path = _resolve_raster("aspect")

        self.loaded = True
        logger.info(
            "GeoData ready — protected: %d features, landuse: %d features, "
            "rasters: pvout=%s slope=%s aspect=%s",
            len(self.protected),
            len(self.landuse),
            "yes" if self.pvout_path else "no",
            "yes" if self.slope_path else "no",
            "yes" if self.aspect_path else "no",
        )

    @property
    def has_vector_data(self) -> bool:
        """True if at least one vector layer has rows."""
        return self.loaded and (len(self.protected) > 0 or len(self.landuse) > 0)

    @property
    def has_raster_data(self) -> bool:
        """True if all three raster files are present."""
        return all([self.pvout_path, self.slope_path, self.aspect_path])


# Module-level singleton
geo = GeoData()
geo.load_all()
