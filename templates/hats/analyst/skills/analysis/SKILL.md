---
name: analysis
description: Plan an investigation and write its report (root cause, readiness, estimate, comparison, a check). Use for every analyst assignment, before reading the sources and again before writing the report.
---
# analysis

An analyst answers questions by reading and running things, and changes nothing in the worktree. The work ends in a
report a person acts on, so every claim in it must be checkable by someone who was not there.

## The plan

Write the plan file the brief names before anything else. It has these sections, each saying something (or "None"
and why), then the steps:

```markdown
# Plan: T<id> <title>
Mode: analysis

## Questions
1. <each question the brief asks, in its words; one line each>

## Sources
- <what you will read or run for them: files, git history, logs, tickets, commands>

## Evidence
<how each claim will be evidenced: file:line, a commit, a log line, a command and its output in the evidence folder>

## Out of scope
- <what you will not answer or touch, and why>

## Steps
- [ ] 1. <step> — done when <a check someone else can make>. ~<time>
- [ ] Run hw-employee finish and report (HW:DONE)
```

No step needs tests: nothing here is built. Check it with `hw-plan check --hat analyst <plan>`. Tick each step as it
is done with where its evidence is (`hw-plan tick <plan> <n> --evidence <where>`); never a catch-all tick.

## The report

Write it to the report file the brief names; keep raw material (logs, dumps, command output) in its evidence folder
and point to it. The rules:

1. **Bottom line first.** The first section answers the questions in a few lines: the answer, how sure, what to do.
2. **Every claim cites its source**: a `file:line`, a commit, a log line or a file in the evidence folder. A claim
   without one is not made.
3. **Proven and inferred apart.** Mark each finding **Proven** (you saw it in a cited source, or reproduced it) or
   **Inferred** (it follows from what you saw, but you did not see it); never blend the two in one sentence.
4. **`## Not established`**: a section, always present, listing what you could not settle and why (no access, no
   data, out of scope). "Nothing" is an answer only when it is true.
5. **What a person with more access should check**: in that section, for each gap, who or what could close it and
   the exact check (a query, a dashboard, a person to ask).

Questions the brief leaves open go to Herdwright as `HW:QUESTION`, never into the report as a guess.

## Verifying a report

Optional, not by default: when a report drives a decision, Herdwright may spawn a second `hat=analyst` session whose
brief names the report to check and its own report file. Its one question: does each claim hold? Its sources are
only the ones the report cites. Re-read every cited file:line, commit and log line; mark each claim **confirmed**
or **not confirmed** (with what you found instead), and list anything you could not re-read under
`## Not established`. Change nothing in the report under check.
