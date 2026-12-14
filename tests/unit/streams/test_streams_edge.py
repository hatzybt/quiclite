"""Stream edge cases: overlapping retransmits, reordered/duplicate FIN (owner B)."""
from __future__ import annotations

import pytest

from quiclite.core.streams.recv_stream import RecvStream
from quiclite.core.streams.send_stream import SendStream
from quiclite.wire.errors import ProtocolError


def test_retransmission_overlapping_received_bytes_is_accepted() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abcde", False)
    assert stream.read() == (b"abcde", False)

    # The retransmit repeats already-delivered bytes (with different content) and
    # adds new bytes at the end; bytes before read_offset are ignored.
    stream.on_frame(2, b"XYdefg", False)
    assert stream.read() == (b"efg", False)
    assert stream.buffered_bytes() == 0


def test_fin_before_last_data_is_reported_only_after_the_data() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(6, b"", True)
    assert stream.read() == (b"", False)

    stream.on_frame(0, b"abc", False)
    assert stream.read() == (b"abc", False)

    stream.on_frame(3, b"def", False)
    assert stream.read() == (b"def", True)
    assert stream.read() == (b"", False)


def test_zero_length_fin_after_all_data_works() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", False)
    assert stream.read() == (b"abc", False)

    stream.on_frame(3, b"", True)
    assert stream.read() == (b"", True)
    assert stream.read() == (b"", False)


def test_fin_sent_twice_reports_fin_once() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", True)
    stream.on_frame(3, b"", True)

    assert stream.read() == (b"abc", True)
    assert stream.read() == (b"", False)


def test_data_at_offset_beyond_final_size_raises() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", True)

    with pytest.raises(ProtocolError):
        stream.on_frame(5, b"x", False)
    assert stream.read() == (b"abc", True)


def test_read_after_fin_returns_empty_and_no_fin() -> None:
    stream = RecvStream(0, 100)
    stream.on_frame(0, b"abc", True)
    assert stream.read() == (b"abc", True)
    assert stream.read() == (b"", False)
    assert stream.read() == (b"", False)


def test_send_stream_zero_length_fin() -> None:
    stream = SendStream(0)
    stream.write(b"", fin=True)

    assert stream.has_pending() is True
    assert stream.pop(100) == (0, b"", True)
    assert stream.has_pending() is False
    assert stream.pop(100) is None
