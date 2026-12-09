"""Unit tests for the PTO backoff cap and reset rules (owner C, task C-W3-02)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.recovery.loss import MAX_PTO_BACKOFF_EXP, Recovery
from quiclite.wire.frames import AckFrame

# Before the first RTT sample: smoothed_rtt = 0.333, rttvar = 0.1665, max_ack_delay = 0.025.
_BASE_INTERVAL = 0.333 + 4 * 0.1665 + 0.025  # 1.024 s
_CAP = 2**MAX_PTO_BACKOFF_EXP


def _send_and_poll(recovery: Recovery, pn: int, now: float, timeouts: int) -> list[float]:
    """Send one ack-eliciting packet, then fire ``timeouts`` PTOs; return deadlines."""
    recovery.on_packet_sent(pn, now=now, size=1200, ack_eliciting=True, frames=[])
    deadlines: list[float] = []
    for _ in range(timeouts):
        deadline = recovery.next_timeout()
        assert deadline is not None
        deadlines.append(deadline)
        assert recovery.on_timeout(deadline) == []
    return deadlines


def test_ten_consecutive_ptos_never_exceed_cap() -> None:
    recovery = Recovery(Config())
    sent_at = 1.0
    recovery.on_packet_sent(0, now=sent_at, size=1200, ack_eliciting=True, frames=[])

    for expected_count in range(1, 11):
        deadline = recovery.next_timeout()
        assert deadline is not None
        interval = deadline - sent_at
        assert interval <= _BASE_INTERVAL * _CAP
        recovery.on_timeout(deadline)
        # The counter keeps rising past the cap even though the wait stops growing.
        assert recovery.pto_count == expected_count


def test_pto_interval_doubles_up_to_the_cap() -> None:
    recovery = Recovery(Config())
    sent_at = 1.0
    intervals: list[float] = []
    recovery.on_packet_sent(0, now=sent_at, size=1200, ack_eliciting=True, frames=[])

    for _ in range(10):
        deadline = recovery.next_timeout()
        assert deadline is not None
        intervals.append(deadline - sent_at)
        recovery.on_timeout(deadline)

    for index, interval in enumerate(intervals):
        expected = _BASE_INTERVAL * 2 ** min(index, MAX_PTO_BACKOFF_EXP)
        assert interval == pytest.approx(expected)

    # Each step doubles until the cap, then holds at base * 2**6.
    for earlier, later in zip(intervals[:6], intervals[1:7], strict=True):
        assert later == pytest.approx(2 * earlier)
    for capped in intervals[MAX_PTO_BACKOFF_EXP:]:
        assert capped == pytest.approx(_BASE_INTERVAL * _CAP)


def test_ack_of_new_packet_resets_pto_backoff() -> None:
    recovery = Recovery(Config())
    _send_and_poll(recovery, pn=0, now=1.0, timeouts=3)
    assert recovery.pto_count == 3
    assert recovery.next_timeout() == pytest.approx(1.0 + _BASE_INTERVAL * 8)

    # A packet sent later is the new base of the PTO deadline.
    recovery.on_packet_sent(1, now=10.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(2, now=10.1, size=1200, ack_eliciting=True, frames=[])
    result = recovery.on_ack_received(AckFrame(1, 0, ((1, 1),)), now=10.5)

    assert [pkt.pn for pkt in result.acked] == [1]
    assert recovery.pto_count == 0
    # RTT sample 0.5: smoothed = 0.5, rttvar = 0.25.
    reset_interval = 0.5 + 4 * 0.25 + 0.025
    assert recovery.next_timeout() == pytest.approx(10.1 + reset_interval)
    assert recovery.next_timeout() == pytest.approx(10.1 + reset_interval * 1)
