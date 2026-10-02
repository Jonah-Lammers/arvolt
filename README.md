# SolarCheck — Renewable Energy Platform (MVP)

Two analyses plus lead capture:

- **Rooftop solar** (`index.html`) — address → Nominatim geocoding → PVGIS
  specific yield → system size, yield, savings, CO₂.
- **Freiflächen-PV suitability** (`land.html`) — pick a point by address
  search or map click, choose a radius → land-use and protected-area
  exclusions, per-parcel scoring, coloured parcels on a Leaflet map.
- **Leads** — offer requests stored in SQLite (`backend/data/leads.db`).

See `architecture.md` and `freiflächen_pv_design.md` for design notes.

## Setup

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### Geodata (≈ 1 GB, not in git)

```bash
.venv/bin/python scripts/download_landuse.py           # CORINE 2018 → data/vector/landuse.gpkg
.venv/bin/python scripts/download_protected_areas.py   # BfN WFS    → data/vector/protected_areas.gpkg
```

Without these files the land analysis falls back to placeholder numbers.

## Run

```bash
cd backend
.venv/bin/uvicorn main:app --reload
```

Open http://localhost:8000 (API docs at http://localhost:8000/docs).

## Test

```bash
cd backend
.venv/bin/python -m pytest
```

Tests run offline (`SOLARCHECK_OFFLINE=1` is set in `tests/conftest.py`);
pipeline tests on real geodata are skipped if the GeoPackages are missing.

## Configuration

| Env var                  | Purpose                                          |
|--------------------------|--------------------------------------------------|
| `SOLARCHECK_OFFLINE=1`   | Skip Nominatim/PVGIS calls (use fallbacks)       |
| `SOLARCHECK_DB`          | Path of the SQLite lead database                 |
| `SOLARCHECK_USER_AGENT`  | User-Agent sent to Nominatim (set a contact!)    |

## Known limitations

- CORINE has a 25 ha minimum mapping unit and no field boundaries, so
  contiguous farmland merges into very large "parcels".  Splitting by
  roads/railways (OSM) or using ALKIS is the next data step.
- Slope and aspect are placeholders until a DEM raster is added.
- Solar yield is sampled once at the search centre, not per parcel.
- Nominatim's public instance allows ~1 request/s — fine for an MVP,
  not for production traffic.

## Data sources & licences

- CORINE Land Cover 2018 — © European Union, Copernicus Land Monitoring Service
- Schutzgebiete — © Bundesamt für Naturschutz (BfN), dl-de/by-2-0
- PVGIS — © European Union, Joint Research Centre
- Geocoding & map tiles — © OpenStreetMap contributors, ODbL
