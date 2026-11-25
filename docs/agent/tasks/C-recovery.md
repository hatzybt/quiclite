# Role C - Recovery and congestion: src/quiclite/core/recovery/

Owns: `src/quiclite/core/recovery/` and `tests/unit/recovery/`. Reviewed by B. Read docs/spec/03-algorithms.md sections 1, 6, 7 before every C task. C never imports streams; A routes lost and acked packets to B.

## Week 1 - Foundations

### C-W1-01 - RTT estimator
Depends on: none
Files: src/quiclite/core/recovery/rtt.py, tests/unit/recovery/test_rtt.py
Read: docs/spec/03-algorithms.md (section 6, RTT state, steps 1 and 2)
Steps:
1. Implement `class RttEstimator` with attributes `latest_rtt`, `min_rtt`, `smoothed_rtt`, `rttvar`, `has_sample`; constructor sets the initial values from section 1/6 (`smoothed = 0.333`, `rttvar = 0.1665`); method `update(latest: float, ack_delay: float, max_ack_delay: float) -> None`.
2. Tests with hand-computed numbers: first sample 0.1 gives smoothed 0.1, rttvar 0.05, min 0.1; second sample 0.2 with ack_delay 0 gives rttvar 0.0625 and smoothed 0.1125 (work these out on paper and write the arithmetic as comments); ack_delay is capped at max_ack_delay; ack_delay is NOT subtracted if the result would go below min_rtt.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_rtt.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### C-W1-02 - Sent-packet map
Depends on: none
Files: src/quiclite/core/recovery/sent_packets.py, tests/unit/recovery/test_sent_packets.py
Read: docs/spec/02-contracts.md (SentPacket in core/interfaces.py)
Steps:
1. Implement `class SentPackets` wrapping a dict (insertion ordered by pn) with: `add(pkt: SentPacket)`, `pop(pn) -> SentPacket | None`, `in_ranges(ranges: tuple[tuple[int, int], ...]) -> list[SentPacket]` (packets whose pn lies in any inclusive range, ascending pn), `older_than_or_equal(pn) -> list[SentPacket]`, `__len__`, `any_ack_eliciting() -> bool`, `values()`.
2. Tests: add 0..9, `in_ranges(((7, 9), (2, 3)))` returns pns 2,3,7,8,9; pop removes; `older_than_or_equal(4)` returns 0..4 not yet popped.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_sent_packets.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### C-W1-03 - Design note for loss and PTO timers
Depends on: none
Files: docs/adr/0002-loss-and-pto-timers.md
Read: docs/spec/03-algorithms.md (section 6), docs/spec/00-original-plan.md (row "Loss recovery")
Steps:
1. Create the file with `python scripts/agentkit.py adr "loss and pto timers"` and fill it: draw a text timeline of one packet sent, one ACK arriving, `loss_time`, PTO and backoff; list every state variable of Recovery with its meaning and unit; list the 6 situations that reset or change `pto_count` and `loss_time`; list 5 edge cases you will test.
Done when: `python scripts/agentkit.py run -- test -s docs/adr/0002-loss-and-pto-timers.md` exits 0 and no `<` placeholder from the template remains (`run -- grep -c "<title>" docs/adr/0002-loss-and-pto-timers.md` prints 0).

## Week 2 - Loss detection and PTO

