# Chapter 4b: Deterministic Simulator, Soak Harness, Benchmark Pipeline, and Interactive Demos

> **Owner:** Role E (Simulation, Test Harness, Benchmarks & Demo)
> **Assignment mapping:** Feeds **Chương 3 — Member E (Chi tiết cài đặt phân hệ mô phỏng, kiểm thử, benchmark & demo)** (~2–3 pages).
> **Primary sources:** `tools/sim/`, `tools/soak.py`, `tools/lossy_proxy.py`, `tools/tcp_baseline/single_mux.py`, `tools/schedule.py`, `bench/drop_hook.py`, `bench/env.py`, `bench/transports.py`, `bench/run.py`, `bench/plot.py`, `tools/gui/`, `tools/apps/demo.py`, `tools/apps/mitm_demo.py`, ADRs `0004`, `0005`, `0013`.

---

## 1. Deterministic Virtual-Clock Simulator (`tools/sim/`)

Because `src/quiclite/core/` is strictly Sans-I/O (time arrives as `now: float` and randomness arrives via `rng`), Role E built a lightweight deterministic event simulator that drives the exact production `Connection` class without sockets, threads, or wall-clock sleeps. Any failure on any machine replays bit-for-bit from a single integer seed.

```text
  Connection (client) ──► SimLink (link_cs) ──► Connection (server)
         ▲              [filters, loss, rate,            │
         │               jitter, reorder, dup]           │
         │                                               ▼
         └─────────────── SimLink (link_sc) ◄────────────┘
                                │
                    Scheduler (min-heap virtual clock)
                    Simulation.run_until() + invariants + watchdog
```

### 1.1 Virtual Clock (`tools/sim/clock.py`)

`Scheduler` maintains a binary min-heap (`heapq`) of `(time, seq, callback)` tuples. The monotonic sequence counter `seq` breaks ties deterministically in FIFO order, and `at(time, callback)` rejects timestamps earlier than `self.now` so causality violations fail immediately.

### 1.2 Programmable Virtual Link (`tools/sim/link.py`)

`SimLink.send(data, now)` passes each datagram through a deterministic impairment pipeline:
1. **Composable filters (`self.filters`):** Arbitrary `Callable[[bytes, float], bytes | None]` hooks can inspect, rewrite, or drop (`return None`) datagrams—used by `DropHook`, bit-flip/replay security tests (`E1`–`E3`), MITM key capture, and the Web GUI packet inspector.
2. **Random packet loss (`loss`):** Independent Bernoulli drop drawn from the link's private seeded `random.Random`.
3. **FIFO rate limiter & queue cap (`rate_bps`, `queue_limit`):** When `rate_bps` is set, packets enter a bounded FIFO queue (`dropped_by_queue` counts tail drops if `len(_queue) >= queue_limit`) and serialize sequentially at `service_time = len(data) * 8 / rate_bps`.
4. **Delay, jitter, reorder, and duplication (`_schedule_arrival`):** Schedules `deliver(data)` at `now + delay`, adding optional `uniform(0, jitter)`, optional reordering (`+ 3 * delay` with probability `reorder`), and optional duplication (a second copy at `arrival + delay / 2` with probability `dup`).

### 1.3 Unified N-Hop Runner & Scenario Builder (`tools/sim/runner.py`, `tools/sim/scenario.py`)

Per ADR 0013, `Simulation` unifies 2-hop client/server tests and arbitrary N-hop topologies (such as the 4-hop MITM chain) behind one runner:
- **`Simulation.from_hops(hops, scheduler)`:** Drives any sequence of `(endpoint, out_link)` pairs against a shared `Scheduler`.
- **Single-packet pacing (`pace=True`) & 1 ns timer epsilon (`DEFAULT_TIMER_EPSILON = 1e-9`):** Releases at most one datagram per endpoint per virtual-clock step (preventing unrealistic zero-time bursts from masking retransmission behavior) and nudges timer deadlines forward by `1e-9 s` to eliminate 1-ULP floating-point re-arms.
- **Bounded event draining & step advance:** `drain_events(index)`, `drain_client_events()`, and `drain_server_events()` pop buffered `Event` objects on each step so long transfers run in constant memory (`AUD-12`), while `advance_to(target_t)` lets interactive exhibits step virtual time smoothly.
- **Per-instance watchdog & invariants:** Every step evaluates `self.invariants` and counts consecutive zero-time advances against `self.watchdog_limit`, raising `RuntimeError("busy loop")` immediately if a protocol bug spins at a fixed timestamp.
- **`make_pair(seed, ...)` (`scenario.py`):** Derives four isolated RNG streams (`seed * 8 + {1, 2, 3, 4}` for client, server, `link_cs`, `link_sc`), supports optional `wrap_client`/`wrap_server` observers, and powers `run_transfer()`, soak tests, simulator benchmarks, and GUI engines alike.

