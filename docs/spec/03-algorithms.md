# Algorithms (pinned) - read the section for YOUR module

Plain rules, no tricks. If something here is unclear, do NOT guess: follow docs/agent/04-when-stuck.md.

## 1. Units and constants
- Time is `float` seconds. Sizes are bytes. `MAX_DATAGRAM = 1200`.
- Recovery constants: `K_PACKET_THRESHOLD = 3`, `K_TIME_THRESHOLD = 9/8`, `K_GRANULARITY = 0.001` s, `K_INITIAL_RTT = 0.333` s, `MAX_PTO_BACKOFF_EXP = 6`.
- Congestion constants: `initial cwnd = 10 * 1200 = 12000`, `min cwnd = 2 * 1200 = 2400`, `ssthresh` starts at `float("inf")`.

## 2. Key schedule and handshake (owner D; used by A)
1. Each side makes an X25519 private key from `rng.randbytes(32)` (`X25519PrivateKey.from_private_bytes`).
2. `shared = X25519(my_private, peer_public)`.
3. For each of four labels run `HKDF(algorithm=SHA256, length=N, salt=client_pub || server_pub, info=label).derive(shared)`:
   - `b"quiclite c key"` -> 16 bytes, `b"quiclite c iv"` -> 12 bytes, `b"quiclite s key"` -> 16 bytes, `b"quiclite s iv"` -> 12 bytes.
4. Client: `send_key=c key, send_iv=c iv, recv_key=s key, recv_iv=s iv`. Server: the opposite.
5. Message flow: client `start()` returns `[CryptoFrame(0, 0x01 || client_pub)]`. Server `on_crypto(ClientHello)` returns `[CryptoFrame(0, 0x02 || server_pub)]` and its `keys` are set immediately. Client `on_crypto(ServerHello)` returns `[]` and its `keys` are set.
6. A second identical ClientHello arriving at a finished server returns the SAME ServerHello again (this is how a lost ServerHello is repaired). A ClientHello with a different public key after completion is ignored (return `[]`).
7. Malformed handshake data (wrong first byte, wrong length) raises `ProtocolError`.
8. Without authentication this is open to a man-in-the-middle. That is a known limitation we document (experiment E5).

## 3. Connection: sending (owner A) - `datagrams_to_send(now)`
1. If a close is pending: emit ONE packet with a `CloseFrame` (sealed if keys are installed, plain ONE_RTT/HANDSHAKE otherwise), mark the connection closed, return it.
2. Otherwise loop (at most 20 packets per call):
   a. `frames = []`. `budget = 1200 - 17 - (16 if the packet will be sealed else 0)`. Every
      frame added below counts against this budget with its ENCODED size, header included: no
      datagram may exceed `config.max_datagram_size` (ADR 0006).
   b. Add an `AckFrame` if `ack_tracker.should_send_ack()` (then `on_ack_sent()`).
   c. If CRYPTO frames are queued AND the handshake is not complete, add those that fit the
      remaining budget; this packet uses flags HANDSHAKE (plaintext). CRYPTO is never queued,
      re-queued from a loss report, or answered after the handshake completes; completion
      clears the queue (ADR 0006).
   d. Else, if the handshake is complete and (`recovery.can_send(1200)` or `recovery.probe_needed`): add `streams.pop_frames(budget_left)`.
   e. If `probe_needed` and no ack-eliciting frame was added: add the probe content (ADR-0001 item 11, ADR 0003, ADR 0010):
      unacked CRYPTO while the handshake is incomplete, else new stream data, else the oldest
      unacked stream range (on both open `fin=False` and finished `fin=True` streams) TRIMMED so
      its encoded frame fits the budget (never FIN on a trimmed range), else a PING. Send two
      probe packets, then clear `probe_needed`.
   f. If `frames` is empty: stop the loop.
   g. Encode frames; seal when flags are ONE_RTT and `config.encrypt`; build header with the next pn; pn += 1.
   h. If the packet has an ack-eliciting frame: `recovery.on_packet_sent(pn, now, len(datagram), True, frames)`. ACK-only packets are NOT tracked.
3. The client's very first datagram (ClientHello) is padded with `PaddingFrame` to exactly 1200 bytes.
4. Data written before the handshake is complete waits in `StreamManager` (no 0-RTT).
5. Never send more than `cwnd` allows, except probes.

