#!/usr/bin/env python3
"""
Download the Copernicus DEM (GLO-30, 30 m) tiles covering Germany.

Usage
─────
    cd backend/
    .venv/bin/python scripts/download_dem.py          # ~70 tiles, ~2 GB

Re-running skips tiles that are already complete.

What it does
────────────
1. Lists all 1° × 1° tiles in Germany's bounding box
2. Keeps tiles that contain German land — detected via the BfN
   protected-areas layer (Schutzgebiete exist in every German 1° tile),
   so tiles covering only neighbouring countries or sea are skipped
3. Downloads each tile (Cloud-Optimised GeoTIFF, EPSG:4326) from the
   public AWS bucket to data/raster/dem/

Note: the Copernicus DEM is a surface model (DSM) — buildings and trees
are included.  On farmland, the only land we score, that is negligible.

Data source
───────────
Copernicus DEM GLO-30 — © DLR e.V. 2010-2014 and © Airbus Defence and
Space GmbH 2014-2018, provided under COPERNICUS by the European Union and
ESA; all rights reserved.  Free for any use.
https://registry.opendata.aws/copernicus-dem/
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import geopandas as gpd
import httpx
import pyogrio
from shapely.geometry import box

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from services.terrain import DEM_DIR, tile_name  # noqa: E402

BUCKET_URL = "https://copernicus-dem-30m.s3.amazonaws.com"
PROTECTED_FILE = BACKEND_DIR / "data" / "vector" / "protected_areas.gpkg"

# Germany: lat 47.27–55.06, lon 5.87–15.04 → 1° tiles by lower-left corner
LATS = range(47, 55)
LONS = range(5, 15)


def tiles_with_german_land() -> list[tuple[int, int]]:
    if not PROTECTED_FILE.exists():
        sys.exit(f"Need {PROTECTED_FILE} to detect German tiles — run download_protected_areas.py first")

    crs = pyogrio.read_info(PROTECTED_FILE)["crs"]
    tiles = []
    for lat in LATS:
        for lon in LONS:
            cell = gpd.GeoSeries([box(lon, lat, lon + 1, lat + 1)], crs="EPSG:4326").to_crs(crs)
            hits = pyogrio.read_dataframe(
                PROTECTED_FILE, bbox=tuple(cell.total_bounds), read_geometry=False, max_features=1,
            )
            if len(hits):
                tiles.append((lat, lon))
    return tiles


def download(client: httpx.Client, lat: int, lon: int) -> str:
    name = tile_name(lat, lon)
    target = DEM_DIR / f"{name}.tif"
    url = f"{BUCKET_URL}/{name}/{name}.tif"

    head = client.head(url)
    if head.status_code in (403, 404):
        return "missing"           # no tile (sea) in the bucket
    head.raise_for_status()
    size = int(head.headers["content-length"])
    if target.exists() and target.stat().st_size == size:
        return "cached"

    tmp = target.with_suffix(".part")
    with client.stream("GET", url) as resp, tmp.open("wb") as fh:
        resp.raise_for_status()
        for chunk in resp.iter_bytes(1 << 20):
            fh.write(chunk)
    tmp.replace(target)
    return f"{size / 1e6:.0f} MB"


def main() -> None:
    DEM_DIR.mkdir(parents=True, exist_ok=True)
    tiles = tiles_with_german_land()
    print(f"{len(tiles)} tiles with German land", flush=True)

    t0 = time.time()
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        for i, (lat, lon) in enumerate(tiles, 1):
            for attempt in range(3):
                try:
                    status = download(client, lat, lon)
                    break
                except httpx.HTTPError as exc:
                    status = f"error: {exc}"
                    time.sleep(2 * (attempt + 1))
            print(f"[{i:>2}/{len(tiles)}] N{lat} E{lon:03d}: {status}", flush=True)

    total = sum(f.stat().st_size for f in DEM_DIR.glob("*.tif")) / 1e9
    print(f"\nDone in {(time.time() - t0) / 60:.1f} min — {total:.2f} GB in {DEM_DIR}")


if __name__ == "__main__":
    main()
