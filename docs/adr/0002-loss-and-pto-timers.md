# ADR 0002: loss and pto timers

- Date: 2026-11-26
- Author: C (recovery owner)
- Status: accepted (design note; documents docs/spec/03-algorithms.md section 6, changes no contract)

## Context
`Recovery` owns two clocks that let us act without help from the peer: `loss_time` (when a packet becomes lost by the time threshold) and the PTO timer (when we stop waiting for an ACK and send probes). Week 2 code and the simulator tests need one shared picture of when these clocks are set, reset and fired. This note is drawn only from `docs/spec/03-algorithms.md` section 6 and the "Loss recovery" row of `docs/spec/00-original-plan.md`; where they disagree, the spec wins.

## Decision
This ADR changes no signature. It records how the existing `Recovery` methods in `src/quiclite/core/recovery/loss.py` behave: `on_packet_sent(pn, now, size, ack_eliciting, frames)`, `on_ack_received(ack, now) -> AckResult(acked, lost)`, `detect_lost(now)`, `next_timeout() -> float | None` and `on_timeout(now) -> list[SentPacket]`. Constants are those of spec section 1.

### 1. Text timeline: one packet, one ACK, `loss_time`, PTO and backoff

```
real time ------------------------------------------------------------------------------>

PHASE 1 - send one packet, get one ACK, no timer left
t0   send pn=7 (ack-eliciting, 1200 bytes).
     on_packet_sent: sent_packets[7] = (time_sent=t0, size=1200, frames);
     bytes_in_flight += 1200; last_ack_eliciting_time = t0;
     loss_time = None; pto_count = 0.
     next_timeout() = t0 + pto_interval * 2**min(pto_count, 6)
                    = t0 + (0.999 + max_ack_delay)          <- first PTO, x1
t1   ACK(largest=7, delay_us=d) arrives.
     latest_rtt = t1 - t0; first sample: min_rtt = smoothed_rtt = latest_rtt,
     rttvar = latest_rtt / 2.
     pn 7 is removed, bytes_in_flight = 0; detect_lost(t1) finds nothing waiting
     -> loss_time = None; pto_count = 0; next_timeout() = None.

PHASE 2 - a hole sets loss_time, then the loss timer fires
t2   send pn=8..12; pn=10 is lost.  t3: ACK(largest=12) arrives.
     detect_lost(t3): for pn=10, largest_acked(12) - 10 = 2 (< 3) and
     t3 - t10 < loss_delay, so pn=10 waits.
     loss_time = t10 + loss_delay, where
     loss_delay = max(9/8 * max(smoothed_rtt, latest_rtt), 0.001).
     pto_count = 0; next_timeout() returns loss_time (loss timer beats PTO).
t4   now >= loss_time. on_timeout(t4) sees loss_time <= now and calls
     detect_lost(t4): pn=10 becomes LOST, is removed, bytes_in_flight -= 1200;
     nothing is left waiting -> loss_time = None; pto_count stays 0.
     If instead an ACK with largest >= 13 had arrived, 13 - 10 = 3 and
     pn=10 would be LOST at once by the packet threshold.

PHASE 3 - tail loss: no ACK at all, PTO and exponential backoff
t5   send pn=13 (last data), no ACK ever comes.
     next_timeout() = last_ack_eliciting_time + pto_interval * 2**min(pto_count, 6)
                    = t5 + (0.999 + max_ack_delay)          (pto_count=0, x1)
t6   first PTO: on_timeout(t6) has no loss_time -> pto_count = 1,
     probe_needed = True; Connection sends TWO probe packets;
     each probe is ack-eliciting, so its send refreshes last_ack_eliciting_time.
     next PTO = (last probe send) + pto_interval * 2          (x2)
t7   second PTO, still no ACK -> pto_count = 2 -> x4.
t8   the wait keeps doubling while pto_count < 6.
t9   pto_count = 6 -> x64; later PTOs still increment pto_count, but
     2**min(pto_count, 6) stays 64, so the wait no longer grows.
t10  one ACK newly acknowledges a packet -> pto_count = 0, back to x1.
```

Numbers: at the start `smoothed_rtt = 0.333` s and `rttvar = 0.1665` s, so `pto_interval = 0.333 + max(4 * 0.1665, 0.001) + max_ack_delay = 0.999 + max_ack_delay` s. `max_ack_delay` comes from `Config`; it is left symbolic here.

### 2. Every state variable of `Recovery` (meaning and unit)

