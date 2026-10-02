# Freiflächen-PV Suitability Analysis — System Design

## Context

The existing land suitability module was built as a general wind/solar analysis.
We are refactoring it into a purpose-built **Freiflächen-PV** (ground-mounted
utility-scale solar) analysis.  The user flow stays the same: enter a location,
analyse a radius around it.  But the factors, data layers, and pipeline logic
change significantly.

---

## 1. Analysis Pipeline — Overview

```
User enters address / coordinates + radius (default 5 km)
        │
        ▼
   Geocode address → (lat, lng)
        │
        ▼
   Create search area: buffer point by radius_km
        │
        ▼
  ┌─────────────────────────────────────────────┐
  │         PHASE 1: HARD EXCLUSIONS            │
  │  Remove land that can never be used.        │
  │  These are binary — pass or fail.           │
  │                                             │
  │  1. Protected areas (Naturschutz, FFH,      │
  │     Vogelschutz, Natura 2000)               │
  │  2. Land use / land cover exclusions        │
  │     (urban, water, forest, wetland)         │
  │  3. Slope > 15°                             │
  │  4. Minimum contiguous parcel < 1 ha        │
  └──────────────────┬──────────────────────────┘
                     │
                     ▼
            Surviving candidate land
                     │
                     ▼
  ┌─────────────────────────────────────────────┐
  │         PHASE 2: SCORING FACTORS            │
  │  Rate remaining land on a 0–1 scale.        │
  │                                             │
  │  5. Solar irradiation / PVOUT               │
  │     (higher kWh/kWp → higher score)         │
  │  6. Slope gradient                          │
  │     (flatter → higher score)                │
  │  7. Aspect / orientation                    │
  │     (south-facing → higher score)           │
  │  8. Land-use preference                     │
  │     (agricultural > grassland > marginal)   │
  │  9. Contiguous parcel size                  │
  │     (larger → higher score)                 │
  └──────────────────┬──────────────────────────┘
                     │
                     ▼
          Weighted overall score per parcel
                     │
                     ▼
          Aggregate into response:
            - suitable_area_km2
            - usable_land_pct
            - mean PVOUT (kWh/kWp)
            - overall score + rating
            - factor breakdown
            - GeoJSON of scored parcels (for map)
```

---

## 2. Factor Definitions — Hard Exclusions vs Scoring

### Hard Exclusions (binary — land is removed entirely)

| #  | Factor            | Rule                                       | Rationale                                            |
|----|-------------------|--------------------------------------------|------------------------------------------------------|
| E1 | Protected areas   | Any overlap with Naturschutzgebiet, FFH,   | Legal prohibition. No exceptions.                    |
|    |                   | Vogelschutzgebiet, Natura 2000 → exclude   |                                                      |
| E2 | Land cover        | Urban, water bodies, forest, wetland       | Physically or legally unbuildable for ground-mount PV.|
|    |                   | → exclude                                  |                                                      |
| E3 | Extreme slope     | Slope > 15° → exclude                     | Construction impractical and uneconomic above 15°.   |
| E4 | Parcel too small  | Contiguous area < 1 ha (10 000 m²)        | Below viable project size for utility-scale.         |
|    |                   | after all exclusions → exclude             | Applied AFTER other exclusions dissolve/re-fragment.  |

### Scoring Factors (0.0 – 1.0 scale on surviving land)

| #  | Factor            | Input data              | Scoring logic                                         |
|----|-------------------|-------------------------|-------------------------------------------------------|
| S1 | Solar irradiation | PVOUT raster (kWh/kWp)  | Germany range ~900–1150. Linear scale:                |
|    |                   |                         | 900 → 0.0, 1150 → 1.0                                |
| S2 | Slope gradient    | DEM-derived slope (°)   | 0° → 1.0, 15° → 0.0 (linear). >15° already excluded.|
| S3 | Aspect            | DEM-derived aspect (°)  | South (180°) → 1.0, East/West (90°/270°) → 0.5,     |
|    |                   |                         | North (0°/360°) → 0.0. Cosine curve.                 |
| S4 | Land-use quality  | LULC vector classes     | Ackerland → 1.0, Grünland → 0.8,                     |
|    |                   |                         | Randstreifen/marginal → 0.5                           |
| S5 | Parcel size       | Computed from geometry   | ≥10 ha → 1.0, 5–10 ha → 0.7, 1–5 ha → 0.4           |

