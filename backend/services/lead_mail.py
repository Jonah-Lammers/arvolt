"""
Service: E-mails for a new lead

Two messages per offer request:

  1. Confirmation to the landowner — what we received and what happens next
  2. Notification to the operator (MAIL_ADMIN) — contact, key figures,
     map links and the area's geometry as GeoJSON attachment.
     Reply-To is the landowner, so answering goes straight to them.

Both have a plain-text and an HTML part.  Everything user-supplied is
escaped in HTML and stripped of line breaks in headers.
"""

from __future__ import annotations

import html
import json
import os
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from services import mailer
from services.lead_service import get_lead, record_notification

BRAND = "Arvolt"
ROLE_LABELS = {
    "owner": "Eigentümer/in",
    "tenant": "Pächter/in bzw. Bewirtschafter/in",
    "other": "Sonstiges",
}


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------
def _de(value: float | None, decimals: int = 0) -> str:
    """1234.5 → "1.234,5" (German number format)."""
    if value is None:
        return "–"
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "§").replace(".", ",").replace("§", ".")


def _euro(value: float) -> str:
    if value >= 1_000_000:
        return f"{_de(value / 1_000_000, 2)} Mio. €"
    return f"{_de(value)} €"


def _header_safe(text: str) -> str:
    return " ".join(str(text).split())


def _public_url() -> str:
    return (os.getenv("PUBLIC_BASE_URL") or "http://localhost:8000").rstrip("/")


def _area_title(lead: dict) -> str:
    p = lead["parcel"]
    if p and p.get("kind") == "flurstueck":
        return p.get("title") or f"Flurstück {p.get('fsk')}"
    if p:
        return f"Fläche {int(p.get('parcel_id') or 0) + 1} aus der Gebietsanalyse"
    if lead.get("address"):
        return f"Gebiet um {lead['address']}"
    return "Gebiet ohne Adresse"


def _area_facts(lead: dict) -> list[tuple[str, str]]:
    """(label, value) rows describing the requested area, as shown to the user."""
    p = lead["parcel"]
    rows: list[tuple[str, str]] = [("Ausgewählt", _area_title(lead))]
    if lead.get("address"):
        rows.append(("Adresse / Suche", lead["address"]))
    if not p:
        return rows

    ha = p.get("suitable_ha") if p.get("suitable_ha") is not None else p["area_ha"]
    if p.get("kind") == "flurstueck":
        rows.append(("Größe", f"{_de(p['area_ha'], 2)} ha, davon {_de(ha, 2)} ha geeignet"))
        fsks = p.get("fsks") or ([p["fsk"]] if p.get("fsk") else [])
        if fsks:
            rows.append(("Flurstückskennzeichen" if len(fsks) == 1 else f"{len(fsks)} Flurstücke",
                         ", ".join(fsks)))
    else:
        rows.append(("Größe", f"{_de(p['area_ha'], 1)} ha"))

    if p.get("lease_low_eur_ha") and p.get("lease_high_eur_ha"):
        low, high = p["lease_low_eur_ha"], p["lease_high_eur_ha"]
        rows.append(("Geschätzte Pacht", f"{_de(low)} – {_de(high)} € pro Hektar und Jahr "
                                          f"(≈ {_euro(round(low * ha, -2))} – {_euro(round(high * ha, -2))} pro Jahr)"))
    if p.get("parcel_score") is not None:
        rows.append(("Eignung", f"{round(p['parcel_score'] * 100)} von 100 Punkten"))
    if p.get("grid_km") is not None:
        target = f" bis {p['substation_name']}" if p.get("substation_name") else " bis zum Umspannwerk"
        rows.append(("Netzanschluss", f"{_de(p['grid_km'], 1)} km{target}"))
    if p.get("storage_rating") in ("good", "ok") and p.get("storage_km") is not None:
        label = "interessant" if p["storage_rating"] == "good" else "möglich"
        rows.append(("Batteriespeicher", f"{label} — {_de(p['storage_km'], 1)} km bis zum Umspannwerk"))
    if p.get("eeg_pct") is not None:
        ba = p.get("ba_pct")
        extra = "" if ba is None else f", davon benachteiligtes Gebiet {_de(ba)} %"
        rows.append(("EEG-förderfähig", f"{_de(p['eeg_pct'])} % der Fläche{extra}"))
    if p.get("landuse_label"):
        rows.append(("Nutzung", p["landuse_label"]))
    if p.get("capacity_mwp"):
        rows.append(("Mögliche Leistung", f"ca. {_de(p['capacity_mwp'], 1)} MWp"))
    return rows


