"""Unit tests for packet- and time-threshold loss detection (owner C, task C-W2-02)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.recovery.loss import Recovery
from quiclite.wire.frames import AckFrame


def test_packet_threshold_declares_packets_three_behind_lost() -> None:
    recovery = Recovery(Config())
    for pn in range(10):
        recovery.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])
    assert recovery.bytes_in_flight == 10 * 1200

    result = recovery.on_ack_received(
        AckFrame(largest=9, delay_us=0, ranges=((5, 9),)), now=0.01
    )
    assert [pkt.pn for pkt in result.acked] == [5, 6, 7, 8, 9]
    # largest_acked = 9, so 9 - pn >= 3 for pn 0..4 (pn 4: 9 - 4 = 5).
    assert [pkt.pn for pkt in result.lost] == [0, 1, 2, 3, 4]
    assert recovery.bytes_in_flight == 0
    assert recovery.loss_time is None


def test_packet_below_threshold_waits_and_sets_loss_time() -> None:
    recovery = Recovery(Config())
    for pn in range(5):
        recovery.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])

    result = recovery.on_ack_received(
        AckFrame(largest=4, delay_us=0, ranges=((3, 4),)), now=0.01
    )
    # First RTT sample is 0.01, so loss_delay = 9/8 * 0.01 = 0.01125.
    # pn 2 has 4 - 2 = 2 < 3 and 0.01 - 0 < 0.01125, so it is NOT lost.
    assert [pkt.pn for pkt in result.lost] == [0, 1]
    assert [pkt.pn for pkt in recovery._sent.values()] == [2]
    assert recovery.bytes_in_flight == 1200
    assert recovery.loss_time == pytest.approx(0.01125)


def test_time_threshold_declares_lost_at_ack_when_delay_has_elapsed() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(1, now=0.01, size=1200, ack_eliciting=True, frames=[])

    result = recovery.on_ack_received(
        AckFrame(largest=1, delay_us=0, ranges=((1, 1),)), now=0.05
    )
    # RTT sample = 0.05 - 0.01 = 0.04, loss_delay = 9/8 * 0.04 = 0.045.
    # pn 0 was sent at 0 and 0.05 - 0 >= 0.045, so it is lost by the time rule.
    assert recovery.smoothed_rtt == pytest.approx(0.04)
    assert [pkt.pn for pkt in result.lost] == [0]
    assert recovery.bytes_in_flight == 0
    assert recovery.loss_time is None


def test_loss_time_fires_time_threshold_via_on_timeout() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])
    # Send pn 1 early enough that the RTT sample of 0.04 is taken at t=0.044,
    # just before pn 0 reaches its 0.045 s deadline.
    recovery.on_packet_sent(1, now=0.004, size=1200, ack_eliciting=True, frames=[])
    result = recovery.on_ack_received(
        AckFrame(largest=1, delay_us=0, ranges=((1, 1),)), now=0.044
    )
    assert recovery.smoothed_rtt == pytest.approx(0.04)
    assert result.lost == []

    loss_delay = 9 / 8 * 0.04
    # Before the deadline pn 0 is still stored and loss_time is armed.
    assert recovery.detect_lost(0.044) == []
    assert [pkt.pn for pkt in recovery._sent.values()] == [0]
    assert recovery.loss_time == pytest.approx(0.0 + loss_delay)

    # At the deadline the timer fires and returns the lost packet.
    lost = recovery.on_timeout(loss_delay)
    assert [pkt.pn for pkt in lost] == [0]
    assert recovery.bytes_in_flight == 0
    assert recovery.loss_time is None
