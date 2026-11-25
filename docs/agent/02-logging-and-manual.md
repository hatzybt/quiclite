# Logging and the student manual

Two goals: (1) the team can see what happened and when; (2) a student with NO AI can rebuild the whole project by following `docs/manual/STEPS.md`. That file is built from the "Reproduce by hand" section of every finished task, so write that section as if teaching a classmate.

## What goes where
| What | Where | How |
| --- | --- | --- |
| each step you take | journal "Step log" | `python scripts/agentkit.py log "STEP 3: wrote encode_varint in wire/varint.py (1-byte and 2-byte cases)"` |
| every command + exit code + output | journal "Step log" (automatic) | `python scripts/agentkit.py run -- <command>` |
| problems and fixes | journal section 5 | by hand, template in 04-when-stuck.md |
| the how-to for students | journal section 4, then copied to `docs/manual/STEPS.md` by `done` | by hand |
| a design decision that changes a contract | `docs/adr/NNNN-title.md` | `python scripts/agentkit.py adr "title"` then fill it in (role A only) |

## Rules for good log lines
- Start with `STEP n:` and say WHAT, WHERE (file) and WHY. One line is enough.
- Bad: `did stuff`, `fixed it`, `tests pass`. Good: `STEP 4: made decode_varint raise DecodeError when buf is too short (test_truncated failed before)`.
- Log BEFORE a risky action too (`about to refactor X, last green commit abc123`).
- Never paste secrets. Never paste more than 40 lines of output (the `run` command already trims).
- Never invent output. If a command was not run, say so.

## Rules for "4. Reproduce by hand"
It must contain: (a) at least 3 numbered steps (`1.`, `2.`, `3.`), (b) at least one fenced code block with real commands, (c) for each step the reason in one sentence, (d) the expected result (what the student should see), (e) the key idea of the code in 2-5 sentences (not the whole file; point to the file path for the finished version). Do not write "ask the AI". Do not rely on the agent's tools: write commands the student can type in a terminal.

## A complete example (task A-W1-06, varint codec)
```
## 1. Goal in my own words
Write encode_varint, decode_varint and varint_size in wire/varint.py. A varint stores a number in 1, 2, 4 or 8 bytes; the top two bits of the first byte say which size. Bad input must raise DecodeError, not crash.

## 2. Files changed
- src/quiclite/wire/varint.py: implemented the three functions
- tests/unit/wire/test_varint.py: new, 9 tests (known answers, round trip, truncated input, limits)

## 3. Result
All 9 tests pass (`9 passed in 0.12s`). `make check` passes. The 7 known answers from docs/spec/01-wire-format.md section 2 are in the tests.

## 4. Reproduce by hand
1. Read docs/spec/01-wire-format.md section 2. Why: it gives the exact bit layout and 7 known answers to test against.
2. Write the tests first in tests/unit/wire/test_varint.py (one test per known answer, plus a truncated-input test). Why: the tests tell you when the code is right.
3. Run the tests and watch them fail:
   ```
   pytest tests/unit/wire/test_varint.py -q
   ```
   Expected: failures with NotImplementedError.
4. Implement the functions in src/quiclite/wire/varint.py. Key idea: pick the size from the number (<64 -> 1 byte, <16384 -> 2 bytes, <2^30 -> 4 bytes, else 8 bytes), set the top two bits to 00/01/10/11, write big-endian. To decode, read the first byte, mask off the top two bits, read the remaining bytes.
5. Run the tests again. Expected: `9 passed`.
6. Run everything: `make check`. Expected: no errors.
```

## A complete step-log example
```
### [2026-11-24 10:02:11] RUN: pytest tests/unit/wire/test_varint.py -q
exit code: 1
(...trimmed output...)
- [2026-11-24 10:03:40] STEP 4: decode_varint returned wrong new_pos for 2-byte numbers; the position must advance by the length, not by 1
### [2026-11-24 10:04:02] RUN: pytest tests/unit/wire/test_varint.py -q
exit code: 0
```