def _map_links(lead: dict) -> list[tuple[str, str]]:
    lat, lng = lead.get("lat"), lead.get("lng")
    if lat is None or lng is None:
        return []
    return [
        ("Google Maps (Luftbild)",
         f"https://www.google.com/maps/@?api=1&map_action=map&center={lat:.6f},{lng:.6f}"
         f"&zoom=16&basemap=satellite"),
        ("OpenStreetMap", f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lng:.6f}#map=16/{lat:.6f}/{lng:.6f}"),
    ]


# ---------------------------------------------------------------------------
# HTML building blocks (inline styles — mail clients ignore <style>)
# ---------------------------------------------------------------------------
def _html_page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><title>{html.escape(title)}</title></head>
<body style="margin:0;padding:24px 12px;background:#F4EEDF;font-family:Helvetica,Arial,sans-serif;color:#1C2421;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
    <table role="presentation" width="600" cellpadding="0" cellspacing="0"
           style="max-width:600px;width:100%;background:#FFFDF8;border-radius:14px;overflow:hidden;">
      <tr><td style="background:#1F3D2B;padding:18px 28px;color:#F4EEDF;font-size:20px;font-weight:bold;font-family:Georgia,serif;">
        <span style="color:#E9B949;">&#9728;</span> {BRAND}
      </td></tr>
      <tr><td style="padding:28px;font-size:15px;line-height:1.55;">{body}</td></tr>
      <tr><td style="padding:14px 28px;background:#F4EEDF;font-size:12px;color:#6B6F63;">
        <a href="{_public_url()}/impressum.html" style="color:#6B6F63;">Impressum</a> &middot;
        <a href="{_public_url()}/datenschutz.html" style="color:#6B6F63;">Datenschutz</a>
      </td></tr>
    </table>
  </td></tr></table>
</body></html>"""


def _html_facts(rows: list[tuple[str, str]]) -> str:
    cells = "".join(
        f'<tr><td style="padding:7px 12px 7px 0;color:#6B6F63;vertical-align:top;white-space:nowrap;">{html.escape(k)}</td>'
        f'<td style="padding:7px 0;font-weight:bold;color:#1F3D2B;">{html.escape(v)}</td></tr>'
        for k, v in rows
    )
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" '
            f'style="width:100%;margin:12px 0 20px;border-top:1px solid #E3D9C2;border-collapse:collapse;">{cells}</table>')


def _text_facts(rows: list[tuple[str, str]]) -> str:
    width = max(len(k) for k, _ in rows)
    return "\n".join(f"  {k + ':':<{width + 1}} {v}" for k, v in rows)


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
def owner_confirmation(lead: dict, cfg: mailer.MailConfig) -> EmailMessage:
    facts = _area_facts(lead)
    title = _area_title(lead)
    name = lead["name"]

    text = f"""Guten Tag {name},

vielen Dank für Ihre Anfrage bei {BRAND}. Wir haben folgende Angaben erhalten:

{_text_facts(facts)}

Wie geht es weiter?
  1. Wir sehen uns Ihre Fläche persönlich an und melden uns bei Ihnen.
  2. Gemeinsam besprechen wir, ob und wie es weitergehen soll.
  3. Nur wenn Sie zustimmen, suchen wir passende Projektierer und geben
     Ihre Angaben an sie weiter. Kosten entstehen Ihnen keine.

Ihre Einwilligung können Sie jederzeit widerrufen – antworten Sie
einfach auf diese E-Mail.

Die Pachtschätzung ist eine grobe Orientierung auf Basis öffentlicher
Daten und kein Gutachten.

Viele Grüße
Ihr {BRAND}-Team

