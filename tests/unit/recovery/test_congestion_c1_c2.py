"""C1 and C2 congestion-control tests (owner C, task C-W4-03).

C1: slow start doubles the window roughly every 50 ms RTT.
C2: a loss halves the window once, even when one flight loses several packets.
"""
from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.recovery.loss import Recovery
from quiclite.wire.frames import AckFrame

PACKET = 1200
RTT = 0.05


def _send(recovery: Recovery, pns: list[int], now: float) -> None:
    for pn in pns:
        recovery.on_packet_sent(pn, now=now, size=PACKET, ack_eliciting=True, frames=[])


def _ack(first: int, last: int) -> AckFrame:
    return AckFrame(largest=last, delay_us=0, ranges=((first, last),))


def _enter_congestion_avoidance() -> Recovery:
    """Run one flight into a loss so cwnd == ssthresh and acks grow in CA."""
    recovery = Recovery(Config())
    _send(recovery, list(range(10)), now=0.0)

    # Ack the newest packet: pns 0..6 are packet-threshold lost, so the first
    # flight halves the window once and switches NewReno into congestion avoidance.
    recovery.on_ack_received(_ack(9, 9), now=0.05)
    assert recovery._cc.cwnd == 6600
    assert recovery._cc.ssthresh == 6600

    # pns 7 and 8 were still waiting. Losing them later is the same flight and
    # must not cut the window a second time.
    recovery.detect_lost(now=0.2)
    assert recovery._cc.cwnd == 6600
    return recovery


def test_c1_slow_start_doubles_cwnd_each_rtt() -> None:
    recovery = Recovery(Config())
    next_pn = 0

    for round_index in range(5):
        cwnd_before = recovery._cc.cwnd
        packets_this_round = cwnd_before // PACKET
        pns = list(range(next_pn, next_pn + packets_this_round))
        next_pn += packets_this_round

        sent_at = round_index * RTT
        _send(recovery, pns, now=sent_at)
        result = recovery.on_ack_received(_ack(pns[0], pns[-1]), now=sent_at + RTT)

        # C1 is loss-free until the first loss; this scenario must not lose any.
        assert result.lost == []
        ratio = recovery._cc.cwnd / cwnd_before
        assert 1.8 <= ratio <= 2.2


def test_c2_single_loss_in_congestion_avoidance_halves_cwnd() -> None:
    recovery = _enter_congestion_avoidance()

    # A two-packet flight: ack the newer one, so the older one only times out.
    _send(recovery, [10, 11], now=1.0)
    recovery.on_ack_received(_ack(11, 11), now=1.05)

    # Capture the window just before the loss event (after the ACK grew it).
    cwnd_before = recovery._cc.cwnd
    lost = recovery.on_timeout(now=1.06)

    assert [packet.pn for packet in lost] == [10]
    assert recovery._cc.ssthresh == cwnd_before // 2
    assert recovery._cc.cwnd == recovery._cc.ssthresh


def test_c2_five_losses_in_one_flight_cause_one_reduction() -> None:
    recovery = _enter_congestion_avoidance()

    # Send pns 10..17 as one flight, then ack pn 17. The packets pn 10..14 are
    # three or more behind the largest ack, so exactly five are declared lost.
    _send(recovery, list(range(10, 18)), now=1.0)
    cwnd_after_ack = recovery._cc.cwnd + PACKET * PACKET // recovery._cc.cwnd

    result = recovery.on_ack_received(_ack(17, 17), now=1.05)

    assert [packet.pn for packet in result.lost] == [10, 11, 12, 13, 14]
    assert recovery._cc.ssthresh == cwnd_after_ack // 2
    assert recovery._cc.cwnd == cwnd_after_ack // 2

    # pns 15 and 16 also belong to the same flight. Losing them later must not
    # halve the window again: one flight, one reduction.
    cwnd_after_reduction = recovery._cc.cwnd
    later_losses = recovery.detect_lost(now=1.2)

    assert [packet.pn for packet in later_losses] == [15, 16]
    assert recovery._cc.cwnd == cwnd_after_reduction
    assert recovery._cc.ssthresh == cwnd_after_ack // 2
