# Role B - Streams: src/quiclite/core/streams/

Owns: `src/quiclite/core/streams/` and `tests/unit/streams/`. Reviewed by A. Read docs/spec/03-algorithms.md section 5 before every B task. B never imports recovery or crypto; A routes acked and lost packets to you.

## Week 1 - Foundations

### B-W1-01 - SendStream
Depends on: none
Files: src/quiclite/core/streams/send_stream.py, tests/unit/streams/test_send_stream.py
Read: docs/spec/03-algorithms.md (section 5, SendStream and FIN)
Steps:
1. Design the class `SendStream(stream_id: int)` with these methods: `write(data: bytes, fin: bool = False) -> None`; `has_pending() -> bool`; `pop(max_len: int) -> tuple[int, bytes, bool] | None` (returns offset, data, fin for the first pending range, or None); `on_acked(offset: int, length: int, fin: bool) -> None`; `on_lost(offset: int, length: int, fin: bool) -> None`; `is_finished() -> bool` (all bytes and the FIN acked). Write the method list into the journal section 3.
2. Tests first: write 10 bytes, pop(4) gives offsets 0,4,8 with lengths 4,4,2; after on_lost(4, 4) the next pop returns offset 4 first; on_acked of a range means a later on_lost of the same range changes nothing; write after FIN raises ValueError; fin=True with no data gives an empty FIN pop `(offset, b"", True)` exactly once until lost; a lost FIN is popped again.
3. Implement it. Keep pending ranges as a sorted list of [start, end) pairs; merge touching ranges.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_send_stream.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### B-W1-02 - RecvStream with offset reassembly
Depends on: none
Files: src/quiclite/core/streams/recv_stream.py, tests/unit/streams/test_recv_stream.py
Read: docs/spec/03-algorithms.md (section 5, RecvStream)
Steps:
1. Design `RecvStream(stream_id: int, window: int)` with: `on_frame(offset: int, data: bytes, fin: bool) -> None`; `read() -> tuple[bytes, bool]` (in-order bytes and fin flag; fin is True exactly once); `buffered_bytes() -> int`. Errors from quiclite.wire.errors: ProtocolError, ReceiveWindowExceeded.
2. Tests first: in-order frames come out in order; frames 2,0,1 come out as 0,1,2 after the gap closes; a duplicate frame changes nothing; overlapping frames deliver each byte once; overlapping frames with different bytes raise ProtocolError; two different final sizes raise ProtocolError; data past the final size raises ProtocolError; fin reported exactly once; an empty FIN frame works; a frame that does not fit `read_offset + window` raises ReceiveWindowExceeded and stores nothing.
3. Implement it with a dict or sorted list of segments keyed by offset.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_recv_stream.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### B-W1-03 - Property tests for reassembly (R2)
Depends on: B-W1-02
Files: tests/unit/streams/test_recv_stream_r2.py
Read: docs/spec/04-test-catalog.md (row R2)
Steps:
1. With hypothesis: build a random byte string (0-5000 bytes), cut it into random overlapping and duplicated chunks, shuffle them, feed them to RecvStream (window large), then assert the delivered bytes equal the original, in order, and fin was seen exactly once.
2. Add a second property: the same with gaps (some chunks missing): delivered bytes are a prefix of the original and no fin is reported.
3. Use `@settings(max_examples=1000, deadline=None)`.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_recv_stream_r2.py` exits 0.

## Week 2 - Multi-stream manager

### B-W2-01 - StreamManager: streams, open and write
Depends on: B-W1-01, B-W1-02
Files: src/quiclite/core/streams/manager.py, tests/unit/streams/test_manager_basic.py
Read: docs/spec/02-contracts.md (core/streams/manager.py), docs/spec/01-wire-format.md (section 8)
Steps:
1. Implement `__init__(is_client, config)`, `open_stream()` (client ids 0,4,8,...; server 1,5,9,...), `write(stream_id, data, fin)` and `has_pending()`. Streams are created on first use. Writing to a peer-opened stream id that does not exist yet is allowed (bidirectional). Writing to a stream id that the local side never opened and the peer never used: create it.
2. Tests: ids come out 0,4,8 for a client and 1,5,9 for a server; write then has_pending is True; unknown ids create streams.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_basic.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### B-W2-02 - pop_frames: retransmits first, then round-robin
Depends on: B-W2-01
Files: src/quiclite/core/streams/manager.py, tests/unit/streams/test_manager_pop.py
Read: docs/spec/03-algorithms.md (section 5, pop_frames), docs/spec/01-wire-format.md (STREAM frame)
Steps:
1. Implement `pop_frames(max_bytes)` exactly as section 5 says (overhead bound `1 + varint_size(stream_id) + varint_size(offset) + 2`).
2. Tests: with three streams each holding 5000 bytes and `max_bytes=1100`, repeated calls give frames in round-robin order 0,4,8,0,4,8; no returned list ever has total `encoded_size` above max_bytes; lost ranges come before new data (use `on_frames_lost` once B-W2-04 exists; for now call the stream's `on_lost` directly through manager internals); a tiny `max_bytes` (like 5) returns an empty list instead of failing; the round-robin pointer continues across calls.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_pop.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### B-W2-03 - Receive side: on_stream_frame and read_ready
Depends on: B-W2-01
Files: src/quiclite/core/streams/manager.py, tests/unit/streams/test_manager_recv.py
Read: docs/spec/03-algorithms.md (section 5, RecvStream and receive window)
Steps:
1. Implement `on_stream_frame(frame)` (creates the RecvStream if needed; passes window sizes from Config) and `read_ready()` returning `(stream_id, data, fin)` tuples for streams that have new in-order bytes or a fin, in stream-id order. A stream's data is returned once only.
2. Also enforce the connection-wide window: total buffered bytes over all streams above `conn_recv_window` raises ReceiveWindowExceeded and stores nothing.
3. Tests: out-of-order frames on two streams are delivered in order per stream; fin comes once; second `read_ready()` returns `[]`; per-stream and connection window errors.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_recv.py` exits 0 and `python scripts/agentkit.py run -- make types` exits 0.

