"""Unit tests for sent-packet tracking through Recovery (owner C, task C-W1-02)."""
from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.recovery import Recovery
from quiclite.wire.frames import AckFrame


def test_ranges_ack_and_loss_ordering() -> None:
    rec = Recovery(Config())
    for pn in range(10):
        rec.on_packet_sent(pn, now=float(pn), size=100, ack_eliciting=True, frames=[])
    assert rec.bytes_in_flight == 1000

    # Two inclusive ranges in reverse order: acked comes back ascending pn.
    res = rec.on_ack_received(AckFrame(9, 0, ((7, 9), (2, 3))), now=10.0)
    assert [pkt.pn for pkt in res.acked] == [2, 3, 7, 8, 9]
    # 0, 1, 4, 5, 6 are all >= 3 behind largest_acked=9 -> declared lost ascending.
    assert [pkt.pn for pkt in res.lost] == [0, 1, 4, 5, 6]
    assert rec.bytes_in_flight == 0


def test_empty_recovery_handles_ack_and_timeout() -> None:
    rec = Recovery(Config())
    assert rec.bytes_in_flight == 0
    assert rec.next_timeout() is None
    res = rec.on_ack_received(AckFrame(9, 0, ((0, 9),)), now=1.0)
    assert res.acked == [] and res.lost == []


def test_non_ack_eliciting_does_not_arm_timer() -> None:
    rec = Recovery(Config())
    rec.on_packet_sent(0, now=1.0, size=100, ack_eliciting=False, frames=[])
    assert rec.next_timeout() is None
    assert rec.bytes_in_flight == 0
    rec.on_packet_sent(1, now=1.0, size=100, ack_eliciting=True, frames=[])
    assert rec.next_timeout() is not None
    assert rec.bytes_in_flight == 100


def test_out_of_order_sent_pns_still_ack_in_ascending_order() -> None:
    rec = Recovery(Config())
    for pn in (5, 1, 9, 3):
        rec.on_packet_sent(pn, now=0.0, size=100, ack_eliciting=True, frames=[])
    assert rec.on_ack_received(AckFrame(0, 0, ()), now=0.1).acked == []
    res = rec.on_ack_received(AckFrame(9, 0, ((0, 10),)), now=0.1)
    assert [pkt.pn for pkt in res.acked] == [1, 3, 5, 9]
    assert rec.bytes_in_flight == 0
