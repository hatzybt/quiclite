"""Resource cleanup and timer clamping for the asyncio layer (owner D, task D-W5-02).

Two promises are checked here:

1. Twenty connect/close cycles leak nothing: no ``ResourceWarning`` (so no UDP
   socket is left open), no asyncio task is left running, and the number of
   armed loop timers never grows.
2. A deadline that already passed is clamped to "now", so the timer fires at
   once instead of being scheduled into the past.
"""
from __future__ import annotations

import asyncio
import gc
import warnings
from collections.abc import Callable, Coroutine
from typing import Any

from quiclite.core.interfaces import Event
from quiclite.io.api import connect, serve
from quiclite.io.endpoint import ConnectionDriver

HOST = "127.0.0.1"
PEER = ("127.0.0.1", 4433)
CYCLES = 20


class _FakeTransport:
    def __init__(self) -> None:
        self.sent: list[tuple[bytes, tuple[str, int]]] = []

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        self.sent.append((data, addr))


class _FakeConn:
    """Minimal stand-in for a ``Connection``: canned timeout, no events."""

    def __init__(self, timeout: float | None = None) -> None:
        self.timeout = timeout
        self.timeout_nows: list[float] = []

    def receive_datagram(self, data: bytes, now: float) -> None:
        return None

    def datagrams_to_send(self, now: float) -> list[bytes]:
        return []

    def next_timeout(self) -> float | None:
        return self.timeout

    def handle_timeout(self, now: float) -> None:
        self.timeout_nows.append(now)

    def next_event(self) -> Event | None:
        return None


class _FakeTimerHandle:
    def __init__(self, when: float, callback: Callable[[], None]) -> None:
        self.when = when
        self.callback = callback
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True


class _FakeLoop:
    """A loop whose clock we control, so the clamp is checked exactly."""

    def __init__(self, now: float = 100.0) -> None:
        self.now = now
        self.handles: list[_FakeTimerHandle] = []

    def time(self) -> float:
        return self.now

    def call_at(self, when: float, callback: Callable[[], None]) -> _FakeTimerHandle:
        handle = _FakeTimerHandle(when, callback)
        self.handles.append(handle)
        return handle


class _LiveTimers:
    """Watch every timer the loop arms, so we can count the ones still alive."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.handles: list[asyncio.TimerHandle] = []
        self.whens: list[float] = []
        self.call_at_fn: Any = loop.call_at
        loop.call_at = self.call_at  # type: ignore[method-assign]

    def call_at(
        self,
        when: float,
        callback: Callable[..., None],
        *args: Any,
        **kwargs: Any,
    ) -> asyncio.TimerHandle:
        handle = self.call_at_fn(when, callback, *args, **kwargs)
        self.handles.append(handle)
        self.whens.append(when)
        return handle

    def live(self) -> list[asyncio.TimerHandle]:
        """Timers that are still armed: not cancelled and not yet fired."""
        return [h for h in self.handles if not h.cancelled() and h.when() is not None]


def _run(scenario: Callable[[], Coroutine[Any, Any, None]]) -> None:
    """Run one scenario on a private loop with ResourceWarning turned into an error."""
    loop = asyncio.new_event_loop()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            loop.run_until_complete(scenario())
            gc.collect()  # any unclosed UDP socket would raise ResourceWarning here
    finally:
        loop.close()


def test_twenty_connect_close_cycles_leave_nothing_behind() -> None:
    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        timers = _LiveTimers(loop)
        current = asyncio.current_task()
        alive: list[int] = []

        for _ in range(CYCLES):
            server = await serve((HOST, 0))
            client = await connect(server.addr)
            accepted = await server.accept()
            await client.close()
            await accepted.close()
            await server.close()
            await asyncio.sleep(0.01)  # let the transports and call_soon callbacks finish
            alive.append(len(timers.live()))

        assert alive[0] == 0, f"timers still armed after cycle 1: {alive[0]}"
        assert max(alive) == 0, f"timer handles grew across cycles: {alive}"
        assert asyncio.all_tasks() == {current}

    _run(scenario)


def test_past_deadline_is_clamped_to_now() -> None:
    loop = _FakeLoop(now=100.0)
    conn = _FakeConn(timeout=50.0)  # the deadline is 50 seconds gone
    driver = ConnectionDriver(conn, _FakeTransport(), loop, PEER)  # type: ignore[arg-type]

    driver.flush()

    assert len(loop.handles) == 1
    assert loop.handles[0].when == 100.0  # clamped to now, not 50.0


def test_future_deadline_is_not_moved() -> None:
    loop = _FakeLoop(now=100.0)
    conn = _FakeConn(timeout=110.0)
    driver = ConnectionDriver(conn, _FakeTransport(), loop, PEER)  # type: ignore[arg-type]

    driver.flush()

    assert loop.handles[0].when == 110.0


def test_past_deadline_fires_on_the_real_loop_at_once() -> None:
    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        conn = _FakeConn(timeout=loop.time() - 5.0)  # already overdue
        driver = ConnectionDriver(conn, _FakeTransport(), loop, PEER)  # type: ignore[arg-type]
        armed_after = loop.time()

        driver.flush()
        timer = driver._timer
        assert timer is not None
        assert timer.when() is not None
        assert timer.when() >= armed_after  # type: ignore[operator]

        await asyncio.sleep(0.01)
        assert conn.timeout_nows, "an overdue timer must fire without extra waiting"
        driver.cancel()

    _run(scenario)
