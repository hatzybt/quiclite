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
    """The product transports x loss x rtt x streams, in the order the file lists them."""
    out: list[dict[str, Any]] = []
    for transport in scenario["transports"]:
        for loss in scenario["loss_percent"]:
            for rtt in scenario["rtt_ms"]:
                for streams in scenario["streams"]:
                    out.append(
                        {"transport": transport, "loss_percent": loss, "rtt_ms": rtt,
                         "streams": streams}
                    )
    return out


def cell_id(scenario_id: str, cell: dict[str, Any]) -> str:
    """A file-name-safe id such as ``H1-quiclite-l0-rtt50-s8``."""
    return (
        f"{scenario_id}-{cell['transport']}-l{cell['loss_percent']}"
        f"-rtt{cell['rtt_ms']}-s{cell['streams']}"
    )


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

    def write_one(index: int) -> None:
        sid = ids[index % len(ids)]
        now = scheduler.now
        sent_per_stream[sid] += 1
        fin = sent_per_stream[sid] == total
        start = write_offsets[sid]
        client.conn.send(sid, message, fin)
        pending[sid].append((start, start + len(message), now, sent_per_stream[sid] - 1))
        write_offsets[sid] += len(message)

    for index in range(expected):
        scheduler.at(index * interval_s, lambda index=index: write_one(index))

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
                    {"stream": sid, "index": index,
                     "latency_ms": (scheduler.now - wrote_at) * 1000}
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


async def _child_client(cell_file: Path) -> None:
    """Client side of one real run: write the messages, remember when."""
    import asyncio
    import time

    from quiclite.io.api import connect
    from tools.qlog_sink import QlogFile

    plan = json.loads(cell_file.read_text(encoding="utf-8"))
    scenario, cell = plan["scenario"], plan["cell"]
    out = Path(plan["out"])
    ids = stream_ids(cell["streams"])
    message = b"x" * scenario["message_bytes"]
    interval = scenario["interval_ms"] / 1000
    total = scenario["messages_per_stream"]

    client = await connect((SERVER_IP, PORT))
    hook = (
        DropHook(scenario["drop_at_s"], scenario["drop_stream"])
        if "drop_at_s" in scenario
        else None
    )
    sink = QlogFile(out / f"{plan['cell_id']}-run{plan['run']:02d}.qlog")
    client.driver.conn.qlog = hook.sink(sink) if hook is not None else sink
    writes: list[list[float]] = []
    try:
        sent = {sid: 0 for sid in ids}
        for index in range(total * len(ids)):
            sid = ids[index % len(ids)]
            sent[sid] += 1
            writes.append([sid, sent[sid] - 1, time.perf_counter()])
            client.send(sid, message, fin=sent[sid] == total)
            await asyncio.sleep(interval)
        while True:
            event = await asyncio.wait_for(client.recv_event(), TRANSFER_TIMEOUT)
            if isinstance(event, StreamData) and event.data == b"done":
                break
        _write_json(
            out / f"{plan['cell_id']}-run{plan['run']:02d}-client.json",
            {"writes": writes, "drop": hook.summary() if hook is not None else None},
        )
    finally:
        await client.close()
        sink.close()


async def _child_server(cell_file: Path) -> None:
    """Server side of one real run: record when each message arrived in order."""
    import asyncio
    import time

    from quiclite.io.api import serve
    from tools.qlog_sink import QlogFile

    plan = json.loads(cell_file.read_text(encoding="utf-8"))
    scenario = plan["scenario"]
    out = Path(plan["out"])
    message_bytes = scenario["message_bytes"]
    total = scenario["messages_per_stream"]
    expected = total * len(stream_ids(plan["cell"]["streams"]))

    server = await serve((SERVER_IP, PORT))
    _write_json(out / f"{plan['cell_id']}-run{plan['run']:02d}-server-ready.json", {"ok": 1})
    arrived: list[list[float]] = []
    sink = QlogFile(out / f"{plan['cell_id']}-run{plan['run']:02d}-server.qlog")
    connection = await server.accept()
    connection.driver.conn.qlog = sink
    delivered: dict[int, int] = {}
    try:
        done = 0
        while done < expected:
            event = await asyncio.wait_for(connection.recv_event(), TRANSFER_TIMEOUT)
            if isinstance(event, StreamData):
                sid = event.stream_id
                before = delivered.get(sid, 0)
                delivered[sid] = before + len(event.data)
                while delivered[sid] // message_bytes > before // message_bytes:
                    done += 1
                    index = delivered[sid] // message_bytes - 1
                    arrived.append([sid, index, time.perf_counter()])
        reply = connection.open_stream()
        connection.send(reply, b"done", fin=True)
        await asyncio.sleep(0.2)
        _write_json(
            out / f"{plan['cell_id']}-run{plan['run']:02d}-server.json", {"arrived": arrived}
        )
    finally:
        await connection.close()
        sink.close()
        await server.close()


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


