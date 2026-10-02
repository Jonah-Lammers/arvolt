"""
Service: Freiflächen-PV Suitability Analysis

Pipeline (all vector operations in EPSG:3035 — metric CRS)
──────────────────────────────────────────────────────────
Phase 1 — Hard exclusions (this file):
  0. Build search area from (lat, lng) + radius_km
  1. Clip suitable land-use classes to search area
  2. Subtract protected areas
  3. Dissolve + explode → drop parcels < 1 ha
  4. Placeholder scores for solar irradiation, slope, aspect
  5. Return metrics + GeoJSON of candidate parcels

Phase 2 — Raster scoring (future):
  Replace placeholders S1/S2/S3 with rasterstats zonal_stats
  against pvout.tif, slope.tif, aspect.tif.  The pipeline architecture
  and scoring interface are already in place for this.
"""

from __future__ import annotations

import json
import logging
import math

import geopandas as gpd
from shapely.geometry import Point
from shapely.ops import unary_union

from services.geo_data import geo, METRIC_CRS, SUITABLE_LANDUSE_CODES

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MIN_PARCEL_M2 = 10_000            # 1 ha — minimum viable Freiflächen-PV site
HIGH_THRESHOLD = 0.70
MEDIUM_THRESHOLD = 0.40

# Scoring weights (Phase 2 uses these with real raster values)
W_IRRADIATION = 0.35
W_SLOPE = 0.20
W_ASPECT = 0.15
W_LANDUSE = 0.15
W_PARCEL_SIZE = 0.15


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _classify(score: float) -> str:
    if score >= HIGH_THRESHOLD:
        return "high"
    if score >= MEDIUM_THRESHOLD:
        return "medium"
    return "low"


def _area_km2(gdf: gpd.GeoDataFrame) -> float:
    """Total area in km².  Assumes metric CRS."""
    if gdf.empty:
        return 0.0
    return round(gdf.area.sum() / 1e6, 2)


def _area_ha(gdf: gpd.GeoDataFrame) -> float:
    """Total area in hectares.  Assumes metric CRS."""
    if gdf.empty:
        return 0.0
    return round(gdf.area.sum() / 1e4, 1)


def _build_search_area(lat: float, lng: float, radius_km: float) -> gpd.GeoDataFrame:
    """Create a circular search area in metric CRS from WGS84 coordinates."""
    point_wgs84 = gpd.GeoDataFrame(
        geometry=[Point(lng, lat)], crs="EPSG:4326",
    )
    point_metric = point_wgs84.to_crs(METRIC_CRS)
    buffered = point_metric.buffer(radius_km * 1_000)
    return gpd.GeoDataFrame(geometry=buffered, crs=METRIC_CRS)


def _to_geojson(gdf: gpd.GeoDataFrame) -> dict | None:
    """Convert GeoDataFrame to GeoJSON dict (WGS84 for Leaflet)."""
    if gdf.empty:
        return None
    # Drop non-serialisable columns, keep only geometry + score columns
    cols_to_keep = ["geometry"]
    for col in ["parcel_score", "area_ha", "landuse_code"]:
        if col in gdf.columns:
            cols_to_keep.append(col)
    export = gdf[cols_to_keep].copy()
    export = export.to_crs("EPSG:4326")
    return json.loads(export.to_json())


# ═══════════════════════════════════════════════════════════════════════════
# EXCLUSION FACTORS (hard — remove land entirely)
# ═══════════════════════════════════════════════════════════════════════════

def _exclude_landuse(
    search_gdf: gpd.GeoDataFrame,
    search_geom,
) -> tuple[gpd.GeoDataFrame, dict]:
    """
    E1: Keep only suitable land-use classes within the search area.
    Returns (candidate_gdf, factor_dict).
    """
    search_area_km2 = _area_km2(search_gdf)

    if geo.landuse.empty:
        # No land-use data → treat entire search area as candidate
        return search_gdf.copy(), {
            "name": "Land use / land cover",
            "type": "exclusion",
            "score": 1.0,
            "comment": "No land-use data — full area treated as candidate",
        }

    # Filter to suitable classes, then clip to search area
    suitable = geo.landuse[
        geo.landuse["class_code"].astype(str).isin(SUITABLE_LANDUSE_CODES)
    ]
    if suitable.empty:
        return gpd.GeoDataFrame(geometry=[], crs=METRIC_CRS), {
            "name": "Land use / land cover",
            "type": "exclusion",
            "score": 0.0,
            "comment": "No suitable land-use classes found in dataset",
        }

    candidate = gpd.clip(suitable, search_geom)
    candidate_km2 = _area_km2(candidate)
    removed_km2 = round(search_area_km2 - candidate_km2, 2)

    return candidate, {
        "name": "Land use / land cover",
        "type": "exclusion",
        "score": None,
        "comment": (
            f"{candidate_km2:.2f} km² suitable land retained, "
            f"{removed_km2:.2f} km² excluded (urban, water, forest, wetland)"
        ),
    }


