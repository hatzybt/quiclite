# Review: B-W1-02 - RecvStream with offset reassembly

Verdict: CHANGES REQUESTED

## Checklist (PASS/FAIL + proof)

1. **PASS** - `git show --stat HEAD` lists six files, but `git show HEAD -- src tests` shows only the two hand-edited files after `Files:` (`src/quiclite/core/streams/recv_stream.py`, `tests/unit/streams/test_recv_stream.py`); the other four (`docs/manual/STEPS.md`, `progress/PROGRESS.md`, `progress/journal/B-W1-02.md`, `progress/status.json`) are written automatically by the helper's `done` step, as the task loop requires.
2. **PASS** - I ran both `Done when:` commands: `pytest tests/unit/streams/test_recv_stream.py` -> `10 passed in 0.21s`, exit code 0; `make types` -> `Success: no issues found in 22 source files`, exit code 0.
3. **PASS** - `git show HEAD -- tests` shows one new file with 10 tests and only added assertions; grep for `skip`/`xfail` in the changed files found no matches.
4. **PASS** - Spot checks against `docs/spec/03-algorithms.md` section 5: (a) line 32 `start = max(offset, self.read_offset)` ignores bytes before `read_offset`; (b) lines 64-74 compare overlapping bytes and raise `ProtocolError` when they differ; (c) lines 21-25 reject a second/different final size and data past `final_size`; lines 28-29 check the window before storing; lines 48-54 report FIN once when `read_offset == final_size`.
5. **PASS** - `python tools/check_imports.py` -> `imports ok`, exit code 0; `recv_stream.py` imports only `ProtocolError` and `ReceiveWindowExceeded` from `quiclite.wire.errors` (line 4).
6. **PASS** - Journal sections 1-4 are filled; section 4 has 6 numbered steps, two fenced blocks of real terminal commands and an expected result for every step, so a student can follow it.
7. **PASS** - Grep for `print(`, `secret`, `password`, `socket`, `asyncio`, `import time`, `import random` in the two changed files found no matches, and the only hand-edited files are the two from the task.

## Required changes

1. `src/quiclite/core/streams/recv_stream.py:30-34` - Move `self.final_size = end` (lines 30-31) to AFTER the `self._store(...)` call (lines 33-34). A frame with `fin=True` whose overlapping bytes conflict raises `ProtocolError` from `_store`, but `final_size` has already been changed, so the rejected frame still mutates stream state and contradicts the docstring on line 19 ("raising before storing anything if it is invalid"). Proof (run at HEAD): after `on_frame(0, b"abc", False)`, `on_frame(1, b"XYZ", True)` raises `ProtocolError`, yet `stream.final_size` reads back as `4` and `stream.read()` returns `(b'abc', False)`. With the assignment after `_store`, the rejected frame leaves `final_size` as `None`.

No other changes required. The 300-case randomized reassembly spot check (shuffled, duplicated, overlapping chunks plus an empty FIN) delivered byte-exact data with FIN reported exactly once.
