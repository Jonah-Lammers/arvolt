#!/usr/bin/env python3
"""
Download the German federal state boundaries (BKG VG2500) and save them
as data/vector/laender.gpkg.  Used to route cadastral (Flurstück)
requests to the right state service.

Usage
─────
    cd backend/
    .venv/bin/python scripts/download_admin.py      # ~3.6 MB download

Data source
───────────
© GeoBasis-DE / BKG (2024), Verwaltungsgebiete 1:2 500 000 (VG2500),
Datenlizenz Deutschland – Namensnennung – Version 2.0
https://gdz.bkg.bund.de
"""

from __future__ import annotations

import io
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import httpx

URL = "https://daten.gdz.bkg.bund.de/produkte/vg/vg2500/aktuell/vg2500_12-31.utm32s.gpkg.zip"
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "vector" / "laender.gpkg"

# Official two-letter state codes by AGS prefix
STATE_CODES = {
    "01": "SH", "02": "HH", "03": "NI", "04": "HB", "05": "NW", "06": "HE",
    "07": "RP", "08": "BW", "09": "BY", "10": "SL", "11": "BE", "12": "BB",
    "13": "MV", "14": "SN", "15": "ST", "16": "TH",
}


def main() -> None:
    print(f"Downloading {URL} …")
    resp = httpx.get(URL, timeout=120, follow_redirects=True)
    resp.raise_for_status()

    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        zf.extractall(tmp)
        gpkg = next(Path(tmp).rglob("*.gpkg"))
        gdf = gpd.read_file(gpkg, layer="vg2500_lan")

    gdf["ags"] = gdf["AGS"].astype(str).str.zfill(2)
    gdf["state"] = gdf["ags"].map(STATE_CODES)
    gdf = gdf[["state", "GEN", "geometry"]].rename(columns={"GEN": "name"})
    gdf = gdf.dissolve(by="state", as_index=False).to_crs("EPSG:3035")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(OUTPUT, layer="laender", driver="GPKG")
    print(f"Saved {len(gdf)} states → {OUTPUT}")


if __name__ == "__main__":
    main()
