# seed 398

- Seed: `398`
- Replay: `python tools/soak.py --seed 398`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.014763
  - dup = 0.002624
  - streams = 4
  - nbytes per stream = 603961
  - encrypt = True
- Reason reported by the soak: `client: in_flight 4800 over limit 3813 (cwnd 2613, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 2613, "in_flight": 4800, "limit": 3813, "outstanding": 2400, "pto": 0, "t": 92.67931770107752}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 4800 <= 6213 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=92.355 metrics {"bytes_in_flight": 2400, "cwnd": 4625, "smoothed_rtt": 0.07551980081374562, "ssthresh": 2456}
client t=92.355 packet_received {"pn": 1246, "size": 102}
server t=92.355 packet_received {"pn": 1561, "size": 1200}
server t=92.355 stream_data {"fin": false, "nbytes": 1159, "stream_id": 12}
client t=92.355 metrics {"bytes_in_flight": 3600, "cwnd": 4625, "smoothed_rtt": 0.07551980081374562, "ssthresh": 2456}
client t=92.355 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1563, "size": 1200, "stream_ids": [4]}
server t=92.355 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1247, "size": 102, "stream_ids": []}
server t=92.380 packet_received {"pn": 1563, "size": 1200}
server t=92.380 stream_data {"fin": false, "nbytes": 1159, "stream_id": 4}
server t=92.380 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1248, "size": 102, "stream_ids": []}
client t=92.405 metrics {"bytes_in_flight": 1200, "cwnd": 5227, "smoothed_rtt": 0.07232982571202884, "ssthresh": 2456}
client t=92.405 packet_received {"pn": 1248, "size": 102}
client t=92.405 metrics {"bytes_in_flight": 2400, "cwnd": 5227, "smoothed_rtt": 0.07232982571202884, "ssthresh": 2456}
client t=92.405 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1564, "size": 1200, "stream_ids": [8]}
client t=92.405 metrics {"bytes_in_flight": 3600, "cwnd": 5227, "smoothed_rtt": 0.07232982571202884, "ssthresh": 2456}
client t=92.405 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1565, "size": 1200, "stream_ids": [12]}
client t=92.405 metrics {"bytes_in_flight": 4800, "cwnd": 5227, "smoothed_rtt": 0.07232982571202884, "ssthresh": 2456}
client t=92.405 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1566, "size": 1200, "stream_ids": [0]}
client t=92.411 metrics {"bytes_in_flight": 3600, "cwnd": 2613, "smoothed_rtt": 0.07232982571202884, "ssthresh": 2613}
server t=92.654 packet_received {"pn": 1566, "size": 1200}
client t=92.654 metrics {"bytes_in_flight": 4800, "cwnd": 2613, "smoothed_rtt": 0.07232982571202884, "ssthresh": 2613}
client t=92.654 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1567, "size": 1200, "stream_ids": [0]}
client t=92.654 metrics {"bytes_in_flight": 6000, "cwnd": 2613, "smoothed_rtt": 0.07232982571202884, "ssthresh": 2613}
client t=92.654 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1568, "size": 1200, "stream_ids": [4]}
server t=92.654 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1249, "size": 102, "stream_ids": []}
server t=92.679 packet_received {"pn": 1567, "size": 1200}
server t=92.679 stream_data {"fin": false, "nbytes": 2318, "stream_id": 0}
server t=92.679 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1250, "size": 102, "stream_ids": []}
client t=92.679 metrics {"bytes_in_flight": 4800, "cwnd": 2613, "smoothed_rtt": 0.09763797069840313, "ssthresh": 2613}
client t=92.679 packet_received {"pn": 1249, "size": 102}
````
