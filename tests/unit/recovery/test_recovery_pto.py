"""Unit tests for PTO timers (owner C, task C-W2-03)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.recovery.loss import Recovery
from quiclite.wire.frames import AckFrame

# Before the first RTT sample: smoothed_rtt = 0.333, rttvar = 0.1665, max_ack_delay = 0.025.
_BASE_INTERVAL = 0.333 + 4 * 0.1665 + 0.025  # 1.024 s


def test_next_timeout_is_none_without_ack_eliciting_packets_in_flight() -> None:
    recovery = Recovery(Config())
    assert recovery.next_timeout() is None

    # Non-ack-eliciting packets are not stored, so they do not arm a timer.
    recovery.on_packet_sent(0, now=1.0, size=1200, ack_eliciting=False, frames=[])
    assert recovery.next_timeout() is None


def test_next_timeout_uses_initial_rtt_and_max_ack_delay() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=1.0, size=1200, ack_eliciting=True, frames=[])

    assert _BASE_INTERVAL == pytest.approx(1.024)
    assert recovery.next_timeout() == pytest.approx(1.0 + _BASE_INTERVAL)
    assert recovery.next_timeout() == pytest.approx(2.024)


def test_pto_sets_probe_needed_and_doubles_the_interval() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=1.0, size=1200, ack_eliciting=True, frames=[])
    deadline = 1.0 + _BASE_INTERVAL

    assert recovery.on_timeout(deadline) == []
    assert recovery.probe_needed is True
    assert recovery.pto_count == 1
    # The deadline is still measured from the last send, with a x2 backoff.
    assert recovery.next_timeout() == pytest.approx(1.0 + 2 * _BASE_INTERVAL)
    assert recovery.next_timeout() == pytest.approx(3.048)


def test_loss_time_has_priority_over_pto() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(1, now=0.004, size=1200, ack_eliciting=True, frames=[])
    recovery.on_ack_received(AckFrame(1, 0, ((1, 1),)), now=0.044)
    assert recovery.loss_time == pytest.approx(0.045)

    # A newer packet stays in flight, so a PTO deadline exists as well.
    recovery.on_packet_sent(2, now=0.05, size=1200, ack_eliciting=True, frames=[])
    after_ack_interval = 0.04 + 4 * 0.02 + 0.025  # RTT sample 0.04 -> rttvar 0.02
    assert recovery.next_timeout() == pytest.approx(0.045)  # not 0.05 + interval

    lost = recovery.on_timeout(0.045)
    assert [pkt.pn for pkt in lost] == [0]
    assert recovery.probe_needed is False
    assert recovery.pto_count == 0
    assert recovery.loss_time is None
    assert recovery.next_timeout() == pytest.approx(0.05 + after_ack_interval)


def test_ack_resets_pto_count_to_base_interval() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=1.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_timeout(1.0 + _BASE_INTERVAL)
    assert recovery.pto_count == 1
    assert recovery.next_timeout() == pytest.approx(1.0 + 2 * _BASE_INTERVAL)

    recovery.on_packet_sent(1, now=2.5, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(2, now=2.55, size=1200, ack_eliciting=True, frames=[])
    # ack.largest (0) is not newly acked, so no RTT sample is taken and the
    # base interval stays the initial one; pto_count is the only thing reset.
    recovery.on_ack_received(AckFrame(0, 0, ((1, 1),)), now=2.6)

    assert recovery.pto_count == 0
    assert recovery.smoothed_rtt == pytest.approx(0.333)
    assert recovery.next_timeout() == pytest.approx(2.55 + _BASE_INTERVAL)
