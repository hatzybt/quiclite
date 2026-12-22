"""Property tests for StreamManager receive reassembly (owner B, task B-W1-03, test R2)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from hypothesis import given, settings
from hypothesis import strategies as st

from quiclite.core.interfaces import Config
from quiclite.core.streams import StreamManager
from quiclite.wire.frames import StreamFrame

T = TypeVar("T")
DrawFn = Callable[[st.SearchStrategy[T]], T]

WINDOW = 10_000  # larger than the biggest generated stream (5000 bytes)


def _make_chunks(original: bytes, draw: DrawFn) -> list[tuple[int, bytes, bool]]:
    """Cut a byte string into shuffled chunks that overlap and are sometimes duplicated.

    Every chunk is a slice of ``original``, so any overlap between two chunks is
    guaranteed to agree on the shared bytes.
    """
    n = len(original)
    if n == 0:
        return [(0, b"", True)]

    k = draw(st.integers(min_value=1, max_value=min(n, 32)))
    if k == 1:
        cuts: list[int] = []
    else:
        cuts = sorted(draw(st.lists(
            st.integers(min_value=1, max_value=n - 1),
            min_size=k - 1,
            max_size=k - 1,
            unique=True,
        )))
    bounds = [0, *cuts, n]

    chunks: list[tuple[int, bytes]] = []
    for i in range(k):
        start, end = bounds[i], bounds[i + 1]
        back = draw(st.integers(min_value=0, max_value=min(start, 16)))
        fwd = draw(st.integers(min_value=0, max_value=min(n - end, 16)))
        s, e = start - back, end + fwd
        chunks.append((s, original[s:e]))

    duplicates = draw(st.integers(min_value=0, max_value=min(len(chunks), 16)))
    for _ in range(duplicates):
        idx = draw(st.integers(min_value=0, max_value=len(chunks) - 1))
        chunks.append(chunks[idx])

    order = draw(st.permutations(range(len(chunks))))
    shuffled = [chunks[i] for i in order]
    return [(s, chunk, s + len(chunk) == n) for s, chunk in shuffled]


def _drain(manager: StreamManager, stream_id: int = 0) -> tuple[bytes, int]:
    """Read everything the manager yields for ``stream_id``, returning bytes and FIN count."""
    delivered = bytearray()
    fin_count = 0
    while True:
        ready = manager.read_ready()
        if not ready:
            return bytes(delivered), fin_count
        for sid, chunk, fin in ready:
            assert sid == stream_id
            delivered.extend(chunk)
            if fin:
                fin_count += 1


@given(data=st.data())
@settings(max_examples=1000, deadline=None)
def test_shuffled_overlapping_duplicated_frames_reassemble(data: Any) -> None:
    """Complete coverage: delivered bytes equal the original, FIN seen exactly once."""
    original = data.draw(st.binary(min_size=0, max_size=5000))
    chunks = _make_chunks(original, data.draw)

    mgr = StreamManager(False, Config(stream_recv_window=WINDOW, conn_recv_window=WINDOW))
    for offset, chunk, fin in chunks:
        mgr.on_stream_frame(StreamFrame(0, offset, chunk, fin))

    delivered, fin_count = _drain(mgr, 0)
    assert delivered == original
    assert fin_count == 1


@given(data=st.data())
@settings(max_examples=1000, deadline=None)
def test_gapped_frames_deliver_only_a_prefix_without_fin(data: Any) -> None:
    """With a gap: delivered bytes are a prefix of the original and no FIN is seen."""
    original = data.draw(st.binary(min_size=2, max_size=5000))
    n = len(original)
    gap = data.draw(st.integers(min_value=1, max_value=n - 1))
    chunks = _make_chunks(original, data.draw)

    mgr = StreamManager(False, Config(stream_recv_window=WINDOW, conn_recv_window=WINDOW))
    for offset, chunk, fin in chunks:
        if offset + len(chunk) <= gap:
            mgr.on_stream_frame(StreamFrame(0, offset, chunk, fin))

    delivered, fin_count = _drain(mgr, 0)
    assert original.startswith(delivered)
    assert fin_count == 0
