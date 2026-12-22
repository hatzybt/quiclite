"""Public asyncio API (owner D)."""
from __future__ import annotations

import asyncio
import random
import socket
from typing import cast

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, Event, HandshakeDone
from quiclite.io.endpoint import ConnectionDriver, ServerEndpoint


class _ClientProtocol(asyncio.DatagramProtocol):
    """Forward every received datagram to the connection driver."""

    def __init__(self) -> None:
        self.driver: ConnectionDriver | None = None

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Deliver an incoming UDP datagram to the attached driver."""
        if self.driver is not None:
            self.driver.on_datagram(data, addr)


class QuicConnection:
    """Application view of one QUIC-lite connection (one driver)."""

    def __init__(self, driver: ConnectionDriver, owns_transport: bool) -> None:
        self.driver = driver
        self._owns_transport = owns_transport
        self._closed = False
        self._final_closed: Closed | None = None

    def open_stream(self) -> int:
        """Open and return a new bidirectional stream id."""
        return self.driver.conn.open_stream()  # type: ignore[attr-defined,no-any-return]

    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        """Queue stream data and flush outgoing datagrams."""
        self.driver.conn.send(stream_id, data, fin)  # type: ignore[attr-defined]
        self.driver.flush()

    async def recv_event(self) -> Event:
        """Return the next connection event, or the final ``Closed`` once drained."""
        if self._final_closed is not None and self.driver.event_queue.empty():
            return self._final_closed
        event = await self.driver.event_queue.get()
        if isinstance(event, Closed):
            self._final_closed = event
        return event

    async def close(self, error_code: int = 0, reason: str = "") -> None:
        """Send CONNECTION_CLOSE, emit a local Closed event, and release resources."""
        if self._closed:
            return
        self._closed = True
        self.driver.conn.close(error_code, reason)  # type: ignore[attr-defined]
        self.driver.flush()
        if not self.driver.closed:
            self.driver.queue_local_close(error_code, reason)
        if self._owns_transport:
            transport = cast(asyncio.DatagramTransport, self.driver.transport)
            self.driver.loop.call_soon(transport.close)


class QuicServer:
    """A UDP server that accepts one ``QuicConnection`` per client connection id."""

    def __init__(
        self,
        transport: asyncio.DatagramTransport,
        endpoint: ServerEndpoint,
        addr: tuple[str, int],
    ) -> None:
        self.transport = transport
        self.endpoint = endpoint
        self.addr = addr
        self._connections: set[QuicConnection] = set()
        self._closed = False

    async def accept(self) -> QuicConnection:
        """Wait for and return the next incoming ``QuicConnection``."""
        if self._closed and self.endpoint.new_connections.empty():
            raise ConnectionError("server closed")
        driver = await self.endpoint.new_connections.get()
        if driver is None:
            raise ConnectionError("server closed")
        connection = QuicConnection(driver, owns_transport=False)
        if not driver.closed:
            self._connections.add(connection)
            prev_on_close = driver._on_close

            def _cleanup(drv: ConnectionDriver) -> None:
                self._connections.discard(connection)
                if prev_on_close is not None:
                    prev_on_close(drv)

            driver._on_close = _cleanup
        return connection

    async def close(self) -> None:
        """Close all accepted connections, cancel pending drivers, and close the socket."""
        if self._closed:
            return
        self._closed = True
        for connection in list(self._connections):
            await connection.close()
        self._connections.clear()
        for driver in list(self.endpoint.drivers.values()):
            driver.cancel()
        self.endpoint.drivers.clear()
        self.endpoint.new_connections.put_nowait(None)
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
    driver = ConnectionDriver(conn, transport, loop, peer_addr=peer_addr, record_events=False)
    protocol.driver = driver
    connection = QuicConnection(driver, owns_transport=True)
    try:
        driver.flush()  # send the ClientHello
        while True:
            event = await connection.recv_event()
            if isinstance(event, HandshakeDone):
                return connection
            if isinstance(event, Closed):
                raise ConnectionError(f"connection closed during handshake: {event.reason}")
    except BaseException:
        driver.cancel()
        transport.close()
        raise


async def serve(addr: tuple[str, int], config: Config | None = None) -> QuicServer:
    """Bind a UDP socket and return a server that can ``accept`` connections."""
    loop = asyncio.get_running_loop()
    endpoint = ServerEndpoint(config, record_events=False)
    transport, _ = await loop.create_datagram_endpoint(lambda: endpoint, local_addr=addr)
    sockname = transport.get_extra_info("sockname")
    return QuicServer(transport, endpoint, (sockname[0], sockname[1]))
