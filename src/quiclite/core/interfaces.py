"""Shared types for core modules (owner A). Frozen public types (see ADR 0013)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from quiclite.wire.frames import Frame

QlogSink = Callable[[dict[str, Any]], None]


class Rng(Protocol):
    """random.Random(seed) satisfies this in tests; random.SystemRandom() in production."""

    def randbytes(self, n: int) -> bytes:
        """Return ``n`` random bytes."""
        ...


@dataclass(frozen=True)
class Config:
    """Immutable connection configuration parameters."""

    max_datagram_size: int = 1200
    initial_cwnd_packets: int = 10
    max_ack_delay: float = 0.025          # seconds
    idle_timeout: float = 30.0            # seconds
    stream_recv_window: int = 1 << 20     # bytes buffered per stream
    conn_recv_window: int = 4 << 20       # bytes reserved across all streams (ADR 0011)
    encrypt: bool = True                  # False = plaintext test mode (week 2 only)
    max_concurrent_streams: int = 256     # max tracked streams per connection (ADR 0011)


@dataclass
class SentPacket:
    """Metadata tracked for one sent ack-eliciting packet."""

    pn: int
    time_sent: float
    size: int
    ack_eliciting: bool
    frames: list[Frame]
    in_flight: bool = True


@dataclass
class AckResult:
    """Newly acknowledged and newly lost packets produced by one ACK frame."""

    acked: list[SentPacket]
    lost: list[SentPacket]


@dataclass(frozen=True)
class HandshakeDone:
    """Event emitted once the handshake completes on this endpoint."""

    pass


@dataclass(frozen=True)
class StreamData:
    """Event carrying ordered bytes (and optional FIN) delivered on a stream."""

    stream_id: int
    data: bytes
    fin: bool


@dataclass(frozen=True)
class Closed:
    """Event emitted when the connection closes locally or by peer/idle timeout."""

    error_code: int
    reason: str


Event = HandshakeDone | StreamData | Closed
