# seed 206

- Seed: `206`
- Replay: `python tools/soak.py --seed 206`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.010852
  - dup = 0.015655
  - streams = 1
  - nbytes per stream = 779368
  - encrypt = True
- Reason reported by the soak: `incomplete after 84.6s (508826 of 779368 bytes delivered)`
- State at the failure: {"delivered": 508826, "expected": 779368, "finished": 0, "last_delivery": null, "t": 84.58657256385995}
- What the run really needs: `idle_timeout=300.0`, the setting every other lossy simulator test uses
  (`tests/sim/test_r3_bulk.py`, `test_r7_blackhole.py`, `test_r8_dup_reorder.py` all set
  `IDLE_TIMEOUT = 300.0`). With that one change this seed **complete byte-exact at t=101.0s, worst gap 54.8s, when idle_timeout=300s**.
- Owner guess: **E** (harness/config, my own `tools/soak.py`) - **not C**, even though the task's
  rule maps "stall, PTO or cwnd" to C. Evidence: (1) the tool built `Config(encrypt=True)` and so
  inherited the default `idle_timeout=30.0`; (2) at 20 % loss the PTO backoff is
  `pto_interval * 2**min(pto_count, 6)` (spec 03 section 6), which is easily longer than 30 s, so
  the transfer dies of *idle timeout* while 9600 bytes are still in flight (seed 206: client
  `closed=True, in_flight=9600, pto_count=4`); (3) with `idle_timeout=300` the same seed finishes
  byte-exact. Secondary E point: the 60 s stall watchdog cannot tell a spec-legal backoff gap
  (up to ~64x `pto_interval`) from a real deadlock, so it should scale with the current PTO
  interval instead of being a fixed 60 s.

## Last 30 qlog lines before the failure
````text
client t=31.351 packet_received {"pn": 445, "size": 102}
client t=31.376 metrics {"bytes_in_flight": 1200, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=31.376 packet_received {"pn": 446, "size": 102}
client t=31.376 metrics {"bytes_in_flight": 2400, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=31.376 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 575, "size": 1200, "stream_ids": [0]}
server t=31.401 packet_received {"pn": 575, "size": 1200}
server t=31.401 stream_data {"fin": false, "nbytes": 3477, "stream_id": 0}
server t=31.401 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 447, "size": 102, "stream_ids": []}
client t=33.484 metrics {"bytes_in_flight": 3600, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=33.484 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 576, "size": 1200, "stream_ids": [0]}
client t=33.484 metrics {"bytes_in_flight": 4800, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=33.484 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 577, "size": 1200, "stream_ids": [0]}
server t=33.509 packet_received {"pn": 576, "size": 1200}
server t=33.509 stream_data {"fin": false, "nbytes": 4636, "stream_id": 0}
server t=33.509 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 448, "size": 102, "stream_ids": []}
server t=33.534 packet_received {"pn": 577, "size": 1200}
server t=33.534 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
server t=33.534 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 449, "size": 102, "stream_ids": []}
client t=37.699 metrics {"bytes_in_flight": 6000, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=37.699 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 578, "size": 1200, "stream_ids": [0]}
client t=37.699 metrics {"bytes_in_flight": 7200, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=37.699 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 579, "size": 1200, "stream_ids": [0]}
client t=54.562 metrics {"bytes_in_flight": 8400, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=54.562 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 580, "size": 1200, "stream_ids": [0]}
client t=54.562 metrics {"bytes_in_flight": 9600, "cwnd": 2400, "smoothed_rtt": 0.3046514070181021, "ssthresh": 2400}
client t=54.562 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 581, "size": 1200, "stream_ids": [0]}
server t=54.587 packet_received {"pn": 580, "size": 1200}
server t=54.587 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 450, "size": 102, "stream_ids": []}
client t=84.562 connection_closed {"error_code": 256, "reason": "idle timeout"}
server t=84.587 connection_closed {"error_code": 256, "reason": "idle timeout"}
````
