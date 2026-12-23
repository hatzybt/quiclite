# QUIC-lite over UDP

A small, teachable QUIC-like transport protocol written in Python: a real
connection state machine (handshake, streams, loss recovery, congestion
control) running over UDP, built to demonstrate one idea — **when a packet is
lost, only the stream(s) in that packet pause; the other streams on the same
connection keep flowing.** TCP cannot do that: its single ordered byte stream
stalls every logical stream behind the missing bytes (head-of-line blocking).

Everything here is the evidence for that claim: a side-by-side live demo
(Web GUI and terminal), a simulator with a virtual clock, and benchmarks that
measure message latency for QUIC-lite vs. TLS-over-TCP under emulated loss,
RTT and rate limits.

## What is in the box

| Piece | Where | What it does |
| --- | --- | --- |
| Wire format | `src/quiclite/wire/` | Varints, packet header, frames (STREAM, ACK, CRYPTO, PING, PADDING, CONNECTION_CLOSE). Pure functions, no I/O. |
| Core protocol | `src/quiclite/core/` | Sans-I/O `Connection` state machine: 1-RTT handshake (X25519 + HKDF-SHA256, AES-128-GCM, optional Ed25519 pinning, ADR 0007), streams, RFC 9002-style loss recovery (packet/time thresholds, PTO with backoff, frames retransmitted not packets), NewReno congestion control. Never imports `socket`/`asyncio`/`time`/`random` — time and randomness are injected. |
| Async UDP I/O | `src/quiclite/io/` | The `asyncio` API (`serve`/`connect`) that drives a `Connection` over real UDP sockets. |
| Simulator | `tools/sim/` | Deterministic virtual-clock links (delay, rate, loss, reorder, duplication) so protocol behaviour can be rehearsed without a network. |
| Web GUI demo | `tools/gui/` | Five-tab presentation UI (`tools/gui/engines/` + stdlib HTTP/SSE server): HoL-blocking demo, congestion telemetry, MITM-vs-pinning demo, interactive playground, benchmark explorer. Stdlib only, no extra deps. |
| Terminal demo | `tools/apps/demo.py` | Rich TUI: 8 streams on one TCP connection next to 8 streams on one QUIC-lite connection; press `d` to drop one packet and watch only stream 0 pause. |
| Benchmarks | `bench/` | Scenarios h1–h5 (`bench/scenarios/*.json`): the same cells run through the simulator or through real Linux **netem** namespaces; plots are always drawn from the logged data. |
| Soak runner | `tools/soak.py` | Seeded randomized transfers checking byte-exact delivery, the C4 congestion invariants and a deadlock watchdog. |
| Agent kit | `scripts/agentkit.py`, `docs/` | The 8-week task system this repo was built with (115 tasks, specs, ADRs, student manual, journals). See [Working on the code](#working-on-the-code). |

## Requirements

- Python **3.10 or newer** (`cryptography>=42` is the only runtime dependency;
  dev/bench/demo extras add `pytest`, `ruff`, `mypy`, `hypothesis`,
  `matplotlib`, `rich`).
- Linux, macOS or Windows (see [Platform notes](#platform-notes)).
- Optional, Linux only: root + `tc`/`ip` (`netem`) for the *real* benchmark
  measurements. Everything else runs unprivileged.

## Quick start

From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
python scripts/dev.py setup      # = pip install -e ".[dev,bench,demo]"
# equivalent on Linux/macOS: make setup
```

Then pick one:

```bash
python scripts/dev.py check      # lint + types + import rules + full test suite
python scripts/dev.py gui        # Web GUI demo  -> http://127.0.0.1:8765
python scripts/dev.py demo --sim --tui   # terminal demo (d = drop a packet, q = quit)
python scripts/dev.py bench-sim  # simulator benchmarks + plots (no root, ~1 min)
python scripts/dev.py soak --seeds 1000  # seeded stress run
```

`scripts/dev.py` is the Makefile as plain Python, so the same commands work
where there is no `make` (native Windows). On Linux/macOS every target also
exists as `make <target>` — both entry points call the same code.

### The demos in more detail

- **Web GUI** — `python -m tools.gui` (or `make gui`). Opens the browser at
  http://127.0.0.1:8765 with the HoL-blocking demo already running. Options:
  `--port 9000`, `--no-open`, `--no-autostart`. `tools/apps/demo.py` with no
  flags also launches this GUI; add `--sim` for rehearsal mode.
- **Terminal demo** — `python tools/apps/demo.py --sim --tui --duration 60`
  (defaults: 8 streams, 100 ms RTT, 20 Mbit/s simulated link). Shares
  `HolDemoEngine` with the Web GUI. Keys: `d` injects one drop on both
  transports, `q` quits. `--sim` uses the virtual clock (no root, no netem);
  without it QUIC-lite still uses the simulator link in this UI — the honest
  numbers come from `bench`.

### Benchmarks

```bash
python scripts/dev.py bench-sim                 # fast dry run, results in the temp dir
sudo python bench/run.py --scenario h1 --out bench/results/h1   # real netem measurement
sudo make bench                                 # all scenarios + plots (Linux, root)
```

Simulator results go to the platform temp directory (`/tmp/quiclite-bench-sim`
on Linux, `%TEMP%\quiclite-bench-sim` on Windows) on purpose, so a dry run can
never be mistaken for a measurement. Real runs need two Linux network
namespaces with `tc netem`; see `bench/README.md` and
`docs/manual/00-environment.md`.

### Tests and checks

```bash
python scripts/dev.py check     # ruff + mypy + Sans-I/O import rule + pytest
pytest tests/unit/wire -q       # just one part of the suite
```

## Platform notes

- **Linux** — everything works, including real netem benchmarks (with root).
- **macOS** — everything except the netem benchmarks (no `tc`/namespaces).
  Use `bench-sim` there.
- **Windows (native)** — the library, tests, GUI, terminal demo, simulator
  benchmarks and soak all run natively: create the venv, `pip install -e
  ".[dev,bench,demo]"`, then use `python scripts/dev.py <target>` or the
  `python -m …` commands directly (there is no `make`). For real link-emulated
  benchmarks on Windows 11, install the optional WinDivert extra and run from an
  **Administrator** PowerShell: `pip install -e ".[bench,bench-win]"`, then
  `python bench/run.py --scenario h1 --windivert --out bench/results-win` (or
  `python scripts/dev.py bench`, which defaults to `bench/results-win/`). On
  Windows, H5 collapses `tcp_congestion` to `["win-default"]` because Windows
  does not expose Linux's per-socket `TCP_CONGESTION`.
- **Windows via WSL2** — if you want Linux `netem` namespaces on a Windows machine,
  install Ubuntu under WSL2 (`wsl --install -d Ubuntu`) and follow the Linux
  instructions inside it; `http://127.0.0.1:8765` is reachable from your
  Windows browser. Note that WSL2's kernel must have the `sch_netem` module
  (`sudo modprobe sch_netem`); otherwise use a Linux VM.

## Working on the code

This repository doubled as an 8-week student project run by AI agents under
written rules (`AGENTS.md`). The durable record is in the repo:

- `docs/spec/` — the pinned specs (wire format, contracts, algorithms, test
  catalog, gates). **Specs are law**; code that disagrees with them is wrong.
- `docs/adr/` — decision records (crypto choices, loss/PTO timers, C4
  invariant, Ed25519 pinning, stream caps, …).
- `docs/manual/` — the student manual; `STEPS.md` is the reproduce-by-hand
  log of every finished task.
- `progress/` — task journals, gate evidence, blockers.
- `python scripts/agentkit.py next A` — which task is next for role A
  (then B/C/D/E). Readers who just want to run the program can ignore this.

One rule shapes the whole codebase: `src/quiclite/wire/` and
`src/quiclite/core/` are pure Sans-I/O state machines — no sockets, no
`asyncio`, no clocks, no RNG. All I/O and time live in `src/quiclite/io/` and
`tools/`, which is why the same `Connection` can run over real UDP, the
simulator, or a test harness unchanged.

## Further reading

- `docs/report/` — findings (throughput ceiling, congestion evidence,
  profile notes).
- `bench/README.md` — how measurements are taken and why they are credible.
- `docs/agent/05-glossary.md` — terms (HoL blocking, PTO, cwnd, qlog, …).
