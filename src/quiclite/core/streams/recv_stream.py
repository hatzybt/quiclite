"""Receive-side stream state (owner B)."""
from __future__ import annotations

from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded


class RecvStream:
    """Receive side of one stream: reassembles out-of-order segments by offset."""

    def __init__(self, stream_id: int, window: int) -> None:
        self.stream_id = stream_id
        self.window = window
        self.read_offset = 0
        self.final_size: int | None = None
        self._segments: list[tuple[int, bytes]] = []
        self._fin_delivered = False

    def on_frame(self, offset: int, data: bytes, fin: bool) -> None:
        """Buffer one STREAM frame, raising before storing anything if it is invalid."""
        end = offset + len(data)
        if self.final_size is not None:
            if end > self.final_size:
                raise ProtocolError("stream frame reaches past final size")
            if fin and end != self.final_size:
                raise ProtocolError("stream FIN disagrees with final size")
        elif fin and end < self.read_offset:
            raise ProtocolError("stream FIN is behind already delivered data")
        if end > self.read_offset + self.window:
            raise ReceiveWindowExceeded("stream frame does not fit the receive window")
        start = max(offset, self.read_offset)
        if start < end:
            self._store(start, data[start - offset:])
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
        else:
            chunks: list[bytes] = []
            while self._segments:
                seg_start, seg_data = self._segments[0]
                if seg_start != self.read_offset:
                    break
                chunks.append(seg_data)
                self.read_offset += len(seg_data)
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
        return sum(len(segment) for _, segment in self._segments)

    def _store(self, start: int, data: bytes) -> None:
        """Store [start, start + len(data)), checking overlaps and merging touching segments."""
        end = start + len(data)
        if not self._segments:
            # Fast path for in-order traffic: nothing to compare or merge, so keep
            # the frame bytes directly instead of rebuilding a bytearray.
            self._segments.append((start, bytes(data)))
            return
        for seg_start, seg_data in self._segments:
            seg_end = seg_start + len(seg_data)
            overlap_start = max(seg_start, start)
            overlap_end = min(seg_end, end)
            if overlap_start >= overlap_end:
                continue
            if (
                seg_data[overlap_start - seg_start:overlap_end - seg_start]
                != data[overlap_start - start:overlap_end - start]
            ):
                raise ProtocolError("stream data differs on overlap")
        merged_start = start
        merged_end = end
        changed = True
        while changed:
            changed = False
            for seg_start, seg_data in self._segments:
                seg_end = seg_start + len(seg_data)
                if seg_end < merged_start or seg_start > merged_end:
                    continue
                new_start = min(merged_start, seg_start)
                new_end = max(merged_end, seg_end)
                if new_start != merged_start or new_end != merged_end:
                    merged_start = new_start
                    merged_end = new_end
                    changed = True
        combined = bytearray(merged_end - merged_start)
        remaining: list[tuple[int, bytes]] = []
        for seg_start, seg_data in self._segments:
            seg_end = seg_start + len(seg_data)
            if seg_end < merged_start or seg_start > merged_end:
                remaining.append((seg_start, seg_data))
            else:
                combined[seg_start - merged_start:seg_end - merged_start] = seg_data
        combined[start - merged_start:end - merged_start] = data
        remaining.append((merged_start, bytes(combined)))
        remaining.sort(key=lambda segment: segment[0])
        self._segments = remaining
