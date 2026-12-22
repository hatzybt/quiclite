"""StreamManager: deep module owning all stream send/receive state for one connection."""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass

from quiclite.core.interfaces import Config
from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded
from quiclite.wire.frames import Frame, StreamFrame, encoded_size
from quiclite.wire.varint import varint_size

_MAX_STREAM_ID = (1 << 62) - 1


def _is_valid_stream_id(stream_id: int) -> bool:
    """True for client- or server-initiated bidirectional QUIC-lite stream ids (spec 01 §8)."""
    return not isinstance(stream_id, bool) and 0 <= stream_id <= _MAX_STREAM_ID and (
        stream_id % 4 in (0, 1)
    )


def _insert_range(ranges: list[list[int]], start: int, end: int) -> None:
    """Insert [start, end) into a sorted list of disjoint ranges, merging touching ones."""
    if start >= end:
        return
    merged: list[list[int]] = []
    placed = False
    for old_start, old_end in ranges:
        if old_end < start:
            merged.append([old_start, old_end])
        elif end < old_start:
            if not placed:
                merged.append([start, end])
                placed = True
            merged.append([old_start, old_end])
        else:
            start = min(start, old_start)
            end = max(end, old_end)
    if not placed:
        merged.append([start, end])
    ranges[:] = merged


def _remove_range(ranges: list[list[int]], start: int, end: int) -> None:
    """Remove [start, end) from a sorted list of disjoint ranges."""
    if start >= end:
        return
    remaining: list[list[int]] = []
    for old_start, old_end in ranges:
        if old_end <= start or old_start >= end:
            remaining.append([old_start, old_end])
            continue
        if old_start < start:
            remaining.append([old_start, start])
        if old_end > end:
            remaining.append([end, old_end])
    ranges[:] = remaining


def _fit_payload_len(
    stream_id: int,
    offset: int,
    available: int,
    max_bytes: int,
    *,
    min_len_varint: int = 2,
) -> int | None:
    """Largest payload length <= available whose encoded STREAM frame fits max_bytes.

    Returns ``0`` for a FIN-only frame (``available == 0``) when it fits, or ``None``
    if not even a 1-byte payload (or FIN-only frame) fits ``max_bytes``.
    """
    base_overhead = 1 + varint_size(stream_id) + varint_size(offset)
    if available == 0:
        return 0 if max_bytes >= base_overhead + 1 else None
    room = max_bytes - base_overhead - min_len_varint
    if room <= 0:
        return None
    max_len = min(available, room)
    while max_len > 0:
        need = base_overhead + max(min_len_varint, varint_size(max_len)) + max_len
        if need <= max_bytes:
            return max_len
        max_len -= need - max_bytes
    return None


