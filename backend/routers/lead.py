"""
Router: Lead Generation
Prefix: /api/leads

Handles requests from landowners who want offers from Freiflächen-PV developers.
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field, field_validator

from services.lead_service import save_lead

router = APIRouter(prefix="/api/leads", tags=["leads"])


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class ParcelRef(BaseModel):
    """
    Key figures of the area the request is about (as shown to the user):
    a scored block (kind="block") or a cadastral Flurstück (kind="flurstueck").
    """
    kind: Literal["block", "flurstueck"] = "block"
    parcel_id: int | None = None
    fsk: str | None = Field(default=None, max_length=30)        # Flurstückskennzeichen
    title: str | None = Field(default=None, max_length=200)     # "Gemarkung X, Flur 3, Flurstück 12/1"
    suitable_ha: float | None = Field(default=None, ge=0)
    area_ha: float = Field(..., gt=0, le=100_000)
    parcel_score: float | None = Field(default=None, ge=0, le=1)
    capacity_mwp: float | None = None
    landuse_label: str | None = Field(default=None, max_length=100)
    grid_km: float | None = None
    substation_name: str | None = Field(default=None, max_length=200)
    eeg_pct: float | None = Field(default=None, ge=0, le=100)
    lease_low_eur_ha: int | None = None
    lease_high_eur_ha: int | None = None
    geometry: dict | None = None        # GeoJSON (WGS84)


class LeadRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    interest_type: Literal["solar_farm"] = "solar_farm"
    role: Literal["owner", "tenant", "other"] | None = None
    parcel: ParcelRef | None = None
    consent: bool = Field(..., description="User agreed to share the request with developers")

    @field_validator("consent")
    @classmethod
    def _consent_required(cls, value: bool) -> bool:
        # Leads are passed on to developers — only with explicit consent (DSGVO)
        if not value:
            raise ValueError("consent to share the request with developers is required")
        return value


class LeadResponse(BaseModel):
    status: str
    message: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/submit", response_model=LeadResponse)
def submit_lead(req: LeadRequest):
    """
    Accept a contact form submission and store it in SQLite.
    TODO: notify matching PV developers (email / CRM).
    """
    data = req.model_dump()
    lead_id = save_lead(**data)
    print(f"[LEAD] #{lead_id} stored — {req.interest_type}, role={req.role}, "
          f"parcel={'yes' if req.parcel else 'no'}")

    return LeadResponse(
        status="received",
        message=(
            f"Danke, {req.name}! Ihre Anfrage ist eingegangen — "
            f"wir melden uns in Kürze bei Ihnen."
        ),
    )
