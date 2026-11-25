# Coding rules (short on purpose)

## Language and tools
- Python >= 3.10. Do not use features newer than 3.10.
- Allowed packages: see rule 7 in AGENTS.md. Everything else: no.
- Format and lint with `ruff` (`make lint`). Type-check `wire/` and `core/` with `mypy --strict` (`make types`).

## The Sans-I/O rule (most important rule of the project)
`src/quiclite/wire/` and `src/quiclite/core/` are pure state machines:
- no `socket`, `asyncio`, `time`, `random`, threads, files, or `print`;
- the current time is an argument (`now: float`); randomness is an argument (`rng`);
- logging goes through the optional `qlog` callback.
Only `src/quiclite/io/`, `tools/`, `bench/` and `tests/` may touch the network, the clock or files.

## Style
- Type hints on every function. Small functions (aim for under 40 lines). One job per function.
- A one-line docstring on every public class and function (what it does, not how).
- Names are clear words, not abbreviations: `bytes_in_flight`, not `bif`.
- Use `dataclass` for plain data. No global mutable state. No wildcard imports.
- Raise the project errors from `quiclite.wire.errors`. Never use `assert` for input checking (input can be bad on purpose); `assert` is for "this can never happen" and for test checks.
- Do not catch bare `except:` or `except Exception:` in `src/`.

## Tests
- pytest only. Files are named `test_<thing>.py`; tests `test_<what>_<expected result>()`.
- Every test is deterministic: use `random.Random(seed)`, never the global `random`, never real time or sleeps in `core/` tests.
- Write the test first when you can: run it, see it fail, then make it pass.
- Property tests use `hypothesis`; put `@settings(max_examples=..., deadline=None)` on them.
- A test must not depend on the order tests run in.
- Never loosen an assertion to get green. Fix the code or ask (04-when-stuck.md).

## Files and git
- Edit only files named in your task's `Files:` line. Create new files only if they are listed.
- Commit message: `<ID>: <task title>`. Small commits. Never commit `.venv`, caches or large result dumps.
- Branch per task: `<role-lowercase>/<ID>`.

## Debug recipe (when a test fails)
1. Read the LAST lines of the error first. 2. Make the failure smaller (one packet, one stream, one seed). 3. Add a `log` line saying what you think is wrong. 4. Change one thing. 5. Run the same test again. 6. Repeat at most 3 times, then 04-when-stuck.md.
For simulator failures, the seed is the replay key: rerun with the same seed and the failure repeats exactly.
