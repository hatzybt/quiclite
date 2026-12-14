# Role E - Simulation, tests and benchmarks: tools/, tests/sim, tests/e2e, bench/, CI

Owns: `tools/`, `tests/sim/`, `tests/e2e/`, `bench/`, `.github/`. Reviewed by D. E also owns the final presentation story. E may edit the Makefile lines for `bench` and `soak` only. Never edit other roles' source to make a test pass: report failures (journal + BLOCKERS) with the seed.

Simulator API (pinned, built in E-W1-01 to E-W1-03, extended later):
- `tools/sim/clock.py`: `Scheduler` with `now`, `at(time, callback)`, `peek() -> float | None`, `pop_next() -> None` (advances `now`, runs the callback).
- `tools/sim/link.py`: `SimLink(rng, delay=0.025, loss=0.0, ...)` with `send(data: bytes, now: float) -> None` (schedules delivery through a callback) and a list `filters`; a filter is `f(data: bytes, now: float) -> bytes | None` (return None to drop, or changed bytes).
- `tools/sim/runner.py`: `Simulation(client, server, link_cs, link_sc, scheduler)` with `run_until(predicate, max_time)` and lists `client_events`, `server_events` (everything returned by `next_event()`).

## Week 1 - Foundations

### E-W1-01 - Virtual clock and scheduler
Depends on: none
Files: tools/sim/clock.py, tests/sim/test_sim_clock.py
Read: docs/spec/03-algorithms.md (section 1, units)
Steps:
1. Implement `Scheduler`: a heap of `(time, seq, callback)`; `seq` is a counter so equal times run in insertion order. Methods `now` (property), `at(time, callback)`, `peek()`, `pop_next()`. Scheduling in the past raises ValueError.
2. Tests: events run in time order; ties keep insertion order; `now` never goes backwards; peek on empty returns None.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_sim_clock.py` exits 0 and `python scripts/agentkit.py run -- make lint` exits 0.

### E-W1-02 - Simulated link with seeded loss and delay
Depends on: E-W1-01
Files: tools/sim/link.py, tests/sim/test_sim_link.py
Read: docs/spec/04-test-catalog.md (section Layers, Simulator)
Steps:
1. Implement `SimLink(scheduler, rng, deliver, delay=0.025, loss=0.0)`: `send(data, now)` first runs `filters`, then drops with probability `loss` (using `rng.random()`), else schedules `deliver(data)` at `now + delay`. `rng` is a `random.Random(seed)` passed in.
2. Tests: loss 0 delivers everything after exactly `delay`; loss 1.0 delivers nothing; the same seed gives the same drops twice (run twice, compare lists); about 5 % of 10,000 packets are dropped at loss 0.05 (between 4 % and 6 %); a filter returning None drops, a filter returning other bytes changes the delivery.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_sim_link.py` exits 0 and `python scripts/agentkit.py run -- make lint` exits 0.

### E-W1-03 - Simulation runner
Depends on: E-W1-02, A-W1-12
Files: tools/sim/runner.py, tests/sim/test_sim_runner.py
Read: src/quiclite/core/connection.py (public methods only), docs/spec/03-algorithms.md (section 3)
Steps:
1. Implement `Simulation`: after construction it can run a loop: (1) call `datagrams_to_send(now)` on both connections and send each datagram through the right link; (2) find the next time = min(scheduler.peek(), client.next_timeout(), server.next_timeout()); (3) if the earliest is a scheduler event run it (delivery calls `receive_datagram(data, now)`); if it is a timeout set the clock to it and call `handle_timeout(now)`; (4) after every step drain `next_event()` into the event lists. Stop when `predicate(sim)` is true or time passes `max_time` (return False then).
2. The clock for connections is `scheduler.now`. Add a `watchdog`: if no event happens for 1000 loop iterations at the same virtual time raise RuntimeError("busy loop").
3. Test with fake connections (a tiny class in the test) that behave like Connection: one sends a datagram when asked, the other counts it.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_sim_runner.py` exits 0 and `python scripts/agentkit.py run -- make lint` exits 0.

### E-W1-04 - G1 test: two Connection stubs exchange PING
Depends on: E-W1-03
Files: tests/sim/test_g1_ping.py
Read: tests/unit/test_connection_ping.py
Steps:
1. With the real `Connection` stubs (A-W1-12) run a Simulation (loss 0, delay 0.025) for 1 virtual second and assert both `stats["pings_received"] >= 1`.
2. Repeat with 3 different seeds.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_g1_ping.py` exits 0.

