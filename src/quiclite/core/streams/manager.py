"""StreamManager: owns all streams of one connection (owner B)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from quiclite.core.interfaces import Config
from quiclite.core.streams.recv_stream import RecvStream
from quiclite.core.streams.send_stream import SendStream
from quiclite.wire.errors import ReceiveWindowExceeded
from quiclite.wire.frames import Frame, StreamFrame, encoded_size
from quiclite.wire.varint import varint_size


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
        # Ranges already handed to the caller; a pending range overlapping one of
        # these is data being retransmitted (it was popped, then reported lost).
        self._sent: dict[int, list[list[int]]] = {}
        self._sent_fin: set[int] = set()
        # Last stream served by the round-robin phase (None = start at the first).
        self._rr_last: int | None = None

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

    def _is_retransmit(self, stream_id: int) -> bool:
        """True if this stream still has lost data (or a lost FIN) waiting to go out."""
        send = self._streams[stream_id].send
        for pending_start, pending_end in send._pending:
            for sent_start, sent_end in self._sent.get(stream_id, ()):
                if pending_start < sent_end and sent_start < pending_end:
                    return True
        return bool(send._fin_pending and stream_id in self._sent_fin)

    def _pop_one(self, stream_id: int, max_bytes: int) -> StreamFrame | None:
        """Take one chunk from a stream without ever exceeding max_bytes."""
        send = self._streams[stream_id].send
        if send._pending:
            offset = send._pending[0][0]
            available = send._pending[0][1] - offset
        else:
            offset = send._final_size or 0
            available = 0
        # Worst-case STREAM frame header (wire format section 5).
        overhead = 1 + varint_size(stream_id) + varint_size(offset) + 2
        budget = max_bytes - overhead
        if budget <= 0:
            return None
        # A FIN-only frame has no data but still needs a positive pop length.
        max_len = min(available, budget) if available > 0 else 1
        if max_len <= 0:
            return None
        popped = send.pop(max_len)
        if popped is None:
            return None
        offset, data, fin = popped
        if data:
            self._sent.setdefault(stream_id, []).append([offset, offset + len(data)])
        if fin:
            self._sent_fin.add(stream_id)
        return StreamFrame(stream_id, offset, data, fin)

    def pop_frames(self, max_bytes: int) -> list[StreamFrame]:
        """Frames whose ENCODED size sums to <= max_bytes. Lost data first, then round-robin."""
        frames: list[StreamFrame] = []
        remaining = max_bytes
        if remaining <= 0:
            return frames

        # (1) Retransmissions first, in stream-id order.
        retransmit_ids = sorted(
            stream_id
            for stream_id, state in self._streams.items()
            if state.send.has_pending() and self._is_retransmit(stream_id)
        )
        for stream_id in retransmit_ids:
            while (
                remaining > 0
                and self._streams[stream_id].send.has_pending()
                and self._is_retransmit(stream_id)
            ):
                frame = self._pop_one(stream_id, remaining)
                if frame is None:
                    break
                frames.append(frame)
                remaining -= encoded_size(frame)
            if remaining <= 0:
                break

        # (2) New data: one chunk per stream per turn, keeping the pointer across calls.
        if remaining > 0:
            ids = sorted(
                stream_id
                for stream_id, state in self._streams.items()
                if state.send.has_pending() and not self._is_retransmit(stream_id)
            )
            if self._rr_last is None:
                index = 0
            else:
                later = [i for i, sid in enumerate(ids) if sid > self._rr_last]
                index = later[0] if later else 0
            while ids and remaining > 0:
                stream_id = ids[index]
                frame = self._pop_one(stream_id, remaining)
                if frame is None:
                    ids.pop(index)
                    if not ids:
                        break
                    if index >= len(ids):
                        index = 0
                    continue
                frames.append(frame)
                remaining -= encoded_size(frame)
                self._rr_last = stream_id
                index += 1
                if index >= len(ids):
                    index = 0
        return frames

    @staticmethod
    def _bytes_frame_would_add(
        recv: RecvStream, offset: int, data: bytes
    ) -> int:
        """How many NEW buffered bytes [offset, offset+len(data)) would add to recv."""
        start = max(offset, recv.read_offset)
        end = offset + len(data)
        if start >= end:
            return 0
        already = 0
        for seg_start, seg_data in recv._segments:
            seg_end = seg_start + len(seg_data)
            low = max(start, seg_start)
            high = min(end, seg_end)
            if low < high:
                already += high - low
        return (end - start) - already

    def on_stream_frame(self, frame: StreamFrame) -> None:
        """Buffer received data. Raises ReceiveWindowExceeded / ProtocolError."""
        state = self._streams.get(frame.stream_id)
        buffered = sum(s.recv.buffered_bytes() for s in self._streams.values())
        if state is None:
            # A fresh RecvStream has read_offset 0 and no buffered segments.
            added = len(frame.data)
            recv = RecvStream(frame.stream_id, self.config.stream_recv_window)
        else:
            recv = state.recv
            added = self._bytes_frame_would_add(recv, frame.offset, frame.data)

        # Check before storing: a rejected frame must change no stream state.
        if buffered + added > self.config.conn_recv_window:
            raise ReceiveWindowExceeded("connection receive window exceeded")

        if state is None:
            state = self._get_or_create(frame.stream_id)
        state.recv.on_frame(frame.offset, frame.data, frame.fin)

    def read_ready(self) -> list[tuple[int, bytes, bool]]:
        """In-order bytes only: (stream_id, data, fin). fin is True exactly once per stream."""
        ready: list[tuple[int, bytes, bool]] = []
        for stream_id in sorted(self._streams):
            data, fin = self._streams[stream_id].recv.read()
            if data or fin:
                ready.append((stream_id, data, fin))
        return ready

    def oldest_unacked(self, max_bytes: int) -> StreamFrame | None:
        """Lowest unacked STREAM range across all streams, for a PTO tail probe.

        ADR-0003: this reads send state only; it never removes the range from the
        send queue, so the original packet stays in flight alongside the probe.
        """
        best: tuple[int, StreamFrame] | None = None
        for stream_id in sorted(self._streams):
            found = self._streams[stream_id].send.oldest_unacked(max_bytes)
            if found is None:
                continue
            offset, data, fin = found
            if best is None or offset < best[0]:
                best = (offset, StreamFrame(stream_id, offset, data, fin))
        return None if best is None else best[1]

    def on_frames_acked(self, frames: Sequence[Frame]) -> None:
        """Ignore frames that are not StreamFrame."""
        for frame in frames:
            if not isinstance(frame, StreamFrame):
                continue
            self._get_or_create(frame.stream_id).send.on_acked(
                frame.offset, len(frame.data), frame.fin
            )
            # These bytes are no longer in flight, so they cannot be a retransmit.
            sent = self._sent.get(frame.stream_id)
            if sent:
                end = frame.offset + len(frame.data)
                self._sent[frame.stream_id] = [
                    span for span in sent if not (frame.offset <= span[0] and span[1] <= end)
                ]
            if frame.fin:
                self._sent_fin.discard(frame.stream_id)

    def on_frames_lost(self, frames: Sequence[Frame]) -> None:
        """Re-queue the lost STREAM ranges. Ignore other frame types."""
        for frame in frames:
            if not isinstance(frame, StreamFrame):
                continue
            self._get_or_create(frame.stream_id).send.on_lost(
                frame.offset, len(frame.data), frame.fin
            )
            # The pending range now overlaps the range we popped earlier, so
            # pop_frames will recognise it as a retransmission.
