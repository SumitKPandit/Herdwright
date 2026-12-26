"""hwpr — the one way Herdwright reads a GitHub pull request: `gh pr view <url> --json FIELDS`, read-only.

bin/hw-pr (`state`, `wait`, `ready-check`) and bin/hw (the watcher's PR poll, `landed`) run this same command, each
through its own runner, and each reads the answer itself; the words below are what both print for the same GitHub
values. Nothing here posts or changes a PR.
"""

from pathlib import Path

import hwlib

FIELDS = ",".join(
    [
        "state",
        "isDraft",
        "title",
        "baseRefName",
        "headRefOid",
        "author",
        "mergeable",
        "mergeStateStatus",
        "mergeCommit",
        "reviewDecision",
        "statusCheckRollup",
        "reviewRequests",
        "latestReviews",
        "reviews",
        "comments",
    ]
)

MERGEABLE_WORDS = {"MERGEABLE": "yes", "CONFLICTING": "no"}


def setup_hint():
    """What to add to a failed `gh` call's message when `gh` is missing or not logged in, else "". Setup leaves gh until a
    pull request needs it (bin/hw-setup --github installs it and logs in)."""
    if hwlib.run_bounded(["gh", "auth", "status"], timeout=20).ok:
        return ""
    return f". GitHub is not set up: run `bin/hw-setup --github` in {Path(__file__).resolve().parents[2]}"


def view_command(url):
    """The `gh` command that reads a PR: run it, then json.loads its output."""
    return ["gh", "pr", "view", url, "--json", FIELDS]


def decision_word(decision):
    """A review decision or a review's verdict as a word: approved, changes-requested, required (a review is
    required), commented, ..., or none."""
    return "required" if decision == "REVIEW_REQUIRED" else (decision or "none").lower().replace("_", "-")


def mergeable_word(mergeable):
    """GitHub's mergeable as a word: yes, no (conflicts), or unknown (not computed yet)."""
    return MERGEABLE_WORDS.get(mergeable or "", "unknown")
