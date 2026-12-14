"""Seeded soak runner: many transfers, C4 invariants, stall watchdog (owner E, task E-W5-01).

Usage:
    python tools/soak.py --seeds 1000            # seeds 0..999
    python tools/soak.py --seeds 50 --start 950  # seeds 950..999
    python tools/soak.py --seed 3                # replay one seed

Every seed derives its own scenario (loss, reorder, dup, streams, bytes per stream) from a
private RNG, so a seed always reproduces the same run and the same failure line. A seed fails
when the transfer is not byte-exact, when a C4 invariant breaks (ADR 0004), or when no new byte
arrives on the server for ``STALL_LIMIT`` virtual seconds (the watchdog against silent stalls).

This drives ``tools.sim.runner.Simulation`` directly instead of ``run_transfer``: the invariants
and the watchdog have to run on every simulator step, and ``run_transfer`` exposes no hooks for
either. The shape (connections, links, seeds, payloads) is the same as ``tools.sim.scenario``.
"""
from __future__ import annotations

# ruff: noqa: E402  -- the bootstrap must run before the repo imports below
import sys
from pathlib import Path

if __package__ in (None, ""):
    # `python tools/soak.py` puts tools/ (not the repo root) on sys.path, so `tools.sim`
    # and `src/` would not be importable. Put the repo root first; `-m tools.soak` skips this.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import random
from dataclasses import dataclass
from typing import Any

from quiclite.core.connection import Connection
from quiclite.core.interfaces import Config, StreamData
from tools.sim import runner as sim_runner
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import DEFAULT_DELAY, _TimerNudge

# `src/` is on sys.path only when the package is installed (make setup) or under pytest;
# the repo-root bootstrap above covers a plain `python tools/soak.py` after `make setup`.

LOSS_CHOICES = (0.0, 0.01, 0.05, 0.10, 0.20)
STALL_LIMIT = 60.0  # virtual seconds without a newly delivered byte -> the seed fails
MAX_VIRTUAL_TIME = 600.0  # hard stop per seed, far above STALL_LIMIT
MIN_NBYTES = 10_000
MAX_NBYTES = 1_000_000
MIN_CWND = 2400  # ADR 0004: the NewReno floor
ONE_PACKET = 1200
TWO_PROBES = 2 * ONE_PACKET  # one PTO may send two probes past cwnd
_WATCHDOG_LIMIT = 1_000_000  # simulator steps at the same virtual time, not a stall check


class Failure(Exception):
    """Raised inside a simulator step when the seed must fail."""


@dataclass(frozen=True)
class Params:
    """One seed's scenario, derived from the seed only."""

    loss: float
    reorder: float
    dup: float
    streams: int
    nbytes: int


def params_for(seed: int) -> Params:
    """Derive the scenario parameters from ``seed`` alone (same seed, same run)."""
    rng = random.Random(seed ^ 0x5EA5EED)
    return Params(
        loss=rng.choice(LOSS_CHOICES),
        reorder=rng.uniform(0.0, 0.05),
        dup=rng.uniform(0.0, 0.02),
        streams=rng.randint(1, 4),
        nbytes=rng.randint(MIN_NBYTES, MAX_NBYTES),
    )


class C4Checker:
    """The C4 invariants from ADR 0004, checked on every simulator step.

    ``cwnd >= 2400`` always. ``bytes_in_flight`` may pass ``cwnd`` by one packet (the old slack),
    by two probe packets per PTO episode still unanswered (``pto_count``, reset by any ACK), and
    by anything up to the cwnd seen just before the most recent reduction - a lower cwnd cannot
    un-send packets that are already in flight.
    """

    def __init__(self) -> None:
        self._last_cwnd: dict[str, int] = {}
        self._reduction_ceiling: dict[str, int] = {}

    def __call__(self, sim: Simulation) -> None:
        for name, side in (("client", sim.client), ("server", sim.server)):
            recovery = side.conn.recovery  # type: ignore[attr-defined]
            cwnd = recovery.cwnd
            in_flight = recovery.bytes_in_flight
            if cwnd < MIN_CWND:
                raise Failure(f"{name}: cwnd {cwnd} below {MIN_CWND}")

            key = name  # exactly two sides per simulation, so the name is a stable key
            last_cwnd = self._last_cwnd.get(key, cwnd)
            ceiling = self._reduction_ceiling.get(key, 0)
            if cwnd < last_cwnd:
                # A reduction happened during this step: the packets sent earlier in the
                # same step (with the old, larger cwnd) are allowed to stay in flight.
                ceiling = max(ceiling, last_cwnd)
            probes = TWO_PROBES * recovery.pto_count
            if in_flight <= cwnd + probes:
                ceiling = 0  # in flight fits again: no reduction credit is needed
            limit = max(cwnd, ceiling) + ONE_PACKET + probes
            if in_flight > limit:
                raise Failure(
                    f"{name}: in_flight {in_flight} over limit {limit} "
                    f"(cwnd {cwnd}, ceiling {ceiling}, pto {recovery.pto_count})"
                )
            self._last_cwnd[key] = cwnd
            self._reduction_ceiling[key] = ceiling