def _exclude_protected(
    candidate: gpd.GeoDataFrame,
    search_geom,
) -> tuple[gpd.GeoDataFrame, dict]:
    """
    E2: Remove protected areas (Naturschutz, FFH, Natura 2000).
    Returns (remaining_gdf, factor_dict).
    """
    if geo.protected.empty or candidate.empty:
        return candidate, {
            "name": "Protected areas",
            "type": "exclusion",
            "score": None,
            "comment": "No protected-area data — nothing excluded",
        }

    area_before = _area_km2(candidate)
    protected_clipped = gpd.clip(geo.protected, search_geom)

    if protected_clipped.empty:
        return candidate, {
            "name": "Protected areas",
            "type": "exclusion",
            "score": None,
            "comment": "No protected areas overlap with search radius",
        }

    remaining = gpd.overlay(candidate, protected_clipped, how="difference")
    area_after = _area_km2(remaining)
    removed = round(area_before - area_after, 2)

    return remaining, {
        "name": "Protected areas",
        "type": "exclusion",
        "score": None,
        "comment": f"{removed:.2f} km² excluded (Naturschutz, FFH, Natura 2000)",
    }


def _exclude_small_parcels(
    candidate: gpd.GeoDataFrame,
) -> tuple[gpd.GeoDataFrame, dict]:
    """
    E3: Dissolve touching polygons, explode, drop parcels < 1 ha.
    Returns (remaining_gdf, factor_dict).
    """
    if candidate.empty:
        return candidate, {
            "name": "Minimum parcel size",
            "type": "exclusion",
            "score": None,
            "comment": "No candidate parcels to filter",
        }

    # Dissolve all touching geometries into single shapes, then explode
    dissolved = candidate.dissolve().explode(index_parts=False).reset_index(drop=True)
    n_before = len(dissolved)
    filtered = dissolved[dissolved.area >= MIN_PARCEL_M2].copy()
    n_after = len(filtered)
    n_dropped = n_before - n_after

    # Add area column for downstream scoring
    filtered["area_ha"] = (filtered.area / 1e4).round(1)

    return filtered, {
        "name": "Minimum parcel size (≥ 1 ha)",
        "type": "exclusion",
        "score": None,
        "comment": f"{n_after} of {n_before} parcels retained ({n_dropped} below 1 ha)",
    }


# ═══════════════════════════════════════════════════════════════════════════
# SCORING FACTORS (0.0–1.0 — rate surviving land)
# ═══════════════════════════════════════════════════════════════════════════
# Phase 1: placeholder constants.
# Phase 2: replace with rasterstats zonal_stats per parcel.

def _score_irradiation(candidate: gpd.GeoDataFrame) -> dict:
    """S1: Solar irradiation / PVOUT.  Placeholder for Phase 1."""
    # TODO Phase 2: rasterstats.zonal_stats(candidate, pvout.tif, stats=["mean"])
    # then: score = linear_scale(mean_pvout, 900, 1150)
    placeholder_score = 0.75
    return {
        "name": "Solar irradiation (PVOUT)",
        "type": "scoring",
        "score": placeholder_score,
        "weight": W_IRRADIATION,
        "comment": "Placeholder — raster scoring in Phase 2",
    }


def _score_slope(candidate: gpd.GeoDataFrame) -> dict:
    """S2: Terrain slope.  Placeholder for Phase 1."""
    # TODO Phase 2: rasterstats.zonal_stats(candidate, slope.tif, stats=["mean"])
    # then: score = linear_scale(mean_slope, 15, 0)  (inverted — flatter is better)
    placeholder_score = 0.80
    return {
        "name": "Slope / terrain",
        "type": "scoring",
        "score": placeholder_score,
        "weight": W_SLOPE,
        "comment": "Placeholder — raster scoring in Phase 2",
    }