### E-W1-05 - Check netem on this machine (human steps inside)
Depends on: none
Human: yes
Files: tools/netem/check_netem.sh, docs/manual/04-netem.md
Read: docs/spec/00-original-plan.md (row "Network emulation" and risk "netem unusable on some laptops")
Steps:
1. Write tools/netem/check_netem.sh (bash): fails with a clear message unless run on Linux as root; creates a network namespace pair `qa` and `qb` joined by a veth pair (10.99.0.1 and 10.99.0.2); adds `tc qdisc add dev <veth> root netem delay 50ms loss 1%` on both ends; runs `ping -c 5 10.99.0.2` from `qa`; prints the average RTT; deletes everything (namespaces and veth) even if something fails (use `trap`).
2. Write docs/manual/04-netem.md: how to run it (`sudo bash tools/netem/check_netem.sh`), expected output (RTT around 100 ms because of delay on both ends), the Docker alternative (`docker run --cap-add NET_ADMIN`), and a table where each student records: laptop, OS, works yes/no.
3. If you cannot run sudo here: STOP and tell the human to run it and paste the output into the journal under "Human ran".
Done when: `python scripts/agentkit.py run -- bash -n tools/netem/check_netem.sh` exits 0 and docs/manual/04-netem.md exists.

### E-W1-06 - Python throughput ceiling
Depends on: D-W1-01, A-W1-09
Files: bench/ceiling.py, docs/report/throughput-ceiling.md
Read: docs/spec/00-original-plan.md (row "Performance ceiling")
Steps:
1. Write bench/ceiling.py: for 2 seconds each, measure how many 1200-byte packets per second one Python process can (a) encode a STREAM frame and build a header, (b) seal with AES-GCM, (c) open, (d) decode frames, (e) all of a-d in one loop. Print packets/s and Mbit/s for each (`packets * 1200 * 8 / 1e6`).
2. Run it 3 times with `run --`. Write the median numbers in docs/report/throughput-ceiling.md with the CPU model (`lscpu | head -20` or `python -c "import platform; print(platform.processor())"`) and the rule: "all benchmark links run at no more than 50 percent of row (e)".
Done when: `python scripts/agentkit.py run -- python bench/ceiling.py` exits 0 and docs/report/throughput-ceiling.md has a table of the numbers.

### E-W1-99 - Verification note for gate G1
Depends on: E-W1-04, E-W1-06
Files: progress/gates/G1-sim.md
Read: docs/spec/05-gates.md
Steps:
1. Run `pytest tests/sim` with `run --`. Write progress/gates/G1-sim.md with the count of passing tests and what netem status each student reported.
Done when: `python scripts/agentkit.py run -- test -s progress/gates/G1-sim.md` exits 0.

## Week 2 - Simulator features and R3

### E-W2-01 - Reorder, duplication, jitter
Depends on: E-W1-99, A-W1-11
Files: tools/sim/link.py, tests/sim/test_sim_link_extra.py
Read: docs/spec/04-test-catalog.md (rows R3 and R8)
Steps:
1. Extend SimLink with keyword arguments `jitter=0.0` (extra delay uniform in [0, jitter]), `reorder=0.0` (with this probability add an extra delay of 3 x delay so the packet lands behind later packets), `dup=0.0` (with this probability deliver a second copy `delay/2` later). Keep the old defaults so old tests still pass.
2. Tests: seeded; with `reorder=0.05` about 5 % of 10,000 packets arrive out of order (count inversions); with `dup=0.02` about 2 % arrive twice; same seed gives the same result.
Done when: `python scripts/agentkit.py run -- pytest tests/sim` exits 0.

