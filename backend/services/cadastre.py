"""
Cadastral parcels (Flurstücke) from the German states' open WFS services.

Since the EU High-Value-Datasets regulation (2024) the states publish
ALKIS parcels as open data.  Most use the INSPIRE "CadastralParcel"
model; Saxony and Thuringia serve the AdV "ALKIS vereinfacht" schema and
Berlin its own.  This module routes a
bounding box to the right state service(s) using the state boundaries
(data/vector/laender.gpkg, scripts/download_admin.py), and normalises the
result to:

    fsk           20-character Flurstückskennzeichen (official parcel id)
    state         two-letter state code (NW, NI, …)
    gemarkung_nr  6-digit key: state + Gemarkung number
    gemarkung     Gemarkung name if known (else None)
    flur          Flur number (None where the state has no Flur)
    number        Flurstücksnummer as written, e.g. "34" or "420/1"
    area_ha       official area (ALKIS), falls back to geometric area
    geometry      EPSG:3035

States without an open WFS (Bayern, Hessen, Rheinland-Pfalz, Bremen) are
reported as "unavailable" so the UI can say so.

FSK layout (ALKIS): LL GGGG FFF ZZZZZ NNNN __
                    land, Gemarkung, Flur, Zähler, Nenner, Folge
"""

from __future__ import annotations

import logging
import re
import tempfile
import threading
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd
from shapely.geometry import Point, box

from services.external_apis import OFFLINE, USER_AGENT
from services.geo_data import METRIC_CRS, VECTOR_DIR

logger = logging.getLogger(__name__)

LAENDER_FILE = VECTOR_DIR / "laender.gpkg"
SERVICE_CRS = "EPSG:25832"          # all services accept UTM 32N
TIMEOUT_S = 30.0
MAX_BBOX_KM2 = 16.0                 # cadastral requests are limited to ~4 × 4 km
CACHE_MAX = 300                     # cached bbox responses (in memory)
SNAP_M = 250                        # bbox snapping so nearby requests share the cache


@dataclass(frozen=True)
class Source:
    url: str
    typename: str
    schema: str          # inspire | ave (AdV "ALKIS vereinfacht") | be
    attribution: str


SOURCES: dict[str, Source] = {
    "NW": Source("https://www.wfs.nrw.de/geobasis/wfs_nw_inspire-flurstuecke_alkis",
                 "cp:CadastralParcel", "inspire", "© GeoBasis-DE / NRW, dl-de/zero-2-0"),
    "NI": Source("https://www.inspire.niedersachsen.de/doorman/noauth/alkis-dls-cp",
                 "cp:CadastralParcel", "inspire", "© LGLN, CC BY 4.0"),
    "BB": Source("https://inspire.brandenburg.de/services/cp_alkis_wfs",
                 "cp:CadastralParcel", "inspire", "© GeoBasis-DE/LGB, dl-de/by-2-0"),
    "ST": Source("https://geodatenportal.sachsen-anhalt.de/ows_INSPIRE_LVermGeo_ALKIS_CP_WFS",
                 "cp:CadastralParcel", "inspire", "© GeoBasis-DE / LVermGeo ST, dl-de/by-2-0"),
    "SH": Source("https://service.gdi-sh.de/SH_INSPIREDOWNLOAD_AI_CP_ALKIS",
                 "cp:CadastralParcel", "inspire", "© GeoBasis-DE/LVermGeo SH, CC BY 4.0"),
    "MV": Source("https://www.geodaten-mv.de/dienste/inspire_cp_alkis_download",
                 "cp:CadastralParcel", "inspire", "© GeoBasis-DE/M-V"),
    "SL": Source("https://geoportal.saarland.de/gdi-sl/inspirewfs_Flurstuecke_Grundstuecke_ALKIS",
                 "cp:CadastralParcel", "inspire", "© GeoBasis DE/LVGL-SL, dl-de/by-2-0"),
    "HH": Source("https://geodienste.hamburg.de/HH_WFS_INSPIRE_Flurstuecke",
                 "cp:CadastralParcel", "inspire", "© Freie und Hansestadt Hamburg, LGV, dl-de/by-2-0"),
    "BW": Source("https://owsproxy.lgl-bw.de/owsproxy/wfs/WFS_INSP_BW_Flst_ALKIS",
                 "cp:CadastralParcel", "inspire", "© LGL BW, dl-de/by-2-0"),
    "SN": Source("https://geodienste.sachsen.de/aaa/public_alkis/vereinf/wfs",
                 "ave:Flurstueck", "ave", "© GeoSN"),
    "TH": Source("https://www.geoproxy.geoportal-th.de/geoproxy/services/adv_alkis_v2_wfs",
                 "ave:Flurstueck", "ave", "© GDI-Th, CC BY 4.0"),
    "BE": Source("https://gdi.berlin.de/services/wfs/alkis_flurstuecke",
                 "alkis_flurstuecke:flurstuecke", "be", "© Geoportal Berlin, dl-de/zero-2-0"),
}

