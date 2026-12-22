"""Tab 4 engine: interactive QUIC-lite playground with a clean Sim / UDP adapter seam."""
from __future__ import annotations

import asyncio
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Closed, Config, HandshakeDone, StreamData
from quiclite.io.api import QuicConnection, QuicServer, connect, serve
from quiclite.wire.header import FLAG_HANDSHAKE, FLAG_ONE_RTT, decode_packet
from tools.lossy_proxy import LossyProxy
from tools.sim.clock import Scheduler
from tools.sim.runner import Simulation
from tools.sim.scenario import make_pair

_MAX_PN_FRAMES = 512


def _flag_label(flags: int) -> str:
    if flags == FLAG_HANDSHAKE:
        return "HANDSHAKE"
    if flags == FLAG_ONE_RTT:
        return "1-RTT"
    return f"0x{flags:02x}"


@dataclass
class PlaygroundConfig:
    mode: str = "sim"  # "sim" or "udp"
    rtt_ms: float = 60.0
    loss_pct: float = 0.0
    jitter_ms: float = 0.0
    reorder_pct: float = 0.0
    rate_mbit: float = 20.0
    seed: int = 19


class _PlaygroundTransport(Protocol):
    """Seam separating playground orchestration from Sim vs. real loopback UDP adapters."""

    @property
    def client_conn(self) -> Connection | None: ...

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    def update_link(self, cfg: PlaygroundConfig) -> None: ...

    def send(self, stream_id: int, payload: bytes, *, fin: bool) -> bool: ...


class _SimPlaygroundAdapter:
    """In-process virtual-clock adapter for ``PlaygroundEngine``."""

    def __init__(
        self,
        cfg: PlaygroundConfig,
        *,
        on_qlog: Callable[[str, dict[str, Any]], None],
        on_packet: Callable[[str, bytes, float, bool], None],
        on_message: Callable[[str, int, bytes, bool, float], None],
        on_handshake_done: Callable[[], None],
        take_drop_next: Callable[[], bool],
        set_elapsed: Callable[[float], None],
    ) -> None:
        self._cfg = cfg
        self._on_qlog = on_qlog
        self._on_packet = on_packet
        self._on_message = on_message
        self._on_handshake_done = on_handshake_done
        self._take_drop_next = take_drop_next
        self._set_elapsed = set_elapsed
        self._elapsed = 0.0
        self._sim: Simulation | None = None
        self._task: asyncio.Task[Any] | None = None

    @property
    def client_conn(self) -> Connection | None:
        return self._sim.client if self._sim is not None else None

    async def start(self) -> None:
        cfg = self._cfg
        scheduler = Scheduler()
        delay_s = cfg.rtt_ms / 2000.0
        sim = make_pair(
            cfg.seed,
            config=Config(),
            delay=delay_s,
            loss=cfg.loss_pct / 100.0,
            jitter=cfg.jitter_ms / 1000.0,
            reorder=cfg.reorder_pct / 100.0,
            rate_bps=cfg.rate_mbit * 1_000_000.0,
            symmetric_rate=False,
            client_qlog=lambda e: self._on_qlog("client", e),
            server_qlog=lambda e: self._on_qlog("server", e),
            scheduler=scheduler,
            watchdog_limit=200_000,
        )

        def filter_cs(data: bytes, now: float) -> bytes | None:
            if self._take_drop_next():
                self._on_packet("c2s", data, now, True)
                return None
            self._on_packet("c2s", data, now, False)
            return data

        def filter_sc(data: bytes, now: float) -> bytes | None:
            self._on_packet("s2c", data, now, False)
            return data

        sim.link_cs.filters.append(filter_cs)
        sim.link_sc.filters.append(filter_sc)
        self._sim = sim

        sim.run_until(lambda _s: sim.client.handshake.done, 5.0)
        self._elapsed = scheduler.now
        self._set_elapsed(self._elapsed)
        self._on_handshake_done()
        self._drain_events()
        self._task = asyncio.create_task(self._loop())

    async def _loop(self) -> None:
        last_wall = time.monotonic()
        try:
            while self._sim is not None:
                await asyncio.sleep(0.03)
                now_wall = time.monotonic()
                dt = min(0.08, now_wall - last_wall)
                last_wall = now_wall
                self._elapsed += dt
                self._set_elapsed(self._elapsed)
                self._sim.advance_to(self._elapsed, slack=1.0)
                self._drain_events()
        except asyncio.CancelledError:
            return

    def _drain_events(self) -> None:
        if self._sim is None:
            return
        for ev in self._sim.drain_server_events():
            if isinstance(ev, StreamData):
                self._on_message("c2s", ev.stream_id, ev.data, ev.fin, self._elapsed)
        for ev in self._sim.drain_client_events():
            if isinstance(ev, HandshakeDone):
                self._on_handshake_done()

    def update_link(self, cfg: PlaygroundConfig) -> None:
        self._cfg = cfg
        if self._sim is None:
            return
        delay_s = cfg.rtt_ms / 2000.0
        for link in (self._sim.link_cs, self._sim.link_sc):
            link.delay = delay_s
            link.loss = cfg.loss_pct / 100.0
            link.jitter = cfg.jitter_ms / 1000.0
            link.reorder = cfg.reorder_pct / 100.0
        self._sim.link_cs.rate_bps = cfg.rate_mbit * 1_000_000.0

    def send(self, stream_id: int, payload: bytes, *, fin: bool) -> bool:
        if self._sim is None:
            return False
        self._sim.client.send(stream_id, payload, fin=fin)
        wake = max(self._elapsed, self._sim.scheduler.now) + 0.001
        self._sim.scheduler.at(wake, lambda: None)
        return True

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._sim = None


