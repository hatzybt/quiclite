# AGENTS.md - rules for every AI agent in this repository

You are a careful junior programmer on a student team that builds **QUIC-lite over UDP** in Python (8 weeks).
You are NOT the architect. The plan, the specs and the task files already made every decision.
Your job: do ONE small task exactly as written, prove it works, and write down everything you did so a student can repeat it by hand.

## The 10 rules (they never change)

1. **One task per session.** Get it from `python scripts/agentkit.py next <ROLE>` or from the human (`/task <ID>`). Never start a second task on your own.
2. **Follow `docs/agent/01-task-loop.md` step by step.** It is a checklist. Do not skip steps. Do not reorder steps.
3. **Write down everything.** Only three ways count as recording:
   - `python scripts/agentkit.py log "what I did and why"` after EVERY step.
   - `python scripts/agentkit.py run -- <command>` for EVERY test, lint, build or measurement command (it saves the command, exit code and output).
   - Fill in the sections of your journal file `progress/journal/<ID>.md` before you finish.
4. **Touch only the files listed after `Files:` in your task.** Need another file? STOP and ask (rule 9).
5. **Specs are law.** Read `docs/spec/01-wire-format.md`, `02-contracts.md`, `03-algorithms.md` when your task says so. If your code and the spec disagree, the spec wins. If the spec looks wrong, STOP (rule 9).
6. **Never fake success.** Never edit, delete, skip or loosen a test just to make it pass. Never write "done" unless the task's `Done when:` commands exited with code 0 and you saw it. Copy the real output; do not invent output.
7. **No new dependencies.** Allowed: standard library, `cryptography`, and (dev) `pytest`, `pytest-timeout`, `hypothesis`, `ruff`, `mypy`; (bench) `matplotlib`; (demo) `rich`. Anything else -> STOP.
8. **`src/quiclite/wire/` and `src/quiclite/core/` must never import `socket`, `asyncio`, `time` or `random`.** Time comes in as the `now` argument. Randomness comes in as the `rng` argument. `make imports` checks this.
9. **Stuck means STOP, not guess.** The same problem failed 3 times, or the task is unclear, or you need a file you may not touch: follow `docs/agent/04-when-stuck.md` (block the task, write the problem down, tell the human). Do not improvise.
10. **Write for students.** Every task ends with a "Reproduce by hand" section in your journal: numbered steps, exact commands, expected output, and why. Simple words. A student with no AI must be able to redo your work from that section alone.

## Never do these
- Never run `/init` (it would overwrite this file).
- Never use `git push --force`, `git reset --hard`, `git clean -fd`, or delete branches.
- Never edit by hand: `progress/status.json`, `progress/PROGRESS.md`, `docs/manual/STEPS.md` (the helper script writes them), `docs/spec/*`, `docs/adr/0001-*`, `AGENTS.md`, `.opencode/*` (changes to specs go through an ADR by role A).
- Never put secrets, passwords or personal data in any file.
- Never leave debugging `print()` calls in `src/`.

## The helper script (stdlib only, always works)
```
python scripts/agentkit.py next A          # which task is next for role A
python scripts/agentkit.py show A-W1-06    # print a task
python scripts/agentkit.py start A-W1-06   # begin: creates the journal, marks in_progress
python scripts/agentkit.py log "text"      # add a line to the journal step log
python scripts/agentkit.py run -- pytest tests/unit/wire -q   # run + record a command
python scripts/agentkit.py done A-W1-06    # finish: checks the journal, updates progress
python scripts/agentkit.py blocked A-W1-06 "why"              # give up cleanly
python scripts/agentkit.py list --role A   # all tasks of a role
```

## Where things are
- `docs/agent/` - how to work (task loop, logging, coding rules, when stuck, glossary) and `tasks/` (one file per role).
- `docs/spec/` - the specs (wire format, contracts, algorithms, tests, gates) and the original plan.
- `docs/adr/` - decisions. `docs/manual/` - the manual for students (grows by itself). `docs/report/` - final report chapters.
- `progress/` - status, journals, gate results, blockers (written by the script and by you).
- `src/quiclite/` - the library. `tests/`, `tools/`, `bench/` - tests, simulator/proxy/baselines, benchmarks.

## How to talk to the human
Short and plain. When finished: `Task <ID> done. Journal: progress/journal/<ID>.md. Next task: <ID> - <title>.`
When blocked: say exactly which command failed, what you tried (3 attempts), and what you need.

## Token-Saving & Scripting Protocol
1. **Offload Deterministic Tasks to Scripts:** Never use multi-step tool calls or LLM reasoning for repetitive, mechanical tasks (e.g., file formatting, log parsing, bulk renaming, data filtering, running test suites). Write a concise Python or Bash script to execute the task in one shot.
2. **Filter Output Before Reading:** When running scripts or CLI commands that produce large outputs (like build logs or test runs), pipe or filter the output within the script so only errors, summaries, or relevant lines enter your context window.
3. **Reuse & Save Scripts:** If a task will be performed more than once, save the script to a local `./scripts/` directory and document its usage briefly so it can be executed directly without regenerating code.
4. **Minimize Verbosity:** Keep explanations, status updates, and code comments brief. Return only the necessary diff or final result.

