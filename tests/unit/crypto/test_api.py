"""Tests for the public async API (owner D, task D-W3-03)."""
from __future__ import annotations

import asyncio
from typing import TypeVar

from quiclite.core.interfaces import Closed, Event, StreamData
from quiclite.io.api import QuicConnection, connect, serve

HOST = "127.0.0.1"
T = TypeVar("T", bound=Event)


async def _wait_event(connection: QuicConnection, event_type: type[T]) -> T:
    """Return the next event of ``event_type``, ignoring other event kinds."""

    async def loop() -> T:
        while True:
            event = await connection.recv_event()
            if isinstance(event, event_type):
                return event

    return await asyncio.wait_for(loop(), timeout=5)


async def _api_round_trip() -> None:
    server = await asyncio.wait_for(serve((HOST, 0)), timeout=5)
    client = await asyncio.wait_for(connect(server.addr), timeout=5)
    try:
        accepted = await asyncio.wait_for(server.accept(), timeout=5)
        assert isinstance(accepted, QuicConnection)

        stream_id = client.open_stream()
        assert stream_id == 0
        client.send(stream_id, b"ping", fin=True)

        request = await _wait_event(accepted, StreamData)
        assert request == StreamData(0, b"ping", True)

        accepted.send(stream_id, b"pong", fin=True)
        reply = await _wait_event(client, StreamData)
        assert reply == StreamData(0, b"pong", True)

        await asyncio.wait_for(client.close(), timeout=5)
        closed = await _wait_event(accepted, Closed)
        assert closed.error_code == 0
        assert closed.reason == ""
    finally:
        await asyncio.wait_for(server.close(), timeout=5)


def test_connect_stream_send_receive_and_close() -> None:
    asyncio.run(_api_round_trip())


async def _api_localhost_round_trip() -> None:
    server = await asyncio.wait_for(serve((HOST, 0)), timeout=5)
    client = await asyncio.wait_for(connect(("localhost", server.addr[1])), timeout=5)
    try:
        accepted = await asyncio.wait_for(server.accept(), timeout=5)
        stream_id = client.open_stream()
        client.send(stream_id, b"hi-localhost", fin=True)
        assert await _wait_event(accepted, StreamData) == StreamData(0, b"hi-localhost", True)
        accepted.send(stream_id, b"ok-localhost", fin=True)
        assert await _wait_event(client, StreamData) == StreamData(0, b"ok-localhost", True)
        await asyncio.wait_for(client.close(), timeout=5)
    finally:
        await asyncio.wait_for(server.close(), timeout=5)


def test_connect_by_localhost_hostname_round_trip() -> None:
    """AUD-09: connect(('localhost', port)) resolves peername cleanly without ValueError."""
    asyncio.run(_api_localhost_round_trip())
