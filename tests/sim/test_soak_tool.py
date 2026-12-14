"""Tests for the seeded soak tool (owner E, task E-W5-01)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import soak

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "soak.py"


def _run_tool(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the tool exactly the way a student would, from the repo root."""
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def _side(cwnd: int, in_flight: int, pto_count: int = 0) -> SimpleNamespace:
    """The little bit of a connection the C4 checker looks at."""
    recovery = SimpleNamespace(cwnd=cwnd, bytes_in_flight=in_flight, pto_count=pto_count)
    return SimpleNamespace(conn=SimpleNamespace(recovery=recovery))


def _sim(client: SimpleNamespace, server: SimpleNamespace | None = None) -> SimpleNamespace:
    return SimpleNamespace(client=client, server=server or _side(12000, 0))


def test_five_seeds_exit_zero() -> None:
    result = _run_tool("--seeds", "5")

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().endswith("0 failures out of 5")


def test_seed_three_prints_the_same_thing_twice() -> None:
    first = _run_tool("--seed", "3")
    second = _run_tool("--seed", "3")

    assert first.returncode == second.returncode
    assert first.stdout == second.stdout
    assert first.stdout.strip().endswith("failures out of 1")


def test_params_come_from_the_seed_only() -> None:
    params = soak.params_for(3)

    assert params == soak.params_for(3)
    assert params.loss in soak.LOSS_CHOICES
    assert soak.MIN_NBYTES <= params.nbytes <= soak.MAX_NBYTES
    assert 1 <= params.streams <= 4
    assert 0.0 <= params.reorder <= 0.05
    assert 0.0 <= params.dup <= 0.02
    # Different seeds must not all collapse onto the same scenario.
    assert len({soak.params_for(seed) for seed in range(5)}) > 1


def test_c4_checker_rejects_a_cwnd_below_the_floor() -> None:
    checker = soak.C4Checker()

    with pytest.raises(soak.Failure, match="below 2400"):
        checker(_sim(_side(1200, 0)))


def test_c4_checker_rejects_sending_far_past_cwnd() -> None:
    checker = soak.C4Checker()

    with pytest.raises(soak.Failure, match="over limit"):
        checker(_sim(_side(4800, 9600)))


def test_c4_checker_allows_one_packet_of_slack() -> None:
    checker = soak.C4Checker()

    checker(_sim(_side(4800, 6000)))  # cwnd + one packet


def test_c4_checker_allows_two_probe_packets_per_pto() -> None:
    checker = soak.C4Checker()
    side = _side(4800, 7200, pto_count=1)

    checker(_sim(side))

    with pytest.raises(soak.Failure, match="over limit"):
        checker(_sim(_side(4800, 7200, pto_count=0)))


def test_c4_checker_allows_a_reduction_to_keep_the_old_cwnd_in_flight() -> None:
    # ADR 0004: a cwnd halved by a loss cannot un-send packets already in flight.
    checker = soak.C4Checker()
    checker(_sim(_side(12000, 12000)))  # in flight fills the window
    reduced = _side(6000, 12000, pto_count=1)

    checker(_sim(reduced))

    # Once in flight fits inside the new cwnd again, the credit is gone.
    checker(_sim(_side(6000, 6000, pto_count=1)))
    with pytest.raises(soak.Failure, match="over limit"):
        checker(_sim(_side(6000, 10200, pto_count=1)))


def test_watchdog_fails_a_seed_that_stops_delivering(monkeypatch: pytest.MonkeyPatch) -> None:
    # A one-millisecond stall limit makes any real transfer look stalled; that is the
    # watchdog path, and it must report a reason instead of hanging.
    monkeypatch.setattr(soak, "STALL_LIMIT", 0.001)

    reason = soak.soak_seed(3)

    assert reason is not None
    assert reason.startswith("stalled")
