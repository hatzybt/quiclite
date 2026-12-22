"""Lossy UDP proxy for experiments."""
from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from typing import cast

from tools.sim.link import Filter

Capture = tuple[str, float, bytes]  # (direction, time, datagram)
DatagramObserver = Callable[[str, bytes, float], bool]

HOST = "127.0.0.1"


class _ProxyProtocol(asyncio.DatagramProtocol):
    def __init__(self, proxy: LossyProxy) -> None:
        self.proxy = proxy

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.proxy.transport = cast(asyncio.DatagramTransport, transport)

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.proxy.handle_datagram(data, addr)


class LossyProxy:
    """Forward datagrams between one client and one upstream server.

    ``loss`` is a probability in [0, 1]; a seeded ``random.Random`` decides which
    datagrams are dropped. ``delay`` holds each datagram for that many seconds.
    ``capture`` collects ``(direction, time, bytes)`` for every datagram that is
    forwarded (direction is ``"c2s"`` or ``"s2c"``). ``filter``, when given, sees
    ``(data, now)`` and returns replacement bytes or ``None`` to drop the datagram,
    exactly like ``tools.sim.link.SimLink``.
    """

    def __init__(
        self,
        upstream: tuple[str, int],
        loss: float = 0.0,
        delay: float = 0.0,
        seed: int = 0,
        filter: Filter | None = None,  # noqa: A002 - name required by the task
        *,
        on_datagram: DatagramObserver | None = None,
    ) -> None:
        self.upstream = upstream
        self.loss = loss
        self.delay = delay
        self.rng = random.Random(seed)
        self.filter = filter
        self.on_datagram = on_datagram
        self.capture: list[Capture] = []
        self.client_addr: tuple[str, int] | None = None
        self.transport: asyncio.DatagramTransport | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._delayed: set[asyncio.TimerHandle] = set()

    async def start(self) -> tuple[str, int]:
        """Bind 127.0.0.1:0 and return the proxy address clients should use."""
        self._loop = asyncio.get_running_loop()
        transport, _ = await self._loop.create_datagram_endpoint(
            lambda: _ProxyProtocol(self), local_addr=(HOST, 0)
        )
        self.transport = cast(asyncio.DatagramTransport, transport)
        sockname = self.transport.get_extra_info("sockname")
        return (sockname[0], sockname[1])

    async def close(self) -> None:
        for handle in list(self._delayed):
            handle.cancel()
        self._delayed.clear()
        if self.transport is not None:
            self.transport.close()
            self.transport = None

    def handle_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        if self._loop is None or self.transport is None:
            return
        now = self._loop.time()
        if addr == self.upstream:
            direction = "s2c"
            destination = self.client_addr
        else:
            direction = "c2s"
            if self.client_addr is None:
                self.client_addr = addr  # learn the client from its first datagram
            destination = self.upstream
        if destination is None:
            return

        if self.on_datagram is not None and not self.on_datagram(direction, data, now):
            return

        if self.filter is not None:
            filtered = self.filter(data, now)
            if filtered is None:
                return
            data = filtered

        if self.rng.random() < self.loss:
            return

        self.capture.append((direction, now, data))
        if self.delay > 0:
            self._schedule(data, destination)
        else:
            self.transport.sendto(data, destination)

    def _schedule(self, data: bytes, destination: tuple[str, int]) -> None:
        assert self._loop is not None
        handle: asyncio.TimerHandle

        def fire() -> None:
            self._delayed.discard(handle)
            if self.transport is not None:
                self.transport.sendto(data, destination)

        handle = self._loop.call_later(self.delay, fire)
        self._delayed.add(handle)


__all__ = ["LossyProxy"]
