"""Recovery: sent-packet tracking, RTT, loss detection, PTO, congestion window (owner C)."""
from __future__ import annotations

from collections.abc import Sequence

from quiclite.core.interfaces import AckResult, Config, SentPacket
from quiclite.core.recovery.rtt import RttEstimator
from quiclite.core.recovery.sent_packets import SentPackets
from quiclite.wire.frames import AckFrame, Frame

# docs/spec/03-algorithms.md section 1: initial cwnd = 10 * 1200.
_INITIAL_CWND = 10 * 1200


class Recovery:
    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    probe_needed: bool  # set True by on_timeout() on a PTO; the CALLER (Connection) clears it

    def __init__(self, config: Config) -> None:
        self.config = config
        self.bytes_in_flight = 0
        self.cwnd = _INITIAL_CWND
        self.ssthresh = float("inf")
        self.probe_needed = False
        self._rtt = RttEstimator()
        self.smoothed_rtt = self._rtt.smoothed_rtt
        self._sent = SentPackets()
        self.largest_acked = -1
        self.last_ack_eliciting_time: float | None = None

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None:
        """Store ack-eliciting packets only (spec 03 section 6, step 3)."""
        if not ack_eliciting:
            return
        self._sent.add(
            SentPacket(
                pn=pn,
                time_sent=now,
                size=size,
                ack_eliciting=True,
                frames=list(frames),
            )
        )
        self.bytes_in_flight += size
        self.last_ack_eliciting_time = now

    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult:
        """acked = newly acked packets; lost = packets newly declared lost by this ACK."""
        acked = self._sent.in_ranges(ack.ranges)
        if not acked:
            return AckResult([], [])

        if any(pkt.pn == ack.largest for pkt in acked):
            sent_time = next(pkt.time_sent for pkt in acked if pkt.pn == ack.largest)
            self._rtt.update(now - sent_time, ack.delay_us / 1e6, self.config.max_ack_delay)
            self.smoothed_rtt = self._rtt.smoothed_rtt

        for pkt in acked:
            self._sent.pop(pkt.pn)
            if pkt.in_flight:
                self.bytes_in_flight -= pkt.size
        self.largest_acked = max(self.largest_acked, ack.largest)

        # Loss detection arrives in task C-W2-02.
        return AckResult(acked, [])

    def on_timeout(self, now: float) -> list[SentPacket]:
        """Time-threshold losses if loss_time is due; else a PTO (returns [], sets probe_needed)."""
        raise NotImplementedError

    def next_timeout(self) -> float | None:
        raise NotImplementedError

    def can_send(self, size: int) -> bool:
        # Congestion control is connected in task C-W4-02; allow everything for now.
        return True
