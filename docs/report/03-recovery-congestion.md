# Chapter 3: Loss Recovery and Congestion Control (RFC 9002 NewReno)

> **Owner:** Role C (Loss Recovery & Congestion Control) — Task `C-W7-01`
> **Assignment mapping:** Feeds **Chương 3 — Member C (Chi tiết cài đặt phân hệ phục hồi mất gói và kiểm soát tắc nghẽn)**.
> **Primary sources:** `docs/spec/03-algorithms.md` §§6–7, `src/quiclite/core/recovery/loss.py`, ADRs `0002`, `0003`, `0004`, `0005`, `0008`, `0010`, `0013`, `docs/report/congestion-evidence.md`.

---

## 1. Packet-Level Recovery Decoupled from Streams

In TCP, retransmitting a lost segment reuses the same sequence numbers, creating two classic problems:
1. **Retransmission ambiguity:** When an ACK arrives, the sender cannot tell whether it acknowledges the original transmission or the retransmission (Karn's algorithm must discard RTT samples).
2. **Stream coupling:** A single missing segment blocks delivery of all higher sequence numbers in the receive buffer.

QUIC-lite eliminates both problems by separating **packet numbers** from **stream offsets**:
- Every outgoing packet receives a strictly increasing packet number (`pn = 0, 1, 2, ...`, never reused).
- `Recovery` (`src/quiclite/core/recovery/loss.py`, folding the sent-packet table, RTT estimator, and NewReno state per ADR 0013) records each ack-eliciting packet `(pn, time_sent, size, frames)` and keeps `bytes_in_flight` in lockstep with its `_sent` map. ACK-only packets are never tracked.
- When `pn = 7` is declared lost, QUIC-lite does **not** resend packet `7`. Instead, it hands packet `7`'s `STREAM` frames back to `StreamManager.on_frames_lost()`, which re-queues only the unacknowledged byte ranges into new frames transmitted inside a fresh packet (e.g. `pn = 14`).
- Therefore every ACK unambiguously identifies the exact transmission time `time_sent` of `ack.largest`, giving clean RTT samples even under heavy loss, and independent streams continue delivering without waiting for packet `7`.

---

## 2. RTT Estimation (in `src/quiclite/core/recovery/loss.py`)

`Recovery` implements RFC 9002 §5.3 RTT estimation directly. Before any sample arrives, `smoothed_rtt = K_INITIAL_RTT = 0.333 s` and `rttvar = K_INITIAL_RTT / 2 = 0.1665 s`.

When an ACK newly acknowledges `ack.largest`, the sender computes `latest_rtt = now - pkt.time_sent` and updates:

1. **First sample:**
   $$\text{min\_rtt} = \text{smoothed\_rtt} = \text{latest\_rtt}, \qquad \text{rttvar} = \frac{\text{latest\_rtt}}{2}$$
2. **Subsequent samples** (clamping peer `ack_delay = min(ack.delay_us / 10^6, max_ack_delay)` where `max_ack_delay = 0.025 s`):
   $$\text{adjusted} = \begin{cases} \text{latest\_rtt} - \text{ack\_delay} & \text{if } \text{latest\_rtt} \ge \text{min\_rtt} + \text{ack\_delay} \\ \text{latest\_rtt} & \text{otherwise} \end{cases}$$
   $$\text{rttvar} \leftarrow \frac{3}{4}\,\text{rttvar} + \frac{1}{4}\,|\text{smoothed\_rtt} - \text{adjusted}|, \qquad \text{smoothed\_rtt} \leftarrow \frac{7}{8}\,\text{smoothed\_rtt} + \frac{1}{8}\,\text{adjusted}$$

Subtracting `ack_delay` only when `latest_rtt >= min_rtt + ack_delay` prevents an overestimated peer delay from underestimating the true path RTT.

---

## 3. Hybrid Loss Detection and Probe Timeout (`src/quiclite/core/recovery/loss.py`)

### 3.1 Packet-Threshold and Time-Threshold Detection

On every ACK that advances `largest_acked` (or when `loss_time` fires), `Recovery.detect_lost(now)` inspects stored in-flight packets with `pn <= largest_acked` using two RFC 9002 §6.1 triggers:

- **Packet threshold (`K_PACKET_THRESHOLD = 3`):** Packet `pn` is declared lost immediately if $\text{largest\_acked} - \text{pn} \ge 3$ (equivalent to TCP's 3 duplicate ACKs, without ambiguity).
- **Time threshold (`K_TIME_THRESHOLD = 9/8`):** Computes
  $$\text{loss\_delay} = \max\!\left(\frac{9}{8}\,\max(\text{smoothed\_rtt},\,\text{latest\_rtt}),\; K_{\text{GRANULARITY}}\right)$$
  with $K_{\text{GRANULARITY}} = 0.001\text{ s}$. Packet `pn` is declared lost if $\text{now} - \text{time\_sent} \ge \text{loss\_delay}$; otherwise `loss_time` is armed at the earliest `time_sent + loss_delay`.

**Spurious loss accounting:** `Recovery` retains the last 10,000 declared-lost packet numbers; if a delayed or reordered packet is later acknowledged, `spurious_losses` is incremented and synced to `Connection.stats["spurious_losses"]` (verified by test R8 under reordering deeper than 3 packets).

### 3.2 Probe Timeout (PTO) and Tail Loss

Threshold detection only fires when a *newer* packet is acknowledged. If the **last** packet of a flight (tail packet, handshake packet, or `FIN`) is lost, no newer ACK will ever arrive. That is why QUIC-lite arms a **Probe Timeout (PTO)** whenever `loss_time` is not set and ack-eliciting packets remain in flight:

$$\text{pto\_interval} = \text{smoothed\_rtt} + \max(4 \times \text{rttvar},\; K_{\text{GRANULARITY}}) + \text{max\_ack\_delay}$$
$$\text{pto\_deadline} = \text{last\_ack\_eliciting\_time} + \text{pto\_interval} \times 2^{\min(\text{pto\_count},\; 6)}$$

When PTO expires (`on_timeout(now)`):
1. `Recovery` does **not** immediately declare in-flight packets lost (avoiding false cwnd cuts on transient jitter). Instead it increments `pto_count` (doubling the next backoff up to $2^6 = 64\times$) and arms probes so its read-only `probe_needed` property returns `True`.
2. `Connection` emits **two probe packets** (bypassing `cwnd` per RFC 9002 §6.2.4 and ADR 0004) and calls `Recovery.consume_probe()` for each (ADR 0013): unacked `CRYPTO` before handshake completion, else new stream data, else the budget-trimmed oldest unacked stream range (ADRs 0003, 0006, 0010), else `PING`.
3. Receiving any ACK for an ack-eliciting packet resets `pto_count = 0`. Under a permanent blackhole, ADR 0012 (`AUD-06`) ensures repeated PTO probes do not extend `idle_deadline`, so both endpoints close cleanly with `ERR_IDLE_TIMEOUT` (test R7).

```text
  Packet sent (pn) ──► SentPacketTable (+bytes_in_flight)
         │
         ├──► ACK arrives ──► update RTT, remove acked (-bytes_in_flight),
         │                    reset pto_count=0, grow cwnd (NewReno)
         │                    └──► detect_lost: (largest-pn >= 3) OR (age >= 9/8*RTT)
         │                              └──► remove lost, halve cwnd (1x/epoch), re-queue frames
         │
         └──► Timer fires ──► loss_time? ──► detect_lost(now)
                          └──► PTO?      ──► pto_count += 1, emit 2 probes (bypass cwnd)
```

---

## 4. NewReno Congestion Control (in `src/quiclite/core/recovery/loss.py`)

QUIC-lite implements RFC 9002 §7 NewReno with fixed constants `MAX_DATAGRAM = 1200 B`, `initial_cwnd = 10 * 1200 = 12,000 B`, `min_cwnd = 2 * 1200 = 2,400 B`, and `ssthresh = inf`:

1. **Send gate:** Non-probe packets may be sent only while `bytes_in_flight + size <= cwnd` (`can_send(size)`).
2. **Slow start (`cwnd < ssthresh`):** Each newly acknowledged packet of `size` bytes (sent outside a recovery epoch) adds `cwnd += size`, roughly doubling `cwnd` every RTT (verified in test C1).
3. **Congestion avoidance (`cwnd >= ssthresh`):** Each acknowledged packet adds `cwnd += 1200 * size // cwnd` (additive increase of ~1 datagram per RTT).
4. **Multiplicative decrease (once per recovery epoch):** When one or more packets are declared lost with `largest_lost_sent = max(p.time_sent)`:
   - If `recovery_start_time is None` or `largest_lost_sent > recovery_start_time`: set `recovery_start_time = now`, `ssthresh = max(cwnd // 2, 2400)`, and `cwnd = ssthresh`.
   - Additional losses from the same flight (`time_sent <= recovery_start_time`) do **not** halve `cwnd` a second time, and ACKs for packets sent before `recovery_start_time` do not grow `cwnd` (verified in test C2).

---

## 5. Engineering Case Study: Resolving the C4 Clamp vs. Sawtooth Conflict (ADR 0008)

During Week 4–6 integration, an instructive bug emerged between the C4 simulator invariant (`bytes_in_flight <= cwnd + 1200` asserted on every step) and NewReno halving:

- **Before ADR 0008 (2026-12-11 run):** `Recovery.detect_lost()` contained a clamp `cwnd = max(cwnd, bytes_in_flight - 1200)` so an immediate 50% halving wouldn't trip the per-step C4 assertion while packets were still in flight. As documented in `docs/report/congestion-evidence.md`, this clamp **suppressed NewReno halving** (every "drop" was only 3–4 packets, ~3.5%, leaving the queue permanently full with no visible sawtooth and an artificially propped-up 13.01 Mbit/s goodput).
- **After ADR 0008 (2026-12-22 run):** Following ADRs 0004, 0005, and 0008, C4 was moved to the **send gate** (where RFC 9002 defines it: non-probe sends never push `bytes_in_flight` past `cwnd`, while allowing `bytes_in_flight > cwnd` temporarily right after a loss cut until in-flight packets drain), and the clamp was removed from `detect_lost()`.

### Verified C3 Sawtooth Evidence (`bench/results/first_run/c3_cwnd.png`)

On the real `netem` bottleneck (`20 Mbit/s`, `limit 100`, `50 ms RTT`, `1 %` loss each way, 4 MiB transfer):

![QUIC-lite C3 NewReno sawtooth](../../bench/results/first_run/c3_cwnd.png)

| Metric | Pre-ADR-0008 (clamped) | Post-ADR-0008 (true NewReno) |
| --- | ---: | ---: |
| `cwnd` reductions observed | 19 (3.5 % notches) | **28 (49.3 %–50.0 % exact cuts)** |
| `packet_lost` qlog events | 0 | **32** |
| Slow-start peak `cwnd` | 118,800 B | 81,706 B |
| Sawtooth clearly visible | No | **Yes** |
| Measured QUIC-lite goodput | 13.01 Mbit/s | **2.331 Mbit/s** |
| Theoretical Mathis NewReno bound | — | **2.34 Mbit/s** (0.4 % agreement) |

Because `2.331 Mbit/s` matches the Mathis equation $\frac{1.22 \times 1200 \times 8}{0.050 \times \sqrt{0.01}} \approx 2.34\text{ Mbit/s}$ to within 0.4 %, this simultaneously validates our NewReno implementation and explains why classic unpaced NewReno trails Linux kernel CUBIC (`16.89 Mbit/s`) on random-loss paths.

---

## 6. Known Limitations

- **No packet pacing:** `Connection.datagrams_to_send()` emits up to 20 back-to-back packets whenever `cwnd` opens, which can create micro-bursts against shallow `netem` queues.
- **Classic NewReno only (no CUBIC or BBR):** Under 1–5 % random loss at 50–100 ms RTT, NewReno's $\propto 1/\sqrt{p}$ ceiling limits bulk throughput far below CUBIC, which directly impacts high-rate multi-stream scenarios (analyzed in Chapter 5).
- **No persistent congestion collapse (RFC 9002 §7.6.2) or ECN:** Prolonged loss relies on PTO exponential backoff + idle timeout rather than resetting `cwnd` to `min_cwnd` after a persistent-congestion duration.
