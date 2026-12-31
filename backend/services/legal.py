"""
Service: operator details in Impressum and Datenschutzerklärung

The pages in frontend/ carry tokens such as [[OPERATOR_NAME]] instead of a
real person's address, so the repository can be public.  The server fills
them in from backend/.env when it delivers the page; a token without a
value stays visible, and the startup log names the page.
"""

from __future__ import annotations

import os
import re
from html import escape
from pathlib import Path

PAGES = ("impressum.html", "datenschutz.html")
FIELDS = ("OPERATOR_NAME", "OPERATOR_STREET", "OPERATOR_CITY", "OPERATOR_EMAIL", "OPERATOR_PHONE")


def render(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    for field in FIELDS:
        value = os.getenv(field, "").strip()
        if value:
            text = text.replace(f"[[{field}]]", escape(value))
    return text


def unfinished(path: Path) -> bool:
    return re.search(r"\[\[\w", render(path)) is not None
