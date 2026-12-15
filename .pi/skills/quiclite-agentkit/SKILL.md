---
name: quiclite-agentkit
description: Run the QUIC-lite student team workflows for scripts/agentkit.py - begin a role session, start ONE task, finish and commit it, review a task, run the weekly gate, resume after a crash, report progress, polish the student manual, or block a task when stuck. Use whenever work in this repo touches tasks, journals, gates, reviews or progress status.
license: MIT
metadata:
  migrated-from: .opencode/commands
---

# QUIC-lite agentkit workflows

This is the Freepi/Pi copy of the nine `.opencode` commands. The full text of every workflow lives in
`.pi/prompts/<name>.md`, the plain OpenCode originals in `.opencode/commands/<name>.md`.
Read the matching file before running that workflow; it is the authoritative wording.

`AGENTS.md` rules still apply to everything below. One task per session. Log every step. Never fake success.

## The helper script (stdlib only)

```
python scripts/agentkit.py next A          # which task is next for role A
python scripts/agentkit.py show A-W1-06    # print a task
python scripts/agentkit.py start A-W1-06   # begin: creates the journal, marks in_progress
python scripts/agentkit.py log "text"      # add a line to the journal step log
python scripts/agentkit.py run -- pytest tests/unit/wire -q   # run + record a command
python scripts/agentkit.py done A-W1-06    # finish: checks the journal, updates progress
python scripts/agentkit.py blocked A-W1-06 "why"              # give up cleanly
python scripts/agentkit.py list --role A   # all tasks of a role
python scripts/agentkit.py current         # what is in progress right now
python scripts/agentkit.py report          # weekly summary data
```

## Workflows

Each one also exists as a slash command (`/begin A`, `/task A-W1-06`, ...) from `.pi/prompts/`.
Run the "first command" with the bash tool and act on its REAL output; never guess it.

| Command | Use when | First command | Full text |
|---|---|---|---|
| `/begin <ROLE>` | starting a session for a role | `python scripts/agentkit.py current` then `python scripts/agentkit.py next <ROLE>` | `.pi/prompts/begin.md` |
| `/task <ID>` | the human names one task | `python scripts/agentkit.py start <ID>` | `.pi/prompts/task.md` |
| `/finish` | closing the task in progress | `python scripts/agentkit.py current` | `.pi/prompts/finish.md` |
| `/review <ID>` | reviewing someone else's finished task | `git show --stat --format=%s HEAD` | `.pi/prompts/review.md` |
| `/gate <n>` | Friday gate, role A only | `python scripts/agentkit.py start A-W<n>-99` | `.pi/prompts/gate.md` |
| `/resume` | after a crash or lost context | `python scripts/agentkit.py current` | `.pi/prompts/resume.md` |
| `/report` | weekly summary for humans, no edits | `python scripts/agentkit.py report` | `.pi/prompts/report.md` |
| `/manual <ID>` | polishing one manual entry | `cat progress/journal/<ID>.md` | `.pi/prompts/manual.md` |
| `/stuck` | same problem failed 3 times | `python scripts/agentkit.py current` | `.pi/prompts/stuck.md` |

## Hard stops

- `CANNOT START` from `start` -> tell the human why and stop; do not work around it.
- No role letter after `/begin` -> ask for A, B, C, D or E and stop.
- `NOT DONE` from `done` -> fix exactly the listed lines, run it again.
- Stuck three times -> `/stuck`, write the journal section 5, `blocked`, tell the human, stop.

## Related docs

- `docs/agent/01-task-loop.md` - the step-by-step task loop (never skip or reorder).
- `docs/agent/02-logging-and-manual.md` - journal and manual rules.
- `docs/agent/04-when-stuck.md` - the blocker procedure.
- `docs/spec/05-gates.md` - gate criteria; evidence goes to `progress/gates/G<n>.md`.
