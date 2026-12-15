"""Regression tests for Stage 1 async UDP I/O audit findings (IO-01..IO-05)."""
from __future__ import annotations

import asyncio
import gc
import warnings

import pytest

from quiclite.core.interfaces import Closed, Config, StreamData
from quiclite.io.api import connect, serve
from quiclite.wire.frames import CryptoFrame, PaddingFrame, encode_frames
from quiclite.wire.header import FLAG_HANDSHAKE, FLAG_ONE_RTT, Header, encode_packet

HOST = "127.0.0.1"


def test_io01_forged_packet_cannot_hijack_server_peer_addr() -> None:
    """IO-01: forged ONE_RTT packet from another UDP port must not overwrite peer_addr."""

    async def scenario() -> None:
        server = await serve((HOST, 0))
        client = await connect(server.addr)
        accepted = await server.accept()
        orig_peer = accepted.driver.peer_addr
        cid = client.driver.conn.cid  # type: ignore[attr-defined]

        loop = asyncio.get_running_loop()
        attacker_transport, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, remote_addr=server.addr
        )
        try:
            forged = encode_packet(Header(FLAG_ONE_RTT, cid, 999), b"\x00" * 32)
            attacker_transport.sendto(forged)
            await asyncio.sleep(0.05)
            assert accepted.driver.peer_addr == orig_peer
        finally:
            attacker_transport.close()
            await client.close()
            await accepted.close()
            await server.close()

    asyncio.run(scenario())


def test_io02_unknown_cid_handshake_flood_creates_zero_drivers_or_zombies() -> None:
    """IO-02: unknown-CID HANDSHAKE(PADDING / bad CRYPTO) creates zero drivers or queued conns."""

    async def scenario() -> None:
        server = await serve((HOST, 0))
        loop = asyncio.get_running_loop()
        sender, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, remote_addr=server.addr
        )
        try:
            for i in range(50):
                cid = i.to_bytes(8, "big")
                sender.sendto(
                    encode_packet(Header(FLAG_HANDSHAKE, cid, 0), encode_frames([PaddingFrame(4)]))
                )
                bad_cid = (1000 + i).to_bytes(8, "big")
                sender.sendto(
                    encode_packet(
                        Header(FLAG_HANDSHAKE, bad_cid, 0),
                        encode_frames([CryptoFrame(0, b"\x01short")]),
                    )
                )
            await asyncio.sleep(0.05)
            assert server.endpoint.drivers == {}
            assert server.endpoint.new_connections.qsize() == 0
        finally:
            sender.close()
            await server.close()

    asyncio.run(scenario())


def test_io03_api_does_not_retain_payloads_and_cleans_server_connections() -> None:
    """IO-03: serve/connect retain zero StreamData in driver.events and prune _connections."""

    async def scenario() -> None:
        server = await serve((HOST, 0))
        client = await connect(server.addr)
        accepted = await server.accept()
        try:
            sid = client.open_stream()
            client.send(sid, b"x" * 20_000, fin=True)
            got = 0
            while got < 20_000:
                ev = await asyncio.wait_for(accepted.recv_event(), timeout=5.0)
                if isinstance(ev, StreamData):
                    got += len(ev.data)
            assert accepted.driver.events == []
            assert client.driver.events == []

            await client.close()
            for _ in range(100):
                if not server._connections:
                    break
                await asyncio.sleep(0.01)
            assert len(server._connections) == 0
        finally:
            await server.close()

    asyncio.run(scenario())


def test_io04_cancelled_and_failed_connect_leak_no_sockets_or_timers() -> None:
    """IO-04: cancelled or timed-out connect() closes UDP transport with zero ResourceWarnings."""

    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        blackhole, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, local_addr=(HOST, 0)
        )
        addr = blackhole.get_extra_info("sockname")
        try:
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(connect((addr[0], addr[1])), timeout=0.05)
            with pytest.raises(ConnectionError):
                await connect((addr[0], addr[1]), config=Config(idle_timeout=0.05))
            await asyncio.sleep(0.02)
        finally:
            blackhole.close()

    loop = asyncio.new_event_loop()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            loop.run_until_complete(scenario())
            gc.collect()
    finally:
        loop.close()


def test_io05_server_close_unblocks_accept_and_repeat_recv_event_returns_closed() -> None:
    """IO-05: server.close() unblocks accept() and repeated recv_event() never hangs."""

    async def scenario() -> None:
        server = await serve((HOST, 0))
        client = await connect(server.addr)
        accepted = await server.accept()

        await client.close(0, "done")
        first = await asyncio.wait_for(client.recv_event(), timeout=2.0)
        assert first == Closed(0, "done")
        second = await asyncio.wait_for(client.recv_event(), timeout=2.0)
        assert second == Closed(0, "done")

        accept_task = asyncio.create_task(server.accept())
        await asyncio.sleep(0.01)
        await server.close()
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(accept_task, timeout=2.0)
        await accepted.close()

    asyncio.run(scenario())
