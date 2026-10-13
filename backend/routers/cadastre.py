"""
Router: Cadastral parcels (Flurstücke)
Prefix: /api/cadastre

- GET  /parcels  Flurstück outlines for the current map view (zoomed in)
- POST /assess   suitability + lease estimate for the Flurstück(e) at one or more points
"""

import json

import geopandas as gpd
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from shapely.geometry import box

from services.cadastre import MAX_BBOX_KM2, STATE_NAMES, attributions, cadastre
from services.flurstueck_service import MAX_PARCELS, assess_flurstuecke
from services.geo_data import METRIC_CRS

router = APIRouter(prefix="/api/cadastre", tags=["cadastre"])


@router.get("/parcels")
def parcels(
    west: float = Query(..., ge=-180, le=180),
    south: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-180, le=180),
    north: float = Query(..., ge=-90, le=90),
):
    """Flurstück outlines (GeoJSON, WGS84) for a map view of at most ~16 km²."""
    view = gpd.GeoSeries([box(west, south, east, north)], crs="EPSG:4326").to_crs(METRIC_CRS)
    if view.area.iloc[0] / 1e6 > MAX_BBOX_KM2:
        raise HTTPException(status_code=400, detail="Bitte weiter hineinzoomen.")

    gdf, coverage = cadastre.parcels_in_bbox(tuple(view.total_bounds))
    unavailable = [STATE_NAMES[s] for s, c in coverage.items() if c != "ok"]

    features = None
    if not gdf.empty:
        export = gdf[["fsk", "flur", "number", "area_ha", "geometry"]].copy()
        export["geometry"] = export.geometry.simplify(0.5, preserve_topology=True)
        features = json.loads(export.to_crs("EPSG:4326").to_json(drop_id=True))["features"]

    return {
        "type": "FeatureCollection",
        "features": features or [],
        "unavailable_states": unavailable,
        "attribution": attributions(s for s, c in coverage.items() if c == "ok"),
    }


class Point(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)


class AssessRequest(BaseModel):
    """One point (lat/lng) or several (points) — one per selected Flurstück."""
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    points: list[Point] | None = Field(default=None, max_length=MAX_PARCELS)


@router.post("/assess")
def assess(req: AssessRequest):
    """Suitability, lease estimate and facts for the selected Flurstück(e)."""
    points = [(p.lat, p.lng) for p in req.points or []]
    if req.lat is not None and req.lng is not None:
        points.insert(0, (req.lat, req.lng))
    if not points:
        raise HTTPException(status_code=422, detail="Bitte ein Flurstück wählen.")
    return assess_flurstuecke(points)
