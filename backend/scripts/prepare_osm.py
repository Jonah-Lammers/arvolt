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

    # 2. Extract layers (one-time, ~70 min for Germany — substations take
    #    longest because GDAL assembles every OSM polygon)
    .venv/bin/python scripts/prepare_osm.py data/osm/germany-latest.osm.pbf

    # Rebuild only some layers in an existing GeoPackage
    .venv/bin/python scripts/prepare_osm.py data/osm/germany-latest.osm.pbf --layers roads

    # The .pbf can be deleted afterwards.

Output layers (EPSG:3035)
─────────────────────────
roads        highway ∈ {motorway, trunk, primary, secondary, tertiary,
                        unclassified}
             → splits farmland into realistic parcels; motorways define
               the EEG 500 m corridor and the BauGB 200 m privilege
railways     railway = rail, without sidings/yards (service=*)
             → parcel splitting, EEG corridor; usage=main → BauGB privilege
substations  power = substation with max voltage ≥ 110 kV, as points,
             without railway traction substations (16.7 Hz Bahnstrom —
             no grid connection possible there)
             → grid-connection distance

Data source
───────────
© OpenStreetMap contributors, ODbL 1.0 — via Geofabrik GmbH
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio

OUTPUT_FILE = Path(__file__).resolve().parent.parent / "data" / "vector" / "infrastructure.gpkg"
TARGET_CRS = "EPSG:3035"

# unclassified = minor public roads between villages; in eastern Germany
# they are often the only boundary between very large fields
ROAD_CLASSES = ("motorway", "trunk", "primary", "secondary", "tertiary", "unclassified")
MIN_SUBSTATION_VOLTAGE = 110_000   # volts — Umspannwerke for utility-scale PV

# Railway traction substations feed the separate 16.7 Hz Bahnstrom grid
TRACTION_NAME = re.compile(r"bahnstrom|unterwerk|umformer|umrichter", re.I)

# Extra OSM keys we need as columns, per GDAL OSM layer
_SUBSTATION_KEYS = ["power", "voltage", "substation", "frequency", "operator"]
_EXTRA_ATTRIBUTES = {
    "points":        _SUBSTATION_KEYS,
    "lines":         ["usage", "service"] + _SUBSTATION_KEYS,
    "multipolygons": _SUBSTATION_KEYS,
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


def _is_traction(row: pd.Series) -> bool:
    """True for railway (16.7 Hz) substations — unusable for PV."""
    if row.get("substation") == "traction":
        return True
    freq = str(row.get("frequency") or "")
    if ("16.7" in freq or "16,7" in freq) and "50" not in freq:
        return True
    text = f"{row.get('name') or ''} {row.get('operator') or ''}"
    return bool(TRACTION_NAME.search(text)) or "DB Energie" in text


def extract_substations(pbf: Path) -> gpd.GeoDataFrame:
    cols = ["name"] + _SUBSTATION_KEYS
    parts = [
        _read(pbf, "points", "power = 'substation'", cols),
        _read(pbf, "multipolygons", "power = 'substation'", cols),
        _read(pbf, "lines", "power = 'substation'", cols),   # unclosed/odd outlines
    ]
    gdf = pd.concat([p.to_crs(TARGET_CRS) for p in parts if not p.empty], ignore_index=True)
    gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=TARGET_CRS)

    gdf["voltage_kv"] = gdf["voltage"].map(_max_voltage) / 1_000
    gdf = gdf[gdf["voltage_kv"] >= MIN_SUBSTATION_VOLTAGE / 1_000].copy()
    traction = gdf.apply(_is_traction, axis=1)
    print(f"  dropping {traction.sum():,} railway traction substations", flush=True)
    gdf = gdf[~traction].copy()
    gdf["geometry"] = gdf.geometry.representative_point()
    return gdf[["name", "voltage_kv", "geometry"]].reset_index(drop=True)


EXTRACTORS = {
    "substations": extract_substations,
    "railways": extract_railways,
    "roads": extract_roads,
}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pbf", type=Path, help="OSM .pbf extract (e.g. germany-latest.osm.pbf)")
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE, help="Output GeoPackage")
    parser.add_argument(
        "--layers", nargs="+", choices=list(EXTRACTORS), default=list(EXTRACTORS),
        help="Only (re)build these layers; others in --output are kept",
    )
    args = parser.parse_args()
    output: Path = args.output
    partial = set(args.layers) != set(EXTRACTORS)

    if not args.pbf.exists():
        sys.exit(f"File not found: {args.pbf}")

    # Larger in-memory node index → much faster on big extracts
    os.environ.setdefault("OSM_MAX_TMPFILE_SIZE", "4000")
    pyogrio.set_gdal_config_options({
        "OSM_CONFIG_FILE": str(_write_osmconf()),
        "OSM_MAX_TMPFILE_SIZE": os.environ["OSM_MAX_TMPFILE_SIZE"],
    })

    # Build into a temporary file and swap at the end, so a running server
    # never reads a half-written GeoPackage
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(".tmp.gpkg")
    if tmp.exists():
        tmp.unlink()
    if partial:
        if not output.exists():
            sys.exit(f"--layers needs an existing {output}")
        shutil.copyfile(output, tmp)

    t0 = time.time()
    for name in args.layers:
        print(f"[{name}]", flush=True)
        gdf = EXTRACTORS[name](args.pbf).to_crs(TARGET_CRS)
        gdf.to_file(tmp, layer=name, driver="GPKG", engine="pyogrio",
                    layer_options={"OVERWRITE": "YES"})
        print(f"  saved {len(gdf):,} {name}", flush=True)

    tmp.replace(output)
    size_mb = output.stat().st_size / 1e6
    print(f"\nDone in {(time.time() - t0) / 60:.1f} min → {output} ({size_mb:.0f} MB)")


if __name__ == "__main__":
    main()
