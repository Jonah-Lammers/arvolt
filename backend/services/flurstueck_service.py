"""
Service: Assess one Flurstück (cadastral parcel)

1. Find the Flurstück at the clicked point (state WFS, services/cadastre.py)
2. Run the normal suitability pipeline for a small circle around it
3. Intersect the Flurstück with the scored blocks:
     suitable share, block scores, grid/EEG/terrain facts and a lease
     estimate for the suitable part
4. If nothing is suitable, explain why (land use, protection, slope, size)

Blocks are the development unit (a solar park needs contiguous land);
the Flurstück is the ownership unit a landowner thinks in.
"""

from __future__ import annotations

import json
import math

import geopandas as gpd
import pandas as pd

from services import analysis_service as svc
from services.alkis_landuse import alkis_landuse
from services.cadastre import SOURCES, STATE_NAMES, attributions, cadastre
from services.geo_data import HARD_EXCLUSION_CATEGORIES, METRIC_CRS, SUITABLE_LANDUSE_CODES, geo
from services.lease import estimate_lease

MARGIN_KM = 1.0          # pipeline circle = Flurstück extent + margin
MIN_RADIUS_KM = 1.5
MIN_SUITABLE_M2 = 500    # below this the Flurstück counts as "not suitable"

# ALKIS labels (bez, or nutzart without bez) that count as suitable land
_SUITABLE_LABELS = {"Ackerland", "Grünland", "Brachland", "Landwirtschaft",
                    "Tagebau, Grube, Steinbruch", "Halde", "Bergbaubetrieb"}


