"""UDP endpoint wrapper (owner D)."""
from __future__ import annotations

import asyncio
from typing import Protocol


class DatagramTransportLike(Protocol):
    """The one transport method the driver needs (real or fake)."""

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None: ...


class ConnectionLike(Protocol):
    """The sans-I/O surface used by the driver (spec 02, core/connection.py)."""

    def receive_datagram(self, data: bytes, now: float) -> None: ...
    def datagrams_to_send(self, now: float) -> list[bytes]: ...
    def next_timeout(self) -> float | None: ...
    def handle_timeout(self, now: float) -> None: ...


class ConnectionDriver:
    """Drive ONE ``Connection`` from a UDP transport and one event-loop timer.

    All times come from ``loop.time()`` so that ``loop.call_at`` deadlines and
    the ``now`` values passed to ``Connection`` share one clock. A datagram may
    arrive from any address; the driver remembers the last sender as its peer.
    """

    def __init__(
        self,
        conn: ConnectionLike,
        transport: DatagramTransportLike,
        loop: asyncio.AbstractEventLoop,
        peer_addr: tuple[str, int] | None = None,
    ) -> None:
        self.conn = conn
        self.transport = transport
        self.loop = loop
        self.peer_addr = peer_addr
        self._timer: asyncio.TimerHandle | None = None

    def _now(self) -> float:
        return self.loop.time()

    def on_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        """Feed one received datagram to the connection, then send what it produced."""
        self.peer_addr = addr
        self.conn.receive_datagram(data, self._now())
        self.flush()

    def flush(self) -> None:
        """Send every pending datagram, then replace the timer with the next deadline."""
        now = self._now()
        datagrams = self.conn.datagrams_to_send(now)
        if datagrams:
            if self.peer_addr is None:
                raise RuntimeError("cannot send before a peer address is known")
            for datagram in datagrams:
                self.transport.sendto(datagram, self.peer_addr)
        self._arm_timer()

    def cancel(self) -> None:
        """Cancel the pending timer (used when the driver is removed)."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm_timer(self) -> None:
        self.cancel()
        deadline = self.conn.next_timeout()
        if deadline is None:
            return
        self._timer = self.loop.call_at(deadline, self._on_timer)

    def _on_timer(self) -> None:
        self._timer = None
        self.conn.handle_timeout(self._now())
        self.flush()
