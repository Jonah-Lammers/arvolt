"""The native app (app/web/app.js) hooks into names of frontend/js/land.js and
the markup of index.html.  This fails when one of them is renamed or removed."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LAND = (ROOT / "frontend/js/land.js").read_text(encoding="utf-8")
HTML = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
APP = (ROOT / "app/web/app.js").read_text(encoding="utf-8")

FUNCTIONS = ["ensureMap", "enterApp", "pickAddress", "setCentre", "renderResults", "toggleFlurstueck",
             "renderFlstSelection", "selectParcel", "hideError", "showError", "fmt"]
VARIABLES = ["map", "app", "areaTools", "errorBanner", "parcelCard", "leadCard", "resultsCard",
             "parcelsLayer", "flstLayer", "flstSelected", "siteHeader"]
CLASSES = ["report-toggle", "storage-badge", "lease-value", "parcel-header", "panel-loading", "map-legend"]


@pytest.mark.parametrize("name", FUNCTIONS)
def test_functions_used_by_the_app_exist(name):
    assert name in APP
    assert re.search(rf"^(async )?function {name}\(", LAND, re.M)


@pytest.mark.parametrize("name", VARIABLES)
def test_variables_used_by_the_app_exist(name):
    assert name in APP
    assert re.search(rf"^(let|const) {name}\b", LAND, re.M)


@pytest.mark.parametrize("name", CLASSES)
def test_classes_used_by_the_app_exist(name):
    assert name in APP and name in LAND


@pytest.mark.parametrize("element", ["panel", "search-form", "back-btn"])
def test_elements_used_by_the_app_exist(element):
    assert f'$("{element}")' in APP and f'id="{element}"' in HTML
