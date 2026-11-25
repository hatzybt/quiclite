# Copy-paste prompts

Use the slash commands in opencode (they live in `.opencode/commands/`). If your opencode version does not show them, paste the plain-text prompt instead. Replace `<ROLE>` (A-E) and `<ID>` (like `B-W2-03`).

## 0. One-time setup (human)
```
git init && git add -A && git commit -m "agent kit"
opencode            # start the TUI in the repo root. NEVER type /init.
```
First prompt for the whole team's lead (role A), plain text:
```
Read AGENTS.md and docs/agent/01-task-loop.md. Then run: python scripts/agentkit.py check
and tell me the result. Do not change any file.
```

## 1. Start a session (every day, every role)
Slash command: `/begin <ROLE>`
Plain text:
```
Read AGENTS.md. You are role <ROLE>. Run: python scripts/agentkit.py current ; python scripts/agentkit.py next <ROLE>
If a task is in progress, continue it. Otherwise start the NEXT TASK with python scripts/agentkit.py start <ID>.
Follow docs/agent/01-task-loop.md step by step. Do exactly one task, record every step with
python scripts/agentkit.py log and python scripts/agentkit.py run --, fill the journal, run done, commit, then stop.
```

## 2. Do a specific task
Slash command: `/task <ID>`
Plain text:
```
Read AGENTS.md. Run: python scripts/agentkit.py start <ID>
Do ONLY this task, following docs/agent/01-task-loop.md from Step 3. Edit only the files after "Files:".
Log every step. Run every command through python scripts/agentkit.py run --. Fill journal sections 1-4.
Finish with python scripts/agentkit.py done <ID>, then commit with message "<ID>: <title>", then stop.
```

## 3. Continue after a crash or a new session
Slash command: `/resume`
Plain text:
```
Read AGENTS.md. Run python scripts/agentkit.py current and git status --short.
Continue the task in progress from the last logged STEP. Do not start over.
```

## 4. Close a task
Slash command: `/finish`
Plain text:
```
Run the "Done when" commands of the current task with python scripts/agentkit.py run --.
Fill every <FILL> in progress/journal/<ID>.md (sections 1-4), write section 5, run python scripts/agentkit.py done <ID>,
fix whatever it lists under NOT DONE, commit, and stop.
```

## 5. The agent is stuck or confused
Slash command: `/stuck`
Plain text:
```
Stop. Follow docs/agent/04-when-stuck.md exactly: log STUCK, write the problem in journal section 5,
run python scripts/agentkit.py blocked <ID> "<reason>", tell me what you need, and stop. Do not try another idea.
```

## 6. Review someone else's finished task (reviewer role)
Slash command: `/review <ID>`
Plain text:
```
You are the reviewer of <ID>. Do not change code. Read python scripts/agentkit.py show <ID> and progress/journal/<ID>.md.
Check: only allowed files changed; Done-when commands pass; no test weakened; spec followed; no forbidden imports in wire/ and core/;
journal sections 1-4 usable by a student. Write progress/reviews/<ID>-review.md with APPROVE or CHANGES REQUESTED and a numbered list.
```

## 7. Friday gate (role A)
Slash command: `/gate <N>`   (N = 1..7)
Plain text:
```
You are role A. Run python scripts/agentkit.py start A-W<N>-99 and do the task: run every criterion of gate G<N> from
docs/spec/05-gates.md with python scripts/agentkit.py run --, write progress/gates/G<N>.md with PASS/FAIL per row,
block the task if anything fails (name the owner role of each failure), otherwise finish it.
```
After a failed gate each owner runs `/task <ROLE>-W<N>-80` (a generated fix task), then A runs `python scripts/agentkit.py reopen A-W<N>-99` and `/gate <N>` again.

## 8. Weekly summary and manual polish
- `/report` - 12-line summary for the team.
- `/manual <ID>` - make the student manual entry of a finished task complete and checked.

## 9. Tips for weak models
- Keep each session to one task. Start a fresh session (`/resume`) when the chat gets long.
- If the model skips logging, paste: `You skipped recording. Run python scripts/agentkit.py current, then log what you did so far as STEP lines, then continue.`
- If it edits files outside the task: `Undo that with git restore <file>. Only the files after "Files:" may change.`
- If it claims success without output: `Run the Done-when command with python scripts/agentkit.py run -- and show me the exit code.`
