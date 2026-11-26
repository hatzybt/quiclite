"""Tests for the asyncio UDP echo proof of concept (owner D, task D-W1-02)."""
from __future__ import annotations

import asyncio

from quiclite.io.echo_poc import echo_once, run_echo_server

HOST = "127.0.0.1"


async def echo_round_trip(payload: bytes) -> bytes:
    """Start an echo server on an OS-chosen port, send `payload`, return the reply."""
    server = await run_echo_server(HOST, 0)
    try:
        sockname = server.get_extra_info("sockname")
        addr = (sockname[0], sockname[1])
        return await echo_once(addr, payload, timeout=2.0)
    finally:
        server.close()


def test_short_payload_round_trip() -> None:
    assert asyncio.run(echo_round_trip(b"hello")) == b"hello"


def test_1200_byte_payload_round_trip() -> None:
    payload = bytes(i % 256 for i in range(1200))
    assert len(payload) == 1200
    assert asyncio.run(echo_round_trip(payload)) == payload
