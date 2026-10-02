"""
Renewable Energy Platform — MVP Entry Point
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from routers import solar, analysis, lead, geocode

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# ---------------------------------------------------------------------------
# Startup — log geo-data status so you know which mode you're running in
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(_app: FastAPI):
    from services.geo_data import geo
    if geo.has_vector_data:
        print(
            f"[GEO] Vector data available — "
            f"protected: {geo.feature_count('protected')} features, "
            f"landuse: {geo.feature_count('landuse')} features (read per request)"
        )
        if geo.has_raster_data:
            print("[GEO] Raster data available")
        else:
            print("[GEO] Raster data missing — placeholder scores for slope/aspect")
    else:
        print("[GEO] No vector data found — using placeholder calculations")
    yield


app = FastAPI(
    title="Renewable Energy Platform",
    version="0.2.0",
    description="MVP: Solar analysis, land suitability, and lead generation",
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
app.include_router(solar.router)
app.include_router(analysis.router)
app.include_router(lead.router)
app.include_router(geocode.router)


# ---------------------------------------------------------------------------
# Health check — useful for quick "is the server up?" tests
# ---------------------------------------------------------------------------
@app.get("/api/health")
def root():
    return {"status": "ok", "message": "Renewable Energy Platform API"}


# ---------------------------------------------------------------------------
# Static files — serve the frontend from ../frontend
# Mount AFTER routers so /api/* routes take priority
# ---------------------------------------------------------------------------
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
