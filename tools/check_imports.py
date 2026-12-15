"""Check that the Sans-I/O packages do not import forbidden modules."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

FORBIDDEN = frozenset(
    {
        "socket",
        "asyncio",
        "time",
        "random",
        "threading",
        "multiprocessing",
        "subprocess",
        "datetime",
        "secrets",
        "select",
        "selectors",
    }
)
FORBIDDEN_CALLS = frozenset({"print", "open"})
DEFAULT_DIRS = ("src/quiclite/wire", "src/quiclite/core")


def top_level_module(name: str) -> str:
    """Return the top-level package name of a dotted module path."""
    return name.split(".", 1)[0]


def find_violations(path: Path) -> list[tuple[int, str]]:
    """Return the (line, name) of every forbidden import or Sans-I/O call in a Python file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    violations: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = top_level_module(alias.name)
                if top in FORBIDDEN:
                    violations.append((node.lineno, top))
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            top = top_level_module(node.module)
            if top in FORBIDDEN:
                violations.append((node.lineno, top))
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                violations.append((node.lineno, f"{node.func.id}()"))
            elif isinstance(node.func, ast.Attribute) and node.func.attr == "urandom":
                violations.append((node.lineno, "urandom()"))
    return violations


def main(argv: list[str] | None = None) -> int:
    """Print every forbidden import found and return 1 if there were any."""
    args = sys.argv[1:] if argv is None else argv
    dirs = args if args else list(DEFAULT_DIRS)
    found = False
    for directory in dirs:
        for path in sorted(Path(directory).rglob("*.py")):
            for line, name in find_violations(path):
                print(f"{path}:{line}: forbidden import {name}")
                found = True
    if found:
        return 1
    print("imports ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
