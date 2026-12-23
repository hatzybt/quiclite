"""Tab 1 / shared HoL blocking engine: TCP single-mux vs. QUIC-lite (stdlib + core only)."""
from __future__ import annotations

import asyncio
import shlex
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from bench.drop_hook import DropHook
from bench.stats import percentiles
from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData
from tools.sim.clock import Scheduler
from tools.sim.runner import Simulation
from tools.sim.scenario import make_pair
from tools.tcp_baseline import HOST, TcpMuxClient, TcpServer, close_stream_writer, run_server


def _pct(values: list[float], pct: float) -> float:
    return round(percentiles(values, (pct,))[pct], 1) if values else 0.0


class _TcpStallProxy:
    """In-process TCP byte-stream proxy adding one-way delay and optional HoL stall.

    Used only in no-root demo mode so an audience can see how one dropped TCP segment
    holds back *every* multiplexed stream on a single TLS/TCP connection.
    """

    def __init__(self, upstream_host: str, upstream_port: int, one_way_delay_s: float) -> None:
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port
        self.one_way_delay_s = one_way_delay_s
        self.stall_until: float = 0.0
        self.port: int = 0
        self._server: asyncio.AbstractServer | None = None
        self._tasks: set[asyncio.Task[Any]] = set()
        self._closed = False

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        sock = self._server.sockets[0]
        self.port = int(sock.getsockname()[1])
        return self.port

    def trigger_stall(self, duration_s: float) -> float:
        now = time.monotonic()
        self.stall_until = max(now, self.stall_until) + duration_s
        return self.stall_until - now

    async def _handle(
        self, client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter
    ) -> None:
        try:
            up_reader, up_writer = await asyncio.open_connection(
                self.upstream_host, self.upstream_port
            )
        except OSError:
            client_writer.close()
            return

        t1 = asyncio.create_task(self._pipe(client_reader, up_writer, respect_stall=True))
        t2 = asyncio.create_task(self._pipe(up_reader, client_writer, respect_stall=False))
        self._tasks.update((t1, t2))
        try:
            _done, pending = await asyncio.wait(
                {t1, t2}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        except asyncio.CancelledError:
            t1.cancel()
            t2.cancel()
            await asyncio.gather(t1, t2, return_exceptions=True)
        finally:
            self._tasks.discard(t1)
            self._tasks.discard(t2)
            for writer in (client_writer, up_writer):
                await close_stream_writer(writer, timeout=0.5)

    async def _pipe(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        respect_stall: bool,
    ) -> None:
        queue: asyncio.Queue[tuple[float, bytes] | None] = asyncio.Queue()

        async def _read() -> None:
            try:
                while not self._closed:
                    chunk = await reader.read(16384)
                    if not chunk:
                        break
                    await queue.put((time.monotonic() + self.one_way_delay_s, chunk))
            except (ConnectionError, OSError, asyncio.CancelledError):
                pass
            finally:
                await queue.put(None)

        async def _write() -> None:
            try:
                while True:
                    item = await queue.get()
                    if item is None:
                        break
                    deliver_at, chunk = item
                    while True:
                        now = time.monotonic()
                        target = deliver_at
                        if respect_stall and self.stall_until > target:
                            target = self.stall_until
                        wait_s = target - now
                        if wait_s <= 0.0005:
                            break
                        await asyncio.sleep(min(wait_s, 0.05))
                    writer.write(chunk)
                    await writer.drain()
            except (ConnectionError, OSError, asyncio.CancelledError):
                pass

        await asyncio.gather(_read(), _write())

    async def close(self) -> None:
        self._closed = True
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        server, self._server = self._server, None
        if server is not None:
            server.close()
            try:
                await asyncio.wait_for(server.wait_closed(), timeout=1.0)
            except asyncio.TimeoutError:
                pass


HOL_PRESETS: dict[str, dict[str, Any]] = {
    "presentation": {
        "label": "Presentation live (100 ms RTT, 2 KB / 80 ms)",
        "streams": 8,
        "message_bytes": 2048,
        "interval_ms": 80.0,
        "duration": 60.0,
        "rtt_ms": 100.0,
        "link_mbit": 20.0,
    },
    "h1": {
        "label": "H1 spec shape (50 ms RTT, 16 KB / 25 ms)",
        "streams": 8,
        "message_bytes": 16384,
        "interval_ms": 25.0,
        "duration": 30.0,
        "rtt_ms": 50.0,
        "link_mbit": 20.0,
    },
    "wan": {
        "label": "High-latency WAN (160 ms RTT, 2 KB / 90 ms)",
        "streams": 8,
        "message_bytes": 2048,
        "interval_ms": 90.0,
        "duration": 60.0,
        "rtt_ms": 160.0,
        "link_mbit": 15.0,
    },
}


@dataclass
class HolConfig:
    preset: str = "presentation"
    streams: int = 8
    message_bytes: int = 2048
    interval_ms: float = 80.0
    duration: float = 60.0
    rtt_ms: float = 100.0
    link_mbit: float = 20.0
    seed: int = 7
    drop_stream: int = 0
    drop_cmd: str = ""


class HolDemoEngine:
    """Shared HoL blocking exhibit driving side-by-side TCP single-mux and QUIC-lite."""

    def __init__(self, config: HolConfig | None = None) -> None:
        self.config = config or HolConfig()
        self.running = False
        self.paused = False
        self.finished = False
        self.elapsed = 0.0
        self.events: deque[dict[str, Any]] = deque(maxlen=60)
        self._reset_metrics()

        self._scheduler: Scheduler | None = None
        self._hook: DropHook | None = None
        self._client: Connection | None = None
        self._server: Connection | None = None
        self._sim: Simulation | None = None
        self._quic_stream_ids: list[int] = []
        self._quic_sent_times: dict[int, deque[float]] = {}
        self._quic_next_tick: int = 0
        self._quic_rx_buf: dict[int, int] = {}

        self._tcp_server: TcpServer | None = None
        self._tcp_proxy: _TcpStallProxy | None = None
        self._tcp_client: TcpMuxClient | None = None
        self._tcp_tasks: list[asyncio.Task[Any]] = []
        self._tcp_sent_order: deque[tuple[int, float]] = deque()
        self._tcp_next_tick: int = 0
        self._tcp_status: str = "idle"
        self._last_drop_pn: int | None = None
        self._loop_task: asyncio.Task[Any] | None = None
        self._drop_hold_until: float = 0.0

    def _reset_metrics(self) -> None:
        n = self.config.streams
        self.expected = max(1, int(self.config.duration / (self.config.interval_ms / 1000.0)))
        self.quic_sent = [0] * n
        self.quic_delivered = [0] * n
        self.quic_last_delivery = [0.0] * n
        self.quic_latencies: deque[float] = deque(maxlen=400)
        self.quic_timeline: deque[dict[str, Any]] = deque(maxlen=900)

        self.tcp_sent = [0] * n
        self.tcp_delivered = [0] * n
        self.tcp_last_delivery = [0.0] * n
        self.tcp_latencies: deque[float] = deque(maxlen=400)
        self.tcp_timeline: deque[dict[str, Any]] = deque(maxlen=900)

        self.drop_markers: deque[dict[str, Any]] = deque(maxlen=25)
        self.drop_count = 0
        self.elapsed = 0.0
        self.finished = False
        self._last_drop_pn = None
        self._drop_hold_until = 0.0

    def _log(self, text: str, kind: str = "info") -> None:
        self.events.append({"t": round(self.elapsed, 3), "kind": kind, "text": text})

    def _build_quic(self) -> None:
        cfg = self.config
        self._scheduler = Scheduler()
        self._quic_stream_ids = [4 * idx for idx in range(cfg.streams)]
        self._quic_sent_times = {sid: deque() for sid in self._quic_stream_ids}
        self._quic_rx_buf = {sid: 0 for sid in self._quic_stream_ids}
        self._quic_next_tick = 0

        target_sid = 4 * max(0, min(cfg.drop_stream, cfg.streams - 1))
        self._hook = DropHook(float("inf"), target_sid)
        delay_s = cfg.rtt_ms / 2000.0
        self._sim = make_pair(
            cfg.seed,
            config=Config(),
            delay=delay_s,
            rate_bps=cfg.link_mbit * 1_000_000.0,
            symmetric_rate=False,
            client_qlog=self._hook.sink(lambda _entry: None),
            scheduler=self._scheduler,
            watchdog_limit=500_000,
        )
        self._sim.link_cs.filters.append(self._hook.filter)
        self._client = self._sim.client
        self._server = self._sim.server

    async def _start_tcp(self) -> None:
        self._tcp_server = await run_server(0)
        delay_s = self.config.rtt_ms / 2000.0
        target_port = self._tcp_server.port
        if not self.config.drop_cmd:
            self._tcp_proxy = _TcpStallProxy(HOST, self._tcp_server.port, delay_s)
            target_port = await self._tcp_proxy.start()
        self._tcp_client = await TcpMuxClient.connect(HOST, target_port)
        self._tcp_sent_order.clear()
        self._tcp_next_tick = 0
        self._tcp_status = "TLS 1.3 active"
        self._tcp_tasks = [asyncio.create_task(self._tcp_read_loop(self._tcp_client))]

    async def _close_tcp(self) -> None:
        tasks, self._tcp_tasks = self._tcp_tasks, []
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        client, self._tcp_client = self._tcp_client, None
        proxy, self._tcp_proxy = self._tcp_proxy, None
        server, self._tcp_server = self._tcp_server, None
        if proxy is not None:
            await proxy.close()
        if client is not None:
            await client.close()
        if server is not None:
            await server.close()
        self._tcp_status = "stopped"

    async def _tcp_read_loop(self, client: TcpMuxClient) -> None:
        while True:
            try:
                await client.recv_arrival()
            except (asyncio.IncompleteReadError, ConnectionError, asyncio.CancelledError):
                return
            if not self._tcp_sent_order:
                continue
            stream_idx, sent_t = self._tcp_sent_order.popleft()
            now = self.elapsed
            if 0 <= stream_idx < len(self.tcp_delivered):
                self.tcp_delivered[stream_idx] += 1
                self.tcp_last_delivery[stream_idx] = now
                self.tcp_latencies.append(max(0.0, (now - sent_t) * 1000.0))
                self.tcp_timeline.append({"t": round(now, 3), "s": stream_idx})

    async def start(self) -> None:
        await self.stop()
        self._reset_metrics()
        self._build_quic()
        await self._start_tcp()
        self.running = True
        self.paused = False
        self.finished = False
        self._log(
            f"Started {self.config.streams} streams ({self.config.message_bytes} B every "
            f"{self.config.interval_ms:g} ms, RTT {self.config.rtt_ms:g} ms)",
            "start",
        )
        self._loop_task = asyncio.create_task(self._driver_loop())

    async def stop(self) -> None:
        self.running = False
        self.paused = False
        if self._loop_task is not None:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
            self._loop_task = None
        await self._close_tcp()

    def pause(self) -> None:
        if self.running:
            self.paused = True
            self._log("Paused clock", "info")

    def resume(self) -> None:
        if self.running:
            self.paused = False
            self._log("Resumed clock", "info")

    async def update_config(self, params: dict[str, Any]) -> None:
        preset = params.get("preset")
        if isinstance(preset, str) and preset in HOL_PRESETS:
            spec = HOL_PRESETS[preset]
            self.config.preset = preset
            self.config.streams = int(spec["streams"])
            self.config.message_bytes = int(spec["message_bytes"])
            self.config.interval_ms = float(spec["interval_ms"])
            self.config.duration = float(spec["duration"])
            self.config.rtt_ms = float(spec["rtt_ms"])
            self.config.link_mbit = float(spec["link_mbit"])
        if "rtt_ms" in params:
            self.config.rtt_ms = max(10.0, min(400.0, float(params["rtt_ms"])))
        if "drop_stream" in params:
            self.config.drop_stream = max(
                0, min(self.config.streams - 1, int(params["drop_stream"]))
            )
            if self._hook is not None:
                self._hook.drop_stream = 4 * self.config.drop_stream
        if params.get("restart"):
            await self.start()

    async def inject_drop(self, stream_index: int | None = None) -> dict[str, Any]:
        if not self.running or self._hook is None or self._scheduler is None:
            return {"ok": False, "message": "Start the HoL demo first"}
        if stream_index is not None:
            self.config.drop_stream = max(0, min(self.config.streams - 1, int(stream_index)))
        target_idx = self.config.drop_stream
        target_sid = 4 * target_idx

        self._hook.drop_stream = target_sid
        self._hook.drop_at_s = self._scheduler.now
        self._hook.dropped_pn = None
        self._last_drop_pn = None
        self.drop_count += 1

        tcp_note: str
        if self.config.drop_cmd:
            argv = shlex.split(self.config.drop_cmd)
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()
            tcp_note = f"TCP ran drop-cmd (exit {proc.returncode})"
        elif self._tcp_proxy is not None:
            stall_s = max(0.32, 3.2 * (self.config.rtt_ms / 1000.0))
            actual = self._tcp_proxy.trigger_stall(stall_s)
            self._drop_hold_until = self.elapsed + actual
            tcp_note = f"TCP stalled all {self.config.streams} streams ({int(actual * 1000)} ms)"
        else:
            tcp_note = "TCP drop requires --drop-cmd or userspace proxy"

        self.drop_markers.append({"t": round(self.elapsed, 3), "stream": target_idx, "pn": None})
        msg = (
            f"Injected drop #{self.drop_count}: QUIC-lite armed on stream s{target_idx} "
            f"(id {target_sid}); {tcp_note}"
        )
        self._log(msg, "drop")
        return {"ok": True, "message": msg, "stream": target_idx}

    def step_quic_to(self, target_t: float) -> None:
        """Synchronously send scheduled QUIC-lite ticks and advance to ``target_t``."""
        if self._sim is None:
            self._build_quic()
        interval_s = self.config.interval_ms / 1000.0
        payload = bytes(self.config.message_bytes)
        capped = min(target_t, self.config.duration)
        while self._quic_next_tick < self.expected and self._quic_next_tick * interval_s <= capped:
            tick_t = self._quic_next_tick * interval_s
            self._advance_quic(tick_t)
            self._send_quic_tick(payload, tick_t)
            self._quic_next_tick += 1
        self._advance_quic(capped)
        self.elapsed = capped

    async def _driver_loop(self) -> None:
        step_s = 0.025
        payload = bytes(self.config.message_bytes)
        interval_s = self.config.interval_ms / 1000.0
        last_wall = time.monotonic()

        try:
            while self.running:
                await asyncio.sleep(step_s)
                now_wall = time.monotonic()
                dt = min(0.08, now_wall - last_wall)
                last_wall = now_wall
                if self.paused:
                    continue

                self.elapsed += dt
                if self.elapsed >= self.config.duration:
                    self.elapsed = self.config.duration
                    self.finished = True
                    self.running = False
                    self._log(f"Completed {self.config.duration:g} s run", "done")
                    break

                while (
                    self._quic_next_tick < self.expected
                    and self._quic_next_tick * interval_s <= self.elapsed
                ):
                    self._send_quic_tick(payload, self._quic_next_tick * interval_s)
                    self._quic_next_tick += 1

                if self._tcp_client is not None and not self._tcp_client.is_closing:
                    wrote = False
                    while (
                        self._tcp_next_tick < self.expected
                        and self._tcp_next_tick * interval_s <= self.elapsed
                    ):
                        t_write = self.elapsed
                        for idx in range(self.config.streams):
                            self._tcp_client.write_message(idx, payload)
                            self._tcp_sent_order.append((idx, t_write))
                            self.tcp_sent[idx] += 1
                        self._tcp_next_tick += 1
                        wrote = True
                    if wrote:
                        try:
                            await self._tcp_client.drain()
                        except ConnectionError:
                            self._tcp_status = "closed"

                self._advance_quic(self.elapsed)
        except asyncio.CancelledError:
            return

    def _send_quic_tick(self, payload: bytes, send_time: float) -> None:
        if self._client is None or self._scheduler is None:
            return
        for idx, sid in enumerate(self._quic_stream_ids):
            self._client.send(sid, payload)
            self._quic_sent_times[sid].append(send_time)
            self.quic_sent[idx] += 1

    def _advance_quic(self, target_t: float) -> None:
        if self._sim is None or self._server is None or self._scheduler is None:
            return
        self._sim.advance_to(target_t)

        msg_size = self.config.message_bytes
        pending_events = self._sim.drain_server_events()
        self._sim.drain_client_events()
        for event in pending_events:
            if isinstance(event, StreamData):
                sid = event.stream_id
                idx = sid // 4
                if 0 <= idx < len(self.quic_delivered):
                    self._quic_rx_buf[sid] = self._quic_rx_buf.get(sid, 0) + len(event.data)
                    while self._quic_rx_buf[sid] >= msg_size:
                        self._quic_rx_buf[sid] -= msg_size
                        self.quic_delivered[idx] += 1
                        self.quic_last_delivery[idx] = self._scheduler.now
                        sent_q = self._quic_sent_times.get(sid)
                        if sent_q:
                            sent_t = sent_q.popleft()
                            self.quic_latencies.append(
                                max(0.0, (self._scheduler.now - sent_t) * 1000.0)
                            )
                        self.quic_timeline.append({"t": round(self._scheduler.now, 3), "s": idx})

        if (
            self._hook is not None
            and self._hook.dropped_pn is not None
            and self._hook.dropped_pn != self._last_drop_pn
        ):
            self._last_drop_pn = self._hook.dropped_pn
            if self.drop_markers:
                self.drop_markers[-1]["pn"] = self._hook.dropped_pn

    def drop_report(self) -> str:
        """One-line drop status for TUI subtitles."""
        if self._hook is None or self._hook.dropped_pn is None:
            return "no drop yet (press d)"
        dropped_at = self._hook.dropped_at
        at_str = f"{dropped_at:.2f}s" if dropped_at is not None else "?"
        return (
            f"dropped pn={self._hook.dropped_pn} (stream {self._hook.drop_stream}) "
            f"at t={at_str}"
        )

    def snapshot(self) -> dict[str, Any]:
        stall_threshold = max(0.22, 2.5 * (self.config.interval_ms / 1000.0))
        tcp_stalled = [
            (
                self.running
                and not self.paused
                and self.tcp_sent[i] > self.tcp_delivered[i]
                and (
                    self.elapsed < self._drop_hold_until
                    or (self.elapsed - self.tcp_last_delivery[i]) > stall_threshold
                )
            )
            for i in range(self.config.streams)
        ]
        quic_stalled = [
            (
                self.running
                and not self.paused
                and self.quic_sent[i] > self.quic_delivered[i]
                and (self.elapsed - self.quic_last_delivery[i]) > stall_threshold
            )
            for i in range(self.config.streams)
        ]
        cutoff = max(0.0, self.elapsed - 12.0)
        tcp_pts = [p for p in self.tcp_timeline if p["t"] >= cutoff]
        quic_pts = [p for p in self.quic_timeline if p["t"] >= cutoff]
        drops = [d for d in self.drop_markers if d["t"] >= cutoff]

        tcp_mode = "iptables (--drop-cmd)" if self.config.drop_cmd else "Userspace TCP stall proxy"
        return {
            "running": self.running,
            "paused": self.paused,
            "finished": self.finished,
            "elapsed": round(self.elapsed, 2),
            "duration": self.config.duration,
            "expected": self.expected,
            "preset": self.config.preset,
            "presets": {k: v["label"] for k, v in HOL_PRESETS.items()},
            "streams": self.config.streams,
            "rtt_ms": self.config.rtt_ms,
            "interval_ms": self.config.interval_ms,
            "message_bytes": self.config.message_bytes,
            "drop_stream": self.config.drop_stream,
            "drop_count": self.drop_count,
            "last_dropped_pn": self._last_drop_pn,
            "tcp_mode_badge": tcp_mode,
            "quic_mode_badge": "Real quiclite.Connection (tools.sim)",
            "tcp": {
                "status": self._tcp_status,
                "sent": list(self.tcp_sent),
                "delivered": list(self.tcp_delivered),
                "stalled": tcp_stalled,
                "stalled_count": sum(1 for flag in tcp_stalled if flag),
                "p50_ms": _pct(list(self.tcp_latencies), 50),
                "p99_ms": _pct(list(self.tcp_latencies), 99),
                "timeline": tcp_pts[-360:],
            },
            "quic": {
                "sent": list(self.quic_sent),
                "delivered": list(self.quic_delivered),
                "stalled": quic_stalled,
                "stalled_count": sum(1 for flag in quic_stalled if flag),
                "p50_ms": _pct(list(self.quic_latencies), 50),
                "p99_ms": _pct(list(self.quic_latencies), 99),
                "timeline": quic_pts[-360:],
            },
            "drops": drops,
            "events": list(self.events)[-10:],
        }
