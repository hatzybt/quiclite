"""First end-to-end QUIC-lite vs TCP benchmark over the qa/qb netem link.

Run as root (the netem namespaces need it)::

    sudo -E .venv/bin/python bench/first_run.py

Use ``--plot-only`` to rebuild the C3 PNG from an existing qlog without root.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bench.env import (  # noqa: E402
    RunConfig,
    build_child_command,
    read_json,
    run_cmd,
    setup_namespaces,
    teardown_namespaces,
    terminate_process,
    wait_for_file,
    write_json,
)
from bench.plot import plot_cwnd_qlog  # noqa: E402
from quiclite.core.interfaces import Closed, StreamData  # noqa: E402
from quiclite.io.api import connect, serve  # noqa: E402
from tools.qlog_sink import QlogFile  # noqa: E402
from tools.tcp_baseline import run_client as tcp_run_client  # noqa: E402
from tools.tcp_baseline import run_server as tcp_run_server  # noqa: E402

RESULTS = REPO_ROOT / "bench" / "results" / "first_run"

BYTES = 4 * 1024 * 1024
RTT_MS = 50
LOSS_PERCENT = 1
RATE_MBIT = 20
CFG = RunConfig(loopback=False, transfer_timeout=120.0, port=4433)
TCP_PORT = 9443
TCP_MESSAGE = 65536
TCP_MESSAGES = BYTES // TCP_MESSAGE
TCP_INTERVAL = 0.001
TCP_DURATION = TCP_MESSAGES * TCP_INTERVAL

QUIC_CLIENT_JSON = RESULTS / "quic_client.json"
QUIC_SERVER_JSON = RESULTS / "quic_server.json"
TCP_TIMINGS_JSON = RESULTS / "tcp_timings.json"
SUMMARY_JSON = RESULTS / "summary.json"
QLOG_PATH = RESULTS / "quic.qlog"
PNG_PATH = RESULTS / "c3_cwnd.png"
NETEM_LOG = RESULTS / "netem_setup.txt"


async def _quic_server() -> None:
    server = await serve((CFG.server_ip, CFG.port))
    write_json(RESULTS / "quic_server_ready.json", {"port": CFG.port})
    connection = await server.accept()
    try:
        received = 0
        first = None
        last = None
        while True:
            event = await asyncio.wait_for(connection.recv_event(), CFG.transfer_timeout)
            if isinstance(event, StreamData):
                now = time.perf_counter()
                if event.data and first is None:
                    first = now
                received += len(event.data)
                if event.fin:
                    last = now
                    break
            elif isinstance(event, Closed):
                raise RuntimeError(f"connection closed during transfer: {event.reason}")
        done_stream = connection.open_stream()
        connection.send(done_stream, b"done", fin=True)
        await asyncio.sleep(0.2)
        write_json(QUIC_SERVER_JSON, {"bytes": received, "t_first": first, "t_end": last})
    finally:
        await server.close()


async def _quic_client() -> None:
    client = await connect((CFG.server_ip, CFG.port))
    sink = QlogFile(QLOG_PATH)
    client.conn.qlog = sink
    try:
        stream_id = client.open_stream()
        t_start = time.perf_counter()
        client.send(stream_id, b"x" * BYTES, fin=True)
        while True:
            event = await asyncio.wait_for(client.recv_event(), CFG.transfer_timeout)
            if isinstance(event, StreamData) and event.data == b"done":
                break
            if isinstance(event, Closed):
                raise RuntimeError(f"connection closed during transfer: {event.reason}")
        t_done = time.perf_counter()
        write_json(QUIC_CLIENT_JSON, {"bytes": BYTES, "t_start": t_start, "t_end": t_done})
    finally:
        try:
            await client.close()
        finally:
            sink.close()


async def _tcp_server() -> None:
    server = await tcp_run_server(TCP_PORT, host=CFG.server_ip)
    write_json(RESULTS / "tcp_server_ready.json", {"port": server.port})
    try:
        await asyncio.sleep(CFG.transfer_timeout)
    finally:
        await server.close()


async def _tcp_client() -> None:
    timings = await tcp_run_client(
        TCP_PORT,
        streams=1,
        message_size=TCP_MESSAGE,
        interval=TCP_INTERVAL,
        duration=TCP_DURATION,
        host=CFG.server_ip,
    )
    write_json(TCP_TIMINGS_JSON, timings)


def plot_cwnd(qlog_path: Path, png_path: Path) -> None:
    """Plot ``metrics`` cwnd, ssthresh, and bytes_in_flight versus time into a PNG."""
    plot_cwnd_qlog(
        qlog_path, png_path, title="QUIC-lite C3: 20 Mbit/s, 50 ms RTT, 1 % loss"
    )


def _child(namespace: str, *args: str) -> subprocess.Popen[str]:
    cmd = build_child_command(
        Path(__file__), list(args), namespace=namespace, core=None, cfg=CFG
    )
    return subprocess.Popen(
        cmd, cwd=REPO_ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )


def _finish(process: subprocess.Popen[str]) -> str:
    output = process.communicate(timeout=CFG.transfer_timeout + 30)[0]
    if process.returncode != 0:
        raise RuntimeError(f"{process.args} failed:\n{output}")
    return output


def _run_quic() -> None:
    for path in (QUIC_CLIENT_JSON, QUIC_SERVER_JSON, QLOG_PATH):
        path.unlink(missing_ok=True)
    server = _child("qb", "--server")
    try:
        wait_for_file(RESULTS / "quic_server_ready.json")
        client = _child("qa", "--client")
        _finish(client)
    finally:
        _finish(server)


def _run_tcp() -> None:
    TCP_TIMINGS_JSON.unlink(missing_ok=True)
    server = _child("qb", "--tcp-server")
    try:
        wait_for_file(RESULTS / "tcp_server_ready.json")
        client = _child("qa", "--tcp-client")
        _finish(client)
    finally:
        terminate_process(server, timeout=10.0)


def _goodput(summary: dict[str, Any]) -> None:
    quic_server = read_json(QUIC_SERVER_JSON)
    quic_client = read_json(QUIC_CLIENT_JSON)
    quic_elapsed = quic_server["t_end"] - quic_client["t_start"]
    timings = read_json(TCP_TIMINGS_JSON)
    first_write = min(row[1] for row in timings)
    last_deliver = max(row[2] for row in timings)
    tcp_elapsed = last_deliver - first_write
    tcp_bytes = len(timings) * TCP_MESSAGE

    summary["quic"] = {
        "bytes": quic_server["bytes"],
        "elapsed_s": round(quic_elapsed, 6),
        "goodput_mbps": round(quic_server["bytes"] * 8 / quic_elapsed / 1e6, 3),
        "qlog": str(QLOG_PATH.relative_to(REPO_ROOT)),
    }
    summary["tcp"] = {
        "bytes": tcp_bytes,
        "elapsed_s": round(tcp_elapsed, 6),
        "goodput_mbps": round(tcp_bytes * 8 / tcp_elapsed / 1e6, 3),
        "timings": str(TCP_TIMINGS_JSON.relative_to(REPO_ROOT)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plot-only", action="store_true", help="only rebuild the PNG")
    parser.add_argument("--server", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--client", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--tcp-server", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--tcp-client", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    RESULTS.mkdir(parents=True, exist_ok=True)

    if args.server:
        asyncio.run(_quic_server())
        return 0
    if args.client:
        asyncio.run(_quic_client())
        return 0
    if args.tcp_server:
        asyncio.run(_tcp_server())
        return 0
    if args.tcp_client:
        asyncio.run(_tcp_client())
        return 0
    if args.plot_only:
        plot_cwnd(QLOG_PATH, PNG_PATH)
        print(f"wrote {PNG_PATH}")
        return 0

    if os.name == "nt":
        print("This benchmark needs Linux netem namespaces, which Windows does not have.")
        print("Run it under WSL2: sudo -E python bench/first_run.py")
        return 2
    if os.geteuid() != 0:
        print("This benchmark needs root for the qa/qb netem namespaces.")
        print("Run: sudo -E .venv/bin/python bench/first_run.py")
        return 2

    summary: dict[str, Any] = {
        "scenario": {
            "bytes": BYTES,
            "rtt_ms": RTT_MS,
            "loss_percent": LOSS_PERCENT,
            "rate_mbit": RATE_MBIT,
            "runs": 1,
        },
        "kernel": platform.release(),
        "python": platform.python_version(),
        "commit": run_cmd(["git", "rev-parse", "HEAD"]).stdout.strip(),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    try:
        summary["tc_commands"] = setup_namespaces(RTT_MS, LOSS_PERCENT, RATE_MBIT, NETEM_LOG)
        _run_quic()
        plot_cwnd(QLOG_PATH, PNG_PATH)
        _run_tcp()
        _goodput(summary)
        write_json(SUMMARY_JSON, summary)
    finally:
        teardown_namespaces()

    print(json.dumps(summary, indent=2))
    print(f"wrote {SUMMARY_JSON}")
    print(f"wrote {PNG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