--
Impressum: {_public_url()}/impressum.html
Datenschutz: {_public_url()}/datenschutz.html
"""

    steps = "".join(
        f'<tr><td style="vertical-align:top;padding:4px 10px 4px 0;">'
        f'<span style="display:inline-block;width:24px;height:24px;line-height:24px;text-align:center;'
        f'border-radius:12px;background:#E9B949;color:#1F3D2B;font-weight:bold;font-size:13px;">{i}</span></td>'
        f'<td style="padding:6px 0;">{s}</td></tr>'
        for i, s in enumerate([
            "Wir sehen uns Ihre Fläche persönlich an und melden uns bei Ihnen.",
            "Gemeinsam besprechen wir, ob und wie es weitergehen soll.",
            "Nur wenn Sie zustimmen, suchen wir passende Projektierer und geben Ihre Angaben an sie weiter. "
            "Kosten entstehen Ihnen keine.",
        ], start=1)
    )
    body = f"""
      <h1 style="margin:0 0 12px;font-family:Georgia,serif;font-size:24px;color:#1F3D2B;">Ihre Anfrage ist eingegangen</h1>
      <p style="margin:0 0 8px;">Guten Tag {html.escape(name)},</p>
      <p style="margin:0;">vielen Dank für Ihre Anfrage. Wir haben folgende Angaben erhalten:</p>
      {_html_facts(facts)}
      <h2 style="margin:0 0 8px;font-family:Georgia,serif;font-size:18px;color:#1F3D2B;">Wie geht es weiter?</h2>
      <table role="presentation" cellpadding="0" cellspacing="0" style="margin-bottom:20px;">{steps}</table>
      <p style="margin:0 0 12px;">Ihre Einwilligung k&ouml;nnen Sie jederzeit widerrufen &ndash;
        antworten Sie einfach auf diese E-Mail.</p>
      <p style="margin:0 0 20px;font-size:12px;color:#6B6F63;">Die Pachtschätzung ist eine grobe Orientierung auf Basis
        öffentlicher Daten und kein Gutachten.</p>
      <p style="margin:0;">Viele Grüße<br>Ihr {BRAND}-Team</p>"""

    msg = EmailMessage()
    msg["Subject"] = _header_safe(f"Ihre Anfrage ist eingegangen – {title}")
    msg["From"] = formataddr((BRAND, cfg.sender))
    msg["To"] = formataddr((_header_safe(name), lead["email"]))
    msg["Reply-To"] = cfg.admin
    msg["Message-ID"] = make_msgid(domain=cfg.sender.split("@")[-1])
    msg.set_content(text)
    msg.add_alternative(_html_page("Ihre Anfrage ist eingegangen", body), subtype="html")
    return msg


def admin_notification(lead: dict, cfg: mailer.MailConfig) -> EmailMessage:
    p = lead["parcel"]
    contact = [
        ("Name", lead["name"]),
        ("E-Mail", lead["email"]),
        ("Telefon", lead.get("phone") or "–"),
        ("Rolle", ROLE_LABELS.get(lead.get("role"), lead.get("role") or "–")),
        ("Einwilligung", f"erteilt am {lead['consent_at']} (UTC)" if lead.get("consent_at") else "–"),
    ]
    facts = _area_facts(lead)
    links = _map_links(lead) + [("Alle Anfragen", f"{_public_url()}/admin")]
    title = _area_title(lead)
    size = ""
    if p:
        ha = p.get("suitable_ha") if p.get("suitable_ha") is not None else p["area_ha"]
        size = f" – {_de(ha, 1)} ha"

    text = (f"Neue Anfrage #{lead['id']} vom {lead['created_at']} (UTC)\n\n"
            f"Kontakt\n{_text_facts(contact)}\n\n"
            f"Fläche\n{_text_facts(facts)}\n\n"
            + "\n".join(f"{k}: {v}" for k, v in links)
            + ("\n\nDie Geometrie der Fläche hängt als GeoJSON an (z. B. in QGIS öffnen)." if p and p.get("geometry") else "")
            + "\n\nAntworten auf diese Mail gehen direkt an den Anfragenden.\n")

    link_html = " &middot; ".join(
        f'<a href="{html.escape(url)}" style="color:#2D5A3D;">{html.escape(label)}</a>' for label, url in links)
    body = f"""
      <h1 style="margin:0 0 4px;font-family:Georgia,serif;font-size:22px;color:#1F3D2B;">Neue Anfrage #{lead['id']}</h1>
      <p style="margin:0 0 16px;color:#6B6F63;">{html.escape(str(lead['created_at']))} (UTC)</p>
      <h2 style="margin:0;font-family:Georgia,serif;font-size:17px;color:#1F3D2B;">Kontakt</h2>
      {_html_facts(contact)}
      <h2 style="margin:0;font-family:Georgia,serif;font-size:17px;color:#1F3D2B;">Fläche</h2>
      {_html_facts(facts)}
      <p style="margin:0 0 12px;">{link_html}</p>
      <p style="margin:0;font-size:13px;color:#6B6F63;">Antworten auf diese Mail gehen direkt an den Anfragenden.
        {"Die Geometrie hängt als GeoJSON an." if p and p.get("geometry") else ""}</p>"""

    msg = EmailMessage()
    msg["Subject"] = _header_safe(f"Neue Anfrage #{lead['id']}: {title}{size}")
    msg["From"] = formataddr((f"{BRAND} Anfragen", cfg.sender))
    msg["To"] = cfg.admin
    msg["Reply-To"] = formataddr((_header_safe(lead["name"]), lead["email"]))
    msg["Message-ID"] = make_msgid(domain=cfg.sender.split("@")[-1])
    msg.set_content(text)
    msg.add_alternative(_html_page(f"Neue Anfrage #{lead['id']}", body), subtype="html")

    if p and p.get("geometry"):
        feature = {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "geometry": p["geometry"],
                "properties": {k: v for k, v in p.items() if k != "geometry"} | {"lead_id": lead["id"]},
            }],
        }
        msg.add_attachment(json.dumps(feature, ensure_ascii=False).encode("utf-8"),
                           maintype="application", subtype="geo+json",
                           filename=f"anfrage-{lead['id']}.geojson")
    return msg


# ---------------------------------------------------------------------------
# Entry point (runs as a background task after the lead is stored)
# ---------------------------------------------------------------------------
def notify_new_lead(lead_id: int) -> None:
    """Send both e-mails for a lead and record the outcome in the database."""
    lead = get_lead(lead_id)
    if lead is None:
        return
    cfg = mailer.config()
    errors = []
    for build in (admin_notification, owner_confirmation):
        try:
            mailer.send(build(lead, cfg))
        except Exception as exc:          # the lead is stored either way — record and move on
            print(f"[MAIL] lead #{lead_id}: {build.__name__} failed — {exc}")
            errors.append(f"{build.__name__}: {exc}")
    record_notification(lead_id, "; ".join(errors) or None)


# ---------------------------------------------------------------------------
# PDF report ("Flächenbericht") for the requester
# ---------------------------------------------------------------------------
def report_mail(email: str, assessment: dict, pdf: bytes, cfg: mailer.MailConfig) -> EmailMessage:
    title = assessment["title"]
    text = f"""Guten Tag,

