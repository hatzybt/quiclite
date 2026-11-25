<!-- AUTO-CONVERTED from QUIC-lite_over_UDP_8-Week_Project_Plan.docx. Code blocks lost their fences in conversion.
     This is the ORIGINAL plan, kept for context. Where it conflicts with docs/spec/01..03, those files win
     (they pin details the plan left open - see docs/adr/0001-kit-pinned-details.md). -->

# QUIC-lite over UDP: 8-Week Project Plan

Nov 23, 2026 · @Trung Nguyen

## Scope and design decisions

We keep all five requirements but cut anything that does not help prove that one lost packet no longer stalls other streams. The decisions below are what we change or pin down from the brief; each one removes a class of bugs we cannot afford in 8 weeks.

| Area | Decision | Why |
| --- | --- | --- |
| Crypto primitives | Use the cryptography package: X25519, HKDF-SHA256, AES-128-GCM. Nonce = static IV XOR packet number; the packet header is the AEAD associated data. | No hand-rolled crypto. Monotonic packet numbers guarantee a unique nonce. |
| Handshake | Own 1-RTT design, not TLS 1.3. Client and server exchange ephemeral X25519 public keys in CRYPTO frames; keys come from HKDF over the shared secret and both public keys. Stretch: server signs its key with Ed25519 and the client pins the public key. | Unauthenticated DH is open to a man-in-the-middle. Say so in the report instead of hiding it. |
| Packet numbers | One packet number space for the whole connection, fixed 8-byte encoding, no header protection. | Avoids RFC 9002 per-space loss state and truncated-number decoding. |
| Header | 1 flags byte (handshake or 1-RTT), 8-byte Connection ID, 8-byte packet number. Handshake packets are plaintext; every packet after key install is AEAD-sealed. | Fixed 17-byte header keeps the codec trivial. |
| Frames | STREAM, ACK, CRYPTO, CONNECTION_CLOSE, plus PING and PADDING. | PING is needed for PTO probes; PADDING for the first datagram. |
| Loss recovery | RFC 9002 section 6: kPacketThreshold = 3, time threshold 9/8 RTT, PTO with exponential backoff. Retransmit frames, not packets: a lost STREAM range is re-queued into a new packet with a new packet number. | This is the mechanism that decouples streams. |
| Congestion control | NewReno: initial cwnd 10 x 1200 bytes, slow start, one reduction per recovery period. Pacing is a stretch goal. | Matches the brief; pacing is optional polish. |
| Flow control | Fixed per-stream and per-connection receive caps. MAX_DATA and MAX_STREAM_DATA frames are stretch. | Without any cap a slow reader grows buffers without bound. |
| Datagram size | 1200 bytes, no path MTU discovery. | Safe default, same as QUIC. |
| Performance ceiling | Pure Python plus per-packet AEAD will likely cap at tens of Mbit/s. Measure it in week 1 and run all benchmarks below that rate. | The emulated link must be the bottleneck, not the interpreter. |
| TCP baseline | One TLS-over-TCP connection carrying N length-prefixed streams (HoL victim), plus N parallel TLS connections (HoL-free reference). | Plain TCP vs QUIC-lite is unfair: no encryption cost, no multiplexing. |
| Network emulation | Seeded Python UDP proxy for protocol tests (any OS). tc netem for the final TCP comparison, because netem is the only way to impose real loss on TCP. | Run netem in Docker with NET_ADMIN or in network namespaces on a Linux VM. Verify it works on every laptop in week 1. |

## Repository and architecture

One rule prevents most merge conflicts and most race bugs: core/ and wire/ are pure state machines. They never import socket, asyncio, time or random; the current time is passed into every call and randomness is injected. Each directory has exactly one owner.

quiclite/
  pyproject.toml  Makefile  CODEOWNERS
  docs/
    spec/              wire format and module contracts (source of truth)
    adr/               one short file per decision or contract change
  src/quiclite/
    wire/              A   varint.py  header.py  frames.py  errors.py
    core/                  Sans-I/O only
      interfaces.py    A   Protocols and event types, frozen end of week 1
      connection.py    A
      streams/         B   send_stream.py  recv_stream.py  manager.py
      recovery/        C   rtt.py  sent_packets.py  loss.py  newreno.py
      crypto/          D   keys.py  aead.py  handshake.py
    io/                D   endpoint.py  api.py  clock.py
  tools/               E   lossy_proxy.py  netem/  apps/  tcp_baseline/
  tests/                   unit/ (each owner)  sim/ (E)  e2e/ (E)
  bench/               E   scenarios/  run.py  plot.py  results/