### Suggested Weights for Overall Score

| Factor               | Weight | Rationale                                       |
|----------------------|--------|-------------------------------------------------|
| S1 Solar irradiation | 0.35   | Primary revenue driver.                         |
| S2 Slope             | 0.20   | Affects construction cost and panel yield.       |
| S3 Aspect            | 0.15   | Affects effective irradiation angle.             |
| S4 Land-use quality  | 0.15   | Affects permitting speed and land cost.          |
| S5 Parcel size       | 0.15   | Affects project economics and viability.         |
|                      | **1.00** |                                               |

```
overall_score = 0.35×S1 + 0.20×S2 + 0.15×S3 + 0.15×S4 + 0.15×S5
```

---

## 3. Data Layers Required

### Vector Layers (GeoPandas / GeoJSON or GeoPackage)

| Layer             | File                       | Source                              | Key columns            |
|-------------------|----------------------------|-------------------------------------|------------------------|
| Protected areas   | `protected_areas.gpkg`     | BfN (Bundesamt für Naturschutz)     | geometry, category     |
| Land use / cover  | `landuse.gpkg`             | CORINE Land Cover or ALKIS          | geometry, class_code   |
| Administrative    | `gemeinden.gpkg` (optional)| BKG (Bundesamt für Kartographie)    | geometry, name         |

### Raster Layers (rasterio / numpy)

| Layer             | File                       | Source                              | Resolution     | Format   |
|-------------------|----------------------------|-------------------------------------|----------------|----------|
| Solar irradiation | `pvout.tif`                | Global Solar Atlas (GHI/PVOUT)     | ~250 m         | GeoTIFF  |
| Digital Elevation | `dem.tif`                  | Copernicus EU-DEM or SRTM          | 25–30 m        | GeoTIFF  |
| Slope             | `slope.tif` (pre-computed) | Derived from DEM via GDAL/rasterio | same as DEM    | GeoTIFF  |
| Aspect            | `aspect.tif` (pre-computed)| Derived from DEM via GDAL/rasterio | same as DEM    | GeoTIFF  |

### MVP Simplification

For the MVP, **pre-compute slope and aspect** as GeoTIFFs using a one-time
GDAL script rather than deriving them at request time:

```bash
gdaldem slope dem.tif slope.tif -s 1
gdaldem aspect dem.tif aspect.tif
```

This converts a per-request raster computation into a one-time preparation
step.  The backend only reads pre-computed rasters.

---

## 4. Integrating Raster + Vector Analysis in Python

This is the core architectural question.  The existing pipeline is pure
GeoPandas (vector-only).  Adding raster data (PVOUT, slope, aspect) requires
a hybrid approach.

### Strategy: Rasterize the Problem

Convert raster values into per-polygon attributes using **zonal statistics**.
This keeps the pipeline vector-centric (GeoPandas stays the primary tool)
while pulling in raster data where needed.

```
┌──────────────────────────────────────────────────────────────────┐
│                        REQUEST TIME                              │
│                                                                  │
│  candidate_polygons (GeoDataFrame, after hard exclusions)        │
│          │                                                       │
│          ├── rasterstats.zonal_stats(polygons, pvout.tif)        │
│          │     → adds column: mean_pvout                         │
│          │                                                       │
│          ├── rasterstats.zonal_stats(polygons, slope.tif)        │
│          │     → adds column: mean_slope                         │
│          │                                                       │
│          ├── rasterstats.zonal_stats(polygons, aspect.tif)       │
│          │     → adds column: mean_aspect                        │
│          │                                                       │
│          ▼                                                       │
│  enriched GeoDataFrame with raster-derived columns               │
│  → score each row → weighted overall score → aggregate           │
└──────────────────────────────────────────────────────────────────┘
```

