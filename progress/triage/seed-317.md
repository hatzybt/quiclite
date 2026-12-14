# seed 317

- Seed: `317`
- Replay: `python tools/soak.py --seed 317`
- Parameters (derived from the seed by `tools/soak.py: params_for`):
  - loss = 0.2
  - reorder = 0.047938
  - dup = 0.003686
  - streams = 2
  - nbytes per stream = 989521
  - encrypt = True
- Reason reported by the soak: `incomplete after 142.7s (1618020 of 1979042 bytes delivered)`
- State at the failure: {"delivered": 1618020, "expected": 1979042, "finished": 0, "last_delivery": null, "t": 142.73411629729128}
- What the run really needs: `idle_timeout=300.0`, the setting every other lossy simulator test uses
  (`tests/sim/test_r3_bulk.py`, `test_r7_blackhole.py`, `test_r8_dup_reorder.py` all set
  `IDLE_TIMEOUT = 300.0`). With that one change this seed **complete byte-exact at t=181.9s, worst gap 38.5s, when idle_timeout=300s**.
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
server t=104.864 packet_received {"pn": 1795, "size": 1200}
server t=104.864 stream_data {"fin": false, "nbytes": 3477, "stream_id": 0}
server t=104.864 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1421, "size": 102, "stream_ids": []}
client t=104.889 metrics {"bytes_in_flight": 1200, "cwnd": 2400, "smoothed_rtt": 1.2122169151929763, "ssthresh": 2400}
client t=104.889 packet_received {"pn": 1421, "size": 102}
client t=104.889 metrics {"bytes_in_flight": 2400, "cwnd": 2400, "smoothed_rtt": 1.2122169151929763, "ssthresh": 2400}
client t=104.889 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1796, "size": 1200, "stream_ids": [0]}
server t=104.914 packet_received {"pn": 1796, "size": 1200}
server t=104.914 stream_data {"fin": false, "nbytes": 1159, "stream_id": 0}
server t=104.914 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1422, "size": 102, "stream_ids": []}
client t=104.939 metrics {"bytes_in_flight": 1200, "cwnd": 3000, "smoothed_rtt": 1.0669398007938558, "ssthresh": 2400}
client t=104.939 packet_received {"pn": 1422, "size": 102}
client t=104.939 metrics {"bytes_in_flight": 2400, "cwnd": 3000, "smoothed_rtt": 1.0669398007938558, "ssthresh": 2400}
client t=104.939 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1797, "size": 1200, "stream_ids": [4]}
server t=104.964 packet_received {"pn": 1797, "size": 1200}
server t=104.964 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1423, "size": 102, "stream_ids": []}
client t=105.064 metrics {"bytes_in_flight": 0, "cwnd": 3480, "smoothed_rtt": 0.9491973256946256, "ssthresh": 2400}
client t=105.064 packet_received {"pn": 1423, "size": 102}
client t=105.064 metrics {"bytes_in_flight": 1200, "cwnd": 3480, "smoothed_rtt": 0.9491973256946256, "ssthresh": 2400}
client t=105.064 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1798, "size": 1200, "stream_ids": [4]}
client t=105.064 metrics {"bytes_in_flight": 2400, "cwnd": 3480, "smoothed_rtt": 0.9491973256946256, "ssthresh": 2400}
client t=105.064 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1799, "size": 1200, "stream_ids": [4]}
server t=112.734 packet_received {"pn": 1799, "size": 1200}
client t=112.734 metrics {"bytes_in_flight": 3600, "cwnd": 3480, "smoothed_rtt": 0.9491973256946256, "ssthresh": 2400}
client t=112.734 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1800, "size": 1200, "stream_ids": [4]}
client t=112.734 metrics {"bytes_in_flight": 4800, "cwnd": 3480, "smoothed_rtt": 0.9491973256946256, "ssthresh": 2400}
client t=112.734 packet_sent {"ack_eliciting": true, "frames": ["STREAM"], "pn": 1801, "size": 1200, "stream_ids": [0]}
server t=112.734 packet_sent {"ack_eliciting": false, "frames": ["ACK"], "pn": 1424, "size": 102, "stream_ids": []}
client t=142.734 connection_closed {"error_code": 256, "reason": "idle timeout"}
server t=142.734 connection_closed {"error_code": 256, "reason": "idle timeout"}
````
