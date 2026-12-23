# Handoff Plan: Windows 11 WinDivert Benchmark Backend

- **Branch to create:** `feat/windivert-bench`
- **Base:** `main` (`a381cca1e6b4c2146121750308e0550b408f3c6f`)
- **Status:** Ready to implement (all design decisions approved by user)
- **How to start the new session:** Tell the agent: *"Execute `docs/plans/windivert-bench.md` on a new branch `feat/windivert-bench` off `main`."*

---

## Guardrails (Must Preserve)

1. **Protected paths — never edit:** `tests/unit/test_contracts_frozen.py`, `bench/results/*`, `docs/manual/STEPS.md`, `progress/*`, `AGENTS.md`, `docs/spec/*`, `docs/adr/0001-*`, `.opencode/*`, and untracked `docs/Danh mục topics & Reqs.docx` / `docs/group project/`.
2. **Sans-I/O rule:** `src/quiclite/wire/` and `src/quiclite/core/` must never import `socket`, `asyncio`, `time`, or `random` (`tools/check_imports.py` enforces this).
3. **Approved dependency exception (`AGENTS.md` Rule 7):** The user explicitly approved adding a Windows-only optional extra `bench-win = ["pydivert; sys_platform == 'win32'"]` in `pyproject.toml`. `pydivert` must be lazy-imported inside `bench/windivert.py` so Linux, macOS, and CI never require it.
4. **No loosened or skipped tests.**
5. **Preserve existing Linux `netem`, `--loopback`, and `--sim` behavior untouched.**

---

## Settled Design Decisions (Do Not Re-Ask)

1. **Binding:** Optional Windows-only extra `bench-win = ["pydivert; sys_platform == 'win32'"]` in `pyproject.toml` (lazy-imported).
2. **Integration scope:** Full integration across `bench/run.py` (`--windivert` + auto-selected for real mode on Windows), `scripts/dev.py bench`, and Web GUI Tab 5 (`tools/gui/engines/benchmarks.py` + `tools/gui/static/app.js`).
3. **Link emulation fidelity:** Full `tools/netem/setup_ns.sh` parity:
   - Symmetric `RTT/2` propagation delay (`c2s` and `s2c`)
   - Symmetric seeded random loss (`loss_percent%` each way)
   - Bottleneck serialization rate (`link_mbit` Mbit/s) + 100-packet tail-drop queue on `c2s` egress only (matching `qa` in `setup_ns.sh`)
   - H1 timed single-packet non-SYN TCP drop (`drop_at_s`, replacing Linux `iptables`)
4. **Output directory & metadata:** Default Windows WinDivert output is `bench/results-win/` (distinct from Linux `bench/results/`), registered in `BenchmarkManager.allowed_roots()`. Keep `"mode": "real"` in `meta.json` so `bench/plot.py` works untouched, and add `"backend": "windivert"` (vs `"netem"` / `"loopback"` / `"sim"`).
5. **H5 `tcp_congestion` on Windows:** Windows does not support Linux's per-socket `TCP_CONGESTION` (`setsockopt`). When `windivert=True`, collapse H5's `["reno", "cubic"]` to `["win-default"]` and record `"tcp_congestion_note"` in `meta.json` so we neither waste 2× runtime nor falsely label Windows CUBIC as `reno`.
6. **Branch:** Create `feat/windivert-bench` off `main` (leaving untracked docs untouched).

---

## Architecture

- **Port-scoped loopback filter:** Server binds `127.0.0.1:0` and writes its chosen port `P` to `<prefix>-server-ready.json`. `WinDivertShaper` opens **after** `server-ready.json` appears and **before** the client starts, using:
  ```
  loopback and (tcp.DstPort == P or tcp.SrcPort == P or udp.DstPort == P or udp.SrcPort == P)
  ```
  Zero unrelated Windows traffic is touched.
- **Direction mapping:** `packet.dst_port == P` → `c2s` (`qa` egress: H1 TCP drop, random loss, bottleneck rate + 100-pkt queue, `RTT/2` delay); `packet.src_port == P` → `s2c` (`qb` egress: random loss, `RTT/2` delay).
- **1 ms Windows timer precision:** Wrap `WinDivertShaper` lifetime in `ctypes.windll.winmm.timeBeginPeriod(1)` / `timeEndPeriod(1)` (Windows only), using a min-heap (`heapq`) release thread with a short sub-millisecond spin-wait.
- **Cross-platform testability:** Decouple `LinkShaperEngine` (pure Python, injectable `now: float` and seeded `random.Random(seed)`) from `WinDivertShaper` (`pydivert` I/O), so all shaping rules are unit-tested on Linux.