| Variable | Meaning | Unit / start value |
| --- | --- | --- |
| `latest_rtt` | `now - time_sent` from the ACK of `largest` | float seconds; unset before first sample |
| `min_rtt` | smallest `latest_rtt` seen; clamps `ack_delay` | float seconds; set by the first sample |
| `smoothed_rtt` | EWMA of adjusted RTT (`7/8` old + `1/8` adjusted); base of `loss_delay` and `pto_interval` | float seconds; starts `K_INITIAL_RTT = 0.333` |
| `rttvar` | EWMA of RTT variance (`3/4` old + `1/4` absolute deviation) | float seconds; starts `K_INITIAL_RTT / 2 = 0.1665` |
| `sent_packets` | map `pn -> SentPacket(time_sent, size, ack_eliciting, frames)` for unacked ack-eliciting packets | dictionary keyed by integer pn; empty |
| `bytes_in_flight` | sum of sizes in `sent_packets`; gates `can_send(size)` | integer bytes; 0 |
| `last_ack_eliciting_time` | `now` of the most recent ack-eliciting send; base of the PTO deadline | float seconds; set on first such send |
| `largest_acked` | largest packet number acknowledged so far; reference for both loss thresholds | integer packet number |
| `loss_time` | earliest time a waiting packet becomes lost by the time threshold; `None` means no loss timer is set | float seconds or `None`; starts `None` |
| `pto_count` | consecutive PTOs since the last ACK; exponent of the backoff | integer count; starts 0 |
| `probe_needed` | flag read by Connection to emit two probe packets | boolean; starts False |
| `lost_pns` | last at most 10,000 pns declared lost; used to count spurious losses | list of integer packet numbers, max 10,000 |
| `cwnd` | congestion window; `can_send` checks `bytes_in_flight + size <= cwnd` | integer bytes; starts 12,000 |
| `ssthresh` | slow-start threshold | float bytes; starts infinity |
| `recovery_start_time` | time of the last loss event; packets sent at or before it do not grow `cwnd` | float seconds or `None`; starts `None` |
| `max_ack_delay` | peer's maximum ACK delay added to `pto_interval` (from `Config`) | float seconds |

Constants: `K_PACKET_THRESHOLD = 3` (packets), `K_TIME_THRESHOLD = 9/8` (ratio), `K_GRANULARITY = 0.001` s, `K_INITIAL_RTT = 0.333` s, `MAX_PTO_BACKOFF_EXP = 6` (exponent count), `MAX_DATAGRAM = 1200` bytes.

### 3. The 6 situations that reset or change `pto_count` and `loss_time`

1. **Construction.** Both start clean: `pto_count = 0`, `loss_time = None`. No timer is armed until something ack-eliciting is sent.
2. **An ACK newly acknowledges stored packets (`on_ack_received`).** This is the only reset point: `pto_count = 0`. It undoes every backoff step from situation 5.
3. **That ACK runs `detect_lost(now)`.** `loss_time` changes to the smallest `time_sent + loss_delay` over packets still waiting, and becomes `None` when nothing is left waiting. Acked and lost packets are removed first, so the value always refers to packets still stored.
4. **The loss timer fires (`on_timeout` with `loss_time <= now`).** `detect_lost(now)` declares the time-threshold losses, removes them and subtracts their sizes from `bytes_in_flight`; `loss_time` is recomputed (often `None`) and `pto_count` is unchanged.
5. **A PTO fires (`on_timeout` with no loss timer).** `pto_count += 1` and `probe_needed = True`; the next deadline uses `2**min(pto_count, 6)`, measured from the most recent ack-eliciting send.
6. **No ack-eliciting packet is in flight (or the backoff cap is reached).** `next_timeout()` returns `None`, so neither clock can fire and `pto_count` is left as it is until new data is sent. Once `pto_count >= 6` the exponent is frozen at 6: the counter still rises but the wait stops doubling.

### 4. Five edge cases I will test

1. **Tail loss (R5).** Drop the last data packet and let no ACK come back. The first PTO must fire at `smoothed_rtt + 4 * rttvar + max_ack_delay` and double on each repeat; the lost STREAM range is re-queued as a new packet, not resent with the old pn.
2. **30 percent of ACK-only packets dropped (R4).** The transfer still finishes and no stream stalls, because an ACK that does arrive resets `pto_count` and loss detection keeps running.
3. **Reordering deeper than 3 packets and spurious loss (R8, spec section 6.8).** A packet is declared lost by the packet threshold after 3 newer pns are acked; if a later ACK covers that pn again, `spurious_losses` is incremented by one.
4. **PTO backoff cap.** Force at least 8 PTOs with no ACK. `pto_count` keeps rising but the exponent stays at `MAX_PTO_BACKOFF_EXP = 6`, so the wait stops growing and there is no runaway timer.
5. **`loss_time` versus PTO, and clearing.** Make a packet cross `time_sent + loss_delay`: `next_timeout()` must return `loss_time` (before any PTO); after `on_timeout` declares it lost, `loss_time` must be `None` and `pto_count` must still be 0. Also check `bytes_in_flight <= cwnd + 1200` and `cwnd >= 2400` at every step (C4).

## Consequences
No code file and no contract changes: this is documentation of the behaviour already pinned in spec section 03. Role C uses it when implementing `Recovery` in `src/quiclite/core/recovery/loss.py` in week 2. Role A calls `on_ack_received`, `on_timeout` and `next_timeout`, and routes the returned lost packets to B. Role E covers the five edge cases in the simulator (R4, R5, R8 and the C4 invariant). If a later ADR changes a signature, mark this note superseded rather than editing `docs/spec/`.

## How to check it by hand
```
python scripts/agentkit.py run -- test -s docs/adr/0002-loss-and-pto-timers.md
```
Expected: exit code 0 (the file exists and is non-empty). Then read the four lists above and compare them with `docs/spec/03-algorithms.md` section 6, and search this file for any angle-bracket template placeholder (for example the template's title line): expect zero matches.
