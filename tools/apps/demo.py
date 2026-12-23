"""Live demo UI: eight streams per transport, one keystroke injects the drop (owner E, E-W7-01).

The presentation exhibit from the test catalog: a split view where the left panel is a TLS/TCP
single connection carrying eight logical streams and the right panel is one QUIC-lite connection
carrying the same eight streams. Both the Web GUI (default) and the Rich terminal UI (``--tui``)
drive the same ``tools.gui.engines.hol.HolDemoEngine`` so delivery counters, drop hooks, and TCP
stall / ``--drop-cmd`` behaviour have a single source of truth.

Keys (terminal UI, also shown at the bottom of the screen and in ``--help``)::

    d   inject one drop on both transports
    q   quit (Ctrl-C also works)

Usage::

    python tools/apps/demo.py                           # Web GUI (default, stdlib-only)
    python tools/apps/demo.py --tui --sim               # Rich terminal UI rehearsal
    python tools/apps/demo.py --tui --sim --streams 4 --duration 20
"""
from __future__ import annotations

import argparse
import asyncio
import os
import select
import signal
import sys
from pathlib import Path
from typing import Any

try:  # POSIX only; on Windows the terminal UI falls back to line input (see Keys)
    import termios
    import tty
except ImportError:  # pragma: no cover - exercised only on Windows
    termios = None  # type: ignore[assignment]
    tty = None  # type: ignore[assignment]

REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

try:  # the terminal (--tui) view is the only part of the demo that needs the optional
    # `demo` extra. The Web GUI, `--help` and the HoL engine are stdlib-only, so a
    # missing `rich` must not stop them: `pip install -e ".[dev]"` (CI) has no rich.
    from rich.console import Console, Group  # noqa: E402
    from rich.live import Live  # noqa: E402
    from rich.panel import Panel  # noqa: E402
    from rich.progress_bar import ProgressBar  # noqa: E402
    from rich.table import Table  # noqa: E402
    from rich.text import Text  # noqa: E402
except ImportError:  # pragma: no cover - exercised in CI, which installs only [dev]
    RICH_ERROR: str | None = (
        "the terminal UI (--tui) needs the 'demo' extra: python -m pip install -e '.[demo]'"
    )
else:
    RICH_ERROR = None

from tools.gui.engines.hol import HolConfig, HolDemoEngine  # noqa: E402

DROP_STREAM = 0  # the stream whose packet H1 drops
DEFAULT_DROP_CMD = ""  # empty means: use the userspace TCP stall proxy
REFERENCE = 100  # bar width in "percent" units, so the numbers stay integers


def _bars(
    delivered: list[int],
    expected: int,
    *,
    width: int = REFERENCE,
    panel_width: int | None = None,
) -> Group:
    """One labelled progress bar per stream, fed by HolDemoEngine counters."""
    label_w = max(3, len(f"s{max(len(delivered) - 1, 0)}"))
    count_w = max(9, len(f"{expected}/{expected}"))
    bar_width = max(10, width // 2)
    if panel_width is not None:
        # Leave room for panel borders/padding (4), label, count, and 2 column gaps (2).
        max_bar = max(4, panel_width - 4 - label_w - count_w - 2)
        bar_width = min(bar_width, max_bar)
    table = Table.grid(padding=(0, 1))
    table.add_column(justify="right", width=label_w, no_wrap=True)
    table.add_column(width=bar_width)
    table.add_column(justify="right", width=count_w, no_wrap=True)
    for idx, count in enumerate(delivered):
        table.add_row(
            f"s{idx}",
            ProgressBar(
                total=max(expected, 1),
                completed=min(count, expected),
                width=bar_width,
                pulse=count == 0,
            ),
            f"{count}/{expected}",
        )
    return Group(table)


class Keys:
    """Single keypresses without pressing Enter, when stdin is a terminal.

    POSIX uses ``termios`` cbreak mode plus ``select``; Windows uses ``msvcrt`` (the console
    already delivers a keypress without Enter, so there is nothing to restore).
    """

    def __init__(self) -> None:
        self.enabled = sys.stdin is not None and sys.stdin.isatty()
        self._saved: list[Any] | None = None
        self._windows = os.name == "nt"

    def __enter__(self) -> Keys:
        if not self.enabled:
            return self
        if self._windows:
            try:
                import msvcrt  # noqa: F401  - imported again in read(); proves the module exists
            except ImportError:  # pragma: no cover - msvcrt ships with CPython on Windows
                self.enabled = False
            return self
        if termios is None or tty is None:  # pragma: no cover - exotic non-POSIX platform
            self.enabled = False
            return self
        try:
            fd = sys.stdin.fileno()
            self._saved = termios.tcgetattr(fd)
            tty.setcbreak(fd)
        except (termios.error, OSError, ValueError):
            self.enabled = False
        return self

    def read(self) -> str | None:
        if not self.enabled:
            return None
        if self._windows:
            import msvcrt

            if not msvcrt.kbhit():
                return None
            key = msvcrt.getwch()
            if key == "\x03":  # Ctrl-C is not a signal on a Windows console
                raise KeyboardInterrupt
            if key in ("\x00", "\xe0"):  # arrow / function key: drop its second byte
                msvcrt.getwch()
                return None
            return key
        ready, _, _ = select.select([sys.stdin], [], [], 0)
        return sys.stdin.read(1) if ready else None

    def close(self) -> None:
        """Restore the terminal; safe to call more than once."""
        if self.enabled and self._saved is not None and termios is not None:
            try:
                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, self._saved)
            except (termios.error, OSError, ValueError):
                pass
            self._saved = None

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _has_root() -> bool:
    geteuid = getattr(os, "geteuid", None)
    if geteuid is None:  # Windows has no uid at all
        return False
    try:
        return bool(geteuid() == 0)
    except OSError:  # pragma: no cover - cannot happen on Linux
        return False


