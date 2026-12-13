---
name: raise-pr
description: Open the draft PR and take it to ready. Use once the plan's steps are done and checks pass.
---
# raise-pr

## Before every PR
0. Once the PR is open, `bin/hw-pr ready-check <pr-url>` must pass before you mark it ready
   (CI green, no conflicts, title format, base branch, reviewers requested).

1. **QA like a tester.** Anything with a UI is checked in a real browser (use the browser tool the
   user's rules name; if none is named or available, ask Herdwright). Work without a UI is exercised for
   real (run the CLI, call the API, run the job). Cover the happy path, the task's edge cases and
   nearby regressions, and record what you verified. A PR without QA is not done.
2. **Self-review** for clean, readable, maintainable code that follows existing patterns; no debug
   leftovers or dead code; tests where the repo has them. Run lint, type check and tests.

Helpers that do the mechanical part without a model (each has `--help`; use them before doing it by hand):
- `bin/hw-checks run <repo> [--dir <worktree>]` runs the repo's lint, type check and tests from its `checks`
  block in `config/projects.json`; if the repo has none, say so to Herdwright and run its own commands.
  `--clone [--ref <sha>]` checks a fresh clone at that commit instead (node from nvm, frozen install), touching no
  checkout; the clone is removed after unless `--keep`.
- `bin/hw-review prep <pr-url>` (or `--dir <worktree> --base <branch>`) lists debug leftovers, source files
  without a test change, new dependencies, migrations and secret-looking lines in a diff: run it on your own diff
  before raising a PR. `hw-review check-draft <file>` checks a review draft.
- `bin/hw-qa plan <T-id>` gives the QA case skeleton for your task; `hw-qa report-check <dir>` checks a QA report.

## Steps

1. Commit on your branch in the user's format; never push a base branch.
2. Open the PR as a draft with the title format, base branch and description the user's rules give.
3. `hw-pr wait <pr-url>` until CI settles; fix red CI.
4. `hw-pr ready-check <pr-url>` must pass before marking it ready; then request the listed reviewers.
5. Report the PR in `HW:DONE`.
