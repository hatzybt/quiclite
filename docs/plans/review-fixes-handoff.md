# Handoff Plan: Code-Review Fixes, Cleanup, and Missing PDF Report Sections

- **Branch:** `refactor/architecture-deepening`
- **Base:** `main` (`7d19f83aa0232a93cd61f9cc31ba1004b6724c87`)
- **Starting HEAD (before this file):** `350bdb3` (9 architecture-deepening commits already landed & verified with `dev.py check` 687 passed, `soak --seeds 1000` 0 failures, `bench-sim` H1–H4, and `bench/plot.py`)
- **How to start the new session:** Tell the agent: *"Execute `docs/plans/review-fixes-handoff.md` on `refactor/architecture-deepening`."*

---

## Guardrails (Must Preserve)

1. **Protected paths — never edit:** `tests/unit/test_contracts_frozen.py`, `bench/results/*`, `docs/manual/STEPS.md`, `progress/*`, `AGENTS.md`, `docs/adr/0001-kit-pinned-details.md`, and untracked `docs/group project/`.
2. **Sans-I/O rule:** `src/quiclite/wire/` and `src/quiclite/core/` must never import `socket`, `asyncio`, `time`, or `random` (`tools/check_imports.py` enforces this).
3. **No new dependencies** and **no loosened/skipped tests**.
4. **Long-command heartbeat:** Set `NotificationTimeoutSeconds: 180` on `run_command` (and chain 180s `schedule` timers conditioned on the task ID if still running) for `dev.py check`, `soak.py`, and `bench-sim`.
5. **Preserve public signatures** where callers depend on them (e.g., `tools.sim.scenario.make_pair`, `tools.tcp_baseline.single_mux.run_client`, `tests/unit/test_contracts_frozen.py`).

---

## Commit A: Code-Review Bug Fix, Standards Violations, Dead Code & Safe Cleanups

Suggested commit message:
`fix(review): fix HolDemoEngine.drop_report crash, remove dead code, clean duplications`

### 1. Bug Fix (Blocker — breaks `--tui` on `d`)
- **`tools/gui/engines/hol.py:530-537`** — `HolDemoEngine.drop_report()` reads `self._hook.dropped_at_s`, which raises `AttributeError` because `bench.drop_hook.DropHook` stores `self.dropped_at` (`dropped_at_s` is only a dict key in `self._hook.summary()`).
  - Fix: format from `self._hook.dropped_at` (or `self._hook.summary()`), guarding `dropped_at is None`.
- **`tests/sim/test_demo_quic_panel.py`** — Add a regression test that arms a drop on `HolDemoEngine` (`_hook.drop_at_s = 0.0`), steps `step_quic_to(...)` until `dropped_pn is not None`, and asserts `engine.drop_report()` returns a formatted string containing `"dropped pn="` without raising.

### 2. Core Library & Async I/O Cleanups (`src/quiclite/`)
- **`src/quiclite/io/api.py:37-45, 225-231, 291-298`**
  - Make module-level `_ServerProtocol` hold `self.server: QuicServer | None = None` (matching `_ClientProtocol` right above it) and use it in `serve()`, deleting the inline `_BoundProtocol` class and `server_holder` list.
  - Deduplicate the repeated `if connection.closed and self.connections.get(header.cid) is connection: self._drop_connection(header.cid)` check in `QuicServer._on_datagram` (e.g. a small `_cleanup_if_closed(cid, connection)` helper or shared tail).
- **`src/quiclite/core/crypto/handshake.py:104-109, 250-252`**
  - Delete the unreachable `if self._peer_pub is not None: return []` branch in `_on_server_hello` (since client `self._done` is set in `on_crypto` as soon as keys are derived, and `on_crypto` already returns `[]` when `self._done` is True per ADR 0006 & ADR 0013 §4).
- **`src/quiclite/core/streams/manager.py:540-557`**
  - Deduplicate the two `validate_frame(...)` call sites in `StreamManager.check_frames` by selecting `(recv_state, prev_highest, prev_final)` first and calling `recv_state.validate_frame(...)` once.
- **`src/quiclite/core/connection.py:355, 417`**
  - Change `_build_next_datagram(self, now: float, probes_left: int)` to `_build_next_datagram(self, now: float, probing: bool)` and pass `probing` directly from `datagrams_to_send` (since `Recovery` now owns `_probes_due`).

