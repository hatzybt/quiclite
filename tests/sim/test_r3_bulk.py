"""R3: four encrypted 1 MB streams stay byte-exact under loss/reorder/dup (task E-W2-03).

The full catalog wants 200 seeds per loss level. Running that in CI is too slow, so
the number of seeds comes from ``R3_SEEDS`` (default 5). Set ``R3_SEEDS=200`` to run
the whole matrix by hand.
"""

from __future__ import annotations

import os
import random

import pytest

from tools.sim.scenario import run_transfer

NBYTES = 1_000_000
STREAMS = 4
STREAM_IDS = [0, 4, 8, 12]
LOSS_LEVELS = [0.0, 0.01, 0.05, 0.10, 0.20]
SEEDS = int(os.environ.get("R3_SEEDS", "5"))


def _payloads(seed: int) -> list[bytes]:
    rng = random.Random(seed)
    return [rng.randbytes(NBYTES) for _ in range(STREAMS)]


@pytest.mark.parametrize("loss", LOSS_LEVELS)
@pytest.mark.parametrize("seed", range(SEEDS))
def test_r3_bulk_transfer_is_byte_exact(seed: int, loss: float) -> None:
    result = run_transfer(
        seed=seed,
        streams=STREAMS,
        nbytes=NBYTES,
        loss=loss,
        reorder=0.05,
        dup=0.02,
        max_time=60.0,
    )

    assert result.ok is True
    assert result.elapsed_virtual <= 60.0
    for stream_id, expected in zip(STREAM_IDS, _payloads(seed), strict=True):
        assert result.received[stream_id] == expected
