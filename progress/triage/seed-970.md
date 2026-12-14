# seed 970

- Seed: `970`
- Replay: `python tools/soak.py --seed 970`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.026537
  - dup = 0.019559
  - streams = 4
  - nbytes per stream = 989117
  - encrypt = True
- Reason reported by the soak: `client: in_flight 4800 over limit 4543 (cwnd 3343, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 3343, "in_flight": 4800, "limit": 4543, "outstanding": 2400, "pto": 0, "t": 153.03532729452724}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 4800 <= 6943 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=152.784 packet_received {"pn": 2197, "size": 102}
server t=152.784 packet_received {"pn": 2750, "size": 1200}
server t=152.784 stream_data {"fin": false, "nbytes": 1159, "stream_id": 8}
server t=152.784 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2202, "size": 102, "stream_ids": []}
client t=152.809 metrics {"bytes_in_flight": 1200, "cwnd": 6464, "smoothed_rtt": 0.07109520386947271, "ssthresh": 2400}
client t=152.809 packet_received {"pn": 2202, "size": 102}
client t=152.809 metrics {"bytes_in_flight": 2400, "cwnd": 6464, "smoothed_rtt": 0.07109520386947271, "ssthresh": 2400}
client t=152.809 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 2752, "size": 1200, "stream_ids": [0]}
client t=152.809 metrics {"bytes_in_flight": 3600, "cwnd": 6464, "smoothed_rtt": 0.07109520386947271, "ssthresh": 2400}
client t=152.809 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 2753, "size": 1200, "stream_ids": [4]}
client t=152.809 metrics {"bytes_in_flight": 4800, "cwnd": 6464, "smoothed_rtt": 0.07109520386947271, "ssthresh": 2400}
client t=152.809 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 2754, "size": 1200, "stream_ids": [8]}
client t=152.809 metrics {"bytes_in_flight": 6000, "cwnd": 6464, "smoothed_rtt": 0.07109520386947271, "ssthresh": 2400}
client t=152.809 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 2755, "size": 1200, "stream_ids": [12]}
server t=152.834 packet_received {"pn": 2752, "size": 1200}
server t=152.834 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
server t=152.834 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2203, "size": 102, "stream_ids": []}
client t=152.859 metrics {"bytes_in_flight": 3600, "cwnd": 3343, "smoothed_rtt": 0.06845830338579004, "ssthresh": 3343}
client t=152.859 packet_received {"pn": 2203, "size": 102}
server t=153.010 packet_received {"pn": 2755, "size": 1200}
client t=153.010 metrics {"bytes_in_flight": 4800, "cwnd": 3343, "smoothed_rtt": 0.06845830338579004, "ssthresh": 3343}
client t=153.010 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 2756, "size": 1200, "stream_ids": [12]}
client t=153.010 metrics {"bytes_in_flight": 6000, "cwnd": 3343, "smoothed_rtt": 0.06845830338579004, "ssthresh": 3343}
client t=153.010 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 2757, "size": 1200, "stream_ids": [0]}
server t=153.010 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2204, "size": 102, "stream_ids": []}
server t=153.035 packet_received {"pn": 2756, "size": 1200}
server t=153.035 stream_data {"fin": false, "nbytes": 2318, "stream_id": 12}
server t=153.035 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2205, "size": 102, "stream_ids": []}
client t=153.035 metrics {"bytes_in_flight": 4800, "cwnd": 3343, "smoothed_rtt": 0.08825050952621712, "ssthresh": 3343}
client t=153.035 packet_received {"pn": 2204, "size": 102}
````
