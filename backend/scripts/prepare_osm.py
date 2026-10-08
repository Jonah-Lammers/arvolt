#!/usr/bin/env python3
"""
Extract infrastructure layers from an OpenStreetMap extract into
data/vector/infrastructure.gpkg.

Usage
─────
    cd backend/

    # 1. Download the Germany extract (~4.6 GB) from Geofabrik
    curl -L -C - -o data/osm/germany-latest.osm.pbf \\
        https://download.geofabrik.de/europe/germany-latest.osm.pbf

    # 2. Extract layers (one-time, ~20–40 min for Germany)
    .venv/bin/python scripts/prepare_osm.py data/osm/germany-latest.osm.pbf

    # The .pbf can be deleted afterwards.

Output layers (EPSG:3035)
─────────────────────────
roads        highway ∈ {motorway, trunk, primary, secondary, tertiary}
             → splits farmland into realistic parcels; motorways define
               the EEG 500 m corridor and the BauGB 200 m privilege
railways     railway = rail, without sidings/yards (service=*)
             → parcel splitting, EEG corridor; usage=main → BauGB privilege
substations  power = substation with max voltage ≥ 110 kV, as points
             → grid-connection distance

Data source
───────────
© OpenStreetMap contributors, ODbL 1.0 — via Geofabrik GmbH
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio

OUTPUT_FILE = Path(__file__).resolve().parent.parent / "data" / "vector" / "infrastructure.gpkg"
TARGET_CRS = "EPSG:3035"

ROAD_CLASSES = ("motorway", "trunk", "primary", "secondary", "tertiary")
MIN_SUBSTATION_VOLTAGE = 110_000   # volts — Umspannwerke for utility-scale PV

# Extra OSM keys we need as columns, per GDAL OSM layer
_EXTRA_ATTRIBUTES = {
    "points":        ["power", "voltage", "substation"],
    "lines":         ["usage", "service", "power", "voltage", "substation"],
    "multipolygons": ["power", "voltage", "substation"],
}


# ---------------------------------------------------------------------------
# GDAL OSM driver configuration
# ---------------------------------------------------------------------------
def _write_osmconf() -> Path:
    """
    Copy GDAL's default osmconf.ini and add the keys we need as real
    columns.  Also treat closed `power=*` ways as polygons, otherwise
    substation outlines end up as lines.
    """
    default = Path(pyogrio.__file__).parent / "gdal_data" / "osmconf.ini"
    if not default.exists():
        sys.exit(f"Cannot find GDAL's osmconf.ini at {default}")

    text = default.read_text()
    text = re.sub(
        r"^(closed_ways_are_polygons=.*)$", r"\1,power",
        text, count=1, flags=re.M,
    )

    # Add extra attributes inside each [section]
    out, section = [], None
    for line in text.splitlines():
        header = re.match(r"^\[(\w+)\]", line)
        if header:
            section = header.group(1)
        if line.startswith("attributes=") and section in _EXTRA_ATTRIBUTES:
            existing = line.split("=", 1)[1].split(",")
            extra = [a for a in _EXTRA_ATTRIBUTES[section] if a not in existing]
            line = "attributes=" + ",".join(existing + extra)
        out.append(line)

    path = Path(tempfile.gettempdir()) / "solarcheck_osmconf.ini"
    path.write_text("\n".join(out) + "\n")
    return path


def _read(pbf: Path, layer: str, where: str, columns: list[str]) -> gpd.GeoDataFrame:
    t0 = time.time()
    print(f"  reading {layer:<14} where {where[:70]}…", flush=True)
    gdf = gpd.read_file(pbf, layer=layer, where=where, columns=columns, engine="pyogrio")
    print(f"    → {len(gdf):,} features in {time.time() - t0:.0f} s", flush=True)
    return gdf


# ---------------------------------------------------------------------------
# Layer extraction
# ---------------------------------------------------------------------------
def extract_roads(pbf: Path) -> gpd.GeoDataFrame:
    classes = ", ".join(f"'{c}'" for c in ROAD_CLASSES)
    gdf = _read(pbf, "lines", f"highway IN ({classes})", ["highway"])
    return gdf[["highway", "geometry"]]


def extract_railways(pbf: Path) -> gpd.GeoDataFrame:
    gdf = _read(pbf, "lines", "railway = 'rail' AND service IS NULL", ["railway", "usage"])
    return gdf[["usage", "geometry"]]


def _max_voltage(value) -> float | None:
    """'110000;20000' → 110000.0  (OSM uses ';' for multiple voltages)."""
    if not isinstance(value, str):
        return None
    volts = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", value)]
    return max(volts) if volts else None


def extract_substations(pbf: Path) -> gpd.GeoDataFrame:
    cols = ["name", "power", "voltage", "substation"]
    parts = [
        _read(pbf, "points", "power = 'substation'", cols),
        _read(pbf, "multipolygons", "power = 'substation'", cols),
        _read(pbf, "lines", "power = 'substation'", cols),   # unclosed/odd outlines
    ]
    gdf = pd.concat([p.to_crs(TARGET_CRS) for p in parts if not p.empty], ignore_index=True)
    gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=TARGET_CRS)

    gdf["voltage_kv"] = gdf["voltage"].map(_max_voltage) / 1_000
    gdf = gdf[gdf["voltage_kv"] >= MIN_SUBSTATION_VOLTAGE / 1_000].copy()
    gdf["geometry"] = gdf.geometry.representative_point()
    return gdf[["name", "voltage_kv", "geometry"]].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pbf", type=Path, help="OSM .pbf extract (e.g. germany-latest.osm.pbf)")
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE, help="Output GeoPackage")
    args = parser.parse_args()
    output: Path = args.output

    if not args.pbf.exists():
        sys.exit(f"File not found: {args.pbf}")

    # Larger in-memory node index → much faster on big extracts
    os.environ.setdefault("OSM_MAX_TMPFILE_SIZE", "4000")
    pyogrio.set_gdal_config_options({
        "OSM_CONFIG_FILE": str(_write_osmconf()),
        "OSM_MAX_TMPFILE_SIZE": os.environ["OSM_MAX_TMPFILE_SIZE"],
    })

    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()

    t0 = time.time()
    for name, extract in [
        ("substations", extract_substations),
        ("railways", extract_railways),
        ("roads", extract_roads),
    ]:
        print(f"[{name}]", flush=True)
        gdf = extract(args.pbf).to_crs(TARGET_CRS)
        gdf.to_file(output, layer=name, driver="GPKG", engine="pyogrio")
        print(f"  saved {len(gdf):,} {name}", flush=True)

    size_mb = output.stat().st_size / 1e6
    print(f"\nDone in {(time.time() - t0) / 60:.1f} min → {output} ({size_mb:.0f} MB)")


if __name__ == "__main__":
    main()
