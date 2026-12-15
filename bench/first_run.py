"""First end-to-end QUIC-lite vs TCP benchmark over the qa/qb netem link.

Run as root (the netem namespaces need it)::

    sudo -E .venv/bin/python bench/first_run.py

The script creates the two namespaces with ``tools/netem/setup_ns.sh 50 1 20``,
runs one 4 MiB QUIC-lite transfer (client in ``qa``, server in ``qb``) and one
TCP single-mux transfer in the same setup, then writes:

- ``bench/results/first_run/quic.qlog``       client qlog (JSON lines)
- ``bench/results/first_run/tcp_timings.json`` per-message write/deliver times
- ``bench/results/first_run/summary.json``     goodput, versions, tc commands
- ``bench/results/first_run/c3_cwnd.png``      cwnd and bytes_in_flight (C3)

Use ``--plot-only`` to rebuild the PNG from an existing qlog without root.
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

from quiclite.core.interfaces import Closed, StreamData  # noqa: E402
from quiclite.io.api import connect, serve  # noqa: E402
from tools.qlog_sink import QlogFile, read_qlog  # noqa: E402
from tools.tcp_baseline import single_mux  # noqa: E402

RESULTS = REPO_ROOT / "bench" / "results" / "first_run"

BYTES = 4 * 1024 * 1024
RTT_MS = 50
LOSS_PERCENT = 1
RATE_MBIT = 20
CLIENT_IP = "10.99.0.1"
SERVER_IP = "10.99.0.2"
QUIC_PORT = 4433
TCP_PORT = 9443
TRANSFER_TIMEOUT = 120.0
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


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run ``cmd`` from the repository root and return the completed process."""
    return subprocess.run(
        cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=check
    )


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _wait_for(path: Path, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        time.sleep(0.05)
    raise TimeoutError(f"timed out waiting for {path}")


# ---------------------------------------------------------------------------
# Child processes: one server or client role, run inside its namespace.
# ---------------------------------------------------------------------------


async def _quic_server() -> None:
    server = await serve((SERVER_IP, QUIC_PORT))
    _write_json(RESULTS / "quic_server_ready.json", {"port": QUIC_PORT})
    connection = await server.accept()
    try:
        received = 0
        first = None
        last = None
        while True:
            event = await asyncio.wait_for(connection.recv_event(), TRANSFER_TIMEOUT)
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
        # Tell the client the payload is safely here before it closes.
        done_stream = connection.open_stream()
        connection.send(done_stream, b"done", fin=True)
        await asyncio.sleep(0.2)
        _write_json(
            QUIC_SERVER_JSON,
            {"bytes": received, "t_first": first, "t_end": last},
        )
    finally:
        await server.close()


async def _quic_client() -> None:
    client = await connect((SERVER_IP, QUIC_PORT))
    sink = QlogFile(QLOG_PATH)
    client.driver.conn.qlog = sink
    try:
        stream_id = client.open_stream()
        payload = b"x" * BYTES
        t_start = time.perf_counter()
        client.send(stream_id, payload, fin=True)
        while True:
            event = await asyncio.wait_for(client.recv_event(), TRANSFER_TIMEOUT)
            if isinstance(event, StreamData) and event.data == b"done":
                break
            if isinstance(event, Closed):
                raise RuntimeError(f"connection closed during transfer: {event.reason}")
        t_done = time.perf_counter()
        _write_json(QUIC_CLIENT_JSON, {"bytes": BYTES, "t_start": t_start, "t_end": t_done})
    finally:
        try:
            await client.close()
        finally:
            sink.close()


async def _tcp_server() -> None:
    single_mux.HOST = SERVER_IP
    server = await single_mux.run_server(TCP_PORT)
    _write_json(RESULTS / "tcp_server_ready.json", {"port": server.port})
    try:
        await asyncio.sleep(TRANSFER_TIMEOUT)
    finally:
        await server.close()


async def _tcp_client() -> None:
    single_mux.HOST = SERVER_IP
    timings = await single_mux.run_client(
        TCP_PORT,
        streams=1,
        message_size=TCP_MESSAGE,
        interval=TCP_INTERVAL,
        duration=TCP_DURATION,
    )
    _write_json(TCP_TIMINGS_JSON, timings)


# ---------------------------------------------------------------------------
# Plotting
# ---------------------------------------------------------------------------


def plot_cwnd(qlog_path: Path, png_path: Path) -> None:
    """Plot ``metrics`` cwnd and bytes_in_flight versus time into a PNG."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    events = [
        event
        for event in read_qlog(qlog_path)
        if event.get("name") == "metrics" and "cwnd" in event.get("data", {})
    ]
    if not events:
        raise RuntimeError(f"no metrics events in {qlog_path}")
    start = events[0]["t"]
    times = [event["t"] - start for event in events]
    cwnd = [event["data"]["cwnd"] for event in events]
    in_flight = [event["data"]["bytes_in_flight"] for event in events]

    figure, axis = plt.subplots(figsize=(9, 4.5))
    axis.plot(times, cwnd, label="cwnd", linewidth=1.8)
    axis.plot(times, in_flight, label="bytes_in_flight", linewidth=1.0, alpha=0.8)
    axis.set_xlabel("time since first metric (s)")
    axis.set_ylabel("bytes")
    axis.set_title("QUIC-lite C3: 20 Mbit/s, 50 ms RTT, 1 % loss")
    axis.grid(True, alpha=0.3)
    axis.legend()
    figure.tight_layout()
    png_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(png_path, dpi=120)
    plt.close(figure)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def _setup_namespaces() -> list[str]:
    existing = _run(["ip", "netns", "list"], check=False).stdout
    if any(line.split() and line.split()[0] in {"qa", "qb"} for line in existing.splitlines()):
        _run(["bash", "tools/netem/teardown.sh"], check=False)
    setup = _run(
        ["bash", "tools/netem/setup_ns.sh", str(RTT_MS), str(LOSS_PERCENT), str(RATE_MBIT)]
    )
    NETEM_LOG.write_text(setup.stdout + setup.stderr, encoding="utf-8")
    return [
        line.removeprefix("+ ").strip()
        for line in setup.stdout.splitlines()
        if line.startswith("+ ") and " tc " in line
    ]


def _child(namespace: str, *args: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        ["ip", "netns", "exec", namespace, sys.executable, str(Path(__file__)), *args],
        cwd=REPO_ROOT,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def _finish(process: subprocess.Popen[str]) -> str:
    output = process.communicate(timeout=TRANSFER_TIMEOUT + 30)[0]
    if process.returncode != 0:
        raise RuntimeError(f"{process.args} failed:\n{output}")
    return output


def _run_quic() -> None:
    for path in (QUIC_CLIENT_JSON, QUIC_SERVER_JSON, QLOG_PATH):
        path.unlink(missing_ok=True)
    server = _child("qb", "--server")
    try:
        _wait_for(RESULTS / "quic_server_ready.json")
        client = _child("qa", "--client")
        try:
            _finish(client)
        finally:
            pass
    finally:
        _finish(server)


def _run_tcp() -> None:
    TCP_TIMINGS_JSON.unlink(missing_ok=True)
    server = _child("qb", "--tcp-server")
    try:
        _wait_for(RESULTS / "tcp_server_ready.json")
        client = _child("qa", "--tcp-client")
        _finish(client)
    finally:
        server.terminate()
        server.communicate(timeout=10)


def _goodput(summary: dict[str, Any]) -> None:
    quic_server = _read_json(QUIC_SERVER_JSON)
    quic_client = _read_json(QUIC_CLIENT_JSON)
    quic_elapsed = quic_server["t_end"] - quic_client["t_start"]
    timings = _read_json(TCP_TIMINGS_JSON)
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
        "commit": _run(["git", "rev-parse", "HEAD"]).stdout.strip(),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    try:
        summary["tc_commands"] = _setup_namespaces()
        _run_quic()
        plot_cwnd(QLOG_PATH, PNG_PATH)
        _run_tcp()
        _goodput(summary)
        _write_json(SUMMARY_JSON, summary)
    finally:
        _run(["bash", "tools/netem/teardown.sh"], check=False)

    print(json.dumps(summary, indent=2))
    print(f"wrote {SUMMARY_JSON}")
    print(f"wrote {PNG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
