"""StreamManager: owns all streams of one connection (owner B)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from quiclite.core.interfaces import Config
from quiclite.core.streams.recv_stream import RecvStream
from quiclite.core.streams.send_stream import SendStream
from quiclite.wire.frames import Frame, StreamFrame


@dataclass
class _StreamState:
    """Both halves of one bidirectional stream."""

    send: SendStream
    recv: RecvStream


class StreamManager:
    def __init__(self, is_client: bool, config: Config) -> None:
        self.is_client = is_client
        self.config = config
        self._streams: dict[int, _StreamState] = {}
        self._next_stream_id = 0 if is_client else 1

    def _get_or_create(self, stream_id: int) -> _StreamState:
        """Return both halves of a stream, creating them on first use."""
        stream = self._streams.get(stream_id)
        if stream is None:
            stream = _StreamState(
                send=SendStream(stream_id),
                recv=RecvStream(stream_id, self.config.stream_recv_window),
            )
            self._streams[stream_id] = stream
        return stream

    def open_stream(self) -> int:
        """Client ids 0,4,8,...  Server ids 1,5,9,..."""
        stream_id = self._next_stream_id
        self._next_stream_id += 4
        self._get_or_create(stream_id)
        return stream_id

    def write(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        self._get_or_create(stream_id).send.write(data, fin)

    def has_pending(self) -> bool:
        """True if pop_frames() could return at least one frame."""
        return any(stream.send.has_pending() for stream in self._streams.values())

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
