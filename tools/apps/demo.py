"""Live demo UI: eight streams per transport, one keystroke injects the drop (owner E, E-W7-01).

The presentation exhibit from the test catalog: a split view where the left panel is a TLS/TCP
single connection carrying eight logical streams and the right panel is one QUIC-lite connection
carrying the same eight streams. Every bar is fed by real delivery events - the QUIC-lite side runs
the actual ``Connection`` pair inside ``tools.sim``, the TCP side runs the real TLS baseline from
``tools/tcp_baseline/single_mux.py`` over loopback - so a bar that stops moving is a stream that
really stopped receiving.

Press ``d`` and one packet is dropped. QUIC-lite loses it through ``bench.drop_hook.DropHook`` (one
datagram carrying stream 0), so only stream 0 pauses; TCP cannot be told which stream to lose, so
the demo runs ``--drop-cmd`` (by default it just prints the iptables line a real run would use),
which is exactly the asymmetry the slides are about.

Keys (also shown at the bottom of the screen and in ``--help``)::

    d   inject one drop on both transports
    q   quit (Ctrl-C also works)

Usage::

    python tools/apps/demo.py --sim                     # rehearsal, no root, no netem
    sudo python tools/apps/demo.py                     # real run: netem namespaces, iptables drop
    python tools/apps/demo.py --sim --streams 4 --duration 20

``--sim`` uses the simulator for QUIC-lite and plain loopback TLS for TCP (no emulated RTT, no
loss): it proves the demo runs, it is not a measurement. Without ``--sim`` the QUIC-lite link is
still the simulator (the demo needs a virtual clock to stay responsive), so the honest way to say
it is: the UI is the exhibit, the numbers on the slides come from ``make bench`` and the H1/H2
plots.
"""
from __future__ import annotations

import argparse
import asyncio
import math
import os
import random
import select
import shlex
import signal
import subprocess
import sys
from dataclasses import dataclass, field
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
    # `demo` extra. The Web GUI, `--help` and the stream panels are stdlib-only, so a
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

from bench.drop_hook import DropHook  # noqa: E402
from quiclite.core.connection import Connection  # noqa: E402
from quiclite.core.interfaces import Config, StreamData  # noqa: E402
from tools.sim import runner as sim_runner  # noqa: E402
from tools.sim.clock import Scheduler  # noqa: E402
from tools.sim.link import SimLink  # noqa: E402
from tools.sim.runner import Simulation  # noqa: E402
from tools.sim.scenario import _TimerNudge  # noqa: E402
from tools.tcp_baseline import single_mux  # noqa: E402

DROP_STREAM = 0  # the stream whose packet H1 drops
DEFAULT_DROP_CMD = ""  # empty means: print the iptables line instead of running it
REFERENCE = 100  # bar width in "percent" units, so the numbers stay integers


@dataclass
class Counters:
    """Delivered messages per stream, plus how many were written."""

    sent: dict[int, int] = field(default_factory=dict)
    delivered: dict[int, int] = field(default_factory=dict)

    def mark_sent(self, stream: int) -> None:
        self.sent[stream] = self.sent.get(stream, 0) + 1

    def mark_delivered(self, stream: int) -> None:
        self.delivered[stream] = self.delivered.get(stream, 0) + 1

    def delivered_of(self, stream: int) -> int:
        return self.delivered.get(stream, 0)