def render(
    args: argparse.Namespace,
    snap: dict[str, Any],
    drop_report: str,
    messages: list[str],
    *,
    console_width: int = 80,
) -> Table:
    """The whole screen: two panels, the keys line and the last few events."""
    expected = int(snap["expected"])
    panel_width = max(24, (console_width - 2) // 2)
    layout = Table.grid(padding=(0, 1), expand=True)
    layout.add_column(ratio=1)
    layout.add_column(ratio=1)
    layout.add_row(
        Panel(
            _bars(
                snap["tcp"]["delivered"],
                expected,
                width=args.width,
                panel_width=panel_width,
            ),
            title=f"[bold]TCP[/] single connection ({args.streams} streams)",
            subtitle=str(snap["tcp"]["status"]),
        ),
        Panel(
            _bars(
                snap["quic"]["delivered"],
                expected,
                width=args.width,
                panel_width=panel_width,
            ),
            title=f"[bold]QUIC-lite[/] one connection ({args.streams} streams)",
            subtitle=drop_report,
        ),
    )
    keys = Text.from_markup(
        "[bold]d[/] inject one drop   [bold]q[/] quit   "
        f"· {args.message_bytes} B per message every {args.interval_ms} ms · "
        f"{'sim' if args.sim else 'netem' if _has_root() else 'no root: sim link'} · "
        f"{'keys disabled (stdin is not a terminal)' if not sys.stdin.isatty() else 'press d'}"
    )
    events = Group(*(Text(line, style="dim") for line in messages[-3:]))
    footer = Table.grid(padding=(0, 0))
    footer.add_column()
    footer.add_row(keys)
    footer.add_row(events)
    layout.add_row(footer)
    return layout


def plain_status(snap: dict[str, Any], elapsed: float) -> str:
    """One line for a recording or a log: the per-stream counts of both transports."""
    tcp_counts = " ".join(str(c) for c in snap["tcp"]["delivered"])
    quic_counts = " ".join(str(c) for c in snap["quic"]["delivered"])
    return f"t={elapsed:5.1f}s  tcp[{tcp_counts}]  quic[{quic_counts}]"


def _hol_config_from_args(args: argparse.Namespace, *, tui: bool) -> HolConfig:
    cfg = HolConfig(
        streams=args.streams,
        duration=args.duration,
        rtt_ms=args.rtt_ms,
        link_mbit=args.link_mbit,
        seed=args.seed,
        drop_stream=DROP_STREAM,
        drop_cmd=args.drop_cmd,
    )
    if tui:
        cfg.message_bytes = args.message_bytes
        cfg.interval_ms = args.interval_ms
    return cfg


async def run(args: argparse.Namespace, console: Console) -> int:
    """Drive HolDemoEngine in the terminal until duration ends or q / Ctrl-C / SIGTERM."""
    engine = HolDemoEngine(_hol_config_from_args(args, tui=True))
    await engine.start()

    messages = [f"started: {args.streams} streams, {args.duration:g} s"]
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # pragma: no cover - non-Linux
            pass
    last_line = 0.0
    live = Live(
        render(
            args,
            engine.snapshot(),
            engine.drop_report(),
            messages,
            console_width=console.width,
        ),
        console=console,
        refresh_per_second=10,
    )
    with Keys() as keys:
        try:
            # A recording (or `timeout`) is not a terminal: rich would draw nothing at all, so a
            # one-line-per-second text mode keeps the run readable in a log file.
            if console.is_terminal:
                live.start()
            while not stop.is_set() and engine.running:
                key = keys.read()
                if key == "q":
                    messages.append("quit by key")
                    break
                if key == "d":
                    res = await engine.inject_drop(DROP_STREAM)
                    messages.append(str(res["message"]))
                snap = engine.snapshot()
                elapsed = float(snap["elapsed"])
                if console.is_terminal:
                    live.update(
                        render(
                            args,
                            snap,
                            engine.drop_report(),
                            messages,
                            console_width=console.width,
                        )
                    )
                elif elapsed - last_line >= 1.0:
                    last_line = elapsed
                    console.print(plain_status(snap, elapsed) + "  " + engine.drop_report())
                await asyncio.sleep(0.05)
            snap = engine.snapshot()
            if not console.is_terminal:
                console.print(plain_status(snap, float(snap["elapsed"])))
        finally:
            if console.is_terminal:
                live.stop()
            await engine.stop()
    _print_summary(console, engine.snapshot(), engine.drop_report())
    return 0


def _print_summary(console: Console, snap: dict[str, Any], drop_report: str) -> None:
    """A last plain-text block, so a recorded demo still shows the numbers."""
    table = Table(title="delivered messages per stream", show_header=True)
    table.add_column("stream")
    table.add_column("TCP", justify="right")
    table.add_column("QUIC-lite", justify="right")
    tcp_del = snap["tcp"]["delivered"]
    quic_del = snap["quic"]["delivered"]
    for idx in range(len(tcp_del)):
        table.add_row(f"s{idx}", str(tcp_del[idx]), str(quic_del[idx]))
    console.print(table)
    console.print(f"[dim]{drop_report}[/dim]")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Command line. Launches the Web GUI by default; pass ``--tui`` for the Rich terminal UI."""
    parser = argparse.ArgumentParser(
        description="Live QUIC-lite presentation demo (Web GUI by default; --tui for terminal).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Keys (terminal UI): d = inject one drop (QUIC-lite via the drop hook, TCP via\n"
            "--drop-cmd or the userspace stall proxy), q = quit. The Web GUI uses d, Space\n"
            "(pause/resume), r (reset), 1-5 (tabs) and t (theme). --sim needs no root.\n"
        ),
    )
    parser.add_argument(
        "--tui", action="store_true", help="use the Rich terminal UI instead of the Web GUI"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Web GUI bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Web GUI bind port (default 8765)")
    parser.add_argument(
        "--no-open", action="store_true", help="do not automatically open the browser in Web GUI"
    )
    parser.add_argument("--sim", action="store_true", help="rehearsal mode: no root, no netem")
    parser.add_argument("--streams", type=int, default=8, help="streams per transport (default 8)")
    parser.add_argument(
        "--message-bytes", type=int, default=16384, help="message size for --tui (default 16384)"
    )
    parser.add_argument(
        "--interval-ms", type=float, default=10.0, help="send interval for --tui (default 10)"
    )
    parser.add_argument("--duration", type=float, default=60.0, help="seconds to show (default 60)")
    parser.add_argument("--rtt-ms", type=float, default=100.0, help="QUIC-lite RTT (default 100)")
    parser.add_argument(
        "--link-mbit", type=float, default=20.0, help="QUIC-lite link rate (default 20)"
    )
    parser.add_argument("--seed", type=int, default=7, help="simulator seed (default 7)")
    parser.add_argument(
        "--drop-cmd",
        default=DEFAULT_DROP_CMD,
        help="command the d key runs for the TCP panel (default: userspace stall proxy / print)",
    )
    parser.add_argument("--width", type=int, default=REFERENCE, help="bar width for --tui (100)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the demo (Web GUI by default, or Rich terminal UI with ``--tui``)."""
    args = parse_args(argv)
    if args.streams < 1:
        print("--streams must be at least 1", file=sys.stderr)
        return 2
    if not args.tui:
        from tools.gui.server import serve_gui

        hol_cfg = _hol_config_from_args(args, tui=False)
        should_open = (not args.no_open) and sys.stdout.isatty()
        try:
            return asyncio.run(
                serve_gui(
                    host=args.host,
                    port=args.port,
                    open_browser=should_open,
                    autostart_hol=True,
                    hol_config=hol_cfg,
                )
            )
        except KeyboardInterrupt:
            return 0

    if RICH_ERROR is not None:
        # The Web GUI (the default) needs no extra dependency; only --tui does.
        print(RICH_ERROR, file=sys.stderr)
        return 2

    console = Console()
    try:
        return asyncio.run(run(args, console))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
