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
