# Review: E-W1-02 - Simulated link with seeded loss and delay

Verdict: APPROVE

## Checklist (PASS/FAIL + proof)

1. **PASS** - `git show HEAD --stat` lists six files: `tools/sim/link.py` and `tests/sim/test_sim_link.py` are exactly the two paths after `Files:`; the other four (`docs/manual/STEPS.md`, `progress/PROGRESS.md`, `progress/journal/E-W1-02.md`, `progress/status.json`) are written automatically by the helper's `start`/`log`/`done` commands, as the task loop requires. `git status --short` is clean.
2. **PASS** - I ran both `Done when:` commands plainly (no task in progress): `pytest tests/sim/test_sim_link.py` -> `6 passed in 0.13s`, exit code 0; `make lint` -> `ruff check .` / `All checks passed!`, exit code 0. Extra: `make check` -> ruff clean, `Success: no issues found in 22 source files`, `imports ok`, `196 passed in 44.73s`, exit code 0.
3. **PASS** - `git show HEAD -- tests` shows one brand-new file (`tests/sim/test_sim_link.py`, 116 added lines) with no deletions; all six tests use real assertions. Grep for `skip`, `xfail`, `print(`, `secret`, `password`, `token` in the changed files found no matches.
4. **PASS** - Spot checks against `docs/spec/04-test-catalog.md` ("Layers / Simulator"): (a) line 13 requires a seeded, replayable virtual link: `SimLink` takes an injected `random.Random(seed)` (link.py:18, 24) and never calls the global RNG; (b) delivery uses the virtual clock only, `scheduler.at(now + self.delay, ...)` (link.py:41), with no wall clock or sleeps; (c) filters are `f(data, now) -> bytes | None` as pinned in `docs/agent/tasks/E-sim-bench.md` line 7 - alias at link.py:9, applied before the loss draw at link.py:32-36, so `None` drops and other bytes replace the payload. An independent check confirmed a filter still runs when `loss=1.0` and nothing is delivered or scheduled; a 10,000-packet run at seed 1234, loss 0.05 dropped 467 packets (4.67 %, inside the required 4-6 % band).
5. **PASS** - `python tools/check_imports.py` -> `imports ok`, exit code 0. `tools/sim/link.py` imports `random` only for the injected `rng` type (rule 8 restricts `wire/` and `core/`, not `tools/`), and imports no socket, asyncio or time.
6. **PASS** - Journal sections 1-4 on disk are filled: section 4 has 7 numbered steps, fenced blocks of real commands (`pytest tests/sim/test_sim_link.py -q`, `make lint`, `python scripts/agentkit.py run -- make check`) and an expected result for each, including why each step matters. A student can reproduce the work from it alone.
7. **PASS** - No stray debug `print()` calls or secrets in the two changed files; no edits outside the task's `Files:` list apart from helper-managed progress files. The only `print` in the journal is inside a recorded smoke-check command, not in source code.

## Required changes

1. None - no file or line needs changing. APPROVE.

Non-blocking observation (no action required): `send()` calls `self.rng.random()` even when `loss=0.0`, which advances the seeded RNG stream without ever dropping. This does not affect the task's determinism or any current test, but if a future task shares one `rng` between several links, the extra draws would shift later drop patterns for the same seed.
