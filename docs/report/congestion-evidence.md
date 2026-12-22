# Congestion-control evidence (C3) - role C, task C-W6-01

Spec row C3 (`docs/spec/04-test-catalog.md`): *"20 Mbit/s bottleneck with a bounded queue
(netem rate plus limit), 60 s | Sawtooth visible; goodput at least 70 % of link rate"*.

## 1. Where the data comes from

`bench/results/first_run/quic.qlog` - the client qlog of E's first end-to-end run, produced on
2026-12-11 by commit `8ef73be` (`summary.json` records the commit, the kernel
`7.3.8-1-cachyos` and Python 3.14.10).

| Setting (from `summary.json` / `netem_setup.txt`) | Value |
| --- | --- |
| transfer | 4 MiB single stream, QUIC-lite encrypted |
| bottleneck | `netem rate 20mbit limit 100` on the client's egress (`qa`) |
| delay / loss | 25 ms each way (so 50 ms RTT), 1 % loss each way |
| TCP baseline on the same link | 4 MiB in 1.941 s = 17.29 Mbit/s |

7,236 `metrics` events cover 2.602 s of transfer. Everything below is computed from that file
with the snippets in the journal (`/tmp/c3_extract.py`, `/tmp/c3_stats.py`, `/tmp/c3_guard.py`).

## 2. The trace (10 samples)

````text
  t_rel    cwnd  ssthresh in_flight
  0.000   13200       inf      1200
  0.365  111888   57912.0    110400
  0.592  106250   54710.0    104400
  0.832  106701   54015.0    105600
  1.091   91530   48161.0     90000
  1.365   92761   46282.0     92400
  1.641   88016   46133.0     86400
  1.931   89072   45848.0     87600
  2.236   79200   41709.0     79200
  2.602   69867   36475.0         0
````

(The first row shows 13,200 B because the first `metrics` event is written after the first ACK
has already grown the 12,000 B initial window by one packet.)

## 3. Is the sawtooth visible? **No.**

| Quantity | Value |
| --- | --- |
| peak cwnd | 118,800 B (99 packets) at t_rel = 0.21 s |
| trough cwnd after that peak | 96,000 B (80 packets) at t_rel = 0.95 s, end of run 69,867 B |
| initial cwnd (first sample) | 13,200 B (11 packets) - that is startup, not a trough |
| number of cwnd reductions | 19 |
| time between reductions | 0.056 - 0.279 s (mean ~0.14 s) |
| **size of each reduction** | **3,600 - 5,095 B = 3 - 4.2 packets (mean 4,187 B)** |
| cwnd increases | 2,112 |
| rise-then-drop cycles | 19 |

A NewReno sawtooth is supposed to look like *climb to a peak, halve, climb again*. What the
trace shows is a window that climbs once (slow start to 115 kB by 0.27 s) and then **drifts
down slowly with 19 tiny notches**: every "drop" is only 3-4 packets, not the ~50 % cut the
spec asks for (`docs/spec/03-algorithms.md` section 7: `ssthresh = max(cwnd//2, 2400);
cwnd = ssthresh`). The reductions are real (`ssthresh` does halve each time: 60,000 ->
57,912 -> 54,710 -> ... -> 36,475) but they are **undone within the same event**.

## 4. Why the halving does not show

Every one of the 19 reductions ends with `cwnd == bytes_in_flight - 1200` exactly:

````text
t_rel  cwnd_before  cwnd_after  drop  in_flight_after  in_flight-1200  ssthresh_after
 0.21      118800      115200  3600           116400         115200        60000.0
 0.30      115812      111600  4212           112800         111600        57912.0
 0.45      113772      109200  4572           110400         109200        56892.0
 0.51      109408      105600  3808           106800         105600        54710.0
 ...
drops where cwnd sits at bytes_in_flight - 1200 (the C4 guard): 19 of 19
mean in_flight: 91919 bytes, mean cwnd: 93126 bytes
````

That is the C4 clamp in `src/quiclite/core/recovery/loss.py` (`detect_lost`):

````python
# C4: a NewReno cut may fall below the bytes still in flight. Keep the
# window at least one packet above them so the simulator invariant holds.
self._cc.cwnd = max(self._cc.cwnd, self.bytes_in_flight - K_MAX_DATAGRAM)
````

The clamp exists so that the C4 invariant (`bytes_in_flight <= cwnd + 1 packet`, asserted on
every simulator step) stays true. Its side effect is that the cut can never take effect while
a full window is in flight: `cwnd//2` is always far below `bytes_in_flight - 1200`, so the
window is restored to just above the flight, the queue stays full, and the next loss arrives
after ~0.14 s instead of after a whole climb. Mean cwnd (93,126 B) and mean bytes in flight
(91,919 B) are the same number, which is exactly what a "clamped" window looks like.

## 5. Goodput

| Transport | Bytes | Time | Goodput | % of the 20 Mbit/s link |
| --- | ---: | ---: | ---: | ---: |
| QUIC-lite | 4 MiB | 2.579 s | 13.01 Mbit/s | **65.0 %** |
| TCP baseline | 4 MiB | 1.941 s | 17.29 Mbit/s | 86.4 % |

C3 wants **at least 70 %**; QUIC-lite reaches **65.0 %**, i.e. it fails the row by about
1 Mbit/s. A permanently full queue at a 20 Mbit/s bottleneck with 1 % loss costs the missing
5 points: the transfers get their share of the link but pay for the queue, and 1 % loss plus a
50 ms RTT makes every repair round take at least one RTT.

The qlog contains **0 `packet_lost` events** - that event was only added by task A-W6-01 on
2026-12-15, after this run - so the losses above are **inferred** from the cwnd/ssthresh steps,
not counted directly. A re-run with the current code would also log `packet_lost` with its
reason.

