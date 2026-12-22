"""Regression tests for the terminal demo's QUIC-lite panel (tools/apps/demo.py).

``QuicPanel.advance`` once looped forever: its exit condition depended on the simulator
clock, but a tick only *scheduled* the next wakeup without stepping the clock, so every
pass queued another round of messages into the send buffer until the process ran out of
memory. These tests pin the two properties that broke: ``advance`` terminates (the
``timeout`` marker turns a hang into a failure) and the simulator's per-run event lists
are drained instead of retained.

Nothing here needs ``rich``: the panels, the keys and ``--help`` are stdlib-only, and
that is deliberate - CI installs only the ``dev`` extra, which has no ``rich``.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import tools.apps.demo as demo
from tools.apps.demo import Keys, QuicPanel
from tools.sim.clock import Scheduler

REPO_ROOT = Path(__file__).resolve().parents[2]


def _panel() -> QuicPanel:
    args = SimpleNamespace(
        streams=2,
        duration=2.0,
        interval_ms=10.0,
        message_bytes=1024,
        rtt_ms=10.0,
        link_mbit=20.0,
        seed=7,
    )
    return QuicPanel(args, Scheduler())


@pytest.mark.timeout(30)
def test_advance_terminates_and_delivers() -> None:
    """Stepping the panel forward in virtual time delivers data and stops on schedule."""
    panel = _panel()
    for step in range(1, 21):
        panel.advance(step * 0.1)  # virtual time 0.1 s .. 2.0 s

    assert panel.scheduler.now >= 1.9
    assert panel.counters.delivered_of(panel.streams[0]) > 0
    # One tick writes at most one message per stream, and there are only `ticks` ticks:
    # the old infinite loop blew straight past this bound.
    assert panel.counters.sent.get(panel.streams[0], 0) <= panel.ticks


@pytest.mark.timeout(30)
def test_advance_drains_simulator_event_lists() -> None:
    """Events are counted and discarded, not retained for the whole run."""
    panel = _panel()
    panel.advance(0.5)

    assert panel.sim.client_events == []
    assert panel.sim.server_events == []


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
    """Run ``demo.py`` in a fresh interpreter whose ``rich`` import fails.

    A child process, not a monkeypatch: this checks what CI really sees (``rich`` truly
    absent, so even ``sys.modules`` tricks would not be enough), including the module's
    import order and its friendly error message.
    """
    blocker = (
        "import runpy, sys\n"
        "sys.modules['rich'] = None  # makes `import rich.*` raise ImportError\n"
        # `python -c <code> <script> <args...>`: argv[0] is '-c', so the script is argv[1].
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
    args = SimpleNamespace(
        streams=4,
        duration=1.0,
        interval_ms=20.0,
        message_bytes=16384,
        rtt_ms=20.0,
        link_mbit=20.0,
        seed=7,
    )
    panel = QuicPanel(args, Scheduler())
    panel.advance(0.5)
    for sid in panel.streams:
        assert panel.counters.delivered_of(sid) <= panel.counters.sent.get(sid, 0)


def test_demo_run_uses_keys_context_manager() -> None:
    """AUD-05: demo.run enters Keys() context manager so POSIX cbreak mode is enabled."""
    import inspect

    src = inspect.getsource(demo.run)
    assert "with Keys() as keys:" in src

