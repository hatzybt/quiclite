"""Tests for StreamManager.pop_frames (task B-W2-02)."""

from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager
from quiclite.wire.frames import encoded_size


def _three_streams() -> StreamManager:
    manager = StreamManager(is_client=True, config=Config())
    for stream_id in (0, 4, 8):
        manager.write(stream_id, b"x" * 5000)
    return manager


def test_round_robin_order_across_calls() -> None:
    manager = _three_streams()
    order: list[int] = []
    for _ in range(6):
        frames = manager.pop_frames(1100)
        assert len(frames) == 1
        order.append(frames[0].stream_id)
    assert order == [0, 4, 8, 0, 4, 8]


def test_total_encoded_size_never_exceeds_max_bytes() -> None:
    manager = _three_streams()
    frames_seen = 0
    for _ in range(30):
        frames = manager.pop_frames(1100)
        assert sum(encoded_size(frame) for frame in frames) <= 1100
        frames_seen += len(frames)
        if not frames:
            break
    assert frames_seen > 0
    assert manager.has_pending() is False
    assert manager.pop_frames(1100) == []


def test_lost_ranges_come_before_new_data() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.write(0, b"a" * 100)
    manager.write(4, b"b" * 5000)
    first = manager.pop_frames(1100)
    assert [frame.stream_id for frame in first] == [0, 4]
    lost = first[0]

    # B-W2-04 will do this from on_frames_lost(); call the stream directly for now.
    manager._streams[0].send.on_lost(lost.offset, len(lost.data), lost.fin)

    again = manager.pop_frames(1100)
    assert [frame.stream_id for frame in again] == [0, 4]
    assert again[0].offset == lost.offset
    assert again[0].data == lost.data


def test_tiny_max_bytes_returns_empty_list() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.write(0, b"x" * 100)
    assert manager.pop_frames(5) == []
    assert manager.pop_frames(0) == []
    assert manager.has_pending() is True


def test_round_robin_pointer_continues_when_a_stream_is_drained() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.write(0, b"a" * 10)
    manager.write(4, b"b" * 5000)
    manager.write(8, b"c" * 5000)
    assert [f.stream_id for f in manager.pop_frames(1100)] == [0, 4]
    assert [f.stream_id for f in manager.pop_frames(1100)] == [8]
    assert [f.stream_id for f in manager.pop_frames(1100)] == [4]
