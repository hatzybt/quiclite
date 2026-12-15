# Environment setup

This page shows how to set up your computer to work on QUIC-lite.
Do the steps in order. Copy each command exactly.

## What you need

- **Operating system:** Linux. The instructions were tested on CachyOS Linux
  (an Arch-based distribution), kernel 7.3.5-2-cachyos, x86_64.
- **Shell:** bash.
- **Python:** version 3.10 or newer. The tested version was Python 3.14.10.
- **make:** the `make` tool must be installed.
- **Internet:** needed once, for the first install of the packages.

## Step by step

Run all commands from the repository root folder (the folder that contains
`Makefile` and `AGENTS.md`).

1. Create the virtual environment.

   ```bash
   python -m venv .venv
   ```

   Expected output: no output. A new folder named `.venv` appears. Git ignores
   this folder, so it is never committed.

   Why: it keeps the project packages out of the system Python. Each project
   gets its own clean set of packages.

2. Activate the virtual environment.

   ```bash
   source .venv/bin/activate
   ```

   Expected output: no output, but your shell prompt now starts with `(.venv)`,
   for example `(.venv) user@computer:~/quiclite$`.

   Why: after this, `python`, `pip` and `make` use the project Python inside
   `.venv`, not the system Python.

3. Check the Python version.

   ```bash
   python --version
   ```

   Expected output:

   ```
   Python 3.14.10
   ```

   Why: this confirms that the virtual environment is active and uses a
   supported Python version (3.10 or newer).

4. Install the packages.

   ```bash
   make setup
   ```

   This runs `python -m pip install -e ".[dev,bench,demo]"`.
   Expected final lines include:

   ```
   Successfully installed ... cryptography-50.0.2 ... pytest-9.2.0 ... hypothesis-6.170.17 ... ruff-0.17.6 ... mypy-2.4.1 ... matplotlib-3.11.2 ... rich-15.0.0 ...
   ```

   Why: this installs QUIC-lite itself in editable mode, plus the tools used
   for development, benchmarks and the demo.

   Note: `make setup` needs the folder `src/` to exist. See
   [Common problems](#common-problems) if it fails with an `egg_base` error.

5. List the installed packages.

   ```bash
   python -m pip list
   ```

   Expected output: a table that includes `cryptography`, `pytest`,
   `pytest-timeout`, `hypothesis`, `ruff`, `mypy`, `matplotlib` and `rich`.
   It also includes `quiclite 0.1.0` as an editable install that points at this
   repository folder.

   Why: this checks that every tool the project needs was really installed.

## Check that everything works

1. Import the main packages.

   ```bash
   python -c "import cryptography, pytest, hypothesis; print('ok')"
   ```

   Expected output:

   ```
   ok
   ```

   Why: this proves that Python can load the installed packages.

2. Run the full check.

   ```bash
   make check
   ```

   It runs four steps, in this order:

   1. `ruff check .` — lint (code style).
   2. `mypy` — type checking, only for `src/quiclite/wire` and
      `src/quiclite/core`.
   3. `python tools/check_imports.py` — checks for forbidden imports.
   4. `pytest` — runs the tests.

   A green (passing) run means all four steps exit with code 0.

   Right after task A-W1-01, `make check` is **expected to fail**. The file
   `tools/check_imports.py`, the `tests/` folder and the `src/quiclite/wire`
   and `src/quiclite/core` modules are created by later tasks. This is normal;
   the checks become green as those tasks are completed.

   Why: running these checks often tells you early when something is broken.

3. Run one part alone if you need to.

   ```bash
   make lint
   make types
   make imports
   make test
   ```

   Why: running a single step makes it easier to find which check failed.

4. Leave the environment when you are done.

   ```bash
   deactivate
   ```

   Expected output: no output, and the `(.venv)` prefix disappears from the
   prompt.

   Why: this returns your shell to the system Python.

## Windows users

Native Windows works for development, tests, the GUI, the terminal demo,
the simulator benchmarks and the soak — everything except the real netem
measurements (Windows has no network namespaces or `tc`, and those tools
refuse with a message saying so). There is no `make`, so run the targets
through `scripts/dev.py`, which is the same code as the Makefile:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python scripts/dev.py setup
python scripts/dev.py check
python scripts/dev.py gui
```

For the real netem benchmarks on a Windows machine, use WSL2 with Ubuntu
(`wsl --install -d Ubuntu`), then run exactly the Linux commands on this
page inside it. The GUI port (8765) is reachable from your Windows browser.

Why: most of the project is pure Python, so it runs anywhere Python 3.10+
does; only emulating a real lossy link for TCP needs the Linux kernel. WSL2
gives you that kernel when you need it, so every command works the same way
as on a normal Linux machine.

## Common problems

**`make setup` fails with `error: error in 'egg_base' option: 'src' does not
exist or is not a directory`.**

This happens on a fresh checkout before task A-W1-02, because the `src/`
folder does not exist yet. Fix it once:

```bash
mkdir -p src
make setup
```

`mkdir -p src` creates the folder (and does nothing if it already exists). Then
`make setup` works. Task A-W1-02 will fill `src/quiclite/` afterwards.

Why: the build tool (setuptools) must see the source folder before it can map
the package to it; it stops with an error when the folder is missing.
