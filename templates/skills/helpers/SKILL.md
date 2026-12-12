---
name: helpers
description: The scripts that do the mechanical part of checks, review and QA. Use before running checks or writing a findings draft or QA report.
---
# helpers

Helpers that do the mechanical part without a model (each has `--help`; use them before doing it by hand):
- `bin/hw-checks run <repo> [--dir <worktree>]` runs the repo's lint, type check and tests from its `checks`
  block in `config/projects.json`; if the repo has none, say so to Herdwright and run its own commands.
  `--clone [--ref <sha>]` checks a fresh clone at that commit instead (node from nvm, frozen install), touching no
  checkout; the clone is removed after unless `--keep`.
- `bin/hw-review prep <pr-url>` (or `--dir <worktree> --base <branch>`) lists debug leftovers, source files
  without a test change, new dependencies, migrations and secret-looking lines in a diff: run it on your own diff
  before raising a PR. `hw-review check-draft <file>` checks a review draft.
- `bin/hw-qa plan <T-id>` gives the QA case skeleton for your task; `hw-qa report-check <dir>` checks a QA report.
