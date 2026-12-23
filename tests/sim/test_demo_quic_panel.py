"""Regression tests for the shared HoL exhibit engine and terminal demo (tools/apps/demo.py).

Pins the properties that once broke in the terminal HoL exhibit:
- Stepping the QUIC-lite simulation forward in virtual time terminates and obeys the tick bound.
- Both simulator event lists (client and server) are drained on every step instead of retained.
- Whole messages (not individual ~1.1 KB packets) are counted.
- Keys, ``_has_root``, ``--help``, and the Web GUI work without ``rich`` installed.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import tools.apps.demo as demo
from tools.apps.demo import Keys
from tools.gui.engines.hol import HolConfig, HolDemoEngine

REPO_ROOT = Path(__file__).resolve().parents[2]


def _engine(
    *,
    streams: int = 2,
    duration: float = 2.0,
    interval_ms: float = 10.0,
    message_bytes: int = 1024,
    rtt_ms: float = 10.0,
) -> HolDemoEngine:
    return HolDemoEngine(
        HolConfig(
            streams=streams,
            duration=duration,
            interval_ms=interval_ms,
            message_bytes=message_bytes,
            rtt_ms=rtt_ms,
            link_mbit=20.0,
            seed=7,
        )
    )


@pytest.mark.timeout(30)
def test_advance_terminates_and_delivers() -> None:
    """Stepping HolDemoEngine forward in virtual time delivers data and stops on schedule."""
    engine = _engine()
    for step in range(1, 21):
        engine.step_quic_to(step * 0.1)  # virtual time 0.1 s .. 2.0 s

    assert engine._scheduler is not None
    assert engine._scheduler.now >= 1.9
    assert engine.quic_delivered[0] > 0
    # One tick writes at most one message per stream, and there are only `expected` ticks.
    assert engine.quic_sent[0] <= engine.expected


@pytest.mark.timeout(30)
def test_advance_drains_simulator_event_lists() -> None:
    """Events are counted and discarded, not retained for the whole run (AUD-12)."""
    engine = _engine()
    engine.step_quic_to(0.5)

    assert engine._sim is not None
    assert engine._sim.client_events == []
    assert engine._sim.server_events == []


# ---------------------------------------------------------------------------
# Keys: the Windows (msvcrt) branch, exercised on any OS with a fake module
# ---------------------------------------------------------------------------


def _fake_msvcrt(keys: list[str]) -> ModuleType:
    """A stand-in for Windows' msvcrt console input, fed from a list of characters."""
    module = ModuleType("msvcrt")
    pending = list(keys)

    def kbhit() -> bool:
        return bool(pending)

    def getwch() -> str:
        return pending.pop(0)

    module.kbhit = kbhit  # type: ignore[attr-defined]
    module.getwch = getwch  # type: ignore[attr-defined]
    return module


def _windows_keys(monkeypatch: pytest.MonkeyPatch, keys: list[str]) -> Keys:
    """A Keys instance on a fake Windows console, whatever OS the test runs on."""
    fake_stdin = SimpleNamespace(isatty=lambda: True)
    monkeypatch.setattr(sys, "stdin", fake_stdin)
    monkeypatch.setattr(demo.os, "name", "nt")
    monkeypatch.setitem(sys.modules, "msvcrt", _fake_msvcrt(keys))
    return Keys()


