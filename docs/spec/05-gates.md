# Weekly gates and definition of done

A gate is a Friday check by owner A (task `A-Wn-99`). A failed gate BLOCKS next week's tasks (the helper script enforces this) until the owners fix it and the gate is re-run.
Run the gate with `/gate <n>` or `/task A-W<n>-99`. Evidence goes into `progress/gates/G<n>.md` (one PASS/FAIL row per criterion with the command and its exit code).

| Gate | Week | Criteria and the command that proves each one |
| --- | --- | --- |
| G1 | 1 | (a) `make check` exit 0. (b) Contracts frozen: `pytest tests/unit/test_contracts_frozen.py`, file `docs/spec/FROZEN.md` exists, git tag `contracts-v1` exists. (c) R1: `pytest tests/unit/wire`. (d) Two Connection stubs exchange a PING in the simulator: `pytest tests/sim/test_g1_ping.py`. |
| G2 | 2 | 1 stream, 1 MB, plaintext (`encrypt=False`), 5 % loss, byte-exact in the simulator: `pytest tests/sim/test_g2_plain_transfer.py`. `make check` exit 0. |
| G3 | 3 | Encrypted 4-stream transfer over REAL UDP through the proxy at 0 % and 5 % loss, byte-exact: `pytest tests/e2e/test_g3_real_udp.py`. E2 passes: `pytest tests/sim/test_encryption_integrity.py`. If this slips, congestion control waits and week 4 goes to integration. |
| G4 | 4 | First benchmark run against TCP exists (`bench/results/first_run/summary.json`). C1 and C2: `pytest tests/unit/recovery/test_congestion_c1_c2.py`. C4: `pytest tests/sim/test_c4_invariant.py`. |
| G5 | 5 | `python tools/soak.py --seeds 1000` reports 0 failures. R1 to R8, E1 to E4, C1 to C4 are green in `make check`. |
| G6 | 6 | `make bench` regenerates the H1 timeline (`bench/results/h1_timeline.png`) and the H2 matrix (`bench/results/h2_p99.png`) from the logs. |
| G7 | 7 | Feature freeze. Demo runs from a clean clone (`docs/manual/02-clean-clone.md` steps all pass). The four report chapters in `docs/report/` exist. |

## Definition of done (whole project)
- [ ] R1 to R8, E1 to E4 and C1 to C4 pass in CI on every push
- [ ] 1,000-seed simulator soak has zero failures
- [ ] Real-UDP encrypted transfer of 4 streams survives 5 % loss, byte-exact
- [ ] H1 timeline and H2 matrix regenerate from one `make bench`
- [ ] Demo rehearsed twice, with a recorded fallback
- [ ] Report covers wire format, design decisions and known limitations (unauthenticated DH, no pacing, no path MTU discovery, flow control if cut)
