"""Gate G2: one plaintext 1 MB stream survives 5 % loss, byte-exact (task E-W2-03)."""

from __future__ import annotations

import random

import pytest

from tools.sim.scenario import run_transfer

NBYTES = 1_000_000


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_g2_plain_transfer_is_byte_exact(seed: int) -> None:
    result = run_transfer(
        seed=seed,
        streams=1,
        nbytes=NBYTES,
        loss=0.05,
        encrypt=False,
    )

    assert result.ok is True
    assert result.elapsed_virtual <= 60.0
    assert result.received[0] == random.Random(seed).randbytes(NBYTES)