### E-W2-02 - qlog sink
Depends on: E-W2-01
Files: tools/qlog_sink.py, tests/sim/test_qlog_sink.py
Read: docs/spec/02-contracts.md (section qlog)
Steps:
1. Implement `class QlogFile` with `__call__(event: dict) -> None` (append one JSON line, flush every 100 events), `close()`, context manager support, and `read_qlog(path) -> list[dict]`. Also `class QlogMemory` that keeps events in a list (for tests).
2. Tests: write 3 events, read them back equal; a closed file ignores nothing and raises ValueError on write after close.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_qlog_sink.py` exits 0.

### E-W2-03 - R3 harness and the G2 test
Depends on: E-W2-02, A-W2-04
Files: tests/sim/test_g2_plain_transfer.py, tests/sim/test_r3_bulk.py, tools/sim/scenario.py
Read: docs/spec/04-test-catalog.md (row R3), docs/spec/05-gates.md (row G2)
Steps:
1. Write tools/sim/scenario.py: `run_transfer(seed, streams, nbytes, loss, reorder, dup, delay, encrypt, max_time) -> TransferResult` which builds client and server Connections, runs the Simulation, writes `nbytes` of seeded pseudo-random data on each client stream with fin, collects what the server receives per stream, and returns `ok`, `elapsed_virtual`, `received` and the qlog events. It must be fully determined by the seed.
2. G2 test: 1 stream, 1 MB, `encrypt=False`, loss 0.05, 3 seeds: byte-exact.
3. R3 test (mark the 200-seed version with a `slow` marker and register the marker in pyproject? NO: do not edit pyproject; instead read the env var `R3_SEEDS` with default 5): 4 streams x 1 MB; loss 0, 1, 5, 10, 20 %; reorder 5 %; dup 2 %; each byte-exact, no deadlock, done within 60 virtual seconds.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_g2_plain_transfer.py tests/sim/test_r3_bulk.py` exits 0 (the plain transfer needs encrypt=False; R3 runs with the default).

## Week 3 - Real UDP and encryption tests

### E-W3-01 - Seeded lossy UDP proxy
Depends on: E-W2-03
Files: tools/lossy_proxy.py, tests/e2e/test_lossy_proxy.py
Read: docs/spec/04-test-catalog.md (Layers: real UDP through the lossy proxy)
Steps:
1. Implement `LossyProxy` (asyncio): listens on 127.0.0.1:0, forwards datagrams between one client and one upstream server address; `loss`, `delay`, `seed` parameters; a seeded `random.Random` decides drops; a `capture` list stores every datagram that passes (direction, time, bytes); optional `filter` callable like the SimLink filter. Learn the client address from the first datagram it sees.
2. Tests (real UDP): loss 0 forwards echo traffic; loss 1.0 forwards nothing; the same seed drops the same datagram numbers in two runs; the capture list holds every datagram.
Done when: `python scripts/agentkit.py run -- pytest tests/e2e/test_lossy_proxy.py` exits 0.

### E-W3-02 - Loopback end-to-end harness and G3 test
Depends on: E-W3-01, D-W3-03, A-W3-01
Files: tests/e2e/harness.py, tests/e2e/test_g3_real_udp.py
Read: docs/spec/05-gates.md (row G3)
Steps:
1. harness.py: `async def transfer_via_proxy(loss, seed, streams=4, nbytes=250_000)`: start a server with io/api.py, start a LossyProxy in front of it, connect the client to the proxy address, send `nbytes` of seeded data per stream (with fin), collect what the server receives, return a result object. Use `asyncio.wait_for` with 60 seconds so a bug cannot hang.
2. G3 test: loss 0.0 and loss 0.05, 4 streams, byte-exact, 3 seeds each.
Done when: `python scripts/agentkit.py run -- pytest tests/e2e/test_g3_real_udp.py` exits 0.

