"""UDP endpoint wrapper (owner D)."""
from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from functools import partial
from typing import Protocol, cast

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, Event
from quiclite.wire.errors import DecodeError
from quiclite.wire.header import FLAG_HANDSHAKE, decode_packet


class DatagramTransportLike(Protocol):
    """The one transport method the driver needs (real or fake)."""

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        """Send one UDP datagram to ``addr``."""
        ...


class ConnectionLike(Protocol):
    """The sans-I/O surface used by the driver (spec 02, core/connection.py)."""

    def receive_datagram(self, data: bytes, now: float) -> None:
        """Feed one received UDP datagram at timestamp ``now``."""
        ...

    def datagrams_to_send(self, now: float) -> list[bytes]:
        """Build outgoing UDP datagrams ready to send at ``now``."""
        ...

    def next_timeout(self) -> float | None:
        """Return the next timer deadline, or None."""
        ...

    def handle_timeout(self, now: float) -> None:
        """Process timer expirations due at ``now``."""
        ...

    def next_event(self) -> Event | None:
        """Pop the next application event, or None."""
        ...


class ConnectionDriver:
    """Drive ONE ``Connection`` from a UDP transport and one event-loop timer.

    All times come from ``loop.time()`` so that ``loop.call_at`` deadlines and
    the ``now`` values passed to ``Connection`` share one clock. A datagram may
    arrive from any address; the driver updates its peer address only after a
    datagram is accepted by the connection.
    """

    def __init__(
        self,
        conn: ConnectionLike,
        transport: DatagramTransportLike,
        loop: asyncio.AbstractEventLoop,
        peer_addr: tuple[str, int] | None = None,
        on_close: Callable[[ConnectionDriver], None] | None = None,
        *,
        record_events: bool = True,
    ) -> None:
        self.conn = conn
        self.transport = transport
        self.loop = loop
        self.peer_addr = peer_addr
        self.events: list[Event] = []
        self.event_queue: asyncio.Queue[Event] = asyncio.Queue()
        self._record_events = record_events
        self._closed = False
        self._on_close = on_close
        self._close_notified = False
        self._timer: asyncio.TimerHandle | None = None

    def _now(self) -> float:
        return self.loop.time()

    @property
    def closed(self) -> bool:
        """True once a ``Closed`` event has left the connection."""
        return self._closed

    def _collect_events(self) -> None:
        # A real Connection always has next_event(); tiny test doubles may not.
        next_event = getattr(self.conn, "next_event", None)
        if next_event is not None:
            while (event := next_event()) is not None:
                if isinstance(event, Closed):
                    self._closed = True
                if self._record_events:
                    self.events.append(event)
                self.event_queue.put_nowait(event)
        self._notify_close()

    def _notify_close(self) -> None:
        if self._on_close is not None and not self._close_notified and self._closed:
            self._close_notified = True
            self._on_close(self)

    def queue_local_close(self, error_code: int, reason: str) -> None:
        """Queue the app's own final ``Closed`` after a locally initiated close."""
        event = Closed(error_code, reason)
        self._closed = True
        if self._record_events:
            self.events.append(event)
        self.event_queue.put_nowait(event)
        self._notify_close()

    def on_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        """Feed one received datagram to the connection, then send what it produced."""
        stats = getattr(self.conn, "stats", None)
        before = stats.get("packets_received", 0) if isinstance(stats, dict) else None
        if self.peer_addr is None:
            self.peer_addr = addr
        self.conn.receive_datagram(data, self._now())
        if before is None or (
            isinstance(stats, dict) and stats.get("packets_received", 0) > before
        ):
            self.peer_addr = addr
        self.flush()

    def flush(self) -> None:
        """Send every pending datagram, then replace the timer with the next deadline."""
        self._collect_events()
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
        # A deadline that has already passed must fire now. Scheduling the past
        # time as-is would leave a handle whose delay is negative: newer loops
        # fire it at once while older ones raise ValueError, and the drift stays
        # invisible. Clamping keeps every deadline on the loop.time() clock.
        now = self._now()
        delay = deadline - now
        if delay < 0.0:
            delay = 0.0
        self._timer = self.loop.call_at(now + delay, self._on_timer)

    def _on_timer(self) -> None:
        self._timer = None
        self.conn.handle_timeout(self._now())
        self.flush()


class ServerEndpoint(asyncio.DatagramProtocol):
    """Demultiplex datagrams to one ``ConnectionDriver`` per connection id."""

    def __init__(
        self,
        config: Config | None = None,
        *,
        max_connections: int = 1024,
        record_events: bool = True,
    ) -> None:
        self.config = Config() if config is None else config
        self.max_connections = max_connections
        self._record_events = record_events
        self.drivers: dict[bytes, ConnectionDriver] = {}
        self.new_connections: asyncio.Queue[ConnectionDriver | None] = asyncio.Queue()
        self.transport: asyncio.DatagramTransport | None = None
        self.loop: asyncio.AbstractEventLoop | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        """Store the bound UDP transport and event loop."""
        self.transport = cast(asyncio.DatagramTransport, transport)
        self.loop = asyncio.get_running_loop()

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Route one UDP datagram by connection id, validating new handshakes before storing."""
        # The header is the only thing we decode here; the driver does the rest.
        try:
            header, _ = decode_packet(data)
        except DecodeError:
            return
        if self.transport is None or self.loop is None:
            return

        driver = self.drivers.get(header.cid)
        if driver is None:
            # A new connection may only start with a valid ClientHello HANDSHAKE packet.
            if header.flags != FLAG_HANDSHAKE or len(self.drivers) >= self.max_connections:
                return
            now = self.loop.time()
            conn = Connection(False, self.config, random.SystemRandom(), now)
            conn.receive_datagram(data, now)
            if conn.closed or conn.stats["packets_received"] == 0:
                return
            if self.config.encrypt and conn.handshake.keys is None:
                return
            driver = ConnectionDriver(
                conn,
                self.transport,
                self.loop,
                peer_addr=addr,
                on_close=partial(self._drop_driver, header.cid),
                record_events=self._record_events,
            )
            self.drivers[header.cid] = driver
            self.new_connections.put_nowait(driver)
            driver.flush()
            if driver.closed and self.drivers.get(header.cid) is driver:
                self._drop_driver(header.cid)
            return

        driver.on_datagram(data, addr)
        if driver.closed and self.drivers.get(header.cid) is driver:
            self._drop_driver(header.cid)

    def _drop_driver(self, cid: bytes, _driver: ConnectionDriver | None = None) -> None:
        driver = self.drivers.pop(cid, None)
        if driver is not None:
            driver.cancel()
