"""Benchmark runner for the H1 to H5 scenario files (owner E, task E-W6-02).

Usage::

    python bench/run.py --scenario h1 --out bench/results/h1        # real netem run (root)
    python bench/run.py --scenario h1 --sim --out /tmp/h1_sim       # dry run, no root
    python bench/run.py --all --sim --out /tmp/all                  # every scenario

Each scenario file (``bench/scenarios/h*.json``) describes cells as the product of
``transports`` x ``loss_percent`` x ``rtt_ms`` x ``streams``. One cell = one transport at one
(loss, RTT, streams) point; it is run ``runs_per_cell`` times and the first run is thrown away
as the warm-up the "Rules for credible numbers" ask for.

A message latency is measured from the moment the application writes the message to the
moment the receiver delivers those bytes in order to its application - the same definition
for every transport, which is what makes the comparison fair.

Outputs, under ``--out``:

- ``runs/<cell-id>-run<NN>.jsonl``: one object per message, ``{"stream", "index",
  "latency_ms"}``, plus a first object describing the run;
- ``meta.json``: kernel, Python, git commit, tc commands, seeds, per-cell summaries
  (median/p25/p75 and p50/p95/p99) and the drop that H1 injected.

Simulator mode (``--sim``) uses ``tools/sim`` with a rate-limited link: it needs no root, so
the whole runner can be tested on any machine. The real mode runs the same cells between two
netem namespaces and must be started by a human with root (see the manual).
"""
from __future__ import annotations

import argparse
import json
import platform
import random
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
# ``bench`` and ``tools`` live at the repository root, ``quiclite`` in ``src``. Both are added
# explicitly because a root run (``sudo python bench/run.py ...``) does not see the editable
# install that puts ``src`` on the path for the normal user - without this the runner dies with
# ModuleNotFoundError: No module named 'quiclite' (found by the human's first real run).
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from bench.drop_hook import DropHook  # noqa: E402
from bench.stats import discard_warmup, median_iqr, percentiles  # noqa: E402
from quiclite.core.connection import Connection  # noqa: E402
from quiclite.core.interfaces import Config, StreamData  # noqa: E402
from tools.sim import runner as sim_runner  # noqa: E402
from tools.sim.clock import Scheduler  # noqa: E402
from tools.sim.link import SimLink  # noqa: E402
from tools.sim.runner import Simulation  # noqa: E402
from tools.sim.scenario import _TimerNudge  # noqa: E402

SCENARIO_DIR = REPO_ROOT / "bench" / "scenarios"
SCENARIO_NAMES = ("h1", "h2", "h3", "h4", "h5")
SIM_MAX_TIME = 600.0  # virtual seconds before a simulated run is declared stuck
SIM_WATCHDOG = 5_000_000  # steps, for the same reason
NETEM_LOG = "netem_setup.txt"


def load_scenario(name: str) -> dict[str, Any]:
    """Read one scenario file and check the id inside it matches the file name."""
    path = SCENARIO_DIR / f"{name}.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if data.get("id") != name.upper():
        raise SystemExit(f"{path} describes {data.get('id')!r}, expected {name.upper()!r}")
    return data


def cells_of(scenario: dict[str, Any]) -> list[dict[str, Any]]:
    """The product transports x loss x rtt x streams (and tcp_congestion for H5)."""
    out: list[dict[str, Any]] = []
    tcp_ccs: list[str | None] = scenario.get("tcp_congestion") or [None]
    for transport in scenario["transports"]:
        ccs: list[str | None] = tcp_ccs if transport.startswith("tcp") else [None]
        for cc in ccs:
            for loss in scenario["loss_percent"]:
                for rtt in scenario["rtt_ms"]:
                    for streams in scenario["streams"]:
                        cell: dict[str, Any] = {
                            "transport": transport,
                            "loss_percent": loss,
                            "rtt_ms": rtt,
                            "streams": streams,
                        }
                        if cc is not None:
                            cell["tcp_congestion"] = cc
                        out.append(cell)
    return out


def cell_id(scenario_id: str, cell: dict[str, Any]) -> str:
    """A file-name-safe id such as ``H1-quiclite-l0-rtt50-s8``."""
    base = (
        f"{scenario_id}-{cell['transport']}-l{cell['loss_percent']}"
        f"-rtt{cell['rtt_ms']}-s{cell['streams']}"
    )
    cc = cell.get("tcp_congestion")
    return f"{base}-cc{cc}" if cc else base