### E-W3-03 - Encryption integrity tests E1 to E4
Depends on: E-W3-02
Files: tests/sim/test_encryption_integrity.py
Read: docs/spec/04-test-catalog.md (rows E1 to E4)
Steps:
1. E1: send a marker (`b"SECRET-MARKER-" * 10`) 1,000 times over an encrypted simulator connection; capture all datagrams through a link filter; the marker never appears in any datagram after the handshake; handshake datagrams contain only the 33-byte hello messages plus padding.
2. E2: flip one bit (position chosen by a seeded rng among header, ciphertext, tag) in 1,000 sealed packets through a filter; each flipped packet is dropped (`stats["auth_failures"]` rises); the connection stays up; the data still arrives byte-exact via retransmission.
3. E3: replay (duplicate) captured sealed packets later; data is delivered once; `stats["duplicates"]` rises.
4. E4: known-answer test with a fixed rng: both sides derive equal keys; wrap `PacketKeys.seal` to record `(key, pn)` for 100,000 packets (call seal directly in a loop with increasing pn) and assert no pair repeats.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_encryption_integrity.py` exits 0.

### E-W3-99 - Verification note for gate G3
Depends on: E-W3-03
Files: progress/gates/G3-e2e.md
Read: docs/spec/05-gates.md
Steps:
1. Run `pytest tests/e2e tests/sim` with `run --` and write the result into progress/gates/G3-e2e.md.
Done when: `python scripts/agentkit.py run -- test -s progress/gates/G3-e2e.md` exits 0.

## Week 4 - Baselines and first benchmark

### E-W4-01 - TCP baselines (single mux and parallel TLS)
Depends on: E-W3-99
Files: tools/tcp_baseline/certs.py, tools/tcp_baseline/single_mux.py, tools/tcp_baseline/parallel.py, tests/e2e/test_tcp_baseline.py
Read: docs/spec/04-test-catalog.md (section HoL blocking elimination)
Steps:
1. certs.py: make a self-signed certificate and key at run time with the `cryptography` package, return their paths in a temp directory.
2. single_mux.py: ONE TLS-over-TCP connection (`ssl` module) carrying N streams: each message is `stream_id (u32) + length (u32) + payload`. Server echoes the arrival timestamp per message to a log; client writes messages. Provide `async def run_server(port)` and `async def run_client(port, streams, message_size, interval, duration)` returning per-message `(stream, t_write, t_deliver)`.
3. parallel.py: the same API with N separate TLS connections.
4. Test on loopback: 8 streams, 16 KB messages, results contain every message once and delivery times are not before write times.
Done when: `python scripts/agentkit.py run -- pytest tests/e2e/test_tcp_baseline.py` exits 0.

### E-W4-02 - netem namespace scripts (human steps inside)
Depends on: E-W1-05
Human: yes
Files: tools/netem/setup_ns.sh, tools/netem/teardown.sh, tools/netem/run_in_ns.md
Read: docs/manual/04-netem.md
Steps:
1. setup_ns.sh takes `RTT_MS LOSS_PERCENT RATE_MBIT` and creates namespaces `qa` (client) and `qb` (server) joined by veth (10.99.0.1, 10.99.0.2) with netem on both ends: delay RTT/2 each, loss on both, rate limit and `limit 100` queue on the end that gets the bottleneck. It prints the exact `tc` commands it runs (they are saved with every result).
2. teardown.sh removes everything.
3. run_in_ns.md: how to run a command in a namespace (`sudo ip netns exec qa <cmd>`) with one worked example.
4. If you cannot use sudo, STOP after writing the files and ask the human to run `sudo bash tools/netem/setup_ns.sh 50 1 20` and `sudo bash tools/netem/teardown.sh` and paste the output.
Done when: `python scripts/agentkit.py run -- bash -n tools/netem/setup_ns.sh` exits 0 and `python scripts/agentkit.py run -- bash -n tools/netem/teardown.sh` exits 0.

### E-W4-03 - Simulator bandwidth limit and the C4 invariant
Depends on: E-W3-99, C-W4-02
Files: tools/sim/link.py, tools/sim/runner.py, tests/sim/test_c4_invariant.py
Read: docs/spec/04-test-catalog.md (rows C1, C4), docs/spec/03-algorithms.md (section 7)
Steps:
1. Add `rate_bps` and `queue_limit` (packets) to SimLink: packets leave one at a time, each taking `size * 8 / rate_bps` seconds; a packet arriving at a full queue is dropped.
2. Add an `invariants` list to Simulation: functions called after every step with the simulation. Add the C4 invariant: for both connections `recovery.bytes_in_flight <= recovery.cwnd + 1200` and `recovery.cwnd >= 2400` (access the recovery object through the connection attribute that A exposes; ask A in the journal if its name is not obvious; do not edit connection.py).
3. Test: a 2 MB transfer at 10 Mbit/s, 50 ms RTT, loss 0 and then loss 2 %: no invariant violation; the transfer completes.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_c4_invariant.py` exits 0.

