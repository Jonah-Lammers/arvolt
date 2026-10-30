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
  BB  MLEUV Brandenburg — new delimitation 2020                     dl-de/by-2-0
  TH  TLLLR Thüringen — new delimitation, by Gemarkung              dl-de/by-2-0
  SL  Umweltministerium Saarland — 2023–2027, natural + specific    CC BY 4.0
  SN  LfULG Sachsen — PVFVO Kulisse: delimitation of 1997 minus
      protected areas                                               dl-de/by-2-0
  NI  ML Niedersachsen — list of whole municipalities (PDF) joined
  HB  to BKG VG250 municipality boundaries                          dl-de/by-2-0
  RP  MKUEM Rheinland-Pfalz — all Gemarkungen with their class (2020)
  BW  MLR Baden-Württemberg — list of Gemarkungen (PDF, 2021) joined
      to the LGL's INSPIRE Gemarkung boundaries                     dl-de/by-2-0

Not yet available as open data: MV, ST, SH — and BE/HH, which have hardly
any farmland.  § 3 Nr. 7 b) means all of Art. 32, so Berggebiete count too.

Niedersachsen's list predates several municipal mergers.  Renamed
municipalities are mapped to their current key; where a listed municipality
was merged into an unlisted one, the merged municipality is written to the
"gaps" layer: there the app says "not checked" rather than guessing.

Result: data/vector/benachteiligte_gebiete.gpkg
  layer "areas"     state, geometry (EPSG:3035), split into 10 km tiles
                    so bounding-box reads stay fast
  layer "coverage"  one row per state: attribution, delimitation note
  layer "gaps"      areas inside covered states whose status is unknown

    .venv/bin/python scripts/download_disadvantaged.py
