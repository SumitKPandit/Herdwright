## AI-DLC repository: the lifecycle skills, within Herdwright's contract

This repository is AI-DLC: your hat follows the lifecycle skills your first prompt names (`plan-change`,
`implement-change`, `review-change`, `verify-change`, `maintain-context`). Follow them with these overrides; where a
skill and this section differ, this section wins. Never edit the skills, and read or write nothing for them outside
the repository.

- **Questions.** Every question a skill would ask the user goes to Herdwright as an `HW:QUESTION` block, reported with
  `hw-employee report needs-decision` (its options in the option form, "Report status"), never the dialog or an
  ask-the-user tool; then end your turn.
- **One plan.** The plan is the change folder's `plan.md` your first prompt names; there is no second plan. A plan
  session writes it and `ai-workspace/context/` only, leaves it at `Status: draft`, and ends every step with a rough
  time (`~<time>`, like `~40 min`).
- **Approval.** The build writes `approved on <date>` in the plan's `Status:` line only after Herdwright recorded
  `bin/hw plan check` and, when plan approval is on, the user's `bin/hw plan approve` or Herdwright's approval by
  rule, and cites both there. Never wait for an approval in the conversation. A build that wrote its own plan asks for
  approval in one `needs-decision` text naming the plan file, and one more per open decision: never the plan's steps,
  never a command to run.
- **Ticks and commits.** The build ticks each step with `hw-plan tick <plan> <n> --evidence "<test name or commit>"`,
  runs maintain-context before every commit, and commits on its own branch.
- **Verdicts.** review-change: APPROVE is `clean`, REQUEST_CHANGES is `blockers`; a COMMENT for a [Question] is asked as
  `HW:QUESTION`, then the review runs again; a COMMENT for missing evidence is `blockers`. verify-change: every
  scenario passed is `clean`; any failed or blocked is `blockers`.
- **Findings.** Review and QA write their findings in Herdwright's draft format, checked with `hw-review check-draft`
  (review) or `hw-qa report-check` (QA), and finish with `hw-employee finish --verdict ...`. Nothing is posted.
- **What verify-change cannot reach.** A change whose user reaches it through a command or a job (a CLI, a scheduled
  job) is verified with Herdwright's own QA: run it the way its user does and judge only by what they observe.
