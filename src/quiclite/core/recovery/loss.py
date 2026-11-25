"""Recovery: sent-packet tracking, RTT, loss detection, PTO, congestion window (owner C)."""
from __future__ import annotations

from collections.abc import Sequence

from quiclite.core.interfaces import AckResult, Config, SentPacket
from quiclite.wire.frames import AckFrame, Frame


class Recovery:
    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    probe_needed: bool  # set True by on_timeout() on a PTO; the CALLER (Connection) clears it

    def __init__(self, config: Config) -> None:
        raise NotImplementedError

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None:
        raise NotImplementedError

    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult:
        """acked = newly acked packets; lost = packets newly declared lost by this ACK."""
        raise NotImplementedError

    def on_timeout(self, now: float) -> list[SentPacket]:
        """Time-threshold losses if loss_time is due; else a PTO (returns [], sets probe_needed)."""
        raise NotImplementedError

    def next_timeout(self) -> float | None:
        raise NotImplementedError

    def can_send(self, size: int) -> bool:
        raise NotImplementedError
