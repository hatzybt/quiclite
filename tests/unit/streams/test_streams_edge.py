"""Stream edge cases: overlapping retransmits, reordered/duplicate FIN (owner B)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams import StreamManager
from quiclite.wire.errors import ProtocolError
from quiclite.wire.frames import StreamFrame


def _mgr() -> StreamManager:
    return StreamManager(False, Config(stream_recv_window=100, conn_recv_window=400))


def _read_one(mgr: StreamManager, sid: int = 0) -> tuple[bytes, bool]:
    for stream_id, data, fin in mgr.read_ready():
        if stream_id == sid:
            return (data, fin)
    return (b"", False)


def test_retransmission_overlapping_received_bytes_is_accepted() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abcde", False))
    assert _read_one(mgr) == (b"abcde", False)

    # The retransmit repeats already-delivered bytes (with different content) and
    # adds new bytes at the end; bytes before read_offset are ignored.
    mgr.on_stream_frame(StreamFrame(0, 2, b"XYdefg", False))
    assert _read_one(mgr) == (b"efg", False)
    assert mgr._total_window_used == 0


def test_fin_before_last_data_is_reported_only_after_the_data() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 6, b"", True))
    assert _read_one(mgr) == (b"", False)

    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    assert _read_one(mgr) == (b"abc", False)

    mgr.on_stream_frame(StreamFrame(0, 3, b"def", False))
    assert _read_one(mgr) == (b"def", True)
    assert _read_one(mgr) == (b"", False)


def test_zero_length_fin_after_all_data_works() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", False))
    assert _read_one(mgr) == (b"abc", False)

    mgr.on_stream_frame(StreamFrame(0, 3, b"", True))
    assert _read_one(mgr) == (b"", True)
    assert _read_one(mgr) == (b"", False)


def test_fin_sent_twice_reports_fin_once() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", True))
    mgr.on_stream_frame(StreamFrame(0, 3, b"", True))

    assert _read_one(mgr) == (b"abc", True)
    assert _read_one(mgr) == (b"", False)


def test_data_at_offset_beyond_final_size_raises() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", True))

    with pytest.raises(ProtocolError):
        mgr.on_stream_frame(StreamFrame(0, 5, b"x", False))
    assert _read_one(mgr) == (b"abc", True)


def test_read_after_fin_returns_empty_and_no_fin() -> None:
    mgr = _mgr()
    mgr.on_stream_frame(StreamFrame(0, 0, b"abc", True))
    assert _read_one(mgr) == (b"abc", True)
    assert _read_one(mgr) == (b"", False)
    assert _read_one(mgr) == (b"", False)


def test_send_stream_zero_length_fin() -> None:
    mgr = StreamManager(True, Config())
    mgr.write(0, b"", fin=True)

    assert mgr.has_pending() is True
    assert mgr.pop_frames(100) == [StreamFrame(0, 0, b"", True)]
    assert mgr.has_pending() is False
    assert mgr.pop_frames(100) == []
