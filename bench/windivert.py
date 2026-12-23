"""Windows 11 WinDivert link emulation backend (full ``setup_ns.sh`` parity).

Decouples pure-Python shaping rules (``LinkShaperEngine``) from ``pydivert`` I/O
(``WinDivertShaper``) so every rule is unit-tested on Linux without WinDivert.
``pydivert`` is lazy-imported so Linux, macOS, and CI never require it.
"""
from __future__ import annotations

import ctypes
import heapq
import importlib.util
import os
import random
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Literal

Direction = Literal["c2s", "s2c"]
DEFAULT_QUEUE_LIMIT = 100
PACKET_BUFFER_SIZE = 65575


def is_windows_admin() -> bool:
    """Return True when running as Administrator on Windows, else False."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False


def windivert_available() -> bool:
    """Return True when running on Windows and ``pydivert`` is importable."""
    return os.name == "nt" and importlib.util.find_spec("pydivert") is not None


def build_filter(port: int) -> str:
    """Port-scoped WinDivert loopback filter matching only TCP+UDP on ``port``."""
    return (
        f"loopback and ("
        f"tcp.DstPort == {port} or tcp.SrcPort == {port} or "
        f"udp.DstPort == {port} or udp.SrcPort == {port}"
        f")"
    )


@dataclass(frozen=True)
class LinkShaperConfig:
    """Parameters mirroring ``tools/netem/setup_ns.sh`` + optional H1 TCP drop."""

    rtt_ms: float
    loss_percent: float
    rate_mbit: float
    seed: int = 0
    queue_limit: int = DEFAULT_QUEUE_LIMIT
    tcp_drop_at_s: float | None = None
    tcp_drop_stream: int = 0


class LinkShaperEngine:
    """Pure-Python link shaping state machine (injectable ``now`` and seeded RNG).

    Direction mapping matches ``tools/netem/setup_ns.sh``:
    - ``c2s`` (``qa`` egress): optional H1 single non-SYN TCP drop, random loss,
      bottleneck serialization rate + ``queue_limit`` tail-drop queue, ``RTT/2`` delay.
    - ``s2c`` (``qb`` egress): random loss, ``RTT/2`` delay (no rate limit).
    """

    def __init__(self, config: LinkShaperConfig) -> None:
        self.config = config
        self._rng = random.Random(config.seed)
        self._loss_rate = max(0.0, float(config.loss_percent) / 100.0)
        self._one_way_delay_s = max(0.0, float(config.rtt_ms) / 2000.0)
        self._rate_bps = float(config.rate_mbit) * 1_000_000.0
        self._queue: deque[float] = deque()
        self._next_free: float = 0.0
        self._start_time: float | None = None
        self._h1_dropped = False
        self._dropped_at_s: float | None = None
        self._forwarded = 0
        self._dropped_loss = 0
        self._dropped_queue = 0
        self._dropped_h1 = 0

    def set_start_time(self, now: float) -> None:
        """Anchor the H1 drop timer to ``now`` (e.g. client launch time)."""
        self._start_time = now

    def _should_drop_h1(self, now: float, *, is_tcp: bool, is_tcp_syn: bool) -> bool:
        """Apply the single-packet non-SYN TCP drop rule for scenario H1."""
        assert self._start_time is not None
        if (
            self.config.tcp_drop_at_s is None
            or self._h1_dropped
            or not is_tcp
            or is_tcp_syn
            or (now - self._start_time) < self.config.tcp_drop_at_s
        ):
            return False
        self._h1_dropped = True
        self._dropped_at_s = round(now - self._start_time, 4)
        self._dropped_h1 += 1
        return True

    def _drop_by_random_loss(self) -> bool:
        """Apply symmetric seeded random packet loss."""
        if self._loss_rate > 0.0 and self._rng.random() < self._loss_rate:
            self._dropped_loss += 1
            return True
        return False

    def _pace_c2s(self, size_bytes: int, now: float) -> float | None:
        """Enforce bottleneck serialization rate, tail-drop queue, and RTT/2 delay on c2s."""
        while self._queue and self._queue[0] <= now:
            self._queue.popleft()
        if len(self._queue) >= self.config.queue_limit:
            self._dropped_queue += 1
            return None
        serialization_delay_s = (size_bytes * 8.0) / self._rate_bps if self._rate_bps > 0.0 else 0.0
        depart = max(now, self._next_free) + serialization_delay_s
        self._next_free = depart
        self._queue.append(depart)
        self._forwarded += 1
        return depart + self._one_way_delay_s

    def decide(
        self,
        direction: Direction,
        size_bytes: int,
        now: float,
        *,
        is_tcp: bool = False,
        is_tcp_syn: bool = False,
    ) -> float | None:
        """Return the release timestamp for a packet, or ``None`` to drop it."""
        if self._start_time is None:
            self._start_time = now
        if direction == "c2s" and self._should_drop_h1(now, is_tcp=is_tcp, is_tcp_syn=is_tcp_syn):
            return None
        if self._drop_by_random_loss():
            return None
        if direction == "c2s":
            return self._pace_c2s(size_bytes, now)
        self._forwarded += 1
        return now + self._one_way_delay_s

    def drop_summary(self, filter_expr: str) -> dict[str, Any]:
        """Return H1 drop metadata matching the iptables/DropHook schema."""
        return {
            "method": "windivert",
            "applied": self.config.tcp_drop_at_s is not None,
            "rule": filter_expr,
            "dropped_at_s": self._dropped_at_s,
            "drop_stream": self.config.tcp_drop_stream,
        }

    def stats(self) -> dict[str, int]:
        """Return packet forwarding/drop counters."""
        return {
            "forwarded": self._forwarded,
            "dropped_loss": self._dropped_loss,
            "dropped_queue": self._dropped_queue,
            "dropped_h1": self._dropped_h1,
        }


def _set_windows_timer_resolution(enable: bool) -> bool:
    """Request or release 1 ms Windows multimedia timer resolution."""
    if os.name != "nt":
        return False
    try:
        winmm = ctypes.windll.winmm  # type: ignore[attr-defined]
        if enable:
            return int(winmm.timeBeginPeriod(1)) == 0
        winmm.timeEndPeriod(1)
        return True
    except (AttributeError, OSError):
        return False


class WinDivertShaper:
    """Context manager wrapping a ``pydivert.WinDivert`` loopback shaper."""

    def __init__(self, port: int, config: LinkShaperConfig) -> None:
        self.port = port
        self.config = config
        self.filter_expr = build_filter(port)
        self.engine = LinkShaperEngine(config)
        self._handle: Any = None
        self._handle_lock = threading.Lock()
        self._timer_active = False
        self._capture_error: BaseException | None = None
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._heap: list[tuple[float, int, Any]] = []
        self._seq = 0
        self._lock = threading.Lock()
        self._capture_thread: threading.Thread | None = None
        self._release_thread: threading.Thread | None = None

    @property
    def capture_error(self) -> BaseException | None:
        """Unexpected capture exception recorded before ``stop()``, if any."""
        return self._capture_error

    def set_start_time(self, now: float | None = None) -> None:
        """Anchor the H1 drop timer (defaults to ``time.perf_counter()``)."""
        with self._lock:
            self.engine.set_start_time(time.perf_counter() if now is None else now)

    def _release_timer(self) -> None:
        if self._timer_active:
            self._timer_active = False
            _set_windows_timer_resolution(False)

    def _close_handle(self) -> None:
        with self._handle_lock:
            handle = self._handle
            self._handle = None
        if handle is not None:
            try:
                handle.close()
            except Exception:
                pass

    def start(self) -> None:
        """Open the WinDivert handle and launch capture + release threads."""
        try:
            import pydivert  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                'WinDivert requires pydivert on Windows. Install with: '
                'pip install -e ".[bench,bench-win]"'
            ) from exc

        self._capture_error = None
        self._timer_active = _set_windows_timer_resolution(True)
        try:
            handle = pydivert.WinDivert(self.filter_expr)
            handle.open()
            with self._handle_lock:
                self._handle = handle
        except Exception:
            self._release_timer()
            self._close_handle()
            raise

        self._stop.clear()
        self._capture_thread = threading.Thread(
            target=self._capture_loop, name="windivert-capture", daemon=True
        )
        self._release_thread = threading.Thread(
            target=self._release_loop, name="windivert-release", daemon=True
        )
        self._capture_thread.start()
        self._release_thread.start()

    def stop(self) -> None:
        """Stop threads cleanly (release first, then close handle to unblock recv)."""
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        if self._release_thread is not None:
            self._release_thread.join(timeout=3.0)
            self._release_thread = None
        self._close_handle()
        if self._capture_thread is not None:
            self._capture_thread.join(timeout=3.0)
            self._capture_thread = None
        self._release_timer()

    def __enter__(self) -> WinDivertShaper:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.stop()

    def drop_summary(self) -> dict[str, Any]:
        """Return H1 drop metadata for ``meta.json``."""
        with self._lock:
            return self.engine.drop_summary(self.filter_expr)

    def stats(self) -> dict[str, int]:
        """Return packet counters."""
        with self._lock:
            return self.engine.stats()

    def _capture_loop(self) -> None:
        while not self._stop.is_set():
            handle = self._handle
            if handle is None:
                break
            try:
                packet = handle.recv(bufsize=PACKET_BUFFER_SIZE)
            except Exception as exc:
                if not self._stop.is_set():
                    self._capture_error = exc
                    self._stop.set()
                    with self._cond:
                        self._cond.notify_all()
                    self._close_handle()
                break
            now = time.perf_counter()
            if packet.dst_port == self.port:
                direction: Direction = "c2s"
            elif packet.src_port == self.port:
                direction = "s2c"
            else:
                continue

            is_tcp = bool(packet.tcp is not None)
            is_tcp_syn = bool(is_tcp and packet.tcp.syn)
            size_bytes = len(packet.raw) if getattr(packet, "raw", None) is not None else 0

            with self._lock:
                release_at = self.engine.decide(
                    direction, size_bytes, now, is_tcp=is_tcp, is_tcp_syn=is_tcp_syn
                )
            if release_at is None:
                continue

            with self._cond:
                self._seq += 1
                heapq.heappush(self._heap, (release_at, self._seq, packet))
                self._cond.notify()

    def _release_loop(self) -> None:
        while not self._stop.is_set():
            packet = None
            spin_until: float | None = None
            with self._cond:
                while not self._heap and not self._stop.is_set():
                    self._cond.wait(timeout=0.05)
                if self._stop.is_set():
                    break
                release_at = self._heap[0][0]
                remaining = release_at - time.perf_counter()
                if remaining > 0.001:
                    self._cond.wait(timeout=remaining - 0.0005)
                    continue
                if remaining <= 0.0:
                    _, _, packet = heapq.heappop(self._heap)
                else:
                    spin_until = release_at

            if spin_until is not None:
                # Sub-millisecond spin-wait outside self._cond so capture never blocks.
                while not self._stop.is_set() and time.perf_counter() < spin_until:
                    pass
                continue

            handle = self._handle
            if handle is None:
                break
            try:
                handle.send(packet)
            except Exception:
                if self._stop.is_set():
                    break
