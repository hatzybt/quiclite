# AUD-12 - Post-Week-8 structural & cleanup tech debt (monolithic GUI/bench files, private attribute access, minor leaks)

- **ID:** AUD-12
- **Severity:** S4 (structural debt — do NOT refactor before the Week 8 demo; schedule after freeze)
- **Owner role:** E (tools/bench), A (`connection.py`)
- **Location:** `tools/gui/engines.py` (1,879 lines), `bench/run.py` (806 lines), `tools/gui/server.py` (482 lines), `src/quiclite/core/connection.py:212`
- **Spec reference:** `docs/agent/03-coding-rules.md` (*"Small functions (aim for under 40 lines). One job per function. ... No global mutable state."*), `docs/spec/02-contracts.md` (`RecoveryLike`)

## Problem

Static analysis confirms `src/quiclite/` has **0 functions over 40 lines**, 0 missing public docstrings, 0 `print()` calls, and clean `make check`. Outside `src/` (and one small boundary leak inside `connection.py`), structural debt has accumulated:

1. **Monolithic GUI modules (`tools/gui/engines.py` 1,879 lines; `tools/gui/server.py` 482 lines):**
   - `tools/gui/engines.py` combines 5 independent engines in one file with 10 functions > 40 lines (up to 98 lines) and minor cleanup flaws:
     - `HolDemoEngine._advance_quic()` (`line 571`) clears `server_events` but never clears `self._sim.client_events` (small per-run memory leak).
     - `HolDemoEngine.inject_drop()` (`line 471`) calls blocking `subprocess.run()` directly inside the asyncio event loop.
     - `PlaygroundEngine._pn_frames` (`line 1277`) is an unbounded `dict` that never evicts old entries on long sessions.
     - `PlaygroundEngine._start_udp()` (`lines 1425-1434`) leaks `accept_task`, `_udp_proxy`, and `_udp_server` if `await connect(proxy_addr)` raises.
   - `tools/gui/server.py` has a 171-line `_route()` function and returns HTTP 500 instead of 400 on malformed `Content-Length` headers (`line 180`).
2. **Oversized benchmark runner (`bench/run.py` 806 lines):** 6 functions > 40 lines (`_sim_run` 106, `run_scenario` 84, `_real_run` 77, `main` 62, `_child_client_quiclite` 47, `_child_server_quiclite` 46) and mutable module-level globals (`LOOPBACK`, `CLIENT_IP`, `SERVER_IP`, `TRANSFER_TIMEOUT` mutated in `main()` and tests).
3. **Private attribute coupling across module boundary (`src/quiclite/core/connection.py:212`):** `Connection._handle_frame` reads `self.recovery._largest_sent_pn`, which is a private attribute not declared on `RecoveryLike` in `src/quiclite/core/interfaces.py`. Any test double implementing only `RecoveryLike` will raise `AttributeError` upon receiving an `AckFrame`.
4. **Minor wire edge cases (non-blocking):** `encode_frame(PaddingFrame(0))` returns `b""` which decodes to `[]` (not `[PaddingFrame(0)]`), and `encode_varint(True)` returns `b"\x01"` because `bool` subclasses `int` (whereas `aead._nonce` and `streams._is_valid_stream_id` reject `bool`).

## Evidence

Recorded via `python scripts/agentkit.py run --` in `progress/journal/A-W7-80.md` (`static_scan.py` + `probe_fuzz_codecs.py`):

```bash
wc -l tools/gui/engines.py bench/run.py tools/gui/server.py
grep -n '_largest_sent_pn' src/quiclite/core/connection.py src/quiclite/core/interfaces.py
```

Real recorded output:

```text
tools/gui/engines.py: 1879 lines (10 functions > 40 lines; max 98 lines)
bench/run.py: 806 lines (6 functions > 40 lines; max 106 lines)
tools/gui/server.py: 482 lines (_route: 171 lines)
src/: Functions > 40 lines (0), Prints in src: [], Missing public docstrings in src: []
EDGE PaddingFrame(0): encode=b'', size=0, decode=[]
EDGE encode_varint(True)=b'\x01'
```

## Suggested fix (ready-to-paste task block — post-Week-8)

```text
### E-W8-90 - Split tools/gui/engines.py and clean up minor GUI/bench structural debt (AUD-12)
Depends on: A-W8-01
Files: tools/gui/engines.py, tools/gui/server.py, bench/run.py
Read: progress/audit/AUD-12.md, docs/agent/03-coding-rules.md
Steps:
1. Split `tools/gui/engines.py` into one module per engine (`hol.py`, `congestion.py`, `mitm.py`, `playground.py`, `benchmarks.py`) re-exported from `tools/gui/engines.py`.
2. Fix the four minor GUI hygiene items: clear `self._sim.client_events` in `HolDemoEngine._advance_quic`, run `--drop-cmd` with `asyncio.create_subprocess_exec`, bound `PlaygroundEngine._pn_frames`, and wrap `PlaygroundEngine._start_udp()` in `try/except` cleanup.
3. Replace module-level mutable globals in `bench/run.py` with a `RunOptions` dataclass passed into `_real_run` / `_child_command`.
Done when: `python scripts/agentkit.py run -- make check` exits 0.
```
