# seed 899

- Seed: `899`
- Replay: `python tools/soak.py --seed 899`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.038679
  - dup = 0.001824
  - streams = 2
  - nbytes per stream = 456050
  - encrypt = True
- Reason reported by the soak: `client: in_flight 6000 over limit 5732 (cwnd 4532, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 4532, "in_flight": 6000, "limit": 5732, "outstanding": 2400, "pto": 0, "t": 1.3096405068349917}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 6000 <= 8132 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=0.475 metrics {"bytes_in_flight": 7200, "cwnd": 8400, "smoothed_rtt": 0.16386718783007814, "ssthresh": 7800}
client t=0.475 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 15, "size": 1200, "stream_ids": [4]}
client t=0.475 metrics {"bytes_in_flight": 8400, "cwnd": 8400, "smoothed_rtt": 0.16386718783007814, "ssthresh": 7800}
client t=0.475 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 16, "size": 1200, "stream_ids": [0]}
server t=0.475 packet_received {"pn": 14, "size": 1200}
server t=0.475 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 9, "size": 45, "stream_ids": []}
server t=0.500 packet_received {"pn": 15, "size": 1200}
server t=0.500 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 10, "size": 45, "stream_ids": []}
server t=0.500 packet_received {"pn": 16, "size": 1200}
server t=0.500 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 11, "size": 45, "stream_ids": []}
client t=0.500 metrics {"bytes_in_flight": 3600, "cwnd": 8739, "smoothed_rtt": 0.14963378935131838, "ssthresh": 7800}
client t=0.500 packet_received {"pn": 9, "size": 45}
client t=0.500 metrics {"bytes_in_flight": 4800, "cwnd": 8739, "smoothed_rtt": 0.14963378935131838, "ssthresh": 7800}
client t=0.500 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 17, "size": 1200, "stream_ids": [0]}
client t=0.500 metrics {"bytes_in_flight": 6000, "cwnd": 8739, "smoothed_rtt": 0.14963378935131838, "ssthresh": 7800}
client t=0.500 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 18, "size": 1200, "stream_ids": [4]}
client t=0.500 metrics {"bytes_in_flight": 7200, "cwnd": 8739, "smoothed_rtt": 0.14963378935131838, "ssthresh": 7800}
client t=0.500 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 19, "size": 1200, "stream_ids": [0]}
client t=0.500 metrics {"bytes_in_flight": 8400, "cwnd": 8739, "smoothed_rtt": 0.14963378935131838, "ssthresh": 7800}
client t=0.500 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 20, "size": 1200, "stream_ids": [4]}
client t=0.525 metrics {"bytes_in_flight": 4800, "cwnd": 4532, "smoothed_rtt": 0.13717956568240358, "ssthresh": 4532}
client t=0.525 packet_received {"pn": 11, "size": 45}
server t=1.285 packet_received {"pn": 19, "size": 1200}
server t=1.285 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 12, "size": 47, "stream_ids": []}
client t=1.310 metrics {"bytes_in_flight": 3600, "cwnd": 4532, "smoothed_rtt": 0.2212371832014771, "ssthresh": 4532}
client t=1.310 packet_received {"pn": 12, "size": 47}
client t=1.310 metrics {"bytes_in_flight": 4800, "cwnd": 4532, "smoothed_rtt": 0.2212371832014771, "ssthresh": 4532}
client t=1.310 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 21, "size": 1200, "stream_ids": [4]}
client t=1.310 metrics {"bytes_in_flight": 6000, "cwnd": 4532, "smoothed_rtt": 0.2212371832014771, "ssthresh": 4532}
client t=1.310 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 22, "size": 1200, "stream_ids": [0]}
````