"""

from __future__ import annotations

import io
import re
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

VG250_WFS = "https://sgx.geodatenzentrum.de/wfs_vg250"
VG250_NOTE = "Gemeindegrenzen: © BKG, dl-de/by-2-0"

SOURCES = {
    "BY": {
        "kind": "zip",
        "url": "https://www.lfu.bayern.de/gdi/download/benacht_gebiet/PV_Foerderkulisse_benachteiligte_Gebiete_EEG.zip",
        "shp": "benachgebeeg23.shp",
        "attribution": "Benachteiligte Gebiete: © Bayerisches Landesamt für Umwelt, CC BY 4.0",
        "note": "EEG 2023 § 3 Nr. 7 a) und b)",
    },
    "HE": {
        "kind": "zip",
        "url": "https://landesplanung.hessen.de/sites/landesplanung.hessen.de/files/2024-06/"
               "Shapefiles_Freifl%C3%A4chensolaranlagen_Nutzung_Quellenangaben.zip",
        "shp": "Restflaeche_für_Photovoltaik.shp",
        "attribution": "Benachteiligte Gebiete: © Hessisches Ministerium für Wirtschaft, Energie, Verkehr, "
                       "Wohnen und ländlichen Raum",
        "note": "EEG 2023 § 3 Nr. 7 a) und b), abzüglich Schutzgebiete",
    },
    "NW": {
        "kind": "zip",
        "url": "https://www.opengeodata.nrw.de/produkte/umwelt_klima/bodennutzung/landwirtschaft/"
               "BENA_EPSG25832_Shape.zip",
        "shp": "V_OD_BENA.shp",
        "attribution": "Benachteiligte Gebiete: © Landwirtschaftskammer NRW, dl-de/by-2-0",
        "note": "neue Abgrenzung (EEG 2023 § 3 Nr. 7 b)); alte Abgrenzung von 1997 fehlt",
    },
    "BB": {
        "kind": "zip",
        "url": "https://data.geobasis-bb.de/geofachdaten/Landwirtschaft/bengeb.zip",
        "shp": "bengeb.shp",
        "attribution": "Benachteiligte Gebiete: © MLEUV Brandenburg, dl-de/by-2-0",
        "note": "neue Abgrenzung 2020 (§ 3 Nr. 7 b)); alte Abgrenzung von 1997 fehlt",
    },
    "TH": {
        "kind": "zip",
        "url": "https://www.geoproxy.geoportal-th.de/download-service/opendata/agrar/BENA_Gemarkung.zip",
        "shp": "SFL_BENA_Gemarkung.shp",
        "attribution": "Benachteiligte Gebiete: © Thüringer Landesamt für Landwirtschaft und Ländlichen Raum, "
                       "dl-de/by-2-0",
        "note": "neue Abgrenzung nach Gemarkungen (§ 3 Nr. 7 b)); alte Abgrenzung von 1997 fehlt",
    },
    "SL": {
        "kind": "wfs",
        "url": "https://geoportal.saarland.de/arcgis/services/Internet/Landwirtschaft/MapServer/WFSServer",
        "typenames": ["Landwirtschaft:ben_Gebiete_Gde_2023", "Landwirtschaft:spezif_ben_Gebiete_2023"],
        "attribution": "Benachteiligte Gebiete: © Ministerium für Umwelt, Klima, Mobilität, Agrar und "
                       "Verbraucherschutz Saarland, CC BY 4.0",
        "note": "Kulisse 2023–2027, naturbedingt und spezifisch (§ 3 Nr. 7 b))",
    },
    "RP": {
        "kind": "zip",
        "url": "https://www.gap-sp.rlp.de/Internet/global/themen.nsf/b81d6f06b181d7e7c1256e920051ac19/"
               "533688E464A0B523C12584490031BB97/$FILE/200415_ELER_RLP_Neuabgrenzung%20der%20benachteiligten%20Gebiete.zip",
        "shp": "RLP_ELER_20200101.shp",
        "where": ("ELER", {"B", "C"}),      # B = Art. 32 Abs. 3, C = Abs. 4; X = not disadvantaged
        "attribution": "Benachteiligte Gebiete: © Ministerium für Klimaschutz, Umwelt, Energie und Mobilität "
                       "Rheinland-Pfalz",
        "note": "neue Abgrenzung 2020 nach Gemarkungen (§ 3 Nr. 7 b)); alte Abgrenzung von 1997 fehlt",
    },
    "SN": {
        "kind": "wfs",
        "url": "https://luis.sachsen.de/arcgis/services/energie/photovoltaikfreiflaechen/MapServer/WFSServer",
        "typenames": ["photovoltaikfreiflaechen:Gebietskulisse_PVFVO"],
        "attribution": "Benachteiligte Gebiete: © Sächsisches Landesamt für Umwelt, Landwirtschaft und "
                       "Geologie, dl-de/by-2-0",
        "note": "Kulisse der PVFVO: Abgrenzung von 1997 (§ 3 Nr. 7 a)), abzüglich Schutzgebiete",
    },
}

# Niedersachsen and Bremen: one PDF list of whole municipalities (AGS)
MUNICIPAL_LIST = {
    "url": "https://www.ml.niedersachsen.de/download/162007/Liste_der_Gemeinden.pdf",
    "states": {"NI": "03", "HB": "04"},
    "attribution": "Benachteiligte Gebiete: © Niedersächsisches Ministerium für Ernährung, Landwirtschaft "
                   "und Verbraucherschutz; " + VG250_NOTE,
    "note": "Liste ganzer Gemeinden, neue Abgrenzung (§ 3 Nr. 7 b))",
}

# Baden-Württemberg: PDF list of all Gemarkungen with their category; the LGL's
# INSPIRE CadastralZoning (Gemarkung) features carry "08" + the same number as label
GEMARKUNG_LIST = {
    "state": "BW",
    "url": "https://foerderung.landwirtschaft-bw.de/site/pbs-bw-rebrush2024/get/documents_E138567864/MLR.LEL/"
           "PB5Documents/mlr/Foerderwegweiser/AZL/2021-02-24_Benachteiligte%20Gebiete%20BW_end.pdf",
    "wfs": "https://owsproxy.lgl-bw.de/owsproxy/wfs/WFS_INSP_BW_Flst_ALKIS",
    "attribution": "Benachteiligte Gebiete: © Ministerium für Ernährung, Ländlichen Raum und Verbraucherschutz "
                   "Baden-Württemberg; Gemarkungsgrenzen: © LGL BW, dl-de/by-2-0",
    "note": "neue Abgrenzung nach Gemarkungen, inkl. Berggebiete (§ 3 Nr. 7 b)); alte Abgrenzung von 1997 fehlt",
}
GEMARKUNG_ROW = re.compile(r"^(\d{1,4}) .*?(Berggebiet|naturbedingten Nachteilen|spezifischen Nachteilen|außerhalb)\s*$", re.M)

# Listed key → current key, where a municipality was renamed or merged with
# other listed ones (Landkreis Göttingen 2016, Walsrode 2020, …)
AGS_SUCCESSOR = {
    "03152005": "03159008", "03152006": "03159009", "03152013": "03159021",
    "03152016": "03159017", "03152026": "03159034", "03156002": "03159003",
    "03156017": "03159002", "03156501": "03159501", "03358004": "03358024",
    "03358022": "03358024",
}
# Listed municipalities merged into municipalities that also contain unlisted
# parts — the merged municipality's status is unknown at this resolution
AGS_UNCLEAR = {
    "03156013": "03159036", "03156016": "03159036",    # Wieda, Zorge → Walkenried
    "03254012": "03254045",                            # Eberholzen → Sibbesse
    "03254034": "03254042",                            # Winzenburg → Freden (Leine)
    "03352018": "03352063",                            # Geversdorf → Cadenberge
    "03254019": "03254044", "03254023": "03254044",    # Harbarnsen, Lamspringe → Lamspringe
    "03254037": "03254041", "03254039": "03254041",    # Duingen, Marienhagen → Duingen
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


def _tiled(state: str, gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Dissolve and cut into 10 km tiles so bounding-box reads stay fast."""
    merged = shapely.make_valid(gdf.to_crs(METRIC_CRS).union_all())
    pieces = []
    for tile in _tiles(merged, TILE_M):
        part = merged.intersection(tile)
        if not part.is_empty and part.area > 1:
            pieces.append(part)
    out = gpd.GeoDataFrame({"state": [state] * len(pieces)}, geometry=pieces, crs=METRIC_CRS).explode(index_parts=False)
    return out[out.geom_type.isin(["Polygon", "MultiPolygon"])]


