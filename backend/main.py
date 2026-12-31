"""
Arvolt — Freiflächen-PV Suitability Platform (MVP entry point)
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

# Local settings (mail server, admin password) — before any service reads them
load_dotenv(Path(__file__).resolve().parent / ".env")

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from routers import admin, analysis, cadastre, lead, geocode, report, tiles
from services import legal

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# ---------------------------------------------------------------------------
# Startup — log geo-data status so you know which mode you're running in
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(_app: FastAPI):
    from services.geo_data import geo
    from services.terrain import terrain
    from services.cadastre import SOURCES, cadastre
    if geo.has_vector_data:
        print(
            f"[GEO] Vector data available — "
            f"protected: {geo.feature_count('protected')} features, "
            f"landuse: {geo.feature_count('landuse')} features (read per request)"
        )
        if geo.has_infrastructure:
            print(
                f"[GEO] OSM infrastructure available — "
                f"substations: {geo.feature_count('infrastructure', 'substations')}, "
                f"railways: {geo.feature_count('infrastructure', 'railways')}, "
                f"roads: {geo.feature_count('infrastructure', 'roads')}"
            )
        else:
            print("[GEO] OSM infrastructure missing — run scripts/prepare_osm.py "
                  "(grid/EEG use placeholder scores)")
        if cadastre.laender is not None:
            print(f"[GEO] Flurstücke via state WFS — {len(SOURCES)} of 16 states "
                  f"({', '.join(sorted(SOURCES))})")
        else:
            print("[GEO] State boundaries missing — run scripts/download_admin.py (no Flurstücke)")
        from services.disadvantaged import disadvantaged
        if disadvantaged.available:
            print(f"[GEO] Benachteiligte Gebiete (EEG) — {len(disadvantaged.states)} states "
                  f"({', '.join(disadvantaged.states)})")
        else:
            print("[GEO] Benachteiligte Gebiete missing — run scripts/download_disadvantaged.py")
        if terrain.available:
            print(f"[GEO] Copernicus DEM available — {terrain.tile_count()} tiles (slope/aspect)")
        else:
            print("[GEO] DEM missing — run scripts/download_dem.py "
                  "(slope/aspect use placeholder scores)")
    else:
        print("[GEO] No vector data found — using placeholder calculations")

    unfinished = [name for name in legal.PAGES
                  if (FRONTEND_DIR / name).is_file() and legal.unfinished(FRONTEND_DIR / name)]
    if unfinished:
        print(f"[LEGAL] Placeholders left in {', '.join(unfinished)} — fill them in before going live")

    from services import mailer
    from services.lead_service import purge_old_report_requests
    print(f"[MAIL] {mailer.describe()}")
    removed = purge_old_report_requests()
    if removed:
        print(f"[REPORT] removed {removed} report requests older than 180 days")
    print("[ADMIN] /admin " + ("enabled" if os.getenv("ADMIN_PASSWORD")
                                else "disabled — set ADMIN_PASSWORD in backend/.env"))
    yield


app = FastAPI(
    title="Arvolt — Freiflächen-PV",
    version="0.3.0",
    description="MVP: ground-mounted PV land suitability analysis and lead generation",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS — allow the frontend (served separately or from disk) to call the API
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this before going to production
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers — each feature lives in its own module
# ---------------------------------------------------------------------------
app.include_router(analysis.router)
app.include_router(lead.router)
app.include_router(geocode.router)
app.include_router(cadastre.router)
app.include_router(admin.router)
app.include_router(tiles.router)
app.include_router(report.router)


# ---------------------------------------------------------------------------
# Health check — useful for quick "is the server up?" tests
# ---------------------------------------------------------------------------
@app.get("/land.html", include_in_schema=False)
def legacy_land_page():
    """The land analysis used to live at /land.html — it is now the start page."""
    return RedirectResponse(url="/", status_code=301)


@app.get("/api/health")
def root():
    return {"status": "ok", "message": "Arvolt Freiflächen-PV API"}


# ---------------------------------------------------------------------------
# Static files — serve the frontend from ../frontend
# Mount AFTER routers so /api/* routes take priority
# ---------------------------------------------------------------------------
class FrontendFiles(StaticFiles):
    """Pages are revalidated on every visit (cheap: ETag → 304), so a new
    version is seen at once; CSS/JS carry ?v= numbers in the pages and may
    be cached as usual."""

    async def get_response(self, path, scope):
        if path in legal.PAGES and scope["method"] in ("GET", "HEAD"):
            return HTMLResponse(legal.render(FRONTEND_DIR / path), headers={"Cache-Control": "no-cache"})
        response = await super().get_response(path, scope)
        if response.media_type == "text/html" or response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"
        return response


if FRONTEND_DIR.is_dir():
    app.mount("/", FrontendFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
