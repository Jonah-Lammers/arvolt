"""
Router: PDF report ("Flächenbericht") by e-mail
Prefix: /api/report

The selection is assessed again on the server (never trust figures from
the browser — the PDF goes to an e-mail address), the PDF is built and
sent in the background.  Limited per IP and per address so nobody can
flood someone else's inbox.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

from routers.cadastre import Point
from services import mailer
from services.flurstueck_service import MAX_PARCELS, assess_flurstuecke
from services.lead_mail import report_mail
from services.lead_service import record_report, save_report_request
from services.report import build_report

router = APIRouter(prefix="/api/report", tags=["report"])

LIMITS = {"ip": (5, 3600), "email": (3, 3600)}     # requests per window (seconds)


class RateLimiter:
    """Sliding-window counter in memory — enough for one server process."""

    def __init__(self) -> None:
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float) -> bool:
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True


limiter = RateLimiter()


class ReportRequest(BaseModel):
    points: list[Point] = Field(..., min_length=1, max_length=MAX_PARCELS)
    email: EmailStr
    website: str | None = Field(default=None, max_length=500)    # honeypot, see lead form


def send_report(request_id: int, points: list[tuple[float, float]], email: str) -> None:
    try:
        assessment = assess_flurstuecke(points)
        if assessment.get("status") != "ok":
            raise RuntimeError(f"assessment status {assessment.get('status')}")
        pdf = build_report(assessment)
        mailer.send(report_mail(email, assessment, pdf, mailer.config()))
        record_report(request_id, fsks=assessment["fsks"])
    except Exception as exc:
        print(f"[REPORT] #{request_id} failed — {exc}")
        record_report(request_id, error=str(exc))


@router.post("")
def request_report(req: ReportRequest, request: Request, background: BackgroundTasks):
    message = {"status": "queued",
               "message": f"Ihr Bericht wird erstellt und in wenigen Minuten an {req.email} geschickt."}
    if req.website:                                   # honeypot → bot; look normal, do nothing
        return message

    ip = request.client.host if request.client else "unknown"
    if not (limiter.allow(f"ip:{ip}", *LIMITS["ip"]) and
            limiter.allow(f"email:{req.email.lower()}", *LIMITS["email"])):
        raise HTTPException(429, "Zu viele Berichte in kurzer Zeit — bitte versuchen Sie es später erneut.")

    request_id = save_report_request(req.email)
    print(f"[REPORT] #{request_id} queued — {len(req.points)} Flurstück(e)")
    background.add_task(send_report, request_id, [(p.lat, p.lng) for p in req.points], req.email)
    return message
