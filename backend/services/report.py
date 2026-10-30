"""
Service: PDF report ("Flächenbericht") for one or several Flurstücke

Built from the result of flurstueck_service.assess_flurstuecke():

  - aerial image of the selection (state orthophotos) with the
    Flurstücke outlined and numbered
  - key figures: suitability, suitable area, lease per year and over
    the contract term
  - table of the Flurstücke, plain-language facts (grid, EEG, terrain …)
  - next steps, disclaimer and data sources

Fonts: Plus Jakarta Sans (OFL), shipped as TTF in backend/assets/fonts.
"""

from __future__ import annotations

import io
import math
from datetime import date
from pathlib import Path

import geopandas as gpd
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import shape

from services.aerial import aerial

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONTS = ASSETS / "fonts"
LOGO = Path(__file__).resolve().parent.parent.parent / "frontend" / "img" / "icon-192.png"
PUBLIC_URL_HINT = "arvolt.de"
LEASE_YEARS = 25
HOUSEHOLD_KWH = 3_500

# Palette (same as the website)
FOREST = (0x16, 0x40, 0x2A)
MOSS = (0x2E, 0x8B, 0x4A)
MINT = (0xDD, 0xF1, 0xDA)
MINT_SOFT = (0xEE, 0xF7, 0xEC)
PANEL = (0x1B, 0x26, 0x32)
GOLD = (0xF7, 0xBE, 0x16)
INK = (0x14, 0x20, 0x19)
INK2 = (0x3D, 0x4B, 0x43)
MUTED = (0x6A, 0x76, 0x6F)
BORDER = (0xE2, 0xE7, 0xDD)
STATUS_COLOURS = {"good": (0x2E, 0x8B, 0x4A), "ok": (0xB7, 0x79, 0x1F),
                  "warn": (0xB8, 0x3A, 0x2E), "neutral": (0x6A, 0x76, 0x6F)}
RATING_LABEL = {"high": "hoch", "medium": "mittel", "low": "gering"}


# ---------------------------------------------------------------------------
# Formatting (German)
# ---------------------------------------------------------------------------
def _de(value: float, decimals: int = 0) -> str:
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "§").replace(".", ",").replace("§", ".")


def _euro(value: float) -> str:
    if value >= 1_000_000:
        return f"{_de(value / 1_000_000, 2)} Mio. €"
    return f"{_de(value)} €"


def _compass(deg: float) -> str:
    names = ["Norden", "Nordosten", "Osten", "Südosten", "Süden", "Südwesten", "Westen", "Nordwesten"]
    return names[round((deg % 360) / 45) % 8]


