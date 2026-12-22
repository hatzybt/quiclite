"""Handshake retransmission: lost ClientHello/ServerHello and duplicate ClientHello."""
from __future__ import annotations

import random

import pytest

from quiclite.core.interfaces import Config, HandshakeDone
from tools.sim.clock import Scheduler
from tools.sim.link import Filter, SimLink
from tools.sim.scenario import make_pair

DELAY = 0.025
MAX_TIME = 5.0
SEEDS = range(5)
SCENARIOS = ["client hello", "server hello", "both", "duplicate client hello"]


def _drop_first() -> tuple[Filter, list[float]]:
    """Drop exactly the first datagram on this link and remember when."""
    dropped_at: list[float] = []

    def drop(data: bytes, now: float) -> bytes | None:
        if not dropped_at:
            dropped_at.append(now)
            return None
        return data

    return drop, dropped_at


class _FirstDuplicateLink(SimLink):
    """Send the first datagram twice, so the server sees a duplicate ClientHello."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self._first = True

    def send(self, data: bytes, now: float) -> None:
        super().send(data, now)
        if self._first:
            self._first = False
            super().send(data, now)


def _done(events: list[object]) -> bool:
    return any(isinstance(event, HandshakeDone) for event in events)


def _run(seed: int, scenario: str) -> tuple[bool, float, list[float], list[float]]:
    scheduler = Scheduler()
    link_cs: SimLink | None = (
        _FirstDuplicateLink(scheduler, random.Random(seed * 8 + 3), delay=DELAY)
        if scenario == "duplicate client hello"
        else None
    )
    sim = make_pair(
        seed,
        config=Config(),
        delay=DELAY,
        link_cs=link_cs,
        scheduler=scheduler,
    )

    dropped_cs: list[float] = []
    dropped_sc: list[float] = []
    if scenario in ("client hello", "both"):
        drop, dropped_cs = _drop_first()
        sim.link_cs.filters.append(drop)
    if scenario in ("server hello", "both"):
        drop, dropped_sc = _drop_first()
        sim.link_sc.filters.append(drop)

    completed = sim.run_until(
        lambda s: _done(s.client_events) and _done(s.server_events), MAX_TIME
    )
    return completed, scheduler.now, dropped_cs, dropped_sc


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("seed", SEEDS)
def test_handshake_retransmits_until_both_sides_are_done(seed: int, scenario: str) -> None:
    completed, elapsed, dropped_cs, dropped_sc = _run(seed, scenario)

    assert completed is True, f"seed {seed} {scenario}: no HandshakeDone within {MAX_TIME}s"
    assert elapsed <= MAX_TIME
    if scenario in ("client hello", "both"):
        assert len(dropped_cs) == 1
    if scenario in ("server hello", "both"):
        assert len(dropped_sc) == 1
