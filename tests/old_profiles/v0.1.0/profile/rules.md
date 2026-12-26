# Rules for workers

Written at the user's first run, before they gave any conventions of their own: follow the repo itself. Their own
rules, once they give them, replace these.

## Branches
- Name the task branch the way the repo's recent branches are named: list them with
  `git branch -a --sort=-committerdate` in the repo and follow the ten most recent.
- Herdwright creates your branch and worktree; stay on it.

## Commits
- Write each commit message the way the repo's recent ones are written (`git log -10` in the repo).
- Commit only on your own task branch.

## Push and PR
- Push your own task branch to the remote without being told; never push any other branch.
- This covers task branches in the user's project repos only: never push a branch of Herdwright's own checkout, such
  as its profile branch, which may hold details the user keeps local.
- Open a PR only when the user says so for this task.
- If the repo has no remote, say so in your HW:DONE; that is not a failure.

## A new or tiny repo with nothing to copy
- When the repo has no branch besides its base, or fewer than three commits: name the branch `feat/`, `fix/`, `chore/`
  or `docs/` (from the task) followed by a short description in lowercase with hyphens, e.g. `feat/add-maintainer-line`;
  write each commit message as one short line in the imperative mood, e.g. "Add a maintainer line to the README".
- Say in your HW:DONE which convention you followed and why.
