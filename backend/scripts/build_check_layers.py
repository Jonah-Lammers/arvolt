"""
Example layers for the front page section "Geprüft mit amtlichen Daten".

One real place, drawn the way the check sees it: the states' orthophoto
as the base image, and one SVG layer per factor on top (Flurstücke, grid
connection, EEG corridor, protected areas, terrain, solar yield, result).
Everything comes from the running backend (same data as the app) plus the
protected-areas GeoPackage.

    .venv/bin/python scripts/build_check_layers.py 52.2 8.7  [--zoom 16]
    → ../frontend/img/pruefung/luftbild.webp
    → ../frontend/img/pruefung/ebenen.svg

The point is the frame's centre and, unless --plot lat,lng names another
point inside the frame, also the example Flurstück.

The backend must be running (default http://localhost:8010, --api to change).
"""

from __future__ import annotations

import argparse
import io
import json
import math
import urllib.request
from pathlib import Path

import geopandas as gpd
from PIL import Image
from shapely.geometry import Point, box, mapping, shape
from shapely.ops import nearest_points, unary_union

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / "frontend" / "img" / "pruefung"
PROTECTED = ROOT / "data" / "vector" / "protected_areas.gpkg"
DISADVANTAGED = ROOT / "data" / "vector" / "benachteiligte_gebiete.gpkg"
HARD = ["Naturschutzgebiet", "FFH-Gebiet", "Vogelschutzgebiet", "Nationalpark"]

W, H = 1600, 1000           # output size in pixels (16:10, like the page's photos)
TILE = 256


def lnglat_to_px(lng: float, lat: float, z: int) -> tuple[float, float]:
    n = TILE * 2 ** z
    x = (lng + 180) / 360 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def px_to_lnglat(x: float, y: float, z: int) -> tuple[float, float]:
    n = TILE * 2 ** z
    lng = x / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lng, lat