### E-W4-04 - First benchmark run and the C3 plot (human steps inside)
Depends on: E-W4-01, E-W4-02, E-W4-03, D-W4-03
Human: yes
Files: bench/first_run.py, bench/results/first_run/summary.json, bench/results/first_run/c3_cwnd.png
Read: docs/spec/04-test-catalog.md (rows C3, H1), docs/spec/00-original-plan.md (section Rules for credible numbers)
Steps:
1. bench/first_run.py: in the netem namespaces run QUIC-lite (client in `qa`, server in `qb`) sending 4 MB at 20 Mbit/s bottleneck, 50 ms RTT, 1 % loss, once; and the TCP single-mux baseline in the same setup. Save: qlog of QUIC-lite, the TCP timings, `summary.json` (goodput of each, kernel version from `uname -r`, Python version, the exact tc commands, commit hash).
2. Plot cwnd and bytes_in_flight over time from the qlog into c3_cwnd.png (matplotlib, `matplotlib.use("Agg")`).
3. If root is not available, ask the human to run `sudo -E .venv/bin/python bench/first_run.py` and paste the output; check that the result files exist.
Done when: `python scripts/agentkit.py run -- test -s bench/results/first_run/summary.json` exits 0 and `python scripts/agentkit.py run -- test -s bench/results/first_run/c3_cwnd.png` exits 0.

## Week 5 - Soak and triage

