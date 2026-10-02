"""
Service: Solar Potential Estimation (household rooftop)

Pipeline
--------
1. Geocode the address (Nominatim)
2. Fetch the location's specific yield in kWh/kWp (PVGIS)
3. Size the system from roof area → panel count → kWp
4. Yield, savings (self-consumption + feed-in), CO₂

If geocoding or PVGIS fail, falls back to a German average yield so the
frontend always gets a result; `data_source` tells which path was used.

Assumptions (MVP defaults — easy to adjust)
-------------------------------------------
- Average roof area            : 80 m²
- Usable roof fraction         : 75 %
- Panel size / power           : 1.7 m² / 0.40 kWp
- Fallback specific yield      : 950 kWh/kWp (German average)
- Self-consumption share       : 30 % (without battery)
- Electricity price            : 0.35 €/kWh
- Feed-in tariff (≤ 10 kWp)    : 0.079 €/kWh (EEG Teileinspeisung, approx.)
- CO₂ emission factor          : 0.38 kg CO₂ per kWh (German grid mix)
"""

from services.external_apis import geocode, specific_yield

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
DEFAULT_ROOF_AREA_M2 = 80
USABLE_ROOF_FRACTION = 0.75
PANEL_AREA_M2 = 1.7
PANEL_POWER_KWP = 0.40
FALLBACK_YIELD_KWH_PER_KWP = 950
SELF_CONSUMPTION_SHARE = 0.30
ELECTRICITY_PRICE_EUR = 0.35
FEED_IN_TARIFF_EUR = 0.079
CO2_FACTOR_KG = 0.38


# ---------------------------------------------------------------------------
# Suitability classification
# ---------------------------------------------------------------------------
def classify_suitability(yield_kwh_per_kwp: float) -> str:
    """
    Rate the *location* by specific yield, independent of roof size.
    Germany ranges from ~900 (north) to ~1 200 kWh/kWp (south).
    """
    if yield_kwh_per_kwp >= 1_050:
        return "high"
    if yield_kwh_per_kwp >= 950:
        return "medium"
    return "low"


# ---------------------------------------------------------------------------
# Main calculation
# ---------------------------------------------------------------------------
def estimate_solar_potential(address: str, roof_area_m2: float | None = None) -> dict:
    """Return a dict matching the router's SolarResponse model."""
    roof = roof_area_m2 if roof_area_m2 is not None else DEFAULT_ROOF_AREA_M2
    usable_area = roof * USABLE_ROOF_FRACTION
    panel_count = int(usable_area // PANEL_AREA_M2)
    peak_power_kwp = panel_count * PANEL_POWER_KWP

    # ── Location + irradiation ───────────────────────────────────
    location = geocode(address)
    yield_kwh_per_kwp = None
    if location is not None:
        yield_kwh_per_kwp = specific_yield(location.lat, location.lng)

    if yield_kwh_per_kwp is not None:
        data_source = "pvgis"
    else:
        yield_kwh_per_kwp = FALLBACK_YIELD_KWH_PER_KWP
        data_source = "fallback"

    # ── Energy + economics ───────────────────────────────────────
    energy_kwh = peak_power_kwp * yield_kwh_per_kwp
    self_used = energy_kwh * SELF_CONSUMPTION_SHARE
    fed_in = energy_kwh - self_used
    savings_eur = self_used * ELECTRICITY_PRICE_EUR + fed_in * FEED_IN_TARIFF_EUR
    co2_saved_tons = energy_kwh * CO2_FACTOR_KG / 1_000

    return {
        "address": address,
        "resolved_address": location.display_name if location else None,
        "lat": location.lat if location else None,
        "lng": location.lng if location else None,
        "roof_area_m2": roof,
        "usable_area_m2": round(usable_area, 1),
        "panel_count": panel_count,
        "peak_power_kwp": round(peak_power_kwp, 1),
        "specific_yield_kwh_per_kwp": round(yield_kwh_per_kwp),
        "energy_kwh_per_year": round(energy_kwh, 1),
        "savings_eur_per_year": round(savings_eur, 2),
        "co2_saved_tons_per_year": round(co2_saved_tons, 2),
        "suitability": classify_suitability(yield_kwh_per_kwp),
        "data_source": data_source,
    }
