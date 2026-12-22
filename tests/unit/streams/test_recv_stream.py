"""Unit tests for single-stream receive reassembly through StreamManager (owner B)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams import StreamManager
from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded
from quiclite.wire.frames import StreamFrame


def _mgr(window: int = 100) -> StreamManager:
    return StreamManager(False, Config(stream_recv_window=window, conn_recv_window=window * 4))


def _read_one(mgr: StreamManager, sid: int = 0) -> tuple[bytes, bool]:
    for stream_id, data, fin in mgr.read_ready():
        if stream_id == sid:
            return (data, fin)
    return (b"", False)


def test_in_order_frames_come_out_in_order() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    assert _read_one(mgr) == (b"abc", False)
    mgr.on_stream_frame(StreamFrame(0, 3, b"def", False))
    assert _read_one(mgr) == (b"def", False)
    assert _read_one(mgr) == (b"", False)


def test_out_of_order_frames_are_reassembled() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 6, b"ghi", False))
    assert _read_one(mgr) == (b"", False)
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    assert _read_one(mgr) == (b"abc", False)
    mgr.on_stream_frame(StreamFrame(0, 3, b"def", False))
    assert _read_one(mgr) == (b"defghi", False)


def test_duplicate_frame_changes_nothing() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    assert mgr._total_window_used == 3
    assert _read_one(mgr) == (b"abc", False)


def test_overlapping_frames_deliver_each_byte_once() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abcde", False))
    mgr.on_stream_frame(StreamFrame(0, 3, b"defgh", False))
    assert mgr._total_window_used == 8
    assert _read_one(mgr) == (b"abcdefgh", False)


def test_overlapping_frames_with_different_bytes_raise() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abcde", False))
    with pytest.raises(ProtocolError):
        mgr.on_stream_frame(StreamFrame(0, 3, b"XYZ", False))
    assert mgr._total_window_used == 5
    assert _read_one(mgr) == (b"abcde", False)


def test_rejected_fin_frame_does_not_change_final_size() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    with pytest.raises(ProtocolError):
        mgr.on_stream_frame(StreamFrame(0, 1, b"XYZ", True))
    assert _read_one(mgr) == (b"abc", False)


def test_two_different_final_sizes_raise() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", True))
    with pytest.raises(ProtocolError):
        mgr.on_stream_frame(StreamFrame(0, 3, b"d", True))


def test_data_past_final_size_raises() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", True))
    with pytest.raises(ProtocolError):
        mgr.on_stream_frame(StreamFrame(0, 2, b"cde", False))
    assert _read_one(mgr) == (b"abc", True)


def test_fin_reported_exactly_once() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", True))
    assert _read_one(mgr) == (b"abc", True)
    assert _read_one(mgr) == (b"", False)


def test_empty_fin_frame_works() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    mgr.on_stream_frame(StreamFrame(0, 3, b"", True))
    assert _read_one(mgr) == (b"abc", True)
    assert _read_one(mgr) == (b"", False)

    empty = _mgr()
    empty.on_stream_frame(StreamFrame(1, 0, b"", True))
    assert _read_one(empty, 1) == (b"", True)
    assert _read_one(empty, 1) == (b"", False)


def test_frame_beyond_window_raises_and_stores_nothing() -> None:
    mgr = _mgr(window=10)
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    assert mgr._total_window_used == 3
    with pytest.raises(ReceiveWindowExceeded):
        mgr.on_stream_frame(StreamFrame(0, 10, b"abcdef", False))
    assert mgr._total_window_used == 3
    assert _read_one(mgr) == (b"abc", False)