STATE_NAMES = {
    "SH": "Schleswig-Holstein", "HH": "Hamburg", "NI": "Niedersachsen", "HB": "Bremen",
    "NW": "Nordrhein-Westfalen", "HE": "Hessen", "RP": "Rheinland-Pfalz",
    "BW": "Baden-Württemberg", "BY": "Bayern", "SL": "Saarland", "BE": "Berlin",
    "BB": "Brandenburg", "MV": "Mecklenburg-Vorpommern", "SN": "Sachsen",
    "ST": "Sachsen-Anhalt", "TH": "Thüringen",
}

_COLUMNS = ["fsk", "state", "gemarkung_nr", "gemarkung", "flur", "number", "area_ha", "geometry"]


# ---------------------------------------------------------------------------
# Kennzeichen parsing
# ---------------------------------------------------------------------------
def _digits(text: str) -> int | None:
    text = (text or "").strip("_ ")
    return int(text) if text.isdigit() else None


def parse_fsk(fsk: str) -> dict:
    """Split a 20-character ALKIS Flurstückskennzeichen into its parts."""
    fsk = (fsk or "").ljust(20, "_")
    zaehler = _digits(fsk[9:14])
    nenner = _digits(fsk[14:18])
    number = None
    if zaehler is not None:
        number = f"{zaehler}/{nenner}" if nenner else str(zaehler)
    return {
        "gemarkung_nr": fsk[0:6] if fsk[2:6].strip("_") else None,
        "flur": _digits(fsk[6:9]) or None,     # "000" = state without Flur (BW, HH)
        "number": number,
    }


# ---------------------------------------------------------------------------
# Service access
# ---------------------------------------------------------------------------
def _read_gml(content: bytes) -> gpd.GeoDataFrame:
    with tempfile.NamedTemporaryFile(suffix=".gml") as tmp:
        tmp.write(content)
        tmp.flush()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")      # duplicate "identifier" fields in INSPIRE GML
            gdf = gpd.read_file(tmp.name)
    if gdf.crs is None:
        gdf = gdf.set_crs(SERVICE_CRS)
    return gdf