im Anhang finden Sie Ihren Flächenbericht für {title}.

Er zeigt Ihre Fläche im Luftbild, die Eignung für einen Solarpark, die
geschätzte Pacht und was dafür bzw. dagegen spricht.

Möchten Sie, dass wir uns Ihre Fläche persönlich ansehen? Wählen Sie
sie auf {_public_url()} und klicken Sie auf „Persönliche Einschätzung
anfragen“.

Sie erhalten diese E-Mail, weil der Bericht auf unserer Website für diese
Adresse angefordert wurde. Wir senden Ihnen darüber hinaus keine Werbung.

Viele Grüße
Ihr {BRAND}-Team

--
Impressum: {_public_url()}/impressum.html
Datenschutz: {_public_url()}/datenschutz.html
"""
    body = f"""
      <h1 style="margin:0 0 12px;font-family:Helvetica,Arial,sans-serif;font-size:24px;color:#16402A;">Ihr Flächenbericht</h1>
      <p style="margin:0 0 12px;">Guten Tag,</p>
      <p style="margin:0 0 12px;">im Anhang finden Sie Ihren Bericht für <strong>{html.escape(title)}</strong>:
        Luftbild, Eignung für einen Solarpark, geschätzte Pacht und was dafür bzw. dagegen spricht.</p>
      <p style="margin:0 0 20px;">Möchten Sie, dass wir uns Ihre Fläche persönlich ansehen? Wählen Sie sie auf
        <a href="{_public_url()}" style="color:#2E8B4A;">{html.escape(_public_url())}</a> und klicken Sie auf
        &bdquo;Pers&ouml;nliche Einsch&auml;tzung anfragen&ldquo;.</p>
      <p style="margin:0 0 20px;font-size:12px;color:#6A766F;">Sie erhalten diese E-Mail, weil der Bericht auf unserer
        Website f&uuml;r diese Adresse angefordert wurde. Wir senden Ihnen dar&uuml;ber hinaus keine Werbung.</p>
      <p style="margin:0;">Viele Gr&uuml;&szlig;e<br>Ihr {BRAND}-Team</p>"""

    msg = EmailMessage()
    msg["Subject"] = _header_safe(f"Ihr Flächenbericht – {title}")
    msg["From"] = formataddr((BRAND, cfg.sender))
    msg["To"] = email
    msg["Reply-To"] = cfg.admin
    msg["Message-ID"] = make_msgid(domain=cfg.sender.split("@")[-1])
    msg.set_content(text)
    msg.add_alternative(_html_page("Ihr Flächenbericht", body), subtype="html")
    msg.add_attachment(pdf, maintype="application", subtype="pdf", filename="Arvolt-Flaechenbericht.pdf")
    return msg
