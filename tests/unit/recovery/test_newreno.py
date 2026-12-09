"""Unit tests for NewReno congestion control (owner C, task C-W4-01)."""
from __future__ import annotations

from quiclite.core.interfaces import SentPacket
from quiclite.core.recovery.newreno import NewReno


def _packet(
    pn: int = 0,
    size: int = 1200,
    time_sent: float = 0.0,
    in_flight: bool = True,
) -> SentPacket:
    return SentPacket(
        pn=pn,
        time_sent=time_sent,
        size=size,
        ack_eliciting=True,
        frames=[],
        in_flight=in_flight,
    )


def test_starts_with_initial_window() -> None:
    reno = NewReno()
    assert reno.cwnd == 12000
    assert reno.ssthresh == float("inf")
    assert reno.recovery_start_time is None


def test_slow_start_adds_acked_bytes() -> None:
    reno = NewReno()
    reno.on_packets_acked([_packet(size=1200)], now=0.1)
    assert reno.cwnd == 13200

    reno.on_packets_acked([_packet(pn=1, size=1200)], now=0.2)
    assert reno.cwnd == 14400


def test_congestion_avoidance_adds_max_datagram_times_size_over_cwnd() -> None:
    reno = NewReno()
    reno.ssthresh = 1000.0  # now cwnd >= ssthresh, so we are in congestion avoidance

    reno.on_packets_acked([_packet(size=1000)], now=0.1)
    assert reno.cwnd == 12000 + 1200 * 1000 // 12000  # +100

    reno.on_packets_acked([_packet(pn=1, size=1200)], now=0.2)
    assert reno.cwnd == 12100 + 1200 * 1200 // 12100


def test_acks_of_packets_not_in_flight_do_not_grow_cwnd() -> None:
    reno = NewReno()
    reno.on_packets_acked([_packet(in_flight=False)], now=0.1)
    assert reno.cwnd == 12000


def test_one_loss_halves_cwnd_and_sets_ssthresh() -> None:
    reno = NewReno()
    reno.on_packets_lost([_packet(time_sent=0.5)], now=1.0)

    assert reno.ssthresh == 6000
    assert reno.cwnd == 6000
    assert reno.recovery_start_time == 1.0


def test_loss_floor_is_two_packets() -> None:
    reno = NewReno()
    reno.cwnd = 4000
    reno.on_packets_lost([_packet(time_sent=0.5)], now=1.0)

    assert reno.ssthresh == 2400
    assert reno.cwnd == 2400


def test_many_losses_in_one_flight_cause_one_reduction() -> None:
    reno = NewReno()
    reno.on_packets_lost(
        [_packet(pn=0, time_sent=0.5), _packet(pn=1, time_sent=0.6)], now=1.0
    )

    assert reno.cwnd == 6000
    assert reno.ssthresh == 6000
    assert reno.recovery_start_time == 1.0


def test_second_loss_before_recovery_start_does_not_reduce_again() -> None:
    reno = NewReno()
    reno.on_packets_lost([_packet(time_sent=0.5)], now=1.0)
    assert reno.cwnd == 6000

    reno.on_packets_lost([_packet(pn=1, time_sent=0.9)], now=2.0)
    assert reno.cwnd == 6000
    assert reno.recovery_start_time == 1.0


def test_loss_of_packet_sent_after_recovery_start_reduces_again() -> None:
    reno = NewReno()
    reno.on_packets_lost([_packet(time_sent=0.5)], now=1.0)
    reno.on_packets_lost([_packet(pn=1, time_sent=1.5)], now=2.0)

    assert reno.cwnd == 3000
    assert reno.ssthresh == 3000
    assert reno.recovery_start_time == 2.0


def test_acks_before_recovery_start_do_not_grow_cwnd() -> None:
    reno = NewReno()
    reno.on_packets_lost([_packet(time_sent=0.5)], now=1.0)
    assert reno.cwnd == 6000

    reno.on_packets_acked([_packet(pn=1, time_sent=0.9)], now=1.5)
    assert reno.cwnd == 6000

    # A packet sent after recovery_start_time may grow the window again.
    reno.on_packets_acked([_packet(pn=2, time_sent=1.1)], now=1.6)
    assert reno.cwnd > 6000
