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
MIN_ZOOM = 5                      # Germany view; layers keep their own, higher minzoom

_SOURCE_LAYERS = {"Name_Punkt", "Verkehrslinie", "Gewaesserlinie", "Gewaesserflaeche"}
_SKIP = ("Hoehen", "Wald", "Gebaeude", "Fusswege", "Hauptwirtschaftsweg", "Stationierung", "Durchlass",
         "Landschaft", "Staat", "Insel_unter_1", "Insel_1_bis",
         # zoomed out the borders are enough — state and country names crowd the map
         "Bundesland", "Landeshauptstadt")

# Boundary lines kept from basemap.de, restyled for the photo
BORDER_PAINT = {
    "Grenzen_Staatsgrenze": {              # same weight as the neighbours' borders
        "line-color": "rgba(255, 255, 255, 0.8)",
        "line-width": {"stops": [[5, 0.8], [10, 1.4], [16, 2]]},
    },
    "Grenzen_Landesgrenze": {
        "line-color": "rgba(255, 255, 255, 0.75)",
        "line-width": {"stops": [[5, 0.8], [10, 1.4], [16, 2]]},
        "line-dasharray": [4, 2],
    },
}

# Neighbouring countries (Natural Earth, public domain — scripts/download_naturalearth.py)
NEIGHBOURS_URL = "/data/europe-labels.geojson"
_CITY_LAYOUT = {"text-field": "{name}", "text-font": ["Roboto Bold"],
                "text-size": {"stops": [[4, 11], [8, 14], [12, 16]]}, "text-max-width": 8}
NEIGHBOUR_LAYERS = [
    {"id": "Nachbar_Grenzen", "type": "line", "source": "nachbarn",
     "filter": ["==", ["get", "kind"], "border"],
     "paint": BORDER_PAINT["Grenzen_Staatsgrenze"]},
    # capitals and the biggest cities first, smaller ones when zooming in (GL zoom)
    {"id": "Nachbar_Staedte_gross", "type": "symbol", "source": "nachbarn", "minzoom": 4.5,
     "filter": ["all", ["==", ["get", "kind"], "city"],
                ["any", ["==", ["get", "capital"], 1], ["<=", ["get", "rank"], 3]]],
     "layout": _CITY_LAYOUT, "paint": {}},
    {"id": "Nachbar_Staedte", "type": "symbol", "source": "nachbarn", "minzoom": 5.5,
     "filter": ["all", ["==", ["get", "kind"], "city"], ["!=", ["get", "capital"], 1], [">", ["get", "rank"], 3]],
     "layout": _CITY_LAYOUT, "paint": {}},
]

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
    """Labels-only copy of a basemap.de style, plus borders and neighbouring countries."""
    layers = []
    for layer in style["layers"]:
        if layer.get("id") in BORDER_PAINT:
            layers.append({**copy.deepcopy(layer), "paint": BORDER_PAINT[layer["id"]], "minzoom": 0})
            continue
        if not _keep(layer):
            continue
        layer = copy.deepcopy(layer)
        layer["minzoom"] = max(layer.get("minzoom", 0), MIN_ZOOM)
        # Road numbers sit on coloured shields (icons) and keep their colours
        if "icon-image" not in layer.get("layout", {}):
            layer["paint"] = {**layer.get("paint", {}), **TEXT_PAINT}
        layers.append(layer)

    neighbours = copy.deepcopy(NEIGHBOUR_LAYERS)
    for layer in neighbours[1:]:
        layer["paint"] = dict(TEXT_PAINT)
    # Borders first (under all text), neighbour cities with the other names
    borders = [l for l in layers if l["type"] == "line"]
    texts = [l for l in layers if l["type"] != "line"]
    return {
        "version": 8,
        "name": "SolarCheck Beschriftung (basemap.de)",
        "glyphs": style["glyphs"],
        "sprite": style["sprite"],
        "sources": {
            SOURCE: {**style["sources"][SOURCE], "attribution": ATTRIBUTION},
            "nachbarn": {"type": "geojson", "data": NEIGHBOURS_URL,
                         "attribution": "Grenzen/Orte Ausland: Natural Earth"},
        },
        "layers": [neighbours[0], *borders, *neighbours[1:], *texts],
    }


def labels_style() -> dict:
    global _cache
    with _lock:
        if _cache is None:
            resp = httpx.get(STYLE_URL, timeout=30, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            _cache = filter_style(resp.json())
        return _cache
