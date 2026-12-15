"""Minimal asyncio UDP echo proof of concept (owner D)."""
from __future__ import annotations

import asyncio
from typing import cast


class EchoProtocol(asyncio.DatagramProtocol):
    """Sends every datagram straight back to whoever sent it."""

    def __init__(self) -> None:
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        """Store the bound UDP transport."""
        self.transport = cast(asyncio.DatagramTransport, transport)

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Echo every received datagram back to its sender."""
        if self.transport is None:
            return
        self.transport.sendto(data, addr)


class _EchoClientProtocol(asyncio.DatagramProtocol):
    """Resolves a future with the first datagram received from the echo server."""

    def __init__(self, received: asyncio.Future[bytes]) -> None:
        self._received = received

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Resolve the waiting future with the first reply datagram."""
        if not self._received.done():
            self._received.set_result(data)


async def run_echo_server(host: str, port: int) -> asyncio.DatagramTransport:
    """Start a UDP echo server; port 0 lets the OS pick a free port."""
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(EchoProtocol, local_addr=(host, port))
    return transport


async def echo_once(addr: tuple[str, int], payload: bytes, timeout: float = 2.0) -> bytes:
    """Connect a temporary UDP socket to `addr`, send `payload`, return the echoed bytes."""
    loop = asyncio.get_running_loop()
    received: asyncio.Future[bytes] = loop.create_future()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: _EchoClientProtocol(received), remote_addr=addr
    )
    try:
        transport.sendto(payload)
        return await asyncio.wait_for(received, timeout)
    finally:
        transport.close()
