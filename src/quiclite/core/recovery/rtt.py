"""RTT sampling helpers (owner C)."""
from __future__ import annotations

# docs/spec/03-algorithms.md section 1: initial RTT before the first sample.
K_INITIAL_RTT = 0.333


class RttEstimator:
    """RTT state from RFC 9002 section 6, simplified (spec 03, section 6)."""

    latest_rtt: float
    min_rtt: float
    smoothed_rtt: float
    rttvar: float
    has_sample: bool

    def __init__(self) -> None:
        # Before the first sample: smoothed = K_INITIAL_RTT, rttvar = K_INITIAL_RTT / 2.
        self.latest_rtt = 0.0
        self.min_rtt = 0.0
        self.smoothed_rtt = K_INITIAL_RTT  # 0.333
        self.rttvar = K_INITIAL_RTT / 2  # 0.1665
        self.has_sample = False

    def update(self, latest: float, ack_delay: float, max_ack_delay: float) -> None:
        """Fold one RTT sample into the estimator (spec 03, section 6, steps 1 and 2)."""
        if latest < 0.0:
            return
        self.latest_rtt = latest

        if not self.has_sample:
            # Step 1 - first sample: min_rtt = smoothed = latest, rttvar = latest / 2.
            self.min_rtt = latest
            self.smoothed_rtt = latest
            self.rttvar = latest / 2
            self.has_sample = True
            return

        # Step 2 - later samples. min_rtt uses the raw latest, before any ack_delay trim.
        self.min_rtt = min(self.min_rtt, latest)
        ack_delay = max(0.0, min(ack_delay, max_ack_delay))
        if latest >= self.min_rtt + ack_delay:
            adjusted = latest - ack_delay
        else:
            # Do not subtract ack_delay if that would take the sample below min_rtt.
            adjusted = latest
        self.rttvar = 3 / 4 * self.rttvar + 1 / 4 * abs(self.smoothed_rtt - adjusted)
        self.smoothed_rtt = 7 / 8 * self.smoothed_rtt + 1 / 8 * adjusted
