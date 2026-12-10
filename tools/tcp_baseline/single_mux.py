"""TLS-over-TCP baseline with many logical streams on ONE connection (owner E).

Wire format per message: ``stream_id (u32) + length (u32) + payload``. The
server records the arrival time in ``server.log`` and echoes that timestamp back
to the client, so the client can return exactly when the receiver saw the
message.
"""
from __future__ import annotations

import asyncio
import ssl
import struct
import time

from tools.tcp_baseline.certs import make_cert

HOST = "127.0.0.1"
MESSAGE_HEADER = struct.Struct("!II")
ARRIVAL = struct.Struct("!d")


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
                await writer.wait_closed()
            except ConnectionError:
                pass

    async def close(self) -> None:
        assert self._server is not None
        self._server.close()
        await self._server.wait_closed()


async def run_server(port: int) -> TcpServer:
    """Start a TLS echo server on 127.0.0.1 and return it (port 0 picks a free port)."""
    cert_path, key_path = make_cert()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)

    server = TcpServer()
    server._server = await asyncio.start_server(server._handle, HOST, port, ssl=context)
    socket = server._server.sockets[0]
    server.port = int(socket.getsockname()[1])
    return server


async def _read_arrivals(reader: asyncio.StreamReader, arrivals: list[float]) -> None:
    while True:
        try:
            data = await reader.readexactly(ARRIVAL.size)
        except (asyncio.IncompleteReadError, ConnectionError):
            return
        arrivals.append(ARRIVAL.unpack(data)[0])


async def _send_schedule(
    writer: asyncio.StreamWriter,
    sent: list[tuple[int, float]],
    stream_ids: list[int],
    message_size: int,
    interval: float,
    duration: float,
) -> None:
    """Send one message per stream on every interval tick for ``duration``."""
    steps = max(1, int(duration / interval))
    payload = b"x" * message_size
    start = time.perf_counter()
    for tick in range(steps):
        target = start + tick * interval
        delay = target - time.perf_counter()
        if delay > 0:
            await asyncio.sleep(delay)
        for stream_id in stream_ids:
            t_write = time.perf_counter()
            writer.write(MESSAGE_HEADER.pack(stream_id, message_size) + payload)
            sent.append((stream_id, t_write))
        await writer.drain()


async def _run_client_on_connection(
    port: int,
    stream_ids: list[int],
    message_size: int,
    interval: float,
    duration: float,
) -> list[tuple[int, float, float]]:
    reader, writer = await asyncio.open_connection(
        HOST, port, ssl=client_ssl_context()
    )
    sent: list[tuple[int, float]] = []
    arrivals: list[float] = []
    reader_task = asyncio.create_task(_read_arrivals(reader, arrivals))
    try:
        await _send_schedule(
            writer, sent, stream_ids, message_size, interval, duration
        )
        while len(arrivals) < len(sent):
            await asyncio.sleep(0.001)
        return [
            (stream_id, t_write, arrivals[index])
            for index, (stream_id, t_write) in enumerate(sent)
        ]
    finally:
        reader_task.cancel()
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass


async def run_client(
    port: int,
    streams: int,
    message_size: int,
    interval: float,
    duration: float,
) -> list[tuple[int, float, float]]:
    """Write messages over ONE TLS connection and return (stream, write, deliver)."""
    return await _run_client_on_connection(
        port, list(range(streams)), message_size, interval, duration
    )
