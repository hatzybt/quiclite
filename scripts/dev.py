#!/usr/bin/env python3
"""dev.py - the Makefile's targets, as plain Python, so they work on Windows too.

``make`` is not installed on a normal Windows machine, but ``python`` is. Every target in
``Makefile`` that does not need a POSIX shell is available here with the same name::

    python scripts/dev.py check          # lint + types + import rules + tests
    python scripts/dev.py gui            # the Web GUI on http://127.0.0.1:8765

Targets that need Linux (``bench`` and ``soak``'s real-link side) are either replaced by their
simulator form (``bench-sim``) or refused with a message that names the workaround.

Standard library only. Run from anywhere inside the repo.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
BENCH_SIM_SCENARIOS = ("h1", "h2", "h3", "h4")  # h5 is left out: too slow for a quick check


def _run(cmd: list[str], *, env: dict[str, str] | None = None) -> int:
    """Run one command from the repo root and return its exit code."""
    print("+ " + " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, env=env).returncode


def _chain(steps: list[list[str]]) -> int:
    """Run steps in order, stop at the first failure (the Makefile's default behaviour)."""
    for step in steps:
        code = _run(step)
        if code != 0:
            return code
    return 0


def target_setup(_: argparse.Namespace) -> int:
    """Install the package plus the dev, bench and demo extras into the current Python."""
    return _run([PY, "-m", "pip", "install", "-e", ".[dev,bench,demo]"])


def target_lint(_: argparse.Namespace) -> int:
    """ruff check ."""
    return _run([PY, "-m", "ruff", "check", "."])


def target_types(_: argparse.Namespace) -> int:
    """mypy (only wire/ and core/, see pyproject.toml)."""
    return _run([PY, "-m", "mypy"])


def target_imports(_: argparse.Namespace) -> int:
    """tools/check_imports.py - the Sans-I/O rule (no socket, asyncio, time, random, ...)."""
    return _run([PY, "tools/check_imports.py"])


def target_test(_: argparse.Namespace) -> int:
    """pytest over tests/."""
    return _run([PY, "-m", "pytest"])


def target_check(_: argparse.Namespace) -> int:
    """lint + types + imports + test, in that order."""
    return _chain(
        [
            [PY, "scripts/dev.py", "lint"],
            [PY, "scripts/dev.py", "types"],
            [PY, "scripts/dev.py", "imports"],
            [PY, "scripts/dev.py", "test"],
        ]
    )


def target_gui(args: argparse.Namespace) -> int:
    """The Web GUI (same as ``make gui`` / ``python -m tools.gui``)."""
    cmd = [PY, "-m", "tools.gui"]
    if args.no_open:
        cmd.append("--no-open")
    if args.port is not None:
        cmd.extend(["--port", str(args.port)])
    return _run(cmd)


def target_demo(args: argparse.Namespace) -> int:
    """The terminal demo (``--tui`` is the Rich terminal UI instead of the Web GUI)."""
    cmd = [PY, "tools/apps/demo.py", "--sim"] if args.sim else [PY, "tools/apps/demo.py"]
    if args.tui:
        cmd.append("--tui")
    if args.no_open:
        cmd.append("--no-open")
    return _run(cmd)


def target_bench_sim(args: argparse.Namespace) -> int:
    """Simulator benchmarks into the temp directory, then rebuild the plots."""
    out = Path(args.out or Path(tempfile.gettempdir()) / "quiclite-bench-sim")
    scenarios = args.scenarios or BENCH_SIM_SCENARIOS
    for scenario in scenarios:
        code = _run(
            [PY, "bench/run.py", "--scenario", scenario, "--sim", "--out", str(out)]
        )
        if code != 0:
            return code
    return _run(
        [PY, "bench/plot.py", "--results", str(out), "--out", str(out / "plots")]
    )


def target_bench(args: argparse.Namespace) -> int:
    """Real measurements: netem (Linux, root) or WinDivert (Windows, Admin)."""
    if sys.platform == "win32":
        out = Path(args.out) if args.out else ROOT / "bench" / "results-win"
        run_extra = ["--windivert"]
        plot_extra = ["--out", str(out)]
    elif sys.platform == "linux":
        out = Path(args.out) if args.out else ROOT / "bench" / "results"
        run_extra = []
        plot_extra = []
    else:
        print(
            "make bench / python scripts/dev.py bench needs Linux netem namespaces (root) "
            "or Windows WinDivert (Admin).\n"
            "On macOS, run the simulator dry run:\n"
            "    python scripts/dev.py bench-sim",
            file=sys.stderr,
        )
        return 2
    code = _run([PY, "bench/run.py", "--all", *run_extra, "--out", str(out)])
    if code != 0:
        return code
    return _run([PY, "bench/plot.py", "--results", str(out), *plot_extra])


def target_soak(args: argparse.Namespace) -> int:
    """The seeded simulator soak (pure Python, every platform)."""
    return _run([PY, "tools/soak.py", "--seeds", str(args.seeds)])


def build_parser() -> argparse.ArgumentParser:
    """One subcommand per Makefile target, with `make`'s own defaults."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="target", required=True)

    sub.add_parser("setup", help="pip install -e '.[dev,bench,demo]'")
    sub.add_parser("lint", help="ruff check .")
    sub.add_parser("types", help="mypy")
    sub.add_parser("imports", help="tools/check_imports.py (Sans-I/O rule)")
    sub.add_parser("test", help="pytest")
    sub.add_parser("check", help="lint + types + imports + test")

    gui = sub.add_parser("gui", help="the Web GUI (python -m tools.gui)")
    gui.add_argument("--no-open", action="store_true", help="do not open a browser")
    gui.add_argument("--port", type=int, default=None, help="bind port (default 8765)")

    demo = sub.add_parser("demo", help="the presentation demo")
    demo.add_argument("--sim", action="store_true", help="rehearsal mode (no root)")
    demo.add_argument("--tui", action="store_true", help="Rich terminal UI instead of the Web GUI")
    demo.add_argument("--no-open", action="store_true", help="do not open a browser")

    bench_sim = sub.add_parser("bench-sim", help="simulator benchmarks + plots (no root)")
    bench_sim.add_argument("--out", default=None, help="output directory (default: temp dir)")
    bench_sim.add_argument(
        "--scenarios", nargs="+", default=None, help="scenario ids (default: h1 h2 h3 h4)"
    )

    sub.add_parser(
        "bench", help="real benchmarks (Linux netem / Windows WinDivert)"
    ).add_argument(
        "--out",
        default=None,
        help="output directory (default: bench/results or bench/results-win)",
    )
    soak = sub.add_parser("soak", help="seeded simulator soak")
    soak.add_argument("--seeds", type=int, default=1000)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Dispatch to the matching target function."""
    args = build_parser().parse_args(argv)
    if args.target in ("bench", "bench-sim") and shutil.which("git") is None:
        print("note: git is not on PATH; meta.json will record commit=unknown", flush=True)
    handler = {
        "setup": target_setup,
        "lint": target_lint,
        "types": target_types,
        "imports": target_imports,
        "test": target_test,
        "check": target_check,
        "gui": target_gui,
        "demo": target_demo,
        "bench": target_bench,
        "bench-sim": target_bench_sim,
        "soak": target_soak,
    }[args.target]
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
