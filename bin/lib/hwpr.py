"""hwpr — the one way Herdwright reads a GitHub pull request: `gh pr view <url> --json FIELDS`, read-only.

bin/hw-pr (`state`, `wait`, `ready-check`) and bin/hw (the watcher's PR poll, `landed`) run this same command, each
through its own runner, and read what it returns with the helpers below. Nothing here posts or changes a PR.
"""

FIELDS = ",".join([
    "state", "isDraft", "title", "baseRefName", "headRefOid", "author",
    "mergeable", "mergeStateStatus", "mergeCommit", "reviewDecision",
    "statusCheckRollup", "reviewRequests", "latestReviews", "reviews", "comments"])

PASS_CONCLUSIONS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
GH_STATUS_PASS = {"SUCCESS"}
GH_STATUS_PENDING = {"PENDING", "EXPECTED"}
MERGEABLE_WORDS = {"MERGEABLE": "yes", "CONFLICTING": "no"}


def view_command(url):
    """The `gh` command that reads a PR: run it, then json.loads its output."""
    return ["gh", "pr", "view", url, "--json", FIELDS]


def summarize_github_checks(rollup):
    failing, pending, passing = [], [], 0
    for c in rollup or []:
        if c.get("__typename") != "StatusContext":
            name = c.get("name") or "?"
            if c.get("status") != "COMPLETED":
                pending.append(name)
            elif c.get("conclusion") in PASS_CONCLUSIONS:
                passing += 1
            else:
                failing.append(name)
        else:
            name = c.get("context") or "?"
            st = c.get("state")
            if st in GH_STATUS_PASS:
                passing += 1
            elif st in GH_STATUS_PENDING:
                pending.append(name)
            else:
                failing.append(name)
    return {"passing": passing, "failing": sorted(failing), "pending": sorted(pending)}


def latest_reviews(j):
    """Each reviewer's latest review as {login, verdict, at}, newest first."""
    out = [{"login": (r.get("author") or {}).get("login") or "?", "verdict": r.get("state") or "?", "at": r.get("submittedAt") or ""}
           for r in j.get("latestReviews") or []]
    return sorted(out, key=lambda r: r["at"], reverse=True)


def decision_word(decision):
    """A review decision as a word: approved, changes-requested, review-required, or none."""
    return (decision or "none").lower().replace("_", "-")


def mergeable_word(mergeable):
    """GitHub's mergeable as a word: yes, no (conflicts), or unknown (not computed yet)."""
    return MERGEABLE_WORDS.get(mergeable or "", "unknown")
