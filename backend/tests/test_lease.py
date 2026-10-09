import pytest

from services.lease import (
    LEASE_BASE_EUR_HA,
    LEASE_EEG_BONUS_EUR_HA,
    LEASE_GRID_BONUS_EUR_HA,
    estimate_lease,
)


def test_worst_case_is_base_range():
    lease = estimate_lease(area_ha=20, eeg_share=0, grid_score=0)
    assert lease["lease_low_eur_ha"] == 1_200        # 1 500 − 20 %
    assert lease["lease_high_eur_ha"] == 1_800       # 1 500 + 20 %
    assert lease["lease_low_total"] == 24_000
    assert lease["standalone"] is True


def test_best_case_eeg_and_grid():
    lease = estimate_lease(area_ha=10, eeg_share=1, grid_score=1)
    mid = LEASE_BASE_EUR_HA + LEASE_EEG_BONUS_EUR_HA + LEASE_GRID_BONUS_EUR_HA
    assert lease["lease_low_eur_ha"] == pytest.approx(mid * 0.8, abs=50)
    assert lease["lease_high_eur_ha"] == pytest.approx(mid * 1.2, abs=50)


def test_landscape_protection_lowers_lease():
    free = estimate_lease(area_ha=10, eeg_share=1, grid_score=1)
    lsg = estimate_lease(area_ha=10, eeg_share=1, grid_score=1, restricted_share=1)
    assert lsg["lease_high_eur_ha"] < free["lease_high_eur_ha"]


def test_small_parcel_not_standalone():
    assert estimate_lease(area_ha=3, eeg_share=0, grid_score=0)["standalone"] is False


def test_values_are_rounded_to_100():
    lease = estimate_lease(area_ha=7.3, eeg_share=0.37, grid_score=0.61, restricted_share=0.12)
    assert all(v % 100 == 0 for k, v in lease.items() if k != "standalone")
