"""Tracks which packet numbers we received and builds ACK frames (owner A)."""
from __future__ import annotations

from bisect import bisect_right

from quiclite.wire.frames import AckFrame

_MAX_ACK_RANGES = 16
_MAX_TRACKED_RANGES = 256


class AckTracker:
    """Tracks received packet number ranges for replay detection and ACK generation."""

    def __init__(self) -> None:
        # Disjoint inclusive (start, end) ranges, sorted oldest first.
        self._ranges: list[tuple[int, int]] = []
        # Any pn strictly below this floor was evicted and is treated as already seen.
        self._dropped_below: int = 0
        # Arrival time (seconds) of the largest packet number received.
        self._largest_arrival: float = 0.0
        self._ack_eliciting_received: bool = False

    def is_duplicate(self, pn: int) -> bool:
        """Return True if ``pn`` has already been received or fell below the tracked floor."""
        if pn < self._dropped_below:
            return True
        idx = bisect_right(self._ranges, pn, key=lambda r: r[0])
        return idx > 0 and self._ranges[idx - 1][0] <= pn <= self._ranges[idx - 1][1]

    def on_packet_received(self, pn: int, now: float, ack_eliciting: bool) -> None:
        """Record a received packet number and update ACK-eliciting state."""
        if self.is_duplicate(pn):
            return
        if ack_eliciting:
            self._ack_eliciting_received = True

        # A newly largest pn refreshes the time that build_ack measures from.
        if not self._ranges or pn > self._ranges[-1][1]:
            self._largest_arrival = now

        idx = bisect_right(self._ranges, pn, key=lambda r: r[0])
        merge_left = idx > 0 and self._ranges[idx - 1][1] + 1 == pn
        merge_right = idx < len(self._ranges) and pn + 1 == self._ranges[idx][0]
        if merge_left and merge_right:
            self._ranges[idx - 1 : idx + 1] = [(self._ranges[idx - 1][0], self._ranges[idx][1])]
        elif merge_left:
            self._ranges[idx - 1] = (self._ranges[idx - 1][0], pn)
        elif merge_right:
            self._ranges[idx] = (pn, self._ranges[idx][1])
        else:
            self._ranges.insert(idx, (pn, pn))

        if len(self._ranges) > _MAX_TRACKED_RANGES:
            _evicted_start, evicted_end = self._ranges.pop(0)
            self._dropped_below = max(self._dropped_below, evicted_end + 1)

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
        """Clear the pending ACK flag after emitting an ACK frame."""
        self._ack_eliciting_received = False
