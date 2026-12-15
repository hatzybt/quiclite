"""Unit tests for Recovery ACK processing (owner C, task C-W2-01)."""
from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.recovery.loss import Recovery
from quiclite.wire.frames import AckFrame


def test_ack_of_five_packets_clears_bytes_in_flight_and_sets_rtt() -> None:
    recovery = Recovery(Config())
    assert recovery.cwnd == 12000
    assert recovery.ssthresh == float("inf")
    assert recovery.probe_needed is False
    assert recovery.smoothed_rtt == 0.333  # K_INITIAL_RTT, before any sample

    for pn in range(5):
        recovery.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])
    assert recovery.bytes_in_flight == 5 * 1200

    result = recovery.on_ack_received(
        AckFrame(largest=4, delay_us=0, ranges=((0, 4),)), now=0.1
    )
    assert [pkt.pn for pkt in result.acked] == [0, 1, 2, 3, 4]
    assert result.lost == []  # loss detection is task C-W2-02
    assert recovery.bytes_in_flight == 0
    assert recovery.smoothed_rtt == 0.1  # first sample: smoothed = latest
    assert recovery.largest_acked == 4


def test_acking_again_returns_empty_and_takes_no_sample() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])
    assert len(recovery.on_ack_received(AckFrame(0, 0, ((0, 0),)), now=0.1).acked) == 1

    again = recovery.on_ack_received(AckFrame(0, 0, ((0, 0),)), now=1.0)
    assert again.acked == []
    assert again.lost == []
    assert recovery.smoothed_rtt == 0.1
    assert recovery.bytes_in_flight == 0


def test_ack_largest_not_newly_acked_takes_no_rtt_sample() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(5, now=0.2, size=1200, ack_eliciting=True, frames=[])
    recovery.on_ack_received(AckFrame(0, 0, ((0, 0),)), now=0.1)
    assert recovery.smoothed_rtt == 0.1

    # pn 5 is newly acked, but ack.largest (0) is not, so there is no RTT sample.
    result = recovery.on_ack_received(AckFrame(0, 0, ((5, 5),)), now=0.5)
    assert [pkt.pn for pkt in result.acked] == [5]
    assert recovery.smoothed_rtt == 0.1
    assert recovery.bytes_in_flight == 0


def test_non_ack_eliciting_packets_are_not_stored() -> None:
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=False, frames=[])
    assert recovery.bytes_in_flight == 0

    result = recovery.on_ack_received(AckFrame(0, 0, ((0, 0),)), now=0.1)
    assert result.acked == []
    assert result.lost == []
    assert recovery.smoothed_rtt == 0.333


def test_can_send_returns_true_until_congestion_control_is_connected() -> None:
    recovery = Recovery(Config())
    assert recovery.can_send(1200) is True
    assert recovery.can_send(12000) is True


def test_ack_with_no_ranges_covers_nothing_and_does_not_crash() -> None:
    """An ACK built without ranges must not raise in spurious-loss accounting.

    ``_count_spurious`` used to index ``ack.ranges[-1]`` unconditionally. The ACK codec
    guarantees 1..64 ranges (spec 01 section 5), but a directly built AckFrame can be
    empty, and that raised IndexError as soon as any loss had been recorded.
    """
    recovery = Recovery(Config())
    for pn in range(5):
        recovery.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])
    # Acking only pn 4 puts pn 0 and 1 past the packet threshold, so lost_pns is not empty.
    assert recovery.on_ack_received(AckFrame(4, 0, ((4, 4),)), now=0.1).lost

    result = recovery.on_ack_received(AckFrame(0, 0, ()), now=0.2)
    assert result.acked == []
    assert result.lost == []
    assert recovery.spurious_losses == 0
    assert recovery.bytes_in_flight == 2 * 1200  # pn 2 and 3 are still stored


def test_ack_with_no_ranges_acks_nothing() -> None:
    """The same guard on an empty flight: nothing becomes acked or lost."""
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])

    assert recovery.on_ack_received(AckFrame(0, 0, ()), now=0.1).acked == []
    assert recovery.bytes_in_flight == 1200