# ---------------------------------------------------------------------------
# Facts — same wording as the website (frontend/js/land.js factsHtml)
# ---------------------------------------------------------------------------
def facts(d: dict) -> list[tuple[str, str, str]]:
    """(status, title, text) rows for a suitable selection."""
    rows = []
    if d.get("grid_km") is None:
        rows.append(("warn", "Netzanschluss", "Kein Umspannwerk ≥ 110 kV im Umkreis von 25 km gefunden."))
    else:
        name = d.get("substation_name") or "Umspannwerk"
        kv = f" ({_de(d['substation_kv'])} kV)" if d.get("substation_kv") else ""
        status = "good" if d["grid_km"] <= 2 else "ok" if d["grid_km"] <= 6 else "warn"
        rows.append((status, "Netzanschluss", f"{_de(d['grid_km'], 1)} km bis {name}{kv}"))

    eeg = d.get("eeg_pct") or 0
    corridor = d.get("corridor_pct", eeg) or 0
    ba = d.get("ba_pct")                                   # None = state not in our data yet
    why = []
    if corridor > 0:
        why.append(f"{_de(corridor)} % im 500-m-Korridor an Autobahn oder Bahn")
    if ba:
        why.append(f"{_de(ba)} % in einem landwirtschaftlich benachteiligten Gebiet")
    if eeg > 0:
        rows.append(("good" if eeg >= 50 else "ok", "EEG-Förderung",
                     f"{_de(eeg)} % können an EEG-Ausschreibungen teilnehmen ({', '.join(why)})."))
    elif ba is None:
        rows.append(("neutral", "EEG-Förderung", "Außerhalb des 500-m-Korridors. Ob die Fläche in einem "
                     "benachteiligten Gebiet liegt (seit 2024 bundesweit EEG-förderfähig), lässt sich im Einzelfall klären."))
    else:
        rows.append(("neutral", "EEG-Förderung", "Weder im 500-m-Korridor noch in einem benachteiligten Gebiet — "
                     "Vermarktung über einen Direktliefervertrag (PPA)."))

    if d.get("baugb_pct"):
        rows.append(("good", "Baurecht", f"{_de(d['baugb_pct'])} % sind nach § 35 BauGB privilegiert — "
                                         "dort ist kein Bebauungsplan nötig."))
    if d.get("restricted_pct"):
        rows.append(("warn", "Landschaftsschutz", f"{_de(d['restricted_pct'])} % liegen in einem "
                                                  "Landschaftsschutzgebiet — Genehmigung nur im Einzelfall."))
    else:
        rows.append(("good", "Schutzgebiete", "Kein Schutzgebiet auf der Fläche."))

    slope = d.get("slope_deg")
    if slope is not None:
        aspect = d.get("aspect_deg") or 180
        direction = _compass(aspect)
        northish = aspect >= 270 or aspect <= 90
        if slope <= 3:
            rows.append(("good", "Gelände", f"Eben ({_de(slope, 1)}° Neigung) — ideal für einen Solarpark."))
        elif slope <= 7:
            rows.append(("ok" if northish else "good", "Gelände",
                         f"Leicht nach {direction} geneigt ({_de(slope, 1)}°)"
                         + (" — etwas weniger Ertrag." if northish else ".")))
        else:
            rows.append(("warn" if northish else "ok", "Gelände",
                         f"Hang nach {direction} ({_de(slope, 1)}°)"
                         + (" — deutlich weniger Ertrag und aufwendigerer Bau." if northish
                            else " — baubar, aber aufwendiger als ebene Flächen.")))

    if (d.get("block_ha") or 0) < 5:
        rows.append(("warn", "Größe", f"Die zusammenhängende geeignete Fläche ist nur {_de(d['block_ha'], 1)} ha "
                                      "groß — unter 5 ha schwer vermarktbar."))
    elif d["suitable_ha"] < 5:
        rows.append(("good", "Größe", f"Teil einer zusammenhängenden Fläche von {_de(d['block_ha'])} ha — "
                                      "gemeinsam mit Nachbarflurstücken gut vermarktbar."))
    rows.append(("neutral", "Nutzung", d.get("landuse_label") or "Landwirtschaft"))
    if d.get("storage_rating") in ("good", "ok"):
        km = d["storage_km"]
        where = "Direkt am Umspannwerk" if km < 0.1 else f"{_de(km, 1)} km bis zum Umspannwerk"
        rows.append(("good" if d["storage_rating"] == "good" else "ok", "Batteriespeicher",
                     f"{where} — auch für einen Batteriespeicher "
                     f"{'interessant' if d['storage_rating'] == 'good' else 'möglich'} (1–5 ha genügen). "
                     "Ob Anschlusskapazität frei ist, weiß nur der Netzbetreiber."))
    return rows


