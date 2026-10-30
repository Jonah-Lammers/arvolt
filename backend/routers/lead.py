"""
Router: Lead Generation
Prefix: /api/leads

Handles requests from landowners who want offers from Freiflächen-PV developers.
"""

from typing import Literal

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel, EmailStr, Field, field_validator

from services.lead_mail import notify_new_lead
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
    fsk: str | None = Field(default=None, max_length=30)        # Flurstückskennzeichen (first one)
    fsks: list[str] | None = Field(default=None, max_length=20)  # all selected Flurstücke
    title: str | None = Field(default=None, max_length=200)     # "Gemarkung X, Flur 3, Flurstück 12/1"
    suitable_ha: float | None = Field(default=None, ge=0)
    area_ha: float = Field(..., gt=0, le=100_000)
    parcel_score: float | None = Field(default=None, ge=0, le=1)
    capacity_mwp: float | None = None
    landuse_label: str | None = Field(default=None, max_length=100)
    grid_km: float | None = None
    substation_name: str | None = Field(default=None, max_length=200)
    eeg_pct: float | None = Field(default=None, ge=0, le=100)
    ba_pct: float | None = Field(default=None, ge=0, le=100)     # share in "benachteiligte Gebiete"
    lease_low_eur_ha: int | None = None
    lease_high_eur_ha: int | None = None
    storage_rating: Literal["good", "ok", "low"] | None = None   # battery storage, services/storage.py
    storage_km: float | None = None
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
    # Honeypot: a field hidden from people — bots that fill every input set it
    website: str | None = Field(default=None, max_length=500)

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
def submit_lead(req: LeadRequest, background: BackgroundTasks):
    """
    Store an offer request in SQLite, then — after the response — e-mail a
    confirmation to the landowner and a notification to the operator.
    """
    response = LeadResponse(
        status="received",
        message=(
            f"Danke, {req.name}! Wir haben Ihre Anfrage erhalten und Ihnen eine Bestätigung an "
            f"{req.email} geschickt. Als Nächstes schauen wir uns Ihre Fläche persönlich an und "
            f"melden uns bei Ihnen. Ihre Daten bleiben bei uns, bis Sie einer Weitergabe zustimmen."
        ),
    )
    if req.website:                       # honeypot filled → bot; look normal, store nothing
        print("[LEAD] honeypot filled — request ignored")
        return response

    data = req.model_dump(exclude={"website"})
    lead_id = save_lead(**data)
    print(f"[LEAD] #{lead_id} stored — {req.interest_type}, role={req.role}, "
          f"parcel={'yes' if req.parcel else 'no'}")
    background.add_task(notify_new_lead, lead_id)
    return response
