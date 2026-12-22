"""Tests for server-side connection id demux through QuicServer (owner D, task D-W3-02)."""
from __future__ import annotations

import asyncio

from quiclite.core.interfaces import StreamData
from quiclite.io.api import QuicConnection, connect, serve
from quiclite.wire.header import FLAG_ONE_RTT, Header, encode_packet

HOST = "127.0.0.1"


async def _read_stream(conn: QuicConnection) -> list[StreamData]:
    out: list[StreamData] = []
    while True:
        ev = await asyncio.wait_for(conn.recv_event(), timeout=5.0)
        if isinstance(ev, StreamData):
            out.append(ev)
            if ev.fin:
                return out


async def _demux_round_trip() -> None:
    server = await serve((HOST, 0))
    first = await connect(server.addr)
    accepted_first = await server.accept()
    second = await connect(server.addr)
    accepted_second = await server.accept()
    try:
        assert len(server.connections) == 2
        assert set(server.connections) == {first.conn.cid, second.conn.cid}
        assert first.conn.cid != second.conn.cid
        for client, accepted in ((first, accepted_first), (second, accepted_second)):
            assert server.connections[client.conn.cid] is accepted
            assert accepted.conn.cid == client.conn.cid
            assert accepted.peer_addr is not None
            assert accepted.peer_addr != server.addr

        # Each accepted QuicConnection receives its own client's stream data.
        first.send(first.open_stream(), b"hi-1", fin=True)
        second.send(second.open_stream(), b"hi-2", fin=True)
        ev1 = await _read_stream(accepted_first)
        ev2 = await _read_stream(accepted_second)
        assert ev1 == [StreamData(0, b"hi-1", True)]
        assert ev2 == [StreamData(0, b"hi-2", True)]
    finally:
        await first.close()
        await second.close()
        await server.close()


def test_two_clients_are_demultiplexed_by_connection_id() -> None:
    asyncio.run(_demux_round_trip())


async def _garbage_is_ignored() -> None:
    server = await serve((HOST, 0))
    loop = asyncio.get_running_loop()
    sender, _ = await loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, remote_addr=server.addr
    )
    try:
        sender.sendto(b"not a quic-lite packet")
        # A valid header for an unknown cid, but ONE_RTT cannot open a connection.
        sender.sendto(encode_packet(Header(FLAG_ONE_RTT, b"\xaa" * 8, 0), b""))
        await asyncio.sleep(0.1)
        assert server.connections == {}
    finally:
        sender.close()
        await server.close()


def test_garbage_and_unknown_one_rtt_create_no_driver() -> None:
    asyncio.run(_garbage_is_ignored())
