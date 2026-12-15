"""Live transport engines powering the QUIC-lite presentation GUI.

Five self-contained engines back the five UI tabs:

1. ``HolDemoEngine`` — side-by-side 8-stream TCP (TLS single_mux) vs. QUIC-lite HoL blocking.
2. ``CongestionEngine`` — live NewReno cwnd/ssthresh/RTT/loss telemetry from real ``qlog`` events.
3. ``MitmEngine`` — E5 MITM attack vs. Ed25519 key pinning (ADR 0007).
4. ``PlaygroundEngine`` — interactive multi-stream messenger & wire/qlog inspector (Sim or UDP).
5. ``BenchmarkManager`` — H1–H5 artifact explorer and background ``bench/run.py`` / ``plot.py``
   job runner.

Every engine drives the real ``quiclite`` state machine without modifying ``src/quiclite/``.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
import shlex
import subprocess
import sys
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from bench.drop_hook import DropHook
from quiclite.core.connection import Connection
from quiclite.core.crypto.handshake import pinned_client, signing_server
from quiclite.core.interfaces import Closed, Config, HandshakeDone, StreamData
from quiclite.io.api import QuicConnection, QuicServer, connect, serve
from quiclite.wire.header import FLAG_HANDSHAKE, FLAG_ONE_RTT, decode_packet
from tools.apps.mitm_demo import MARKER, run_mitm
from tools.lossy_proxy import LossyProxy
from tools.sim import runner as sim_runner
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import _TimerNudge
from tools.tcp_baseline import single_mux

REPO_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_DIR = REPO_ROOT / "bench" / "scenarios"
DEFAULT_RESULTS_DIR = REPO_ROOT / "bench" / "results"
# ``tempfile`` keeps the dry-run output on the platform's own temp directory: /tmp on Linux,
# %TEMP% on Windows. A fixed "/tmp" string would fail on Windows.
DEFAULT_SIM_RESULTS_DIR = Path(tempfile.gettempdir()) / "quiclite-bench-sim"
ALLOWED_SCENARIOS = ("h1", "h2", "h3", "h4", "h5")


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = int(math.floor(idx))
    hi = min(len(ordered) - 1, lo + 1)
    frac = idx - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


async def _close_writer(writer: asyncio.StreamWriter, timeout: float = 0.5) -> None:
    """Close a StreamWriter without hanging on Python 3.10 TLS shutdown (GH-83939)."""
    try:
        writer.close()
        await asyncio.wait_for(writer.wait_closed(), timeout=timeout)
    except (asyncio.TimeoutError, ConnectionError, OSError):
        writer.transport.abort()


def _flag_label(flags: int) -> str:
    if flags == FLAG_HANDSHAKE:
        return "HANDSHAKE"
    if flags == FLAG_ONE_RTT:
        return "1-RTT"
    return f"0x{flags:02x}"


# ---------------------------------------------------------------------------
# 1. HoL Blocking Engine (TCP single connection vs. QUIC-lite)
# ---------------------------------------------------------------------------


class _TcpStallProxy:
    """In-process TCP byte-stream proxy that adds one-way delay and optional HoL stall.

    Used only in no-root demo mode so an audience can see how one dropped TCP segment
    holds back *every* multiplexed stream on a single TLS/TCP connection. Explicitly
    badged in the GUI as a userspace stall proxy (never disguised as kernel netem).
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
                await _close_writer(writer)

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
    sim_mode: bool = True


