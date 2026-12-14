# ADR 0006: Datagram size and CRYPTO after the handshake

- Date: 2026-12-14
- Author: role A (task A-W5-80, from the E-W5-03 soak findings)
- Status: accepted

## Context
The 1,000-seed soak found two sender defects that no existing test covered:

1. **Datagrams of 1208 bytes** although `Config.max_datagram_size` is 1200 (soak seed 4, t=17.0 s,
   pn 431; also seed 70). Cause: `StreamManager.oldest_unacked(max_bytes)` - used for the PTO tail
   probe - limits the STREAM *payload* to `max_bytes` but not the frame header (type + stream id +
   offset + length varints), so the frame was 1167 + 8 = 1175 bytes and the sealed datagram
   17 + 16 + 1175 = 1208.
2. **CRYPTO frames sent after the handshake completed** (soak seed 56, client pn 19, t=3.3 s,
   `frames ['CRYPTO']`). Cause: `_route_lost` re-queued lost CRYPTO frames and `_handle_frame`
   accepted late CRYPTO, so a handshake hello that was declared lost after completion restarted
   HANDSHAKE traffic. Per spec section 3 step 3c, CRYPTO is emitted before the `can_send` gate, so
   those packets also broke the congestion-window rule on paper.

## Decision
1. `Connection._fit_stream_frame(frame, max_bytes)` trims a repeated stream range so that its
   **encoded** size (header included) fits the packet budget. A trimmed range never carries FIN,
   because the FIN belongs with the last byte only. If no room is left, the probe falls back to
   `PingFrame`.
2. CRYPTO is a handshake-only frame:
   - handshake completion (`_maybe_handshake_done`) clears `crypto_queue`;
   - `_route_lost` does not re-queue lost CRYPTO frames after completion;
   - `_handle_frame` ignores received CRYPTO frames after completion (a repeated or injected hello
     must not queue new CRYPTO);
   - the send loop (section 3 step 3c) only emits queued CRYPTO while the handshake is incomplete,
     and only frames that fit the remaining budget.
3. `docs/spec/03-algorithms.md` section 3 steps 3a, 3c and 3e now say so explicitly: every frame
   counts against the budget with its encoded size, and no datagram may exceed
   `config.max_datagram_size`.

## Consequences
- Role A: `src/quiclite/core/connection.py` (`_fit_stream_frame`, `_probe_frames`, `_handle_frame`,
  `_route_lost`, `_maybe_handshake_done`, send-loop step 3c) and `tests/unit/test_connection_pair.py`
  (5 new tests, 3 of which fail on the old code). `docs/spec/03-algorithms.md` section 3 updated.
- Role B: no code change. `StreamManager.oldest_unacked` still returns a payload-bounded range; the
  trim now happens at the connection boundary where the packet budget lives.
- Role E: the two tolerances that `tools/soak.py` added while these bugs were open are no longer
  needed and can be removed in a later E task: `PACKET_SLACK = 8` in `gate_violation` and
  `HANDSHAKE_EXEMPT` for HANDSHAKE-flag packets. The soak keeps passing either way.
- Measured after the fix, over the first 100 soak seeds: **0 datagrams above `max_datagram_size`**
  (previously 3 on seed 4 alone) and **no side sends more than 3 HANDSHAKE packets** (previously
  seed 56 sent CRYPTO at pn 19, after the handshake).

## How to check it by hand
1. `pytest tests/unit/test_connection_pair.py -q` - expected: all pass. To see the tests bite, stash
   `src/quiclite/core/connection.py` and run them again: `test_a_tail_probe_never_exceeds_the_max_datagram_size`,
   `test_a_stale_queued_crypto_frame_is_not_sent_after_the_handshake` and
   `test_a_lost_crypto_frame_is_not_requeued_after_the_handshake` fail.
2. `python tools/soak.py --seed 4` and `python tools/soak.py --seed 56` - expected: `0 failures out of 1`.
3. `make check` - expected: lint, types, imports and all tests green.
4. Optional, the measurement behind this ADR: wrap `Connection._emit_packet` in a script over 100
   seeds and count datagrams longer than `max_datagram_size`; expected 0.
