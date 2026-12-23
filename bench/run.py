"""Benchmark runner for scenarios H1 to H5 (owner E, task E-W6-02).

Run one scenario in the simulator (no root, no netem, fast dry run)::

    python bench/run.py --scenario h1 --sim --out /tmp/bench-sim

Run the real measurement over the qa/qb Linux netem namespaces (needs root)::

    sudo python bench/run.py --scenario h1 --out bench/results/h1
    sudo python bench/run.py --all --out bench/results

Every cell writes ``<out>/<scenario>/runs/<cell>-run<NN>.jsonl`` plus a summary
``<out>/<scenario>/meta.json``. Execution configuration travels explicitly via
``RunConfig`` (no mutable module globals) over the ``bench.env`` and
``bench.transports`` seams.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _path in (REPO_ROOT / "src", REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from bench.drop_hook import DropHook  # noqa: E402
from bench.env import (  # noqa: E402
    DEFAULT_RUN_CONFIG,
    NETEM_LOG,
    RunConfig,
    build_child_command,
    iptables_drop_rule,
    meta_header,
    read_json,
    setup_namespaces,
    teardown_namespaces,
    terminate_process,
    timed_iptables_drop,
    wait_for_file,
    write_json,
)
from bench.stats import discard_warmup, median_iqr, percentiles  # noqa: E402
from bench.transports import get_adapter, stream_ids  # noqa: E402
from bench.windivert import (  # noqa: E402
    DEFAULT_QUEUE_LIMIT,
    LinkShaperConfig,
    WinDivertShaper,
    is_windows_admin,
    windivert_available,
)
from quiclite.core.interfaces import Config, StreamData  # noqa: E402
from tools.sim.scenario import make_pair  # noqa: E402

SCENARIO_DIR = REPO_ROOT / "bench" / "scenarios"
SCENARIO_NAMES = ("h1", "h2", "h3", "h4", "h5")
WINDIVERT_LOG = "windivert_setup.txt"
SIM_MAX_TIME = 600.0
SIM_WATCHDOG = 5_000_000
_iptables_drop_rule = iptables_drop_rule


def load_scenario(name: str) -> dict[str, Any]:
    """Read one scenario file and check the id inside it matches the file name."""
    path = SCENARIO_DIR / f"{name}.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if data.get("id") != name.upper():
        raise SystemExit(f"{path} describes {data.get('id')!r}, expected {name.upper()!r}")
    return data


def cells_of(scenario: dict[str, Any], *, windivert: bool = False) -> list[dict[str, Any]]:
    """The product transports x loss x rtt x streams (and tcp_congestion for H5)."""
    out: list[dict[str, Any]] = []
    scenario_congestion = scenario.get("tcp_congestion")
    if scenario_congestion and windivert:
        tcp_ccs: list[str | None] = ["win-default"]
    else:
        tcp_ccs = scenario_congestion or [None]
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
    delay_s = cell["rtt_ms"] / 1000 / 2
    sim = make_pair(
        seed,
        config=Config(idle_timeout=300.0),
        delay=delay_s,
        loss=cell["loss_percent"] / 100,
        rate_bps=scenario["link_mbit"] * 1_000_000,
        symmetric_loss=False,
        symmetric_rate=False,
        client_qlog=client_sink,
        watchdog_limit=SIM_WATCHDOG,
    )
    scheduler = sim.scheduler
    if hook is not None:
        sim.link_cs.filters.append(hook.filter)

    ids = stream_ids(cell["streams"])
    message = bytes(((seed * 31 + index) & 0xFF) for index in range(scenario["message_bytes"]))
    total = scenario["messages_per_stream"]
    interval_s = scenario["interval_ms"] / 1000
    write_offsets = {sid: 0 for sid in ids}
    sent_per_stream = {sid: 0 for sid in ids}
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
            sim.client.send(sid, message, fin)
            pending[sid].append((start, start + len(message), now, sent_per_stream[sid] - 1))
            write_offsets[sid] += len(message)

    for tick in range(total):
        scheduler.at(tick * interval_s, lambda tick=tick: write_tick(tick))

    def consume() -> None:
        for event in sim.drain_server_events():
            if not isinstance(event, StreamData):
                continue
            sid = event.stream_id
            delivered[sid] += len(event.data)
            queue = pending[sid]
            while queue and delivered[sid] >= queue[0][1]:
                _start, _, wrote_at, index = queue.pop(0)
                latencies.append(
                    {
                        "stream": sid,
                        "index": index,
                        "sent_at_s": round(wrote_at, 6),
                        "delivered_at_s": round(scheduler.now, 6),
                        "latency_ms": (scheduler.now - wrote_at) * 1000,
                    }
                )
        sim.drain_client_events()

    finished = sim.run_until(lambda _s: (consume(), len(latencies) >= expected)[1], SIM_MAX_TIME)
    consume()
    info: dict[str, Any] = {
        "mode": "sim",
        "seed": seed,
        "messages": len(latencies),
        "expected_messages": expected,
        "finished": finished,
        "virtual_seconds": round(scheduler.now, 6),
        "packets_sent": sum(1 for event in qlog if event["name"] == "packet_sent"),
        "drop": hook.summary() if hook is not None else None,
    }
    return latencies, info


# ---------------------------------------------------------------------------
# Real / loopback mode (dispatched through bench.transports & bench.env)
# ---------------------------------------------------------------------------


async def _child_client(cell_file: Path, cfg: RunConfig) -> None:
    plan = read_json(cell_file)
    out = Path(plan["out"])
    prefix = f"{plan['cell_id']}-run{plan['run']:02d}"
    ready = read_json(out / f"{prefix}-server-ready.json")
    port = int(ready.get("port", cfg.port))
    await get_adapter(plan["cell"]["transport"]).run_client(plan, port, cfg)


async def _child_server(cell_file: Path, cfg: RunConfig) -> None:
    plan = read_json(cell_file)
    await get_adapter(plan["cell"]["transport"]).run_server(plan, cfg)


def _child_args(role: str, cell_file: Path, cfg: RunConfig) -> list[str]:
    args = ["--role", role, "--cell-file", str(cell_file), "--timeout", str(cfg.transfer_timeout)]
    if cfg.loopback:
        args.append("--loopback")
    if cfg.windivert:
        args.append("--windivert")
    return args


def _uses_external_tcp_drop(adapter: Any, scenario: dict[str, Any]) -> bool:
    """True when the cell relies on iptables (Linux) or WinDivert (Windows) for H1 TCP drop."""
    return bool(adapter.uses_iptables_drop and "drop_at_s" in scenario)


def _start_windivert_shaper(
    scenario: dict[str, Any],
    cell: dict[str, Any],
    seed: int,
    out: Path,
    prefix: str,
    *,
    drop_tcp: bool,
) -> WinDivertShaper:
    """Open and start a port-scoped WinDivert shaper from ``server-ready.json``."""
    ready = read_json(out / f"{prefix}-server-ready.json")
    server_port = int(ready["port"])
    shaper_cfg = LinkShaperConfig(
        rtt_ms=float(cell["rtt_ms"]),
        loss_percent=float(cell["loss_percent"]),
        rate_mbit=float(scenario["link_mbit"]),
        seed=seed,
        tcp_drop_at_s=float(scenario["drop_at_s"]) if drop_tcp else None,
        tcp_drop_stream=int(scenario.get("drop_stream", 0)),
    )
    shaper = WinDivertShaper(server_port, shaper_cfg)
    shaper.start()
    return shaper


def _real_run(
    scenario: dict[str, Any],
    cell: dict[str, Any],
    seed: int,
    out: Path,
    cell_name: str,
    run: int,
    cfg: RunConfig = DEFAULT_RUN_CONFIG,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one cell once over netem namespaces, WinDivert, or loopback."""
    adapter = get_adapter(cell["transport"])
    prefix = f"{cell_name}-run{run:02d}"
    cell_file = out / "cells" / f"{cell_name}.json"
    write_json(
        cell_file,
        {
            "scenario": scenario,
            "cell": cell,
            "seed": seed,
            "run": run,
            "cell_id": cell_name,
            "out": str(out),
        },
    )
    for suffix in ("-client.json", "-server.json", "-server-ready.json"):
        (out / f"{prefix}{suffix}").unlink(missing_ok=True)

    external_drop = _uses_external_tcp_drop(adapter, scenario)
    use_iptables = cfg.backend == "netem" and external_drop
    use_windivert_drop = cfg.windivert and external_drop
    ipt_stop = threading.Event()
    ipt_result: dict[str, Any] = {}
    ipt_thread: threading.Thread | None = None
    shaper: WinDivertShaper | None = None
    windivert_drop: dict[str, Any] | None = None
    capture_error: BaseException | None = None

    script = Path(__file__)
    server_cmd = build_child_command(
        script, _child_args("server", cell_file, cfg), namespace="qb", core=cfg.server_core, cfg=cfg
    )
    client_cmd = build_child_command(
        script, _child_args("client", cell_file, cfg), namespace="qa", core=cfg.client_core, cfg=cfg
    )
    server = subprocess.Popen(
        server_cmd, cwd=REPO_ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    client: subprocess.Popen[str] | None = None
    client_failed = False
    try:
        wait_for_file(out / f"{prefix}-server-ready.json", 60.0)
        if cfg.windivert:
            shaper = _start_windivert_shaper(
                scenario, cell, seed, out, prefix, drop_tcp=use_windivert_drop
            )
        t_client_start = time.perf_counter()
        if shaper is not None:
            shaper.set_start_time(t_client_start)
        client = subprocess.Popen(
            client_cmd, cwd=REPO_ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
        )
        if use_iptables:
            ipt_thread = threading.Thread(
                target=timed_iptables_drop,
                args=(
                    cfg.port,
                    float(scenario["drop_at_s"]),
                    int(scenario.get("drop_stream", 0)),
                    t_client_start,
                    ipt_stop,
                    ipt_result,
                ),
                daemon=True,
            )
            ipt_thread.start()
        client_out = client.communicate(timeout=cfg.transfer_timeout + 60)[0]
        if client.returncode != 0:
            client_failed = True
            raise RuntimeError(f"client failed:\n{client_out}")
    except BaseException:
        client_failed = True
        terminate_process(client, timeout=5.0)
        raise
    finally:
        ipt_stop.set()
        if ipt_thread is not None:
            ipt_thread.join(timeout=5.0)
        try:
            if client_failed and server.poll() is None:
                terminate_process(server, timeout=10.0)
            else:
                server_out = server.communicate(timeout=cfg.transfer_timeout + 60)[0]
                if not client_failed and server.returncode != 0:
                    raise RuntimeError(f"server failed:\n{server_out}")
        finally:
            if shaper is not None:
                if use_windivert_drop:
                    windivert_drop = shaper.drop_summary()
                shaper.stop()
                capture_error = shaper.capture_error

    if capture_error is not None:
        raise RuntimeError(f"WinDivert capture failed: {capture_error}") from capture_error

    drop_meta = ipt_result if use_iptables else windivert_drop
    latencies, expected_messages, drop = adapter.collect_result(out, prefix, drop_meta)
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
# Scenario orchestration & CLI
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
        return latencies, {k: v for k, v in header.items() if k != "cell"}
    except (OSError, ValueError, KeyError):
        return None


def run_scenario(
    name: str,
    out_root: Path,
    *,
    sim: bool,
    runs: int | None = None,
    resume: bool = False,
    cfg: RunConfig = DEFAULT_RUN_CONFIG,
) -> dict[str, Any]:
    """Run every cell of one scenario and write its logs and summary."""
    scenario = load_scenario(name)
    out = out_root / name
    (out / "runs").mkdir(parents=True, exist_ok=True)
    (out / "cells").mkdir(parents=True, exist_ok=True)

    backend = "sim" if sim else cfg.backend
    summary: dict[str, Any] = {
        **meta_header(cfg),
        "scenario": scenario["id"],
        "mode": "sim" if sim else "real",
        "backend": backend,
        "cells": [],
        "tc_commands": [],
    }
    if not sim and cfg.windivert and scenario.get("tcp_congestion"):
        summary["tcp_congestion_note"] = (
            "Windows does not expose per-socket TCP_CONGESTION; collapsed "
            f"{scenario['tcp_congestion']} to ['win-default']."
        )
    per_cell_runs = runs if runs is not None else (1 if sim else scenario["runs_per_cell"])

    windivert_log_lines: list[str] = []
    for cell in cells_of(scenario, windivert=(not sim and cfg.windivert)):
        cell_name = cell_id(scenario["id"], cell)
        if sim and cell["transport"] != "quiclite":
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
        needs_netem = (
            not sim and cfg.backend == "netem" and any(item is None for item in cached)
        )
        if needs_netem:
            summary["tc_commands"] = setup_namespaces(
                cell["rtt_ms"], cell["loss_percent"], scenario["link_mbit"], out / NETEM_LOG
            )
        if not sim and cfg.windivert:
            adapter = get_adapter(cell["transport"])
            cell_tcp_drop = (
                scenario.get("drop_at_s") if _uses_external_tcp_drop(adapter, scenario) else None
            )
            windivert_log_lines.append(
                f"{cell_name}: rtt_ms={cell['rtt_ms']} loss_percent={cell['loss_percent']} "
                f"rate_mbit={scenario['link_mbit']} queue_limit={DEFAULT_QUEUE_LIMIT} "
                f"tcp_drop_at_s={cell_tcp_drop}"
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
                        scenario, cell, seed, out, cell_name, run, cfg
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
        stats = _summarise([row for run_rows in measured for row in run_rows])
        per_stream = stats.pop("per_stream", {})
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
                **stats,
                "per_stream": per_stream,
            }
        )
        print(f"{cell_name}: {summary['cells'][-1].get('messages', 0)} messages")

    if windivert_log_lines:
        (out / WINDIVERT_LOG).write_text("\n".join(windivert_log_lines) + "\n", encoding="utf-8")
    write_json(out / "meta.json", summary)
    return summary


