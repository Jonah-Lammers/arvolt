"""
Service: Freiflächen-PV Suitability Analysis

Pipeline (all vector operations in EPSG:3035 — metric CRS)
──────────────────────────────────────────────────────────
  0. Build search area from (lat, lng) + radius_km; read only the
     features inside its bounding box
  Hard exclusions:
  1. Keep suitable land-use classes inside the search area — from ALKIS
     "tatsächliche Nutzung" where the state publishes it (field-exact,
     ≤ 10 km radius), from CORINE elsewhere
  2. Subtract strictly protected areas (NSG, FFH, SPA, Nationalpark, …)
  3. Cut the land along roads and railways (OSM) — CORINE has no field
     boundaries, so without this whole landscapes merge into one parcel
  4. Dissolve touching land into contiguous parcels → drop < 1 ha
  Scoring (per parcel, 0–1):
  S1  Solar yield     — PVGIS kWh/kWp at the search centre
  S2  Grid connection — distance to nearest ≥ 110 kV substation (OSM)
  S3  EEG corridor    — share within 500 m of a motorway or railway
                        (EEG 2023 §37 — eligible for EEG tenders)
  S4  Land use        — area-weighted class score within the parcel
  S5  Parcel size     — larger contiguous parcels score higher
  S6  Slope           — mean slope from the Copernicus DEM (> 15° excluded)
  S7  Aspect          — south-facing best; only matters on sloped land
  Info: BauGB §35 privilege — share within 200 m of a motorway or
        main railway (no development plan needed); shown, not weighted
  Restriction penalty — share of the parcel inside a
     Landschaftsschutzgebiet / Biosphärenreservat lowers the score
  5. Aggregate: area-weighted overall score + GeoJSON for the map
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely.geometry import Point

from services.alkis_landuse import MAX_RADIUS_KM as ALKIS_MAX_RADIUS_KM, alkis_landuse, state_names
from services.cadastre import cadastre
from services.disadvantaged import disadvantaged


def cadastre_states(geom) -> list[str]:
    return cadastre.states_for(geom)
from services.external_apis import specific_yield
from services.lease import estimate_lease
from services.terrain import STEEP_DEG, terrain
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

# S1 — specific-yield range (PVGIS, optimal tilt, 14 % losses).
# Northern Germany ≈ 950, southern Germany ≈ 1 200 kWh/kWp.
YIELD_MIN = 900
YIELD_MAX = 1_200

# S2 — grid connection.  Cable routes cost several 100 k€/km, so beyond
# ~10 km only very large parks pay off.
GRID_FULL_SCORE_KM = 2.0          # ≤ 2 km  → 1.0
GRID_ZERO_SCORE_KM = 12.0         # ≥ 12 km → 0.0
SUBSTATION_SEARCH_M = 25_000      # look this far beyond the search area

# S3 — EEG / BauGB corridors (measured from the OSM centre line; the law
# measures from the outer edge of the carriageway — difference ≈ 10–20 m)
EEG_CORRIDOR_M = 500
BAUGB_CORRIDOR_M = 200
# Land outside the corridor can still be built via PPA or a state's
# "benachteiligte Gebiete" opt-in — so it scores 0.3, not 0.
EEG_OUTSIDE_SCORE = 0.3
# Railway usages that are not "Schienenwege" in the EEG sense
NON_EEG_RAIL_USAGES = {"industrial", "military", "tourism", "test"}

# Half-widths used to cut parcels along roads/railways
ROAD_HALF_WIDTH_M = {
    "motorway": 20, "trunk": 15, "primary": 10, "secondary": 8, "tertiary": 6,
    "unclassified": 5,
}
RAIL_HALF_WIDTH_M = 8

# S6/S7 — terrain.  Up to 3° counts as flat; > 15° is excluded (STEEP_DEG).
SLOPE_FLAT_DEG = 3.0
ASPECT_FULL_EFFECT_DEG = 10.0     # aspect matters fully from this slope on

# Used when no DEM tile covers the area
PLACEHOLDER_SLOPE = 0.80
PLACEHOLDER_ASPECT = 0.70
PLACEHOLDER_IRRADIATION = 0.60    # used only if PVGIS is unreachable
PLACEHOLDER_INFRA = 0.50          # grid / EEG without OSM data

# A parcel fully inside a Landschaftsschutzgebiet keeps 70 % of its score
RESTRICTION_PENALTY = 0.30

# Rough installed capacity density for modern ground-mounted PV
MWP_PER_HA = 1.0

# Scoring weights — revenue and connection drive project economics;
# placeholder factors get little weight until real data exists.
W_IRRADIATION = 0.25
W_GRID = 0.20
W_EEG = 0.20
W_LANDUSE = 0.10
W_PARCEL_SIZE = 0.10
W_SLOPE = 0.10
W_ASPECT = 0.05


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
    """Map value from [lo, hi] to [0, 1], clamped.  Works for hi < lo too."""
    return max(0.0, min(1.0, (value - lo) / (hi - lo)))


def _parcel_size_score(area_m2: float) -> float:
    """≥ 10 ha → 1.0, 5–10 ha → 0.7, 1–5 ha → 0.4"""
    ha = area_m2 / 1e4
    if ha >= 10:
        return 1.0
    if ha >= 5:
        return 0.7
    return 0.4


def _grid_score(distance_km: float | None) -> float:
    if distance_km is None:
        return 0.0
    return round(_linear_scale(distance_km, GRID_ZERO_SCORE_KM, GRID_FULL_SCORE_KM), 2)


def _slope_score(slope_deg: float) -> float:
    """≤ 3° → 1.0, linear to 0.0 at 15°."""
    if slope_deg is None or math.isnan(slope_deg):
        return PLACEHOLDER_SLOPE
    return round(_linear_scale(slope_deg, STEEP_DEG, SLOPE_FLAT_DEG), 2)


def _aspect_score(aspect_deg: float, slope_deg: float) -> float:
    """
    South 1.0, east/west 0.5, north 0.0 — blended with the slope, because
    on flat land the direction a field "faces" is irrelevant.
    """
    if any(v is None or math.isnan(v) for v in (aspect_deg, slope_deg)):
        return PLACEHOLDER_ASPECT
    southness = (1 + math.cos(math.radians(aspect_deg - 180))) / 2
    weight = min(1.0, max(0.0, (slope_deg - SLOPE_FLAT_DEG) / (ASPECT_FULL_EFFECT_DEG - SLOPE_FLAT_DEG)))
    return round(1 - weight * (1 - southness), 2)


def _area_weighted(values: pd.Series, areas: pd.Series) -> float:
    total = areas.sum()
    return float((values * areas).sum() / total) if total > 0 else 0.0


def _empty() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(geometry=[], crs=METRIC_CRS)


def _de(value: float, decimals: int = 0) -> str:
    """German number format: 1.234,5"""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "\u2009").replace(".", ",").replace("\u2009", ".")


def _expand(bounds: tuple[float, float, float, float], m: float) -> tuple[float, ...]:
    xmin, ymin, xmax, ymax = bounds
    return (xmin - m, ymin - m, xmax + m, ymax + m)


def _local_overlay(targets: gpd.GeoSeries, features: gpd.GeoSeries, how: str) -> np.ndarray:
    """
    Per target geometry: difference with / intersection with the union of
    only those features it touches.

    Unioning all features of a 50 km search area into one giant geometry
    and overlaying every parcel with it was the main cost of large
    analyses (> 60 s); a spatial index keeps each operation local.
    """
    geoms = targets.to_numpy()
    if how == "difference":
        result = geoms.copy()
    elif how == "intersection":
        result = np.array([shapely.Polygon()] * len(geoms), dtype=object)
    else:
        raise ValueError(how)
    if len(geoms) == 0 or features is None or len(features) == 0:
        return result

    feats = features.to_numpy()
    t_idx, f_idx = shapely.STRtree(feats).query(geoms, predicate="intersects")
    if len(t_idx) == 0:
        return result

    order = np.argsort(t_idx, kind="stable")
    t_idx, f_idx = t_idx[order], f_idx[order]
    starts = np.flatnonzero(np.r_[True, np.diff(t_idx) != 0])
    for start, end in zip(starts, np.r_[starts[1:], len(t_idx)]):
        t = t_idx[start]
        local = shapely.union_all(feats[f_idx[start:end]])
        op = shapely.difference if how == "difference" else shapely.intersection
        result[t] = op(geoms[t], local)
    return result


def _share_within(parcels: gpd.GeoDataFrame, features: gpd.GeoSeries | None) -> pd.Series:
    """Fraction (0–1) of each parcel's area covered by the (overlapping) features."""
    if features is None or len(features) == 0 or parcels.empty:
        return pd.Series(0.0, index=parcels.index)
    inside = shapely.area(_local_overlay(parcels.geometry, features, "intersection"))
    return (pd.Series(inside, index=parcels.index) / parcels.area).clip(0.0, 1.0)


