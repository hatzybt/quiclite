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
