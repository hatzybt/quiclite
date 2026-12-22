"""TLS-over-TCP baseline with one connection per logical stream (owner E)."""
from __future__ import annotations

import asyncio

from tools.tcp_baseline.single_mux import (
    TcpServer,
    _run_client_on_connection,
)
from tools.tcp_baseline.single_mux import (
    run_server as _run_server,
)


async def run_server(port: int, *, host: str | None = None) -> TcpServer:
    """Same TLS echo server as ``single_mux``; it accepts any number of connections."""
    return await _run_server(port, host=host)


async def _run_one(
    port: int,
    stream_id: int,
    message_size: int,
    interval: float,
    duration: float,
    *,
    host: str | None = None,
    messages_per_stream: int | None = None,
    tcp_congestion: str | None = None,
    include_handshake: bool = False,
) -> list[tuple[int, float, float]]:
    return await _run_client_on_connection(
        port,
        [stream_id],
        message_size,
        interval,
        duration,
        host=host,
        messages_per_stream=messages_per_stream,
        tcp_congestion=tcp_congestion,
        include_handshake=include_handshake,
    )


async def run_client(
    port: int,
    streams: int,
    message_size: int,
    interval: float,
    duration: float,
    *,
    host: str | None = None,
    messages_per_stream: int | None = None,
    tcp_congestion: str | None = None,
    include_handshake: bool = False,
) -> list[tuple[int, float, float]]:
    """Use one TLS connection per stream and return (stream, write, deliver)."""
    results = await asyncio.gather(
        *[
            _run_one(
                port,
                stream_id,
                message_size,
                interval,
                duration,
                host=host,
                messages_per_stream=messages_per_stream,
                tcp_congestion=tcp_congestion,
                include_handshake=include_handshake,
            )
            for stream_id in range(streams)
        ]
    )
    return [record for stream_result in results for record in stream_result]
