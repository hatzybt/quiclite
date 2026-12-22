"""Regression tests for Stage 1 streams audit findings (STREAM-01..STREAM-10)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams import StreamManager
from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded
from quiclite.wire.frames import StreamFrame, encode_frames, encoded_size


def test_stream01_fin_below_buffered_ooo_bytes_rejected() -> None:
    """STREAM-01: FIN shrinking final_size below buffered OOO bytes raises ProtocolError."""
    # Case A: contiguous merge would deliver past final_size and hang FIN.
    m1 = StreamManager(False, Config(stream_recv_window=1024, conn_recv_window=4096))
    m1.on_stream_frame(StreamFrame(0, 5, b"world", False))
    with pytest.raises(ProtocolError):
        m1.on_stream_frame(StreamFrame(0, 0, b"hello", True))
    assert m1.read_ready() == []

    # Case B: disjoint gap would permanently trap buffered bytes.
    m2 = StreamManager(False, Config(stream_recv_window=1024, conn_recv_window=4096))
    m2.on_stream_frame(StreamFrame(0, 10, b"world", False))
    with pytest.raises(ProtocolError):
        m2.on_stream_frame(StreamFrame(0, 0, b"hi", True))
    assert m2.read_ready() == []


def test_stream02_oldest_unacked_works_without_fin_and_stops_at_ack_hole() -> None:
    """STREAM-02 / ADR 0010: oldest_unacked works on open streams and respects ack holes."""
    mgr = StreamManager(True, Config())
    sid = mgr.open_stream()
    mgr.write(sid, b"0123456789abcdef", fin=False)
    mgr.pop_frames(100)
    assert mgr.oldest_unacked(100) == StreamFrame(sid, 0, b"0123456789abcdef", False)

    # With [5, 15) acked, oldest unacked stops at offset 5 instead of resending acked bytes.
    mgr.on_frames_acked([StreamFrame(sid, 5, b"56789abcde", False)])
    assert mgr.oldest_unacked(100) == StreamFrame(sid, 0, b"01234", False)

    # Encoded frame budget is respected (ADR 0006): trimmed probe drops FIN.
    mgr2 = StreamManager(True, Config())
    sid2 = mgr2.open_stream()
    mgr2.write(sid2, b"x" * 2000, fin=True)
    mgr2.pop_frames(3000)
    probe = mgr2.oldest_unacked(50)
    assert probe is not None
    assert encoded_size(probe) <= 50
    assert probe.fin is False


def test_stream03_rejected_new_stream_does_not_leak_phantom_entry() -> None:
    """STREAM-03: rejected frames on unknown streams must not leave phantom _StreamState."""
    mgr = StreamManager(False, Config(stream_recv_window=1024, conn_recv_window=4096))
    with pytest.raises(ReceiveWindowExceeded):
        mgr.on_stream_frame(StreamFrame(400, 10**9, b"x"))
    assert 400 not in mgr._streams

    with pytest.raises(ReceiveWindowExceeded):
        mgr.on_stream_frame(StreamFrame(404, 0, b"x" * 1025))
    assert 404 not in mgr._streams
    assert mgr._total_window_used == 0


def test_stream04_max_concurrent_streams_blocks_zero_byte_flood() -> None:
    """STREAM-04 / ADR 0011: empty-frame stream flood is capped at Config.max_concurrent_streams."""
    mgr = StreamManager(False, Config(max_concurrent_streams=8))
    for i in range(8):
        mgr.on_stream_frame(StreamFrame(i * 4, 0, b"", fin=False))
    assert len(mgr._streams) == 8

    with pytest.raises(ReceiveWindowExceeded):
        mgr.on_stream_frame(StreamFrame(8 * 4, 0, b"", fin=False))
    assert 32 not in mgr._streams
    with pytest.raises(ReceiveWindowExceeded):
        mgr.check_frames([StreamFrame(8 * 4, 0, b"", fin=False)])


def test_stream05_multi_stream_ooo_highest_offset_never_deadlocks() -> None:
    """STREAM-05 / ADR 0011: filling offset-0 gaps uses 0 extra window and drains all streams."""
    mgr = StreamManager(False, Config(stream_recv_window=1000, conn_recv_window=4000))
    for sid in (0, 4, 8, 12):
        mgr.on_stream_frame(StreamFrame(sid, 200, b"B" * 800, fin=True))
    assert mgr._total_window_used == 4000
    assert mgr.read_ready() == []

    with pytest.raises(ReceiveWindowExceeded):
        mgr.on_stream_frame(StreamFrame(16, 200, b"B" * 800, fin=True))

    for sid in (0, 4, 8, 12):
        mgr.on_stream_frame(StreamFrame(sid, 0, b"A" * 200, fin=False))
    ready = mgr.read_ready()
    assert len(ready) == 4
    assert all(data == b"A" * 200 + b"B" * 800 and fin is True for _sid, data, fin in ready)
    assert mgr._total_window_used == 0


def test_stream06_pop_frames_respects_large_and_fin_only_budgets() -> None:
    """STREAM-06: encoded_size never exceeds max_bytes >= 16389; 4-byte FIN-only fits."""
    for budget in (16388, 16389, 20000):
        mgr = StreamManager(True, Config())
        sid = mgr.open_stream()
        mgr.write(sid, b"a" * 30_000, fin=False)
        frames = mgr.pop_frames(budget)
        assert frames
        assert len(encode_frames(frames)) <= budget

    mgr2 = StreamManager(True, Config())
    sid2 = mgr2.open_stream()
    mgr2.write(sid2, b"", fin=True)
    frames = mgr2.pop_frames(4)
    assert frames == [StreamFrame(sid2, 0, b"", True)]
    assert len(encode_frames(frames)) == 4


def test_stream07_resegmented_ack_clears_retransmit_and_compacts_send_buffer() -> None:
    """STREAM-07: re-segmented retransmits clear retransmit state and acked prefix compacts."""
    mgr = StreamManager(True, Config())
    sid = mgr.open_stream()
    mgr.write(sid, b"x" * 1000, fin=True)
    sent = mgr.pop_frames(1200)
    mgr.on_frames_lost(sent)

    part1 = mgr.pop_frames(510)
    part2 = mgr.pop_frames(600)
    mgr.on_frames_acked(part1)
    mgr.on_frames_acked(part2)
    assert not mgr._streams[sid].send.has_retransmit()
    assert mgr._streams[sid].send.is_finished()
    assert len(mgr._streams[sid].send._data) == 0


def test_stream08_validates_stream_ids_offsets_and_ignores_unknown_lost_acked() -> None:
    """STREAM-08: invalid/reserved stream_ids and negative offsets raise; unknown lost ignored."""
    mgr = StreamManager(True, Config())
    for bad_id in (-1, 2, 3, 1 << 62):
        with pytest.raises(ValueError):
            mgr.write(bad_id, b"boom")
        with pytest.raises(ProtocolError):
            mgr.on_stream_frame(StreamFrame(bad_id, 0, b"boom"))

    with pytest.raises(ProtocolError):
        mgr.on_stream_frame(StreamFrame(0, -5, b"01234ABC", False))

    mgr.on_frames_lost([StreamFrame(400, 0, b"abc", False)])
    mgr.on_frames_acked([StreamFrame(404, 0, b"abc", False)])
    assert 400 not in mgr._streams
    assert 404 not in mgr._streams
    assert mgr.pop_frames(1200) == []


def test_stream09_fragmented_ooo_segments_merge_accurately() -> None:
    """STREAM-09: bisect-based _store handles many fragmented OOO segments cleanly."""
    mgr = StreamManager(False, Config(stream_recv_window=20_000, conn_recv_window=20_000))
    for i in range(1, 2000):
        mgr.on_stream_frame(StreamFrame(0, i * 2, b"b", False))
    assert mgr.read_ready() == []

    expected = bytearray(4000)
    for i in range(4000):
        expected[i] = ord("b") if (i >= 2 and i % 2 == 0) else ord("a")
    mgr.on_stream_frame(StreamFrame(0, 0, bytes(expected), True))
    ready = mgr.read_ready()
    assert ready == [(0, bytes(expected), True)]
    assert mgr._total_window_used == 0


def test_stream10_evicts_finished_streams_past_max_concurrent_streams() -> None:
    """AUD-08: sequential finished streams are evicted so streams past max_concurrent succeed."""
    mgr = StreamManager(False, Config(max_concurrent_streams=8))
    for i in range(16):
        sid = i * 4
        frame = StreamFrame(sid, 0, f"msg-{i}".encode(), fin=True)
        mgr.check_frames([frame])
        mgr.on_stream_frame(frame)
        ready = mgr.read_ready()
        assert ready == [(sid, f"msg-{i}".encode(), True)]
        assert sid not in mgr._streams

    dup = StreamFrame(0, 0, b"msg-0", fin=True)
    mgr.check_frames([dup])
    mgr.on_stream_frame(dup)
    assert mgr.read_ready() == []
    assert 0 not in mgr._streams

    with pytest.raises(ProtocolError):
        mgr.check_frames([StreamFrame(0, 0, b"msg-0-extra", fin=True)])

    mgr.write(0, b"reply", fin=True)
    assert 0 in mgr._streams
    sent = mgr.pop_frames(1200)
    assert sent == [StreamFrame(0, 0, b"reply", True)]
    mgr.on_frames_acked(sent)
    assert 0 not in mgr._streams
