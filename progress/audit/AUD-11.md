# AUD-11 - Test-suite blind spots, coding-rule gap, missing H5/C3 coverage, and fabricated GUI MITM metrics

- **ID:** AUD-11
- **Severity:** S3 (debt weakening test confidence and presentation/report completeness)
- **Owner role:** E
- **Location:** `tests/unit/wire/test_codec_fuzz_r1.py:120`, `tests/sim/test_r7_blackhole.py:35,84,104,167`, `tests/sim/test_r4_ack_loss.py:53`, `tests/sim/test_r5_tail_loss.py:63`, `bench/run.py`, `bench/plot.py`, `tools/gui/engines.py:1088,1168-1170`
- **Spec reference:** `docs/agent/03-coding-rules.md` (Tests: *"Property tests use `hypothesis`; put `@settings(max_examples=..., deadline=None)` on them."*), `docs/spec/04-test-catalog.md` (R1, R4, R5, R7, C3, H5)

## Problem

Five verification and report-readiness gaps were confirmed:

1. **Missing `@settings` on R1 Hypothesis test (`tests/unit/wire/test_codec_fuzz_r1.py:120`):** `test_truncated_encoding_returns_or_raises_decode_error` has `@given(truncated_encodings())` without `@settings(max_examples=..., deadline=None)`. It violates `03-coding-rules.md` and only runs Hypothesis's default 100 examples (with default 200 ms deadline) instead of the catalog R1 budget.
2. **R4, R5, and R7 run with `encrypt=False`:** `tests/sim/test_r4_ack_loss.py:53`, `tests/sim/test_r5_tail_loss.py:63`, and `tests/sim/test_r7_blackhole.py:104,167` all construct `Config(encrypt=False, ...)`. In `test_r7_blackhole.py`, line 84's docstring even claims *"Two connections on an encrypted simulated link"*. Additionally, `test_r7_blackhole.py` starts the permanent blackhole pre-handshake with `idle_timeout=5.0`, hiding AUD-06.
3. **Catalog coverage gaps for C3 and H5:**
   - **C3** (20 Mbit/s bounded queue, 60 s, sawtooth + >=70% goodput) has no automated simulator test (only the root-only `bench/first_run.py`).
   - **H5** (50 MB bulk goodput at 0/1/2% loss for QUIC-lite vs TCP reno/cubic) has no `goodput_mbps` field in `bench/run.py`'s `meta.json` summary and no plot/table generator in `bench/plot.py`. (Note also: `tools/netem/setup_ns.sh` applies `loss%` to BOTH `qa` and `qb` directions, whereas `bench/run.py --sim` only applies `loss%` to `link_cs` and leaves `link_sc` lossless.)
4. **Fabricated fields in GUI Tab 3 (`tools/gui/engines.py:1088, 1168-1170`):** `MitmEngine._run_pinned_attack()` hardcodes `"elapsed_ms": 0.4`, and `_run_pinned_direct()` only runs `Handshake` (never sends a `STREAM` packet or seals/opens bytes) yet hardcodes `"elapsed_ms": 0.3`, `"server_got": marker`, and `"client_got": f"ROGER-{len(marker.encode())}"`. In a live demo Q&A, presenting simulated strings as delivered payload is misleading.

## Evidence

Recorded via `python scripts/agentkit.py run --` in `progress/journal/A-W7-80.md`:

```bash
.venv/bin/python -c "
import ast
from pathlib import Path
src = Path('tests/unit/wire/test_codec_fuzz_r1.py').read_text()
for node in ast.walk(ast.parse(src)):
    if isinstance(node, ast.FunctionDef):
        decs = [ast.unparse(d) for d in node.decorator_list]
        if any('given' in d for d in decs) and not any('settings' in d for d in decs):
            print('missing @settings:', node.name, 'line', node.lineno)
"
grep -n 'encrypt=False\|elapsed_ms\|server_got.*marker\|@given' \
  tests/sim/test_r4_ack_loss.py tests/sim/test_r5_tail_loss.py \
  tests/sim/test_r7_blackhole.py tests/unit/wire/test_codec_fuzz_r1.py \
  tools/gui/engines.py
```

Real recorded output:

```text
Hypothesis without @settings: [('tests/unit/wire/test_codec_fuzz_r1.py', 121, 'test_truncated_encoding_returns_or_raises_decode_error')]
tests/sim/test_r4_ack_loss.py:53:    config = Config(encrypt=False, idle_timeout=30.0)
tests/sim/test_r5_tail_loss.py:63:    config = Config(encrypt=False, idle_timeout=30.0)
tests/sim/test_r7_blackhole.py:104:    config = Config(encrypt=False, idle_timeout=IDLE_TIMEOUT)
tests/sim/test_r7_blackhole.py:167:    config = Config(encrypt=False, idle_timeout=BLACKHOLE_IDLE_TIMEOUT)
tests/unit/wire/test_codec_fuzz_r1.py:91:@given(frame_lists)
tests/unit/wire/test_codec_fuzz_r1.py:99:@given(st.binary(max_size=2000))
tests/unit/wire/test_codec_fuzz_r1.py:120:@given(truncated_encodings())
tools/gui/engines.py:975:                "elapsed_ms": round(res.elapsed_s * 1000.0, 1),
tools/gui/engines.py:1088:            "elapsed_ms": 0.4,
tools/gui/engines.py:1168:            "server_got": marker,
tools/gui/engines.py:1170:            "elapsed_ms": 0.3,
```

## Suggested fix (ready-to-paste task block)

```text
### E-W7-87 - Close R1/R7/H5 test gaps and measure real bytes in GUI MitmEngine (AUD-11)
Depends on: A-W7-80
Files: tests/unit/wire/test_codec_fuzz_r1.py, tests/sim/test_r7_blackhole.py, bench/run.py, tools/gui/engines.py
Read: progress/audit/AUD-11.md, docs/agent/03-coding-rules.md, docs/spec/04-test-catalog.md
Steps:
1. Add `@settings(max_examples=2000, deadline=None)` to `test_truncated_encoding_returns_or_raises_decode_error` in `tests/unit/wire/test_codec_fuzz_r1.py`.
2. Switch `tests/sim/test_r7_blackhole.py` to `encrypt=True` (matching its docstring) and make sure `bench/run.py` computes `goodput_mbps` in `meta.json` for H5 (and applies matching symmetric loss in `--sim` or documents the one-way vs two-way difference).
3. In `tools/gui/engines.py` `MitmEngine._run_pinned_attack()` and `_run_pinned_direct()`, measure real elapsed time with `time.perf_counter()` and seal/open the actual `marker` payload with the derived `PacketKeys` instead of hardcoding `0.3`/`0.4` ms and fake strings.
Done when: `python scripts/agentkit.py run -- pytest tests/unit/wire/test_codec_fuzz_r1.py tests/sim/test_r7_blackhole.py tests/e2e/test_gui_demo.py -q` and `python scripts/agentkit.py run -- make check` both exit 0.
```
