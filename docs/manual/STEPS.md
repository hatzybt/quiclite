# STEPS - the project, task by task

<!-- This file is appended to by `python scripts/agentkit.py done <ID>`. Do not edit by hand. -->

## A-W1-01 - Project config files
_Finished: 2026-11-25 14:05:13_

**Files**
- `pyproject.toml`: new. Package `quiclite` 0.1.0, Python >= 3.10, `cryptography>=42`; extras `dev`, `bench`, `demo`; setuptools>=68 with `src` layout; pytest, ruff and mypy settings.
- `Makefile`: new. Targets `setup`, `lint`, `types`, `imports`, `test`, `check` (runs the first four in that order), `bench`, `soak`.
- `.gitignore`: new. Ignores `.venv/`, `__pycache__/`, `*.egg-info/`, `.mypy_cache/`, `.ruff_cache/`, `.pytest_cache/`, `progress/.current`.
- `docs/manual/00-environment.md`: new. Student guide: OS/Python used, every setup command with expected output and why, how `make check` works, WSL2 note, common problems.
- `progress/journal/A-W1-01.md`: this journal (helper script + my notes).
- `progress/status.json`: updated by the helper script (`start`).

Not committed on purpose: the empty `src/` directory (git cannot store empty directories; task A-W1-02 fills it) and the local `.idea/` folder of the editor (not part of the project).

**What to do**
Run everything from the repository root (the folder with `AGENTS.md` and `Makefile`). You need Linux (or WSL2 on Windows), Python >= 3.10, `make` and internet for the first install.

1. Check your Python.
   ```
   python --version
   ```
   Expected: `Python 3.10` or newer (here `Python 3.14.10`). Why: the package declares `requires-python = ">=3.10"`.

2. Create the virtual environment.
   ```
   python -m venv .venv
   ```
   Expected: no output; a `.venv/` folder appears. Why: keeps project packages away from the system Python. Git ignores `.venv/`.

3. Activate it.
   ```
   source .venv/bin/activate
   ```
   Expected: your prompt starts with `(.venv)`. Why: `python`, `pip` and `make` now use the project Python.

4. Make sure the source folder exists.
   ```
   mkdir -p src
   ```
   Expected: no output. Why: `pyproject.toml` uses the `src` layout, and setuptools stops with `error in 'egg_base' option: 'src' does not exist or is not a directory` when `src/` is missing. Task A-W1-02 fills it; `mkdir -p` is safe to repeat.

5. Install everything.
   ```
   make setup
   ```
   This runs `python -m pip install -e ".[dev,bench,demo]"`. Expected last lines: `Successfully installed ... cryptography-50.0.2 ... pytest-9.2.0 ... hypothesis-6.170.17 ... ruff-0.17.6 ... mypy-2.4.1 ... matplotlib-3.11.2 ... rich-15.0.0 ...`. Why: installs the package in editable mode plus all dev/bench/demo tools.

6. Check the list of packages.
   ```
   python -m pip list
   ```
   Expected: the tools from step 5 are listed, and `quiclite 0.1.0` shows the repo folder under "Editable project location". Why: proves the install really happened.

7. Check imports.
   ```
   python -c "import cryptography, pytest, hypothesis; print('ok')"
   ```
   Expected: `ok`. Why: proves Python can load the three most important packages.

8. Run the project checks.
   ```
   make check
   ```
   It runs `ruff check .`, then `mypy`, then `python tools/check_imports.py`, then `pytest`, and stops at the first failure. Expected right after A-W1-01: it fails (see section 5), because later tasks add `tools/check_imports.py`, `tests/` and `src/quiclite/wire` + `src/quiclite/core`. When those exist, `make check` exits 0. You can also run one part alone: `make lint`, `make types`, `make imports`, `make test`.

9. Leave the environment.
   ```
   deactivate
   ```
   Expected: `(.venv)` disappears from the prompt.

---

## A-W1-02 - Package tree and stub files
_Finished: 2026-11-25 14:49:32_

**Files**
- src/quiclite/wire/__init__.py: new, empty package marker
- src/quiclite/core/__init__.py: new, empty package marker
- src/quiclite/io/__init__.py: new, empty package marker
- src/quiclite/wire/errors.py: new, contract block (error classes + codes)
- src/quiclite/wire/varint.py: new, contract block (encode/decode/size stubs)
- src/quiclite/wire/header.py: new, contract block (Header dataclass + codec stubs)
- src/quiclite/wire/frames.py: new, contract block (frame dataclasses + codec stubs)
- src/quiclite/core/interfaces.py: new, contract block (Config, SentPacket, events, Protocols)
- src/quiclite/core/connection.py: new, contract block (Connection sans-I/O surface)
- src/quiclite/core/ack_tracker.py: new, contract block (AckTracker stubs)
- src/quiclite/core/streams/__init__.py: new, contract block (re-exports StreamManager)
- src/quiclite/core/streams/manager.py: new, contract block (StreamManager stubs, owner B)
- src/quiclite/core/streams/send_stream.py: new, docstring + future import (owner B helper)
- src/quiclite/core/streams/recv_stream.py: new, docstring + future import (owner B helper)
- src/quiclite/core/recovery/__init__.py: new, contract block (re-exports Recovery)
- src/quiclite/core/recovery/loss.py: new, contract block (Recovery stubs, owner C)
- src/quiclite/core/recovery/rtt.py: new, docstring + future import (owner C helper)
- src/quiclite/core/recovery/sent_packets.py: new, docstring + future import (owner C helper)
- src/quiclite/core/recovery/newreno.py: new, docstring + future import (owner C helper)
- src/quiclite/core/crypto/__init__.py: new, contract block (re-exports Handshake, PacketKeys, derive_keys)
- src/quiclite/core/crypto/aead.py: new, contract block (PacketKeys stubs, owner D)
- src/quiclite/core/crypto/keys.py: new, contract block (derive_keys stub, owner D)
- src/quiclite/core/crypto/handshake.py: new, contract block (Handshake stubs, owner D)
- src/quiclite/io/endpoint.py: new, docstring + future import (owner D)
- src/quiclite/io/api.py: new, docstring + future import (owner D)
- src/quiclite/io/clock.py: new, docstring + future import (owner D)
- tools/__init__.py: new, docstring + future import
- tools/lossy_proxy.py: new, docstring + future import
- tools/sim/__init__.py: new, docstring + future import
- tools/sim/clock.py: new, docstring + future import
- tools/sim/link.py: new, docstring + future import
- tools/sim/runner.py: new, docstring + future import
- tools/apps/__init__.py: new, docstring + future import
- tools/tcp_baseline/__init__.py: new, docstring + future import
- tools/netem/README.md: new, one line "netem scripts go here"
- bench/run.py: new, docstring, future import, main() raising NotImplementedError
- bench/plot.py: new, docstring, future import, main() raising NotImplementedError
- bench/scenarios/.gitkeep: new, empty placeholder
- bench/results/.gitkeep: new, empty placeholder
- tests/unit/wire/.gitkeep: new, empty placeholder
- tests/unit/streams/.gitkeep: new, empty placeholder
- tests/unit/recovery/.gitkeep: new, empty placeholder
- tests/unit/crypto/.gitkeep: new, empty placeholder
- tests/sim/.gitkeep: new, empty placeholder
- tests/e2e/.gitkeep: new, empty placeholder
- src/quiclite/__init__.py: already present and empty from A-W1-01, left unchanged

**What to do**
1. Read `docs/spec/02-contracts.md`. Why: it is the frozen API; the stub files must match it exactly, so never invent a parameter name.
2. Work from the repo root and create the directory tree and the empty files. Why: Python needs `__init__.py` to treat folders as packages, and Git needs a `.gitkeep` to keep empty folders.
   ```
   mkdir -p src/quiclite/{wire,core/streams,core/recovery,core/crypto,io} \
            tools/{sim,apps,tcp_baseline,netem} bench/{scenarios,results} \
            tests/{unit/wire,unit/streams,unit/recovery,unit/crypto,sim,e2e}
   touch src/quiclite/__init__.py src/quiclite/wire/__init__.py \
         src/quiclite/core/__init__.py src/quiclite/io/__init__.py \
         bench/scenarios/.gitkeep bench/results/.gitkeep \
         tests/unit/{wire,streams,recovery,crypto}/.gitkeep \
         tests/{sim,e2e}/.gitkeep
   ```
   Expected: no output; the empty files exist.
3. For each file with a `# FILE: <path>` block in the spec, create that path and copy the block exactly, dropping only the `# FILE:` line. Why: the signatures and even the docstrings are pinned and will be checked later by `inspect.signature`. There are 15 such blocks: 4 in `wire/`, 3 directly in `core/`, `streams/manager.py` + `streams/__init__.py`, `recovery/loss.py` + `recovery/__init__.py`, 3 in `crypto/` + `crypto/__init__.py`.
4. For every other `.py` file named in the task, write a one-line module docstring plus `from __future__ import annotations`. Why: a stub must import cleanly without pretending to implement anything. The bench scripts additionally need:
   ```
   def main() -> None:
       raise NotImplementedError

   if __name__ == "__main__":
       main()
   ```
   Write `tools/netem/README.md` with the single line `netem scripts go here`.
5. Check that every module imports. Why: an import error in a stub would block every other role.
   ```
   python -c "import pkgutil, quiclite; [__import__(m.name) for m in pkgutil.walk_packages(quiclite.__path__, 'quiclite.')]; print('all imports ok')"
   ```
   Expected: `all imports ok`.
6. Run the two quality gates:
   ```
   make lint
   make types
   ```
   Expected: `All checks passed!` and `Success: no issues found in 22 source files`.
7. Optional full check: `make check`. Expected on a fresh tree: lint and types pass, then it fails at `python tools/check_imports.py` with "No such file or directory", because that script belongs to a later task. Do not create it from this task.

Key idea: these files are a skeleton, not an implementation. Function bodies stay `raise NotImplementedError` (with two exceptions already written in the spec: `encode_frames` and the `PacketKeys`/dataclass declarations), so the frozen signatures exist while owners A–E fill in the real logic in later tasks. Re-export `__init__.py` files let callers write `from quiclite.core.crypto import Handshake`. The finished versions of all stubs are in the paths listed above and in `docs/spec/02-contracts.md`.

---

## A-W1-03 - CI workflow and the import-check script
_Finished: 2026-11-25 15:56:33_

**Files**
- tools/check_imports.py: new script that parses .py files with ast and flags forbidden top-level imports (socket, asyncio, time, random); prints each violation as `<path>:<line>: forbidden import <name>` and exits 1, else prints "imports ok" and exits 0.
- tests/unit/test_check_imports.py: new pytest file with 3 tmp_path tests that call the script through subprocess.run (clean file, `import time`, `from random import Random`).
- .github/workflows/ci.yml: new GitHub Actions workflow running lint/types/imports/test on Python 3.10 and 3.12 for push and pull_request.

**What to do**
1. Install dev tools once: `python -m pip install -e ".[dev]"`.
2. Check the real source tree:
   `python scripts/agentkit.py run -- python tools/check_imports.py`
   Expected: prints `imports ok`, exit code 0. Why: wire/ and core/ import none of the forbidden modules.
3. Run the new tests:
   `python scripts/agentkit.py run -- pytest tests/unit/test_check_imports.py`
   Expected: `3 passed`, exit code 0. Why: the clean file passes while `import time` and `from random import Random` each fail.
4. Run both required final checks (each must exit 0):
   `python scripts/agentkit.py run -- pytest tests/unit/test_check_imports.py`
   `python scripts/agentkit.py run -- make imports`
   Expected for `make imports`: prints `python tools/check_imports.py` then `imports ok`, exit code 0.
5. Run the whole gate:
   `python scripts/agentkit.py run -- make check`
   Expected: `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, `3 passed`, exit code 0.
6. See a violation by hand (optional): make a temp dir with `bad.py` containing `import time`, then run `python tools/check_imports.py <temp dir>`. Expected: a line like `<temp dir>/bad.py:1: forbidden import time`, exit code 1. Why: the script reports the file, line number and forbidden module name for every hit.

Real commands (copy/paste in order):
```bash
python scripts/agentkit.py run -- python tools/check_imports.py
python scripts/agentkit.py run -- pytest tests/unit/test_check_imports.py
python scripts/agentkit.py run -- make imports
python scripts/agentkit.py run -- make check
```

---

## A-W1-04 - CODEOWNERS and team setup (human steps inside)
_Finished: 2026-11-25 16:14:39_

**Files**
- `CODEOWNERS` (new): 21 lines, one path per line, all with placeholder handles. A owns 9 paths (wire/, connection.py, interfaces.py, ack_tracker.py, tests/unit/wire/, docs/, pyproject.toml, Makefile, CODEOWNERS), B owns 2 (streams/ and its tests), C owns 2 (recovery/ and its tests), D owns 3 (crypto/, io/, tests/unit/crypto/), E owns 5 (tools/, tests/sim/, tests/e2e/, bench/, .github/). A short comment at the top says the handles are placeholders.
- `docs/manual/01-team-setup.md` (new): the human steps. Step 1 replaces `@HANDLE_A`...`@HANDLE_E` with real GitHub usernames (editor or `sed`, then `grep HANDLE CODEOWNERS` must print nothing). Step 2 adds the `main` branch rule in GitHub Settings > Branches: require a pull request, 1 approval, CI status checks, review from Code Owners. Step 3 checks it with a small pull request. The reviewer table (A by C, B by A, C by B, D by E, E by D) is at the top.
- `progress/journal/A-W1-04.md` (new): this journal.
- `progress/status.json` (modified by `agentkit.py start`/`done`, not by hand).

**What to do**
You need: the repository, git, and (for the last step) admin rights on the GitHub repository. Run everything from the repository root.

1. Check that you start clean and make a branch.
   ```bash
   git status --short
   git switch -c a/A-W1-04
   ```
   Expected: the first command prints nothing (no changed files). The second prints `Switched to a new branch 'a/A-W1-04'`.
   Why: every task gets its own branch, so `main` stays clean.

2. Create the file `CODEOWNERS` (no extension) in the repository root. Start with a comment saying the handles are placeholders, then write one line per path: the path, spaces, then the owner handle. The full list is:
   ```text
   /src/quiclite/wire/            @HANDLE_A
   /src/quiclite/core/connection.py @HANDLE_A
   /src/quiclite/core/interfaces.py @HANDLE_A
   /src/quiclite/core/ack_tracker.py @HANDLE_A
   /tests/unit/wire/              @HANDLE_A
   /docs/                         @HANDLE_A
   /pyproject.toml                @HANDLE_A
   /Makefile                      @HANDLE_A
   /CODEOWNERS                    @HANDLE_A
   /src/quiclite/core/streams/    @HANDLE_B
   /tests/unit/streams/           @HANDLE_B
   /src/quiclite/core/recovery/   @HANDLE_C
   /tests/unit/recovery/          @HANDLE_C
   /src/quiclite/core/crypto/     @HANDLE_D
   /src/quiclite/io/              @HANDLE_D
   /tests/unit/crypto/            @HANDLE_D
   /tools/                        @HANDLE_E
   /tests/sim/                    @HANDLE_E
   /tests/e2e/                    @HANDLE_E
   /bench/                        @HANDLE_E
   /.github/                      @HANDLE_E
   ```
   Why: GitHub reads this file to know who must review a pull request. A trailing `/` means the whole folder; a path with a file name means that one file.

3. Check the list.
   ```bash
   grep -c HANDLE CODEOWNERS
   awk '!/^#/ && NF {print $1}' CODEOWNERS | wc -l
   ```
   Expected: `21` and `21`.
   Why: 21 paths, each with one placeholder handle. If the numbers differ, a line is missing or a comment line has no `#`.

4. Create `docs/manual/01-team-setup.md` and write three sections:
   - Step 1: replace each `@HANDLE_X` with the real GitHub username (by hand or with `sed -i 's/@HANDLE_A/realname/g' CODEOWNERS`), then `grep HANDLE CODEOWNERS` must print nothing.
   - Step 2: on GitHub open Settings > Branches (or Rules), add a rule for `main` with: require a pull request, 1 approval, require status checks (the CI job) to pass, require review from Code Owners.
   - Step 3: open a small pull request and check that the right reviewer is requested and the merge button stays grey until the checks pass.
   Also add the reviewer table: A reviewed by C, B by A, C by B, D by E, E by D.
   Why: the task cannot be finished by code; a human must do these clicks, so they must be written down in simple words.

5. Run the task's `Done when` checks.
   ```bash
   test -f CODEOWNERS && echo ok1
   test -f docs/manual/01-team-setup.md && echo ok2
   ```
   Expected: `ok1` then `ok2`, exit code 0 for both.
   Why: the task is only done when both files exist.

