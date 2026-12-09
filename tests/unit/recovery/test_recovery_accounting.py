"""bytes_in_flight accounting and packet-outcome invariants (task C-W3-01)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from quiclite.core.interfaces import Config
from quiclite.core.recovery.loss import Recovery
from quiclite.wire.frames import AckFrame


def _stored_bytes(recovery: Recovery) -> int:
    """Size of the packets Recovery still keeps and counts as in flight."""
    return sum(pkt.size for pkt in recovery._sent.values() if pkt.in_flight)


def _assert_accounting(recovery: Recovery) -> None:
    assert recovery.bytes_in_flight == _stored_bytes(recovery)
    assert recovery.bytes_in_flight >= 0


@st.composite
def _range_pairs(draw: st.DrawFn) -> tuple[int, int]:
    start = draw(st.integers(min_value=0, max_value=80))
    end = draw(st.integers(min_value=0, max_value=80))
    return (min(start, end), max(start, end))


_OPS = st.lists(
    st.one_of(
        st.tuples(
            st.just("send"),
            st.integers(min_value=0, max_value=2000),
            st.just(0),
            st.just(()),
        ),
        st.tuples(
            st.just("ack"),
            st.just(0),
            st.integers(min_value=0, max_value=80),
            st.lists(_range_pairs(), max_size=4).map(tuple),
        ),
        st.tuples(
            st.just("timeout"),
            st.just(0),
            st.just(0),
            st.just(()),
        ),
    ),
    min_size=1,
    max_size=40,
)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(ops=_OPS)
def test_bytes_in_flight_always_matches_stored_packets(ops: list[tuple[object, ...]]) -> None:
    recovery = Recovery(Config())
    next_pn = 0
    now = 0.0

    for kind, size, largest, ranges in ops:
        now += 0.001
        if kind == "send":
            recovery.on_packet_sent(next_pn, now, size, ack_eliciting=True, frames=[])
            next_pn += 1
        elif kind == "ack":
            recovery.on_ack_received(AckFrame(largest, 0, ranges), now)
        else:
            recovery.on_timeout(now)
        _assert_accounting(recovery)


def test_every_packet_is_acked_lost_or_stored_exactly_once() -> None:
    recovery = Recovery(Config())
    all_pns = set(range(12))
    for pn in range(12):
        recovery.on_packet_sent(pn, pn * 0.001, 100 + pn, ack_eliciting=True, frames=[])
    _assert_accounting(recovery)

    acked: set[int] = set()
    lost: set[int] = set()

    def check_outcomes() -> None:
        _assert_accounting(recovery)
        stored = {pkt.pn for pkt in recovery._sent.values()}
        assert acked.isdisjoint(stored)
        assert lost.isdisjoint(stored)
        assert acked.isdisjoint(lost)
        assert acked | lost | stored == all_pns

    now = 0.1
    for ack in (
        AckFrame(3, 0, ((1, 3),)),
        AckFrame(7, 0, ((7, 7),)),
        AckFrame(11, 0, ((11, 11),)),
    ):
        now += 0.1
        result = recovery.on_ack_received(ack, now)
        for packet in result.acked:
            assert packet.pn not in acked
            assert packet.pn not in lost
            acked.add(packet.pn)
        for packet in result.lost:
            assert packet.pn not in acked
            assert packet.pn not in lost
            lost.add(packet.pn)
        check_outcomes()

    # Timeouts may declare more time-threshold losses; PTOs return an empty list.
    for _ in range(10):
        now += 1.0
        for packet in recovery.on_timeout(now):
            assert packet.pn not in acked
            assert packet.pn not in lost
            lost.add(packet.pn)
        check_outcomes()
        if not list(recovery._sent.values()):
            break

    check_outcomes()