### C-W2-01 - ACK processing in Recovery
Depends on: C-W1-01, C-W1-02, A-W1-11
Files: src/quiclite/core/recovery/loss.py, tests/unit/recovery/test_recovery_ack.py
Read: docs/spec/03-algorithms.md (section 6 steps 3 and 4)
Steps:
1. Implement `Recovery.__init__`, `on_packet_sent`, `on_ack_received` (without loss detection yet: return `AckResult(acked, [])`), `can_send` (return True for now), and attributes `bytes_in_flight`, `cwnd = 12000`, `ssthresh = inf`, `smoothed_rtt`, `probe_needed = False`.
2. Tests: send pns 0..4 (1200 bytes each) at t=0; ack ranges ((0, 4),) at t=0.1 gives 5 acked packets, `bytes_in_flight == 0`, RTT sample 0.1 (smoothed_rtt == 0.1); acking again returns empty; an ACK whose largest is not newly acked takes no RTT sample; non-ack-eliciting packets are not stored.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_ack.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### C-W2-02 - Packet and time threshold loss detection
Depends on: C-W2-01
Files: src/quiclite/core/recovery/loss.py, tests/unit/recovery/test_recovery_loss.py
Read: docs/spec/03-algorithms.md (section 6 step 5)
Steps:
1. Implement `detect_lost(now)` and call it at the end of `on_ack_received`.
2. Tests. Rule test: send pns 0..9 at t=0, ack ranges ((5, 9),) at t=0.01. The largest acked is 9, so every unacked pn with `9 - pn >= 3` is lost: assert lost pns are exactly 0,1,2,3,4 (pn 4: 9-4=5 yes). Not-yet-lost test: send pns 0..4, ack ((3, 4),): pns 0 and 1 are lost (4-pn >= 3 means pn <= 1), pns 2 is NOT lost by the packet rule; assert pn 2 stays stored and `loss_time` is set. Time rule test: send pn 0 at t=0 and pn 1 at t=0.01, ack pn 1 at t=0.05 (RTT sample 0.04): pn 0 is lost only once `now` reaches `9/8 * max(smoothed_rtt, latest_rtt)` after its send time; before that `loss_time` equals `0 + loss_delay` and `on_timeout(loss_time)` returns pn 0. Lost packets reduce `bytes_in_flight` and are removed from the map.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_loss.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### C-W2-03 - PTO: on_timeout and next_timeout
Depends on: C-W2-02
Files: src/quiclite/core/recovery/loss.py, tests/unit/recovery/test_recovery_pto.py
Read: docs/spec/03-algorithms.md (section 6 steps 6 and 7)
Steps:
1. Implement `next_timeout()` and `on_timeout(now)` exactly as section 6 steps 6 and 7. Use `Config.max_ack_delay`.
2. Tests: no packets in flight -> `next_timeout()` is None; one packet sent at t=1.0 with initial RTT gives `1.0 + (0.333 + 4 * 0.1665 + 0.025)`; after `on_timeout` at that time `probe_needed` is True and `next_timeout()` is exactly double the interval after the last send; `loss_time` has priority over the PTO; an ACK resets `pto_count` to 0 (next interval is the base interval again).
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 3 - Accounting

### C-W3-01 - bytes_in_flight accounting and invariants
Depends on: C-W2-03
Files: src/quiclite/core/recovery/loss.py, tests/unit/recovery/test_recovery_accounting.py
Read: docs/spec/03-algorithms.md (section 6)
Steps:
1. Property test (hypothesis, seeded): random sends, random ACK ranges, random timeouts; after every call assert `bytes_in_flight == sum(size of stored in-flight packets)` and `bytes_in_flight >= 0`.
2. Test: every packet is either acked, lost or still stored; no packet is reported twice in `acked` or `lost` over a whole run.
3. Fix loss.py with the smallest change if a property fails.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_accounting.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### C-W3-02 - PTO backoff cap and reset rules
Depends on: C-W3-01
Files: src/quiclite/core/recovery/loss.py, tests/unit/recovery/test_recovery_backoff.py
Read: docs/adr/0002-loss-and-pto-timers.md, docs/spec/03-algorithms.md (section 1, MAX_PTO_BACKOFF_EXP)
Steps:
1. Tests: 10 consecutive timeouts never produce an interval larger than `base * 2**6`; the interval after each timeout doubles up to the cap; a new ACK of a new packet resets the backoff.
2. Fix loss.py if needed.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_backoff.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 4 - NewReno

### C-W4-01 - NewReno class
Depends on: C-W3-02
Files: src/quiclite/core/recovery/newreno.py, tests/unit/recovery/test_newreno.py
Read: docs/spec/03-algorithms.md (section 7)
Steps:
1. Implement `class NewReno` with `cwnd: int`, `ssthresh: float`, `recovery_start_time: float | None`, constants for 1200 and 2400, and methods `on_packets_acked(packets: list[SentPacket], now: float) -> None`, `on_packets_lost(packets: list[SentPacket], now: float) -> None`. It does not import Recovery (pure arithmetic).
2. Tests: slow start adds acked bytes (cwnd 12000 + one acked 1200 packet = 13200); congestion avoidance adds `1200 * size // cwnd`; one loss halves cwnd (floor 2400) and sets ssthresh to the new cwnd; a second loss of a packet sent BEFORE `recovery_start_time` does not reduce again; a loss of a packet sent AFTER does; acks of packets sent before recovery start do not grow cwnd.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_newreno.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### C-W4-02 - Connect NewReno to Recovery
Depends on: C-W4-01
Files: src/quiclite/core/recovery/loss.py, tests/unit/recovery/test_recovery_cc.py
Read: docs/spec/03-algorithms.md (section 7)
Steps:
1. In Recovery create a NewReno; after acked packets call `on_packets_acked`, after lost packets call `on_packets_lost`; make `cwnd` and `ssthresh` read from it (plain attributes updated after each call are fine); `can_send(size)` returns `bytes_in_flight + size <= cwnd`.
2. Tests: with 10 packets in flight (12000 bytes) `can_send(1200)` is False; after one is acked it is True; a loss reduces `cwnd` once per flight.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### C-W4-03 - Tests C1 and C2
Depends on: C-W4-02
Files: tests/unit/recovery/test_congestion_c1_c2.py
Read: docs/spec/04-test-catalog.md (rows C1, C2)
Steps:
1. C1 at unit level: a loop that simulates RTTs of 50 ms: each round, send up to cwnd worth of 1200-byte packets, ack them all 0.05 s later, record cwnd; assert cwnd roughly doubles every round (ratio between 1.8 and 2.2) until the first loss.
2. C2: put Recovery into congestion avoidance (set a loss first), then lose one packet: `ssthresh == cwnd_before // 2` and `cwnd == ssthresh`; lose 5 packets of ONE flight: exactly one reduction (assert cwnd only halved once).
Done when: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_congestion_c1_c2.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 5 - Hardening

