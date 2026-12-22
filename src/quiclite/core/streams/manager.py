"""StreamManager: owns all streams of one connection (owner B)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from quiclite.core.interfaces import Config
from quiclite.core.streams.recv_stream import RecvStream
from quiclite.core.streams.send_stream import SendStream, _insert_range, _remove_range
from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded
from quiclite.wire.frames import Frame, StreamFrame, encoded_size
from quiclite.wire.varint import varint_size

_MAX_STREAM_ID = (1 << 62) - 1


def _is_valid_stream_id(stream_id: int) -> bool:
    """True for client- or server-initiated bidirectional QUIC-lite stream ids (spec 01 §8)."""
    return not isinstance(stream_id, bool) and 0 <= stream_id <= _MAX_STREAM_ID and (
        stream_id % 4 in (0, 1)
    )


@dataclass
class _StreamState:
    """Both halves of one bidirectional stream."""

    send: SendStream
    recv: RecvStream


class StreamManager:
    """Owns all bidirectional streams, scheduling, and receive windows for one connection."""

    def __init__(self, is_client: bool, config: Config) -> None:
        self.is_client = is_client
        self.config = config
        self._streams: dict[int, _StreamState] = {}
        # Final sizes of evicted receive-finished streams, kept for late/duplicate checks.
        self._closed_recv_final_sizes: dict[int, int] = {}
        self._total_window_used = 0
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
            recv = RecvStream(stream_id, self.config.stream_recv_window)
            closed_final = self._closed_recv_final_sizes.pop(stream_id, None)
            if closed_final is not None:
                recv.read_offset = closed_final
                recv.highest_offset = closed_final
                recv.final_size = closed_final
                recv._fin_delivered = True
            stream = _StreamState(send=SendStream(stream_id), recv=recv)
            self._streams[stream_id] = stream
        return stream

    @staticmethod
    def _validate_closed_frame(frame: StreamFrame, final_size: int) -> None:
        """Validate a duplicate or late frame against an evicted stream's final size."""
        end = frame.offset + len(frame.data)
        if end > final_size:
            raise ProtocolError("stream frame reaches past final size")
        if frame.fin and end != final_size:
            raise ProtocolError("stream FIN disagrees with final size")

    def _maybe_compact(self, stream_id: int) -> None:
        """Evict a stream from active count once receive FIN is delivered and send is done."""
        state = self._streams.get(stream_id)
        if state is None or not state.recv._fin_delivered or state.recv.final_size is None:
            return
        send = state.send
        send_unused = (
            send._final_size is None
            and send._base_offset == 0
            and not send._data
            and not send.has_pending()
        )
        if not (send_unused or send.is_finished()):
            return
        self._closed_recv_final_sizes[stream_id] = state.recv.final_size
        del self._streams[stream_id]
        self._sent.pop(stream_id, None)
        self._sent_fin.discard(stream_id)

    def open_stream(self) -> int:
        """Client ids 0,4,8,...  Server ids 1,5,9,..."""
        stream_id = self._next_stream_id
        self._next_stream_id += 4
        self._get_or_create(stream_id)
        return stream_id

    def write(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        """Queue outgoing bytes (and optional FIN) on ``stream_id``."""
        if not _is_valid_stream_id(stream_id):
            raise ValueError(f"invalid stream id: {stream_id}")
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
        base_overhead = 1 + varint_size(stream_id) + varint_size(offset)
        if available == 0:
            # FIN-only frame encodes length=0 as a 1-byte varint.
            if max_bytes < base_overhead + 1:
                return None
            max_len = 1
        else:
            # Worst-case 2-byte length varint for standard datagrams (spec 03 §5),
            # refined when payload length needs a 4- or 8-byte varint (>= 16384).
            budget = max_bytes - (base_overhead + 2)
            if budget <= 0:
                return None
            max_len = min(available, budget)
            len_varint = varint_size(max_len)
            if len_varint > 2:
                max_len = min(available, max_bytes - base_overhead - len_varint)
                if max_len <= 0:
                    return None
        popped = send.pop(max_len)
        if popped is None:
            return None
        offset, data, fin = popped
        if data:
            _insert_range(self._sent.setdefault(stream_id, []), offset, offset + len(data))
        if fin:
            self._sent_fin.add(stream_id)
        return StreamFrame(stream_id, offset, data, fin)

    def _pop_retransmits(self, remaining: int, frames: list[StreamFrame]) -> int:
        """Pop lost STREAM ranges first in stream-id order; return remaining budget."""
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
        return remaining

    def _pop_new_round_robin(self, remaining: int, frames: list[StreamFrame]) -> None:
        """Pop fresh STREAM chunks round-robin across streams, preserving the cursor."""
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
            index = (index + 1) % len(ids)

    def pop_frames(self, max_bytes: int) -> list[StreamFrame]:
        """Frames whose ENCODED size sums to <= max_bytes. Lost data first, then round-robin."""
        frames: list[StreamFrame] = []
        if max_bytes <= 0:
            return frames
        remaining = self._pop_retransmits(max_bytes, frames)
        if remaining > 0:
            self._pop_new_round_robin(remaining, frames)
        return frames

    def check_frames(self, frames: Sequence[StreamFrame]) -> None:
        """Verify all STREAM frames fit stream/conn windows and stream cap before storing."""
        extra_total = 0
        staged_highest: dict[int, int] = {}
        new_streams: set[int] = set()
        for frame in frames:
            if not _is_valid_stream_id(frame.stream_id):
                raise ProtocolError(f"invalid stream id: {frame.stream_id}")
            if frame.offset < 0:
                raise ProtocolError(f"negative stream offset: {frame.offset}")
            end = frame.offset + len(frame.data)
            state = self._streams.get(frame.stream_id)
            if state is None:
                closed_final = self._closed_recv_final_sizes.get(frame.stream_id)
                if closed_final is not None:
                    self._validate_closed_frame(frame, closed_final)
                    continue
                if (
                    frame.stream_id not in new_streams
                    and len(self._streams) + len(new_streams) >= self.config.max_concurrent_streams
                ):
                    raise ReceiveWindowExceeded("max concurrent streams exceeded")
                new_streams.add(frame.stream_id)
                read_offset = 0
                window = self.config.stream_recv_window
                cur_highest = staged_highest.get(frame.stream_id, 0)
            else:
                read_offset = state.recv.read_offset
                window = state.recv.window
                cur_highest = staged_highest.get(frame.stream_id, state.recv.highest_offset)
            if end > read_offset + window:
                raise ReceiveWindowExceeded("stream frame does not fit the receive window")
            if end > cur_highest:
                extra_total += end - cur_highest
                staged_highest[frame.stream_id] = end
            if self._total_window_used + extra_total > self.config.conn_recv_window:
                raise ReceiveWindowExceeded("connection receive window exceeded")

    def on_stream_frame(self, frame: StreamFrame) -> None:
        """Buffer received data. Raises ReceiveWindowExceeded / ProtocolError."""
        if not _is_valid_stream_id(frame.stream_id):
            raise ProtocolError(f"invalid stream id: {frame.stream_id}")
        if frame.offset < 0:
            raise ProtocolError(f"negative stream offset: {frame.offset}")
        end = frame.offset + len(frame.data)
        state = self._streams.get(frame.stream_id)
        if state is None:
            closed_final = self._closed_recv_final_sizes.get(frame.stream_id)
            if closed_final is not None:
                self._validate_closed_frame(frame, closed_final)
                return
            if len(self._streams) >= self.config.max_concurrent_streams:
                raise ReceiveWindowExceeded("max concurrent streams exceeded")
            if self._total_window_used + end > self.config.conn_recv_window:
                raise ReceiveWindowExceeded("connection receive window exceeded")
            recv = RecvStream(frame.stream_id, self.config.stream_recv_window)
            recv.on_frame(frame.offset, frame.data, frame.fin)
            self._streams[frame.stream_id] = _StreamState(
                send=SendStream(frame.stream_id), recv=recv
            )
            self._total_window_used += recv.window_used()
            return

        before = state.recv.window_used()
        added = max(0, end - state.recv.highest_offset)
        # Check before storing: a rejected frame must change no stream state.
        if self._total_window_used + added > self.config.conn_recv_window:
            raise ReceiveWindowExceeded("connection receive window exceeded")
        state.recv.on_frame(frame.offset, frame.data, frame.fin)
        self._total_window_used += state.recv.window_used() - before

    def read_ready(self) -> list[tuple[int, bytes, bool]]:
        """In-order bytes only: (stream_id, data, fin). fin is True exactly once per stream."""
        ready: list[tuple[int, bytes, bool]] = []
        for stream_id in sorted(self._streams):
            recv = self._streams[stream_id].recv
            before = recv.window_used()
            data, fin = recv.read()
            self._total_window_used -= before - recv.window_used()
            if data or fin:
                ready.append((stream_id, data, fin))
            if fin:
                self._maybe_compact(stream_id)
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
            state = self._streams.get(frame.stream_id)
            if state is None:
                continue
            state.send.on_acked(frame.offset, len(frame.data), frame.fin)
            # These bytes are no longer in flight, so they cannot be a retransmit.
            sent = self._sent.get(frame.stream_id)
            if sent:
                _remove_range(sent, frame.offset, frame.offset + len(frame.data))
                if not sent:
                    self._sent.pop(frame.stream_id, None)
            if frame.fin:
                self._sent_fin.discard(frame.stream_id)
            self._maybe_compact(frame.stream_id)

    def on_frames_lost(self, frames: Sequence[Frame]) -> None:
        """Re-queue the lost STREAM ranges. Ignore other frame types."""
        for frame in frames:
            if not isinstance(frame, StreamFrame):
                continue
            state = self._streams.get(frame.stream_id)
            if state is None:
                continue
            state.send.on_lost(frame.offset, len(frame.data), frame.fin)
            # The pending range now overlaps the range we popped earlier, so
            # pop_frames will recognise it as a retransmission.
