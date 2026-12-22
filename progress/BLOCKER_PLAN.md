# Blocker Resolution & Gate G6 Plan

- **Branch:** `fix/resolve-blockers-g6` (branched from `main` at `fce2f4f`)
- **Goal:** Resolve all S1 blockers + surgical S2 protocol fixes via **refactoring over feature additions**, unblock **Gate G6** with valid real-`netem` plots (including post-ADR-0008 C3 sawtooth), and complete the **5 `docs/report/` chapters** ready for the 20–30 page team report.
- **Guiding rule:** *Do not add new features. Fix duplicated logic by refactoring to a single source of truth, and defer S3/S4 debt until after submission.*

## Scope Contract

| Category | Decision | Items |
| :--- | :--- | :--- |
| **In scope (Code)** | Fix all **S1** + 3 small **S2** bugs; refactor shared bench scheduler | `AUD-01`–`AUD-06` (S1), `AUD-07`–`AUD-09` (S2) |
| **In scope (Bench)** | Real `sudo netem` with reduced `--runs` (5–10 runs/cell, ~30–60 min) + C3 re-run | H1–H5 plots, post-ADR-0008 `c3_cwnd.png`, Gate G6 PASS |
| **In scope (Report)** | Complete the 5 Week-7 report chapters in `docs/report/` | `A-W7-01`, `B-W7-01`, `C-W7-01`, `D-W7-01`, `E-W7-02` |
| **Explicitly Deferred** | Do NOT touch before deadline (zero churn) | `AUD-10` (S3), `AUD-11` (S3), `AUD-12` (S4), new features, GUI refactors |

---

## Progress Overview

| Phase | Focus | Status | Verification Gate |
| :--- | :--- | :---: | :--- |
| **Phase 0** | Branch hygiene & preflight | `[x]` | Clean tree (`bench/results/h1/` removed), baseline checks green |
| **Phase 1** | Core protocol & I/O fixes (`AUD-06`–`09`) | `[x]` | `scripts/dev.py check` green (**679 passed**), 0 functions > 40 LOC |
| **Phase 2** | Bench refactor & minimal `--tui` fix (`AUD-01`–`05`) | `[x]` | `scripts/dev.py check` green (**684 passed**) + `bench-sim` H4 plot + H1 saturation check done |
| **Phase 3** | Real `sudo netem` run & Gate G6 (`A-W6-99`) | `[x]` | All 4 PNGs (`h1_timeline`, `h2_p99`, `h4_ttfb`, `first_run/c3_cwnd`) generated; `G6.md` PASS |
| **Phase 4** | 5 report chapters (`docs/report/01..05`) | `[ ]` | All 5 markdown chapters non-empty, linked to real plots & code |

---

## Phase 0 — Hygiene & Preflight

- [x] Create branch `fix/resolve-blockers-g6` from `main` (`fce2f4f`).
- [x] Remove stale root-owned partial directory from earlier interrupted run (requires human `sudo`):
  ```bash
  sudo rm -rf bench/results/h1
  ```
- [x] Verify clean baseline before code edits:
  ```bash
  .venv/bin/python scripts/dev.py check
  ```

---

## Phase 1 — Core Protocol & I/O Fixes (`AUD-06`..`AUD-09`)

Small, isolated fixes in `src/quiclite/`. Zero contract changes (`test_contracts_frozen.py` must stay untouched and green).

- [x] **1.1 — `AUD-06` (S1, Role A): Stop PTO probes from resetting idle timer**
  - **Refactor/Change:** Adopt RFC 9000 §10.1 via `docs/adr/0012-idle-timeout-rfc9000-reset-rule.md` + update `docs/spec/03-algorithms.md` §8. In `src/quiclite/core/connection.py`, add `_idle_reset_on_send: bool` (set `True` on valid packet received, cleared after resetting `_last_activity` on an ack-eliciting send) so repeated PTO probes without a peer reply never extend `idle_deadline`.
  - **Files:** `docs/adr/0012-idle-timeout-rfc9000-reset-rule.md`, `docs/spec/03-algorithms.md`, `src/quiclite/core/connection.py`, `tests/sim/test_r7_blackhole.py`, `tests/unit/test_connection_timers.py`.
  - **Verify:** `.venv/bin/pytest tests/sim/test_r7_blackhole.py tests/unit/test_connection_timers.py -q` (post-handshake 50 ms RTT permanent blackhole closes with `ERR_IDLE_TIMEOUT` near 30 s).

