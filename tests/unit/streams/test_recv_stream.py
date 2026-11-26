"""Unit tests for RecvStream (owner B, task B-W1-02)."""
from __future__ import annotations

import pytest

from quiclite.core.streams.recv_stream import RecvStream
from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded


def test_in_order_frames_come_out_in_order() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", False)
    assert stream.read() == (b"abc", False)
    stream.on_frame(3, b"def", False)
    assert stream.read() == (b"def", False)
    assert stream.read() == (b"", False)


def test_out_of_order_frames_are_reassembled() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(6, b"ghi", False)
    assert stream.read() == (b"", False)
    stream.on_frame(0, b"abc", False)
    assert stream.read() == (b"abc", False)
    stream.on_frame(3, b"def", False)
    assert stream.read() == (b"defghi", False)


def test_duplicate_frame_changes_nothing() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", False)
    stream.on_frame(0, b"abc", False)
    assert stream.buffered_bytes() == 3
    assert stream.read() == (b"abc", False)


def test_overlapping_frames_deliver_each_byte_once() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abcde", False)
    stream.on_frame(3, b"defgh", False)
    assert stream.buffered_bytes() == 8
    assert stream.read() == (b"abcdefgh", False)


def test_overlapping_frames_with_different_bytes_raise() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abcde", False)
    with pytest.raises(ProtocolError):
        stream.on_frame(3, b"XYZ", False)
    assert stream.buffered_bytes() == 5
    assert stream.read() == (b"abcde", False)


def test_rejected_fin_frame_does_not_change_final_size() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", False)
    with pytest.raises(ProtocolError):
        stream.on_frame(1, b"XYZ", True)
    assert stream.final_size is None
    assert stream.read() == (b"abc", False)


def test_two_different_final_sizes_raise() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", True)
    with pytest.raises(ProtocolError):
        stream.on_frame(3, b"d", True)


def test_data_past_final_size_raises() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", True)
    with pytest.raises(ProtocolError):
        stream.on_frame(2, b"cde", False)
    assert stream.read() == (b"abc", True)


def test_fin_reported_exactly_once() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", True)
    assert stream.read() == (b"abc", True)
    assert stream.read() == (b"", False)


def test_empty_fin_frame_works() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", False)
    stream.on_frame(3, b"", True)
    assert stream.read() == (b"abc", True)
    assert stream.read() == (b"", False)

    empty = RecvStream(1, 100)
    empty.on_frame(0, b"", True)
    assert empty.read() == (b"", True)
    assert empty.read() == (b"", False)


def test_frame_beyond_window_raises_and_stores_nothing() -> None:
    stream = RecvStream(0, window=10)
    stream.on_frame(0, b"abc", False)
    assert stream.buffered_bytes() == 3
    with pytest.raises(ReceiveWindowExceeded):
        stream.on_frame(10, b"abcdef", False)
    assert stream.buffered_bytes() == 3
    assert stream.read() == (b"abc", False)