def test_windows_keys_reads_single_keypress(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows a keypress arrives without Enter and needs no terminal restore."""
    keys = _windows_keys(monkeypatch, ["d"])
    with keys:
        assert keys.read() == "d"
        assert keys.read() is None  # queue empty: kbhit() says no


def test_windows_keys_ctrl_c_and_arrow_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ctrl-C raises KeyboardInterrupt; arrow keys swallow their second byte."""
    keys = _windows_keys(monkeypatch, ["\x00", "H", "\x03"])
    with keys:
        assert keys.read() is None  # up-arrow prefix + its code byte, both consumed
        with pytest.raises(KeyboardInterrupt):
            keys.read()


def test_has_root_is_false_without_geteuid(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows has no uid: the demo's root check must answer False, not crash."""
    monkeypatch.delattr(demo.os, "geteuid")
    assert demo._has_root() is False


# ---------------------------------------------------------------------------
# `rich` is optional: --help and the Web GUI must work without it (CI has no rich)
# ---------------------------------------------------------------------------


def _run_without_rich(*args: str) -> subprocess.CompletedProcess[str]:
    """Run ``demo.py`` in a fresh interpreter whose ``rich`` import fails."""
    blocker = (
        "import runpy, sys\n"
        "sys.modules['rich'] = None  # makes `import rich.*` raise ImportError\n"
        "path, *flags = sys.argv[1:]\n"
        "sys.argv = ['demo.py', *flags]\n"
        "runpy.run_path(path, run_name='__main__')\n"
    )
    return subprocess.run(
        [sys.executable, "-c", blocker, str(REPO_ROOT / "tools" / "apps" / "demo.py"), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def test_help_works_without_rich() -> None:
    """``--help`` documents the flags even when the optional `demo` extra is missing."""
    res = _run_without_rich("--help")

    assert res.returncode == 0, res.stderr
    assert "--tui" in res.stdout
    assert "--port" in res.stdout
    assert "--sim" in res.stdout


def test_tui_without_rich_explains_the_missing_extra() -> None:
    """Asking for --tui without `rich` fails with instructions, not a traceback."""
    res = _run_without_rich("--tui", "--sim", "--duration", "1")

    assert res.returncode == 2
    assert "demo" in res.stderr and "pip install" in res.stderr
    assert "Traceback" not in res.stderr


@pytest.mark.timeout(30)
def test_quic_panel_counts_whole_messages_not_packets() -> None:
    """AUD-05: 16 KB messages must not be overcounted once per ~1.1 KB QUIC packet."""
    engine = _engine(streams=4, duration=1.0, interval_ms=20.0, message_bytes=16384, rtt_ms=20.0)
    engine.step_quic_to(0.5)
    for idx in range(4):
        assert engine.quic_delivered[idx] <= engine.quic_sent[idx]


def test_demo_run_uses_keys_context_manager() -> None:
    """AUD-05: demo.run enters Keys() context manager so POSIX cbreak mode is enabled."""
    import inspect

    src = inspect.getsource(demo.run)
    assert "with Keys() as keys:" in src


@pytest.mark.timeout(30)
def test_hol_drop_report_formats_dropped_packet() -> None:
    """drop_report formats DropHook.dropped_at without raising AttributeError."""
    engine = _engine(streams=2, duration=2.0, interval_ms=20.0, message_bytes=1024, rtt_ms=20.0)
    engine._build_quic()
    assert engine._hook is not None
    assert engine.drop_report() == "no drop yet (press d)"
    engine._hook.drop_at_s = 0.0
    for step in range(1, 21):
        engine.step_quic_to(step * 0.1)
        if engine._hook.dropped_pn is not None:
            break
    assert engine._hook.dropped_pn is not None
    report = engine.drop_report()
    assert f"dropped pn={engine._hook.dropped_pn}" in report
    assert "at t=" in report


def test_congestion_snapshot_keys_match_frontend() -> None:
    """Tab 2 snapshot provides t, blackhole_active, and log expected by app.js."""
    from tools.gui.engines.congestion import CongestionEngine

    snap = CongestionEngine().snapshot()
    assert isinstance(snap["t"], float)
    assert isinstance(snap["blackhole_active"], bool)
    assert isinstance(snap["log"], list)


def test_tui_bars_clamp_to_narrow_panel() -> None:
    """On an 80-col terminal, s0..s3 labels and counts stay visible without truncation."""
    pytest.importorskip("rich")
    from io import StringIO

    from rich.console import Console
    from rich.panel import Panel

    buf = StringIO()
    console = Console(file=buf, width=39, force_terminal=False)
    console.print(Panel(demo._bars([202, 202, 202, 202], 1200, width=80, panel_width=39)))
    out = buf.getvalue()
    assert "s0" in out
    assert "s3" in out
    assert "202/1200" in out