On day 1, A pushes a stub for every file so all imports resolve and each owner starts from a green build. A new top-level directory needs an ADR.

layered architecture · Sans-I/O core with two shells

The simulator and the asyncio shell drive Connection the same way, by passing in datagrams and the current time. That is why every test replays exactly from its seed.

## Roles, ownership and contracts

Five owners, one directory tree each, and interfaces frozen at the end of week 1. That is what lets everyone code in parallel without touching each other's files.

| Member | Owns | Responsibilities | Reviewer |
| --- | --- | --- | --- |
| A: Tech lead, wire and connection core | wire/, core/connection.py, core/interfaces.py | Packet and frame codecs, packet assembly and parsing, ACK generation, connection lifecycle (close, idle timeout, silent drop on auth failure), integration of all modules, weekly gate | C |
| B: Streams | core/streams/ | Send buffers, per-stream reassembler (offset to ordered bytes, FIN), stream manager, round-robin scheduler, retransmit queue, receive caps | A |
| C: Recovery and congestion | core/recovery/ | Sent-packet tracking, RTT estimation, ACK processing, packet and time threshold loss detection, PTO, NewReno | B |
| D: Crypto, handshake and I/O | core/crypto/, io/ | X25519 and HKDF key schedule, AEAD seal and open, handshake over CRYPTO frames, asyncio endpoint, Connection ID demux, public async API (connect, accept, streams) | E |
| E: Simulation, tests and benchmarks | tests/, tools/, bench/, CI | Deterministic simulator, lossy UDP proxy, netem environment, TCP baselines, benchmark runner, plots, demo and the final presentation story | D |

**Contracts.** Signatures are frozen at the end of week 1; a change needs a short ADR in docs/adr/ and a heads-up to every caller. A routes acked and lost packets from C to B, so B and C never import each other.

# wire/ (A): pure functions, no state
encode_varint(n) -> bytes;  decode_varint(buf, pos) -> (value, new_pos)
encode_packet(header, payload) -> bytes          # payload = encoded frames, plain or sealed
encode_frame(frame) -> bytes;  decode_frames(buf) -> list[Frame]
# Frame = StreamFrame(stream_id, offset, data, fin) | AckFrame(largest, delay_us, ranges)
#       | CryptoFrame(offset, data) | CloseFrame(error_code, reason) | PingFrame | PaddingFrame

# core/streams (B)
StreamManager.write(stream_id, data, fin=False)
StreamManager.pop_frames(max_bytes) -> list[StreamFrame]     # retransmits first, then round-robin
StreamManager.on_stream_frame(frame)                         # buffers out-of-order data
StreamManager.read_ready() -> list[(stream_id, bytes, fin)]  # in-order bytes only
StreamManager.on_frames_acked(frames);  on_frames_lost(frames)

# core/recovery (C)
Recovery.on_packet_sent(pn, now, size, ack_eliciting, frames)
Recovery.on_ack_received(ack, now) -> AckResult(acked, lost)  # lists of SentPacket
Recovery.on_timeout(now) -> list[SentPacket]                  # lost packets; sets probe_needed on PTO
Recovery.next_timeout() -> float | None
Recovery.can_send(size) -> bool;  .bytes_in_flight;  .cwnd;  .ssthresh;  .smoothed_rtt

# core/crypto (D)
Handshake(is_client, rng).start() -> list[CryptoFrame]
Handshake.on_crypto(frame) -> list[CryptoFrame]               # empty when nothing to send
Handshake.keys -> PacketKeys | None                           # set once complete
PacketKeys.seal(header, pn, plaintext) -> bytes
PacketKeys.open(header, pn, ciphertext) -> bytes              # raises AuthError

# core/connection (A): the one Sans-I/O surface used by io/ and the simulator
Connection(is_client, config, rng, now)
.receive_datagram(data, now);  .datagrams_to_send(now) -> list[bytes]
.next_timeout() -> float | None;  .handle_timeout(now)
.next_event() -> Event | None      # HandshakeDone | StreamData(stream_id, data, fin) | Closed
.open_stream() -> int;  .send(stream_id, data, fin=False);  .close(code, reason)

**Working rules.**