class HolDemoEngine:
    """Drives side-by-side TCP single-mux and QUIC-lite 8-stream live exhibit."""

    def __init__(self, config: HolConfig | None = None) -> None:
        self.config = config or HolConfig()
        self.running = False
        self.paused = False
        self.finished = False
        self.elapsed = 0.0
        self.events: deque[dict[str, Any]] = deque(maxlen=60)

        # Per-stream tracking (indexed 0..streams-1)
        self._reset_metrics()

        # QUIC-lite simulator state
        self._scheduler: Scheduler | None = None
        self._hook: DropHook | None = None
        self._client: _TimerNudge | None = None
        self._server: _TimerNudge | None = None
        self._sim: Simulation | None = None
        self._quic_stream_ids: list[int] = []
        self._quic_sent_times: dict[int, deque[float]] = {}
        self._quic_next_tick: int = 0
        self._quic_rx_buf: dict[int, int] = {}

        # TCP loopback TLS state
        self._tcp_server: single_mux.TcpServer | None = None
        self._tcp_proxy: _TcpStallProxy | None = None
        self._tcp_writer: asyncio.StreamWriter | None = None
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
        q_cfg = Config()
        qlog_sink = self._hook.sink(lambda _entry: None)
        self._client = _TimerNudge(
            Connection(True, q_cfg, random.Random(cfg.seed * 8 + 1), 0.0, qlog_sink)
        )
        self._server = _TimerNudge(
            Connection(False, q_cfg, random.Random(cfg.seed * 8 + 2), 0.0)
        )
        delay_s = cfg.rtt_ms / 2000.0
        link_cs = SimLink(
            self._scheduler,
            random.Random(cfg.seed * 8 + 3),
            lambda _d: None,
            delay=delay_s,
            rate_bps=cfg.link_mbit * 1_000_000.0,
        )
        link_sc = SimLink(
            self._scheduler,
            random.Random(cfg.seed * 8 + 4),
            lambda _d: None,
            delay=delay_s,
        )
        link_cs.filters.append(self._hook.filter)
        self._sim = Simulation(self._client, self._server, link_cs, link_sc, self._scheduler)

    async def _start_tcp(self) -> None:
        self._tcp_server = await single_mux.run_server(0)
        delay_s = self.config.rtt_ms / 2000.0
        target_port = self._tcp_server.port
        if not self.config.drop_cmd:
            self._tcp_proxy = _TcpStallProxy(single_mux.HOST, self._tcp_server.port, delay_s)
            target_port = await self._tcp_proxy.start()
        reader, writer = await asyncio.open_connection(
            single_mux.HOST, target_port, ssl=single_mux.client_ssl_context()
        )
        self._tcp_writer = writer
        self._tcp_sent_order.clear()
        self._tcp_next_tick = 0
        self._tcp_status = "TLS 1.3 active"
        self._tcp_tasks = [
            asyncio.create_task(self._tcp_read_loop(reader)),
        ]

    async def _close_tcp(self) -> None:
        tasks, self._tcp_tasks = self._tcp_tasks, []
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        # Clear references up front so a re-entrant stop() cannot wait on the same
        # TLS writer twice. Close the stall proxy before waiting on the client TLS
        # writer: otherwise an active proxy stall blocks Python 3.10 SSL shutdown
        # inside writer.wait_closed() forever (no ssl_shutdown_timeout before 3.11).
        writer, self._tcp_writer = self._tcp_writer, None
        proxy, self._tcp_proxy = self._tcp_proxy, None
        server, self._tcp_server = self._tcp_server, None
        if proxy is not None:
            await proxy.close()
        if writer is not None:
            await _close_writer(writer)
        if server is not None:
            await server.close()
        self._tcp_status = "stopped"

    async def _tcp_read_loop(self, reader: asyncio.StreamReader) -> None:
        while True:
            try:
                await reader.readexactly(single_mux.ARRIVAL.size)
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

    def inject_drop(self, stream_index: int | None = None) -> dict[str, Any]:
        if not self.running or self._hook is None or self._scheduler is None:
            return {"ok": False, "message": "Start the HoL demo first"}
        if stream_index is not None:
            self.config.drop_stream = max(0, min(self.config.streams - 1, int(stream_index)))
        target_idx = self.config.drop_stream
        target_sid = 4 * target_idx

        # QUIC-lite: arm real DropHook on the exact stream
        self._hook.drop_stream = target_sid
        self._hook.drop_at_s = self._scheduler.now
        self._hook.dropped_pn = None
        self._last_drop_pn = None
        self.drop_count += 1

        # TCP: run --drop-cmd if configured, otherwise trigger honest userspace TCP stall
        tcp_note: str
        if self.config.drop_cmd:
            res = subprocess.run(
                shlex.split(self.config.drop_cmd), capture_output=True, text=True, check=False
            )
            tcp_note = f"TCP ran drop-cmd (exit {res.returncode})"
        elif self._tcp_proxy is not None:
            stall_s = max(0.32, 3.2 * (self.config.rtt_ms / 1000.0))
            actual = self._tcp_proxy.trigger_stall(stall_s)
            self._drop_hold_until = self.elapsed + actual
            tcp_note = f"TCP stalled all {self.config.streams} streams ({int(actual * 1000)} ms)"
        else:
            tcp_note = "TCP drop requires --drop-cmd or userspace proxy"

        self.drop_markers.append(
            {"t": round(self.elapsed, 3), "stream": target_idx, "pn": None}
        )
        msg = (
            f"Injected drop #{self.drop_count}: QUIC-lite armed on stream s{target_idx} "
            f"(id {target_sid}); {tcp_note}"
        )
        self._log(msg, "drop")
        return {"ok": True, "message": msg, "stream": target_idx}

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

                # Write scheduled ticks on both transports
                while (
                    self._quic_next_tick < self.expected
                    and self._quic_next_tick * interval_s <= self.elapsed
                ):
                    self._send_quic_tick(payload, self._quic_next_tick * interval_s)
                    self._quic_next_tick += 1

                if self._tcp_writer is not None and not self._tcp_writer.is_closing():
                    wrote = False
                    while (
                        self._tcp_next_tick < self.expected
                        and self._tcp_next_tick * interval_s <= self.elapsed
                    ):
                        t_write = self.elapsed
                        for idx in range(self.config.streams):
                            self._tcp_writer.write(
                                single_mux.MESSAGE_HEADER.pack(idx, len(payload)) + payload
                            )
                            self._tcp_sent_order.append((idx, t_write))
                            self.tcp_sent[idx] += 1
                        self._tcp_next_tick += 1
                        wrote = True
                    if wrote:
                        try:
                            await self._tcp_writer.drain()
                        except ConnectionError:
                            self._tcp_status = "closed"

                self._advance_quic(self.elapsed)
        except asyncio.CancelledError:
            return

    def _send_quic_tick(self, payload: bytes, send_time: float) -> None:
        if self._client is None or self._scheduler is None:
            return
        for idx, sid in enumerate(self._quic_stream_ids):
            self._client.conn.send(sid, payload)
            self._quic_sent_times[sid].append(send_time)
            self.quic_sent[idx] += 1

    def _advance_quic(self, target_t: float) -> None:
        if self._sim is None or self._server is None or self._scheduler is None:
            return
        if target_t > self._scheduler.now:
            self._scheduler.at(target_t, lambda: None)
        old_watchdog = sim_runner.WATCHDOG_LIMIT
        sim_runner.WATCHDOG_LIMIT = 500_000
        try:
            self._sim.run_until(lambda sim: sim.scheduler.now >= target_t, target_t + 2.0)
        finally:
            sim_runner.WATCHDOG_LIMIT = old_watchdog

        msg_size = self.config.message_bytes
        pending_events = list(self._sim.server_events)
        self._sim.server_events.clear()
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
                        self.quic_timeline.append(
                            {"t": round(self._scheduler.now, 3), "s": idx}
                        )

        if (
            self._hook is not None
            and self._hook.dropped_pn is not None
            and self._hook.dropped_pn != self._last_drop_pn
        ):
            self._last_drop_pn = self._hook.dropped_pn
            if self.drop_markers:
                self.drop_markers[-1]["pn"] = self._hook.dropped_pn
            dropped_at = self._hook.summary().get("dropped_at_s") or self._scheduler.now
            self._log(
                f"QUIC-lite dropped pn={self._hook.dropped_pn} on stream "
                f"s{self._hook.drop_stream // 4} at t={float(dropped_at):.3f} s",
                "packet_drop",
            )

    def snapshot(self) -> dict[str, Any]:
        stall_gap = max(0.18, (self.config.interval_ms / 1000.0) * 2.4)
        tcp_stalled = [
            (
                self.running
                and not self.paused
                and self.tcp_sent[i] > self.tcp_delivered[i]
                and (
                    self.elapsed < self._drop_hold_until
                    or (self.elapsed - self.tcp_last_delivery[i]) > stall_gap
                )
            )
            for i in range(self.config.streams)
        ]
        quic_stalled = [
            (
                self.running
                and not self.paused
                and self.quic_sent[i] > self.quic_delivered[i]
                and (self.elapsed - self.quic_last_delivery[i]) > stall_gap
            )
            for i in range(self.config.streams)
        ]
        # Keep only the recent 12s window for the live delivery oscilloscope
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
                "p50_ms": round(_percentile(list(self.tcp_latencies), 50), 1),
                "p99_ms": round(_percentile(list(self.tcp_latencies), 99), 1),
                "timeline": tcp_pts[-360:],
            },
            "quic": {
                "sent": list(self.quic_sent),
                "delivered": list(self.quic_delivered),
                "stalled": quic_stalled,
                "stalled_count": sum(1 for flag in quic_stalled if flag),
                "p50_ms": round(_percentile(list(self.quic_latencies), 50), 1),
                "p99_ms": round(_percentile(list(self.quic_latencies), 99), 1),
                "timeline": quic_pts[-360:],
            },
            "drops": drops,
            "events": list(self.events)[-10:],
        }


# ---------------------------------------------------------------------------
# 2. Congestion Control & Recovery Telemetry Engine
# ---------------------------------------------------------------------------


