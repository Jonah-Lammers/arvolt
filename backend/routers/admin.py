"""
Router: Admin — overview of incoming leads
Pages:  /admin              (HTML, the page below)
API:    /api/admin/leads    list, update status/notes, resend e-mails, GeoJSON

Protected with HTTP Basic auth: user ADMIN_USER (default "admin"),
password ADMIN_PASSWORD.  Without ADMIN_PASSWORD the admin area is off.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field

from services.lead_mail import notify_new_lead
from services.lead_service import STATUSES, get_lead, list_leads, update_lead

ADMIN_PAGE = Path(__file__).resolve().parent.parent / "templates" / "admin.html"

router = APIRouter(tags=["admin"], include_in_schema=False)
_basic = HTTPBasic(realm="SolarCheck Admin")


def require_admin(credentials: Annotated[HTTPBasicCredentials, Depends(_basic)]) -> None:
    password = os.getenv("ADMIN_PASSWORD")
    if not password:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Admin area disabled — set ADMIN_PASSWORD in backend/.env")
    user_ok = secrets.compare_digest(credentials.username.encode(), (os.getenv("ADMIN_USER") or "admin").encode())
    password_ok = secrets.compare_digest(credentials.password.encode(), password.encode())
    if not (user_ok and password_ok):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong user or password",
                            headers={"WWW-Authenticate": 'Basic realm="SolarCheck Admin"'})


Admin = Depends(require_admin)


class LeadUpdate(BaseModel):
    status: str | None = None
    notes: str | None = Field(default=None, max_length=5000)


@router.get("/admin", dependencies=[Admin])
def admin_page():
    return FileResponse(ADMIN_PAGE, headers={"Cache-Control": "no-store"})


@router.get("/api/admin/leads", dependencies=[Admin])
def leads():
    items = list_leads()
    for lead in items:              # the list doesn't need the (large) geometries
        if lead["parcel"]:
            lead["parcel"]["has_geometry"] = bool(lead["parcel"].pop("geometry", None))
    return {"statuses": STATUSES, "leads": items}


@router.patch("/api/admin/leads/{lead_id}", dependencies=[Admin])
def change_lead(lead_id: int, body: LeadUpdate):
    try:
        lead = update_lead(lead_id, status=body.status, notes=body.notes)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if lead is None:
        raise HTTPException(404, "Lead not found")
    return {"status": lead["status"], "notes": lead["notes"]}


@router.post("/api/admin/leads/{lead_id}/resend", dependencies=[Admin])
def resend(lead_id: int, background: BackgroundTasks):
    if get_lead(lead_id) is None:
        raise HTTPException(404, "Lead not found")
    background.add_task(notify_new_lead, lead_id)
    return {"status": "queued"}


@router.get("/api/admin/leads/{lead_id}/geojson", dependencies=[Admin])
def geojson(lead_id: int):
    lead = get_lead(lead_id)
    if lead is None or not (lead["parcel"] or {}).get("geometry"):
        raise HTTPException(404, "No geometry for this lead")
    props = {k: v for k, v in lead["parcel"].items() if k != "geometry"} | {"lead_id": lead_id}
    return JSONResponse(
        {"type": "FeatureCollection",
         "features": [{"type": "Feature", "geometry": lead["parcel"]["geometry"], "properties": props}]},
        headers={"Content-Disposition": f'attachment; filename="anfrage-{lead_id}.geojson"'},
    )
