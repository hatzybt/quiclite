# Chapter 0: Project Overview, Objectives, and Team Organization

> **Owner:** All Roles (Team Overview & Architecture Coordination)
> **Assignment mapping:** Feeds **Chương 1 (Tổng quan bài toán, mục tiêu & phân công nhóm)** (Phần chung, ~2–3 pages).
> **Primary sources:** `docs/spec/00-original-plan.md`, `docs/spec/01-wire-format.md`, `docs/spec/02-contracts.md`, `docs/spec/05-gates.md`, ADRs `0001`–`0013`, `progress/gates/G1.md`–`G6.md`.

---

## 1. Problem Statement: Why TCP Stalls Multiplexed Workloads

Modern network applications—web browsers, RPC microservices, real-time dashboards, and media transports—exchange many independent logical messages concurrently between the same client and server. Running those streams over classic **TCP + TLS 1.3** runs into two structural bottlenecks imposed by TCP's kernel abstraction:

1. **Transport-layer Head-of-Line (HoL) blocking:** TCP exposes a single contiguous byte stream `[0, N)` per connection. When an application multiplexes $N$ independent logical streams onto one TCP socket (as HTTP/2 does), the transport layer has no visibility into stream boundaries. If a single TCP segment carrying bytes for stream `0` is lost in the network, the receiving kernel must hold every subsequent in-flight segment—even segments containing complete messages for streams `1 .. N-1`—in its receive buffer until the missing sequence range is retransmitted and arrives one RTT later. Opening $N$ parallel TCP connections works around HoL blocking, but multiplies handshake cost, memory footprint, and congestion-control state across connections.
2. **Layered 2-RTT cold-start latency:** Because TCP and TLS are separate layers, establishing an encrypted channel requires a TCP 3-way handshake (`SYN` → `SYN-ACK` → `ACK`, 1 RTT) followed sequentially by a TLS 1.3 key exchange (`ClientHello` → `ServerHello/Finished`, 1 RTT) before the first encrypted application byte can be transmitted.

**QUIC over UDP (RFC 9000 / 9001 / 9002)** eliminates both bottlenecks by moving reliability, stream multiplexing, congestion control, and cryptographic key agreement into a single user-space protocol on top of UDP:
- **Independent per-stream delivery:** Packet numbers (`pn`) identify transmissions strictly monotonically and are decoupled from stream byte offsets `(stream_id, offset)`. Dropping a packet for stream `0` pauses only stream `0`; all other streams reassemble and deliver immediately.
- **Integrated 1-RTT handshake:** Ephemeral key exchange rides inside the first UDP flight (`CRYPTO` frames), cutting cold-start connection setup by a full round trip.
- **Explicit Connection IDs:** An 8-byte `cid` in every header demultiplexes connections on one UDP server socket independently of source IP/port changes.

---

## 2. Project Objectives & Engineering Scope

The goal of this 8-week project is to design, implement from scratch in Python, rigorously verify, and experimentally evaluate **QUIC-lite**—a focused, specification-driven subset of QUIC over UDP that retains every mechanism needed to prove stream-level HoL elimination, 1-RTT encrypted setup, and RFC 9002 loss recovery and congestion control.

### 2.1 Core Objectives

| Objective | Concrete Deliverable | Verification Target |
| --- | --- | --- |
| **1. Custom reliable UDP wire protocol** | RFC 9000 varints, fixed 17-byte header, 6 frame types (`PADDING`, `PING`, `ACK`, `CRYPTO`, `STREAM`/`STREAM+FIN`, `CONNECTION_CLOSE`), 1,200-byte MTU cap | 10,000+ Hypothesis fuzz cases (`R1`), zero crashes on malformed input |
| **2. Multi-stream multiplexing & flow control** | Independent bidirectional streams (`0, 4, 8, ...` client; `1, 5, 9, ...` server), loss-first + round-robin scheduler, per-stream/connection highest-offset receive windows, concurrent stream cap | Zero HoL stalls across streams (`H1`), deadlock-free reassembly (`ADR 0011`) |
| **3. Loss recovery & NewReno congestion control** | Strictly monotonic packet numbers, RFC 9002 RTT estimator, packet-threshold ($k=3$) + time-threshold ($9/8\text{ RTT}$) loss detection, exponential-backoff PTO probes, NewReno `cwnd` | Classic NewReno sawtooth (`C1`–`C4`, `c3_cwnd.png`), 1,000-seed soak at up to 20 % loss |
| **4. 1-RTT encryption & peer authentication** | Ephemeral X25519 + HKDF-SHA256 + AES-128-GCM with header AAD, replay protection, optional Ed25519 server key pinning (`ADR 0007`), `asyncio` UDP I/O | Eavesdropping/tamper/replay tests (`E1`–`E4`), live MITM attack & pinned defense (`E5`) |
| **5. Side-by-side TCP evaluation & live demos** | Deterministic virtual-clock simulator, Linux `netem`/`veth` benchmark harness comparing QUIC-lite vs. `tcp_single` and `tcp_parallel` (TLS 1.3), trace-driven plots, 5-tab Web GUI & Rich TUI | Reproducible `bench/results/` logs + PNG exhibits (`H1`–`H5`, Gate `G6`) |

