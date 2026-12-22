"""Loopback smoke tests for the TLS-over-TCP baseline (owner E, task E-W4-01)."""
from __future__ import annotations

import asyncio
import ssl
from pathlib import Path

import pytest

from tools.tcp_baseline import HOST, TcpMuxClient, run_client, run_server
from tools.tcp_baseline.certs import make_cert

STREAMS = 8
MESSAGE_SIZE = 16 * 1024
INTERVAL = 0.01
DURATION = 0.2
EXPECTED_PER_STREAM = int(DURATION / INTERVAL)


async def _check_baseline(*, parallel: bool) -> None:
    server = await asyncio.wait_for(run_server(0), timeout=10)
    cert_dir = Path(server._cert_dir) if server._cert_dir is not None else None
    try:
        results = await asyncio.wait_for(
            run_client(
                server.port,
                streams=STREAMS,
                message_size=MESSAGE_SIZE,
                interval=INTERVAL,
                duration=DURATION,
                parallel=parallel,
            ),
            timeout=30,
        )
    finally:
        await asyncio.wait_for(server.close(), timeout=5)

    # Temp cert directory is cleaned up on server.close().
    if cert_dir is not None:
        assert not cert_dir.exists()

    assert len(results) == STREAMS * EXPECTED_PER_STREAM
    assert {stream for stream, _write, _deliver in results} == set(range(STREAMS))
    assert len({(stream, t_write) for stream, t_write, _deliver in results}) == len(results)
    for stream in range(STREAMS):
        assert sum(1 for row in results if row[0] == stream) == EXPECTED_PER_STREAM

    for _stream, t_write, t_deliver in results:
        assert t_deliver >= t_write
    assert len(server.log) == len(results)


def test_single_tls_connection_multiplexes_all_streams() -> None:
    asyncio.run(_check_baseline(parallel=False))


def test_parallel_tls_connections_use_one_connection_per_stream() -> None:
    asyncio.run(_check_baseline(parallel=True))


def test_stateful_tcp_mux_client_round_trip() -> None:
    async def scenario() -> None:
        server = await run_server(0)
        client = await TcpMuxClient.connect(HOST, server.port)
        try:
            await client.send_message(3, b"hello-mux")
            arrival = await asyncio.wait_for(client.recv_arrival(), timeout=5.0)
            assert arrival > 0.0
            assert len(server.log) == 1
            assert server.log[0][0] == 3
        finally:
            await client.close()
            await server.close()

    asyncio.run(scenario())


async def _check_early_disconnect(tmp_path: Path) -> None:
    async def drop_client(
        _reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        writer.close()
        await writer.wait_closed()

    cert_path, key_path = make_cert(str(tmp_path))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    server = await asyncio.start_server(drop_client, HOST, 0, ssl=context)
    port = server.sockets[0].getsockname()[1]
    try:
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(
                run_client(
                    port, streams=2, message_size=128, interval=0.0, duration=0.1
                ),
                timeout=5.0,
            )
    finally:
        server.close()
        await server.wait_closed()


def test_single_mux_raises_when_server_disconnects_early(tmp_path: Path) -> None:
    """AUD-04: single_mux fails fast instead of hanging forever on early server close."""
    asyncio.run(_check_early_disconnect(tmp_path))