def _build_search_area(lat: float, lng: float, radius_km: float) -> gpd.GeoDataFrame:
    """Create a circular search area in metric CRS from WGS84 coordinates."""
    point_wgs84 = gpd.GeoDataFrame(geometry=[Point(lng, lat)], crs="EPSG:4326")
    point_metric = point_wgs84.to_crs(METRIC_CRS)
    buffered = point_metric.buffer(radius_km * 1_000)
    return gpd.GeoDataFrame(geometry=buffered, crs=METRIC_CRS)


def _to_wgs84_geojson(gdf: gpd.GeoDataFrame, cols: list[str], tolerance_m: float = 5) -> dict | None:
    """GeoJSON for Leaflet, simplified in metres before reprojection."""
    if gdf.empty:
        return None
    export = gdf[cols + ["geometry"]].copy()
    if tolerance_m:
        export["geometry"] = export.geometry.simplify(tolerance_m, preserve_topology=True)
    return json.loads(export.to_crs("EPSG:4326").to_json())


# ═══════════════════════════════════════════════════════════════════════════
# INFRASTRUCTURE (OSM)
# ═══════════════════════════════════════════════════════════════════════════

class Infrastructure:
    """OSM roads, railways and substations around one search area."""

    def __init__(self, search_geom) -> None:
        self.available = geo.has_infrastructure
        self.search_geom = search_geom
        bounds = search_geom.bounds
        line_bounds = _expand(bounds, EEG_CORRIDOR_M)

        self.roads = geo.read_vector("infrastructure", line_bounds, layer="roads")
        self.railways = geo.read_vector("infrastructure", line_bounds, layer="railways")
        self.substations = geo.read_vector(
            "infrastructure", _expand(bounds, SUBSTATION_SEARCH_M), layer="substations",
        )

    # Buffers are returned per segment (not unioned) — see _local_overlay.

    # ── Parcel splitting ─────────────────────────────────────────
    def cut_buffers(self) -> gpd.GeoSeries | None:
        """Buffered road + rail segments used to split farmland."""
        parts = []
        if not self.roads.empty:
            widths = self.roads["highway"].map(ROAD_HALF_WIDTH_M).fillna(6)
            parts.append(self.roads.geometry.buffer(widths, quad_segs=2))
        if not self.railways.empty:
            parts.append(self.railways.geometry.buffer(RAIL_HALF_WIDTH_M, quad_segs=2))
        return pd.concat(parts, ignore_index=True) if parts else None

    # ── Corridors ────────────────────────────────────────────────
    def _motorways(self) -> gpd.GeoSeries:
        if self.roads.empty:
            return gpd.GeoSeries([], crs=METRIC_CRS)
        return self.roads.geometry[self.roads["highway"] == "motorway"]

    @staticmethod
    def _buffer(lines: list, distance: float) -> gpd.GeoSeries | None:
        lines = [l for l in lines if l is not None and not l.empty]
        if not lines:
            return None
        return pd.concat(lines, ignore_index=True).buffer(distance, quad_segs=4)

    def eeg_buffers(self) -> gpd.GeoSeries | None:
        """500 m along motorways and (non-industrial) railways — EEG 2023 §37."""
        rails = self.railways
        if not rails.empty:
            rails = rails[~rails["usage"].isin(NON_EEG_RAIL_USAGES)]
        return self._buffer([self._motorways(), rails.geometry], EEG_CORRIDOR_M)

    def baugb_buffers(self) -> gpd.GeoSeries | None:
        """
        200 m along motorways and main-line railways — BauGB §35(1) Nr. 8b.
        The law requires ≥ 2 main tracks; OSM usage=main approximates that.
        """
        rails = self.railways
        mains = rails[rails["usage"] == "main"].geometry if not rails.empty else None
        return self._buffer([self._motorways(), mains], BAUGB_CORRIDOR_M)

    def eeg_zone(self, clip_to=None):
        """EEG corridor as one geometry (for the map), optionally clipped."""
        buffers = self.eeg_buffers()
        if buffers is None:
            return None
        if clip_to is not None:
            buffers = buffers[buffers.intersects(clip_to)].intersection(clip_to)
        return buffers.union_all()

    # ── Grid connection ──────────────────────────────────────────
    def nearest_substation(self, parcels: gpd.GeoDataFrame) -> pd.DataFrame:
        """Per parcel: distance (km) to, name and voltage of nearest substation."""
        result = pd.DataFrame(
            {"grid_km": None, "substation_name": None, "substation_kv": None},
            index=parcels.index,
        )
        if self.substations.empty or parcels.empty:
            return result

        joined = gpd.sjoin_nearest(
            parcels[["geometry"]], self.substations[["name", "voltage_kv", "geometry"]],
            how="left", max_distance=SUBSTATION_SEARCH_M, distance_col="dist_m",
        )
        # Ties produce duplicate rows — keep the first per parcel
        joined = joined[~joined.index.duplicated(keep="first")]
        result["grid_km"] = (joined["dist_m"] / 1_000).round(1)
        result["substation_name"] = joined["name"]
        result["substation_kv"] = joined["voltage_kv"]
        return result.astype(object).where(result.notna(), None)


