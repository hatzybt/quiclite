"""Unit tests for single-stream send behaviour through StreamManager (owner B)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams import StreamManager
from quiclite.wire.frames import StreamFrame


def _pop_one(mgr: StreamManager, payload_budget: int) -> StreamFrame | None:
    """Pop one frame sized for ``payload_budget`` bytes of payload on stream 0 (small offset)."""
    # Spec 03 §5 reserves 2-byte length varint headroom (1 + sid + offset + 2 = 5 bytes).
    frames = mgr.pop_frames(5 + payload_budget)
    return frames[0] if frames else None


def test_pop_splits_written_data_into_chunks() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"0123456789")
    assert mgr.has_pending() is True
    assert _pop_one(mgr, 4) == StreamFrame(0, 0, b"0123", False)
    assert _pop_one(mgr, 4) == StreamFrame(0, 4, b"4567", False)
    assert _pop_one(mgr, 4) == StreamFrame(0, 8, b"89", False)
    assert _pop_one(mgr, 4) is None
    assert mgr.has_pending() is False


def test_lost_range_is_popped_first() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"0123456789")
    assert _pop_one(mgr, 4) == StreamFrame(0, 0, b"0123", False)
    lost = _pop_one(mgr, 4)
    assert lost == StreamFrame(0, 4, b"4567", False)
    mgr.on_frames_lost([lost])
    assert _pop_one(mgr, 4) == StreamFrame(0, 4, b"4567", False)
    assert _pop_one(mgr, 4) == StreamFrame(0, 8, b"89", False)


def test_acked_range_is_not_requeued_by_lost() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"0123456789")
    assert mgr.pop_frames(100) == [StreamFrame(0, 0, b"0123456789", False)]
    part = StreamFrame(0, 4, b"4567", False)
    mgr.on_frames_acked([part])
    mgr.on_frames_lost([part])
    assert mgr.has_pending() is False
    assert mgr.pop_frames(100) == []


def test_touching_lost_ranges_merge() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"0123456789")
    assert mgr.pop_frames(100) == [StreamFrame(0, 0, b"0123456789", False)]
    mgr.on_frames_lost([StreamFrame(0, 2, b"23", False)])
    mgr.on_frames_lost([StreamFrame(0, 0, b"01", False)])
    assert mgr.pop_frames(100) == [StreamFrame(0, 0, b"0123", False)]


def test_write_after_fin_raises_value_error() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"abc", fin=True)
    with pytest.raises(ValueError):
        mgr.write(0, b"d")


def test_fin_travels_on_frame_ending_at_final_size() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"0123456789", fin=True)
    assert _pop_one(mgr, 4) == StreamFrame(0, 0, b"0123", False)
    assert _pop_one(mgr, 4) == StreamFrame(0, 4, b"4567", False)
    assert _pop_one(mgr, 4) == StreamFrame(0, 8, b"89", True)
    assert _pop_one(mgr, 4) is None


def test_empty_fin_popped_exactly_once() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"", fin=True)
    assert mgr.has_pending() is True
    assert mgr.pop_frames(10) == [StreamFrame(0, 0, b"", True)]
    assert mgr.has_pending() is False
    assert mgr.pop_frames(10) == []


def test_lost_fin_is_popped_again() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"", fin=True)
    fin_frame = mgr.pop_frames(10)
    assert fin_frame == [StreamFrame(0, 0, b"", True)]
    mgr.on_frames_lost(fin_frame)
    assert mgr.pop_frames(10) == [StreamFrame(0, 0, b"", True)]


def test_is_finished_requires_all_bytes_and_fin_acked() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"abc", fin=True)
    assert mgr.pop_frames(100) == [StreamFrame(0, 0, b"abc", True)]
    mgr.on_frames_acked([StreamFrame(0, 0, b"abc", False)])
    assert mgr.oldest_unacked(100) == StreamFrame(0, 3, b"", True)
    mgr.on_frames_acked([StreamFrame(0, 0, b"abc", True)])
    assert mgr.oldest_unacked(100) is None
