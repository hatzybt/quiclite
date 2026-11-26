"""Simulated network link."""
from __future__ import annotations

import random
from collections.abc import Callable

from tools.sim.clock import Scheduler

Filter = Callable[[bytes, float], bytes | None]


class SimLink:
    """A virtual link that filters, delays and randomly drops datagrams."""

    def __init__(
        self,
        scheduler: Scheduler,
        rng: random.Random,
        deliver: Callable[[bytes], None],
        delay: float = 0.025,
        loss: float = 0.0,
    ) -> None:
        self.scheduler = scheduler
        self.rng = rng
        self.deliver = deliver
        self.delay = delay
        self.loss = loss
        self.filters: list[Filter] = []

    def send(self, data: bytes, now: float) -> None:
        """Run filters on ``data``, then drop it or schedule its delivery."""
        for filter_fn in self.filters:
            result = filter_fn(data, now)
            if result is None:
                return
            data = result

        if self.rng.random() < self.loss:
            return

        self.scheduler.at(now + self.delay, lambda data=data: self.deliver(data))
