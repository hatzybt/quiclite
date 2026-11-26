"""Sent-packet history helpers (owner C)."""
from __future__ import annotations

from collections.abc import ValuesView

from quiclite.core.interfaces import SentPacket


class SentPackets:
    """Insertion-ordered map from packet number to its SentPacket (owner C)."""

    def __init__(self) -> None:
        self._packets: dict[int, SentPacket] = {}

    def add(self, pkt: SentPacket) -> None:
        self._packets[pkt.pn] = pkt

    def pop(self, pn: int) -> SentPacket | None:
        return self._packets.pop(pn, None)

    def in_ranges(self, ranges: tuple[tuple[int, int], ...]) -> list[SentPacket]:
        """Packets whose pn lies in any inclusive (start, end) range, ascending pn."""
        found = [
            pkt
            for pkt in self._packets.values()
            if any(start <= pkt.pn <= end for start, end in ranges)
        ]
        return sorted(found, key=lambda pkt: pkt.pn)

    def older_than_or_equal(self, pn: int) -> list[SentPacket]:
        """Packets with pn <= the given bound, ascending pn."""
        older = [pkt for pkt in self._packets.values() if pkt.pn <= pn]
        return sorted(older, key=lambda pkt: pkt.pn)

    def __len__(self) -> int:
        return len(self._packets)

    def any_ack_eliciting(self) -> bool:
        return any(pkt.ack_eliciting for pkt in self._packets.values())

    def values(self) -> ValuesView[SentPacket]:
        return self._packets.values()