def _is_windows() -> bool:
    """Return True when running on Windows."""
    return os.name == "nt"


def _resolve_run_config(
    args: argparse.Namespace, parser: argparse.ArgumentParser
) -> RunConfig:
    """Validate CLI mode flags and build an immutable ``RunConfig``."""
    timeout = args.timeout if args.timeout is not None else 300.0
    if args.role is not None:
        return RunConfig(
            loopback=args.loopback,
            windivert=args.windivert,
            transfer_timeout=timeout,
        )

    if args.windivert and not _is_windows():
        raise SystemExit(
            "--windivert is only supported on Windows. On Linux use netem (sudo), "
            "or use --sim / --loopback."
        )
    if args.windivert and (args.sim or args.loopback):
        parser.error("--windivert cannot be combined with --sim or --loopback")

    use_windivert = bool(args.windivert) or (
        _is_windows() and not args.sim and not args.loopback
    )
    return RunConfig(
        loopback=args.loopback,
        windivert=use_windivert,
        transfer_timeout=timeout,
    )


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
        "--windivert",
        action="store_true",
        help="use the Windows WinDivert loopback shaper (requires Administrator + pydivert)",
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
    cfg = _resolve_run_config(args, parser)

    if args.role is not None:
        import asyncio

        if args.cell_file is None:
            parser.error("--role needs --cell-file")
        if args.role == "client":
            asyncio.run(_child_client(args.cell_file, cfg))
        else:
            asyncio.run(_child_server(args.cell_file, cfg))
        return 0

    if args.all == (args.scenario is not None):
        parser.error("give exactly one of --scenario or --all")
    if args.out is None:
        parser.error("--out is required")
    if not args.sim and not cfg.loopback:
        import os

        if cfg.windivert:
            if not is_windows_admin():
                raise SystemExit(
                    "WinDivert runs need an Administrator PowerShell/terminal on Windows. "
                    "Use --sim for the simulator or --loopback to debug without link shaping."
                )
            if not windivert_available():
                raise SystemExit(
                    'pydivert is not installed. Install it on Windows with: '
                    'pip install -e ".[bench,bench-win]"'
                )
        elif os.geteuid() != 0:
            raise SystemExit(
                "real runs need root (netem namespaces). Use --sim for a dry run, or ask a "
                "human to run: sudo python bench/run.py --scenario h1 --out bench/results/h1"
            )

    names = list(SCENARIO_NAMES) if args.all else [args.scenario]
    for name in names:
        assert name is not None
        summary = run_scenario(
            name, args.out, sim=args.sim, runs=args.runs, resume=args.resume, cfg=cfg
        )
        print(f"{summary['scenario']}: {len(summary['cells'])} cells -> {args.out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