class _UdpPlaygroundAdapter:
    """Real loopback UDP + ``LossyProxy`` adapter for ``PlaygroundEngine``."""

    def __init__(
        self,
        cfg: PlaygroundConfig,
        *,
        on_qlog: Callable[[str, dict[str, Any]], None],
        on_packet: Callable[[str, bytes, float, bool], None],
        on_message: Callable[[str, int, bytes, bool, float], None],
        on_handshake_done: Callable[[], None],
        take_drop_next: Callable[[], bool],
        set_elapsed: Callable[[float], None],
    ) -> None:
        self._cfg = cfg
        self._on_qlog = on_qlog
        self._on_packet = on_packet
        self._on_message = on_message
        self._on_handshake_done = on_handshake_done
        self._take_drop_next = take_drop_next
        self._set_elapsed = set_elapsed
        self._started_wall = 0.0
        self._server: QuicServer | None = None
        self._proxy: LossyProxy | None = None
        self._client: QuicConnection | None = None
        self._server_conn: QuicConnection | None = None
        self._tasks: list[asyncio.Task[Any]] = []

    @property
    def client_conn(self) -> Connection | None:
        return self._client.conn if self._client is not None else None

    async def start(self) -> None:
        self._started_wall = time.monotonic()

        def observe(direction: str, data: bytes, _now: float) -> bool:
            rel_t = max(0.0, time.monotonic() - self._started_wall)
            if direction == "c2s" and self._take_drop_next():
                self._on_packet(direction, data, rel_t, True)
                return False
            self._on_packet(direction, data, rel_t, False)
            return True

        accept_task: asyncio.Task[QuicConnection] | None = None
        try:
            self._server = await serve(("127.0.0.1", 0))
            self._proxy = LossyProxy(
                self._server.addr,
                loss=self._cfg.loss_pct / 100.0,
                delay=self._cfg.rtt_ms / 2000.0,
                seed=self._cfg.seed,
                on_datagram=observe,
            )
            proxy_addr = await self._proxy.start()
            accept_task = asyncio.create_task(self._server.accept())
            self._client = await connect(proxy_addr)
            self._server_conn = await accept_task
        except BaseException:
            if accept_task is not None and not accept_task.done():
                accept_task.cancel()
                try:
                    await accept_task
                except BaseException:
                    pass
            await self.stop()
            raise

        self._client.conn.qlog = lambda e: self._on_qlog("client", e)
        self._server_conn.conn.qlog = lambda e: self._on_qlog("server", e)
        self._on_handshake_done()
        self._on_qlog(
            "client",
            {
                "t": 0.0,
                "name": "udp_connected",
                "data": {"proxy": f"{proxy_addr[0]}:{proxy_addr[1]}"},
            },
        )
        self._tasks = [
            asyncio.create_task(self._read_loop(self._server_conn, "c2s")),
            asyncio.create_task(self._read_loop(self._client, "s2c")),
        ]

    async def _read_loop(self, conn: QuicConnection, direction: str) -> None:
        while True:
            try:
                ev = await conn.recv_event()
            except (asyncio.CancelledError, ConnectionError):
                return
            now = max(0.0, time.monotonic() - self._started_wall)
            self._set_elapsed(now)
            if isinstance(ev, StreamData):
                self._on_message(direction, ev.stream_id, ev.data, ev.fin, now)
            elif isinstance(ev, Closed):
                return

    def update_link(self, cfg: PlaygroundConfig) -> None:
        self._cfg = cfg
        if self._proxy is not None:
            self._proxy.delay = cfg.rtt_ms / 2000.0
            self._proxy.loss = cfg.loss_pct / 100.0

    def send(self, stream_id: int, payload: bytes, *, fin: bool) -> bool:
        if self._client is None:
            return False
        self._client.send(stream_id, payload, fin=fin)
        return True

    async def stop(self) -> None:
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for handle in (self._client, self._server_conn):
            if handle is not None:
                try:
                    await handle.close()
                except Exception:
                    pass
        self._client = None
        self._server_conn = None
        if self._proxy is not None:
            await self._proxy.close()
            self._proxy = None
        if self._server is not None:
            await self._server.close()
            self._server = None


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
        self._pn_frames: OrderedDict[tuple[str, int], list[str]] = OrderedDict()
        self._packet_seq = 0
        self._transport: _PlaygroundTransport | None = None

    def _take_drop_next(self) -> bool:
        if self._drop_next:
            self._drop_next = False
            return True
        return False

    def _set_elapsed(self, value: float) -> None:
        self.elapsed = value

    def _mark_handshake_done(self) -> None:
        self.handshake_done = True

    def _record_message(
        self, direction: str, stream_id: int, data: bytes, fin: bool, now: float
    ) -> None:
        preview = data[:120].decode("utf-8", errors="replace")
        self.messages.append(
            {
                "t": round(now, 3),
                "dir": direction,
                "stream": stream_id,
                "bytes": len(data),
                "fin": fin,
                "text": preview if preview.isprintable() else f"<{len(data)} binary bytes>",
            }
        )

    def _record_qlog(self, side: str, entry: dict[str, Any]) -> None:
        name = str(entry.get("name", ""))
        data = entry.get("data", {})
        if name == "packet_sent":
            pn = data.get("pn")
            frames = data.get("frames")
            if isinstance(pn, int) and isinstance(frames, list):
                key = (side, pn)
                self._pn_frames[key] = [str(f) for f in frames]
                self._pn_frames.move_to_end(key)
                while len(self._pn_frames) > _MAX_PN_FRAMES:
                    self._pn_frames.popitem(last=False)
        self.qlog.append(
            {
                "t": round(float(entry.get("t", self.elapsed)), 3),
                "side": side,
                "name": name,
                "data": data,
            }
        )

    def _capture_packet(self, direction: str, data: bytes, now: float, dropped: bool) -> None:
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

        adapter_cls = _UdpPlaygroundAdapter if self.config.mode == "udp" else _SimPlaygroundAdapter
        transport: _PlaygroundTransport = adapter_cls(
            self.config,
            on_qlog=self._record_qlog,
            on_packet=self._capture_packet,
            on_message=self._record_message,
            on_handshake_done=self._mark_handshake_done,
            take_drop_next=self._take_drop_next,
            set_elapsed=self._set_elapsed,
        )
        await transport.start()
        self._transport = transport
        self.running = True

    async def stop(self) -> None:
        self.running = False
        transport, self._transport = self._transport, None
        if transport is not None:
            await transport.stop()

    def update_link(self, params: dict[str, Any]) -> dict[str, Any]:
        if "rtt_ms" in params:
            self.config.rtt_ms = max(2.0, min(500.0, float(params["rtt_ms"])))
        if "loss_pct" in params:
            self.config.loss_pct = max(0.0, min(50.0, float(params["loss_pct"])))
        if "jitter_ms" in params:
            self.config.jitter_ms = max(0.0, min(200.0, float(params["jitter_ms"])))
        if "reorder_pct" in params:
            self.config.reorder_pct = max(0.0, min(50.0, float(params["reorder_pct"])))
        if "rate_mbit" in params:
            self.config.rate_mbit = max(1.0, min(100.0, float(params["rate_mbit"])))
        if self._transport is not None:
            self._transport.update_link(self.config)
        return {"ok": True}

    def drop_next(self) -> dict[str, Any]:
        self._drop_next = True
        return {"ok": True, "message": "Next outgoing datagram will be dropped"}

    def send_message(
        self, stream_id: int, text: str = "", repeat_kb: int = 0, fin: bool = False
    ) -> dict[str, Any]:
        if not self.running or self._transport is None:
            return {"ok": False, "message": "Playground is not running"}
        if stream_id not in self.open_streams:
            self.open_streams.append(stream_id)
        if repeat_kb > 0:
            payload = (f"[s{stream_id}] " + "Q" * 1000).encode("utf-8")[:1024] * min(repeat_kb, 64)
        else:
            payload = (text or f"Hello on stream {stream_id}").encode("utf-8")

        if not self._transport.send(stream_id, payload, fin=fin):
            return {"ok": False, "message": "No active client"}
        return {"ok": True, "stream": stream_id, "bytes": len(payload)}

    def snapshot(self) -> dict[str, Any]:
        conn = self._transport.client_conn if self._transport is not None else None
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