def _real_run(
    scenario: dict[str, Any], cell: dict[str, Any], seed: int, out: Path, cell_name: str, run: int
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one cell once between the namespaces and return (latencies, run info)."""
    import math
    import time

    cell_file = out / "cells" / f"{cell_name}.json"
    _write_json(
        cell_file,
        {"scenario": scenario, "cell": cell, "seed": seed, "run": run,
         "cell_id": cell_name, "out": str(out)},
    )
    for suffix in ("-client.json", "-server.json", "-server-ready.json"):
        (out / f"{cell_name}-run{run:02d}{suffix}").unlink(missing_ok=True)

    server_cmd = _child_command("server", "qb", SERVER_CORE, cell_file)
    client_cmd = _child_command("client", "qa", CLIENT_CORE, cell_file)
    server = subprocess.Popen(
        server_cmd, cwd=REPO_ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        _wait_for(out / f"{cell_name}-run{run:02d}-server-ready.json", 60.0)
        client = subprocess.Popen(
            client_cmd, cwd=REPO_ROOT, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        client_out = client.communicate(timeout=TRANSFER_TIMEOUT + 60)[0]
        if client.returncode != 0:
            raise RuntimeError(f"client failed:\n{client_out}")
    finally:
        server_out = server.communicate(timeout=TRANSFER_TIMEOUT + 60)[0]
        if server.returncode != 0:
            raise RuntimeError(f"server failed:\n{server_out}")

    writes = json.loads((out / f"{cell_name}-run{run:02d}-client.json").read_text())["writes"]
    arrived = json.loads((out / f"{cell_name}-run{run:02d}-server.json").read_text())["arrived"]
    write_time = {(int(row[0]), int(row[1])): float(row[2]) for row in writes}
    latencies = [
        {"stream": int(row[0]), "index": int(row[1]),
         "latency_ms": (float(row[2]) - write_time[(int(row[0]), int(row[1]))]) * 1000}
        for row in arrived
    ]
    drop = json.loads((out / f"{cell_name}-run{run:02d}-client.json").read_text())["drop"]
    info = {
        "mode": "real",
        "seed": seed,
        "messages": len(latencies),
        "expected_messages": math.ceil(len(writes)),
        "finished": len(latencies) == len(writes),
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


def run_scenario(
    name: str, out_root: Path, *, sim: bool, runs: int | None = None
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
        if not sim and not LOOPBACK:
            summary["tc_commands"] = setup_namespaces(
                cell["rtt_ms"], cell["loss_percent"], scenario["link_mbit"], out
            )
        all_runs: list[list[dict[str, Any]]] = []
        infos: list[dict[str, Any]] = []
        try:
            for run in range(per_cell_runs):
                seed = scenario["seed_base"] + run
                if sim:
                    latencies, info = _sim_run(scenario, cell, seed)
                else:
                    latencies, info = _real_run(
                        scenario, cell, seed, out, cell_name, run
                    )
                all_runs.append(latencies)
                infos.append(info)
                if sim:  # the simulator writes its own log; keep one file per run
                    log = out / "runs" / f"{cell_name}-run{run:02d}.jsonl"
                    with log.open("w", encoding="utf-8") as handle:
                        handle.write(json.dumps({"cell": cell, **info}) + "\n")
                        for row in latencies:
                            handle.write(json.dumps(row) + "\n")
        finally:
            if not sim and not LOOPBACK:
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

        if os.geteuid() != 0:
            raise SystemExit(
                "real runs need root (netem namespaces). Use --sim for a dry run, or ask a "
                "human to run: sudo python bench/run.py --scenario h1 --out bench/results/h1"
            )

    names = list(SCENARIO_NAMES) if args.all else [args.scenario]
    for name in names:
        assert name is not None
        summary = run_scenario(name, args.out, sim=args.sim, runs=args.runs)
        print(f"{summary['scenario']}: {len(summary['cells'])} cells -> {args.out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
