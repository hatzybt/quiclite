# seed 479

- Seed: `479`
- Replay: `python tools/soak.py --seed 479`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.000056
  - dup = 0.011262
  - streams = 1
  - nbytes per stream = 256649
  - encrypt = True
- Reason reported by the soak: `client: in_flight 9600 over limit 9000 (cwnd 7800, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 7800, "in_flight": 9600, "limit": 9000, "outstanding": 2400, "pto": 0, "t": 1.1490000009999997}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 9600 <= 11400 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 7, "size": 1200, "stream_ids": [0]}
client t=0.050 metrics {"bytes_in_flight": 9600, "cwnd": 13200, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 8, "size": 1200, "stream_ids": [0]}
client t=0.050 metrics {"bytes_in_flight": 10800, "cwnd": 13200, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 9, "size": 1200, "stream_ids": [0]}
client t=0.050 metrics {"bytes_in_flight": 12000, "cwnd": 13200, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 10, "size": 1200, "stream_ids": [0]}
client t=0.050 metrics {"bytes_in_flight": 13200, "cwnd": 13200, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 11, "size": 1200, "stream_ids": [0]}
server t=1.049 metrics {"bytes_in_flight": 93, "cwnd": 12000, "smoothed_rtt": 0.333, "ssthresh": Infinity}
server t=1.049 packet_sent {"ack_eliciting": true, "frames": ["PING"], "pn": 1, "size": 34, "stream_ids": []}
server t=1.049 metrics {"bytes_in_flight": 127, "cwnd": 12000, "smoothed_rtt": 0.333, "ssthresh": Infinity}
server t=1.049 packet_sent {"ack_eliciting": true, "frames": ["PING"], "pn": 2, "size": 34, "stream_ids": []}
server t=1.074 packet_received {"pn": 5, "size": 1200}
server t=1.074 key_installed {}
server t=1.099 packet_received {"pn": 6, "size": 1200}
server t=1.099 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3, "size": 41, "stream_ids": []}
client t=1.099 packet_received {"pn": 2, "size": 34}
server t=1.124 packet_received {"pn": 7, "size": 1200}
server t=1.124 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 4, "size": 41, "stream_ids": []}
client t=1.124 metrics {"bytes_in_flight": 7200, "cwnd": 7800, "smoothed_rtt": 0.17800000012499997, "ssthresh": 7800}
client t=1.124 packet_received {"pn": 3, "size": 41}
server t=1.124 packet_received {"pn": 8, "size": 1200}
server t=1.124 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 5, "size": 41, "stream_ids": []}
server t=1.149 packet_received {"pn": 9, "size": 1200}
client t=1.149 metrics {"bytes_in_flight": 8400, "cwnd": 7800, "smoothed_rtt": 0.17800000012499997, "ssthresh": 7800}
client t=1.149 packet_sent {"ack_eliciting": true, "frames": ["ACK", "STREAM"], "pn": 12, "size": 1200, "stream_ids": [0]}
client t=1.149 metrics {"bytes_in_flight": 9600, "cwnd": 7800, "smoothed_rtt": 0.17800000012499997, "ssthresh": 7800}
client t=1.149 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 13, "size": 1200, "stream_ids": [0]}
server t=1.149 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 6, "size": 41, "stream_ids": []}
````