---

## Step-by-Step Implementation Plan

### 1. Branch & Packaging
- Run `git checkout -b feat/windivert-bench` from `main` (do not stage untracked `docs/Danh mục topics & Reqs.docx` or `docs/group project/`).
- **`pyproject.toml`:** Add under `[project.optional-dependencies]`:
  ```toml
  bench-win = ["pydivert; sys_platform == 'win32'"]
  ```

### 2. New Module: `bench/windivert.py`
Implement:
- `is_windows_admin() -> bool`: `bool(ctypes.windll.shell32.IsUserAnAdmin())` on `os.name == "nt"`, else `False`.
- `windivert_available() -> bool`: `os.name == "nt"` and `importlib.util.find_spec("pydivert") is not None`.
- `build_filter(port: int) -> str`: exact loopback TCP+UDP filter expression for `port`.
- `LinkShaperConfig` (frozen dataclass): `rtt_ms`, `loss_percent`, `rate_mbit`, `seed`, `queue_limit=100`, `tcp_drop_at_s: float | None = None`, `tcp_drop_stream: int = 0`.
- `LinkShaperEngine`:
  - `decide(direction: Literal["c2s", "s2c"], size_bytes: int, now: float, *, is_tcp: bool = False, is_tcp_syn: bool = False) -> float | None`:
    - Lazily anchor `start_time = now` on first packet (or explicit `set_start_time(t)` when client launches).
    - **`c2s`**:
      1. H1 single-packet TCP drop: if `tcp_drop_at_s is not None` and not already dropped and `is_tcp` and `not is_tcp_syn` and `now - start_time >= tcp_drop_at_s` → record `dropped_at_s`, return `None`.
      2. Seeded random loss (`rng.random() < loss_rate`) → return `None`.
      3. Bottleneck rate + 100-packet tail-drop queue: prune expired `depart_time <= now` from a deque of in-flight/queued packet departure times; if `len(queue) >= queue_limit` → return `None`; else `depart = max(now, next_free) + (size_bytes * 8) / rate_bps`, `next_free = depart`, append `depart` to `queue`, return `depart + rtt_ms / 2000.0`.
    - **`s2c`**:
      1. Seeded random loss (`rng.random() < loss_rate`) → return `None`.
      2. Return `now + rtt_ms / 2000.0`.
  - `drop_summary(filter_expr: str) -> dict[str, Any]`: returns `{"method": "windivert", "applied": bool, "rule": filter_expr, "dropped_at_s": float | None, "drop_stream": int}`.
  - `stats() -> dict[str, int]`: counters for `forwarded`, `dropped_loss`, `dropped_queue`, `dropped_h1`.
- `WinDivertShaper`:
  - Context manager / `start()` + `stop()` controlling `pydivert.WinDivert(filter_expr)`.
  - Lazy-imports `pydivert` with clear error (`pip install -e ".[bench,bench-win]"`).
  - Enables `timeBeginPeriod(1)` on `start()`, restores `timeEndPeriod(1)` in `stop()`.
  - Capture thread (`w.recv()`) → `engine.decide(...)` → pushes `(release_at, seq, packet)` to `heapq` protected by `threading.Condition`.
  - Release thread pops ready packets, waits/spins to `release_at`, calls `w.send(packet)`.
  - `stop()` closes the handle and joins both threads cleanly without hanging.

### 3. `bench/env.py`
- Add `windivert: bool = False` to `RunConfig`.
- Update `client_ip`, `server_ip`, `bind_port`, and `build_child_command` to use `127.0.0.1` / ephemeral port `0` / direct child execution when `self.loopback or self.windivert`.
- Update `meta_header(cfg)` to include `"platform": platform.system()` and `"backend"` (`"windivert"` / `"loopback"` / `"netem"`).

### 4. `bench/run.py`
- Add `--windivert` CLI flag.
- In `main()`:
  - Refuse `--windivert` on non-Windows with a clear message.
  - On `os.name == "nt"` when neither `--sim` nor `--loopback` is passed, default `windivert=True`.
  - Validate `is_windows_admin()` and `windivert_available()` upfront when `windivert=True`.
- Update `cells_of(scenario, *, windivert: bool = False)` to collapse `tcp_congestion` to `["win-default"]` when `windivert=True` and `scenario.get("tcp_congestion")` is set.
- Update `_child_args` to pass `--windivert` to children when `cfg.windivert` is True.
- Update `_real_run`:
  - After `wait_for_file(out / f"{prefix}-server-ready.json", 60.0)`, when `cfg.windivert`:
    - Read `server_port` from `server-ready.json`.
    - Start `WinDivertShaper` with scenario/cell parameters (enabling `tcp_drop_at_s` when `adapter.uses_iptables_drop and "drop_at_s" in scenario`).
    - Spawn client, anchor shaper start time, stop shaper in `finally`, and pass `shaper.drop_summary()` to `adapter.collect_result(...)` when applicable.
