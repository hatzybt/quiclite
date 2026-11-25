"""Tracks which packet numbers we received and builds ACK frames (owner A)."""
from __future__ import annotations

from quiclite.wire.frames import AckFrame


class AckTracker:
    def is_duplicate(self, pn: int) -> bool:
        raise NotImplementedError

    def on_packet_received(self, pn: int, now: float, ack_eliciting: bool) -> None:
        raise NotImplementedError

    def should_send_ack(self) -> bool:
        """True if an ack-eliciting packet arrived since the last ACK we sent."""
        raise NotImplementedError

    def build_ack(self, now: float) -> AckFrame | None:
        """At most 16 ranges, newest first. delay_us = microseconds since the largest arrived."""
        raise NotImplementedError

    def on_ack_sent(self) -> None:
        raise NotImplementedError
