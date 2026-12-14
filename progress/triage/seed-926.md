# seed 926

- Seed: `926`
- Replay: `python tools/soak.py --seed 926`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.1
  - reorder = 0.039861
  - dup = 0.011590
  - streams = 1
  - nbytes per stream = 847321
  - encrypt = True
- Reason reported by the soak: `client: in_flight 4800 over limit 3653 (cwnd 2453, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 2453, "in_flight": 4800, "limit": 3653, "outstanding": 2400, "pto": 0, "t": 7.348436178183288}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 4800 <= 6053 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=7.173 metrics {"bytes_in_flight": 3600, "cwnd": 4255, "smoothed_rtt": 0.05151542040403374, "ssthresh": 4255}
client t=7.173 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 458, "size": 1200, "stream_ids": [0]}
server t=7.198 packet_received {"pn": 456, "size": 1200}
server t=7.198 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 412, "size": 102, "stream_ids": []}
server t=7.198 packet_received {"pn": 458, "size": 1200}
server t=7.198 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 413, "size": 102, "stream_ids": []}
client t=7.223 metrics {"bytes_in_flight": 1200, "cwnd": 4906, "smoothed_rtt": 0.051325992853529616, "ssthresh": 4255}
client t=7.223 packet_received {"pn": 413, "size": 102}
client t=7.223 metrics {"bytes_in_flight": 2400, "cwnd": 4906, "smoothed_rtt": 0.051325992853529616, "ssthresh": 4255}
client t=7.223 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 459, "size": 1200, "stream_ids": [0]}
client t=7.223 metrics {"bytes_in_flight": 3600, "cwnd": 4906, "smoothed_rtt": 0.051325992853529616, "ssthresh": 4255}
client t=7.223 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 460, "size": 1200, "stream_ids": [0]}
client t=7.223 metrics {"bytes_in_flight": 4800, "cwnd": 4906, "smoothed_rtt": 0.051325992853529616, "ssthresh": 4255}
client t=7.223 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 461, "size": 1200, "stream_ids": [0]}
client t=7.231 metrics {"bytes_in_flight": 3600, "cwnd": 2453, "smoothed_rtt": 0.051325992853529616, "ssthresh": 2453}
server t=7.323 packet_received {"pn": 459, "size": 1200}
client t=7.323 metrics {"bytes_in_flight": 4800, "cwnd": 2453, "smoothed_rtt": 0.051325992853529616, "ssthresh": 2453}
client t=7.323 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 462, "size": 1200, "stream_ids": [0]}
client t=7.323 metrics {"bytes_in_flight": 6000, "cwnd": 2453, "smoothed_rtt": 0.051325992853529616, "ssthresh": 2453}
client t=7.323 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 463, "size": 1200, "stream_ids": [0]}
server t=7.323 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 414, "size": 102, "stream_ids": []}
server t=7.331 packet_received {"pn": 460, "size": 1200}
server t=7.331 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 415, "size": 102, "stream_ids": []}
server t=7.335 packet_received {"pn": 461, "size": 1200}
server t=7.335 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 416, "size": 102, "stream_ids": []}
server t=7.348 packet_received {"pn": 462, "size": 1200}
server t=7.348 stream_data {"fin": false, "nbytes": 5795, "stream_id": 0}
server t=7.348 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 417, "size": 102, "stream_ids": []}
client t=7.348 metrics {"bytes_in_flight": 4800, "cwnd": 2453, "smoothed_rtt": 0.060535243746838524, "ssthresh": 2453}
client t=7.348 packet_received {"pn": 414, "size": 102}
````