- Update `run_scenario`:
  - Record `"backend"` (`"sim"` / `"windivert"` / `"loopback"` / `"netem"`) in `meta.json`.
  - If `cfg.windivert` and `scenario.get("tcp_congestion")`, record `"tcp_congestion_note"` in `meta.json`.
  - Skip Linux `setup_namespaces` / `teardown_namespaces` when `cfg.windivert`.
  - Write `windivert_setup.txt` in `out` documenting the emulation parameters used.

### 5. `scripts/dev.py`
- In `target_bench(args)`:
  - On `sys.platform == "win32"`, default `out` to `ROOT / "bench" / "results-win"` (overridable by `--out`), run `bench/run.py --all --windivert --out <out>` then `bench/plot.py --results <out> --out <out>`.
  - Keep Linux (`netem`) and macOS (error pointing to `bench-sim`) unchanged.

### 6. Web GUI Tab 5 (`tools/gui/engines/benchmarks.py` & `tools/gui/static/app.js`)
- `tools/gui/engines/benchmarks.py`:
  - Add `DEFAULT_WIN_RESULTS_DIR = REPO_ROOT / "bench" / "results-win"` and include it in `allowed_roots()`.
  - Update `overview()` to return:
    - `has_root`: `is_windows_admin()` on Windows, `os.geteuid() == 0` on POSIX.
    - `real_backend`: `"windivert"` on Windows, `"netem"` on Linux, `"unsupported"` otherwise.
    - `windivert_available`: `windivert_available()`.
    - `default_real_out`: `str(DEFAULT_WIN_RESULTS_DIR if os.name == "nt" else DEFAULT_RESULTS_DIR)`.
  - Update `start_run()` and `start_plot()` to use `DEFAULT_WIN_RESULTS_DIR` and pass `--windivert` on Windows when `sim=False`.
- `tools/gui/static/app.js`:
  - Update `<option value="real">` text in `#bench-mode-select` inside `renderBenchmarks(data)` to `"Real WinDivert (Admin)"` when `data.real_backend === "windivert"` and `"Real netem (root)"` when `"netem"`.

### 7. Documentation
- Update `README.md` and `bench/README.md` Windows sections with `pip install -e ".[bench,bench-win]"`, Admin PowerShell usage, `bench/results-win/`, and the H5 `win-default` CC note (keeping WSL2 `netem` documented too).

### 8. Unit Tests (`tests/unit/test_windivert_shaper.py`)
Add cross-platform tests verifying:
- `build_filter(4433)` expression
- `LinkShaperEngine` symmetric `RTT/2` delay (`c2s` and `s2c`)
- Seeded random loss determinism & rate
- Bottleneck serialization rate pacing and 100-packet tail-drop queue on `c2s` (and unthrottled `s2c`)
- H1 single-packet TCP drop (ignores SYN, ignores packets before `drop_at_s`, drops exactly one established non-SYN packet at/after `drop_at_s`, populates `drop_summary()`)
- `cells_of(h5, windivert=True)` collapsing to `["win-default"]`
- `bench/run.py --windivert` refusal on non-Windows
- `BenchmarkManager.overview()` reporting `real_backend` and allowing `bench/results-win`

---

## Verification Plan

### Automated (Linux / CI)
```bash
python scripts/dev.py check
pytest tests/unit/test_windivert_shaper.py tests/e2e/test_bench_runner_loopback.py tests/e2e/test_gui_demo.py -v
```
Must pass `ruff`, `mypy`, `tools/check_imports.py`, and full `pytest` with exit code 0.

### Manual Smoke Test (Windows 11, Administrator PowerShell)
```powershell
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,bench,demo,bench-win]"

# Fast H4 check (~5 s): verify backend=="windivert", QUIC-lite ~1 RTT (100-120 ms), TCP ~2 RTT (200-240 ms)
python bench/run.py --scenario h4 --windivert --runs 3 --out bench/results-win

# H1 single-drop check + plot
python bench/run.py --scenario h1 --windivert --runs 2 --out bench/results-win
python bench/plot.py --results bench/results-win --out bench/results-win

# GUI Tab 5 check: confirm "Real WinDivert (Admin)" label and bench/results-win plots visible
python scripts/dev.py gui
```