- [x] **1.2 — `AUD-07` (S2, Role A): Gate server `STREAM` sends & PTO probes on handshake completion**
  - **Refactor/Change:** In `src/quiclite/core/connection.py` (`_build_next_datagram`, `_probe_frames`), gate `streams.pop_frames(...)`, default `FLAG_ONE_RTT`, and non-handshake probes on `self._handshake_done_emitted` instead of `self.handshake.keys is not None`.
  - **Files:** `src/quiclite/core/connection.py`, `tests/unit/test_connection_crypto.py`.
  - **Verify:** `.venv/bin/pytest tests/unit/test_connection_crypto.py -q`.

- [x] **1.3 — `AUD-08` (S2, Role B): Evict finished streams from active `max_concurrent_streams` count**
  - **Refactor/Change:** In `src/quiclite/core/streams/manager.py`, once both directions of a stream are finished (`recv._fin_delivered` and no pending/unacked send ranges), move its `final_size` to a lightweight `_closed_final_sizes` dict and drop its `_StreamState` from the active count while preserving ADR 0011's open-stream flood protection.
  - **Files:** `src/quiclite/core/streams/manager.py`, `tests/unit/streams/test_streams_audit.py`.
  - **Verify:** `.venv/bin/pytest tests/unit/streams/ -q` (16 sequential streams succeed with `max_concurrent_streams=8`; ADR 0011 flood test stays green).

- [x] **1.4 — `AUD-09` (S2, Role D): Resolve hostname cleanly in `io.api.connect()`**
  - **Refactor/Change:** In `src/quiclite/io/api.py` (`connect`) and `src/quiclite/io/endpoint.py`, use `transport.get_extra_info("peername") or addr` (with `family=socket.AF_INET` when appropriate) so `connect(("localhost", port))` does not fail with `ValueError`.
  - **Files:** `src/quiclite/io/api.py`, `src/quiclite/io/endpoint.py`, `tests/unit/crypto/test_api.py`.
  - **Verify:** `.venv/bin/pytest tests/unit/crypto/test_api.py -q`.

- [x] **Phase 1 Checkpoint:** `.venv/bin/python scripts/dev.py check` exits `0` (`ruff`, `mypy`, `check_imports`, **679 passed** in 96.34s).

---

## Phase 2 — Benchmark Refactor & Minimal Demo Fix (`AUD-01`..`AUD-05`)

Instead of patching duplicated loops in 3 places, **unify the benchmark scheduling and timing model** so QUIC-lite and TCP+TLS measure the exact same workload and clock semantics.

- [x] **2.1 — `AUD-01` + `AUD-02` (S1, Role E): Unify tick scheduler & TTFB handshake timing**
  - **Refactoring strategy:**
    1. Extract one small deadline-paced tick loop helper (shared by `bench/run.py` and `tools/tcp_baseline/single_mux.py`) that emits **1 message per stream on each `interval` tick** (fixing the 8×–16× QUIC-lite slowdown in both `_sim_run` and `_child_client_quiclite`).
    2. Add an explicit `include_handshake: bool = False` option (enabled when `scenario["id"] == "H4"`) so **both** `_child_client_quiclite` and `single_mux._run_client_on_connection` capture `t_connect_start = time.perf_counter()` *before* `connect()` / `open_connection()` and measure true TTFB (`t_deliver - t_connect_start`).
    3. Record relative `sent_at_s` (or `delivered_at_s`) per message row in run logs and have `bench/plot.py:delivery_points()` prefer it (falling back to `index * interval_s + latency_ms / 1000` for older logs) so the `dropped_at_s` marker always aligns accurately.
  - **Files:** `bench/run.py`, `tools/tcp_baseline/single_mux.py`, `bench/plot.py`, `tests/e2e/test_bench_runner_loopback.py`.
  - **Verify:**
    - H1 `--sim` with 20 msgs/stream finishes near `~0.20 s` (not `~1.60 s`).
    - H4 `--loopback` with artificial delay (or `--sim` at 100 ms RTT) shows QUIC-lite ≈ `1–1.5 RTT` and TCP+TLS ≈ `2–2.5 RTT`.

