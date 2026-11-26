"""Virtual clock for the simulator."""

from __future__ import annotations

import heapq
from collections.abc import Callable


class Scheduler:
    """A virtual clock that runs callbacks in increasing time order."""

    def __init__(self) -> None:
        self._now = 0.0
        self._events: list[tuple[float, int, Callable[[], None]]] = []
        self._seq = 0

    @property
    def now(self) -> float:
        """The current virtual time in seconds."""
        return self._now

    def at(self, time: float, callback: Callable[[], None]) -> None:
        """Schedule ``callback`` to run at ``time``.

        ``time`` must not be earlier than the current virtual time.
        """
        if time < self._now:
            raise ValueError(f"cannot schedule at {time}: now is {self._now}")
        heapq.heappush(self._events, (time, self._seq, callback))
        self._seq += 1

    def peek(self) -> float | None:
        """Return the time of the next event, or None if there are none."""
        if not self._events:
            return None
        return self._events[0][0]

    def pop_next(self) -> None:
        """Advance the clock to the next event and run its callback."""
        time, _seq, callback = heapq.heappop(self._events)
        self._now = time
        callback()