# ---------------------------------------------------------------------------
# Map image
# ---------------------------------------------------------------------------
def map_image(d: dict, size: tuple[int, int] = (1600, 880)) -> Image.Image:
    """Aerial image around the selection with the Flurstücke outlined and numbered."""
    W, H = size
    geoms = gpd.GeoSeries([shape(p["geometry"]) for p in d["parcels"]], crs="EPSG:4326").to_crs("EPSG:3857")
    minx, miny, maxx, maxy = geoms.total_bounds
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    # extent with margin, matching the image aspect; at least ~250 m wide
    half_w = max((maxx - minx) * 0.75, (maxy - miny) * 0.75 * W / H, 250 / math.cos(math.radians(51)) / 2)
    half_h = half_w * H / W
    bounds = (cx - half_w, cy - half_h, cx + half_w, cy + half_h)

    base = None
    if aerial.available:
        try:
            base = aerial.image(bounds, size)
        except Exception:                       # a state service is down — draw on a plain background
            base = None
    canvas = Image.new("RGBA", size, MINT + (255,))
    if base is not None:
        canvas.alpha_composite(base)

    def px(x, y):
        return ((x - bounds[0]) / (bounds[2] - bounds[0]) * W, (bounds[3] - y) / (bounds[3] - bounds[1]) * H)

    overlay = Image.new("RGBA", size, (0, 0, 0, 0))
    o = ImageDraw.Draw(overlay)
    polygons = [g for geom in geoms for g in (geom.geoms if geom.geom_type == "MultiPolygon" else [geom])]
    for poly in polygons:
        ring = [px(x, y) for x, y in poly.exterior.coords]
        o.polygon(ring, fill=GOLD + (60,))
    canvas.alpha_composite(overlay)
    draw = ImageDraw.Draw(canvas)
    for poly in polygons:
        ring = [px(x, y) for x, y in poly.exterior.coords]
        draw.line(ring, fill=(0, 0, 0, 120), width=9, joint="curve")
        draw.line(ring, fill=GOLD + (255,), width=5, joint="curve")

    if len(d["parcels"]) > 1:                    # number labels so the table can refer to them
        font = ImageFont.truetype(str(FONTS / "PlusJakartaSans-800.ttf"), 34)
        for i, (geom, parcel) in enumerate(zip(geoms, d["parcels"]), start=1):
            x, y = px(*geom.representative_point().coords[0])
            draw.ellipse([x - 28, y - 28, x + 28, y + 28], fill=FOREST + (255,), outline=(255, 255, 255, 255), width=4)
            draw.text((x, y), str(i), font=font, fill=(255, 255, 255, 255), anchor="mm")
    return canvas.convert("RGB")


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
class _ReportPDF(FPDF):
    def __init__(self) -> None:
        super().__init__(format="A4")
        self.set_auto_page_break(auto=True, margin=22)
        self.set_margins(16, 16, 16)
        self.add_font("Jakarta", "", str(FONTS / "PlusJakartaSans-400.ttf"))
        self.add_font("Jakarta", "B", str(FONTS / "PlusJakartaSans-700.ttf"))
        self.add_font("JakartaX", "", str(FONTS / "PlusJakartaSans-800.ttf"))
        self.set_title("Arvolt Flächenbericht")
        self.set_author("Arvolt")

    def header(self) -> None:
        self.set_fill_color(*FOREST)
        self.rect(0, 0, self.w, 20, style="F")
        if LOGO.exists():
            self.image(str(LOGO), x=16, y=5, w=10, h=10)
        self.set_xy(29, 6.2)
        self.set_font("JakartaX", size=15)
        self.set_text_color(255, 255, 255)
        self.cell(40, 8, "Arvolt")
        self.set_font("Jakarta", size=9)
        self.set_text_color(*MINT)
        self.set_xy(self.w - 16 - 80, 7)
        self.cell(80, 6, f"Flächenbericht · {date.today().strftime('%d.%m.%Y')}", align="R")
        self.set_y(28)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Jakarta", size=7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 5, f"Arvolt · {PUBLIC_URL_HINT} · Grobe Einschätzung auf Basis öffentlicher Daten — kein Gutachten",
                  align="L")
        self.cell(0, 5, f"Seite {self.page_no()}/{{nb}}", align="R")

    # helpers
    def h2(self, text: str) -> None:
        self.ln(3)
        self.set_font("JakartaX", size=12.5)
        self.set_text_color(*FOREST)
        self.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")

    def para(self, text: str, size: float = 9.5, colour=INK2) -> None:
        self.set_font("Jakarta", size=size)
        self.set_text_color(*colour)
        self.multi_cell(0, size * 0.52, text, align="L", new_x="LMARGIN", new_y="NEXT")


