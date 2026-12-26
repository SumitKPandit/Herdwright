---
name: check-workers
description: Inspect worker sessions after a watcher event or when the user asks for status; classify each as question / done / blocked / still working and act.
---

# Check workers

The watcher already does the routine work in code: it reads each worker's reports,
records questions (`q add`), PR URLs, session/task status and the done-log itself, answers
allow-listed permission prompts, nudges a worker that went idle without a report (waking me only on a
repeat), and flags a usage limit and wakes me once. Each event it prints is
`[E<id>] S<s> T<t> <agent> …` followed by the extracted text (question ids, PR, QA). So:

1. **Read `playbook.md` and `failure-modes.md` first**, once per session: they are not loaded at start, and their
   lessons and guards are about handling workers.
   **Read the event text once and trust it.** Don't re-read the worker's screen for what the event
   already contains. `bin/hw start` lists every un-acked event.
2. **Act on each kind:**
   - `HW:QUESTION` / `HW:BLOCKED` (already recorded) → ask the user: the worker's trade-offs and
     recommendation, verbatim.
   - a finished build's `HW:DONE` never arrives: the watcher closes the session and starts its review and QA itself
     (queued when no slot is free). `S<s> T<t> build finished and was closed; review not started: …` means it could
     not: do what the line says, then spawn it. A build's DONE that does arrive needs judgment (`finish` not run, a PR
     with no QA).
   - `HW:DONE` → tell the user; consider `wrap-up`. A `⚠ PR with no real QA` line means send it back to
     QA first (the manual, directive 6); the task is not set to `pr_open` until QA is real. Whenever you send
     a worker's work back, log it: `bin/hw log T<id> "S<id> <why>" kind=sendback`
     (a `ready-check` send-back says `ready-check` in the text). An analyst or review task closes itself on its DONE
     (`T<id> closed` in the event) unless a question of it is open: anything the user still owes after it (a draft
     awaiting their OK to post, a report they must act on) is recorded with `bin/hw q add T<id> "<what>"`, so it stays
     under "Waiting on you".
   - `USAGE LIMIT` → tell the user; the worker resumes by itself after the reset (check that it did).
   - `PROTOCOL LAPSE again` → read the worker's screen (`herdr agent read <agent> --source recent-unwrapped
     --lines 150`) and decide: re-prompt, ask the user, or treat as gone.
   - `STALL` / `USAGE without plan progress` / `still blocked` → `bin/hw-crew state <S>` (branch, dirty and
     unpushed counts, diffstat, PR, plan progress) and `bin/hw-plan progress T<id>` (exit 1 = a step ran past
     twice its estimate); use `bin/hw-crew peek <S>` only if those facts are not enough, then redirect the worker.
     A worker's `HW:WAITING` (on its own background run, or on you) is logged once and wakes no one, with no
     nudge or lapse; only a wait past the stall limit raises a `STALL`.
   - a worker's first event, or a plan you haven't checked → `bin/hw-plan lint T<id>`; send a plan with
     problems back before it goes further.
   - `Plan written` (a plan session's `HW:DONE`) → `bin/hw plan check T<id>`, read its rows against the brief's
     requirements, then `bin/hw plan check T<id> ok` and spawn the build; a plan that misses a requirement's test
     or a behaviour to protect goes back to a plan session. With plan approval on, the user sees the plan first: an
     open decision it states that no question holds is recorded with `bin/hw q add T<id> "<decision>"`, so the user
     answers it with the plan (`relay`).
   - a PR URL → `bin/hw-pr state <url>` instead of reading the PR by hand. Before accepting a PR as ready
     for review: `bin/hw-pr ready-check <url>`; send the worker back if it lists problems.
   - when the DB and reality may disagree → `bin/hw-crew reconcile` (`bin/hw start` runs it for running, waiting and
     finished sessions only; closed sessions' worktrees are looked at once a day in the background, by
     `bin/hw closed-work-check`, and unlanded work found there arrives as one wake event, shown by the watcher or
     the next `start`). The same
      check removes eligible landed worktrees of finished tasks that hold no ignored user files. A
     `closed-with-unlanded-work` finding the user has reviewed as deliberate → `bin/hw-crew accept <S> "<reason>"`
     (coordinator action; stays quiet until that worktree's unlanded state changes, then reports again);
     `bin/hw-crew unaccept <S>` reverses it.
   - a `blocked` prompt the watcher left to me → read it with `--source visible`. If the user or the
     profile already authorizes this routine, in-scope operation, answer with `herdr agent send-keys`
     (a one-time approval, never a remembered blanket permission) and verify. Otherwise describe exactly
     what it wants and ask the user. Never infer approval for new scope, outward communication,
     destructive actions or permission changes.
   - a native compaction pause → verify a fresh native completion event and reduced context, not
     merely `idle`. The watcher can queue its routine `Continue` nudge during compaction and the worker
     may resume when it ends. Inspect current state before sending a resume: if already working,
     do not duplicate it; if blocked, inspect the exact UI as above. Treat nudge suppression as an
     automation requirement, not an active guarantee.
   - `GONE` → find out (pane closed? crash?), tell the user, propose resuming with a new session on the
     same branch.
3. **Acks:** on Claude Code the Stop hook retires the events a turn had in front of it when the turn ends: nothing to
   run. On OpenCode, ack what you handled: `bin/hw ack E<id> …` (or `--all`); an un-acked event is shown again once a
   whole turn of yours has ended with it in front of you.
4. Commit the profile if anything changed.
5. The watcher is kept running as `docs/reference.md` "On Claude Code" and "On OpenCode" say for this install's runtime.
   One watcher at a time; a second exits with `WATCH_ALREADY_RUNNING`.