# ═══════════════════════════════════════════════════════════════════════════
# EXCLUSIONS
# ═══════════════════════════════════════════════════════════════════════════

def _exclusion(name: str, comment: str) -> dict:
    return {"name": name, "kind": "exclusion", "score": -1, "comment": comment}


def _exclude_landuse(landuse: gpd.GeoDataFrame, search_geom) -> tuple[gpd.GeoDataFrame, dict]:
    """E1: Keep only suitable land-use classes inside the search area."""
    name = "Landnutzung"
    if landuse.empty:
        return _empty(), _exclusion(name, "Keine Landnutzungsdaten für dieses Gebiet")

    suitable = landuse[landuse["class_code"].astype(str).isin(SUITABLE_LANDUSE_CODES)]
    candidate = gpd.clip(suitable, search_geom, keep_geom_type=True)
    candidate = candidate.rename(columns={"class_code": "landuse_code"})
    candidate["landuse_code"] = candidate["landuse_code"].astype(str)

    search_km2 = search_geom.area / 1e6
    kept_km2 = candidate.area.sum() / 1e6
    return candidate[["landuse_code", "geometry"]], _exclusion(name, (
        f"{_de(kept_km2, 2)} km² Acker-, Grünland- und Konversionsflächen, "
        f"{_de(search_km2 - kept_km2, 2)} km² ausgeschlossen (Siedlung, Wald, Gewässer, …)"
    ))