### B-W2-04 - Acked and lost routing, FIN retransmit
Depends on: B-W2-02
Files: src/quiclite/core/streams/manager.py, tests/unit/streams/test_manager_loss.py
Read: docs/spec/03-algorithms.md (section 5, FIN)
Steps:
1. Implement `on_frames_acked(frames)` and `on_frames_lost(frames)`: for every StreamFrame call the matching SendStream method with (offset, len(data), fin); ignore other frame types.
2. Tests: pop two frames, declare the first lost, the next `pop_frames` returns that range again before any new data; acked frames are never retransmitted; a lost FIN frame is sent again; losing the same frame twice (it was retransmitted and lost again) works; an acked-then-lost duplicate report changes nothing.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### B-W2-99 - Pair test of manager send and receive
Depends on: B-W2-04, B-W2-03
Files: tests/unit/streams/test_manager_pair.py
Read: docs/spec/04-test-catalog.md (row R2)
Steps:
1. Write a test that connects one StreamManager (client) to another (server) by hand: loop `pop_frames(1100)` on one side and `on_stream_frame` on the other, with a seeded random.Random dropping 20 % of frames (feed the dropped frames to `on_frames_lost` on the sender), until all data arrives. 4 streams x 100 KB.
2. Assert byte-exact delivery per stream and fin once per stream.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_pair.py` exits 0.

## Week 3 - Concurrency and caps

### B-W3-01 - Four concurrent streams and interleaving
Depends on: B-W2-99, A-W2-99
Files: tests/unit/streams/test_manager_interleave.py
Read: docs/spec/03-algorithms.md (section 5, pop_frames)
Steps:
1. Test: 4 streams with 200 KB each; collect the order of stream ids over the first 40 frames from pop_frames(1100): no stream may be absent from any window of 8 consecutive frames (fairness).
2. Test: stream 0 holds 1 byte and stream 4 holds 1 MB: stream 0's byte appears in the very first call.
3. If a test fails, fix manager.py (file allowed for this task) with the smallest change.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_interleave.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

### B-W3-02 - Receive caps in the connection
Depends on: B-W3-01
Files: src/quiclite/core/streams/manager.py, tests/unit/streams/test_manager_caps.py
Read: docs/spec/03-algorithms.md (section 5, receive window), docs/adr/0001-kit-pinned-details.md (item 6)
Steps:
1. Check that the caps behave as in section 5: bytes the app has read free window space again.
2. Tests: a slow reader (never calls read_ready) triggers ReceiveWindowExceeded after the window is full and memory (sum of buffered bytes) never goes above the window; after read_ready the same frame is accepted; the exception leaves the state unchanged (call `buffered_bytes()` before and after).
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_caps.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 4 - Efficiency

### B-W4-01 - bytearray and memoryview instead of concatenation
Depends on: B-W3-02
Files: src/quiclite/core/streams/send_stream.py, src/quiclite/core/streams/recv_stream.py, tests/unit/streams/bench_streams.py
Read: docs/spec/03-algorithms.md (section 5)
Steps:
1. Write tests/unit/streams/bench_streams.py (not collected by pytest because the name does not start with `test_`): write 20 MB into one SendStream in 1100-byte pops and feed the frames to a RecvStream; print seconds taken. Run it with `run --` and log the number as BEFORE.
2. Replace repeated `bytes + bytes` with `bytearray` for the write buffer and `memoryview` slices for pops; in RecvStream deliver data with one `b"".join`. Keep behaviour identical.
3. Run the whole streams test folder, then the benchmark again: log AFTER.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams` exits 0 and the journal shows BEFORE and AFTER seconds (AFTER not larger than BEFORE).

