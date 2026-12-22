"""Regression tests for Stage 1 recovery audit findings (RECV-01, 03..07, 09, 10)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config, SentPacket
from quiclite.core.recovery.loss import Recovery
from quiclite.wire.frames import AckFrame


def test_recv01_forged_ack_largest_does_not_poison_largest_acked() -> None:
    """RECV-01: forged ack.largest beyond sent PNs must not poison largest_acked."""
    recovery = Recovery(Config())
    for pn in range(6):
        recovery.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])

    forged = AckFrame(largest=1_000_000, delay_us=0, ranges=((1_000_000, 1_000_000), (0, 0)))
    res = recovery.on_ack_received(forged, now=0.05)
    assert [pkt.pn for pkt in res.acked] == [0]
    assert res.lost == []
    assert recovery.largest_acked == 0

    for pn in range(6, 10):
        recovery.on_packet_sent(pn, now=0.06, size=1200, ack_eliciting=True, frames=[])
    honest = recovery.on_ack_received(AckFrame(6, 0, ((6, 6),)), now=0.10)
    assert [pkt.pn for pkt in honest.acked] == [6]
    assert all(pkt.pn < 6 for pkt in honest.lost)


def test_recv03_loss_time_exact_deadline_makes_progress_without_ulp_stall() -> None:
    """RECV-03: calling on_timeout(next_timeout()) at exact loss_time declares loss."""
    recovery = Recovery(Config())
    recovery.on_packet_sent(0, now=1.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(1, now=1.004, size=1200, ack_eliciting=True, frames=[])
    recovery.on_ack_received(AckFrame(1, 0, ((1, 1),)), now=1.044)

    deadline = recovery.next_timeout()
    assert deadline is not None
    lost = recovery.on_timeout(deadline)
    assert [pkt.pn for pkt in lost] == [0]
    assert recovery.loss_time is None


def test_recv04_on_timeout_idle_or_early_does_not_fire_spurious_pto() -> None:
    """RECV-04: idle or early on_timeout calls must not increment pto_count or arm probe."""
    recovery = Recovery(Config())
    assert recovery.on_timeout(0.999) == []
    assert recovery.pto_count == 0
    assert recovery.probe_needed is False

    # Armed loss_time: early call must not fire PTO.
    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(1, now=0.004, size=1200, ack_eliciting=True, frames=[])
    recovery.on_ack_received(AckFrame(1, 0, ((1, 1),)), now=0.044)
    assert recovery.loss_time is not None
    assert recovery.on_timeout(recovery.loss_time - 0.001) == []
    assert recovery.pto_count == 0
    assert recovery.probe_needed is False

    # Armed PTO deadline: early call must not fire PTO.
    rec2 = Recovery(Config())
    rec2.on_packet_sent(0, now=1.0, size=1200, ack_eliciting=True, frames=[])
    dl = rec2.next_timeout()
    assert dl is not None
    assert rec2.on_timeout(dl - 0.001) == []
    assert rec2.pto_count == 0
    assert rec2.probe_needed is False


def test_recv05_negative_rtt_and_negative_ack_delay_clamped() -> None:
    """RECV-05: negative RTT samples are ignored and negative ack_delay clamped to 0."""
    rec = Recovery(Config(max_ack_delay=0.025))
    rec.on_packet_sent(0, now=1.0, size=1200, ack_eliciting=True, frames=[])
    rec.on_ack_received(AckFrame(0, 0, ((0, 0),)), now=0.5)  # negative RTT (-0.5)
    assert rec.has_rtt_sample is False
    assert rec.smoothed_rtt == pytest.approx(0.333)

    rec.on_packet_sent(1, now=1.0, size=1200, ack_eliciting=True, frames=[])
    rec.on_ack_received(AckFrame(1, 0, ((1, 1),)), now=1.10)
    rec.on_packet_sent(2, now=1.2, size=1200, ack_eliciting=True, frames=[])
    rec.on_ack_received(AckFrame(2, -10_000_000, ((2, 2),)), now=1.30)
    assert rec.smoothed_rtt == pytest.approx(0.10)
    assert rec.min_rtt == pytest.approx(0.10)


def test_recv06_config_max_datagram_size_and_initial_cwnd_honored() -> None:
    """RECV-06: Recovery uses Config.max_datagram_size and initial_cwnd_packets."""
    recovery = Recovery(Config(max_datagram_size=1400, initial_cwnd_packets=20))
    assert recovery.cwnd == 28_000
    assert recovery.min_cwnd == 2800


def test_recv07_duplicate_pn_does_not_leak_bytes_in_flight() -> None:
    """RECV-07: re-recording an existing pn does not leak bytes_in_flight; negative size raises."""
    recovery = Recovery(Config())
    with pytest.raises(ValueError):
        recovery.on_packet_sent(0, now=0.0, size=-1, ack_eliciting=True, frames=[])

    recovery.on_packet_sent(0, now=0.0, size=1200, ack_eliciting=True, frames=[])
    recovery.on_packet_sent(0, now=0.1, size=800, ack_eliciting=True, frames=[])
    assert recovery.bytes_in_flight == 800
    recovery.on_ack_received(AckFrame(0, 0, ((0, 0),)), now=0.2)
    assert recovery.bytes_in_flight == 0


def test_recv09_spurious_loss_fast_path_and_accuracy() -> None:
    """RECV-09: spurious loss tracking skips disjoint ranges and counts overlaps once."""
    recovery = Recovery(Config())
    for pn in range(6):
        recovery.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])
    # Acking pn 5 declares 0..2 lost.
    res = recovery.on_ack_received(AckFrame(5, 0, ((5, 5),)), now=0.05)
    assert [p.pn for p in res.lost] == [0, 1, 2]
    assert recovery.spurious_losses == 0

    # Disjoint ACK for newer PNs hits fast path without changing spurious_losses.
    recovery.on_packet_sent(6, now=0.06, size=1200, ack_eliciting=True, frames=[])
    recovery.on_ack_received(AckFrame(6, 0, ((6, 6),)), now=0.10)
    assert recovery.spurious_losses == 0

    # Late ACK covering lost pn 1 counts once even if repeated.
    recovery.on_ack_received(AckFrame(6, 0, ((6, 6), (1, 1))), now=0.12)
    recovery.on_ack_received(AckFrame(6, 0, ((6, 6), (1, 1))), now=0.13)
    assert recovery.spurious_losses == 1


def test_recv02_true_newreno_halving_and_no_cwnd_increase_on_loss() -> None:
    """RECV-02 / ADR 0008: NewReno cuts cwnd to ssthresh and never increases cwnd on loss."""
    recovery = Recovery(Config())
    for pn in range(10):
        recovery.on_packet_sent(pn, now=0.0, size=1200, ack_eliciting=True, frames=[])
    # Ack pn=3: grows cwnd in slow start to 13200, loses pn=0 -> cuts to ssthresh=6600.
    res = recovery.on_ack_received(AckFrame(3, 0, ((3, 3),)), now=0.05)
    assert [pkt.pn for pkt in res.lost] == [0]
    assert recovery.ssthresh == 6600
    assert recovery.cwnd == 6600

    # Add probes while in recovery and lose earlier packets in the same epoch: cwnd stays 6600.
    for pn in range(10, 12):
        recovery.on_packet_sent(pn, now=0.06, size=1200, ack_eliciting=True, frames=[])
    res2 = recovery.on_ack_received(AckFrame(6, 0, ((6, 6),)), now=0.07)
    assert res2.lost
    assert recovery.cwnd == 6600


def test_recv10_newreno_ignores_non_in_flight_lost_packets() -> None:
    """RECV-10: loss accounting ignores packets with in_flight=False."""
    rec = Recovery(Config())
    before = rec.cwnd
    rec._cc_on_lost(
        [
            SentPacket(
                pn=0, time_sent=0.0, size=1200, ack_eliciting=False, frames=[], in_flight=False
            )
        ],
        now=0.1,
    )
    assert rec.cwnd == before
    assert rec.recovery_start_time is None
