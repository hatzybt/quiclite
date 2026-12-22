# Chapter 2: Multi-Stream Multiplexing, Reassembly, and Flow Control

> **Owner:** Role B (Streams & Multiplexing) — Task `B-W7-01`
> **Assignment mapping:** Feeds **Chương 3 — Member B (Chi tiết cài đặt phân hệ luồng dữ liệu)**.
> **Primary sources:** `docs/spec/03-algorithms.md` §5, `docs/adr/0010-open-stream-pto-tail-probes.md`, `docs/adr/0011-stream-cap-and-highest-offset-recv-window.md`, `docs/adr/0013-architecture-deepening.md`, `src/quiclite/core/streams/manager.py`, `docs/report/profile-notes-B.md`.

---

## 1. How Streams Eliminate Head-of-Line Blocking

In TCP, the transport layer knows nothing about application messages or logical channels—it maintains one contiguous sequence number space `[0, N)`. If byte `1000` is lost, bytes `2000..10000` cannot be delivered to the application even if they belong to completely independent requests.

QUIC-lite replaces that single byte space with an arbitrary set of independent **bidirectional streams** managed by `StreamManager` (`src/quiclite/core/streams/manager.py`). Each stream $s$ has:
- its own independent send byte space (`_SendState`, offsets starting at `0`),
- its own independent receive reassembly buffer (`_RecvState`, offsets starting at `0`), and
- its own `FIN` boundary (`final_size`).

Because `STREAM` frames carry `(stream_id, offset, length, fin)`, packets belonging to stream `4` or stream `8` are reassembled and delivered to the application immediately—even while stream `0` is waiting one RTT for a lost packet to be retransmitted.

---

## 2. Internal Data Structures

### 2.1 `_SendState` (in `src/quiclite/core/streams/manager.py`, folded per ADR 0013)

`_SendState` stores unacknowledged outgoing bytes in a single compacting `bytearray` (`_data`) anchored at `_base_offset`, paired with sorted disjoint interval lists:
- `_pending`: `[[start, end), ...]` ranges waiting to be sent (either fresh writes or lost ranges re-queued by `on_lost`).
- `_retransmit`: `[[start, end), ...]` subset of `_pending` previously sent and declared lost (prioritized ahead of fresh data).
- `_acked`: `[[start, end), ...]` ranges confirmed received by peer `ACK` frames.

```text
Offset:   0         _base_offset    acked hole     pending/new       total_written
          |--- freed ---|==== in _data (bytearray) ======================|
_acked:   [0 .......... B)          [C .... D)
_pending:                                          [E .................. W)
                                    ^
                    in flight: [B .. C) and [D .. E)
```

1. **Zero-copy slicing (`pop`):** `pop(max_len)` always pops from the first interval `_pending[0]` using `memoryview(self._data)[rel_start:rel_end].tobytes()` to avoid temporary `bytearray` copies. When `chunk_end == _final_size` and `_fin_pending` is set, the frame carries `fin=True` and clears `_fin_pending`. If all data was already popped before `write(b"", fin=True)`, `pop()` emits an empty FIN-only frame `(final_size, b"", True)`.
2. **Prefix compaction (`on_acked`):** Whenever `_acked[0][0] == 0`, every byte up to `acked_prefix = min(_acked[0][1], total_written)` is permanently delivered and deleted from the front of `_data`, advancing `_base_offset`. Thus memory stays proportional to bytes in flight, not total transfer size.
3. **Selective loss re-queue (`on_lost`):** When `Recovery` declares a packet lost, `on_lost(offset, length, fin)` walks `_acked` and inserts **only the unacknowledged sub-ranges** of `[offset, offset + length)` back into `_pending`. If a lost frame carried `fin=True` and `_fin_acked` is still `False`, `_fin_pending` is restored to `True` so FIN is never lost permanently.
4. **Tail-loss probing (`oldest_unacked`, ADRs 0003, 0010, 0013):** For PTO tail probes, `StreamManager.oldest_unacked(max_bytes)` returns the lowest unacknowledged byte span sized to fit an encoded `STREAM` frame within `max_bytes` (or a FIN-only frame if all bytes are acked but FIN is not) **without modifying `_pending`**, so the original packet remains tracked in flight alongside the probe. This works on both finished (`fin=True`) and still-open (`fin=False`) streams.