def _score_aspect(candidate: gpd.GeoDataFrame) -> dict:
    """S3: Terrain aspect / orientation.  Placeholder for Phase 1."""
    # TODO Phase 2: rasterstats.zonal_stats(candidate, aspect.tif, stats=["mean"])
    # then: score = cos-based curve, south=1.0, north=0.0
    placeholder_score = 0.70
    return {
        "name": "Aspect / orientation",
        "type": "scoring",
        "score": placeholder_score,
        "weight": W_ASPECT,
        "comment": "Placeholder — raster scoring in Phase 2",
    }


def _score_landuse_quality(candidate: gpd.GeoDataFrame) -> dict:
    """S4: Land-use class preference.  Uses vector data (available now)."""
    if candidate.empty or "landuse_code" not in candidate.columns:
        return {
            "name": "Land-use quality",
            "type": "scoring",
            "score": 0.70,
            "weight": W_LANDUSE,
            "comment": "No land-use class data on parcels",
        }

    # Score per class: Ackerland=1.0, Grünland=0.8, other=0.5
    CLASS_SCORES = {"211": 1.0, "231": 0.8, "321": 0.7}
    scores = candidate["landuse_code"].astype(str).map(
        lambda c: CLASS_SCORES.get(c, 0.5)
    )
    # Area-weighted mean
    areas = candidate.area
    weighted = (scores * areas).sum() / areas.sum() if areas.sum() > 0 else 0.5
    score = round(weighted, 2)

    return {
        "name": "Land-use quality",
        "type": "scoring",
        "score": score,
        "weight": W_LANDUSE,
        "comment": f"Area-weighted class score: {score:.2f} (Acker=1.0, Grünland=0.8)",
    }


def _score_parcel_size(candidate: gpd.GeoDataFrame) -> dict:
    """S5: Larger contiguous parcels score higher."""
    if candidate.empty:
        return {
            "name": "Parcel size",
            "type": "scoring",
            "score": 0.0,
            "weight": W_PARCEL_SIZE,
            "comment": "No parcels",
        }

    # ≥10 ha → 1.0, 5–10 ha → 0.7, 1–5 ha → 0.4
    def _size_score(area_m2: float) -> float:
        ha = area_m2 / 1e4
        if ha >= 10:
            return 1.0
        if ha >= 5:
            return 0.7
        return 0.4

    scores = candidate.area.map(_size_score)
    areas = candidate.area
    weighted = (scores * areas).sum() / areas.sum() if areas.sum() > 0 else 0.0
    score = round(weighted, 2)
    mean_ha = round(areas.mean() / 1e4, 1)

    return {
        "name": "Parcel size",
        "type": "scoring",
        "score": score,
        "weight": W_PARCEL_SIZE,
        "comment": f"Mean parcel: {mean_ha} ha, weighted score: {score:.2f}",
    }


# ═══════════════════════════════════════════════════════════════════════════
# MAIN PIPELINE
# ═══════════════════════════════════════════════════════════════════════════

