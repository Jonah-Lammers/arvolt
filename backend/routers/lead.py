"""
Router: Lead Generation
Prefix: /api/leads

Handles offer-request forms from users who want to hear from energy companies.
"""

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/api/leads", tags=["leads"])


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------
class LeadRequest(BaseModel):
    name: str
    email: str
    phone: str | None = None
    address: str | None = None
    interest_type: str  # "solar_household", "solar_farm", or "wind_farm"


class LeadResponse(BaseModel):
    status: str
    message: str


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/submit", response_model=LeadResponse)
def submit_lead(req: LeadRequest):
    """
    Accept a contact form submission.
    For the MVP this just acknowledges receipt.
    Later it will write to SQLite and send a notification email.
    """
    # TODO: persist to database, send email
    print(f"[LEAD] New lead from {req.name} ({req.email}) — {req.interest_type}")

    return LeadResponse(
        status="received",
        message=f"Thanks {req.name}, your request has been submitted.",
    )
