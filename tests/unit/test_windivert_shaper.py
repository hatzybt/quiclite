"""Cross-platform unit tests for the Windows WinDivert link shaper backend."""
from __future__ import annotations

import asyncio
import os
import queue
import sys
import threading
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from bench import run as bench_run_mod
from bench import windivert as windivert_mod
from bench.env import RunConfig
from bench.run import cells_of, load_scenario, main
from bench.windivert import (
    PACKET_BUFFER_SIZE,
    LinkShaperConfig,
    LinkShaperEngine,
    WinDivertShaper,
    build_filter,
)
from tools.gui.engines import benchmarks as benchmarks_mod
from tools.gui.engines.benchmarks import (
    DEFAULT_RESULTS_DIR,
    DEFAULT_WIN_RESULTS_DIR,
    BenchmarkManager,
)


def test_build_filter_scopes_to_loopback_and_port() -> None:
    expr = build_filter(4433)
    assert expr == (
        "loopback and (tcp.DstPort == 4433 or tcp.SrcPort == 4433 "
        "or udp.DstPort == 4433 or udp.SrcPort == 4433)"
    )


def test_decide_applies_symmetric_half_rtt_delay() -> None:
    config = LinkShaperConfig(rtt_ms=100.0, loss_percent=0.0, rate_mbit=0.0, seed=1)
    engine = LinkShaperEngine(config)
    assert engine.decide("c2s", 1000, 10.0) == pytest.approx(10.05)
    assert engine.decide("s2c", 1000, 10.0) == pytest.approx(10.05)
    assert engine.stats() == {
        "forwarded": 2,
        "dropped_loss": 0,
        "dropped_queue": 0,
        "dropped_h1": 0,
    }


@pytest.mark.parametrize("direction", ["c2s", "s2c"])
def test_seeded_random_loss_is_deterministic_on_both_directions(direction: str) -> None:
    def run_pattern(seed: int) -> list[bool]:
        config = LinkShaperConfig(rtt_ms=50.0, loss_percent=20.0, rate_mbit=0.0, seed=seed)
        engine = LinkShaperEngine(config)
        return [engine.decide(direction, 1000, float(i)) is None for i in range(1000)]  # type: ignore[arg-type]

    first = run_pattern(42)
    second = run_pattern(42)
    other = run_pattern(43)
    assert first == second
    assert first != other
    drop_rate = sum(first) / len(first)
    assert 0.15 <= drop_rate <= 0.25


def test_c2s_bottleneck_rate_and_queue_limit_while_s2c_unthrottled() -> None:
    # 8 Mbit/s = 1,000,000 bytes/s -> 1000 bytes takes 1 ms to serialize.
    config = LinkShaperConfig(rtt_ms=20.0, loss_percent=0.0, rate_mbit=8.0, seed=0, queue_limit=100)
    engine = LinkShaperEngine(config)

    releases: list[float] = []
    for _ in range(100):
        release_at = engine.decide("c2s", 1000, 0.0)
        assert release_at is not None
        releases.append(release_at)
    assert releases[0] == pytest.approx(0.011)
    assert releases[1] == pytest.approx(0.012)
    assert releases[99] == pytest.approx(0.110)

    # 101st packet at t=0 hits the 100-packet tail-drop queue.
    assert engine.decide("c2s", 1000, 0.0) is None
    assert engine.stats()["dropped_queue"] == 1

    # s2c bypasses the c2s rate limiter and queue entirely.
    assert engine.decide("s2c", 1000, 0.0) == pytest.approx(0.010)

    # Once packets depart, queue space frees up again.
    assert engine.decide("c2s", 1000, 0.005) is not None


