"""
Service: "Benachteiligte Gebiete" — EEG eligibility beyond the corridors

Since Solarpaket I (16 May 2024) ground-mounted PV on arable land and
grassland in agriculturally disadvantaged areas may bid in EEG tenders
nationwide (§ 37 Abs. 1 Nr. 2 h/i, § 37c EEG; states may opt out).
Each state publishes its own delimitation — see
scripts/download_disadvantaged.py for the states covered so far.

`covered(geom)` tells whether the data covers a location at all, so
the UI can say "not checked yet" instead of "not eligible".
"""

from __future__ import annotations

import geopandas as gpd

from services.cadastre import cadastre
from services.geo_data import METRIC_CRS, VECTOR_DIR

PATH = VECTOR_DIR / "benachteiligte_gebiete.gpkg"


class DisadvantagedAreas:
    def __init__(self) -> None:
        self._coverage: gpd.GeoDataFrame | None = None

    @property
    def available(self) -> bool:
        return PATH.exists()

    @property
    def coverage(self) -> gpd.GeoDataFrame:
        if self._coverage is None:
            self._coverage = (gpd.read_file(PATH, layer="coverage", engine="pyogrio")
                              if self.available else gpd.GeoDataFrame({"state": [], "attribution": [], "note": []}))
        return self._coverage

    @property
    def states(self) -> list[str]:
        return sorted(self.coverage["state"])

    def covered(self, geom) -> bool:
        """True if every state touched by `geom` (EPSG:3035) has disadvantaged-area data."""
        if not self.available:
            return False
        touched = cadastre.states_for(geom)
        return bool(touched) and all(s in self.states for s in touched)

    def areas(self, bounds) -> gpd.GeoSeries | None:
        """Disadvantaged-area polygons intersecting `bounds` (EPSG:3035), or None."""
        if not self.available:
            return None
        gdf = gpd.read_file(PATH, layer="areas", bbox=tuple(bounds), engine="pyogrio")
        if gdf.empty:
            return gpd.GeoSeries([], crs=METRIC_CRS)
        return gdf.to_crs(METRIC_CRS).geometry

    def attribution(self, states) -> list[str]:
        cov = self.coverage
        return list(cov.loc[cov["state"].isin(list(states)), "attribution"])


disadvantaged = DisadvantagedAreas()
