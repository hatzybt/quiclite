"""Receive-side stream state (owner B)."""
from __future__ import annotations

from bisect import bisect_left

from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded


class RecvStream:
    """Receive side of one stream: reassembles out-of-order segments by offset."""

    def __init__(self, stream_id: int, window: int) -> None:
        self.stream_id = stream_id
        self.window = window
        self.read_offset = 0
        self.highest_offset = 0
        self.final_size: int | None = None
        self._segments: list[tuple[int, bytes]] = []
        self._buffered = 0
        self._fin_delivered = False

    def on_frame(self, offset: int, data: bytes, fin: bool) -> None:
        """Buffer one STREAM frame, raising before storing anything if it is invalid."""
        if offset < 0:
            raise ProtocolError(f"stream offset must be non-negative: {offset}")
        end = offset + len(data)
        if self.final_size is not None:
            if end > self.final_size:
                raise ProtocolError("stream frame reaches past final size")
            if fin and end != self.final_size:
                raise ProtocolError("stream FIN disagrees with final size")
        elif fin and end < self.highest_offset:
            raise ProtocolError("stream FIN is behind already received data")
        if end > self.read_offset + self.window:
            raise ReceiveWindowExceeded("stream frame does not fit the receive window")
        start = max(offset, self.read_offset)
        if start < end:
            self._store(start, data[start - offset :])
        if end > self.highest_offset:
            self.highest_offset = end
        if fin and self.final_size is None:
            self.final_size = end

    def read(self) -> tuple[bytes, bool]:
        """Return contiguous bytes from read_offset and the FIN flag exactly once."""
        if not self._segments:
            # Nothing buffered: the old code still built a list and joined it on every
            # call, and read() runs once per stream per packet (task B-W6-01).
            if (
                self.final_size is not None
                and self.read_offset == self.final_size
                and not self._fin_delivered
            ):
                self._fin_delivered = True
                return (b"", True)
            return (b"", False)
        if len(self._segments) == 1 and self._segments[0][0] == self.read_offset:
            # One contiguous segment is the common case (in-order traffic): take it as it
            # is, without building a list of chunks and joining it (task B-W6-01).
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
