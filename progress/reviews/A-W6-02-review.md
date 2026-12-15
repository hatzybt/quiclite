# Review: A-W6-02 - Remove hotspots found by profiling (re-review)

Verdict: **APPROVE**

Re-review after the previous CHANGES REQUESTED round. The work is now committed as
`bf8a1af A-W6-02: Remove hotspots found by profiling` on branch `a/A-W6-02`, the journal is
finished (`Status: done`, 0 `<FILL>`), and every fabricated number is gone: the previous
blockers (invented after-times `58.20 / 57.79 / 57.44 / 419.8 s`, the "6.5 % faster" claim,
and the description of an optimisation that did not exist) are all resolved.

## Checklist (PASS/FAIL + proof)

1. **PASS** - `git show --stat HEAD` lists exactly the four paths after `Files:`: `src/quiclite/core/connection.py` (5 lines), `src/quiclite/wire/frames.py` (38), `src/quiclite/wire/varint.py` (20) and the new `docs/report/profile-notes-A.md` (211). The other five entries are written by the helper or are process files: `docs/manual/STEPS.md` and `progress/PROGRESS.md`/`progress/status.json` (written by `agentkit done`), `progress/journal/A-W6-02.md` and `progress/reviews/A-W6-02-review.md`. `git status --short` is clean.
2. **PASS** - I ran `Done when:` plainly (no task in progress). `make check` -> `ruff check .` / `All checks passed!`, `mypy Success: no issues found in 22 source files`, `imports ok`, `542 passed in 95.64s`, **exit code 0**. Second clause: `docs/report/profile-notes-A.md` contains a real before/after section ("1. The whole 20 MB transfer": old 60.16/59.59 s vs new 60.51/59.98 s; "3. The profile itself, before and after": 443.1 s -> 436.9 s).
3. **PASS** - `git show HEAD -- tests | wc -l` = **0**: no test file was touched, so nothing was deleted, skipped or loosened. All 542 tests still pass unchanged.
4. **PASS** - Spot checks against `docs/report/throughput-ceiling.md` (the file after `Read:`) and the wire spec: (a) the notes name the same machine as the report (AMD Ryzen 7 4800HS, CPython 3.14.10) and do not claim any link rate above the 50 %-of-row-(e) rule - the profiled run uses a virtual clock and no link rate at all; (b) `encoded_size` is byte-identical to `len(encode_frame)` on 13 frames (STREAM 0 B / 1167 B / large ids, CRYPTO, CLOSE, PING, PADDING 1 and 1200, two ACKs) and raises `ValueError` for negative padding and for an ACK whose `largest` is not the newest range end (`docs/spec/01-wire-format.md` section 5); (c) `varint_size` equals `len(encode_varint(n))` on 9 boundary values and rejects `n < 0` / `n >= 2**62` like `encode_varint`, and `decode_varint` returns the same `(value, pos)` as the generic mask for the 1/2/4/8-byte forms. The three sections of the notes now describe exactly the code in the diff (`frames.py:181`, `varint.py:43-56`, `connection.py:179`).
5. **PASS** - `python tools/check_imports.py` -> `imports ok`, exit code 0. The diff removes an import (`encode_packet`) and adds only `varint_size` from `quiclite.wire.varint`; no `socket`, `asyncio`, `time` or `random` appears in `wire/` or `core/`.
6. **PASS** - Journal sections 1-4 are filled (`grep -c '<FILL>'` = 0). Section 4 has **11** numbered steps, each with a real command and an expected result - the `/tmp/prof20.py` driver, the `cProfile`/`pstats` commands with the expected `134324113 function calls ... 443.134 seconds`, the `make test` (`542 passed`) after each of the three changes, the measure-again step that explicitly says **not** to invent a smaller number, the micro-benchmark and the re-profile with expected call counts (`encode_frame` 34,519; `encode_varint` 138,070). Section 5 records the four real problems (noisy wall clock, the profiler cost of the `pytest` variant, the rejected first version of the notes, and the two wrong doc details).
7. **PASS** - No stray debug `print()` and no secrets in the changed source (`grep -n "print(\|secret\|password\|token"` on the three source files returns nothing, exit code 1); no unrelated source edits - the diff is 3 files, 63 lines, all inside the task's scope. The result section is honest about what was not achieved ("What I did NOT achieve: a visible speed-up of the simulator run", with the reason).

## Required changes

None - APPROVE.

Non-blocking nits (no action needed, do not re-open the task for these):

1. `docs/report/profile-notes-A.md:99` cites `src/quiclite/wire/varint.py:45` for `varint_size`, but the function starts at line 43 (the range check is at 50). The reference still lands in the right function.
2. `docs/report/profile-notes-A.md:135` cites `src/quiclite/core/connection.py:177` for the new datagram line; 177 is the comment, the assignment is at 179.
3. The `_emit_packet` cum-time barely moves (7.759 s -> 7.591 s) because the removed `encode_header` call is too small to see next to the children it contains; the call-count tables are the better evidence and the notes already say so.