- [x] **2.2 — H1 Offered-Load Sanity Check (Queue Saturation Trap)**
  - **Empirical finding:** `bench/scenarios/h1.json` (`8 × 16 KB / 10 ms = 104.9 Mbit/s` on a `20 Mbit/s` link, pinned verbatim by `tests/sim/test_scenarios_valid.py`) saturates the 20 Mbit/s bottleneck: full 500 ticks finishes (`4000/4000` msgs, `dropped_pn=7417` at `2.001 s`), but takes **27.35 virtual s** (and 241.8 s wall in `--sim`) due to 5× link oversubscription. By contrast, a non-saturating `2048 B / 40 ms` (`3.28 Mbit/s`, `125` ticks) workload isolates **only stream 0** (`98.1 ms` pause at `t = 2.0 s`, streams 4..28 unaffected at `40–50 ms`) because `2048 B > 1157 B` prevents co-packing stream 4 into stream 0's dropped packet.
  - **Decision:** Keep `h1.json` untouched so `test_scenarios_valid.py` and catalog values stay strictly intact; document the oversubscription finding honestly in Chapter 4 (and optionally run a non-saturating `2048 B / 40 ms` supplementary H1 plot in Phase 3 if the real `netem` 104.9 Mbit/s queue blurs the single drop).

- [x] **2.3 — `AUD-03` (S1, Role E): Timed single-packet TCP drop in H1**
  - **Refactor/Change:** Replace pre-launch `--mode nth --every 50 --packet 0` in `bench/run.py` with a timed drop thread/task that waits `scenario["drop_at_s"]` after client launch, inserts a rule excluding `--syn` (`-p tcp --dport <port> ! --syn -m statistic --mode nth --every 100000 --packet 0 -j DROP`), polls `iptables -L OUTPUT -v -n -x` until packet count `>= 1`, immediately deletes the rule (and always cleans up in `finally:`), and records `dropped_at_s` in `info["drop"]`.
  - **Files:** `bench/run.py`, `tests/e2e/test_bench_runner_loopback.py`.
  - **Verify:** Unit test asserts `_iptables_drop_rule` excludes `--syn` and does not match every 50th packet.

- [x] **2.4 — `AUD-04` (S1, Role E): Clean child shutdown & `Closed` event handling**
  - **Refactor/Change:**
    1. In `_child_client_quiclite` and `_child_server_quiclite` (`bench/run.py`), raise `RuntimeError` on `isinstance(event, Closed)` and accumulate `b"done"` bytes across chunks.
    2. In `_real_run` (`bench/run.py`), terminate the server subprocess in `finally:` on client failure before calling `server.communicate(timeout=10)`.
    3. In `tools/tcp_baseline/single_mux.py:163`, raise `ConnectionError` if `reader_task.done()` while `len(arrivals) < len(sent)`.
  - **Files:** `bench/run.py`, `tools/tcp_baseline/single_mux.py`, `tests/e2e/test_bench_runner_loopback.py`, `tests/e2e/test_tcp_baseline.py`.
  - **Verify:** Regression test confirms early peer close fails fast (< 1 s) instead of spinning.

- [x] **2.5 — `AUD-05` (S1, Role E): Minimal `--tui` demo bug fix (~25 LOC, no new features)**
  - **Refactor/Change:** In `tools/apps/demo.py`:
    1. Accumulate delivered bytes per stream and increment `counters.mark_delivered(sid)` once per `args.message_bytes` (matching `HolDemoEngine` in `tools/gui/engines.py`).
    2. Use `with Keys() as keys:` so single-key presses (`d`, `q`) work immediately without Enter.
    3. Cancel background tasks cleanly on `SIGTERM` / `SIGINT` instead of blocking ~23 s.
  - **Files:** `tools/apps/demo.py`, `tests/sim/test_demo_quic_panel.py`.
  - **Verify:** `.venv/bin/pytest tests/sim/test_demo_quic_panel.py -q`.

