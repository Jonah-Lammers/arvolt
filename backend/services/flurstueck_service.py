"""
Service: Assess one or several Flurstücke (cadastral parcels)

Landowners usually own neighbouring plots, so a selection of up to
MAX_PARCELS Flurstücke is assessed together (combined geometry, one
pipeline run); a single Flurstück is the special case of one.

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
from shapely import unary_union

from services import analysis_service as svc
from services.alkis_landuse import alkis_landuse
from services.cadastre import SOURCES, STATE_NAMES, attributions, cadastre
from services.geo_data import HARD_EXCLUSION_CATEGORIES, METRIC_CRS, SUITABLE_LANDUSE_CODES, geo
from services.lease import estimate_lease
from services.storage import assess_storage

MARGIN_KM = 1.0          # pipeline circle = Flurstück extent + margin
MIN_RADIUS_KM = 1.5
MIN_SUITABLE_M2 = 500    # below this the Flurstück counts as "not suitable"
MAX_PARCELS = 20         # Flurstücke in one selection
MAX_SELECTION_KM = 3.0   # selection must fit in this radius (neighbouring plots, fast analysis)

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


def _parcel_summary(parcel: dict, pieces: gpd.GeoDataFrame) -> dict:
    """Per-Flurstück figures inside a multi-selection."""
    geom = parcel["geometry"]
    inside = pieces.geometry.intersection(geom).area.sum() if not pieces.empty else 0.0
    share = min(1.0, inside / geom.area) if geom.area else 0.0
    # a point guaranteed inside the Flurstück — used for shareable links
    point = gpd.GeoSeries([geom.representative_point()], crs=METRIC_CRS).to_crs("EPSG:4326").iloc[0]
    return {
        "fsk": parcel["fsk"],
        "point": [round(point.y, 6), round(point.x, 6)],
        "title": _title(parcel),
        "number": parcel.get("number"),
        "gemarkung": parcel.get("gemarkung"),
        "flur": parcel.get("flur"),
        "area_ha": parcel["area_ha"],
        "suitable_ha": round(parcel["area_ha"] * share, 2),
        "suitable_pct": round(share * 100),
        "geometry": _wgs84_geometry(geom),
    }


def _selection_title(parcels: list[dict]) -> str:
    if len(parcels) == 1:
        return _title(parcels[0])
    gemarkungen = {p.get("gemarkung") for p in parcels if p.get("gemarkung")}
    where = f" in der Gemarkung {gemarkungen.pop()}" if len(gemarkungen) == 1 else ""
    return f"{len(parcels)} Flurstücke{where}"


def assess_flurstueck(lat: float, lng: float) -> dict:
    """Assessment of the Flurstück at (lat, lng) — see module docstring."""
    return assess_flurstuecke([(lat, lng)])


def assess_flurstuecke(points: list[tuple[float, float]]) -> dict:
    """
    Joint assessment of the Flurstücke at `points` (lat, lng) — a landowner's
    neighbouring plots: one pipeline run around all of them, combined
    suitable area and lease, plus the figures per Flurstück.
    """
    parcels, states, first_status = [], [], None
    for lat, lng in points[:MAX_PARCELS]:
        parcel, state = cadastre.parcel_at(lat, lng)
        if parcel is None:
            if first_status is None:
                if state is None:
                    first_status = ("outside", state)          # not in Germany
                elif state not in SOURCES or not cadastre.available:
                    first_status = ("unavailable", state)      # state has no open parcel service
                else:
                    first_status = ("not_found", state)        # e.g. clicked on a road gap
            continue
        if all(p["fsk"] != parcel["fsk"] for p in parcels):    # same Flurstück clicked twice
            parcels.append(parcel)
            states.append(state)

    if not parcels:
        status, state = first_status
        return {"status": status, "state": state, "state_name": STATE_NAMES.get(state, state)}

    geom = unary_union([p["geometry"] for p in parcels])
    centre = geom.centroid
    extent_km = max(math.dist((centre.x, centre.y), corner) for corner in geom.envelope.exterior.coords) / 1000
    if extent_km > MAX_SELECTION_KM:
        return {"status": "too_far", "state": states[0], "state_name": STATE_NAMES.get(states[0], states[0]),
                "max_km": MAX_SELECTION_KM}
    radius_km = max(MIN_RADIUS_KM, extent_km + MARGIN_KM)

    centroid = gpd.GeoSeries([centre], crs=METRIC_CRS).to_crs("EPSG:4326").iloc[0]
    area = svc.score_area(centroid.y, centroid.x, radius_km)
    blocks = area.parcels

    first = parcels[0]
    official_ha = sum(p["area_ha"] for p in parcels)
    used_states = list(dict.fromkeys(states))
    result = {
        "status": "ok",
        "state": states[0],
        "state_name": STATE_NAMES.get(states[0], states[0]),
        "count": len(parcels),
        "fsk": first["fsk"],
        "fsks": [p["fsk"] for p in parcels],
        "title": _selection_title(parcels),
        "gemarkung": first.get("gemarkung"),
        "gemarkung_nr": first.get("gemarkung_nr"),
        "flur": first.get("flur"),
        "number": first.get("number") if len(parcels) == 1 else ", ".join(str(p.get("number")) for p in parcels),
        "area_ha": round(official_ha, 4),
        "geometry": _wgs84_geometry(geom),
        "attribution": attributions(used_states),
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

    result["parcels"] = [_parcel_summary(p, pieces) for p in parcels]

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

    # Official (ALKIS) areas × geometric shares — never more than the parcels themselves
    suitable_ha = round(sum(p["suitable_ha"] for p in result["parcels"]), 2)
    suitable_share = min(1.0, suitable_ha / official_ha) if official_ha else 0.0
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

    # The block the selection mostly belongs to — decides whether a park is realistic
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
        "corridor_pct": round(weighted("corridor_share") * 100),
        # None = this state's disadvantaged areas are not in our data yet
        "ba_pct": None if pieces["ba_share"].isna().all() else round(svc._area_weighted(pieces["ba_share"].fillna(0), w) * 100),
        "baugb_pct": round(weighted("baugb_share") * 100),
        "restricted_pct": round(restricted_share * 100),
        "grid_km": float(nearest["grid_km"]) if nearest is not None else None,
        "substation_name": nearest["substation_name"] if nearest is not None else None,
        "substation_kv": nearest["substation_kv"] if nearest is not None else None,
        "slope_deg": round(weighted("slope_deg"), 1) if terrain_known else None,
        "aspect_deg": round(float(main["aspect_deg"])) if terrain_known else None,
        "landuse_label": main.get("landuse_label"),
        **lease,
        **assess_storage(pieces.geometry, suitable_ha, area.infra.substations, restricted_share),
    })
    return _native(result)
