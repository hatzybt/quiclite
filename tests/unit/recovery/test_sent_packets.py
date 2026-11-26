"""Unit tests for SentPackets (owner C, task C-W1-02)."""
from __future__ import annotations

from quiclite.core.interfaces import SentPacket
from quiclite.core.recovery.sent_packets import SentPackets


def make_packet(pn: int, ack_eliciting: bool = True) -> SentPacket:
    return SentPacket(pn=pn, time_sent=float(pn), size=100, ack_eliciting=ack_eliciting, frames=[])


def test_ranges_pop_and_older_than_or_equal() -> None:
    packets = SentPackets()
    for pn in range(10):
        packets.add(make_packet(pn))

    # Two inclusive ranges, overlapping in neither order nor content:
    # (7, 9) -> 7, 8, 9 and (2, 3) -> 2, 3; result is ascending pn.
    assert [pkt.pn for pkt in packets.in_ranges(((7, 9), (2, 3)))] == [2, 3, 7, 8, 9]

    # Popping removes the packet from the map.
    removed = packets.pop(2)
    assert removed is not None and removed.pn == 2
    assert len(packets) == 9

    # pn 2 is gone, so only 0, 1, 3, 4 remain at or below 4.
    assert [pkt.pn for pkt in packets.older_than_or_equal(4)] == [0, 1, 3, 4]


def test_empty_map() -> None:
    packets = SentPackets()
    assert len(packets) == 0
    assert packets.pop(1) is None
    assert packets.in_ranges(((0, 9),)) == []
    assert packets.older_than_or_equal(4) == []
    assert packets.any_ack_eliciting() is False
    assert list(packets.values()) == []


def test_any_ack_eliciting_and_values() -> None:
    packets = SentPackets()
    packets.add(make_packet(0, ack_eliciting=False))
    assert packets.any_ack_eliciting() is False
    packets.add(make_packet(1, ack_eliciting=True))
    assert packets.any_ack_eliciting() is True
    assert [pkt.pn for pkt in packets.values()] == [0, 1]


def test_queries_sort_by_pn_even_when_added_out_of_order() -> None:
    packets = SentPackets()
    for pn in (5, 1, 9, 3):
        packets.add(make_packet(pn))

    assert packets.in_ranges(()) == []
    assert [pkt.pn for pkt in packets.in_ranges(((0, 10),))] == [1, 3, 5, 9]
    assert [pkt.pn for pkt in packets.older_than_or_equal(5)] == [1, 3, 5]
