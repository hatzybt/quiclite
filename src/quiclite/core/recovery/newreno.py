"""NewReno congestion control helpers (owner C)."""
from __future__ import annotations

from quiclite.core.interfaces import SentPacket

# docs/spec/03-algorithms.md section 7.
K_MAX_DATAGRAM = 1200
K_INITIAL_CWND = 10 * K_MAX_DATAGRAM
K_MIN_CWND = 2 * K_MAX_DATAGRAM


class NewReno:
    """Pure NewReno arithmetic (slow start, congestion avoidance, one cut per flight)."""

    def __init__(
        self,
        max_datagram_size: int = K_MAX_DATAGRAM,
        initial_cwnd_packets: int = 10,
    ) -> None:
        self.max_datagram_size: int = max_datagram_size
        self.min_cwnd: int = 2 * max_datagram_size
        self.cwnd: int = initial_cwnd_packets * max_datagram_size
        self.ssthresh: float = float("inf")
        self.recovery_start_time: float | None = None

    def on_packets_acked(self, packets: list[SentPacket], now: float) -> None:
        """Grow the window for each newly acked in-flight packet (spec section 7)."""
        for packet in packets:
            if not packet.in_flight:
                continue
            if (
                self.recovery_start_time is not None
                and packet.time_sent <= self.recovery_start_time
            ):
                continue
            if self.cwnd < self.ssthresh:
                self.cwnd += packet.size
            else:
                self.cwnd += self.max_datagram_size * packet.size // self.cwnd

    def on_packets_lost(self, packets: list[SentPacket], now: float) -> None:
        """Cut the window once per flight: only if a lost packet is newer than recovery."""
        in_flight = [packet for packet in packets if packet.in_flight]
        if not in_flight:
            return
        largest_lost_sent = max(packet.time_sent for packet in in_flight)
        if self.recovery_start_time is None or largest_lost_sent > self.recovery_start_time:
            self.recovery_start_time = now
            self.ssthresh = max(self.cwnd // 2, self.min_cwnd)
            self.cwnd = int(self.ssthresh)