### C-W5-01 - R5 tail loss and PTO timing
Depends on: C-W4-03, E-W2-03, A-W4-99
Files: tests/sim/test_r5_tail_loss.py, src/quiclite/core/recovery/loss.py
Read: docs/spec/04-test-catalog.md (row R5), tools/sim/ (how to drop a datagram with a filter)
Steps:
1. In the simulator drop the LAST data packet of a 20 KB transfer. Assert the sender's PTO timestamp equals `last_send + srtt + 4 * rttvar + max_ack_delay` (read it from qlog or from `recovery.next_timeout()` before it fires) and that repeated drops double the interval.
2. Assert the transfer still completes byte-exact. Fix loss.py only if a test shows a bug.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_r5_tail_loss.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### C-W5-02 - R4 ACK loss
Depends on: C-W5-01
Files: tests/sim/test_r4_ack_loss.py
Read: docs/spec/04-test-catalog.md (row R4)
Steps:
1. Simulator test: drop 30 % of datagrams that contain only ACK frames (use a link filter that decodes the packet in plaintext mode or uses a size check); 4 streams x 100 KB; 20 seeds.
2. Assert byte-exact completion and no stall (done within 60 virtual seconds).
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_r4_ack_loss.py` exits 0.

### C-W5-03 - R8 duplicates, reordering and spurious loss counting
Depends on: C-W5-02
Files: tests/sim/test_r8_dup_reorder.py, src/quiclite/core/recovery/loss.py
Read: docs/spec/04-test-catalog.md (row R8), docs/spec/03-algorithms.md (section 6 step 8)
Steps:
1. Implement the `spurious_losses` counter in Recovery (keep the last 10,000 lost pns; count an ACK that covers one of them). Expose it as an attribute.
2. Simulator test: reorder deeper than 3 packets plus 2 % duplication: no duplicate delivery; `spurious_losses` is greater than 0 in at least one seed and is reported through `Connection.stats["spurious_losses"]` (ask A in the journal if the stats key is missing; do not edit connection.py).
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_r8_dup_reorder.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 6 - Evidence

### C-W6-01 - Sawtooth evidence (C3)
Depends on: C-W5-03, E-W4-04
Files: docs/report/congestion-evidence.md
Read: docs/spec/04-test-catalog.md (row C3), bench/results/ (qlog files from the first run)
Steps:
1. Read the C3 qlog from E's first run. Extract cwnd, ssthresh and bytes_in_flight over time with a tiny Python snippet (run it with `run --`) and print 10 sample rows.
2. Write docs/report/congestion-evidence.md: whether a sawtooth is visible (yes or no, with numbers: peak cwnd, trough cwnd, number of reductions), goodput as a percent of the link rate.
3. Change a parameter ONLY if the data shows a problem. Write the data, the change and the new data. If you change code, run `make check`.
Done when: `python scripts/agentkit.py run -- test -s docs/report/congestion-evidence.md` exits 0.

## Week 7 - Report

### C-W7-01 - Congestion and recovery chapter
Depends on: C-W6-01
Files: docs/report/03-recovery-congestion.md
Read: docs/spec/03-algorithms.md (sections 6, 7), docs/report/congestion-evidence.md
Steps:
1. Write docs/report/03-recovery-congestion.md: how a lost packet is detected (3 packets or 9/8 RTT), what PTO is and why it doubles, why frames (not packets) are retransmitted and how that decouples streams, NewReno in 6 sentences with the numbers 12000 / 2400, the plots or numbers from the evidence file, and known limits (no pacing, no persistent congestion handling).
Done when: `python scripts/agentkit.py run -- test -s docs/report/03-recovery-congestion.md` exits 0.

## Week 8 - Present

### C-W8-01 - Slides and Q&A notes for loss recovery and congestion
Depends on: C-W7-01
Files: docs/report/slides-recovery.md
Read: docs/report/03-recovery-congestion.md
Steps:
1. Write docs/report/slides-recovery.md: 4 slides (title + 3 bullets each) and 8 likely questions with 2-sentence answers (why 9/8, what is a PTO, why not retransmit the packet itself, what does the sawtooth show, what would pacing change).
Done when: `python scripts/agentkit.py run -- test -s docs/report/slides-recovery.md` exits 0.