def fetch(url: str, data: dict | None = None) -> bytes:
    req = urllib.request.Request(
        url, data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.urlopen(req, timeout=180) as res:
        return res.read()


class Frame:
    """Pixel frame W × H centred on a point at zoom z."""

    def __init__(self, lat: float, lng: float, z: int):
        self.z = z
        cx, cy = lnglat_to_px(lng, lat, z)
        self.x0, self.y0 = cx - W / 2, cy - H / 2
        self.west, self.north = px_to_lnglat(self.x0, self.y0, z)
        self.east, self.south = px_to_lnglat(self.x0 + W, self.y0 + H, z)

    def px(self, lng: float, lat: float) -> tuple[float, float]:
        x, y = lnglat_to_px(lng, lat, self.z)
        return x - self.x0, y - self.y0

    @property
    def bbox(self):
        return box(self.west, self.south, self.east, self.north)


def aerial(frame: Frame, api: str) -> Image.Image:
    img = Image.new("RGB", (W, H), (40, 50, 42))
    tx0, ty0 = int(frame.x0 // TILE), int(frame.y0 // TILE)
    tx1, ty1 = int((frame.x0 + W) // TILE), int((frame.y0 + H) // TILE)
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            try:
                tile = Image.open(io.BytesIO(fetch(f"{api}/api/tiles/luftbild/{frame.z}/{tx}/{ty}.webp")))
            except Exception:
                continue
            img.paste(tile.convert("RGB"), (int(tx * TILE - frame.x0), int(ty * TILE - frame.y0)))
    return img


def path_d(geom, frame: Frame) -> str:
    """SVG path data for a (multi)polygon in frame pixels, one decimal."""
    polys = geom.geoms if geom.geom_type == "MultiPolygon" else [geom]
    parts = []
    for poly in polys:
        for ring in [poly.exterior, *poly.interiors]:
            pts = [frame.px(x, y) for x, y in ring.coords]
            parts.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + "Z")
    return "".join(parts)


def de(v: float, nd: int = 1) -> str:
    return f"{v:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def chip(x: float, y: float, text: str, anchor: str = "start", dy: str = "0.35em") -> str:
    """A label with a halo so it reads on any part of the photo.  Offsets are
    in em, so labels keep their spacing when the page enlarges them on phones."""
    return (f'<text x="{x:.0f}" y="{y:.0f}" dy="{dy}" text-anchor="{anchor}" class="chk-label">'
            f'{text}</text>')


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("lat", type=float)
    ap.add_argument("lng", type=float)
    ap.add_argument("--zoom", type=int, default=16)
    ap.add_argument("--api", default="http://localhost:8010")
    ap.add_argument("--plot", help="lat,lng of the example Flurstück (default: the centre)")
    args = ap.parse_args()

    frame = Frame(args.lat, args.lng, args.zoom)
    clip = frame.bbox
    half_diag_km = Point(frame.west, frame.north).distance(Point(args.lng, args.lat)) * 111 * 1.0
    radius = max(1.0, min(5.0, round(half_diag_km + 0.3, 1)))
    print(f"frame {frame.west:.4f},{frame.south:.4f} – {frame.east:.4f},{frame.north:.4f}; analysis radius {radius} km")

    data = json.loads(fetch(f"{args.api}/api/analysis/suitability",
                            {"lat": args.lat, "lng": args.lng, "radius_km": radius}))
    factors = {f["name"]: f for f in data["factors"]}
    flst = json.loads(fetch(
        f"{args.api}/api/cadastre/parcels?west={frame.west}&south={frame.south}"
        f"&east={frame.east}&north={frame.north}"))

    # The example plot: the Flurstück at --plot, or at the centre
    plat, plng = (map(float, args.plot.split(","))) if args.plot else (args.lat, args.lng)
    centre = Point(plng, plat)
    plot = next((shape(f["geometry"]) for f in flst["features"] if shape(f["geometry"]).contains(centre)), None)
    if plot is None:
        raise SystemExit("No Flurstück at the centre point — choose another point.")
    plot_info = json.loads(fetch(f"{args.api}/api/cadastre/assess",
                                 {"points": [{"lat": plat, "lng": plng}]}))
    pcx, pcy = frame.px(plot.centroid.x, plot.centroid.y)

    layers: dict[str, list[str]] = {k: [] for k in
                                    ["flst", "netz", "eeg", "schutz", "gelaende", "sonne", "ergebnis"]}

    # Fläche und Nutzung: all Flurstück outlines, the example plot highlighted
    outlines = "".join(path_d(shape(f["geometry"]).intersection(clip.buffer(0.002)), frame)
                       for f in flst["features"] if shape(f["geometry"]).intersects(clip))
    layers["flst"].append(f'<path class="chk-flst" d="{outlines}"/>')
    layers["flst"].append(f'<path class="chk-plot" d="{path_d(plot, frame)}"/>')
    pi = plot_info if plot_info.get("status") == "ok" else {}
    if pi:
        layers["flst"].append(chip(pcx, pcy, f'Flurstück {pi.get("number", "")} · {de(pi["area_ha"], 1)} ha', "middle", "-0.3em"))
        layers["flst"].append(chip(pcx, pcy, pi.get("landuse_label") or "", "middle", "1em"))

    # Netzanschluss: nearest substation ≥ 110 kV with a measured line
    subs = [(shape(f["geometry"]), f["properties"]) for f in data["substations_geojson"]["features"]]
    if subs:
        g, props = min(subs, key=lambda s: s[0].distance(plot.centroid))
        sx, sy = frame.px(g.x, g.y)
        # the distance the line shows: plot edge to substation, in metres (EPSG:3035)
        pair = gpd.GeoSeries([plot, g], crs=4326).to_crs(3035)
        km = pair.iloc[0].distance(pair.iloc[1]) / 1000
        name = props.get("name") or "Umspannwerk"
        kv = f' ({int(props["voltage_kv"])} kV)' if props.get("voltage_kv") else ""
        edge = nearest_points(plot, g)[0]          # grid distance is measured from the plot's edge
        ex, ey = frame.px(edge.x, edge.y)
        layers["netz"].append(f'<path class="chk-plot" d="{path_d(plot, frame)}"/>')
        layers["netz"].append(f'<path class="chk-line" d="M{ex:.0f},{ey:.0f}L{sx:.0f},{sy:.0f}"/>')
        layers["netz"].append(f'<circle class="chk-sub" cx="{sx:.0f}" cy="{sy:.0f}" r="14"/>')
        mx, my = (ex + sx) / 2, (ey + sy) / 2
        dist = f"{round(km * 1000, -1):.0f} m" if km < 1 else f"{de(km, 1)} km"
        layers["netz"].append(chip(mx, my, dist, "middle", "-0.4em"))
        lx = min(max(sx, 300), W - 300)
        layers["netz"].append(chip(lx, sy, f"{name}{kv}", "middle", "1.5em" if sy < H - 120 else "-1em"))

    # EEG: the 500 m corridor along motorway and railway
    corridor_label = None
    for f in data["eeg_corridor_geojson"]["features"]:
        g = shape(f["geometry"]).intersection(clip.buffer(0.002))
        if not g.is_empty:
            layers["eeg"].append(f'<path class="chk-eeg" d="{path_d(g, frame)}"/>')
            p = g.intersection(clip).representative_point()
            corridor_label = frame.px(p.x, p.y)
    eeg = factors.get("EEG-Förderfähigkeit", {}).get("comment", "")
    # and the landwirtschaftlich benachteiligte Gebiete, where the state data exists
    bbox_3035 = tuple(gpd.GeoSeries([clip], crs=4326).to_crs(3035).total_bounds)
    ba = gpd.read_file(DISADVANTAGED, layer="areas", bbox=bbox_3035).to_crs(4326) if DISADVANTAGED.exists() else gpd.GeoDataFrame()
    ba_geom = unary_union(ba.geometry).intersection(clip.buffer(0.002)) if not ba.empty else None
    if ba_geom is not None and not ba_geom.is_empty:
        layers["eeg"].insert(0, f'<path class="chk-ba" d="{path_d(ba_geom, frame)}"/>')
        layers["eeg"].append(chip(40, H - 40, "Benachteiligtes Gebiet", "start", "0em"))
    if corridor_label:
        cx, cy = corridor_label
        layers["eeg"].append(chip(min(max(cx, 300), W - 300), cy, "EEG-Korridor (500 m)", "middle"))

    # Schutzgebiete: strictly protected areas inside the frame
    prot = gpd.read_file(PROTECTED, bbox=bbox_3035)
    prot = prot[prot["category"].isin(HARD)].to_crs(4326)
    shown = prot[~prot.geometry.intersection(clip).is_empty]
    if not shown.empty:
        g = unary_union(shown.geometry).intersection(clip.buffer(0.002))
        layers["schutz"].append(f'<path class="chk-schutz" d="{path_d(g, frame)}"/>')
        cats = sorted(set(shown["category"]), key=HARD.index)
        names = {"Naturschutzgebiet": "Naturschutz-", "FFH-Gebiet": "FFH-", "Vogelschutzgebiet": "Vogelschutz-", "Nationalpark": "Nationalpark-"}
        label = (cats[0] if len(cats) == 1 else
                 ", ".join(names[c] for c in cats[:-1]) + " und " + names[cats[-1]].rstrip("-") + "gebiet")
        p = g.intersection(clip).representative_point()
        x, y = frame.px(p.x, p.y)
        layers["schutz"].append(chip(min(max(x, 300), W - 300), y, label, "middle", "-0.3em"))
        layers["schutz"].append(chip(min(max(x, 300), W - 300), y, "ausgeschlossen", "middle", "1em"))

    # Gelände and Sonnenertrag: values for this place, set on the plot
    import re
    m = re.match(r"Ø ([\d,]+)° Neigung, (\d+) %", factors.get("Hangneigung", {}).get("comment", ""))
    slope = f"Ø {m.group(1)}° Neigung · {m.group(2)} % eben" if m else ""
    layers["gelaende"].append(f'<path class="chk-plot" d="{path_d(plot, frame)}"/>')
    layers["gelaende"].append(chip(pcx, pcy, slope, "middle"))
    yield_kwh = data.get("specific_yield_kwh_per_kwp")
    layers["sonne"].append(f'<path class="chk-plot" d="{path_d(plot, frame)}"/>')
    if yield_kwh:
        layers["sonne"].append(chip(pcx, pcy, f"{de(yield_kwh, 0)} kWh/kWp im Jahr", "middle"))

    # Ergebnis: suitable areas coloured by rating
    for f in data["parcels_geojson"]["features"]:
        g = shape(f["geometry"]).intersection(clip.buffer(0.002))
        if g.is_empty:
            continue
        score = f["properties"].get("parcel_score") or 0
        rating = "high" if score >= 0.7 else "medium" if score >= 0.4 else "low"
        layers["ergebnis"].append(f'<path class="chk-fit chk-fit--{rating}" d="{path_d(g, frame)}"/>')
    layers["ergebnis"].append(f'<path class="chk-plot" d="{path_d(plot, frame)}"/>')

    OUT.mkdir(parents=True, exist_ok=True)
    aerial(frame, args.api).save(OUT / "luftbild.webp", quality=82, method=6)
    groups = "\n".join(f'  <g data-layer="{k}">{"".join(v)}</g>' for k, v in layers.items())
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" '
           f'data-source="{args.lat},{args.lng},z{args.zoom}">\n{groups}\n</svg>\n')
    (OUT / "ebenen.svg").write_text(svg, encoding="utf-8")
    meta = {
        "lat": args.lat, "lng": args.lng, "zoom": args.zoom, "plot_point": [plat, plng],
        "attribution": sorted(set(flst.get("attribution", []) + data.get("attribution", []))),
        "plot": {k: pi.get(k) for k in ("number", "gemarkung", "area_ha", "grid_km", "landuse_label")} if pi else None,
        "eeg": eeg,
    }
    (OUT / "ebenen.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {OUT}/luftbild.webp, ebenen.svg ({len(svg) // 1024} KB), ebenen.json")


if __name__ == "__main__":
    main()
