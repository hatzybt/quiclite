# AUD-01 - Benchmark runner sends QUIC-lite S times slower than TCP (H1, H2, H3) and misaligns H1 plot

- **ID:** AUD-01
- **Severity:** S1 (wrong results — invalidates H1, H2, and H3 comparisons)
- **Owner role:** E
- **Location:** `bench/run.py:183-185`, `bench/run.py:336-342`, `bench/plot.py:156-164` (compared against `tools/tcp_baseline/single_mux.py:118-128`)
- **Spec reference:** `docs/spec/04-test-catalog.md` (H1: *"8 streams, each sends a 16 KB message every 10 ms for 5 s"*; H2/H3: fair comparison on identical workload)

## Problem

On TCP (`tools/tcp_baseline/single_mux.py:118-128`), `_send_schedule` loops over `messages_per_stream` ticks and writes one message for **every stream** on each `interval` tick:
- For H1 (8 streams, 500 messages/stream, 10 ms interval, 16 KB): TCP sends `8 x 16 KB = 128 KB` every 10 ms (**104.9 Mbit/s** offered load for **5.0 s**).

On QUIC-lite (`bench/run.py:183-185` in `_sim_run` and `bench/run.py:336-342` in `_child_client_quiclite`), the loop iterates `total * len(ids)` times and sleeps `interval` after **every single message**:
- For H1 (8 streams): QUIC-lite sends 1 message every 10 ms (**13.1 Mbit/s** offered load, 80 ms per stream, lasting **40.0 s** — **8x slower** than TCP).
- For H2/H3 at 16 streams: QUIC-lite sends **16x slower** than TCP (160 ms per stream vs 10 ms per stream).

In addition, `bench/plot.py:156-164` (`delivery_points`) places message `index` at `x = index * interval_s + latency_ms / 1000` (assuming 10 ms per stream), while drawing the vertical drop marker at `dropped_at_s = 2.0 s`. Because QUIC-lite took 80 ms per stream, at `t = 2.0 s` only message #25 was in flight (plotted near `x = 0.25 s`), so the dashed drop line at `x = 2.0 s` is misaligned from the actual pause by 8x.

## Evidence

Reproduce with this self-contained command (recorded in `progress/journal/A-W7-80.md` via `probe_bugs.py`, Probe 7):

```bash
PYTHONPATH=. .venv/bin/python -c '
from bench import run as bench_run
h1 = bench_run.load_scenario("h1")
h1_small = {**h1, "messages_per_stream": 20}  # 20 msgs * 10ms = 0.20s expected
quic_cell = {"transport": "quiclite", "loss_percent": 0, "rtt_ms": 50, "streams": 8}
_, info = bench_run._sim_run(h1_small, quic_cell, seed=1001)
print(f"expected ~0.20s; actual virtual_seconds={info[\"virtual_seconds\"]}s")
'
```

Real recorded output:

```text
H1 (20 msgs/stream x 8 streams @ 10ms interval): expected duration ~0.20s, actual QUIC-lite _sim_run virtual_seconds=1.6218s (8x slower: 20*8*0.01 = 1.60s + flight!)
```

## Suggested fix (ready-to-paste task block)

```text
### E-W7-81 - Fix QUIC-lite per-tick send schedule in bench/run.py (AUD-01)
Depends on: A-W7-80
Files: bench/run.py, bench/plot.py, tests/e2e/test_bench_runner_loopback.py
Read: progress/audit/AUD-01.md, tools/tcp_baseline/single_mux.py, docs/spec/04-test-catalog.md (H1, H2, H3)
Steps:
1. In `bench/run.py` `_sim_run()` and `_child_client_quiclite()`, send one message on ALL `ids` per tick (outer loop `for tick in range(total):`, sleep until `start + tick * interval` once per tick, matching `single_mux._send_schedule`).
2. Record each message's actual relative `write_s` (since run start) in the `.jsonl` rows so `bench/plot.py::delivery_points` plots real delivery time `write_s + latency_ms / 1000` (falling back to `index * interval_s` only for older logs without `write_s`).
3. Add a regression test in `tests/e2e/test_bench_runner_loopback.py` asserting that 20 messages x 8 streams @ 10 ms in `_sim_run` finishes near 0.20 s + flight (< 0.8 s), not ~1.6 s.
Done when: `python scripts/agentkit.py run -- pytest tests/e2e/test_bench_runner_loopback.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
