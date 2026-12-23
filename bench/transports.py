"""Uniform transport benchmark adapters (QUIC-lite, TCP single-mux, TCP parallel)."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, Protocol

from bench.drop_hook import DropHook
from bench.env import RunConfig, read_json, write_json


def stream_ids(count: int) -> list[int]:
    """Client-initiated bidirectional stream ids of one QUIC-lite connection."""
    return [4 * index for index in range(count)]


def _run_prefix(plan: dict[str, Any]) -> str:
    """Filename prefix for one cell and repetition run."""
    return f"{plan['cell_id']}-run{plan['run']:02d}"


def _include_handshake(scenario: dict[str, Any]) -> bool:
    """True when the scenario measures time-to-first-byte including the handshake (H4)."""
    return scenario.get("id") == "H4" or bool(scenario.get("include_handshake"))


class _DropTransport:
    """Datagram transport wrapper applying ``DropHook`` to outgoing real-UDP packets."""

    def __init__(self, inner: Any, hook: DropHook, t0: float) -> None:
        self._inner = inner
        self._hook = hook
        self._t0 = t0

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        if self._hook.filter(data, time.perf_counter() - self._t0) is None:
            return
        self._inner.sendto(data, addr)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class TransportAdapter(Protocol):
    """Uniform seam implemented by every real-mode benchmark transport."""

    uses_iptables_drop: bool

    async def run_server(self, plan: dict[str, Any], cfg: RunConfig) -> None:
        """Run the benchmark server side for one cell repetition."""
        ...

    async def run_client(self, plan: dict[str, Any], port: int, cfg: RunConfig) -> None:
        """Run the benchmark client side against ``port`` for one cell repetition."""
        ...

    def collect_result(
        self, out: Path, prefix: str, ipt_drop: dict[str, Any] | None
    ) -> tuple[list[dict[str, Any]], int, dict[str, Any] | None]:
        """Collect per-message latencies, expected count, and drop metadata from disk."""
        ...


class QuicLiteAdapter:
    """Real-UDP QUIC-lite benchmark adapter (DropHook + qlog + normalized latencies)."""

    uses_iptables_drop = False

    async def run_server(self, plan: dict[str, Any], cfg: RunConfig) -> None:
        """Run the QUIC-lite server child and record message arrival timestamps."""
        from quiclite.core.interfaces import Closed, StreamData
        from quiclite.io.api import serve
        from tools.qlog_sink import QlogFile

        scenario = plan["scenario"]
        out = Path(plan["out"])
        prefix = _run_prefix(plan)
        message_bytes = scenario["message_bytes"]
        expected = scenario["messages_per_stream"] * len(stream_ids(plan["cell"]["streams"]))

        server = await serve((cfg.server_ip, cfg.bind_port))
        write_json(out / f"{prefix}-server-ready.json", {"ok": 1, "port": server.addr[1]})
        arrived: list[list[float]] = []
        sink = QlogFile(out / f"{prefix}-server.qlog")
        connection = await server.accept()
        connection.conn.qlog = sink
        delivered: dict[int, int] = {}
        try:
            done = 0
            while done < expected:
                event = await asyncio.wait_for(connection.recv_event(), cfg.transfer_timeout)
                if isinstance(event, Closed):
                    raise RuntimeError(
                        f"connection closed early ({done}/{expected}): {event.reason}"
                    )
                if isinstance(event, StreamData):
                    sid = event.stream_id
                    before = delivered.get(sid, 0)
                    delivered[sid] = before + len(event.data)
                    for index in range(before // message_bytes, delivered[sid] // message_bytes):
                        done += 1
                        arrived.append([sid, index, time.perf_counter()])
            write_json(out / f"{prefix}-server.json", {"arrived": arrived})
            reply = connection.open_stream()
            connection.send(reply, b"done", fin=True)
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                remaining = max(0.05, deadline - time.monotonic())
                try:
                    event = await asyncio.wait_for(connection.recv_event(), remaining)
                except asyncio.TimeoutError:
                    break
                if isinstance(event, Closed):
                    break
        finally:
            await connection.close()
            sink.close()
            await server.close()

    async def run_client(self, plan: dict[str, Any], port: int, cfg: RunConfig) -> None:
        """Run the QUIC-lite client child, applying DropHook and logging send timestamps."""
        from quiclite.core.interfaces import Closed, StreamData
        from quiclite.io.api import connect
        from tools.qlog_sink import QlogFile
        from tools.schedule import iter_tick_schedule

        scenario, cell = plan["scenario"], plan["cell"]
        out = Path(plan["out"])
        prefix = _run_prefix(plan)
        ids = stream_ids(cell["streams"])
        message = b"x" * scenario["message_bytes"]
        interval = scenario["interval_ms"] / 1000
        total = scenario["messages_per_stream"]
        include_handshake = _include_handshake(scenario)

        t_connect_start = time.perf_counter()
        client = await connect((cfg.server_ip, port))
        hook = (
            DropHook(scenario["drop_at_s"], scenario["drop_stream"])
            if "drop_at_s" in scenario
            else None
        )
        sink = QlogFile(out / f"{prefix}.qlog")
        t0 = t_connect_start if include_handshake else time.perf_counter()
        client.conn.qlog = hook.sink(sink) if hook is not None else sink
        if hook is not None:
            client.transport = _DropTransport(client.transport, hook, t0)
        writes: list[list[float]] = []
        try:
            async for tick in iter_tick_schedule(total, interval):
                fin = tick == total - 1
                for sid in ids:
                    t_write = (
                        t_connect_start
                        if (include_handshake and tick == 0)
                        else time.perf_counter()
                    )
                    writes.append([sid, tick, t_write])
                    client.send(sid, message, fin=fin)
            done_buf = bytearray()
            while True:
                event = await asyncio.wait_for(client.recv_event(), cfg.transfer_timeout)
                if isinstance(event, Closed):
                    raise RuntimeError(f"connection closed early: {event.reason}")
                if isinstance(event, StreamData):
                    done_buf.extend(event.data)
                    if b"done" in done_buf:
                        break
            write_json(
                out / f"{prefix}-client.json",
                {"t0": t0, "writes": writes, "drop": hook.summary() if hook is not None else None},
            )
        finally:
            await client.close()
            sink.close()

    def collect_result(
        self, out: Path, prefix: str, ipt_drop: dict[str, Any] | None
    ) -> tuple[list[dict[str, Any]], int, dict[str, Any] | None]:
        """Join QUIC-lite client write times and server arrivals into per-message latencies."""
        client_data = read_json(out / f"{prefix}-client.json")
        writes = client_data["writes"]
        t0 = float(client_data.get("t0", writes[0][2] if writes else 0.0))
        arrived = read_json(out / f"{prefix}-server.json")["arrived"]
        write_time = {(int(row[0]), int(row[1])): float(row[2]) for row in writes}
        latencies = [
            {
                "stream": int(row[0]),
                "index": int(row[1]),
                "sent_at_s": round(max(0.0, write_time[(int(row[0]), int(row[1]))] - t0), 6),
                "delivered_at_s": round(max(0.0, float(row[2]) - t0), 6),
                "latency_ms": (float(row[2]) - write_time[(int(row[0]), int(row[1]))]) * 1000,
            }
            for row in arrived
        ]
        return latencies, len(writes), client_data["drop"]


class TcpBaselineAdapter:
    """TLS-over-TCP benchmark adapter (single multiplexed or N parallel connections)."""

    def __init__(self, *, parallel: bool) -> None:
        self.parallel = parallel
        self.uses_iptables_drop = not parallel

    async def run_server(self, plan: dict[str, Any], cfg: RunConfig) -> None:
        """Run the TLS/TCP echo server child until all expected messages arrive."""
        from tools.tcp_baseline import run_server

        scenario = plan["scenario"]
        out = Path(plan["out"])
        prefix = _run_prefix(plan)
        expected = scenario["messages_per_stream"] * plan["cell"]["streams"]
        server = await run_server(cfg.bind_port, host=cfg.server_ip)
        write_json(out / f"{prefix}-server-ready.json", {"ok": 1, "port": server.port})
        deadline = time.monotonic() + cfg.transfer_timeout
        try:
            while len(server.log) < expected and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.05)  # let final echoed timestamps flush to client
            write_json(out / f"{prefix}-server.json", {"messages": len(server.log)})
        finally:
            await server.close()

    async def run_client(self, plan: dict[str, Any], port: int, cfg: RunConfig) -> None:
        """Run the TLS/TCP baseline client child and write normalized latency records."""
        from tools.tcp_baseline import run_client

        scenario, cell = plan["scenario"], plan["cell"]
        out = Path(plan["out"])
        prefix = _run_prefix(plan)
        interval = scenario["interval_ms"] / 1000
        total = scenario["messages_per_stream"]
        duration = max(interval, total * interval)
        include_handshake = _include_handshake(scenario)
        records = await run_client(
            port,
            streams=cell["streams"],
            message_size=scenario["message_bytes"],
            interval=interval,
            duration=duration,
            host=cfg.server_ip,
            messages_per_stream=total,
            tcp_congestion=cell.get("tcp_congestion"),
            include_handshake=include_handshake,
            parallel=self.parallel,
        )
        t0 = min((t_write for _, t_write, _ in records), default=0.0)
        counts: dict[int, int] = {}
        latencies: list[dict[str, Any]] = []
        for stream_id, t_write, t_deliver in records:
            idx = counts.get(stream_id, 0)
            counts[stream_id] = idx + 1
            latencies.append(
                {
                    "stream": stream_id,
                    "index": idx,
                    "sent_at_s": round(max(0.0, t_write - t0), 6),
                    "delivered_at_s": round(max(0.0, t_deliver - t0), 6),
                    "latency_ms": max(0.0, (t_deliver - t_write) * 1000),
                }
            )
        write_json(
            out / f"{prefix}-client.json",
            {"latencies": latencies, "expected": total * cell["streams"], "drop": None},
        )

    def collect_result(
        self, out: Path, prefix: str, ipt_drop: dict[str, Any] | None
    ) -> tuple[list[dict[str, Any]], int, dict[str, Any] | None]:
        """Load TLS/TCP latency records and pair them with any iptables drop metadata."""
        client_data = read_json(out / f"{prefix}-client.json")
        return list(client_data["latencies"]), int(client_data["expected"]), ipt_drop


ADAPTERS: dict[str, TransportAdapter] = {
    "quiclite": QuicLiteAdapter(),
    "tcp_single": TcpBaselineAdapter(parallel=False),
    "tcp_parallel": TcpBaselineAdapter(parallel=True),
}


def get_adapter(transport: str) -> TransportAdapter:
    """Return the benchmark adapter for ``transport``, or raise ValueError."""
    adapter = ADAPTERS.get(transport)
    if adapter is None:
        raise ValueError(f"unsupported transport: {transport}")
    return adapter