6. Run the whole project check.
   ```bash
   make check
   ```
   Expected: `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, `3 passed`, exit code 0.
   Why: it proves the new files did not break lint, types, imports or tests.

7. Commit on the branch.
   ```bash
   git add -A
   git commit -m "A-W1-04: CODEOWNERS and team setup (human steps inside)"
   ```
   Expected: a commit is created; `git status --short` prints nothing afterwards.

8. Human part (once, by the repo admin): follow `docs/manual/01-team-setup.md` steps 1-3, then tell the team that `main` is protected.

---

## A-W1-05 - errors.py check and package exports
_Finished: 2026-11-25 16:47:47_

**Files**
- src/quiclite/wire/errors.py: not changed - it already matched the contract exactly.
- tests/unit/wire/test_errors.py: new - subclass tests for the four error types and value checks for the `ERR_*` constants.
- progress/journal/A-W1-05.md: filled in by the helper script and by me.
- progress/status.json: updated by `agentkit.py start` / `done` (not edited by hand).

**What to do**
1. Open `src/quiclite/wire/errors.py` and `docs/spec/02-contracts.md`.
   Expected: the `wire/errors.py` block in the contract and the file have the same
   class names, docstrings and `ERR_*` names. Why: we may not rename or add anything.
2. Open `docs/spec/01-wire-format.md`, section 7 "Error codes".
   Expected: `0` NO_ERROR, `1` INTERNAL_ERROR, `2` PROTOCOL_VIOLATION,
   `3` FLOW_CONTROL_ERROR, `4` HANDSHAKE_FAILED, `0x100` IDLE_TIMEOUT (local only).
   Why: the test must use the spec numbers, not numbers we invent.
3. Create the folder if it is missing: `mkdir -p tests/unit/wire`.
4. Create `tests/unit/wire/test_errors.py` with these tests:
   - a parametrized test that asserts `issubclass(error_class, QuicLiteError)` for
     `DecodeError`, `AuthError`, `ProtocolError`, `ReceiveWindowExceeded`;
   - a test that `QuicLiteError` is an `Exception`;
   - a test that each `ERR_*` constant equals the number from step 2;
   - a test that the six codes are all different.
5. Run the test file and then the whole check:

```bash
python scripts/agentkit.py run -- pytest tests/unit/wire/test_errors.py
python scripts/agentkit.py run -- make check
```

Expected: the first command prints `7 passed` and exit code 0. The second prints
`All checks passed!`, `Success: no issues found`, `imports ok`, `10 passed` and
exit code 0.

---

## A-W1-06 - Varint codec
_Finished: 2026-11-25 17:01:33_

**Files**
- src/quiclite/wire/varint.py: replaced the three `NotImplementedError` stubs with the RFC 9000 section 16 codec (`encode_varint`, `decode_varint`, `varint_size`) and added the `DecodeError` import.
- tests/unit/wire/test_varint.py: new file with 38 spec-derived test cases (7 known answers for encode and decode, 8 boundary round trips, 2 out-of-range values, 4 truncated buffers, pos offset, non-minimal encoding, 8 `varint_size` checks).
- progress/status.json and progress/journal/A-W1-06.md were changed by the agentkit helper (`start`, `log`, `run`, `done`), not hand-edited. No other file was touched.

**What to do**
1. Check the ground. In `/home/hatzy/Projects/quiclite` run:
   ```bash
   python --version
   git status --short
   git branch --show-current
   ```
   Expected: Python 3.x, a clean-enough tree (only helper progress files may be modified from the previous task), branch `main`. Why: do not stomp on someone else's changes.
2. Get on the task branch (it was created for this task):
   ```bash
   git switch a/A-W1-06
   ```
   If that branch does not exist yet, use `git switch -c a/A-W1-06`. Expected: `Đã chuyển đến nhánh 'a/A-W1-06'` or `Switched to branch 'a/A-W1-06'`. Why: each task gets its own branch so commits stay separate.
3. Read the pinned rules: `docs/spec/01-wire-format.md` section 2. The first byte's top 2 bits give the length: `00` -> 1 byte (0..63), `01` -> 2 bytes (0..16383), `10` -> 4 bytes (0..2^30-1), `11` -> 8 bytes (0..2^62-1). Everything is big-endian; the encoder must use the smallest form; `n < 0` or `n >= 2**62` is a `ValueError`; a truncated varint is a `DecodeError`; non-minimal encodings are accepted; `decode_varint(buf, pos)` returns `(value, new_pos)`; `varint_size(n) == len(encode_varint(n))`. Why: the spec wins over any guess.
4. Write the tests BEFORE the code as `tests/unit/wire/test_varint.py`. Use `pytest.mark.parametrize` with these seven `(n, bytes)` known answers: `0 -> 00`, `63 -> 3f`, `64 -> 40 40`, `16383 -> 7f ff`, `16384 -> 80 00 40 00`, `494878333 -> 9d 7f 3e 7d`, `151288809941952652 -> c2 19 7c 5e ff 14 e8 8c`; assert both `encode_varint(n) == wire` and `decode_varint(wire) == (n, len(wire))`. Also test round trips for `0, 63, 64, 16383, 16384, 2**30-1, 2**30, 2**62-1`, `ValueError` for `-1` and `2**62`, `DecodeError` for `b""`, `b"\x40"`, `b"\x80\x00"`, `b"\xc0\x00\x00\x00"`, `decode_varint(b"\x00\x05", 1) == (5, 2)`, non-minimal `decode_varint(b"\x40\x05") == (5, 2)`, and `varint_size(n) == len(encode_varint(n))`. Import `DecodeError` from `quiclite.wire.errors`. Why: tests encode the spec, so they must exist before the implementation.
5. Watch them fail (the local shell needs the project venv on PATH; agentkit records the exact command after `--`):
   ```bash
   env PATH="/home/hatzy/Projects/quiclite/.venv/bin:$PATH" python scripts/agentkit.py run -- pytest tests/unit/wire/test_varint.py
   ```
   Expected: exit code 1, summary `38 failed in 0.26s`, failures are `NotImplementedError` from the stubs. Why: proves the tests actually exercise the missing code.
6. Implement `src/quiclite/wire/varint.py`. For `encode_varint`, reject `n < 0 or n >= 1 << 62`, then pick the first form that fits and OR in its prefix: `n < 1<<6` -> `bytes((n,))`; `n < 1<<14` -> `(n | 0x4000).to_bytes(2, "big")`; `n < 1<<30` -> `(n | 0x80000000).to_bytes(4, "big")`; else `(n | 0xC000000000000000).to_bytes(8, "big")`. For `decode_varint(buf, pos=0)`, raise `DecodeError` if `pos < 0 or pos >= len(buf)`; set `prefix = buf[pos] >> 6`, `length = 1 << prefix` (so 1, 2, 4, 8); raise `DecodeError` if `pos + length > len(buf)`; else return `(raw & ((1 << (8*length - 2)) - 1), pos + length)` where `raw = int.from_bytes(buf[pos:pos+length], "big")`. Do not check for minimality. For `varint_size(n)`, return `len(encode_varint(n))`. Why: the OR-ed prefix bits are the top 2 bits and the mask removes them; the prefix itself tells how many bytes to read.
7. Re-run the unit tests:
   ```bash
   env PATH="/home/hatzy/Projects/quiclite/.venv/bin:$PATH" python scripts/agentkit.py run -- pytest tests/unit/wire/test_varint.py
   ```
   Expected: `38 passed in 0.13s`, exit code 0. Why: the implementation must satisfy the untampered tests.
8. Run the final checks, one at a time:
   ```bash
   env PATH="/home/hatzy/Projects/quiclite/.venv/bin:$PATH" python scripts/agentkit.py run -- make types
   env PATH="/home/hatzy/Projects/quiclite/.venv/bin:$PATH" python scripts/agentkit.py run -- make check
   ```
   Expected: `make types` -> `Success: no issues found in 22 source files`; `make check` -> `All checks passed!`, mypy success, `imports ok`, `48 passed in 0.24s`; both exit code 0. Why: types, lint, import rules and the whole suite must stay green.
9. Check what you changed and close the task:
   ```bash
   git status --short
   python scripts/agentkit.py done A-W1-06
   ```
   Expected: only the two task files plus helper-managed progress files show as changed; `done` prints `DONE`. Then commit with `git add -A` and `git commit -m "A-W1-06: Varint codec"`. Why: the helper verifies the journal was filled, and the commit records the work.

---

## A-W1-07 - Header and packet codec
_Finished: 2026-11-25 22:15:22_

**Files**
- src/quiclite/wire/header.py: implemented encode_header, encode_packet and decode_packet; added ValueError checks for bad flags, wrong CID length and pn outside 0..2**64-1, and DecodeError checks for short packets and bad flags on decode
- tests/unit/wire/test_header.py: new, 15 tests (17-byte size, exact layout, round trips, max pn, short packet, bad flags, wrong cid length, pn out of range)

**What to do**
1. Read `docs/spec/01-wire-format.md` section 3. Why: it fixes the layout - byte 0 flags (0x01 or 0x02), bytes 1..8 the CID, bytes 9..16 the packet number, all big-endian, `HEADER_LEN = 17`.
2. Write the tests first in `tests/unit/wire/test_header.py`: exact 17-byte size, the exact byte layout, a round trip, a packet shorter than 17 bytes, flags 0x00/0x03/0xff, pn `2**64 - 1`, a CID that is not 8 bytes, and a pn out of range. Why: each test is one sentence from the task, so you can see which rule is broken.
3. Run the tests and watch them fail with `NotImplementedError`:
   ```
   pytest tests/unit/wire/test_header.py -q
   ```
   Expected: 15 failures, all `NotImplementedError`.
4. Implement the three functions in `src/quiclite/wire/header.py`. Key idea: `encode_header` returns `bytes((flags,)) + cid + pn.to_bytes(8, "big")` after checking the arguments; `encode_packet` just adds the payload; `decode_packet` checks the length is at least 17 and the flags are 0x01 or 0x02 (else `DecodeError`), then reads `data[1:9]` as the CID and `int.from_bytes(data[9:17], "big")` as the pn. The body is everything after byte 16.
5. Run the tests again. Expected: `15 passed`.
6. Run the type check and the full check:
   ```
   make types
   make check
   ```
   Expected: `Success: no issues found in 22 source files`, then ruff/mypy/import check ok and `63 passed`.

---

## A-W1-08 - Frame encoders
_Finished: 2026-11-25 23:54:20_

**Files**
- src/quiclite/wire/frames.py: implemented `encode_frame`, `encoded_size`,
  `is_ack_eliciting` and the private `_validate_ack` helper (`decode_frames`
  is still a stub for a later task).
- tests/unit/wire/test_frames_encode.py: new, 31 tests (exact spec bytes,
  encoded sizes, UTF-8 reason length, ACK range rules, ack-eliciting, plus a
  1-byte and a 2-byte ACK delay case).
- docs/agent/tasks/A-wire-core.md: one-time, human-approved fix of the A-W1-08
  example: 100 is `40 64` (2-byte varint), and a `delay_us=5` one-byte ACK
  example was added. No spec file changed.

**What to do**
1. Read `docs/spec/01-wire-format.md` section 5 (frames) and section 2
   (varint). Why: section 5 gives each type byte and field order; section 2
   says a varint uses the smallest form, so one byte holds only 0..63 and 100
   must be written as `40 64` (prefix `01` in the top bits, then the value).
2. Write the tests first in `tests/unit/wire/test_frames_encode.py`: a table
   `frame -> exact bytes` (PING, PADDING, STREAM, STREAM+FIN, CRYPTO,
   CONNECTION_CLOSE, ACK with a 2-byte delay, ACK with a 1-byte delay), a
   size test, an ack-eliciting test, and ACK-rule rejection tests. Why: the
   table pins the wire format byte by byte, so a wrong prefix or field order
   is caught immediately.
3. Run the tests and watch them fail:
   ```
   pytest tests/unit/wire/test_frames_encode.py -q
   ```
   Expected: every test fails with `NotImplementedError` (the stubs are empty).
4. Implement `encode_frame` in `src/quiclite/wire/frames.py`. Key idea: check
   the frame type, write the type byte (`0x09` instead of `0x08` when
   `fin=True`), then write each number with `encode_varint` and append the
   payload bytes last. Before an ACK, `_validate_ack` checks 1..64 ranges,
   `start <= end`, newest-first with a real gap, and
   `ranges[0].end == largest`; it raises `ValueError` when broken.
   `encoded_size` is `len(encode_frame(frame))`, and `is_ack_eliciting` is an
   `isinstance` check for STREAM, CRYPTO and PING.
5. Run the tests again:
   ```
   pytest tests/unit/wire/test_frames_encode.py -q
   ```
   Expected: `31 passed`.
6. Run the type check and the full gate:
   ```
   make types
   make check
   ```
   Expected: `Success: no issues found in 22 source files`, then
   `All checks passed!`, `imports ok` and `94 passed`.

---

## A-W1-09 - Frame decoder
_Finished: 2026-11-26 11:47:22_

**Files**
- src/quiclite/wire/frames.py: implemented `decode_frames` (imports `decode_varint` and `DecodeError`); parses every frame type, collapses padding runs, validates ACK ranges, checks lengths before slicing.
- tests/unit/wire/test_frames_decode.py: new tests for round trips, padding collapse, ordering, unknown type, truncation, broken ACK ranges and invalid UTF-8 close reason.
- progress/journal/A-W1-09.md: this journal.
- progress/status.json: written by the helper script.

**What to do**
1. Check you are on the right branch: `git branch --show-current` should print `a/A-W1-09`. If not, run `git switch a/A-W1-09`.
2. Read spec section 5 (`docs/spec/01-wire-format.md`) so you know each type byte and field order.
3. Open `src/quiclite/wire/frames.py` and look at `decode_frames`. It keeps a `pos` cursor, reads one type byte, then uses `decode_varint(buf, pos)` for every number. Before slicing `length` bytes it checks `length > end - pos` and raises `DecodeError`, so it never reads past the buffer.
4. Run only the decoder tests. Expected: all tests pass, exit code 0.
5. Run all wire tests. Expected: 110 passed, exit 0.
6. Run the type checker. Expected: `Success: no issues found in 22 source files`, exit 0.
7. Run the full gate. Expected: ruff/mypy/imports pass and 113 tests pass, exit 0.

```bash
git branch --show-current
python scripts/agentkit.py run -- pytest tests/unit/wire/test_frames_decode.py -q
python scripts/agentkit.py run -- pytest tests/unit/wire -q
python scripts/agentkit.py run -- make types
python scripts/agentkit.py run -- make check
```

---

## A-W1-10 - Codec fuzz tests (R1)
_Finished: 2026-11-26 12:02:36_

**Files**
- tests/unit/wire/test_codec_fuzz_r1.py: new Hypothesis strategies and three fuzz tests (round trip, random bytes, random truncation).
- progress/journal/A-W1-10.md: this journal.
- progress/status.json: written by the helper script.

**What to do**
1. Make sure you are on branch `a/A-W1-10` (`git branch --show-current`).
2. Open `tests/unit/wire/test_codec_fuzz_r1.py`. Read the `ack_frames` strategy first: it builds ranges oldest-first, adds 2 to the cursor after each range to leave the required gap, then reverses the list so the newest range comes first.
3. Read `merge_padding`: it joins neighbouring `PaddingFrame`s because the encoder writes a run of zero bytes and the decoder returns one frame for the whole run.
4. Run just the fuzz tests. Expected: `3 passed`, exit code 0 (it takes about 40 seconds because each big test runs 10,000 examples).
5. Run the whole gate. Expected: ruff/mypy/imports pass and 116 tests pass, exit code 0.

```bash
git branch --show-current
python scripts/agentkit.py run -- pytest tests/unit/wire/test_codec_fuzz_r1.py
python scripts/agentkit.py run -- make check
```

---

## A-W1-11 - Freeze the contracts
_Finished: 2026-11-26 12:08:56_

**Files**
- tests/unit/test_contracts_frozen.py: new test; 17 contract-lock signature checks + 1 importability check
- docs/spec/FROZEN.md: new freeze note (date, commit hash, frozen-signatures sentence)
- progress/journal/A-W1-11.md: this journal (written by the helper script and by me)
- progress/status.json: task status (written by the helper script)

**What to do**
1. Go to the repository and start the task:
   `python scripts/agentkit.py start A-W1-11`
   Expected: `STARTED A-W1-11. Journal: progress/journal/A-W1-11.md`.
2. Make a branch: `git switch -c a/A-W1-11`
   Expected: `Switched to a new branch 'a/A-W1-11'`.
3. Read the contract-lock table at the end of `docs/spec/02-contracts.md`.
   Every `- Class.method: a, b, c` line becomes one row of the list `CONTRACT_LOCK`
   in `tests/unit/test_contracts_frozen.py`: `(Class, "method", ["a", "b", "c"])`.
   Why: one Python list is the single copy of the table inside the test.
4. Create `tests/unit/test_contracts_frozen.py` with:
   - a parametrized test `test_frozen_signature` that calls
     `inspect.signature(getattr(cls, method_name))`, keeps the parameter names
     that are not `self`, and asserts they equal the table row;
   - `test_public_names_are_importable`, which imports Connection, StreamManager,
     Recovery, Handshake, PacketKeys, derive_keys, AckTracker, Config, SentPacket,
     AckResult, HandshakeDone, StreamData, Closed and the six wire functions
     (`encode_varint`, `decode_varint`, `encode_packet`, `decode_packet`,
     `encode_frame`, `decode_frames`) and asserts each one is callable.
   Why: an import at the top of the file fails loudly if a name was renamed.
5. Run the test: `pytest tests/unit/test_contracts_frozen.py`
   Expected: `18 passed` (17 signatures + 1 import test).
6. Find the commit to freeze: `git rev-parse HEAD`
   Expected (on this run): `f030d4be96a792990baade3177156ec6e8d7f89d`.
7. Create `docs/spec/FROZEN.md` containing today's date, that commit hash and the
   exact sentence: "Signatures are frozen. A change needs an ADR
   (python scripts/agentkit.py adr) and a message to every caller."
8. Run all checks: `make check`
   Expected: ruff all checks passed, mypy success, imports ok, all tests pass
   (134 passed on this run). Fix lint problems in your own files only.
9. Create the tag: `git tag contracts-v1`
   Then check it: `git tag --list contracts-v1`
   Expected: `contracts-v1`. Do not push the tag unless the human says so.
   Why: the tag marks the exact commit whose signatures are frozen, so anyone
   can compare later work against it.

Copy-paste version of the commands:

```bash
python scripts/agentkit.py start A-W1-11
git switch -c a/A-W1-11
# ... create tests/unit/test_contracts_frozen.py ...
pytest tests/unit/test_contracts_frozen.py
git rev-parse HEAD
# ... create docs/spec/FROZEN.md with that date and hash ...
make check
git tag contracts-v1
git tag --list contracts-v1
```

Expected final output of the last command: `contracts-v1`.

---

## A-W1-12 - Connection stub that exchanges PING
_Finished: 2026-11-26 12:13:06_

**Files**
- src/quiclite/core/connection.py: implemented the minimal Connection (__init__, datagrams_to_send, receive_datagram, next_timeout, handle_timeout, next_event); other methods still raise NotImplementedError
- tests/unit/test_connection_ping.py: new test file, 9 tests for the PING exchange and error counting
- progress/journal/A-W1-12.md: this journal (written by the helper script and by me)
- progress/status.json: task status (written by the helper script)

**What to do**
1. Go to the repository and start the task:
   `python scripts/agentkit.py start A-W1-12`
   Expected: `STARTED A-W1-12. Journal: progress/journal/A-W1-12.md`.
2. Make a branch: `git switch -c a/A-W1-12`
   Expected: `Switched to a new branch 'a/A-W1-12'`.
3. Open `src/quiclite/core/connection.py`. Keep the class docstring and the
   frozen method signatures. Fill in only:
   - `__init__`: save `is_client`, `config`, `rng`, `qlog`; `self.cid =
     rng.randbytes(8)` for the client and `b"\x00" * 8` for the server;
     `self.stats = defaultdict(int)`; `self._next_pn = 0`; two flags
     `self._received_packet = False` and `self._ping_sent = False`.
     Why: a defaultdict returns 0 for counters nobody touched, as spec section 9
     asks.
   - `datagrams_to_send(now)`: if the client already pinged, return `[]`. If the
     server has not received a packet yet or already pinged, return `[]`. Else
     build `Header(flags=FLAG_HANDSHAKE, cid=self.cid, pn=self._next_pn)`, add 1
     to `_next_pn`, and return `[encode_packet(header, encode_frame(PingFrame()))]`.
   - `receive_datagram(data, now)`: `decode_packet(data)` inside `try`; on
     `DecodeError` do `self.stats["decode_errors"] += 1` and return. On the
     server's first valid packet, copy `self.cid = header.cid`. Set
     `_received_packet = True`. If the flags are `FLAG_HANDSHAKE`, decode the
     frames (bad frames: drop silently) and add 1 to
     `self.stats["pings_received"]` for every `PingFrame`.
   - `next_timeout` returns `None`, `handle_timeout` returns nothing,
     `next_event` returns `None`. Leave `open_stream`, `send`, `close` raising
     `NotImplementedError`.
4. Create `tests/unit/test_connection_ping.py`. Build a client and a server with
   `Config()` and `random.Random(1)`. Move `client.datagrams_to_send(0.0)[0]`
   into `server.receive_datagram(...)`, then the server's reply back into the
   client, and assert both have `stats["pings_received"] == 1`. Also assert each
   side sends only one ping, the server copies the client's cid, and
   `receive_datagram(b"not a quiclite packet", 0.0)` gives
   `stats["decode_errors"] == 1`.
5. Run the test: `pytest tests/unit/test_connection_ping.py`
   Expected: `9 passed`.
6. Run all checks: `make check`
   Expected: ruff all checks passed, mypy success, imports ok, all tests pass
   (143 passed on this run).

Copy-paste version:

```bash
python scripts/agentkit.py start A-W1-12
git switch -c a/A-W1-12
# ... edit src/quiclite/core/connection.py and add the test file ...
pytest tests/unit/test_connection_ping.py
make check
```

Expected output of the pytest command: `9 passed`.

---

## B-W1-01 - SendStream
_Finished: 2026-11-26 12:33:56_

**Files**
- src/quiclite/core/streams/send_stream.py: implemented `SendStream` with sorted, merged `[start, end)` pending/acked range lists and separate FIN state.
- tests/unit/streams/test_send_stream.py: new file, 9 unit tests for chunking, loss, acks, FIN and `is_finished`.
- progress/journal/B-W1-01.md: filled in the journal (created by the helper script).

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5 ("Streams", the `SendStream` and FIN part). Why: it defines the pending/acked ranges, what `pop` returns and when the FIN travels.
2. Write the tests first in `tests/unit/streams/test_send_stream.py`. Why: they pin down the required behavior before any code exists (chunks 4/4/2, lost range first, acked range not re-queued, write after FIN, empty FIN, lost FIN, `is_finished`).
3. Run the tests and watch them fail:
   ```
   pytest tests/unit/streams/test_send_stream.py -q
   ```
   Expected: `ImportError: cannot import name 'SendStream'` because the class does not exist yet.
4. Implement the class in `src/quiclite/core/streams/send_stream.py`. Key idea: keep all bytes in `_data`; keep `_pending` and `_acked` as sorted lists of `[start, end)` pairs that are merged when a range is inserted; `pop` takes from the first pending range and sets `fin=True` only when the chunk ends at `final_size`; if no data is pending but the FIN is, return `(final_size, b"", True)`; `on_lost` first subtracts the acked ranges and then re-queues only what is left.
5. Run the tests again. Expected: `9 passed`.
6. Run the type check and then everything:
   ```
   make types
   make check
   ```
   Expected: `Success: no issues found in 22 source files`, then ruff/mypy/imports OK and `152 passed`.

---

## B-W1-02 - RecvStream with offset reassembly
_Finished: 2026-11-26 12:53:08_

**Files**
- src/quiclite/core/streams/recv_stream.py: implemented `RecvStream` with a sorted list of non-overlapping `(start, bytes)` segments, overlap checking, trimming and merging.
- tests/unit/streams/test_recv_stream.py: new file, 10 unit tests for ordering, duplicates, overlaps, errors, FIN and the receive window.
- progress/journal/B-W1-02.md: filled in the journal (created by the helper script).

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5 (the `RecvStream` part). Why: it defines `read_offset`, how overlaps/final size/window errors work and when the FIN is reported.
2. Write the tests first in `tests/unit/streams/test_recv_stream.py`. Why: they pin down ordering, duplicate/overlap trimming, the three error cases, FIN-once and the window rule before any code exists.
3. Run the tests and watch them fail:
   ```
   pytest tests/unit/streams/test_recv_stream.py -q
   ```
   Expected: `ImportError: cannot import name 'RecvStream'` because the class does not exist yet.
4. Implement the class in `src/quiclite/core/streams/recv_stream.py`. Key idea: keep `_segments` as a sorted list of non-overlapping `(start, bytes)` pairs. `on_frame` first checks the final size and the window, then trims bytes before `read_offset`; `_store` compares every overlapping byte (different bytes -> `ProtocolError`) and rebuilds one merged segment for the new range plus any touching neighbours. `read` joins the segments that start exactly at `read_offset`, advances it, and flips `fin` once when `read_offset == final_size`.
5. Run the tests again. Expected: `10 passed`.
6. Run the type check and then everything:
   ```
   make types
   make check
   ```
   Expected: `Success: no issues found in 22 source files`, then ruff/mypy/imports OK and `162 passed`.

---

## B-W1-02 - RecvStream with offset reassembly
_Finished: 2026-11-26 13:05:22_

**Files**
- src/quiclite/core/streams/recv_stream.py: implemented `RecvStream` with a sorted list of non-overlapping `(start, bytes)` segments, overlap checking, trimming and merging; review fix defers the `final_size` assignment until `_store` succeeds.
- tests/unit/streams/test_recv_stream.py: new file, 11 unit tests for ordering, duplicates, overlaps, errors, FIN and the receive window, including the review regression test.
- progress/reviews/B-W1-02-review.md: written in the reviewer pass; its required change is applied here.
- progress/journal/B-W1-02.md: filled in the journal (created by the helper script).

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5 (the `RecvStream` part). Why: it defines `read_offset`, how overlaps/final size/window errors work and when the FIN is reported.
2. Write the tests first in `tests/unit/streams/test_recv_stream.py`. Why: they pin down ordering, duplicate/overlap trimming, the three error cases, FIN-once and the window rule before any code exists.
3. Run the tests and watch them fail:
   ```
   pytest tests/unit/streams/test_recv_stream.py -q
   ```
   Expected: `ImportError: cannot import name 'RecvStream'` because the class does not exist yet.
4. Implement the class in `src/quiclite/core/streams/recv_stream.py`. Key idea: keep `_segments` as a sorted list of non-overlapping `(start, bytes)` pairs. `on_frame` first checks the final size and the window, then trims bytes before `read_offset`; `_store` compares every overlapping byte (different bytes -> `ProtocolError`) and rebuilds one merged segment for the new range plus any touching neighbours. `read` joins the segments that start exactly at `read_offset`, advances it, and flips `fin` once when `read_offset == final_size`.
5. Run the tests again. Expected: `11 passed`.
6. Run the type check and then everything:
   ```
   make types
   make check
   ```
   Expected: `Success: no issues found in 22 source files`, then ruff/mypy/imports OK and `163 passed`.
7. Review fix: add a test that feeds `on_frame(0, b"abc", False)` and then a conflicting FIN frame `on_frame(1, b"XYZ", True)`. Why: the review found that the rejected frame still changed `final_size` from `None` to `4`. Before the fix the assert `stream.final_size is None` fails; move `self.final_size = end` below the `self._store(...)` call so a `ProtocolError` leaves the stream unchanged, then rerun `pytest tests/unit/streams/test_recv_stream.py -q` and expect `11 passed`.

---

## B-W1-03 - Property tests for reassembly (R2)
_Finished: 2026-11-26 13:09:41_

**Files**
- tests/unit/streams/test_recv_stream_r2.py: created this file with two Hypothesis property tests, a `_make_chunks` helper that slices the original bytes into overlapping/duplicated/shuffled frames, and a `_drain` helper that reads all bytes and counts FIN flags.
- progress/journal/B-W1-03.md: filled in sections 1-5 and the step log (helper script also writes here).
- progress/status.json: updated by the helper script (`start`, `log`, `run`, `done`), not edited by hand.

**What to do**
1. From the repository root, make sure you are on a clean branch:
   `git switch -c b/B-W1-03` (or `git switch b/B-W1-03` if it exists).
2. Create the file `tests/unit/streams/test_recv_stream_r2.py` with this content:

   ```python
   """Property tests for RecvStream reassembly (owner B, task B-W1-03, test R2)."""
   from __future__ import annotations

   from collections.abc import Callable
   from typing import Any, TypeVar

   from hypothesis import given, settings
   from hypothesis import strategies as st

   from quiclite.core.streams.recv_stream import RecvStream

   T = TypeVar("T")
   DrawFn = Callable[[st.SearchStrategy[T]], T]

   WINDOW = 10_000  # larger than the biggest generated stream (5000 bytes)


   def _make_chunks(original: bytes, draw: DrawFn) -> list[tuple[int, bytes, bool]]:
       """Cut a byte string into shuffled chunks that overlap and are sometimes duplicated.

       Every chunk is a slice of ``original``, so any overlap between two chunks is
       guaranteed to agree on the shared bytes (which RecvStream requires).
       """
       n = len(original)
       if n == 0:
           return [(0, b"", True)]

       k = draw(st.integers(min_value=1, max_value=min(n, 32)))
       if k == 1:
           cuts: list[int] = []
       else:
           cuts = sorted(draw(st.lists(
               st.integers(min_value=1, max_value=n - 1),
               min_size=k - 1,
               max_size=k - 1,
               unique=True,
           )))
       bounds = [0, *cuts, n]

       chunks: list[tuple[int, bytes]] = []
       for i in range(k):
           start, end = bounds[i], bounds[i + 1]
           back = draw(st.integers(min_value=0, max_value=min(start, 16)))
           fwd = draw(st.integers(min_value=0, max_value=min(n - end, 16)))
           s, e = start - back, end + fwd
           chunks.append((s, original[s:e]))

       duplicates = draw(st.integers(min_value=0, max_value=min(len(chunks), 16)))
       for _ in range(duplicates):
           idx = draw(st.integers(min_value=0, max_value=len(chunks) - 1))
           chunks.append(chunks[idx])

       order = draw(st.permutations(range(len(chunks))))
       shuffled = [chunks[i] for i in order]
       return [(s, chunk, s + len(chunk) == n) for s, chunk in shuffled]


   def _drain(stream: RecvStream) -> tuple[bytes, int]:
       """Read everything the stream will give, returning bytes and the FIN count."""
       delivered = bytearray()
       fin_count = 0
       while True:
           chunk, fin = stream.read()
           delivered.extend(chunk)
           if fin:
               fin_count += 1
           if not chunk and not fin:
               return bytes(delivered), fin_count


   @given(data=st.data())
   @settings(max_examples=1000, deadline=None)
   def test_shuffled_overlapping_duplicated_frames_reassemble(data: Any) -> None:
       """Complete coverage: delivered bytes equal the original, FIN seen exactly once."""
       original = data.draw(st.binary(min_size=0, max_size=5000))
       chunks = _make_chunks(original, data.draw)

       stream = RecvStream(0, window=WINDOW)
       for offset, chunk, fin in chunks:
           stream.on_frame(offset, chunk, fin)

       delivered, fin_count = _drain(stream)
       assert delivered == original
       assert fin_count == 1


   @given(data=st.data())
   @settings(max_examples=1000, deadline=None)
   def test_gapped_frames_deliver_only_a_prefix_without_fin(data: Any) -> None:
       """With a gap: delivered bytes are a prefix of the original and no FIN is seen."""
       original = data.draw(st.binary(min_size=2, max_size=5000))
       n = len(original)
       gap = data.draw(st.integers(min_value=1, max_value=n - 1))
       chunks = _make_chunks(original, data.draw)

       stream = RecvStream(0, window=WINDOW)
       for offset, chunk, fin in chunks:
           if offset + len(chunk) <= gap:
               stream.on_frame(offset, chunk, fin)

       delivered, fin_count = _drain(stream)
       assert original.startswith(delivered)
       assert fin_count == 0
   ```
3. Run the focused test:
   `python scripts/agentkit.py run -- pytest tests/unit/streams/test_recv_stream_r2.py`
   Expected: `.. [100%]` and exit code 0 (2 tests pass; Hypothesis runs 1000 examples for each).
4. Run the full check (A-W1-01 is done, so this is required):
   `python scripts/agentkit.py run -- make check`
   Expected: ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, pytest `165 passed`, exit code 0.
5. Why this works: `_make_chunks` partitions the byte string into contiguous pieces, then extends each piece backwards/forwards to create overlaps, optionally appends duplicate slices, and uses `st.permutations` to shuffle. Because every chunk is a slice of the same original bytes, overlapping chunks always agree, so `RecvStream.on_frame` never raises `ProtocolError`. The window of 10000 is bigger than the maximum 5000-byte stream, so no frame is rejected by `ReceiveWindowExceeded`. Only chunks ending at the last byte carry `fin=True`; the second property drops every chunk that reaches past the chosen gap, so no FIN frame is ever fed and `read()` stops at the gap.

---

## C-W1-01 - RTT estimator
_Finished: 2026-11-26 13:21:15_

**Files**
- src/quiclite/core/recovery/rtt.py: replaced the stub with `RttEstimator` (state attributes, constructor with initial 0.333 / 0.1665 values, and `update()` with the spec's first-sample and later-sample formulas)
- tests/unit/recovery/test_rtt.py: new file with 6 hand-computed tests (initial state, first sample, second sample, ack_delay cap, no subtraction below min_rtt, min_rtt decreasing)

**What to do**
1. Read `docs/spec/03-algorithms.md`, section 6, steps 1 and 2. Why: those are the exact formulas; do not invent different RTT math.
2. In `src/quiclite/core/recovery/rtt.py`, keep the module docstring and `from __future__ import annotations`, add `K_INITIAL_RTT = 0.333`, then write `class RttEstimator` with annotated attributes `latest_rtt`, `min_rtt`, `smoothed_rtt`, `rttvar`, `has_sample`. Why: mypy strict requires annotations, and the spec pins the starting values.
3. In `__init__`, set `smoothed_rtt = K_INITIAL_RTT` (0.333), `rttvar = K_INITIAL_RTT / 2` (0.1665), `latest_rtt = 0.0`, `min_rtt = 0.0`, `has_sample = False`. Why: before the first sample the spec fixes smoothed_rtt and rttvar to these two numbers.
4. In `update(latest, ack_delay, max_ack_delay)`, store `latest_rtt = latest`. If `has_sample` is False, set `min_rtt = smoothed_rtt = latest`, `rttvar = latest / 2`, `has_sample = True`, and return. Otherwise, in this exact order: `min_rtt = min(min_rtt, latest)`; `ack_delay = min(ack_delay, max_ack_delay)`; `adjusted = latest - ack_delay` if `latest >= min_rtt + ack_delay` else `adjusted = latest`; `rttvar = 3/4 * rttvar + 1/4 * abs(smoothed_rtt - adjusted)`; `smoothed_rtt = 7/8 * smoothed_rtt + 1/8 * adjusted`. Why: min_rtt must use the raw sample and be updated before the ack_delay comparison, otherwise a delayed ACK can be subtracted incorrectly.
5. Work out the numbers on paper and write `tests/unit/recovery/test_rtt.py` with six tests. Check: initial state 0.333 / 0.1665; first sample 0.1 gives min = smoothed = 0.1, rttvar = 0.1/2 = 0.05; second sample 0.2 with ack_delay 0 gives min = 0.1, adjusted = 0.2, rttvar = 3/4*0.05 + 1/4*abs(0.1-0.2) = 0.0375 + 0.025 = 0.0625, smoothed = 7/8*0.1 + 1/8*0.2 = 0.0875 + 0.025 = 0.1125; cap test latest 0.2, ack_delay 0.1, max 0.01 gives adjusted = 0.19, smoothed = 0.11125, rttvar = 0.06; no-subtraction test latest 0.12, ack_delay 0.05 gives adjusted = 0.12, smoothed = 0.1025, rttvar = 0.0425; min_rtt test 0.1 then 0.05 gives min 0.05. Put each calculation in a comment. Why: hand numbers prove each rule, including the two easy-to-miss ack_delay rules, without copying someone else's code.
6. From the repo root run the two gate commands below. Expected: `6 passed in 0.12s` then `Success: no issues found in 22 source files`, both with `[exit code 0]`. Why: these are the task's `Done when:` checks, and the helper records the real output.
   ```
   python scripts/agentkit.py run -- pytest tests/unit/recovery/test_rtt.py
   python scripts/agentkit.py run -- make types
   ```
7. Why: `make types` is strict because `core/` is inside mypy's `files` list, so missing annotations or wrong types would fail the gate.
8. Optional extra checks below. Expected: `All checks passed!`, `imports ok`, and `171 passed` (all exit 0). Why: this catches style problems, forbidden imports in `core/`, and regressions in other modules.
   ```
   python scripts/agentkit.py run -- make lint
   python scripts/agentkit.py run -- make imports
   python scripts/agentkit.py run -- make check
   ```

---

## C-W1-02 - Sent-packet map
_Finished: 2026-11-26 13:28:10_

**Files**
- src/quiclite/core/recovery/sent_packets.py: replaced the stub with `SentPackets`, a dict keyed by pn with add/pop/in_ranges/older_than_or_equal/__len__/any_ack_eliciting/values
- tests/unit/recovery/test_sent_packets.py: new file with 4 tests (required 0..9 range/pop/older check plus empty map, ack-eliciting, values, and out-of-order insertion)

**What to do**
1. Read `docs/spec/02-contracts.md`, the frozen `SentPacket` block (pn, time_sent, size, ack_eliciting, frames, in_flight). Why: the map stores exactly this dataclass from `quiclite.core.interfaces`; do not change its fields.
2. In `src/quiclite/core/recovery/sent_packets.py`, keep the docstring and `from __future__ import annotations`, then import `ValuesView` from `collections.abc` and `SentPacket` from `quiclite.core.interfaces`. Why: strict mypy needs real annotations for the dict view and the stored type.
3. Write `class SentPackets` with `__init__` creating `self._packets: dict[int, SentPacket] = {}`. Python dictionaries keep insertion order, so entries stay ordered by pn when packets are added in send order.
4. Add these methods: `add(pkt)` stores `self._packets[pkt.pn] = pkt`; `pop(pn)` returns `self._packets.pop(pn, None)`; `in_ranges(ranges)` collects packets where `any(start <= pkt.pn <= end for start, end in ranges)` and returns them `sorted(..., key=lambda pkt: pkt.pn)`; `older_than_or_equal(pn)` collects `pkt.pn <= pn` and returns them sorted the same way; `__len__` returns `len(self._packets)`; `any_ack_eliciting()` returns `any(pkt.ack_eliciting for pkt in self._packets.values())`; `values()` returns `self._packets.values()`. Why: ranges are inclusive, and sorting makes results deterministic even if packets were added out of order; `pop` returning None for a missing pn is part of the contract.
5. Write `tests/unit/recovery/test_sent_packets.py`. Build packets with `SentPacket(pn=pn, time_sent=float(pn), size=100, ack_eliciting=True, frames=[])`. Add packets 0..9 and assert `[pkt.pn for pkt in packets.in_ranges(((7, 9), (2, 3)))] == [2, 3, 7, 8, 9]`. Then `pop(2)` and assert it returns that packet, `len(packets) == 9`, and `[pkt.pn for pkt in packets.older_than_or_equal(4)] == [0, 1, 3, 4]`. Add extra tests for an empty map, `any_ack_eliciting`, `values`, and out-of-order insertion. Why: the range result is ascending even though the ranges were given in the opposite order, and pop must remove the entry before the final check.
6. From the repo root run the two gate commands below. Expected: `4 passed` then `Success: no issues found in 22 source files`, both with `[exit code 0]`. Why: these are the task's `Done when:` checks and the helper records the real output.
   ```
   python scripts/agentkit.py run -- pytest tests/unit/recovery/test_sent_packets.py
   python scripts/agentkit.py run -- make types
   ```
7. Why: `make types` matters because `core/` is in mypy's strict `files` list, so an unannotated method would fail the gate.
8. Optional extra checks below. Expected: `All checks passed!`, `imports ok`, and `175 passed` (all exit 0). Why: this catches style problems, forbidden imports in `core/`, and regressions elsewhere.
   ```
   python scripts/agentkit.py run -- make lint
   python scripts/agentkit.py run -- make imports
   python scripts/agentkit.py run -- make check
   ```

---

## C-W1-03 - Design note for loss and PTO timers
_Finished: 2026-11-26 14:39:28_

**Files**
- docs/adr/0002-loss-and-pto-timers.md: new ADR created with the helper, then filled with the text timeline, the state-variable table, the 6 pto_count/loss_time situations and the 5 edge cases
- progress/journal/C-W1-03.md: this journal (goal, file list, result, reproduce steps, step log)

Note: progress/status.json is written by the helper script, not edited by hand. No code files were touched.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 6 and the "Loss recovery" row of `docs/spec/00-original-plan.md`. Why: these are the only sources the task allows, and the spec wins if they disagree. Expected: you learn the formulas for loss_delay, pto_interval and the backoff cap.
2. Create the file with the helper:
   ```
   python scripts/agentkit.py adr "loss and pto timers"
   ```
   Why: the helper picks the next number (0002), makes the slug and substitutes the date/title so no template placeholder is left. Expected: `Created docs/adr/0002-loss-and-pto-timers.md. Fill in every section.`
3. Open `docs/adr/0002-loss-and-pto-timers.md` and replace every remaining template line. Write the timeline first (a packet at `t0`, its ACK at `t1`, a lost packet setting `loss_time` at `t3`, the loss timer at `t4`, then PTOs doubling to `2**6`). Why: a timeline makes the two clocks easy to see in order. Expected: one code block with real times and formulas from the spec.
4. Add a table of every `Recovery` variable (`latest_rtt`, `min_rtt`, `smoothed_rtt`, `rttvar`, `sent_packets`, `bytes_in_flight`, `last_ack_eliciting_time`, `largest_acked`, `loss_time`, `pto_count`, `probe_needed`, `lost_pns`, `cwnd`, `ssthresh`, `recovery_start_time`, `max_ack_delay`) with meaning and unit, then the 6 reset/change situations and the 5 edge cases. Key idea: `pto_count` is reset only by an ACK that newly acknowledges packets, raised only by a PTO, and its exponent is capped at 6; `loss_time` is the earliest `time_sent + loss_delay` of a still-waiting packet and is cleared when none wait; `next_timeout()` returns `loss_time` before any PTO. Expected: four labelled lists that match the spec.
5. Check the two Done-when commands:
   ```
   python scripts/agentkit.py run -- test -s docs/adr/0002-loss-and-pto-timers.md
   python scripts/agentkit.py run -- grep -c "<title>" docs/adr/0002-loss-and-pto-timers.md
   ```
   Why: `test -s` proves the file exists and is non-empty; the grep proves no template title placeholder remains. Expected: exit 0 for the first, and the second prints `0` (grep itself returns exit 1 when there is no match, which is correct here).
6. Since A-W1-01 is already done, run `python scripts/agentkit.py run -- make check`. Expected: ruff and mypy clean, imports ok, all tests pass.

---

## D-W1-01 - AEAD and key schedule with known-answer tests
_Finished: 2026-11-26 14:47:32_

**Files**
- src/quiclite/core/crypto/aead.py: implemented `PacketKeys.seal` and `PacketKeys.open` with `cryptography`'s `AESGCM`; added `_nonce` helper (iv XOR 12-byte big-endian pn); `InvalidTag` is converted to `AuthError`.
- src/quiclite/core/crypto/keys.py: implemented `derive_keys` with `HKDF(SHA256)` using salt = `client_pub || server_pub`, the four fixed labels/lengths from spec 03 section 2, and crossed client/server keys.
- tests/unit/crypto/test_aead_keys.py: new file with 7 tests (round trip, 3 bit-flip cases, wrong pn, hand-built nonce vs `AESGCM` directly, key schedule known answer with an independent stdlib HKDF).

**What to do**
1. Read docs/spec/01-wire-format.md section 4 and docs/spec/03-algorithms.md section 2. Why: they pin the nonce (`iv XOR pn`, pn as 12-byte big-endian), AAD (the 17 header bytes), the 16-byte tag, and the four HKDF labels/lengths.
2. Write the tests first in tests/unit/crypto/test_aead_keys.py. Include helpers that (a) build the nonce by hand with `pn.to_bytes(12, "big")` and XOR, and (b) implement HKDF independently with only `hmac`/`hashlib` (`prk = HMAC(salt, ikm)`, `T1 = HMAC(prk, info || 0x01)`, first N bytes). Use fixed X25519 private keys of `b"\x01"*32` and `b"\x02"*32` and real public keys via `public_bytes(Encoding.Raw, PublicFormat.Raw)`. Why: the tests are the contract; the independent HKDF is the known answer.
3. Run the tests to see them fail before implementing:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_aead_keys.py -q
   ```
   Expected: 7 failures with `NotImplementedError` from the stubs.
4. Implement `PacketKeys.seal`/`open` in src/quiclite/core/crypto/aead.py. Key idea: `AESGCM(send_key).encrypt(nonce, plaintext, header)` returns ciphertext||tag directly; `AESGCM(recv_key).decrypt(nonce, ciphertext, header)` verifies the tag and raises `InvalidTag` on failure, which we catch and re-raise as `AuthError`. Both use `zip(..., strict=True)` because iv and the pn bytes are both exactly 12 bytes.
5. Implement `derive_keys` in src/quiclite/core/crypto/keys.py. Key idea: salt = `client_pub + server_pub`; call `HKDF(algorithm=hashes.SHA256(), length=N, salt=salt, info=label).derive(shared_secret)` for the four labels; client sends with the "c" outputs and receives with the "s" outputs; the server is the opposite.
6. Run the focused tests and then everything:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_aead_keys.py
   python scripts/agentkit.py run -- make check
   ```
   Expected: `7 passed`; then ruff "All checks passed!", mypy "Success: no issues found in 22 source files", "imports ok", and `182 passed`. Why: `make check` is the project gate (lint + types + import check + all tests).

---

## D-W1-02 - asyncio UDP echo proof of concept
_Finished: 2026-11-26 14:54:38_

**Files**
- src/quiclite/io/echo_poc.py: new file with `EchoProtocol` (a `DatagramProtocol` that echoes every datagram back to its sender), `run_echo_server` (uses `loop.create_datagram_endpoint`), and `echo_once` (temporary connected client socket with a timeout).
- tests/unit/crypto/test_echo_poc.py: new file with 2 tests that run under `asyncio.run` on 127.0.0.1 with port 0 and check that b"hello" and a 1200-byte payload echo back unchanged.

**What to do**
1. Read docs/agent/05-glossary.md (the UDP entry). Why: UDP sends independent datagrams with no delivery or order guarantee, so the echo server just handles one datagram at a time.
2. Write src/quiclite/io/echo_poc.py. Define `EchoProtocol(asyncio.DatagramProtocol)` with `connection_made` saving the transport and `datagram_received(data, addr)` calling `transport.sendto(data, addr)`. Add `async def run_echo_server(host, port)` that awaits `loop.create_datagram_endpoint(EchoProtocol, local_addr=(host, port))` and returns the transport. Add `async def echo_once(addr, payload, timeout=2.0)` that connects a client endpoint to `addr`, sends the payload, and awaits a future resolved by the client protocol's `datagram_received`. Why: this proves the asyncio callback pattern before week 3 builds the real endpoint.
3. Write tests/unit/crypto/test_echo_poc.py. Why: the tests pin the behaviour with real network I/O on loopback.
4. Run the tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_echo_poc.py
   ```
   Expected: `2 passed`. The helper starts the server with port 0, reads the chosen port from `transport.get_extra_info("sockname")`, and checks that b"hello" and a 1200-byte payload are echoed exactly.
5. Run everything: `python scripts/agentkit.py run -- make check`. Expected: ruff/mypy/imports clean and `184 passed`. Why: this is the project gate, and ruff checks the new io file too.
6. Key lesson: we never write a receive loop or a thread. The event loop calls `datagram_received(data, addr)` for us whenever a datagram arrives, and we reply through the transport. `endpoint.py` in week 3 follows this same protocol-callback model.

---

## E-W1-01 - Virtual clock and scheduler
_Finished: 2026-11-26 15:15:27_

**Files**
- tools/sim/clock.py: replaced the docstring stub with the `Scheduler` class (heap, `now`, `at`, `peek`, `pop_next`)
- tests/sim/test_sim_clock.py: new, 6 tests (time order, insertion-order ties, monotonic `now`, empty peek, peek does not advance, past scheduling raises)

**What to do**
1. Read `docs/spec/03-algorithms.md` section 1. Why: it pins time as a `float` in seconds, so the clock stores floats and starts at 0.0.
2. Read the simulator API at the top of `docs/agent/tasks/E-sim-bench.md`. Why: it pins the method shapes: `now`, `at(time, callback)`, `peek() -> float | None`, `pop_next() -> None` that advances `now` and runs the callback.
3. Create `tests/sim/test_sim_clock.py` with one test per property in the task. Why: the tests are the proof that ordering, ties, monotonic time, and empty peek all work. Include a test that `at()` raises `ValueError` when given a time before `now`.
4. Run the tests before writing the code to see them fail:
   ```
   pytest tests/sim/test_sim_clock.py -q
   ```
   Expected: import/collection failures because `Scheduler` does not exist yet.
5. Implement `Scheduler` in `tools/sim/clock.py`. Key idea: keep a `heapq` of `(time, seq, callback)`. `seq` is an int counter incremented on every `at()`, so when two events have the same time Python compares `seq` next and the earliest-inserted event wins (callbacks are never compared). `at()` rejects `time < now` with `ValueError`. `peek()` returns `self._events[0][0]` or `None` when empty. `pop_next()` pops the smallest tuple, sets `now` to its time, then calls the callback with no arguments. Since events pop in time order and past scheduling is forbidden, `now` never moves backwards; scheduling exactly at `now` is allowed.
6. Run the tests again:
   ```
   pytest tests/sim/test_sim_clock.py -q
   make lint
   ```
   Expected: `6 passed` and `All checks passed!`. The tests and lint are the two `Done when:` checks for this task.

---

## E-W1-02 - Simulated link with seeded loss and delay
_Finished: 2026-11-26 15:22:00_

**Files**
- tools/sim/link.py: implemented `SimLink` (constructor with scheduler/rng/deliver/delay/loss, public `filters` list, and `send()` that filters, drops with `rng.random() < loss`, and schedules delivery at `now + delay`)
- tests/sim/test_sim_link.py: new, 6 seeded deterministic tests (exact delay, total loss, seed repeatability, 5 % drop rate over 10,000 packets, filter drop, filter rewrite)