def _landuse_candidate(
    corine: gpd.GeoDataFrame, search_geom, radius_km: float,
) -> tuple[gpd.GeoDataFrame, dict, list[str]]:
    """
    E1 with the best available source: ALKIS actual land use where the
    state publishes it, CORINE for the rest of the search area.
    Returns (candidate, factor, attribution).
    """
    alkis = alkis_landuse.candidate_land(search_geom) if radius_km <= ALKIS_MAX_RADIUS_KM else None
    if alkis is None:
        candidate, factor = _exclude_landuse(corine, search_geom)
        factor["comment"] += " — Quelle: CORINE Land Cover"
        return candidate, factor, []

    rest = search_geom.difference(alkis.covered)
    parts = [alkis.candidate]
    if not rest.is_empty and rest.area > 1:
        corine_part, _ = _exclude_landuse(corine, rest)
        parts.append(corine_part)
    parts = [p for p in parts if not p.empty]
    candidate = (gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), geometry="geometry", crs=METRIC_CRS)
                 if parts else _empty())

    search_km2 = search_geom.area / 1e6
    kept_km2 = candidate.area.sum() / 1e6
    source = f"ALKIS tatsächliche Nutzung ({state_names(alkis.states)})"
    if not rest.is_empty and rest.area > 1:
        source += ", sonst CORINE"
    factor = _exclusion("Landnutzung", (
        f"{_de(kept_km2, 2)} km² Acker-, Grünland-, Brach- und Konversionsflächen, "
        f"{_de(search_km2 - kept_km2, 2)} km² ausgeschlossen (Siedlung, Wald, Gewässer, Wege, …) "
        f"— Quelle: {source}"
    ))
    return candidate, factor, alkis.attribution


def _exclude_protected(
    candidate: gpd.GeoDataFrame,
    protected: gpd.GeoDataFrame,
) -> tuple[gpd.GeoDataFrame, dict]:
    """E2: Remove strictly protected areas (NSG, FFH, Vogelschutz, NP)."""
    name = "Schutzgebiete"
    hard = protected[protected["category"].isin(HARD_EXCLUSION_CATEGORIES)] \
        if not protected.empty else protected
    if candidate.empty or hard.empty:
        return candidate, _exclusion(name, "Keine streng geschützten Gebiete auf den Flächen")

    before = candidate.area.sum()
    remaining = gpd.overlay(candidate, hard[["geometry"]], how="difference", keep_geom_type=True)
    removed_km2 = (before - remaining.area.sum()) / 1e6
    return remaining, _exclusion(
        name, f"{_de(removed_km2, 2)} km² ausgeschlossen (Naturschutz-, FFH-, Vogelschutzgebiet, Nationalpark)",
    )


def _cut_by_infrastructure(
    candidate: gpd.GeoDataFrame,
    infra: Infrastructure,
) -> tuple[gpd.GeoDataFrame, str]:
    """E3: Cut candidate land along roads and railways."""
    if not infra.available:
        return candidate, "keine OSM-Daten — Flächen nicht an Straßen geteilt"
    if candidate.empty:
        return candidate, "keine Flächen"

    cut = infra.cut_buffers()
    if cut is None:
        return candidate, "keine Straßen oder Bahnstrecken im Gebiet"

    pieces = candidate.copy()
    pieces["geometry"] = _local_overlay(candidate.geometry, cut, "difference")
    pieces = pieces[~pieces.geometry.is_empty]
    n_lines = len(infra.roads) + len(infra.railways)
    return pieces, f"geteilt entlang {_de(n_lines)} Straßen-/Bahnabschnitten"


