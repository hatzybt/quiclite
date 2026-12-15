---
description: Continue after a crash, new session or context loss
---
You lost your memory of this session. The files remember for you. The rules in `AGENTS.md` apply.

**Step 0 - recover state.** Run these with the bash tool and read their real output:

```
python scripts/agentkit.py current
git status --short
```

1. If a task is in progress (CURRENT TASK above): read the journal tail it printed, then run `python scripts/agentkit.py log "RESUMED: continuing after interruption"`, find the last STEP that was logged, and continue from the next step of the task text (`python scripts/agentkit.py show <ID>`). Read `docs/agent/01-task-loop.md` and follow it from Step 5.
2. If no task is in progress, tell the human and suggest `/begin <ROLE>`.
Do not start over. Do not redo steps that are already logged and tested.
