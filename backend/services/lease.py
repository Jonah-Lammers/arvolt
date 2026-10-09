"""
Service: Lease (Pacht) estimate for ground-mounted PV land

A deliberately simple, transparent rule of thumb — NOT a valuation.

Market context (Germany, 2024–2026): developers typically offer
1 500–4 000 € per hectare and year for Freiflächen-PV land, over
20–30 years.  The two drivers that move the price most are:

  - EEG eligibility: land in the 500 m corridor along motorways and
    railways can bid in EEG tenders (guaranteed revenue) → higher lease
  - Grid connection: every km of cable costs the developer several
    100 k€, so land close to a substation is worth more

Landschaftsschutz makes permitting uncertain and lowers the offer;
steep or north-facing land yields less and costs more to build.
Very small plots are rarely developed on their own.

    mid  = BASE + EEG_BONUS · eeg_share + GRID_BONUS · grid_score
    mid ·= 1 − RESTRICTION_DISCOUNT · restricted_share
    mid ·= 1 − TERRAIN_DISCOUNT · (1 − terrain_score)
    range = mid ± SPREAD, rounded to 100 €
"""

from __future__ import annotations

LEASE_BASE_EUR_HA = 1_500          # PPA-only site, far from the grid
LEASE_EEG_BONUS_EUR_HA = 1_500     # parcel fully inside the EEG corridor
LEASE_GRID_BONUS_EUR_HA = 1_000    # substation within ~2 km (grid score 1.0)
RESTRICTION_DISCOUNT = 0.30        # fully inside a Landschaftsschutzgebiet
TERRAIN_DISCOUNT = 0.30            # steep north slope (terrain score 0)
LEASE_SPREAD = 0.20                # ± 20 % around the midpoint
MIN_STANDALONE_HA = 5.0            # smaller plots usually need neighbours


def _round100(value: float) -> int:
    return int(round(value / 100.0) * 100)


def estimate_lease(
    *,
    area_ha: float,
    eeg_share: float,
    grid_score: float,
    restricted_share: float = 0.0,
    terrain_score: float = 1.0,
) -> dict:
    """
    Return a lease range for one parcel.

    All shares/scores are 0–1 (terrain_score: 1 = flat or south-facing).
    Totals are per year for the whole parcel.
    """
    mid = (
        LEASE_BASE_EUR_HA
        + LEASE_EEG_BONUS_EUR_HA * eeg_share
        + LEASE_GRID_BONUS_EUR_HA * grid_score
    )
    mid *= 1.0 - RESTRICTION_DISCOUNT * restricted_share
    mid *= 1.0 - TERRAIN_DISCOUNT * (1.0 - terrain_score)

    low = _round100(mid * (1 - LEASE_SPREAD))
    high = _round100(mid * (1 + LEASE_SPREAD))
    return {
        "lease_low_eur_ha": low,
        "lease_high_eur_ha": high,
        "lease_low_total": _round100(low * area_ha),
        "lease_high_total": _round100(high * area_ha),
        "standalone": bool(area_ha >= MIN_STANDALONE_HA),
    }
