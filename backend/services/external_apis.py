"""
Thin clients for free external APIs.

- Nominatim (OpenStreetMap) — address → coordinates.
  Usage policy: max 1 request/s, identifying User-Agent required.
  https://operations.osmfoundation.org/policies/nominatim/
- PVGIS (EU Joint Research Centre) — specific PV yield for any location.
  https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en

Both clients return None on any network/API failure so callers can fall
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
PVGIS_URL = "https://re.jrc.ec.europa.eu/api/v5_3/PVcalc"
TIMEOUT_S = 15.0

# Set SOLARCHECK_OFFLINE=1 to skip all external calls (tests, no network).
OFFLINE = os.getenv("SOLARCHECK_OFFLINE") == "1"

_nominatim_lock = threading.Lock()
_nominatim_last_call = 0.0

# Only successful lookups are cached, so a network hiccup is retried later.
_geocode_cache: dict[str, "GeocodeResult"] = {}
_yield_cache: dict[tuple[float, float], float] = {}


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