### 2.2 `_RecvState` (in `src/quiclite/core/streams/manager.py`, folded per ADR 0013)

`_RecvState` reassembles arbitrary out-of-order, overlapping, or duplicated `STREAM` frames:

```text
Offset:   0        read_offset          gap        buffered OOO       highest_offset
          |-- read --|                  |          |==== seg 0 ====|   |
                     ^--- contiguous delivery stops here until gap arrives
                     |<--------- window_used = highest_offset - read_offset -------->|
```

1. **Strict validation before mutation (`on_frame`):** Rejects negative offsets, frames past `final_size`, conflicting `FIN` offsets, or a `FIN` behind already-received bytes (`highest_offset`) with `ProtocolError`. Checks `end <= read_offset + window` before storing (raising `ReceiveWindowExceeded` without mutating state).
2. **Bisect-based overlap check & merge (`_store`):** Out-of-order chunks are stored in sorted `_segments: list[tuple[int, bytes]]`. Binary search (`bisect_left`) locates overlapping/touching segments in $O(\log k)$ time. Overlapping bytes are compared byte-for-byte; any mismatch raises `ProtocolError` (corrupted or malicious peer), while identical duplicates are merged cleanly.
3. **Contiguous delivery (`read`):** Drains segments starting strictly at `read_offset`, advancing `read_offset` and shrinking `_buffered`. A fast path pops single contiguous in-order segments without building intermediate lists (from `profile-notes-B.md`). `fin=True` is emitted **exactly once** when `read_offset == final_size` (using `_fin_delivered`).

---

## 3. Loss-First + Round-Robin Fair Scheduling

`StreamManager.pop_frames(max_bytes)` packs `STREAM` frames whose total encoded wire size never exceeds `max_bytes`, using a two-phase priority scheduler:

1. **Phase 1 — Retransmissions first (`_pop_retransmits`):** Any stream with ranges in `_retransmit` (or `_fin_retransmit` set) is served first in ascending `stream_id` order. Prioritizing lost ranges minimizes tail latency and clears receive-buffer gaps quickly.
2. **Phase 2 — Round-robin fresh data (`_pop_new_round_robin`):** Remaining packet budget is distributed round-robin across streams with fresh data, advancing one chunk per stream per turn and persisting the cursor `self._rr_last` across `pop_frames()` calls. Even if stream `0` queues 10 MB before stream `4` queues 1 KB, stream `4` is never starved.
3. **Exact wire-budget accounting (`_pop_one`):** Every popped frame subtracts `1 + varint_size(stream_id) + varint_size(offset) + varint_size(len)` from the remaining budget, guaranteeing `sum(encoded_size(f)) <= max_bytes` for all datagram sizes (including large payloads needing 4- or 8-byte length varints).

---

## 4. Receive-Window Flow Control & Stream Concurrency Cap

QUIC-lite enforces three memory bounds atomically inside `StreamManager.check_frames()` before accepting any packet:

1. **Per-stream receive window (`Config.stream_recv_window`, default 256 KB):** `offset + len(data) <= read_offset + stream_recv_window`.
2. **Connection receive window (`Config.conn_recv_window`, default 1 MB — ADR 0011):** Uses RFC 9000 `MAX_DATA` **highest-offset accounting**: each stream reserves `highest_offset - read_offset` bytes upfront (including gaps). Why? Under naive buffered-byte accounting, four streams losing offset 0 could fill 100% of the connection window with out-of-order tail frames and then deadlock by rejecting the missing offset-0 frames. With highest-offset accounting, filling an already-reserved gap costs **0 extra window credit**, completely preventing multi-stream reassembly deadlocks.
3. **Concurrent stream cap & finished-stream eviction (`Config.max_concurrent_streams`, default 256 — ADR 0011 & `AUD-08`):** Unfinished streams count toward `max_concurrent_streams` to block zero-byte stream-creation floods. Once a stream has delivered its receive `FIN` and has no pending/unacked send data, `_maybe_compact()` evicts its `_StreamState` buffers from `self._streams` and keeps only its `final_size` in `_closed_recv_final_sizes` for duplicate/late-frame validation—so long-lived connections can execute unlimited sequential streams cleanly.

