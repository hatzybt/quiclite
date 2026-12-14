# seed 259

- Seed: `259`
- Replay: `python tools/soak.py --seed 259`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.032019
  - dup = 0.007309
  - streams = 1
  - nbytes per stream = 584472
  - encrypt = True
- Reason reported by the soak: `client: in_flight 4800 over limit 4432 (cwnd 3232, ceiling 0, pto 0)`
- State at the failure: {"ceiling": 0, "current": 3232, "in_flight": 4800, "limit": 4432, "outstanding": 2400, "pto": 0, "t": 23.91265285616161}
- Owner guess: **E** - The overshoot is exactly the two PTO probe packets that are still unacked (2400 bytes). The checker only credits probes while `pto_count > 0`, and an ACK that does not cover the probes resets `pto_count` to 0 while their bytes stay in flight. Harness/checker bug, not a sender bug: in_flight 4800 <= 6832 once the probe bytes are counted.

## Last 30 qlog lines before the failure
````text
server t=23.583 packet_received {"pn": 276, "size": 1200}
server t=23.583 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
server t=23.583 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 220, "size": 102, "stream_ids": []}
client t=23.583 metrics {"bytes_in_flight": 3600, "cwnd": 5743, "smoothed_rtt": 0.07154952329343432, "ssthresh": 2400}
client t=23.583 packet_received {"pn": 219, "size": 102}
server t=23.608 packet_received {"pn": 277, "size": 1200}
server t=23.608 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
client t=23.608 metrics {"bytes_in_flight": 4800, "cwnd": 5743, "smoothed_rtt": 0.07154952329343432, "ssthresh": 2400}
client t=23.608 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 279, "size": 1200, "stream_ids": [0]}
server t=23.608 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 221, "size": 102, "stream_ids": []}
server t=23.633 packet_received {"pn": 279, "size": 1200}
server t=23.633 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 222, "size": 102, "stream_ids": []}
client t=23.633 metrics {"bytes_in_flight": 2400, "cwnd": 6233, "smoothed_rtt": 0.07510583288175432, "ssthresh": 2400}
client t=23.633 packet_received {"pn": 221, "size": 102}
client t=23.633 metrics {"bytes_in_flight": 3600, "cwnd": 6233, "smoothed_rtt": 0.07510583288175432, "ssthresh": 2400}
client t=23.633 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 280, "size": 1200, "stream_ids": [0]}
client t=23.633 metrics {"bytes_in_flight": 4800, "cwnd": 6233, "smoothed_rtt": 0.07510583288175432, "ssthresh": 2400}
client t=23.633 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 281, "size": 1200, "stream_ids": [0]}
client t=23.633 metrics {"bytes_in_flight": 6000, "cwnd": 6233, "smoothed_rtt": 0.07510583288175432, "ssthresh": 2400}
client t=23.633 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 282, "size": 1200, "stream_ids": [0]}
client t=23.658 metrics {"bytes_in_flight": 3600, "cwnd": 3232, "smoothed_rtt": 0.07196760377153467, "ssthresh": 3232}
client t=23.658 packet_received {"pn": 222, "size": 102}
server t=23.888 packet_received {"pn": 282, "size": 1200}
client t=23.888 metrics {"bytes_in_flight": 4800, "cwnd": 3232, "smoothed_rtt": 0.07196760377153467, "ssthresh": 3232}
client t=23.888 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 283, "size": 1200, "stream_ids": [0]}
client t=23.888 metrics {"bytes_in_flight": 6000, "cwnd": 3232, "smoothed_rtt": 0.07196760377153467, "ssthresh": 3232}
client t=23.888 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 284, "size": 1200, "stream_ids": [0]}
server t=23.888 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 223, "size": 102, "stream_ids": []}
client t=23.913 metrics {"bytes_in_flight": 4800, "cwnd": 3232, "smoothed_rtt": 0.09797599130949357, "ssthresh": 3232}
client t=23.913 packet_received {"pn": 223, "size": 102}
````