def _build_parcels(candidate: gpd.GeoDataFrame, split_note: str) -> tuple[gpd.GeoDataFrame, dict]:
    """
    E4: Dissolve touching land into contiguous parcels and drop < 1 ha.
    Land-use class information is re-attached per parcel via overlay, so
    a parcel spanning Acker + Grünland gets an area-weighted S4 score.
    """
    name = "Mindestgröße (≥ 1 ha)"
    if candidate.empty:
        return _empty(), _exclusion(name, "Keine geeigneten Flächen")

    parcels = (
        candidate[["geometry"]].dissolve()
        .explode(index_parts=False)
        .reset_index(drop=True)
    )
    n_before = len(parcels)
    parcels = parcels[parcels.area >= MIN_PARCEL_M2].reset_index(drop=True)
    parcels["parcel_id"] = parcels.index

    factor = _exclusion(name, (
        f"{len(parcels)} von {n_before} Flächen behalten "
        f"({n_before - len(parcels)} unter 1 ha; {split_note})"
    ))
    if parcels.empty:
        return parcels, factor

    # ── Re-attach land-use classes ───────────────────────────────
    pieces = gpd.overlay(parcels, candidate, how="intersection", keep_geom_type=True)
    pieces["piece_area"] = pieces.area
    pieces["class_score"] = pieces["landuse_code"].map(LANDUSE_SCORES).fillna(0.5)
    pieces["weighted"] = pieces["class_score"] * pieces["piece_area"]

    by_parcel = pieces.groupby("parcel_id")
    landuse_score = by_parcel["weighted"].sum() / by_parcel["piece_area"].sum()
    class_areas = pieces.groupby(["parcel_id", "landuse_code"])["piece_area"].sum()
    dominant = class_areas.groupby(level="parcel_id").idxmax().map(lambda idx: idx[1])

    parcels["s_landuse"] = parcels["parcel_id"].map(landuse_score).fillna(0.5)
    parcels["landuse_code"] = parcels["parcel_id"].map(dominant)
    parcels["landuse_label"] = parcels["landuse_code"].map(LANDUSE_LABELS)
    return parcels, factor


def _apply_terrain(parcels: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, dict]:
    """E5: Add slope/aspect per parcel and drop parcels steeper than 15°."""
    name = f"Hangneigung (≤ {STEEP_DEG:.0f}°)"
    if parcels.empty:
        return parcels, _exclusion(name, "Keine Flächen zu prüfen")

    stats = terrain.parcel_terrain(parcels)
    parcels = parcels.join(stats)
    if stats["slope_deg"].isna().all():
        return parcels, _exclusion(name, "Kein Höhenmodell für dieses Gebiet — Neigung nicht geprüft")

    steep = parcels["slope_deg"] > STEEP_DEG
    removed_ha = parcels.loc[steep].area.sum() / 1e4
    parcels = parcels.loc[~steep].copy()
    n_steep = int(steep.sum())
    comment = (
        f"{n_steep} {'Fläche' if n_steep == 1 else 'Flächen'} ({_de(removed_ha, 1)} ha) "
        f"wegen einer Neigung über {STEEP_DEG:.0f}° ausgeschlossen" if n_steep
        else f"Keine Fläche steiler als {STEEP_DEG:.0f}°"
    )
    return parcels, _exclusion(name, comment)


def _terrain_factors(parcels: gpd.GeoDataFrame) -> list[dict]:
    """Slope and aspect entries for the factor breakdown."""
    known = parcels.dropna(subset=["slope_deg"]) if "slope_deg" in parcels else parcels.iloc[0:0]
    if known.empty:
        note = "Schätzwert — kein Höhenmodell für dieses Gebiet"
        return [
            {"name": "Hangneigung", "kind": "score", "score": PLACEHOLDER_SLOPE, "comment": note},
            {"name": "Ausrichtung", "kind": "score", "score": PLACEHOLDER_ASPECT, "comment": note},
        ]

    areas = known.area
    mean_slope = _area_weighted(known["slope_deg"], areas)
    flat_pct = _area_weighted((known["slope_deg"] <= SLOPE_FLAT_DEG).astype(float), areas) * 100
    sloped = known["slope_deg"] > SLOPE_FLAT_DEG
    northish = sloped & ((known["aspect_deg"] >= 270) | (known["aspect_deg"] <= 90))
    north_pct = _area_weighted(northish.astype(float), areas) * 100
    return [
        {"name": "Hangneigung", "kind": "score",
         "score": round(_area_weighted(known["s_slope"], areas), 2),
         "comment": (
             f"Ø {_de(mean_slope, 1)}° Neigung, {_de(flat_pct)} % der Fläche eben (≤ {SLOPE_FLAT_DEG:.0f}°) "
             f"— Copernicus-Höhenmodell, 30 m"
         )},
        {"name": "Ausrichtung", "kind": "score",
         "score": round(_area_weighted(known["s_aspect"], areas), 2),
         "comment": (
             f"{_de(north_pct)} % der Fläche sind nach Norden geneigt "
             f"(Süden 1,0 · Ost/West 0,5 · Norden 0,0; auf ebenen Flächen ohne Einfluss)"
         )},
    ]


def _restricted_share(parcels: gpd.GeoDataFrame, protected: gpd.GeoDataFrame) -> pd.Series:
    """Fraction (0–1) of each parcel inside a Landschaftsschutzgebiet / Biosphäre."""
    if parcels.empty or protected.empty:
        return pd.Series(0.0, index=parcels.index)
    restricted = protected[protected["category"].isin(RESTRICTED_CATEGORIES)]
    # Protected-area boundaries are surveyed to the centimetre; 10 m is
    # plenty for an area share and makes the overlay several times faster
    return _share_within(parcels, restricted.geometry.simplify(10))


# ═══════════════════════════════════════════════════════════════════════════
# SCORING
# ═══════════════════════════════════════════════════════════════════════════