def stream_ids(count: int) -> list[int]:
    """Client-initiated bidirectional stream ids of one QUIC-lite connection."""
    return [4 * index for index in range(count)]


def _duration(scenario: dict[str, Any]) -> float:
    """Seconds one run lasts according to the scenario file."""
    return scenario["messages_per_stream"] * scenario["interval_ms"] / 1000


# ---------------------------------------------------------------------------
# Simulator mode
# ---------------------------------------------------------------------------


def _sim_run(
    scenario: dict[str, Any], cell: dict[str, Any], seed: int
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one cell once in the simulator and return (message latencies, run info)."""
    hook = (
        DropHook(scenario["drop_at_s"], scenario["drop_stream"])
        if "drop_at_s" in scenario
        else None
    )
    qlog: list[dict[str, Any]] = []
    client_sink: Callable[[dict[str, Any]], None] = (
        hook.sink(qlog.append) if hook is not None else qlog.append
    )
    config = Config(idle_timeout=300.0)
    client = _TimerNudge(
        Connection(True, config, random.Random(seed * 8 + 1), 0.0, client_sink)
    )
    server = _TimerNudge(Connection(False, config, random.Random(seed * 8 + 2), 0.0))

    scheduler = Scheduler()
    delay_s = cell["rtt_ms"] / 1000 / 2
    link_cs = SimLink(
        scheduler,
        random.Random(seed * 8 + 3),
        lambda data: None,
        delay=delay_s,
        loss=cell["loss_percent"] / 100,
        rate_bps=scenario["link_mbit"] * 1_000_000,
    )
    link_sc = SimLink(
        scheduler, random.Random(seed * 8 + 4), lambda data: None, delay=delay_s
    )
    if hook is not None:
        link_cs.filters.append(hook.filter)
    sim = Simulation(client, server, link_cs, link_sc, scheduler)

    ids = stream_ids(cell["streams"])
    # Deterministic payload: same bytes for the same seed, different from zero so a
    # silently truncated message cannot look like a correct delivery.
    message = bytes(((seed * 31 + index) & 0xFF) for index in range(scenario["message_bytes"]))
    total = scenario["messages_per_stream"]
    interval_s = scenario["interval_ms"] / 1000
    write_offsets = {sid: 0 for sid in ids}
    sent_per_stream = {sid: 0 for sid in ids}
    # Pending messages per stream: (offset, end, write_time, index) in write order.
    pending: dict[int, list[tuple[int, int, float, int]]] = {sid: [] for sid in ids}
    latencies: list[dict[str, Any]] = []
    delivered = {sid: 0 for sid in ids}
    expected = total * len(ids)

    def write_tick(tick: int) -> None:
        now = scheduler.now
        fin = tick == total - 1
        for sid in ids:
            sent_per_stream[sid] += 1
            start = write_offsets[sid]
            client.conn.send(sid, message, fin)
            pending[sid].append((start, start + len(message), now, sent_per_stream[sid] - 1))
            write_offsets[sid] += len(message)

    for tick in range(total):
        scheduler.at(tick * interval_s, lambda tick=tick: write_tick(tick))

    processed = 0

    def consume() -> None:
        nonlocal processed
        while processed < len(sim.server_events):
            event = sim.server_events[processed]
            processed += 1
            if not isinstance(event, StreamData):
                continue
            sid = event.stream_id
            delivered[sid] += len(event.data)
            queue = pending[sid]
            while queue and delivered[sid] >= queue[0][1]:
                start, _, wrote_at, index = queue.pop(0)
                latencies.append(
                    {
                        "stream": sid,
                        "index": index,
                        "sent_at_s": round(wrote_at, 6),
                        "delivered_at_s": round(scheduler.now, 6),
                        "latency_ms": (scheduler.now - wrote_at) * 1000,
                    }
                )

    def done(_sim: Simulation) -> bool:
        consume()
        return len(latencies) >= expected

    old_watchdog = sim_runner.WATCHDOG_LIMIT
    sim_runner.WATCHDOG_LIMIT = SIM_WATCHDOG
    try:
        finished = sim.run_until(done, SIM_MAX_TIME)
    finally:
        sim_runner.WATCHDOG_LIMIT = old_watchdog
    consume()

    info: dict[str, Any] = {
        "mode": "sim",
        "seed": seed,
        "messages": len(latencies),
        "expected_messages": expected,
        "finished": finished,
        "virtual_seconds": round(scheduler.now, 6),
        "packets_sent": sum(1 for event in qlog if event["name"] == "packet_sent"),
    }
    if hook is not None:
        info["drop"] = hook.summary()
    return latencies, info


# ---------------------------------------------------------------------------
# Real mode: two netem namespaces, one child process per side
# ---------------------------------------------------------------------------

CLIENT_CORE = "2"
SERVER_CORE = "3"
CLIENT_IP = "10.99.0.1"
SERVER_IP = "10.99.0.2"
PORT = 4433
TRANSFER_TIMEOUT = 300.0
# ``--loopback`` runs the same client/server pair on 127.0.0.1 with no namespaces, so the
# real path can be debugged by anyone: no root, no netem. It is a development aid, not a
# measurement (the numbers have no emulated RTT or rate).
LOOPBACK = False


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=check)


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def setup_namespaces(rtt_ms: float, loss_percent: float, rate_mbit: float, out: Path) -> list[str]:
    """(Re)create the qa/qb pair and return the tc commands that were applied."""
    existing = _run(["ip", "netns", "list"], check=False).stdout
    if existing.strip():
        _run(["bash", "tools/netem/teardown.sh"], check=False)
    setup = _run(
        ["bash", "tools/netem/setup_ns.sh", str(rtt_ms), str(loss_percent), str(rate_mbit)]
    )
    out.mkdir(parents=True, exist_ok=True)
    (out / NETEM_LOG).write_text(setup.stdout + setup.stderr, encoding="utf-8")
    return [
        line.removeprefix("+ ").strip()
        for line in setup.stdout.splitlines()
        if line.startswith("+ ") and " tc " in line
    ]


def teardown_namespaces() -> None:
    _run(["bash", "tools/netem/teardown.sh"], check=False)


def _wait_for(path: Path, timeout: float = 30.0) -> None:
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        time.sleep(0.05)
    raise TimeoutError(f"timed out waiting for {path}")


class _DropTransport:
    """Outbound UDP transport wrapper that applies ``DropHook.filter`` on real runs."""

    def __init__(self, transport: Any, hook: DropHook, started_at: float) -> None:
        self._transport = transport
        self._hook = hook
        self._started_at = started_at

    def sendto(self, data: bytes, addr: tuple[str, int]) -> None:
        import time

        if self._hook.filter(data, time.perf_counter() - self._started_at) is None:
            return
        self._transport.sendto(data, addr)

    def close(self) -> None:
        self._transport.close()


async def _child_client_quiclite(plan: dict[str, Any], port: int) -> None:
    """QUIC-lite client side of one real run: write messages, apply DropHook, record times."""
    import asyncio
    import time

    from quiclite.core.interfaces import Closed
    from quiclite.io.api import connect
    from tools.qlog_sink import QlogFile
    from tools.tcp_baseline.single_mux import iter_tick_schedule

    scenario, cell = plan["scenario"], plan["cell"]
    out = Path(plan["out"])
    ids = stream_ids(cell["streams"])
    message = b"x" * scenario["message_bytes"]
    interval = scenario["interval_ms"] / 1000
    total = scenario["messages_per_stream"]
    include_handshake = scenario.get("id") == "H4" or bool(scenario.get("include_handshake"))

    t_connect_start = time.perf_counter()
    client = await connect((SERVER_IP, port))
    hook = (
        DropHook(scenario["drop_at_s"], scenario["drop_stream"])
        if "drop_at_s" in scenario
        else None
    )
    sink = QlogFile(out / f"{plan['cell_id']}-run{plan['run']:02d}.qlog")
    t0 = t_connect_start if include_handshake else time.perf_counter()
    client.driver.conn.qlog = hook.sink(sink) if hook is not None else sink  # type: ignore[attr-defined]
    if hook is not None:
        client.driver.transport = _DropTransport(client.driver.transport, hook, t0)
    writes: list[list[float]] = []
    try:
        async for tick in iter_tick_schedule(total, interval):
            fin = tick == total - 1
            for sid in ids:
                t_write = (
                    t_connect_start if (include_handshake and tick == 0) else time.perf_counter()
                )
                writes.append([sid, tick, t_write])
                client.send(sid, message, fin=fin)
        done_buf = bytearray()
        while True:
            event = await asyncio.wait_for(client.recv_event(), TRANSFER_TIMEOUT)
            if isinstance(event, Closed):
                raise RuntimeError(f"connection closed early: {event.reason}")
            if isinstance(event, StreamData):
                done_buf.extend(event.data)
                if b"done" in done_buf:
                    break
        _write_json(
            out / f"{plan['cell_id']}-run{plan['run']:02d}-client.json",
            {"t0": t0, "writes": writes, "drop": hook.summary() if hook is not None else None},
        )
    finally:
        await client.close()
        sink.close()


async def _child_client_tcp(plan: dict[str, Any], port: int) -> None:
    """TCP-over-TLS client side (``tcp_single`` or ``tcp_parallel``) of one real run."""
    from tools.tcp_baseline import parallel, single_mux

    scenario, cell = plan["scenario"], plan["cell"]
    out = Path(plan["out"])
    interval = scenario["interval_ms"] / 1000
    total = scenario["messages_per_stream"]
    duration = max(interval, total * interval)
    include_handshake = scenario.get("id") == "H4" or bool(scenario.get("include_handshake"))
    runner = parallel if cell["transport"] == "tcp_parallel" else single_mux
    records = await runner.run_client(
        port,
        streams=cell["streams"],
        message_size=scenario["message_bytes"],
        interval=interval,
        duration=duration,
        host=SERVER_IP,
        messages_per_stream=total,
        tcp_congestion=cell.get("tcp_congestion"),
        include_handshake=include_handshake,
    )
    t0 = min((t_write for _, t_write, _ in records), default=0.0)
    counts: dict[int, int] = {}
    latencies: list[dict[str, Any]] = []
    for stream_id, t_write, t_deliver in records:
        idx = counts.get(stream_id, 0)
        counts[stream_id] = idx + 1
        latencies.append(
            {
                "stream": stream_id,
                "index": idx,
                "sent_at_s": round(max(0.0, t_write - t0), 6),
                "delivered_at_s": round(max(0.0, t_deliver - t0), 6),
                "latency_ms": max(0.0, (t_deliver - t_write) * 1000),
            }
        )
    _write_json(
        out / f"{plan['cell_id']}-run{plan['run']:02d}-client.json",
        {"latencies": latencies, "expected": total * cell["streams"], "drop": None},
    )


async def _child_client(cell_file: Path) -> None:
    """Client side of one real run: dispatch by ``cell['transport']``."""
    plan = json.loads(cell_file.read_text(encoding="utf-8"))
    out = Path(plan["out"])
    ready = json.loads(
        (out / f"{plan['cell_id']}-run{plan['run']:02d}-server-ready.json").read_text(
            encoding="utf-8"
        )
    )
    port = int(ready.get("port", PORT))
    transport = plan["cell"]["transport"]
    if transport == "quiclite":
        await _child_client_quiclite(plan, port)
    elif transport in ("tcp_single", "tcp_parallel"):
        await _child_client_tcp(plan, port)
    else:
        raise ValueError(f"unsupported transport: {transport}")


async def _child_server_quiclite(plan: dict[str, Any]) -> None:
    """QUIC-lite server side of one real run: record when each message arrived in order."""
    import asyncio
    import time

    from quiclite.core.interfaces import Closed
    from quiclite.io.api import serve
    from tools.qlog_sink import QlogFile

    scenario = plan["scenario"]
    out = Path(plan["out"])
    message_bytes = scenario["message_bytes"]
    total = scenario["messages_per_stream"]
    expected = total * len(stream_ids(plan["cell"]["streams"]))

    bind_port = 0 if LOOPBACK else PORT
    server = await serve((SERVER_IP, bind_port))
    _write_json(
        out / f"{plan['cell_id']}-run{plan['run']:02d}-server-ready.json",
        {"ok": 1, "port": server.addr[1]},
    )
    arrived: list[list[float]] = []
    sink = QlogFile(out / f"{plan['cell_id']}-run{plan['run']:02d}-server.qlog")
    connection = await server.accept()
    connection.driver.conn.qlog = sink  # type: ignore[attr-defined]
    delivered: dict[int, int] = {}
    try:
        done = 0
        while done < expected:
            event = await asyncio.wait_for(connection.recv_event(), TRANSFER_TIMEOUT)
            if isinstance(event, Closed):
                raise RuntimeError(
                    f"connection closed early ({done}/{expected}): {event.reason}"
                )
            if isinstance(event, StreamData):
                sid = event.stream_id
                before = delivered.get(sid, 0)
                delivered[sid] = before + len(event.data)
                for index in range(before // message_bytes, delivered[sid] // message_bytes):
                    done += 1
                    arrived.append([sid, index, time.perf_counter()])
        _write_json(
            out / f"{plan['cell_id']}-run{plan['run']:02d}-server.json", {"arrived": arrived}
        )
        reply = connection.open_stream()
        connection.send(reply, b"done", fin=True)
        # Wait for the client to receive "done" and close so PTO can retransmit it on lossy links.
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            remaining = max(0.05, deadline - time.monotonic())
            try:
                event = await asyncio.wait_for(connection.recv_event(), remaining)
            except asyncio.TimeoutError:
                break
            if isinstance(event, Closed):
                break
    finally:
        await connection.close()
        sink.close()
        await server.close()


async def _child_server_tcp(plan: dict[str, Any]) -> None:
    """TCP-over-TLS server side (``tcp_single`` or ``tcp_parallel``) of one real run."""
    import asyncio
    import time

    from tools.tcp_baseline import single_mux

    scenario = plan["scenario"]
    out = Path(plan["out"])
    expected = scenario["messages_per_stream"] * plan["cell"]["streams"]
    bind_port = 0 if LOOPBACK else PORT
    server = await single_mux.run_server(bind_port, host=SERVER_IP)
    _write_json(
        out / f"{plan['cell_id']}-run{plan['run']:02d}-server-ready.json",
        {"ok": 1, "port": server.port},
    )
    deadline = time.monotonic() + TRANSFER_TIMEOUT
    try:
        while len(server.log) < expected and time.monotonic() < deadline:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)  # let final echoed timestamps flush to client
        _write_json(
            out / f"{plan['cell_id']}-run{plan['run']:02d}-server.json",
            {"messages": len(server.log)},
        )
    finally:
        await server.close()


async def _child_server(cell_file: Path) -> None:
    """Server side of one real run: dispatch by ``cell['transport']``."""
    plan = json.loads(cell_file.read_text(encoding="utf-8"))
    transport = plan["cell"]["transport"]
    if transport == "quiclite":
        await _child_server_quiclite(plan)
    elif transport in ("tcp_single", "tcp_parallel"):
        await _child_server_tcp(plan)
    else:
        raise ValueError(f"unsupported transport: {transport}")


def _child_command(role: str, namespace: str, core: str, cell_file: Path) -> list[str]:
    """How to start one side of a real run: inside its namespace and pinned to one core.

    With ``--loopback`` the namespace and the pinning are dropped, so the same code can be
    debugged as a normal user (and then fails for real reasons, not for permissions).
    """
    base = [
        sys.executable,
        str(Path(__file__)),
        "--role",
        role,
        "--cell-file",
        str(cell_file),
        "--timeout",
        str(TRANSFER_TIMEOUT),
    ]
    if LOOPBACK:
        return [*base, "--loopback"]  # the child must use 127.0.0.1 as well
    return ["ip", "netns", "exec", namespace, "taskset", "-c", core, *base]


def _iptables_drop_rule(port: int) -> list[str]:
    """iptables rule matching one established TCP segment (never SYN) inside netns ``qa``."""
    return [
        "-p", "tcp", "--dport", str(port),
        "!", "--syn",
        "-m", "statistic", "--mode", "nth", "--every", "100000", "--packet", "0",
        "-j", "DROP",
    ]


def _iptables_rule_hit_count(port: int) -> int:
    """Return the packet counter for the active DROP rule on ``port`` inside netns ``qa``."""
    res = _run(
        ["ip", "netns", "exec", "qa", "iptables", "-L", "OUTPUT", "-v", "-n", "-x"],
        check=False,
    )
    marker = f"dpt:{port}"
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2] == "DROP" and marker in line:
            try:
                return int(parts[0])
            except ValueError:
                return 0
    return 0


def _timed_iptables_drop(
    port: int,
    drop_at_s: float,
    drop_stream: int,
    t_client_start: float,
    stop_event: Any,
    result_out: dict[str, Any],
) -> None:
    """Wait ``drop_at_s``, drop one established TCP packet, delete the rule immediately."""
    import time

    ipt_rule = _iptables_drop_rule(port)
    result_out.update(
        {
            "method": "iptables",
            "applied": False,
            "rule": " ".join(ipt_rule),
            "dropped_at_s": None,
            "drop_stream": drop_stream,
        }
    )
    if stop_event.wait(max(0.0, drop_at_s)):
        return
    res = _run(
        ["ip", "netns", "exec", "qa", "iptables", "-I", "OUTPUT", "1", *ipt_rule],
        check=False,
    )
    if res.returncode != 0:
        return
    result_out["applied"] = True
    try:
        while not stop_event.is_set():
            if _iptables_rule_hit_count(port) >= 1:
                result_out["dropped_at_s"] = round(time.perf_counter() - t_client_start, 4)
                break
            stop_event.wait(0.02)
    finally:
        _run(["ip", "netns", "exec", "qa", "iptables", "-D", "OUTPUT", *ipt_rule], check=False)


def _real_run(
    scenario: dict[str, Any], cell: dict[str, Any], seed: int, out: Path, cell_name: str, run: int
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one cell once between the namespaces and return (latencies, run info)."""
    import math
    import threading
    import time

    cell_file = out / "cells" / f"{cell_name}.json"
    _write_json(
        cell_file,
        {"scenario": scenario, "cell": cell, "seed": seed, "run": run,
         "cell_id": cell_name, "out": str(out)},
    )
    for suffix in ("-client.json", "-server.json", "-server-ready.json"):
        (out / f"{cell_name}-run{run:02d}{suffix}").unlink(missing_ok=True)

    use_iptables = (
        not LOOPBACK and cell["transport"] == "tcp_single" and "drop_at_s" in scenario
    )
    ipt_stop = threading.Event()
    ipt_result: dict[str, Any] = {}
    ipt_thread: threading.Thread | None = None
    server_cmd = _child_command("server", "qb", SERVER_CORE, cell_file)
    client_cmd = _child_command("client", "qa", CLIENT_CORE, cell_file)
    server = subprocess.Popen(
        server_cmd, cwd=REPO_ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    client: subprocess.Popen[str] | None = None
    client_failed = False
    try:
        _wait_for(out / f"{cell_name}-run{run:02d}-server-ready.json", 60.0)
        t_client_start = time.perf_counter()
        client = subprocess.Popen(
            client_cmd, cwd=REPO_ROOT, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        if use_iptables:
            ipt_thread = threading.Thread(
                target=_timed_iptables_drop,
                args=(
                    PORT,
                    float(scenario["drop_at_s"]),
                    int(scenario.get("drop_stream", 0)),
                    t_client_start,
                    ipt_stop,
                    ipt_result,
                ),
                daemon=True,
            )
            ipt_thread.start()
        client_out = client.communicate(timeout=TRANSFER_TIMEOUT + 60)[0]
        if client.returncode != 0:
            client_failed = True
            raise RuntimeError(f"client failed:\n{client_out}")
    except BaseException:
        client_failed = True
        if client is not None and client.poll() is None:
            client.terminate()
            try:
                client.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                client.kill()
                client.communicate(timeout=5)
        raise
    finally:
        ipt_stop.set()
        if ipt_thread is not None:
            ipt_thread.join(timeout=5.0)
        if client_failed and server.poll() is None:
            server.terminate()
            try:
                server.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.communicate(timeout=5)
        else:
            server_out = server.communicate(timeout=TRANSFER_TIMEOUT + 60)[0]
            if not client_failed and server.returncode != 0:
                raise RuntimeError(f"server failed:\n{server_out}")

    client_data = json.loads((out / f"{cell_name}-run{run:02d}-client.json").read_text())
    if cell["transport"] == "quiclite":
        writes = client_data["writes"]
        t0 = float(client_data.get("t0", writes[0][2] if writes else 0.0))
        arrived = json.loads((out / f"{cell_name}-run{run:02d}-server.json").read_text())["arrived"]
        write_time = {(int(row[0]), int(row[1])): float(row[2]) for row in writes}
        latencies = [
            {
                "stream": int(row[0]),
                "index": int(row[1]),
                "sent_at_s": round(max(0.0, write_time[(int(row[0]), int(row[1]))] - t0), 6),
                "delivered_at_s": round(max(0.0, float(row[2]) - t0), 6),
                "latency_ms": (float(row[2]) - write_time[(int(row[0]), int(row[1]))]) * 1000,
            }
            for row in arrived
        ]
        expected_messages = math.ceil(len(writes))
        drop = client_data["drop"]
    else:
        latencies = list(client_data["latencies"])
        expected_messages = int(client_data["expected"])
        drop = ipt_result if use_iptables else None
    info = {
        "mode": "real",
        "seed": seed,
        "messages": len(latencies),
        "expected_messages": expected_messages,
        "finished": len(latencies) == expected_messages,
        "wall_seconds": round(time.time(), 3),
        "drop": drop,
    }
    return latencies, info


# ---------------------------------------------------------------------------
# Wiring: one scenario, all its cells, the meta file
# ---------------------------------------------------------------------------


def _summarise(latencies: list[dict[str, Any]]) -> dict[str, Any]:
    """Turn per-message latencies into the numbers the report quotes."""
    values = [float(row["latency_ms"]) for row in latencies]
    if not values:
        return {"messages": 0}
    median, p25, p75 = median_iqr(values)
    p = percentiles(values, (50, 95, 99))
    per_stream: dict[str, dict[str, float]] = {}
    for stream in sorted({int(row["stream"]) for row in latencies}):
        own = [float(row["latency_ms"]) for row in latencies if int(row["stream"]) == stream]
        per_stream[str(stream)] = {
            "p50": round(percentiles(own, (50,))[50.0], 3),
            "p99": round(percentiles(own, (99,))[99.0], 3),
        }
    return {
        "messages": len(values),
        "median_ms": round(median, 3),
        "p25_ms": round(p25, 3),
        "p75_ms": round(p75, 3),
        "p50_ms": round(p[50.0], 3),
        "p95_ms": round(p[95.0], 3),
        "p99_ms": round(p[99.0], 3),
        "max_ms": round(max(values), 3),
        "per_stream": per_stream,
    }


def meta_header() -> dict[str, Any]:
    """The facts every result must be read against (kernel, Python, commit)."""
    commit = _run(["git", "rev-parse", "HEAD"], check=False).stdout.strip() or "unknown"
    return {
        "kernel": platform.release(),
        "python": platform.python_version(),
        "machine": platform.node(),
        "commit": commit,
        "cpu_affinity": {"client": CLIENT_CORE, "server": SERVER_CORE},
    }


def _load_cached_run(log: Path) -> tuple[list[dict[str, Any]], dict[str, Any]] | None:
    """Load a previously finished run log for ``--resume``, or return None if incomplete."""
    if not log.exists():
        return None
    try:
        lines = log.read_text(encoding="utf-8").splitlines()
        if not lines:
            return None
        header = json.loads(lines[0])
        if not header.get("finished"):
            return None
        latencies = [json.loads(line) for line in lines[1:] if line.strip()]
        if len(latencies) != int(header.get("expected_messages", -1)):
            return None
        info = {k: v for k, v in header.items() if k != "cell"}
        return latencies, info
    except (OSError, ValueError, KeyError):
        return None


def run_scenario(
    name: str,
    out_root: Path,
    *,
    sim: bool,
    runs: int | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    """Run every cell of one scenario and write its logs and summary."""
    scenario = load_scenario(name)
    out = out_root / name
    (out / "runs").mkdir(parents=True, exist_ok=True)
    (out / "cells").mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {
        **meta_header(),
        "scenario": scenario["id"],
        "mode": "sim" if sim else "real",
        "cells": [],
        "tc_commands": [],
    }
    per_cell_runs = runs if runs is not None else (1 if sim else scenario["runs_per_cell"])

    for cell in cells_of(scenario):
        cell_name = cell_id(scenario["id"], cell)
        if sim and cell["transport"] != "quiclite":
            # The simulator has no TCP stack: a dry run can only warm up the QUIC-lite side,
            # and pretending otherwise would put fake TCP numbers in meta.json.
            summary["cells"].append(
                {
                    "cell": cell_name,
                    "transport": cell["transport"],
                    "loss_percent": cell["loss_percent"],
                    "rtt_ms": cell["rtt_ms"],
                    "streams": cell["streams"],
                    "skipped": True,
                    "reason": "the simulator has no TCP: run this cell without --sim",
                }
            )
            continue
        cached = [
            _load_cached_run(out / "runs" / f"{cell_name}-run{run:02d}.jsonl") if resume else None
            for run in range(per_cell_runs)
        ]
        needs_netem = not sim and not LOOPBACK and any(item is None for item in cached)
        if needs_netem:
            summary["tc_commands"] = setup_namespaces(
                cell["rtt_ms"], cell["loss_percent"], scenario["link_mbit"], out
            )
        all_runs: list[list[dict[str, Any]]] = []
        infos: list[dict[str, Any]] = []
        try:
            for run in range(per_cell_runs):
                hit = cached[run]
                if hit is not None:
                    latencies, info = hit
                    all_runs.append(latencies)
                    infos.append(info)
                    continue
                seed = scenario["seed_base"] + run
                if sim:
                    latencies, info = _sim_run(scenario, cell, seed)
                else:
                    latencies, info = _real_run(
                        scenario, cell, seed, out, cell_name, run
                    )
                all_runs.append(latencies)
                infos.append(info)
                log = out / "runs" / f"{cell_name}-run{run:02d}.jsonl"
                with log.open("w", encoding="utf-8") as handle:
                    handle.write(json.dumps({"cell": cell, **info}) + "\n")
                    for row in latencies:
                        handle.write(json.dumps(row) + "\n")
        finally:
            if needs_netem:
                teardown_namespaces()

        measured = all_runs if per_cell_runs < 2 else discard_warmup(all_runs)
        summary["cells"].append(
            {
                "cell": cell_name,
                "transport": cell["transport"],
                "loss_percent": cell["loss_percent"],
                "rtt_ms": cell["rtt_ms"],
                "streams": cell["streams"],
                "runs": per_cell_runs,
                "warmup_discarded": per_cell_runs >= 2,
                "finished": all(info["finished"] for info in infos),
                "drop": next((info["drop"] for info in infos if info.get("drop")), None),
                **{k: v for k, v in _summarise([row for run in measured for row in run]).items()
                   if k != "per_stream"},
                "per_stream": _summarise(
                    [row for run in measured for row in run]
                ).get("per_stream", {}),
            }
        )
        print(f"{cell_name}: {summary['cells'][-1].get('messages', 0)} messages")

    _write_json(out / "meta.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments and run the requested scenarios."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIO_NAMES, help="one scenario, e.g. h1")
    parser.add_argument("--all", action="store_true", help="run h1 to h5 in order")
    parser.add_argument("--out", type=Path, help="directory for the logs and meta.json")
    parser.add_argument("--sim", action="store_true", help="use the simulator (no root)")
    parser.add_argument("--runs", type=int, help="override runs per cell (default from the file)")
    parser.add_argument(
        "--loopback",
        action="store_true",
        help="debug the real path on 127.0.0.1 without namespaces (no emulated link)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="reuse finished runs/*.jsonl logs already present under --out",
    )
    parser.add_argument("--timeout", type=float, help="seconds to wait for the peer (default 300)")
    parser.add_argument("--role", choices=("client", "server"), help=argparse.SUPPRESS)
    parser.add_argument("--cell-file", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    global LOOPBACK, CLIENT_IP, SERVER_IP, TRANSFER_TIMEOUT
    LOOPBACK = args.loopback
    if LOOPBACK:
        CLIENT_IP = SERVER_IP = "127.0.0.1"
    if args.timeout is not None:
        TRANSFER_TIMEOUT = args.timeout

    if args.role is not None:  # child process of a real run
        import asyncio

        if args.cell_file is None:
            parser.error("--role needs --cell-file")
        if args.role == "client":
            asyncio.run(_child_client(args.cell_file))
        else:
            asyncio.run(_child_server(args.cell_file))
        return 0

    if args.all == (args.scenario is not None):
        parser.error("give exactly one of --scenario or --all")
    if args.out is None:
        parser.error("--out is required")
    if not args.sim and not LOOPBACK:
        import os

        if os.name == "nt":
            raise SystemExit(
                "real runs need Linux netem namespaces, which Windows does not have. Use "
                "--sim for the simulator, --loopback to debug the real path on 127.0.0.1, or "
                "run the measurement under WSL2: sudo python bench/run.py --scenario h1 "
                "--out bench/results/h1"
            )
        if os.geteuid() != 0:
            raise SystemExit(
                "real runs need root (netem namespaces). Use --sim for a dry run, or ask a "
                "human to run: sudo python bench/run.py --scenario h1 --out bench/results/h1"
            )

    names = list(SCENARIO_NAMES) if args.all else [args.scenario]
    for name in names:
        assert name is not None
        summary = run_scenario(name, args.out, sim=args.sim, runs=args.runs, resume=args.resume)
        print(f"{summary['scenario']}: {len(summary['cells'])} cells -> {args.out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