**What to do**
1. Read `docs/spec/04-test-catalog.md`, section "Layers / Simulator". Why: it pins the simulator as deterministic and seed-replayable, so no real clock or global RNG may be used.
2. Read the pinned API at the top of `docs/agent/tasks/E-sim-bench.md`. Why: it fixes the shapes: `send(data: bytes, now: float) -> None`, a public `filters` list whose filters are `f(data, now) -> bytes | None`, and delivery through a callback.
3. Read `tools/sim/clock.py` from E-W1-01. Why: `SimLink` uses `Scheduler.at(now + delay, callback)`, and `Scheduler.peek()`/`pop_next()` let tests drain and inspect arrivals without sleeping.
4. Create `tests/sim/test_sim_link.py` first with one test per property in the task. Use a helper that drains the scheduler (`while scheduler.peek() is not None: scheduler.pop_next()`) and a helper that returns delivered indices for a `(seed, count, loss)` triple, so each test is fully determined by its seed.
5. Implement `SimLink` in `tools/sim/link.py`. Key idea: keep `rng` as an injected `random.Random` (never call the global `random`); in `send()`, loop over `self.filters`, returning early if a filter returns `None` and replacing `data` otherwise; then return early if `self.rng.random() < self.loss`; finally call `self.scheduler.at(now + self.delay, lambda data=data: self.deliver(data))`. The `lambda data=data` binds the current bytes so each scheduled delivery keeps its own packet.
6. Run the tests and lint:
   ```
   pytest tests/sim/test_sim_link.py -q
   make lint
   ```
   Expected: `6 passed` and `All checks passed!`.
7. Run the two `Done when:` commands plus the full check:
   ```
   python scripts/agentkit.py run -- pytest tests/sim/test_sim_link.py
   python scripts/agentkit.py run -- make lint
   python scripts/agentkit.py run -- make check
   ```
   Expected: `6 passed in 0.13s`, `All checks passed!`, and from `make check` mypy clean, `imports ok`, `196 passed`. Why: the first two are the task gate; `make check` proves the new code broke nothing anywhere else.

---

## E-W1-03 - Simulation runner
_Finished: 2026-11-26 15:37:54_

**Files**
- tools/sim/runner.py: implemented `Simulation` with `client_events`/`server_events` lists, link rewiring to the peer connection at `scheduler.now`, the `run_until(predicate, max_time)` loop (pump datagrams, advance to the earliest scheduled delivery or timeout, handle it, drain events) and a 1000-iteration same-time watchdog.
- tests/sim/test_sim_runner.py: new tests with a tiny `FakeConnection` that sends one datagram, counts received ones and can report events/timeouts; 9 tests cover both directions, timeouts, ties, event draining, max_time, no-work and the busy-loop watchdog.
- progress/journal/E-W1-03.md: filled in by me and by the helper script.
- progress/status.json, docs/manual/STEPS.md, progress/PROGRESS.md: written automatically by the helper's `start`/`log`/`done` commands, not edited by hand.

**What to do**
Commands (run each one, in this order, from the repository root):

```
python scripts/agentkit.py start E-W1-03
python scripts/agentkit.py run -- pytest tests/sim/test_sim_runner.py -q
python scripts/agentkit.py run -- make lint
python scripts/agentkit.py run -- pytest tests/sim/test_sim_runner.py
python scripts/agentkit.py run -- make check
python scripts/agentkit.py done E-W1-03
```

1. Make sure the dependencies are done (`E-W1-01`, `E-W1-02`, `A-W1-12`) and create a branch: `git switch -c e/E-W1-03`. Why: the helper refuses to start when dependencies are missing, and a branch keeps the work separate.
2. Start the task: `python scripts/agentkit.py start E-W1-03`. Expected: `STARTED E-W1-03` and the full task text. Why: this creates the journal and marks the task in progress.
3. Write `tools/sim/runner.py`. `Simulation(client, server, link_cs, link_sc, scheduler)` stores the two connections, the two links and the scheduler; it sets `link_cs.deliver` to call `server.receive_datagram(data, scheduler.now)` and `link_sc.deliver` to call `client.receive_datagram(data, scheduler.now)`, so each datagram goes to the other side with the virtual time. `run_until(predicate, max_time)` loops: pump `datagrams_to_send(now)` on both connections through the matching link, drain `next_event()` into `client_events`/`server_events`, return True if `predicate(self)` holds, return False if `now > max_time`, then compute `next_time = min` of `scheduler.peek()`, `client.next_timeout()` and `server.next_timeout()` (ignoring None). If the scheduled delivery is at that time, call `scheduler.pop_next()` (it advances the clock and delivers). Otherwise schedule a small callback at `next_time` and `pop_next()` it; the callback calls `handle_timeout(t)` on whichever side(s) have a timer due. After each step, reset a counter when virtual time advanced, else add 1; at 1000 raise `RuntimeError("busy loop")`. Why: this is the whole loop the task asks for, and virtual time must never go backwards.
4. Write `tests/sim/test_sim_runner.py` with a `FakeConnection` class: it returns one queued datagram from `datagrams_to_send(now)`, records `(data, now)` in `receive_datagram`, returns a settable `timeout` from `next_timeout`, appends `now` in `handle_timeout` and clears the timeout, and pops from a small event list in `next_event`. Build links with `SimLink(scheduler, random.Random(seed), lambda data: None, delay=0.25)`. Why: the runner must work with any Connection-like object, not only the real stub.
5. Run `python scripts/agentkit.py run -- pytest tests/sim/test_sim_runner.py -q`. Expected: `.........` then `[100%]`, exit code 0. Why: this is the smallest test that covers the new code; use `run --` so the command and output are saved.
6. Run `python scripts/agentkit.py run -- make lint`. If ruff reports `B023` on the timeout callback, bind the values as default arguments: `def fire(t: float = next_time, c_timeout: float | None = client_timeout, s_timeout: float | None = server_timeout) -> None:` and use those names in the body. Expected: `All checks passed!`, exit code 0. Why: the scheduler stores the callback, so it must capture the values from the current loop iteration.
7. Run `python scripts/agentkit.py run -- pytest tests/sim/test_sim_runner.py` and `python scripts/agentkit.py run -- make lint` again (the two `Done when:` commands). Expected: `9 passed in 0.11s` and `All checks passed!`, both exit code 0.
8. Run `python scripts/agentkit.py run -- make check`. Expected: ruff clean, `Success: no issues found in 22 source files`, `imports ok`, `205 passed in 48.01s`, exit code 0. Why: A-W1-01 is done, so the full check is required; do not fix other people's files if it fails.
9. Fill this journal (sections 1-5), then run `python scripts/agentkit.py done E-W1-03`, then `git add -A && git commit -m "E-W1-03: Simulation runner"`. Expected: `DONE` from the helper and a clean commit. Why: this records the work and closes the task.

---

## E-W1-04 - G1 test: two Connection stubs exchange PING
_Finished: 2026-11-26 15:56:15_

**Files**
- tests/sim/test_g1_ping.py: new G1 test with one parametrized case per seed (1, 2, 3). It builds a real client and server `Connection` stub, a `Scheduler`, two lossless `SimLink`s with 0.025 s delay, a `Simulation`, then runs until both `stats["pings_received"] >= 1` (max_time 1.0) and asserts success and the counters.
- progress/journal/E-W1-04.md: filled in by me and by the helper script.
- progress/status.json, docs/manual/STEPS.md, progress/PROGRESS.md: written automatically by the helper's `start`/`log`/`done` commands, not edited by hand.

**What to do**
Commands (run each one, in this order, from the repository root):

```
python scripts/agentkit.py start E-W1-04
python scripts/agentkit.py run -- pytest tests/sim/test_g1_ping.py -q
python scripts/agentkit.py run -- pytest tests/sim/test_g1_ping.py
python scripts/agentkit.py run -- make check
python scripts/agentkit.py done E-W1-04
```

1. Check the ground: `python --version` and `git status --short`. Expected: Python 3.14.x and a clean tree. Why: do not mix your work with someone else's changes.
2. Create a branch: `git switch -c e/E-W1-04`. Why: keep this task's commit separate.
3. Start the task: `python scripts/agentkit.py start E-W1-04`. Expected: `STARTED E-W1-04` and the task text. Why: this creates the journal and marks the task in progress.
4. Read `tests/unit/test_connection_ping.py` only. It shows how to build the two stubs: `Connection(is_client=True/False, config=Config(), rng=random.Random(seed), now=0.0)`, and that a received PING is counted in `stats["pings_received"]`. Why: the G1 test must use the real stubs, not fakes.
5. Write `tests/sim/test_g1_ping.py`: import `pytest`, `random`, `Connection`, `Config`, `Scheduler`, `SimLink` and `Simulation`. Add `@pytest.mark.parametrize("seed", [1, 2, 3])` to one test function. Inside it make one `Scheduler`, a client and a server `Connection` with `now=scheduler.now`, two `SimLink`s (both `delay=0.025`, `loss=0.0`, dummy `deliver=lambda data: None`), and a `Simulation(client, server, link_cs, link_sc, scheduler)`. Use a predicate returning `client.stats["pings_received"] >= 1 and server.stats["pings_received"] >= 1`; call `sim.run_until(predicate, max_time=1.0)` and assert it is True and both counters are at least 1. Why: the runner rewires each link's `deliver` to the other connection, so the client's first PING reaches the server at 0.025 s and the server's reply reaches the client at 0.05 s.
6. Run `python scripts/agentkit.py run -- pytest tests/sim/test_g1_ping.py -q`. Expected: `...` then `[100%]`, exit code 0. Why: smallest test covering the new file.
7. Run the exact `Done when:` command: `python scripts/agentkit.py run -- pytest tests/sim/test_g1_ping.py`. Expected: `3 passed in 0.11s`, exit code 0.
8. Run `python scripts/agentkit.py run -- make check`. Expected: `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, `208 passed in 46.72s`, exit code 0. Why: A-W1-01 is done, so the full check is required; do not fix other people's files if it fails.
9. Fill this journal, run `python scripts/agentkit.py done E-W1-04`, then `git add -A && git commit -m "E-W1-04: G1 test: two Connection stubs exchange PING"` and push the new branch with `git push -u origin e/E-W1-04` (never force-push). Why: this records and shares the work.

---

## E-W1-05 - Check netem on this machine (human steps inside)
_Finished: 2026-11-26 16:32:27_

**Files**
- tools/netem/check_netem.sh: new bash script; refuses non-Linux/non-root, creates netns `qa` and `qb` with a veth pair (10.99.0.1/10.99.0.2), adds `tc netem delay 50ms loss 1%` on both veths, pings 5 times from `qa`, prints the average RTT, and deletes both namespaces through a `trap` on every exit path.
- docs/manual/04-netem.md: new manual page with the exact human steps (`sudo bash tools/netem/check_netem.sh`), sample output and the ~100 ms expected RTT, the Docker `--cap-add NET_ADMIN` alternative, a laptop/OS/works table and a "Human ran" placeholder.
- progress/journal/E-W1-05.md: filled in by me and by the helper script.
- progress/status.json, docs/manual/STEPS.md, progress/PROGRESS.md: written automatically by the helper's `start`/`log`/`done` commands, not edited by hand.

**What to do**
Commands (run each one from the repository root):

```
python scripts/agentkit.py start E-W1-05
python scripts/agentkit.py run -- bash -n tools/netem/check_netem.sh
python scripts/agentkit.py run -- test -f docs/manual/04-netem.md
sudo bash tools/netem/check_netem.sh
python scripts/agentkit.py done E-W1-05
```

1. Check the ground: `python --version` and `git status --short`. Expected a clean tree. Why: do not mix your work with someone else's.
2. Create and start the task branch: `git switch -c e/E-W1-05`, then `python scripts/agentkit.py start E-W1-05`. Why: the helper creates the journal and records progress.
3. Read the "Network emulation" row and the "netem unusable on some laptops" risk in `docs/spec/00-original-plan.md`. Why: netem is only needed for the final TCP comparison; everyone else uses the proxy/simulator.
4. Write `tools/netem/check_netem.sh` as above. Use `uname -s` and `EUID` guards with clear `die` messages, check for `ip`, `tc`, `ping`, `awk`, refuse to clobber existing `qa`/`qb` namespaces, install a `trap cleanup EXIT` **before** creating anything, then `ip netns add`, `ip link add ... type veth peer name`, move each end with `ip link set ... netns`, add `10.99.0.1/24` and `10.99.0.2/24`, bring the links up, add `tc qdisc add dev ... root netem delay 50ms loss 1%` on both ends, run `ip netns exec qa ping -c 5 -W 2 10.99.0.2`, and parse the `min/avg/max` line with `awk -F'/'`. Why: the trap guarantees cleanup even if a command fails.
5. Write `docs/manual/04-netem.md` with the exact human command, the sample output, why the RTT is ~100 ms (50 ms each way), the Docker command `docker run --rm -it --cap-add NET_ADMIN -v "$PWD":/work -w /work ubuntu:22.04 bash` plus `apt-get install -y iproute2 iputils-ping`, the results table and the "Human ran" heading. Why: a student without AI must be able to do the check from the manual alone.
6. Run `python scripts/agentkit.py run -- bash -n tools/netem/check_netem.sh`. Expected: no output, exit code 0. Why: this is the first `Done when:` command and checks the script parses.
7. Run `python scripts/agentkit.py run -- test -f docs/manual/04-netem.md`. Expected: no output, exit code 0. Why: this is the second `Done when:` condition (the manual exists).
8. A person with root runs `sudo bash tools/netem/check_netem.sh`, sees a ~100 ms average RTT, and pastes the whole output into `progress/journal/E-W1-05.md` under "Human ran" plus a row in the manual's table. Why: this machine has no passwordless sudo, so the AI cannot perform this step.
9. Fill this journal, run `python scripts/agentkit.py done E-W1-05`, then `git add -A && git commit -m "E-W1-05: Check netem on this machine (human steps inside)"` and `git push -u origin e/E-W1-05`. Why: record the work and share it; never force-push.

---

## E-W1-06 - Python throughput ceiling
_Finished: 2026-11-27 08:50:49_

**Files**
- bench/ceiling.py: new benchmark with five 2-second loops over verified 1200-byte datagrams (STREAM+header encode, AES-GCM seal, AES-GCM open, frame decode, all steps), printing packets/s and Mbit/s; the clock is checked every 100 packets and 256 prepared packets feed the open/decode rows.
- docs/report/throughput-ceiling.md: new report with the CPU model (AMD Ryzen 7 4800HS with Radeon Graphics), a table of the medians of three runs, the 50 %-of-row-(e) rule and the three raw runs.
- progress/journal/E-W1-06.md: filled in by me and by the helper script.
- progress/status.json, docs/manual/STEPS.md, progress/PROGRESS.md: written automatically by the helper's `start`/`log`/`done` commands, not edited by hand.

**What to do**
Commands (run each one from the repository root):

```
python scripts/agentkit.py start E-W1-06
python scripts/agentkit.py run -- python bench/ceiling.py
python scripts/agentkit.py run -- python bench/ceiling.py
python scripts/agentkit.py run -- python bench/ceiling.py
python scripts/agentkit.py run -- "grep -m1 'model name' /proc/cpuinfo"
python scripts/agentkit.py run -- make check
python scripts/agentkit.py done E-W1-06
```

1. Check the ground: `python --version` and `git status --short`. Expected a clean tree. Why: keep your work separate from other people's.
2. Create the branch: `git switch -c e/E-W1-06`. Then `python scripts/agentkit.py start E-W1-06`. Why: the helper creates the journal and marks the task in progress.
3. Read the "Performance ceiling" row of `docs/spec/00-original-plan.md`: pure Python plus AEAD will cap at tens of Mbit/s, and the emulated link, not the interpreter, must be the bottleneck. Why: this explains what the numbers will be used for.
4. Write `bench/ceiling.py`. Set `DURATION = 2.0`, `BATCH = 100`, `POOL_SIZE = 256`. Use a 1200-byte datagram: 17 header bytes + 16 AEAD tag + 5 STREAM frame overhead + 1162 payload bytes; verify with `_check_dgram_size`. Make one `PacketKeys` with the same send and receive key/IV so `seal` output can be `open`ed. Prepare 256 samples (header, header bytes, frame bytes, ciphertext). Write five small functions: encode a `Header` plus `encode_frame(StreamFrame(...))`; `KEYS.seal`; `KEYS.open`; `decode_frames`; and all of those plus `decode_packet`. In `_measure`, loop until `perf_counter()` passes a 2-second deadline, counting in batches of 100, then print `count / elapsed` as packets/s and `pps * 1200 * 8 / 1e6` as Mbit/s. Why: every row then does one 1200-byte packet per iteration and prints the same two units.
5. Run `python scripts/agentkit.py run -- python bench/ceiling.py` three times. Expected: five rows each time, exit code 0; e.g. row (e) around 60,000 packets/s / 590 Mbit/s. Why: three runs let us take a median instead of trusting one noisy sample.
6. Run `python scripts/agentkit.py run -- "grep -m1 'model name' /proc/cpuinfo"`. Expected on this machine: `AMD Ryzen 7 4800HS with Radeon Graphics`. Why: the CPU model belongs in the report so the numbers can be judged on other machines.
7. Write `docs/report/throughput-ceiling.md`: take the middle value of the three runs for each row (separately for packets/s and Mbit/s), put them in a table, add the CPU model, the raw runs, and the exact rule "all benchmark links run at no more than 50 percent of row (e)" = at most 295.83 Mbit/s here. Why: later benchmark tasks must pick link rates from this rule.
8. Run `python scripts/agentkit.py run -- python bench/ceiling.py` once more (the exact `Done when:` command), then `python scripts/agentkit.py run -- make check`. Expected: five rows, exit 0; ruff clean, `Success: no issues found in 22 source files`, `imports ok`, `208 passed`, exit 0. Why: prove the command works after all edits and that nothing else broke.
9. Fill this journal, run `python scripts/agentkit.py done E-W1-06`, then `git add -A && git commit -m "E-W1-06: Python throughput ceiling"` and `git push -u origin e/E-W1-06` if a remote exists. Why: record and share the work; never force-push.

---

## A-W1-99 - Gate G1
_Finished: 2026-11-27 08:56:28_

**Files**
- progress/gates/G1.md: created the G1 evidence table (one row per criterion command, with exit code and PASS/FAIL) plus the observed output summary.
- progress/journal/A-W1-99.md: this journal (goal, files, result, reproduce steps, step log).
- progress/status.json: modified only by the helper script (`start` / `log` / `done`), not edited by hand.

**What to do**
1. `cd` into the repository root and make sure the working tree is clean: `git status --short` (no output).
2. Start the gate: `python scripts/agentkit.py start A-W1-99`. Expected: a line beginning `STARTED A-W1-99` and the task text.
3. Make the branch: `git switch -c a/A-W1-99`. Expected: `Switched to a new branch 'a/A-W1-99'` (or Vietnamese equivalent on this machine: `Đã chuyển đến nhánh mới 'a/A-W1-99'`).
4. Run each criterion command and read its exit code:

   ```
   python scripts/agentkit.py run -- make check
   python scripts/agentkit.py run -- pytest tests/unit/test_contracts_frozen.py
   python scripts/agentkit.py run -- test -f docs/spec/FROZEN.md
   python scripts/agentkit.py run -- git rev-parse -q --verify refs/tags/contracts-v1
   python scripts/agentkit.py run -- pytest tests/unit/wire
   python scripts/agentkit.py run -- pytest tests/sim/test_g1_ping.py
   ```

   Expected: all exit code 0; `make check` -> ruff/mypy/imports ok and `208 passed` frozen tests -> `18 passed`; `test -f` -> no output; `git rev-parse` -> prints the tag's commit hash; wire -> `113 passed`; g1 ping -> `3 passed`.
   Why: `run --` records each command, its real exit code and its output in this journal, so the evidence can be checked by a human.
5. Write `progress/gates/G1.md`: a table with a row for each command above, its exit code and PASS (all rows PASS here).
6. Finish: `python scripts/agentkit.py done A-W1-99` -> expect `DONE`. Then commit with `git add -A` and `git commit -m "A-W1-99: Gate G1"`.
7. Stop. Do not start another task; a human must ask for the next one.

---

## B-W2-01 - StreamManager: streams, open and write
_Finished: 2026-11-27 09:02:59_

**Files**
- src/quiclite/core/streams/manager.py: implemented `__init__`, `_get_or_create`, `open_stream`, `write` and `has_pending`; the other five methods remain the frozen stubs for later tasks.
- tests/unit/streams/test_manager_basic.py: new file with six tests for id sequences, writing, has_pending and on-first-use stream creation.
- progress/journal/B-W2-01.md: this journal.
- progress/status.json: modified only by the helper script, not by hand.

**What to do**
1. From the repository root, check the ground: `git status --short` (empty) and `git branch --show-current`.
2. Start the task: `python scripts/agentkit.py start B-W2-01`. Expected: `STARTED B-W2-01` and the task text.
3. Make the branch: `git switch -c b/B-W2-01`. Expected: a new branch is created.
4. Open `src/quiclite/core/streams/manager.py`. Keep the frozen signatures. Add a private `_StreamState` dataclass holding a `SendStream` and a `RecvStream`, and a `_get_or_create()` helper that stores both halves in `self._streams` the first time an id is used. `__init__` sets `self._next_stream_id` to 0 for a client and 1 for a server. `open_stream()` returns that id and adds 4. `write()` calls `SendStream.write()` on the stream for `stream_id`. `has_pending()` returns True if any send side has pending bytes or a FIN. Leave `pop_frames`, `on_stream_frame`, `read_ready`, `on_frames_acked` and `on_frames_lost` as `raise NotImplementedError` — they are later tasks.
5. Create `tests/unit/streams/test_manager_basic.py` with these checks: three client ids equal `[0, 4, 8]`; three server ids equal `[1, 5, 9]`; `has_pending()` flips from False to True after `write(stream_id, b"hello")`; writing to unknown id 4 creates it (`4 in manager._streams`) and does not change the next opened id (0); writing to peer-opened id 1 works; an empty FIN-only write makes `has_pending()` True.
6. Run the checks (each must exit 0):

   ```
   python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_basic.py
   python scripts/agentkit.py run -- make types
   python scripts/agentkit.py run -- make check
   ```

   Expected: `6 passed`, mypy "Success: no issues found in 22 source files", and `make check` ending in `214 passed` (this count includes the six new tests).
   Why: `run --` records the real command, exit code and output; `make check` also proves the new manager code did not break earlier work.
7. Fill this journal, then `python scripts/agentkit.py done B-W2-01` (expect `DONE`), commit with `git add -A` and `git commit -m "B-W2-01: StreamManager: streams, open and write"`, and push the branch.
8. Stop. Do not start another task unless a human asks.

---

## C-W2-01 - ACK processing in Recovery
_Finished: 2026-11-27 09:07:47_

**Files**
- src/quiclite/core/recovery/loss.py: implemented `__init__`, `on_packet_sent`, `on_ack_received` and `can_send`; `on_timeout` and `next_timeout` stay stubs for task C-W2-03.
- tests/unit/recovery/test_recovery_ack.py: new file with five ACK-processing tests.
- progress/journal/C-W2-01.md: this journal.
- progress/status.json: modified only by the helper script, not by hand.

**What to do**
1. From the repository root check the ground: `git status --short` (empty) and `git branch --show-current`.
2. Start the task: `python scripts/agentkit.py start C-W2-01`. Expected: `STARTED C-W2-01` and the task text.
3. Make the branch: `git switch -c c/C-W2-01`. Expected: a new branch is created.
4. Edit `src/quiclite/core/recovery/loss.py`. Keep the frozen signatures. In `__init__`, set `bytes_in_flight = 0`, `cwnd = 12000` (`10 * 1200`), `ssthresh = float("inf")`, `probe_needed = False`, and build a `RttEstimator` and a `SentPackets` helper; copy the estimator's initial `smoothed_rtt`. In `on_packet_sent`, ignore non-ack-eliciting packets; otherwise add a `SentPacket` with `time_sent=now`, `size` and a copy of `frames`, increase `bytes_in_flight` by `size`, and remember `last_ack_eliciting_time`. In `on_ack_received`, use `SentPackets.in_ranges(ack.ranges)`; if empty, return `AckResult([], [])`; if `ack.largest` is among the newly acked, call `RttEstimator.update(now - time_sent, ack.delay_us / 1e6, config.max_ack_delay)` and refresh `self.smoothed_rtt`; pop each acked packet, subtract its size from `bytes_in_flight`, raise `largest_acked`, and return `AckResult(acked, [])`. `can_send` returns `True` for now. Leave `on_timeout` and `next_timeout` as stubs.
5. Create `tests/unit/recovery/test_recovery_ack.py` with five tests: (a) send pns 0..4 of 1200 bytes at t=0, ACK `AckFrame(largest=4, delay_us=0, ranges=((0, 4),))` at t=0.1 — expect five acked, empty lost, `bytes_in_flight == 0`, `largest_acked == 4`, `smoothed_rtt == 0.1`; (b) ACK again — expect empty acked/lost and unchanged RTT; (c) send pn 0 then pn 5, ACK pn 0 with `largest=0` at t=0.1, then ACK range `(5, 5)` with `largest=0` at t=0.5 — expect pn 5 acked but `smoothed_rtt` still 0.1; (d) send a non-ack-eliciting packet — expect it is not stored and no RTT sample; (e) `can_send` returns True.
6. Run the checks (each must exit 0):

   ```
   python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_ack.py
   python scripts/agentkit.py run -- make types
   python scripts/agentkit.py run -- make check
   ```

   Expected: `5 passed`, mypy "Success: no issues found in 22 source files", and `make check` ending in `219 passed` (includes the five new tests).
   Why: `run --` records the real command, exit code and output; `make check` also proves earlier work still passes.
7. Fill this journal, then `python scripts/agentkit.py done C-W2-01` (expect `DONE`), commit with `git add -A` and `git commit -m "C-W2-01: ACK processing in Recovery"`, and push the branch.
8. Stop. Do not start another task unless a human asks.

---

## E-W1-99 - Verification note for gate G1
_Finished: 2026-11-27 09:11:51_

**Files**
- progress/gates/G1-sim.md: new verification note with the simulator pass count (24) and the honest netem-status summary.
- progress/journal/E-W1-99.md: this journal.
- progress/status.json: modified only by the helper script, not by hand.

**What to do**
1. From the repository root check the ground: `git status --short` (empty) and `git branch --show-current`.
2. Start the task: `python scripts/agentkit.py start E-W1-99`. Expected: `STARTED E-W1-99` and the task text.
3. Make the branch: `git switch -c e/E-W1-99`. Expected: a new branch is created.
4. Run the simulator suite:

   ```
   python scripts/agentkit.py run -- pytest tests/sim
   ```

   Expected: `24 passed in 0.14s` and exit code 0. Why: this is the task's only measurement; `run --` records the real output.
5. Gather netem evidence, do not guess: read `docs/manual/04-netem.md` (the results table is blank) and the "Human ran" section of `progress/journal/E-W1-05.md` (one pasted run: 5/5 packets, 0% loss, average RTT 120.179 ms, no name or OS). Why: the task asks for each student's reported status, and inventing one would be fake evidence.
6. Write `progress/gates/G1-sim.md` with a table for the command, exit code and 24 passing tests, a table of the netem statuses actually found (one unnamed human run: works; all other students: no report), and a short conclusion.
7. Run the checks (each must exit 0):

   ```
   python scripts/agentkit.py run -- test -s progress/gates/G1-sim.md
   python scripts/agentkit.py run -- make check
   ```

   Expected: no output with exit 0 for the note; `make check` ending in `219 passed`. Why: prove the note is non-empty and the code base is still green.
8. Fill this journal, then `python scripts/agentkit.py done E-W1-99` (expect `DONE`), commit with `git add -A` and `git commit -m "E-W1-99: Verification note for gate G1"`, and push the branch.
9. Stop. Do not start another task unless a human asks.

---

## A-W2-01 - AckTracker
_Finished: 2026-11-27 09:23:28_

**Files**
- src/quiclite/core/ack_tracker.py: replaced the 4 NotImplementedError stubs with a working AckTracker (added __init__ and a 16-range limit constant).
- tests/unit/test_ack_tracker.py: new, 9 tests (ranges, duplicates, ack-eliciting flag, empty build, 16-range cap, delay_us).
- progress/status.json and progress/journal/A-W2-01.md: written by the helper script, not edited by hand.

**What to do**
1. Read `docs/spec/02-contracts.md` section `core/ack_tracker.py` and `docs/spec/01-wire-format.md` section 5 (ACK rules). Why: they fix the method signatures and the newest-first / gap / largest rules an ACK frame must obey.
2. Write `tests/unit/test_ack_tracker.py` first, with one test per rule: 0,1,2 -> ((0, 2),); 0,1,3,4,7 -> ((7, 7), (3, 4), (0, 1)); duplicate detection; out-of-order merging; should_send_ack only after an ack-eliciting packet and cleared by on_ack_sent; build_ack None when empty; at most 16 newest ranges; delay_us from the largest pn's arrival, never negative. Why: the tests describe the wanted behaviour before any code exists.
3. Run the tests while the module is still the stub:
   ```
   pytest tests/unit/test_ack_tracker.py -q
   ```
   Expected: 9 failures, all `NotImplementedError`.
4. Implement `AckTracker` in `src/quiclite/core/ack_tracker.py`. Key idea: keep one sorted list of disjoint inclusive (start, end) ranges, oldest first. For a new pn, walk the list and absorb every range that overlaps or touches it (end + 1 == start), leaving gaps intact; a set-like `is_duplicate` checks membership in those ranges. Keep the arrival time of the largest pn separately; `build_ack` reverses the ranges, takes the newest 16, sets `largest` to the first range's end, and computes `max(0, int((now - largest_arrival) * 1_000_000))`. A boolean set only by ack-eliciting packets is cleared by `on_ack_sent`. `build_ack` does not clear it or change state.
5. Run the tests again:
   ```
   pytest tests/unit/test_ack_tracker.py -q
   ```
   Expected: `9 passed`.
6. Check types and everything else:
   ```
   make types
   make check
   ```
   Expected: `Success: no issues found in 22 source files`, then ruff clean, `imports ok`, and `228 passed`.

---

## B-W2-02 - pop_frames: retransmits first, then round-robin
_Finished: 2026-11-27 09:40:10_

**Files**
- src/quiclite/core/streams/manager.py: implemented `pop_frames`; added `__init__` bookkeeping (`_sent`, `_sent_fin`, `_rr_last`) and two private helpers `_is_retransmit` / `_pop_one`.
- tests/unit/streams/test_manager_pop.py: new, 5 tests (round-robin order, encoded-size budget, lost-before-new, tiny budget, pointer continuity).
- progress/status.json and progress/journal/B-W2-02.md: written by the helper script, not edited by hand.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5 (rules for `pop_frames` and `SendStream`) and `docs/spec/01-wire-format.md` section 5 (STREAM frame bytes). Why: they give the exact order rules and the maximum frame overhead.
2. In `src/quiclite/core/streams/manager.py`, add bookkeeping to `__init__`: a list of already-popped byte ranges per stream, a set of streams whose FIN was popped, and a round-robin pointer (starts at `None`). Why: a pending range that overlaps an already-popped range is a retransmission, so it can be recognised without changing `SendStream`.
3. Write `_pop_one(stream_id, max_bytes)`: peek the first pending range's offset, compute `overhead = 1 + varint_size(stream_id) + varint_size(offset) + 2`, set `max_len = min(available, max_bytes - overhead)` (use 1 for a FIN-only frame), call `send.pop(max_len)`, record the popped range/FIN, and return a `StreamFrame`. Return `None` when the budget cannot fit the overhead.
4. Write `pop_frames(max_bytes)`: first drain retransmitting streams in stream-id order, then walk the other pending streams one chunk each in a round-robin that starts after the pointer from the previous call. Subtract `encoded_size(frame)` from the remaining budget after each frame.
   ```
   pytest tests/unit/streams/test_manager_pop.py -q
   make types
   make check
   ```
   Expected: `5 passed`, mypy clean, then `233 passed`.
5. Why the budget is safe: the worst-case header is `1 + varint_size(stream_id) + varint_size(offset) + 2` bytes, so a chunk of at most `max_bytes - overhead` data bytes always encodes within `max_bytes`. Key idea to remember: lost/new classification is derived from ranges the manager already handed out; `on_frames_lost()` in B-W2-04 only needs to call `SendStream.on_lost()` and the manager will prioritise it automatically.

---

## B-W2-03 - Receive side: on_stream_frame and read_ready
_Finished: 2026-11-27 09:49:45_

**Files**
- src/quiclite/core/streams/manager.py: implemented `on_stream_frame` and `read_ready`; added `_bytes_frame_would_add` helper and a `ReceiveWindowExceeded` import.
- tests/unit/streams/test_manager_recv.py: new, 6 tests (reassembly on two streams, FIN once, FIN before data, per-stream window, connection window stores nothing, duplicates not double-counted).
- progress/status.json and progress/journal/B-W2-03.md: written by the helper script, not edited by hand.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5, especially the `RecvStream` and receive-window bullets. Why: the spec says bytes are delivered only when contiguous, FIN is reported once, and a window violation stores nothing.
2. Implement `on_stream_frame(frame)` in `src/quiclite/core/streams/manager.py`. Get or create the stream with `_get_or_create` (that already passes `Config.stream_recv_window` to `RecvStream`). Why: a received frame on an unknown stream must still be buffered.
3. Before storing, add up `recv.buffered_bytes()` over all streams and work out how many NEW bytes this frame would add. For an existing stream, count bytes at or after `recv.read_offset` that are not already in `recv._segments`. If the total would exceed `Config.conn_recv_window`, raise `ReceiveWindowExceeded` before calling `recv.on_frame`. Why: a rejected frame must not leave partial state behind.
4. Implement `read_ready()` by calling `recv.read()` on streams in sorted id order and collecting `(stream_id, data, fin)` only when `data` or `fin` is present. Why: `RecvStream.read()` already advances `read_offset` and marks the FIN as delivered, so nothing is returned twice.
5. Run the checks:
   ```
   pytest tests/unit/streams/test_manager_recv.py -q
   make types
   make check
   ```
   Expected: `6 passed`, mypy clean, then `239 passed`.

---

## B-W2-04 - Acked and lost routing, FIN retransmit
_Finished: 2026-11-27 09:54:18_

**Files**
- src/quiclite/core/streams/manager.py: implemented `on_frames_acked` and `on_frames_lost`; acked spans are also removed from the manager's sent-range bookkeeping and acked FINs from `_sent_fin`.
- tests/unit/streams/test_manager_loss.py: new, 7 tests (lost-before-new, acked never retransmitted, lost FIN, FIN-only loss, double loss, ack-then-lost duplicate, non-STREAM frames ignored).
- progress/status.json and progress/journal/B-W2-04.md: written by the helper script, not edited by hand.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5, especially the FIN bullet. Why: it says a lost FIN is re-queued just like data and must be sent again.
2. Implement `on_frames_lost(frames)` in `src/quiclite/core/streams/manager.py`: skip anything that is not a `StreamFrame`, then call `self._get_or_create(frame.stream_id).send.on_lost(frame.offset, len(frame.data), frame.fin)`. Why: `SendStream.on_lost` already re-inserts only the un-acked parts, so an ack-then-lost duplicate report is harmless. No extra manager flag is needed: `pop_frames` from B-W2-02 recognises a retransmission because the re-inserted pending range overlaps a range this manager previously popped.
3. Implement `on_frames_acked(frames)` the same way with `send.on_acked(...)`, and drop those ranges from `_sent` (and the stream from `_sent_fin` when `fin` is set). Why: acked bytes are no longer in flight and must not be treated as retransmissions later.
4. Write the tests and run:
   ```
   pytest tests/unit/streams/test_manager_loss.py -q
   pytest tests/unit/streams
   make check
   ```
   Expected: `7 passed`, then `46 passed`, then ruff/mypy/import checks clean and `246 passed`.
5. Key idea: both methods route by frame type and stream id, and all loss/ack bookkeeping lives in `SendStream`; the manager only maintains the small `_sent` record used to prioritise retransmissions.

---

## B-W2-99 - Pair test of manager send and receive
_Finished: 2026-11-27 10:26:01_

**Files**
- tests/unit/streams/test_manager_pair.py: new, one pair test connecting a client and a server StreamManager by hand with seeded 20 % frame loss.
- progress/status.json and progress/journal/B-W2-99.md: written by the helper script, not edited by hand. No production code was changed.

**What to do**
1. Read `docs/spec/04-test-catalog.md` row R2. Why: it says delivered bytes must equal the original and FIN must be seen exactly once.
2. Create `tests/unit/streams/test_manager_pair.py`. Make four deterministic 100 KB payloads with `random.Random(stream_id).randbytes(100_000)` and write them to streams 0, 4, 8, 12 with `fin=True` on a client `StreamManager`. Why: deterministic bytes make a byte-exact comparison possible.
3. Loop at most 5000 rounds: call `client.pop_frames(1100)`; use a separate `random.Random(20261127)` to drop each frame with probability 0.2, calling `client.on_frames_lost([dropped...])` for those and `server.on_stream_frame(frame)` for the rest. Why: this exercises retransmission instead of only the happy path.
4. After every round call `server.read_ready()`, append data to a per-stream `bytearray`, and record each FIN in a set (asserting it was not seen before). Stop when all four streams match their payloads and all four FINs arrived; assert that at least one frame was dropped.
   ```
   pytest tests/unit/streams/test_manager_pair.py
   make check
   ```
   Expected: `1 passed`, then ruff/mypy/import checks clean and `247 passed`.
5. Key idea: the two managers never touch sockets or time; the test is the "network", carrying plain `StreamFrame` objects and deliberately losing some of them.

---

## C-W2-02 - Packet and time threshold loss detection
_Finished: 2026-11-27 10:32:30_

**Files**
- src/quiclite/core/recovery/loss.py: added the constants `K_PACKET_THRESHOLD = 3`, `K_TIME_THRESHOLD = 9/8`, `K_GRANULARITY = 0.001`; added `loss_time` and `pto_count` state; implemented `detect_lost(now)`; called it at the end of `on_ack_received` and reset `pto_count`; added the loss-timer branch of `on_timeout` (the PTO branch stays for C-W2-03).
- tests/unit/recovery/test_recovery_loss.py: new file with 4 tests covering packet threshold, the not-yet-lost case that arms `loss_time`, time-threshold loss at ACK, and `loss_time` firing through `on_timeout`.

**What to do**
1. Make sure the dev tools are installed: `python -m pip install -e ".[dev]"` (or ask the tutor for the prepared environment).
2. Start from the repo root and switch to the task branch: `git switch c/C-W2-02`.
3. Read the rule you must follow: `sed -n '56,68p' docs/spec/03-algorithms.md`. It says a packet is lost if `largest_acked - pn >= 3` OR `now - time_sent >= max(9/8 * max(smoothed_rtt, latest_rtt), 0.001)`.
4. Open `src/quiclite/core/recovery/loss.py`. Check the three constants at the top and the new `detect_lost` method. It loops over `self._sent.older_than_or_equal(self.largest_acked)`, appends lost packets, calls `self._sent.pop(pkt.pn)` and subtracts `pkt.size` from `bytes_in_flight`, then sets `loss_time = min(waiting_until)` (or `None`).
5. Check `on_ack_received` ends with `lost = self.detect_lost(now)` and `self.pto_count = 0`, and that `on_timeout` calls `detect_lost(now)` when `loss_time <= now`.
6. Run the new tests: `python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_loss.py`. Expected: `4 passed`, exit code 0.
7. Run all recovery tests: `python scripts/agentkit.py run -- pytest tests/unit/recovery -q`. Expected: `19 passed`, exit code 0.
8. Run the type check: `python scripts/agentkit.py run -- make types`. Expected: `Success: no issues found in 22 source files`, exit code 0.
9. Run everything: `python scripts/agentkit.py run -- make check`. Expected: ruff reports `All checks passed!`, mypy succeeds, `imports ok`, and `251 passed`, exit code 0.
````text
git switch c/C-W2-02
python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_loss.py
python scripts/agentkit.py run -- pytest tests/unit/recovery -q
python scripts/agentkit.py run -- make types
python scripts/agentkit.py run -- make check
````
Expected: 4 passed; 19 passed; "Success: no issues found in 22 source files"; ruff clean, mypy clean, imports ok, 251 passed. Every command exits 0.
Why: these commands prove the implementation matches the spec, does not break earlier work, and passes the repository's lint, type, import and full test gates.

---

## C-W2-03 - PTO: on_timeout and next_timeout
_Finished: 2026-11-27 10:48:48_

**Files**
- src/quiclite/core/recovery/loss.py: added `MAX_PTO_BACKOFF_EXP = 6`; implemented `next_timeout()` with loss-timer priority, the no-in-flight case and the PTO deadline; replaced the PTO `NotImplementedError` in `on_timeout(now)` with `pto_count += 1`, `probe_needed = True`, `return []`.
- tests/unit/recovery/test_recovery_pto.py: new file with 5 tests covering the no-timer case, the initial base interval (1.024 s), PTO doubling, loss-timer priority and the ACK reset of `pto_count`.

**What to do**
1. From the repo root, switch to the task branch: `git switch c/C-W2-03`.
2. Read the rules: `sed -n '56,68p' docs/spec/03-algorithms.md`. Step 6 is `next_timeout()`; step 7 is `on_timeout(now)`.
3. Open `src/quiclite/core/recovery/loss.py`. Find `MAX_PTO_BACKOFF_EXP = 6` near the other constants.
4. Check `next_timeout()`: it returns `self.loss_time` if set; else `None` if `not self._sent.any_ack_eliciting()`; else `last_ack_eliciting_time + pto_interval * 2.0 ** min(self.pto_count, 6)`, with `pto_interval = smoothed_rtt + max(4 * rttvar, 0.001) + config.max_ack_delay`.
5. Check `on_timeout(now)`: the loss-timer branch is first; otherwise `pto_count` grows by one, `probe_needed` becomes True and the method returns `[]`.
6. Run these commands from the repo root:
````text
git switch c/C-W2-03
python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_pto.py
python scripts/agentkit.py run -- pytest tests/unit/recovery
python scripts/agentkit.py run -- make check
````
Expected: `5 passed`, then `24 passed`, then ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, `256 passed`. Every command exits 0.
Why: the first command checks the new PTO behaviour, the second proves the earlier recovery tests still pass, and the third runs every repository gate (lint, types, import check, all tests).

---

## D-W2-01 - Handshake client side and message parsing
_Finished: 2026-11-27 10:54:07_

**Files**
- src/quiclite/core/crypto/handshake.py: implemented the client half of `Handshake`: X25519 private key from `rng.randbytes(32)`, deterministic `start()` ClientHello (`0x01 || 32-byte pub` at offset 0) for clients and `[]` for servers, `keys` property, and client `on_crypto()` that parses a ServerHello (`0x02 || 32 bytes`), derives crossed keys, returns `[]`, ignores repeats and raises `ProtocolError` on a wrong type byte or length.
- tests/unit/crypto/test_handshake_client.py: new unit tests for the deterministic 33-byte ClientHello, `[]` from server `start()`, `keys is None` before the ServerHello, crossed keys after it, `ProtocolError` on four malformed messages, and idempotence of a repeated ServerHello.

**What to do**
1. Make sure the dependencies are installed: `python -m pip install -e ".[dev,bench,demo]"`.
2. Create a branch: `git switch -c d/D-W2-01`.
3. Start the task: `python scripts/agentkit.py start D-W2-01` (creates this journal).
4. Open `src/quiclite/core/crypto/handshake.py` and replace the `NotImplementedError` bodies:
   - In `__init__`: store `is_client`, build `self._private = X25519PrivateKey.from_private_bytes(rng.randbytes(32))`, keep the raw public bytes via `public_bytes(Encoding.Raw, PublicFormat.Raw)`, and set `self._server_pub = None`, `self._keys = None`.
   - In `start()`: for a client return `[CryptoFrame(0, b"\x01" + self._client_pub)]`; for a server return `[]`.
   - In `keys`: return `self._keys`.
   - In `on_crypto()`: for a client call a helper that requires exactly 33 bytes with first byte `0x02` (else `raise ProtocolError`), and if no ServerHello has been seen yet exchanges with the peer public key and calls `derive_keys(shared, client_pub, server_pub, True)` to fill `self._keys`; return `[]`. A repeated ServerHello returns `[]` without changing `keys`.
   - Expected: the server half is intentionally left for D-W2-02 and raises `NotImplementedError`.
5. Create `tests/unit/crypto/test_handshake_client.py` with tests that: build `Handshake(True, random.Random(1))`, assert `start()` gives one frame at offset 0 of exactly 33 bytes starting with `0x01`, and that a second client with the same seed produces the identical frame; assert `Handshake(False, random.Random(1)).start() == []`; assert `keys is None` before calling `on_crypto`; build a ServerHello from an independently generated X25519 key (`random.Random(2).randbytes(32)`), feed `CryptoFrame(0, b"\x02" + pub)`, and assert `on_crypto()` returns `[]` and `keys` equals `derive_keys(..., True)` with keys crossed against `derive_keys(..., False)`; parametrize bad payloads (`b""`, 31-byte and 33-byte keys, and first byte `0x03`) and assert `ProtocolError` with `keys` still `None`; feed the same good ServerHello twice and assert the `keys` object is unchanged.
6. Run each command with the helper so it is recorded:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_handshake_client.py
   python scripts/agentkit.py run -- make types
   python scripts/agentkit.py run -- make check
   ```
   Expected: `9 passed in 0.13s`, exit 0; `Success: no issues found in 22 source files`, exit 0; ruff ok, mypy ok, imports ok, `265 passed`, exit 0.
