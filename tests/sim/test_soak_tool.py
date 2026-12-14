"""Tests for the seeded soak tool (owner E, tasks E-W5-01 and E-W5-80)."""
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


def _side(cwnd: int, violation: str | None = None) -> SimpleNamespace:
    """The little bit of a connection the C4 checker looks at."""
    recovery = SimpleNamespace(cwnd=cwnd, bytes_in_flight=0)
    return SimpleNamespace(conn=SimpleNamespace(recovery=recovery), violation=violation)


def _sim(client: SimpleNamespace, server: SimpleNamespace | None = None) -> SimpleNamespace:
    return SimpleNamespace(client=client, server=server or _side(12000))


# --------------------------------------------------------------------- the tool end to end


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


# ------------------------------------------------------------------ the send gate (ADR 0005)


def test_gate_allows_a_batch_that_fits_the_window() -> None:
    assert soak.gate_violation("client", 12000, 4800, 4800, probes_needed=False) is None


def test_gate_rejects_a_send_past_the_window() -> None:
    problem = soak.gate_violation("client", 4800, 4800, 6000, probes_needed=False)

    assert problem is not None
    assert "sent 6000 bytes" in problem and "bytes fitted" in problem


def test_gate_allows_one_probe_pair_past_the_window() -> None:
    # free = 0, so only the two probe packets of one PTO may go out.
    assert soak.gate_violation("client", 4800, 4800, 2400, probes_needed=True) is None


def test_gate_rejects_more_than_one_probe_pair() -> None:
    problem = soak.gate_violation("client", 4800, 4800, 6000, probes_needed=True)

    assert problem is not None


def test_gate_does_not_credit_probes_without_a_pto() -> None:
    # The E-W5-03 triage showed the old checker credited probes via pto_count after an ACK had
    # reset it; now the credit exists only while the PTO actually asks for probes.
    problem = soak.gate_violation("client", 4800, 4800, 2400, probes_needed=False)

    assert problem is not None


def test_gate_allows_the_encoder_slack_per_packet() -> None:
    # The encoder can emit a datagram 8 bytes over max_datagram_size (filed for role A).
    assert soak.gate_violation("client", 4800, 4800, 16, probes_needed=False, packets=2) is None
    assert soak.gate_violation("client", 4800, 4800, 40, probes_needed=False, packets=2) is not None


def test_gate_rejects_a_cwnd_below_the_floor() -> None:
    problem = soak.gate_violation("client", 1200, 0, 0, probes_needed=False)

    assert problem is not None
    assert "below 2400" in problem


# ---------------------------------------------------------------- the per-step checker


def test_checker_rejects_a_cwnd_below_the_floor() -> None:
    with pytest.raises(soak.Failure, match="below 2400"):
        soak.C4Checker()(_sim(_side(1200)))


def test_checker_rejects_a_recorded_gate_violation() -> None:
    with pytest.raises(soak.Failure, match="sent 6000 bytes"):
        soak.C4Checker()(_sim(_side(4800, "client: sent 6000 bytes without a probe")))


def test_checker_accepts_a_clean_step() -> None:
    soak.C4Checker()(_sim(_side(4800)))


# ------------------------------------------------------------------ the deadlock watchdog


def test_watchdog_fires_when_the_simulation_is_quiet() -> None:
    reason = soak.quiet_reason(now=100.0, last_activity=0.0)

    assert reason is not None
    assert reason.startswith("deadlock:")


def test_watchdog_ignores_a_long_backoff_gap_with_traffic() -> None:
    # Activity 5 s ago, even though the last delivered byte is older: this is a legal PTO
    # backoff gap (triage seeds 229 and 657), not a deadlock.
    assert soak.quiet_reason(now=500.0, last_activity=495.0) is None


def test_watchdog_allows_exactly_the_limit() -> None:
    assert soak.quiet_reason(now=60.0, last_activity=0.0) is None
    assert soak.quiet_reason(now=60.1, last_activity=0.0) is not None


def test_watchdog_budget_grows_with_the_pto_backoff() -> None:
    # Spec 03 section 6: the PTO interval doubles per backoff step, up to 2**6.
    base = SimpleNamespace(smoothed_rtt=1.0, pto_count=0)
    deep = SimpleNamespace(smoothed_rtt=1.0, pto_count=6)

    assert soak.quiet_budget(deep) > 60 * soak.quiet_budget(base)
    # At low backoff the 60 s floor wins, so a slow start is never called a deadlock.
    assert max(soak.QUIET_LIMIT, soak.quiet_budget(base)) == soak.QUIET_LIMIT


def test_watchdog_allows_a_deep_backoff_gap() -> None:
    # soak seed 229 was completely silent for 74.9 s while waiting for a 64x backed-off PTO.
    budget = soak.quiet_budget(SimpleNamespace(smoothed_rtt=1.0, pto_count=6))

    assert soak.quiet_reason(now=74.9, last_activity=0.0, limit=budget) is None
    assert soak.quiet_reason(now=budget + 1, last_activity=0.0, limit=budget) is not None