### B-W4-02 - Fairness test under loss
Depends on: B-W4-01
Files: tests/unit/streams/test_manager_fairness.py
Read: docs/spec/04-test-catalog.md (row H1 idea: one stream's loss must not delay others)
Steps:
1. Test: 8 streams, 10 KB each, 10 % random loss of frames (seeded). After declaring losses, check that streams without losses finish delivering without waiting for the lossy ones (their `fin` appears in the first round).
2. Test: after a loss, the retransmitted range is popped in the NEXT pop_frames call.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_manager_fairness.py` exits 0.

### B-W4-99 - Streams verification note for gate G4
Depends on: B-W4-02
Files: progress/gates/G4-streams.md
Read: docs/spec/05-gates.md
Steps:
1. Run `make check` and `pytest tests/unit/streams` with `run --`.
2. Write progress/gates/G4-streams.md: the number of passing tests and any known weak spots.
Done when: `python scripts/agentkit.py run -- test -s progress/gates/G4-streams.md` exits 0.

## Week 5 - Hardening and buffer

### B-W5-01 - Overlapping retransmits, FIN reordering, zero-length FIN
Depends on: B-W4-99, A-W4-99
Files: src/quiclite/core/streams/send_stream.py, src/quiclite/core/streams/recv_stream.py, tests/unit/streams/test_streams_edge.py
Read: docs/spec/03-algorithms.md (section 5)
Steps:
1. Write tests: a retransmission that overlaps already-received bytes is accepted; the FIN frame arrives BEFORE the last data (reordered): fin is reported only after all data; a zero-length FIN at the end works; a FIN frame sent twice reports fin once; data at an offset beyond the final size raises ProtocolError; reading after fin returns `(b"", False)`.
2. Fix any failing behaviour in the two stream files with the smallest change.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/streams/test_streams_edge.py` exits 0 and `python scripts/agentkit.py run -- make check` exits 0.

## Week 6 - Profile and optimise

### B-W6-01 - Profile streams under load
Depends on: B-W5-01, E-W1-06
Files: src/quiclite/core/streams/send_stream.py, src/quiclite/core/streams/recv_stream.py, src/quiclite/core/streams/manager.py, docs/report/profile-notes-B.md
Read: docs/report/throughput-ceiling.md
Steps:
1. Run `python -m cProfile -o /tmp/b.prof tests/unit/streams/bench_streams.py` and print the top 15 functions by cumulative time. Save them in docs/report/profile-notes-B.md.
2. Pick at most 2 hotspots in the streams files. Change one at a time; run `pytest tests/unit/streams` after each; undo a change that breaks a test.
3. Record before and after seconds of bench_streams.py in the notes.
Done when: `python scripts/agentkit.py run -- make check` exits 0 and profile-notes-B.md has a before/after time.

## Week 7 - Report

### B-W7-01 - Streams chapter
Depends on: B-W6-01, A-W6-99
Files: docs/report/02-streams.md
Read: docs/spec/03-algorithms.md (section 5), tests/unit/streams/
Steps:
1. Write docs/report/02-streams.md: what a stream is; how send and receive buffers work (drawn as a small text diagram); how loss makes a range go back into `pending`; how round-robin keeps streams fair; the receive window and why a packet is dropped without an ACK when the window is full; known limitations (no MAX_STREAM_DATA frames, fixed windows).
2. Include one small worked example with real numbers (3 streams, one lost frame) produced by running a short Python snippet with `run --`; paste its output.
Done when: `python scripts/agentkit.py run -- test -s docs/report/02-streams.md` exits 0.

## Week 8 - Present

### B-W8-01 - Slides and Q&A notes for streams
Depends on: B-W7-01
Files: docs/report/slides-streams.md
Read: docs/report/02-streams.md
Steps:
1. Write docs/report/slides-streams.md: 4 slides (title + 3 bullets each, plain words) and 8 likely questions with 2-sentence answers (for example: why round-robin, what happens when the window is full, how is FIN made reliable, what is HoL blocking in streams).
Done when: `python scripts/agentkit.py run -- test -s docs/report/slides-streams.md` exits 0.
