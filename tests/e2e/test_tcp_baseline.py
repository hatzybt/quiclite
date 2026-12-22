"""Loopback smoke tests for the TLS-over-TCP baselines (owner E, task E-W4-01)."""
from __future__ import annotations

import asyncio
from typing import Protocol

from tools.tcp_baseline import parallel, single_mux

STREAMS = 8
MESSAGE_SIZE = 16 * 1024
INTERVAL = 0.01
DURATION = 0.2
EXPECTED_PER_STREAM = int(DURATION / INTERVAL)


class BaselineModule(Protocol):
    async def run_server(self, port: int) -> single_mux.TcpServer: ...
    async def run_client(
        self, port: int, streams: int, message_size: int, interval: float, duration: float
    ) -> list[tuple[int, float, float]]: ...


async def _check_baseline(module: BaselineModule) -> None:
    server = await asyncio.wait_for(module.run_server(0), timeout=10)
    try:
        results = await asyncio.wait_for(
            module.run_client(
                server.port,
                streams=STREAMS,
                message_size=MESSAGE_SIZE,
                interval=INTERVAL,
                duration=DURATION,
            ),
            timeout=30,
        )
    finally:
        await asyncio.wait_for(server.close(), timeout=5)

    # Every stream sends one message per tick, and each message is reported once.
    assert len(results) == STREAMS * EXPECTED_PER_STREAM
    assert {stream for stream, _write, _deliver in results} == set(range(STREAMS))
    assert len({(stream, t_write) for stream, t_write, _deliver in results}) == len(results)
    for stream in range(STREAMS):
        assert sum(1 for row in results if row[0] == stream) == EXPECTED_PER_STREAM

    # The receiver never claims to have seen a message before the client wrote it.
    for _stream, t_write, t_deliver in results:
        assert t_deliver >= t_write
    assert len(server.log) == len(results)


def test_single_tls_connection_multiplexes_all_streams() -> None:
    asyncio.run(_check_baseline(single_mux))


def test_parallel_tls_connections_use_one_connection_per_stream() -> None:
    asyncio.run(_check_baseline(parallel))


async def _check_early_disconnect() -> None:
    import ssl

    import pytest

    async def drop_client(
        _reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        writer.close()
        await writer.wait_closed()

    cert_path, key_path = single_mux.make_cert()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    server = await asyncio.start_server(drop_client, single_mux.HOST, 0, ssl=context)
    port = server.sockets[0].getsockname()[1]
    try:
        with pytest.raises(ConnectionError):
            await asyncio.wait_for(
                single_mux.run_client(
                    port, streams=2, message_size=128, interval=0.0, duration=0.1
                ),
                timeout=5.0,
            )
    finally:
        server.close()
        await server.wait_closed()


def test_single_mux_raises_when_server_disconnects_early() -> None:
    """AUD-04: single_mux fails fast instead of hanging forever on early server close."""
    asyncio.run(_check_early_disconnect())
