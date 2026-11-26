"""Unit tests for SendStream (owner B, task B-W1-01)."""
from __future__ import annotations

import pytest

from quiclite.core.streams.send_stream import SendStream


def test_pop_splits_written_data_into_chunks() -> None:
    stream = SendStream(0)
    stream.write(b"0123456789")
    assert stream.has_pending() is True
    assert stream.pop(4) == (0, b"0123", False)
    assert stream.pop(4) == (4, b"4567", False)
    assert stream.pop(4) == (8, b"89", False)
    assert stream.pop(4) is None
    assert stream.has_pending() is False


def test_lost_range_is_popped_first() -> None:
    stream = SendStream(0)
    stream.write(b"0123456789")
    assert stream.pop(4) == (0, b"0123", False)
    assert stream.pop(4) == (4, b"4567", False)
    stream.on_lost(4, 4, False)
    assert stream.pop(4) == (4, b"4567", False)
    assert stream.pop(4) == (8, b"89", False)


def test_acked_range_is_not_requeued_by_lost() -> None:
    stream = SendStream(0)
    stream.write(b"0123456789")
    assert stream.pop(10) == (0, b"0123456789", False)
    stream.on_acked(4, 4, False)
    stream.on_lost(4, 4, False)
    assert stream.has_pending() is False
    assert stream.pop(4) is None


def test_touching_lost_ranges_merge() -> None:
    stream = SendStream(0)
    stream.write(b"0123456789")
    assert stream.pop(10) == (0, b"0123456789", False)
    stream.on_lost(2, 2, False)
    stream.on_lost(0, 2, False)
    assert stream.pop(10) == (0, b"0123", False)


def test_write_after_fin_raises_value_error() -> None:
    stream = SendStream(0)
    stream.write(b"abc", fin=True)
    with pytest.raises(ValueError):
        stream.write(b"d")


def test_fin_travels_on_frame_ending_at_final_size() -> None:
    stream = SendStream(0)
    stream.write(b"0123456789", fin=True)
    assert stream.pop(4) == (0, b"0123", False)
    assert stream.pop(4) == (4, b"4567", False)
    assert stream.pop(4) == (8, b"89", True)
    assert stream.pop(4) is None


def test_empty_fin_popped_exactly_once() -> None:
    stream = SendStream(0)
    stream.write(b"", fin=True)
    assert stream.has_pending() is True
    assert stream.pop(4) == (0, b"", True)
    assert stream.has_pending() is False
    assert stream.pop(4) is None


def test_lost_fin_is_popped_again() -> None:
    stream = SendStream(0)
    stream.write(b"", fin=True)
    assert stream.pop(4) == (0, b"", True)
    stream.on_lost(0, 0, True)
    assert stream.pop(4) == (0, b"", True)


def test_is_finished_requires_all_bytes_and_fin_acked() -> None:
    stream = SendStream(0)
    stream.write(b"abc", fin=True)
    assert stream.pop(10) == (0, b"abc", True)
    stream.on_acked(0, 3, False)
    assert stream.is_finished() is False
    stream.on_acked(0, 3, True)
    assert stream.is_finished() is True
