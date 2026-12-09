# Brief — T{{TASK}} · {{TICKET_ID}} · {{TITLE}}

## Goal
<FILL: the questions to answer, in the user's words where possible, and what the answer is for>

## Context
- Repo: {{REPO}} ({{ROLE}})
- Worktree: {{WORKTREE}}   Branch: {{BRANCH}}   Base: {{BASE}} (read only: an analyst changes nothing here)
- Ticket: {{TICKET_LINE}}
- Related repos / sessions: <FILL: other repos, sessions or sources this question depends on, or "none">

## Decisions already made by the user
- <FILL: each confirmed decision, verbatim, or "none yet">

## Known open points (do not assume — ask if they matter)
- <FILL: what is still unknown or ambiguous, or "none known">

## Report
- Report: `{{REPORT_FILE}}`
- Evidence folder: `{{EVIDENCE_DIR}}`
- Written by the `analysis` skill's report rules. Raw material (logs, dumps, command output) goes in the evidence
  folder, never in the repository.

## Plan
- The plan file is `{{PLAN_FILE}}`. Write it first, in the shape the `analysis` skill gives: the questions, the
  sources to read, how each claim will be evidenced, what is out of scope, then a checklist
  (`- [ ] step — done when …`) with a rough time per step. Check it with `hw-plan check --hat analyst`. One line per
  step (no "1-5 done" ticks). End the plan with the fixed line
  `- [ ] Run hw-employee finish and report (HW:DONE)`: `hw-employee finish` ticks exactly that line itself.
- Follow it. Tick each step as soon as it's done, with where its evidence is (`hw-plan tick`). Change the plan only
  for a concrete reason, and record the reason in the file. Herdwright tracks progress from this file.

## Definition of done
- <FILL: what the report must answer>
- The report is written with a "Not established" section, the worktree is as you found it, and `hw-employee finish`
  passes. Nothing is committed.
- Finish with an HW:DONE block naming the report.