class _SendState:
    """Internal send-side state for one stream: unacked buffer, pending, retransmit & acked."""

    def __init__(self, stream_id: int) -> None:
        self.stream_id = stream_id
        self._data = bytearray()
        self._base_offset = 0
        self._pending: list[list[int]] = []
        self._retransmit: list[list[int]] = []
        self._acked: list[list[int]] = []
        self._final_size: int | None = None
        self._fin_pending = False
        self._fin_retransmit = False
        self._fin_acked = False

    def is_unused(self) -> bool:
        """True if no bytes or FIN have ever been written on this send half."""
        return (
            self._final_size is None
            and self._base_offset == 0
            and not self._data
            and not self.has_pending()
        )

    def write(self, data: bytes, fin: bool = False) -> None:
        """Append data; ``fin=True`` fixes the final size. Writing after FIN raises ValueError."""
        if self._final_size is not None:
            raise ValueError("cannot write after FIN")
        offset = self._base_offset + len(self._data)
        if data:
            self._data.extend(data)
            _insert_range(self._pending, offset, offset + len(data))
        if fin:
            self._final_size = self._base_offset + len(self._data)
            self._fin_pending = True

    def has_pending(self) -> bool:
        """True if pop_frame() could return a data range or the FIN."""
        return bool(self._pending) or self._fin_pending

    def has_retransmit(self) -> bool:
        """True if lost data or a lost FIN is waiting to be retransmitted."""
        return bool(self._retransmit) or self._fin_retransmit

    def pop_frame(self, max_bytes: int) -> StreamFrame | None:
        """Pop one STREAM frame whose encoded size is <= max_bytes."""
        if not self.has_pending():
            return None
        if self._pending:
            start, end = self._pending[0]
            max_len = _fit_payload_len(self.stream_id, start, end - start, max_bytes)
            if not max_len:
                return None
            chunk_end = start + max_len
            rel_start = start - self._base_offset
            rel_end = chunk_end - self._base_offset
            data = memoryview(self._data)[rel_start:rel_end].tobytes()
            if chunk_end == end:
                self._pending.pop(0)
            else:
                self._pending[0][0] = chunk_end
            _remove_range(self._retransmit, start, chunk_end)
            fin = (
                self._fin_pending
                and self._final_size is not None
                and chunk_end == self._final_size
            )
            if fin:
                self._fin_pending = False
                self._fin_retransmit = False
            return StreamFrame(self.stream_id, start, data, fin)
        if self._fin_pending and self._final_size is not None:
            if _fit_payload_len(self.stream_id, self._final_size, 0, max_bytes) is None:
                return None
            self._fin_pending = False
            self._fin_retransmit = False
            return StreamFrame(self.stream_id, self._final_size, b"", True)
        return None

    def on_acked(self, offset: int, length: int, fin: bool) -> None:
        """Record that [offset, offset + length) and maybe the FIN were acknowledged."""
        end = offset + length
        _insert_range(self._acked, offset, end)
        _remove_range(self._pending, offset, end)
        _remove_range(self._retransmit, offset, end)
        if fin:
            self._fin_acked = True
            self._fin_pending = False
            self._fin_retransmit = False
        if self._acked and self._acked[0][0] == 0:
            total_written = self._base_offset + len(self._data)
            acked_prefix = min(self._acked[0][1], total_written)
            if acked_prefix > self._base_offset:
                del self._data[: acked_prefix - self._base_offset]
                self._base_offset = acked_prefix

    def on_lost(self, offset: int, length: int, fin: bool) -> None:
        """Re-queue only the unacked part of [offset, offset + length) and maybe the FIN."""
        end = offset + length
        position = offset
        for acked_start, acked_end in self._acked:
            if acked_end <= position:
                continue
            if acked_start >= end:
                break
            if acked_start > position:
                gap_end = min(acked_start, end)
                _insert_range(self._pending, position, gap_end)
                _insert_range(self._retransmit, position, gap_end)
            position = max(position, acked_end)
            if position >= end:
                break
        if position < end:
            _insert_range(self._pending, position, end)
            _insert_range(self._retransmit, position, end)
        if fin and not self._fin_acked:
            self._fin_pending = True
            self._fin_retransmit = True

    def is_finished(self) -> bool:
        """True when every byte up to final_size and the FIN are acked."""
        if self._final_size is None or not self._fin_acked:
            return False
        if self._final_size == 0:
            return True
        return (
            len(self._acked) == 1
            and self._acked[0][0] == 0
            and self._acked[0][1] >= self._final_size
        )

    def oldest_unacked(self, max_bytes: int) -> StreamFrame | None:
        """Lowest unacked range whose ENCODED STREAM frame fits max_bytes (ADR 0003/0006/0010)."""
        if max_bytes <= 0:
            return None
        position = 0
        next_acked_start: int | None = None
        for start, end in self._acked:
            if start > position:
                next_acked_start = start
                break
            position = max(position, end)
        data_end = self._base_offset + len(self._data)
        if next_acked_start is not None:
            data_end = min(data_end, next_acked_start)
        if position < data_end:
            max_len = _fit_payload_len(
                self.stream_id, position, data_end - position, max_bytes, min_len_varint=1
            )
            if not max_len:
                return None
            end = position + max_len
            fin = self._final_size is not None and end == self._final_size and not self._fin_acked
            rel_start = position - self._base_offset
            rel_end = end - self._base_offset
            return StreamFrame(self.stream_id, position, bytes(self._data[rel_start:rel_end]), fin)
        if self._final_size is not None and not self._fin_acked:
            if _fit_payload_len(self.stream_id, self._final_size, 0, max_bytes) is None:
                return None
            return StreamFrame(self.stream_id, self._final_size, b"", True)
        return None


