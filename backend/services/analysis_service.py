"""
Service: Freiflächen-PV Suitability Analysis

Pipeline (all vector operations in EPSG:3035 — metric CRS)
──────────────────────────────────────────────────────────
  0. Build search area from (lat, lng) + radius_km; read only the
     features inside its bounding box
  Hard exclusions:
  1. Keep suitable land-use classes inside the search area
  2. Subtract strictly protected areas (NSG, FFH, SPA, Nationalpark, …)
  3. Dissolve touching land into contiguous parcels → drop < 1 ha
  Scoring (per parcel, 0–1):
  S1  Solar yield — PVGIS kWh/kWp at the search centre
  S2  Slope       — placeholder until DEM raster is added (Phase 2)
  S3  Aspect      — placeholder until DEM raster is added (Phase 2)
  S4  Land use    — area-weighted class score within the parcel
  S5  Parcel size — larger contiguous parcels score higher
  Restriction penalty — share of the parcel inside a
     Landschaftsschutzgebiet / Biosphärenreservat lowers the score
  4. Aggregate: area-weighted overall score + GeoJSON for the map
"""

from __future__ import annotations

import json
import logging
import math

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point

from services.external_apis import specific_yield
from services.geo_data import (
    HARD_EXCLUSION_CATEGORIES,
    LANDUSE_LABELS,
    LANDUSE_SCORES,
    METRIC_CRS,
    RESTRICTED_CATEGORIES,
    SUITABLE_LANDUSE_CODES,
    geo,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MIN_PARCEL_M2 = 10_000            # 1 ha — minimum viable Freiflächen-PV site
HIGH_THRESHOLD = 0.70
MEDIUM_THRESHOLD = 0.40

# Specific-yield range used for S1 (PVGIS, optimal tilt, 14 % losses).
# Northern Germany ≈ 950, southern Germany ≈ 1 200 kWh/kWp.
YIELD_MIN = 900
YIELD_MAX = 1_200

# Placeholders until slope/aspect rasters exist (Phase 2)
PLACEHOLDER_SLOPE = 0.80
PLACEHOLDER_ASPECT = 0.70
PLACEHOLDER_IRRADIATION = 0.60    # used only if PVGIS is unreachable

# A parcel fully inside a Landschaftsschutzgebiet keeps 70 % of its score
RESTRICTION_PENALTY = 0.30

# Rough installed capacity density for modern ground-mounted PV
MWP_PER_HA = 1.0

# Scoring weights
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


def _linear_scale(value: float, lo: float, hi: float) -> float:
    """Map value from [lo, hi] to [0, 1], clamped."""
    return max(0.0, min(1.0, (value - lo) / (hi - lo)))


def _parcel_size_score(area_m2: float) -> float:
    """≥ 10 ha → 1.0, 5–10 ha → 0.7, 1–5 ha → 0.4"""
    ha = area_m2 / 1e4
    if ha >= 10:
        return 1.0
    if ha >= 5:
        return 0.7
    return 0.4


def _area_weighted(values: pd.Series, areas: pd.Series) -> float:
    total = areas.sum()
    return float((values * areas).sum() / total) if total > 0 else 0.0


def _empty() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(geometry=[], crs=METRIC_CRS)


def _build_search_area(lat: float, lng: float, radius_km: float) -> gpd.GeoDataFrame:
    """Create a circular search area in metric CRS from WGS84 coordinates."""
    point_wgs84 = gpd.GeoDataFrame(geometry=[Point(lng, lat)], crs="EPSG:4326")
    point_metric = point_wgs84.to_crs(METRIC_CRS)
    buffered = point_metric.buffer(radius_km * 1_000)
    return gpd.GeoDataFrame(geometry=buffered, crs=METRIC_CRS)


def _to_geojson(parcels: gpd.GeoDataFrame) -> dict | None:
    """Convert scored parcels to GeoJSON (WGS84 for Leaflet)."""
    if parcels.empty:
        return None
    cols = [
        "geometry", "parcel_score", "area_ha", "capacity_mwp",
        "landuse_code", "landuse_label", "restricted_pct",
    ]
    export = parcels[cols].to_crs("EPSG:4326")
    # Simplify for transfer size; ~5 m tolerance is invisible on the map
    export["geometry"] = export.geometry.simplify(0.00005, preserve_topology=True)
    return json.loads(export.to_json())


# ═══════════════════════════════════════════════════════════════════════════
# EXCLUSIONS
# ═══════════════════════════════════════════════════════════════════════════

def _exclude_landuse(landuse: gpd.GeoDataFrame, search_geom) -> tuple[gpd.GeoDataFrame, dict]:
    """E1: Keep only suitable land-use classes inside the search area."""
    factor = {"name": "Land use / land cover", "score": -1}

    if landuse.empty:
        factor["comment"] = "No land-use data for this area"
        return _empty(), factor

    suitable = landuse[landuse["class_code"].astype(str).isin(SUITABLE_LANDUSE_CODES)]
    candidate = gpd.clip(suitable, search_geom, keep_geom_type=True)
    candidate = candidate.rename(columns={"class_code": "landuse_code"})
    candidate["landuse_code"] = candidate["landuse_code"].astype(str)

    search_km2 = search_geom.area / 1e6
    kept_km2 = candidate.area.sum() / 1e6
    factor["comment"] = (
        f"{kept_km2:.2f} km² agricultural/conversion land retained, "
        f"{search_km2 - kept_km2:.2f} km² excluded (settlement, forest, water, …)"
    )
    return candidate[["landuse_code", "geometry"]], factor


def _exclude_protected(
    candidate: gpd.GeoDataFrame,
    protected: gpd.GeoDataFrame,
) -> tuple[gpd.GeoDataFrame, dict]:
    """E2: Remove strictly protected areas (NSG, FFH, Vogelschutz, NP)."""
    factor = {"name": "Protected areas", "score": -1}

    hard = protected[protected["category"].isin(HARD_EXCLUSION_CATEGORIES)] \
        if not protected.empty else protected
    if candidate.empty or hard.empty:
        factor["comment"] = "No strictly protected areas overlap the candidate land"
        return candidate, factor

    before = candidate.area.sum()
    remaining = gpd.overlay(candidate, hard[["geometry"]], how="difference", keep_geom_type=True)
    removed_km2 = (before - remaining.area.sum()) / 1e6

    factor["comment"] = (
        f"{removed_km2:.2f} km² excluded (Naturschutzgebiet, FFH, Vogelschutz, Nationalpark)"
    )
    return remaining, factor


def _build_parcels(candidate: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, dict]:
    """
    E3: Dissolve touching land into contiguous parcels and drop < 1 ha.
    Land-use class information is re-attached per parcel via overlay, so
    a parcel spanning Acker + Grünland gets an area-weighted S4 score.
    """
    factor = {"name": "Minimum parcel size (≥ 1 ha)", "score": -1}

    if candidate.empty:
        factor["comment"] = "No candidate land to form parcels"
        return _empty(), factor

    parcels = (
        candidate[["geometry"]].dissolve()
        .explode(index_parts=False)
        .reset_index(drop=True)
    )
    n_before = len(parcels)
    parcels = parcels[parcels.area >= MIN_PARCEL_M2].reset_index(drop=True)
    parcels["parcel_id"] = parcels.index

    factor["comment"] = (
        f"{len(parcels)} of {n_before} contiguous parcels retained "
        f"({n_before - len(parcels)} below 1 ha)"
    )
    if parcels.empty:
        return parcels, factor

    # ── Re-attach land-use classes ───────────────────────────────
    pieces = gpd.overlay(parcels, candidate, how="intersection", keep_geom_type=True)
    pieces["piece_area"] = pieces.area
    pieces["class_score"] = pieces["landuse_code"].map(LANDUSE_SCORES).fillna(0.5)

    by_parcel = pieces.groupby("parcel_id")
    landuse_score = by_parcel.apply(
        lambda g: _area_weighted(g["class_score"], g["piece_area"]), include_groups=False,
    )
    dominant = by_parcel.apply(
        lambda g: g.groupby("landuse_code")["piece_area"].sum().idxmax(), include_groups=False,
    )
    parcels["s_landuse"] = parcels["parcel_id"].map(landuse_score).fillna(0.5)
    parcels["landuse_code"] = parcels["parcel_id"].map(dominant)
    parcels["landuse_label"] = parcels["landuse_code"].map(LANDUSE_LABELS)
    return parcels, factor


def _restricted_share(parcels: gpd.GeoDataFrame, protected: gpd.GeoDataFrame) -> pd.Series:
    """Fraction (0–1) of each parcel inside a Landschaftsschutzgebiet / Biosphäre."""
    zero = pd.Series(0.0, index=parcels.index)
    if parcels.empty or protected.empty:
        return zero

    restricted = protected[protected["category"].isin(RESTRICTED_CATEGORIES)]
    if restricted.empty:
        return zero

    # Dissolve first so overlapping LSG polygons are not double-counted
    restricted = restricted[["geometry"]].dissolve()
    overlap = gpd.overlay(parcels[["parcel_id", "geometry"]], restricted,
                          how="intersection", keep_geom_type=True)
    if overlap.empty:
        return zero
    overlap_area = overlap.assign(a=overlap.area).groupby("parcel_id")["a"].sum()
    share = parcels["parcel_id"].map(overlap_area).fillna(0.0) / parcels.area
    return share.clip(0.0, 1.0)


# ═══════════════════════════════════════════════════════════════════════════
# SCORING
# ═══════════════════════════════════════════════════════════════════════════

def _irradiation(lat: float, lng: float) -> tuple[float, float | None, dict]:
    """S1: Specific PV yield from PVGIS at the search centre."""
    yield_kwh = specific_yield(lat, lng)
    if yield_kwh is None:
        return PLACEHOLDER_IRRADIATION, None, {
            "name": "Solar irradiation (PVGIS)",
            "score": PLACEHOLDER_IRRADIATION,
            "comment": "PVGIS unreachable — placeholder score",
        }
    score = round(_linear_scale(yield_kwh, YIELD_MIN, YIELD_MAX), 2)
    return score, yield_kwh, {
        "name": "Solar irradiation (PVGIS)",
        "score": score,
        "comment": f"{yield_kwh:.0f} kWh/kWp per year (scale {YIELD_MIN}–{YIELD_MAX})",
    }


def _score_parcels(parcels: gpd.GeoDataFrame, s_irradiation: float) -> gpd.GeoDataFrame:
    """Compute the weighted per-parcel score."""
    parcels = parcels.copy()
    parcels["area_ha"] = (parcels.area / 1e4).round(1)
    parcels["capacity_mwp"] = (parcels["area_ha"] * MWP_PER_HA).round(1)
    parcels["s_size"] = parcels.area.map(_parcel_size_score)

    base = (
        W_IRRADIATION * s_irradiation
        + W_SLOPE * PLACEHOLDER_SLOPE
        + W_ASPECT * PLACEHOLDER_ASPECT
        + W_LANDUSE * parcels["s_landuse"]
        + W_PARCEL_SIZE * parcels["s_size"]
    )
    penalty = 1.0 - RESTRICTION_PENALTY * parcels["restricted_share"]
    parcels["parcel_score"] = (base * penalty).round(2)
    parcels["restricted_pct"] = (parcels["restricted_share"] * 100).round(0)
    return parcels


# ═══════════════════════════════════════════════════════════════════════════
# MAIN PIPELINE
# ═══════════════════════════════════════════════════════════════════════════

def _run_pipeline(lat: float, lng: float, radius_km: float) -> dict:
    # ── 0. Search area + bbox reads ──────────────────────────────
    search_gdf = _build_search_area(lat, lng, radius_km)
    search_geom = search_gdf.geometry.values[0]
    search_area_km2 = search_geom.area / 1e6

    landuse = geo.read_vector("landuse", search_geom.bounds)
    protected = geo.read_vector("protected", search_geom.bounds)

    # ── 1–3. Hard exclusions ─────────────────────────────────────
    candidate, f_landuse = _exclude_landuse(landuse, search_geom)
    candidate, f_protected = _exclude_protected(candidate, protected)
    parcels, f_parcels = _build_parcels(candidate)

    # ── Scoring ──────────────────────────────────────────────────
    s_irr, yield_kwh, f_irr = _irradiation(lat, lng)

    if not parcels.empty:
        parcels["restricted_share"] = _restricted_share(parcels, protected)
        parcels = _score_parcels(parcels, s_irr)
        areas = parcels.area
        overall = round(_area_weighted(parcels["parcel_score"], areas), 2)
        s_landuse = round(_area_weighted(parcels["s_landuse"], areas), 2)
        s_size = round(_area_weighted(parcels["s_size"], areas), 2)
        restricted_pct = round(_area_weighted(parcels["restricted_share"], areas) * 100, 1)
        mean_ha = round(areas.mean() / 1e4, 1)
    else:
        overall = s_landuse = s_size = 0.0
        restricted_pct = 0.0
        mean_ha = 0.0

    factors = [
        f_landuse,
        f_protected,
        f_parcels,
        f_irr,
        {"name": "Slope / terrain", "score": PLACEHOLDER_SLOPE,
         "comment": "Placeholder — DEM raster scoring in Phase 2"},
        {"name": "Aspect / orientation", "score": PLACEHOLDER_ASPECT,
         "comment": "Placeholder — DEM raster scoring in Phase 2"},
        {"name": "Land-use quality", "score": s_landuse,
         "comment": "Area-weighted class score (Acker 1.0, Grünland 0.8, Konversion 0.9)"},
        {"name": "Parcel size", "score": s_size,
         "comment": f"Mean parcel {mean_ha} ha (≥ 10 ha → 1.0, 5–10 ha → 0.7, 1–5 ha → 0.4)"},
        {"name": "Landscape protection (LSG / Biosphäre)",
         "score": round(1 - restricted_pct / 100, 2),
         "comment": (
             f"{restricted_pct:.0f} % of candidate land lies in a Landschaftsschutzgebiet "
             f"or Biosphärenreservat — case-by-case permit, score reduced up to "
             f"{RESTRICTION_PENALTY * 100:.0f} %"
         )},
    ]

    suitable_m2 = parcels.area.sum() if not parcels.empty else 0.0

    return {
        "lat": lat,
        "lng": lng,
        "radius_km": radius_km,
        "search_area_km2": round(search_area_km2, 2),
        "suitable_area_km2": round(suitable_m2 / 1e6, 2),
        "suitable_area_ha": round(suitable_m2 / 1e4, 1),
        "usable_land_pct": round(suitable_m2 / 1e6 / search_area_km2 * 100, 1),
        "n_parcels": len(parcels),
        "specific_yield_kwh_per_kwp": round(yield_kwh) if yield_kwh else None,
        "overall_score": overall,
        "rating": _classify(overall),
        "factors": [{"name": f["name"], "score": f["score"], "comment": f["comment"]}
                    for f in factors],
        "parcels_geojson": _to_geojson(parcels),
    }


# ---------------------------------------------------------------------------
# Placeholder (no geo data files at all)
# ---------------------------------------------------------------------------
def _run_placeholder(lat: float, lng: float, radius_km: float) -> dict:
    """Dummy calculation — keeps the frontend working before data is added."""
    total_area_km2 = round(math.pi * radius_km ** 2, 2)
    suitable_km2 = round(total_area_km2 * 0.45, 2)
    overall = round(
        0.75 * W_IRRADIATION + PLACEHOLDER_SLOPE * W_SLOPE + PLACEHOLDER_ASPECT * W_ASPECT
        + 0.70 * W_LANDUSE + 0.65 * W_PARCEL_SIZE,
        2,
    )
    comment = "Placeholder — no geodata loaded"
    return {
        "lat": lat,
        "lng": lng,
        "radius_km": radius_km,
        "search_area_km2": total_area_km2,
        "suitable_area_km2": suitable_km2,
        "suitable_area_ha": round(suitable_km2 * 100, 1),
        "usable_land_pct": 45.0,
        "n_parcels": 0,
        "specific_yield_kwh_per_kwp": None,
        "overall_score": overall,
        "rating": _classify(overall),
        "factors": [
            {"name": "Land use / land cover", "score": -1, "comment": comment},
            {"name": "Protected areas", "score": -1, "comment": comment},
            {"name": "Minimum parcel size (≥ 1 ha)", "score": -1, "comment": comment},
        ],
        "parcels_geojson": None,
    }


# ---------------------------------------------------------------------------
# Public API — called by the router
# ---------------------------------------------------------------------------
def analyze_pv_suitability(lat: float, lng: float, radius_km: float = 5.0) -> dict:
    """
    Entry point for the Freiflächen-PV analysis router.

    - Vector data present → run full exclusion + scoring pipeline
    - No data files       → placeholder calculation
    """
    if geo.has_vector_data:
        return _run_pipeline(lat, lng, radius_km)
    return _run_placeholder(lat, lng, radius_km)
