# G4 streams verification (Week 4)

Owner: B (task `B-W4-99`). Gate row: `docs/spec/05-gates.md`, G4.
Both commands were run through `python scripts/agentkit.py run -- <command>`; the full
output is in `progress/journal/B-W4-99.md`.

| Check | Command | Exit code | Result |
| --- | --- | --- | --- |
| Stream unit tests | `pytest tests/unit/streams` | 0 | PASS |
| Whole project: lint, types, import rules and all tests | `make check` | 0 | PASS |

Observed output:
- `pytest tests/unit/streams`: `53 passed in 4.31s`.
- `make check`: ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`,
  `python tools/check_imports.py` `imports ok`, pytest `377 passed in 234.24s`.

## Coverage of the streams work

- Send side: offsets and pending ranges, FIN handling (including FIN-only and lost FIN),
  ACK routing, loss re-queue without re-sending acked bytes.
- Receive side: out-of-order buffering, overlap trimming, conflicting-overlap and
  final-size errors, receive window, FIN delivered exactly once.
- Manager: round-robin interleaving, total encoded size cap, retransmit-before-new-data,
  lost ranges and FIN routing, fairness under 10 % seeded frame loss (task B-W4-02).
- Performance: `tests/unit/streams/bench_streams.py` moves 20 MB through
  `SendStream.pop` -> `RecvStream`; task B-W4-01 recorded BEFORE 0.100847 s and
  AFTER 0.045824 s.

## Known weak spots

- The fairness test uses one seeded 10 % frame-loss pattern (seed 2024), not a sweep of
  many seeds. The simulator R3 suite covers broader loss patterns at the connection level.
- Stream unit tests inject losses by calling `on_frames_lost` directly; they do not judge
  whether recovery chooses the right moments to declare a packet lost.
- The 20 MB benchmark is an in-process microbenchmark of the stream code only. It is not
  a network throughput number and does not include encoding, encryption or syscalls.
- Receive-window accounting is unit-tested per frame, but sustained queue pressure at the
  connection level is covered by the E2E tests, not here.

All checks PASS. These weak spots are documented, not failures.