class _RecvState:
    """Internal receive-side reassembler for one stream."""

    def __init__(self, stream_id: int, window: int, closed_final: int | None = None) -> None:
        self.stream_id = stream_id
        self.window = window
        self.read_offset = closed_final if closed_final is not None else 0
        self.highest_offset = closed_final if closed_final is not None else 0
        self.final_size: int | None = closed_final
        self._segments: list[tuple[int, bytes]] = []
        self._buffered = 0
        self._fin_delivered = closed_final is not None

    def validate_frame(
        self,
        offset: int,
        data: bytes,
        fin: bool,
        *,
        staged_highest: int | None = None,
        staged_final: int | None = None,
    ) -> tuple[int, int | None]:
        """Check offset, final_size, and per-stream window without mutating state."""
        if offset < 0:
            raise ProtocolError(f"stream offset must be non-negative: {offset}")
        end = offset + len(data)
        cur_final = self.final_size if staged_final is None else staged_final
        cur_highest = self.highest_offset if staged_highest is None else staged_highest
        if cur_final is not None:
            if end > cur_final:
                raise ProtocolError("stream frame reaches past final size")
            if fin and end != cur_final:
                raise ProtocolError("stream FIN disagrees with final size")
        elif fin and end < cur_highest:
            raise ProtocolError("stream FIN is behind already received data")
        if end > self.read_offset + self.window:
            raise ReceiveWindowExceeded("stream frame does not fit the receive window")
        new_highest = max(cur_highest, end)
        new_final = end if (fin and cur_final is None) else cur_final
        return new_highest, new_final

    def on_frame(self, offset: int, data: bytes, fin: bool) -> None:
        """Buffer one STREAM frame, raising before storing anything if it is invalid."""
        new_highest, new_final = self.validate_frame(offset, data, fin)
        end = offset + len(data)
        start = max(offset, self.read_offset)
        if start < end:
            self._store(start, data[start - offset :])
        self.highest_offset = new_highest
        self.final_size = new_final

    def read(self) -> tuple[bytes, bool]:
        """Return contiguous bytes from read_offset and the FIN flag exactly once."""
        if not self._segments:
            if (
                self.final_size is not None
                and self.read_offset == self.final_size
                and not self._fin_delivered
            ):
                self._fin_delivered = True
                return (b"", True)
            return (b"", False)
        if len(self._segments) == 1 and self._segments[0][0] == self.read_offset:
            data = self._segments.pop(0)[1]
            self.read_offset += len(data)
            self._buffered -= len(data)
        else:
            chunks: list[bytes] = []
            while self._segments:
                seg_start, seg_data = self._segments[0]
                if seg_start != self.read_offset:
                    break
                chunks.append(seg_data)
                self.read_offset += len(seg_data)
                self._buffered -= len(seg_data)
                self._segments.pop(0)
            data = b"".join(chunks)
        fin = False
        if (
            self.final_size is not None
            and self.read_offset == self.final_size
            and not self._fin_delivered
        ):
            self._fin_delivered = True
            fin = True
        return (data, fin)

    def buffered_bytes(self) -> int:
        """Number of out-of-order bytes currently stored (not yet readable)."""
        return self._buffered

    def window_used(self) -> int:
        """Connection receive window reserved by this stream (highest_offset - read_offset)."""
        return self.highest_offset - self.read_offset

    def is_fin_delivered(self) -> bool:
        """True once this stream's receive FIN has been delivered to the caller."""
        return self._fin_delivered and self.final_size is not None

    def _store(self, start: int, data: bytes) -> None:
        """Store [start, start + len(data)), checking overlaps and merging touching segments."""
        end = start + len(data)
        if not self._segments:
            self._segments.append((start, bytes(data)))
            self._buffered += len(data)
            return
        idx = bisect_left(self._segments, start, key=lambda seg: seg[0])
        if idx > 0 and self._segments[idx - 1][0] + len(self._segments[idx - 1][1]) >= start:
            lo = idx - 1
        else:
            lo = idx
        hi = idx
        while hi < len(self._segments) and self._segments[hi][0] <= end:
            hi += 1
        for seg_start, seg_data in self._segments[lo:hi]:
            overlap_start = max(seg_start, start)
            overlap_end = min(seg_start + len(seg_data), end)
            if overlap_start < overlap_end and (
                seg_data[overlap_start - seg_start : overlap_end - seg_start]
                != data[overlap_start - start : overlap_end - start]
            ):
                raise ProtocolError("stream data differs on overlap")
        if lo == hi:
            self._segments.insert(lo, (start, bytes(data)))
            self._buffered += len(data)
            return
        merged_start = min(start, self._segments[lo][0])
        last_start, last_data = self._segments[hi - 1]
        merged_end = max(end, last_start + len(last_data))
        combined = bytearray(merged_end - merged_start)
        removed_bytes = 0
        for seg_start, seg_data in self._segments[lo:hi]:
            combined[seg_start - merged_start : seg_start - merged_start + len(seg_data)] = seg_data
            removed_bytes += len(seg_data)
        combined[start - merged_start : end - merged_start] = data
        self._segments[lo:hi] = [(merged_start, bytes(combined))]
        self._buffered += len(combined) - removed_bytes


