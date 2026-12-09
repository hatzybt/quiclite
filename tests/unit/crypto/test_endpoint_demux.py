"""Tests for server-side connection id demux (owner D, task D-W3-02)."""
from __future__ import annotations

import asyncio
import random
from collections.abc import Callable

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, Event, HandshakeDone, StreamData
from quiclite.io.endpoint import ConnectionDriver, ServerEndpoint
from quiclite.wire.header import FLAG_ONE_RTT, Header, encode_packet

HOST = "127.0.0.1"


class _ClientProtocol(asyncio.DatagramProtocol):
    """Collects datagrams; the harness feeds them to the sans-I/O Connection."""

    def __init__(self) -> None:
        self.incoming: list[bytes] = []
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.incoming.append(data)


class ClientHarness:
    """A real UDP transport plus a hand-written pump for one client Connection."""

    def __init__(self, seed: int) -> None:
        self.loop = asyncio.get_running_loop()
        self.conn = Connection(True, Config(), random.Random(seed), self.loop.time())
        self.protocol = _ClientProtocol()
        self.transport: asyncio.DatagramTransport | None = None
        self.events: list[Event] = []

    async def start(self, addr: tuple[str, int]) -> None:
        transport, _ = await self.loop.create_datagram_endpoint(
            lambda: self.protocol, remote_addr=addr
        )
        self.transport = transport
        assert self.protocol.transport is not None

    def _drain_events(self) -> None:
        while (event := self.conn.next_event()) is not None:
            self.events.append(event)

    async def pump(self, predicate: Callable[[ClientHarness], bool], timeout: float = 5.0) -> None:
        assert self.transport is not None
        deadline = self.loop.time() + timeout
        while True:
            for datagram in self.conn.datagrams_to_send(self.loop.time()):
                self.transport.sendto(datagram)
            while self.protocol.incoming:
                self.conn.receive_datagram(self.protocol.incoming.pop(0), self.loop.time())
            self._drain_events()
            if predicate(self):
                return
            if self.loop.time() > deadline:
                raise AssertionError(f"timeout; events={self.events}")
            await asyncio.sleep(0.005)

    def close(self) -> None:
        if self.transport is not None:
            self.transport.close()


def _handshake_done(harness: ClientHarness) -> bool:
    return any(isinstance(event, HandshakeDone) for event in harness.events)


def _server_got_stream(endpoint: ServerEndpoint, harness: ClientHarness) -> bool:
    driver = endpoint.drivers.get(harness.conn.cid)
    if driver is None:
        return False
    return any(isinstance(event, StreamData) for event in driver.events)


async def _demux_round_trip() -> None:
    loop = asyncio.get_running_loop()
    endpoint = ServerEndpoint()
    server_transport, _ = await loop.create_datagram_endpoint(
        lambda: endpoint, local_addr=(HOST, 0)
    )
    sockname = server_transport.get_extra_info("sockname")
    server_addr = (sockname[0], sockname[1])
    first, second = ClientHarness(seed=1), ClientHarness(seed=2)
    try:
        await first.start(server_addr)
        await second.start(server_addr)
        await first.pump(_handshake_done)
        await second.pump(_handshake_done)

        # Two clients -> two independent drivers keyed by the client-chosen cids.
        assert len(endpoint.drivers) == 2
        assert set(endpoint.drivers) == {first.conn.cid, second.conn.cid}
        assert first.conn.cid != second.conn.cid
        for client in (first, second):
            driver = endpoint.drivers[client.conn.cid]
            assert isinstance(driver, ConnectionDriver)
            assert driver.conn.cid == client.conn.cid
            # The driver replies to the client's own UDP port, not the server port.
            assert driver.peer_addr is not None
            assert driver.peer_addr != server_addr

        # Data proves that each driver feeds its own connection.
        for client in (first, second):
            stream_id = client.conn.open_stream()
            client.conn.send(stream_id, b"hi", fin=True)
            await client.pump(lambda harness: _server_got_stream(endpoint, harness))

        for client in (first, second):
            events = endpoint.drivers[client.conn.cid].events
            stream_events = [event for event in events if isinstance(event, StreamData)]
            assert stream_events == [StreamData(0, b"hi", True)]
    finally:
        first.close()
        second.close()
        server_transport.close()


def test_two_clients_are_demultiplexed_by_connection_id() -> None:
    asyncio.run(_demux_round_trip())


async def _garbage_is_ignored() -> None:
    loop = asyncio.get_running_loop()
    endpoint = ServerEndpoint()
    server_transport, _ = await loop.create_datagram_endpoint(
        lambda: endpoint, local_addr=(HOST, 0)
    )
    sockname = server_transport.get_extra_info("sockname")
    server_addr = (sockname[0], sockname[1])
    sender, _ = await loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, remote_addr=server_addr
    )
    try:
        sender.sendto(b"not a quic-lite packet")
        # A valid header for an unknown cid, but ONE_RTT cannot open a connection.
        sender.sendto(encode_packet(Header(FLAG_ONE_RTT, b"\xaa" * 8, 0), b""))
        await asyncio.sleep(0.1)
        assert endpoint.drivers == {}
    finally:
        sender.close()
        server_transport.close()


def test_garbage_and_unknown_one_rtt_create_no_driver() -> None:
    asyncio.run(_garbage_is_ignored())
