"""Tests for the qlog sinks."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.qlog_sink import QlogFile, QlogMemory, read_qlog


def test_write_three_events_and_read_them_back(tmp_path: Path) -> None:
    """Three events written through the sink come back unchanged."""
    path = tmp_path / "trace.qlog"
    events = [
        {"t": 1.0, "name": "packet_sent", "data": {"pn": 1, "size": 1200}},
        {"t": 1.5, "name": "packet_received", "data": {"pn": 2, "size": 60}},
        {"t": 2.0, "name": "metrics", "data": {"cwnd": 10}},
    ]

    with QlogFile(path) as qlog:
        for event in events:
            qlog(event)

    assert read_qlog(path) == events


def test_write_after_close_raises_value_error(tmp_path: Path) -> None:
    """A closed qlog file does not silently accept another event."""
    path = tmp_path / "trace.qlog"
    event = {"t": 0.0, "name": "key_installed", "data": {}}
    qlog = QlogFile(path)
    qlog(event)
    qlog.close()

    with pytest.raises(ValueError):
        qlog({"t": 1.0, "name": "metrics", "data": {}})

    assert read_qlog(path) == [event]


def test_flush_every_100_events(tmp_path: Path) -> None:
    """The 100th event is readable from disk before close() is called."""
    path = tmp_path / "trace.qlog"
    qlog = QlogFile(path)
    for index in range(100):
        qlog({"t": float(index), "name": "metrics", "data": {"cwnd": index}})

    assert len(read_qlog(path)) == 100
    qlog.close()


def test_qlog_memory_keeps_events() -> None:
    """QlogMemory stores every event on its events list."""
    memory = QlogMemory()
    event = {"t": 0.0, "name": "key_installed", "data": {}}
    memory(event)

    assert memory.events == [event]
