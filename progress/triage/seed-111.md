# seed 111

- Seed: `111`
- Replay: `python tools/soak.py --seed 111`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.034737
  - dup = 0.005960
  - streams = 4
  - nbytes per stream = 727708
  - encrypt = True
- Reason reported by the soak: `client: in_flight 4800 over limit 4071 (cwnd 2871, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 2871, "in_flight": 4800, "limit": 4071, "outstanding": 2400, "pto": 0, "t": 180.51867686913312}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 4800 <= 6471 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
client t=179.954 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 3054, "size": 1200, "stream_ids": [12]}
client t=179.954 metrics {"bytes_in_flight": 4800, "cwnd": 4912, "smoothed_rtt": 0.11071907529159822, "ssthresh": 2400}
client t=179.954 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 3055, "size": 1200, "stream_ids": [0]}
server t=179.979 packet_received {"pn": 3054, "size": 1200}
server t=179.979 stream_data {"fin": false, "nbytes": 1159, "stream_id": 12}
server t=179.979 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2433, "size": 102, "stream_ids": []}
server t=180.004 packet_received {"pn": 3055, "size": 1200}
server t=180.004 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
server t=180.004 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2434, "size": 102, "stream_ids": []}
client t=180.029 metrics {"bytes_in_flight": 1200, "cwnd": 5743, "smoothed_rtt": 0.10625419088015058, "ssthresh": 2400}
client t=180.029 packet_received {"pn": 2434, "size": 102}
client t=180.029 metrics {"bytes_in_flight": 2400, "cwnd": 5743, "smoothed_rtt": 0.10625419088015058, "ssthresh": 2400}
client t=180.029 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 3056, "size": 1200, "stream_ids": [4]}
client t=180.029 metrics {"bytes_in_flight": 3600, "cwnd": 5743, "smoothed_rtt": 0.10625419088015058, "ssthresh": 2400}
client t=180.029 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 3057, "size": 1200, "stream_ids": [8]}
client t=180.029 metrics {"bytes_in_flight": 4800, "cwnd": 5743, "smoothed_rtt": 0.10625419088015058, "ssthresh": 2400}
client t=180.029 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 3058, "size": 1200, "stream_ids": [12]}
client t=180.048 metrics {"bytes_in_flight": 3600, "cwnd": 2871, "smoothed_rtt": 0.10625419088015058, "ssthresh": 2871}
server t=180.494 packet_received {"pn": 3058, "size": 1200}
server t=180.494 stream_data {"fin": false, "nbytes": 1159, "stream_id": 12}
client t=180.494 metrics {"bytes_in_flight": 4800, "cwnd": 2871, "smoothed_rtt": 0.10625419088015058, "ssthresh": 2871}
client t=180.494 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 3059, "size": 1200, "stream_ids": [8]}
client t=180.494 metrics {"bytes_in_flight": 6000, "cwnd": 2871, "smoothed_rtt": 0.10625419088015058, "ssthresh": 2871}
client t=180.494 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 3060, "size": 1200, "stream_ids": [0]}
server t=180.494 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2435, "size": 102, "stream_ids": []}
server t=180.519 packet_received {"pn": 3059, "size": 1200}
server t=180.519 stream_data {"fin": false, "nbytes": 1159, "stream_id": 8}
server t=180.519 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 2436, "size": 102, "stream_ids": []}
client t=180.519 metrics {"bytes_in_flight": 4800, "cwnd": 2871, "smoothed_rtt": 0.15421678910221098, "ssthresh": 2871}
client t=180.519 packet_received {"pn": 2435, "size": 102}
````
