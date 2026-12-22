"""Deep async UDP I/O shell over sans-I/O ``Connection`` (owner D)."""
from __future__ import annotations

import asyncio
import random
import socket
from collections.abc import Callable
from functools import partial
from typing import Protocol, cast

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, Event, HandshakeDone
from quiclite.wire.errors import DecodeError
from quiclite.wire.header import FLAG_HANDSHAKE, decode_packet


class DatagramTransportLike(Protocol):
    """Minimal UDP transport seam (real ``asyncio.DatagramTransport`` or test fake)."""

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        """Send one UDP datagram to ``addr``."""
        ...


class _ClientProtocol(asyncio.DatagramProtocol):
    """Forward every received datagram on a client socket to its ``QuicConnection``."""

    def __init__(self) -> None:
        self.connection: QuicConnection | None = None

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Deliver an incoming UDP datagram to the attached connection."""
        if self.connection is not None:
            self.connection.on_datagram(data, addr)


class _ServerProtocol(asyncio.DatagramProtocol):
    """UDP protocol forwarding datagrams into ``QuicServer``."""

    def __init__(self, server: QuicServer) -> None:
        self._server = server

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Route an incoming datagram into the owning server."""
        self._server._on_datagram(data, addr)


class QuicConnection:
    """Application-facing async UDP connection owning one sans-I/O ``Connection`` and timer.

    All timestamps come from ``loop.time()`` so ``loop.call_at`` deadlines and
    ``Connection`` timestamps share one monotonic clock.
    """

    def __init__(
        self,
        conn: Connection,
        transport: DatagramTransportLike,
        loop: asyncio.AbstractEventLoop,
        peer_addr: tuple[str, int] | None = None,
        *,
        owns_transport: bool = False,
        on_close: Callable[[QuicConnection], None] | None = None,
    ) -> None:
        self.conn = conn
        self.transport = transport
        self.loop = loop
        self.peer_addr = peer_addr
        self._owns_transport = owns_transport
        self._on_close = on_close
        self._event_queue: asyncio.Queue[Event] = asyncio.Queue()
        self._closed = False
        self._close_notified = False
        self._final_closed: Closed | None = None
        self._timer: asyncio.TimerHandle | None = None

    @property
    def closed(self) -> bool:
        """True once the connection has closed (locally, by peer, or by idle timeout)."""
        return self._closed

    def _notify_close(self) -> None:
        if self._on_close is not None and not self._close_notified and self._closed:
            self._close_notified = True
            self._on_close(self)

    def _collect_events(self) -> None:
        while (event := self.conn.next_event()) is not None:
            if isinstance(event, Closed):
                self._closed = True
            self._event_queue.put_nowait(event)
        self._notify_close()

    def on_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        """Feed one received datagram to ``Connection`` and flush outgoing packets."""
        stats = getattr(self.conn, "stats", None)
        before = stats.get("packets_received", 0) if isinstance(stats, dict) else None
        if self.peer_addr is None:
            self.peer_addr = addr
        self.conn.receive_datagram(data, self.loop.time())
        if before is None or (
            isinstance(stats, dict) and stats.get("packets_received", 0) > before
        ):
            self.peer_addr = addr
        self.flush()

    def flush(self) -> None:
        """Drain events, transmit pending datagrams, and re-arm the loop timer."""
        self._collect_events()
        now = self.loop.time()
        datagrams = self.conn.datagrams_to_send(now)
        if datagrams:
            if self.peer_addr is None:
                raise RuntimeError("cannot send before a peer address is known")
            for datagram in datagrams:
                self.transport.sendto(datagram, self.peer_addr)
        self._arm_timer()

    def cancel(self) -> None:
        """Cancel the armed timer handle, if any."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _arm_timer(self) -> None:
        self.cancel()
        deadline = self.conn.next_timeout()
        if deadline is None:
            return
        now = self.loop.time()
        delay = max(0.0, deadline - now)
        self._timer = self.loop.call_at(now + delay, self._on_timer)

    def _on_timer(self) -> None:
        self._timer = None
        self.conn.handle_timeout(self.loop.time())
        self.flush()

    def open_stream(self) -> int:
        """Open and return a new bidirectional stream id."""
        return self.conn.open_stream()

    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        """Queue stream data and flush outgoing datagrams."""
        self.conn.send(stream_id, data, fin)
        self.flush()

    async def recv_event(self) -> Event:
        """Return the next connection event, or the final ``Closed`` once drained."""
        if self._final_closed is not None and self._event_queue.empty():
            return self._final_closed
        event = await self._event_queue.get()
        if isinstance(event, Closed):
            self._final_closed = event
        return event

    async def close(self, error_code: int = 0, reason: str = "") -> None:
        """Send CONNECTION_CLOSE, emit a local Closed event, and release resources."""
        if self._closed:
            return
        self.conn.close(error_code, reason)
        self.flush()
        if not self._closed:
            self._closed = True
            self._event_queue.put_nowait(Closed(error_code, reason))
            self._notify_close()
        self.cancel()
        if self._owns_transport:
            transport = cast(asyncio.DatagramTransport, self.transport)
            self.loop.call_soon(transport.close)


class QuicServer:
    """A UDP server that demultiplexes incoming datagrams by CID into ``QuicConnection``s."""

    def __init__(
        self,
        transport: asyncio.DatagramTransport,
        loop: asyncio.AbstractEventLoop,
        addr: tuple[str, int],
        config: Config | None = None,
        *,
        max_connections: int = 1024,
    ) -> None:
        self.transport = transport
        self.loop = loop
        self.addr = addr
        self.config = Config() if config is None else config
        self.max_connections = max_connections
        self.connections: dict[bytes, QuicConnection] = {}
        self._new_connections: asyncio.Queue[QuicConnection | None] = asyncio.Queue()
        self._closed = False

    def _on_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
        """Demultiplex one UDP datagram by connection id, validating new handshakes."""
        if self._closed:
            return
        try:
            header, _ = decode_packet(data)
        except DecodeError:
            return

        connection = self.connections.get(header.cid)
        if connection is None:
            if header.flags != FLAG_HANDSHAKE or len(self.connections) >= self.max_connections:
                return
            now = self.loop.time()
            conn = Connection(False, self.config, random.SystemRandom(), now)
            conn.receive_datagram(data, now)
            if conn.closed or conn.stats["packets_received"] == 0:
                return
            if self.config.encrypt and conn.handshake.keys is None:
                return
            connection = QuicConnection(
                conn,
                self.transport,
                self.loop,
                peer_addr=addr,
                owns_transport=False,
                on_close=partial(self._drop_connection, header.cid),
            )
            self.connections[header.cid] = connection
            self._new_connections.put_nowait(connection)
            connection.flush()
            if connection.closed and self.connections.get(header.cid) is connection:
                self._drop_connection(header.cid)
            return

        connection.on_datagram(data, addr)
        if connection.closed and self.connections.get(header.cid) is connection:
            self._drop_connection(header.cid)

    def _drop_connection(self, cid: bytes, _conn: QuicConnection | None = None) -> None:
        connection = self.connections.pop(cid, None)
        if connection is not None:
            connection.cancel()

    async def accept(self) -> QuicConnection:
        """Wait for and return the next incoming ``QuicConnection``."""
        if self._closed and self._new_connections.empty():
            raise ConnectionError("server closed")
        connection = await self._new_connections.get()
        if connection is None:
            raise ConnectionError("server closed")
        return connection

    async def close(self) -> None:
        """Close all live connections, unblock pending accept(), and close the socket."""
        if self._closed:
            return
        self._closed = True
        for connection in list(self.connections.values()):
            await connection.close()
        self.connections.clear()
        self._new_connections.put_nowait(None)
        self.transport.close()


async def connect(addr: tuple[str, int], config: Config | None = None) -> QuicConnection:
    """Open a client connection and return once the handshake completes."""
    loop = asyncio.get_running_loop()
    cfg = Config() if config is None else config
    conn = Connection(True, cfg, random.SystemRandom(), loop.time())
    protocol = _ClientProtocol()
    family = socket.AF_INET6 if ":" in addr[0] else socket.AF_INET
    transport, _ = await loop.create_datagram_endpoint(
        lambda: protocol, remote_addr=addr, family=family
    )
    peer_addr = cast(tuple[str, int], transport.get_extra_info("peername") or addr)
    connection = QuicConnection(
        conn, transport, loop, peer_addr=peer_addr, owns_transport=True
    )
    protocol.connection = connection
    try:
        connection.flush()  # send the ClientHello
        while True:
            event = await connection.recv_event()
            if isinstance(event, HandshakeDone):
                return connection
            if isinstance(event, Closed):
                raise ConnectionError(f"connection closed during handshake: {event.reason}")
    except BaseException:
        connection.cancel()
        transport.close()
        raise


async def serve(addr: tuple[str, int], config: Config | None = None) -> QuicServer:
    """Bind a UDP socket and return a server that can ``accept`` connections."""
    loop = asyncio.get_running_loop()
    server_holder: list[QuicServer] = []

    class _BoundProtocol(asyncio.DatagramProtocol):
        def datagram_received(self, data: bytes, peer: tuple[str, int]) -> None:
            if server_holder:
                server_holder[0]._on_datagram(data, peer)

    transport, _ = await loop.create_datagram_endpoint(lambda: _BoundProtocol(), local_addr=addr)
    sockname = transport.get_extra_info("sockname")
    server = QuicServer(transport, loop, (sockname[0], sockname[1]), config)
    server_holder.append(server)
    return server
