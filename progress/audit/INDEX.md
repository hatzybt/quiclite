# Audit Index - Debug and Tech-Debt Audit (A-W7-80)

- **Audited commit:** `b28154d` (branch `a/A-W7-80`, branched from `main` after `E-W7-01` closure `c2e0d40`)
- **Scope:** Full repository (`src/quiclite/`, `tools/`, `bench/`, `tests/`) against `docs/spec/01-wire-format.md`, `02-contracts.md`, `03-algorithms.md`, `04-test-catalog.md`, ADRs `0001`–`0011`, and `docs/agent/03-coding-rules.md`.
- **No source, tool, benchmark, or test code was modified in this task.** Every fix is written as a ready-to-paste task block inside its `AUD-NN.md` file.

## Baseline & Probes

| Check | Command | Result |
| --- | --- | --- |
| Baseline suite | `make check` (`ruff`, `mypy`, `check_imports`, `pytest`) | PASS (`673 passed in 91.59s`) |
| Extended soak (new seeds) | `python tools/soak.py --start 1000 --seeds 1000` | PASS (`0 failures out of 1000`) |
| Wire codec Hypothesis fuzz | 7 properties x 2,000 examples (`varint`, `header`, `packet`, `frames`, truncation, random bytes) | PASS (0 crashes / 0 round-trip failures) |
| Targeted bug probes | 9 edge-case reproducers across `core/`, `io/`, `tools/`, `bench/` | **8 confirmed**, 1 disproved (GUI SSE close is <0.01 s; excluded) |

## Severity Key & Triage Policy (Week 7 of 8)

- **S1** — Wrong benchmark/demo results, crash, or hang (**Fix before demo / report**).
- **S2** — Spec deviation or latent protocol/IO bug (**Fix before freeze if time permits; high value, small surgical patches**).
- **S3** — Test/soak/demo debt that risks misleading numbers or masks regressions (**Fix before final report / G7**).
- **S4** — Pure structural debt (**Defer until after Week 8 freeze** — do not do large refactors before the live demo).

## Findings (sorted by severity)

| ID | Severity | When | Owner | Location | Summary |
| --- | --- | --- | --- | --- | --- |
| [AUD-01](AUD-01.md) | **S1** | Fix before demo/report | E | `bench/run.py:183,336`, `bench/plot.py:156` | QUIC-lite benchmark loop sleeps `interval_ms` per *message* instead of per *tick*, running **8x–16x slower** than TCP in H1/H2/H3 and misaligning the H1 drop marker by 8x. |
| [AUD-02](AUD-02.md) | **S1** | Fix before demo/report | E | `bench/run.py:322,356`, `tools/tcp_baseline/single_mux.py:143` | Real-mode H4 (TTFB) starts timing *after* `connect()` / `open_connection()`, excluding the handshake on both QUIC-lite and TCP+TLS 1.3 (~51 ms vs true ~153 ms at 100 ms RTT). |
| [AUD-03](AUD-03.md) | **S1** | Fix before demo/report | E | `bench/run.py:523-529,561-568` | H1 TCP `iptables` rule (`--mode nth --every 50 --packet 0`) is installed before client start, dropping TCP SYN (packet 0) and 2% of packets continuously instead of one drop at `t = 2 s`. |
| [AUD-04](AUD-04.md) | **S1** | Fix before demo/report | E | `bench/run.py:343,440,575`, `tools/tcp_baseline/single_mux.py:160` | Real-mode QUIC-lite child loops ignore `Closed` from `recv_event()`, spinning at 100% CPU forever and defeating `TRANSFER_TIMEOUT`; `single_mux.py` hangs if the server disconnects early. |
| [AUD-05](AUD-05.md) | **S1** | Fix before demo/report | E | `tools/apps/demo.py:150,204,466` | `--tui` demo overcounts delivered QUIC-lite messages up to **14x** (counts packets as 16 KB messages), never calls `Keys.__enter__()` (keys ignored until Enter on POSIX), and blocks SIGTERM shutdown for ~23 s. |
| [AUD-06](AUD-06.md) | **S1** | Fix before demo/report | A | `src/quiclite/core/connection.py:199-202` | Established connection (50 ms RTT, default `idle_timeout=30 s`) **never** idles out under permanent blackhole (still alive at `t = 3603 s`, 753 PTOs) because PTO probes reset `_last_activity`; also leaks `ServerEndpoint` drivers forever on dead peers. |
| [AUD-07](AUD-07.md) | **S2** | Fix before freeze | A | `src/quiclite/core/connection.py:409-431,479` | Server sends 0-RTT `ONE_RTT` `STREAM` data and sealed `ONE_RTT` PTO probes before handshake completion (gates on `handshake.keys is not None` instead of `_handshake_done_emitted`). |
| [AUD-08](AUD-08.md) | **S2** | Fix before freeze | B | `src/quiclite/core/streams/manager.py:48-64,224` | `StreamManager` never evicts finished streams, turning `Config.max_concurrent_streams` (256) into a lifetime cap that permanently deadlocks stream #257+ even with 0 active streams. |
| [AUD-09](AUD-09.md) | **S2** | Fix before freeze | D | `src/quiclite/io/api.py:122-123`, `src/quiclite/io/endpoint.py:135` | `connect(("localhost", port))` crashes with `ValueError: Invalid address` because connected UDP resolves the hostname while `ConnectionDriver.peer_addr` keeps `"localhost"`. |
| [AUD-10](AUD-10.md) | **S3** | Fix before report/G7 | E | `tools/soak.py:63,68,171-195` | Retains obsolete ADR-0006 tolerances (`PACKET_SLACK = 8`, `HANDSHAKE_EXEMPT = True`), and `Watched` skips the oversized check on packets 2..N buffered by `_TimerNudge`. |
| [AUD-11](AUD-11.md) | **S3** | Fix before report/G7 | E | `tests/unit/wire/test_codec_fuzz_r1.py:120`, `tests/sim/test_r7_blackhole.py`, `bench/run.py`, `tools/gui/engines.py:1088,1168` | Missing `@settings` on R1 truncation fuzz test; R4/R5/R7 run with `encrypt=False`; no automated C3/H5 goodput summary or H5 plot; GUI `MitmEngine` hardcodes `elapsed_ms` and unverified `server_got`/`client_got` in `pinned_direct`. |
| [AUD-12](AUD-12.md) | **S4** | After Week 8 | E / A | `tools/gui/engines.py` (1,879 L), `bench/run.py` (806 L), `tools/gui/server.py` (482 L), `connection.py:212` | Monolithic GUI/bench files, functions > 40 lines outside `src/`, mutable globals in `bench/run.py`, private `recovery._largest_sent_pn` access in `Connection`, and minor GUI cleanup leaks. |

