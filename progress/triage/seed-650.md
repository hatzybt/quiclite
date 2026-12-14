# seed 650

- Seed: `650`
- Replay: `python tools/soak.py --seed 650`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.033603
  - dup = 0.009516
  - streams = 1
  - nbytes per stream = 357442
  - encrypt = True
- Reason reported by the soak: `client: in_flight 4800 over limit 4378 (cwnd 3178, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 3178, "in_flight": 4800, "limit": 4378, "outstanding": 2400, "pto": 0, "t": 15.530737836767557}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 4800 <= 6778 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
server t=15.260 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
server t=15.260 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 191, "size": 102, "stream_ids": []}
server t=15.285 packet_received {"pn": 254, "size": 1200}
server t=15.285 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
client t=15.285 metrics {"bytes_in_flight": 4800, "cwnd": 5622, "smoothed_rtt": 0.07209412943174723, "ssthresh": 2740}
client t=15.285 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 256, "size": 1200, "stream_ids": [0]}
server t=15.285 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 192, "size": 102, "stream_ids": []}
server t=15.310 packet_received {"pn": 256, "size": 1200}
server t=15.310 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 193, "size": 102, "stream_ids": []}
client t=15.310 metrics {"bytes_in_flight": 2400, "cwnd": 6122, "smoothed_rtt": 0.07245736325277896, "ssthresh": 2740}
client t=15.310 packet_received {"pn": 192, "size": 102}
client t=15.310 metrics {"bytes_in_flight": 3600, "cwnd": 6122, "smoothed_rtt": 0.07245736325277896, "ssthresh": 2740}
client t=15.310 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 257, "size": 1200, "stream_ids": [0]}
client t=15.310 metrics {"bytes_in_flight": 4800, "cwnd": 6122, "smoothed_rtt": 0.07245736325277896, "ssthresh": 2740}
client t=15.310 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 258, "size": 1200, "stream_ids": [0]}
client t=15.310 metrics {"bytes_in_flight": 6000, "cwnd": 6122, "smoothed_rtt": 0.07245736325277896, "ssthresh": 2740}
client t=15.310 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 259, "size": 1200, "stream_ids": [0]}
client t=15.335 metrics {"bytes_in_flight": 3600, "cwnd": 3178, "smoothed_rtt": 0.06965019284618168, "ssthresh": 3178}
client t=15.335 packet_received {"pn": 193, "size": 102}
server t=15.506 packet_received {"pn": 259, "size": 1200}
client t=15.506 metrics {"bytes_in_flight": 4800, "cwnd": 3178, "smoothed_rtt": 0.06965019284618168, "ssthresh": 3178}
client t=15.506 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 260, "size": 1200, "stream_ids": [0]}
client t=15.506 metrics {"bytes_in_flight": 6000, "cwnd": 3178, "smoothed_rtt": 0.06965019284618168, "ssthresh": 3178}
client t=15.506 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 261, "size": 1200, "stream_ids": [0]}
server t=15.506 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 194, "size": 102, "stream_ids": []}
server t=15.531 packet_received {"pn": 260, "size": 1200}
server t=15.531 stream_data {"fin": false, "nbytes": 2318, "stream_id": 0}
server t=15.531 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 195, "size": 102, "stream_ids": []}
client t=15.531 metrics {"bytes_in_flight": 4800, "cwnd": 3178, "smoothed_rtt": 0.08859366106145697, "ssthresh": 3178}
client t=15.531 packet_received {"pn": 194, "size": 102}
````
