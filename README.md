# QUIC-lite agent kit (for opencode CLI)

Drop this folder's contents into the ROOT of your project repo. It gives weak AI agents (and students) everything they need to build the 8-week QUIC-lite over UDP project from your plan, in tiny steps, with a full written record.

## What you get
| Path | What it is |
| --- | --- |
| `AGENTS.md` | The 10 rules every agent must follow (opencode loads it automatically). |
| `.opencode/commands/*.md` | Slash commands: `/begin`, `/task`, `/resume`, `/finish`, `/stuck`, `/review`, `/gate`, `/report`, `/manual`. |
| `PROMPTS.md` | The same prompts as plain text, for models or versions without slash commands. |
| `scripts/agentkit.py` | Helper (Python standard library only): picks tasks, enforces order, records every command and step, validates the journal, builds the student manual. |
| `docs/agent/` | The task loop, logging rules, coding rules, when-stuck rules, glossary, human checklist. `docs/agent/tasks/` has 115 small tasks, one file per role (A-E) over 8 weeks. |
| `docs/spec/` | Your original plan (converted) plus pinned specs: wire format, Python contracts, algorithms, test catalog, weekly gates. |
| `docs/adr/` | Decision records; `0001` lists every detail the kit pinned where the plan was silent. |
| `docs/manual/` | The student manual. `STEPS.md` grows by itself every time a task is finished. |
| `progress/` | Status, per-task journals, gate evidence, blockers. |

## Start (5 minutes)
1. Copy everything into an empty git repo, commit it.
2. `python scripts/agentkit.py check` - must print `OK: 115 tasks ...`.
3. Open opencode in the repo root (never run `/init`). Connect a model with `/connect`.
4. Role A types `/begin A`. Everyone else starts after A finishes A-W1-02 (the helper script enforces this).
5. After each task the agent stops. Look at `progress/journal/<ID>.md`, then type `/begin <ROLE>` again for the next task.

## How the record works (nothing relies on the agent's memory)
- `start` creates `progress/journal/<ID>.md` with the task text and empty sections.
- `log` adds timestamped step lines; `run -- <cmd>` records the command, exit code and output.
- `done` refuses to finish unless: journal sections 1-4 are filled, section 4 has 3+ numbered steps and a code block, 2+ steps were logged, and the last recorded command passed.
- `done` then appends the "reproduce by hand" steps to `docs/manual/STEPS.md`, so the manual is built from real work.
- A task never starts until its dependencies are done; week N+1 tasks wait for gate G(N); a failed gate blocks them.

## Order and roles
A = tech lead (wire, Connection, gates), B = streams, C = recovery + congestion, D = crypto + handshake + io, E = simulator, tests, benchmarks. Each student takes one letter. Reviewer pairs: A by C, B by A, C by B, D by E, E by D (use `/review <ID>`).

## Things only humans can do
See `docs/agent/06-human-checklist.md` (CODEOWNERS handles, branch protection, `sudo` for netem, recording the fallback video, rehearsals, the release tag). Tasks marked `Human: yes` stop and ask you.

## Honest limits
- The helper script and the task graph are tested (the graph has no cycles and all dependencies exist). The opencode slash commands follow the documented format (`.opencode/commands/*.md`, `$1`, `` !`cmd` ``) but have not been run inside opencode itself; if your version names the folder differently, rename `.opencode/commands` accordingly and use `PROMPTS.md`.
- The specs pin details the plan left open (frame type bytes, ACK layout, key labels). They are listed in `docs/adr/0001-kit-pinned-details.md`; change them only through an ADR.
- Very weak models can still make mistakes. The guard rails (one task, tests, enforced journal, review step, gates) are there to catch that early. Use a stronger model for A and E tasks if you can.
