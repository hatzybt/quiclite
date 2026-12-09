"""Congestion-control wiring inside Recovery (owner C, task C-W4-02)."""
from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.recovery.loss import Recovery
from quiclite.wire.frames import AckFrame


def _send_packets(recovery: Recovery, pns: range, start_time: float = 0.0) -> None:
    for pn in pns:
        recovery.on_packet_sent(
            pn, now=start_time + pn * 0.001, size=1200, ack_eliciting=True, frames=[]
        )


def test_can_send_is_gated_by_the_congestion_window() -> None:
    recovery = Recovery(Config())
    _send_packets(recovery, range(10))

    assert recovery.bytes_in_flight == 12000
    assert recovery.cwnd == 12000
    assert recovery.can_send(1200) is False

    recovery.on_ack_received(AckFrame(0, 0, ((0, 0),)), now=0.1)

    assert recovery.bytes_in_flight == 10800
    assert recovery.cwnd == 13200  # slow start: one 1200-byte packet acked
    assert recovery.can_send(1200) is True


def test_loss_reduces_cwnd_once_per_flight() -> None:
    recovery = Recovery(Config())
    _send_packets(recovery, range(10))

    # Ack pn=9: the packet threshold declares pn 0..6 lost in one event.
    result = recovery.on_ack_received(AckFrame(9, 0, ((9, 9),)), now=1.0)

    assert [packet.pn for packet in result.lost] == [0, 1, 2, 3, 4, 5, 6]
    assert recovery.cwnd == 6600
    assert recovery.ssthresh == 6600
    assert recovery._cc.recovery_start_time == 1.0

    # pn 7 and 8 were also sent before recovery_start_time. Declaring them lost
    # later must not cut the window a second time for the same flight.
    before_cwnd = recovery.cwnd
    lost = recovery.detect_lost(now=1.5)
    assert [packet.pn for packet in lost] == [7, 8]
    assert recovery.cwnd == before_cwnd
    assert recovery.ssthresh == 6600


def test_loss_of_a_packet_sent_after_recovery_cuts_again() -> None:
    recovery = Recovery(Config())
    _send_packets(recovery, range(10))
    recovery.on_ack_received(AckFrame(9, 0, ((9, 9),)), now=1.0)
    assert recovery.cwnd == 6600

    # These four packets are sent after recovery_start_time (1.0).
    _send_packets(recovery, range(10, 14), start_time=2.0)
    recovery.on_ack_received(AckFrame(13, 0, ((13, 13),)), now=3.0)

    # Ack grew 6600 -> 6818 in congestion avoidance; the new flight then halves it.
    assert recovery.cwnd == 6818 // 2
    assert recovery.ssthresh == 6818 // 2
    assert recovery._cc.recovery_start_time == 3.0
