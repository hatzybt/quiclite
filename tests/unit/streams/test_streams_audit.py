"""Regression tests for Stage 1 streams audit findings (STREAM-01..STREAM-09)."""
from __future__ import annotations

import pytest

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager
from quiclite.core.streams.recv_stream import RecvStream
from quiclite.core.streams.send_stream import SendStream
from quiclite.wire.errors import ProtocolError, ReceiveWindowExceeded
from quiclite.wire.frames import StreamFrame, encode_frames


def test_stream01_fin_below_buffered_ooo_bytes_rejected() -> None:
    """STREAM-01: FIN shrinking final_size below buffered OOO bytes raises ProtocolError."""
    # Case A: contiguous merge would deliver past final_size and hang FIN.
    s1 = RecvStream(0, 1024)
    s1.on_frame(5, b"world", False)
    with pytest.raises(ProtocolError):
        s1.on_frame(0, b"hello", True)
    assert s1.final_size is None

    # Case B: disjoint gap would permanently trap buffered bytes.
    s2 = RecvStream(0, 1024)
    s2.on_frame(10, b"world", False)
    with pytest.raises(ProtocolError):
        s2.on_frame(0, b"hi", True)
    assert s2.final_size is None


def test_stream02_oldest_unacked_works_without_fin_and_stops_at_ack_hole() -> None:
    """STREAM-02 / ADR 0010: oldest_unacked works on open streams and respects ack holes."""
    send = SendStream(0)
    send.write(b"0123456789abcdef", fin=False)
    send.pop(16)
    assert send.oldest_unacked(100) == (0, b"0123456789abcdef", False)

    # With [5, 15) acked, oldest unacked stops at offset 5 instead of resending acked bytes.
    send.on_acked(5, 10, False)
    assert send.oldest_unacked(12) == (0, b"01234", False)

    mgr = StreamManager(True, Config())
    sid = mgr.open_stream()
    mgr.write(sid, b"hello world", fin=False)
    mgr.pop_frames(100)
    probe = mgr.oldest_unacked(100)
    assert probe == StreamFrame(sid, 0, b"hello world", False)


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
    # 4 streams each lose [0, 200) and receive [200, 1000) -> 4 * 1000 = 4000 (window 100% full).
    for sid in (0, 4, 8, 12):
        mgr.on_stream_frame(StreamFrame(sid, 200, b"B" * 800, fin=True))
    assert mgr._total_window_used == 4000
    assert mgr.read_ready() == []

    # A 5th stream trying to reserve beyond conn_recv_window is rejected upfront.
    with pytest.raises(ReceiveWindowExceeded):
        mgr.on_stream_frame(StreamFrame(16, 200, b"B" * 800, fin=True))

    # Every missing offset-0 packet fits with 0 extra window and drains cleanly.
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


def test_stream07_resegmented_ack_clears_sent_spans_and_compacts_send_buffer() -> None:
    """STREAM-07: re-segmented retransmits clear _sent and acked prefix compacts _data."""
    mgr = StreamManager(True, Config())
    sid = mgr.open_stream()
    mgr.write(sid, b"x" * 1000, fin=True)
    sent = mgr.pop_frames(1200)
    mgr.on_frames_lost(sent)

    part1 = mgr.pop_frames(510)
    part2 = mgr.pop_frames(600)
    mgr.on_frames_acked(part1)
    mgr.on_frames_acked(part2)
    assert sid not in mgr._sent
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
        RecvStream(0, 1024).on_frame(-5, b"01234ABC", False)

    mgr.on_frames_lost([StreamFrame(400, 0, b"abc", False)])
    mgr.on_frames_acked([StreamFrame(404, 0, b"abc", False)])
    assert 400 not in mgr._streams
    assert 404 not in mgr._streams
    assert mgr.pop_frames(1200) == []


def test_stream09_fragmented_ooo_segments_merge_accurately() -> None:
    """STREAM-09: bisect-based _store handles many fragmented OOO segments cleanly."""
    recv = RecvStream(0, 20_000)
    for i in range(1, 2000):
        recv.on_frame(i * 2, b"b", False)
    assert recv.buffered_bytes() == 1999
    assert recv.read() == (b"", False)

    # Fill all gaps with one contiguous chunk covering [0, 4000).
    expected = bytearray(4000)
    for i in range(4000):
        expected[i] = ord("b") if (i >= 2 and i % 2 == 0) else ord("a")
    recv.on_frame(0, bytes(expected), True)
    data, fin = recv.read()
    assert data == bytes(expected)
    assert fin is True
    assert recv.buffered_bytes() == 0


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

    # Duplicate FIN for an evicted stream is accepted without re-delivering FIN.
    dup = StreamFrame(0, 0, b"msg-0", fin=True)
    mgr.check_frames([dup])
    mgr.on_stream_frame(dup)
    assert mgr.read_ready() == []
    assert 0 not in mgr._streams

    # Conflicting late data past an evicted stream's final_size still raises ProtocolError.
    with pytest.raises(ProtocolError):
        mgr.check_frames([StreamFrame(0, 0, b"msg-0-extra", fin=True)])

    # Replying on a receive-finished stream still works and evicts again once ACKed.
    mgr.write(0, b"reply", fin=True)
    assert 0 in mgr._streams
    sent = mgr.pop_frames(1200)
    assert sent == [StreamFrame(0, 0, b"reply", True)]
    mgr.on_frames_acked(sent)
    assert 0 not in mgr._streams
