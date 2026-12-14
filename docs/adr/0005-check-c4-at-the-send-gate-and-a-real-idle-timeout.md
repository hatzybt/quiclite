# ADR 0005: Check C4 at the send gate, run the soak with a real idle timeout

- Date: 2026-12-14
- Author: role E (task E-W5-80, follow-up of E-W5-03)
- Status: accepted

## Context
ADR 0004 fixed *what* is allowed (probes past `cwnd`, a reduction cannot recall packets in flight)
and checked it as a per-step ceiling: `bytes_in_flight <= max(cwnd, cwnd_before_last_reduction)
+ 1200 + 2400 * pto_count`. The 1,000-seed soak (`progress/triage/INDEX.md`) showed that this
*checking method* does not survive real traffic:

- **30 seeds**: the ceiling needed a probe credit tied to `pto_count`, but an ACK that does not
  cover the probes resets `pto_count` to 0 while the probe bytes stay in flight, so the check
  reported `in_flight 10794 over limit 9600` although the sender was correct.
- **4 seeds (206, 229, 317, 657)**: `tools/soak.py` inherited the default `idle_timeout = 30 s`
  while the PTO backoff is `pto_interval * 2**pto_count` (spec 03 section 6), so the connection
  closed of idle timeout with bytes still in flight. Every other lossy simulator test uses
  `IDLE_TIMEOUT = 300.0`. With 300 s all four seeds finish byte-exact.
- One seed (229) was then completely silent for 74.9 s: a legal 64x backed-off PTO, not a stall.

## Decision
1. `tools/soak.py` checks the C4 rule **where the spec states it**: at send time (spec 03 section 3
   step 5, "never send more than `cwnd` allows, except probes"). For every batch a connection
   builds, `gate_violation()` requires
   `bytes added <= max(0, cwnd - in_flight_before) + 2400 if this batch is a PTO probe + 8 per packet`.
   The two probe packets are counted exactly when the PTO asks for them, so no later credit and no
   `pto_count` bookkeeping is needed. `cwnd >= 2400` is still checked on every step.
2. The 8 bytes per packet exist because the encoder can emit datagrams of 1208 bytes even though
   `Config.max_datagram_size` is 1200 (measured at seeds 4/56/70). The gate tolerates it and the
   overshoot itself is filed for role A; the gate still catches a real cwnd overshoot.
3. HANDSHAKE-flag packets are exempt: spec 03 section 3 step 3c sends queued CRYPTO frames *before*
   the `can_send` gate. The soak still sees such a packet long after the handshake (seed 56, pn 19,
   frames `['CRYPTO']` at t=3.3 s), which is filed for role A as a stale-CRYPTO finding.
4. The soak runs with `idle_timeout = 300.0`, like `tests/sim/test_r3_bulk.py`,
   `test_r7_blackhole.py` and `test_r8_dup_reorder.py`.
5. The watchdog is a **deadlock** watchdog, not a slowness watchdog: a seed fails when it delivers
   no byte **and** sends/receives no datagram for longer than `max(60 s, 2 * 5 * smoothed_rtt *
   2**min(pto_count, 6))`. That budget is the longest silence spec 03 section 6 allows, with a
   factor two for safety.

This supersedes the *checking method* of ADR 0004. The decision of ADR 0004 (probes and reductions
are legal) still stands, and `tests/sim/test_c4_invariant.py` keeps using the per-step ceiling
formulation at 0 % and 2 % loss.

## Consequences
- Role E: `tools/soak.py` (`gate_violation`, `quiet_budget`, `quiet_reason`, `Watched`,
  `C4Checker`) and `tests/sim/test_soak_tool.py` (18 tests) changed. `python tools/soak.py
  --seeds 1000` now reports **0 failures out of 1000**, which is the gate G5 condition.
- Role A: two findings are open, neither blocking G5: datagrams up to 1208 bytes (frame budget in
  `core/connection.py`, spec 03 section 3 step 3a) and a CRYPTO frame still queued after the
  handshake completes.
- Role C: nothing to change; the four "stall" seeds were the harness's idle timeout, not recovery.
- A real sender that ignores `can_send`, a `cwnd` below 2400, a deadlock longer than the backoff
  budget, a wrong byte, or a missing stream still fails the soak.

## How to check it by hand
1. `python tools/soak.py --seeds 1000` - expected: exit 0, last line `0 failures out of 1000`
   (about 6 minutes).
2. Prove the gate still bites: in `tools/soak.py`, drop `TWO_PROBES` from the `allowed` line in
   `gate_violation`. Expected: the same run fails within seconds, e.g. `FAIL seed=4 reason=client:
   sent 2416 bytes with a probe but only 16 bytes fitted`. Put it back.
3. Prove the watchdog still bites: set `QUIET_LIMIT = 0.001` and run one seed. Expected: a
   `deadlock:` failure instead of a hang.
4. `pytest tests/sim/test_soak_tool.py -q` - expected: 18 passed.
5. `pytest tests/sim/test_c4_invariant.py -q` - expected: still passes (the per-step form is kept).