- [x] **Phase 2 Checkpoint:** `.venv/bin/python scripts/dev.py check` exits `0` (**684 passed** in 103.33s) and `.venv/bin/python scripts/dev.py bench-sim --scenarios h4` exits `0` (`h4_ttfb.png` generated).

---

## Phase 3 — Real `netem` Benchmarks & Unblock Gate G6 (Human + `sudo`)

Requires a human with `sudo` on Linux. Uses reduced pragmatic `--runs` (e.g. `5` or `10` runs/cell, ~30–60 min total) rather than 30 runs/cell (~5+ hours), documented transparently in `G6.md` and Chapter 4.

- [x] **3.1 — Verify `netem` namespaces work:**
  ```bash
  sudo bash tools/netem/check_netem.sh
  ```
- [x] **3.2 — Run real `netem` H1–H5 benchmarks and plot all figures:**
  ```bash
  sudo .venv/bin/python bench/run.py --scenario h4 --runs 5 --out bench/results
  sudo .venv/bin/python bench/run.py --scenario h1 --runs 3 --out bench/results
  sudo .venv/bin/python bench/run.py --scenario h5 --runs 3 --out bench/results
  sudo .venv/bin/python bench/run.py --scenario h2 --runs 5 --resume --out bench/results
  sudo .venv/bin/python bench/run.py --scenario h3 --runs 5 --resume --out bench/results
  sudo chown -R "$USER:$USER" bench/results
  .venv/bin/python bench/plot.py --results bench/results
  ```
  - Verified non-empty: `bench/results/h1_timeline.png` (82 KB), `bench/results/h2_p99.png` (48 KB), `bench/results/h4_ttfb.png` (22 KB), `bench/results/c3_cwnd.png` (50 KB), and `bench/results/first_run/c3_cwnd.png` (72 KB).
- [x] **3.3 — Re-run C3 sawtooth with post-ADR-0008 NewReno:**
  ```bash
  sudo -E .venv/bin/python bench/first_run.py
  ```
  - Regenerated `bench/results/first_run/c3_cwnd.png` (28 clean ~50% drops, 32 `packet_lost` events, 2.331 Mbit/s matching the 2.34 Mbit/s Mathis bound within 0.4%) and updated `docs/report/congestion-evidence.md`.
- [x] **3.4 — Close Gate G6 (`A-W6-99`):**
  - Updated `progress/gates/G6.md` to **PASS** with real outputs, file sizes, and transparent `--runs` documentation.

---

## Phase 4 — Complete the 5 Report Chapters (`docs/report/`)

Each chapter maps directly onto the 20–30 page, 5-member Vietnamese assignment structure:

| Task | File | Maps to Assignment Chapter | Owner |
| :--- | :--- | :--- | :---: |
| [ ] `A-W7-01` | `docs/report/01-wire-format.md` | **Chương 2** (Architecture & Packet Spec, 4–5 pp) + **Chương 3 (Member A, 2–3 pp)** | A |
| [ ] `B-W7-01` | `docs/report/02-streams.md` | **Chương 3 (Member B, 2–3 pp)** — buffers, loss re-queue, round-robin, ADR 0011 window | B |
| [ ] `C-W7-01` | `docs/report/03-recovery-congestion.md` | **Chương 3 (Member C, 2–3 pp)** — RTT, 3-pkt/9/8-RTT loss, PTO, NewReno sawtooth | C |
| [ ] `D-W7-01` | `docs/report/04-crypto-handshake.md` | **Chương 3 (Member D, 2–3 pp)** — X25519/HKDF/AES-GCM, Ed25519 pinning, threat model | D |
| [ ] `E-W7-02` | `docs/report/05-results.md` | **Chương 4 (4–5 pp)** — H1–H5 & C3 plots/tables + **Chương 5** honest limitations | E |

- [ ] **Final Verification:** Run `.venv/bin/python scripts/dev.py check`, verify all links/PNGs referenced in `docs/report/01..05` exist, and merge `fix/resolve-blockers-g6` → `main` via PR/review.