def build_report(d: dict) -> bytes:
    """PDF bytes for an assessment (status "ok") from assess_flurstuecke()."""
    pdf = _ReportPDF()
    pdf.alias_nb_pages()
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    # Title
    pdf.set_font("JakartaX", size=20)
    pdf.set_text_color(*FOREST)
    pdf.multi_cell(0, 9, d["title"], align="L", new_x="LMARGIN", new_y="NEXT")
    sub = [f"{_de(d['area_ha'], 2)} ha", d.get("state_name") or ""]
    pdf.set_font("Jakarta", size=10)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 6, " · ".join(s for s in sub if s), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Map
    img = map_image(d)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    map_h = width * img.height / img.width
    pdf.image(buf, x=pdf.l_margin, y=pdf.get_y(), w=width, h=map_h)
    pdf.set_y(pdf.get_y() + map_h + 1)
    pdf.set_font("Jakarta", size=7)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 4, "Luftbild: Vermessungsverwaltungen der Länder (Digitale Orthophotos) · gelb: Ihre Flurstücke",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # Key figures
    if d.get("suitable"):
        rating = d.get("rating", "low")
        boxes = [
            ("Eignung", f"{round(d['parcel_score'] * 100)}/100", f"Eignung {RATING_LABEL.get(rating, rating)}"),
            ("Geeignete Fläche", f"{_de(d['suitable_ha'], 1)} ha", f"{_de(d['suitable_pct'])} % der Fläche"),
            # The number owners compare offers on leads; totals follow
            ("Pacht pro Hektar", f"{_de(d['lease_low_eur_ha'])}–{_de(d['lease_high_eur_ha'])} €", "pro Jahr, geschätzt"),
            ("Pacht pro Jahr", f"{_de(d['lease_low_total'])}–{_euro(d['lease_high_total'])}",
             f"für {_de(d['suitable_ha'], 1)} ha"),
        ]
    else:
        boxes = [("Ergebnis", "Nicht geeignet", "siehe Begründung")]
    gap = 3
    bw = (width - gap * (len(boxes) - 1)) / len(boxes)
    y0 = pdf.get_y()
    for i, (label, value, note) in enumerate(boxes):
        x = pdf.l_margin + i * (bw + gap)
        dark = i >= 2
        pdf.set_fill_color(*(PANEL if dark else MINT_SOFT))
        pdf.rect(x, y0, bw, 24, style="F", round_corners=True, corner_radius=3)
        pdf.set_xy(x + 4, y0 + 3)
        pdf.set_font("Jakarta", "B", size=7)
        pdf.set_text_color(*(GOLD if dark else MOSS))
        pdf.cell(bw - 8, 4, label.upper())
        pdf.set_xy(x + 4, y0 + 8.5)
        size = 13
        pdf.set_font("JakartaX", size=size)
        while pdf.get_string_width(value) > bw - 8 and size > 8:   # shrink long values to fit the box
            size -= 0.5
            pdf.set_font("JakartaX", size=size)
        pdf.set_text_color(*((255, 255, 255) if dark else FOREST))
        pdf.cell(bw - 8, 7, value)
        pdf.set_xy(x + 4, y0 + 16.5)
        pdf.set_font("Jakarta", size=8)
        pdf.set_text_color(*((0xD6, 0xDD, 0xD8) if dark else INK2))
        pdf.cell(bw - 8, 5, note)
    pdf.set_y(y0 + 27)

    if d.get("suitable"):
        pdf.para(f"Grobe Schätzung — das echte Angebot hängt vor allem von freier Netzkapazität ab. Über "
                 f"{LEASE_YEARS} Jahre ergäbe die Spanne nominal (nicht abgezinst, ohne Inflationsausgleich) "
                 f"{_euro(d['lease_low_total'] * LEASE_YEARS)} bis {_euro(d['lease_high_total'] * LEASE_YEARS)}.",
                 size=8.5, colour=MUTED)
        pdf.ln(1)
    if d.get("suitable") and d.get("capacity_mwp") and d.get("specific_yield_kwh_per_kwp"):
        mwh = d["capacity_mwp"] * d["specific_yield_kwh_per_kwp"]
        homes = max(100, round(mwh * 1000 / HOUSEHOLD_KWH / 100) * 100)
        pdf.para(f"Ein Solarpark hier könnte ca. {_de(d['capacity_mwp'], 1)} MWp leisten und rund "
                 f"{_de(mwh / 1000, 1)} GWh Strom pro Jahr erzeugen — genug für etwa {_de(homes)} Haushalte.")

    # Flurstücke
    pdf.h2("Ihre Flurstücke" if d["count"] > 1 else "Flurstück")
    cols = [("Nr.", 10), ("Flurstück", 26), ("Flur", 16), ("Gemarkung", width - 10 - 26 - 16 - 24 - 24),
            ("Fläche", 24), ("geeignet", 24)]
    pdf.set_font("Jakarta", "B", size=8.5)
    pdf.set_text_color(*MUTED)
    for name, w in cols:
        pdf.cell(w, 6, name, border="B", align="R" if name in ("Fläche", "geeignet") else "L")
    pdf.ln()
    pdf.set_font("Jakarta", size=9)
    pdf.set_text_color(*INK)
    for i, p in enumerate(d["parcels"], start=1):
        values = [str(i), str(p.get("number") or "–"), str(p.get("flur") if p.get("flur") is not None else "–"),
                  p.get("gemarkung") or "–", f"{_de(p['area_ha'], 2)} ha", f"{_de(p['suitable_pct'])} %"]
        for (name, w), value in zip(cols, values):
            pdf.cell(w, 6.5, value, border="B", align="R" if name in ("Fläche", "geeignet") else "L")
        pdf.ln()
    pdf.set_font("Jakarta", size=7)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 4, "Flurstückskennzeichen: " + ", ".join(d["fsks"]), new_x="LMARGIN", new_y="NEXT")

    # Facts or reasons
    if d.get("suitable"):
        pdf.h2("Was für Ihre Fläche spricht — und was zu beachten ist")
        rows = facts(d)
    else:
        pdf.h2("Warum die Fläche nicht geeignet ist")
        rows = [("warn", "Nicht geeignet", r) for r in d.get("reasons", [])]
    for status, title, text in rows:
        if pdf.get_y() > pdf.h - 32:
            pdf.add_page()
        y = pdf.get_y() + 1
        pdf.set_fill_color(*STATUS_COLOURS[status])
        pdf.ellipse(pdf.l_margin, y + 0.6, 3, 3, style="F")
        pdf.set_xy(pdf.l_margin + 6, y)
        pdf.set_font("Jakarta", "B", size=9.5)
        pdf.set_text_color(*FOREST)
        pdf.cell(34, 5, title)
        pdf.set_font("Jakarta", size=9.5)
        pdf.set_text_color(*INK2)
        pdf.multi_cell(width - 40, 5, text, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(0.8)

    # Next steps
    if pdf.get_y() > pdf.h - 75:
        pdf.add_page()
    pdf.ln(3)
    y0 = pdf.get_y()
    steps = [
        f"Persönliche Einschätzung anfragen: auf {PUBLIC_URL_HINT} Ihr Flurstück wählen und „Persönliche "
        "Einschätzung anfragen“ klicken. Ihre Daten gehen erst nach Ihrer Zustimmung an Projektierer.",
        "Angebote vergleichen: Pacht pro Hektar, Laufzeit, Inflationsausgleich, Zahlungen schon in der Planungsphase.",
        "Pachtvertrag vor der Unterschrift prüfen lassen, z. B. durch Landwirtschaftskammer, Bauernverband oder Anwalt "
        "(Rückbaubürgschaft, Grundbuch-Dienstbarkeit, steuerliche Folgen).",
    ]
    pdf.set_fill_color(*MINT_SOFT)
    pdf.rect(pdf.l_margin, y0, width, 8 + len(steps) * 11, style="F", round_corners=True, corner_radius=3)
    pdf.set_xy(pdf.l_margin + 5, y0 + 4)
    pdf.set_font("JakartaX", size=11.5)
    pdf.set_text_color(*FOREST)
    pdf.cell(0, 6, "Nächste Schritte", new_x="LMARGIN", new_y="NEXT")
    for i, text in enumerate(steps, start=1):
        y = pdf.get_y() + 1.5
        pdf.set_fill_color(*GOLD)
        pdf.ellipse(pdf.l_margin + 5, y, 5.5, 5.5, style="F")
        pdf.set_xy(pdf.l_margin + 5, y + 0.4)
        pdf.set_font("JakartaX", size=8)
        pdf.set_text_color(*FOREST)
        pdf.cell(5.5, 5, str(i), align="C")
        pdf.set_xy(pdf.l_margin + 13, y)
        pdf.set_font("Jakarta", size=9)
        pdf.set_text_color(*INK2)
        pdf.multi_cell(width - 18, 4.6, text, align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(max(pdf.get_y(), y0 + 8 + len(steps) * 11) + 4)

    # Disclaimer + sources
    pdf.para("Hinweis: Dieser Bericht ist eine automatische, grobe Einschätzung auf Basis öffentlicher Daten — kein "
             "Gutachten und keine Rechts-, Steuer- oder Anlageberatung. Die Pachtschätzung beruht auf üblichen "
             "Marktspannen; das tatsächliche Angebot hängt u. a. von freier Netzkapazität, der Gemeinde und der "
             "Projektgröße ab.", size=7.5, colour=MUTED)
    pdf.ln(1)
    pdf.para("Daten: Liegenschaftskataster (ALKIS) und Luftbilder © Vermessungsverwaltungen der Länder · "
             + " · ".join(d.get("attribution") or []) + " · Schutzgebiete © BfN · Infrastruktur © OpenStreetMap-"
             "Mitwirkende · Höhenmodell Copernicus DEM © DLR/Airbus · Sonnenertrag PVGIS © EU JRC · "
             "CORINE Land Cover © EU/Copernicus", size=6.5, colour=MUTED)
    return bytes(pdf.output())
