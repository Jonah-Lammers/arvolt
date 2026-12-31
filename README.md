# Arvolt — Freiflächen-PV Suitability (MVP)

*Arvolt*: Latin *arvum* (arable land) + volt.  Formerly "SolarCheck".

![Arvolt: Ergebnis für ein Flurstück mit Eignung, Pachtschätzung und Luftbild](docs/screenshot.jpg)

**Auf Deutsch:** Arvolt ist ein kostenloser Flächencheck für Solarparks.
Landwirte und Eigentümer geben eine Adresse ein, klicken ihr Flurstück an
und sehen, ob es sich eignet, welche Pacht üblich ist und warum: mit
amtlichen Daten, ohne Anmeldung. Das Ergebnis ist eine erste Einschätzung,
kein Gutachten.

Finds land suitable for ground-mounted solar (Freiflächen-PV) in Germany:

- **Suitability analysis** (`index.html`) — pick a point by address search
  (suggestions while typing; ambiguous addresses must be picked from the
  list) or map click, choose a radius → land-use and protected-area exclusions,
  land split into parcels along roads/railways, per-parcel scoring:
  - PVGIS solar yield
  - distance to the nearest ≥ 110 kV substation (grid connection)
  - EEG 500 m corridor along motorways/railways (eligible for EEG tenders)
  - BauGB §35 privilege, 200 m along motorways/main railways (info)
  - slope and aspect from the Copernicus DEM (parcels > 15° excluded)
  - land-use class, parcel size, Landschaftsschutz penalty
