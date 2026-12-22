"""Simulated network link."""
from __future__ import annotations

import random
from collections import deque
from collections.abc import Callable

from tools.sim.clock import Scheduler

Filter = Callable[[bytes, float], bytes | None]


class SimLink:
    """A virtual link that filters, delays, rate-limits and randomly drops datagrams."""

    def __init__(
        self,
        scheduler: Scheduler,
        rng: random.Random,
        deliver: Callable[[bytes], None] | None = None,
        delay: float = 0.025,
        loss: float = 0.0,
        jitter: float = 0.0,
        reorder: float = 0.0,
        dup: float = 0.0,
        rate_bps: float | None = None,
        queue_limit: int | None = None,
    ) -> None:
        self.scheduler = scheduler
        self.rng = rng
        self.deliver: Callable[[bytes], None] = (
            deliver if deliver is not None else (lambda _data: None)
        )
        self.delay = delay
        self.loss = loss
        self.jitter = jitter
        self.reorder = reorder
        self.dup = dup
        self.rate_bps = rate_bps
        self.queue_limit = queue_limit
        self.filters: list[Filter] = []
        self.dropped_by_queue = 0
        self._queue: deque[bytes] = deque()
        self._busy_until = 0.0

    def send(self, data: bytes, now: float) -> None:
        """Run filters on ``data``, then drop it or schedule its delivery."""
        for filter_fn in self.filters:
            result = filter_fn(data, now)
            if result is None:
                return
            data = result

        if self.rng.random() < self.loss:
            return

        if self.rate_bps is None:
            self._schedule_arrival(data, now)
            return

        if self.queue_limit is not None and len(self._queue) >= self.queue_limit:
            self.dropped_by_queue += 1
            return

        self._queue.append(data)
        start = max(now, self._busy_until)
        service_time = len(data) * 8 / self.rate_bps
        self._busy_until = start + service_time
        self.scheduler.at(
            self._busy_until, lambda data=data: self._finish_transmission(data)
        )

    def _finish_transmission(self, data: bytes) -> None:
        self._queue.popleft()
        self._schedule_arrival(data, self.scheduler.now)

    def _schedule_arrival(self, data: bytes, now: float) -> None:
        arrival = now + self.delay
        if self.jitter:
            arrival += self.rng.uniform(0.0, self.jitter)
        if self.reorder and self.rng.random() < self.reorder:
            arrival += 3 * self.delay

        self.scheduler.at(arrival, lambda data=data: self.deliver(data))
        if self.dup and self.rng.random() < self.dup:
            self.scheduler.at(
                arrival + self.delay / 2, lambda data=data: self.deliver(data)
            )
