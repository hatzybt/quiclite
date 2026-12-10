"""Close edge cases in the public asyncio API (owner D, task D-W4-02)."""
from __future__ import annotations

import asyncio

from quiclite.core.interfaces import Closed
from quiclite.io.api import QuicConnection, QuicServer, connect, serve
from quiclite.wire.frames import CloseFrame, decode_frames
from quiclite.wire.header import FLAG_ONE_RTT, HEADER_LEN, decode_packet

HOST = "127.0.0.1"


class _TransportSpy:
    """Wrap the real UDP transport to record send/close order."""

    def __init__(self, transport: object) -> None:
        self.transport = transport
        self.sent: list[bytes] = []
        self.sent_before_close = -1
        self.closed = False

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        self.sent.append(data)
        self.transport.sendto(data, addr)  # type: ignore[attr-defined]

    def close(self) -> None:
        self.sent_before_close = len(self.sent)
        self.closed = True
        self.transport.close()  # type: ignore[attr-defined]


async def _wait_closed(connection: QuicConnection, timeout: float = 2.0) -> Closed:
    async def wait() -> Closed:
        while True:
            event = await connection.recv_event()
            if isinstance(event, Closed):
                return event

    return await asyncio.wait_for(wait(), timeout=timeout)


async def _connected_pair() -> tuple[QuicServer, QuicConnection, QuicConnection]:
    server = await asyncio.wait_for(serve((HOST, 0)), timeout=5)
    client = await asyncio.wait_for(connect(server.addr), timeout=5)
    accepted = await asyncio.wait_for(server.accept(), timeout=5)
    return server, client, accepted


async def _close_sends_close_before_transport() -> None:
    server, client, accepted = await _connected_pair()
    spy = _TransportSpy(client.driver.transport)
    client.driver.transport = spy  # type: ignore[assignment]
    try:
        await asyncio.wait_for(client.close(), timeout=5)
        await asyncio.sleep(0.01)  # let the call_soon(transport.close) run

        assert spy.closed is True
        assert spy.sent
        assert spy.sent_before_close == len(spy.sent)

        header, body = decode_packet(spy.sent[-1])
        assert header.flags == FLAG_ONE_RTT
        keys = accepted.driver.conn.handshake.keys
        assert keys is not None
        plaintext = keys.open(spy.sent[-1][:HEADER_LEN], header.pn, body)
        assert any(isinstance(frame, CloseFrame) for frame in decode_frames(plaintext))

        assert await _wait_closed(accepted) == Closed(0, "")
    finally:
        await asyncio.wait_for(server.close(), timeout=5)


def test_app_close_flushes_close_before_transport_close() -> None:
    asyncio.run(_close_sends_close_before_transport())


async def _server_drops_driver_after_closed() -> None:
    server, client, accepted = await _connected_pair()
    cid = client.driver.conn.cid
    driver = server.endpoint.drivers[cid]
    assert driver is accepted.driver
    try:
        await asyncio.wait_for(client.close(), timeout=5)

        for _ in range(100):
            if cid not in server.endpoint.drivers:
                break
            await asyncio.sleep(0.01)

        assert cid not in server.endpoint.drivers
        assert driver._timer is None
        assert await _wait_closed(accepted) == Closed(0, "")
    finally:
        await asyncio.wait_for(server.close(), timeout=5)


def test_server_drops_driver_and_timer_after_closed() -> None:
    asyncio.run(_server_drops_driver_after_closed())


async def _recv_event_after_close_returns_closed() -> None:
    server, client, _accepted = await _connected_pair()
    try:
        await asyncio.wait_for(client.close(), timeout=5)

        assert await _wait_closed(client) == Closed(0, "")

        # Closing twice is harmless and must not queue a second event.
        await asyncio.wait_for(client.close(), timeout=1)
    finally:
        await asyncio.wait_for(server.close(), timeout=5)


def test_recv_event_after_close_returns_a_final_closed() -> None:
    asyncio.run(_recv_event_after_close_returns_closed())


async def _closing_twice_is_harmless() -> None:
    server, client, _accepted = await _connected_pair()
    try:
        await asyncio.wait_for(client.close(), timeout=5)
        await asyncio.wait_for(client.close(), timeout=1)
        assert client._closed is True
    finally:
        await asyncio.wait_for(server.close(), timeout=5)


def test_closing_twice_is_harmless() -> None:
    asyncio.run(_closing_twice_is_harmless())
