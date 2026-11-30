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
        jitter: float = 0.0,
        reorder: float = 0.0,
        dup: float = 0.0,
    ) -> None:
        self.scheduler = scheduler
        self.rng = rng
        self.deliver = deliver
        self.delay = delay
        self.loss = loss
        self.jitter = jitter
        self.reorder = reorder
        self.dup = dup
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
