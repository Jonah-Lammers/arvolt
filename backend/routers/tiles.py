"""
Router: Map tiles
Prefix: /api/tiles

Aerial imagery: the states' open orthophotos (zoom ≥ 12) over the
Sentinel-2 cloudless mosaic (services/aerial.py), and the label style for
it (services/map_labels.py).
"""

import json

from fastapi import APIRouter, HTTPException, Response

from services.aerial import MAX_ZOOM, MIN_ZOOM, OFFLINE, SentinelTiles, aerial, sentinel
from services.map_labels import labels_style

router = APIRouter(prefix="/api/tiles", tags=["tiles"])

CACHE_HEADER = "public, max-age=2592000"     # 30 days — orthophotos change every 1–3 years


@router.get("/luftbild/{z}/{x}/{y}.webp")
def luftbild(z: int, x: int, y: int):
    if not MIN_ZOOM <= z <= MAX_ZOOM or not (0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise HTTPException(404, "Tile out of range")
    if not aerial.available:
        raise HTTPException(503, "Aerial imagery unavailable (offline or state boundaries missing)")
    try:
        data = aerial.tile(z, x, y)
    except Exception as exc:                 # a state service is down — Sentinel shows through
        raise HTTPException(502, f"Orthophoto service failed: {exc}") from exc
    if data is None:
        # Outside Germany: empty, but cacheable, so the browser doesn't ask again
        return Response(status_code=204, headers={"Cache-Control": CACHE_HEADER})
    return Response(data, media_type="image/webp", headers={"Cache-Control": CACHE_HEADER})


@router.get("/sentinel/{z}/{x}/{y}.jpg")
def sentinel_tile(z: int, x: int, y: int):
    if not 0 <= z <= SentinelTiles.MAX_ZOOM or not (0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise HTTPException(404, "Tile out of range")
    if OFFLINE:
        raise HTTPException(503, "Offline")
    try:
        data = sentinel.tile(z, x, y)
    except Exception as exc:
        raise HTTPException(502, f"Sentinel tile failed: {exc}") from exc
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": CACHE_HEADER})


@router.get("/beschriftung.json")
def beschriftung():
    """MapLibre style with only the labels of the basemap.de vector map."""
    try:
        style = labels_style()
    except Exception as exc:
        raise HTTPException(502, f"basemap.de style unavailable: {exc}") from exc
    return Response(content=json.dumps(style), media_type="application/json",
                    headers={"Cache-Control": "public, max-age=86400"})