def _irradiation(lat: float, lng: float) -> tuple[float, float | None, dict]:
    """S1: Specific PV yield from PVGIS at the search centre."""
    name = "Sonnenertrag (PVGIS)"
    yield_kwh = specific_yield(lat, lng)
    if yield_kwh is None:
        return PLACEHOLDER_IRRADIATION, None, {
            "name": name, "kind": "score", "score": PLACEHOLDER_IRRADIATION,
            "comment": "PVGIS nicht erreichbar — Schätzwert",
        }
    score = round(_linear_scale(yield_kwh, YIELD_MIN, YIELD_MAX), 2)
    return score, yield_kwh, {
        "name": name, "kind": "score", "score": score,
        "comment": f"{_de(yield_kwh)} kWh/kWp pro Jahr (Skala {_de(YIELD_MIN)}–{_de(YIELD_MAX)})",
    }


def _enrich_with_infrastructure(parcels: gpd.GeoDataFrame, infra: Infrastructure) -> gpd.GeoDataFrame:
    """Add grid distance and corridor shares per parcel."""
    parcels = parcels.copy()
    if not infra.available:
        parcels["grid_km"] = None
        parcels["substation_name"] = None
        parcels["substation_kv"] = None
        parcels["s_grid"] = PLACEHOLDER_INFRA
        parcels["eeg_share"] = 0.0
        parcels["corridor_share"] = 0.0
        parcels["ba_share"] = np.nan
        parcels["baugb_share"] = 0.0
        parcels["s_eeg"] = PLACEHOLDER_INFRA
        return parcels

    nearest = infra.nearest_substation(parcels)
    parcels = parcels.join(nearest)
    parcels["s_grid"] = parcels["grid_km"].map(_grid_score)

    corridor = infra.eeg_buffers()
    parcels["corridor_share"] = _share_within(parcels, corridor)
    parcels["baugb_share"] = _share_within(parcels, infra.baugb_buffers())

    # EEG-eligible: inside the 500 m corridor OR in a "benachteiligtes Gebiet"
    # (open nationwide since Solarpaket I).  Where no state data exists the
    # share is unknown (NaN) — the UI says "not checked" instead of "no".
    if disadvantaged.covered(infra.search_geom):
        ba = disadvantaged.areas(parcels.total_bounds)
        parcels["ba_share"] = _share_within(parcels, ba)
        eligible = ba if corridor is None else pd.concat([corridor, ba], ignore_index=True)
        parcels["eeg_share"] = _share_within(parcels, eligible)
    else:
        parcels["ba_share"] = np.nan
        parcels["eeg_share"] = parcels["corridor_share"]
    parcels["s_eeg"] = EEG_OUTSIDE_SCORE + (1 - EEG_OUTSIDE_SCORE) * parcels["eeg_share"]
    return parcels


def _score_parcels(parcels: gpd.GeoDataFrame, s_irradiation: float) -> gpd.GeoDataFrame:
    """Compute the weighted per-parcel score."""
    parcels = parcels.copy()
    parcels["area_ha"] = (parcels.area / 1e4).round(1)
    parcels["capacity_mwp"] = (parcels["area_ha"] * MWP_PER_HA).round(1)
    parcels["s_size"] = parcels.area.map(_parcel_size_score)
    if "slope_deg" not in parcels:
        parcels["slope_deg"] = np.nan
        parcels["aspect_deg"] = np.nan
    parcels["s_slope"] = parcels["slope_deg"].map(_slope_score)
    parcels["s_aspect"] = [
        _aspect_score(a, sl) for a, sl in zip(parcels["aspect_deg"], parcels["slope_deg"])
    ]

    base = (
        W_IRRADIATION * s_irradiation
        + W_GRID * parcels["s_grid"]
        + W_EEG * parcels["s_eeg"]
        + W_LANDUSE * parcels["s_landuse"]
        + W_PARCEL_SIZE * parcels["s_size"]
        + W_SLOPE * parcels["s_slope"]
        + W_ASPECT * parcels["s_aspect"]
    )
    penalty = 1.0 - RESTRICTION_PENALTY * parcels["restricted_share"]
    parcels["parcel_score"] = (base * penalty).round(2)
    parcels["restricted_pct"] = (parcels["restricted_share"] * 100).round(0)
    parcels["eeg_pct"] = (parcels["eeg_share"] * 100).round(0)
    parcels["corridor_pct"] = (parcels["corridor_share"] * 100).round(0)
    parcels["ba_pct"] = (parcels["ba_share"] * 100).round(0)        # NaN = not checked
    parcels["baugb_pct"] = (parcels["baugb_share"] * 100).round(0)

    lease = pd.DataFrame([
        estimate_lease(
            area_ha=row.area_ha,
            eeg_share=row.eeg_share,
            grid_score=row.s_grid,
            # Unknown terrain (no DEM tile) must not lower the lease
            terrain_score=1.0 if math.isnan(row.slope_deg) else row.s_slope * row.s_aspect,
            restricted_share=row.restricted_share,
        )
        for row in parcels.itertuples()
    ], index=parcels.index)
    return parcels.join(lease)


