# G3 end-to-end and simulator verification (Week 3)

Owner: E (task `E-W3-99`). Criteria from `docs/spec/05-gates.md`, row G3.
This note is the independent verification run for the gate evidence in
`progress/gates/G3.md`. The command was run through
`python scripts/agentkit.py run -- <command>`; the full log is in
`progress/journal/E-W3-99.md`.

| Check | Command | Exit code | Result |
| --- | --- | --- | --- |
| All real-UDP end-to-end tests and all simulator tests | `pytest tests/e2e tests/sim` | 0 | PASS |

Observed output:

```text
......................................................................   [100%]
70 passed in 166.88s (0:02:46)
```

This run includes:
- `tests/e2e/test_g3_real_udp.py`: encrypted 4-stream transfer over real UDP through
  the lossy proxy at 0 % and 5 % loss, seeds 1 to 3, byte-exact.
- `tests/e2e/test_lossy_proxy.py`: seeded proxy forwarding, drops and capture.
- `tests/sim/test_encryption_integrity.py`: E1 to E4 (marker, bit flips, replay, keys).
- The rest of the simulator suite (`tests/sim`), including G1, G2 and R3 tests.

All checks PASS. G3 is verified.
