"""Unit tests for RttEstimator (owner C, task C-W1-01)."""
from __future__ import annotations

import pytest

from quiclite.core.recovery.rtt import RttEstimator


def test_initial_state_uses_spec_constants() -> None:
    rtt = RttEstimator()
    assert rtt.has_sample is False
    assert rtt.latest_rtt == 0.0
    assert rtt.min_rtt == 0.0
    assert rtt.smoothed_rtt == 0.333
    assert rtt.rttvar == pytest.approx(0.1665)  # 0.333 / 2


def test_first_sample_sets_min_smoothed_and_rttvar() -> None:
    rtt = RttEstimator()
    rtt.update(0.1, ack_delay=0.0, max_ack_delay=0.025)

    # Step 1 of spec 03 section 6:
    # min_rtt = smoothed_rtt = latest = 0.1
    # rttvar = latest / 2 = 0.1 / 2 = 0.05
    assert rtt.has_sample is True
    assert rtt.latest_rtt == 0.1
    assert rtt.min_rtt == 0.1
    assert rtt.smoothed_rtt == 0.1
    assert rtt.rttvar == pytest.approx(0.05)


def test_second_sample_with_zero_ack_delay() -> None:
    rtt = RttEstimator()
    rtt.update(0.1, ack_delay=0.0, max_ack_delay=0.025)
    rtt.update(0.2, ack_delay=0.0, max_ack_delay=0.025)

    # Step 2 of spec 03 section 6:
    # min_rtt = min(0.1, 0.2) = 0.1
    # ack_delay = min(0, 0.025) = 0
    # 0.2 >= min_rtt + ack_delay = 0.1 + 0 = 0.1, so adjusted = 0.2 - 0 = 0.2
    # rttvar = 3/4 * 0.05 + 1/4 * abs(0.1 - 0.2)
    #        = 0.0375 + 1/4 * 0.1 = 0.0375 + 0.025 = 0.0625
    # smoothed = 7/8 * 0.1 + 1/8 * 0.2 = 0.0875 + 0.025 = 0.1125
    assert rtt.rttvar == pytest.approx(0.0625)
    assert rtt.smoothed_rtt == pytest.approx(0.1125)
    assert rtt.min_rtt == 0.1
    assert rtt.latest_rtt == 0.2


def test_ack_delay_is_capped_at_max_ack_delay() -> None:
    rtt = RttEstimator()
    rtt.update(0.1, ack_delay=0.0, max_ack_delay=0.01)
    rtt.update(0.2, ack_delay=0.1, max_ack_delay=0.01)

    # min_rtt = min(0.1, 0.2) = 0.1
    # ack_delay = min(0.1, 0.01) = 0.01 (cap applies)
    # 0.2 >= 0.1 + 0.01 = 0.11, so adjusted = 0.2 - 0.01 = 0.19
    # smoothed = 7/8 * 0.1 + 1/8 * 0.19 = 0.0875 + 0.02375 = 0.11125
    # rttvar = 3/4 * 0.05 + 1/4 * abs(0.1 - 0.19) = 0.0375 + 0.0225 = 0.06
    assert rtt.smoothed_rtt == pytest.approx(0.11125)
    assert rtt.rttvar == pytest.approx(0.06)
    # Without the cap: adjusted would be 0.2 - 0.1 = 0.1, smoothed 0.1, rttvar 0.05.


def test_ack_delay_not_subtracted_below_min_rtt() -> None:
    rtt = RttEstimator()
    rtt.update(0.1, ack_delay=0.0, max_ack_delay=0.05)
    rtt.update(0.12, ack_delay=0.05, max_ack_delay=0.05)

    # min_rtt = min(0.1, 0.12) = 0.1
    # 0.12 >= 0.1 + 0.05 = 0.15? No, so adjusted stays at latest = 0.12.
    # rttvar = 3/4 * 0.05 + 1/4 * abs(0.1 - 0.12) = 0.0375 + 0.005 = 0.0425
    # smoothed = 7/8 * 0.1 + 1/8 * 0.12 = 0.0875 + 0.015 = 0.1025
    assert rtt.smoothed_rtt == pytest.approx(0.1025)
    assert rtt.rttvar == pytest.approx(0.0425)
    # If ack_delay were subtracted anyway: adjusted = 0.07, smoothed = 0.09625.


def test_min_rtt_tracks_lowest_latest_sample() -> None:
    rtt = RttEstimator()
    rtt.update(0.1, ack_delay=0.0, max_ack_delay=0.0)
    rtt.update(0.05, ack_delay=0.0, max_ack_delay=0.0)

    # min_rtt = min(0.1, 0.05) = 0.05: a later sample may lower min_rtt.
    assert rtt.min_rtt == 0.05