### Key Library: rasterstats

```python
from rasterstats import zonal_stats

stats = zonal_stats(
    candidate_gdf.to_crs("EPSG:4326"),   # rasterstats expects WGS84
    "data/pvout.tif",
    stats=["mean"],
)
candidate_gdf["mean_pvout"] = [s["mean"] for s in stats]
```

This is the one place where a CRS conversion is unavoidable: rasterstats
works in WGS84, while our vector pipeline runs in EPSG:3035.  The conversion
should happen once — convert the candidate polygons to WGS84, run all three
zonal_stats calls, then return to EPSG:3035.

### Why Not Pure Raster?

A fully raster-based pipeline (reclassify everything to grid cells) would
avoid the vector/raster impedance mismatch.  But:

- Our exclusion layers (protected areas, land use) are vector
- Our output needs polygon geometries for the map overlay
- GeoPandas is already established in the codebase
- Zonal statistics bridge the gap cleanly for 3 raster layers

### Updated requirements.txt additions

```
rasterstats>=0.19.0
rasterio>=1.3.0
```

---

## 5. Updated Data Loader (geo_data.py)

The singleton loader needs two additions:

1. **Raster file paths** — store paths (not loaded into memory) since rasterio
   reads tiles on demand via windowed reads.  Loading a full DEM into memory
   is wasteful when we only need a small window per request.

2. **Readiness check** — `has_real_data` should verify that at least the
   vector layers exist.  Raster layers can be optional for the MVP (the
   scoring factors degrade gracefully without them).

```
@dataclass
class GeoData:
    # Vector (loaded into memory at startup — small enough)
    protected: gpd.GeoDataFrame
    landuse:   gpd.GeoDataFrame

    # Raster (file paths — read windowed at request time)
    pvout_path:  Path | None    # data/pvout.tif
    slope_path:  Path | None    # data/slope.tif
    aspect_path: Path | None    # data/aspect.tif
```

The `cities` and `regions` layers are no longer needed — the new pipeline
works with a point + radius, not a named region.

---

## 6. Updated Pipeline Steps

```python
def analyze_freiflächen_pv(lat, lng, radius_km) -> dict:

    # ── 0. Build search area ─────────────────────────────────────
    #    Point(lng, lat) → buffer by radius_km → search_area polygon
    #    All in EPSG:3035 (metric)

    # ── 1. HARD EXCLUSION: Protected areas ───────────────────────
    #    gpd.overlay(search_area, protected, how="difference")
    #    Track: area_removed_protected

    # ── 2. HARD EXCLUSION: Land cover ────────────────────────────
    #    Keep only classes: Ackerland, Grünland, Randstreifen
    #    gpd.clip(landuse_filtered, search_area)
    #    Then intersect with post-protected-area geometry
    #    Track: area_removed_landuse

    # ── 3. HARD EXCLUSION: Slope > 15° ──────────────────────────
    #    For each candidate polygon, check mean slope via zonal_stats.
    #    Drop polygons where mean_slope > 15.
    #    (MVP simplification: use mean, not per-pixel masking)
    #    Track: area_removed_slope

    # ── 4. HARD EXCLUSION: Parcel size < 1 ha ───────────────────
    #    Dissolve touching polygons → explode → drop area < 10_000 m²
    #    Track: area_removed_small_parcels

    # ── 5. SCORING: Enrich with raster data ──────────────────────
    #    Convert candidate polygons to WGS84 (once)
    #    Run zonal_stats for pvout, slope, aspect
    #    Convert back to EPSG:3035

    # ── 6. SCORING: Compute per-parcel scores ────────────────────
    #    S1 = linear_scale(mean_pvout, 900, 1150)
    #    S2 = linear_scale(mean_slope, 15, 0)        # inverted
    #    S3 = aspect_score(mean_aspect)               # cosine curve
    #    S4 = landuse_class_score(class_code)
    #    S5 = parcel_size_score(area_m2)
    #    overall = weighted sum

    # ── 7. Aggregate ─────────────────────────────────────────────
    #    suitable_area_km2 = sum of candidate areas
    #    usable_land_pct   = suitable / total search area
    #    mean_pvout        = area-weighted mean across parcels
    #    overall_score     = area-weighted mean of per-parcel scores
    #    rating            = classify(overall_score)
    #    factors[]         = per-factor breakdown with scores + comments
    #    geojson           = candidate polygons with scores (for map)
```

