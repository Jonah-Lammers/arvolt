"""
GeoData access layer for Freiflächen-PV suitability analysis.

Vector layers are NOT loaded into memory.  The GeoPackages cover all of
Germany (~1 GB) — loading them at startup took minutes and gigabytes of RAM.
Instead, each request reads only the features inside the search area's
bounding box.  GeoPackage has a built-in R-tree index, so a bbox read is
~20–50 ms regardless of file size.

DATA FILES
──────────
    backend/data/
      vector/
        protected_areas.gpkg     ← BfN Schutzgebiete (name, category)
        landuse.gpkg             ← CORINE Land Cover 2018 (class_code)
        infrastructure.gpkg      ← OSM: roads, railways, substations
                                   (scripts/prepare_osm.py)
      raster/
        pvout.tif                ← (Phase 2) Global Solar Atlas PVOUT
        slope.tif                ← (Phase 2) Pre-computed from DEM
        aspect.tif               ← (Phase 2) Pre-computed from DEM

All vector files are stored in EPSG:3035 (ETRS89-LAEA, metric) by the
download scripts; reads are reprojected defensively if a file differs.
"""

from __future__ import annotations

import logging
from pathlib import Path

import geopandas as gpd
import pyogrio

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
VECTOR_DIR = DATA_DIR / "vector"
RASTER_DIR = DATA_DIR / "raster"

METRIC_CRS = "EPSG:3035"

_VECTOR_FILES = {
    "protected":      "protected_areas.gpkg",
    "landuse":        "landuse.gpkg",
    "infrastructure": "infrastructure.gpkg",   # layers: roads, railways, substations
}

_RASTER_FILES = {
    "pvout":  "pvout.tif",
    "slope":  "slope.tif",
    "aspect": "aspect.tif",
}

# CORINE level-3 codes considered suitable for ground-mounted PV, with a
# land-use preference score (S4).  Arable land is the classic PV site;
# mixed agriculture and grassland are fine but slightly harder to permit;
# extraction/dump sites are conversion land (Konversionsflächen).
LANDUSE_SCORES: dict[str, float] = {
    "211": 1.0,   # Non-irrigated arable land (Ackerland)
    "242": 0.9,   # Complex cultivation patterns
    "231": 0.8,   # Pastures (Grünland)
    "243": 0.7,   # Agriculture with significant natural vegetation
    "321": 0.6,   # Natural grasslands
    "333": 0.6,   # Sparsely vegetated areas
    "131": 0.9,   # Mineral extraction sites (Konversion)
    "132": 0.9,   # Dump sites (Konversion)
}
SUITABLE_LANDUSE_CODES: set[str] = set(LANDUSE_SCORES)

LANDUSE_LABELS: dict[str, str] = {
    "211": "Ackerland",
    "242": "Komplexe Parzellenstruktur",
    "231": "Grünland",
    "243": "Landwirtschaft mit natürlicher Vegetation",
    "321": "Natürliches Grasland",
    "333": "Spärlich bewachsen",
    "131": "Abbaufläche",
    "132": "Deponie",
}

# Protected-area categories.  Hard exclusions are legally (near-)impossible
# for ground-mounted PV.  Restricted categories are a case-by-case decision
# by the authority — they lower the score instead of removing the land.
HARD_EXCLUSION_CATEGORIES: set[str] = {
    "Naturschutzgebiet",
    "FFH-Gebiet",
    "Vogelschutzgebiet",
    "Nationalpark",
    "Nationales_Naturmonument",
}
RESTRICTED_CATEGORIES: set[str] = {
    "Landschaftsschutzgebiet",
    "Biosphärenreservat",
}


# ---------------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------------
class GeoData:
    """Resolves data files and serves bbox-filtered vector reads."""

    def __init__(self) -> None:
        self.vector_paths: dict[str, Path | None] = {
            name: self._existing(VECTOR_DIR / filename)
            for name, filename in _VECTOR_FILES.items()
        }
        self.raster_paths: dict[str, Path | None] = {
            name: self._existing(RASTER_DIR / filename)
            for name, filename in _RASTER_FILES.items()
        }

    @staticmethod
    def _existing(path: Path) -> Path | None:
        if path.exists():
            return path
        logger.warning("Data file missing: %s", path)
        return None

    @property
    def has_vector_data(self) -> bool:
        """True if the core land layers (land use / protected areas) exist."""
        return bool(self.vector_paths["landuse"] or self.vector_paths["protected"])

    @property
    def has_infrastructure(self) -> bool:
        """True if the OSM infrastructure GeoPackage exists."""
        return self.vector_paths["infrastructure"] is not None

    @property
    def has_raster_data(self) -> bool:
        """True if all three raster files are present."""
        return all(self.raster_paths.values())

    def feature_count(self, name: str, layer: str | None = None) -> int:
        path = self.vector_paths[name]
        return pyogrio.read_info(path, layer=layer)["features"] if path else 0

    def read_vector(
        self,
        name: str,
        bounds: tuple[float, float, float, float],
        layer: str | None = None,
    ) -> gpd.GeoDataFrame:
        """
        Read features of a vector file (and optional layer) intersecting
        `bounds` (xmin, ymin, xmax, ymax in METRIC_CRS).  Returns an empty
        GeoDataFrame if the file is missing.
        """
        path = self.vector_paths[name]
        if path is None:
            return gpd.GeoDataFrame(geometry=[], crs=METRIC_CRS)

        gdf = gpd.read_file(path, bbox=bounds, layer=layer, engine="pyogrio")
        if gdf.crs is None:
            gdf = gdf.set_crs(METRIC_CRS)
        elif gdf.crs.to_epsg() != 3035:
            gdf = gdf.to_crs(METRIC_CRS)
        return gdf


# Module-level singleton
geo = GeoData()