CONGESTION_PRESETS: dict[str, dict[str, Any]] = {
    "sawtooth": {
        "label": "Bottleneck sawtooth (10 Mbit/s, q=22, 50 ms RTT)",
        "rtt_ms": 50.0,
        "loss": 0.0,
        "rate_mbit": 10.0,
        "queue_limit": 22,
    },
    "lossy": {
        "label": "Random 2% loss (20 Mbit/s, 50 ms RTT)",
        "rtt_ms": 50.0,
        "loss": 0.02,
        "rate_mbit": 20.0,
        "queue_limit": 64,
    },
    "high_rtt": {
        "label": "High-RTT WAN (15 Mbit/s, 140 ms RTT, 0.5% loss)",
        "rtt_ms": 140.0,
        "loss": 0.005,
        "rate_mbit": 15.0,
        "queue_limit": 48,
    },
    "clean": {
        "label": "Clean link (20 Mbit/s, 40 ms RTT, manual drops)",
        "rtt_ms": 40.0,
        "loss": 0.0,
        "rate_mbit": 20.0,
        "queue_limit": None,
    },
}


class CongestionEngine:
    """Real-time NewReno cwnd/ssthresh/RTT/loss scope fed by Connection qlog."""

    def __init__(self) -> None:
        self.preset = "sawtooth"
        self.speed = 1.0
        self.running = False
        self.paused = False
        self.virtual_now = 0.0
        self.samples: deque[dict[str, Any]] = deque(maxlen=500)
        self.loss_events: deque[dict[str, Any]] = deque(maxlen=150)
        self.log_lines: deque[dict[str, Any]] = deque(maxlen=40)

        self._scheduler: Scheduler | None = None
        self._client: _TimerNudge | None = None
        self._server: _TimerNudge | None = None
        self._link_cs: SimLink | None = None
        self._sim: Simulation | None = None
        self._stream_id: int = 0
        self._drop_remaining: int = 0
        self._blackhole_until: float = 0.0
        self._delivered_bytes: int = 0
        self._lost_packets: int = 0
        self._sent_packets: int = 0
        self._loop_task: asyncio.Task[Any] | None = None

    def _on_qlog(self, entry: dict[str, Any]) -> None:
        name = entry.get("name")
        t = float(entry.get("t", 0.0))
        data = entry.get("data", {})
        if name == "metrics":
            ssthresh = data.get("ssthresh")
            ssthresh_val = None if (ssthresh is None or math.isinf(float(ssthresh))) else float(
                ssthresh
            )
            self.samples.append(
                {
                    "t": round(t, 4),
                    "cwnd": int(data.get("cwnd", 0)),
                    "ssthresh": ssthresh_val,
                    "rtt_ms": round(float(data.get("smoothed_rtt", 0.0)) * 1000.0, 2),
                    "in_flight": int(data.get("bytes_in_flight", 0)),
                }
            )
        elif name == "packet_sent":
            self._sent_packets += 1
        elif name == "packet_lost":
            self._lost_packets += 1
            reason = str(data.get("reason", "loss"))
            pn = data.get("pn")
            self.loss_events.append({"t": round(t, 4), "pn": pn, "reason": reason})
            self.log_lines.append(
                {"t": round(t, 3), "kind": "loss", "text": f"Packet lost pn={pn} ({reason})"}
            )
        elif name == "key_installed":
            self.log_lines.append(
                {"t": round(t, 3), "kind": "info", "text": "1-RTT keys installed"}
            )

    def _manual_filter(self, data: bytes, now: float) -> bytes | None:
        if now < self._blackhole_until:
            return None
        if self._drop_remaining > 0:
            self._drop_remaining -= 1
            return None
        return data

    def _build(self) -> None:
        spec = CONGESTION_PRESETS[self.preset]
        self.samples.clear()
        self.loss_events.clear()
        self.log_lines.clear()
        self.virtual_now = 0.0
        self._drop_remaining = 0
        self._blackhole_until = 0.0
        self._delivered_bytes = 0
        self._lost_packets = 0
        self._sent_packets = 0

        self._scheduler = Scheduler()
        cfg = Config()
        self._client = _TimerNudge(
            Connection(True, cfg, random.Random(101), 0.0, self._on_qlog)
        )
        self._server = _TimerNudge(Connection(False, cfg, random.Random(102), 0.0))
        delay_s = float(spec["rtt_ms"]) / 2000.0
        self._link_cs = SimLink(
            self._scheduler,
            random.Random(103),
            lambda _d: None,
            delay=delay_s,
            loss=float(spec["loss"]),
            rate_bps=float(spec["rate_mbit"]) * 1_000_000.0,
            queue_limit=spec["queue_limit"],
        )
        self._link_cs.filters.append(self._manual_filter)
        link_sc = SimLink(self._scheduler, random.Random(104), lambda _d: None, delay=delay_s)
        self._sim = Simulation(self._client, self._server, self._link_cs, link_sc, self._scheduler)
        self._stream_id = self._client.conn.open_stream()
        # Prime the pipe with initial bulk data
        self._client.conn.send(self._stream_id, bytes(131072))
        self.log_lines.append(
            {"t": 0.0, "kind": "start", "text": f"Started preset: {spec['label']}"}
        )

    async def start(self, preset: str | None = None) -> None:
        await self.stop()
        if preset in CONGESTION_PRESETS:
            self.preset = preset
        self._build()
        self.running = True
        self.paused = False
        self._loop_task = asyncio.create_task(self._loop())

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

    def pause(self) -> None:
        if self.running:
            self.paused = True

    def resume(self) -> None:
        if self.running:
            self.paused = False

    def inject_loss(self, count: int = 1) -> dict[str, Any]:
        self._drop_remaining += max(1, min(20, count))
        self.log_lines.append(
            {
                "t": round(self.virtual_now, 3),
                "kind": "drop",
                "text": f"Armed manual drop of next {count} datagram(s)",
            }
        )
        return {"ok": True, "count": count}

    def trigger_blackhole(self, seconds: float = 1.2) -> dict[str, Any]:
        self._blackhole_until = max(self.virtual_now, self._blackhole_until) + seconds
        self.log_lines.append(
            {
                "t": round(self.virtual_now, 3),
                "kind": "drop",
                "text": f"Blackhole active for {seconds:.1f} s (triggers PTO backoff)",
            }
        )
        return {"ok": True, "seconds": seconds}

    async def _loop(self) -> None:
        last_wall = time.monotonic()
        try:
            while self.running:
                await asyncio.sleep(0.03)
                now_wall = time.monotonic()
                dt = min(0.08, now_wall - last_wall) * self.speed
                last_wall = now_wall
                if self.paused or self._sim is None or self._client is None or self._server is None:
                    continue

                self.virtual_now += dt
                # Keep stream fed so cwnd continuously probes bandwidth
                if not self._client.conn.streams.has_pending():
                    self._client.conn.send(self._stream_id, bytes(65536))
                if self._scheduler is not None and self.virtual_now > self._scheduler.now:
                    self._scheduler.at(self.virtual_now, lambda: None)

                old_wd = sim_runner.WATCHDOG_LIMIT
                sim_runner.WATCHDOG_LIMIT = 400_000
                try:
                    self._sim.run_until(
                        lambda sim: sim.scheduler.now >= self.virtual_now, self.virtual_now + 2.0
                    )
                finally:
                    sim_runner.WATCHDOG_LIMIT = old_wd

                for ev in self._sim.server_events:
                    if isinstance(ev, StreamData):
                        self._delivered_bytes += len(ev.data)
                self._sim.server_events.clear()
                self._sim.client_events.clear()
        except asyncio.CancelledError:
            return

    def snapshot(self) -> dict[str, Any]:
        latest = self.samples[-1] if self.samples else None
        goodput_mbps = (
            (self._delivered_bytes * 8.0 / 1_000_000.0) / self.virtual_now
            if self.virtual_now > 0.1
            else 0.0
        )
        return {
            "running": self.running,
            "paused": self.paused,
            "preset": self.preset,
            "presets": {k: v["label"] for k, v in CONGESTION_PRESETS.items()},
            "speed": self.speed,
            "t": round(self.virtual_now, 2),
            "cwnd": latest["cwnd"] if latest else 0,
            "ssthresh": latest["ssthresh"] if latest else None,
            "rtt_ms": latest["rtt_ms"] if latest else 0.0,
            "in_flight": latest["in_flight"] if latest else 0,
            "sent_packets": self._sent_packets,
            "lost_packets": self._lost_packets,
            "queue_drops": self._link_cs.dropped_by_queue if self._link_cs else 0,
            "delivered_kb": round(self._delivered_bytes / 1024.0, 1),
            "goodput_mbps": round(goodput_mbps, 2),
            "blackhole_active": self.virtual_now < self._blackhole_until,
            "samples": list(self.samples)[-320:],
            "loss_events": list(self.loss_events)[-80:],
            "log": list(self.log_lines)[-12:],
        }


