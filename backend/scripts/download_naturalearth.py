"""
Country borders and major cities around Germany for the map labels.

basemap.de (the label source) covers Germany only.  For the neighbouring
countries the map uses Natural Earth (public domain): land borders
between countries and populated places, clipped to Central Europe and
written as one small GeoJSON for MapLibre.

    .venv/bin/python scripts/download_naturalearth.py
    → ../frontend/data/europe-labels.geojson  (≈ 200 KB)
"""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

BASE = "/vsizip//vsicurl/https://naciscdn.org/naturalearth/10m/cultural"
BORDERS = f"{BASE}/ne_10m_admin_0_boundary_lines_land.zip"
PLACES = f"{BASE}/ne_10m_populated_places.zip"    # full version: has German names
REGION = box(-2.0, 43.5, 25.0, 58.5)          # lon/lat window around Germany
MIN_POP = 150_000                              # foreign cities shown
OUT = Path(__file__).resolve().parent.parent.parent / "frontend" / "data" / "europe-labels.geojson"


def main() -> None:
    borders = gpd.read_file(BORDERS).to_crs("EPSG:4326")
    borders = gpd.clip(borders, REGION)[["geometry"]].assign(kind="border")
    borders["geometry"] = borders.geometry.simplify(0.002)

    places = gpd.read_file(PLACES).to_crs("EPSG:4326")
    places.columns = [c.lower() if c != "geometry" else c for c in places.columns]
    places = places[places.geometry.within(REGION)]
    # German places come from basemap.de; only neighbours here
    places = places[(places["adm0_a3"] != "DEU") & ((places["pop_max"] >= MIN_POP) | (places["adm0cap"] == 1))]
    german = places["name_de"].where(places["name_de"].notna() & (places["name_de"] != ""), places["name"])
    places = places.assign(kind="city", name=german, rank=places["scalerank"],
                           capital=(places["adm0cap"] == 1).astype(int))[["kind", "name", "rank", "capital", "geometry"]]

    out = pd.concat([borders, places], ignore_index=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = json.loads(gpd.GeoDataFrame(out, crs="EPSG:4326").to_json(drop_id=True))
    for f in data["features"]:          # trim coordinate precision (~10 m)
        f["geometry"] = json.loads(json.dumps(f["geometry"]), parse_float=lambda v: round(float(v), 4))
    OUT.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{len(borders)} border lines, {len(places)} cities → {OUT} ({OUT.stat().st_size / 1e3:.0f} KB)")


if __name__ == "__main__":
    main()