### E-W5-01 - Soak tool with invariants and watchdog
Depends on: E-W4-03, A-W4-99
Files: tools/soak.py, tests/sim/test_soak_tool.py
Read: docs/spec/05-gates.md (row G5), tools/sim/scenario.py
Steps:
1. tools/soak.py: `python tools/soak.py --seeds N [--start S]` and `python tools/soak.py --seed X`. For each seed derive scenario parameters from the seed only: loss from {0, 1, 5, 10, 20} %, reorder 0-5 %, dup 0-2 %, streams 1-4, bytes per stream 10 KB-1 MB, encrypt True. Run `run_transfer` with the C4 invariants and a watchdog: no newly delivered byte for 60 virtual seconds fails the seed. Print one line per failing seed: `FAIL seed=<n> reason=<text>  replay: python tools/soak.py --seed <n>` and a final summary `<fails> failures out of <N>`. Exit code 1 if any fail.
2. Test: `python tools/soak.py --seeds 5` exits 0 (use subprocess); `--seed 3` twice prints identical output.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_soak_tool.py` exits 0 and `python scripts/agentkit.py run -- python tools/soak.py --seeds 20` exits 0.

### E-W5-02 - Nightly CI soak
Depends on: E-W5-01
Files: .github/workflows/nightly.yml
Read: .github/workflows/ci.yml
Steps:
1. Write nightly.yml: `schedule` (cron "0 2 * * *") plus `workflow_dispatch`; Python 3.12; install; run `python tools/soak.py --seeds 1000`; upload the console output as an artifact.
Done when: `python scripts/agentkit.py run -- python -c "import pathlib; assert 'soak.py' in pathlib.Path('.github/workflows/nightly.yml').read_text(); print('ok')"` exits 0.

### E-W5-03 - Run the 1,000-seed soak and triage failures
Depends on: E-W5-02, C-W5-03, D-W5-01, A-W5-02
Files: progress/triage/ (new files seed-<n>.md and INDEX.md only)
Read: docs/agent/04-when-stuck.md
Steps:
1. Run `python tools/soak.py --seeds 1000` with `run --` (use `--timeout 3600`).
2. For every failing seed write `progress/triage/seed-<n>.md`: seed, parameters, reason, the last 30 qlog lines before the failure (re-run with `--seed`), and your guess for the owner role by this rule: packet or frame decode problem -> A; stream data wrong or missing -> B; stall, PTO or cwnd -> C; handshake or auth -> D; harness bug -> E.
3. Write progress/triage/INDEX.md: a table seed, owner, one-line symptom. Tell the human which owner must fix what (they use `<ROLE>-W5-80`). Do not fix other roles' code.
Done when: `python scripts/agentkit.py run -- test -s progress/triage/INDEX.md` exits 0 (write "no failures" if there are none).

### E-W5-80 - Soak fixes from the E-W5-03 triage
Depends on: E-W5-03
Files: tools/soak.py, tests/sim/test_soak_tool.py, docs/adr/0005-*.md
Read: progress/triage/INDEX.md, docs/spec/03-algorithms.md (section 3 step 5, section 6, section 8)
Steps:
1. Check C4 where it can be measured: on every send (spec 03 section 3 step 5, "never send more than `cwnd` allows, except probes"), not on a per-step in-flight ceiling that needs a probe credit. Count one PTO's two probe packets as the only allowed overshoot, keep `cwnd >= 2400`, and drop the `2400 * pto_count` credit that produced the 30 false positives in progress/triage/.
2. Use `Config(encrypt=True, idle_timeout=300.0)` like every other lossy simulator test (`tests/sim/test_r3_bulk.py`, `test_r7_blackhole.py`, `test_r8_dup_reorder.py`), so PTO backoff (spec 03 section 6) cannot idle-close a transfer mid-flight (triage seeds 206, 229, 317, 657).
3. Make the stall watchdog a deadlock watchdog: fail a seed only when no byte is delivered AND no datagram is sent or received for 60 virtual seconds, so a legal PTO backoff gap is not called a stall.
4. Write `docs/adr/0005-*.md` recording 1-3 (it supersedes the checking method, not the decision, of ADR 0004), and update the tests: a send past `cwnd` without a probe still fails, a probe pair and a cwnd reduction still pass.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_soak_tool.py` exits 0 and `python scripts/agentkit.py run --timeout 3600 -- python tools/soak.py --seeds 1000` exits 0.

## Week 6 - Benchmarks and plots

