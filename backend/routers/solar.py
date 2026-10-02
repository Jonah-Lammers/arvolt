"""
Router: Solar Potential Analysis
Prefix: /api/solar

Handles requests for household rooftop solar estimates.
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from services.solar_service import estimate_solar_potential

router = APIRouter(prefix="/api/solar", tags=["solar"])


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class SolarRequest(BaseModel):
    address: str = Field(..., min_length=3, max_length=300)
    roof_area_m2: float | None = Field(default=None, gt=0, le=10_000)  # defaults to 80 m²


class SolarResponse(BaseModel):
    address: str
    resolved_address: str | None
    lat: float | None
    lng: float | None
    roof_area_m2: float
    usable_area_m2: float
    panel_count: int
    peak_power_kwp: float
    specific_yield_kwh_per_kwp: float
    energy_kwh_per_year: float
    savings_eur_per_year: float
    co2_saved_tons_per_year: float
    suitability: Literal["high", "medium", "low"]
    data_source: Literal["pvgis", "fallback"]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/analyze", response_model=SolarResponse)
def analyze_solar(req: SolarRequest):
    """
    Accept an address (+ optional roof area), return estimated annual
    solar yield, financial savings, CO₂ impact, and a suitability rating.
    """
    return estimate_solar_potential(req.address, req.roof_area_m2)
