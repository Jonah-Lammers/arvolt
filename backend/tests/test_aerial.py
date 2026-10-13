"""Aerial imagery: tile maths, compositing across state borders, label style."""

import io

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import box

from services import aerial as aerial_mod
from services.aerial import AerialTiles, tile_bounds
from services.map_labels import filter_style


def test_tile_bounds_web_mercator():
    minx, miny, maxx, maxy = tile_bounds(0, 0, 0)
    assert minx == pytest.approx(-20037508.34, abs=1) and maxy == pytest.approx(20037508.34, abs=1)
    a = tile_bounds(14, 8553, 5397)
    assert a[2] - a[0] == pytest.approx(2 * 20037508.342789244 / 2 ** 14)


@pytest.fixture
def two_states(monkeypatch, tmp_path):
    """A tile split by a vertical border: west = AA, east = BB."""
    bounds = (0.0, 0.0, 256.0, 256.0)
    west, east = box(-1000, -1000, 128, 1000), box(128, -1000, 1000, 1000)
    tiles = AerialTiles()
    from shapely import STRtree
    tiles._index = (STRtree([west, east]), ["AA", "BB"], [west, east])
    monkeypatch.setattr(aerial_mod, "SOURCES", {"AA": None, "BB": None})
    monkeypatch.setattr(aerial_mod, "CACHE_DIR", tmp_path)
    return tiles, bounds


def _solid(rgb, white_right=False):
    arr = np.full((256, 256, 3), rgb, dtype=np.uint8)
    if white_right:
        arr[:, 128:] = 255            # service paints outside its territory white
    return Image.fromarray(arr)


def test_border_tile_takes_each_side_from_its_state(two_states, monkeypatch):
    tiles, bounds = two_states
    images = {"AA": _solid((10, 120, 10), white_right=True), "BB": _solid((120, 10, 10))}
    monkeypatch.setattr(tiles, "_fetch", lambda state, b, size=None: images[state])

    out = np.asarray(tiles._compose(["AA", "BB"], bounds))
    assert tuple(out[128, 20]) == (10, 120, 10, 255)       # west from AA
    assert tuple(out[128, 240]) == (120, 10, 10, 255)      # east from BB


def test_gap_is_filled_by_neighbour_and_nodata_is_transparent(two_states, monkeypatch):
    tiles, bounds = two_states
    blank = Image.fromarray(np.full((256, 256, 3), 255, dtype=np.uint8))
    images = {"AA": _solid((10, 120, 10), white_right=True), "BB": blank}
    monkeypatch.setattr(tiles, "_fetch", lambda state, b, size=None: images[state])

    out = np.asarray(tiles._compose(["AA", "BB"], bounds))
    assert out[128, 20, 3] == 255 and out[128, 240, 3] == 0   # nothing for the east half


def test_white_roofs_are_kept(two_states, monkeypatch):
    tiles, bounds = two_states
    arr = np.full((256, 256, 3), (90, 110, 80), dtype=np.uint8)
    arr[10:20, 10:20] = 255                                   # 0.15 % white: a roof, not "no data"
    monkeypatch.setattr(tiles, "_fetch", lambda state, b, size=None: Image.fromarray(arr))

    out = np.asarray(tiles._compose(["AA", "BB"], bounds))
    assert out[15, 15, 3] == 255


def test_label_style_keeps_only_names():
    style = {
        "glyphs": "g", "sprite": "s",
        "sources": {"smarttiles_de": {"type": "vector", "url": "u"}, "other": {}},
        "layers": [
            {"id": "Fläche", "type": "fill", "source": "smarttiles_de", "source-layer": "Siedlungsflaeche"},
            {"id": "Name_Stadtgemeinde_bis_50000", "type": "symbol", "source": "smarttiles_de",
             "source-layer": "Name_Punkt", "minzoom": 8, "layout": {"text-field": "{name}"},
             "paint": {"text-color": "black"}},
            {"id": "Nummer_Bundesstr", "type": "symbol", "source": "smarttiles_de",
             "source-layer": "Verkehrslinie", "layout": {"icon-image": "shield"}, "paint": {"text-color": "black"}},
            {"id": "Name_Hoehenpunkt", "type": "symbol", "source": "smarttiles_de", "source-layer": "Name_Punkt"},
        ],
    }
    out = filter_style(style)
    ids = [l["id"] for l in out["layers"]]
    assert ids[0] == "Nachbar_Grenzen" and ids[-2:] == ["Name_Stadtgemeinde_bis_50000", "Nummer_Bundesstr"]
    town, shield = out["layers"][-2:]
    assert town["paint"]["text-color"] == "#FFFFFF" and town["minzoom"] == 8
    assert shield["paint"]["text-color"] == "black"           # road shields keep their colours
    assert list(out["sources"]) == ["smarttiles_de", "nachbarn"]


def test_label_style_keeps_and_restyles_borders():
    style = {"glyphs": "g", "sprite": "s", "sources": {"smarttiles_de": {}},
             "layers": [{"id": "Grenzen_Landesgrenze", "type": "line", "source": "smarttiles_de",
                         "source-layer": "Grenze_Linie", "minzoom": 5, "paint": {"line-color": "grey"}},
                        {"id": "Grenzen_Gemeindegrenze", "type": "line", "source": "smarttiles_de",
                         "source-layer": "Grenze_Linie"}]}
    layers = {l["id"]: l for l in filter_style(style)["layers"]}
    assert "Grenzen_Gemeindegrenze" not in layers
    assert layers["Grenzen_Landesgrenze"]["paint"]["line-dasharray"] == [4, 2]



def test_empty_tile_is_remembered(two_states, monkeypatch):
    tiles, _ = two_states
    monkeypatch.setattr(tiles, "states_for_tile", lambda bounds: [])
    assert tiles.tile(14, 1, 1) is None
    assert (aerial_mod.CACHE_DIR / "14" / "1" / "1.empty").exists()
    monkeypatch.setattr(tiles, "states_for_tile", lambda bounds: pytest.fail("must use the marker"))
    assert tiles.tile(14, 1, 1) is None


def test_sentinel_tiles_are_cached(monkeypatch, tmp_path):
    from services.aerial import SentinelTiles

    class Resp:
        content = b"\xff\xd8jpeg"
        headers = {"content-type": "image/jpeg"}
        def raise_for_status(self):
            pass

    st = SentinelTiles()
    monkeypatch.setattr(SentinelTiles, "CACHE", tmp_path)
    urls = []
    monkeypatch.setattr(st._client, "get", lambda url: urls.append(url) or Resp())
    assert st.tile(6, 33, 21) == b"\xff\xd8jpeg"
    assert st.tile(6, 33, 21) == b"\xff\xd8jpeg"
    assert urls == ["https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/6/21/33.jpg"]