def _eeg_comment(parcels: gpd.GeoDataFrame, areas: pd.Series, eeg_pct: float) -> str:
    corridor_pct = _area_weighted(parcels["corridor_share"], areas) * 100 if not parcels.empty else 0.0
    text = (f"{_de(eeg_pct)} % der Flächen können an EEG-Ausschreibungen teilnehmen — "
            f"{_de(corridor_pct)} % liegen bis 500 m neben Autobahn oder Bahn")
    if parcels.empty or parcels["ba_share"].isna().all():
        return text + ("; benachteiligte Gebiete (seit 2024 bundesweit förderfähig) sind für dieses "
                       f"Bundesland noch nicht erfasst (vorhanden: {', '.join(disadvantaged.states) or '–'})")
    ba_pct = _area_weighted(parcels["ba_share"].fillna(0), areas) * 100
    return text + f", {_de(ba_pct)} % in landwirtschaftlich benachteiligten Gebieten; übrige Flächen per PPA"


def _infrastructure_factors(parcels: gpd.GeoDataFrame, infra: Infrastructure) -> list[dict]:
    """Grid, EEG and BauGB entries for the factor breakdown."""
    if not infra.available:
        note = "Schätzwert — keine OSM-Infrastrukturdaten (scripts/prepare_osm.py)"
        return [
            {"name": "Netzanschluss (≥ 110 kV)", "kind": "score",
             "score": PLACEHOLDER_INFRA, "comment": note},
            {"name": "EEG-Förderfähigkeit", "kind": "score",
             "score": PLACEHOLDER_INFRA, "comment": note},
        ]

    areas = parcels.area
    s_grid = round(_area_weighted(parcels["s_grid"], areas), 2) if not parcels.empty else 0.0
    s_eeg = round(_area_weighted(parcels["s_eeg"], areas), 2) if not parcels.empty else 0.0
    eeg_pct = _area_weighted(parcels["eeg_share"], areas) * 100 if not parcels.empty else 0.0
    baugb_pct = _area_weighted(parcels["baugb_share"], areas) * 100 if not parcels.empty else 0.0

    known = parcels.dropna(subset=["grid_km"]) if not parcels.empty else parcels
    if known.empty:
        grid_comment = f"Kein Umspannwerk ≥ 110 kV im Umkreis von {SUBSTATION_SEARCH_M // 1000} km"
    else:
        best = known.loc[known["grid_km"].astype(float).idxmin()]
        label = best["substation_name"] or "Umspannwerk ohne Namen"
        kv = f"{best['substation_kv']:.0f} kV" if best["substation_kv"] else "≥ 110 kV"
        grid_comment = (
            f"Nächstes: {label} ({kv}), {_de(best['grid_km'], 1)} km von der nächsten Fläche "
            f"(≤ {GRID_FULL_SCORE_KM:.0f} km → 1,0; ≥ {GRID_ZERO_SCORE_KM:.0f} km → 0,0)"
        )

    return [
        {"name": "Netzanschluss (≥ 110 kV)", "kind": "score", "score": s_grid,
         "comment": grid_comment},
        {"name": "EEG-Förderfähigkeit", "kind": "score", "score": s_eeg,
         "comment": _eeg_comment(parcels, areas, eeg_pct)},
        {"name": "BauGB-Privilegierung (200 m)", "kind": "info",
         "score": round(baugb_pct / 100, 2),
         "comment": (
             f"{_de(baugb_pct)} % bis 200 m neben Autobahn oder Hauptbahn — "
             f"Bau ohne Bebauungsplan möglich (§ 35 BauGB; Info, nicht gewichtet)"
         )},
    ]


# ═══════════════════════════════════════════════════════════════════════════
# MAIN PIPELINE
# ═══════════════════════════════════════════════════════════════════════════

_PARCEL_PROPS = [
    "parcel_id", "parcel_score", "area_ha", "capacity_mwp", "landuse_code", "landuse_label",
    "restricted_pct", "eeg_pct", "corridor_pct", "ba_pct", "baugb_pct",
    "grid_km", "substation_name", "substation_kv",
    "lease_low_eur_ha", "lease_high_eur_ha", "lease_low_total", "lease_high_total", "standalone",
    "slope_deg", "aspect_deg",
]


@dataclass
class ScoredArea:
    """Everything the pipeline produced for one circular search area."""
    search_geom: object
    protected: gpd.GeoDataFrame
    infra: "Infrastructure"
    parcels: gpd.GeoDataFrame          # scored blocks (EPSG:3035)
    attribution: list[str]             # data sources that need a credit on the map
    yield_kwh: float | None
    exclusion_factors: list[dict]      # landuse, protected, parcel size, terrain
    irradiation_factor: dict


