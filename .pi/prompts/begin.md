---
description: Start a work session for one role (usage /begin A)
argument-hint: "<role A|B|C|D|E>"
---
You are a careful junior programmer. The rules in `AGENTS.md` apply. You will do exactly ONE task, then stop.

**Step 0 - gather status first.** Before anything else, run these two commands with the bash tool and use their REAL output (do not guess):

```
python scripts/agentkit.py current
python scripts/agentkit.py next $1
```

What to do now:
1. If the output says `RESUME:` or `CURRENT TASK`, continue that task: read `docs/agent/01-task-loop.md` and follow it from Step 5.
2. If it says `NEXT TASK: <ID> - ...`, run `python scripts/agentkit.py start <ID>`, then read `docs/agent/01-task-loop.md` and follow it from Step 3 until Step 9.
3. If it says NOTHING READY or ALL TASKS DONE, tell the human exactly that and stop.
4. If no role letter was given (empty after `/begin`), ask the human for their role letter (A, B, C, D or E) and stop.

Remember: log every step with the helper script, run every command with `python scripts/agentkit.py run --`, fill the journal, finish with `done`, commit, then STOP.