**Why full-window packets are dropped without an ACK:** Because QUIC-lite does not implement dynamic `MAX_DATA` / `MAX_STREAM_DATA` window-update frames, dropping an over-window packet *unacknowledged* causes the sender's recovery timer to back off and retransmit the frames once the receiving application drains `read_ready()`.

---

## 5. Worked 3-Stream Loss Example (Verified Trace)

The following trace was generated directly by `StreamManager` (`src/quiclite/core/streams/manager.py`) with three streams (`0`, `4`, `8`), each writing 40 bytes (`A*40`, `B*40`, `C*40`, `fin=True`), popped with a 25-byte frame budget:

1. **Round-robin send (3 packets, 20 payload bytes + 5 B frame header each):**
   - Packet 1: `StreamFrame(stream_id=0, offset=0, data=b"A"*20, fin=False)`
   - Packet 2: `StreamFrame(stream_id=4, offset=0, data=b"B"*20, fin=False)`
   - Packet 3: `StreamFrame(stream_id=8, offset=0, data=b"C"*20, fin=False)`
2. **Network drops Packet 1 (stream 0); Packets 2 and 3 arrive:**
   - Receiver calls `on_stream_frame()` on Packets 2 and 3, then `read_ready()`:
     ```python
     [(4, b'BBBBBBBBBBBBBBBBBBBB', False),
      (8, b'CCCCCCCCCCCCCCCCCCCC', False)]
     ```
   - **Zero HoL blocking:** Streams `4` and `8` deliver immediately despite stream `0`'s loss.
3. **Sender processes loss of Packet 1 (`on_frames_lost`) and ACKs of Packets 2 & 3 (`on_frames_acked`):**
   - Stream `0`'s `_SendState` re-inserts `[0, 20)` into `_pending` and `_retransmit`, flagging stream `0` as a retransmission.
4. **Next `pop_frames(25)` call (retransmit priority):**
   - Even though the round-robin cursor `_rr_last` is at stream `8`, Phase 1 (`_pop_retransmits`) runs first and emits:
     ```python
     [StreamFrame(stream_id=0, offset=0, data=b'AAAAAAAAAAAAAAAAAAAA', fin=False)]
     ```
5. **Retransmitted Packet 1 arrives:**
   - Receiver `read_ready()` delivers `[(0, b'AAAAAAAAAAAAAAAAAAAA', False)]` in exact order.

---

## 6. Profiling Findings & Known Limitations

- **Profiling (`docs/report/profile-notes-B.md`):** Profiling 20 MB transfers revealed two hot spots—repeated `b"".join()` list allocations in `RecvStream.read()` on every packet and `bytearray` slice copies in `SendStream.pop()`. Adding the single-segment fast path in `RecvStream.read()`, `memoryview` slicing in `SendStream.pop()`, and `bisect_left` in `RecvStream._store()` cut stream-layer CPU overhead substantially while keeping all unit and fuzz tests green.
- **Known limitations:**
  - **No `MAX_DATA` / `MAX_STREAM_DATA` / `STOP_SENDING` / `RESET_STREAM` frames:** Receive windows are fixed at connection startup (`Config`), and flow control relies on unacked packet drops rather than explicit credit advertisement.
  - **No stream prioritization weights:** All streams share equal round-robin weight (retransmissions always precede fresh data).
  - **Unbounded `_closed_recv_final_sizes` map:** Retaining `final_size` integers for evicted streams uses negligible memory for thousands of streams (~32 B each), but a production server running millions of streams on one connection would add an LRU/ID watermark.
