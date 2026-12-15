"""Tests for the receive side of StreamManager (task B-W2-03)."""

from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager
from quiclite.wire.errors import ReceiveWindowExceeded
from quiclite.wire.frames import StreamFrame


def test_out_of_order_frames_on_two_streams() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.on_stream_frame(StreamFrame(0, 3, b"def"))
    manager.on_stream_frame(StreamFrame(4, 4, b"EF"))
    assert manager.read_ready() == []

    manager.on_stream_frame(StreamFrame(0, 0, b"abc"))
    manager.on_stream_frame(StreamFrame(4, 0, b"ABCD"))
    assert manager.read_ready() == [(0, b"abcdef", False), (4, b"ABCDEF", False)]
    assert manager.read_ready() == []


def test_fin_is_delivered_once() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.on_stream_frame(StreamFrame(0, 0, b"hi", fin=True))
    assert manager.read_ready() == [(0, b"hi", True)]
    assert manager.read_ready() == []


def test_fin_before_data_is_delivered_when_data_arrives() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.on_stream_frame(StreamFrame(4, 2, b"", fin=True))
    assert manager.read_ready() == []
    manager.on_stream_frame(StreamFrame(4, 0, b"ab"))
    assert manager.read_ready() == [(4, b"ab", True)]
    assert manager.read_ready() == []


def test_per_stream_window_error() -> None:
    manager = StreamManager(is_client=True, config=Config(stream_recv_window=4))
    with pytest.raises(ReceiveWindowExceeded):
        manager.on_stream_frame(StreamFrame(0, 0, b"x" * 5))
    assert manager.read_ready() == []


def test_connection_window_error_stores_nothing() -> None:
    # ADR 0011 highest-offset accounting: [2,4) reserves 4 bytes and [2,6) reserves 6 bytes = 10.
    manager = StreamManager(
        is_client=True, config=Config(conn_recv_window=10, stream_recv_window=100)
    )
    manager.on_stream_frame(StreamFrame(0, 2, b"cd"))
    manager.on_stream_frame(StreamFrame(4, 2, b"wxyz"))

    with pytest.raises(ReceiveWindowExceeded):
        manager.on_stream_frame(StreamFrame(8, 2, b"12345"))
    assert 8 not in manager._streams
    assert manager.read_ready() == []

    # The two accepted frames are still intact, and filling their offset-0 gaps uses 0 extra window.
    manager.on_stream_frame(StreamFrame(0, 0, b"ab"))
    assert manager.read_ready() == [(0, b"abcd", False)]
    manager.on_stream_frame(StreamFrame(4, 0, b"ab"))
    assert manager.read_ready() == [(4, b"abwxyz", False)]


def test_duplicate_bytes_do_not_use_extra_connection_window() -> None:
    manager = StreamManager(
        is_client=True, config=Config(conn_recv_window=4, stream_recv_window=100)
    )
    manager.on_stream_frame(StreamFrame(0, 0, b"abcd"))
    manager.on_stream_frame(StreamFrame(0, 0, b"abcd"))
    assert manager.read_ready() == [(0, b"abcd", False)]
