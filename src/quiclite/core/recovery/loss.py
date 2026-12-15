"""Recovery: sent-packet tracking, RTT, loss detection, PTO, congestion window (owner C)."""
from __future__ import annotations

from collections import deque
from collections.abc import Sequence

from quiclite.core.interfaces import AckResult, Config, SentPacket
from quiclite.core.recovery.newreno import NewReno
from quiclite.core.recovery.rtt import RttEstimator
from quiclite.core.recovery.sent_packets import SentPackets
from quiclite.wire.frames import AckFrame, Frame

# docs/spec/03-algorithms.md section 1: constants used by loss detection.
K_PACKET_THRESHOLD = 3
K_TIME_THRESHOLD = 9 / 8
K_GRANULARITY = 0.001  # seconds
MAX_PTO_BACKOFF_EXP = 6
# spec 03 section 6 step 8: remember the most recent lost pns to spot spurious losses.
MAX_LOST_PNS = 10_000


class Recovery:
    """RTT estimation, loss detection, PTO timers, and NewReno congestion control."""

    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    probe_needed: bool  # set True by on_timeout() on a PTO; the CALLER (Connection) clears it
    spurious_losses: int  # ACKs that covered a pn we had already declared lost
    lost_pns: deque[int]  # the last MAX_LOST_PNS pns declared lost, oldest first

    def __init__(self, config: Config) -> None:
        self.config = config
        self.bytes_in_flight = 0
        self._cc = NewReno(
            max_datagram_size=config.max_datagram_size,
            initial_cwnd_packets=config.initial_cwnd_packets,
        )
        self.cwnd = self._cc.cwnd
        self.ssthresh = self._cc.ssthresh
        self.probe_needed = False
        self._rtt = RttEstimator()
        self.smoothed_rtt = self._rtt.smoothed_rtt
        self._sent = SentPackets()
        self.largest_acked = -1
        self._largest_sent_pn = -1
        self.last_ack_eliciting_time: float | None = None
        self.loss_time: float | None = None
        self.pto_count = 0
        self.spurious_losses = 0
        self.lost_pns = deque(maxlen=MAX_LOST_PNS)
        self._lost_min: int | None = None
        self._lost_max: int | None = None

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None:
        """Store ack-eliciting packets only (spec 03 section 6, step 3)."""
        if size < 0:
            raise ValueError(f"packet size must be non-negative: {size}")
        self._largest_sent_pn = max(self._largest_sent_pn, pn)
        if not ack_eliciting:
            return
        previous = self._sent.pop(pn)
        if previous is not None and previous.in_flight:
            self.bytes_in_flight -= previous.size
        self._sent.add(
            SentPacket(
                pn=pn,
                time_sent=now,
                size=size,
                ack_eliciting=True,
                frames=list(frames),
            )
        )
        self.bytes_in_flight += size
        self.last_ack_eliciting_time = now

    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult:
        """acked = newly acked packets; lost = packets newly declared lost by this ACK."""
        # spec 03 section 6 step 8: check for spurious losses BEFORE the early return,
        # because a spurious ACK covers only pns we already dropped as lost.
        self._count_spurious(ack)
        acked = self._sent.in_ranges(ack.ranges)
        if not acked:
            return AckResult([], [])

        if any(pkt.pn == ack.largest for pkt in acked):
            sent_time = next(pkt.time_sent for pkt in acked if pkt.pn == ack.largest)
            self._rtt.update(now - sent_time, ack.delay_us / 1e6, self.config.max_ack_delay)
            self.smoothed_rtt = self._rtt.smoothed_rtt

        for pkt in acked:
            self._sent.pop(pkt.pn)
            if pkt.in_flight:
                self.bytes_in_flight -= pkt.size
        self.largest_acked = max(self.largest_acked, max(pkt.pn for pkt in acked))

        # spec 03 section 6 step 4: tell congestion control about the acks, then
        # detect new losses (which may cut the window once for this flight).
        self._cc.on_packets_acked(acked, now)
        self._sync_cwnd()
        lost = self.detect_lost(now)
        self.pto_count = 0
        return AckResult(acked, lost)

    def detect_lost(self, now: float) -> list[SentPacket]:
        """Packet- and time-threshold loss detection (spec 03 section 6, step 5).

        Only packets with ``pn <= largest_acked`` can be declared lost. A packet is
        lost when 3 newer packets were acked (packet threshold) or when it has been
        in flight for at least ``loss_delay`` (time threshold). Waiting packets arm
        ``loss_time`` to the earliest ``time_sent + loss_delay``.
        """
        rtt = max(self.smoothed_rtt, self._rtt.latest_rtt)
        loss_delay = max(K_TIME_THRESHOLD * rtt, K_GRANULARITY)
        lost: list[SentPacket] = []
        waiting_until: list[float] = []

        for pkt in self._sent.older_than_or_equal(self.largest_acked):
            if (
                self.largest_acked - pkt.pn >= K_PACKET_THRESHOLD
                or pkt.time_sent + loss_delay <= now
            ):
                lost.append(pkt)
            else:
                waiting_until.append(pkt.time_sent + loss_delay)

        for pkt in lost:
            self._sent.pop(pkt.pn)
            if pkt.in_flight:
                self.bytes_in_flight -= pkt.size

        # spec 03 section 6 step 8: remember what we declared lost (bounded deque).
        if lost:
            for pkt in lost:
                self.lost_pns.append(pkt.pn)
                self._lost_min = (
                    pkt.pn if self._lost_min is None else min(self._lost_min, pkt.pn)
                )
                self._lost_max = (
                    pkt.pn if self._lost_max is None else max(self._lost_max, pkt.pn)
                )

        if lost:
            # Many losses in one flight still cause ONE NewReno reduction.
            self._cc.on_packets_lost(lost, now)
            # C4: a NewReno cut may fall below the bytes still in flight. Keep the
            # window at least one packet above them so the simulator invariant holds.
            self._cc.cwnd = max(
                self._cc.cwnd, self.bytes_in_flight - self.config.max_datagram_size
            )
            self._sync_cwnd()

        self.loss_time = min(waiting_until) if waiting_until else None
        return sorted(lost, key=lambda pkt: pkt.pn)

    def _count_spurious(self, ack: AckFrame) -> None:
        """Count pns this ACK covers that were already declared lost (spec 03 step 8).

        A pn is counted once: it leaves ``lost_pns`` as soon as an ACK covers it, so a
        duplicated ACK cannot raise the counter twice.
        """
        if not self.lost_pns or self._lost_min is None or self._lost_max is None:
            return
        if ack.largest < self._lost_min or ack.ranges[-1][0] > self._lost_max:
            return
        still_lost: deque[int] = deque(maxlen=MAX_LOST_PNS)
        new_min: int | None = None
        new_max: int | None = None
        for pn in self.lost_pns:
            if any(start <= pn <= end for start, end in ack.ranges):
                self.spurious_losses += 1
            else:
                still_lost.append(pn)
                new_min = pn if new_min is None else min(new_min, pn)
                new_max = pn if new_max is None else max(new_max, pn)
        self.lost_pns = still_lost
        self._lost_min = new_min
        self._lost_max = new_max

    def _sync_cwnd(self) -> None:
        """Mirror NewReno's plain attributes for the rest of the connection."""
        self.cwnd = self._cc.cwnd
        self.ssthresh = self._cc.ssthresh

    def on_timeout(self, now: float) -> list[SentPacket]:
        """Time-threshold losses if loss_time is due; else a PTO (returns [], sets probe_needed)."""
        if self.loss_time is not None:
            if self.loss_time <= now:
                return self.detect_lost(now)
            return []
        deadline = self.next_timeout()
        if deadline is None or now < deadline:
            return []
        # spec 03 section 6, step 7: a PTO does not declare anything lost.
        self.pto_count += 1
        self.probe_needed = True
        return []

    def next_timeout(self) -> float | None:
        """Loss timer if armed, else the PTO deadline (spec 03 section 6, step 6)."""
        if self.loss_time is not None:
            return self.loss_time
        if not self._sent.any_ack_eliciting():
            return None
        last_sent = self.last_ack_eliciting_time
        if last_sent is None:
            return None
        pto_interval = (
            self.smoothed_rtt
            + max(4 * self._rtt.rttvar, K_GRANULARITY)
            + self.config.max_ack_delay
        )
        return last_sent + pto_interval * 2.0 ** min(self.pto_count, MAX_PTO_BACKOFF_EXP)

    def can_send(self, size: int) -> bool:
        """True when ``size`` bytes still fit inside the congestion window."""
        return self.bytes_in_flight + size <= self.cwnd
