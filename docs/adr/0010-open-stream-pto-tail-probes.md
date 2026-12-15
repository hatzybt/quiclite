# ADR 0010: Open-stream (fin=False) PTO tail probes

- Date: 2026-12-15
- Author: code audit follow-up (role A / B / C)
- Status: accepted

## Context
ADR 0003 introduced `SendStream.oldest_unacked(max_len)` so PTO probes retransmit the oldest
unacknowledged stream data or FIN when no new stream data is pending. However,
`src/quiclite/core/streams/send_stream.py` guarded `oldest_unacked()` with
`if max_len <= 0 or self._final_size is None: return None`, solely so the pre-ADR-0003 unit test
`tests/unit/test_connection_pair.py::test_probe_repeats_waiting_stream_data_before_a_ping`
(which sends `b"again"` with `fin=False` and asserted `PingFrame()` in the second probe) would not
need updating.

As a result, any open/interactive/RPC stream that writes messages without immediately setting
`fin=True` could never recover tail losses via `oldest_unacked()`, falling back to `PingFrame()`
instead of retransmitting the unacked data.

## Decision
1. Remove the `self._final_size is None` guard from `SendStream.oldest_unacked()` so open streams
   with unacked bytes participate in ADR 0003 PTO tail-loss probing identically to closed streams.
2. Update `docs/spec/03-algorithms.md` section 3 step 2e to clarify that `oldest_unacked()` applies
   to both open (`fin=False`) and finished (`fin=True`) streams (ADR 0010).
3. Update `tests/unit/test_connection_pair.py::test_probe_repeats_waiting_stream_data_before_a_ping`
   to verify that the second probe repeats the unacked `StreamFrame`, and add a companion test
   confirming `PingFrame()` is still emitted when no unacked stream data exists.

## Consequences
- Tail losses on long-lived interactive streams recover on the first PTO without waiting for FIN.
- No frozen contract signatures change.

## How to check it by hand
```bash
pytest tests/unit/streams/test_streams_audit.py tests/unit/test_connection_pair.py -q
```
Expect all tests to pass, including open-stream `oldest_unacked()` probes and `PING` fallback when
nothing is unacked.
