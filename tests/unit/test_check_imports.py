"""Tests for the import checker script."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def run_checker(tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """Run the import checker against a directory and return its result."""
    return subprocess.run(
        [sys.executable, "tools/check_imports.py", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_clean_file_passes(tmp_path: Path) -> None:
    """A file with no forbidden imports passes the check."""
    (tmp_path / "clean.py").write_text("import os\n", encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 0
    assert "imports ok" in result.stdout


def test_import_time_fails(tmp_path: Path) -> None:
    """A file that imports time fails the check."""
    (tmp_path / "bad.py").write_text("import time\n", encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 1
    assert "forbidden import time" in result.stdout


def test_from_random_import_fails(tmp_path: Path) -> None:
    """A file that imports Random from random fails the check."""
    (tmp_path / "bad.py").write_text("from random import Random\n", encoding="utf-8")
    result = run_checker(tmp_path)
    assert result.returncode == 1
    assert "forbidden import random" in result.stdout


def test_sans_io_calls_and_extra_modules_fail(tmp_path: Path) -> None:
    """TOOL-03: threading, secrets, print(), open(), and os.urandom() fail check_imports."""
    samples = (
        "import threading\n",
        "import secrets\n",
        "print('hi')\n",
        "open('x')\n",
        "os.urandom(8)\n",
    )
    for idx, code in enumerate(samples):
        sub = tmp_path / f"case_{idx}"
        sub.mkdir()
        (sub / "bad.py").write_text(code, encoding="utf-8")
        result = run_checker(sub)
        assert result.returncode == 1, code