7. Fill sections 2-5 of this journal, then run the close and commit commands:
   ```
   python scripts/agentkit.py done D-W2-01
   git add -A
   git commit -m "D-W2-01: Handshake client side and message parsing"
   ```
   Expected: `DONE D-W2-01` and a one-file-per-message commit. Why: the helper updates `progress/status.json` and the manual, so a student must not edit those by hand.
8. Key idea: the handshake is a pure state machine driven by CRYPTO frame bytes and injected randomness, so it never reads time, sockets or OS randomness. The client keeps its X25519 private key and public bytes, emits `0x01 || pub` once, and on a well-formed `0x02 || server_pub` performs an X25519 exchange and calls `derive_keys` to get four HKDF-derived keys, with `send` on one side equal to `recv` on the other. Repeated hellos return `[]` without touching stored keys; malformed bytes raise `ProtocolError`. The specs (03 section 2, 01 section 9) pin the message bytes and key schedule, and a seeded `random.Random` makes tests deterministic without any network or secrets.

---

## D-W2-02 - Handshake server side and idempotence
_Finished: 2026-11-27 11:53:21_

**Files**
- src/quiclite/core/crypto/handshake.py: added the server half of `on_crypto`: parse a ClientHello (`0x01 || 32 bytes`), derive crossed keys immediately with `derive_keys(..., False)`, answer with `[CryptoFrame(0, b"\x02" + server_pub)]`, return that exact same frame for an identical repeated ClientHello and `[]` for a different one; factored hello parsing and X25519 exchange into small helpers and renamed `_client_pub` to `_my_pub` so the name is correct for both roles.
- tests/unit/crypto/test_handshake_pair.py: new pair tests that exchange frames to completion, check crossed keys and seal/open in both directions, check duplicate and different ClientHellos, and check `ProtocolError` on five garbage payloads.

**What to do**
1. Read docs/spec/03-algorithms.md section 2, steps 5 to 7. Why: it fixes the message bytes, who sends what, and the idempotence rule for a repeated ClientHello.
2. Create a branch and start the task:
   ```
   git switch -c d/D-W2-02
   python scripts/agentkit.py start D-W2-02
   ```
   Expected: a new journal at progress/journal/D-W2-02.md and status `in_progress`.
3. Open `src/quiclite/core/crypto/handshake.py`. In `__init__`, store the local public key in `_my_pub`, add `_peer_pub = None` and `_server_hello_frame = None`. In `on_crypto`, dispatch to `_on_server_hello` when `is_client`, else to `_on_client_hello`. Why: both roles now share one entry point and the peer key is tracked separately from our own.
4. Implement the server helper. Key idea: validate `data` is exactly 33 bytes with first byte `0x01` (else `raise ProtocolError`), extract the client public key, and if `_peer_pub` is already set return the stored ServerHello frame only for an identical key, otherwise `[]`. On the first hello, exchange against that public key, call `derive_keys(shared, client_pub, self._my_pub, False)`, remember the peer key, build `CryptoFrame(0, b"\x02" + self._my_pub)`, store and return it. Expected: server keys are non-None as soon as the ClientHello is accepted; a duplicate gets the very same frame object back.
5. Write `tests/unit/crypto/test_handshake_pair.py`. Build `Handshake(True, random.Random(1))` and `Handshake(False, random.Random(2))`, pass the client's `start()` frames to the server and its replies back to the client in a loop until nothing is left. Assert both `keys` are non-None, `client.keys.send_key == server.keys.recv_key` and the reverse (also the IVs), and that a frame sealed by one side opens on the other (plus a wrong-pn `AuthError`). Feed the same ClientHello twice and assert the returned frame is the same object; feed a ClientHello from `random.Random(3)` and assert `[]` with unchanged keys. Parametrize bad payloads (`b""`, 31- and 33-byte keys, first byte `0x02` or `0x03`) and assert `ProtocolError` with `keys is None`.
6. Run the checks with the helper so they are recorded:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto
   python scripts/agentkit.py run -- make check
   ```
   Expected: `27 passed in 0.25s`, exit 0; then ruff ok, mypy success on 22 files, imports ok, `274 passed`, exit 0.
7. Close and commit:
   ```
   python scripts/agentkit.py done D-W2-02
   git add -A
   git commit -m "D-W2-02: Handshake server side and idempotence"
   ```
   Expected: `DONE D-W2-02. Manual updated: docs/manual/STEPS.md`, then a commit. Why: the helper writes status.json and the manual; never edit those by hand.
8. The whole handshake is a pure state machine: randomness and bytes come in as arguments, no sockets or clock are used. Both sides derive the same four HKDF keys from the same X25519 shared secret, with salt `client_pub || server_pub`, so one side's send key is the other's receive key. Replaying the first hello is cheap and safe because the server remembers the exact frame it already sent.

---

## E-W2-01 - Reorder, duplication, jitter
_Finished: 2026-11-30 12:28:10_

**Files**
- tools/sim/link.py: added `jitter`, `reorder`, `dup` keyword args (all default 0.0) to `SimLink.__init__` and stored them; `send()` now applies uniform jitter, a 3 x delay penalty when reordered, and an extra copy at `arrival + delay/2` when duplicated. With all three at 0.0 the old timing and RNG draws are unchanged.
- tests/sim/test_sim_link_extra.py: new file with three seeded tests: ~5 % out-of-order arrivals at `reorder=0.05` over 10,000 packets, ~2 % duplicated indices at `dup=0.02` over 10,000 packets, and identical (index, time) sequences for the same seed with jitter + reorder + dup enabled.
- progress/journal/E-W2-01.md: this journal (goal, results, reproduce steps, step log).
- progress/status.json: updated by the helper script, not edited by hand.

**What to do**
1. Make a branch: `git switch -c e/E-W2-01`. Why: keep this task's work separate.
2. Open `tools/sim/link.py`. In `SimLink.__init__`, add three keyword arguments after `loss`: `jitter: float = 0.0, reorder: float = 0.0, dup: float = 0.0`, and store each one on `self` (`self.jitter = jitter`, etc.). Why: defaults of 0.0 mean old callers behave exactly as before.
3. Still in `send()`, replace the single `self.scheduler.at(now + self.delay, ...)` call with: `arrival = now + self.delay`; if `self.jitter`, add `self.rng.uniform(0.0, self.jitter)`; if `self.reorder` and `self.rng.random() < self.reorder`, add `3 * self.delay`; schedule the main delivery at `arrival`; then if `self.dup` and `self.rng.random() < self.dup`, schedule a second delivery at `arrival + self.delay / 2`. Why: each new random draw is guarded by its feature, so with the old defaults no extra random numbers are consumed and the old tests still pass.
4. Create `tests/sim/test_sim_link_extra.py` with a helper `_arrivals(seed, count, **kwargs)` that sends packets numbered 0..count-1 at time 0.0 through a `SimLink` with a `Scheduler` and `random.Random(seed)`, records `(packet_index, scheduler.now)` on delivery, then drains the scheduler. Add three tests: (a) `_out_of_order()` counts deliveries whose index is smaller than an already-seen higher index; assert 400 < count < 600 for `reorder=0.05`, 10,000 packets, seed 1234; (b) `Counter` the delivered indices and assert 150 < number delivered twice < 250 for `dup=0.02`, 10,000 packets, seed 1234; (c) assert two runs with seed 99, `jitter=0.01, reorder=0.1, dup=0.05` give identical arrival lists, and seed 100 differs. Why: the counts prove the probabilities work and the seed check proves determinism.
5. Run these commands one at a time, each recorded with the helper:
   ````text
   python scripts/agentkit.py run -- pytest tests/sim/test_sim_link.py -q
   python scripts/agentkit.py run -- pytest tests/sim/test_sim_link_extra.py -q
   python scripts/agentkit.py run -- pytest tests/sim
   python scripts/agentkit.py run -- make check
   ````
   Expected output (exit code 0 for each): `...... [100%]` (old tests), `... [100%]` (new tests), `27 passed in 0.24s` (time varies; the task's Done-when command), then ruff "All checks passed!", mypy "Success: no issues found in 22 source files", "imports ok", and `277 passed in 47.06s` (time varies). Why: this proves old behaviour, new behaviour, the full simulator suite, and the whole project all still work.
6. Optional measurement: `python scripts/agentkit.py run -- python -c "import sys; sys.path.insert(0,'tests/sim'); from test_sim_link_extra import _arrivals, _out_of_order; from collections import Counter; a=_arrivals(1234,10000,reorder=0.05); print('out_of_order', _out_of_order(a)); b=_arrivals(1234,10000,dup=0.02); print('duplicated', sum(1 for n in Counter(i for i,_ in b).values() if n>1), 'arrivals', len(b))"` -> `out_of_order 488` and `duplicated 201 arrivals 10201`. Why: shows the real probabilities behind the test bounds.

---

## E-W2-02 - qlog sink
_Finished: 2026-11-30 12:31:25_

**Files**
- tools/qlog_sink.py: new file. `QlogFile(path)` opens a JSON-lines file for appending, `__call__(event)` writes one `json.dumps` line and flushes every 100 events, `close()` flushes/closes and makes later writes raise `ValueError`, and `__enter__`/`__exit__` make it a context manager. `read_qlog(path)` returns all stored events as dicts. `QlogMemory` collects events on `events` for tests.
- tests/sim/test_qlog_sink.py: new file with four tests: three events round-trip through a `with QlogFile(...)`, writing after `close()` raises `ValueError` and leaves the file unchanged, the 100th event is visible on disk before close, and `QlogMemory` keeps an event.
- progress/journal/E-W2-02.md: this journal (goal, results, reproduce steps, step log).
- progress/status.json: updated by the helper script, not edited by hand.

**What to do**
1. Make a branch: `git switch -c e/E-W2-02`. Why: keep this task's work separate.
2. Create `tools/qlog_sink.py`. Import `json`, `Path`, `TracebackType`, and `Any`. Define `QlogFile` with `__init__(self, path: str | Path)` that opens the file in append text mode (`"a"`, utf-8) and sets `_count = 0`, `_closed = False`. Why: append mode keeps earlier events, and the flags track flushing and closing.
3. In the same class add `__call__(self, event: dict) -> None`: if `self._closed`, raise `ValueError("qlog file is closed")`; else write `json.dumps(event) + "\n"`, increment `_count`, and call `self._file.flush()` when `_count % 100 == 0`. Why: one event per JSON line, periodic flush for long runs, and no silent writes after close.
4. Add `close()` (close the file once and mark it closed), `__enter__()` returning `self`, and `__exit__(...)` calling `close()`. Add module-level `read_qlog(path) -> list[dict]` that opens the file for reading and returns `[json.loads(line) for line in file if line.strip()]`. Add `QlogMemory` with `self.events = []` and `__call__` that appends the event. Why: `with QlogFile(p) as qlog:` works as a `QlogSink`, and tests can read or inspect events easily.
5. Create `tests/sim/test_qlog_sink.py` with four pytest tests using `tmp_path`: (a) write three `{"t", "name", "data"}` events via `with QlogFile(path)` and assert `read_qlog(path) == events`; (b) write one event, `close()`, then assert `pytest.raises(ValueError)` on another write and that `read_qlog(path)` still has only the first event; (c) write 100 events and assert `len(read_qlog(path)) == 100` before `close()` (proves the flush); (d) assert `QlogMemory()` stores an event on `.events`. Why: these cover round-trip, closed-file behaviour, flushing and the in-memory sink.
6. Run each command and check the output:
   ````text
   python scripts/agentkit.py run -- pytest tests/sim/test_qlog_sink.py
   python scripts/agentkit.py run -- pytest tests/sim -q
   python scripts/agentkit.py run -- make check
   ````
   Expected (exit code 0 each): `4 passed in 0.15s` (time varies), 31 dots with `[100%]`, then ruff "All checks passed!", mypy "Success: no issues found in 22 source files", "imports ok", and `281 passed in 46.78s` (time varies). Why: proves the new sink works, the simulator suite is unaffected, and the whole project still passes lint, types, imports and tests.

---

## A-W2-02 - Connection receive path (plaintext)
_Finished: 2026-11-30 12:39:33_

**Files**
- src/quiclite/core/connection.py: replaced the PING-only stub `__init__` with StreamManager / Recovery / Handshake / AckTracker, an event deque, `crypto_queue`, a `pn` counter and a `closed` flag; implemented `receive_datagram` (spec 03 section 4), small private helpers (`_qlog`, `_emit_close`, `_maybe_handshake_done`, `_handle_frame`) and `next_event`; kept the week-1 PING send behaviour and added a few qlog events.
- tests/unit/test_connection_receive.py: new, 10 tests using real wire encoders for STREAM, CRYPTO, ACK, PING and CLOSE plus duplicates, garbage, receive-window overflow and HandshakeDone.
- progress/status.json and progress/journal/A-W2-02.md: written by the helper script, not edited by hand.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 4 and the `core/connection.py` contract in `docs/spec/02-contracts.md`. Why: the receive steps and the method signatures are fixed there.
2. Start the task with `python scripts/agentkit.py start A-W2-02` and switch to branch `a/A-W2-02`. Why: the helper creates the journal and keeps the work isolated.
3. Look at the collaborators you must call: `AckTracker` (`src/quiclite/core/ack_tracker.py`), `StreamManager` (`src/quiclite/core/streams/manager.py`), `Recovery` (`src/quiclite/core/recovery/loss.py`), `Handshake` (`src/quiclite/core/crypto/handshake.py`) and the wire codecs. Why: their exact method names and return types are what your code must use.
4. In `src/quiclite/core/connection.py`, build the helpers in `__init__`: `StreamManager(is_client, config)`, `Recovery(config)`, `Handshake(is_client, rng)`, `AckTracker()`, `deque()` for events, `[]` for `crypto_queue`, `pn = 0`, `closed = False`. Keep `config.encrypt = False` as the plaintext test mode.
5. Implement `receive_datagram(data, now)` in this order: `decode_packet` (on `DecodeError`, `stats["decode_errors"] += 1` and return); if `closed`, return; server copies `cid` from the first packet; decode frames (bad plaintext HANDSHAKE frames -> drop silently); `ack_tracker.is_duplicate(pn)` -> `stats["duplicates"] += 1` and return; for each frame dispatch STREAM to `streams.on_stream_frame`, ACK to `recovery.on_ack_received` then `streams.on_frames_acked` / `on_frames_lost` plus re-queue lost `CryptoFrame`s, CRYPTO to `handshake.on_crypto` and queue the reply, PING counted, CLOSE emits one `Closed` and sets `closed`; on `ReceiveWindowExceeded` return without acking; otherwise `ack_tracker.on_packet_received(pn, now, ack_eliciting)`; then `streams.read_ready()` -> `StreamData` events; then emit `HandshakeDone` (client when keys appear, server on its first ONE_RTT packet).
6. Implement `next_event()` as `events.popleft()` or `None` when empty.
7. Run `python scripts/agentkit.py run -- pytest tests/unit/test_connection_receive.py -q`. Expect `10 passed`. If a test fails, read the traceback and fix the code (or the test data if the test itself is wrong).
8. Run the final checks:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_receive.py
   python scripts/agentkit.py run -- make types
   python scripts/agentkit.py run -- make check
   ```
   Expect `10 passed in 0.13s`, then `Success: no issues found in 22 source files`, then ruff clean, `imports ok`, and `291 passed in 47.96s` (all exit 0).
9. Fill sections 2-5 of this journal and run `python scripts/agentkit.py done A-W2-02`, then commit:
   ```
   python scripts/agentkit.py done A-W2-02
   git add -A
   git commit -m "A-W2-02: Connection receive path (plaintext)"
   ```

---

## A-W2-03 - Connection send path (plaintext) and qlog
_Finished: 2026-12-01 10:11:23_

**Files**
- src/quiclite/core/connection.py: replaced the week-1 PING-only `datagrams_to_send` with the spec 03 section 3 send loop (ACK, CRYPTO in HANDSHAKE, STREAM in ONE_RTT after handshake, padded first client datagram, recovery tracking, pn via `_emit_packet`, at most 20 packets); added `_is_sealed`, `_frame_names`, `_emit_packet`; implemented `open_stream`, `send`, `close` (one pending CloseFrame); changed `_qlog` to `(now, name, data)` and emit `packet_sent`; receive path kept intact with its qlog calls updated.
- tests/unit/test_connection_send.py: new, 9 tests using real wire encoders for the 1200-byte first datagram, queued CRYPTO, pn order, ACK-only packets, stream waiting for handshake plus MTU, qlog fields and stream_ids, open_stream/send, and close.
- progress/status.json and progress/journal/A-W2-03.md: written by the helper script, not edited by hand.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 3 and the qlog table in `docs/spec/02-contracts.md`. Why: the send steps and qlog field names are pinned there.
2. Start with `python scripts/agentkit.py start A-W2-03` and create branch `a/A-W2-03`. Why: the helper makes the journal and isolates the work.
3. Start from the A-W2-02 `connection.py` (receive path already done). Add `PaddingFrame`, `encode_frames`, `encoded_size`, `encode_header`, `AEAD_TAG_LEN` to the imports. Why: the send path needs the wire encoders and the header length to compute the payload budget.
4. Add a private `_emit_packet(frames, flags, now, pad_to=None)`: pad with `PaddingFrame` up to `pad_to`, build the header with the current `pn`, seal only when ONE_RTT + `config.encrypt` + keys exist, `pn += 1`, call `recovery.on_packet_sent` only for ack-eliciting frames, increment `stats["packets_sent"]`, and qlog `packet_sent` with `pn, size, ack_eliciting, frames, stream_ids`.
5. Rewrite `datagrams_to_send(now)`: return `[]` when closed; if a close is pending emit exactly one CloseFrame packet and set `closed`; otherwise loop at most 20 times: add an ACK when `ack_tracker.should_send_ack()` (then `on_ack_sent()`), add all `crypto_queue` frames in a HANDSHAKE packet, else if keys exist and sending is allowed add `streams.pop_frames(budget)` for a ONE_RTT packet; the client's first datagram is padded to `config.max_datagram_size`; stop when no frames and no padding are needed.
6. Make `open_stream`, `send`, `close` delegate to `streams.open_stream()`, `streams.write(...)` and a single pending `CloseFrame`. Why: the Connection must stay a thin sans-I/O surface.
7. Change `_qlog` to take `(now, name, data)` and update the receive-path calls. Why: the qlog table fixes `t` to the `now` argument.
8. Run:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_send.py -q
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_send.py
   python scripts/agentkit.py run -- make types
   python scripts/agentkit.py run -- make check
   ```
   Expect `9 passed`, `Success: no issues found in 22 source files`, then ruff/mypy/imports clean and `294 passed` with 6 failures in the two stale week-1 PING test files. Do NOT edit those files in this task; report them to the human.
9. Fill sections 2-5, run `python scripts/agentkit.py done A-W2-03` and commit.

---

## A-W2-04 - Wire handshake, streams and recovery together
_Finished: 2026-12-01 11:24:16_

**Files**
- `src/quiclite/core/connection.py`: queued `self.handshake.start()` into `self.crypto_queue` in `__init__`; added two-packet PTO probe logic (`probes_left`, `_budget_left`, `_probe_frames`) in `datagrams_to_send` while keeping `AckResult` routing in `_handle_frame` and `HandshakeDone` emission in `_maybe_handshake_done`.
- `tests/unit/test_connection_pair.py`: new, 9 plaintext client-server pair tests (no simulator) covering ClientHello queuing, ServerHello reply, `HandshakeDone` emission, `b"hello"` stream delivery, ACK/loss routing (`on_frames_acked` / `on_frames_lost`), and PTO probes.
- `tests/sim/test_g1_ping.py`: retired (deleted) obsolete Week-1 PING-stub simulator test per human lead instruction.
- `tests/unit/test_connection_ping.py`: retired obsolete Week-1 PING-exchange tests while keeping CID-learning, decode-error, and unknown-stats tests (human permission granted).
- `tests/unit/test_connection_receive.py`: updated `test_client_crypto_installs_keys_and_emits_handshake_done` to flush the initial `ClientHello` first and `test_ack_heals_and_requeues_lost_crypto_frames` to use a server connection (human permission granted).
- `tests/unit/test_connection_send.py`: updated `test_qlog_packet_sent_has_the_fixed_fields` to use a server connection so packet 0 is an ACK-only non-ack-eliciting packet (human permission granted).
- `progress/status.json`, `progress/PROGRESS.md`, `progress/BLOCKERS.md`, and `progress/journal/A-W2-04.md`: updated by `agentkit.py` and journal completion.

**What to do**
1. Read `docs/spec/03-algorithms.md` sections 3, 4, and 8 plus `docs/adr/0001-*` (item 11 on PTO probes). Why: those rules fix when `ClientHello` is queued, when `HandshakeDone` fires, how `AckResult` flows to streams/crypto, and what two PTO probes must carry.
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start A-W2-04
   git switch -c a/A-W2-04
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. Update `src/quiclite/core/connection.py` (see that file for the full code). Key idea: in `Connection.__init__`, initialize `self.crypto_queue = list(self.handshake.start())` so a client immediately queues its `ClientHello` while a server starts empty; in `_handle_frame` for `AckFrame`, pass `result.acked` to `streams.on_frames_acked` and `result.lost` to `streams.on_frames_lost` (and re-append lost `CryptoFrame`s to `crypto_queue`); in `datagrams_to_send`, set `probes_left = 2 if self.recovery.probe_needed else 0`, allow `streams.pop_frames` when `probes_left > 0`, and if a probe packet has no ack-eliciting frame yet call `_probe_frames` (resend `ClientHello` if no keys, else `streams.pop_frames`, else `PingFrame`), clearing `recovery.probe_needed` once `probes_left == 0`.
4. Add `tests/unit/test_connection_pair.py` with an in-test round loop (`_run_rounds` / `_run_until_handshake`) using `Config(encrypt=False)` that passes datagrams between a client and server until both emit `HandshakeDone`, sends `b"hello"` on stream 0 and checks `StreamData(0, b"hello", False)`, and tests ACKed vs lost stream retransmission and two-packet PTO probes. Why: this proves handshake, streams, and recovery work together without needing the simulator.
5. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_pair.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `9 passed in 0.24s` for the pair tests, and `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `302 passed in 52.46s` (both exit code 0).

