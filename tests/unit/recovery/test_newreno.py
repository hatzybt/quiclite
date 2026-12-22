"""Unit tests for NewReno congestion control through Recovery (owner C, task C-W4-01)."""
from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.recovery import Recovery
from quiclite.wire.frames import AckFrame


def _send(rec: Recovery, pn: int, size: int = 1200, now: float = 0.0) -> None:
    rec.on_packet_sent(pn, now=now, size=size, ack_eliciting=True, frames=[])


def _ack(rec: Recovery, pn: int, now: float) -> None:
    rec.on_ack_received(AckFrame(pn, 0, ((pn, pn),)), now=now)


def test_starts_with_initial_window() -> None:
    rec = Recovery(Config())
    assert rec.cwnd == 12000
    assert rec.ssthresh == float("inf")
    assert rec.recovery_start_time is None


def test_slow_start_adds_acked_bytes() -> None:
    rec = Recovery(Config())
    _send(rec, 0, size=1200, now=0.0)
    _ack(rec, 0, now=0.1)
    assert rec.cwnd == 13200

    _send(rec, 1, size=1200, now=0.1)
    _ack(rec, 1, now=0.2)
    assert rec.cwnd == 14400


def test_congestion_avoidance_adds_max_datagram_times_size_over_cwnd() -> None:
    rec = Recovery(Config())
    rec.ssthresh = 1000.0  # cwnd >= ssthresh -> congestion avoidance

    _send(rec, 0, size=1000, now=0.0)
    _ack(rec, 0, now=0.1)
    assert rec.cwnd == 12000 + 1200 * 1000 // 12000

    _send(rec, 1, size=1200, now=0.1)
    _ack(rec, 1, now=0.2)
    assert rec.cwnd == 12100 + 1200 * 1200 // 12100


def test_acks_of_non_ack_eliciting_packets_do_not_grow_cwnd() -> None:
    rec = Recovery(Config())
    rec.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=False, frames=[])
    _ack(rec, 0, now=0.1)
    assert rec.cwnd == 12000


def test_one_loss_halves_cwnd_and_sets_ssthresh() -> None:
    rec = Recovery(Config())
    _send(rec, 0, now=0.50)
    _send(rec, 1, now=0.52)
    _ack(rec, 1, now=0.72)  # RTT=0.20 -> loss_delay=0.225 -> pn 0 waits until 0.725
    lost = rec.on_timeout(1.0)
    assert [p.pn for p in lost] == [0]
    assert rec.ssthresh == 6600
    assert rec.cwnd == 6600
    assert rec.recovery_start_time == 1.0


def test_loss_floor_is_two_packets() -> None:
    rec = Recovery(Config())
    rec.cwnd = 4000
    rec.ssthresh = 4000.0
    _send(rec, 0, now=0.50)
    _send(rec, 1, now=0.52)
    _ack(rec, 1, now=0.72)  # CA: 4000 + 1200*1200//4000 = 4360 -> half = 2180 -> clamped to 2400
    lost = rec.on_timeout(1.0)
    assert [p.pn for p in lost] == [0]
    assert rec.ssthresh == 2400
    assert rec.cwnd == 2400


def test_many_losses_in_one_flight_cause_one_reduction() -> None:
    rec = Recovery(Config())
    for pn in range(6):
        _send(rec, pn, now=0.5 + pn * 0.01)
    res = rec.on_ack_received(AckFrame(5, 0, ((5, 5),)), now=1.0)
    assert [p.pn for p in res.lost] == [0, 1, 2]
    assert rec.cwnd == 6600
    assert rec.ssthresh == 6600
    assert rec.recovery_start_time == 1.0


def test_second_loss_before_recovery_start_does_not_reduce_again() -> None:
    rec = Recovery(Config())
    for pn in range(6):
        _send(rec, pn, now=0.5 + pn * 0.01)
    rec.on_ack_received(AckFrame(5, 0, ((5, 5),)), now=1.0)
    assert rec.cwnd == 6600

    later = rec.detect_lost(now=2.0)
    assert [p.pn for p in later] == [3, 4]
    assert rec.cwnd == 6600
    assert rec.recovery_start_time == 1.0


def test_loss_of_packet_sent_after_recovery_start_reduces_again() -> None:
    rec = Recovery(Config())
    for pn in range(4):
        _send(rec, pn, now=0.5)
    rec.on_ack_received(AckFrame(3, 0, ((3, 3),)), now=1.0)
    assert rec.cwnd == 6600

    for pn in range(4, 8):
        _send(rec, pn, now=1.5)
    rec.on_ack_received(AckFrame(7, 0, ((7, 7),)), now=2.0)
    expected = (6600 + 1200 * 1200 // 6600) // 2
    assert rec.cwnd == expected
    assert rec.ssthresh == expected
    assert rec.recovery_start_time == 2.0


def test_acks_before_recovery_start_do_not_grow_cwnd() -> None:
    rec = Recovery(Config())
    for pn in range(5):
        _send(rec, pn, now=0.5)
    rec.on_ack_received(AckFrame(4, 0, ((4, 4),)), now=1.0)
    assert rec.cwnd == 6600

    # pn 3 was sent at 0.5 <= recovery_start_time (1.0): acking it must not grow cwnd.
    rec.on_ack_received(AckFrame(4, 0, ((3, 4),)), now=1.05)
    assert rec.cwnd == 6600

    # A packet sent after recovery_start_time grows cwnd again.
    _send(rec, 5, now=1.1)
    _ack(rec, 5, now=1.2)
    assert rec.cwnd > 6600
