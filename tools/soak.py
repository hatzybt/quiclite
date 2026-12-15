"""Seeded soak runner: many transfers, C4 invariants, deadlock watchdog (owner E, task E-W5-80).

Usage:
    python tools/soak.py --seeds 1000            # seeds 0..999
    python tools/soak.py --seeds 50 --start 950  # seeds 950..999
    python tools/soak.py --seed 3                # replay one seed

Every seed derives its own scenario (loss, reorder, dup, streams, bytes per stream) from a
private RNG, so a seed always reproduces the same run and the same failure line. A seed fails
when the transfer is not byte-exact, when a C4 rule breaks (ADR 0004 + ADR 0005), or when the
whole simulation goes quiet for ``QUIET_LIMIT`` virtual seconds (the deadlock watchdog).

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
from quiclite.wire.errors import DecodeError
from quiclite.wire.header import FLAG_HANDSHAKE, decode_packet
from tools.sim import runner as sim_runner
from tools.sim.clock import Scheduler
from tools.sim.link import SimLink
from tools.sim.runner import Simulation
from tools.sim.scenario import DEFAULT_DELAY, _TimerNudge

LOSS_CHOICES = (0.0, 0.01, 0.05, 0.10, 0.20)
# Same value as every other lossy simulator test (tests/sim/test_r3_bulk.py,
# test_r7_blackhole.py, test_r8_dup_reorder.py). At 20 % loss the PTO backoff is
# ``pto_interval * 2**pto_count`` (spec 03 section 6), which easily outlives 30 s; with the
# default idle timeout the connection would close mid-transfer (triage seeds 206/229/317/657).
IDLE_TIMEOUT = 300.0
MAX_VIRTUAL_TIME = 900.0  # hard stop per seed
# The watchdog guards against a DEADLOCK, not against slowness: spec 03 section 6 lets the PTO
# backoff grow to ``pto_interval * 2**6``, so a legal run can be silent for minutes at 20 % loss
# (soak seed 229: 74.9 s of complete silence). The limit therefore scales with the backoff.
QUIET_LIMIT = 60.0  # floor, in virtual seconds
MIN_NBYTES = 10_000
MAX_NBYTES = 1_000_000
MIN_CWND = 2400  # ADR 0004: the NewReno floor
ONE_PACKET = 1200
TWO_PROBES = 2 * ONE_PACKET  # one PTO may send two probes past cwnd (ADR 0001 item 11)
# The encoder can currently emit datagrams 8 bytes larger than `Config.max_datagram_size`
# (measured: sizes 1208 at seeds 4/70/206). That is not this tool's bug: it is filed for role A
# (frame budget in core/connection.py section 3 step 3a). Until it is fixed the gate allows
# PACKET_SLACK extra bytes per built packet, so a real overshoot is still caught.
PACKET_SLACK = 8
# Spec 03 section 3 step 3c adds queued CRYPTO frames BEFORE the ``can_send`` gate, and step 3d
# gates only stream data. So a HANDSHAKE-flag packet is exempt from the gate by design. The soak
# still sees such packets long after the handshake (seed 56, pn 19, frames ['CRYPTO'] at t=3.3 s);
# a CRYPTO frame that is still queued after completion is filed for role A.
HANDSHAKE_EXEMPT = True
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


def gate_violation(
    side: str,
    cwnd: int,
    in_flight_before: int,
    added: int,
    probes_needed: bool,
    packets: int = 1,
) -> str | None:
    """ADR 0005: check the send gate (spec 03 section 3 step 5) for one batch.

    ``can_send(size)`` only lets ordinary data go while ``in_flight + size <= cwnd``; a PTO may
    add two probe packets on top (ADR 0001 item 11). This is checked where the rule lives - at the
    moment of sending - so no probe credit has to be guessed later from ``pto_count``, which is
    what made 30 seeds of the E-W5-03 triage fail wrongly.
    """
    if cwnd < MIN_CWND:
        return f"{side}: cwnd {cwnd} below {MIN_CWND}"
    free = max(0, cwnd - in_flight_before)
    allowed = free + (TWO_PROBES if probes_needed else 0) + PACKET_SLACK * max(1, packets)
    if added > allowed:
        probes = "with a probe" if probes_needed else "without a probe"
        return (
            f"{side}: sent {added} bytes {probes} but only {allowed} bytes fitted "
            f"(cwnd {cwnd}, in_flight before {in_flight_before})"
        )
    return None


def quiet_budget(recovery: Any) -> float:
    """Longest silence a legal PTO backoff can produce, from public recovery state.

    Spec 03 section 6: ``pto_interval = smoothed_rtt + max(4 * rttvar, K_GRANULARITY)
    + max_ack_delay`` and the backoff exponent is capped at 6. ``rttvar`` is not public, so this
    uses ``rttvar <= smoothed_rtt`` (true for every RTT sample the estimator can produce) and adds
    a factor two for safety.
    """
    base = 5 * recovery.smoothed_rtt + 0.025  # + max_ack_delay
    return 2.0 * base * 2.0 ** min(recovery.pto_count, 6)


def quiet_reason(now: float, last_activity: float, limit: float | None = None) -> str | None:
    """ADR 0005: a seed fails only when the simulation is quiet for longer than the backoff."""
    allowed = QUIET_LIMIT if limit is None else max(QUIET_LIMIT, limit)
    quiet = now - last_activity
    if quiet > allowed:
        return (
            f"deadlock: nothing sent, received or delivered for {quiet:.1f}s "
            f"at t={now:.1f}s (allowed {allowed:.1f}s)"
        )
    return None


class Watched(_TimerNudge):
    """A nudged connection that remembers its last traffic and checks the send gate."""

    def __init__(self, conn: Connection, side: str) -> None:
        super().__init__(conn)
        self.side = side
        self.last_traffic = 0.0
        self.violation: str | None = None

    @staticmethod
    def _has_handshake_packet(batch: list[bytes]) -> bool:
        for datagram in batch:
            try:
                header, _ = decode_packet(datagram)
            except DecodeError:
                continue
            if header.flags == FLAG_HANDSHAKE:
                return True
        return False

    def datagrams_to_send(self, now: float) -> list[bytes]:
        recovery = self.conn.recovery
        probes_needed = recovery.probe_needed
        in_flight_before = recovery.bytes_in_flight
        cwnd = recovery.cwnd
        pn_before = self.conn.pn
        batch = super().datagrams_to_send(now)
        built = self.conn.pn - pn_before
        if built:  # this call built new packets
            self.last_traffic = now
            max_size = self.conn.config.max_datagram_size
            oversized = [len(d) for d in batch if len(d) > max_size]
            if oversized and self.violation is None:
                self.violation = (
                    f"{self.side}: emitted datagram of {max(oversized)} bytes "
                    f"(max {max_size})"
                )
            added = recovery.bytes_in_flight - in_flight_before
            exempt = HANDSHAKE_EXEMPT and self._has_handshake_packet(batch)
            problem = None if exempt else gate_violation(
                self.side, cwnd, in_flight_before, added, probes_needed, built
            )
            if problem is not None and self.violation is None:
                self.violation = problem
        return batch

    def receive_datagram(self, data: bytes, now: float) -> None:
        self.last_traffic = now
        super().receive_datagram(data, now)


class C4Checker:
    """ADR 0004 + ADR 0005: the NewReno floor and the send gate, on every simulator step."""

    def __call__(self, sim: Simulation) -> None:
        for name, side in (("client", sim.client), ("server", sim.server)):
            recovery = side.conn.recovery  # type: ignore[attr-defined]
            if recovery.cwnd < MIN_CWND:
                raise Failure(f"{name}: cwnd {recovery.cwnd} below {MIN_CWND}")
            violation = getattr(side, "violation", None)
            if violation is not None:
                raise Failure(violation)


def soak_seed(seed: int) -> str | None:
    """Run one seed. Return a short failure reason, or ``None`` when the seed passes."""
    params = params_for(seed)
    config = Config(encrypt=True, idle_timeout=IDLE_TIMEOUT)
    client = Watched(
        Connection(True, config, random.Random(seed * 8 + 1), 0.0), "client"
    )
    server = Watched(
        Connection(False, config, random.Random(seed * 8 + 2), 0.0), "server"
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
        """Deadlock watchdog and completion check, run by the runner after every step."""
        nonlocal last_delivery
        now = scheduler.now
        before = delivered
        apply_events()
        if delivered > before:
            last_delivery = now
        quiet = max(last_delivery, client.last_traffic, server.last_traffic)
        budget = max(
            quiet_budget(client.conn.recovery),
            quiet_budget(server.conn.recovery),
            QUIET_LIMIT,
        )
        reason = quiet_reason(now, quiet, budget)
        if reason is not None:
            raise Failure(reason)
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