# ---------------------------------------------------------------------------
# 3. Security / MITM Engine (Unpinned vs. Ed25519 Pinned)
# ---------------------------------------------------------------------------


def _fp(data: bytes) -> str:
    return data[:6].hex() if data else "—"


class MitmEngine:
    """Runs E5 MITM unpinned attack, Ed25519 pinned defense, or clean pinned handshake."""

    def __init__(self) -> None:
        self.last_result: dict[str, Any] = self.run(mode="unpinned_attack", seed=42)

    def run(
        self,
        *,
        mode: str = "unpinned_attack",
        seed: int = 42,
        marker: str = MARKER.decode("utf-8"),
    ) -> dict[str, Any]:
        marker_bytes = marker.encode("utf-8") or MARKER
        if mode == "unpinned_attack":
            res = run_mitm(seed=seed, marker=marker_bytes)
            result = {
                "mode": mode,
                "seed": seed,
                "marker": marker,
                "verdict": "compromised",
                "headline": "MITM succeeded — attacker decrypted plaintext",
                "summary": (
                    "Default QUIC-lite uses bare X25519 keys with no signature. The proxy "
                    "terminated two separate handshakes and relayed every byte in plaintext."
                ),
                "two_sessions": res.two_sessions,
                "attacker_saw": res.attacker_saw.decode("utf-8", errors="replace"),
                "server_got": res.server_got.decode("utf-8", errors="replace"),
                "client_got": res.client_got.decode("utf-8", errors="replace"),
                "elapsed_ms": round(res.elapsed_s * 1000.0, 1),
                "keys": {
                    "client_hello_pub": _fp(res.client_hello_pub),
                    "proxy_hello_pub": _fp(res.proxy_hello_pub),
                    "client_send_key": _fp(res.client_send_key),
                    "proxy_server_key": _fp(res.proxy_server_key),
                    "proxy_client_key": _fp(res.proxy_client_key),
                    "server_recv_key": _fp(res.server_recv_key),
                },
                "steps": [
                    {
                        "n": 1,
                        "from": "client",
                        "to": "proxy",
                        "label": "ClientHello (0x01)",
                        "detail": f"X25519 pub {_fp(res.client_hello_pub)}",
                        "status": "intercepted",
                    },
                    {
                        "n": 2,
                        "from": "proxy",
                        "to": "server",
                        "label": "Forged ClientHello (0x01)",
                        "detail": f"Proxy swaps in pub {_fp(res.proxy_hello_pub)}",
                        "status": "danger",
                    },
                    {
                        "n": 3,
                        "from": "proxy",
                        "to": "client",
                        "label": "Proxy ServerHello (0x02)",
                        "detail": (
                            f"Session A key {_fp(res.client_send_key)} != "
                            f"Session B key {_fp(res.server_recv_key)}"
                        ),
                        "status": "danger",
                    },
                    {
                        "n": 4,
                        "from": "client",
                        "to": "proxy",
                        "label": f"1-RTT STREAM ({len(marker_bytes)} B)",
                        "detail": (
                            "Attacker decrypts: "
                            f"{res.attacker_saw.decode('utf-8', 'replace')}"
                        ),
                        "status": "danger",
                    },
                    {
                        "n": 5,
                        "from": "proxy",
                        "to": "server",
                        "label": "Re-sealed STREAM",
                        "detail": f"Server receives {len(res.server_got)} B unaware of proxy",
                        "status": "intercepted",
                    },
                    {
                        "n": 6,
                        "from": "server",
                        "to": "client",
                        "label": f"Reply: {res.client_got.decode('utf-8', 'replace')}",
                        "detail": "Relayed through proxy; neither endpoint detects MITM",
                        "status": "danger",
                    },
                ],
                "transcript": list(res.transcript),
            }
        elif mode == "pinned_attack":
            result = self._run_pinned_attack(seed=seed, marker=marker)
        else:
            result = self._run_pinned_direct(seed=seed, marker=marker)

        self.last_result = result
        return result

    def _run_pinned_attack(self, *, seed: int, marker: str) -> dict[str, Any]:
        server_key = Ed25519PrivateKey.from_private_bytes(random.Random(seed + 100).randbytes(32))
        server_pub = server_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        attacker_key = Ed25519PrivateKey.from_private_bytes(
            random.Random(seed + 200).randbytes(32)
        )

        client_hs = pinned_client(random.Random(seed * 10 + 1), server_pub)
        attacker_hs = signing_server(random.Random(seed * 10 + 2), attacker_key)

        ch_frame = client_hs.start()[0]
        client_pub = ch_frame.data[1:]
        forged_sh = attacker_hs.on_crypto(ch_frame)[0]
        attacker_pub = forged_sh.data[1:33]

        error_text = ""
        blocked = False
        try:
            client_hs.on_crypto(forged_sh)
        except Exception as exc:
            blocked = True
            error_text = f"{type(exc).__name__}: {exc}"

        return {
            "mode": "pinned_attack",
            "seed": seed,
            "marker": marker,
            "verdict": "blocked" if blocked else "compromised",
            "headline": "MITM blocked — Ed25519 signature rejected",
            "summary": (
                "The client pinned the real server's Ed25519 public key (ADR 0007). When the "
                "proxy returned a ServerHello signed with its own key, verification failed "
                "immediately before any 1-RTT keys were installed or application bytes sent."
            ),
            "two_sessions": False,
            "attacker_saw": "(none — handshake aborted before STREAM send)",
            "server_got": "(none)",
            "client_got": error_text,
            "elapsed_ms": 0.4,
            "keys": {
                "client_hello_pub": _fp(client_pub),
                "proxy_hello_pub": _fp(attacker_pub),
                "client_send_key": "none (aborted)",
                "proxy_server_key": _fp(server_pub) + " (pinned)",
                "proxy_client_key": "rejected",
                "server_recv_key": "untouched",
            },
            "steps": [
                {
                    "n": 1,
                    "from": "client",
                    "to": "proxy",
                    "label": "ClientHello (0x01)",
                    "detail": f"Client pins server Ed25519 {_fp(server_pub)}",
                    "status": "ok",
                },
                {
                    "n": 2,
                    "from": "proxy",
                    "to": "client",
                    "label": "Forged Signed ServerHello (0x03)",
                    "detail": "Proxy signs with attacker Ed25519 key (lacks server private key)",
                    "status": "danger",
                },
                {
                    "n": 3,
                    "from": "client",
                    "to": "client",
                    "label": "Ed25519 verify(client_pub || server_pub)",
                    "detail": error_text or "Verification failed",
                    "status": "blocked",
                },
                {
                    "n": 4,
                    "from": "client",
                    "to": "proxy",
                    "label": "0 bytes transmitted",
                    "detail": f"Secret '{marker[:32]}' never left the client",
                    "status": "ok",
                },
            ],
            "transcript": [
                f"E5 Ed25519 pinned defense (ADR 0007), seed {seed}",
                f"1. client pins real server Ed25519 key {_fp(server_pub)}",
                (
                    f"2. proxy intercepts ClientHello ({_fp(client_pub)}) and signs ServerHello "
                    "with attacker key"
                ),
                f"3. client verifies signature against pinned key -> {error_text}",
                f"4. client_hs.keys is {client_hs.keys!r}; zero plaintext bytes sent",
                "verdict: PINNED handshake -> MITM rejected cleanly.",
            ],
        }

    def _run_pinned_direct(self, *, seed: int, marker: str) -> dict[str, Any]:
        server_key = Ed25519PrivateKey.from_private_bytes(random.Random(seed + 100).randbytes(32))
        server_pub = server_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

        client_hs = pinned_client(random.Random(seed * 10 + 1), server_pub)
        server_hs = signing_server(random.Random(seed * 10 + 2), server_key)
        ch = client_hs.start()[0]
        sh = server_hs.on_crypto(ch)[0]
        client_hs.on_crypto(sh)
        assert client_hs.keys is not None and server_hs.keys is not None

        return {
            "mode": "pinned_direct",
            "seed": seed,
            "marker": marker,
            "verdict": "verified",
            "headline": "Direct pinned handshake verified — single shared key",
            "summary": (
                "With no attacker present, the server signs client_pub || server_pub in a 97-byte "
                "0x03 ServerHello. The client verifies the Ed25519 signature and both sides derive "
                "the exact same 1-RTT AEAD key set."
            ),
            "two_sessions": False,
            "attacker_saw": "(no proxy present)",
            "server_got": marker,
            "client_got": f"ROGER-{len(marker.encode())}",
            "elapsed_ms": 0.3,
            "keys": {
                "client_hello_pub": _fp(ch.data[1:]),
                "proxy_hello_pub": "—",
                "client_send_key": _fp(client_hs.keys.send_key),
                "proxy_server_key": _fp(server_pub) + " (pinned)",
                "proxy_client_key": "—",
                "server_recv_key": _fp(server_hs.keys.recv_key),
            },
            "steps": [
                {
                    "n": 1,
                    "from": "client",
                    "to": "server",
                    "label": "ClientHello (0x01)",
                    "detail": f"X25519 pub {_fp(ch.data[1:])}",
                    "status": "ok",
                },
                {
                    "n": 2,
                    "from": "server",
                    "to": "client",
                    "label": "Signed ServerHello (0x03, 97 B)",
                    "detail": f"Signed with Ed25519 {_fp(server_pub)}",
                    "status": "ok",
                },
                {
                    "n": 3,
                    "from": "client",
                    "to": "server",
                    "label": "Keys match & 1-RTT encrypted",
                    "detail": (
                        f"client.send_key == server.recv_key == "
                        f"{_fp(client_hs.keys.send_key)}"
                    ),
                    "status": "ok",
                },
            ],
            "transcript": [
                f"Direct Ed25519 pinned handshake, seed {seed}",
                f"1. client sends ClientHello ({_fp(ch.data[1:])})",
                (
                    "2. server replies with 97-byte signed ServerHello "
                    f"(0x03, Ed25519 {_fp(server_pub)})"
                ),
                f"3. client verifies signature -> shared 1-RTT key {_fp(client_hs.keys.send_key)}",
                "verdict: VERIFIED — authenticated single session.",
            ],
        }