### 3. Standards Hard Violations & Duplications (`bench/` and `tools/`)
- **`bench/env.py:28-37`**
  - Add one-line docstrings to `RunConfig.client_ip`, `RunConfig.server_ip`, and `RunConfig.bind_port`.
- **`bench/transports.py:5, 41-250`**
  - Add one-line docstrings to all 9 public methods (`run_server`, `run_client`, `collect_result`) on `TransportAdapter`, `QuicLiteAdapter`, and `TcpBaselineAdapter`.
  - Remove unused `import math` and simplify `math.ceil(len(writes))` (L179) to `len(writes)`.
  - Extract small private helpers `_run_prefix(plan)` and `_include_handshake(scenario)` to remove repeated expressions across both adapters.
- **`tools/apps/mitm_demo.py:98-110, 322, 342-350, 442`**
  - Replace runtime `assert c_keys is not None and s_keys is not None` in `run_pinned_direct` (L442) with an explicit `if not completed or c_keys is None or s_keys is None: raise RuntimeError(...)` (matching `run_mitm`).
  - Deduplicate `capture_forged` (L342-350) with `_capture_hello` (L98-110) by accepting an optional `exact: bool = True` parameter on `_capture_hello` (or `min_len`).
  - Fix the inaccurate `"Run a real 4-hop MITM..."` docstring in `run_pinned_mitm` (L322) to describe the actual 2-hop client-vs-forged-proxy handshake rejection.
- **`tools/gui/engines/hol.py:188` & `tools/apps/demo.py:67, 204-216, 323, 336-344`**
  - Delete unused `HolConfig.sim_mode: bool = True` and remove `sim_mode=...` from `demo.py`.
  - In `demo.py`, wire `args.width` into `_bars(delivered, expected, width=...)` (capped/scaled safely, defaulting to `REFERENCE`) so `--width` is live rather than dead.
  - Careful in `demo.py:main()`: keep the Web GUI's default `HolConfig` message size (`2048`) and interval (`80.0`) intact (do **not** accidentally switch Web GUI defaults to `--tui`'s `16384` / `10.0`), while avoiding duplicated field forwarding (e.g., `_hol_config_from_args(args, tui=...)`).

### 4. Private Zero-Risk Data Clumps & Cleanup Edge Cases
- **`tools/gui/engines/playground.py:60-77, 186-203, 245, 387`**
  - Bundle the 6 identical private callbacks passed to `_SimPlaygroundAdapter` and `_UdpPlaygroundAdapter` into a private frozen `@dataclass(frozen=True) class _PlaygroundCallbacks`.
  - Narrow `except Exception:` around `decode_packet(data)` (L387) to `except DecodeError:`.
  - Narrow `except BaseException:` around `accept_task` cancellation (L245) to `except asyncio.CancelledError:`.
- **`tools/tcp_baseline/single_mux.py:140-152, 197-255`**
  - Move `cert_dir = tempfile.mkdtemp(prefix="quiclite-tcp-")` inside the `try:` block (or clean up `cert_dir` in `except:` if `make_cert` or `load_cert_chain` fails before `TcpServer` takes ownership).
  - Bundle the 9 private workload parameters forwarded from `run_client` to `_run_client_on_connection` into a private frozen `_TcpWorkload` dataclass while keeping `run_client(...)`'s public signature unchanged.
  - Restore `host: str | None = None` on `run_server` / `run_client` (defaulting `target_host = HOST if host is None else host`) for full backwards compatibility.

### Explicitly Skipped (Harmless / High Churn)
- `tools/sim/scenario.py:make_pair` (20 keyword params): 14+ callers use keyword args cleanly; wrapping in a `LinkSpec` adds churn without functional benefit.
- Pre-existing missing docstrings on legacy methods moved verbatim from `tools/gui/engines.py` into `tools/gui/engines/*.py`.
- Splitting declarative JSON dict builders (`_format_unpinned`, `_format_pinned_*`) in `tools/gui/engines/mitm.py`.

---

## Commit B: Sync Report Chapter 1 & Draft Missing PDF Assignment Sections

Suggested commit message:
`docs(report): sync 01-wire-format with ADR 0013 and add Chương 1 + Member E Chương 3 chapters`

