"""Receive-window caps on buffered, unread bytes (task B-W3-02)."""

from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager
from quiclite.wire.errors import ReceiveWindowExceeded
from quiclite.wire.frames import StreamFrame


def _buffered(manager: StreamManager) -> int:
    """Total bytes currently stored by all RecvStreams (what the caps limit)."""
    return sum(state.recv.buffered_bytes() for state in manager._streams.values())


def test_per_stream_window_caps_a_slow_reader_and_read_frees_space() -> None:
    manager = StreamManager(
        is_client=True,
        config=Config(stream_recv_window=100, conn_recv_window=1000),
    )

    # The app never calls read_ready: both halves of the stream window fill up.
    manager.on_stream_frame(StreamFrame(0, 0, b"a" * 50))
    assert _buffered(manager) <= 100
    manager.on_stream_frame(StreamFrame(0, 50, b"b" * 50))
    assert _buffered(manager) == 100

    before = _buffered(manager)
    with pytest.raises(ReceiveWindowExceeded):
        manager.on_stream_frame(StreamFrame(0, 100, b"c" * 10))
    assert _buffered(manager) == before  # a rejected frame changes nothing

    # Reading drains the window, so exactly the same frame now fits.
    assert manager.read_ready() == [(0, b"a" * 50 + b"b" * 50, False)]
    assert _buffered(manager) == 0
    manager.on_stream_frame(StreamFrame(0, 100, b"c" * 10))
    assert _buffered(manager) <= 100
    assert manager.read_ready() == [(0, b"c" * 10, False)]


def test_connection_window_counts_buffered_bytes_across_streams() -> None:
    manager = StreamManager(
        is_client=True,
        config=Config(stream_recv_window=1000, conn_recv_window=100),
    )

    manager.on_stream_frame(StreamFrame(0, 0, b"a" * 60))
    assert _buffered(manager) <= 100
    manager.on_stream_frame(StreamFrame(4, 0, b"b" * 40))
    assert _buffered(manager) == 100

    before = _buffered(manager)
    with pytest.raises(ReceiveWindowExceeded):
        manager.on_stream_frame(StreamFrame(8, 0, b"c"))
    assert _buffered(manager) == before
    assert 8 not in manager._streams

    # Reading both streams frees the whole connection window again.
    assert manager.read_ready() == [
        (0, b"a" * 60, False),
        (4, b"b" * 40, False),
    ]
    assert _buffered(manager) == 0
    manager.on_stream_frame(StreamFrame(8, 0, b"c"))
    assert manager.read_ready() == [(8, b"c", False)]