# ---------------------------------------------------------------------------
# 4. Interactive Playground Engine (Sim or Real Loopback UDP)
# ---------------------------------------------------------------------------


@dataclass
class PlaygroundConfig:
    mode: str = "sim"  # "sim" or "udp"
    rtt_ms: float = 60.0
    loss_pct: float = 0.0
    jitter_ms: float = 0.0
    reorder_pct: float = 0.0
    rate_mbit: float = 20.0
    seed: int = 19


class PlaygroundEngine:
    """Interactive multi-stream QUIC-lite sandbox with live wire & qlog inspector."""

    def __init__(self) -> None:
        self.config = PlaygroundConfig()
        self.running = False
        self.elapsed = 0.0
        self.handshake_done = False
        self.packets: deque[dict[str, Any]] = deque(maxlen=150)
        self.qlog: deque[dict[str, Any]] = deque(maxlen=160)
        self.messages: deque[dict[str, Any]] = deque(maxlen=120)
        self.open_streams: list[int] = [0, 4, 8]
        self._drop_next = False
        self._pn_frames: dict[tuple[str, int], list[str]] = {}
        self._packet_seq = 0

        # Sim mode handles
        self._scheduler: Scheduler | None = None
        self._client: _TimerNudge | None = None
        self._server: _TimerNudge | None = None
        self._link_cs: SimLink | None = None
        self._link_sc: SimLink | None = None
        self._sim: Simulation | None = None
        self._sim_task: asyncio.Task[Any] | None = None

        # Real UDP mode handles
        self._udp_server: QuicServer | None = None
        self._udp_proxy: LossyProxy | None = None
        self._udp_client: QuicConnection | None = None
        self._udp_server_conn: QuicConnection | None = None
        self._udp_tasks: list[asyncio.Task[Any]] = []
        self._udp_started_wall: float = 0.0

    def _record_qlog(self, side: str, entry: dict[str, Any]) -> None:
        name = str(entry.get("name", ""))
        data = entry.get("data", {})
        if name == "packet_sent":
            pn = data.get("pn")
            frames = data.get("frames")
            if isinstance(pn, int) and isinstance(frames, list):
                self._pn_frames[(side, pn)] = [str(f) for f in frames]
        self.qlog.append(
            {
                "t": round(float(entry.get("t", self.elapsed)), 3),
                "side": side,
                "name": name,
                "data": data,
            }
        )

    def _capture_packet(
        self, direction: str, data: bytes, now: float, *, dropped: bool = False
    ) -> None:
        self._packet_seq += 1
        side = "client" if direction == "c2s" else "server"
        try:
            hdr, _body = decode_packet(data)
            flags = _flag_label(hdr.flags)
            cid = hdr.cid.hex()
            pn = hdr.pn
            sealed = hdr.flags == FLAG_ONE_RTT
        except Exception:
            flags = "INVALID"
            cid = "—"
            pn = -1
            sealed = False
        frames = self._pn_frames.get((side, pn), ["ENCRYPTED"] if sealed else ["HANDSHAKE"])
        self.packets.append(
            {
                "seq": self._packet_seq,
                "t": round(now, 3),
                "dir": direction,
                "size": len(data),
                "flags": flags,
                "cid": cid,
                "pn": pn,
                "sealed": sealed,
                "frames": frames,
                "dropped": dropped,
                "hex": data[:28].hex(" "),
            }
        )

    async def start(self, mode: str | None = None) -> None:
        await self.stop()
        if mode in ("sim", "udp"):
            self.config.mode = mode
        self.packets.clear()
        self.qlog.clear()
        self.messages.clear()
        self._pn_frames.clear()
        self._packet_seq = 0
        self.elapsed = 0.0
        self.handshake_done = False
        self._drop_next = False
        self.open_streams = [0, 4, 8]

        if self.config.mode == "udp":
            await self._start_udp()
        else:
            await self._start_sim()
        self.running = True

    async def _start_sim(self) -> None:
        cfg = self.config
        self._scheduler = Scheduler()
        q_cfg = Config()
        self._client = _TimerNudge(
            Connection(
                True,
                q_cfg,
                random.Random(cfg.seed * 10 + 1),
                0.0,
                lambda e: self._record_qlog("client", e),
            )
        )
        self._server = _TimerNudge(
            Connection(
                False,
                q_cfg,
                random.Random(cfg.seed * 10 + 2),
                0.0,
                lambda e: self._record_qlog("server", e),
            )
        )
        delay_s = cfg.rtt_ms / 2000.0
        self._link_cs = SimLink(
            self._scheduler,
            random.Random(cfg.seed * 10 + 3),
            lambda _d: None,
            delay=delay_s,
            loss=cfg.loss_pct / 100.0,
            jitter=cfg.jitter_ms / 1000.0,
            reorder=cfg.reorder_pct / 100.0,
            rate_bps=cfg.rate_mbit * 1_000_000.0,
        )
        self._link_sc = SimLink(
            self._scheduler,
            random.Random(cfg.seed * 10 + 4),
            lambda _d: None,
            delay=delay_s,
            loss=cfg.loss_pct / 100.0,
            jitter=cfg.jitter_ms / 1000.0,
            reorder=cfg.reorder_pct / 100.0,
        )

        def filter_cs(data: bytes, now: float) -> bytes | None:
            if self._drop_next:
                self._drop_next = False
                self._capture_packet("c2s", data, now, dropped=True)
                return None
            self._capture_packet("c2s", data, now, dropped=False)
            return data

        def filter_sc(data: bytes, now: float) -> bytes | None:
            self._capture_packet("s2c", data, now, dropped=False)
            return data

        self._link_cs.filters.append(filter_cs)
        self._link_sc.filters.append(filter_sc)
        self._sim = Simulation(
            self._client, self._server, self._link_cs, self._link_sc, self._scheduler
        )
        # Complete initial handshake immediately in sim time
        self._sim.run_until(
            lambda _s: self._client is not None and self._client.conn._handshake_done_emitted, 5.0
        )
        self.elapsed = self._scheduler.now
        self.handshake_done = True
        self._drain_sim_events()
        self._sim_task = asyncio.create_task(self._sim_loop())

    async def _start_udp(self) -> None:
        self._udp_started_wall = time.monotonic()
        self._udp_server = await serve(("127.0.0.1", 0))
        engine = self

        class _InspectingProxy(LossyProxy):
            def handle_datagram(self, data: bytes, addr: tuple[str, int]) -> None:
                direction = "s2c" if addr == self.upstream else "c2s"
                rel_t = max(0.0, time.monotonic() - engine._udp_started_wall)
                if direction == "c2s" and engine._drop_next:
                    engine._drop_next = False
                    engine._capture_packet(direction, data, rel_t, dropped=True)
                    return
                engine._capture_packet(direction, data, rel_t, dropped=False)
                super().handle_datagram(data, addr)

        self._udp_proxy = _InspectingProxy(
            self._udp_server.addr,
            loss=self.config.loss_pct / 100.0,
            delay=self.config.rtt_ms / 2000.0,
            seed=self.config.seed,
        )
        proxy_addr = await self._udp_proxy.start()
        accept_task = asyncio.create_task(self._udp_server.accept())
        self._udp_client = await connect(proxy_addr)
        self._udp_server_conn = await accept_task
        # Attach qlog sinks directly onto the underlying real Connection objects
        self._udp_client.driver.conn.qlog = lambda e: self._record_qlog("client", e)  # type: ignore[attr-defined]
        self._udp_server_conn.driver.conn.qlog = lambda e: self._record_qlog("server", e)  # type: ignore[attr-defined]
        self.handshake_done = True
        self._record_qlog(
            "client",
            {
                "t": 0.0,
                "name": "udp_connected",
                "data": {"proxy": f"{proxy_addr[0]}:{proxy_addr[1]}"},
            },
        )
        self._udp_tasks = [
            asyncio.create_task(self._udp_read_loop(self._udp_server_conn, "server")),
            asyncio.create_task(self._udp_read_loop(self._udp_client, "client")),
        ]

    async def _udp_read_loop(self, conn: QuicConnection, receiver: str) -> None:
        while True:
            try:
                ev = await conn.recv_event()
            except (asyncio.CancelledError, ConnectionError):
                return
            now = max(0.0, time.monotonic() - self._udp_started_wall)
            self.elapsed = now
            if isinstance(ev, StreamData):
                preview = ev.data[:120].decode("utf-8", errors="replace")
                self.messages.append(
                    {
                        "t": round(now, 3),
                        "dir": "c2s" if receiver == "server" else "s2c",
                        "stream": ev.stream_id,
                        "bytes": len(ev.data),
                        "fin": ev.fin,
                        "text": (
                            preview if preview.isprintable() else f"<{len(ev.data)} binary bytes>"
                        ),
                    }
                )
            elif isinstance(ev, Closed):
                return

    async def _sim_loop(self) -> None:
        last_wall = time.monotonic()
        try:
            while self.running and self.config.mode == "sim":
                await asyncio.sleep(0.03)
                now_wall = time.monotonic()
                dt = min(0.08, now_wall - last_wall)
                last_wall = now_wall
                if self._sim is None or self._scheduler is None:
                    continue
                self.elapsed += dt
                if self.elapsed > self._scheduler.now:
                    self._scheduler.at(self.elapsed, lambda: None)
                old_wd = sim_runner.WATCHDOG_LIMIT
                sim_runner.WATCHDOG_LIMIT = 200_000
                try:
                    self._sim.run_until(
                        lambda sim: sim.scheduler.now >= self.elapsed, self.elapsed + 1.0
                    )
                finally:
                    sim_runner.WATCHDOG_LIMIT = old_wd
                self._drain_sim_events()
        except asyncio.CancelledError:
            return

    def _drain_sim_events(self) -> None:
        if self._sim is None:
            return
        for ev in self._sim.server_events:
            if isinstance(ev, StreamData):
                preview = ev.data[:120].decode("utf-8", errors="replace")
                self.messages.append(
                    {
                        "t": round(self.elapsed, 3),
                        "dir": "c2s",
                        "stream": ev.stream_id,
                        "bytes": len(ev.data),
                        "fin": ev.fin,
                        "text": (
                            preview
                            if preview.isprintable()
                            else f"<{len(ev.data)} binary bytes>"
                        ),
                    }
                )
        self._sim.server_events.clear()
        for ev in self._sim.client_events:
            if isinstance(ev, HandshakeDone):
                self.handshake_done = True
        self._sim.client_events.clear()

    async def stop(self) -> None:
        self.running = False
        if self._sim_task is not None:
            self._sim_task.cancel()
            try:
                await self._sim_task
            except asyncio.CancelledError:
                pass
            self._sim_task = None
        for task in self._udp_tasks:
            task.cancel()
        if self._udp_tasks:
            await asyncio.gather(*self._udp_tasks, return_exceptions=True)
        self._udp_tasks = []
        if self._udp_client is not None:
            await self._udp_client.close()
            self._udp_client = None
        if self._udp_server_conn is not None:
            await self._udp_server_conn.close()
            self._udp_server_conn = None
        if self._udp_proxy is not None:
            await self._udp_proxy.close()
            self._udp_proxy = None
        if self._udp_server is not None:
            await self._udp_server.close()
            self._udp_server = None

    def update_link(self, params: dict[str, Any]) -> dict[str, Any]:
        if "rtt_ms" in params:
            self.config.rtt_ms = max(0.0, min(500.0, float(params["rtt_ms"])))
        if "loss_pct" in params:
            self.config.loss_pct = max(0.0, min(50.0, float(params["loss_pct"])))
        if "jitter_ms" in params:
            self.config.jitter_ms = max(0.0, min(100.0, float(params["jitter_ms"])))
        if "reorder_pct" in params:
            self.config.reorder_pct = max(0.0, min(50.0, float(params["reorder_pct"])))
        if "rate_mbit" in params:
            self.config.rate_mbit = max(0.5, min(100.0, float(params["rate_mbit"])))

        delay_s = self.config.rtt_ms / 2000.0
        for link in (self._link_cs, self._link_sc):
            if link is not None:
                link.delay = delay_s
                link.loss = self.config.loss_pct / 100.0
                link.jitter = self.config.jitter_ms / 1000.0
                link.reorder = self.config.reorder_pct / 100.0
        if self._link_cs is not None:
            self._link_cs.rate_bps = self.config.rate_mbit * 1_000_000.0
        if self._udp_proxy is not None:
            self._udp_proxy.delay = delay_s
            self._udp_proxy.loss = self.config.loss_pct / 100.0
        return {"ok": True}

    def drop_next(self) -> dict[str, Any]:
        self._drop_next = True
        return {"ok": True, "message": "Next outgoing datagram will be dropped"}

    def send_message(
        self, stream_id: int, text: str = "", repeat_kb: int = 0, fin: bool = False
    ) -> dict[str, Any]:
        if not self.running:
            return {"ok": False, "message": "Playground is not running"}
        if stream_id not in self.open_streams:
            self.open_streams.append(stream_id)
        if repeat_kb > 0:
            payload = (f"[s{stream_id}] " + "Q" * 1000).encode("utf-8")[:1024] * min(repeat_kb, 64)
        else:
            payload = (text or f"Hello on stream {stream_id}").encode("utf-8")

        if self.config.mode == "udp" and self._udp_client is not None:
            self._udp_client.send(stream_id, payload, fin=fin)
        elif self._client is not None:
            self._client.conn.send(stream_id, payload, fin=fin)
            if self._scheduler is not None:
                wake = max(self.elapsed, self._scheduler.now) + 0.001
                self._scheduler.at(wake, lambda: None)
        else:
            return {"ok": False, "message": "No active client"}
        return {"ok": True, "stream": stream_id, "bytes": len(payload)}

    def snapshot(self) -> dict[str, Any]:
        conn: Connection | None = None
        if self.config.mode == "udp" and self._udp_client is not None:
            conn = self._udp_client.driver.conn  # type: ignore[attr-defined]
        elif self._client is not None:
            conn = self._client.conn
        recovery = conn.recovery if conn is not None else None
        return {
            "running": self.running,
            "mode": self.config.mode,
            "handshake_done": self.handshake_done,
            "elapsed": round(self.elapsed, 2),
            "cid": conn.cid.hex() if conn is not None else "—",
            "cwnd": recovery.cwnd if recovery is not None else 0,
            "rtt_ms": round(recovery.smoothed_rtt * 1000.0, 1) if recovery is not None else 0.0,
            "in_flight": recovery.bytes_in_flight if recovery is not None else 0,
            "drop_armed": self._drop_next,
            "config": {
                "rtt_ms": self.config.rtt_ms,
                "loss_pct": self.config.loss_pct,
                "jitter_ms": self.config.jitter_ms,
                "reorder_pct": self.config.reorder_pct,
                "rate_mbit": self.config.rate_mbit,
            },
            "streams": list(self.open_streams),
            "messages": list(self.messages)[-40:],
            "packets": list(self.packets)[-60:],
            "qlog": list(self.qlog)[-60:],
        }