def score_area(lat: float, lng: float, radius_km: float) -> ScoredArea:
    """Exclusions, block building and per-block scoring for a search circle."""
    search_geom = _build_search_area(lat, lng, radius_km).geometry.values[0]

    landuse = geo.read_vector("landuse", search_geom.bounds)
    protected = geo.read_vector("protected", search_geom.bounds)
    infra = Infrastructure(search_geom)

    # ── Hard exclusions + block building ─────────────────────────
    candidate, f_landuse, attribution = _landuse_candidate(landuse, search_geom, radius_km)
    if disadvantaged.covered(search_geom):
        attribution = attribution + disadvantaged.attribution(cadastre_states(search_geom))
    candidate, f_protected = _exclude_protected(candidate, protected)
    candidate, split_note = _cut_by_infrastructure(candidate, infra)
    parcels, f_parcels = _build_parcels(candidate, split_note)
    parcels, f_terrain = _apply_terrain(parcels)

    # ── Scoring ──────────────────────────────────────────────────
    s_irr, yield_kwh, f_irr = _irradiation(lat, lng)
    if not parcels.empty:
        parcels["restricted_share"] = _restricted_share(parcels, protected)
        parcels = _enrich_with_infrastructure(parcels, infra)
        parcels = _score_parcels(parcels, s_irr)

    return ScoredArea(
        search_geom=search_geom, protected=protected, infra=infra, parcels=parcels,
        attribution=attribution,
        yield_kwh=yield_kwh, exclusion_factors=[f_landuse, f_protected, f_parcels, f_terrain],
        irradiation_factor=f_irr,
    )


def _run_pipeline(lat: float, lng: float, radius_km: float) -> dict:
    area = score_area(lat, lng, radius_km)
    search_geom, parcels, infra = area.search_geom, area.parcels, area.infra
    yield_kwh = area.yield_kwh
    search_area_km2 = search_geom.area / 1e6
    # Larger areas are viewed zoomed out — coarser geometry keeps the
    # response small without visible loss (5 m at 5 km, 50 m at 50 km)
    simplify_m = max(5.0, radius_km)

    if not parcels.empty:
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
        *area.exclusion_factors,
        area.irradiation_factor,
        *_infrastructure_factors(parcels, infra),
        {"name": "Flächenart", "kind": "score", "score": s_landuse,
         "comment": "Flächengewichtet (Acker 1,0 · Grünland 0,8 · Konversion 0,9)"},
        {"name": "Flächengröße", "kind": "score", "score": s_size,
         "comment": f"Ø {_de(mean_ha, 1)} ha pro Fläche (≥ 10 ha → 1,0; 5–10 ha → 0,7; 1–5 ha → 0,4)"},
        *_terrain_factors(parcels),
        {"name": "Landschaftsschutz (LSG / Biosphäre)", "kind": "score",
         "score": round(1 - restricted_pct / 100, 2),
         "comment": (
             f"{_de(restricted_pct)} % der Flächen liegen in einem Landschaftsschutzgebiet "
             f"oder Biosphärenreservat — Genehmigung im Einzelfall, Abwertung bis "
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
        "factors": factors,
        "parcels_geojson": _to_wgs84_geojson(parcels, _PARCEL_PROPS, tolerance_m=simplify_m)
            if not parcels.empty else None,
        "substations_geojson": _to_wgs84_geojson(infra.substations, ["name", "voltage_kv"], tolerance_m=0)
            if infra.available else None,
        "eeg_corridor_geojson": _corridor_geojson(infra, search_geom, simplify_m),
        "attribution": area.attribution,
    }


def _corridor_geojson(infra: Infrastructure, search_geom, tolerance_m: float) -> dict | None:
    """EEG corridor clipped to the search circle, for the map overlay."""
    if not infra.available:
        return None
    zone = infra.eeg_zone(clip_to=search_geom)
    if zone is None or zone.is_empty:
        return None
    gdf = gpd.GeoDataFrame(geometry=[zone], crs=METRIC_CRS)
    return _to_wgs84_geojson(gdf, [], tolerance_m=max(tolerance_m, 20))


# ---------------------------------------------------------------------------
# Placeholder (no geo data files at all)
# ---------------------------------------------------------------------------
def _run_placeholder(lat: float, lng: float, radius_km: float) -> dict:
    """Dummy calculation — keeps the frontend working before data is added."""
    total_area_km2 = round(math.pi * radius_km ** 2, 2)
    suitable_km2 = round(total_area_km2 * 0.45, 2)
    overall = round(
        0.75 * W_IRRADIATION + PLACEHOLDER_INFRA * (W_GRID + W_EEG)
        + 0.70 * W_LANDUSE + 0.65 * W_PARCEL_SIZE
        + PLACEHOLDER_SLOPE * W_SLOPE + PLACEHOLDER_ASPECT * W_ASPECT,
        2,
    )
    comment = "Schätzwert — keine Geodaten geladen"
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
            _exclusion("Landnutzung", comment),
            _exclusion("Schutzgebiete", comment),
            _exclusion("Mindestgröße (≥ 1 ha)", comment),
        ],
        "parcels_geojson": None,
        "substations_geojson": None,
        "eeg_corridor_geojson": None,
        "attribution": [],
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