def _normalise(gdf: gpd.GeoDataFrame, state: str, schema: str) -> gpd.GeoDataFrame:
    """Map the state's schema onto the common columns."""
    if gdf.empty:
        return gpd.GeoDataFrame(columns=_COLUMNS, geometry="geometry", crs=METRIC_CRS)

    if schema == "inspire":
        fsk = gdf["nationalCadastralReference"].astype(str)
        area = pd.to_numeric(gdf.get("areaValue"), errors="coerce")
        gemarkung = pd.Series(None, index=gdf.index, dtype=object)
    elif schema == "ave":
        fsk = gdf["flstkennz"].astype(str)
        area = pd.to_numeric(gdf.get("flaeche"), errors="coerce")
        gemarkung = gdf["gemarkung"]
    elif schema == "be":
        fsk = gdf["fsko"].astype(str)
        area = pd.to_numeric(gdf.get("afl"), errors="coerce")
        gemarkung = gdf["namgmk"]
    else:
        raise ValueError(schema)

    parts = pd.DataFrame([parse_fsk(v) for v in fsk], index=gdf.index)
    out = gpd.GeoDataFrame({
        "fsk": fsk.str.rstrip("_"),
        "state": state,
        "gemarkung_nr": parts["gemarkung_nr"],
        "gemarkung": gemarkung,
        "flur": parts["flur"],
        "number": parts["number"],
        "area_m2": area,
    }, geometry=gdf.geometry, crs=gdf.crs).to_crs(METRIC_CRS)

    geom_area = out.area
    out["area_ha"] = (out["area_m2"].fillna(geom_area) / 1e4).round(2)
    out["gemarkung"] = out["gemarkung"].where(out["gemarkung"].notna(), None)
    out["flur"] = out["flur"].astype(object).where(out["flur"].notna(), None)
    return out[_COLUMNS]


