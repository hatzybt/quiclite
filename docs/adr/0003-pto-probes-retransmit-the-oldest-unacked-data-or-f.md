# ADR 0003: PTO probes retransmit the oldest unacked data or FIN

- Date: 2026-12-14
- Author: C (recovery owner), expanded with human approval for task C-W5-01
- Status: accepted

## Context
ADR-0001 item 11 says a PTO probe is unacked CRYPTO, otherwise *new* stream data, otherwise PING. That is enough while the sender has fresh bytes to send, but it cannot recover a tail loss: when the last packet in a flight is dropped (for example the FIN-only packet at the end of a transfer), there is no new data left, so every probe is a PING and the lost tail is never retransmitted. Recovery's `detect_lost()` cannot help either, because it only marks packets lost when `pn <= largest_acked`, and a tail packet has no later ACK. Rest of spec 03 section 6 and R5 therefore disagree: R5 expects the transfer to complete after the loss, while item 11 makes completion impossible.

## Decision
Keep the loss-detection rule unchanged (`pn <= largest_acked` for loss) and let a PTO probe carry the oldest unacknowledged data or FIN when no new stream data is available. A probe is a retransmission, not a loss declaration, so it must not cut `cwnd` and must not remove the original `SentPacket`.

Changes:
- `src/quiclite/core/streams/manager.py`: add `oldest_unacked(max_bytes) -> StreamFrame | None`, which picks the lowest offset over all streams and wraps the result in a `StreamFrame`; it reads send state only.
- `src/quiclite/core/streams/send_stream.py`: add a read-only helper `oldest_unacked(max_len) -> tuple[int, bytes, bool] | None` that returns the lowest offset range not yet acked (including a pending FIN when every byte is acked), without changing `_pending`, `_fin_pending` or any send state.
- `src/quiclite/core/connection.py`: in `_probe_frames()`, after CRYPTO and new stream data, fall back to `streams.oldest_unacked()` (which delegates to `SendStream`), then PING. The probe frame is a normal `StreamFrame`, so the existing `on_frames_acked` / `on_frames_lost` dedup still applies when either copy is acknowledged.
- `src/quiclite/core/recovery/loss.py`: no change to PTO arithmetic, backoff or loss detection.

## Consequences
- Role C touches `send_stream.py` and `connection.py` for C-W5-01 with the human's approval; `connection.py` is otherwise owned by A, so A should be informed in review.
- R5 (`tests/sim/test_r5_tail_loss.py`) now passes: the FIN is retransmitted on the first PTO after the link recovers, the server sees 20,000 bytes and `fin=True`, and the PTO interval still follows `last_send + srtt + max(4*rttvar, 1 ms) + max_ack_delay`, doubling on repeats.
- No contract lock changes: `Connection.close`, `Recovery.*` and `StreamManager.*` signatures stay the same.
- Slight extra traffic: after a PTO with no new data and no CRYPTO, the probe repeats the oldest unacked range instead of sending a bare PING. That is the intended tail-loss behaviour and matches RFC 9002 section 6.2.4.

## How to check it by hand
```bash
cd /home/hatzy/Projects/quiclite
python scripts/agentkit.py run -- pytest tests/sim/test_r5_tail_loss.py -q
python scripts/agentkit.py run -- make check
```
Expect `1 passed` for R5 and `make check` to end with ruff clean, mypy clean and all tests passing.