### E-W6-01 - Scenario files for H1 to H5
Depends on: E-W5-03, A-W5-99
Files: bench/scenarios/h1.json, bench/scenarios/h2.json, bench/scenarios/h3.json, bench/scenarios/h4.json, bench/scenarios/h5.json, tests/sim/test_scenarios_valid.py
Read: docs/spec/04-test-catalog.md (rows H1 to H5), docs/spec/00-original-plan.md (Rules for credible numbers)
Steps:
1. One JSON per scenario with keys: `id`, `description`, `transports` (list of `quiclite`, `tcp_single`, `tcp_parallel`), `loss_percent` (list), `rtt_ms` (list), `streams` (list), `messages_per_stream`, `message_bytes`, `interval_ms`, `runs_per_cell`, `link_mbit`, `seed_base`, and for H1 `drop_at_s` and `drop_stream`; for H5 `bytes`, `tcp_congestion` (list `reno`, `cubic`). Fill the values from the test catalog rows exactly.
2. Test: all files parse, have the keys above, and `runs_per_cell` is 30 for H2 and H3.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_scenarios_valid.py` exits 0.

### E-W6-02 - Benchmark runner (human steps inside)
Depends on: E-W6-01, E-W4-04
Human: yes
Files: bench/run.py, bench/drop_hook.py, bench/stats.py, tests/sim/test_bench_stats.py
Read: bench/first_run.py, docs/spec/00-original-plan.md (Rules for credible numbers)
Steps:
1. stats.py: `percentiles(values, [50, 95, 99])`, `median_iqr(values)`, `discard_warmup(runs)`; test them with hand-made numbers.
2. drop_hook.py: payloads are sealed, so the proxy cannot see stream ids. Instead, wrap the sending path: subscribe to the qlog `packet_sent` events (they list `stream_ids`), remember `pn -> stream_ids`, and drop the first outgoing datagram after `drop_at_s` whose pn carried data of `drop_stream`.
3. run.py: `python bench/run.py --scenario h1 --out bench/results/h1` runs every cell of the scenario for each transport (netem namespaces for the real runs; `--sim` uses the simulator for quick dry runs), pins client and server to different CPU cores (`taskset`), discards one warm-up run, writes JSON-lines logs plus `meta.json` (kernel, Python, tc commands, commit, seeds). `--all` runs h1 to h5. Latency of a message = write time to in-order delivery time.
4. Root is needed for namespaces; if you do not have it, build and test everything with `--sim` and ask the human to run the real run.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_bench_stats.py` exits 0 and `python scripts/agentkit.py run -- python bench/run.py --scenario h1 --sim --out /tmp/h1_sim` exits 0.

### E-W6-03 - Plots
Depends on: E-W6-02
Files: bench/plot.py
Read: docs/spec/04-test-catalog.md (Presentation exhibits)
Steps:
1. plot.py reads logs from `bench/results/<scenario>/` and writes: `h1_timeline.png` (per-stream delivery timeline around the drop, TCP versus QUIC-lite side by side), `h2_p99.png` (p99 message latency versus loss at 8 streams: three lines quic, tcp_single, tcp_parallel), `h4_ttfb.png` (time to first byte bars), `c3_cwnd.png`. Use matplotlib with `Agg`. Every plot is made only from the log files, never from typed-in numbers.
2. Run it on the `--sim` results from E-W6-02 to check it works.
Done when: `python scripts/agentkit.py run -- python bench/plot.py --help` exits 0 and the journal shows a generated test PNG from the dry-run data.

### E-W6-04 - make bench regenerates everything
Depends on: E-W6-03, A-W6-01
Files: Makefile (ONLY the bench and soak targets), bench/README.md
Read: Makefile
Steps:
1. Make `make bench` run `python bench/run.py --all` and then `python bench/plot.py`. Make `make bench-sim` run the same with `--sim` for a quick check (add this target).
2. bench/README.md: exact commands, how long it takes, where results go, how to regenerate only the plots from existing logs.
Done when: `python scripts/agentkit.py run -- make bench-sim` exits 0.

