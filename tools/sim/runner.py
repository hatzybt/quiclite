"""Simulation runner: drives two sans-I/O connections over two virtual links."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from tools.sim.clock import Scheduler
from tools.sim.link import SimLink

WATCHDOG_LIMIT = 1000


class ConnectionLike(Protocol):
    """The public connection surface used by the runner."""

    def datagrams_to_send(self, now: float) -> list[bytes]: ...

    def receive_datagram(self, data: bytes, now: float) -> None: ...

    def next_timeout(self) -> float | None: ...

    def handle_timeout(self, now: float) -> None: ...

    def next_event(self) -> object | None: ...


class Simulation:
    """Run a client and a server connection against a virtual clock.

    ``link_cs`` carries client-to-server datagrams and ``link_sc`` carries
    server-to-client datagrams. The runner rewires each link's ``deliver``
    callback to the receiving connection, using ``scheduler.now`` as the
    receive time. Events from ``next_event()`` are collected in
    ``client_events`` and ``server_events``.
    """

    def __init__(
        self,
        client: ConnectionLike,
        server: ConnectionLike,
        link_cs: SimLink,
        link_sc: SimLink,
        scheduler: Scheduler,
    ) -> None:
        self.client = client
        self.server = server
        self.link_cs = link_cs
        self.link_sc = link_sc
        self.scheduler = scheduler
        self.client_events: list[Any] = []
        self.server_events: list[Any] = []
        self.invariants: list[Callable[[Simulation], None]] = []

        self.link_cs.deliver = lambda data: self.server.receive_datagram(data, self.scheduler.now)
        self.link_sc.deliver = lambda data: self.client.receive_datagram(data, self.scheduler.now)

    def _drain_events(self) -> None:
        """Move all pending events from both connections to the event lists."""
        while (event := self.client.next_event()) is not None:
            self.client_events.append(event)
        while (event := self.server.next_event()) is not None:
            self.server_events.append(event)

    def run_until(self, predicate: Callable[[Simulation], bool], max_time: float) -> bool:
        """Run steps until ``predicate`` holds, or return False past ``max_time``.

        A step sends pending datagrams, advances to the earliest scheduled
        delivery or connection timeout, handles it, then drains events.
        After 1000 steps at the same virtual time a ``busy loop`` error is
        raised instead of spinning forever.
        """
        same_time_steps = 0

        while True:
            now = self.scheduler.now
            for data in self.client.datagrams_to_send(now):
                self.link_cs.send(data, now)
            for data in self.server.datagrams_to_send(now):
                self.link_sc.send(data, now)
            self._drain_events()
            for invariant in self.invariants:
                invariant(self)

            if predicate(self):
                return True
            if now > max_time:
                return False

            scheduled = self.scheduler.peek()
            client_timeout = self.client.next_timeout()
            server_timeout = self.server.next_timeout()
            candidates = [
                t for t in (scheduled, client_timeout, server_timeout) if t is not None
            ]
            if not candidates:
                return False
            next_time = max(now, min(candidates))

            if scheduled is not None and scheduled <= next_time:
                # pop_next advances the clock to the event and runs delivery.
                self.scheduler.pop_next()
            else:
                # No delivery is due: move the clock to the timeout through
                # the scheduler, then tell the connection(s) whose timer fired.
                def fire(
                    t: float = next_time,
                    c_timeout: float | None = client_timeout,
                    s_timeout: float | None = server_timeout,
                ) -> None:
                    if c_timeout is not None and c_timeout <= t:
                        self.client.handle_timeout(t)
                    if s_timeout is not None and s_timeout <= t:
                        self.server.handle_timeout(t)

                self.scheduler.at(next_time, fire)
                self.scheduler.pop_next()

            if self.scheduler.now > now:
                same_time_steps = 0
            else:
                same_time_steps += 1
                if same_time_steps >= WATCHDOG_LIMIT:
                    raise RuntimeError("busy loop")