@dataclass
class _StreamState:
    """Both halves of one bidirectional stream."""

    send: _SendState
    recv: _RecvState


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
        # Last stream served by the round-robin phase (None = start at the first).
        self._rr_last: int | None = None

    def _get_or_create(self, stream_id: int) -> _StreamState:
        """Return both halves of a stream, creating them on first use."""
        stream = self._streams.get(stream_id)
        if stream is None:
            closed_final = self._closed_recv_final_sizes.pop(stream_id, None)
            stream = _StreamState(
                send=_SendState(stream_id),
                recv=_RecvState(stream_id, self.config.stream_recv_window, closed_final),
            )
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
        if state is None or not state.recv.is_fin_delivered() or state.recv.final_size is None:
            return
        if not (state.send.is_unused() or state.send.is_finished()):
            return
        self._closed_recv_final_sizes[stream_id] = state.recv.final_size
        del self._streams[stream_id]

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

    def _pop_retransmits(self, remaining: int, frames: list[StreamFrame]) -> int:
        """Pop lost STREAM ranges first in stream-id order; return remaining budget."""
        retransmit_ids = sorted(
            stream_id
            for stream_id, state in self._streams.items()
            if state.send.has_retransmit()
        )
        for stream_id in retransmit_ids:
            send = self._streams[stream_id].send
            while remaining > 0 and send.has_retransmit():
                frame = send.pop_frame(remaining)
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
            if state.send.has_pending() and not state.send.has_retransmit()
        )
        if self._rr_last is None:
            index = 0
        else:
            later = [i for i, sid in enumerate(ids) if sid > self._rr_last]
            index = later[0] if later else 0
        while ids and remaining > 0:
            stream_id = ids[index]
            frame = self._streams[stream_id].send.pop_frame(remaining)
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
        """Verify all STREAM frames fit stream/conn windows, final_size, and stream cap."""
        extra_total = 0
        staged_highest: dict[int, int] = {}
        staged_final: dict[int, int | None] = {}
        new_streams: set[int] = set()
        for frame in frames:
            if not _is_valid_stream_id(frame.stream_id):
                raise ProtocolError(f"invalid stream id: {frame.stream_id}")
            state = self._streams.get(frame.stream_id)
            if state is None:
                closed_final = self._closed_recv_final_sizes.get(frame.stream_id)
                if closed_final is not None:
                    if frame.offset < 0:
                        raise ProtocolError(f"negative stream offset: {frame.offset}")
                    self._validate_closed_frame(frame, closed_final)
                    continue
                if (
                    frame.stream_id not in new_streams
                    and len(self._streams) + len(new_streams) >= self.config.max_concurrent_streams
                ):
                    raise ReceiveWindowExceeded("max concurrent streams exceeded")
                new_streams.add(frame.stream_id)
                probe = _RecvState(frame.stream_id, self.config.stream_recv_window)
                prev_highest = staged_highest.get(frame.stream_id, 0)
                new_highest, new_final = probe.validate_frame(
                    frame.offset,
                    frame.data,
                    frame.fin,
                    staged_highest=prev_highest,
                    staged_final=staged_final.get(frame.stream_id),
                )
            else:
                prev_highest = staged_highest.get(frame.stream_id, state.recv.highest_offset)
                new_highest, new_final = state.recv.validate_frame(
                    frame.offset,
                    frame.data,
                    frame.fin,
                    staged_highest=prev_highest,
                    staged_final=staged_final.get(frame.stream_id, state.recv.final_size),
                )
            extra_total += new_highest - prev_highest
            staged_highest[frame.stream_id] = new_highest
            staged_final[frame.stream_id] = new_final
            if self._total_window_used + extra_total > self.config.conn_recv_window:
                raise ReceiveWindowExceeded("connection receive window exceeded")

    def on_stream_frame(self, frame: StreamFrame) -> None:
        """Buffer received data. Raises ReceiveWindowExceeded / ProtocolError."""
        self.check_frames((frame,))
        state = self._streams.get(frame.stream_id)
        if state is None:
            if frame.stream_id in self._closed_recv_final_sizes:
                return
            recv = _RecvState(frame.stream_id, self.config.stream_recv_window)
            recv.on_frame(frame.offset, frame.data, frame.fin)
            self._streams[frame.stream_id] = _StreamState(
                send=_SendState(frame.stream_id), recv=recv
            )
            self._total_window_used += recv.window_used()
            return
        before = state.recv.window_used()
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
        """Lowest unacked STREAM frame whose ENCODED size fits max_bytes (ADR 0003/0006/0010)."""
        best: StreamFrame | None = None
        for stream_id in sorted(self._streams):
            candidate = self._streams[stream_id].send.oldest_unacked(max_bytes)
            if candidate is None:
                continue
            if best is None or candidate.offset < best.offset:
                best = candidate
        return best

    def on_frames_acked(self, frames: Sequence[Frame]) -> None:
        """Ignore frames that are not StreamFrame."""
        for frame in frames:
            if not isinstance(frame, StreamFrame):
                continue
            state = self._streams.get(frame.stream_id)
            if state is None:
                continue
            state.send.on_acked(frame.offset, len(frame.data), frame.fin)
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
