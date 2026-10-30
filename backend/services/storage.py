"""
Service: Battery storage (Batteriegroßspeicher, BESS) potential of a selection

Large batteries are a second use for farmland next to the grid.  Unlike a
solar park they need little land and don't care about sun, orientation or
EEG eligibility — what counts is being right next to a substation:

  - Size: 1–5 ha are enough for 50–300 MW, so small plots that are hard
    to market for a solar park can still be interesting
  - Grid: the cable to the substation is the main cost, developers look
    for land within about 1 km (STORAGE_NEAR_KM), rarely beyond 3 km

    rating = "good"  ≤ STORAGE_NEAR_KM and ≥ STORAGE_MIN_HA usable land
             "ok"    ≤ STORAGE_POSSIBLE_KM (or mostly in a Landschaftsschutzgebiet)
             "low"   otherwise

The distance is measured from the selection's usable land itself (not from
the whole block it belongs to, as for the solar park), because a few
hundred metres matter here.  Free grid capacity is unknown — the biggest
caveat, and every surface showing this says so.  No lease figure until it
is checked against real offers.
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd

STORAGE_MIN_HA = 1.0           # smallest usable area for a storage park
STORAGE_NEAR_KM = 1.0          # developers look here first
STORAGE_POSSIBLE_KM = 3.0      # beyond this the cable rarely pays off
RESTRICTED_LIMIT = 0.5         # mostly in a Landschaftsschutzgebiet → at best "ok"


def assess_storage(
    usable: gpd.GeoSeries,
    usable_ha: float,
    substations: gpd.GeoDataFrame,
    restricted_share: float = 0.0,
) -> dict:
    """
    Storage rating for the usable land of a selection.

    `usable` are its suitable pieces (metric CRS, same as `substations`).
    """
    if substations.empty or usable.empty:
        return {"storage_rating": "low", "storage_km": None,
                "storage_substation": None, "storage_kv": None}

    land = usable.union_all()
    distances = substations.geometry.distance(land)
    nearest = substations.loc[distances.idxmin()]
    km = float(distances.min()) / 1000

    if km <= STORAGE_NEAR_KM and usable_ha >= STORAGE_MIN_HA and restricted_share <= RESTRICTED_LIMIT:
        rating = "good"
    elif km <= STORAGE_POSSIBLE_KM and usable_ha >= STORAGE_MIN_HA:
        rating = "ok"
    else:
        rating = "low"

    name, kv = nearest.get("name"), nearest.get("voltage_kv")
    return {
        "storage_rating": rating,
        "storage_km": round(km, 1),
        "storage_substation": None if pd.isna(name) or not name else name,
        "storage_kv": None if pd.isna(kv) else float(kv),
    }
