"""Transport-neutral async tick scheduler for benchmarks and demos."""
from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator


async def iter_tick_schedule(steps: int, interval: float) -> AsyncIterator[int]:
    """Yield tick indices ``0..steps-1`` paced to ``start + tick * interval``."""
    start = time.perf_counter()
    for tick in range(steps):
        if interval > 0:
            delay = start + tick * interval - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)
        yield tick
