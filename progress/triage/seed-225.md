# seed 225

- Seed: `225`
- Replay: `python tools/soak.py --seed 225`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.045355
  - dup = 0.019780
  - streams = 2
  - nbytes per stream = 468319
  - encrypt = True
- Reason reported by the soak: `client: in_flight 10800 over limit 9600 (cwnd 8400, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 8400, "in_flight": 10800, "limit": 9600, "outstanding": 2400, "pto": 0, "t": 0.271875001}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 10800 <= 12000 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 10, "size": 1200, "stream_ids": [4]}
client t=0.050 metrics {"bytes_in_flight": 13200, "cwnd": 13200, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.050 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 11, "size": 1200, "stream_ids": [0]}
server t=0.075 metrics {"bytes_in_flight": 0, "cwnd": 12059, "smoothed_rtt": 0.05000000000000001, "ssthresh": Infinity}
server t=0.075 packet_received {"pn": 1, "size": 1200}
server t=0.075 stream_data {"fin": false, "nbytes": 1156, "stream_id": 0}
server t=0.075 key_installed {}
server t=0.075 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1, "size": 39, "stream_ids": []}
client t=0.100 metrics {"bytes_in_flight": 12000, "cwnd": 14400, "smoothed_rtt": 0.05, "ssthresh": Infinity}
client t=0.100 packet_received {"pn": 1, "size": 39}
server t=0.200 packet_received {"pn": 3, "size": 1200}
server t=0.200 stream_data {"fin": false, "nbytes": 1161, "stream_id": 0}
server t=0.200 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2, "size": 41, "stream_ids": []}
server t=0.225 packet_received {"pn": 4, "size": 1200}
server t=0.225 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3, "size": 41, "stream_ids": []}
client t=0.225 metrics {"bytes_in_flight": 10800, "cwnd": 15600, "smoothed_rtt": 0.065625, "ssthresh": Infinity}
client t=0.225 packet_received {"pn": 2, "size": 41}
client t=0.247 metrics {"bytes_in_flight": 9600, "cwnd": 8400, "smoothed_rtt": 0.065625, "ssthresh": 7800}
server t=0.250 packet_received {"pn": 6, "size": 1200}
server t=0.250 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 4, "size": 43, "stream_ids": []}
client t=0.250 metrics {"bytes_in_flight": 8400, "cwnd": 8400, "smoothed_rtt": 0.082421875, "ssthresh": 7800}
client t=0.250 packet_received {"pn": 3, "size": 41}
server t=0.250 packet_received {"pn": 7, "size": 1200}
server t=0.250 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 5, "size": 43, "stream_ids": []}
server t=0.272 packet_received {"pn": 8, "size": 1200}
client t=0.272 metrics {"bytes_in_flight": 9600, "cwnd": 8400, "smoothed_rtt": 0.082421875, "ssthresh": 7800}
client t=0.272 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 12, "size": 1200, "stream_ids": [4]}
client t=0.272 metrics {"bytes_in_flight": 10800, "cwnd": 8400, "smoothed_rtt": 0.082421875, "ssthresh": 7800}
client t=0.272 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 13, "size": 1200, "stream_ids": [4]}
server t=0.272 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 6, "size": 43, "stream_ids": []}
````
