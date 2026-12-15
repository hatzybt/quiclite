# ADR 0011: Concurrent stream cap and highest-offset connection receive window

- Date: 2026-12-15
- Author: code audit follow-up (role A / B)
- Status: accepted

## Context
Two stream-layer DoS and liveness bugs were identified during the Stage 1 adversarial audit:

1. **STREAM-04 (Zero-byte stream flood DoS):** `StreamManager` had no limit on the number of
   streams a peer could open. Empty `STREAM` frames (`offset=0, data=b"", fin=False`) consumed
   0 bytes of `conn_recv_window` while allocating permanent `_StreamState` entries unboundedly.
2. **STREAM-05 (Multi-stream `conn_recv_window` out-of-order deadlock):** `conn_recv_window`
   previously counted only received `buffered_bytes()` rather than highest received offsets.
   When multiple streams each lost offset 0 and received out-of-order segments that filled
   `conn_recv_window`, every subsequent offset-0 retransmission raised `ReceiveWindowExceeded`
   and the connection permanently deadlocked.

## Decision
1. **Add `Config.max_concurrent_streams: int = 256`** (`docs/spec/02-contracts.md` and
   `src/quiclite/core/interfaces.py`). In `StreamManager.on_stream_frame()` and `check_frames()`,
   reject frames that would create a new stream once `len(self._streams) >= max_concurrent_streams`
   by raising `ReceiveWindowExceeded` (consistent with QUIC-lite's drop-on-limit model).
2. **Switch connection receive-window accounting to RFC 9000 `MAX_DATA` highest-offset style**
   (`docs/spec/03-algorithms.md` section 5): each `RecvStream` tracks `highest_offset` and reports
   `window_used() = highest_offset - read_offset`. `StreamManager` maintains `sum(window_used())`
   in O(1) against `Config.conn_recv_window`.
   - Out-of-order segments reserve the gap bytes upfront (zero window overshoot).
   - Retransmissions that fill an existing gap (`offset + len(data) <= highest_offset`) consume
     **0** additional connection window and can never be blocked by a full `conn_recv_window`.
3. Update `tests/unit/streams/test_manager_recv.py::test_connection_window_error_stores_nothing`
   to reflect highest-offset accounting (`4 + 6 = 10` bytes reserved by the two OOO frames).

## Consequences
- Zero-byte stream floods are bounded at `Config.max_concurrent_streams` (default 256).
- Multi-stream out-of-order loss can never deadlock `conn_recv_window`.
- All frozen method signatures in `tests/unit/test_contracts_frozen.py` remain unchanged (`Config`
  receives only a defaulted keyword field).

## How to check it by hand
```bash
pytest tests/unit/streams -q
```
Expect all stream tests to pass, including `test_stream04_max_concurrent_streams_blocks_zero_byte_flood`
and `test_stream05_multi_stream_ooo_highest_offset_never_deadlocks`.
