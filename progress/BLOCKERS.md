# Blockers (humans: read this first)

- [2026-11-25 22:53:18] **A-W1-08** (Frame encoders): task's ACK bytes say 100 = one byte 0x64, spec varint says 40 64 (100 > 63); need a decision  -> journal: progress/journal/A-W1-08.md
- [2026-12-01 10:25:51] **A-W2-80** (Fix gate G2 findings for role A): Cannot start: progress/gates/G2.md (the task's only Read file and source of FAIL rows) does not exist because gate G2 has not run  -> journal: progress/journal/A-W2-80.md
- [2026-12-01 11:19:40] **A-W2-04** (Wire handshake, streams and recovery together): make check fails on 8 tests in 4 out-of-scope test files  -> journal: progress/journal/A-W2-04.md