### E-W6-05 - E5 man-in-the-middle demonstration
Depends on: E-W6-02, D-W5-02
Files: tools/apps/mitm_demo.py, tests/sim/test_e5_mitm.py
Read: docs/spec/04-test-catalog.md (row E5), docs/spec/03-algorithms.md (section 2 step 8)
Steps:
1. mitm_demo.py: in the simulator an attacker filter replaces the ClientHello and ServerHello public keys with its own and re-seals traffic (the attacker runs two Handshake objects). Show that an unpinned client and server both complete the handshake and the attacker reads the plaintext of a marker message.
2. Test: the attack succeeds (attacker sees the marker). If D-W6-01 was done also test that a pinned client rejects it; otherwise write `pytest.skip("pinning not implemented")` for that second test.
3. Print a short human-readable transcript from the demo script and save it into the journal.
Done when: `python scripts/agentkit.py run -- pytest tests/sim/test_e5_mitm.py` exits 0.

## Week 7 - Demo and results

### E-W7-01 - Demo UI (8 progress bars per transport)
Depends on: E-W6-04, A-W6-99
Files: tools/apps/demo.py
Read: docs/spec/04-test-catalog.md (Live demo)
Steps:
1. Write tools/apps/demo.py with `rich`: two panels, left TCP single connection, right QUIC-lite; each has 8 progress bars (one per stream) updated live from message delivery. Pressing the key `d` injects one drop (QUIC-lite: through the drop hook; TCP: call a command from `--drop-cmd`, default prints "run iptables drop here"). `--sim` runs without netem for a rehearsal. `--help` documents the keys.
2. Run it for 10 seconds in `--sim` mode with `run -- timeout 10 python tools/apps/demo.py --sim` (exit code 124 from timeout is fine; log it as expected).
Done when: `python scripts/agentkit.py run -- python tools/apps/demo.py --help` exits 0.

### E-W7-02 - Results chapter
Depends on: E-W6-04, C-W6-01
Files: docs/report/05-results.md
Read: bench/results/ (plots and meta.json files)
Steps:
1. Write docs/report/05-results.md: one section each for H1 to H5 and C3: what was measured, the plot (link the PNG), 3 sentences of reading it, and an honest H5 result (kernel TCP may win on raw throughput; our claim is latency isolation). Include the machine and tc commands from meta.json.
Done when: `python scripts/agentkit.py run -- test -s docs/report/05-results.md` exits 0.

### E-W7-03 - Recorded fallback demo (human steps inside)
Depends on: E-W7-01
Human: yes
Files: docs/manual/05-demo-fallback.md
Read: tools/apps/demo.py
Steps:
1. Write docs/manual/05-demo-fallback.md: the exact commands to start the live demo, the checklist before presenting (netem works, CPU quiet, plots ready), and the steps to record a screen video of one run plus where to store it. Include a list of the pre-made plot files to show if the demo fails.
2. STOP and tell the human to record the video (agents cannot).
Done when: `python scripts/agentkit.py run -- test -s docs/manual/05-demo-fallback.md` exits 0.

## Week 8 - Present

### E-W8-01 - Rehearsal plan and final plots (human steps inside)
Depends on: E-W7-03, E-W7-02
Human: yes
Files: docs/manual/06-rehearsal.md
Read: docs/report/slides-streams.md
Steps:
1. Run `make bench-sim` to check the plots still build. Write docs/manual/06-rehearsal.md: a 10-minute running order (who speaks, which slide, when the demo runs), a rehearsal log table (date, problems, fixes) for two full rehearsals, and the story in 5 sentences (the problem: one lost packet stalls TCP streams; our fix; proof H1; proof H2/H3; honest limits).
2. STOP and tell the human to do the two rehearsals.
Done when: `python scripts/agentkit.py run -- test -s docs/manual/06-rehearsal.md` exits 0.

### E-W8-02 - Live demo checklist
Depends on: E-W8-01
Files: docs/manual/07-demo-day-checklist.md
Read: docs/manual/05-demo-fallback.md
Steps:
1. Write a checklist for demo day: 10 items each with a command and the expected output (for example `sudo bash tools/netem/check_netem.sh` prints an average RTT near 100 ms), what to say if netem fails, and the order: plots, recorded video, live demo.
Done when: `python scripts/agentkit.py run -- test -s docs/manual/07-demo-day-checklist.md` exits 0.
