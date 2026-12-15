"""Scenario files for the experiments H1 to H5 (owner E, task E-W6-01).

The values come from ``docs/spec/04-test-catalog.md`` (rows H1 to H5) and from the
"Rules for credible numbers" block of ``docs/spec/00-original-plan.md``. Anything those two
documents do not state is written down in each file's ``assumptions`` key, so a reader can
always tell a catalog value from a choice: this test only enforces what the documents fix.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

SCENARIO_DIR = Path(__file__).resolve().parents[2] / "bench" / "scenarios"
NAMES = ["h1", "h2", "h3", "h4", "h5"]
TRANSPORTS = {"quiclite", "tcp_single", "tcp_parallel"}
COMMON_KEYS = {
    "id",
    "description",
    "transports",
    "loss_percent",
    "rtt_ms",
    "streams",
    "messages_per_stream",
    "message_bytes",
    "interval_ms",
    "runs_per_cell",
    "link_mbit",
    "seed_base",
}
# spec 04 row H5 asks for both TCP congestion controls.
TCP_CONGESTION = {"reno", "cubic"}


def _load(name: str) -> dict[str, Any]:
    """Parse one scenario file. Raises if the JSON is broken."""
    path = SCENARIO_DIR / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{path} must hold one JSON object"
    return data


@pytest.mark.parametrize("name", NAMES)
def test_scenario_parses_and_has_the_common_keys(name: str) -> None:
    """Every file is valid JSON with the keys the task lists, plus sane types."""
    data = _load(name)

    missing = COMMON_KEYS - set(data)
    assert not missing, f"{name}.json is missing {sorted(missing)}"
    assert data["id"] == name.upper(), "id must match the file name"
    assert isinstance(data["description"], str) and data["description"], "description is empty"

    transports = data["transports"]
    assert isinstance(transports, list) and transports, "transports must be a non-empty list"
    assert set(transports) <= TRANSPORTS, f"unknown transport in {transports}"
    assert "quiclite" in transports, "every scenario compares QUIC-lite against something"

    for key in ("loss_percent", "rtt_ms", "streams"):
        values = data[key]
        assert isinstance(values, list) and values, f"{key} must be a non-empty list"
        assert all(isinstance(value, (int, float)) for value in values), f"{key} must be numeric"
        assert all(value >= 0 for value in values), f"{key} must not be negative"
    assert all(value > 0 for value in data["rtt_ms"]), "an RTT of 0 ms is not a network"
    assert all(value >= 1 for value in data["streams"]), "at least one stream is needed"
    assert all(0 <= value <= 100 for value in data["loss_percent"]), "loss is a percentage"

    assert isinstance(data["messages_per_stream"], int) and data["messages_per_stream"] >= 1
    assert isinstance(data["message_bytes"], int) and data["message_bytes"] >= 1
    assert isinstance(data["interval_ms"], (int, float)) and data["interval_ms"] >= 0
    assert isinstance(data["runs_per_cell"], int) and data["runs_per_cell"] >= 1
    assert isinstance(data["seed_base"], int) and data["seed_base"] >= 0
    # "Rules for credible numbers": the link stays at or below 20 Mbit/s so that the
    # Python implementation is never the bottleneck.
    assert isinstance(data["link_mbit"], (int, float)) and 0 < data["link_mbit"] <= 20


@pytest.mark.parametrize("name", ["h1", "h5"])
def test_extra_keys_of_h1_and_h5(name: str) -> None:
    """H1 carries the injected drop, H5 the bulk size and the TCP congestion controls."""
    data = _load(name)
    if name == "h1":
        assert {"drop_at_s", "drop_stream"} <= set(data), "H1 needs drop_at_s and drop_stream"
        assert isinstance(data["drop_at_s"], (int, float))
        assert data["drop_at_s"] > 0
        # ``streams`` holds stream COUNTS ("8 streams"), ``drop_stream`` is a stream id,
        # so the id must be one of the ids of the single-cell run (0 .. count - 1).
        assert len(data["streams"]) == 1, "H1 is one cell of 8 streams"
        assert 0 <= data["drop_stream"] < data["streams"][0]
    else:
        assert {"bytes", "tcp_congestion"} <= set(data), "H5 needs bytes and tcp_congestion"
        assert isinstance(data["bytes"], int) and data["bytes"] > 0
        assert set(data["tcp_congestion"]) == TCP_CONGESTION, "H5 runs reno and cubic"


def test_h1_drop_happens_during_the_transfer() -> None:
    """The injected drop must land inside the 5 s run, not before or after it."""
    data = _load("h1")
    duration_s = data["messages_per_stream"] * data["interval_ms"] / 1000
    assert data["messages_per_stream"] == 500, "5 s of one 16 KB message every 10 ms"
    assert 0 < data["drop_at_s"] < duration_s


def test_catalog_values_are_used() -> None:
    """The numbers spec 04 states are copied exactly, not approximated."""
    h1 = _load("h1")
    assert h1["streams"] == [8] and h1["rtt_ms"] == [50]
    assert h1["message_bytes"] == 16384 and h1["interval_ms"] == 10  # 16 KB every 10 ms
    assert h1["drop_at_s"] == 2.0 and h1["drop_stream"] == 0

    for name in ("h2", "h3"):  # the same loss x RTT x streams matrix
        data = _load(name)
        assert data["loss_percent"] == [0, 0.5, 1, 2, 5]
        assert data["rtt_ms"] == [20, 50, 100]
        assert data["streams"] == [1, 4, 8, 16]
        assert data["messages_per_stream"] == 200

    assert _load("h2")["transports"] == ["quiclite", "tcp_single"]
    assert _load("h3")["transports"] == ["quiclite", "tcp_parallel"]

    h4 = _load("h4")
    assert h4["rtt_ms"] == [100] and h4["streams"] == [1] and h4["loss_percent"] == [0]

    h5 = _load("h5")
    assert h5["bytes"] == 50_000_000 and h5["loss_percent"] == [0, 1, 2]
    assert h5["streams"] == [1]
    # The bulk size and the message size must describe the same transfer.
    assert h5["bytes"] == h5["messages_per_stream"] * h5["message_bytes"]


def test_h2_and_h3_use_30_runs_per_cell() -> None:
    """spec 04 row H2: "30 runs per cell" (H3 repeats the same matrix)."""
    assert _load("h2")["runs_per_cell"] == 30
    assert _load("h3")["runs_per_cell"] == 30


@pytest.mark.parametrize("name", NAMES)
def test_scenario_explains_its_assumptions(name: str) -> None:
    """A reader must be able to see which values the catalog did not fix."""
    data = _load(name)
    assert isinstance(data.get("assumptions"), str) and data["assumptions"], (
        f"{name}.json needs an assumptions note"
    )
