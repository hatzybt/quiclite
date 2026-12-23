"""TLS-over-TCP baseline with single-connection mux and parallel-connection modes (owner E).

Wire format per message: ``stream_id (u32) + length (u32) + payload``. The
server records the arrival time in ``server.log`` and echoes that timestamp back
to the client, so callers can measure message delivery latency without knowing
the wire framing or Python 3.10 SSL shutdown quirks.
"""
from __future__ import annotations

import asyncio
import shutil
import socket
import ssl
import struct
import tempfile
import time
from dataclasses import dataclass

from tools.schedule import iter_tick_schedule
from tools.tcp_baseline.certs import make_cert

HOST = "127.0.0.1"
MESSAGE_HEADER = struct.Struct("!II")
ARRIVAL = struct.Struct("!d")


async def close_stream_writer(writer: asyncio.StreamWriter, *, timeout: float = 1.0) -> None:
    """Close a StreamWriter without hanging on Python 3.10 SSLProtocol shutdown."""
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout=timeout)
    except (asyncio.TimeoutError, ConnectionError, OSError):
        writer.transport.abort()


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


class TcpMuxClient:
    """Stateful framed TLS client hiding wire headers, arrival decoding, and safe close."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer

    @classmethod
    async def connect(
        cls,
        host: str,
        port: int,
        *,
        tcp_congestion: str | None = None,
    ) -> TcpMuxClient:
        """Open a TLS connection to ``(host, port)`` and return a framed client."""
        reader, writer = await asyncio.open_connection(host, port, ssl=client_ssl_context())
        _set_tcp_congestion(writer, tcp_congestion)
        return cls(reader, writer)

    @property
    def is_closing(self) -> bool:
        """True once the underlying writer has started closing."""
        return self._writer.is_closing()

    def write_message(self, stream_id: int, payload: bytes) -> None:
        """Buffer one framed message without flushing yet."""
        self._writer.write(MESSAGE_HEADER.pack(stream_id, len(payload)) + payload)

    async def drain(self) -> None:
        """Flush buffered messages to the TLS socket."""
        await self._writer.drain()

    async def send_message(self, stream_id: int, payload: bytes) -> None:
        """Write and flush one framed message."""
        self.write_message(stream_id, payload)
        await self.drain()

    async def recv_arrival(self) -> float:
        """Read the next echoed server arrival timestamp (perf_counter seconds)."""
        data = await self._reader.readexactly(ARRIVAL.size)
        return float(ARRIVAL.unpack(data)[0])

    async def close(self, *, timeout: float = 0.5) -> None:
        """Safely close the TLS connection without hanging on Python 3.10."""
        await close_stream_writer(self._writer, timeout=timeout)


class TcpServer:
    """A TLS echo server that logs each message's arrival timestamp and cleans up its certs."""

    def __init__(self, cert_dir: str | None = None) -> None:
        self.log: list[tuple[int, float]] = []
        self._server: asyncio.AbstractServer | None = None
        self._cert_dir = cert_dir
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
            await close_stream_writer(writer, timeout=1.0)

    async def close(self) -> None:
        """Stop listening and delete any temporary certificate directory."""
        if self._server is not None:
            self._server.close()
            try:
                await asyncio.wait_for(self._server.wait_closed(), timeout=1.0)
            except asyncio.TimeoutError:
                pass
        if self._cert_dir is not None:
            shutil.rmtree(self._cert_dir, ignore_errors=True)
            self._cert_dir = None


async def run_server(port: int, *, host: str | None = None) -> TcpServer:
    """Start a TLS echo server on ``host`` and return it (port 0 picks a free port)."""
    target_host = HOST if host is None else host
    cert_dir: str | None = None
    try:
        cert_dir = tempfile.mkdtemp(prefix="quiclite-tls-")
        cert_path, key_path = make_cert(cert_dir)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert_path, key_path)

        server = TcpServer(cert_dir=cert_dir)
        server._server = await asyncio.start_server(
            server._handle, target_host, port, ssl=context
        )
    except BaseException:
        if cert_dir is not None:
            shutil.rmtree(cert_dir, ignore_errors=True)
        raise
    sock = server._server.sockets[0]
    server.port = int(sock.getsockname()[1])
    return server


async def _read_arrivals(client: TcpMuxClient, arrivals: list[float]) -> None:
    while True:
        try:
            arrivals.append(await client.recv_arrival())
        except (asyncio.IncompleteReadError, ConnectionError):
            return


async def _send_schedule(
    client: TcpMuxClient,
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
            client.write_message(stream_id, payload)
            sent.append((stream_id, t_write))
        await client.drain()


@dataclass(frozen=True)
class _TcpWorkload:
    """Internal workload parameters forwarded to each TLS client connection."""

    port: int
    host: str
    message_size: int
    interval: float
    duration: float
    messages_per_stream: int | None = None
    tcp_congestion: str | None = None
    include_handshake: bool = False


async def _run_client_on_connection(
    stream_ids: list[int], workload: _TcpWorkload
) -> list[tuple[int, float, float]]:
    t_connect_start = time.perf_counter() if workload.include_handshake else None
    client = await TcpMuxClient.connect(
        workload.host, workload.port, tcp_congestion=workload.tcp_congestion
    )
    sent: list[tuple[int, float]] = []
    arrivals: list[float] = []
    reader_task = asyncio.create_task(_read_arrivals(client, arrivals))
    try:
        await _send_schedule(
            client,
            sent,
            stream_ids,
            workload.message_size,
            workload.interval,
            workload.duration,
            messages_per_stream=workload.messages_per_stream,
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
        await client.close(timeout=1.0)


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
    parallel: bool = False,
) -> list[tuple[int, float, float]]:
    """Run a TLS workload over one multiplexed connection or N parallel connections."""
    workload = _TcpWorkload(
        port=port,
        host=HOST if host is None else host,
        message_size=message_size,
        interval=interval,
        duration=duration,
        messages_per_stream=messages_per_stream,
        tcp_congestion=tcp_congestion,
        include_handshake=include_handshake,
    )
    if parallel:
        results = await asyncio.gather(
            *[_run_client_on_connection([stream_id], workload) for stream_id in range(streams)]
        )
        return [record for stream_result in results for record in stream_result]
    return await _run_client_on_connection(list(range(streams)), workload)