def _wfs(client: httpx.Client, url: str, typename: str, **params) -> gpd.GeoDataFrame:
    resp = client.get(url, params={"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
                                   "TYPENAMES": typename, **params})
    resp.raise_for_status()
    if b"ExceptionReport" in resp.content[:500]:
        raise RuntimeError(resp.text[:300])
    return gpd.read_file(io.BytesIO(resp.content), engine="pyogrio")


def load_state(state: str, spec: dict, client: httpx.Client) -> gpd.GeoDataFrame:
    if spec["kind"] == "zip":
        print(f"{state}: downloading {spec['url'].split('/')[-1][:60]} …")
        resp = client.get(spec["url"])
        resp.raise_for_status()
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            zf.extractall(tmp)
            shp = next(Path(tmp).rglob(spec["shp"]))
            gdf = gpd.read_file(shp, engine="pyogrio")
        if "where" in spec:
            column, values = spec["where"]
            gdf = gdf[gdf[column].isin(values)]
    else:
        print(f"{state}: querying {', '.join(spec['typenames'])} …")
        gdf = pd.concat([_wfs(client, spec["url"], t).to_crs(METRIC_CRS) for t in spec["typenames"]],
                        ignore_index=True)
    out = _tiled(state, gdf)
    print(f"{state}: {len(out)} polygons, {out.area.sum() / 1e6:,.0f} km²")
    return out


def _pdf_text(client: httpx.Client, url: str) -> str:
    from pypdf import PdfReader

    resp = client.get(url)
    resp.raise_for_status()
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(resp.content)).pages)


def load_gemarkung_list(client: httpx.Client) -> gpd.GeoDataFrame:
    state = GEMARKUNG_LIST["state"]
    print(f"{state}: parsing Gemarkung list …")
    rows = GEMARKUNG_ROW.findall(_pdf_text(client, GEMARKUNG_LIST["url"]))
    listed = {int(nr): cat for nr, cat in rows}
    if len(listed) < 3000:
        raise RuntimeError(f"{state}: only {len(listed)} Gemarkungen parsed")
    wanted = {nr for nr, cat in listed.items() if cat != "außerhalb"}

    pages, start = [], 0
    while True:
        page = _wfs(client, GEMARKUNG_LIST["wfs"], "cp:CadastralZoning", COUNT=500, STARTINDEX=start)
        pages.append(page[["label", "geometry"]])
        if len(page) < 500:
            break
        start += 500
    zoning = pd.concat(pages, ignore_index=True)
    zoning["nr"] = zoning["label"].str[2:].astype(int)          # "08" (state) + Gemarkungsnummer
    unknown = set(zoning["nr"]) ^ set(listed)
    if len(unknown) > 30:                   # a few Gemarkungen merged or split since 2021
        raise RuntimeError(f"{state}: {len(unknown)} Gemarkungen differ between list and cadastre")
    out = _tiled(state, gpd.GeoDataFrame(zoning[zoning["nr"].isin(wanted)], geometry="geometry", crs=zoning.crs))
    print(f"{state}: {len(wanted)} of {len(listed)} Gemarkungen, {out.area.sum() / 1e6:,.0f} km², "
          f"{len(unknown)} keys only on one side")
    return out


