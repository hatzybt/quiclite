"""Gate G3: encrypted 4-stream transfer over real UDP through the proxy (owner E)."""
from __future__ import annotations

import asyncio

import pytest

from tests.e2e.harness import transfer_via_proxy


@pytest.mark.parametrize("loss", [0.0, 0.05])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_g3_encrypted_four_streams_are_byte_exact(loss: float, seed: int) -> None:
    result = asyncio.run(transfer_via_proxy(loss=loss, seed=seed))

    assert result.loss == loss
    assert result.seed == seed
    assert result.streams == 4
    assert result.ok, f"payload mismatch at loss={loss} seed={seed}"
    assert len(result.received) == 4