def test_decide_drops_single_non_syn_tcp_packet_at_drop_time() -> None:
    config = LinkShaperConfig(
        rtt_ms=50.0,
        loss_percent=0.0,
        rate_mbit=20.0,
        seed=7,
        tcp_drop_at_s=1.0,
        tcp_drop_stream=0,
    )
    engine = LinkShaperEngine(config)
    engine.set_start_time(10.0)

    # Before drop_at_s: forwarded.
    assert engine.decide("c2s", 500, 10.5, is_tcp=True, is_tcp_syn=False) is not None
    # At/after drop_at_s, but SYN: forwarded.
    assert engine.decide("c2s", 60, 11.0, is_tcp=True, is_tcp_syn=True) is not None
    # At/after drop_at_s, but non-TCP (UDP): forwarded.
    assert engine.decide("c2s", 500, 11.05, is_tcp=False, is_tcp_syn=False) is not None
    # First established non-SYN TCP packet at/after drop_at_s: dropped.
    assert engine.decide("c2s", 500, 11.2, is_tcp=True, is_tcp_syn=False) is None
    # Subsequent established non-SYN TCP packets: forwarded (single drop only).
    assert engine.decide("c2s", 500, 11.25, is_tcp=True, is_tcp_syn=False) is not None

    summary = engine.drop_summary(build_filter(5000))
    assert summary["method"] == "windivert"
    assert summary["applied"] is True
    assert summary["dropped_at_s"] == pytest.approx(1.2)
    assert summary["drop_stream"] == 0
    assert engine.stats()["dropped_h1"] == 1


def test_cells_of_h5_collapses_tcp_congestion_on_windivert() -> None:
    h5 = load_scenario("h5")
    default_cells = cells_of(h5, windivert=False)
    win_cells = cells_of(h5, windivert=True)

    default_tcp_congestion = {
        cell["tcp_congestion"] for cell in default_cells if cell["transport"] == "tcp_single"
    }
    win_tcp_congestion = {
        cell["tcp_congestion"] for cell in win_cells if cell["transport"] == "tcp_single"
    }
    assert default_tcp_congestion == {"reno", "cubic"}
    assert win_tcp_congestion == {"win-default"}


def test_run_config_rejects_loopback_and_windivert_together() -> None:
    with pytest.raises(ValueError, match="mutually exclusive"):
        RunConfig(loopback=True, windivert=True)
    assert RunConfig(windivert=True).backend == "windivert"
    assert RunConfig(windivert=True).uses_loopback is True
    assert RunConfig(loopback=True).backend == "loopback"
    assert RunConfig().backend == "netem"


@pytest.mark.parametrize("extra_flags", [[], ["--sim"], ["--loopback"]])
def test_cli_refuses_windivert_on_non_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, extra_flags: list[str]
) -> None:
    monkeypatch.setattr(bench_run_mod, "_is_windows", lambda: False)
    with pytest.raises(SystemExit) as excinfo:
        main(["--scenario", "h4", "--windivert", *extra_flags, "--out", str(tmp_path)])
    assert "only supported on Windows" in str(excinfo.value)


@pytest.mark.parametrize("conflict_flag", ["--sim", "--loopback"])
def test_cli_rejects_windivert_combined_with_other_modes_on_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, conflict_flag: str
) -> None:
    monkeypatch.setattr(bench_run_mod, "_is_windows", lambda: True)
    with pytest.raises(SystemExit) as excinfo:
        main(["--scenario", "h4", "--windivert", conflict_flag, "--out", str(tmp_path)])
    assert excinfo.value.code == 2


@dataclass
class _FakePacket:
    src_port: int
    dst_port: int
    raw: bytes
    tcp: Any = None


def test_windivert_shaper_delivers_packets_and_stops_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incoming: queue.Queue[_FakePacket | None] = queue.Queue()
    sent: list[_FakePacket] = []
    sent_event = threading.Event()
    received_bufsizes: list[int] = []
    send_after_close = False
    closed = threading.Event()
    timer_calls: list[bool] = []

    class _FakeWinDivert:
        def __init__(self, filter_expr: str) -> None:
            self.filter_expr = filter_expr

        def open(self) -> None:
            pass

        def recv(self, bufsize: int = 1500) -> _FakePacket:
            received_bufsizes.append(bufsize)
            item = incoming.get()
            if item is None:
                raise OSError("handle closed")
            return item

        def send(self, packet: _FakePacket) -> None:
            nonlocal send_after_close
            if closed.is_set():
                send_after_close = True
            sent.append(packet)
            if len(sent) >= 2:
                sent_event.set()

        def close(self) -> None:
            closed.set()
            incoming.put(None)

    def _record_timer(enable: bool) -> bool:
        timer_calls.append(enable)
        return True

    fake_module = types.SimpleNamespace(WinDivert=_FakeWinDivert)
    monkeypatch.setitem(sys.modules, "pydivert", fake_module)
    monkeypatch.setattr(windivert_mod, "_set_windows_timer_resolution", _record_timer)

    config = LinkShaperConfig(rtt_ms=2.0, loss_percent=0.0, rate_mbit=100.0, seed=1)
    shaper = WinDivertShaper(5555, config)
    with shaper:
        incoming.put(_FakePacket(src_port=40000, dst_port=5555, raw=b"a" * 200))
        incoming.put(_FakePacket(src_port=5555, dst_port=40000, raw=b"b" * 200))
        assert sent_event.wait(timeout=2.0)

    assert len(sent) == 2
    assert received_bufsizes and all(size == PACKET_BUFFER_SIZE for size in received_bufsizes)
    assert not send_after_close
    assert shaper.capture_error is None
    assert timer_calls == [True, False]


