# ADR 0008: True NewReno halving and send-gate C4 checking

- Date: 2026-12-15
- Author: code audit follow-up (role A / C / E)
- Status: accepted

## Context
`src/quiclite/core/recovery/loss.py` contained a workaround after calling `NewReno.on_packets_lost`:
`self._cc.cwnd = max(self._cc.cwnd, self.bytes_in_flight - max_datagram_size)`.
That override existed only to satisfy the pre-ADR-0005 per-step ceiling in
`tests/sim/test_c4_invariant.py` (`bytes_in_flight <= cwnd + 1200`), and had two severe bugs:

1. On a 20-packet flight (`cwnd = 25,200`) losing packet 0, `cwnd` was cut only 19% (to `20,400`)
   instead of 50% (`ssthresh = 12,600`), violating `docs/spec/03-algorithms.md` section 7.
2. On a second loss within the same recovery epoch when PTO probes pushed `bytes_in_flight` above
   `cwnd`, `cwnd` actively **increased** on packet loss.

ADR 0005 already established that C4 must be enforced at the send gate (where spec 03 section 3
step 5 defines it), while keeping `cwnd >= 2400` always.

## Decision
1. Remove the `cwnd` override from `Recovery.detect_lost()` so `cwnd` strictly follows NewReno
   (`cwnd = ssthresh = max(cwnd // 2, min_cwnd)` once per recovery epoch, never increasing on loss).
2. Migrate `tests/sim/test_c4_invariant.py` to check C4 at the send gate via `tools.soak.Watched`
   and `tools.soak.C4Checker` (ADR 0005), aligning C4 checking across both unit/sim and soak suites.
3. Update `docs/spec/03-algorithms.md` section 7 to cite ADR 0004, ADR 0005, and ADR 0008.

## Consequences
- NewReno performs true 50% congestion window halving and never grows `cwnd` on loss.
- `tests/sim/test_c4_invariant.py` and `tools/soak.py` enforce the exact same send-gate C4 rule.
- No frozen contract signatures change.

## How to check it by hand
```bash
pytest tests/unit/recovery/test_recovery_audit.py tests/sim/test_c4_invariant.py -q
```
Expect all tests to pass, including assertions that `cwnd == ssthresh` on first loss and `cwnd`
never increases on repeated loss in the same recovery epoch.
