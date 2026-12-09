"""Fair interleaving across concurrent streams (task B-W3-01)."""

from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager

STREAM_IDS = [0, 4, 8, 12]


def _manager_with_equal_streams(nbytes: int = 200_000) -> StreamManager:
    manager = StreamManager(is_client=True, config=Config())
    for stream_id in STREAM_IDS:
        manager.write(stream_id, b"x" * nbytes)
    return manager


def test_four_streams_are_fair_over_every_window_of_eight_frames() -> None:
    manager = _manager_with_equal_streams()

    order: list[int] = []
    while len(order) < 40:
        frames = manager.pop_frames(1100)
        assert frames, "pop_frames ran dry before 40 frames"
        order.extend(frame.stream_id for frame in frames)
    order = order[:40]

    assert set(order) == set(STREAM_IDS)
    for start in range(len(order) - 7):
        assert set(order[start : start + 8]) == set(STREAM_IDS), (
            f"stream missing from frames {start}..{start + 7}: {order[start : start + 8]}"
        )


def test_tiny_stream_is_not_starved_by_a_huge_neighbour() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.write(0, b"a")  # one byte
    manager.write(4, b"b" * 1_000_000)

    first = manager.pop_frames(1100)

    assert any(frame.stream_id == 0 and frame.data == b"a" for frame in first)