class QuicPanel:
    """The right panel: one QUIC-lite connection, driven by the simulator's virtual clock."""

    def __init__(self, args: argparse.Namespace, scheduler: Scheduler) -> None:
        self.args = args
        self.scheduler = scheduler
        self.counters = Counters()
        self._delivered_bytes: dict[int, int] = {}
        # No qlog list is kept: nothing in the demo reads it back, and retaining every
        # qlog event for the whole run is unbounded memory growth. The drop hook still
        # receives the events it needs (packet number -> streams) through its own sink.
        self.streams = [4 * index for index in range(args.streams)]
        self.ticks = max(1, int(args.duration / (args.interval_ms / 1000)))
        self.expected_per_stream = self.ticks

        self.hook = DropHook(float("inf"), DROP_STREAM)  # armed by pressing d
        config = Config()
        self.client = _TimerNudge(
            Connection(
                True,
                config,
                random.Random(args.seed * 8 + 1),
                0.0,
                self.hook.sink(),
            )
        )
        self.server = _TimerNudge(
            Connection(False, config, random.Random(args.seed * 8 + 2), 0.0)
        )
        delay_s = args.rtt_ms / 2000
        link_cs = SimLink(
            scheduler,
            random.Random(args.seed * 8 + 3),
            lambda data: None,
            delay=delay_s,
            rate_bps=args.link_mbit * 1_000_000,
        )
        link_sc = SimLink(
            scheduler, random.Random(args.seed * 8 + 4), lambda data: None, delay=delay_s
        )
        link_cs.filters.append(self.hook.filter)
        self.sim = Simulation(self.client, self.server, link_cs, link_sc, scheduler)

    def advance(self, virtual_now: float) -> None:
        """Write every message that is due, then run the simulator up to ``virtual_now``.

        Each tick must step the simulator clock to the next tick boundary: ``_send_tick``
        only *schedules* the next wakeup, so without stepping, ``scheduler.now`` never
        changes, this loop never exits, and every pass queues another full round of
        messages into the send buffer until the process runs out of memory.
        """
        interval_s = self.args.interval_ms / 1000
        while self.scheduler.now + interval_s <= virtual_now:
            tick_time = math.ceil(self.scheduler.now / interval_s) * interval_s
            if tick_time > virtual_now:
                break
            if self.ticks and int(round(tick_time / interval_s)) >= self.ticks:
                break  # _send_tick() would refuse this tick and schedule nothing to wake us
            self._send_tick()
            self._step_until(tick_time + interval_s)
        self._step_until(virtual_now)
        self._drain()

    def _send_tick(self) -> None:
        payload = bytes(self.args.message_bytes)
        interval_s = self.args.interval_ms / 1000
        target = self.scheduler.now
        tick_index = int(round(target / interval_s))
        next_tick = (tick_index + 1) * interval_s
        if self.ticks and tick_index >= self.ticks:
            return
        if tick_index < 0:
            return
        for stream in self.streams:
            self.client.conn.send(stream, payload)
            self.counters.mark_sent(stream)
        if self.scheduler.peek() is None or self.scheduler.peek() > next_tick:
            self.scheduler.at(next_tick, lambda: None)  # keep the tick count and the clock in step

    def _step_until(self, virtual_now: float) -> None:
        old_watchdog = sim_runner.WATCHDOG_LIMIT
        sim_runner.WATCHDOG_LIMIT = 1_000_000
        try:
            self.sim.run_until(lambda sim: sim.scheduler.now >= virtual_now, virtual_now + 5.0)
        finally:
            sim_runner.WATCHDOG_LIMIT = old_watchdog

    def _drain(self) -> None:
        """Count delivered messages from the simulator's event lists, then clear them.

        ``Simulation`` already moves every connection event into its own lists on each
        step, so polling ``next_event()`` here would always see an empty queue (and the
        counters would stay at zero). Clearing also bounds memory: without it the lists
        retain every event for the whole run.
        """
        events, self.sim.server_events = self.sim.server_events, []
        self.sim.client_events.clear()  # the demo never displays client-side events
        msg_bytes = max(1, int(self.args.message_bytes))
        for event in events:
            if isinstance(event, StreamData) and event.data:
                sid = event.stream_id
                before = self._delivered_bytes.get(sid, 0)
                after = before + len(event.data)
                self._delivered_bytes[sid] = after
                for _ in range(after // msg_bytes - before // msg_bytes):
                    self.counters.mark_delivered(sid)

    def inject_drop(self) -> str:
        """Drop the next packet that carries stream 0 data, from now on."""
        self.hook.drop_at_s = self.scheduler.now
        self.hook.dropped_pn = None
        return f"quic-lite: dropping one datagram of stream {DROP_STREAM} (pn search armed)"

    def drop_report(self) -> str:
        summary = self.hook.summary()
        if summary["dropped_pn"] is None:
            return "quic-lite: no packet dropped yet"
        return (
            f"quic-lite: dropped pn {summary['dropped_pn']} at "
            f"{summary['dropped_at_s']:.3f} s (stream {summary['drop_stream']})"
        )

    def bars(self) -> Group:
        return _bars(self.streams, self.counters, self.expected_per_stream)


class TcpPanel:
    """The left panel: the real TLS/TCP baseline with eight logical streams on one connection."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.counters = Counters()
        self.streams = list(range(args.streams))
        self.ticks = max(1, int(args.duration / (args.interval_ms / 1000)))
        self.expected_per_stream = self.ticks
        self.sent_order: list[int] = []
        self.status = "starting"
        self._server: single_mux.TcpServer | None = None
        self._tasks: list[asyncio.Task[None]] = []
        self._closed = False

    async def start(self) -> None:
        self._server = await single_mux.run_server(0)
        reader, writer = await asyncio.open_connection(
            single_mux.HOST, self._server.port, ssl=single_mux.client_ssl_context()
        )
        self._writer = writer
        self._tasks = [
            asyncio.create_task(self._read_arrivals(reader)),
            asyncio.create_task(self._send_loop()),
        ]
        self.status = "handshake done (TLS 1.3 over one TCP connection)"

    async def _send_loop(self) -> None:
        interval_s = self.args.interval_ms / 1000
        payload = bytes(self.args.message_bytes)
        loop = asyncio.get_running_loop()
        start = loop.time()
        for tick in range(self.ticks):
            delay = start + tick * interval_s - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            for stream in self.streams:
                self._writer.write(single_mux.MESSAGE_HEADER.pack(stream, len(payload)) + payload)
                self.sent_order.append(stream)
                self.counters.mark_sent(stream)
            await self._writer.drain()
            if DROP_STREAM in self.streams and tick == 0:
                self.status = "sending 8 streams"
        self.status = "all messages written"

    async def _read_arrivals(self, reader: asyncio.StreamReader) -> None:
        """Every echo is one delivered message; order is preserved on a single connection."""
        index = 0
        while True:
            try:
                await reader.readexactly(single_mux.ARRIVAL.size)
            except (asyncio.IncompleteReadError, ConnectionError):
                return
            if index < len(self.sent_order):
                self.counters.mark_delivered(self.sent_order[index])
            index += 1

    def inject_drop(self) -> str:
        """TCP cannot name a stream, so the drop is a real command (iptables) or a printed line."""
        command = self.args.drop_cmd or DEFAULT_DROP_CMD
        if not command:
            return (
                "tcp: run iptables drop here (e.g. iptables -A OUTPUT -m statistic "
                "--mode nth --every 50 -j DROP); pass --drop-cmd to run it"
            )
        result = subprocess.run(shlex.split(command), capture_output=True, text=True, check=False)
        return f"tcp: ran {command!r} (exit {result.returncode})"

    def bars(self) -> Group:
        return _bars(self.streams, self.counters, self.expected_per_stream)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            try:
                await task
            except (asyncio.CancelledError, ConnectionError):
                pass
        try:
            self._writer.close()
            await asyncio.wait_for(self._writer.wait_closed(), timeout=1.0)
        except (AttributeError, asyncio.TimeoutError, ConnectionError, OSError):
            # wait_closed() can raise ssl.SSLError or hang on Python 3.10 SSL shutdown
            # (no ssl_shutdown_timeout before 3.11); abort so shutdown never stalls.
            if hasattr(self, "_writer"):
                self._writer.transport.abort()
        if self._server is not None:
            await self._server.close()


def _bars(streams: list[int], counters: Counters, expected: int) -> Group:
    """One labelled progress bar per stream, fed by the counters."""
    table = Table.grid(padding=(0, 1))
    table.add_column(justify="right", width=3)
    table.add_column(width=REFERENCE // 2)
    table.add_column(justify="right", width=9)
    for stream in streams:
        delivered = counters.delivered_of(stream)
        table.add_row(
            f"s{len(table.rows)}",
            ProgressBar(
                total=max(expected, 1),
                completed=min(delivered, expected),
                width=REFERENCE // 2,
                pulse=delivered == 0,
            ),
            f"{delivered}/{expected}",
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


def render(args: argparse.Namespace, quic: QuicPanel, tcp: TcpPanel, messages: list[str]) -> Table:
    """The whole screen: two panels, the keys line and the last few events."""
    layout = Table.grid(padding=(0, 1), expand=True)
    layout.add_column(ratio=1)
    layout.add_column(ratio=1)
    layout.add_row(
        Panel(tcp.bars(), title="[bold]TCP[/] single connection (8 streams)", subtitle=tcp.status),
        Panel(
            quic.bars(),
            title="[bold]QUIC-lite[/] one connection (8 streams)",
            subtitle=quic.drop_report(),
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


def _has_root() -> bool:
    geteuid = getattr(os, "geteuid", None)
    if geteuid is None:  # Windows has no uid at all
        return False
    try:
        return bool(geteuid() == 0)
    except OSError:  # pragma: no cover - cannot happen on Linux
        return False


def plain_status(args: argparse.Namespace, quic: QuicPanel, tcp: TcpPanel, elapsed: float) -> str:
    """One line for a recording or a log: the per-stream counts of both transports."""
    quic_counts = " ".join(str(quic.counters.delivered_of(stream)) for stream in quic.streams)
    tcp_counts = " ".join(str(tcp.counters.delivered_of(stream)) for stream in tcp.streams)
    return f"t={elapsed:5.1f}s  tcp[{tcp_counts}]  quic[{quic_counts}]"


async def run(args: argparse.Namespace, console: Console) -> int:
    """Drive both panels until the duration is over, or until q / Ctrl-C / SIGTERM."""
    scheduler = Scheduler()
    quic = QuicPanel(args, scheduler)
    tcp = TcpPanel(args)
    await tcp.start()

    messages = [f"started: {args.streams} streams, {args.duration:g} s"]
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # pragma: no cover - non-Linux
            pass
    started = loop.time()
    last_line = 0.0
    live = Live(render(args, quic, tcp, messages), console=console, refresh_per_second=10)
    with Keys() as keys:
        try:
            # A recording (or `timeout`) is not a terminal: rich would draw nothing at all, so a
            # one-line-per-second text mode keeps the run readable in a log file.
            if console.is_terminal:
                live.start()
            while not stop.is_set():
                elapsed = loop.time() - started
                if elapsed >= args.duration:
                    messages.append(f"done after {elapsed:.1f} s")
                    break
                key = keys.read()
                if key == "q":
                    messages.append("quit by key")
                    break
                if key == "d":
                    messages.append(quic.inject_drop())
                    messages.append(tcp.inject_drop())
                quic.advance(min(elapsed, quic.scheduler.now + 0.1))
                if console.is_terminal:
                    live.update(render(args, quic, tcp, messages))
                elif elapsed - last_line >= 1.0:
                    last_line = elapsed
                    console.print(
                        plain_status(args, quic, tcp, elapsed) + "  " + quic.drop_report()
                    )
                await asyncio.sleep(0.02)
            if not console.is_terminal:
                console.print(
                    plain_status(args, quic, tcp, min(loop.time() - started, args.duration))
                )
        finally:
            if console.is_terminal:
                live.stop()
            await tcp.close()
    _print_summary(console, quic, tcp)
    return 0


def _print_summary(console: Console, quic: QuicPanel, tcp: TcpPanel) -> None:
    """A last plain-text block, so a recorded demo still shows the numbers."""
    table = Table(title="delivered messages per stream", show_header=True)
    table.add_column("stream")
    table.add_column("TCP", justify="right")
    table.add_column("QUIC-lite", justify="right")
    for stream in tcp.streams:
        table.add_row(
            f"s{tcp.streams.index(stream)}",
            str(tcp.counters.delivered_of(stream)),
            str(quic.counters.delivered_of(quic.streams[tcp.streams.index(stream)])),
        )
    console.print(table)
    console.print(f"[dim]{quic.drop_report()}[/dim]")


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
        from tools.gui.engines import HolConfig
        from tools.gui.server import serve_gui

        hol_cfg = HolConfig(
            streams=args.streams,
            duration=args.duration,
            rtt_ms=args.rtt_ms,
            link_mbit=args.link_mbit,
            seed=args.seed,
            drop_cmd=args.drop_cmd,
            sim_mode=bool(args.sim or not args.drop_cmd),
        )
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