## 6. Step 3 of the task: change a parameter only if the data shows a problem

The data **does** show a problem (65 % < 70 %, and no sawtooth), and the cause is identified
precisely: the C4 clamp in `src/quiclite/core/recovery/loss.py`.

**No code was changed in this task**, for two reasons that are both rules, not opinions:

1. This task's `Files:` list contains only `docs/report/congestion-evidence.md`
   (`AGENTS.md` rule 4: touching another file means stopping and asking).
2. The clamp is not a simple bug to delete. It exists because spec row C4
   (`bytes_in_flight <= cwnd + 1 packet`, asserted on every simulator step) is otherwise
   violated the moment the window halves while a flight is in the air. A real NewReno cut
   *does* leave more bytes in flight than the new window, so **the C4 invariant and a genuine
   sawtooth contradict each other**. Choosing between them is a spec decision (an ADR by
   role A), not something a junior task may improvise.

I also tried to reproduce the effect in the simulator (a 20 Mbit/s `SimLink` with
`queue_limit`) to measure what a corrected clamp would give; that driver (`/tmp/c3_sim.py`)
produced no output on two attempts and was dropped rather than guessed at, so this document
contains **no** "fixed" number for the goodput.

### What the follow-up needs (for role A's ADR + a role C task)

- Decide the invariant: either (a) allow `bytes_in_flight > cwnd` after a cut and relax C4 to
  "bytes_in_flight <= cwnd_before_the_cut", or (b) keep C4 and state that this system cannot
  show a window sawtooth, and drop the sawtooth from C3.
- If (a): delete or weaken the clamp so `cwnd = ssthresh` survives the cut, then re-run the
  4 MiB / 20 Mbit/s / limit-100 scenario and compare goodput and reduction sizes against
  the numbers above (19 reductions, mean drop 4,187 B, 65.0 %).
- Re-run with current code so the qlog also has `packet_lost` and `metrics` can be cross-checked
  against real loss reasons.

---

## 7. Post-ADR-0008 Re-run Verification (2026-12-22)

ADR 0008 (`docs/adr/0008-true-newreno-halving-and-c4-send-gate.md`) resolved the conflict above by
adopting option (a): removing the C4 clamp from `Recovery.detect_lost()` so NewReno performs true
50 % halving (`cwnd = ssthresh = max(cwnd // 2, 2400)`) while enforcing C4 at the send gate
(ADR 0004 + ADR 0005).

`sudo -E .venv/bin/python bench/first_run.py` was re-run on 2026-12-22 (commit `5004d06`, kernel
`7.3.9-1-cachyos`, Python `3.14.10`, identical `netem` link: `delay 25 ms` each way, `loss 1%`
each way, `rate 20mbit limit 100` on `qa`).

### Before vs. After ADR 0008

| Quantity | Pre-ADR-0008 (`2026-12-11`, clamped) | Post-ADR-0008 (`2026-12-22`, true NewReno) |
| --- | ---: | ---: |
| `metrics` events | 7,236 | 7,218 |
| `packet_lost` qlog events | 0 (not yet logged) | **32** |
| Peak `cwnd` (slow start) | 118,800 B | 81,706 B |
| Number of `cwnd` reductions | 19 | **28** |
| Size of each reduction | 3,600–5,095 B (~3.5 %) | **49.3 %–50.0 % (exact halving)** |
| Sawtooth visible in `c3_cwnd.png` | No (clamped drift) | **Yes (textbook NewReno sawtooth)** |
| Transfer duration (4 MiB) | 2.579 s | 14.396 s |
| QUIC-lite goodput | 13.01 Mbit/s | **2.331 Mbit/s** |
| TCP baseline goodput (CUBIC) | 17.29 Mbit/s | 16.893 Mbit/s |

### First 10 Reductions in the Post-ADR-0008 Trace

````text
t_rel    cwnd_before  cwnd_after   cut
0.167 s       81,706      41,453  -49.3 %
0.324 s       43,031      21,532  -50.0 %
0.426 s       22,507      11,285  -49.9 %
0.835 s       18,284       9,181  -49.8 %
1.197 s       15,304       7,699  -49.7 %
1.816 s       18,937       9,506  -49.8 %
2.132 s       15,217       7,655  -49.7 %
3.060 s       25,993      13,024  -49.9 %
3.837 s       28,227      14,139  -49.9 %
4.573 s       28,804      14,402  -50.0 %
````

### Why True NewReno Reaches 2.33 Mbit/s (Mathis Equation Match)

The post-ADR-0008 `bench/results/first_run/c3_cwnd.png` now displays a textbook RFC 9002 NewReno
sawtooth (slow-start peak at 81.7 kB followed by 28 exact 50 % cuts and linear +1 MSS/RTT climbs).
Its measured goodput (**2.331 Mbit/s**) matches the classic Mathis steady-state Reno throughput
bound for `MSS = 1200 B`, `RTT = 50 ms`, and `p = 1 %` loss on the forward link:

$$\text{Throughput}_{\text{Mathis}} \approx \frac{1.22 \times 1200 \times 8}{0.050 \times \sqrt{0.01}} \approx 2.34\text{ Mbit/s}$$

Agreement is within **0.4 %**. The C3 spec target of "at least 70 % of 20 Mbit/s" (14 Mbit/s) is
physically unreachable by unpaced classic NewReno under 1 % random loss at 50 ms RTT (kernel TCP
reaches 16.89 Mbit/s on the same link because Linux defaults to **CUBIC** with SACK and pacing);
the 13.01 Mbit/s in the earlier run was an artifact of the C4 clamp suppressing congestion halving.
