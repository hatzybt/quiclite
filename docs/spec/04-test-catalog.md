# Test catalog (R, E, C, H tests)

<!-- Sliced from the original plan. Test IDs are used in task files and gates. -->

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