## 4. Connection: receiving (owner A) - `receive_datagram(data, now)`
1. `decode_packet`. `DecodeError` -> drop silently, `stats["decode_errors"] += 1`.
2. If closed: drop.
3. ONE_RTT and `config.encrypt`: no keys yet -> drop. Else `keys.open(header_bytes, pn, body)`; `AuthError` -> drop, `stats["auth_failures"] += 1`, change NO other state, keep the connection up. HANDSHAKE packets are plaintext.
4. `decode_frames(body)`. On `DecodeError`: sealed packet -> close with PROTOCOL_VIOLATION; plaintext HANDSHAKE packet -> drop silently.
5. If `ack_tracker.is_duplicate(pn)`: drop (`stats["duplicates"] += 1`), change nothing else (replay protection).
6. Handle frames in order: STREAM -> `streams.on_stream_frame`; ACK -> `recovery.on_ack_received`, then `streams.on_frames_acked(p.frames)` for each acked packet and `streams.on_frames_lost(p.frames)` plus re-queue lost CRYPTO frames for each lost packet; CRYPTO -> `handshake.on_crypto`, queue the returned frames; PING -> nothing (it is ack-eliciting); CLOSE -> emit `Closed`, mark closed.
7. If any `ReceiveWindowExceeded` is raised: drop the packet and do NOT call `on_packet_received` (so it is not acked).
8. Otherwise `ack_tracker.on_packet_received(pn, now, ack_eliciting)`.
9. After the frames: `streams.read_ready()` -> queue `StreamData` events.
10. Client emits `HandshakeDone` when `handshake.keys` appears. Server emits `HandshakeDone` when it first successfully accepts a ONE_RTT packet.

## 5. Streams (owner B)
- `SendStream`: keeps all written bytes by offset. Keeps a sorted list `pending` of `[start, end)` ranges not yet sent (new data or lost data), and a record of acked ranges. `pop(max_bytes)` takes from the FIRST pending range. `on_acked(offset, length)` marks ranges acked; `on_lost(offset, length)` puts un-acked parts back into `pending`.
- FIN: `write(..., fin=True)` fixes `final_size`. The FIN flag travels on the frame that ends at `final_size`; if all data is already sent, send an empty frame `(offset=final_size, data=b"", fin=True)`. A lost FIN is re-queued like data.
- `RecvStream`: stores out-of-order segments. `read_offset` = next byte the app has not yet received. Overlapping or duplicate bytes are trimmed (bytes before `read_offset` are ignored). If two segments overlap with DIFFERENT bytes, raise `ProtocolError`. If `final_size` is set twice with different values, raise `ProtocolError`. A frame reaching past `final_size` raises `ProtocolError`.
- `read_ready()` returns only contiguous bytes starting at `read_offset`. `fin=True` is reported exactly once, when `read_offset == final_size` (it may come with an empty `data`).
- Receive window (ADR 0011): if `offset + len(data) > read_offset + stream_recv_window`, or `sum(highest_offset - read_offset)` across all streams would pass `conn_recv_window` (RFC 9000 `MAX_DATA` highest-offset accounting so gaps reserve credit upfront and filling a gap uses 0 extra credit), or a new stream would exceed `config.max_concurrent_streams`, raise `ReceiveWindowExceeded` and store nothing.
- `pop_frames(max_bytes)`: (1) first all streams that have LOST ranges, in stream-id order; (2) then round-robin over streams with new data, one chunk per stream per turn, remembering where the round-robin stopped between calls. STREAM frame overhead is at most `1 + varint_size(stream_id) + varint_size(offset) + 2` bytes; chunk size = `min(available, max_bytes_left - overhead)`; stop when that is `<= 0`. Total encoded size must never exceed `max_bytes`.

