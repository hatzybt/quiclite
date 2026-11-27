"""Unit tests for StreamManager open/write/has_pending (owner B, task B-W2-01)."""
from __future__ import annotations

from quiclite.core.interfaces import Config
from quiclite.core.streams.manager import StreamManager


def test_client_open_stream_ids_are_0_4_8() -> None:
    manager = StreamManager(is_client=True, config=Config())
    assert [manager.open_stream() for _ in range(3)] == [0, 4, 8]


def test_server_open_stream_ids_are_1_5_9() -> None:
    manager = StreamManager(is_client=False, config=Config())
    assert [manager.open_stream() for _ in range(3)] == [1, 5, 9]


def test_write_makes_has_pending_true() -> None:
    manager = StreamManager(is_client=True, config=Config())
    assert manager.has_pending() is False
    stream_id = manager.open_stream()
    manager.write(stream_id, b"hello")
    assert manager.has_pending() is True


def test_write_to_unknown_id_creates_stream() -> None:
    manager = StreamManager(is_client=True, config=Config())
    assert manager.has_pending() is False
    manager.write(4, b"data")
    assert manager.has_pending() is True
    assert 4 in manager._streams
    assert manager.open_stream() == 0
    assert manager.has_pending() is True


def test_write_to_peer_opened_id_is_allowed() -> None:
    manager = StreamManager(is_client=True, config=Config())
    manager.write(1, b"peer", fin=True)
    assert manager.has_pending() is True
    assert 1 in manager._streams
    assert manager.open_stream() == 0


def test_fin_only_write_makes_has_pending_true() -> None:
    manager = StreamManager(is_client=False, config=Config())
    manager.write(1, b"", fin=True)
    assert manager.has_pending() is True
