"""Recovery: deep RFC 9002 module owning sent packets, RTT, loss detection, PTO & NewReno."""
from __future__ import annotations

from collections import deque
from collections.abc import Sequence

from quiclite.core.interfaces import AckResult, Config, SentPacket
from quiclite.wire.frames import AckFrame, Frame

# docs/spec/03-algorithms.md sections 1 & 7: constants used by loss detection and NewReno.
K_INITIAL_RTT = 0.333
K_PACKET_THRESHOLD = 3
K_TIME_THRESHOLD = 9 / 8
K_GRANULARITY = 0.001  # seconds
MAX_PTO_BACKOFF_EXP = 6
MAX_LOST_PNS = 10_000
PTO_PROBE_PACKETS = 2


class Recovery:
    """Sent-packet table, RTT estimator, loss detection, PTO timers, and NewReno CC."""

    bytes_in_flight: int
    cwnd: int
    ssthresh: float
    smoothed_rtt: float
    rttvar: float
    min_rtt: float
    latest_rtt: float
    has_rtt_sample: bool
    spurious_losses: int
    lost_pns: deque[int]

    def __init__(self, config: Config) -> None:
        self.config = config
        self.max_datagram_size = config.max_datagram_size
        self.min_cwnd = 2 * config.max_datagram_size
        self.cwnd = config.initial_cwnd_packets * config.max_datagram_size
        self.ssthresh = float("inf")
        self.recovery_start_time: float | None = None

        self.latest_rtt = 0.0
        self.min_rtt = 0.0
        self.smoothed_rtt = K_INITIAL_RTT
        self.rttvar = K_INITIAL_RTT / 2
        self.has_rtt_sample = False

        self._sent: dict[int, SentPacket] = {}
        self.bytes_in_flight = 0
        self.largest_acked = -1
        self.largest_sent_pn = -1
        self.last_ack_eliciting_time: float | None = None
        self.loss_time: float | None = None
        self.pto_count = 0
        self._probes_due = 0
        self.spurious_losses = 0
        self.lost_pns = deque(maxlen=MAX_LOST_PNS)
        self._lost_min: int | None = None
        self._lost_max: int | None = None

    @property
    def probe_needed(self) -> bool:
        """True while PTO probe packets remain to be sent (read-only)."""
        return self._probes_due > 0

    def consume_probe(self) -> None:
        """Record that one PTO probe packet has been emitted."""
        if self._probes_due > 0:
            self._probes_due -= 1

    def loss_reason(self, pn: int) -> str:
        """qlog reason for one lost packet (spec 03 §6 step 5, spec 02 qlog table)."""
        if self.largest_acked - pn >= K_PACKET_THRESHOLD:
            return "packet_threshold"
        return "time_threshold"

    def _add_sent(self, pkt: SentPacket) -> None:
        """Insert ``pkt`` into the sent table, maintaining ``bytes_in_flight``."""
        self._pop_sent(pkt.pn)
        self._sent[pkt.pn] = pkt
        if pkt.in_flight:
            self.bytes_in_flight += pkt.size

    def _pop_sent(self, pn: int) -> SentPacket | None:
        """Remove ``pn`` from the sent table, maintaining ``bytes_in_flight``."""
        pkt = self._sent.pop(pn, None)
        if pkt is not None and pkt.in_flight:
            self.bytes_in_flight -= pkt.size
        return pkt

    def _update_rtt(self, latest: float, ack_delay: float) -> None:
        """Fold one RTT sample into the estimator (spec 03 §6 steps 1 and 2)."""
        if latest < 0.0:
            return
        self.latest_rtt = latest
        if not self.has_rtt_sample:
            self.min_rtt = latest
            self.smoothed_rtt = latest
            self.rttvar = latest / 2
            self.has_rtt_sample = True
            return
        self.min_rtt = min(self.min_rtt, latest)
        clamped_delay = max(0.0, min(ack_delay, self.config.max_ack_delay))
        adjusted = latest - clamped_delay if latest >= self.min_rtt + clamped_delay else latest
        self.rttvar = 3 / 4 * self.rttvar + 1 / 4 * abs(self.smoothed_rtt - adjusted)
        self.smoothed_rtt = 7 / 8 * self.smoothed_rtt + 1 / 8 * adjusted

    def _cc_on_acked(self, packets: Sequence[SentPacket]) -> None:
        """NewReno window growth for newly acked in-flight packets (spec 03 §7)."""
        for packet in packets:
            if not packet.in_flight:
                continue
            if (
                self.recovery_start_time is not None
                and packet.time_sent <= self.recovery_start_time
            ):
                continue
            if self.cwnd < self.ssthresh:
                self.cwnd += packet.size
            else:
                self.cwnd += self.max_datagram_size * packet.size // self.cwnd

    def _cc_on_lost(self, packets: Sequence[SentPacket], now: float) -> None:
        """NewReno window cut: at most one halving per recovery flight (ADR 0008)."""
        in_flight = [packet for packet in packets if packet.in_flight]
        if not in_flight:
            return
        largest_lost_sent = max(packet.time_sent for packet in in_flight)
        if self.recovery_start_time is None or largest_lost_sent > self.recovery_start_time:
            self.recovery_start_time = now
            self.ssthresh = max(self.cwnd // 2, self.min_cwnd)
            self.cwnd = int(self.ssthresh)

    def on_packet_sent(
        self, pn: int, now: float, size: int, ack_eliciting: bool, frames: Sequence[Frame]
    ) -> None:
        """Store ack-eliciting packets only (spec 03 section 6, step 3)."""
        if size < 0:
            raise ValueError(f"packet size must be non-negative: {size}")
        self.largest_sent_pn = max(self.largest_sent_pn, pn)
        if not ack_eliciting:
            return
        self._add_sent(
            SentPacket(
                pn=pn,
                time_sent=now,
                size=size,
                ack_eliciting=True,
                frames=list(frames),
            )
        )
        self.last_ack_eliciting_time = now

    def on_ack_received(self, ack: AckFrame, now: float) -> AckResult:
        """acked = newly acked packets; lost = packets newly declared lost by this ACK."""
        self._count_spurious(ack)
        acked = sorted(
            (
                pkt
                for pkt in self._sent.values()
                if any(start <= pkt.pn <= end for start, end in ack.ranges)
            ),
            key=lambda pkt: pkt.pn,
        )
        if not acked:
            return AckResult([], [])

        for pkt in acked:
            if pkt.pn == ack.largest:
                self._update_rtt(now - pkt.time_sent, ack.delay_us / 1e6)
                break

        for pkt in acked:
            self._pop_sent(pkt.pn)
        self.largest_acked = max(self.largest_acked, acked[-1].pn)

        self._cc_on_acked(acked)
        lost = self.detect_lost(now)
        self.pto_count = 0
        return AckResult(acked, lost)

    def _record_lost_packets(self, lost: list[SentPacket], now: float) -> None:
        """Remove lost packets from flight, record for spurious-loss tracking, and notify CC."""
        for pkt in lost:
            self._pop_sent(pkt.pn)
            self.lost_pns.append(pkt.pn)
            self._lost_min = pkt.pn if self._lost_min is None else min(self._lost_min, pkt.pn)
            self._lost_max = pkt.pn if self._lost_max is None else max(self._lost_max, pkt.pn)
        self._cc_on_lost(lost, now)

    def detect_lost(self, now: float) -> list[SentPacket]:
        """Packet- and time-threshold loss detection (spec 03 section 6, step 5)."""
        rtt = max(self.smoothed_rtt, self.latest_rtt)
        loss_delay = max(K_TIME_THRESHOLD * rtt, K_GRANULARITY)
        lost: list[SentPacket] = []
        waiting_until: list[float] = []

        older = sorted(
            (pkt for pkt in self._sent.values() if pkt.pn <= self.largest_acked),
            key=lambda pkt: pkt.pn,
        )
        for pkt in older:
            if (
                self.largest_acked - pkt.pn >= K_PACKET_THRESHOLD
                or pkt.time_sent + loss_delay <= now
            ):
                lost.append(pkt)
            else:
                waiting_until.append(pkt.time_sent + loss_delay)

        if lost:
            self._record_lost_packets(lost, now)
        self.loss_time = min(waiting_until) if waiting_until else None
        return lost

    def _count_spurious(self, ack: AckFrame) -> None:
        """Count pns this ACK covers that were already declared lost (spec 03 step 8)."""
        if not self.lost_pns or self._lost_min is None or self._lost_max is None or not ack.ranges:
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

    def on_timeout(self, now: float) -> list[SentPacket]:
        """Time-threshold losses if loss_time is due; else a PTO (arms probe credits)."""
        if self.loss_time is not None:
            if self.loss_time <= now:
                return self.detect_lost(now)
            return []
        deadline = self.next_timeout()
        if deadline is None or now < deadline:
            return []
        self.pto_count += 1
        self._probes_due = PTO_PROBE_PACKETS
        return []

    def next_timeout(self) -> float | None:
        """Loss timer if armed, else the PTO deadline (spec 03 section 6, step 6)."""
        if self.loss_time is not None:
            return self.loss_time
        if not any(pkt.ack_eliciting for pkt in self._sent.values()):
            return None
        last_sent = self.last_ack_eliciting_time
        if last_sent is None:
            return None
        pto_interval = (
            self.smoothed_rtt
            + max(4 * self.rttvar, K_GRANULARITY)
            + self.config.max_ack_delay
        )
        return last_sent + pto_interval * 2.0 ** min(self.pto_count, MAX_PTO_BACKOFF_EXP)

    def can_send(self, size: int) -> bool:
        """True when ``size`` bytes still fit inside the congestion window."""
        return self.bytes_in_flight + size <= self.cwnd