def soak_seed(seed: int) -> str | None:
    """Run one seed. Return a short failure reason, or ``None`` when the seed passes."""
    params = params_for(seed)
    config = Config(encrypt=True)
    client = _TimerNudge(
        Connection(True, config, random.Random(seed * 8 + 1), 0.0)
    )
    server = _TimerNudge(
        Connection(False, config, random.Random(seed * 8 + 2), 0.0)
    )
    scheduler = Scheduler()
    link_cs = SimLink(
        scheduler,
        random.Random(seed * 8 + 3),
        lambda data: None,
        delay=DEFAULT_DELAY,
        loss=params.loss,
        reorder=params.reorder,
        dup=params.dup,
    )
    link_sc = SimLink(
        scheduler,
        random.Random(seed * 8 + 4),
        lambda data: None,
        delay=DEFAULT_DELAY,
        loss=params.loss,
        reorder=params.reorder,
        dup=params.dup,
    )
    sim = Simulation(client, server, link_cs, link_sc, scheduler)
    sim.invariants.append(C4Checker())

    data_rng = random.Random(seed)
    payloads = [data_rng.randbytes(params.nbytes) for _ in range(params.streams)]
    stream_ids = [client.conn.open_stream() for _ in range(params.streams)]
    for stream_id, payload in zip(stream_ids, payloads, strict=True):
        client.conn.send(stream_id, payload, fin=True)
    expected = sum(len(payload) for payload in payloads)

    received: dict[int, bytearray] = {}
    finished: set[int] = set()
    processed = 0
    delivered = 0
    last_delivery = 0.0

    def apply_events() -> None:
        nonlocal processed, delivered
        while processed < len(sim.server_events):
            event: Any = sim.server_events[processed]
            processed += 1
            if isinstance(event, StreamData):
                received.setdefault(event.stream_id, bytearray()).extend(event.data)
                delivered += len(event.data)
                if event.fin:
                    finished.add(event.stream_id)

    def step(_sim: Simulation) -> bool:
        """Watchdog and completion check, run by the runner after every step."""
        nonlocal last_delivery
        now = scheduler.now
        before = delivered
        apply_events()
        if delivered > before:
            last_delivery = now
        elif now - last_delivery > STALL_LIMIT:
            raise Failure(f"stalled {now - last_delivery:.1f}s at t={now:.1f}s")
        return all(stream_id in finished for stream_id in stream_ids)

    old_watchdog = sim_runner.WATCHDOG_LIMIT
    sim_runner.WATCHDOG_LIMIT = _WATCHDOG_LIMIT
    try:
        completed = sim.run_until(step, MAX_VIRTUAL_TIME)
    except Failure as failure:
        return str(failure)
    except RuntimeError as error:  # the runner's own busy-loop guard
        return f"simulator {error} at t={scheduler.now:.1f}s"
    finally:
        sim_runner.WATCHDOG_LIMIT = old_watchdog
    apply_events()

    if not completed:
        return (
            f"incomplete after {scheduler.now:.1f}s "
            f"({delivered} of {expected} bytes delivered)"
        )
    for index, stream_id in enumerate(stream_ids):
        got = bytes(received.get(stream_id, bytearray()))
        if got != payloads[index]:
            return f"stream {stream_id} mismatch ({len(got)} of {len(payloads[index])} bytes)"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the seeded QUIC-lite soak.")
    parser.add_argument("--seeds", type=int, default=None, help="number of seeds to run")
    parser.add_argument("--start", type=int, default=0, help="first seed (default 0)")
    parser.add_argument("--seed", type=int, default=None, help="replay exactly this seed")
    args = parser.parse_args(argv)

    if args.seed is not None:
        seeds = [args.seed]
    elif args.seeds is not None:
        if args.seeds < 0:
            parser.error("--seeds must not be negative")
        seeds = list(range(args.start, args.start + args.seeds))
    else:
        parser.error("give --seeds N [--start S] or --seed X")

    failures = 0
    for seed in seeds:
        reason = soak_seed(seed)
        if reason is None:
            continue
        failures += 1
        print(f"FAIL seed={seed} reason={reason}  replay: python tools/soak.py --seed {seed}")
    print(f"{failures} failures out of {len(seeds)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
