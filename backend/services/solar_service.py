"""
Service: Solar Potential Estimation

All the business logic for household solar analysis lives here.
The router calls this — it never does calculations itself.

Assumptions (MVP defaults)
--------------------------
- Average usable roof area : 80 m²
- Panel efficiency         : 18 %
- Solar radiation          : 1 000 kWh/m²/year
- Electricity price        : 0.30 €/kWh
- CO₂ emission factor      : 0.4 kg CO₂ per kWh
- Usable roof fraction     : 75 % (not every m² can hold a panel)
- Panel size               : 1.7 m² per panel
"""

# ---------------------------------------------------------------------------
# Constants — easy to adjust or later load from config / database
# ---------------------------------------------------------------------------
DEFAULT_ROOF_AREA_M2 = 80
PANEL_EFFICIENCY = 0.18
SOLAR_RADIATION_KWH_M2 = 1_000  # kWh per m² per year
ELECTRICITY_PRICE_EUR = 0.30    # € per kWh
CO2_FACTOR_KG = 0.4             # kg CO₂ saved per kWh
USABLE_ROOF_FRACTION = 0.75     # 75 % of roof is usable for panels
PANEL_AREA_M2 = 1.7             # m² per standard residential panel


# ---------------------------------------------------------------------------
# Suitability classification
# ---------------------------------------------------------------------------
def classify_suitability(kwh_per_year: float) -> str:
    """Return a simple text rating based on annual energy output."""
    if kwh_per_year >= 8_000:
        return "high"
    if kwh_per_year >= 4_000:
        return "medium"
    return "low"


# ---------------------------------------------------------------------------
# Main calculation
# ---------------------------------------------------------------------------
def estimate_solar_potential(address: str, roof_area_m2: float | None = None) -> dict:
    """
    Estimate annual solar yield, savings, and CO₂ impact.

    Parameters
    ----------
    address : str
        Street address (display only for now; geocoded later).
    roof_area_m2 : float or None
        Total roof area in m².  Falls back to DEFAULT_ROOF_AREA_M2 (80)
        if the caller doesn't provide one.

    Returns
    -------
    dict that matches the router's SolarResponse model.

    Calculation
    -----------
    usable_area       = roof_area × 0.75
    energy_kwh        = usable_area × radiation × efficiency
    savings_eur       = energy_kwh × electricity_price
    co2_saved_tons    = energy_kwh × co2_factor / 1000
    panel_count       = usable_area // panel_size
    suitability       = high | medium | low  (based on energy_kwh)
    """
    roof = roof_area_m2 if roof_area_m2 is not None else DEFAULT_ROOF_AREA_M2
    usable_area = roof * USABLE_ROOF_FRACTION

    # Core numbers
    energy_kwh = usable_area * SOLAR_RADIATION_KWH_M2 * PANEL_EFFICIENCY
    savings_eur = energy_kwh * ELECTRICITY_PRICE_EUR
    co2_saved_tons = (energy_kwh * CO2_FACTOR_KG) / 1_000
    panel_count = int(usable_area // PANEL_AREA_M2)
    suitability = classify_suitability(energy_kwh)

    return {
        "address": address,
        "roof_area_m2": roof,
        "usable_area_m2": round(usable_area, 1),
        "panel_count": panel_count,
        "energy_kwh_per_year": round(energy_kwh, 1),
        "savings_eur_per_year": round(savings_eur, 2),
        "co2_saved_tons_per_year": round(co2_saved_tons, 2),
        "suitability": suitability,
    }
