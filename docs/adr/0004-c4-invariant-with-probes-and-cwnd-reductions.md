# ADR 0004: C4 invariant with probes and cwnd reductions

- Date: 2026-12-14
- Author: role E (blocked task E-W5-01), decision made by role A / project lead
- Status: accepted (checking method superseded by ADR 0005)

## Context
`docs/spec/03-algorithms.md` section 7 states the C4 invariant as
`bytes_in_flight <= cwnd + 1200` **always**, together with `cwnd >= 2400`.
Two other sentences in the same spec make that literal wording impossible at higher loss:

- section 3 step 5: "Never send more than `cwnd` allows, **except probes**" - one PTO sends two
  probe packets (ADR-0001 item 11), so in-flight may pass `cwnd` by up to two packets;
- section 7: on a loss event `cwnd = ssthresh = max(cwnd // 2, 2400)` - packets already in flight
  cannot be recalled, so right after a reduction in-flight can exceed the new `cwnd` by most of
  the old `cwnd`.

Measured with the soak's own seed parameters (loss from {0, 1, 5, 10, 20} %): **10 of the first
20 seeds break `bytes_in_flight <= cwnd + 1200`**, all of them at loss >= 5 %, with an overshoot of
up to 9600 bytes at 20 % loss - while every transfer is still byte-exact. The existing C4 test
(`tests/sim/test_c4_invariant.py`) only runs 0 % and 2 % loss, so it never hits this.

## Decision
The C4 invariant is checked as two rules, per step, per connection:

1. `cwnd >= 2400` - always, no exception.
2. `bytes_in_flight <= max(cwnd, cwnd_before_last_reduction) + 1200 + 2400 * pto_count`
   - `cwnd_before_last_reduction` is the largest `cwnd` seen just before the most recent decrease
     (including a decrease that happened in the same step as the sends), kept only while
     `bytes_in_flight > cwnd` and dropped as soon as in-flight fits inside `cwnd` again;
   - `+ 1200` is the one-packet slack that was already in the spec;
   - `+ 2400 * pto_count` is two probe packets (section 3, step e; ADR-0001 item 11) per
     unanswered PTO. `pto_count` is reset by any ACK, so the credit disappears as soon as the
     probes are acknowledged or declared lost. A fixed two-packet credit is NOT enough: when a
     probe pair is lost, the next PTO sends two more while the first two are still in flight
     (measured on soak seed 1 at 10 % loss: 8400 bytes in flight).

Wording for `docs/spec/03-algorithms.md` section 7 (role A applies it; role E must not edit
`docs/spec/`): "Invariants (test C4): `cwnd >= 2400` always; `bytes_in_flight` never exceeds
`max(cwnd, cwnd before the last reduction) + 1 packet`, and a PTO may put at most 2 probe
packets past that limit while it stays unanswered. See ADR 0004."

## Consequences
- Role A: replace the one-line invariant sentence in `docs/spec/03-algorithms.md` section 7 with
  the wording above (one sentence, no code change).
- Role E: `tools/soak.py` checks rules 1 and 2 above on every simulator step. `tests/sim/
  test_soak_tool.py` does not change because of this ADR.
- Roles A/C: no transport code changes. `tests/sim/test_c4_invariant.py` (0 % and 2 % loss) keeps
  passing unchanged; it is now a special case of the new rule, not a contradiction.
- The soak stays strict about what matters: a sender that ignores `can_send`, a `cwnd` below 2400,
  a stall, or a byte mismatch still fails.

## How to check it by hand
1. `python tools/soak.py --seeds 20` - expected: exit code 0 and a last line
   `0 failures out of 20`.
2. Break the rule on purpose to see the check bite: in `tools/soak.py`, temporarily drop
   `ONE_PACKET` from the `limit =` line in `C4Checker.__call__`. Expected: the same run now
   prints `FAIL seed=...` lines and exits 1 (measured: seed 1 fails immediately with
   `in_flight 4800 over limit 4586`). Put `ONE_PACKET` back.
3. `pytest tests/sim/test_c4_invariant.py -q` - expected: still passes at 0 % and 2 % loss.