def _native(value):
    """numpy scalars → plain Python, so FastAPI can serialise the result."""
    if isinstance(value, dict):
        return {k: _native(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_native(v) for v in value]
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        return value.item()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _wgs84_geometry(geom) -> dict:
    return json.loads(gpd.GeoSeries([geom], crs=METRIC_CRS).to_crs("EPSG:4326").to_json())["features"][0]["geometry"]


def _title(parcel: dict) -> str:
    parts = []
    if parcel.get("gemarkung"):
        parts.append(f"Gemarkung {parcel['gemarkung']}")
    if parcel.get("flur") is not None:
        parts.append(f"Flur {parcel['flur']}")
    parts.append(f"Flurstück {parcel.get('number') or '?'}")
    return ", ".join(parts)


def _unsuitable_reasons(geom, protected: gpd.GeoDataFrame) -> list[str]:
    """Why a Flurstück has no suitable land — checked in pipeline order."""
    reasons = []
    total = geom.area

    uses = alkis_landuse.composition(geom)
    landuse = geo.read_vector("landuse", geom.bounds) if uses is None else gpd.GeoDataFrame()
    if uses:
        suitable_share = sum(share for label, share in uses if label in _SUITABLE_LABELS)
        if suitable_share < 0.5:
            listing = ", ".join(f"{label} {share * 100:.0f} %" for label, share in uses)
            reasons.append(f"Laut Liegenschaftskataster (ALKIS) wird die Fläche überwiegend anders "
                           f"genutzt: {listing}.")
    elif not landuse.empty:
        ok = landuse[landuse["class_code"].astype(str).isin(SUITABLE_LANDUSE_CODES)]
        share = ok.geometry.intersection(geom).area.sum() / total if not ok.empty else 0.0
        if share < 0.5:
            reasons.append("Die Fläche ist laut Landbedeckungsdaten überwiegend keine Acker- oder "
                           "Grünlandfläche (z. B. Siedlung, Wald, Gewässer).")

    if not protected.empty:
        hard = protected[protected["category"].isin(HARD_EXCLUSION_CATEGORIES)]
        share = hard.geometry.intersection(geom).area.sum() / total if not hard.empty else 0.0
        if share > 0.5:
            reasons.append("Die Fläche liegt in einem Naturschutz-, FFH- oder Vogelschutzgebiet.")

    if not reasons:
        reasons.append("Die geeignete Fläche ist hier zu klein oder zu steil "
                       "(unter 1 ha zusammenhängend oder über 15° Neigung).")
    return reasons


def assess_flurstueck(lat: float, lng: float) -> dict:
    """Assessment of the Flurstück at (lat, lng) — see module docstring."""
    parcel, state = cadastre.parcel_at(lat, lng)
    state_name = STATE_NAMES.get(state, state)

    if parcel is None:
        if state is None:
            status = "outside"          # not in Germany
        elif state not in SOURCES or not cadastre.available:
            status = "unavailable"      # state has no open parcel service
        else:
            status = "not_found"        # e.g. clicked on a road gap
        return {"status": status, "state": state, "state_name": state_name}

    geom = parcel["geometry"]
    centroid = gpd.GeoSeries([geom.centroid], crs=METRIC_CRS).to_crs("EPSG:4326").iloc[0]
    extent_km = max(
        math.dist((geom.centroid.x, geom.centroid.y), corner) for corner in geom.envelope.exterior.coords
    ) / 1000
    radius_km = max(MIN_RADIUS_KM, extent_km + MARGIN_KM)

    area = svc.score_area(centroid.y, centroid.x, radius_km)
    blocks = area.parcels

    result = {
        "status": "ok",
        "state": state,
        "state_name": state_name,
        "fsk": parcel["fsk"],
        "title": _title(parcel),
        "gemarkung": parcel.get("gemarkung"),
        "gemarkung_nr": parcel.get("gemarkung_nr"),
        "flur": parcel.get("flur"),
        "number": parcel.get("number"),
        "area_ha": parcel["area_ha"],
        "geometry": _wgs84_geometry(geom),
        "attribution": attributions([state]),
        "specific_yield_kwh_per_kwp": round(area.yield_kwh) if area.yield_kwh else None,
    }

    pieces = gpd.GeoDataFrame()
    if not blocks.empty:
        pieces = gpd.overlay(
            blocks.drop(columns=[c for c in ("area_ha",) if c in blocks]),
            gpd.GeoDataFrame(geometry=[geom], crs=METRIC_CRS),
            how="intersection", keep_geom_type=True,
        )
        pieces = pieces[pieces.area >= 1]

    suitable_m2 = pieces.area.sum() if not pieces.empty else 0.0
    if suitable_m2 < MIN_SUITABLE_M2:
        result.update({
            "suitable": False,
            "suitable_ha": 0.0,
            "suitable_pct": 0,
            "rating": "low",
            "reasons": _unsuitable_reasons(geom, area.protected),
        })
        return _native(result)

    w = pieces.area

    def weighted(col):
        return svc._area_weighted(pieces[col], w)

    # Official (ALKIS) area × geometric share — never more than the parcel itself
    suitable_share = min(1.0, suitable_m2 / geom.area)
    suitable_ha = round(parcel["area_ha"] * suitable_share, 2)
    score = round(weighted("parcel_score"), 2)
    eeg_share = weighted("eeg_share")
    restricted_share = weighted("restricted_share")
    s_grid = weighted("s_grid")
    terrain_known = pieces["slope_deg"].notna().all()
    terrain_score = weighted("s_slope") * weighted("s_aspect") if terrain_known else 1.0
    lease = estimate_lease(
        area_ha=suitable_ha, eeg_share=eeg_share, grid_score=s_grid,
        restricted_share=restricted_share, terrain_score=terrain_score,
    )

    # The block the Flurstück mostly belongs to — decides whether a park is realistic
    main = pieces.loc[w.idxmax()]
    block = blocks[blocks["parcel_id"] == main["parcel_id"]].iloc[0]
    grid = pieces.dropna(subset=["grid_km"])
    nearest = grid.loc[grid["grid_km"].astype(float).idxmin()] if not grid.empty else None

    result.update({
        "suitable": True,
        "suitable_ha": suitable_ha,
        "suitable_pct": round(suitable_share * 100),
        "parcel_score": score,
        "rating": svc._classify(score),
        "block_ha": round(block.geometry.area / 1e4, 1),
        "block_id": int(block["parcel_id"]),
        "capacity_mwp": round(suitable_ha * svc.MWP_PER_HA, 1),
        "eeg_pct": round(eeg_share * 100),
        "baugb_pct": round(weighted("baugb_share") * 100),
        "restricted_pct": round(restricted_share * 100),
        "grid_km": float(nearest["grid_km"]) if nearest is not None else None,
        "substation_name": nearest["substation_name"] if nearest is not None else None,
        "substation_kv": nearest["substation_kv"] if nearest is not None else None,
        "slope_deg": round(weighted("slope_deg"), 1) if terrain_known else None,
        "aspect_deg": round(float(main["aspect_deg"])) if terrain_known else None,
        "landuse_label": main.get("landuse_label"),
        **lease,
    })
    return _native(result)
