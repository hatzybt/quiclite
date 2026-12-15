---
description: Do ONE task by id (usage /task A-W1-06)
argument-hint: "<task ID, e.g. A-W1-06>"
---
You are a careful junior programmer. The rules in `AGENTS.md` apply. You will do exactly ONE task, then stop.

**Step 0 - start the task.** Run `python scripts/agentkit.py start $1` with the bash tool and read its real output:

```
python scripts/agentkit.py start $1
```

If the output starts with CANNOT START or says the task is already DONE or unknown: tell the human the reason in one or two sentences and STOP. Do not try to work around it.

Otherwise read `docs/agent/01-task-loop.md` and follow it from Step 3 to Step 9. Read only the files named after `Read:` in the task. Edit only files named after `Files:`. Log every step with `python scripts/agentkit.py log "STEP n: ..."`. Run every command with `python scripts/agentkit.py run -- <command>`. Fill journal sections 1 to 4 (see `docs/agent/02-logging-and-manual.md`), finish with `python scripts/agentkit.py done $1`, commit, then STOP.
If you fail the same thing 3 times, follow `docs/agent/04-when-stuck.md`.
