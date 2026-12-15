---
description: Close the current task (journal, done, commit)
---
Finish the task in progress. Rules in `AGENTS.md` apply.

**Step 0 - find the task.** Run `python scripts/agentkit.py current` with the bash tool and use its real output to get `<ID>` and the task text.

Do exactly this, in order:
1. Run every command of the task's `Done when:` line with `python scripts/agentkit.py run -- ...` (and `make check` if A-W1-01 is done). If one fails, do NOT continue: fix it or follow `docs/agent/04-when-stuck.md`.
2. Fill journal sections 1 to 4 (replace every `<FILL>`), section 5 (or `none`). Follow `docs/agent/02-logging-and-manual.md`.
3. Run `python scripts/agentkit.py done <ID>`. If it prints NOT DONE, fix exactly those lines and run it again.
4. Commit: `git add -A && git commit -m "<ID>: <title>"`.
5. Tell the human the result in one short message and STOP.
