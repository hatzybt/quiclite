"""Tests for the real clock and the ConnectionDriver (owner D, task D-W3-01)."""
from __future__ import annotations

import time
from collections.abc import Callable

from quiclite.io.clock import monotonic_now
from quiclite.io.endpoint import ConnectionDriver

PEER = ("127.0.0.1", 4433)


def test_monotonic_now_tracks_time_monotonic() -> None:
    before = time.monotonic()
    value = monotonic_now()
    after = time.monotonic()

    assert isinstance(value, float)
    assert before <= value <= after


class FakeTransport:
    def __init__(self) -> None:
        self.sent: list[tuple[bytes, tuple[str, int]]] = []

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        self.sent.append((data, addr))


class FakeConnection:
    """Small stand-in that returns canned datagrams and a canned timeout."""

    def __init__(
        self, datagrams: list[bytes] | None = None, timeout: float | None = None
    ) -> None:
        self.datagrams = list(datagrams or [])
        self.timeout = timeout
        self.received: list[tuple[bytes, float]] = []
        self.send_nows: list[float] = []
        self.timeouts: list[float] = []

    def receive_datagram(self, data: bytes, now: float) -> None:
        self.received.append((data, now))

    def datagrams_to_send(self, now: float) -> list[bytes]:
        self.send_nows.append(now)
        pending, self.datagrams = self.datagrams, []
        return pending

    def next_timeout(self) -> float | None:
        return self.timeout

    def handle_timeout(self, now: float) -> None:
        self.timeouts.append(now)


class FakeTimerHandle:
    def __init__(self, when: float, callback: Callable[[], None], loop: FakeLoop) -> None:
        self.when = when
        self.callback = callback
        self.loop = loop
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True
        self.loop.cancelled.append(self)


class FakeLoop:
    def __init__(self, now: float = 100.0) -> None:
        self._now = now
        self.handles: list[FakeTimerHandle] = []
        self.cancelled: list[FakeTimerHandle] = []

    def time(self) -> float:
        return self._now

    def call_at(self, when: float, callback: Callable[[], None]) -> FakeTimerHandle:
        handle = FakeTimerHandle(when, callback, self)
        self.handles.append(handle)
        return handle


def test_flush_sends_canned_datagrams_to_the_peer() -> None:
    loop = FakeLoop()
    conn = FakeConnection([b"one", b"two"])
    transport = FakeTransport()
    driver = ConnectionDriver(conn, transport, loop, PEER)  # type: ignore[arg-type]

    driver.flush()

    assert transport.sent == [(b"one", PEER), (b"two", PEER)]
    assert conn.send_nows == [100.0]
    assert loop.handles == []  # next_timeout() is None, so no timer is armed


def test_flush_arms_one_timer_and_cancels_the_old_one() -> None:
    loop = FakeLoop(now=100.0)
    conn = FakeConnection(timeout=110.0)
    driver = ConnectionDriver(conn, FakeTransport(), loop, PEER)  # type: ignore[arg-type]

    driver.flush()
    assert len(loop.handles) == 1
    first = loop.handles[0]
    assert first.when == 110.0

    conn.timeout = 115.0
    driver.flush()
    assert len(loop.handles) == 2
    assert first.cancelled is True
    assert loop.cancelled == [first]
    assert loop.handles[1].when == 115.0


def test_flush_cancels_the_timer_when_no_timeout_is_left() -> None:
    loop = FakeLoop(now=100.0)
    conn = FakeConnection(timeout=110.0)
    driver = ConnectionDriver(conn, FakeTransport(), loop, PEER)  # type: ignore[arg-type]
    driver.flush()
    first = loop.handles[0]

    conn.timeout = None
    driver.flush()

    assert first.cancelled is True
    assert len(loop.handles) == 1


def test_on_datagram_uses_loop_time_then_flushes_the_reply() -> None:
    loop = FakeLoop(now=42.0)
    conn = FakeConnection([b"reply"], timeout=50.0)
    transport = FakeTransport()
    driver = ConnectionDriver(conn, transport, loop)  # type: ignore[arg-type]

    driver.on_datagram(b"hello", PEER)

    assert conn.received == [(b"hello", 42.0)]
    assert transport.sent == [(b"reply", PEER)]
    assert loop.handles[0].when == 50.0


def test_timer_callback_handles_timeout_then_flushes() -> None:
    loop = FakeLoop(now=100.0)
    conn = FakeConnection(timeout=110.0)
    transport = FakeTransport()
    driver = ConnectionDriver(conn, transport, loop, PEER)  # type: ignore[arg-type]
    driver.flush()

    conn.datagrams = [b"probe"]
    conn.timeout = 120.0
    loop._now = 110.0
    loop.handles[0].callback()

    assert conn.timeouts == [110.0]
    assert transport.sent == [(b"probe", PEER)]
    # The timer fired and a fresh one was armed for the next deadline.
    assert len(loop.handles) == 2
    assert loop.handles[1].when == 120.0
