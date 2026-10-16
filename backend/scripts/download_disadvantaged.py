"""
Download the "benachteiligte Gebiete" (agriculturally disadvantaged areas)
in which ground-mounted PV on arable land and grassland may bid in EEG
tenders.

Since Solarpaket I (in force 16 May 2024) these areas are open for EEG
tenders nationwide unless a state opts out (§ 37c EEG).  § 3 Nr. 7 EEG 2023
counts both the old delimitation (Directive 86/465/EEC, 1997) and the new
one (Art. 32 Regulation (EU) 1305/2013, 2019+).

There is no nationwide dataset; each state publishes its own:

  BY  Bayerisches Landesamt für Umwelt — EEG 2023 Kulisse a) + b)   CC BY 4.0
  HE  Hessisches Wirtschaftsministerium — Kulisse a) + b) minus
      protected areas (which the pipeline excludes anyway)
  NW  Landwirtschaftskammer NRW — new delimitation b) only          dl-de/by-2-0

Result: data/vector/benachteiligte_gebiete.gpkg
  layer "areas"     state, geometry (EPSG:3035), split into 10 km tiles
                    so bounding-box reads stay fast
  layer "coverage"  one row per state: attribution, delimitation note

    .venv/bin/python scripts/download_disadvantaged.py
"""

from __future__ import annotations

import io
import sys
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd
import shapely
from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services.geo_data import METRIC_CRS, VECTOR_DIR  # noqa: E402

OUT = VECTOR_DIR / "benachteiligte_gebiete.gpkg"
TILE_M = 10_000

SOURCES = {
    "BY": {
        "url": "https://www.lfu.bayern.de/gdi/download/benacht_gebiet/PV_Foerderkulisse_benachteiligte_Gebiete_EEG.zip",
        "shp": "benachgebeeg23.shp",
        "attribution": "Benachteiligte Gebiete: © Bayerisches Landesamt für Umwelt, CC BY 4.0",
        "note": "EEG 2023 § 3 Nr. 7 a) und b)",
    },
    "HE": {
        "url": "https://landesplanung.hessen.de/sites/landesplanung.hessen.de/files/2024-06/"
               "Shapefiles_Freifl%C3%A4chensolaranlagen_Nutzung_Quellenangaben.zip",
        "shp": "Restflaeche_für_Photovoltaik.shp",
        "attribution": "Benachteiligte Gebiete: © Hessisches Ministerium für Wirtschaft, Energie, Verkehr, "
                       "Wohnen und ländlichen Raum",
        "note": "EEG 2023 § 3 Nr. 7 a) und b), abzüglich Schutzgebiete",
    },
    "NW": {
        "url": "https://www.opengeodata.nrw.de/produkte/umwelt_klima/bodennutzung/landwirtschaft/"
               "BENA_EPSG25832_Shape.zip",
        "shp": "V_OD_BENA.shp",
        "attribution": "Benachteiligte Gebiete: © Landwirtschaftskammer NRW, dl-de/by-2-0",
        "note": "neue Abgrenzung (EEG 2023 § 3 Nr. 7 b)); alte Abgrenzung von 1997 fehlt",
    },
}


def _tiles(geom, size: float):
    minx, miny, maxx, maxy = geom.bounds
    x = minx - minx % size
    while x < maxx:
        y = miny - miny % size
        while y < maxy:
            yield box(x, y, x + size, y + size)
            y += size
        x += size


def load_state(state: str, spec: dict, client: httpx.Client) -> gpd.GeoDataFrame:
    print(f"{state}: downloading {spec['url'].split('/')[-1][:60]} …")
    resp = client.get(spec["url"])
    resp.raise_for_status()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        zf.extractall(tmp)
        shp = next(Path(tmp).rglob(spec["shp"]))
        gdf = gpd.read_file(shp, engine="pyogrio")
    gdf = gdf.to_crs(METRIC_CRS)
    merged = shapely.make_valid(gdf.union_all())

    pieces = []
    for tile in _tiles(merged, TILE_M):
        part = merged.intersection(tile)
        if not part.is_empty and part.area > 1:
            pieces.append(part)
    out = gpd.GeoDataFrame({"state": [state] * len(pieces)}, geometry=pieces, crs=METRIC_CRS).explode(index_parts=False)
    out = out[out.geom_type.isin(["Polygon", "MultiPolygon"])]
    print(f"{state}: {len(out)} polygons, {out.area.sum() / 1e6:,.0f} km²")
    return out


def main() -> None:
    frames, coverage = [], []
    with httpx.Client(timeout=300, follow_redirects=True, headers={"User-Agent": "Arvolt-data/1.0"}) as client:
        for state, spec in SOURCES.items():
            frames.append(load_state(state, spec, client))
            coverage.append({"state": state, "attribution": spec["attribution"], "note": spec["note"]})

    areas = pd.concat(frames, ignore_index=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    areas.to_file(OUT, layer="areas", driver="GPKG", engine="pyogrio")
    pd.DataFrame(coverage).pipe(lambda df: gpd.GeoDataFrame(df, geometry=[None] * len(df), crs=METRIC_CRS)) \
        .to_file(OUT, layer="coverage", driver="GPKG", engine="pyogrio")
    print(f"→ {OUT} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
