"""Tests for ACK/loss routing in StreamManager (task B-W2-04)."""

from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager
from quiclite.wire.frames import PingFrame, StreamFrame


def _manager() -> StreamManager:
    return StreamManager(is_client=True, config=Config())


def test_lost_frame_is_popped_before_new_data() -> None:
    manager = _manager()
    manager.write(0, b"a" * 100)
    manager.write(4, b"b" * 5000)
    first = manager.pop_frames(1100)
    assert [frame.stream_id for frame in first] == [0, 4]

    manager.on_frames_lost([first[0]])
    again = manager.pop_frames(1100)
    assert [frame.stream_id for frame in again] == [0, 4]
    assert again[0].offset == first[0].offset
    assert again[0].data == first[0].data


def test_acked_frames_are_never_retransmitted() -> None:
    manager = _manager()
    manager.write(0, b"a" * 100)
    manager.write(4, b"b" * 100)
    frames = manager.pop_frames(1100)
    assert [frame.stream_id for frame in frames] == [0, 4]

    manager.on_frames_acked(frames)
    assert manager.has_pending() is False
    assert manager.pop_frames(1100) == []


def test_lost_fin_is_sent_again() -> None:
    manager = _manager()
    manager.write(0, b"hi", fin=True)
    first = manager.pop_frames(1100)
    assert len(first) == 1
    assert first[0].fin is True

    manager.on_frames_lost(first)
    again = manager.pop_frames(1100)
    assert len(again) == 1
    assert again[0].fin is True
    assert again[0].offset == first[0].offset
    assert again[0].data == first[0].data


def test_fin_only_frame_can_be_lost_again() -> None:
    manager = _manager()
    manager.write(0, b"", fin=True)
    first = manager.pop_frames(1100)
    assert first == [StreamFrame(0, 0, b"", True)]

    manager.on_frames_lost(first)
    assert manager.pop_frames(1100) == first


def test_losing_the_same_frame_twice_works() -> None:
    manager = _manager()
    manager.write(0, b"a" * 10)
    first = manager.pop_frames(1100)[0]
    for _ in range(2):
        manager.on_frames_lost([first])
        again = manager.pop_frames(1100)
        assert len(again) == 1
        assert again[0].offset == first.offset
        assert again[0].data == first.data
        first = again[0]


def test_acked_then_lost_report_changes_nothing() -> None:
    manager = _manager()
    manager.write(0, b"a" * 10)
    frames = manager.pop_frames(1100)

    manager.on_frames_acked(frames)
    manager.on_frames_lost(frames)
    assert manager.has_pending() is False
    assert manager.pop_frames(1100) == []


def test_other_frame_types_are_ignored() -> None:
    manager = _manager()
    manager.write(0, b"a" * 10)
    frames = manager.pop_frames(1100)
    manager.on_frames_acked([PingFrame()])
    manager.on_frames_lost([PingFrame()])
    manager.on_frames_lost(frames)
    assert manager.pop_frames(1100)[0].data == b"a" * 10
