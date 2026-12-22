# ADR 0013: Architecture deepening across core, I/O, simulator, benchmarks, and demos

- Date: 2026-12-22
- Author: architecture deepening pass (all roles)
- Status: accepted

## Context

Following the 8-week implementation and post-audit fixes (ADRs 0001–0012), the protocol and
measurement pipeline passed all gates, but several subsystems retained shallow single-caller
wrapper files, leaky internal seams between `Connection` and its collaborators, mutable global
state in `bench/run.py`, and duplicated HoL-demo and TCP-baseline logic across `tools/`.
Tightening these boundaries improves locality and testability without changing any frozen
protocol contract (`tests/unit/test_contracts_frozen.py`) or weakening the Sans-I/O rule
(`tools/check_imports.py`).

## Decision

1. **Simulator (`tools/sim/`):** Add `Simulation.from_hops`, `Simulation.advance_to`,
   `Simulation.drain_events` / `drain_client_events` / `drain_server_events`, per-instance
   `watchdog_limit`, built-in `pace` and `timer_epsilon`, and `tools.sim.scenario.make_pair`.
   Remove `_TimerNudge` and per-caller tick/drain boilerplate.
2. **Streams (`src/quiclite/core/streams/manager.py`):** Fold `send_stream.py` and
   `recv_stream.py` into `manager.py` as private `_SendState` and `_RecvState`. Replace shadow
   `_sent`/`_sent_fin` sets with internal `_retransmit` tracking. Move wire-budget fitting into
   `StreamManager.oldest_unacked(max_bytes)` (refining ADR 0003 §1 / ADR 0006 §1) and remove
   `Connection._fit_stream_frame`.
3. **Recovery (`src/quiclite/core/recovery/loss.py`):** Fold `sent_packets.py`, `rtt.py`, and
   `newreno.py` into `Recovery`, coupling `_add_sent`/`_pop_sent` with `bytes_in_flight`. Expose
   `largest_sent_pn`, `loss_reason(pn)`, a read-only `probe_needed` property, and
   `consume_probe()`, sealing the `Connection` ↔ `Recovery` seam (removing `Connection`'s direct
   `K_PACKET_THRESHOLD` import and external `probe_needed = False` mutation).
4. **Handshake & interfaces (`src/quiclite/core/crypto/handshake.py`,
   `src/quiclite/core/interfaces.py`):** Deepen `Handshake` to own its outbound `CRYPTO` queue,
   `done`, `has_pending()`, `pop_crypto()`, `on_one_rtt_received()`, `on_frames_lost()`,
   `probe_frames()`, `take_key_installed()`, `take_done()`, and post-handshake `CRYPTO`
   rejection (ADR 0006). Prune unused drifted `StreamsLike`, `RecoveryLike`, and `HandshakeLike`
   protocol stubs from `interfaces.py`.
5. **Async UDP I/O (`src/quiclite/io/api.py`):** Fold `endpoint.py` into `api.py`
   (`QuicConnection` + `QuicServer`, removing `_on_close` patching and `# type: ignore`). Delete
   unused `src/quiclite/io/clock.py` and proof-of-concept `src/quiclite/io/echo_poc.py`.
6. **TCP baseline & shared schedule (`tools/tcp_baseline/single_mux.py`, `tools/schedule.py`):**
   Extract `iter_tick_schedule` into `tools/schedule.py`. Deepen `single_mux.py` with
   `TcpMuxClient`, `close_stream_writer`, temp-cert cleanup in `TcpServer.close()`, and
   `run_client(..., parallel=...)`; delete `tools/tcp_baseline/parallel.py`.
7. **Benchmarks (`bench/env.py`, `bench/transports.py`, `bench/run.py`, `bench/first_run.py`,
   `bench/plot.py`):** Extract `RunConfig` / `DEFAULT_RUN_CONFIG` and netem/subprocess helpers
   into `bench/env.py`, isolate transports behind a `TransportAdapter` seam (`QuicLiteAdapter`,
   `TcpBaselineAdapter`) in `bench/transports.py`, share `plot_cwnd_qlog` in `bench/plot.py`,
   and remove module globals and duplicate summary calls in `bench/run.py`.
8. **GUI, TUI demo, and MITM (`tools/gui/engines/`, `tools/gui/server.py`,
   `tools/apps/demo.py`, `tools/apps/mitm_demo.py`, `tools/lossy_proxy.py`):** Split
   `tools/gui/engines.py` into `tools/gui/engines/{hol,congestion,mitm,playground,benchmarks}.py`
   with `__init__.py` re-exports. Unify `tools/apps/demo.py --tui` as a thin Rich view over
   `HolDemoEngine`. Add `_PlaygroundTransport` (`_SimPlaygroundAdapter`, `_UdpPlaygroundAdapter`)
   with `LossyProxy(on_datagram=...)`. Run real simulated `Connection`s for all three modes in
   `mitm_demo.py`. Close all four `AUD-12` hygiene items (bounded `client_events` draining in
   `HolDemoEngine`, async `--drop-cmd`, bounded `_pn_frames` in `PlaygroundEngine`, UDP startup
   cleanup on error, and HTTP 400 on malformed `Content-Length` in `tools/gui/server.py`).

## Consequences

- `tests/unit/test_contracts_frozen.py` is unchanged and passes verbatim.
- `tools/check_imports.py` continues to enforce Sans-I/O separation across `wire/` and `core/`.
- Unit, property, simulator, and e2e tests are migrated to exercise the deep module interfaces
  directly (`StreamManager`, `Recovery`, `Handshake`, `QuicConnection`/`QuicServer`,
  `HolDemoEngine`).
- `docs/spec/02-contracts.md`, `docs/report/02..05.md`, `README.md`, and `bench/README.md` are
  updated to match the deepened module structure while preserving all recorded measurements.

## How to check it by hand

```bash
.venv/bin/python scripts/dev.py check
.venv/bin/python tools/soak.py --seeds 1000
.venv/bin/python scripts/dev.py bench-sim
.venv/bin/python bench/plot.py --results bench/results --out /tmp/quiclite-plots-check
```

Expect `dev.py check` to exit 0 (ruff, mypy, Sans-I/O imports, 687 pytest cases including
untouched `test_contracts_frozen.py`), `soak.py` to report 0 failures across 1000 seeds,
`bench-sim` to run H1–H4 and draw plots to `/tmp/quiclite-bench-sim/plots/`, and `bench/plot.py`
to regenerate the real-netem figures cleanly into `/tmp/quiclite-plots-check`.
