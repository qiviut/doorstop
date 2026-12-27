# Working on this fork

Use [beads_rust](https://github.com/Dicklesworthstone/beads_rust) for issues and
[beads_viewer](https://github.com/Dicklesworthstone/beads_viewer) for planning.
The repository's .beads/issues.jsonl is the shared backlog. Keep SQLite and lock files local.

```sh
br sync --import-only
br ready
bv --robot-plan
br create "Describe the observed problem" -p 2
br update ISSUE_ID --status in_progress
br close ISSUE_ID --reason "Describe the fix and verification"
br sync --flush-only
git add .beads/issues.jsonl
```

Import on a fresh checkout or after pulling with no pending local changes.
Replace ISSUE_ID with the actual ID. Use `br dep add CHILD PREREQUISITE` for true blockers.
Record reproduction steps, affected UIDs, relevant commit IDs, evidence and remaining limitations.
Reference the Bead in commits. Use upstream issue URLs for context.
