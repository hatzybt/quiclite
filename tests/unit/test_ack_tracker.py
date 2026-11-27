"""Tests for AckTracker (task A-W2-01)."""

from __future__ import annotations

from quiclite.core.ack_tracker import AckTracker


def _receive(tracker: AckTracker, pns: list[int], now: float = 0.0) -> None:
    for pn in pns:
        tracker.on_packet_received(pn, now, True)


def test_consecutive_pns_form_one_range() -> None:
    tracker = AckTracker()
    _receive(tracker, [0, 1, 2])
    ack = tracker.build_ack(0.0)
    assert ack is not None
    assert ack.ranges == ((0, 2),)
    assert ack.largest == 2


def test_gaps_produce_newest_first_ranges() -> None:
    tracker = AckTracker()
    _receive(tracker, [0, 1, 3, 4, 7])
    ack = tracker.build_ack(0.0)
    assert ack is not None
    assert ack.ranges == ((7, 7), (3, 4), (0, 1))
    assert ack.largest == 7


def test_is_duplicate_after_receive() -> None:
    tracker = AckTracker()
    assert tracker.is_duplicate(3) is False
    tracker.on_packet_received(3, 0.0, True)
    assert tracker.is_duplicate(3) is True
    assert tracker.is_duplicate(4) is False


def test_out_of_order_arrival_merges_neighbours() -> None:
    tracker = AckTracker()
    _receive(tracker, [0, 2, 1])
    ack = tracker.build_ack(0.0)
    assert ack is not None
    assert ack.ranges == ((0, 2),)
    assert ack.largest == 2

    # A later arrival bridges two existing ranges.
    tracker.on_packet_received(4, 0.0, True)
    ack = tracker.build_ack(0.0)
    assert ack is not None
    assert ack.ranges == ((4, 4), (0, 2))
    tracker.on_packet_received(3, 0.0, True)
    ack = tracker.build_ack(0.0)
    assert ack is not None
    assert ack.ranges == ((0, 4),)


def test_should_send_ack_only_after_ack_eliciting_packet() -> None:
    tracker = AckTracker()
    assert tracker.should_send_ack() is False
    tracker.on_packet_received(0, 0.0, False)
    assert tracker.should_send_ack() is False
    tracker.on_packet_received(1, 0.0, True)
    assert tracker.should_send_ack() is True
    tracker.on_ack_sent()
    assert tracker.should_send_ack() is False
    tracker.on_packet_received(2, 0.0, False)
    assert tracker.should_send_ack() is False
    tracker.on_packet_received(3, 0.0, True)
    assert tracker.should_send_ack() is True


def test_build_ack_returns_none_when_nothing_received() -> None:
    tracker = AckTracker()
    assert tracker.build_ack(1.0) is None
    # A non-ack-eliciting packet still counts as received.
    tracker.on_packet_received(0, 0.0, False)
    assert tracker.build_ack(1.0) is not None


def test_build_ack_keeps_at_most_16_newest_ranges() -> None:
    tracker = AckTracker()
    pns = list(range(0, 40, 2))
    _receive(tracker, pns)
    ack = tracker.build_ack(0.0)
    assert ack is not None
    assert len(ack.ranges) == 16
    assert ack.ranges == tuple((pn, pn) for pn in reversed(pns[-16:]))
    assert ack.largest == 38
    assert ack.ranges[0][1] == ack.largest
    assert all(b[1] < a[0] - 1 for a, b in zip(ack.ranges, ack.ranges[1:], strict=False))


def test_delay_us_uses_arrival_time_of_largest_pn() -> None:
    tracker = AckTracker()
    tracker.on_packet_received(5, 1.0, True)
    tracker.on_packet_received(6, 2.5, True)
    tracker.on_packet_received(2, 9.0, True)
    ack = tracker.build_ack(3.0)
    assert ack is not None
    assert ack.largest == 6
    assert ack.delay_us == int((3.0 - 2.5) * 1_000_000) == 500_000
    assert isinstance(ack.delay_us, int)


def test_delay_us_is_never_negative() -> None:
    tracker = AckTracker()
    tracker.on_packet_received(1, 5.0, True)
    ack = tracker.build_ack(1.0)
    assert ack is not None
    assert ack.delay_us == 0
