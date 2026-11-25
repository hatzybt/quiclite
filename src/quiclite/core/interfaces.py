"""Shared types for core modules (owner A). FROZEN at end of week 1."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from quiclite.wire.frames import AckFrame, CryptoFrame, Frame, StreamFrame

QlogSink = Callable[[dict[str, Any]], None]


class Rng(Protocol):
    """random.Random(seed) satisfies this in tests; random.SystemRandom() in production."""

    def randbytes(self, n: int) -> bytes: ...


@dataclass(frozen=True)
class Config:
    max_datagram_size: int = 1200
    initial_cwnd_packets: int = 10
    max_ack_delay: float = 0.025          # seconds
    idle_timeout: float = 30.0            # seconds
    stream_recv_window: int = 1 << 20     # bytes buffered per stream
    conn_recv_window: int = 4 << 20       # bytes buffered per connection
    encrypt: bool = True                  # False = plaintext test mode (week 2 only)


@dataclass
class SentPacket:
    pn: int
    time_sent: float
    size: int
    ack_eliciting: bool
    frames: list[Frame]
    in_flight: bool = True


@dataclass
class AckResult:
    acked: list[SentPacket]
    lost: list[SentPacket]


@dataclass(frozen=True)
class HandshakeDone:
    pass


@dataclass(frozen=True)
class StreamData:
    stream_id: int
    data: bytes
    fin: bool


@dataclass(frozen=True)
class Closed:
    error_code: int
    reason: str


Event = HandshakeDone | StreamData | Closed


class StreamsLike(Protocol):
    def open_stream(self) -> int: ...
    def write(self, stream_id: int, data: bytes, fin: bool = False) -> None: ...
    def has_pending(self) -> bool: ...
    def pop_frames(self, max_bytes: int) -> list[StreamFrame]: ...
    def on_stream_frame(self, frame: StreamFrame) -> None: ...
    def read_ready(self) -> list[tuple[int, bytes, bool]]: ...
    def on_frames_acked(self, frames: Sequence[Frame]) -> None: ...
    def on_frames_lost(self, frames: Sequence[Frame]) -> None: ...


class RecoveryLike(Protocol):
    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    probe_needed: bool

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None: ...
    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult: ...
    def on_timeout(self, now: float) -> list[SentPacket]: ...
    def next_timeout(self) -> float | None: ...
    def can_send(self, size: int) -> bool: ...


class HandshakeLike(Protocol):
    def start(self) -> list[CryptoFrame]: ...
    def on_crypto(self, frame: CryptoFrame) -> list[CryptoFrame]: ...
