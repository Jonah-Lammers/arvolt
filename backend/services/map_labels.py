"""
Service: Map labels over the aerial image

basemap.de (BKG, CC BY 4.0) publishes Germany's official vector base map
with a MapLibre style.  For a "hybrid" satellite map only its names are
needed — places, streets, road numbers, waters — restyled as white text
with a dark halo so they stay readable on the photo.

The filtered style is built once from the official style and cached; the
browser then loads vector tiles, fonts and road-number icons from
basemap.de directly.
"""

from __future__ import annotations

import copy
import threading

import httpx

from services.external_apis import USER_AGENT

STYLE_URL = "https://sgx.geodatenzentrum.de/gdz_basemapde_vektor/styles/bm_web_top.json"
SOURCE = "smarttiles_de"
MIN_ZOOM = 12                     # below that the frontend shows the basemap.de raster map, labels included

_SOURCE_LAYERS = {"Name_Punkt", "Verkehrslinie", "Gewaesserlinie", "Gewaesserflaeche"}
_SKIP = ("Hoehen", "Wald", "Gebaeude", "Fusswege", "Hauptwirtschaftsweg", "Stationierung", "Durchlass", "Landschaft", "Staat")

TEXT_PAINT = {
    "text-color": "#FFFFFF",
    "text-halo-color": "rgba(20, 30, 24, 0.85)",
    "text-halo-width": 1.6,
    "text-halo-blur": 0.4,
}
ATTRIBUTION = "Beschriftung &copy; basemap.de / BKG, CC BY 4.0"

_cache: dict | None = None
_lock = threading.Lock()


def _keep(layer: dict) -> bool:
    return (layer.get("type") == "symbol"
            and layer.get("source") == SOURCE
            and layer.get("source-layer") in _SOURCE_LAYERS
            and layer["id"].startswith(("Name_", "Nummer_"))
            and not any(word in layer["id"] for word in _SKIP))


def filter_style(style: dict) -> dict:
    """Labels-only copy of a basemap.de style."""
    layers = []
    for layer in style["layers"]:
        if not _keep(layer):
            continue
        layer = copy.deepcopy(layer)
        layer["minzoom"] = max(layer.get("minzoom", 0), MIN_ZOOM)
        # Road numbers sit on coloured shields (icons) and keep their colours
        if "icon-image" not in layer.get("layout", {}):
            layer["paint"] = {**layer.get("paint", {}), **TEXT_PAINT}
        layers.append(layer)
    return {
        "version": 8,
        "name": "SolarCheck Beschriftung (basemap.de)",
        "glyphs": style["glyphs"],
        "sprite": style["sprite"],
        "sources": {SOURCE: {**style["sources"][SOURCE], "attribution": ATTRIBUTION}},
        "layers": layers,
    }


def labels_style() -> dict:
    global _cache
    with _lock:
        if _cache is None:
            resp = httpx.get(STYLE_URL, timeout=30, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            _cache = filter_style(resp.json())
        return _cache
