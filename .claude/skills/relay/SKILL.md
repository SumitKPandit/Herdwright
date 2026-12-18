---
name: relay
description: Pass the user's answers or new instructions to the right worker session and record them.
---

# Relay

1. Map each part of the user's message to a Q-id or task. If it's ambiguous which question an
   answer belongs to, ask the user — don't guess.
2. One command does the rest, in the right order: `bin/hw relay Q<id> "<answer, verbatim>" [Q<id> "<answer>" …]`.
   It prompts each worker once with all its answers, records them, and notes them in the session's brief under
   "Decisions already made by the user". An answer that is Herdwright's own, not the user's, takes `--herdwright` (also
   on `q answer`): it is noted under "Decisions Herdwright made" and the worker is told it is Herdwright's. It checks every worker first: an external one refuses the whole
   command, and nothing is sent or recorded for any of them. A worker whose agent is gone is closed (worktree kept) and
   a fresh session of its hat takes the answer; if that cannot start, the output gives the exact `bin/hw spawn` line. A worker that is `working` is not interrupted (a prompt
   mid-task can drop the rest of its plan): its answers are recorded and noted, it reads them between steps with
   `hw-employee answers`, and the watcher prompts it with what it has not read once it is idle. Add `--redirect` only
   when you mean to change what it is doing now. If a prompt fails part-way, it says which questions are recorded and
   which are not: run it again for those only. If the worker is `blocked`, it's an approval UI: handle it with send-keys per the user's decision.
3. A new instruction that answers no recorded question goes through `bin/hw prompt <S> "<text>"` — but `prompt` refuses while the session or its task has an open question (it does not record answers): record the answers first with step 2 (the answer can say the question is superseded by the new instruction), then prompt.
4. For the user's OK to **post** something (PR review/comment, ticket edit): save their words verbatim to a file and run
   `bin/hw relay-post <S> <words-file> --action "<exact action: repo, PR, text>"`. It sends their words plus the
   action so the auto-mode classifier sees the request. How to post and verify a PR review: `playbook.md`.
5. If the answer is durable beyond this task, record it per the `learn` skill. Commit the profile.
6. If the answer concerns a PR, check it with `bin/hw-pr state <url>` rather than by hand.

## In the desktop app: bring the next item

The app shows only a count of what waits on the user; nothing is answered elsewhere. When they ask ("Bring me the next
thing that needs me, from the app.", or in their own words), run `bin/hw next` and paste its output as your whole reply,
unchanged: one item per message. It draws as blocks the user answers with a click or their own words: a question
(```question Q<id>```), a plan to approve with its task's open questions (```plan T<id>```, read by the app, then
```approve T<id>```), a PR ready for review with its link. The answers come back as:
- "Answer to Q<id>, from the conversation, relay verbatim: <answer>" → step 2 with that answer.
- "Approve T<id>'s plan (bin/hw plan approve), from the conversation." (the app's fixed message, not typed) → `bin/hw plan approve T<id> "Approve T<id>'s plan, from the conversation"`.
- "Changes to T<id>'s plan, relay verbatim: <text>" → send the plan back to a plan session with the text.