---

## 7. Changes to Existing Architecture

### What stays the same

- FastAPI + router + service pattern
- Frontend calls POST endpoint, renders results
- `geo_data.py` singleton pattern (load once, serve many)
- Factor breakdown in the API response
- Placeholder fallback when data files are missing

### What changes

| Component            | Before                         | After                                    |
|----------------------|--------------------------------|------------------------------------------|
| Input                | `region_name`                  | `lat, lng, radius_km`                    |
| Wind analysis        | Included                       | Removed — Freiflächen-PV only            |
| Data layers          | 4 vector (GeoJSON)             | 2 vector (GPKG) + 3 raster (GeoTIFF)    |
| Slope/aspect         | Not used                       | DEM-derived, pre-computed                |
| Solar irradiation    | Not used                       | PVOUT raster from Global Solar Atlas     |
| Exclusion logic      | City buffer (5 km)             | Protected areas, LULC, slope > 15°       |
| Scoring logic        | 4 simple factors               | 5 weighted factors with raster data      |
| Parcel threshold     | 1 km² (1 000 000 m²)          | 1 ha (10 000 m²) — realistic for PV     |
| Response             | Scores only                    | Scores + GeoJSON overlay for map         |
| Libraries needed     | geopandas, shapely             | + rasterio, rasterstats                  |

### Endpoint change

```
POST /api/analysis/suitability

Before:  { region_name: str, radius_km: float }
After:   { lat: float, lng: float, radius_km: float }
```

---

## 8. Data File Layout

```
backend/
  data/
    vector/
      protected_areas.gpkg     ← BfN Schutzgebiete
      landuse.gpkg             ← CORINE or ALKIS land cover
    raster/
      pvout.tif                ← Global Solar Atlas PVOUT
      slope.tif                ← Pre-computed from DEM
      aspect.tif               ← Pre-computed from DEM
```

### Data preparation (one-time)

1. Download PVOUT GeoTIFF from Global Solar Atlas (free for non-commercial)
2. Download EU-DEM v1.1 from Copernicus (free, 25 m resolution)
3. Run GDAL to derive slope + aspect
4. Download Schutzgebiete from BfN open data portal
5. Download CORINE Land Cover from EEA or ALKIS from state geodata portals
6. Clip all layers to Germany (or region of interest) to keep file sizes manageable

---

## 9. MVP Scope — What to Build First

**Phase 1 (minimum viable):**
- Hard exclusions only (protected areas + land cover + parcel size)
- No raster scoring yet — use flat placeholder scores for S1/S2/S3
- Return suitable area, usable %, factor breakdown

**Phase 2 (add raster scoring):**
- Integrate PVOUT raster via rasterstats
- Add slope/aspect scoring from pre-computed GeoTIFFs
- Return per-parcel GeoJSON for map overlay

**Phase 3 (polish):**
- Geocoding (address → lat/lng via Nominatim)
- Leaflet map with coloured parcel overlays
- Export results as PDF report
