# Review of C-W3-01 - bytes_in_flight accounting and invariants

Reviewer verdict: **CHANGES REQUESTED**

## Checklist

1. **FAIL** - The last commit (`e75541d`) is `B-W3-02: Receive caps in the connection` and contains no C-W3-01 files. The C-W3-01 work is still uncommitted: `tests/unit/recovery/test_recovery_accounting.py`, `progress/journal/C-W3-01.md` and `progress/status.json` are untracked/modified on branch `c/C-W3-01`. `src/quiclite/core/recovery/loss.py` is unchanged, which is allowed because step 3 only requires a fix when a property fails.
2. **PASS** - Run plainly by the reviewer: `pytest tests/unit/recovery/test_recovery_accounting.py` -> `2 passed in 0.63s`, exit 0. `make check` -> ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, imports `ok`, `349 passed in 201.33s`, exit 0.
3. **PASS** - `git diff -- tests` is empty and `git status` shows only the new `tests/unit/recovery/test_recovery_accounting.py`; no existing test was deleted, skipped or loosened.
4. **PASS** - Spot check against `docs/spec/03-algorithms.md` section 6: `on_packet_sent` stores only ack-eliciting packets and does `bytes_in_flight += size`; `on_ack_received`/`detect_lost` subtract the size when a stored packet is popped; the early return when no stored packet is newly acked is `AckResult([], [])`.
5. **PASS** - `make check` ran `python tools/check_imports.py` and printed `imports ok`; the changed test imports only hypothesis and quarantine-free `quiclite` modules.
6. **FAIL** - `progress/journal/C-W3-01.md` still has literal `<FILL>` in sections 2, 3 and 4 (lines 23-30). Sections 1 and 5 are filled, but the journal is not complete and no reproduce-by-hand steps exist.
7. **PASS** - No debug `print()` calls, secrets or unrelated source edits were found in the working tree.

## Required changes

1. `progress/journal/C-W3-01.md` lines 23-30: replace the `<FILL>` markers in sections 2 (files changed), 3 (result) and 4 (reproduce by hand) with the real content. Section 3 must record `pytest tests/unit/recovery/test_recovery_accounting.py` -> `2 passed` and `make check` -> `349 passed`; section 4 must be numbered student steps with the exact commands and expected output.
2. Commit the finished task with message `C-W3-01: bytes_in_flight accounting and invariants`, including `tests/unit/recovery/test_recovery_accounting.py`, `progress/journal/C-W3-01.md`, `progress/status.json` and any files `agentkit.py done` updates. HEAD is currently the unrelated B-W3-02 commit (`e75541d`).
3. Run `python scripts/agentkit.py done C-W3-01` (it will refuse while the journal has `<FILL>`), then push branch `c/C-W3-01` to origin.