## 6. Recovery (owner C) - RFC 9002 section 6, simplified
RTT state: `latest_rtt`, `min_rtt`, `smoothed_rtt`, `rttvar`. Before the first sample: `smoothed_rtt = K_INITIAL_RTT`, `rttvar = K_INITIAL_RTT / 2`.
1. First sample: `min_rtt = smoothed = latest`, `rttvar = latest / 2`.
2. Later samples: `min_rtt = min(min_rtt, latest)`; `ack_delay = min(ack_delay, max_ack_delay)`; `adjusted = latest - ack_delay` if `latest >= min_rtt + ack_delay` else `latest`; `rttvar = 3/4 * rttvar + 1/4 * abs(smoothed - adjusted)`; `smoothed = 7/8 * smoothed + 1/8 * adjusted`.
3. `on_packet_sent`: if `ack_eliciting`, store a `SentPacket`, `bytes_in_flight += size`, remember `last_ack_eliciting_time = now`. If not ack-eliciting: do nothing.
4. `on_ack_received(ack, now)`:
   - find newly acked = stored packets whose pn is inside any ack range. None -> return `AckResult([], [])`.
   - if `ack.largest` is among them (it is ack-eliciting by construction): take an RTT sample `now - time_sent` with `ack_delay = ack.delay_us / 1e6`.
   - remove acked; `bytes_in_flight -= size` of each; tell congestion control (section 7); `largest_acked = max(largest_acked, ack.largest)`.
   - `lost = detect_lost(now)`; `pto_count = 0`; return `AckResult(acked, lost)`.
5. `detect_lost(now)`: `loss_delay = max(9/8 * max(smoothed_rtt, latest_rtt), K_GRANULARITY)`. For each stored packet with `pn <= largest_acked`: LOST if `largest_acked - pn >= 3` or `now - time_sent >= loss_delay`; otherwise set `loss_time = min(loss_time, time_sent + loss_delay)`. Lost packets are removed, `bytes_in_flight -= size`, congestion control is told. If nothing is left waiting, `loss_time = None`.
6. `next_timeout()`: `loss_time` if set; else `None` if nothing ack-eliciting is in flight; else `last_ack_eliciting_time + pto_interval * 2**min(pto_count, MAX_PTO_BACKOFF_EXP)`, with `pto_interval = smoothed_rtt + max(4 * rttvar, K_GRANULARITY) + max_ack_delay`.
7. `on_timeout(now)`: if `loss_time` is set and `<= now`: return `detect_lost(now)`. Otherwise it is a PTO: `pto_count += 1`, `probe_needed = True`, return `[]`.
8. Count a "spurious loss" when an ACK covers a pn that was already declared lost (keep the last 10,000 lost pns).

## 7. NewReno (owner C)
- Start: `cwnd = 12000`, `ssthresh = inf`, `recovery_start_time = None`.
- On acked packets (each, only if `in_flight`): skip growth if `recovery_start_time is not None and pkt.time_sent <= recovery_start_time`. Slow start (`cwnd < ssthresh`): `cwnd += size`. Congestion avoidance: `cwnd += 1200 * size // cwnd`.
- On a loss event (any lost packets): let `largest_lost_sent = max(time_sent)`. If `recovery_start_time is None or largest_lost_sent > recovery_start_time`: `recovery_start_time = now; ssthresh = max(cwnd // 2, 2400); cwnd = ssthresh`. (Many losses in one flight = ONE reduction.)
- `can_send(size)` is `bytes_in_flight + size <= cwnd`. Invariants (test C4, ADR 0004/0005/0008): `cwnd >= 2400` always, and at the send gate non-probe sends never push `bytes_in_flight` past `cwnd` (a PTO may emit at most 2 probe packets past `cwnd`).

## 8. Close and idle (owner A)
- `close()` queues one CONNECTION_CLOSE; after it is sent the connection is closed and ignores everything. Receiving a valid CLOSE emits `Closed(code, reason)` once and closes. No draining period.
- Idle (ADR 0012, RFC 9000 §10.1): `idle_deadline = last_activity + config.idle_timeout`; `last_activity` resets on receiving any valid packet, and on sending an ack-eliciting packet only if a valid packet has been received since the previous send-side reset (so repeated PTO probes without a peer reply never extend the idle deadline). At the deadline: close silently, emit `Closed(ERR_IDLE_TIMEOUT, "idle timeout")`.
- `next_timeout()` = earliest of the recovery timeout and the idle deadline; `None` when closed.
- `handle_timeout(now)`: idle first; else `lost = recovery.on_timeout(now)` and route lost frames like step 6 of section 4.

## 9. `Connection.stats` counters
`decode_errors`, `auth_failures`, `duplicates`, `packets_sent`, `packets_received`, `spurious_losses` (copied from recovery when it changes). Unknown keys read as 0 (use a `defaultdict(int)`-like class or `.get`).