---

## A-W2-05 - Timers: next_timeout and handle_timeout
_Finished: 2026-12-09 10:43:41_

**Files**
- `src/quiclite/core/connection.py`: imported `ERR_IDLE_TIMEOUT`; track `_last_activity` on construction, on every ack-eliciting packet sent, and on every valid packet received; added `_route_lost()` helper shared by ACK handling and timeouts; implemented `next_timeout()` (min of recovery and idle deadline, `None` when closed) and `handle_timeout(now)` (idle first, else `recovery.on_timeout` and lost-frame routing).
- `tests/unit/test_connection_timers.py`: new, 3 tests covering a PTO that sets `probe_needed` and yields two probe packets, an idle close exactly once at the 1.0 s deadline, and `next_timeout()` returning `None` after a close.
- `progress/journal/A-W2-05.md` and `progress/status.json`: written by `agentkit.py` and by me while filling the journal.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 8 (Close and idle). Why: it fixes the idle deadline (`last_activity + config.idle_timeout`), what counts as activity (a valid packet received or an ack-eliciting packet sent), and the order in `handle_timeout` (idle first, then recovery).
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start A-W2-05
   git switch -c a/A-W2-05
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. In `src/quiclite/core/connection.py`, add `self._last_activity = now` at the end of `__init__`. In `_emit_packet`, set `self._last_activity = now` whenever `ack_eliciting` is true. In `receive_datagram`, set it right after `self.ack_tracker.on_packet_received(...)`. Why: the idle deadline must move forward only on real activity.
4. Add the `_route_lost()` helper (loop over lost packets, call `streams.on_frames_lost(packet.frames)` and re-append lost `CryptoFrame`s to `crypto_queue`) and call it from the ACK branch of `_handle_frame`. Why: `handle_timeout` must route losses exactly like an ACK does (task A-W2-04 behavior).
5. Implement the timers:
   ```python
   def next_timeout(self) -> float | None:
       if self.closed:
           return None
       idle_deadline = self._last_activity + self.config.idle_timeout
       recovery_deadline = self.recovery.next_timeout()
       if recovery_deadline is None:
           return idle_deadline
       return min(recovery_deadline, idle_deadline)

   def handle_timeout(self, now: float) -> None:
       if self.closed:
           return
       if now >= self._last_activity + self.config.idle_timeout:
           self._emit_close(ERR_IDLE_TIMEOUT, "idle timeout", now)
           return
       self._route_lost(self.recovery.on_timeout(now))
   ```
   Import `ERR_IDLE_TIMEOUT` from `quiclite.wire.errors`.
6. Add `tests/unit/test_connection_timers.py` with the three tests shown in that file: send the ClientHello, take `next_timeout()`, call `handle_timeout()` at that time and check two probe packets; create a connection with `Config(idle_timeout=1.0)` and check the `Closed(ERR_IDLE_TIMEOUT, "idle timeout")` event appears exactly once at 1.0 s; check `next_timeout()` is `None` after a close.
7. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_timers.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `3 passed in 0.17s` for the timer tests, and `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `305 passed in 50.07s` (both exit code 0).

---

## E-W2-03 - R3 harness and the G2 test
_Finished: 2026-12-09 11:01:40_

**Files**
- `tools/sim/scenario.py`: new. `TransferResult(ok, elapsed_virtual, received, qlog)` and `run_transfer(...)` build a client and server `Connection`, connect them with two seeded `SimLink`s and a `Scheduler`, write seeded random bytes with FIN on each client stream, collect `StreamData` from the server, and stop at `max_time`. A small `_TimerNudge` wrapper paces one datagram per simulator step and fires deadlines 1 ns late (see Problems), and the runner watchdog is raised/restored around the run.
- `tests/sim/test_g2_plain_transfer.py`: new. Gate G2: one 1 MB stream, plaintext (`encrypt=False`), 5 % loss, seeds 0/1/2, byte-exact against regenerated seeded payloads.
- `tests/sim/test_r3_bulk.py`: new. R3: four 1 MB streams at loss 0/1/5/10/20 %, reorder 5 %, dup 2 %; number of seeds from `R3_SEEDS` (default 5), byte-exact and elapsed <= 60 virtual seconds.
- `progress/journal/E-W2-03.md` and `progress/status.json`: filled/updated by me and by `agentkit.py`.

**What to do**
1. Read `docs/spec/04-test-catalog.md` row R3 and `docs/spec/05-gates.md` row G2. Why: they fix the payload size, loss levels, reorder/dup rates and the "byte-exact, no deadlock, 60 virtual seconds" pass condition.
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start E-W2-03
   git switch -c e/E-W2-03
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. Create `tools/sim/scenario.py`. Build the payload first with `random.Random(seed).randbytes(nbytes)` once per stream (all other random sources use seeds derived from `seed`), so the run is fully determined. Create the two `Connection`s with `Config(encrypt=encrypt)` and `qlog.append`, two `SimLink`s with the given loss/reorder/dup/delay, one `Scheduler`, and a `Simulation`.
4. Open `streams` client streams, write each payload with `fin=True`, then run `sim.run_until(done, max_time)`. In `done`, append `StreamData.data` per stream and remember `fin`, then require every expected stream to be finished. After the run compare each received buffer with its payload for `ok`.
5. Add the small `_TimerNudge` wrapper (see Problems) and the watchdog save/restore. Why: week-2 connections have no congestion control and the recovery timer can fire at a float that is one ulp too early; the wrapper keeps the simulation progressing and the tests honest.
6. Add `tests/sim/test_g2_plain_transfer.py`: three seeds, one 1 MB stream, `encrypt=False`, `loss=0.05`, assert `ok`, `elapsed_virtual <= 60`, and `received[0] == random.Random(seed).randbytes(1_000_000)`.
7. Add `tests/sim/test_r3_bulk.py`: `SEEDS = int(os.environ.get("R3_SEEDS", "5"))`, parametrize over the five loss levels and `range(SEEDS)`, call `run_transfer` with 4 streams, 1 MB, reorder 0.05, dup 0.02 and the default encryption, then compare every stream id `0, 4, 8, 12` with its seeded payload.
8. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/sim/test_g2_plain_transfer.py tests/sim/test_r3_bulk.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `28 passed in 140.25s` (time varies; the 25 R3 runs dominate), then `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `333 passed in 200.74s` (both exit code 0). Use `R3_SEEDS=1` while iterating to keep it fast; set `R3_SEEDS=200` for the full catalog matrix.

---

## A-W2-99 - Gate G2
_Finished: 2026-12-09 11:15:24_

**Files**
- `progress/gates/G2.md`: new gate evidence table with both G2 commands, exit codes and PASS results.
- `progress/journal/A-W2-99.md` and `progress/status.json`: filled/updated by me and by `agentkit.py`.

**What to do**
1. Read `docs/spec/05-gates.md` row G2. Why: it fixes the two criteria (plaintext 1 MB transfer, and the full `make check`).
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start A-W2-99
   git switch -c a/A-W2-99
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your evidence commit.
3. Run the G2 transfer test through the helper so the command and output are saved:
   ```bash
   python scripts/agentkit.py run -- pytest tests/sim/test_g2_plain_transfer.py
   ```
   Expected: `3 passed` and exit code 0.
4. Run the full project check the same way:
   ```bash
   python scripts/agentkit.py run -- make check
   ```
   Expected: `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, `333 passed` and exit code 0. This takes a few minutes because the R3 tests are included.
5. Create `progress/gates/G2.md` with a table of command, exit code, PASS/FAIL and the owner role for any failure. A good shape is shown in `progress/gates/G1.md`. Why: the gate is only evidence if someone else can read the commands and results.
6. Finish the task with `python scripts/agentkit.py done A-W2-99`, then `git add -A`, commit and push. Why: the gate must be reviewable from the repository.

---

## A-W3-01 - Seal and open packets
_Finished: 2026-12-09 11:26:30_

**Files**
- `src/quiclite/core/connection.py`: no code change needed. The sealing path from `A-W2-03`/`A-W2-04` already does exactly this task: `_is_sealed` only seals ONE_RTT when `config.encrypt` and keys exist, `_emit_packet` seals with `keys.seal(encode_header(header), pn, encode_frames(frames))`, `receive_datagram` opens with `keys.open(data[:HEADER_LEN], pn, body)`, `AuthError` increments `auth_failures` and qlogs `auth_failure`, a ONE_RTT packet with no keys is dropped, `_budget_left` subtracts `HEADER_LEN` + `AEAD_TAG_LEN`, and `key_installed` is qlogged on both sides.
- `tests/unit/test_connection_crypto.py`: new, 6 tests: encrypted data delivery with no plaintext marker in any datagram, `key_installed` qlog on both sides, 1200-byte sealed packet budget (1167 frame bytes), one-bit tag corruption increments `auth_failures` and the connection keeps delivering data, replay is a duplicate and delivers once, and a ONE_RTT packet before keys is dropped.
- `progress/journal/A-W3-01.md` and `progress/status.json`: filled/updated by me and by `agentkit.py`.

**What to do**
1. Read `docs/spec/03-algorithms.md` sections 3 and 4 and `docs/spec/01-wire-format.md` section 4. Why: they say ONE_RTT payloads are sealed when `config.encrypt` is true, the header is the AEAD associated data, and the nonce is the IV XOR the packet number.
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start A-W3-01
   git switch -c a/A-W3-01
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. Check `src/quiclite/core/connection.py`. The key points are `_is_sealed()` (ONE_RTT + `config.encrypt` + keys), `_emit_packet()` (`keys.seal(encode_header(header), self.pn, plaintext)`), `receive_datagram()` (`keys.open(data[:HEADER_LEN], header.pn, body)`, `AuthError` -> `stats["auth_failures"] += 1` + `auth_failure` qlog + return), and `_budget_left()` (`max_datagram_size - HEADER_LEN - AEAD_TAG_LEN`). If any of these is missing or different, fix it before writing tests.
4. Add `tests/unit/test_connection_crypto.py`. Use `Config()` with no `encrypt=False`. Write small helpers that move datagrams between a client and a server for several rounds and keep every datagram so you can search them. For the corruption test, flip the last byte of a sealed datagram (the tag) so it must raise `AuthError`; deliver the untouched datagram afterwards to prove the connection still works. For the replay test, deliver the same sealed datagram twice and compare `packets_received` before/after so earlier handshake packets do not confuse the count.
5. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_crypto.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `6 passed in 0.15s`, then `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `339 passed in 209.34s` (both exit code 0; the full suite is slow because it includes the R3 simulator runs).

---

## A-W3-02 - CONNECTION_CLOSE and idle timeout on real data
_Finished: 2026-12-09 11:33:23_

**Files**
- `src/quiclite/core/connection.py`: no code change needed. `close()` stores one `_pending_close`; `datagrams_to_send()` emits it once as a ONE_RTT packet (sealed when keys exist), sets `closed = True`, and every later send/receive returns immediately. A received CLOSE reaches `_emit_close()`, which appends one `Closed` event and ignores repeats. `AuthError` is caught in `receive_datagram()` before frame dispatch, so a forged CLOSE changes only `auth_failures`.
- `tests/unit/test_connection_close.py`: new, 4 tests: one sealed CLOSE produces exactly one `Closed(7, "bye")` on the server, a repeated CLOSE still gives one event, a valid packet delivered after close changes nothing, and a bit-flipped CLOSE is ignored until the genuine one arrives.
- `progress/journal/A-W3-02.md` and `progress/status.json`: filled/updated by me and by `agentkit.py`.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 8. Why: it says `close()` queues one CONNECTION_CLOSE and the connection then ignores everything, and a valid received CLOSE emits `Closed` once with no draining period.
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start A-W3-02
   git switch -c a/A-W3-02
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. Check `src/quiclite/core/connection.py`. `close()` should only set `_pending_close`; `datagrams_to_send()` should emit it once with flags ONE_RTT when keys exist, set `self.closed = True`, and return. `receive_datagram()` must open the packet before reading frames so an `AuthError` is caught and counted instead of reaching `CloseFrame`, and `_emit_close()` must be idempotent.
4. Add `tests/unit/test_connection_close.py` with a settled encrypted client/server pair (default `Config()`). Test the four cases in the task: a normal sealed close reaches the peer with the same code and reason; delivering the same CLOSE packet twice still gives one `Closed`; a real packet delivered after close changes no stats and produces no datagrams; and flipping the tag byte of the CLOSE is ignored (only `auth_failures` changes) until the untouched packet arrives.
5. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_close.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `4 passed in 0.14s`, then `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `343 passed in 200.02s` (both exit code 0; the full suite is slow because of the R3 simulator tests).

---

## B-W3-01 - Four concurrent streams and interleaving
_Finished: 2026-12-09 13:12:01_

**Files**
- `tests/unit/streams/test_manager_interleave.py`: new, 2 tests: four 200 KB streams keep all four ids inside every window of eight consecutive frames from repeated `pop_frames(1100)` calls, and a 1-byte stream 0 is scheduled in the first call even next to 1 MB on stream 4.
- `progress/journal/B-W3-01.md` and `progress/status.json`: filled/updated by me and by `agentkit.py`.
- `src/quiclite/core/streams/manager.py`: no change needed; the existing round-robin already satisfies both tests.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5, especially the last bullet on `pop_frames`. Why: it requires lost ranges first, then one chunk per stream per round-robin turn, remembering the pointer between calls, with total encoded size never exceeding `max_bytes`.
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start B-W3-01
   git switch -c b/B-W3-01
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. Create `tests/unit/streams/test_manager_interleave.py`. Test 1: build `StreamManager(is_client=True, config=Config())`, write `b"x" * 200_000` on streams `0, 4, 8, 12`, keep calling `pop_frames(1100)` and appending each frame's `stream_id` until you have 40; then assert every slice `order[start:start+8]` contains all four ids. Why: this catches a manager that sends one whole stream before touching the next.
4. Test 2: write `b"a"` on stream 0 and `b"b" * 1_000_000` on stream 4, call `pop_frames(1100)` once, and assert a stream-0 frame with data `b"a"` is in that first result. Why: a round-robin that starts from the huge stream or drains it first would starve the tiny one.
5. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_interleave.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `2 passed in 0.14s`, then `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `345 passed in 229.55s` (both exit code 0; the full suite includes the slow R3 simulator tests).

---

## B-W3-02 - Receive caps in the connection
_Finished: 2026-12-09 13:20:43_

**Files**
- `tests/unit/streams/test_manager_caps.py`: new, 2 tests. The per-stream test fills a 100-byte stream window without ever calling `read_ready`, confirms total buffered bytes stay <= 100, checks a further frame raises `ReceiveWindowExceeded` with `buffered_bytes()` unchanged, then reads and shows the same frame is accepted. The connection test fills two streams up to a 100-byte connection window, rejects a third stream, and shows reading frees space.
- `progress/journal/B-W3-02.md` and `progress/status.json`: filled/updated by me and by `agentkit.py`.
- `src/quiclite/core/streams/manager.py`: no change needed; `on_stream_frame()` already compares new bytes against `stream_recv_window` and total buffered bytes against `conn_recv_window` before storing anything.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 5 (receive window bullet) and ADR-0001 item 6. Why: the caps are windows on buffered, unread bytes; a frame that does not fit raises `ReceiveWindowExceeded` and the connection drops the packet without acking it, so the sender retries later.
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start B-W3-02
   git switch -c b/B-W3-02
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. Create `tests/unit/streams/test_manager_caps.py`. Add a small `_buffered(manager)` helper that sums `state.recv.buffered_bytes()` over `manager._streams`. Why: that is the value both caps limit.
4. Test the per-stream cap with `Config(stream_recv_window=100, conn_recv_window=1000)`: deliver frames at offsets 0 and 50 of 50 bytes each without calling `read_ready`; assert buffered stays <= 100; assert the frame at offset 100 raises `ReceiveWindowExceeded` and leaves `buffered_bytes()` unchanged; call `read_ready()` and then deliver the same frame, which must now fit.
5. Test the connection cap with `Config(stream_recv_window=1000, conn_recv_window=100)`: fill stream 0 with 60 bytes and stream 4 with 40, assert the total is 100, expect a one-byte frame on stream 8 to raise and leave both bytes and `manager._streams` unchanged, then read and accept the same frame.
6. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_caps.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `2 passed in 0.13s`, then `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `347 passed in 218.68s` (both exit code 0; the full suite includes the slow R3 simulator tests).

---

## C-W3-01 - bytes_in_flight accounting and invariants
_Finished: 2026-12-09 14:03:56_

**Files**
- `tests/unit/recovery/test_recovery_accounting.py`: new, 2 tests. The Hypothesis test (200 examples, `derandomize=True`) mixes random sends, ACKs with random ranges and timeouts and checks `bytes_in_flight == sum(stored in-flight sizes)` and `>= 0` after every call; the deterministic test sends 12 packets and proves acked, lost and still-stored packet numbers never overlap and always partition all sent packets.
- `src/quiclite/core/recovery/loss.py`: no change needed. The existing `on_packet_sent`, `on_ack_received` and `detect_lost` already keep `bytes_in_flight` equal to the stored in-flight packets.
- `progress/journal/C-W3-01.md`, `progress/status.json` and the reviewer's `progress/reviews/C-W3-01-review.md`: process files written/updated by me, `agentkit.py` and the reviewer.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 6. Why: it says only ack-eliciting packets are stored, `bytes_in_flight` grows by the packet size on send, and shrinks again when an ACK or loss detection removes the packet.
2. Start the task and switch to the branch:
   ```bash
   python scripts/agentkit.py start C-W3-01
   git switch -c c/C-W3-01
   ```
   Why: `agentkit.py` creates the journal and the branch isolates your edits.
3. Create `tests/unit/recovery/test_recovery_accounting.py`. Add `_stored_bytes(recovery)` (sum `pkt.size` over `recovery._sent.values()` where `pkt.in_flight`) and `_assert_accounting(recovery)` (assert equality and `>= 0`). Why: that is the invariant the task asks for.
4. Add the Hypothesis test. Build a strategy of 1 to 40 operations from `send` (random size 0..2000), `ack` (largest 0..80 plus up to four random `(start, end)` ranges) and `timeout`, decorate with `@settings(max_examples=200, deadline=None, derandomize=True)` and `@given(ops=...)`, then execute each operation with a running packet number and `now += 0.001`, calling `_assert_accounting` after every call. Why: it covers random orders without hand-picking cases.
5. Add the whole-run test: send pns 0..11, ACK the ranges `((1, 3),)`, `((7, 7),)` and `((11, 11),)`, then fire ten timeouts. Track `acked` and `lost` sets and assert after every step that they are disjoint from each other and from the still-stored set, and that the union is all 12 pns. Why: it proves each packet has exactly one outcome.
6. Run the `Done when:` commands:
   ```bash
   python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_accounting.py
   python scripts/agentkit.py run -- make check
   ```
   Expected output: `2 passed in 0.72s`, then `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, and `349 passed in 261.45s` (both exit code 0; the full suite includes the slow R3 simulator tests).

---

## C-W3-02 - PTO backoff cap and reset rules
_Finished: 2026-12-09 14:13:08_

**Files**
- `tests/unit/recovery/test_recovery_backoff.py`: new file with 3 tests for the PTO cap, doubling sequence and ACK reset.
- `src/quiclite/core/recovery/loss.py`: no change; `next_timeout` and `on_ack_received` already implement the rules.

**What to do**
1. Open the spec section that defines the rule:
   ```
   sed -n '56,69p' docs/spec/03-algorithms.md
   ```
   Expected: step 6 says `last_ack_eliciting_time + pto_interval * 2**min(pto_count, MAX_PTO_BACKOFF_EXP)`.
2. Look at the code that applies it:
   ```
   grep -n "MAX_PTO_BACKOFF_EXP\|pto_count = 0" src/quiclite/core/recovery/loss.py
   ```
   Expected: `next_timeout` uses `2.0 ** min(self.pto_count, MAX_PTO_BACKOFF_EXP)` and `on_ack_received` sets `self.pto_count = 0`.
