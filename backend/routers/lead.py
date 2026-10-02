"""
Router: Lead Generation
Prefix: /api/leads

Handles offer-request forms from users who want to hear from energy companies.
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, EmailStr, Field

from services.lead_service import save_lead

router = APIRouter(prefix="/api/leads", tags=["leads"])


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class LeadRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=50)
    address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    interest_type: Literal["solar_household", "solar_farm", "wind_farm"]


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
    TODO: notify matching companies (email / CRM).
    """
    lead_id = save_lead(**req.model_dump())
    print(f"[LEAD] #{lead_id} stored — {req.interest_type}")

    return LeadResponse(
        status="received",
        message=f"Thanks {req.name}, your request has been submitted.",
    )