### 2.2 Deliberate Scope Boundaries

To keep the 8-week codebase auditable and bug-free without hiding protocol fundamentals, several full-RFC-9000 features are intentionally left out and documented explicitly across Chapters 1–5:
- Single monotonic packet-number space (`0 .. 2^62 - 1`) and fixed 17-byte plaintext header authenticated as AEAD AAD (no 3-space recovery split, no packet coalescing, no RFC 9001 header protection).
- Static startup receive windows (`Config.stream_recv_window`, `Config.conn_recv_window`) rather than dynamic `MAX_DATA` / `MAX_STREAM_DATA` / `RESET_STREAM` frames.
- Classic unpaced NewReno congestion control (no CUBIC, BBR, or packet pacing) and no 0-RTT early data or connection migration.

---

## 3. Five-Member Team Role Split & Ownership

Each of the five team members owns a non-overlapping module tree, reviews one neighbor's code, and authors the corresponding technical chapter of the report:

| Role | Subsystem & Owned Paths (Post-ADR 0013) | Core Responsibilities | Reviewer | Report Contribution |
| --- | --- | --- | :---: | --- |
| **Member A** *(Tech Lead)* | `src/quiclite/wire/` (`varint.py`, `header.py`, `frames.py`, `errors.py`), `src/quiclite/core/connection.py`, `src/quiclite/core/ack_tracker.py`, `src/quiclite/core/interfaces.py`, `docs/spec/` | Wire codecs, `Connection` send/receive pipelines, ACK range tracking, connection lifecycle & idle timeout (`ADR 0012`), contract freeze, integration & weekly gates | C | **Chương 2** & **Chương 3 (A)** (`01-wire-format.md`) |
| **Member B** *(Streams)* | `src/quiclite/core/streams/manager.py` (`StreamManager`, `_SendState`, `_RecvState`) | Per-stream send buffering & prefix compaction, out-of-order reassembly, loss-first + round-robin scheduling, PTO tail probes (`ADR 0010`), receive windows & stream cap (`ADR 0011`) | A | **Chương 3 (B)** (`02-streams.md`) |
| **Member C** *(Recovery & CC)* | `src/quiclite/core/recovery/loss.py` (`Recovery`) | Sent-packet table, RFC 9002 RTT estimator, packet/time-threshold loss detection, spurious-loss tracking, PTO exponential backoff, NewReno congestion control (`ADR 0008`) | B | **Chương 3 (C)** (`03-recovery-congestion.md`) |
| **Member D** *(Crypto & I/O)* | `src/quiclite/core/crypto/` (`keys.py`, `aead.py`, `handshake.py`), `src/quiclite/io/api.py` (`QuicConnection`, `QuicServer`, `connect`, `serve`) | X25519 key exchange, HKDF-SHA256 directional key schedule, AES-128-GCM sealing/opening, Ed25519 pinning (`ADR 0007`), `asyncio` UDP sockets & CID demultiplexing | E | **Chương 3 (D)** (`04-crypto-handshake.md`) |
| **Member E** *(Sim, Bench & Demo)* | `tools/sim/`, `tools/soak.py`, `tools/lossy_proxy.py`, `tools/tcp_baseline/`, `bench/`, `tools/gui/`, `tools/apps/`, `tests/sim/`, `tests/e2e/` | Deterministic virtual-clock simulator, 1,000-seed soak & C4 invariants, TLS/TCP baselines, Linux `netem` benchmark runner & trace-driven plots, Web GUI, TUI & MITM demos | D | **Chương 3 (E)** (`04b-sim-bench-demo.md`), **Chương 4–5** (`05-results.md`) |

