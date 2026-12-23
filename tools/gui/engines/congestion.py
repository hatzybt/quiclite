"""Tab 2 engine: live NewReno cwnd/ssthresh/RTT/loss telemetry from real qlog."""
from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import make_pair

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
        self._client: Connection | None = None
        self._server: Connection | None = None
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
            ssthresh_val = (
                None if (ssthresh is None or math.isinf(float(ssthresh))) else float(ssthresh)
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
        delay_s = float(spec["rtt_ms"]) / 2000.0
        self._sim = make_pair(
            12,
            config=Config(),
            delay=delay_s,
            loss=float(spec["loss"]),
            rate_bps=float(spec["rate_mbit"]) * 1_000_000.0,
            queue_limit=spec["queue_limit"],
            symmetric_loss=False,
            symmetric_rate=False,
            client_qlog=self._on_qlog,
            scheduler=self._scheduler,
            watchdog_limit=400_000,
        )
        self._client = self._sim.client
        self._server = self._sim.server
        self._link_cs = self._sim.link_cs
        self._link_cs.filters.append(self._manual_filter)
        self._stream_id = self._client.open_stream()
        self._client.send(self._stream_id, bytes(131072))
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
                if not self._client.streams.has_pending():
                    self._client.send(self._stream_id, bytes(65536))
                self._sim.advance_to(self.virtual_now)

                for ev in self._sim.drain_server_events():
                    if isinstance(ev, StreamData):
                        self._delivered_bytes += len(ev.data)
                self._sim.drain_client_events()
        except asyncio.CancelledError:
            return

    def snapshot(self) -> dict[str, Any]:
        latest = self.samples[-1] if self.samples else None
        goodput_mbps = (
            (self._delivered_bytes * 8.0 / 1_000_000.0) / self.virtual_now
            if self.virtual_now > 0.05
            else 0.0
        )
        phase = "Idle"
        if self.running and latest is not None:
            if latest["ssthresh"] is None or latest["cwnd"] < latest["ssthresh"]:
                phase = "Slow Start"
            else:
                phase = "Congestion Avoidance"
        return {
            "running": self.running,
            "paused": self.paused,
            "preset": self.preset,
            "presets": {k: v["label"] for k, v in CONGESTION_PRESETS.items()},
            "speed": self.speed,
            "t": round(self.virtual_now, 2),
            "phase": phase,
            "cwnd": latest["cwnd"] if latest else 0,
            "ssthresh": latest["ssthresh"] if latest else None,
            "rtt_ms": latest["rtt_ms"] if latest else 0.0,
            "in_flight": latest["in_flight"] if latest else 0,
            "blackhole_active": self.virtual_now < self._blackhole_until,
            "goodput_mbps": round(goodput_mbps, 2),
            "sent_packets": self._sent_packets,
            "lost_packets": self._lost_packets,
            "queue_drops": self._link_cs.dropped_by_queue if self._link_cs is not None else 0,
            "samples": list(self.samples),
            "losses": list(self.loss_events)[-60:],
            "log": list(self.log_lines)[-12:],
        }
