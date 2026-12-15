"""Send-side stream state (owner B)."""
from __future__ import annotations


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


class SendStream:
    """Send side of one stream: keeps unacked bytes, pending ranges, acked ranges and the FIN."""

    def __init__(self, stream_id: int) -> None:
        self.stream_id = stream_id
        self._data = bytearray()
        self._base_offset = 0
        self._pending: list[list[int]] = []
        self._acked: list[list[int]] = []
        self._final_size: int | None = None
        self._fin_pending = False
        self._fin_acked = False

    def write(self, data: bytes, fin: bool = False) -> None:
        """Append data; `fin=True` fixes the final size. Writing after the FIN is an error."""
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
        """True if pop() could return a data range or the FIN."""
        return bool(self._pending) or self._fin_pending

    def pop(self, max_len: int) -> tuple[int, bytes, bool] | None:
        """Take at most max_len bytes from the first pending range: (offset, data, fin)."""
        if max_len <= 0:
            return None
        final_size = self._final_size
        if self._pending:
            start, end = self._pending[0]
            chunk_end = min(end, start + max_len)
            # A memoryview slice avoids the temporary bytearray that a plain
            # slice would create before the bytes copy.
            rel_start = start - self._base_offset
            rel_end = chunk_end - self._base_offset
            data = memoryview(self._data)[rel_start:rel_end].tobytes()
            if chunk_end == end:
                self._pending.pop(0)
            else:
                self._pending[0][0] = chunk_end
            fin = self._fin_pending and final_size is not None and chunk_end == final_size
            if fin:
                self._fin_pending = False
            return (start, data, fin)
        if self._fin_pending and final_size is not None:
            self._fin_pending = False
            return (final_size, b"", True)
        return None

    def on_acked(self, offset: int, length: int, fin: bool) -> None:
        """Record that [offset, offset + length) and maybe the FIN were acknowledged."""
        _insert_range(self._acked, offset, offset + length)
        _remove_range(self._pending, offset, offset + length)
        if fin:
            self._fin_acked = True
            self._fin_pending = False
        if self._acked and self._acked[0][0] == 0:
            total_written = self._base_offset + len(self._data)
            acked_prefix = min(self._acked[0][1], total_written)
            if acked_prefix > self._base_offset:
                del self._data[: acked_prefix - self._base_offset]
                self._base_offset = acked_prefix

    def on_lost(self, offset: int, length: int, fin: bool) -> None:
        """Re-queue only the un-acked part of [offset, offset + length) and maybe the FIN."""
        end = offset + length
        position = offset
        for acked_start, acked_end in self._acked:
            if acked_end <= position:
                continue
            if acked_start >= end:
                break
            if acked_start > position:
                _insert_range(self._pending, position, min(acked_start, end))
            position = max(position, acked_end)
            if position >= end:
                break
        if position < end:
            _insert_range(self._pending, position, end)
        if fin and not self._fin_acked:
            self._fin_pending = True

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

    def oldest_unacked(self, max_len: int) -> tuple[int, bytes, bool] | None:
        """Return the lowest unacked range (ADR-0003), without changing send state.

        PTO probes use this for tail loss: the original packet stays in flight, so
        this only reads the acked/pending bookkeeping. A pending FIN after every
        byte is acked comes back as an empty frame at ``final_size``.
        """
        if max_len <= 0 or self._final_size is None:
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
            end = min(data_end, position + max_len)
            fin = self._final_size is not None and end == self._final_size and not self._fin_acked
            rel_start = position - self._base_offset
            rel_end = end - self._base_offset
            return (position, bytes(self._data[rel_start:rel_end]), fin)
        if self._final_size is not None and not self._fin_acked:
            return (self._final_size, b"", True)
        return None
