"""
Service: Sending e-mail

Configured through environment variables (see backend/.env.example):

    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD   mail server login
    MAIL_FROM                                        sender address
    MAIL_ADMIN                                       where new leads are reported

Port 465 uses implicit TLS, every other port STARTTLS (iCloud, Gmail: 587).

Without SMTP_HOST nothing is sent: messages are written as .eml files to
the outbox folder (MAIL_OUTBOX, default backend/data/outbox) so the flow
can be tried locally and in tests.  Open them with any mail program.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

DEFAULT_OUTBOX = Path(__file__).resolve().parent.parent / "data" / "outbox"
TIMEOUT_S = 20


@dataclass(frozen=True)
class MailConfig:
    host: str | None
    port: int
    user: str | None
    password: str | None
    sender: str
    admin: str
    outbox: Path

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.host)


def config() -> MailConfig:
    """Read the configuration from the environment (each call — tests change it)."""
    user = os.getenv("SMTP_USER") or None
    return MailConfig(
        host=os.getenv("SMTP_HOST") or None,
        port=int(os.getenv("SMTP_PORT") or 587),
        user=user,
        password=os.getenv("SMTP_PASSWORD") or None,
        sender=os.getenv("MAIL_FROM") or user or "solarcheck@localhost",
        admin=os.getenv("MAIL_ADMIN") or os.getenv("MAIL_FROM") or user or "solarcheck@localhost",
        outbox=Path(os.getenv("MAIL_OUTBOX") or DEFAULT_OUTBOX),
    )


def describe() -> str:
    """One line for the startup log."""
    cfg = config()
    if cfg.smtp_enabled:
        return f"SMTP {cfg.host}:{cfg.port} as {cfg.user} — new leads go to {cfg.admin}"
    return f"no SMTP_HOST set — mails are written to {cfg.outbox} instead of being sent"


def send(msg: EmailMessage) -> str:
    """
    Send `msg` (or store it in the outbox).  Returns "sent" or "outbox";
    raises on SMTP errors so the caller can record them.
    """
    cfg = config()
    if not cfg.smtp_enabled:
        cfg.outbox.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = cfg.outbox / f"{stamp}.eml"
        path.write_bytes(msg.as_bytes())
        print(f"[MAIL] stored in outbox: {path.name} — {msg['Subject']}")
        return "outbox"

    context = ssl.create_default_context()
    if cfg.port == 465:
        server = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=TIMEOUT_S, context=context)
    else:
        server = smtplib.SMTP(cfg.host, cfg.port, timeout=TIMEOUT_S)
    with server:
        if cfg.port != 465:
            server.starttls(context=context)
        if cfg.user and cfg.password:
            server.login(cfg.user, cfg.password)
        server.send_message(msg)
    print(f"[MAIL] sent to {msg['To']} — {msg['Subject']}")
    return "sent"
