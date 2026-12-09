"""Virtual and real clocks (owner D)."""
from __future__ import annotations

import time


def monotonic_now() -> float:
    """Real monotonic time in seconds (io/ is the only layer allowed to read time)."""
    return time.monotonic()