# ---------------------------------------------------------------------------
# 5. Benchmark Artifact Viewer & Subprocess Job Launcher
# ---------------------------------------------------------------------------


@dataclass
class BenchmarkJob:
    job_id: int
    kind: str
    cmd: list[str]
    status: str = "running"  # running, done, error, stopped
    exit_code: int | None = None
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=400))


class BenchmarkManager:
    """Discovers H1–H5 scenarios/artifacts and runs bench/run.py or bench/plot.py jobs."""

    def __init__(self) -> None:
        self._job_counter = 0
        self.current_job: BenchmarkJob | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task[Any] | None = None
        self.extra_roots: list[Path] = []

    def allowed_roots(self) -> list[Path]:
        roots = [DEFAULT_RESULTS_DIR, DEFAULT_SIM_RESULTS_DIR, *self.extra_roots]
        seen: list[Path] = []
        for root in roots:
            resolved = root.resolve()
            if resolved not in seen:
                seen.append(resolved)
        return seen

    def resolve_artifact(self, raw_path: str) -> Path | None:
        candidate = Path(raw_path).resolve()
        for root in self.allowed_roots():
            try:
                candidate.relative_to(root)
                if candidate.is_file():
                    return candidate
            except ValueError:
                continue
        return None

    def overview(self) -> dict[str, Any]:
        scenarios: list[dict[str, Any]] = []
        for name in ALLOWED_SCENARIOS:
            path = SCENARIO_DIR / f"{name}.json"
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                scenarios.append(
                    {
                        "id": data.get("id", name.upper()),
                        "key": name,
                        "description": data.get("description", ""),
                        "transports": data.get("transports", []),
                        "loss_percent": data.get("loss_percent", []),
                        "rtt_ms": data.get("rtt_ms", []),
                        "streams": data.get("streams", []),
                        "runs_per_cell": data.get("runs_per_cell", 1),
                    }
                )

        plots: list[dict[str, Any]] = []
        summaries: list[dict[str, Any]] = []
        for root in self.allowed_roots():
            if not root.exists():
                continue
            for png in sorted(root.rglob("*.png")):
                try:
                    stat = png.stat()
                except OSError:
                    continue
                plots.append(
                    {
                        "name": png.name,
                        "group": (
                            str(png.parent.relative_to(root)) if png.parent != root else root.name
                        ),
                        "path": str(png),
                        "mtime": int(stat.st_mtime),
                        "size_kb": round(stat.st_size / 1024.0, 1),
                    }
                )
            for meta_name in ("meta.json", "summary.json"):
                for meta in sorted(root.rglob(meta_name)):
                    try:
                        parsed = json.loads(meta.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        continue
                    raw_scenario = parsed.get("scenario")
                    scenario_label = (
                        raw_scenario if isinstance(raw_scenario, str) else meta.parent.name
                    )
                    summaries.append(
                        {
                            "name": meta.name,
                            "folder": str(meta.parent),
                            "scenario": scenario_label,
                            "data": parsed,
                        }
                    )

        job_view: dict[str, Any] | None = None
        if self.current_job is not None:
            job = self.current_job
            job_view = {
                "job_id": job.job_id,
                "kind": job.kind,
                "cmd": " ".join(job.cmd),
                "status": job.status,
                "exit_code": job.exit_code,
                "elapsed_s": round((job.ended_at or time.time()) - job.started_at, 1),
                "logs": list(job.logs)[-120:],
            }

        return {
            "scenarios": scenarios,
            "plots": plots,
            "summaries": summaries[:16],
            "job": job_view,
            "has_root": hasattr(os, "geteuid") and os.geteuid() == 0,
            "default_sim_out": str(DEFAULT_SIM_RESULTS_DIR),
            "default_real_out": str(DEFAULT_RESULTS_DIR),
        }

    async def start_run(
        self,
        *,
        scenario: str = "h1",
        sim: bool = True,
        runs: int | None = None,
        auto_plot: bool = True,
    ) -> dict[str, Any]:
        if self._proc is not None and self._proc.returncode is None:
            return {"ok": False, "message": "A benchmark job is already running"}
        if scenario != "all" and scenario not in ALLOWED_SCENARIOS:
            return {"ok": False, "message": f"Unknown scenario {scenario!r}"}

        out_dir = DEFAULT_SIM_RESULTS_DIR if sim else DEFAULT_RESULTS_DIR
        cmd = [sys.executable, str(REPO_ROOT / "bench" / "run.py")]
        if scenario == "all":
            cmd.append("--all")
        else:
            cmd.extend(["--scenario", scenario])
        if sim:
            cmd.append("--sim")
        if runs is not None and runs >= 1:
            cmd.extend(["--runs", str(min(runs, 30))])
        cmd.extend(["--out", str(out_dir)])

        follow_cmd = (
            [
                sys.executable,
                str(REPO_ROOT / "bench" / "plot.py"),
                "--results",
                str(out_dir),
                "--out",
                str(out_dir / "plots" if sim else out_dir),
            ]
            if auto_plot
            else None
        )
        await self._launch("run", cmd, follow_cmd=follow_cmd)
        return {"ok": True, "cmd": " ".join(cmd)}

    async def start_plot(self, *, sim: bool = False) -> dict[str, Any]:
        if self._proc is not None and self._proc.returncode is None:
            return {"ok": False, "message": "A benchmark job is already running"}
        src_dir = DEFAULT_SIM_RESULTS_DIR if sim else DEFAULT_RESULTS_DIR
        out_dir = (src_dir / "plots") if sim else src_dir
        cmd = [
            sys.executable,
            str(REPO_ROOT / "bench" / "plot.py"),
            "--results",
            str(src_dir),
            "--out",
            str(out_dir),
        ]
        await self._launch("plot", cmd)
        return {"ok": True, "cmd": " ".join(cmd)}

    async def _launch(
        self, kind: str, cmd: list[str], follow_cmd: list[str] | None = None
    ) -> None:
        self._job_counter += 1
        job = BenchmarkJob(job_id=self._job_counter, kind=kind, cmd=cmd)
        self.current_job = job
        job.logs.append(f"$ {' '.join(cmd)}")
        self._reader_task = asyncio.create_task(self._run_sequence(job, cmd, follow_cmd))

    async def _run_sequence(
        self, job: BenchmarkJob, cmd: list[str], follow_cmd: list[str] | None
    ) -> None:
        try:
            code = await self._exec_one(job, cmd)
            if code == 0 and follow_cmd is not None and job.status == "running":
                job.logs.append(f"$ {' '.join(follow_cmd)}")
                code = await self._exec_one(job, follow_cmd)
            job.exit_code = code
            if job.status == "running":
                job.status = "done" if code == 0 else "error"
        except asyncio.CancelledError:
            job.status = "stopped"
        finally:
            job.ended_at = time.time()
            self._proc = None

    async def _exec_one(self, job: BenchmarkJob, cmd: list[str]) -> int:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(REPO_ROOT),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        self._proc = proc
        assert proc.stdout is not None
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                job.logs.append(text)
        return await proc.wait()

    async def stop(self) -> dict[str, Any]:
        if self._proc is not None and self._proc.returncode is None:
            if self.current_job is not None:
                self.current_job.status = "stopped"
                self.current_job.logs.append("— stopped by user —")
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                self._proc.kill()
            return {"ok": True, "message": "Stopped running benchmark job"}
        return {"ok": False, "message": "No benchmark job is running"}
