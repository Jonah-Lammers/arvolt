"""
Service: Aerial imagery from the states' open orthophotos (DOP)

Germany has no open nationwide orthophoto service, but every state
publishes its digital orthophotos (mostly 20 cm) through an open WMS —
orthoimagery is an EU "high-value dataset".  This module serves them as
one slippy-map tile layer:

    /api/tiles/luftbild/{z}/{x}/{y}.webp   (Web Mercator, 256 px)

For each tile the states it touches are looked up (BKG VG2500
boundaries).  A tile inside one state is that state's WMS image; a tile
on a state border is composited from all touching states.  The
boundaries are generalised, so pixels are taken from the state they lie
in when that state has data there, otherwise from any neighbour that
has — services paint areas outside their territory white or black.
Pixels no service covers stay transparent (the base map shows through).

Tiles are cached on disk (data/tiles/luftbild) — orthophotos change
once every 1–3 years.  Below MIN_ZOOM the frontend shows the basemap.de
map instead: several services render nothing at small scales.
"""

from __future__ import annotations

import io
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import httpx
import numpy as np
from PIL import Image
from rasterio.features import geometry_mask
from rasterio.transform import from_bounds
from shapely import STRtree
from shapely.geometry import box

from services.cadastre import cadastre
from services.external_apis import OFFLINE, USER_AGENT

MIN_ZOOM = 12
MAX_ZOOM = 20
TILE_PX = 256
TIMEOUT_S = 30
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "tiles" / "luftbild"
WEB_MERCATOR_HALF = 20037508.342789244
NODATA_LOW, NODATA_HIGH = 4, 250      # near-black / near-white = no imagery
NODATA_MIN_SHARE = 0.05
BORDER_BUFFER_M = 2_000               # tiles this close to a state get its image too


@dataclass(frozen=True)
class DopSource:
    url: str
    layer: str
    attribution: str


# All verified in October 2026: open licence, WMS 1.3.0, EPSG:3857, JPEG
SOURCES: dict[str, DopSource] = {
    "BB": DopSource("https://isk.geobasis-bb.de/mapproxy/dop20c/service/wms", "bebb_dop20c",
                    "© GeoBasis-DE/LGB, dl-de/by-2-0"),
    "BE": DopSource("https://gdi.berlin.de/services/wms/truedop_2024", "truedop_2024",
                    "© Geoportal Berlin, dl-de/zero-2-0"),
    "BW": DopSource("https://owsproxy.lgl-bw.de/owsproxy/ows/WMS_INSP_BW_Orthofoto_DOP20", "OI.OrthoimageCoverage",
                    "© LGL-BW, dl-de/by-2-0"),
    "BY": DopSource("https://geoservices.bayern.de/od/wms/dop/v1/dop20", "by_dop20c",
                    "© Bayerische Vermessungsverwaltung, CC BY 4.0"),
    "HB": DopSource("https://geodienste.bremen.de/wms_dop20_2023", "DOP20_2023_HB,DOP20_2023_BHV",
                    "© Landesamt GeoInformation Bremen, CC BY 4.0"),
    "HE": DopSource("https://www.gds-srv.hessen.de/cgi-bin/lika-services/ogc-free-images.ows", "he_dop_rgb",
                    "© HVBG, dl-de/zero-2-0"),
    "HH": DopSource("https://geodienste.hamburg.de/wms_dop_zeitreihe_belaubt", "dop_zeitreihe_belaubt",
                    "© FHH, LGV, dl-de/by-2-0"),
    "MV": DopSource("https://www.geodaten-mv.de/dienste/adv_dop", "mv_dop",
                    "© GeoBasis-DE/M-V"),
    "NI": DopSource("https://opendata.lgln.niedersachsen.de/doorman/noauth/dop_wms", "ni_dop20",
                    "© LGLN, CC BY 4.0"),
    "NW": DopSource("https://www.wms.nrw.de/geobasis/wms_nw_dop", "nw_dop_rgb",
                    "© GeoBasis-DE / NRW, dl-de/zero-2-0"),
    "RP": DopSource("https://geo4.service24.rlp.de/wms/rp_dop20.fcgi", "rp_dop20",
                    "© GeoBasis-DE / LVermGeoRP, dl-de/by-2-0"),
    "SH": DopSource("https://service.gdi-sh.de/WMS_SH_DOP20col_OpenGBD", "sh_dop20_rgb",
                    "© GeoBasis-DE/LVermGeo SH, CC BY 4.0"),
    "SL": DopSource("https://geoportal.saarland.de/freewms/dop2023", "sl_dop20_rgb",
                    "© GeoBasis DE/LVGL-SL, dl-de/by-2-0"),
    "SN": DopSource("https://geodienste.sachsen.de/wms_geosn_dop-rgb/guest", "sn_dop_020",
                    "© GeoSN, dl-de/by-2-0"),
    "ST": DopSource("https://www.geodatenportal.sachsen-anhalt.de/wss/service/ST_LVermGeo_DOP_WMS_OpenData/guest",
                    "lsa_lvermgeo_dop20_2", "© GeoBasis-DE / LVermGeo ST, dl-de/by-2-0"),
    "TH": DopSource("https://www.geoproxy.geoportal-th.de/geoproxy/services/DOP", "th_dop",
                    "© GDI-Th, CC BY 4.0"),
}