Reference: 2-page PDF assignment (*Topic 2: Giao thức truyền tải đa luồng tin cậy trên nền UDP (mô phỏng lõi QUIC)* & *Sản phẩm giao nộp*, 20–30 pages across 5 members). Keep existing `01..05` filenames unchanged so no cross-links break.

1. **Sync `docs/report/01-wire-format.md` with ADR 0013:**
   - Update architecture diagram (L28, L37-39): `api.py` (`connect`/`serve`, `QuicConnection`/`QuicServer` — `endpoint.py` folded), `StreamManager` (`_SendState`/`_RecvState`), `Recovery` (`loss.py` — RTT/loss/NewReno folded).
   - Update §5.1 send pipeline (L159-161): `handshake.has_pending()`, `handshake.done`, `handshake.probe_frames()`, `streams.oldest_unacked(budget_left)`, and `recovery.consume_probe()`.
   - Add `ADR 0013` to the header primary-sources line.
2. **Draft `docs/report/00-overview-and-roles.md` — feeds Chương 1 (*Tổng quan & Phân công*, ~2–3 pages, Phần chung):**
   - Problem statement: why TCP's single ordered byte stream causes Head-of-Line blocking for multiplexed workloads and how QUIC over UDP solves it.
   - Project objectives & scope (custom reliable UDP transport, multi-stream multiplexing, 1-RTT encryption + optional Ed25519 pinning, RFC 9002 NewReno congestion control, side-by-side TCP evaluation).
   - 5-member team role split (Roles A–E: Wire/Connection, Streams, Recovery/CC, Crypto/Async UDP I/O, Simulator/Benchmarks/Demo) and contract-first Sans-I/O workflow (`docs/spec/02-contracts.md`, `test_contracts_frozen.py`, `tools/check_imports.py`, ADRs 0001–0013).
   - Map of how `docs/report/` chapters assemble into Chương 1–5 of the final 20–30 page submission.
3. **Draft `docs/report/04b-sim-bench-demo.md` — feeds Chương 3 — Member E (*Chi tiết cài đặt phân hệ mô phỏng, kiểm thử, benchmark & demo*, ~2–3 pages):**
   - Deterministic virtual-clock simulator (`tools/sim/`: `Scheduler`, `SimLink` delay/rate/loss/jitter/reorder/dup, `Simulation.from_hops`, `make_pair`, watchdog & C4 send-gate checks).
   - Randomized soak harness (`tools/soak.py`: 1,000-seed byte-exact & invariant verification) and targeted packet manipulation (`bench/drop_hook.py`, `tools/lossy_proxy.py`).
   - Reproducible benchmark pipeline (`bench/env.py` `RunConfig` + Linux `netem`/`veth` namespaces + `iptables` single-drop hook, `bench/transports.py` `TransportAdapter` seam comparing `QuicLiteAdapter` vs `TcpBaselineAdapter(parallel=False|True)`, `bench/run.py`, `bench/plot.py` drawing directly from logged JSONL/qlog/meta files).
   - Interactive exhibits (`tools/gui/engines/` 5-tab Web GUI over stdlib HTTP+SSE, unified `HolDemoEngine` driving both Web GUI and `tools/apps/demo.py --tui`, real simulated `Connection` MITM attack/defense in `tools/apps/mitm_demo.py`).

---

## Verification Gate (Run After Commits A & B)

Run all of the following (with 180s heartbeat on long commands):

```bash
# 1. Protected paths unchanged vs main
git diff --stat main -- tests/unit/test_contracts_frozen.py bench/results docs/manual/STEPS.md progress AGENTS.md docs/adr/0001-kit-pinned-details.md

# 2. Full lint, mypy, Sans-I/O import check, and pytest suite (including new drop_report test)
.venv/bin/python scripts/dev.py check

# 3. 1000-seed randomized soak test (expect: 0 failures out of 1000)
.venv/bin/python tools/soak.py --seeds 1000

# 4. Simulator benchmark pipeline + plots (H1-H4 -> /tmp/quiclite-bench-sim/plots/)
.venv/bin/python scripts/dev.py bench-sim

# 5. Real netem plot regeneration into /tmp (must not modify bench/results/)
.venv/bin/python bench/plot.py --results bench/results --out /tmp/quiclite-plots-check
```
