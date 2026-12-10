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