def test_windivert_shaper_balances_timer_on_failed_open_and_double_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timer_calls: list[bool] = []

    class _FailingWinDivert:
        def __init__(self, _filter_expr: str) -> None:
            pass

        def open(self) -> None:
            raise OSError("access denied")

    def _record_timer(enable: bool) -> bool:
        timer_calls.append(enable)
        return True

    fake_module = types.SimpleNamespace(WinDivert=_FailingWinDivert)
    monkeypatch.setitem(sys.modules, "pydivert", fake_module)
    monkeypatch.setattr(windivert_mod, "_set_windows_timer_resolution", _record_timer)

    shaper = WinDivertShaper(5555, LinkShaperConfig(rtt_ms=10.0, loss_percent=0.0, rate_mbit=10.0))
    with pytest.raises(OSError, match="access denied"):
        shaper.start()
    shaper.stop()
    shaper.stop()
    assert timer_calls == [True, False]


def test_windivert_shaper_closes_handle_and_records_capture_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = threading.Event()

    class _ErrorWinDivert:
        def __init__(self, _filter_expr: str) -> None:
            pass

        def open(self) -> None:
            pass

        def recv(self, bufsize: int = 1500) -> _FakePacket:
            raise OSError("insufficient buffer")

        def close(self) -> None:
            closed.set()

    fake_module = types.SimpleNamespace(WinDivert=_ErrorWinDivert)
    monkeypatch.setitem(sys.modules, "pydivert", fake_module)
    monkeypatch.setattr(windivert_mod, "_set_windows_timer_resolution", lambda _enable: False)

    shaper = WinDivertShaper(5555, LinkShaperConfig(rtt_ms=10.0, loss_percent=0.0, rate_mbit=10.0))
    shaper.start()
    try:
        assert closed.wait(timeout=2.0)
    finally:
        shaper.stop()
    assert isinstance(shaper.capture_error, OSError)


def test_benchmark_manager_reports_backend_and_allows_win_results_dir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = BenchmarkManager()
    assert DEFAULT_WIN_RESULTS_DIR.resolve() in manager.allowed_roots()

    overview = manager.overview()
    expected_backend = (
        "windivert" if os.name == "nt" else ("netem" if sys.platform == "linux" else "unsupported")
    )
    expected_real_out = str(DEFAULT_WIN_RESULTS_DIR if os.name == "nt" else DEFAULT_RESULTS_DIR)
    assert overview["real_backend"] == expected_backend
    assert overview["default_real_out"] == expected_real_out
    assert isinstance(overview["windivert_available"], bool)
    assert isinstance(overview["has_root"], bool)

    launched: list[tuple[str, list[str], list[str] | None]] = []

    async def _fake_launch(
        kind: str, cmd: list[str], follow_cmd: list[str] | None = None
    ) -> None:
        launched.append((kind, cmd, follow_cmd))

    monkeypatch.setattr(benchmarks_mod, "_is_windows", lambda: True)
    monkeypatch.setattr(manager, "_launch", _fake_launch)

    asyncio.run(manager.start_run(scenario="h4", sim=False, runs=3, auto_plot=True))
    asyncio.run(manager.start_plot(sim=False))

    assert len(launched) == 2
    run_kind, run_cmd, plot_follow = launched[0]
    assert run_kind == "run"
    assert "--windivert" in run_cmd
    assert str(DEFAULT_WIN_RESULTS_DIR) in run_cmd
    assert plot_follow is not None
    assert str(DEFAULT_WIN_RESULTS_DIR) in plot_follow

    plot_kind, plot_cmd, _ = launched[1]
    assert plot_kind == "plot"
    assert str(DEFAULT_WIN_RESULTS_DIR) in plot_cmd
