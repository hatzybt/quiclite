"""StreamManager: owns all streams of one connection (owner B)."""
from __future__ import annotations

from collections.abc import Sequence

from quiclite.core.interfaces import Config
from quiclite.wire.frames import Frame, StreamFrame


class StreamManager:
    def __init__(self, is_client: bool, config: Config) -> None:
        raise NotImplementedError

    def open_stream(self) -> int:
        """Client ids 0,4,8,...  Server ids 1,5,9,..."""
        raise NotImplementedError

    def write(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        raise NotImplementedError

    def has_pending(self) -> bool:
        """True if pop_frames() could return at least one frame."""
        raise NotImplementedError

    def pop_frames(self, max_bytes: int) -> list[StreamFrame]:
        """Frames whose ENCODED size sums to <= max_bytes. Lost data first, then round-robin."""
        raise NotImplementedError

    def on_stream_frame(self, frame: StreamFrame) -> None:
        """Buffer received data. Raises ReceiveWindowExceeded / ProtocolError."""
        raise NotImplementedError

    def read_ready(self) -> list[tuple[int, bytes, bool]]:
        """In-order bytes only: (stream_id, data, fin). fin is True exactly once per stream."""
        raise NotImplementedError

    def on_frames_acked(self, frames: Sequence[Frame]) -> None:
        """Ignore frames that are not StreamFrame."""
        raise NotImplementedError

    def on_frames_lost(self, frames: Sequence[Frame]) -> None:
        """Re-queue the lost STREAM ranges. Ignore other frame types."""
        raise NotImplementedError
