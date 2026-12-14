# seed 651

- Seed: `651`
- Replay: `python tools/soak.py --seed 651`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.014946
  - dup = 0.003857
  - streams = 4
  - nbytes per stream = 943060
  - encrypt = True
- Reason reported by the soak: `client: in_flight 6000 over limit 4800 (cwnd 3600, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 3600, "in_flight": 6000, "limit": 4800, "outstanding": 2400, "pto": 0, "t": 192.26032130494693}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 6000 <= 7200 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=192.078 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 4054, "size": 1200, "stream_ids": [0]}
server t=192.078 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3246, "size": 102, "stream_ids": []}
server t=192.103 packet_received {"pn": 4052, "size": 1200}
server t=192.103 stream_data {"fin": false, "nbytes": 1159, "stream_id": 8}
server t=192.103 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3247, "size": 102, "stream_ids": []}
server t=192.103 packet_received {"pn": 4054, "size": 1200}
server t=192.103 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
server t=192.103 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3248, "size": 102, "stream_ids": []}
client t=192.128 metrics {"bytes_in_flight": 1200, "cwnd": 6063, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3125}
client t=192.128 packet_received {"pn": 3248, "size": 102}
client t=192.128 metrics {"bytes_in_flight": 2400, "cwnd": 6063, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3125}
client t=192.128 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 4055, "size": 1200, "stream_ids": [4]}
client t=192.128 metrics {"bytes_in_flight": 3600, "cwnd": 6063, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3125}
client t=192.128 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 4056, "size": 1200, "stream_ids": [8]}
client t=192.128 metrics {"bytes_in_flight": 4800, "cwnd": 6063, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3125}
client t=192.128 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 4057, "size": 1200, "stream_ids": [12]}
client t=192.128 metrics {"bytes_in_flight": 6000, "cwnd": 6063, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3125}
client t=192.128 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 4058, "size": 1200, "stream_ids": [0]}
client t=192.135 metrics {"bytes_in_flight": 4800, "cwnd": 3600, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3031}
server t=192.235 packet_received {"pn": 4057, "size": 1200}
server t=192.235 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3249, "size": 102, "stream_ids": []}
server t=192.260 packet_received {"pn": 4058, "size": 1200}
server t=192.260 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
client t=192.260 metrics {"bytes_in_flight": 6000, "cwnd": 3600, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3031}
client t=192.260 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 4059, "size": 1200, "stream_ids": [12]}
client t=192.260 metrics {"bytes_in_flight": 7200, "cwnd": 3600, "smoothed_rtt": 0.0508634311450904, "ssthresh": 3031}
client t=192.260 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 4060, "size": 1200, "stream_ids": [4]}
server t=192.260 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 3250, "size": 102, "stream_ids": []}
client t=192.260 metrics {"bytes_in_flight": 6000, "cwnd": 3600, "smoothed_rtt": 0.06108494335808895, "ssthresh": 3031}
client t=192.260 packet_received {"pn": 3249, "size": 102}
````