- **Flurstücke** — from zoom 15 the map shows official cadastral parcels
  (ALKIS via the states' open WFS services); clicking one shows Gemarkung,
  Flur, number, suitable share, the block it belongs to and a lease
  estimate for its suitable part.  Leads carry the Flurstückskennzeichen.
  Available for 12 states (NW, NI, BB, ST, SH, MV, SN, TH, BE, SL, HH, BW);
  BY, HE, RP and HB fall back to the blocks.
- **Parcel detail** — click a block → lease estimate (€/ha/year and total),
  energy estimate and plain-language facts (grid, EEG, BauGB, protection).
  The lease rule of thumb lives in `backend/services/lease.py`.
- **Battery storage** — a Flurstück selection within 3 km of a ≥ 110 kV
  substation also gets a note on a battery storage park (1–5 ha are
  enough; sun and EEG don't matter), measured from its usable land
  (`backend/services/storage.py`).  No lease figure yet, and free grid
  capacity is unknown — the card says both.
- **Leads** — landowners request offers for a parcel or the whole area,
  with role (owner/tenant) and explicit consent to share the request with
  developers; stored in SQLite (`backend/data/leads.db`) incl. the parcel's
  key figures and geometry.  After each request the landowner gets a
  confirmation e-mail and the operator a notification (contact, figures,
  map links, GeoJSON attachment; Reply-To = landowner).  A honeypot field
  filters simple bots.
- **Admin page** (`/admin`, HTTP Basic auth) — all requests with status
  (neu → kontaktiert → weitergeleitet → abgeschlossen/abgelehnt), notes,
  mail status with "resend", map links and GeoJSON download.

The user interface is German (target audience: landowners in Germany):
a landing page (hero search, how it works, FAQ) that switches to a
full-screen satellite map with a side panel once an address is chosen.
Fonts (Fraunces, Source Sans 3 — OFL), Leaflet and MapLibre are
self-hosted in `frontend/fonts` and `frontend/vendor` so the page makes no
requests to Google or CDNs (DSGVO).

**Map imagery** — no commercial imagery provider is needed:
- aerial images are the states' open orthophotos (DOP, mostly 20 cm),
  composited per tile by `backend/services/aerial.py`
  (`/api/tiles/luftbild/{z}/{x}/{y}.webp`, cached in `data/tiles/`),
  from zoom 12
- zoomed out, and behind the orthophotos: Sentinel-2 cloudless 2016 by
  EOX (CC BY 4.0 — the later years are non-commercial), proxied and cached
  (`/api/tiles/sentinel/…`).  The orthophotos are a patchwork of flight
  blocks from different seasons when zoomed out; the Sentinel mosaic is
  colour-balanced
- street/place labels and state/country borders on top: the basemap.de
  vector map filtered to its names and borders
  (`backend/services/map_labels.py`, rendered with MapLibre, loaded only
  in the map view); neighbouring countries' borders and cities from
  Natural Earth (`frontend/data/europe-labels.geojson`, built by
  `scripts/download_naturalearth.py`)

The browser talks to basemap.de (BKG, labels) directly; imagery goes
through our server, so neither the states nor EOX see users' IP addresses.

See `freiflächen_pv_design.md` for the analysis design. `architecture.md` describes
the original three-feature MVP; the rooftop calculator has since been removed.

## Sharing & search engines

`index.html` carries Open Graph/Twitter tags (preview image
`frontend/img/og-image.jpg`, 1200 × 630), a canonical URL and JSON-LD
(WebSite, WebApplication, FAQPage — generated from the visible FAQ; a
test checks they match).  `robots.txt` and `sitemap.xml` sit in
`frontend/`.  All of them use **https://arvolt.de** — change it there if
the site goes live under another domain.  Previews only appear once the
site is publicly reachable (WhatsApp & co. fetch the image themselves).

## Project structure

```text
arvolt/
├── backend/                  FastAPI server (Python)
│   ├── main.py               entry point; also serves the frontend
│   ├── routers/              API: analysis, Flurstücke, geocoding, leads,
│   │                         PDF report, map tiles, admin
│   ├── services/             the actual work
│   │   ├── flurstueck_service.py   assesses one or several Flurstücke
│   │   ├── analysis_service.py     assesses the area around a point
│   │   ├── cadastre.py             parcels from the states' ALKIS services
│   │   ├── lease.py                lease rule of thumb
│   │   ├── storage.py              battery storage check
│   │   ├── disadvantaged.py        EEG "benachteiligte Gebiete"
│   │   ├── terrain.py              slope and aspect
│   │   └── …                       imagery, mail, PDF report, leads
│   ├── scripts/              downloads and prepares the geodata
│   ├── tests/                pytest suite, runs offline
│   ├── templates/, assets/   admin page, fonts for the PDF report
│   └── data/                 geodata, lead database, caches (not in git)
├── frontend/                 website: HTML, CSS, vanilla JS, no build step
│   ├── index.html            landing page and map app
│   ├── css/style.css
│   ├── js/land.js            map, selection, result card, forms
│   ├── img/, data/           photos, icons, map labels
│   └── vendor/               Leaflet and MapLibre, self-hosted
├── app/                      iPhone/iPad app around the website
│   ├── ios/                  Xcode project (Swift)
│   └── web/                  app-only styles and scripts
├── PRODUCT.md                who it is for, principles, limits
├── DESIGN.md                 design system
└── freiflächen_pv_design.md  how the analysis works
```

How a check runs:

```mermaid
flowchart LR
    U["Website / iOS app"] -->|address or click| R["routers"]
    R --> S["flurstueck_service"]
    S --> K["Flurstücke<br/>state ALKIS services"]
    S --> G["Local geodata<br/>land use, protected areas,<br/>substations, terrain"]
    S --> P["Solar yield<br/>PVGIS"]
    S --> B["Score, lease estimate,<br/>battery storage"]
    B --> U
    B --> M["PDF report,<br/>request by e-mail"]
```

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

Infrastructure from OpenStreetMap (Germany extract ≈ 4.6 GB download,
≈ 0.4 GB result; extraction takes ≈ 70 min):

```bash
curl -L -C - -o data/osm/germany-latest.osm.pbf \
    https://download.geofabrik.de/europe/germany-latest.osm.pbf
.venv/bin/python scripts/prepare_osm.py data/osm/germany-latest.osm.pbf
# → data/vector/infrastructure.gpkg  (the .pbf can be deleted afterwards)
```

Terrain from the Copernicus DEM (68 tiles of 30 m elevation, ≈ 2.2 GB,
downloads in a few minutes):

```bash
.venv/bin/python scripts/download_dem.py   # → data/raster/dem/
```

"Benachteiligte Gebiete" — EEG-eligible beyond the 500 m corridors since
Solarpaket I (2024); state data for BY, HE, NW, BB, TH, SL, SN, NI, HB, RP
and BW (≈ 75 s, 43 MB):

```bash
.venv/bin/python scripts/download_disadvantaged.py   # → data/vector/benachteiligte_gebiete.gpkg
```

State boundaries for routing Flurstück requests (BKG VG2500, 3.6 MB):

```bash
.venv/bin/python scripts/download_admin.py   # → data/vector/laender.gpkg
```

Without land-use/protected-area files the analysis falls back to
placeholder numbers; without `infrastructure.gpkg` grid connection and EEG
corridor use placeholder scores and parcels are not split along roads;
without the DEM slope and aspect use placeholder scores.

## Run

```bash
cd backend
.venv/bin/uvicorn main:app --reload
```

Open http://localhost:8000 (API docs at http://localhost:8000/docs).

## iOS app

`app/` wraps this web app as a native iPhone/iPad app — see [app/README.md](app/README.md).

## Test

```bash
cd backend
.venv/bin/python -m pytest
```

Tests run offline (`SOLARCHECK_OFFLINE=1` is set in `tests/conftest.py`);
pipeline tests on real geodata are skipped if the GeoPackages are missing.

## Configuration

Settings with passwords go into `backend/.env` (not committed; template:
`backend/.env.example`), loaded at startup:

| Env var                  | Purpose                                          |
|--------------------------|--------------------------------------------------|
| `SMTP_HOST`, `SMTP_PORT` | Mail server (iCloud: `smtp.mail.me.com`, 587). Empty → mails go to `data/outbox/*.eml` |
| `SMTP_USER`, `SMTP_PASSWORD` | Login — for iCloud/Gmail an app-specific password |
| `MAIL_FROM`, `MAIL_ADMIN` | Sender, and recipient of new-lead notifications (default: `SMTP_USER`) |
| `PUBLIC_BASE_URL`        | Used for links in e-mails                        |
| `ADMIN_USER`, `ADMIN_PASSWORD` | Login for `/admin` (disabled without password) |
| `OPERATOR_NAME`, `_STREET`, `_CITY`, `_EMAIL`, `_PHONE` | Operator details, filled into Impressum and Datenschutz on delivery |
| `SOLARCHECK_OFFLINE=1`   | Skip Nominatim/PVGIS calls (use placeholders)    |
| `SOLARCHECK_DB`          | Path of the SQLite lead database                 |
| `SOLARCHECK_USER_AGENT`  | User-Agent sent to Nominatim/Photon (set a contact!) |
| `SOLARCHECK_PHOTON_URL`  | Photon instance for address suggestions (self-host for production) |

## Known limitations

- Field-exact land use (ALKIS "tatsächliche Nutzung", AdV "ALKIS
  vereinfacht" WFS) is used for NW, NI, BB, MV, TH and SN up to a 10 km
  radius; elsewhere and for larger radii land use comes from CORINE
  (25 ha minimum mapping unit).  Saxony only distinguishes
  "Landwirtschaft", not Acker/Grünland.  First requests take 5–10 s
  (state servers), repeated ones < 1 s (in-memory cache).
- CORINE has a 25 ha minimum mapping unit and no field boundaries.
  Parcels are cut along roads (down to unclassified) and railways, so they
  are realistic blocks of land — not cadastral plots (that needs ALKIS).
- Corridors are measured from the OSM centre line; the law measures from
  the edge of the carriageway (≈ 10–20 m difference).  BauGB §35 requires
  ≥ 2 main tracks — approximated by OSM `usage=main`.
- "Benachteiligte Gebiete" (EEG-eligible nationwide since Solarpaket I,
  § 3 Nr. 7 a + b EEG 2023) are included for BY, HE, NW, BB, TH, SL, SN,
  NI, HB, RP and BW.  Most states only publish one of the two
  delimitations (NW, BB, TH, SL, NI, RP, BW: new; SN: 1997); NI/HB come
  from a list of whole municipalities, BW from a list of Gemarkungen.
  Not yet open data: MV, ST, SH.  There, and in
  six merged NI municipalities, the UI says "not checked yet" and EEG
  eligibility outside the corridors is understated.
- Substations are OSM `power=substation` with ≥ 110 kV; free grid
  capacity is unknown.
- The Copernicus DEM is a surface model (trees, hedges, buildings
  included).  Slope is the median over the parcel interior (30 m from the
  boundary) to suppress hedgerows on field edges.
- Solar yield is sampled once at the search centre, not per parcel.
- The lease estimate is a transparent rule of thumb (base + EEG + grid
  bonus, Landschaftsschutz discount), not a valuation.
- Leads are e-mailed to the operator only; passing them on to developers
  is manual.  An Impressum and a Datenschutzerklärung are required before
  going live in Germany.
- Orthophotos come from 16 state services: the first view of a place
  takes ≈ 1 s per tile, and if a state service is down its area shows the
  Sentinel-2 mosaic instead.  Neighbouring states were flown in different
  seasons, so colours can jump at state borders.
- Nominatim's public instance allows ~1 request/s and Photon's public
  instance is fair-use only — fine for an MVP; self-host both (or use a
  paid geocoder) for production traffic.

## Data sources & licences

- CORINE Land Cover 2018 — © European Union, Copernicus Land Monitoring Service
- Schutzgebiete — © Bundesamt für Naturschutz (BfN), dl-de/by-2-0
- Roads, railways, substations — © OpenStreetMap contributors, ODbL (via Geofabrik)
- Flurstücke — © the state surveying offices (shown on the map per state):
  NW, BE dl-de/zero-2-0 · BB, ST, SL, HH, BW dl-de/by-2-0 · NI, SH CC BY 4.0 ·
  TH CC BY 4.0 · MV, SN with attribution
- State boundaries — © GeoBasis-DE / BKG, dl-de/by-2-0
- Copernicus DEM GLO-30 — © DLR e.V. 2010-2014 and © Airbus Defence and Space
  GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA
- PVGIS — © European Union, Joint Research Centre
- Geocoding (Nominatim, Photon by komoot) & map tiles — © OpenStreetMap contributors, ODbL
