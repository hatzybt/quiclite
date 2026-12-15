"""Shared types for core modules (owner A). FROZEN at end of week 1."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from quiclite.wire.frames import AckFrame, CryptoFrame, Frame, StreamFrame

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


class StreamsLike(Protocol):
    """Protocol satisfied by StreamManager."""

    def open_stream(self) -> int:
        """Allocate and return the next local stream id."""
        ...

    def write(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        """Queue outgoing stream bytes and optional FIN."""
        ...

    def has_pending(self) -> bool:
        """Return True when stream frames are ready to pop."""
        ...

    def pop_frames(self, max_bytes: int) -> list[StreamFrame]:
        """Pop stream frames whose encoded size sums to at most ``max_bytes``."""
        ...

    def on_stream_frame(self, frame: StreamFrame) -> None:
        """Buffer an incoming STREAM frame."""
        ...

    def read_ready(self) -> list[tuple[int, bytes, bool]]:
        """Drain contiguous deliverable bytes across streams."""
        ...

    def on_frames_acked(self, frames: Sequence[Frame]) -> None:
        """Mark acknowledged stream frames."""
        ...

    def on_frames_lost(self, frames: Sequence[Frame]) -> None:
        """Re-queue lost stream frames for retransmission."""
        ...


class RecoveryLike(Protocol):
    """Protocol satisfied by Recovery."""

    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    probe_needed: bool

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None:
        """Record a sent packet."""
        ...

    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult:
        """Process an incoming ACK frame."""
        ...

    def on_timeout(self, now: float) -> list[SentPacket]:
        """Handle a recovery timer expiration."""
        ...

    def next_timeout(self) -> float | None:
        """Return the next recovery deadline, or None."""
        ...

    def can_send(self, size: int) -> bool:
        """Return True if ``size`` bytes fit within the congestion window."""
        ...


class HandshakeLike(Protocol):
    """Protocol satisfied by Handshake."""

    def start(self) -> list[CryptoFrame]:
        """Return initial handshake frames to queue."""
        ...

    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]:
        """Process an incoming CRYPTO frame and return any reply frames."""
        ...