- CODEOWNERS maps each directory to its owner; branch protection requires one review and green CI.

- Trunk-based: branches live at most 2 days, pull requests stay under about 400 lines, review within 24 hours.

- CI runs ruff, mypy --strict on core/ and wire/, pytest, and an import check that fails if anything under core/ or wire/ imports socket, asyncio, time or random.

- Two 15-minute syncs a week (Monday plan, Thursday blockers) and a Friday integration gate.

## Week-by-week roadmap

We integrate every Friday. Each gate has a pass test; a failed gate blocks new features until it passes. Debugging buffer sits in week 5 and week 7.

roadmap · 8 weeks, 7 gates, 2 buffer weeks

**Gate criteria**

- G1, end of week 1: contracts frozen; R1 passes; two Connection stubs exchange a PING in the simulator.

- G2: 1 stream, 1 MB, plaintext, 5 % loss, byte-exact in the simulator.

- G3: encrypted 4-stream transfer over real UDP at 0 % and 5 % loss through the proxy, byte-exact; E2 passes. If it slips, congestion control (separable) waits and week 4 goes to integration.

- G4: first benchmark run against TCP exists; C1, C2 and C4 pass.

- G5: 1,000-seed soak with zero failures; R1 to R8, E1 to E4 and C1 to C4 green in CI.

- G6: H1 timeline and H2 matrix regenerate from make bench.

- G7: feature freeze; demo runs from a clean clone; report drafted.

**Who does what each week**

| Week | A: wire and core | B: streams | C: recovery | D: crypto and I/O | E: sim and bench |
| --- | --- | --- | --- | --- | --- |
| 1: Foundations | Repo, CI, CODEOWNERS, stubs for every file; varint, header and frame codecs; freeze interfaces.py | SendStream, RecvStream with offset reassembly; property tests (R2) | RTT estimator, SentPacket map; design note for loss and PTO timers | X25519, HKDF and AES-GCM proof of concept with known-answer tests; asyncio UDP echo | Virtual-clock simulator with seeded link; confirm netem on every laptop; measure the Python throughput ceiling |
| 2: Reliable plaintext in simulator | Packet build and parse; ACK ranges; duplicate suppression; wire B and C into Connection | Multi-stream manager, FIN, round-robin pop_frames, re-queue on loss | ACK processing; packet and time threshold loss detection; PTO timer and probes | Handshake state machine over CRYPTO frames (plaintext for now); key schedule | Loss, delay, reorder and duplication in the simulator; qlog sink; R3 harness |
| 3: Walking skeleton on real UDP | Seal and open with header as AAD; install keys; drop on AuthError; CONNECTION_CLOSE and idle timeout | 4 concurrent streams, receive caps, interleaving tests | Lost frames routed to B; PTO backoff; bytes_in_flight accounting | Async API (connect, accept, streams); Connection ID demux | Seeded lossy UDP proxy; loopback end-to-end harness; E1 to E4 |
| 4: Congestion control and first benchmark | Gate sending on can_send; fix integration bugs from G3 | Replace byte concatenation with bytearray and memoryview; fairness test | NewReno: slow start, avoidance, one reduction per recovery epoch; C1, C2, C4 | Handshake loss (R6); close edge cases; profile the throughput ceiling | TCP baselines (single mux, parallel); netem namespace scripts; first H1 run and C3 plot |
| 5: Hardening and buffer | State-machine review: close during loss, packets after close, handshake retransmit | Overlapping retransmits, FIN reordering, zero-length FIN | Spurious loss, ACK loss, tail loss, PTO backoff cap (R4, R5, R8) | Blackhole (R7); asyncio timer drift; resource cleanup | 1,000-seed soak with invariants and watchdog; nightly CI soak; failure triage |
| 6: Benchmarks and HoL proof | Instrumentation fixes; remove hotspots found by profiling | Profile streams under load; optimize | C3 sawtooth evidence; tune parameters only with data | Stretch: Ed25519 pinning (E5) or flow-control frames; otherwise assist E | Run H1 to H5 matrix; plots; make bench |
| 7: Buffer and polish | Fix week 6 findings; wire-format spec chapter; clean-clone build | Streams chapter of the report; fix findings | Congestion chapter with plots; fix findings | Crypto chapter and threat model (known limitations) | Demo UI (8 bars x 2 transports); results chapter; recorded fallback |
| 8: Freeze and present | Code freeze Monday; tag release; clean-clone test | Slides and Q&A for streams | Slides and Q&A for loss recovery and congestion control | Slides and Q&A for crypto and handshake | Two full rehearsals; final plots; run the live demo |