---

## 4. Contract-First Sans-I/O Engineering Workflow

Four engineering rules kept five parallel workstreams coherent across all 8 weeks:

1. **Strict Sans-I/O separation (`tools/check_imports.py`):** `src/quiclite/wire/` and `src/quiclite/core/` are statically forbidden from importing `socket`, `asyncio`, `time`, or `random`. Current time arrives only via `now: float` and randomness arrives only via an injected `Rng`. Consequently, the exact same `Connection` state machine executes both inside the deterministic virtual-clock simulator (`tools/sim/`) and over real Linux `asyncio` UDP sockets (`src/quiclite/io/api.py`).
2. **Frozen cross-module contracts (`docs/spec/02-contracts.md`):** Public classes, methods, data types, and qlog schemas were frozen at the end of Week 1 (Gate `G1`, verified automatically by `tests/unit/test_contracts_frozen.py`). Role A's `Connection` routes acked/lost frames between Role C (`Recovery`) and Role B (`StreamManager`), so Roles B, C, and D never depend on each other directly.
3. **Architecture Decision Records (`docs/adr/0001`–`0013`):** Every protocol clarification or cross-module refinement is recorded in an ADR—covering timer semantics (`0002`), PTO tail probes (`0003`, `0010`), C4 send-gate invariants & true NewReno halving (`0004`, `0005`, `0008`), datagram bounds & post-handshake `CRYPTO` rules (`0006`), Ed25519 pinning (`0007`), 62-bit packet numbers (`0009`), highest-offset receive windows & stream caps (`0011`), RFC 9000 idle-timeout reset rules (`0012`), and the final architecture-deepening pass (`0013`).
4. **Six progressive quality gates (`docs/spec/05-gates.md`):**
   - `G1`: Contracts frozen & static checks (`ruff`, `mypy`, `check_imports.py`) green.
   - `G2`: Wire codecs + unencrypted loopback/simulated multi-stream transfer passing.
   - `G3`: Loss recovery + NewReno congestion control passing `R1`–`R8` and `C1`–`C4`.
   - `G4`: Full 1-RTT X25519 + AES-128-GCM encryption + Ed25519 pinning passing `E1`–`E5`.
   - `G5`: Zero-failure 1,000-seed randomized soak (`tools/soak.py --seeds 1000`).
   - `G6`: Full real-`netem` benchmark campaign (`bench/results/`), trace-driven figures, and rehearsed live demos.

---

## 5. Report Assembly Map (Final 20–30 Page Submission)

All chapters in `docs/report/` map directly into the five-chapter PDF submission structure without duplicating facts:

| Final Report Chapter | Target Length | Source File(s) in `docs/report/` | Owner(s) |
| --- | :---: | --- | :---: |
| **Chương 1: Tổng quan & Phân công** *(Problem, Objectives, Team Split, Sans-I/O Workflow)* | ~2–3 pages | `00-overview-and-roles.md` | All (Shared) |
| **Chương 2: Kiến trúc tổng thể & Đặc tả gói tin** *(Sans-I/O Layers, Wire Format, Worked Bytes)* | ~4–5 pages | `01-wire-format.md` (§§1–4, §6) | Role A |
| **Chương 3: Chi tiết cài đặt các phân hệ** *(5 member sections)* | ~10–14 pages | • Member A: `01-wire-format.md` (§5) + `profile-notes-A.md`<br>• Member B: `02-streams.md` + `profile-notes-B.md`<br>• Member C: `03-recovery-congestion.md` + `congestion-evidence.md`<br>• Member D: `04-crypto-handshake.md` + `throughput-ceiling-e2e.md`<br>• Member E: `04b-sim-bench-demo.md` | A, B, C, D, E |
| **Chương 4: Thực nghiệm & Đánh giá** *(Testbed, Verification Pyramid, H1–H5 & C3 Analysis)* | ~5–6 pages | `05-results.md` (§§1–6) + `bench/results/*.png` | Role E (All) |
| **Chương 5: Kết luận & Hướng phát triển** *(Achievements, Limitations, Future Work)* | ~2 pages | `05-results.md` (§7) | All (Shared) |
