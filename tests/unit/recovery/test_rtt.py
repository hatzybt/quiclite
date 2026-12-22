"""Unit tests for RTT estimation through Recovery (owner C, task C-W1-01)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.recovery import Recovery
from quiclite.wire.frames import AckFrame


def _sample(rec: Recovery, pn: int, rtt: float, ack_delay_s: float = 0.0) -> None:
    """Send packet ``pn`` at t=0 and ACK it at t=rtt with ``ack_delay_s``."""
    rec.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])
    rec.on_ack_received(AckFrame(pn, int(round(ack_delay_s * 1e6)), ((pn, pn),)), now=rtt)


def test_initial_state_uses_spec_constants() -> None:
    rec = Recovery(Config())
    assert rec.has_rtt_sample is False
    assert rec.latest_rtt == 0.0
    assert rec.min_rtt == 0.0
    assert rec.smoothed_rtt == 0.333
    assert rec.rttvar == pytest.approx(0.1665)  # 0.333 / 2


def test_first_sample_sets_min_smoothed_and_rttvar() -> None:
    rec = Recovery(Config(max_ack_delay=0.025))
    _sample(rec, 0, 0.1)

    assert rec.has_rtt_sample is True
    assert rec.latest_rtt == 0.1
    assert rec.min_rtt == 0.1
    assert rec.smoothed_rtt == 0.1
    assert rec.rttvar == pytest.approx(0.05)


def test_second_sample_with_zero_ack_delay() -> None:
    rec = Recovery(Config(max_ack_delay=0.025))
    _sample(rec, 0, 0.1)
    _sample(rec, 1, 0.2)

    assert rec.rttvar == pytest.approx(0.0625)
    assert rec.smoothed_rtt == pytest.approx(0.1125)
    assert rec.min_rtt == 0.1
    assert rec.latest_rtt == 0.2


def test_ack_delay_is_capped_at_max_ack_delay() -> None:
    rec = Recovery(Config(max_ack_delay=0.01))
    _sample(rec, 0, 0.1)
    _sample(rec, 1, 0.2, ack_delay_s=0.1)

    assert rec.smoothed_rtt == pytest.approx(0.11125)
    assert rec.rttvar == pytest.approx(0.06)


def test_ack_delay_not_subtracted_below_min_rtt() -> None:
    rec = Recovery(Config(max_ack_delay=0.05))
    _sample(rec, 0, 0.1)
    _sample(rec, 1, 0.12, ack_delay_s=0.05)

    assert rec.smoothed_rtt == pytest.approx(0.1025)
    assert rec.rttvar == pytest.approx(0.0425)


def test_min_rtt_tracks_lowest_latest_sample() -> None:
    rec = Recovery(Config(max_ack_delay=0.0))
    _sample(rec, 0, 0.1)
    _sample(rec, 1, 0.05)

    assert rec.min_rtt == 0.05
