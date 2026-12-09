"""Fairness across streams when one stream loses a frame (task B-W4-02)."""

from __future__ import annotations

import random

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager
from quiclite.wire.frames import StreamFrame

STREAM_IDS = [0, 4, 8, 12, 16, 20, 24, 28]
NBYTES = 10_000


def _manager_with_streams() -> StreamManager:
    manager = StreamManager(is_client=True, config=Config())
    for stream_id in STREAM_IDS:
        manager.write(stream_id, b"x" * NBYTES, fin=True)
    return manager


def _pop_all(manager: StreamManager) -> list[StreamFrame]:
    """One full first-transmission pass: pop until nothing is pending."""
    frames: list[StreamFrame] = []
    while True:
        popped = manager.pop_frames(1100)
        if not popped:
            return frames
        frames.extend(popped)
        assert len(frames) <= 1000, "pop_frames did not make progress"


def test_clean_streams_finish_while_lossy_streams_retransmit() -> None:
    manager = _manager_with_streams()
    first_pass = _pop_all(manager)
    assert len(first_pass) >= len(STREAM_IDS) * 9

    rng = random.Random(2024)
    lost: list[StreamFrame] = []
    acked: list[StreamFrame] = []
    for frame in first_pass:
        (lost if rng.random() < 0.10 else acked).append(frame)

    lossy = {frame.stream_id for frame in lost}
    clean = set(STREAM_IDS) - lossy
    assert clean, "the seed must leave some streams without a loss"
    assert lossy, "the seed must lose at least one frame"

    for frame in lost:
        manager.on_frames_lost([frame])
    manager.on_frames_acked(acked)

    # Every clean stream acked its FIN in the first pass and needs no retransmit.
    for stream_id in clean:
        assert manager._streams[stream_id].send.is_finished()
    for stream_id in lossy:
        assert manager._streams[stream_id].send.has_pending()

    # The only data popped next belongs to the streams that lost a frame, so the
    # clean streams never wait behind another stream's retransmission.
    retransmitted: list[StreamFrame] = []
    while True:
        popped = manager.pop_frames(1100)
        if not popped:
            break
        retransmitted.extend(popped)
        assert {frame.stream_id for frame in popped} <= lossy
        assert len(retransmitted) <= 1000, "retransmission did not make progress"

    assert retransmitted, "lost frames must be retransmitted"
    manager.on_frames_acked(retransmitted)
    assert all(manager._streams[sid].send.is_finished() for sid in STREAM_IDS)


def test_lost_range_is_popped_in_the_next_call() -> None:
    manager = _manager_with_streams()
    first = manager.pop_frames(1100)
    assert len(first) == 1
    lost = first[0]

    manager.on_frames_lost([lost])
    again = manager.pop_frames(1100)

    assert again, "the retransmission was not popped"
    assert again[0].stream_id == lost.stream_id
    assert again[0].offset == lost.offset
    assert again[0].data == lost.data