class Cadastre:
    def __init__(self, laender_file: Path = LAENDER_FILE) -> None:
        self._laender: gpd.GeoDataFrame | None = None
        self._laender_file = laender_file
        self._cache: dict[tuple, gpd.GeoDataFrame] = {}
        self._gemarkung_names: dict[str, str] = {}
        self._lock = threading.Lock()
        self._client = httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT})

    # ── States ───────────────────────────────────────────────────
    @property
    def laender(self) -> gpd.GeoDataFrame | None:
        if self._laender is None and self._laender_file.exists():
            self._laender = gpd.read_file(self._laender_file).to_crs(METRIC_CRS)
        return self._laender

    @property
    def available(self) -> bool:
        return self.laender is not None and not OFFLINE

    def states_for(self, geom) -> list[str]:
        """State codes whose territory intersects `geom` (EPSG:3035)."""
        if self.laender is None:
            return []
        hits = self.laender[self.laender.intersects(geom)]
        return sorted(hits["state"])

    # ── Fetching ─────────────────────────────────────────────────
    def _get_feature(self, source: Source, typename: str, bounds_25832: tuple) -> bytes:
        xmin, ymin, xmax, ymax = bounds_25832
        resp = self._client.get(source.url, params={
            "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
            "TYPENAMES": typename,
            "BBOX": f"{xmin},{ymin},{xmax},{ymax},urn:ogc:def:crs:EPSG::25832",
            "SRSNAME": "urn:ogc:def:crs:EPSG::25832",
        })
        resp.raise_for_status()
        if b"ExceptionReport" in resp.content[:500]:
            raise RuntimeError(resp.text[:300])
        return resp.content

    def _fetch_state(self, state: str, bounds_25832: tuple) -> gpd.GeoDataFrame:
        key = (state, bounds_25832)
        with self._lock:
            if key in self._cache:
                return self._cache[key]

        source = SOURCES[state]
        gdf = _normalise(_read_gml(self._get_feature(source, source.typename, bounds_25832)),
                         state, source.schema)

        with self._lock:
            if len(self._cache) >= CACHE_MAX:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = gdf
        return gdf

    def parcels_in_bbox(self, bounds_3035: tuple) -> tuple[gpd.GeoDataFrame, dict[str, str]]:
        """
        All Flurstücke intersecting the bbox, plus a coverage report
        {state: "ok" | "unavailable" | "error"}.
        """
        empty = gpd.GeoDataFrame(columns=_COLUMNS, geometry="geometry", crs=METRIC_CRS)
        if not self.available:
            return empty, {}

        area = box(*bounds_3035)
        states = self.states_for(area)
        coverage = {s: ("ok" if s in SOURCES else "unavailable") for s in states}
        wanted = [s for s in states if s in SOURCES]
        if not wanted:
            return empty, coverage

        # Snap outwards in the service CRS so neighbouring requests share the cache
        b = gpd.GeoSeries([area], crs=METRIC_CRS).to_crs(SERVICE_CRS).total_bounds
        snapped = (
            SNAP_M * (b[0] // SNAP_M), SNAP_M * (b[1] // SNAP_M),
            SNAP_M * (b[2] // SNAP_M + 1), SNAP_M * (b[3] // SNAP_M + 1),
        )

        parts = []
        with ThreadPoolExecutor(max_workers=len(wanted)) as pool:
            futures = {s: pool.submit(self._fetch_state, s, snapped) for s in wanted}
            for state, future in futures.items():
                try:
                    parts.append(future.result())
                except Exception as exc:          # one slow/broken state must not break the map
                    logger.warning("Cadastre %s failed: %s", state, exc)
                    coverage[state] = "error"

        if not parts:
            return empty, coverage
        gdf = pd.concat(parts, ignore_index=True)
        gdf = gdf[gdf.intersects(area)].drop_duplicates("fsk")
        return gpd.GeoDataFrame(gdf, geometry="geometry", crs=METRIC_CRS), coverage

    def parcel_at(self, lat: float, lng: float) -> tuple[dict | None, str | None]:
        """
        The Flurstück containing (lat, lng) as a dict with a 3035 geometry,
        plus the state code.  (None, state) if the state has no service.
        """
        point = gpd.GeoSeries([Point(lng, lat)], crs="EPSG:4326").to_crs(METRIC_CRS).iloc[0]
        states = self.states_for(point)
        state = states[0] if states else None
        if state not in SOURCES:
            return None, state

        x, y = point.x, point.y
        gdf, _ = self.parcels_in_bbox((x - 150, y - 150, x + 150, y + 150))
        hit = gdf[gdf.contains(point)]
        if hit.empty:
            return None, state
        parcel = hit.iloc[0].to_dict()
        if not parcel.get("gemarkung") and parcel.get("gemarkung_nr"):
            parcel["gemarkung"] = self.gemarkung_name(state, parcel["gemarkung_nr"], point)
        return parcel, state

    def gemarkung_name(self, state: str, gemarkung_nr: str, point) -> str | None:
        """Gemarkung name from the INSPIRE CadastralZoning layer (cached)."""
        if gemarkung_nr in self._gemarkung_names:
            return self._gemarkung_names[gemarkung_nr]
        source = SOURCES.get(state)
        if source is None or source.schema != "inspire":
            return None

        p = gpd.GeoSeries([point], crs=METRIC_CRS).to_crs(SERVICE_CRS).iloc[0]
        try:
            xml = self._get_feature(source, "cp:CadastralZoning",
                                    (p.x - 5, p.y - 5, p.x + 5, p.y + 5)).decode("utf-8", "replace")
        except Exception as exc:
            logger.warning("Gemarkung lookup %s failed: %s", gemarkung_nr, exc)
            return None

        # One <cp:CadastralZoning> per level (Land, Gemarkung, Flur): pair ref ↔ name
        # Namespace prefixes differ between states (cp:/gn: or none at all)
        for block in re.split(r"<(?:\w+:)?CadastralZoning\b", xml)[1:]:
            ref = re.search(r"nationalCadastalZoningReference>\s*([^<\s]+)", block)
            name = re.search(r"<(?:\w+:)?text>([^<]+)</(?:\w+:)?text>", block)
            if ref and name and len(ref.group(1)) == 6:
                self._gemarkung_names[ref.group(1)] = name.group(1).strip()
        return self._gemarkung_names.get(gemarkung_nr)


def attributions(states) -> list[str]:
    return [SOURCES[s].attribution for s in states if s in SOURCES]


# Module-level singleton
cadastre = Cadastre()
