"""Simulation runner: drives sans-I/O connections over virtual links."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Protocol

from tools.sim.clock import Scheduler
from tools.sim.link import SimLink

WATCHDOG_LIMIT = 1000
BURST_WATCHDOG_LIMIT = 1_000_000
# Loss detection arms ``loss_time`` at ``time_sent + loss_delay``; firing one nanosecond
# late avoids 1-ULP float rounding re-arming the same instant in the virtual clock.
DEFAULT_TIMER_EPSILON = 1e-9


class ConnectionLike(Protocol):
    """The public connection surface used by the runner."""

    def datagrams_to_send(self, now: float) -> list[bytes]: ...

    def receive_datagram(self, data: bytes, now: float) -> None: ...

    def next_timeout(self) -> float | None: ...

    def handle_timeout(self, now: float) -> None: ...

    def next_event(self) -> object | None: ...


class Simulation:
    """Run two or more sans-I/O connections against one virtual clock.

    In 2-hop mode (``Simulation(client, server, link_cs, link_sc, scheduler)``),
    ``link_cs`` carries client-to-server datagrams and ``link_sc`` carries
    server-to-client datagrams, and the runner wires each link's ``deliver``
    callback to the receiving connection. Use :meth:`from_hops` for N-hop
    topologies (e.g. a 4-hop MITM proxy chain) where links are already wired.

    Optional ``pace=True`` releases at most one datagram per endpoint per step,
    and ``timer_epsilon`` nudges deadlines forward slightly to avoid 1-ULP
    floating-point re-arms. ``watchdog_limit`` is per instance (no global state).
    """

    def __init__(
        self,
        client: ConnectionLike | None = None,
        server: ConnectionLike | None = None,
        link_cs: SimLink | None = None,
        link_sc: SimLink | None = None,
        scheduler: Scheduler | None = None,
        *,
        hops: Sequence[tuple[ConnectionLike, SimLink]] | None = None,
        watchdog_limit: int = WATCHDOG_LIMIT,
        pace: bool = False,
        timer_epsilon: float = 0.0,
    ) -> None:
        self.watchdog_limit = watchdog_limit
        self.pace = pace
        self.timer_epsilon = timer_epsilon
        self.invariants: list[Callable[[Simulation], None]] = []

        if hops is not None:
            if not hops:
                raise ValueError("hops must not be empty")
            self._hops: list[tuple[ConnectionLike, SimLink]] = list(hops)
            self.scheduler = scheduler if scheduler is not None else self._hops[0][1].scheduler
            self.client: Any = self._hops[0][0]
            self.server: Any = self._hops[-1][0]
            self.link_cs: SimLink = self._hops[0][1]
            self.link_sc: SimLink = self._hops[-1][1]
        else:
            if (
                client is None
                or server is None
                or link_cs is None
                or link_sc is None
                or scheduler is None
            ):
                raise TypeError("provide (client, server, link_cs, link_sc, scheduler) or hops=")
            self.client = client
            self.server = server
            self.link_cs = link_cs
            self.link_sc = link_sc
            self.scheduler = scheduler
            self._hops = [(client, link_cs), (server, link_sc)]
            link_cs.deliver = lambda data: server.receive_datagram(data, self.scheduler.now)
            link_sc.deliver = lambda data: client.receive_datagram(data, self.scheduler.now)

        self.events: list[list[Any]] = [[] for _ in self._hops]
        self.client_events: list[Any] = self.events[0]
        self.server_events: list[Any] = self.events[-1]
        self._send_buffers: list[list[bytes]] = [[] for _ in self._hops]

    @classmethod
    def from_hops(
        cls,
        hops: Sequence[tuple[ConnectionLike, SimLink]],
        scheduler: Scheduler,
        *,
        watchdog_limit: int = BURST_WATCHDOG_LIMIT,
        pace: bool = True,
        timer_epsilon: float = DEFAULT_TIMER_EPSILON,
    ) -> Simulation:
        """Create an N-hop simulation where each link's ``deliver`` is already wired."""
        return cls(
            scheduler=scheduler,
            hops=hops,
            watchdog_limit=watchdog_limit,
            pace=pace,
            timer_epsilon=timer_epsilon,
        )

    def _emit_step(self, now: float) -> None:
        """Send pending datagrams for every hop (paced to 1 per hop if ``pace`` is set)."""
        for idx, (endpoint, out_link) in enumerate(self._hops):
            if self.pace:
                buf = self._send_buffers[idx]
                if not buf:
                    buf.extend(endpoint.datagrams_to_send(now))
                if buf:
                    out_link.send(buf.pop(0), now)
            else:
                for data in endpoint.datagrams_to_send(now):
                    out_link.send(data, now)

    def _drain_into_lists(self) -> None:
        """Move all pending events from every endpoint into ``self.events``."""
        for idx, (endpoint, _) in enumerate(self._hops):
            sink = self.events[idx]
            while (event := endpoint.next_event()) is not None:
                sink.append(event)

    def drain_events(self, index: int = 0) -> list[Any]:
        """Pop and return all buffered events for endpoint ``index``."""
        sink = self.events[index]
        if not sink:
            return []
        out = list(sink)
        sink.clear()
        return out

    def drain_client_events(self) -> list[Any]:
        """Pop and return all buffered client events (bounding memory)."""
        return self.drain_events(0)

    def drain_server_events(self) -> list[Any]:
        """Pop and return all buffered server events (bounding memory)."""
        return self.drain_events(len(self.events) - 1)

    def _endpoint_deadline(self, endpoint: ConnectionLike) -> float | None:
        deadline = endpoint.next_timeout()
        if deadline is None:
            return None
        return deadline + self.timer_epsilon

    def advance_to(self, target_t: float, *, slack: float = 2.0) -> bool:
        """Advance the virtual clock to at least ``target_t``."""
        if target_t > self.scheduler.now:
            self.scheduler.at(target_t, lambda: None)
        return self.run_until(lambda sim: sim.scheduler.now >= target_t, target_t + slack)

    def run_until(self, predicate: Callable[[Simulation], bool], max_time: float) -> bool:
        """Run steps until ``predicate`` holds, or return False past ``max_time``.

        After ``watchdog_limit`` steps at the same virtual time a ``busy loop``
        error is raised instead of spinning forever.
        """
        same_time_steps = 0

        while True:
            now = self.scheduler.now
            self._emit_step(now)
            self._drain_into_lists()
            for invariant in self.invariants:
                invariant(self)

            if predicate(self):
                return True
            if now > max_time:
                return False

            scheduled = self.scheduler.peek()
            deadlines = [self._endpoint_deadline(ep) for ep, _ in self._hops]
            candidates = [t for t in (scheduled, *deadlines) if t is not None]
            if not candidates:
                return False
            next_time = max(now, min(candidates))

            if scheduled is not None and scheduled <= next_time:
                self.scheduler.pop_next()
            else:
                def fire(
                    t: float = next_time,
                    due: list[float | None] = deadlines,
                ) -> None:
                    for (endpoint, _), deadline in zip(self._hops, due, strict=True):
                        if deadline is not None and deadline <= t:
                            endpoint.handle_timeout(t)

                self.scheduler.at(next_time, fire)
                self.scheduler.pop_next()

            if self.scheduler.now > now:
                same_time_steps = 0
            else:
                same_time_steps += 1
                if same_time_steps >= self.watchdog_limit:
                    raise RuntimeError("busy loop")
