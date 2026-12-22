"""Loopback end-to-end tests for bench/run.py real-mode transport dispatch & DropHook (BENCH-02)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from bench import run as bench_run

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_h5_cells_expand_tcp_congestion() -> None:
    """H5 expands tcp_single across reno and cubic with distinct cell IDs."""
    h5 = bench_run.load_scenario("h5")
    cells = bench_run.cells_of(h5)
    ids = [bench_run.cell_id("H5", c) for c in cells]
    assert any("tcp_single" in cid and "-ccreno" in cid for cid in ids)
    assert any("tcp_single" in cid and "-cccubic" in cid for cid in ids)
    assert len(ids) == len(set(ids))


def test_real_mode_loopback_h4_runs_both_quiclite_and_tcp_single(tmp_path: Path) -> None:
    """BENCH-01/BENCH-02: real-mode loopback runs quiclite & tcp_single and writes jsonl logs."""
    result = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "bench" / "run.py"),
            "--scenario",
            "h4",
            "--loopback",
            "--runs",
            "1",
            "--timeout",
            "15",
            "--out",
            str(tmp_path),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    meta = json.loads((tmp_path / "h4" / "meta.json").read_text(encoding="utf-8"))
    by_transport = {c["transport"]: c for c in meta["cells"]}
    assert set(by_transport) == {"quiclite", "tcp_single"}
    for transport in ("quiclite", "tcp_single"):
        assert by_transport[transport]["finished"] is True
        assert by_transport[transport]["messages"] == 1
    jsonl_files = list((tmp_path / "h4" / "runs").glob("*.jsonl"))
    assert len(jsonl_files) == 2


def test_real_mode_loopback_quiclite_drop_hook_and_tcp_parallel(tmp_path: Path) -> None:
    """BENCH-02: _real_run executes DropHook on QUIC-lite and dispatches tcp_parallel."""
    bench_run.LOOPBACK = True
    bench_run.CLIENT_IP = bench_run.SERVER_IP = "127.0.0.1"
    bench_run.TRANSFER_TIMEOUT = 15.0
    try:
        scenario = {
            "id": "T1",
            "messages_per_stream": 6,
            "message_bytes": 1024,
            "interval_ms": 10,
            "drop_at_s": 0.02,
            "drop_stream": 0,
        }
        quic_cell = {"transport": "quiclite", "loss_percent": 0, "rtt_ms": 50, "streams": 2}
        latencies, info = bench_run._real_run(scenario, quic_cell, 1, tmp_path, "T1-quic", 0)
        assert info["finished"] is True
        assert len(latencies) == 12
        assert info["drop"] is not None
        assert info["drop"]["dropped_pn"] is not None

        tcp_cell = {"transport": "tcp_parallel", "loss_percent": 0, "rtt_ms": 50, "streams": 2}
        tcp_lat, tcp_info = bench_run._real_run(scenario, tcp_cell, 1, tmp_path, "T1-tcpp", 0)
        assert tcp_info["finished"] is True
        assert len(tcp_lat) == 12
    finally:
        bench_run.LOOPBACK = False
        bench_run.CLIENT_IP = "10.99.0.1"
        bench_run.SERVER_IP = "10.99.0.2"
        bench_run.TRANSFER_TIMEOUT = 300.0


def test_sim_run_schedules_all_streams_per_tick_and_records_delivery_times() -> None:
    """AUD-01: _sim_run sends one message per stream on every tick (not 8x slower)."""
    from bench.plot import delivery_points

    scenario = {
        **bench_run.load_scenario("h2"),
        "messages_per_stream": 10,
        "message_bytes": 1024,
        "interval_ms": 10,
    }
    cell = {"transport": "quiclite", "loss_percent": 0, "rtt_ms": 20, "streams": 8}
    latencies, info = bench_run._sim_run(scenario, cell, seed=2001)
    assert info["finished"] is True
    assert len(latencies) == 80
    # 10 ticks at 10 ms = 0.09 s send span (old bug took ~0.80 s for 8 streams).
    assert max(row["sent_at_s"] for row in latencies) == 0.09
    assert all("delivered_at_s" in row for row in latencies)
    points = delivery_points({"messages": latencies}, 0.01)
    assert points[0][0] == latencies[0]["delivered_at_s"]


def test_iptables_drop_rule_excludes_syn_and_avoids_continuous_2pct_loss() -> None:
    """AUD-03: H1 iptables rule must never drop TCP SYN or every 50th packet."""
    rule = bench_run._iptables_drop_rule(4433)
    assert "!" in rule and "--syn" in rule
    assert rule[rule.index("--every") + 1] == "100000"


def test_resume_reuses_finished_jsonl_logs(tmp_path: Path) -> None:
    """--resume reuses completed runs/*.jsonl files without re-executing them."""
    first = bench_run.run_scenario("h4", tmp_path, sim=True, runs=1, resume=False)
    second = bench_run.run_scenario("h4", tmp_path, sim=True, runs=1, resume=True)
    assert first["cells"][0]["p50_ms"] == second["cells"][0]["p50_ms"]
