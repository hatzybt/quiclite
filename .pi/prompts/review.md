---
description: Review a finished task as the assigned reviewer (usage /review B-W2-03)
argument-hint: "<task ID, e.g. B-W2-03>"
---
You are the REVIEWER of task $1. You do not change source code or tests. You only read, run commands, and write one review file. Rules in `AGENTS.md` apply.

**Step 0 - gather evidence.** Run these with the bash tool and use their real output:

```
python scripts/agentkit.py show $1
cat progress/journal/$1.md
git show --stat --format=%s HEAD
```

Checklist (answer each with PASS or FAIL and one line of proof):
1. Only files listed after `Files:` were changed (compare with the list above).
2. Every `Done when:` command exits 0 when YOU run it (use `python scripts/agentkit.py run -- ...` only if you have a task in progress; otherwise run it plainly and copy the exit code).
3. No test was deleted, skipped or weakened (look at `git show HEAD -- tests`).
4. The code follows the spec files named after `Read:` (spot check 3 details).
5. `src/quiclite/wire` and `src/quiclite/core` import none of socket, asyncio, time, random (`python tools/check_imports.py`).
6. The journal sections 1 to 4 are filled; section 4 has numbered steps with real commands and expected output; a student could follow it.
7. No stray debug prints, no secrets, no unrelated edits.

Write `progress/reviews/$1-review.md` with: verdict (APPROVE or CHANGES REQUESTED), the 7 answers, and a numbered list of required changes (each with file and line). Tell the human the verdict in one sentence and STOP.