## Checked, No Issue Found

- **Sans-I/O & coding rules in `src/quiclite/`:** `make imports` passes; 0 functions > 40 lines; 0 `print()` calls; 0 missing public docstrings; clean `ruff` and `mypy --strict`.
- **Wire codecs (`wire/varint.py`, `wire/header.py`, `wire/frames.py`):** 14,000 Hypothesis examples passed; 62-bit PN cap (ADR 0009), ACK range invariants, `encoded_size == len(encode_frame)`, and `DecodeError` paths hold.
- **Cryptography (`core/crypto/aead.py`, `keys.py`, `handshake.py`):** HKDF labels/salt/lengths match spec 03 §2; AES-128-GCM nonce = `iv XOR pn` with 17-byte header AAD; zero-secret and small-order Ed25519 checks are intact; Ed25519 pinning matches ADR 0007.
- **Recovery & NewReno (`core/recovery/`):** RTT estimator, packet/time loss thresholds, true 50% NewReno halving (ADR 0008), one reduction per recovery epoch, and RECV-01 forged-ACK protection match spec 03 §§6–7 and tests.
- **Receive-window accounting (`core/streams/recv_stream.py`, `manager.py`):** Overlap conflict detection, `final_size` consistency, and RFC 9000 highest-offset `conn_recv_window` accounting (ADR 0011) work cleanly.
- **Web GUI shutdown (`tools/gui/server.py`):** Verified `GuiApp.close()` completes in <0.01 s even with an open `/api/events` SSE client.

## Process & Traceability Debt

These items do not break code directly, but diverge from `AGENTS.md` and `docs/agent/01-task-loop.md` and should be reconciled before Week 8 code freeze (`A-W8-01`):

1. **Out-of-flow commits on `main`:** Recent commits (`7a56ca9`..`cbe74aa` from the Stage 1 review, and `ec6bf6a`, `23d6316`, `7d08025`, `a661a3d` for the Web GUI / Windows support / demo fixes) were committed straight to `main` without task IDs (`<ID>: <title>`), branches, or `progress/journal/<ID>.md` entries.
2. **Spec vs default divergence on `E-W7-01`:** Task `E-W7-01` specified the Rich split-terminal UI (`tools/apps/demo.py`), which was later moved behind `--tui` when commit `ec6bf6a` made the Web GUI (`tools/gui/`) the default. `E-W7-01` was left `in_progress` with an empty journal and closed retroactively in `c2e0d40` (with no `e/E-W7-01` branch).
3. **Gate `A-W6-99` (G6) still BLOCKED:** Both `E-W7-01` and `A-W7-80` were started with `--force` on the human's explicit instruction because `make bench` requires root for Linux `netem` namespaces. Before running real `make bench` to unblock `A-W6-99`, fix **AUD-01, AUD-02, AUD-03, and AUD-04** so the benchmark numbers collected as root are valid.
4. **Untracked partial root run in working tree:** `bench/results/h1/` is an untracked directory (96 KB, owned by root/nobody, missing `meta.json` and `runs/*.jsonl`) left over from an interrupted `sudo` run. Remove it (`sudo rm -rf bench/results/h1`) before `A-W7-02` / `A-W8-01`.
