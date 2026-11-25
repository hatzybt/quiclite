# progress/

- `PROGRESS.md` - generated overview (done / in progress / blocked / next). Regenerate: `python scripts/agentkit.py report`.
- `status.json` - the machine-readable status of every task. Written by the script only.
- `BLOCKERS.md` - problems agents could not solve. Humans read this first.
- `journal/<ID>.md` - one diary per task: goal, files, result, how to reproduce, problems, full step log.
- `gates/G<n>.md` - evidence for each weekly gate.
- `reviews/<ID>-review.md` - review notes written by `/review`.
- `triage/seed-<n>.md` - one note per failing soak seed.
- `.current` - which task this machine is working on (local, not committed).