def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """Web Mercator bounds (minx, miny, maxx, maxy) of an XYZ tile."""
    size = 2 * WEB_MERCATOR_HALF / (2 ** z)
    minx = -WEB_MERCATOR_HALF + x * size
    maxy = WEB_MERCATOR_HALF - y * size
    return minx, maxy - size, minx + size, maxy


class AerialTiles:
    def __init__(self) -> None:
        self._client = httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT},
                                    follow_redirects=True)
        self._index: tuple[STRtree, list[str], list] | None = None
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=8)

    @property
    def available(self) -> bool:
        return cadastre.laender is not None and not OFFLINE

    def _states(self) -> tuple[STRtree, list[str], list]:
        """State boundaries in Web Mercator + spatial index (built once)."""
        with self._lock:
            if self._index is None:
                laender = cadastre.laender.to_crs("EPSG:3857")
                geoms = list(laender.geometry)
                self._index = (STRtree(geoms), list(laender["state"]), geoms)
            return self._index

    def states_for_tile(self, bounds) -> list[str]:
        tree, names, geoms = self._states()
        tile = box(*bounds)
        hits = tree.query(tile.buffer(BORDER_BUFFER_M), predicate="intersects")
        # largest share of the tile first — it wins where boundaries are fuzzy
        hits = sorted(hits, key=lambda i: -geoms[i].intersection(tile).area)
        return [names[i] for i in hits if names[i] in SOURCES]

    def _fetch(self, state: str, bounds) -> Image.Image:
        src = SOURCES[state]
        resp = self._client.get(src.url, params={
            "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap",
            "LAYERS": src.layer, "STYLES": "", "CRS": "EPSG:3857",
            "BBOX": ",".join(f"{v:.3f}" for v in bounds),
            "WIDTH": TILE_PX, "HEIGHT": TILE_PX, "FORMAT": "image/jpeg",
        })
        resp.raise_for_status()
        if not resp.headers.get("content-type", "").startswith("image"):
            raise RuntimeError(f"{state}: {resp.text[:200]}")
        return Image.open(io.BytesIO(resp.content)).convert("RGB")

    def _compose(self, states: list[str], bounds) -> Image.Image | None:
        images = dict(zip(states, self._pool.map(lambda s: self._fetch(s, bounds), states)))
        tree, names, geoms = self._states()
        transform = from_bounds(*bounds, TILE_PX, TILE_PX)
        tile = box(*bounds)

        out = np.zeros((TILE_PX, TILE_PX, 4), dtype=np.uint8)
        filled = np.zeros((TILE_PX, TILE_PX), dtype=bool)
        valid = {}
        for state, img in images.items():
            rgb = np.asarray(img)
            nodata = (rgb.min(axis=2) >= NODATA_HIGH) | (rgb.max(axis=2) <= NODATA_LOW)
            # A few white/black pixels are roofs, greenhouses or shadows —
            # only a sizeable share means the service has no imagery there.
            if nodata.mean() < NODATA_MIN_SHARE:
                nodata[:] = False
            valid[state] = (rgb, ~nodata)

        # 1) each pixel from the state it lies in
        for state in states:
            geom = geoms[names.index(state)].intersection(tile)
            if geom.is_empty:
                continue
            inside = geometry_mask([geom], out_shape=(TILE_PX, TILE_PX), transform=transform, invert=True)
            rgb, ok = valid[state]
            take = inside & ok & ~filled
            out[take, :3] = rgb[take]
            filled |= take
        # 2) gaps along generalised boundaries: any state with imagery there
        for state in states:
            rgb, ok = valid[state]
            take = ok & ~filled
            out[take, :3] = rgb[take]
            filled |= take

        if not filled.any():
            return None
        out[filled, 3] = 255
        return Image.fromarray(out, "RGBA")

    def tile(self, z: int, x: int, y: int) -> bytes | None:
        """WebP bytes of tile z/x/y, or None if no state covers it."""
        path = CACHE_DIR / str(z) / str(x) / f"{y}.webp"
        if path.exists():
            return path.read_bytes()

        bounds = tile_bounds(z, x, y)
        states = self.states_for_tile(bounds)
        if not states:
            return None
        image = self._compose(states, bounds)
        if image is None:
            return None

        buf = io.BytesIO()
        image.save(buf, "WEBP", quality=82, method=4)
        data = buf.getvalue()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)                      # atomic: parallel requests never see half a file
        return data


def attribution(states) -> list[str]:
    return [SOURCES[s].attribution for s in states if s in SOURCES]


aerial = AerialTiles()
