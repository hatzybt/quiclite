# seed 810

- Seed: `810`
- Replay: `python tools/soak.py --seed 810`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.05
  - reorder = 0.002828
  - dup = 0.009775
  - streams = 1
  - nbytes per stream = 818456
  - encrypt = True
- Reason reported by the soak: `client: in_flight 10794 over limit 9600 (cwnd 8400, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 8400, "in_flight": 10794, "limit": 9600, "outstanding": 2394, "pto": 0, "t": 0.3250000010000001}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2394 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 10794 <= 11994 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 9, "size": 1200, "stream_ids": [0]}
client t=0.050 metrics {"bytes_in_flight": 12000, "cwnd": 13200, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 10, "size": 1200, "stream_ids": [0]}
client t=0.050 metrics {"bytes_in_flight": 13200, "cwnd": 13200, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 11, "size": 1200, "stream_ids": [0]}
server t=0.250 packet_received {"pn": 2, "size": 1200}
server t=0.250 key_installed {}
server t=0.250 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1, "size": 41, "stream_ids": []}
server t=0.275 packet_received {"pn": 3, "size": 1200}
server t=0.275 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2, "size": 41, "stream_ids": []}
client t=0.275 metrics {"bytes_in_flight": 12000, "cwnd": 14400, "smoothed_rtt": 0.071875000125, "ssthresh": Infinity}
client t=0.275 packet_received {"pn": 1, "size": 41}
server t=0.300 packet_received {"pn": 4, "size": 1200}
server t=0.300 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3, "size": 41, "stream_ids": []}
client t=0.300 metrics {"bytes_in_flight": 10800, "cwnd": 15600, "smoothed_rtt": 0.09414062523437501, "ssthresh": Infinity}
client t=0.300 packet_received {"pn": 2, "size": 41}
server t=0.300 packet_received {"pn": 5, "size": 1200}
server t=0.300 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 4, "size": 41, "stream_ids": []}
server t=0.325 packet_received {"pn": 6, "size": 1200}
server t=0.325 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 5, "size": 41, "stream_ids": []}
client t=0.325 metrics {"bytes_in_flight": 8400, "cwnd": 8400, "smoothed_rtt": 0.11674804720507814, "ssthresh": 8400}
client t=0.325 packet_received {"pn": 3, "size": 41}
server t=0.325 packet_received {"pn": 7, "size": 1200}
server t=0.325 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 6, "size": 41, "stream_ids": []}
server t=0.325 packet_received {"pn": 8, "size": 1200}
client t=0.325 metrics {"bytes_in_flight": 9594, "cwnd": 8400, "smoothed_rtt": 0.11674804720507814, "ssthresh": 8400}
client t=0.325 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 12, "size": 1194, "stream_ids": [0]}
client t=0.325 metrics {"bytes_in_flight": 10794, "cwnd": 8400, "smoothed_rtt": 0.11674804720507814, "ssthresh": 8400}
client t=0.325 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 13, "size": 1200, "stream_ids": [0]}
server t=0.325 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 7, "size": 41, "stream_ids": []}
````