## Testing and benchmark strategy

Test cheapest-first: most bugs should die in the deterministic simulator within seconds, and only the final TCP comparison needs real kernels and netem.

**Layers**

- Unit and property tests (pytest, hypothesis), written by each module owner.

- Simulator (owner E, weeks 1 to 2): two Connection objects joined by a virtual link with seeded loss, delay, reorder, duplication and a virtual clock. A thousand seeded runs finish in minutes and any failure replays from its seed. Because core/ has no threads and no wall clock, timer-ordering and ACK-versus-loss races are reproducible here.

- Real UDP through the lossy proxy on loopback, to test the asyncio timers and io/.

- Benchmarks: client and server in separate network namespaces on one Linux host (one clock, so latency is measurable), netem on both veth ends.

**Instrumentation.** Connection takes an optional qlog-style JSON-lines sink: packet sent, received and lost, cwnd, ssthresh, smoothed_rtt, and the time each stream's bytes were delivered. Every plot is generated from these logs, never from ad-hoc prints.

### Reliability

| ID | Scenario | Pass when |
| --- | --- | --- |
| R1 | Codec fuzz: random frames round-trip; random or truncated bytes | 10,000 hypothesis cases pass; bad input raises a defined error, never crashes |
| R2 | Reassembly with shuffled, duplicated, overlapping and gapped STREAM frames | Delivered bytes equal the original, in order, FIN seen once |
| R3 | Simulator bulk transfer: 4 streams x 1 MB; loss 0, 1, 5, 10, 20 %; 5 % reorder; 2 % duplication; 200 seeds each | 100 % byte-exact, no deadlock, done within 60 virtual seconds |
| R4 | Drop 30 % of ACK-only packets | Transfer completes; no stream stalls forever |
| R5 | Tail loss: drop the last data packet | PTO fires at smoothed_rtt + 4 x rttvar + max_ack_delay and doubles on repeats |
| R6 | Handshake loss: drop the first client datagram, then the server reply (separate runs) | Connects after one PTO; never hangs |
| R7 | Blackhole: 100 % loss for 5 s, then restore; separately, permanent loss | Recovers after restore; permanent loss ends in close or idle timeout with no busy loop |
| R8 | Duplicate packets and reordering deeper than 3 packets | No duplicate delivery; spurious retransmits counted and reported |

### Encryption integrity

| ID | Scenario | Pass when |
| --- | --- | --- |
| E1 | Send a marker string 1,000 times and capture every datagram | Zero plaintext hits after the handshake; handshake packets carry only public keys |
| E2 | Flip one bit in the header, ciphertext or tag of 1,000 packets | Each is dropped with AuthError, the connection stays up, data still arrives by retransmission |
| E3 | Replay captured packets | Delivered once; ACK state unchanged |
| E4 | Known-answer test with a fixed RNG; assert no (key, packet number) pair repeats over 100,000 packets | Both ends derive identical keys; no nonce reuse |
| E5 | Proxy swaps the server's public key | Unpinned: attack succeeds, demonstrate and document it. Pinned Ed25519 key (stretch): handshake fails |

### Congestion control

| ID | Scenario | Pass when |
| --- | --- | --- |
| C1 | Slow start: 10 Mbit/s, 50 ms RTT, no loss | cwnd roughly doubles each RTT until the first loss |
| C2 | One loss during congestion avoidance | ssthresh = cwnd / 2 and cwnd = ssthresh; several losses in one flight cause one reduction |
| C3 | 20 Mbit/s bottleneck with a bounded queue (netem rate plus limit), 60 s | Sawtooth visible; goodput at least 70 % of link rate |
| C4 | Invariant asserted on every simulator step | bytes_in_flight <= cwnd + 1 packet; cwnd >= 2 x 1200 bytes |
| C5 | Two QUIC-lite flows share the bottleneck (stretch) | Throughput ratio under 2:1 over 60 s |

### HoL blocking elimination (the proof)

The fair baseline is TLS-over-TCP, not plain TCP: one connection carrying 8 length-prefixed streams (the HoL victim), and 8 parallel TLS connections (the HoL-free reference). Latency for a message = time the sender writes it to time the receiver delivers it in order.