---

## 2. Randomized Soak Harness & Targeted Packet Manipulation

### 2.1 1,000-Seed Soak Runner (`tools/soak.py`)

Unit tests check known edge cases; `tools/soak.py` hunts for unknown state-machine interactions across random combinations of loss, reordering, duplication, and stream counts:
- **Deterministic scenario derivation (`params_for(seed)`):** Seeds `random.Random(seed ^ 0x5EA5EED)` to choose `loss ∈ {0, 1, 5, 10, 20} %`, `reorder ∈ [0, 5] %`, `dup ∈ [0, 2] %`, `streams ∈ [1, 4]`, and `nbytes ∈ [10 KB, 1 MB]` per stream.
- **Per-step `Watched` wrapper & `C4Checker` invariant (ADRs 0004, 0005, 0006):** Wraps both endpoints around `datagrams_to_send(now)` to verify at the exact **send gate** that:
  1. Every emitted datagram obeys `len(d) <= Config.max_datagram_size` (1,200 bytes).
  2. `cwnd >= MIN_CWND` (`2,400 B`) at all times.
  3. Non-handshake batches never add more `bytes_in_flight` than `max(0, cwnd - in_flight_before)` plus at most `2 * 1200 B` when `recovery.probe_needed` is true.
- **Backoff-aware deadlock watchdog:** Computes `quiet_budget(recovery)` scaled by `2 ** min(pto_count, 6)` (floor `60 s`) so legitimate 20 % loss PTO backoffs complete while genuine deadlocks fail fast with a one-command `--seed X` reproducer.
- **Byte-exact check:** Verifies every stream's reassembled payload matches the original random bytes bit-for-bit (`0 failures out of 1000`, Gate `G5`).

### 2.2 Targeted Single-Packet Drop & Loopback Proxy

- **`DropHook` (`bench/drop_hook.py`):** Because `ONE_RTT` payloads are AES-128-GCM encrypted, a network filter cannot inspect `stream_id` inside ciphertext. `DropHook` solves this cleanly without keys by combining two tiny halves:
  1. A qlog sink (`on_qlog` / `sink(...)`) that listens to sender `packet_sent` events and records `pn -> stream_ids`.
  2. A link filter (`filter(datagram, now)`) that reads the unencrypted 17-byte header via `decode_packet()` and drops the first outgoing datagram at or after `drop_at_s` whose `pn` carried `drop_stream`—recording `dropped_pn` and `dropped_at`.
  The exact same `DropHook` operates identically inside `tools/sim/`, real UDP benchmarks (`_DropTransport`), and the live HoL demo.
- **`LossyProxy` (`tools/lossy_proxy.py`):** An `asyncio` loopback UDP proxy supporting seeded `loss`, `delay`, `filter`, `(direction, time, bytes)` packet capture, and an `on_datagram` observer callback. It enables real-socket loss/tamper tests (`tests/e2e/`) and the Web GUI's live UDP Playground mode without root privileges.

---

## 3. Reproducible Benchmark Pipeline & Fair TCP Baselines

To evaluate QUIC-lite fairly against kernel TCP on real Linux links (and keep every reported figure verifiable from raw logs), Role E structured the measurement stack around three clean seams:

### 3.1 Fair TLS-over-TCP Baselines (`tools/tcp_baseline/single_mux.py`, `tools/schedule.py`)

Comparing encrypted QUIC-lite against plain TCP would be unfair. `single_mux.py` implements an encrypted **TLS 1.3 over TCP** echo baseline with a compact 8-byte message header (`!II`: `stream_id`, `length`) and echoed 8-byte server arrival timestamps (`!d` from the shared host `perf_counter()` clock):
- **`TcpMuxClient` & `TcpServer`:** Hide wire framing, ephemeral self-signed certificate generation/cleanup (`tempfile.mkdtemp` deleted on `close()` or startup error), Linux `TCP_CONGESTION` selection (`reno` vs. `cubic` for H5), and Python 3.10-safe `close_stream_writer()`.
- **Two comparison modes via `run_client(..., parallel=...)`:**
  - `parallel=False` (`tcp_single`): all logical streams share one TLS/TCP connection (**HoL victim**).
  - `parallel=True` (`tcp_parallel`): each stream opens its own TLS/TCP connection (**HoL-free reference**).
- Both QUIC-lite and TCP clients share `tools/schedule.py:iter_tick_schedule()` so message cadences and `include_handshake` TTFB timestamps (H4) are identical across transports.

### 3.2 Netem Environment & `TransportAdapter` Seam (`bench/env.py`, `bench/transports.py`, `bench/run.py`)