3. Run the new tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/recovery/test_recovery_backoff.py -q
   ```
   Expected: `...` and exit code 0 (3 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: lint, types and all tests pass, exit code 0. This proves the new file follows the project style (for example `zip(..., strict=True)`).

---

## D-W3-01 - Clock and endpoint core
_Finished: 2026-12-09 14:30:28_

**Files**
- `src/quiclite/io/clock.py`: added `monotonic_now() -> float` returning `time.monotonic()`.
- `src/quiclite/io/endpoint.py`: added `ConnectionDriver` with `on_datagram`, `flush`, `cancel`, one `call_at` timer, and `Protocol` types for the connection and transport.
- `tests/unit/crypto/test_endpoint_clock.py`: new file with 6 tests using a fake transport, fake connection and fake loop.

**What to do**
1. See the clock rule in the task:
   ```
   sed -n '50,58p' docs/agent/tasks/D-crypto-io.md
   ```
   Expected: `monotonic_now()` returns `time.monotonic()` and the driver uses `loop.time()` for both the connection and `call_at`.
2. Look at the implementation:
   ```
   sed -n '1,40p' src/quiclite/io/endpoint.py
   ```
   Expected: class `ConnectionDriver`, `_now()` returning `self.loop.time()`, and `_arm_timer()` cancelling `self._timer` first.
3. Run the new tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_endpoint_clock.py -q
   ```
   Expected: `......` and exit code 0 (6 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, import check and all tests pass; exit code 0.

---

## D-W3-02 - Connection id demux on the server
_Finished: 2026-12-09 14:46:09_

**Files**
- `src/quiclite/io/endpoint.py`: added `ServerEndpoint(asyncio.DatagramProtocol)`; `ConnectionDriver` now keeps its `events`, exposes `closed` and accepts an `on_close` callback.
- `tests/unit/crypto/test_endpoint_demux.py`: new file with 2 tests on real UDP sockets on 127.0.0.1.

**What to do**
1. Read the header rules:
   ```
   sed -n '18,26p' docs/spec/01-wire-format.md
   ```
   Expected: 17-byte header, flags `0x01` HANDSHAKE and `0x02` ONE_RTT, bytes 1..8 are the CID.
2. Look at the demux code:
   ```
   sed -n '/class ServerEndpoint/,$p' src/quiclite/io/endpoint.py
   ```
   Expected: `decode_packet`, a `drivers` dict, a new `Connection` only when `header.flags == FLAG_HANDSHAKE`, and `_drop_driver` cancelling the timer.
3. Run the new tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_endpoint_demux.py -q
   ```
   Expected: `..` and exit code 0 (2 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, import check and all tests pass; exit code 0.

---

## D-W3-03 - Public async API
_Finished: 2026-12-09 14:59:14_

**Files**
- `src/quiclite/io/api.py`: implemented `connect`, `serve`, `QuicServer` and `QuicConnection` plus a small client datagram protocol.
- `src/quiclite/io/endpoint.py`: `ConnectionDriver` now has an `asyncio.Queue` of events; `ServerEndpoint` has a `new_connections` queue filled when a driver is created.
- `tests/unit/crypto/test_api.py`: new real-UDP test for the whole API.

**What to do**
1. Read the API contract:
   ```
   sed -n '517,533p' docs/spec/02-contracts.md
   ```
   Expected: the exact names `connect`, `serve`, `QuicServer.accept/close`, `QuicConnection.open_stream/send/recv_event/close`.
2. Look at the implementation:
   ```
   sed -n '1,120p' src/quiclite/io/api.py
   ```
   Expected: `connect` flushes the ClientHello and loops until `HandshakeDone`; `send` and `close` call `driver.flush()`; `recv_event` awaits the driver queue.
3. Run the new test:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_api.py -q
   ```
   Expected: `.` and exit code 0 (1 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, import check and all tests pass; exit code 0.

---

## E-W3-01 - Seeded lossy UDP proxy
_Finished: 2026-12-09 15:09:04_

**Files**
- `tools/lossy_proxy.py`: implemented `LossyProxy` and its asyncio datagram protocol.
- `tests/e2e/test_lossy_proxy.py`: new file with 4 real-UDP tests.

**What to do**
1. Read the task and the test layer:
   ```
   sed -n '107,116p' docs/agent/tasks/E-sim-bench.md
   sed -n '9,16p' docs/spec/04-test-catalog.md
   ```
   Expected: the proxy must forward one client to one upstream server and use a seeded RNG for loss.
2. Look at the implementation:
   ```
   sed -n '1,90p' tools/lossy_proxy.py
   ```
   Expected: `start()` binds `(HOST, 0)`, `handle_datagram()` learns `client_addr`, applies `filter`, draws `rng.random() < loss`, appends to `capture`, then sends.
3. Run the new tests:
   ```
   python scripts/agentkit.py run -- pytest tests/e2e/test_lossy_proxy.py -q
   ```
   Expected: `....` and exit code 0 (4 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, import check and all tests pass; exit code 0.

---

## E-W3-02 - Loopback end-to-end harness and G3 test
_Finished: 2026-12-09 15:18:54_

**Files**
- `tests/e2e/harness.py`: new file with `TransferResult` and `transfer_via_proxy(loss, seed, streams=4, nbytes=250_000)`.
- `tests/e2e/test_g3_real_udp.py`: new G3 test parametrized over loss 0.0/0.05 and seeds 1, 2, 3.

**What to do**
1. Read the gate:
   ```
   sed -n '10p' docs/spec/05-gates.md
   ```
   Expected: G3 is an encrypted 4-stream transfer over real UDP through the proxy at 0 % and 5 % loss, byte-exact.
2. Look at the harness:
   ```
   sed -n '1,70p' tests/e2e/harness.py
   ```
   Expected: `serve`, `LossyProxy`, `connect`; stream ids from `client.open_stream()`; accumulate `StreamData` until all FINs; `asyncio.wait_for(..., 60)`.
3. Run the G3 test:
   ```
   python scripts/agentkit.py run -- pytest tests/e2e/test_g3_real_udp.py -q
   ```
   Expected: `......` and exit code 0 (6 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, import check and all tests pass; exit code 0.

---

## E-W3-03 - Encryption integrity tests E1 to E4
_Finished: 2026-12-09 15:29:55_

**Files**
- `tests/sim/test_encryption_integrity.py`: new file with the E1, E2, E3 and E4 tests plus a small simulator helper.

**What to do**
1. Read the four scenarios:
   ```
   sed -n '34,42p' docs/spec/04-test-catalog.md
   ```
   Expected: E1 marker never plaintext; E2 every flipped packet dropped with AuthError; E3 replay delivered once; E4 no `(key, pn)` repeat.
2. Look at the helper and filters:
   ```
   sed -n '1,110p' tests/sim/test_encryption_integrity.py
   ```
   Expected: `_make_sim` builds two `Connection`s and two `SimLink`s; `_run_transfer` sends payloads with fin and collects `StreamData` until the FIN.
3. Run the four tests:
   ```
   python scripts/agentkit.py run -- pytest tests/sim/test_encryption_integrity.py -q
   ```
   Expected: `....` and exit code 0 (4 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, import check and all tests pass; exit code 0.

---

## A-W3-99 - Gate G3
_Finished: 2026-12-09 15:45:50_

**Files**
- `progress/gates/G3.md`: new gate evidence table with the command, exit code and PASS/FAIL for all three criteria.

**What to do**
1. Read the gate row:
   ```
   sed -n '10p' docs/spec/05-gates.md
   ```
   Expected: G3 needs the real-UDP 4-stream test, E2, and a green project.
2. Run the real-UDP transfer:
   ```
   python scripts/agentkit.py run -- pytest tests/e2e/test_g3_real_udp.py
   ```
   Expected: `6 passed` and exit code 0.
3. Run the E2 encryption test (all E1 to E4 run together):
   ```
   python scripts/agentkit.py run -- pytest tests/sim/test_encryption_integrity.py
   ```
   Expected: `4 passed` and exit code 0.
4. Run the whole project:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, imports and all tests pass; exit code 0.
5. Compare the real output with `progress/gates/G3.md`. Every row must be PASS before the gate closes.

---

## E-W3-99 - Verification note for gate G3
_Finished: 2026-12-09 15:54:37_

**Files**
- `progress/gates/G3-e2e.md`: new verification note with the command, exit code and observed output.

**What to do**
1. Read the gate row and the previous evidence:
   ```
   sed -n '10p' docs/spec/05-gates.md
   cat progress/gates/G3.md
   ```
   Expected: G3 needs the real-UDP 4-stream transfer and E2.
2. Run all end-to-end and simulator tests:
   ```
   python scripts/agentkit.py run -- pytest tests/e2e tests/sim
   ```
   Expected: `70 passed` and exit code 0.
3. Check that the note exists:
   ```
   python scripts/agentkit.py run -- test -s progress/gates/G3-e2e.md
   ```
   Expected: no output, exit code 0.
4. Compare the real output with `progress/gates/G3-e2e.md`.

---

## B-W4-01 - bytearray and memoryview instead of concatenation
_Finished: 2026-12-09 16:04:35_

**Files**
- `tests/unit/streams/bench_streams.py`: new benchmark (20 MB, 1100-byte pops) that prints the seconds and asserts the data is byte-exact.
- `src/quiclite/core/streams/send_stream.py`: `pop()`
  uses a `memoryview` slice instead of a bytearray slice plus `bytes()`.
- `src/quiclite/core/streams/recv_stream.py`: `_store()` has an in-order fast path that appends the frame bytes without rebuilding a `bytearray`.

**What to do**
1. Run the benchmark on the current code and write the number down:
   ```
   python scripts/agentkit.py run -- python tests/unit/streams/bench_streams.py
   ```
   Expected: a line like `seconds: 0.100847`, exit code 0. This is BEFORE.
2. Look at the two hot paths:
   ```
   grep -n "memoryview\|Fast path" src/quiclite/core/streams/send_stream.py src/quiclite/core/streams/recv_stream.py
   ```
   Expected: `memoryview(self._data)` in `SendStream.pop`, and the `if not self._segments` fast path in `RecvStream._store`.
3. Run the stream tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/streams
   ```
   Expected: `51 passed`, exit code 0.
4. Run the benchmark again:
   ```
   python scripts/agentkit.py run -- python tests/unit/streams/bench_streams.py
   ```
   Expected: a smaller number (AFTER), for example `seconds: 0.045824`, exit code 0.
5. Run the whole project:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, imports and all tests pass; exit code 0.

---

## B-W4-02 - Fairness test under loss
_Finished: 2026-12-09 16:15:10_

**Files**
- `tests/unit/streams/test_manager_fairness.py`: new file with the fairness and next-call retransmission tests.

**What to do**
1. Look at the fairness rule in the catalog:
   ```
   sed -n '60p' docs/spec/04-test-catalog.md
   ```
   Expected: the H1 idea is that losing one stream's packet must not delay the others.
2. Look at the test:
   ```
   sed -n '1,95p' tests/unit/streams/test_manager_fairness.py
   ```
   Expected: `_pop_all` performs one first pass; the seeded `random.Random(2024)` decides 10 % loss; clean streams must be finished before retransmissions are popped.
3. Run the test:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_fairness.py -q
   ```
   Expected: `..` and exit code 0 (2 passed).
4. Run the whole project check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, import check and all tests pass; exit code 0.

---

## B-W4-99 - Streams verification note for gate G4
_Finished: 2026-12-09 16:31:29_

**Files**
- `progress/gates/G4-streams.md`: new verification note with both commands, exit codes, test counts, coverage and known weak spots.

**What to do**
1. Read the gate row:
   ```
   sed -n '11p' docs/spec/05-gates.md
   ```
   Expected: G4 needs the first benchmark, C1/C2 and C4; this note covers the streams part.
2. Run the stream tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/streams
   ```
   Expected: `53 passed`, exit code 0.
3. Run the whole project:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, imports and `377 passed`, exit code 0.
4. Check the note:
   ```
   python scripts/agentkit.py run -- test -s progress/gates/G4-streams.md
   ```
   Expected: no output, exit code 0.

---

## C-W4-01 - NewReno class
_Finished: 2026-12-09 16:42:54_

**Files**
- `src/quiclite/core/recovery/newreno.py`: implemented `NewReno` with the three state fields, the two methods and the 1200/2400 constants.
- `tests/unit/recovery/test_newreno.py`: new file with 10 tests covering every rule in spec section 7.

**What to do**
1. Read the NewReno rules:
   ```
   sed -n '71,75p' docs/spec/03-algorithms.md
   ```
   Expected: start 12000, slow start `cwnd += size`, CA `cwnd += 1200 * size // cwnd`, one cut per flight with floor 2400.
2. Look at the implementation:
   ```
   sed -n '1,60p' src/quiclite/core/recovery/newreno.py
   ```
   Expected: `on_packets_acked` skips non-in-flight and old packets; `on_packets_lost` compares `largest_lost_sent` with `recovery_start_time`.
3. Run the tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/recovery/test_newreno.py -q
   ```
   Expected: `..........` and exit code 0 (10 passed).
4. Run the type check and the whole project:
   ```
   python scripts/agentkit.py run -- make types
   python scripts/agentkit.py run -- make check
   ```
   Expected: mypy success; ruff, mypy, imports and all tests pass; exit code 0.

---

## C-W4-02 - Connect NewReno to Recovery
_Finished: 2026-12-09 17:05:46_

**Files**
- `src/quiclite/core/recovery/loss.py`: creates a `NewReno`, calls `on_packets_acked` after ACKs and `on_packets_lost` after losses, mirrors `cwnd`/`ssthresh`, and enforces `can_send`.
- `tests/unit/recovery/test_recovery_cc.py`: new file with 3 tests (window gate, one cut per flight, a new-flight cut).
- `tests/sim/test_r3_bulk.py`: human-approved calibration: raised the virtual-time budget to 900 s and the idle timeout to 300 s for the lossy transfers.
- `tests/sim/test_encryption_integrity.py`: human-approved calibration: E2 corrupts every second sealed packet (not the first 1000 in a row) so the ACK clock keeps running, and its budget is 180 s.
- `tools/sim/scenario.py`: added an `idle_timeout` parameter (default unchanged 30 s) so R3 can survive PTO intervals longer than the default idle timer.

**What to do**
1. Read the NewReno wiring rule:
   ```
   sed -n '71,75p' docs/spec/03-algorithms.md
   ```
   Expected: acks grow the window, losses cut it, `can_send` checks `bytes_in_flight + size <= cwnd`.
2. Run the focused tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/recovery
   ```
   Expected: `42 passed`, exit code 0.
3. Run the adjusted simulator tests:
   ```
   python scripts/agentkit.py run -- pytest tests/sim/test_r3_bulk.py tests/sim/test_encryption_integrity.py -q
   ```
   Expected: `29 passed`, exit code 0.
4. Run the whole project:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, imports and `390 passed`, exit code 0.

---

## A-W4-01 - Gate sending on the congestion window
_Finished: 2026-12-09 17:09:16_

**Files**
- `src/quiclite/core/connection.py`: added `_emit_metrics()` with change detection and call it after sends, after ACK processing and after `handle_timeout`.
- `tests/unit/test_connection_cwnd.py`: new file with 4 tests (initial 10-packet window, ACKs release more, probe bypass, metrics shape).

**What to do**
1. Read the sending and NewReno rules:
   ```
   sed -n '26,34p' docs/spec/03-algorithms.md
   sed -n '71,75p' docs/spec/03-algorithms.md
   ```
   Expected: step 3d gates data on `can_send`, section 7 defines the window.
2. Look at the metrics helper:
   ```
   grep -n "_emit_metrics\|can_send" src/quiclite/core/connection.py
   ```
   Expected: calls in `_emit_packet`, after `on_ack_received`, and after `handle_timeout`.
3. Run the tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/test_connection_cwnd.py -q
   ```
   Expected: `....` and exit code 0 (4 passed).
4. Run the whole project:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: ruff, mypy, imports and `394 passed`, exit code 0.

---

## A-W4-02 - Fix integration bugs found by G3 and week 4
_Finished: 2026-12-09 17:13:07_

**Files**
- No source or test files changed. The only change is this journal (and the progress status written by the helper).
- I checked G3.md, BLOCKERS.md and `progress/triage/` (which does not exist).

**What to do**
1. Read the inputs the task points at:
   ```
   cat progress/gates/G3.md
   cat progress/BLOCKERS.md
   ls progress/triage
   ```
   Expected: G3 all PASS, no open week-4 Connection blocker, and no triage directory.
2. Run all simulator and end-to-end tests:
   ```
   python scripts/agentkit.py run -- pytest tests/sim tests/e2e
   ```
   Expected: `70 passed`, exit code 0.
3. Run the task's Done-when suites:
   ```
   python scripts/agentkit.py run -- pytest tests/unit tests/sim
   python scripts/agentkit.py run -- make check
   ```
   Expected: `384 passed` and `394 passed`, both exit code 0.

---

## C-W4-03 - Tests C1 and C2
_Finished: 2026-12-10 14:39:20_

**Files**
- tests/unit/recovery/test_congestion_c1_c2.py: added three unit tests for C1 and C2 using `Recovery` with a fake 50 ms RTT.

**What to do**
1. Go to the repository root:
```bash
cd /home/hatzy/Projects/quiclite
```
2. Create the test file `tests/unit/recovery/test_congestion_c1_c2.py` exactly as committed.
3. Run the C1/C2 tests:
```bash
python scripts/agentkit.py run -- pytest tests/unit/recovery/test_congestion_c1_c2.py
```
   Expect `3 passed` (or `... [100%]`) and exit code 0.
4. Run the whole project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, imports `imports ok`, and `397 passed`.
5. Why: C1 sends one cwnd worth of 1200-byte packets, acks them one RTT (0.05 s) later, and checks cwnd grows by a factor between 1.8 and 2.2 per round. C2 first drives the connection through a loss (which halves cwnd and sets `ssthresh`), then checks that a single further loss halves `cwnd` again to `ssthresh`; the test also confirms that five losses within the same flight do not reduce cwnd more than once.

---

## D-W4-01 - R6 handshake loss
_Finished: 2026-12-10 14:44:39_

**Files**
- tests/sim/test_r6_handshake_loss.py: new R6 simulator test; drops the first client datagram or the first server reply for 20 seeds each and checks both handshakes finish.

**What to do**
1. Go to the repository root:
```bash
cd /home/hatzy/Projects/quiclite
```
2. Create the test file `tests/sim/test_r6_handshake_loss.py` exactly as committed.
3. Run only the R6 tests:
```bash
python scripts/agentkit.py run -- pytest tests/sim/test_r6_handshake_loss.py
```
   Expect `40 passed` and exit code 0.
4. Run the full project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, imports `imports ok`, and `437 passed`.
5. Why: each test starts one encrypted `Connection` per side over the virtual simulator. A link filter drops exactly one datagram. If the ClientHello is lost, the client PTO retransmits it; if the ServerHello is lost, the retransmitted ClientHello makes the server resend the same ServerHello. The test waits until both `client_events` and `server_events` contain `HandshakeDone`, and asserts that this happens in at most 3 virtual seconds (about one PTO for these initial RTT settings).

---

## D-W4-02 - Close edge cases in io
_Finished: 2026-12-10 14:50:14_

**Files**
- src/quiclite/io/endpoint.py: made the close callback signature match how it is called; added `queue_local_close()` so a locally closed connection also publishes its final `Closed` event.
- src/quiclite/io/api.py: after flushing the CLOSE packet, queue the local `Closed` event when the peer has not already closed us.
- tests/unit/crypto/test_api_close.py: four real-UDP tests for close flushing, server driver/timer cleanup, final `recv_event()`, and double close.

**What to do**
1. Go to the repository root:
```bash
cd /home/hatzy/Projects/quiclite
```
2. Run only the close-edge tests:
```bash
python scripts/agentkit.py run -- pytest tests/unit/crypto/test_api_close.py
```
   Expect `4 passed` and exit code 0.
3. Run the full project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, imports `imports ok`, and `441 passed`.
4. Why: each test opens a real UDP server and client through `serve()`/`connect()`. The first test records the client transport's `sendto`/`close` order and decrypts the last sent datagram to prove it is a CLOSE frame. The second checks that the server removes the driver and cancels its timer after receiving Closed. The third awaits `recv_event()` after a local close, and the fourth calls `close()` twice to prove it is harmless.

---

## D-W4-03 - Measure the end-to-end throughput ceiling
_Finished: 2026-12-10 14:58:53_

**Files**
- tests/unit/crypto/bench_loopback.py: 20 MB one-stream loopback benchmark through `io/api.py`; prints seconds, Mbit/s and process CPU percent.
- docs/report/throughput-ceiling-e2e.md: recorded three runs, median, and the benchmark-link recommendation.

**What to do**
1. Go to the repository root:
```bash
cd /home/hatzy/Projects/quiclite
```
2. Run the loopback benchmark once:
```bash
python scripts/agentkit.py run -- python tests/unit/crypto/bench_loopback.py
```
   Expect one line like `bytes=20000000 seconds=20.8820 mbit_s=7.66 cpu_percent=99.93`.
3. Run it two more times and write all three results into `docs/report/throughput-ceiling-e2e.md`. Take the median Mbit/s (the middle value after sorting: 7.44, 7.66, 7.87).
4. Check the report is non-empty:
```bash
python scripts/agentkit.py run -- test -s docs/report/throughput-ceiling-e2e.md
```
5. Run the full project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, imports `imports ok`, and `441 passed`.
6. Why: the benchmark sends one 20 MB stream over loopback with encryption and the normal handshake. Wall time covers just the transfer, from `client.send()` until the server emits the FIN event; CPU percent is `time.process_time()` divided by that wall time. A high CPU percent shows the interpreter is already busy, so benchmark link rates must stay comfortably below this measured ceiling.

---

## E-W4-01 - TCP baselines (single mux and parallel TLS)
_Finished: 2026-12-10 15:08:22_

**Files**
- tools/tcp_baseline/certs.py: generates a temporary self-signed RSA certificate and key, valid for 127.0.0.1.
- tools/tcp_baseline/single_mux.py: TLS echo server plus a client that multiplexes all streams over one connection.
- tools/tcp_baseline/parallel.py: same API with one TLS connection per stream.
- tests/e2e/test_tcp_baseline.py: loopback tests for both baselines with 8 streams, 16 KB messages and 0.2 s of traffic.

**What to do**
1. Go to the repository root:
```bash
cd /home/hatzy/Projects/quiclite
```
2. Run only the TCP baseline tests:
```bash
python scripts/agentkit.py run -- pytest tests/e2e/test_tcp_baseline.py
```
   Expect `2 passed` and exit code 0.
3. Run the full project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, imports `imports ok`, and `443 passed`.
4. Why: `certs.py` creates a throw-away self-signed certificate with the `cryptography` package. `single_mux.py` starts a TLS echo server with `asyncio.start_server(..., ssl=context)`. The wire format is an 8-byte header (`stream_id`, `length`) followed by the payload. The server records `time.perf_counter()` after each full message and sends that timestamp back; the client returns `(stream_id, t_write, t_deliver)`. `parallel.py` calls the same low-level helpers but opens one TLS connection per stream.

---

## E-W4-02 - netem namespace scripts (human steps inside)
_Finished: 2026-12-10 15:57:13_

**Files**
- tools/netem/setup_ns.sh: new root-only script; validates `RTT_MS LOSS_PERCENT RATE_MBIT`, creates `qa`/`qb` and the veth pair, adds delay/loss on both ends, adds rate plus `limit 100` on qa egress, prints every command and cleans up on failure.
- tools/netem/teardown.sh: new root-only script; deletes `qa` and `qb` idempotently.
- tools/netem/run_in_ns.md: manual for running commands in a namespace, with a worked ping example.

**What to do**
1. Go to the repository root:
```bash
cd /home/hatzy/Projects/quiclite
```
2. Check that the scripts parse:
```bash
python scripts/agentkit.py run -- bash -n tools/netem/setup_ns.sh
python scripts/agentkit.py run -- bash -n tools/netem/teardown.sh
```
   Expect no output and exit code 0.
3. A human with root creates the namespace pair:
```bash
sudo bash tools/netem/setup_ns.sh 50 1 20
```
   The arguments are RTT in ms, loss percent, and rate in Mbit/s. Save the printed `ip`/`tc` commands with the benchmark result.
4. Verify the link from inside `qa`:
```bash
sudo ip netns exec qa ping -c 3 10.99.0.2
```
   Expect about 50 ms RTT, with occasional loss because 1% is applied each way.
5. Remove the pair when finished:
```bash
sudo bash tools/netem/teardown.sh
```
6. Why: `qa` is the client (10.99.0.1) and `qb` is the server (10.99.0.2). The setup script puts `RTT/2` delay and the requested loss on both veths, then puts the rate limit and a 100-packet queue only on `qa` egress, the bottleneck for a client-to-server bulk transfer. A failure trap removes both namespaces if setup stops early.

---

## E-W4-03 - Simulator bandwidth limit and the C4 invariant
_Finished: 2026-12-10 16:26:49_

**Files**
- tools/sim/link.py: added `rate_bps` serialization and bounded `queue_limit` drops; the old no-rate path stays unchanged.
- tools/sim/runner.py: added an `invariants` list and call each invariant after every simulation step.
- tests/sim/test_c4_invariant.py: 2 MB transfer at 10 Mbit/s, 50 ms RTT, loss 0 and 2 %, with the C4 check after every step.
- src/quiclite/core/recovery/loss.py: after a loss cut, keep `cwnd` at least `bytes_in_flight - 1200` so the C4 invariant holds (authorized role-C fix for this blocked task).

**What to do**
1. Go to the repository root:
```bash
cd /home/hatzy/Projects/quiclite
```
2. Run the C4 test:
```bash
python scripts/agentkit.py run -- pytest tests/sim/test_c4_invariant.py
```
   Expect `2 passed` and exit code 0.
3. Check the recovery behavior:
```bash
python scripts/agentkit.py run -- pytest tests/unit/recovery -q
```
   Expect `45 passed`.
4. Run the full project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, imports `imports ok`, and `445 passed`.
5. Why: `SimLink` now serializes packets when `rate_bps` is set and drops a packet when the queue already holds `queue_limit` packets. `Simulation.invariants` calls each checker after every step. The C4 checker asserts `bytes_in_flight <= cwnd + 1200` and `cwnd >= 2400` for the client and server. When a loss event halves the window below the bytes still in flight, `Recovery` now raises the window to at least `bytes_in_flight - 1200`, which is the smallest value allowed by C4.

---

## E-W4-04 - First benchmark run and the C3 plot (human steps inside)
_Finished: 2026-12-11 10:03:57_

**Files**
- bench/first_run.py: new root-only orchestrator (QUIC-lite server/client and TCP single-mux server/client subcommands, netem setup, summary and matplotlib plot).
- bench/results/first_run/summary.json: goodput, kernel/Python versions, exact tc commands and commit hash.
- bench/results/first_run/c3_cwnd.png: cwnd and bytes_in_flight over time from the qlog.
- bench/results/first_run/quic.qlog: client qlog of the QUIC-lite transfer.
- bench/results/first_run/tcp_timings.json: per-message write/deliver times for the TCP baseline.
- bench/results/first_run/netem_setup.txt: full output of the namespace setup script.

**What to do**
1. Go to the repository root and install the bench extras once (matplotlib is in the `bench` extra):
```bash
cd /home/hatzy/Projects/quiclite
.venv/bin/python -m pip install -e ".[bench]"
```
2. Run the whole benchmark as root. The script creates `qa`/`qb` itself, runs both transports and removes the namespaces in a `finally` block:
```bash
sudo -E .venv/bin/python bench/first_run.py
```
   Expect two `wrote ...` lines and a JSON summary. This takes a few seconds because the link is limited to 20 Mbit/s.
3. Check the saved numbers and the plot:
```bash
python scripts/agentkit.py run -- test -s bench/results/first_run/summary.json
python scripts/agentkit.py run -- test -s bench/results/first_run/c3_cwnd.png
.venv/bin/python -c "import json; print(json.load(open('bench/results/first_run/summary.json'))['quic'])"
```
   Expect both checks to exit 0 and the last line to print the QUIC goodput dictionary.
4. Rebuild only the PNG from the existing qlog (no root needed):
```bash
.venv/bin/python bench/first_run.py --plot-only
```
   Expect `wrote .../c3_cwnd.png`. The plot has one `cwnd` line and one `bytes_in_flight` line over time.
5. Why: `bench/first_run.py` calls `tools/netem/setup_ns.sh 50 1 20`, starts the QUIC-lite server with `ip netns exec qb`, starts the client in `qa`, waits for the server's `done` stream, then repeats the same pattern with the single-connection TLS/TCP baseline. It reads the two result JSONs to compute goodput in Mbit/s, reads `git rev-parse HEAD`, and parses the `metrics` qlog events into the C3 plot. If you ever need to clean up by hand, run `sudo bash tools/netem/teardown.sh`.

---

## A-W4-99 - Gate G4
_Finished: 2026-12-14 09:30:49_

**Files**
- progress/gates/G4.md: new gate evidence table for G4 (benchmark existence, C1/C2, C4, make check).
- progress/journal/A-W4-99.md: this journal.
- progress/status.json, progress/PROGRESS.md, docs/manual/STEPS.md: updated by `agentkit.py done`.

**What to do**
1. Go to the repository root and check out the gate branch:
```bash
cd /home/hatzy/Projects/quiclite
git switch a/A-W4-99
```
2. Prove the first benchmark result exists and is readable:
```bash
python scripts/agentkit.py run -- test -s bench/results/first_run/summary.json
```
   Expect exit code 0 with no output (a non-empty file exists).
3. Run the C1/C2 congestion-control tests:
```bash
python scripts/agentkit.py run -- pytest tests/unit/recovery/test_congestion_c1_c2.py -q
```
   Expect `3 passed` and exit code 0.
4. Run the C4 invariant test:
```bash
python scripts/agentkit.py run -- pytest tests/sim/test_c4_invariant.py -q
```
   Expect `2 passed` and exit code 0.
5. Run the whole project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, and `445 passed`.
6. Copy the command, exit code and PASS/FAIL into the table in `progress/gates/G4.md`. Why: a gate is only closed when its evidence file lists every criterion with a real recorded result; `agentkit.py done` refuses the task if any command in the table failed.

---

## A-W5-01 - Close during loss and packets after close
_Finished: 2026-12-14 09:52:28_

**Files**
- tests/sim/test_connection_close_edge.py: new simulator tests for close-at-20%-loss, packets-after-close and close-during-handshake.
- progress/journal/A-W5-01.md: this journal.
- progress/status.json, progress/PROGRESS.md, docs/manual/STEPS.md: updated by `agentkit.py done`.

**What to do**
1. Go to the repository root and check out the task branch:
```bash
cd /home/hatzy/Projects/quiclite
git switch a/A-W5-01
```
2. Run the new close edge tests:
```bash
python scripts/agentkit.py run -- pytest tests/sim/test_connection_close_edge.py -q
```
   Expect `3 passed` and exit code 0.
3. Run the whole project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, and `448 passed`.
4. Why: the first test finishes the handshake at 20 % loss, calls `client.close()`, and waits until the server is closed. If the CLOSE packet is lost, the server closes on its 5 s idle timer instead, so the run ends either way without a busy loop. The second test closes the client, injects an extra ONE_RTT datagram, and asserts the stats and the send queue do not change. The third closes immediately after construction and waits for the plaintext CONNECTION_CLOSE to reach the server, proving the handshake close cannot hang.

---

## A-W5-02 - Handshake retransmit review
_Finished: 2026-12-14 10:00:29_

**Files**
- tests/sim/test_connection_handshake_retx.py: new simulator tests for the four handshake retransmission scenarios (5 seeds each).
- progress/journal/A-W5-02.md: this journal.
- progress/status.json, progress/PROGRESS.md, docs/manual/STEPS.md: updated by `agentkit.py done`.

**What to do**
1. Go to the repository root and check out the task branch:
```bash
cd /home/hatzy/Projects/quiclite
git switch a/A-W5-02
```
2. Run the handshake retransmission tests:
```bash
python scripts/agentkit.py run -- pytest tests/sim/test_connection_handshake_retx.py -q
```
   Expect `20 passed` and exit code 0.
3. Run the whole project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, and `468 passed`.
4. Why: `_run()` builds a real encrypted client/server pair behind two simulated links. The filters drop the first datagram on the chosen link (`client hello`, `server hello`, or both), and `_FirstDuplicateLink` sends the first ClientHello twice. `Simulation.run_until` stops only when both sides have emitted `HandshakeDone`, so a hang would return False and fail the test. The code repairs a lost ClientHello with the recovery PTO probe (resend CRYPTO), and a duplicate ClientHello makes `Handshake.on_crypto` return the same ServerHello again.

---

## B-W5-01 - Overlapping retransmits, FIN reordering, zero-length FIN
_Finished: 2026-12-14 10:08:03_

**Files**
- tests/unit/streams/test_streams_edge.py: new edge-case tests for overlapping retransmits, reordered FIN, zero-length FIN, duplicate FIN, data past final size, reading after FIN and the send-side zero-length FIN.
- progress/journal/B-W5-01.md: this journal.
- progress/status.json, progress/PROGRESS.md, docs/manual/STEPS.md: updated by `agentkit.py done`.

**What to do**
1. Go to the repository root and check out the task branch:
```bash
cd /home/hatzy/Projects/quiclite
git switch b/B-W5-01
```
2. Run the new stream edge tests:
```bash
python scripts/agentkit.py run -- pytest tests/unit/streams/test_streams_edge.py -q
```
   Expect `7 passed` and exit code 0.
3. Run the whole project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, and `475 passed`.
4. Why: the tests call `RecvStream.on_frame` and `RecvStream.read` directly with hand-chosen offsets. The overlap test delivers `abcde`, reads it, then re-sends `XYdefg` from offset 2; `RecvStream` must ignore bytes before `read_offset` and still merge the new `efg`, so the next read is `(b"efg", False)`. The FIN tests set `final_size` with a frame that arrives early, then fill the gap and check that `fin=True` appears exactly once, at the end. Data past the final size must raise `ProtocolError` before any state changes. The send-side test proves `SendStream.write(b"", fin=True)` produces one empty FIN frame.

---

## C-W5-01 - R5 tail loss and PTO timing
_Finished: 2026-12-14 10:42:02_

**Files**
- tests/sim/test_r5_tail_loss.py: new R5 simulator test (20 KB transfer, drop the first FIN packet, check PTO interval and x2/x4/x8 backoff, then require byte-exact completion).
- src/quiclite/core/streams/send_stream.py: added read-only `oldest_unacked(max_len)` so a probe can repeat the lowest unacked range or FIN.
- src/quiclite/core/streams/manager.py: added `oldest_unacked(max_bytes)` to pick the lowest offset across streams for the probe.
- src/quiclite/core/connection.py: `_probe_frames()` now falls back to the oldest unacked STREAM frame before PING (ADR-0003, human-approved scope expansion).
- docs/adr/0003-pto-probes-retransmit-the-oldest-unacked-data-or-f.md: the decision record for option A.
- `src/quiclite/core/recovery/loss.py`: unchanged; its PTO arithmetic and backoff were already correct.

**What to do**
1. Go to the repository root and check out the task branch:
```bash
cd /home/hatzy/Projects/quiclite
git switch c/C-W5-01
```
2. Run the R5 test:
```bash
python scripts/agentkit.py run -- pytest tests/sim/test_r5_tail_loss.py -q
```
   Expect `1 passed` and exit code 0.
3. Run the whole project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, and `476 passed`.
4. Why: the test finishes the handshake, sends 20,000 bytes with `fin=True`, and installs a link filter that drops the first FIN packet plus later client datagrams. It then checks `client.conn.recovery.next_timeout()` against `last_send + srtt + max(4*rttvar, 1 ms) + max_ack_delay` and lets three PTOs fire, doubling the interval each time. After reopening the link, `Connection._probe_frames()` falls back to `StreamManager.oldest_unacked()` (ADR-0003), so the probe repeats the chunk ending at `final_size` with `fin=True`; the server delivers 20,000 bytes and reports `fin=True`.
5. Read `docs/adr/0003-pto-probes-retransmit-the-oldest-unacked-data-or-f.md` for why the probe policy changed and which files it touches.

---

## C-W5-02 - R4 ACK loss
_Finished: 2026-12-14 10:47:15_

**Files**
- tests/sim/test_r4_ack_loss.py: new R4 simulator test (4 streams x 100 KB, 20 seeds, 30 % ACK-only datagram loss on both links).
- progress/journal/C-W5-02.md: this journal.
- progress/status.json, progress/PROGRESS.md, docs/manual/STEPS.md: updated by `agentkit.py done`.

**What to do**
1. Go to the repository root and check out the task branch:
```bash
cd /home/hatzy/Projects/quiclite
git switch c/C-W5-02
```
2. Run the R4 ACK-loss test:
```bash
python scripts/agentkit.py run -- pytest tests/sim/test_r4_ack_loss.py -q
```
   Expect `20 passed` and exit code 0.
3. Run the whole project check:
```bash
python scripts/agentkit.py run -- make check
```
   Expect ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`, `imports ok`, and `496 passed`.
4. Why: `_ack_only_dropper()` decodes each plaintext datagram, keeps it if any frame is not an `AckFrame`/`PaddingFrame`, and otherwise drops it with probability 0.3 using a seeded RNG. `_transfer()` opens 4 streams on a real encrypted-free `Connection` pair behind two `SimLink`s, sends 100 KB per stream with `fin=True`, and runs until all four FINs arrive. The assertion then compares every delivered byte with the seeded payload and checks the 60 s budget.

---

## C-W5-03 - R8 duplicates, reordering and spurious loss counting
_Finished: 2026-12-14 14:35:30_

**Files**
- src/quiclite/core/recovery/loss.py: new `MAX_LOST_PNS = 10_000`, new attributes
  `Recovery.spurious_losses` (int) and `Recovery.lost_pns` (deque with maxlen 10,000);
  `detect_lost` appends the pns it declares lost; new `_count_spurious(ack)` runs at the
  top of `on_ack_received` (before the early return) and adds one per already-lost pn an
  ACK range covers, removing that pn so a duplicated ACK cannot count twice.
- tests/sim/test_r8_dup_reorder.py: new file, 4 tests over 6 seeds. `DeepReorderLink`
  (a `SimLink` subclass) holds each block of 5 datagrams and delivers the block backwards,
  so a packet arrives up to 4 positions late; both directions duplicate 2 % of packets.

**What to do**
1. Read `docs/spec/03-algorithms.md` section 6 step 8 and `docs/spec/04-test-catalog.md`
   row R8. Why: they say exactly what to count (an ACK that covers an already lost pn, plus
   keeping the last 10,000 lost pns) and what the test must prove.
2. Open `src/quiclite/core/recovery/loss.py` and add the bookkeeping:
   ```python
   from collections import deque
   MAX_LOST_PNS = 10_000

   # in Recovery.__init__
   self.spurious_losses = 0
   self.lost_pns = deque(maxlen=MAX_LOST_PNS)
   ```
   Call `self._count_spurious(ack)` as the FIRST line of `on_ack_received`, and in
   `detect_lost` do `self.lost_pns.extend(pkt.pn for pkt in lost)` before returning.
   Why: the spurious ACK usually acks nothing that is still stored (the packet was already
   removed as lost), so the check has to happen before the `if not acked: return` shortcut.
3. Write the helper in the same file:
   ```python
   def _count_spurious(self, ack: AckFrame) -> None:
       still_lost: deque[int] = deque(maxlen=MAX_LOST_PNS)
       for pn in self.lost_pns:
           if any(start <= pn <= end for start, end in ack.ranges):
               self.spurious_losses += 1
           else:
               still_lost.append(pn)
       self.lost_pns = still_lost
   ```
   Why: a pn leaves the list once an ACK covers it, so a duplicated ACK is counted once.
4. Run the recovery unit tests to be sure nothing else broke:
   ```
   pytest tests/unit/recovery -q
   ```
   Expected: `45 passed` (the counter only adds new state).
5. Write `tests/sim/test_r8_dup_reorder.py`. The key trick is `DeepReorderLink`: it buffers
   datagrams and, once a block of 5 is full (or a `depth * delay` timer fires at the end of
   a burst), it schedules them in REVERSE order, one per `delay/len(block)` slot, and adds a
   second copy for 2 % of them. Why: normal `SimLink(reorder=...)` only delays a packet by
   `3 * delay`, which is not guaranteed to be deeper than the 3-packet loss threshold;
   reversing a block of 5 is always 4 positions deep. Build both connections with
   `_TimerNudge` (from `tools/sim/scenario.py`) exactly like `tests/sim/test_r4_ack_loss.py`.
6. Run the new test:
   ```
   pytest tests/sim/test_r8_dup_reorder.py -q
   ```
   Expected: `8 passed, 1 xfailed` in well under a second. If you want to see the numbers,
   print `client.conn.recovery.spurious_losses` per seed - you should get 20 to 36, and the
   server's `stats["duplicates"]` should be 2 to 5.
7. Run everything: `make check`. Expected: ruff and mypy clean, `504 passed, 1 xfailed`.

---

## D-W5-01 - R7 blackhole
_Finished: 2026-12-14 14:54:10_

**Files**
- tests/sim/test_r7_blackhole.py: new file with 2 tests x 4 seeds. `Blackhole` is a link
  filter that drops every datagram inside a virtual-time window and counts the drops.
  `StepCounter` is a `Simulation` invariant (the runner calls it after every step) that
  counts loop iterations for the no-busy-loop check.

**What to do**
1. Read `docs/spec/04-test-catalog.md` row R7 and `docs/spec/03-algorithms.md` sections 6 and
   8. Why: R7 is the acceptance sentence, section 6 gives the PTO backoff that keeps the
   connection alive during the blackhole, and section 8 gives the idle timeout used in the
   permanent case.
2. Build a drop filter in `tests/sim/test_r7_blackhole.py`:
   ```python
   class Blackhole:
       def __init__(self, start: float = 0.0, end: float | None = None) -> None:
           self.start, self.end, self.dropped = start, end, 0

       def __call__(self, data: bytes, now: float) -> bytes | None:
           if now >= self.start and (self.end is None or now < self.end):
               self.dropped += 1
               return None
           return data
   ```
   Why: `SimLink.filters` receives `(data, now)`, so one filter can lose everything inside a
   time window and let everything through outside it - a blackhole you can switch off.
   For the permanent case leave `end=None`. Start it at `float("inf")` when you plan to set
   the window later, otherwise it drops the handshake as well (I hit exactly that bug, see
   section 5).
3. Count simulation steps with an invariant:
   ```python
   class StepCounter:
       def __init__(self) -> None:
           self.steps = 0

       def __call__(self, sim: Simulation) -> None:
           self.steps += 1
   sim.invariants.append(StepCounter())
   ```
   Why: `Simulation.run_until` calls every invariant after each step, so the counter is the
   "number of calls to the connection" that the task asks for; a busy loop shows up as a
   huge number.
4. Scenario (a): run the handshake, open 2 streams and send 60,000 bytes each with `fin`,
   then set the window to `[now + 5*DELAY, now + 5*DELAY + 5.0]` on BOTH directions and run
   until every stream is finished at the server:
   ```
   pytest tests/sim/test_r7_blackhole.py -q
   ```
   Expected: `8 passed`. Assert `dropped > 0`, `elapsed > 5.0` and every stream byte-exact.
   Use `Config(encrypt=False, idle_timeout=300.0)`: the PTO backoff reaches a 64 s interval,
   so a 30 s idle timeout would close the connection during a legal blackhole.
5. Scenario (b): `Config(encrypt=False, idle_timeout=5.0)` with a permanent blackhole from
   t = 0, then `run_until` both sides have a `Closed` event. Assert the code is
   `ERR_IDLE_TIMEOUT` (0x100, from `quiclite.wire.errors`), the reason is `"idle timeout"`,
   and `steps < 5000`.
   Expected: both close at about t = 10 s after 6 steps.
6. Run everything: `make check`. Expected: `513 passed`, ruff and mypy clean.

---

## D-W5-02 - Timer drift and resource cleanup
_Finished: 2026-12-14 15:08:19_

**Files**
- `src/quiclite/io/endpoint.py`: `ConnectionDriver._arm_timer` now clamps a past deadline to "now" (`delay = max(0, deadline - loop.time())`, armed at `now + delay`). Comment added explaining why.
- `tests/unit/crypto/test_io_resources.py`: new test file (4 tests) - 20 connect/close cycles with `ResourceWarning` as an error, live timer-handle counting, `asyncio.all_tasks()` check, and three clamp tests.
- `src/quiclite/io/api.py`: **not changed** - the 20-cycle test showed no leaked timer, so no fix was needed there. Adding a cancel that nothing needs would be code nobody asked for.

**What to do**
Goal: see the leak test pass, and see that a past deadline is cleaned to "now".

1. Start the task (creates the journal and marks it in progress).
   ```
   python scripts/agentkit.py start D-W5-02
   ```
   Expected: `STARTED D-W5-02. Journal: progress/journal/D-W5-02.md`.

2. Make your branch and get on it.
   ```
   git switch -c d/D-W5-02
   ```
   Expected: `Switched to a new branch 'd/D-W5-02'`. Why: one task = one branch, so the work can be reviewed alone.

3. Read the two files you may change: `src/quiclite/io/endpoint.py` and `src/quiclite/io/api.py`. `ConnectionDriver` owns the timer; `QuicConnection.close` owns the transport.

4. Write `tests/unit/crypto/test_io_resources.py` with these pieces:
   - a fake transport (`sendto` only), a fake connection (returns a canned `next_timeout()`), and a fake loop with a clock you control;
   - `_LiveTimers`: saves `loop.call_at`, then replaces it with a wrapper that records every `TimerHandle` it returns. "Live" = not cancelled;
   - `_run`: makes a private loop with `asyncio.new_event_loop()`, runs the scenario inside `warnings.catch_warnings()` + `simplefilter("error", ResourceWarning)`, then calls `gc.collect()` - that is the moment a leaked socket would shout;
   - the 20-cycle test: for each cycle do `serve(("127.0.0.1", 0))`, `connect(server.addr)`, `server.accept()`, then `await client.close()`, `await accepted.close()`, `await server.close()`, `await asyncio.sleep(0.01)` (so `call_soon` callbacks and socket closes finish) and record `len(timers.live())`. Assert every count is 0 and `asyncio.all_tasks() == {current}`;
   - clamp tests: fake loop with `now=100.0` and a connection whose timeout is `50.0`; after `driver.flush()` the armed handle's `when` must be `100.0`, not `50.0`. A second test with `110.0` must stay `110.0`.

5. Run it - it must FAIL on the clamp test first (the code is still wrong).
   ```
   pytest tests/unit/crypto/test_io_resources.py -W error::ResourceWarning -q
   ```
   Expected: the clamp test fails with something like `assert 22940.248 >= 22945.248` (the timer was armed in the past). A red test first proves the test can catch the bug.

6. Fix the code in `src/quiclite/io/endpoint.py`, method `_arm_timer`: after reading `deadline`, take `now = self._now()`, then `delay = deadline - now`, then `if delay < 0.0: delay = 0.0`, and arm with `self.loop.call_at(now + delay, self._on_timer)`.

7. Run the tests again.
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_io_resources.py -W error::ResourceWarning
   ```
   Expected: `4 passed`, exit code 0.

8. Run everything (lint, types, import rule, all tests).
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`, `517 passed`, exit code 0.

9. Fill this journal, then close the task and commit.
   ```
   python scripts/agentkit.py done D-W5-02
   ```
   Expected: a `DONE D-W5-02` line instead of `NOT DONE:` lines.

---

## E-W5-01 - Soak tool with invariants and watchdog
_Finished: 2026-12-14 15:20:00_

**Files**
- `tools/soak.py`: new tool. `--seeds N [--start S]` / `--seed X`; `params_for(seed)` derives the
  scenario from the seed only; `C4Checker` (ADR 0004: cwnd floor, one-packet slack, two probe
  packets per unanswered PTO, credit for a cwnd reduction) runs on every simulator step; the
  `step()` predicate holds the 60 s stall watchdog and the completion check; `main()` prints the
  FAIL lines and the summary and returns 1 on any failure.
- `tests/sim/test_soak_tool.py`: new, 9 tests - `--seeds 5` exits 0 (subprocess), `--seed 3` prints
  the same output twice, params depend on the seed only, and the checker has teeth (rejects a
  cwnd below 2400 and a large overshoot), still allows the one-packet slack / probe allowance /
  reduction credit, plus the watchdog path.
- `docs/adr/0004-c4-invariant-with-probes-and-cwnd-reductions.md`: new ADR written after the human
  chose option 1 (spec decision recorded through `agentkit.py adr`, as `04-when-stuck.md` says).
  This file is outside the task's `Files:` line on purpose: it records A's decision, it changes no
  code, and `docs/spec/*` itself must not be edited by role E.
- `progress/` files written by the helper script.

**What to do**
Goal: run the soak, watch a good run and a bad seed, and see the watchdog work.

1. Read the decision first: `docs/adr/0004-c4-invariant-with-probes-and-cwnd-reductions.md`. Why:
   it says what "the C4 invariants" means at 20 % loss, so you are not surprised by the formula.
2. Run a short soak from the repo root:
   ```
   python tools/soak.py --seeds 5
   ```
   Expected: a single line `0 failures out of 5` and exit code 0 (`echo $?` prints 0). Why: seeds
   0-4 include a good mix of loss; a clean run means no invariant, stall or byte mismatch.
3. Run one seed twice and compare:
   ```
   python tools/soak.py --seed 3 > /tmp/a.txt; python tools/soak.py --seed 3 > /tmp/b.txt; diff /tmp/a.txt /tmp/b.txt
   ```
   Expected: no diff output. Why: every random source is derived from the seed, so a replay of a
   failure is a replay of the same run.
4. Look at one seed's parameters in Python:
   ```
   python -c "from tools import soak; print(soak.params_for(3))"
   ```
   Expected: a `Params(loss=..., reorder=..., dup=..., streams=..., nbytes=...)` line. Why: this
   is the only source of scenario parameters - no global RNG, no time, no environment.
5. Run the real thing (about 9 s):
   ```
   python tools/soak.py --seeds 20
   ```
   Expected: `0 failures out of 20`, exit 0.
6. See the invariant bite: copy the tool, remove `ONE_PACKET` from the `limit =` line in
   `C4Checker.__call__`, and run the copy on 3 seeds.
   Expected: `FAIL seed=1 reason=client: in_flight 4800 over limit 4586 (...)  replay: ...` and
   exit 1. Why: without the slack the checker flags a legal packet, which proves it is really
   measuring `bytes_in_flight` against `cwnd`.
7. See the watchdog bite:
   ```
   python -m pytest tests/sim/test_soak_tool.py -q -k watchdog
   ```
   Expected: `1 passed`. Why: the test sets `STALL_LIMIT` to 1 ms, so the tool must report
   `stalled ...` instead of running forever.
8. Full check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: lint/types/imports ok and `526 passed`.

---

## E-W5-02 - Nightly CI soak
_Finished: 2026-12-14 15:27:28_

**Files**
- `.github/workflows/nightly.yml`: new workflow `Nightly soak`. Triggers `schedule: cron "0 2 * * *"`
  and `workflow_dispatch`. One job `soak` on `ubuntu-latest`, `timeout-minutes: 60`, steps:
  `actions/checkout@v4`; `actions/setup-python@v5` with `python-version: "3.12"`;
  `pip install -e ".[dev]"`; `set -o pipefail` + `python tools/soak.py --seeds 1000 2>&1 | tee
  soak-1000.log`; `actions/upload-artifact@v4` (`name: soak-1000`, `path: soak-1000.log`,
  `if-no-files-found: error`) guarded by `if: always()` so the log survives failed nights.

**What to do**
Goal: add the nightly soak yourself and see that it fails when the soak fails.

1. Open `.github/workflows/ci.yml` and read it. Why: `nightly.yml` should look like it - same
   actions, same `pip install`, so there is only one way to set up this project in CI.
2. Create `.github/workflows/nightly.yml` with: `name: Nightly soak`; `on:` with `schedule: - cron:
   "0 2 * * *"` and `workflow_dispatch:`; `jobs: soak:`; `runs-on: ubuntu-latest`;
   `timeout-minutes: 60`.
3. Add the steps: `actions/checkout@v4`; `actions/setup-python@v5` with `python-version: "3.12"`;
   `run: pip install -e ".[dev]"`.
4. Add the soak step as a block (`run: |`):
   ```
   set -o pipefail
   python tools/soak.py --seeds 1000 2>&1 | tee soak-1000.log
   ```
   Why `pipefail`: a `| tee` pipeline reports `tee`'s status, so without it a night with failing
   seeds would end green. With it, the job goes red.
5. Add the upload step: `uses: actions/upload-artifact@v4`, `if: always()`,
   `with: name: soak-1000`, `path: soak-1000.log`, `if-no-files-found: error`. Why `if: always()`:
   the log matters most on the night it fails.
6. Check the required string:
   ```
   python -c "import pathlib; assert 'soak.py' in pathlib.Path('.github/workflows/nightly.yml').read_text(); print('ok')"
   ```
   Expected: `ok`, exit code 0.
7. Check the pipeline behaves like CI does (takes ~2 s):
   ```
   set -o pipefail; python tools/soak.py --seeds 5 2>&1 | tee /tmp/soak.log; echo "exit=$?"
   ```
   Expected: `0 failures out of 5` then `exit=0`. Then run it with a bad flag (`--bogus`):
   expected `exit=2`. Why: proves the pipeline passes the real exit code through `tee`.
8. Run the whole check once: `make check` -> expected `526 passed`.

---

## E-W5-03 - Run the 1,000-seed soak and triage failures
_Finished: 2026-12-14 16:20:46_

**Files**
- `progress/triage/seed-<n>.md`: 34 new files, one per failing seed (70, 85, 111, 168, 186, 206,
  225, 229, 232, 259, 283, 292, 317, 378, 398, 442, 479, 616, 623, 650, 651, 657, 721, 736, 802,
  810, 854, 866, 899, 926, 948, 970, 976, 988). Each has the parameters, the reported reason, the
  state at the failure, the owner guess with evidence, and the last 30 qlog lines.
- `progress/triage/INDEX.md`: the summary table plus the two root causes and the fix list.
- Nothing else. `tools/soak.py` was **not** changed (not in this task's `Files:` line).

**What to do**
Goal: repeat the triage and check my two conclusions yourself.

1. Run the soak and keep the whole output (about 6-7 minutes):
   ```
   python scripts/agentkit.py run --timeout 3600 -- python tools/soak.py --seeds 1000
   ```
   Expected: 34 `FAIL seed=...` lines and `34 failures out of 1000`, exit code 1. Do **not** add
   `| tail` - the first time I did, the list of failing seeds was cut off and I had to run it again.
2. Replay one failing seed:
   ```
   python tools/soak.py --seed 70
   ```
   Expected: the same `FAIL seed=70 ...` line, so triage always starts from a reproducible run.
3. See cause 1 (probe credit) for yourself. Take seed 70's numbers: `in_flight 10794`, `cwnd 8400`.
   The excess is 2394 bytes = two 1200-byte packets minus 6 bytes of header slack. In a short script,
   build the same simulation (see step 2 of `progress/journal/E-W5-01.md`), and when you emit a
   datagram while `conn.recovery.probe_needed` is true, remember its `pn`. At the failing moment,
   sum `pkt.size` for those pns that are still inside `conn.recovery._sent._packets` (the unacked
   map) and add it to `cwnd + 1200`: the sum covers `in_flight`. That proves the probes are real and
   still flying, i.e. the checker, not the sender, is wrong.
4. See cause 2 (idle timeout) for yourself: re-run seed 206 with
   `Config(encrypt=True, idle_timeout=300.0)` instead of the default 30 s.
   Expected: the transfer finishes byte-exact at about t=101 s. Why: the silence before the failure
   was PTO backoff, which the spec allows to grow to `2**6` times the base PTO interval.
5. Check nothing else is broken:
   ```
   test -s progress/triage/INDEX.md            # the task's Done when line
   pytest tests/sim -q                          # the simulator tests stay green
   ```
   Expected: exit 0 and all tests passing.

---

## E-W5-80 - Soak fixes from the E-W5-03 triage
_Finished: 2026-12-14 16:58:59_

**Files**
- `tools/soak.py`: `gate_violation()` checks the send gate per built batch (free window + one PTO's
  two probe packets + 8 bytes per packet for the encoder overshoot); `Watched` wraps a connection,
  remembers `last_traffic` and applies the gate at send time; `C4Checker` keeps the `cwnd >= 2400`
  floor and reports any recorded gate violation; `quiet_budget()` / `quiet_reason()` implement the
  backoff-aware deadlock watchdog; `Config(encrypt=True, idle_timeout=300.0)`.
- `tests/sim/test_soak_tool.py`: rewritten for the new method, 18 tests (gate inside/outside the
  window, one probe pair allowed, more than one rejected, no credit without a PTO, encoder slack,
  cwnd floor, checker, watchdog floor/backoff/deep-gap, plus the three end-to-end checks).
- `docs/adr/0005-check-c4-at-the-send-gate-and-a-real-idle-timeout.md`: new ADR (accepted) recording
  the change and the two role A findings.
- `docs/adr/0004-...md`: status line now says the checking method is superseded by ADR 0005 (the
  decision itself still stands).
- `docs/agent/tasks/E-sim-bench.md`: this task, added with the human's permission.

**What to do**
Goal: get from 34 failures to 0 and see why each change was needed.

1. Read `progress/triage/INDEX.md` first. Why: it holds the two causes this task fixes.
2. Reproduce a false alarm from the old checker: `python tools/soak.py --seed 70` on the parent
   commit printed `client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)`. The
   excess is two 1200-byte probe packets that were still unacked after an ACK reset `pto_count`.
3. Change the check to the send gate: for each batch a connection builds, keep
   `cwnd`, `bytes_in_flight` before the call and the number of packets built, then require
   `added <= max(0, cwnd - in_flight_before) + (2400 if a PTO asked for probes) + 8 * packets`.
   Why: this is spec 03 section 3 step 5 (the `can_send` rule), and the probe exception is counted
   exactly once, when it happens.
4. Set `idle_timeout=300.0` when building `Config(...)` in the soak. Why: `tests/sim/test_r3_bulk.py`,
   `test_r7_blackhole.py` and `test_r8_dup_reorder.py` all use 300 s, because the PTO backoff
   (spec 03 section 6) can exceed 30 s at 20 % loss.
5. Make the watchdog backoff-aware: budget = `max(60, 2 * (5 * smoothed_rtt + 0.025) * 2**pto_count)`
   and fail only when no byte was delivered and no datagram moved for longer than that. Why: seed
   229 was legitimately silent for 74.9 s waiting for a 64x backed-off PTO.
6. Run the checks:
   ```
   pytest tests/sim/test_soak_tool.py -q
   python scripts/agentkit.py run --timeout 3600 -- python tools/soak.py --seeds 1000
   make check
   ```
   Expected: `18 passed`; `0 failures out of 1000` (about 6-7 minutes); all checks green with
   `535 passed`.
7. Prove the gate still bites: remove `TWO_PROBES` from the `allowed` line in `gate_violation` and
   run 5 seeds - expected `FAIL seed=4 reason=client: sent 2416 bytes with a probe ...` and exit 1.

---

## A-W5-80 - Oversized probe packets and CRYPTO after the handshake
_Finished: 2026-12-14 17:13:59_

**Files**
- `src/quiclite/core/connection.py`: new `_fit_stream_frame()` trims a repeated stream range so its
  encoded size fits the packet budget (never FIN on a trimmed range); `_probe_frames()` uses it;
  `_maybe_handshake_done()` clears `crypto_queue`; `_route_lost()` no longer re-queues CRYPTO after
  completion; `_handle_frame()` ignores CRYPTO after completion; send-loop step 3c only emits queued
  CRYPTO while the handshake is incomplete and only frames that fit the remaining budget. Import of
  `varint_size` added.
- `tests/unit/test_connection_pair.py`: 5 new tests - tail probe never exceeds
  `max_datagram_size`, `_fit_stream_frame` counts the header and drops FIN, a stale queued CRYPTO
  frame is not sent, a repeated ServerHello queues nothing, a lost CRYPTO frame is not re-queued.
- `docs/spec/03-algorithms.md`: section 3 steps 3a, 3c and 3e now state the encoded-size budget,
  the handshake-only CRYPTO rules, and the trimmed tail probe.
- `docs/adr/0006-datagram-size-and-crypto-after-handshake.md`: new ADR (accepted) with the evidence
  and the follow-up for role E (its two temporary tolerances can now be removed).

**What to do**
Goal: see both bugs, fix them, and prove the fix.

1. Reproduce the oversized datagram without any simulator: build a client and server
   `Connection(encrypt=False)`, shake hands (`HandshakeDone` on both), open one stream, `send(...)`
   ~9000 bytes with `fin=True`, call `client.datagrams_to_send` until it returns `[]` (everything is
   then in flight but unacknowledged), set `client.recovery.probe_needed = True` and send again.
   On the old code the two probe datagrams are 1205-1208 bytes; print `len(datagram)` and compare
   with `client.config.max_datagram_size` (1200).
2. Understand why: a STREAM frame is `type + varint(stream_id) + varint(offset) +
   varint(length) + data`. `StreamManager.oldest_unacked(max_bytes)` limits only `data`, so the
   header (5-16 bytes) is added on top of a budget that was already full.
3. Fix it: add `Connection._fit_stream_frame(frame, max_bytes)` that subtracts
   `1 + varint_size(sid) + varint_size(offset) + varint_size(len(data))` and truncates the payload
   (FIN only if the whole range was returned), and use it in `_probe_frames`. Fall back to a PING
   when nothing fits.
4. Reproduce the CRYPTO bug: run `python tools/soak.py --seed 56` on the old code with a qlog, or
   simply call `client._route_lost([SentPacket(0, 0.0, 1200, True, [CryptoFrame(0, hello)])])` after
   the handshake and observe `client.crypto_queue` grow, then `datagrams_to_send` emit a HANDSHAKE
   packet with a CRYPTO frame while the congestion window is closed.
5. Fix it: clear `crypto_queue` in `_maybe_handshake_done`, skip CRYPTO in `_route_lost` and in
   `_handle_frame` once `_handshake_done_emitted` is set, and only emit queued CRYPTO that fits the
   budget while the handshake is incomplete (spec 03 section 3 step 3c, now updated).
6. Check everything:
   ```
   pytest tests/unit/test_connection_pair.py -q
   python tools/soak.py --seed 4 && python tools/soak.py --seed 56
   python tools/soak.py --seeds 1000
   make check
   ```
   Expected: `14 passed`; `0 failures out of 1` twice; `0 failures out of 1000`; all green with
   `540 passed`.

---

## A-W5-99 - Gate G5
_Finished: 2026-12-15 08:55:55_

**Files**
- `progress/gates/G5.md`: the gate evidence (4 rows, all PASS, observed output, how the week's
  fixes got here, and the two commands to re-run it).
- `progress/` bookkeeping written by the helper script.

**What to do**
Goal: re-run the gate yourself in about 9 minutes.

1. Make sure the week is finished: `python scripts/agentkit.py next A` should offer `A-W5-99`.
2. Start it: `python scripts/agentkit.py start A-W5-99`, then make a branch:
   `git switch -c a/A-W5-99`.
3. Run the soak (about 6 minutes; `--timeout 3600` stops `run` from killing it):
   ```
   python scripts/agentkit.py run --timeout 3600 -- python tools/soak.py --seeds 1000
   ```
   Expected: last line `0 failures out of 1000`, exit code 0.
4. Run the named requirement tests:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/wire/test_codec_fuzz_r1.py \
       tests/unit/streams/test_recv_stream_r2.py tests/sim/test_r3_bulk.py \
       tests/sim/test_r4_ack_loss.py tests/sim/test_r5_tail_loss.py \
       tests/sim/test_r6_handshake_loss.py tests/sim/test_r7_blackhole.py \
       tests/sim/test_r8_dup_reorder.py
   python scripts/agentkit.py run -- pytest tests/sim/test_encryption_integrity.py \
       tests/unit/recovery/test_congestion_c1_c2.py tests/sim/test_c4_invariant.py
   ```
   Expected: `108 passed` and `9 passed`, both exit code 0.
5. Run the whole check:
   ```
   python scripts/agentkit.py run -- make check
   ```
   Expected: `All checks passed!`, `Success: no issues found in 22 source files`, `imports ok`,
   `540 passed`, exit code 0.
6. Write `progress/gates/G5.md` with one table row per criterion (command, exit code, PASS/FAIL).
   Then `python scripts/agentkit.py done A-W5-99` and commit.
7. If any criterion fails: do NOT mark it PASS. Run
   `python scripts/agentkit.py blocked A-W5-99 "G5 failed: <list>"` and tell the human which owner
   (A decode, B streams, C congestion, D handshake/auth, E harness) has to fix what.

---

## A-W6-01 - qlog completeness
_Finished: 2026-12-15 09:29:29_

**Files**
- `src/quiclite/core/connection.py`: added `_loss_reason(pn)` and made `_route_lost` take
  the current time and qlog `packet_lost {"pn", "reason"}` for every lost packet; the two
  callers (`_handle_frame` on an ACK, `handle_timeout` on the loss timer) now pass `now`.
  The reason is decided with the same rule the loss detector uses: three or more newer
  packets acked means `packet_threshold`, otherwise `time_threshold`.
- `tests/unit/test_connection_qlog.py`: new test file, 2 tests (see section 3).

**What to do**
1. Read the table you must satisfy.
   `sed -n '/## qlog/,/## Contract-lock/p' docs/spec/02-contracts.md`
   You see eight rows: `packet_sent`, `packet_received`, `packet_lost`, `metrics`,
   `stream_data`, `key_installed`, `auth_failure`, `connection_closed`, each with its
   `data` keys. Every line is one JSON object `{"t": ..., "name": ..., "data": {...}}`.

2. Find where events are written.
   `grep -n "_qlog(" src/quiclite/core/connection.py`
   `_qlog` is the only writer (it forwards to `self.qlog`). You will see a call for every
   row except `packet_lost` - that is the gap.

3. Find where losses enter the Connection.
   `grep -n "_route_lost" src/quiclite/core/connection.py`
   Two call sites: `_handle_frame` (an ACK declared packets lost: `AckResult.lost`) and
   `handle_timeout` (the loss timer fired). Both must be logged, so log inside
   `_route_lost`, not at the call sites.

4. Add the reason helper and the log line (this is the edit that was made).
   - `_loss_reason(pn)` returns `"packet_threshold"` when
     `self.recovery.largest_acked - pn >= K_PACKET_THRESHOLD` (3), else `"time_threshold"`.
     It is the same condition `Recovery.detect_lost` uses, so the qlog matches the code.
   - `_route_lost(lost, now=None)` uses `when = self.now if now is None else now` (the
     default keeps the old one-argument call in `tests/unit/test_connection_pair.py`
     working) and writes one event per lost packet before telling the streams.
   - Import `K_PACKET_THRESHOLD` from `quiclite.core.recovery.loss`.
   Expected: `python scripts/agentkit.py run -- pytest tests/unit/test_connection_pair.py -q`
   prints `..............` (14 passed) - the old one-argument call still works.

5. Write the test (already in `tests/unit/test_connection_qlog.py`).
   - `_build(seed)` makes two encrypted `Connection`s over two `SimLink`s with `loss=0.05`,
     each Connection writing into its own qlog list (`qlog=client_qlog.append`).
   - `_run_with_loss(seed)` sends 60 000 bytes on one stream, runs the simulator until the
     server saw the FIN, then (a) flips the last byte of one sealed datagram and feeds it to
     the server - only a broken AEAD tag can produce `auth_failure` - and (b) calls
     `client.conn.close(0, "bye")` and delivers the CLOSE packet so both sides log
     `connection_closed`.
   - The test asserts: every line has exactly `{t, name, data}`; the set of names is exactly
     the eight table rows (so a typo or an extra name fails); `data` keys equal the table row
     for that name; and `packet_lost` reasons are a subset of
     `{"packet_threshold", "time_threshold"}`.

6. Run it.
   `python scripts/agentkit.py run -- pytest tests/unit/test_connection_qlog.py -q`
   Expected: `..` and `[exit code 0]`.

7. Run the whole gate before closing the task.
   `python scripts/agentkit.py run -- make check`
   Expected last line: `542 passed in <time>` with exit code 0 (the count grows as the team
   adds tests; the important part is exit code 0 and no failures).

Why this order: the spec table tells you what to log, `grep` shows what is missing, the loss
detector tells you how to name the reason, and the test proves all eight names show up in a
real 5 % loss run instead of only in a unit stub.

All commands in one block (copy-paste, in this order):

````bash
# 1. see the table you must satisfy
sed -n '/## qlog/,/## Contract-lock/p' docs/spec/02-contracts.md

# 2. see which names are already written
grep -n "_qlog(" src/quiclite/core/connection.py

# 3. see where losses enter (the two call sites)
grep -n "_route_lost" src/quiclite/core/connection.py

# 4. after editing connection.py: the old one-argument call must still work
python scripts/agentkit.py run -- pytest tests/unit/test_connection_pair.py -q
# expected: .............. (14 passed), exit code 0

# 5. the new completeness test
python scripts/agentkit.py run -- pytest tests/unit/test_connection_qlog.py -q
# expected: ..  and exit code 0

# 6. the whole gate (lint + types + import check + all tests)
python scripts/agentkit.py run -- make check
# expected: ruff "All checks passed!", mypy "Success", "imports ok", "N passed", exit code 0

# 7. what the lossy run actually logs (optional, prints the counts from section 3)
python -c "
from collections import Counter
from tests.unit.test_connection_qlog import _run_with_loss
cq, sq, _, _ = _run_with_loss(7)
events = cq + sq
print(Counter(e['name'] for e in events))
print(Counter(e['data']['reason'] for e in events if e['name'] == 'packet_lost'))
"
````

---

## A-W6-02 - Remove hotspots found by profiling
_Finished: 2026-12-15 10:34:45_

**Files**
- `src/quiclite/wire/frames.py`: `encoded_size` is now arithmetic per frame type instead of
  `len(encode_frame(frame))`, so measuring a STREAM frame no longer copies its payload; it
  keeps the old `ValueError` checks (negative padding, invalid ACK).
- `src/quiclite/wire/varint.py`: `varint_size` is a range check plus threshold comparisons
  instead of `len(encode_varint(n))`; `decode_varint` fast-paths the 1-byte form.
- `src/quiclite/core/connection.py`: `_emit_packet` builds the datagram as
  `header_bytes + body` instead of calling `encode_packet`, which encoded the header a
  second time; the now unused import was removed.
- `docs/report/profile-notes-A.md`: new file. The baseline top-15 profile, what each of the
  three changes does (with the real code), the whole-transfer before/after, the per-function
  micro-benchmark and the before/after profile, plus the finding that the remaining cost is
  role C's `in_ranges`.
- `progress/journal/A-W6-02.md`: this journal.

**What to do**
1. See the ceiling rules first (the task's `Read:` file).
   `sed -n '1,40p' docs/report/throughput-ceiling.md`
   It gives the machine (AMD Ryzen 7 4800HS, CPython 3.14.10) and the rule that no benchmark
   link may run above 50 % of row (e). The profile below is a virtual-clock simulator run, so
   no link rate is involved; the point is to use the same machine as the report and to write
   real numbers only.

2. Make a profile driver (outside the repository, so nothing extra is committed).
   Put this in `/tmp/prof20.py`:
   ```python
   from tools.sim.scenario import run_transfer
   result = run_transfer(seed=1, streams=1, nbytes=20_000_000, loss=0.0,
                         max_time=900.0, idle_timeout=300.0)
   print("ok", result.ok, "virtual", round(result.elapsed_virtual, 3))
   ```
   The task text says `pytest tests/sim/test_r3_bulk.py -k bulk`; that runs 25 cases
   (4 MB x 4 streams) and takes about 15 minutes under `cProfile`, while this one 20 MB
   single stream exercises the same code path in about 7 minutes.

3. Profile it and read the top 15.
   ```bash
   python -m cProfile -o /tmp/a.prof /tmp/prof20.py
   python -c "import pstats; pstats.Stats('/tmp/a.prof').sort_stats('cumtime').print_stats(15)"
   ```
   Expected on this machine: `134324113 function calls ... in 443.134 seconds`, and
   `recovery/sent_packets.py:21(in_ranges)` on top with about 367 s cumulative. Everything
   above `connection.py` in that list is simulator plumbing (`clock.pop_next`, `link.<lambda>`,
   `scenario.receive_datagram`): the real work is the `in_ranges` line and, just below the
   top 15, `frames.encode_frame` with 69,038 calls for 34,516 sent packets - that 2:1 ratio
   is the bug you are about to remove.

4. Measure the baseline time you will compare against (add `process_time` too, because the
   wall clock on a loaded laptop moves by 10 %).
   ```bash
   python -c "
   import time
   from tools.sim.scenario import run_transfer
   w = time.perf_counter(); p = time.process_time()
   r = run_transfer(seed=1, streams=1, nbytes=20_000_000, loss=0.0, max_time=900.0, idle_timeout=300.0)
   print('ok', r.ok, 'wall', round(time.perf_counter()-w, 2), 'cpu', round(time.process_time()-p, 2))
   "
   ```
   Expected: `ok True ... wall ~60 ... cpu ~60` (this machine: 61.53 s and 61.59 s wall).

5. Change 1 - `encoded_size` without encoding (`src/quiclite/wire/frames.py`).
   Replace `return len(encode_frame(frame))` with the per-type arithmetic shown in
   `docs/report/profile-notes-A.md` (STREAM, CRYPTO, CLOSE, PING, PADDING, ACK; keep the
   `ValueError` for negative padding and `_validate_ack`, and `TypeError` otherwise).
   Then:
   ```bash
   make test    # expected: 542 passed
   ```
   If anything fails, undo this change before touching anything else (rule: one change at a
   time).

6. Change 2 - `varint_size` and `decode_varint` (`src/quiclite/wire/varint.py`).
   `varint_size` becomes `if n < 0 or n >= _MAX_VARINT: raise ValueError(...)`, then
   `1 / 2 / 4 / 8` by threshold. `decode_varint` returns `buf[pos] & 0x3F, pos + 1` when the
   length is 1. Run `make test` again (expected 542 passed).

7. Change 3 - one header encoding per packet (`src/quiclite/core/connection.py`).
   In `_emit_packet`, use `datagram = header_bytes + body` instead of
   `encode_packet(header, body)`, and drop the now unused `encode_packet` import.
   Run `make test` (expected 542 passed) - `tests/unit/wire` and `tests/sim` would catch a
   wrong datagram layout immediately.

8. Measure again, the same way as step 4, and in the same session:
   ```bash
   python -c "import time; from tools.sim.scenario import run_transfer
   w=time.perf_counter(); p=time.process_time()
   r=run_transfer(seed=1, streams=1, nbytes=20_000_000, loss=0.0, max_time=900.0, idle_timeout=300.0)
   print('ok', r.ok, 'wall', round(time.perf_counter()-w,2), 'cpu', round(time.process_time()-p,2))"
   ```
   Expected: the same ~60 s as step 4. **Do not invent a smaller number.** To prove the
   change did something, compare the functions directly (step 9) and the profile (step 10).

9. Micro-benchmark the changed functions (this is where the gain shows):
   `python /tmp/microbench.py` from `progress/journal/A-W6-02.md`'s recorded command -
   expected `encoded_size` ~913 ns -> ~357 ns per call and `varint_size` ~194 ns -> ~103 ns.

10. Re-profile and compare the call counts:
    ```bash
    python -m cProfile -o /tmp/a2.prof /tmp/prof20.py
    python -c "import pstats; pstats.Stats('/tmp/a2.prof').sort_stats('cumtime').print_stats('frames|varint|_budget_left|_emit_packet', 12)"
    ```
    Expected: `encode_frame` **34,519** calls (was 69,038) and `encode_varint` **138,070**
    (was 310,658); total 436.9 s vs 443.1 s.

11. Run the gate before you finish: `make check` -> `ruff` clean, `mypy` clean (22 files),
    `imports ok`, `542 passed`, exit code 0.

Why this order: you must know the real hotspot before optimising (steps 1-3), you must have a
before number before you can claim an after number (step 4), and you must prove each change
separately (steps 5-7) so a failure can be undone without losing the others. Steps 9-10 exist
because the honest whole-run number does not move - the call counts show *why* the change is
still right.

---

## B-W6-01 - Profile streams under load
_Finished: 2026-12-15 10:49:16_

**Files**
- `src/quiclite/core/streams/recv_stream.py`: `read()` now (a) returns `(b"", False)` - or
  `(b"", True)` for the one-shot FIN - immediately when no segment is buffered, and (b) takes
  the single contiguous segment directly instead of building a `chunks` list and joining it;
  the old multi-segment loop is kept unchanged for the out-of-order case.
- `docs/report/profile-notes-B.md`: new file with the baseline top-15 profile, both
  optimisations with the real code, the experiment I reverted (and why), ten before/after
  samples of `bench_streams.py`, and what is left for the next task.
- `progress/journal/B-W6-01.md`: this journal.

**What to do**
1. See the benchmark rules first (the task's `Read:` file).
   `sed -n '1,40p' docs/report/throughput-ceiling.md`
   It gives the machine (AMD Ryzen 7 4800HS, CPython 3.14.10) and the rule that no benchmark
   link may run above 50 % of row (e). This bench is single-process CPU work with no link, so
   no rate applies - but the machine and the honesty rule do.

2. Run the bench by hand to get the baseline.
   ```bash
   for i in 1 2 3 4 5; do python tests/unit/streams/bench_streams.py; done
   ```
   Expected: five lines `seconds: 0.0xx`. On this machine that is 0.029-0.043 s, i.e. about
   30 ms for 20 MB, and the spread already tells you the wall clock is noisy here.

3. Profile it and read the top 15.
   ```bash
   python -m cProfile -o /tmp/b.prof tests/unit/streams/bench_streams.py
   python -c "import pstats; pstats.Stats('/tmp/b.prof').sort_stats('cumtime').print_stats(15)"
   ```
   Expected: `main` about 1.03 s cumulative, then `recv_stream.py:18(on_frame)` 0.33 s,
   `recv_stream.py:36(read)` 0.26 s, `send_stream.py:71(pop)` 0.16 s,
   `recv_stream.py:61(_store)` 0.15 s, each with **19,066** calls (one per frame). Everything
   else in the list (`len`, `random.randbytes`, `importlib`) is not stream code.

4. Add the empty-`read()` fast path in `src/quiclite/core/streams/recv_stream.py` (`read()`):
   before touching `chunks`, return early when `self._segments` is empty - `(b"", True)` the
   first time `read_offset == final_size`, otherwise `(b"", False)`. Keep `_fin_delivered` set
   before returning so the FIN is still delivered exactly once.
   ```bash
   pytest tests/unit/streams -q     # expected: 60 passed
   ```

5. Add the single-segment fast path in the same function: when
   `len(self._segments) == 1 and self._segments[0][0] == self.read_offset`, take
   `self._segments.pop(0)[1]` as `data` and advance `read_offset`; otherwise run the old
   `chunks` loop and `b"".join(chunks)`. Move the shared FIN block after both branches.
   ```bash
   pytest tests/unit/streams -q     # expected: 60 passed
   ```
   The stream tests cover the out-of-order and FIN cases (`test_recv_stream.py`,
   `test_recv_stream_r2.py`, `test_manager_recv.py`), so a wrong refactor fails here.

6. Measure the changed paths on their own (this is where a 30 ms bench cannot show much).
   Empty `read()`, 200,000 calls: before ~0.0300-0.0421 s, after ~0.0168-0.0199 s.
   One-segment `read()`, 200,000 calls: before 0.0992 s, after 0.0701 s
   (the script is `/tmp/micro_recv.py` in the journal entry of this task).

7. Measure the bench again, old against new in the same process and the same session:
   run `bench_streams.main()` ten times in one driver with `PYTHONPATH=/tmp/baseB/src:.`
   (old code from `HEAD`) and with `PYTHONPATH=:.` (new code).
   Expected medians: **0.030008 s before, 0.028905 s after**; best 0.028215 s -> 0.027464 s.
   Do not invent a smaller number - a 30 ms job on a loaded laptop moves by 10-40 %.

8. Run the gate: `make check` -> ruff clean, mypy clean (22 files), `imports ok`,
   `542 passed`, exit code 0.

Why this order: the profile must come before the change (step 3 names the exact function and
the 19,066 call count), each change must be proven by the module's own tests first (steps 4-5),
and the before/after must be measured with the same script in both configurations (step 7) -
otherwise the number says nothing. Step 6 exists because the whole bench is 30 ms, so
per-call numbers are the only way to see what the change really saved.

---

## C-W6-01 - Sawtooth evidence (C3)
_Finished: 2026-12-15 11:15:27_

**Files**
- `docs/report/congestion-evidence.md`: new. Where the data comes from (commit, netem
  settings), 10 sample rows, the sawtooth verdict with peak/trough/reduction numbers, the
  proof that every reduction lands on the C4 clamp, the goodput table against the 70 % target
  and against TCP, and what the follow-up ADR/task must decide.
- `progress/journal/C-W6-01.md`: this journal.

**What to do**
1. Read the spec row you are proving, so you know the target.
   `sed -n '/| C3 /p;/| C4 /p' docs/spec/04-test-catalog.md`
   Expected: C3 wants "Sawtooth visible; goodput at least 70 % of link rate", C4 wants
   `bytes_in_flight <= cwnd + 1 packet`.

2. Read the run's own description, so you know the link you are analysing.
   ```bash
   cat bench/results/first_run/summary.json
   cat bench/results/first_run/netem_setup.txt
   ```
   Expected: `rate_mbit: 20`, `rtt_ms: 50`, `loss_percent: 1`, `goodput_mbps: 13.01`,
   `commit: 8ef73be...`, and the `tc` line `netem delay 25.000ms loss 1% rate 20mbit limit 100`.

3. Print 10 sample rows of the trace (the task's step 1). Save this as `/tmp/c3_extract.py`:
   ```python
   import json
   from pathlib import Path
   events = [json.loads(l) for l in Path("bench/results/first_run/quic.qlog").read_text().splitlines() if l.strip()]
   rows = [(e["t"], e["data"]["cwnd"], e["data"]["ssthresh"], e["data"]["bytes_in_flight"])
           for e in events if e["name"] == "metrics"]
   t0 = rows[0][0]
   print(f"{len(rows)} metrics events, {rows[-1][0]-t0:.3f} s of transfer")
   for k in range(10):
       t, cwnd, ssthresh, flight = rows[k * (len(rows) - 1) // 9]
       print(f"{t-t0:7.3f} {cwnd:7d} {ssthresh:9.1f} {flight:9d}")
   ```
   `python scripts/agentkit.py run -- python /tmp/c3_extract.py`
   Expected first line: `7236 metrics events, 2.602 s of transfer`, then rows starting
   `0.000 13200 inf 1200` and ending `2.602 69867 36475.0 0`.

4. Count the sawtooth (step 2's numbers):
   ```bash
   python -c "
   import json; from pathlib import Path
   ev=[json.loads(l) for l in Path('bench/results/first_run/quic.qlog').read_text().splitlines() if l.strip()]
   rows=[(e['t'],e['data']['cwnd']) for e in ev if e['name']=='metrics']
   drops=[(rows[i-1][1]-rows[i][1]) for i in range(1,len(rows)) if rows[i][1]<rows[i-1][1]]
   print('peak', max(r[1] for r in rows), 'final', rows[-1][1], 'reductions', len(drops),
         'mean drop', round(sum(drops)/len(drops),1))
   "
   ```
   Expected: `peak 118800 final 69867 reductions 19 mean drop 4187.1`.

5. Find out *why* the drops are tiny - check whether they land on the C4 clamp:
   ```bash
   python -c "
   import json; from pathlib import Path
   ev=[json.loads(l) for l in Path('bench/results/first_run/quic.qlog').read_text().splitlines() if l.strip()]
   rows=[(e['t'],e['data']['cwnd'],e['data']['bytes_in_flight']) for e in ev if e['name']=='metrics']
   d=[i for i in range(1,len(rows)) if rows[i][1]<rows[i-1][1]]
   print('drops on cwnd == in_flight-1200:', sum(1 for i in d if rows[i][2]-1200>0 and rows[i][1]==rows[i][2]-1200), 'of', len(d))
   "
   ```
   Expected: `drops on cwnd == in_flight-1200: 19 of 19`, which points at
   `cwnd = max(cwnd, bytes_in_flight - K_MAX_DATAGRAM)` in
   `src/quiclite/core/recovery/loss.py`.

6. Get the goodput percentages from `summary.json` (do not recompute them by hand):
   `python -c "import json;s=json.load(open('bench/results/first_run/summary.json'));print(s['quic']['goodput_mbps'], s['tcp']['goodput_mbps'], s['scenario']['rate_mbit'])"`
   Expected: `13.01 17.287 20` -> 65.0 % for QUIC-lite against a 70 % target.

7. Write `docs/report/congestion-evidence.md` with: the source and settings, the 10 sample
   rows, the verdict "no sawtooth" with peak/trough/reductions, the clamp evidence, the
   goodput table, and the reason no code was changed (the fix is outside `Files:` and needs an
   ADR because it conflicts with spec row C4).

8. Run the task's own gate and the repository gate:
   ```bash
   python scripts/agentkit.py run -- test -s docs/report/congestion-evidence.md   # exit 0
   python scripts/agentkit.py run -- make check                                   # 542 passed
   ```

Why this order: the spec row tells you what counts as success (step 1), the run's metadata
tells you which link the numbers belong to (step 2), the samples make the shape visible
(step 3), the counts turn the shape into numbers (step 4), and only then is it worth asking
why - which is where the clamp shows up (step 5). Writing the document before step 5 would
have produced "19 reductions, looks like a sawtooth", which is the opposite of the truth.

---

## E-W6-01 - Scenario files for H1 to H5
_Finished: 2026-12-15 11:47:21_

**Files**
- `bench/scenarios/h1.json`: the single-drop demo - 8 streams, 16384-byte message every 10 ms,
  500 messages (5 s), RTT 50 ms, `drop_at_s` 2.0 on `drop_stream` 0, transports
  `quiclite` + `tcp_single`.
- `bench/scenarios/h2.json`: latency matrix - loss 0/0.5/1/2/5 %, RTT 20/50/100 ms, 1/4/8/16
  streams, 200 messages per stream, **30 runs per cell**, against `tcp_single`.
- `bench/scenarios/h3.json`: the same matrix against `tcp_parallel` (8 TLS connections), also
  **30 runs per cell**.
- `bench/scenarios/h4.json`: time to first byte - RTT 100 ms, one stream, one 1024-byte message.
- `bench/scenarios/h5.json`: bulk goodput - `bytes` 50,000,000, loss 0/1/2 %, RTT 50 ms,
  `tcp_congestion` `["reno", "cubic"]`.
- `tests/sim/test_scenarios_valid.py`: new, 15 tests.
- `progress/journal/E-W6-01.md`: this journal.

**What to do**
1. Read what the scenarios must contain.
   `sed -n '/| H1 /,/| H6 /p' docs/spec/04-test-catalog.md`
   `sed -n '/Rules for credible numbers/,/Presentation exhibits/p' docs/spec/00-original-plan.md`
   Expected: the five rows (H1 single drop, H2/H3 matrix with "30 runs per cell", H4 TTFB at
   100 ms, H5 50 MB at 0/1/2 % loss with reno and cubic) and the rules: link <= 20 Mbit/s,
   fixed seeds, 30 runs per cell, discard a warm-up.

2. Write the five files, one JSON object each, with the keys the task lists. Start from H1 and
   copy the shape:
   ```bash
   cat bench/scenarios/h1.json
   ```
   Expected keys: `id`, `description`, `transports`, `loss_percent`, `rtt_ms`, `streams`,
   `messages_per_stream`, `message_bytes`, `interval_ms`, `runs_per_cell`, `link_mbit`,
   `seed_base`, plus `drop_at_s`/`drop_stream` in H1 and `bytes`/`tcp_congestion` in H5.
   Copy the catalog numbers exactly: H1 `streams [8]`, `message_bytes 16384`,
   `interval_ms 10`, `messages_per_stream 500`, `rtt_ms [50]`, drop at `2.0` on stream `0`;
   H2/H3 `loss_percent [0, 0.5, 1, 2, 5]`, `rtt_ms [20, 50, 100]`, `streams [1, 4, 8, 16]`,
   `messages_per_stream 200`, `runs_per_cell 30`; H4 `rtt_ms [100]`; H5 `bytes 50000000`,
   `loss_percent [0, 1, 2]`, `tcp_congestion ["reno", "cubic"]`.
   For every number the catalog does not give (message size for H2/H3, interval for H2/H3,
   RTT for H5, run counts for H1/H4/H5) add it to the file's `assumptions` string instead of
   leaving it unexplained.

3. Check the JSON is valid before writing the test:
   ```bash
   for f in bench/scenarios/h*.json; do python -c "import json,sys; json.load(open('$f')); print('$f ok')"; done
   ```
   Expected: five lines `bench/scenarios/hN.json ok`.

4. Write `tests/sim/test_scenarios_valid.py` with the checks from step 2 of the task: the files
   parse, they have the keys above, and `runs_per_cell` is 30 for H2 and H3. Add the value
   cross-checks (catalog numbers, H1 drop inside the run, H5 `bytes == messages * message_bytes`)
   so a typo in a number fails the test too, not only a missing key.

5. Run it:
   `python scripts/agentkit.py run -- pytest tests/sim/test_scenarios_valid.py -q`
   Expected: `...............` and 15 passed, exit code 0.
   If a check fails, fix the JSON or the assertion - never delete the check. (My own first run
   failed here: `drop_stream` is an id, `streams` is a list of counts; the fix is
   `0 <= drop_stream < streams[0]`.)

6. Run the whole gate:
   `python scripts/agentkit.py run -- make check`
   Expected: ruff `All checks passed!`, mypy `Success: no issues found in 22 source files`,
   `imports ok`, `557 passed`, exit code 0.

Why this order: the catalog has to be read first because every number must come from it (step 1),
the files come before the test so the test has something to check (steps 2-3), the test turns the
task's "parse + keys + 30 runs" requirement into something a machine verifies on every commit
(step 4), and the full gate catches lint and type regressions in the rest of the repository.

---

## E-W6-02 - Benchmark runner (human steps inside)
_Finished: 2026-12-15 12:12:40_

**Files**
- `bench/stats.py`: new. `percentiles(values, qs)` (linear interpolation like numpy),
  `median_iqr(values)` -> `(median, p25, p75)`, `discard_warmup(runs)` (drops the first run,
  refuses a cell with only one run).
- `bench/drop_hook.py`: new. `DropHook(drop_at_s, drop_stream)`: a qlog sink that remembers
  `pn -> stream_ids` from `packet_sent` and a `tools.sim` link filter that drops the first
  datagram at/after `drop_at_s` whose (unencrypted) packet number carried `drop_stream` data.
- `bench/run.py`: new. CLI `--scenario/--all/--out/--sim/--runs`; sim mode on a rate-limited
  `SimLink`, real mode through the qa/qb netem namespaces with `taskset` pinning and one child
  process per side; per-run JSONL logs, `meta.json`, per-cell median/p25/p75/p50/p95/p99 and
  per-stream p50/p99.
- `tests/sim/test_bench_stats.py`: new, 9 tests for the stats helpers.
- `progress/journal/E-W6-02.md`: this journal.

**What to do**
1. Read what the runner must produce.
   `sed -n '1,40p' docs/spec/00-original-plan.md` (the "Rules for credible numbers" block) and
   `cat bench/scenarios/h1.json`
   Expected: link <= 20 Mbit/s, fixed seeds, 30 runs per cell, discard a warm-up, report median
   and p25..p75; the scenario lists transports/loss/RTT/streams plus the H1 drop.

2. Write `bench/stats.py` and test it with hand-made numbers first:
   ```bash
   python scripts/agentkit.py run -- pytest tests/sim/test_bench_stats.py
   ```
   Expected: `9 passed`. If a number disagrees, work it out on paper - for 1..10 the p50 is
   (5+6)/2 = 5.5, and the position of p95 is 9*0.95 = 8.55 between 9 and 10, so 9.55.

3. Write `bench/drop_hook.py`. The point to remember: payloads are sealed, so the datagram does
   not say which stream it belongs to - but the sender's own qlog does. `on_qlog` stores
   `pn -> stream_ids` from `packet_sent`; `filter(datagram, now)` decodes only the header
   (`decode_packet`), looks the pn up, and returns `None` (drop) the first time a packet at or
   after `drop_at_s` carried `drop_stream`.

4. Write `bench/run.py` with the pieces in this order: `cells_of()` (the product), `_sim_run()`
   (rate-limited `SimLink`, scheduled writes at `interval_ms`, latency = write time -> in-order
   delivery time), `_real_run()` (netem namespaces + `taskset` + one child per side),
   `_summarise()` (median/p25/p75/p50/p95/p99) and `run_scenario()` (JSONL + `meta.json`).

5. Dry-run one scenario without root:
   ```bash
   python scripts/agentkit.py run -- python bench/run.py --scenario h1 --sim --out /tmp/h1_sim
   ```
   Expected: `H1-quiclite-l0-rtt50-s8: 4000 messages`, the `tcp_single` cell listed as skipped,
   and `H1: 2 cells -> /tmp/h1_sim/h1`, exit code 0.

6. Check the drop really happened:
   `python -c "import json;m=json.load(open('/tmp/h1_sim/h1/meta.json'));print([c.get('drop') for c in m['cells']])"`
   Expected: `[{'drop_at_s': 2.0, 'drop_stream': 0, 'dropped_pn': <number>, 'dropped_at_s': 2.0}, None]`
   and, in `runs/H1-quiclite-l0-rtt50-s8-run00.jsonl`, one stream-0 message with a latency much
   larger than the p50 (it waited for the retransmit).

7. Confirm the real path refuses to run without root (it must not pretend):
   `python bench/run.py --scenario h1 --out /tmp/h1_real` -> exit code 1 and the message
   "real runs need root (netem namespaces) ...".

8. Run the whole gate: `python scripts/agentkit.py run -- make check` -> ruff, mypy, imports ok,
   `566 passed`, exit code 0.

9. Ask the human to do the root runs (see the human steps above), then commit the `meta.json`
   files they produce. Without them the report has no H1-H5 numbers.

Why this order: the statistics come first because every later number is quoted through them and
they are cheap to test by hand; the drop hook next because H1 is meaningless without a provable
drop; the runner only last, and always through `--sim` first - a runner that only works with root
cannot be tested at all by a student.

---

## E-W6-03 - Plots
_Finished: 2026-12-15 13:24:25_

**Files**
- bench/plot.py: replaced the `NotImplementedError` stub with the four plots (`plot_h1_timeline`, `plot_h2_p99`, `plot_h4_ttfb`, `plot_c3_cwnd`), the log readers (`read_json`, `read_jsonl`, `scenario_dir`, `run_logs`, `cells_of`), the CLI (`--results`, `--out`, `--scenarios`, `--only`, `--rtt`) and `make_plots`. matplotlib is imported lazily with `Agg`, so `--help` works on a machine without it.

**What to do**
A student with no AI can redo this in about 3 minutes, because the simulator needs no root.

1. Make some logs (dry run, no root needed):
   ```
   python bench/run.py --scenario h1 --sim --out /tmp/plots_sim
   python bench/run.py --scenario h4 --sim --out /tmp/plots_sim
   python bench/run.py --scenario h2 --sim --out /tmp/plots_sim
   ```
   Expected: the last line of each run is `<ID>: <n> cells -> /tmp/plots_sim/<h*>`, for example
   `H1: 2 cells -> /tmp/plots_sim/h1`. Each run takes 10 to 20 s.
   Why: the plots may only use log files, so first there must be logs.

2. Check the command line:
   ```
   python bench/plot.py --help
   ```
   Expected: usage text listing `--results`, `--out`, `--scenarios`, `--only`, `--rtt`, ending with
   `Every plot is built from the logged runs, never from typed-in numbers.` Exit code 0.

3. Draw the plots:
   ```
   python bench/plot.py --results /tmp/plots_sim --out /tmp/plots_sim/plots
   ```
   Expected:
   ```
   wrote /tmp/plots_sim/plots/h1_timeline.png
   wrote /tmp/plots_sim/plots/h2_p99.png
   wrote /tmp/plots_sim/plots/h4_ttfb.png
   skipped c3_cwnd: no matching logs under /tmp/plots_sim
   ```
   The `skipped` line is correct: the simulator keeps its qlog in memory, so there is no
   `.qlog` file to read.

4. Draw the cwnd plot from the real qlog that is already committed:
   ```
   python bench/plot.py --results bench/results --out /tmp/plots_repo
   ```
   Expected: `wrote /tmp/plots_repo/c3_cwnd.png` and three `skipped ...` lines for the H plots
   (the real H1/H2/H4 message logs have not been produced yet).

5. Look at the pictures: `h1_timeline.png` has one panel per transport, a point per delivered
   message (x = send time + latency, y = stream id) and a dashed vertical line where the packet
   was dropped; in QUIC-lite only stream 0 has a gap there. `h2_p99.png` has one line per
   transport, `h4_ttfb.png` one bar per transport with p25-p75 error bars, `c3_cwnd.png` the
   `cwnd`, `ssthresh` and `bytes_in_flight` curves of the sender.

6. When the real runs exist (a human with root runs `sudo python bench/run.py --scenario h1
   --out bench/results/h1` and so on), `python bench/plot.py` with no arguments reads
   `bench/results` and writes the PNGs next to it - that is what gate G6 checks.

Why it is built this way: `scenario_dir()` finds a result folder through its `meta.json`, so the
same script works whether `--results` points at `bench/results`, at `bench/results/h1` or at a
`/tmp` dry run. Every reader is tolerant: a missing log means a skipped plot and a printed
message, never a traceback.

---

## E-W6-04 - make bench regenerates everything
_Finished: 2026-12-15 13:40:07_

**Files**
- Makefile: `bench` now runs `python bench/run.py --all --out bench/results` and then `python bench/plot.py --results bench/results`; new `bench-sim` target runs H1-H4 with `--sim` into `/tmp/quiclite-bench-sim` and then plots them; `.PHONY` lists it. Nothing else in the Makefile was touched.
- bench/README.md: new. What the folder holds, the one-minute dry run, the hours-long real run with sudo, where everything is written, the plot-only commands (`--only`, `--rtt`, `--results`, `--out`), single-scenario and `--loopback` debugging, and what each of the four plots should show.

**What to do**
No root and about one minute are enough to see the whole pipeline work.

1. Run the dry check:
   ```
   make bench-sim
   ```
   Expected: four scenario blocks (`H1: 2 cells -> /tmp/quiclite-bench-sim/h1`, then h2, h3,
   h4), then
   ```
   wrote /tmp/quiclite-bench-sim/plots/h1_timeline.png
   wrote /tmp/quiclite-bench-sim/plots/h2_p99.png
   wrote /tmp/quiclite-bench-sim/plots/h4_ttfb.png
   skipped c3_cwnd: no matching logs under /tmp/quiclite-bench-sim
   ```
   and exit code 0. It takes about 55 s on the laptop this was written on.
   Why `/tmp`: a dry run must never be confused with a real measurement.

2. Look at what it wrote: `ls /tmp/quiclite-bench-sim` shows `h1 h2 h3 h4 plots`, and every
   `h*/` folder has `meta.json`, `runs/*.jsonl` and `cells/*.json`.
   Why: the plots are only allowed to read these files, so seeing them is the proof.

3. Redraw one plot only, from the same logs (about two seconds):
   ```
   python bench/plot.py --results /tmp/quiclite-bench-sim --out /tmp/quiclite-bench-sim/plots --only h4_ttfb
   ```
   Expected: a single `wrote ... h4_ttfb.png` line. Nothing is re-measured.

4. Draw the sawtooth from the committed qlog (the dry run has none):
   ```
   python bench/plot.py --results bench/results --out /tmp/plots
   ```
   Expected: three `skipped ...` lines for the H plots and `wrote /tmp/plots/c3_cwnd.png`.

5. The real thing, when you have root and a free night:
   ```
   sudo make bench
   ```
   That is `sudo python bench/run.py --all --out bench/results` followed by
   `python bench/plot.py --results bench/results`. Budget about five hours (the scenario files
   ask for 30 runs per cell), then check `bench/results/h1/meta.json` in the morning: it holds
   the kernel, the Python version, the git commit, the exact `tc` commands and the per-cell
   p50/p95/p99. The four PNGs land in `bench/results/`, which is what gate G6 checks.

6. Without root, `make bench` stops immediately with `real runs need root (netem namespaces)`.
   That message is the feature: it is impossible to mistake a dry run for a measurement.

Why it is built this way: `bench` and `bench-sim` differ only in `--sim` and the output folder,
so a bug in the plotting stage shows up in the one-minute check and never needs a full night to
find. The README repeats every command, so a student with no AI can redo all of it by hand.

---

## E-W6-05 - E5 man-in-the-middle demonstration
_Finished: 2026-12-15 13:49:39_

**Files**
- tools/apps/mitm_demo.py: new. `run_mitm(seed, marker, max_time)` builds four simulator endpoints (real client, proxy-as-server, proxy-as-client, real server) on one `Scheduler` with four `SimLink`s, runs a small four-endpoint pump (the simulator `Simulation` drives exactly two), relays the plaintext across, and returns a `MitmResult` with the transcript, what the attacker saw, what each end received and the key fingerprints. `main()` prints the transcript (`--seed`, `--marker`, `--max-time`, `--quiet`).
- tests/sim/test_e5_mitm.py: new. Three passing tests (attack succeeds for seeds 1/42/7, same seed replays the same attack, the transcript reports the attack) and one `pytest.mark.skip("pinning not implemented")` test for the pinned client.

**What to do**
No root, no network, about ten seconds.

1. Run the attack and read the transcript:
   ```
   python tools/apps/mitm_demo.py
   ```
   Expected (numbers are fingerprints, so they may differ on another Python/cryptography
   version, but the shape is always this):
   ```
   E5 man in the middle, simulator, seed 42, ... virtual seconds
   1. the client sends a ClientHello with public key ...
   2. the proxy keeps that handshake for itself and starts its own with the server,
      so the server is given public key ... instead
   3. the client finishes a handshake: its send key is ...
      the server finishes another one: its receive key is ...
      -> two different sessions, an attacker in the middle
   ...
   5. the attacker reads them in plaintext: SECRET-MARKER-do-not-leak
   ...
   verdict: UNPINNED handshake -> the attack succeeds; ...
      completed=True
   ```
   Exit code 0 means the attack worked. Why: there is no signature in the handshake, so the
   client cannot check who sent the ServerHello and the server cannot check the ClientHello.

2. Run it twice with the same seed and compare: the fingerprints are identical, so a failing
   run can always be reproduced from its seed.
   ```
   python tools/apps/mitm_demo.py --seed 7 --quiet     # prints: attack succeeded
   ```

3. Run the tests that guard it:
   ```
   python scripts/agentkit.py run -- pytest tests/sim/test_e5_mitm.py -v
   ```
   Expected: `5 passed, 1 skipped`, the skipped one being
   `test_e5_pinned_client_rejects_the_mitm` with reason `pinning not implemented`.

4. Read `tools/apps/mitm_demo.py` from the top: it says in plain words why the proxy has to
   terminate both handshakes (the sealed ServerHello) and what would stop the attack (a pinned
   Ed25519 key, task D-W6-01).

Why it is built this way: the attack is four endpoints on one virtual clock, so it needs its own
small pump instead of `tools/sim/runner.Simulation` (which drives exactly two). The demo is a
library (`run_mitm`) plus a `main()`, so the test and the presentation use exactly the same code
path - if the transcript is wrong, the test fails too.

---

## D-W6-01 - Stretch: Ed25519 server key pinning (E5)
_Finished: 2026-12-15 14:28:09_

**Files**
- docs/adr/0007-ed25519-pinning.md: new (created by `agentkit.py adr`, then filled). Records the signed-ServerHello wire format from spec 01 section 9, the new `Handshake.__init__` keyword arguments, the backwards-compatible rules for unpinned clients, the deliberate scope limit (no `io.api` change), and the consequences per role.
- src/quiclite/core/crypto/handshake.py: Ed25519 support. `Handshake.__init__` is untouched (frozen contract); new private state plus `enable_signing(key)` / `enable_pinning(pub)`, the signed ServerHello `0x03 || server_pub (32) || sig (64)` over `client_pub || server_pub`, `_check_pinned` (missing/foreign/tampered signature -> `ProtocolError`, no keys set), and the two module-level factories `signing_server(rng, key)` / `pinned_client(rng, pub)`.
- tests/unit/crypto/test_handshake_pinning.py: new, 16 tests - signed-hello format and signature verification, pinned happy path, MITM rejections (bare hello, attacker-signed hello, another real server, tampered signature), malformed hellos, repeat-repair, the unpinned client's documented acceptance of the attack, factory argument validation, and a guard that the frozen `__init__` signature is still `[is_client, rng]`.

**What to do**
1. Read what the spec already reserves (this is what the ADR is based on):
   ```
   grep -n "Optional stretch" docs/spec/01-wire-format.md
   ```
   Expected: `(Optional stretch, needs an ADR) signed ServerHello: 0x03 || server_pub (32) || ed25519_signature (64)` over `client_pub || server_pub`.
   Why: the wire format is already agreed, so the ADR only has to settle the code side.

2. Read the decision:
   ```
   cat docs/adr/0007-ed25519-pinning.md
   ```
   Expected: status `accepted`, then Context / Decision / Consequences / How to check, and an
   "Open issue" section recording that option B (factories, no frozen signature change) was chosen.
   Why: nothing in `handshake.py` may change until a human writes `accepted` there.

3. Check that creating an ADR is a helper command, never a hand-written file:
   ```
   python scripts/agentkit.py adr "some title"    # creates docs/adr/000N-<slug>.md
   ```
   Expected: `Created docs/adr/000N-...md. Fill in every section.` The number is the next free one;
   that is why this task produced 0007 and not the 0003 written in the task text.

4. See it work, after the ADR is accepted:
   ```
   python scripts/agentkit.py run -- pytest tests/unit/crypto/test_handshake_pinning.py -v
   python scripts/agentkit.py run -- make check
   python tools/apps/mitm_demo.py            # still attackable: the default has no pin
   ```
   Expected: `16 passed`; `587 passed, 1 skipped`; and the demo still reads the marker.
   Why: pinning is opt-in, so it must not change the default behaviour or the demo.

5. Watch the pin reject an attacker by hand (four lines of Python, no files needed):
   ```
   python - <<'PY'
   import random
   from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
   from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
   from quiclite.core.crypto.handshake import pinned_client, signing_server
   from quiclite.wire.errors import ProtocolError
   key = Ed25519PrivateKey.from_private_bytes(b"\x01" * 32)
   pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
   attacker_key = Ed25519PrivateKey.from_private_bytes(b"\x02" * 32)
   client = pinned_client(random.Random(1), pub)
   attacker = signing_server(random.Random(2), attacker_key)
   client.start()
   try:
       client.on_crypto(attacker.on_crypto(client.start()[0])[0])
       print("NOT PROTECTED")
   except ProtocolError:
       print("protected: " + str(client.keys is None))
   PY
   ```
   Expected: `protected: True` for a pinned client; change `pinned_client(...)` to
   `Handshake(True, random.Random(1))` and it prints `NOT PROTECTED` instead. That one word is the
   whole point of experiment E5.

---

## E-W7-01 - Demo UI (8 progress bars per transport)
_Finished: 2026-12-15 19:40:00_

**Files**
- tools/apps/demo.py: the demo (Rich terminal UI with `--tui`; since commit ec6bf6a the default is the Web GUI from tools/gui/). NOTE: this file reached `main` through commits ec6bf6a, 7d08025 and a661a3d, which were made outside the task flow (no `e/E-W7-01` branch, no `E-W7-01:` commit). This closing session changed no code.
- progress/journal/E-W7-01.md: this journal (closing session).
- progress/status.json: written by the helper script.

**What to do**
1. Set up the environment and install the optional `rich` extra. Why: only the terminal UI needs `rich`; the Web GUI uses the standard library only.
   ```
   python -m venv .venv && source .venv/bin/activate
   python -m pip install -e '.[dev,demo]'
   ```
   Expected: pip finishes without errors.
2. Read the help. Why: it documents every option and the keys.
   ```
   python tools/apps/demo.py --help
   ```
   Expected: exit code 0 and a last paragraph that starts with `Keys (terminal UI): d = inject one drop`.
3. Rehearse the terminal UI for 10 seconds without root. Why: `--sim` runs QUIC-lite inside the simulator (tools/sim) and TCP on loopback, so no netem is needed.
   ```
   timeout 10 python tools/apps/demo.py --tui --sim; echo "exit=$?"
   ```
   Expected: two panels with 8 bars each (in a real terminal) or one stream table per second (when the output is piped), then `exit=124` because `timeout` stopped it. Run it in a real terminal and press `d`: the QUIC-lite panel reports one dropped packet.
4. Try the default Web GUI. Why: this is what the team presents now.
   ```
   python tools/apps/demo.py --sim
   ```
   Expected: `QUIC-lite Demo GUI running at http://127.0.0.1:8765/`; open it in a browser; press Ctrl-C to stop.
Key idea of the code (tools/apps/demo.py): `QuicPanel` drives a real QUIC-lite `Connection` pair through the virtual-clock simulator and arms `bench.drop_hook.DropHook` when you press `d`. `TcpPanel` runs the real TLS baseline from tools/tcp_baseline/single_mux.py on loopback. `Counters` counts delivered messages per stream, and `render`/`_bars` turn the counts into 8 progress bars per side. `Keys` reads single key presses with termios cbreak mode when stdin is a terminal.

---

## A-W7-80 - Debug and tech-debt audit
_Finished: 2026-12-15 20:06:33_

**Files**
- progress/audit/INDEX.md: audit summary, probe baseline table, severity-ranked table of all 12 findings, verified-clean list, and process/traceability debt section.
- progress/audit/AUD-01.md: S1 — `bench/run.py` QUIC-lite 8x–16x send-rate mismatch vs TCP and H1 plot drop-line misalignment.
- progress/audit/AUD-02.md: S1 — `bench/run.py` real-mode H4 (TTFB) omits handshake for both QUIC-lite and TCP+TLS 1.3.
- progress/audit/AUD-03.md: S1 — `bench/run.py` H1 TCP `iptables` rule drops SYN (packet 0) and 2% of packets continuously.
- progress/audit/AUD-04.md: S1 — `bench/run.py` QUIC-lite child loops busy-spin at 100% CPU after remote close; `single_mux.py` hangs on early server close.
- progress/audit/AUD-05.md: S1 — `tools/apps/demo.py` `--tui` 14x message overcount, missing `Keys.__enter__()` on POSIX, ~23 s SIGTERM shutdown hang.
- progress/audit/AUD-06.md: S1 — `src/quiclite/core/connection.py` permanent blackhole after handshake never idles out (PTO probes reset `_last_activity`).
- progress/audit/AUD-07.md: S2 — `src/quiclite/core/connection.py` server emits 0-RTT `ONE_RTT` `STREAM` data and sealed probes before handshake completion.
- progress/audit/AUD-08.md: S2 — `src/quiclite/core/streams/manager.py` never evicts finished streams, deadlocking sequential streams past `max_concurrent_streams`.
- progress/audit/AUD-09.md: S2 — `src/quiclite/io/api.py` `connect(("localhost", port))` crashes with `ValueError` on hostname resolution.
- progress/audit/AUD-10.md: S3 — `tools/soak.py` retains obsolete ADR-0006 workarounds and `Watched` misses oversized packets after packet 0.
- progress/audit/AUD-11.md: S3 — test-suite blind spots (`test_codec_fuzz_r1.py` missing `@settings`, R4/R5/R7 `encrypt=False`, H5/C3 gaps) and fabricated GUI `MitmEngine` fields.
- progress/audit/AUD-12.md: S4 — post-Week-8 structural debt (`tools/gui/engines.py` 1,879 L, `bench/run.py` 806 L, `tools/gui/server.py` 482 L, private `recovery._largest_sent_pn`).
- progress/journal/A-W7-80.md: this journal.
- progress/status.json, progress/PROGRESS.md, docs/manual/STEPS.md: updated by `agentkit.py`.
- Zero files changed in `src/`, `tools/`, `bench/`, or `tests/`.

**What to do**
1. Confirm the repository starts green before auditing. Why: when tests already pass, hidden bugs must be hunted by reading against the specs and running targeted probes.
   ```
   source .venv/bin/activate
   make check
   ```
   Expected: `ruff`, `mypy`, `imports ok`, and `673 passed`.
2. Run 1,000 fresh soak seeds outside the default `0..999` range. Why: new seeds exercise different loss, reorder, and duplication patterns against C4 and deadlock invariants.
   ```
   python tools/soak.py --start 1000 --seeds 1000
   ```
   Expected: `0 failures out of 1000` (exit code 0).
3. Reproduce any finding by copying the self-contained command from its `## Evidence` section in `progress/audit/AUD-01.md` through `progress/audit/AUD-12.md`. Why: each file quotes the full probe code so you need no extra scripts or AI tools. For example, to verify AUD-06 (permanent blackhole never idles out) or AUD-09 (`connect(("localhost", port))` crash):
   ```
   PYTHONPATH=. python -c '
   import asyncio
   from quiclite.io.api import connect, serve
   async def run():
       srv = await serve(("127.0.0.1", 0))
       try:
           await connect(("localhost", srv.addr[1]))
       except Exception as exc:
           print(type(exc).__name__, exc)
       finally:
           await srv.close()
   asyncio.run(run())
   '
   ```
   Expected: `ValueError Invalid address: must be None or ...`.
4. Read `progress/audit/INDEX.md` from top to bottom. Why: S1 findings (`AUD-01`..`AUD-06`) affect benchmark validity, live demo accuracy, or permanent connection hangs and should be turned into fix tasks (one per session) before running `sudo make bench` or the live demo; S4 (`AUD-12`) waits until after Week 8.
Key idea of this audit: every claim was traced line-by-line against `docs/spec/01..04` and `docs/adr/0001..0011`, then verified by running a minimal reproducer against the real code (and one hypothesis—that SSE shutdown hung `GuiApp.close()`—was disproved by a probe and dropped). No code in `src/`, `tools/`, `bench/`, or `tests/` was edited so each fix stays isolated in its own task.

---