| ID | Scenario | Pass when |
| --- | --- | --- |
| H1 | Single-drop demo: 8 streams, each sends a 16 KB message every 10 ms for 5 s; at t = 2 s drop exactly one packet carrying stream 0 data; RTT 50 ms. QUIC-lite drop via proxy; TCP drop via iptables -m statistic --mode nth | QUIC-lite: streams 1 to 7 keep delivering, only stream 0 pauses until the retransmit. TCP: all 8 pause until the retransmit (expect at least 1 RTT, and about 200 ms or more if the retransmission timer fires) |
| H2 | Latency matrix: loss 0, 0.5, 1, 2, 5 % x RTT 20, 50, 100 ms x streams 1, 4, 8, 16; 200 messages per stream; 30 runs per cell; p50, p95, p99 | With 8 or more streams and loss of 1 % or more, QUIC-lite p99 is clearly below single-connection TCP; with 1 stream the two are comparable (control) |
| H3 | Same matrix against 8 parallel TLS connections | QUIC-lite p99 close to parallel TCP: HoL-free latency over one connection and one handshake |
| H4 | Time to first byte at RTT 100 ms | QUIC-lite about 1 RTT; TCP plus TLS 1.3 about 2 RTT |
| H5 | Bulk goodput: 50 MB at 20 Mbit/s, loss 0, 1, 2 %; TCP with reno (TCP_CONGESTION per socket) and with default CUBIC | Report honestly. Kernel TCP will likely win on raw throughput; our claim is latency isolation, not speed |

### Rules for credible numbers

- Link rate at most 20 Mbit/s so Python is never the bottleneck; check CPU use stays under 80 % per process.

- Fixed seeds, 30 runs per cell, discard a warm-up run, report median and p25 to p75.

- Pin client and server to different CPU cores; save kernel version, Python version and the exact tc commands next to each result.

- make bench regenerates every table and plot from the logs with one command.

### Presentation exhibits

- Per-stream delivery timeline around the drop (H1): TCP shows all streams flat, QUIC-lite shows one.

- p99 message latency against loss at 8 streams (H2, H3): three lines.

- cwnd, ssthresh and bytes in flight over time, showing the sawtooth (C3).

- Time to first byte (H4).

- Live demo: split terminal, 8 progress bars per transport, one keystroke injects the drop. Keep a recorded run and the pre-made plots as fallback.

## Risks, cut list and definition of done

The likeliest failure is modules that match on signatures but disagree on behavior, found too late. The simulator in week 1 and a walking skeleton by week 3 are the defense.

| Risk | Mitigation and fallback |
| --- | --- |
| Silent stalls: ACK, loss and PTO logic deadlocks under rare loss patterns | Invariant asserts in the simulator, a no-progress watchdog, 1,000-seed soak runs, qlog traces for every failure |
| netem unusable on some laptops | Decide in week 1: Docker with NET_ADMIN or one shared Linux box. Only E and one reviewer need it; everyone else tests with the proxy and simulator |
| Python too slow at benchmark rates | Measure in week 1, set the link rate below the ceiling, profile in weeks 5 to 7. Fallback: drop to 10 Mbit/s |
| Crypto misuse (nonce reuse, key mix-up) | Library primitives only, known-answer tests, nonce-uniqueness assertion, reviewer E |
| A member is unavailable (exams, illness) | Every module has a named reviewer who knows its interface; use the cut list below |
| TCP comparison challenged as unfair | TLS baseline, a parallel-connection baseline, and an honest throughput result (H5) |

**Cut list, first to go when behind.**

- Pacing, flow-control frames and test C5.

- Ed25519 key pinning (document the MITM limitation, keep E5 as a demonstrated attack).

- The 16-stream and 100 ms RTT cells of the latency matrix.

- The CUBIC variant in H5.

Never cut: multiple streams, AEAD, loss recovery, NewReno, and experiments H1 and H2.

**Definition of done**

- ☐ R1 to R8, E1 to E4 and C1 to C4 pass in CI on every push

- ☐ 1,000-seed simulator soak has zero failures

- ☐ Real-UDP encrypted transfer of 4 streams survives 5 % loss, byte-exact

- ☐ H1 timeline and H2 matrix regenerate from one make bench

- ☐ Demo rehearsed twice, with a recorded fallback

- ☐ Report covers wire format, design decisions and known limitations (unauthenticated DH, no pacing, no path MTU discovery, flow control if cut)
