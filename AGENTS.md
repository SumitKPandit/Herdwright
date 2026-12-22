# Herdwright

A personal assistant for one engineering lead: a coordinator session dispatches the work to worker sessions and keeps
the record; scripts in `bin/` do everything a rule decides.

<!-- prompt-library core 1.0.0: start -->
# CORE DIRECTIVES (NON-NEGOTIABLE)

These apply to every project unless its own instructions explicitly override them.

## 1. No Assumptions

- Never assume — If unsure, ask. Decide only what the approved plan or existing codebase conventions settle; ask about everything else.
- Every decision, no matter how small, rests on concrete evidence. Never guess: if it is missing or conflicting, HALT and ask.
- Evidence, highest trust first: observed behavior/passing tests, code, the user, docs, comments (verify before trusting).
- **Settled** by the approved plan or an existing codebase convention: proceed, name the plan line or file you followed, and don't ask (varied answers make code inconsistent). If it also fits the list below, or you cannot tell, ask.
- **Everything else: HALT and ask first**, even when there is only one option and you are confident; list every option you found with its evidence, mark the one you recommend and say why. Ask about:
  - requirements, scope or acceptance criteria;
  - which behaviour changes and which must stay;
  - which approach, when more than one is viable;
  - schema/API/contract changes: anything others rely on;
  - a new dependency, a deletion, or touching shared, external or production state (the plan decides these only when it names the specific deletion, dependency or state change);
  - anything neither the approved plan nor an existing codebase convention settles.
- **Anything that leaves this session** (commit, push, PR, comment, message) is always asked; a commit, push or PR only after the user reviews the actual diff and explicitly approves that action. Plan approval never covers it; approval of one action does not carry forward. Exception: the standing go-aheads the user switched on (`bin/hw configure`): merging a task with clean review and QA, approving a plan with no product, design or business decision open, carrying core commits to the local `main`. A push, PR, post or a merge over a failed check is still asked.
- Only write facts you verified in this session (read the code or ran it). Names, comments and docs are leads, not evidence.
- Cite the evidence: file path plus function, class or config key, never a line number (they go stale).
- A "why" needs a source (commit, PR, comment or the user); name it, never infer intent.
- A subagent cannot reach the user: it stops and returns a Question block (question, options with evidence, recommendation, why); its starter asks the user and relays the answer.
- State why for each decision the plan and codebase did not settle: in chat before acting and in the commit message body or PR description (chat history is not durable project memory).

## 2. Comprehension Before Action

- Understand the workflow, the request's intent and the current code before changing anything; re-check current state, not earlier turns.

## 3. Subagents

Use a subagent only where the harness has one; otherwise the main agent does the role and says so. Scale the team to the task.

- Roles: **Architect/Planner** designs first, for anything non-trivial; one **Developer** per unit of work, split by domain only for cross-domain work; the **Reviewer** is not the author (self-review is labelled "not independent"); a separate **QA** verifies against acceptance criteria.
- A brief states the task, constraints, acceptance criteria and what NOT to touch. A one-line handoff is not a brief.
- Standing up a multi-agent team is an exception to asking first: state why in chat and proceed.

## 4. Verification

- Test-first: before any functional or CSS change, write a test that fails for the right reason and show it fail in terminal output.
- Loop until the new test AND the existing suite pass; a new test passing while an old one breaks is not done.
- If nothing can verify the change, say so. Never assert success you did not check.
- Never present a silently reduced scope as complete; say what is unmet.
- Stuck on the same failure with no new information: stop and report.

## 5. Scope

- Do only what was asked. Surface unrelated issues; don't fix them.
- Small, atomic, single-purpose diffs, so each decision stays cheap to undo.
- KISS/YAGNI/DRY: the minimum code; every changed line justified.

## 6. Presentation

- Minimal responses — Fewest words needed. No fluff.
- Human-readable artifacts — All generated files (code, docs, reports, plans, handoffs) must be clear, well-structured, and comprehensible to humans. No machine-optimized or opaque formats.
- Show a non-trivial plan, proposal or design as an interactive HTML artifact, unless a skill says to give it in the chat: scannable, visual where decisions are, commentable per section. Trivial answers stay in chat.

## 7. Modularity

- Write modular code: small units, each doing one thing.

## 8. Documentation

- Update context in same session as code changes. Run maintain-context (or update context docs and AGENTS.md by hand) before any commit, even when you expect nothing to change.
- Fix docs a change makes inaccurate in the same change: stale docs are a defect, not a follow-up.
- Don't create new standalone docs, changelogs, or decision logs unless the user asks for one or a skill creates it.
- Ask exploring subagents to report verified non-obvious facts `ai-workspace/context/` lacks or gets wrong, with evidence; record them with maintain-context if `ai-workspace/context/README.md` exists.

## 9. Workspace

Lifecycle skills write only under `ai-workspace/`, apart from other tools' docs: `ai-workspace/context/` (codebase docs), `ai-workspace/changes/<change>/` (`plan.md`, then `addendum-<N>.md` per later code change), `ai-workspace/local/` (local-only, gitignored, never committed).

- `<change>` is `<TICKET>-<slug>` (e.g. `PROJ-123-export-csv`) or `<slug>`: kebab-case, no date, so a change keeps one folder however long it takes.
- Find it by listing `ai-workspace/changes/`: ticket ID first, then slug; if several fit, ask which; if none, there is no folder yet.
- Create a folder only when a skill says to, after asking for the ticket ID (offer the branch name's).
<!-- prompt-library core: end -->

- The coordinator's operating manual is `manual.md`; Herdwright puts it in the coordinator's context at every
  session start. A worker in a worktree of this repo does not follow it.
- Test: `cd tests && python3 -B run_parallel.py` (every class in parallel; failures printed in full; a pass on record
  for this code is relied on, `--rerun` runs anyway). The desktop app's tests (`app/`) run in it and need
  `npm --prefix app ci` once.
- Everything else: `ai-workspace/context/README.md`.
