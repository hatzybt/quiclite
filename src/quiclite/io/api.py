"""Public asyncio API (owner D)."""
from __future__ import annotations

import asyncio
import random
from typing import cast

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, Event, HandshakeDone
from quiclite.io.endpoint import ConnectionDriver, ServerEndpoint


class _ClientProtocol(asyncio.DatagramProtocol):
    """Forward every received datagram to the connection driver."""

    def __init__(self) -> None:
        self.driver: ConnectionDriver | None = None

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if self.driver is not None:
            self.driver.on_datagram(data, addr)


class QuicConnection:
    """Application view of one QUIC-lite connection (one driver)."""

    def __init__(self, driver: ConnectionDriver, owns_transport: bool) -> None:
        self.driver = driver
        self._owns_transport = owns_transport
        self._closed = False

    def open_stream(self) -> int:
        return self.driver.conn.open_stream()

    def send(self, stream_id: int, data: bytes, fin: bool = False) -> None:
        self.driver.conn.send(stream_id, data, fin)
        self.driver.flush()

    async def recv_event(self) -> Event:
        return await self.driver.event_queue.get()

    async def close(self, error_code: int = 0, reason: str = "") -> None:
        if self._closed:
            return
        self._closed = True
        self.driver.conn.close(error_code, reason)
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
        self._connections: list[QuicConnection] = []
        self._closed = False

    async def accept(self) -> QuicConnection:
        driver = await self.endpoint.new_connections.get()
        connection = QuicConnection(driver, owns_transport=False)
        self._connections.append(connection)
        return connection

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for connection in self._connections:
            await connection.close()
        for driver in list(self.endpoint.drivers.values()):
            driver.cancel()
        self.transport.close()


async def connect(addr: tuple[str, int], config: Config | None = None) -> QuicConnection:
    """Open a client connection and return once the handshake completes."""
    loop = asyncio.get_running_loop()
    cfg = Config() if config is None else config
    conn = Connection(True, cfg, random.SystemRandom(), loop.time())
    protocol = _ClientProtocol()
    transport, _ = await loop.create_datagram_endpoint(lambda: protocol, remote_addr=addr)
    driver = ConnectionDriver(conn, transport, loop, peer_addr=addr)
    protocol.driver = driver
    connection = QuicConnection(driver, owns_transport=True)
    driver.flush()  # send the ClientHello

    while True:
        event = await connection.recv_event()
        if isinstance(event, HandshakeDone):
            return connection
        if isinstance(event, Closed):
            raise ConnectionError(f"connection closed during handshake: {event.reason}")


async def serve(addr: tuple[str, int], config: Config | None = None) -> QuicServer:
    """Bind a UDP socket and return a server that can ``accept`` connections."""
    loop = asyncio.get_running_loop()
    endpoint = ServerEndpoint(config)
    transport, _ = await loop.create_datagram_endpoint(lambda: endpoint, local_addr=addr)
    sockname = transport.get_extra_info("sockname")
    return QuicServer(transport, endpoint, (sockname[0], sockname[1]))