def _run_pipeline(lat: float, lng: float, radius_km: float) -> dict:
    """
    Full Freiflächen-PV pipeline using preloaded vector data.
    All geometry operations in EPSG:3035 (metric).
    """
    # ── 0. Build search area ─────────────────────────────────────
    search_gdf = _build_search_area(lat, lng, radius_km)
    search_geom = search_gdf.geometry.values[0]
    search_area_km2 = _area_km2(search_gdf)

    # ── Phase 1: Hard exclusions ─────────────────────────────────
    exclusion_factors = []

    candidate, f_landuse = _exclude_landuse(search_gdf, search_geom)
    exclusion_factors.append(f_landuse)

    # Carry forward landuse_code column if present
    if "class_code" in candidate.columns:
        candidate = candidate.rename(columns={"class_code": "landuse_code"})

    candidate, f_protected = _exclude_protected(candidate, search_geom)
    exclusion_factors.append(f_protected)

    candidate, f_parcels = _exclude_small_parcels(candidate)
    exclusion_factors.append(f_parcels)

    # ── Phase 1: Placeholder + available scoring ─────────────────
    scoring_factors = [
        _score_irradiation(candidate),
        _score_slope(candidate),
        _score_aspect(candidate),
        _score_landuse_quality(candidate),
        _score_parcel_size(candidate),
    ]

    # Weighted overall score from scoring factors
    overall = round(
        sum(f["score"] * f["weight"] for f in scoring_factors), 2,
    )

    # ── Aggregate metrics ────────────────────────────────────────
    suitable_km2 = _area_km2(candidate)
    suitable_ha = _area_ha(candidate)
    usable_pct = round(
        (suitable_km2 / search_area_km2) * 100, 1,
    ) if search_area_km2 > 0 else 0.0

    # Add per-parcel score for the GeoJSON export
    if not candidate.empty:
        candidate["parcel_score"] = round(overall, 2)

    # Combine all factors into a single list for the response
    all_factors = []
    for f in exclusion_factors:
        all_factors.append({
            "name": f["name"],
            "score": f.get("score") if f.get("score") is not None else -1,
            "comment": f["comment"],
        })
    for f in scoring_factors:
        all_factors.append({
            "name": f["name"],
            "score": f["score"],
            "comment": f["comment"],
        })

    return {
        "lat": lat,
        "lng": lng,
        "radius_km": radius_km,
        "search_area_km2": round(search_area_km2, 2),
        "suitable_area_km2": suitable_km2,
        "suitable_area_ha": suitable_ha,
        "usable_land_pct": usable_pct,
        "n_parcels": len(candidate),
        "overall_score": overall,
        "rating": _classify(overall),
        "factors": all_factors,
        "parcels_geojson": _to_geojson(candidate),
    }


# ---------------------------------------------------------------------------
# Placeholder (no geo data files at all)
# ---------------------------------------------------------------------------
def _run_placeholder(lat: float, lng: float, radius_km: float) -> dict:
    """Dummy calculation — keeps the frontend working before data is added."""
    total_area_km2 = round(math.pi * radius_km ** 2, 2)

    factors = [
        {"name": "Land use / land cover",      "score": -1,   "comment": "Placeholder — no geodata loaded"},
        {"name": "Protected areas",            "score": -1,   "comment": "Placeholder — no geodata loaded"},
        {"name": "Minimum parcel size (≥ 1 ha)", "score": -1, "comment": "Placeholder — no geodata loaded"},
        {"name": "Solar irradiation (PVOUT)",  "score": 0.75, "comment": "Placeholder — raster scoring in Phase 2"},
        {"name": "Slope / terrain",            "score": 0.80, "comment": "Placeholder — raster scoring in Phase 2"},
        {"name": "Aspect / orientation",       "score": 0.70, "comment": "Placeholder — raster scoring in Phase 2"},
        {"name": "Land-use quality",           "score": 0.70, "comment": "Placeholder — no geodata loaded"},
        {"name": "Parcel size",                "score": 0.65, "comment": "Placeholder — no geodata loaded"},
    ]

    overall = round(
        0.75 * W_IRRADIATION + 0.80 * W_SLOPE + 0.70 * W_ASPECT
        + 0.70 * W_LANDUSE + 0.65 * W_PARCEL_SIZE,
        2,
    )
    suitable_km2 = round(total_area_km2 * 0.45, 2)
    suitable_ha = round(suitable_km2 * 100, 1)
    usable_pct = round((suitable_km2 / total_area_km2) * 100, 1) if total_area_km2 > 0 else 0.0

    return {
        "lat": lat,
        "lng": lng,
        "radius_km": radius_km,
        "search_area_km2": total_area_km2,
        "suitable_area_km2": suitable_km2,
        "suitable_area_ha": suitable_ha,
        "usable_land_pct": usable_pct,
        "n_parcels": 0,
        "overall_score": overall,
        "rating": _classify(overall),
        "factors": factors,
        "parcels_geojson": None,
    }


# ---------------------------------------------------------------------------
# Public API — called by the router
# ---------------------------------------------------------------------------
def analyze_pv_suitability(
    lat: float,
    lng: float,
    radius_km: float = 5.0,
) -> dict:
    """
    Entry point for the Freiflächen-PV analysis router.

    - Vector data present → run full exclusion + scoring pipeline
    - No data files       → placeholder calculation
    """
    if geo.has_vector_data:
        return _run_pipeline(lat, lng, radius_km)

    return _run_placeholder(lat, lng, radius_km)
