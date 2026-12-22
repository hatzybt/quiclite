"""TLS-over-TCP baseline with many logical streams on ONE connection (owner E).

Wire format per message: ``stream_id (u32) + length (u32) + payload``. The
server records the arrival time in ``server.log`` and echoes that timestamp back
to the client, so the client can return exactly when the receiver saw the
message.
"""
from __future__ import annotations

import asyncio
import socket
import ssl
import struct
import time
from collections.abc import AsyncIterator

from tools.tcp_baseline.certs import make_cert

HOST = "127.0.0.1"
MESSAGE_HEADER = struct.Struct("!II")
ARRIVAL = struct.Struct("!d")


def _set_tcp_congestion(writer: asyncio.StreamWriter, algorithm: str | None) -> None:
    """Apply Linux TCP_CONGESTION socket option when requested and supported."""
    if not algorithm:
        return
    sock = writer.get_extra_info("socket")
    tcp_congestion = getattr(socket, "TCP_CONGESTION", None)
    if sock is not None and tcp_congestion is not None:
        sock.setsockopt(socket.IPPROTO_TCP, tcp_congestion, algorithm.encode("ascii"))


def client_ssl_context() -> ssl.SSLContext:
    """Trust the throw-away self-signed certificate used by these baselines."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


class TcpServer:
    """A TLS echo server that logs each message's arrival timestamp."""

    def __init__(self) -> None:
        self.log: list[tuple[int, float]] = []
        self._server: asyncio.AbstractServer | None = None
        self.port = 0

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            while True:
                header = await reader.readexactly(MESSAGE_HEADER.size)
                stream_id, length = MESSAGE_HEADER.unpack(header)
                await reader.readexactly(length)
                arrival = time.perf_counter()
                self.log.append((stream_id, arrival))
                writer.write(ARRIVAL.pack(arrival))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
            except (asyncio.TimeoutError, ConnectionError, OSError):
                writer.transport.abort()

    async def close(self) -> None:
        assert self._server is not None
        self._server.close()
        try:
            await asyncio.wait_for(self._server.wait_closed(), timeout=1.0)
        except asyncio.TimeoutError:
            pass


async def run_server(port: int, *, host: str | None = None) -> TcpServer:
    """Start a TLS echo server on ``host`` (default HOST) and return it (port 0 picks free)."""
    cert_path, key_path = make_cert()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)

    server = TcpServer()
    bind_host = HOST if host is None else host
    server._server = await asyncio.start_server(server._handle, bind_host, port, ssl=context)
    sock = server._server.sockets[0]
    server.port = int(sock.getsockname()[1])
    return server


async def _read_arrivals(reader: asyncio.StreamReader, arrivals: list[float]) -> None:
    while True:
        try:
            data = await reader.readexactly(ARRIVAL.size)
        except (asyncio.IncompleteReadError, ConnectionError):
            return
        arrivals.append(ARRIVAL.unpack(data)[0])


async def iter_tick_schedule(steps: int, interval: float) -> AsyncIterator[int]:
    """Yield tick indices 0..steps-1 paced to ``start + tick * interval``."""
    start = time.perf_counter()
    for tick in range(steps):
        if interval > 0:
            delay = start + tick * interval - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)
        yield tick


async def _send_schedule(
    writer: asyncio.StreamWriter,
    sent: list[tuple[int, float]],
    stream_ids: list[int],
    message_size: int,
    interval: float,
    duration: float,
    *,
    messages_per_stream: int | None = None,
    first_tick_start: float | None = None,
) -> None:
    """Send one message per stream on every interval tick for ``duration``."""
    if messages_per_stream is not None:
        steps = max(1, messages_per_stream)
    elif interval > 0:
        steps = max(1, int(duration / interval))
    else:
        steps = 1
    payload = b"x" * message_size
    async for tick in iter_tick_schedule(steps, interval):
        for stream_id in stream_ids:
            t_write = (
                first_tick_start
                if (first_tick_start is not None and tick == 0)
                else time.perf_counter()
            )
            writer.write(MESSAGE_HEADER.pack(stream_id, message_size) + payload)
            sent.append((stream_id, t_write))
        await writer.drain()


async def _run_client_on_connection(
    port: int,
    stream_ids: list[int],
    message_size: int,
    interval: float,
    duration: float,
    *,
    host: str | None = None,
    messages_per_stream: int | None = None,
    tcp_congestion: str | None = None,
    include_handshake: bool = False,
) -> list[tuple[int, float, float]]:
    connect_host = HOST if host is None else host
    t_connect_start = time.perf_counter() if include_handshake else None
    reader, writer = await asyncio.open_connection(
        connect_host, port, ssl=client_ssl_context()
    )
    _set_tcp_congestion(writer, tcp_congestion)
    sent: list[tuple[int, float]] = []
    arrivals: list[float] = []
    reader_task = asyncio.create_task(_read_arrivals(reader, arrivals))
    try:
        await _send_schedule(
            writer,
            sent,
            stream_ids,
            message_size,
            interval,
            duration,
            messages_per_stream=messages_per_stream,
            first_tick_start=t_connect_start,
        )
        while len(arrivals) < len(sent):
            if reader_task.done():
                exc = reader_task.exception() if not reader_task.cancelled() else None
                if exc is not None:
                    raise exc
                raise ConnectionError(
                    f"server closed early after {len(arrivals)}/{len(sent)} messages"
                )
            await asyncio.sleep(0.001)
        return [
            (stream_id, t_write, arrivals[index])
            for index, (stream_id, t_write) in enumerate(sent)
        ]
    finally:
        reader_task.cancel()
        writer.close()
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=1.0)
        except (asyncio.TimeoutError, ConnectionError, OSError):
            writer.transport.abort()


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
    """Write messages over ONE TLS connection and return (stream, write, deliver)."""
    return await _run_client_on_connection(
        port,
        list(range(streams)),
        message_size,
        interval,
        duration,
        host=host,
        messages_per_stream=messages_per_stream,
        tcp_congestion=tcp_congestion,
        include_handshake=include_handshake,
    )
