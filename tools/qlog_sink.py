"""JSON-lines qlog sinks for the simulator."""
from __future__ import annotations

import json
from pathlib import Path
from types import TracebackType
from typing import Any

FLUSH_EVERY = 100


class QlogFile:
    """Append qlog events as one JSON object per line."""

    def __init__(self, path: str | Path) -> None:
        self._file = open(path, "a", encoding="utf-8")
        self._count = 0
        self._closed = False

    def __call__(self, event: dict) -> None:
        """Append ``event`` as one JSON line, flushing every 100 events."""
        if self._closed:
            raise ValueError("qlog file is closed")
        self._file.write(json.dumps(event) + "\n")
        self._count += 1
        if self._count % FLUSH_EVERY == 0:
            self._file.flush()

    def close(self) -> None:
        """Flush and close the file; writes after this raise ValueError."""
        if not self._closed:
            self._file.close()
            self._closed = True

    def __enter__(self) -> QlogFile:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


def read_qlog(path: str | Path) -> list[dict]:
    """Return all qlog events stored as JSON lines in ``path``."""
    with open(path, encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


class QlogMemory:
    """Keep qlog events in a list, mainly for tests."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def __call__(self, event: dict) -> None:
        """Remember one event."""
        self.events.append(event)
