"""
Thin clients for free external APIs.

- Nominatim (OpenStreetMap) — address → coordinates.
  Usage policy: max 1 request/s, identifying User-Agent required, and
  NO search-as-you-type.
  https://operations.osmfoundation.org/policies/nominatim/
- Photon (komoot, OpenStreetMap data) — address suggestions while typing.
  Public instance is fair-use only; set SOLARCHECK_PHOTON_URL to a
  self-hosted instance for production traffic.
  https://photon.komoot.io
- PVGIS (EU Joint Research Centre) — specific PV yield for any location.
  https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en

All clients return None / [] on any network/API failure so callers can fall
back to static assumptions.  Results are cached in-process; coordinates are
rounded so nearby requests share a cache entry.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = os.getenv("SOLARCHECK_USER_AGENT", "SolarCheck-MVP/0.2")
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
PHOTON_URL = os.getenv("SOLARCHECK_PHOTON_URL", "https://photon.komoot.io/api/")
GERMANY_BBOX = "5.8,47.2,15.1,55.1"     # lon/lat — Photon's bbox filter
PVGIS_URL = "https://re.jrc.ec.europa.eu/api/v5_3/PVcalc"
TIMEOUT_S = 15.0

# Set SOLARCHECK_OFFLINE=1 to skip all external calls (tests, no network).
OFFLINE = os.getenv("SOLARCHECK_OFFLINE") == "1"

_nominatim_lock = threading.Lock()
_nominatim_last_call = 0.0

# Only successful lookups are cached, so a network hiccup is retried later.
_geocode_cache: dict[str, "GeocodeResult"] = {}
_yield_cache: dict[tuple[float, float], float] = {}
_suggest_cache: dict[str, list["Suggestion"]] = {}
_SUGGEST_CACHE_MAX = 5_000


# ---------------------------------------------------------------------------
# Geocoding
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GeocodeResult:
    lat: float
    lng: float
    display_name: str


def geocode(query: str) -> GeocodeResult | None:
    """Geocode an address in Germany.  Returns None if not found."""
    query = query.strip()
    if query in _geocode_cache:
        return _geocode_cache[query]
    if OFFLINE or not query:
        return None
    result = _geocode_uncached(query)
    if result is not None:
        _geocode_cache[query] = result
    return result


def _geocode_uncached(query: str) -> GeocodeResult | None:
    global _nominatim_last_call

    # Respect Nominatim's 1 request/second limit across threads
    with _nominatim_lock:
        wait = 1.0 - (time.monotonic() - _nominatim_last_call)
        if wait > 0:
            time.sleep(wait)
        _nominatim_last_call = time.monotonic()

    try:
        resp = httpx.get(
            NOMINATIM_URL,
            params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "de"},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_S,
        )
        resp.raise_for_status()
        hits = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Nominatim request failed for %r: %s", query, exc)
        return None

    if not hits:
        return None
    hit = hits[0]
    return GeocodeResult(
        lat=float(hit["lat"]),
        lng=float(hit["lon"]),
        display_name=hit.get("display_name", query),
    )


# ---------------------------------------------------------------------------
# Suggestions (search-as-you-type)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Suggestion:
    label: str        # first line, e.g. "Lindenstraße 27"
    detail: str       # second line, e.g. "12345 Musterstadt, Nordrhein-Westfalen"
    lat: float
    lng: float
    kind: str         # house | street | city | district | locality | county | other


def _format_suggestion(props: dict, lng: float, lat: float) -> Suggestion:
    """Two display lines in German address style."""
    kind = props.get("type") or "other"
    street = props.get("street")
    postcode = props.get("postcode")
    city = props.get("city") or props.get("town") or props.get("village")
    state = props.get("state")

    if kind in ("house", "street"):
        if kind == "house" and street:
            label = " ".join(filter(None, [street, props.get("housenumber")]))
            name = props.get("name")
            if name and name != street:
                label = f"{name}, {label}"
        else:
            label = props.get("name") or street or ""
        place = " ".join(filter(None, [postcode, city]))
        detail = ", ".join(filter(None, [place, state]))
    else:
        # Places: "Musterstadt" — "Kreis Steinfurt · PLZ 12345"
        label = props.get("name") or city or ""
        region = props.get("county") or state
        parts = [city if city and city != label else None, region,
                 f"PLZ {postcode}" if postcode else None]
        detail = " · ".join(filter(None, parts))
    return Suggestion(label=label, detail=detail, lat=lat, lng=lng, kind=kind)


def suggest(query: str, limit: int = 6) -> list[Suggestion]:
    """Address/place suggestions in Germany for a partial query."""
    query = " ".join(query.split())
    key = query.lower()
    if key in _suggest_cache:
        return _suggest_cache[key]
    if OFFLINE or len(query) < 3:
        return []

    try:
        resp = httpx.get(
            PHOTON_URL,
            params={"q": query, "lang": "de", "limit": limit + 4, "bbox": GERMANY_BBOX},
            headers={"User-Agent": USER_AGENT},
            timeout=5.0,
        )
        resp.raise_for_status()
        features = resp.json().get("features", [])
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Photon request failed for %r: %s", query, exc)
        return []

    results, seen = [], set()
    for feature in features:
        props = feature.get("properties", {})
        if props.get("countrycode") != "DE":
            continue
        lng, lat = feature["geometry"]["coordinates"]
        item = _format_suggestion(props, lng, lat)
        if not item.label or (item.label, item.detail) in seen:
            continue
        seen.add((item.label, item.detail))
        results.append(item)
        if len(results) == limit:
            break

    if len(_suggest_cache) >= _SUGGEST_CACHE_MAX:
        _suggest_cache.clear()
    _suggest_cache[key] = results
    return results


# ---------------------------------------------------------------------------
# PVGIS
# ---------------------------------------------------------------------------
def specific_yield(lat: float, lng: float) -> float | None:
    """
    Annual yield in kWh per kWp for an optimally tilted, south-facing
    fixed system with 14 % system losses.  None if PVGIS is unreachable.
    """
    key = (round(lat, 2), round(lng, 2))
    if key in _yield_cache:
        return _yield_cache[key]
    if OFFLINE:
        return None
    result = _specific_yield_uncached(*key)
    if result is not None:
        _yield_cache[key] = result
    return result


def _specific_yield_uncached(lat: float, lng: float) -> float | None:
    try:
        resp = httpx.get(
            PVGIS_URL,
            params={
                "lat": lat,
                "lon": lng,
                "peakpower": 1,
                "loss": 14,
                "optimalangles": 1,
                "outputformat": "json",
            },
            timeout=TIMEOUT_S,
        )
        resp.raise_for_status()
        return float(resp.json()["outputs"]["totals"]["fixed"]["E_y"])
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.warning("PVGIS request failed for (%s, %s): %s", lat, lng, exc)
        return None