- **Immutable `RunConfig` & Linux namespaces (`bench/env.py`):** Replaces mutable globals with a frozen `RunConfig` (`loopback`, `transfer_timeout`, `port`, `client_core`, `server_core`). For real measurements, `setup_namespaces()` runs `tools/netem/setup_ns.sh` to create isolated `qa` (`10.99.0.1`) and `qb` (`10.99.0.2`) network namespaces over a `veth` pair, pins client/server processes to separate CPU cores via `taskset`, and saves exact `tc` commands and git/kernel metadata (`meta_header()`).
- **Single-packet TCP drop (`timed_iptables_drop`):** In H1, a background thread waits `drop_at_s`, inserts an `iptables` rule matching `! --syn -m statistic --mode nth --every 100000 --packet 0 -j DROP` in `qa`'s `OUTPUT` chain, polls the packet hit counter, records `dropped_at_s`, and removes the rule immediately after 1 dropped segment.
- **Uniform `TransportAdapter` seam (`bench/transports.py`):** `QuicLiteAdapter` (wrapping `client.transport` in `_DropTransport` with `DropHook` + `QlogFile`) and `TcpBaselineAdapter(parallel=False|True)` both implement `run_server`, `run_client`, and `collect_result`. `bench/run.py` orchestrates all scenarios (`bench/scenarios/h1.json`–`h5.json`) uniformly across three modes: `--sim` (no-root virtual-clock dry run), `--loopback` (real sockets on `127.0.0.1`), and real `netem` namespaces—discarding run 0 as warm-up (`bench/stats.py:discard_warmup`) and writing `runs/*.jsonl`, `*.qlog`, and `meta.json`.

### 3.3 Trace-Driven Plotting (`bench/plot.py`)

`bench/plot.py` obeys Gate `G6`'s **"Rules for credible numbers"**: zero numbers are hardcoded in plotting scripts. Every point on `h1_timeline.png`, `h2_p99.png`, `h4_ttfb.png`, and `c3_cwnd.png` (using shared `plot_cwnd_qlog`) is parsed directly from `meta.json`, `runs/*.jsonl`, and `*.qlog` files on disk, gracefully skipping plots whose logs are absent (e.g. during `--sim` runs without TCP cells).

---

## 4. Interactive Exhibits & Presentation Tooling (`tools/gui/`, `tools/apps/`)

To make QUIC-lite's protocol behavior observable live during the presentation (with zero third-party web frameworks), Role E built a **stdlib-only `asyncio` HTTP + Server-Sent Events (SSE)** web application (`tools/gui/server.py`) backed by five modular engines in `tools/gui/engines/`, plus a Rich terminal UI sharing the same HoL engine:

| Exhibit / Tool | Module | What It Runs & Demonstrates |
| --- | --- | --- |
| **Tab 1 — HoL Blocking Demo** | `tools/gui/engines/hol.py` (`HolDemoEngine`) | Runs 8-stream `TcpMuxClient` (with userspace `_TcpStallProxy` or real `--drop-cmd` `iptables`) side-by-side against a real simulated `quiclite.Connection` + `DropHook`. Pressing `d` drops 1 packet on stream `0`: TCP stalls all 8 streams while QUIC-lite streams `1..7` keep delivering. |
| **Tab 2 — Congestion Control** | `tools/gui/engines/congestion.py` (`CongestionEngine`) | Streams live RFC 9002 NewReno `cwnd`, `ssthresh`, `bytes_in_flight`, and RTT metrics from a rate-limited `SimLink` transfer with adjustable bottleneck rate, RTT, and loss. |
| **Tab 3 — MITM Attack & Ed25519 Pinning** | `tools/gui/engines/mitm.py`, `tools/apps/mitm_demo.py` | Runs real simulated `Connection` instances across all three modes: (1) unpinned 4-hop MITM proxy decrypting plaintext (`run_mitm`), (2) Ed25519-pinned client rejecting a forged proxy `ServerHello` with `0` leaked bytes (`run_pinned_mitm`), and (3) authenticated direct transfer (`run_pinned_direct`). |
| **Tab 4 — Protocol Playground** | `tools/gui/engines/playground.py` (`PlaygroundEngine`) | Interactive multi-stream sender with live wire-header hex & qlog inspector, switching cleanly via `_PlaygroundTransport` between `_SimPlaygroundAdapter` (virtual clock) and `_UdpPlaygroundAdapter` (real loopback UDP + `LossyProxy`). |
| **Tab 5 — Benchmarks & Plots** | `tools/gui/engines/benchmarks.py` (`BenchmarkManager`) | Browses saved `bench/results/` summaries/PNGs and launches `--sim` benchmark jobs live from the browser. |
| **Rich Terminal UI (`--tui`)** | `tools/apps/demo.py` | Thin optional-`rich` terminal view over the exact same `HolDemoEngine` (with `d`/`q` single-keypress handling on POSIX `termios` and Windows `msvcrt`, plus plain-text fallback when stdout is not a TTY). |