def _listed_municipalities(client: httpx.Client) -> pd.DataFrame:
    """AGS and type of disadvantage from the Niedersachsen PDF list."""
    text = _pdf_text(client, MUNICIPAL_LIST["url"])
    rows = re.findall(r"^(0[34]\d{6}) ", text, re.M)
    if len(rows) < 400:
        raise RuntimeError(f"Niedersachsen list: only {len(rows)} municipalities parsed")
    return pd.DataFrame({"ags": rows})


def _vg250_municipalities(client: httpx.Client, land: str) -> gpd.GeoDataFrame:
    flt = ('<fes:Filter xmlns:fes="http://www.opengis.net/fes/2.0"><fes:PropertyIsEqualTo>'
           f'<fes:ValueReference>sn_l</fes:ValueReference><fes:Literal>{land}</fes:Literal>'
           '</fes:PropertyIsEqualTo></fes:Filter>')
    gdf = _wfs(client, VG250_WFS, "vg250:vg250_gem", FILTER=flt, SRSNAME="EPSG:25832")
    return gdf[gdf["gf"] == 4].to_crs(METRIC_CRS)          # 4 = land area incl. lakes, no sea


def load_municipal_list(client: httpx.Client) -> tuple[list[gpd.GeoDataFrame], gpd.GeoDataFrame]:
    print("NI/HB: parsing municipality list …")
    listed = _listed_municipalities(client)["ags"]
    unclear = {AGS_UNCLEAR[a] for a in listed if a in AGS_UNCLEAR}
    current = {AGS_SUCCESSOR.get(a, a) for a in listed if a not in AGS_UNCLEAR}

    frames, gaps = [], []
    for state, land in MUNICIPAL_LIST["states"].items():
        gem = _vg250_municipalities(client, land)
        wanted = {a for a in current if a.startswith(land)}
        missing = wanted - set(gem["ags"])
        if missing:
            raise RuntimeError(f"{state}: municipalities not in VG250: {sorted(missing)}")
        out = _tiled(state, gem[gem["ags"].isin(wanted)])
        print(f"{state}: {len(wanted)} municipalities, {out.area.sum() / 1e6:,.0f} km²")
        frames.append(out)
        gaps.append(gem.loc[gem["ags"].isin(unclear), ["geometry"]].assign(state=state))
    gaps = pd.concat(gaps, ignore_index=True)
    print(f"NI/HB: {len(gaps)} merged municipalities left unchecked")
    return frames, gpd.GeoDataFrame(gaps, geometry="geometry", crs=METRIC_CRS)


def _empty_geoms(df: pd.DataFrame) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(df, geometry=[None] * len(df), crs=METRIC_CRS)


def main() -> None:
    frames, coverage = [], []
    with httpx.Client(timeout=300, follow_redirects=True, headers={"User-Agent": "Arvolt-data/1.0"}) as client:
        for state, spec in SOURCES.items():
            frames.append(load_state(state, spec, client))
            coverage.append({"state": state, "attribution": spec["attribution"], "note": spec["note"]})
        listed, gaps = load_municipal_list(client)
        frames += listed
        coverage += [{"state": s, "attribution": MUNICIPAL_LIST["attribution"], "note": MUNICIPAL_LIST["note"]}
                     for s in MUNICIPAL_LIST["states"]]
        frames.append(load_gemarkung_list(client))
        coverage.append({"state": GEMARKUNG_LIST["state"], "attribution": GEMARKUNG_LIST["attribution"],
                         "note": GEMARKUNG_LIST["note"]})

    areas = pd.concat(frames, ignore_index=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp.gpkg")
    tmp.unlink(missing_ok=True)
    areas.to_file(tmp, layer="areas", driver="GPKG", engine="pyogrio")
    _empty_geoms(pd.DataFrame(coverage)).to_file(tmp, layer="coverage", driver="GPKG", engine="pyogrio")
    gaps.to_file(tmp, layer="gaps", driver="GPKG", engine="pyogrio")
    tmp.replace(OUT)
    print(f"→ {OUT} ({OUT.stat().st_size / 1e6:.1f} MB), states: {', '.join(sorted(c['state'] for c in coverage))}")


if __name__ == "__main__":
    main()
