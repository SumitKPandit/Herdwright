---
name: wrap-up
description: Decide whether a worker session/worktree can be closed and close it cleanly; mark tasks done.
---

# Wrap up

A session can be closed when `bin/hw landed <S>` passes (exit 0). It is the script's landed-work test,
so don't re-derive it by hand: commits pushed, nothing uncommitted, its PR merged or closed (or no PR),
the task's plan complete, no open questions. If it fails it prints exactly what blocks closing; tell the
user, or fix it (e.g. a worker finishes the plan), rather than forcing. Also check that nobody is waiting
for the worker to act (e.g. PR review fixes requested → keep it, or respawn later).

First harvest the workers' Learnings from the task's record (its `learnings` events in `bin/hw task show T<id>`:
a build's DONE that started its own review and QA never reached you) into `profile/knowledge/repos/<repo>.md`
following the `learn` skill. Then `bin/hw close <S>`: it runs the same landed-work test and refuses to remove a worktree that
isn't landed or that holds ignored user files. It names those files and leaves the session open (`keep-worktree` closes
the session while keeping the worktree; never pass `force` or `force-unfinished` without the user's OK). Otherwise cleanup is automatic:
close removes the landed worktree and, for in-place (non-git) projects, the session's scratch folder `<project>/T<id>-<agent>`,
and prints what it removed or kept. Scratch is kept when a nested git repo in it has tracked changes or commits no remote
has, and any file outside such a repo is kept and listed (`keep-scratch` keeps it regardless). Tell the user it was closed, what was kept and why, and where to resume from (PR/branch).

Mark the task: `pr_open` while PRs await review/merge; `done` only when the user says it's done
or the PR is merged (`bin/hw-pr state <url>`: verdict `merged`). Commit the profile.

Tell the user about any worktree or scratch folder `bin/hw close` kept.

Closing or untracking a session is not delivery of its task. Check the original acceptance
criteria and record the actual output: for published documentation, its live URL and verified
content/rendering; for an assessment, the report and its acceptance, not an implemented solution.
Local drafts, a finished worker turn, or a handoff to another task must not be counted as a
completed user deliverable. Record transferred work against its continuing task explicitly.

For an inline GitHub review, compare the approved payload with the published review's state,
body and commit, and every comment's body, path, original line anchor, side and original commit.
Verify the exact count and absence of duplicate matching reviews; save a receipt with URLs.
Use the PR-wide comments endpoint: per-review responses can omit original line anchors.
`gh api --paginate --slurp` cannot use `--jq`; parse its collected JSON separately.
Why: command success alone does not establish exact delivery.
An existing review target is not a PR authored by the publisher. If `landed` blocks
only because that target remains open, never force cleanup or claim it merged.
Close only the session with `keep-worktree keep-scratch`, retaining the receipt and
artifacts for resumption.

Keep historical source verification, current artifact verification and user approval distinct.
Rewritten or split pages can lose context even when their source was verified: record checks
against the final pages and their citations, rather than inheriting verification from the source
material or from approval of the structure and style.

Parking: if the user pauses a task with unpublished work, ask whether to push a WIP branch;
otherwise keep the worktree (`bin/hw close <S> keep-worktree`) and set task status `parked`.
