"""Tracks which packet numbers we received and builds ACK frames (owner A)."""
from __future__ import annotations

from quiclite.wire.frames import AckFrame

_MAX_ACK_RANGES = 16


class AckTracker:
    def __init__(self) -> None:
        # Disjoint inclusive (start, end) ranges, sorted oldest first.
        self._ranges: list[tuple[int, int]] = []
        # Arrival time (seconds) of the largest packet number received.
        self._largest_arrival: float = 0.0
        self._ack_eliciting_received: bool = False

    def is_duplicate(self, pn: int) -> bool:
        return any(start <= pn <= end for start, end in self._ranges)

    def on_packet_received(self, pn: int, now: float, ack_eliciting: bool) -> None:
        if ack_eliciting:
            self._ack_eliciting_received = True
        if self.is_duplicate(pn):
            return

        # A newly largest pn refreshes the time that build_ack measures from.
        if not self._ranges or pn > self._ranges[-1][1]:
            self._largest_arrival = now

        new_start = new_end = pn
        merged: list[tuple[int, int]] = []
        inserted = False
        for start, end in self._ranges:
            if end + 1 < new_start:
                # Entirely before the new pn.
                merged.append((start, end))
            elif new_end + 1 < start:
                # Entirely after the new pn: put the new range here (once).
                if not inserted:
                    merged.append((new_start, new_end))
                    inserted = True
                merged.append((start, end))
            else:
                # Overlapping or touching: absorb it and keep merging.
                new_start = min(new_start, start)
                new_end = max(new_end, end)
        if not inserted:
            merged.append((new_start, new_end))
        self._ranges = merged

    def should_send_ack(self) -> bool:
        """True if an ack-eliciting packet arrived since the last ACK we sent."""
        return self._ack_eliciting_received

    def build_ack(self, now: float) -> AckFrame | None:
        """At most 16 ranges, newest first. delay_us = microseconds since the largest arrived."""
        if not self._ranges:
            return None
        newest_first = list(reversed(self._ranges))[:_MAX_ACK_RANGES]
        largest = newest_first[0][1]
        delay_us = max(0, int((now - self._largest_arrival) * 1_000_000))
        return AckFrame(largest=largest, delay_us=delay_us, ranges=tuple(newest_first))

    def on_ack_sent(self) -> None:
        self._ack_eliciting_received = False
