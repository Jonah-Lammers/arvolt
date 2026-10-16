"""
Actual land use ("tatsächliche Nutzung") from ALKIS.

CORINE maps land cover in ≥ 25 ha units, so single fields, farm tracks
and hedgerows disappear.  ALKIS records the actual use of every piece of
land, field by field.  Several states publish it through the AdV
"ALKIS vereinfacht" WFS (feature type ave:Nutzung) with two attributes:

    nutzart   e.g. Landwirtschaft, Wald, Weg, Wohnbaufläche
    bez       detail, e.g. Ackerland, Grünland, Brachland

They are mapped onto the land-use codes of geo_data.LANDUSE_SCORES so the
rest of the pipeline is unchanged.  Farm tracks, ditches and hedges are
separate ALKIS objects — excluding them splits farmland into real fields.

Data is fetched in 2.5 × 2.5 km tiles — only those touching the search
area — in parallel and cached in memory.  Large
search areas would mean tens of MB, so the pipeline uses ALKIS only up to
MAX_RADIUS_KM and CORINE beyond.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import geopandas as gpd
import httpx
import pandas as pd
from shapely.geometry import box

from services.cadastre import STATE_NAMES, _read_gml, cadastre
from services.external_apis import OFFLINE, USER_AGENT
from services.geo_data import METRIC_CRS

logger = logging.getLogger(__name__)

MAX_RADIUS_KM = 10.0
TILE_M = 2_500
CACHE_MAX_TILES = 300
MAX_WORKERS = 8
TIMEOUT_S = 60.0
RETRIES = 2              # per tile, before the state falls back to CORINE
RETRY_PAUSE_S = 1.0


@dataclass(frozen=True)
class LandUseSource:
    url: str
    crs: str
    attribution: str


SOURCES: dict[str, LandUseSource] = {
    "NW": LandUseSource("https://www.wfs.nrw.de/geobasis/wfs_nw_alkis_vereinfacht",
                        "EPSG:25832", "© GeoBasis-DE / NRW, dl-de/zero-2-0"),
    "NI": LandUseSource("https://opendata.lgln.niedersachsen.de/doorman/noauth/alkis_wfs_einfach",
                        "EPSG:25832", "© LGLN, CC BY 4.0"),
    "BB": LandUseSource("https://isk.geobasis-bb.de/ows/alkis_vereinf_wfs",
                        "EPSG:25832", "© GeoBasis-DE/LGB, dl-de/by-2-0"),
    "MV": LandUseSource("https://www.geodaten-mv.de/dienste/alkis_wfs_einfach",
                        "EPSG:25833", "© GeoBasis-DE/M-V"),     # only serves UTM 33
    "TH": LandUseSource("https://www.geoproxy.geoportal-th.de/geoproxy/services/adv_alkis_v2_wfs",
                        "EPSG:25832", "© GDI-Th, CC BY 4.0"),
    "SN": LandUseSource("https://geodienste.sachsen.de/aaa/public_alkis/vereinf/wfs",
                        "EPSG:25832", "© GeoSN"),               # nutzart only, no bez
}

# ALKIS detail (bez) under nutzart "Landwirtschaft" → land-use code.
# Special crops (orchards, vineyards, nurseries, gardens) are not
# realistic PV sites and stay excluded.
_FARMLAND = {
    "Ackerland": "211",
    "Grünland": "231",
    "Brachland": "ALK_BRACHE",
}
_OTHER_SUITABLE = {
    "Tagebau, Grube, Steinbruch": "131",
    "Bergbaubetrieb": "131",
    "Halde": "132",
}


def _empty_landuse() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame({"oid": [], "nutzart": [], "bez": [], "landuse_code": []},
                            geometry=[], crs=METRIC_CRS)


def classify(nutzart, bez) -> str | None:
    """Land-use code for an ALKIS object, or None if unsuitable for PV."""
    nutzart = nutzart if isinstance(nutzart, str) else None
    bez = bez if isinstance(bez, str) and bez.strip() else None

    if nutzart == "Landwirtschaft":
        if bez is None:
            return "ALK_LW"
        return _FARMLAND.get(bez)
    if nutzart in _OTHER_SUITABLE:
        return _OTHER_SUITABLE[nutzart]
    if nutzart == "Unland/Vegetationslose Fläche" and bez is None:
        return "ALK_UNLAND"
    return None


@dataclass
class LandUseResult:
    candidate: gpd.GeoDataFrame     # suitable ALKIS land: landuse_code, geometry (3035)
    covered: object                 # part of the search area served by ALKIS (shapely)
    states: list[str]               # states whose ALKIS data was used
    attribution: list[str]


class AlkisLandUse:
    def __init__(self) -> None:
        self._cache: dict[tuple, gpd.GeoDataFrame] = {}
        self._lock = threading.Lock()
        self._client = httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT})

    def _fetch_tile(self, state: str, tx: int, ty: int) -> gpd.GeoDataFrame:
        key = (state, tx, ty)
        with self._lock:
            if key in self._cache:
                return self._cache[key]

        src = SOURCES[state]
        epsg = src.crs.split(":")[1]
        x0, y0 = tx * TILE_M, ty * TILE_M
        params = {
            "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
            "TYPENAMES": "ave:Nutzung",
            "BBOX": f"{x0},{y0},{x0 + TILE_M},{y0 + TILE_M},urn:ogc:def:crs:EPSG::{epsg}",
            "SRSNAME": f"urn:ogc:def:crs:EPSG::{epsg}",
        }
        # State servers drop connections now and then under parallel load;
        # a short retry avoids falling back to the much coarser CORINE data.
        for attempt in range(RETRIES + 1):
            try:
                resp = self._client.get(src.url, params=params)
                if resp.status_code < 500:
                    break
            except httpx.TransportError:
                if attempt == RETRIES:
                    raise
            time.sleep(RETRY_PAUSE_S * (attempt + 1))
        resp.raise_for_status()
        if b"ExceptionReport" in resp.content[:500]:
            raise RuntimeError(resp.text[:300])

        try:
            raw = _read_gml(resp.content)
        except Exception:                     # an empty FeatureCollection is not readable GML
            raw = gpd.GeoDataFrame()
        if raw.empty or "nutzart" not in raw:
            gdf = _empty_landuse()            # e.g. tile outside the state's territory
        else:
            if raw.crs is None or raw.crs.to_epsg() != int(epsg):
                raw = raw.set_crs(src.crs, allow_override=True)
            bez = raw["bez"] if "bez" in raw else pd.Series([None] * len(raw), index=raw.index)
            codes = [classify(n, b) for n, b in zip(raw["nutzart"], bez)]
            # Objects crossing a tile edge come back from both tiles — keep the id to dedupe.
            # Unsuitable objects are kept too: they explain why a Flurstück is excluded.
            ids = raw["oid"] if "oid" in raw else raw["gml_id"]
            gdf = gpd.GeoDataFrame(
                {"oid": ids, "nutzart": raw["nutzart"], "bez": bez, "landuse_code": codes},
                geometry=raw.geometry, crs=raw.crs,
            ).to_crs(METRIC_CRS)

        with self._lock:
            if len(self._cache) >= CACHE_MAX_TILES:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = gdf
        return gdf

    def objects(self, search_geom):
        """
        All ALKIS land-use objects inside `search_geom` (EPSG:3035) plus the
        covered area and the states used.  None if no state publishes them.
        """
        if OFFLINE or cadastre.laender is None:
            return None

        laender = cadastre.laender
        states = [s for s in cadastre.states_for(search_geom) if s in SOURCES]
        if not states:
            return None

        jobs = []
        for state in states:
            territory = laender.loc[laender["state"] == state, "geometry"].iloc[0]
            area = gpd.GeoSeries([search_geom.intersection(territory)], crs=METRIC_CRS) \
                .to_crs(SOURCES[state].crs).iloc[0]
            b = area.bounds
            for tx in range(math.floor(b[0] / TILE_M), math.floor(b[2] / TILE_M) + 1):
                for ty in range(math.floor(b[1] / TILE_M), math.floor(b[3] / TILE_M) + 1):
                    tile = box(tx * TILE_M, ty * TILE_M, (tx + 1) * TILE_M, (ty + 1) * TILE_M)
                    if tile.intersects(area):          # skip corner tiles outside the circle
                        jobs.append((state, tx, ty))

        parts, failed = [], set()
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(jobs))) as pool:
            futures = {job: pool.submit(self._fetch_tile, *job) for job in jobs}
            for (state, *_), future in futures.items():
                try:
                    parts.append(future.result())
                except Exception as exc:     # a failing state falls back to CORINE
                    logger.warning("ALKIS land use %s failed: %s", state, exc)
                    failed.add(state)

        used = [s for s in states if s not in failed]
        if not used:
            return None

        covered = pd.concat(
            [laender.loc[laender["state"] == s, "geometry"] for s in used]
        ).union_all().intersection(search_geom)

        land = pd.concat(parts, ignore_index=True) if parts else _empty_landuse()
        land = gpd.GeoDataFrame(land, geometry="geometry", crs=METRIC_CRS).drop_duplicates("oid")
        if not land.empty:
            land = gpd.clip(land, covered, keep_geom_type=True)
            land = land[~land.geometry.is_empty]

        return land, covered, used

    def candidate_land(self, search_geom) -> LandUseResult | None:
        """Suitable land inside `search_geom` from ALKIS, or None (see objects)."""
        found = self.objects(search_geom)
        if found is None:
            return None
        land, covered, used = found
        land = land[land["landuse_code"].notna()]
        return LandUseResult(
            candidate=land[["landuse_code", "geometry"]],
            covered=covered,
            states=used,
            attribution=[SOURCES[s].attribution for s in used],
        )

    def composition(self, geom, top: int = 3) -> list[tuple[str, float]] | None:
        """
        Main actual uses of `geom` as [(label, share 0–1)], largest first —
        e.g. [("Wald", 0.64), ("Gehölz", 0.2)].  None if not covered by ALKIS.
        """
        found = self.objects(geom)
        if found is None:
            return None
        land, covered, _ = found
        if land.empty or covered.area < 0.5 * geom.area:
            return None
        labels = [b if isinstance(b, str) and b.strip() else n for n, b in zip(land["nutzart"], land["bez"])]
        shares = pd.Series(land.geometry.intersection(geom).area.values, index=labels).groupby(level=0).sum()
        shares = (shares / geom.area).sort_values(ascending=False)
        return [(label, float(share)) for label, share in shares.head(top).items() if share >= 0.05]


def state_names(states) -> str:
    return ", ".join(STATE_NAMES.get(s, s) for s in states)


# Module-level singleton
alkis_landuse = AlkisLandUse()
