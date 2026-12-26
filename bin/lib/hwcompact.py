"""A worker's context is compacted in place by its own agent's auto-compaction (T534). Here are that size, and what sends the
worker back to its brief and plan afterwards; each agent's adapter writes them into its kit."""

import math
import shlex
import sys
from pathlib import Path

import hwlib

SIZE = 200_000  # `worker_compact_tokens` when the profile sets none (Q1548)
FLOOR = 67_000  # Claude Code takes no window under 100,000 tokens and compacts 33,000 under the one it is given
SLACK = 25_000  # a context this far past the size was not brought down
LIMIT = 8_000  # characters of the message: Claude Code puts hook output over 10,000 in a file and shows a preview


def size():
    """The context size, in tokens, at which a worker is compacted: `worker_compact_tokens` in the profile's settings
    (a number, FLOOR at least, or "off" in any letter case: None), SIZE when it is absent or anything else."""
    value = hwlib.settings().get("worker_compact_tokens", SIZE)
    if str(value).lower() == "off":
        return None
    number = type(value) is int or (type(value) is float and math.isfinite(value))
    return max(int(value), FLOOR) if number else SIZE


def reread(brief, plan):
    """The shell command that says, after a compaction, what the worker is told (message), with the plan read then."""
    return shlex.join([sys.executable, "-B", str(Path(__file__).resolve()), str(brief), str(plan or "")])


def message(brief, plan):
    """The line that sends the worker back to its brief and plan, then the plan's ticked count and open step lines (none
    for a missing plan), cut at LIMIT characters."""
    said = (
        f"Your context was compacted. Carry on where you were; do not start over. First read your brief ({brief})"
        + (f" and your plan ({plan})" if plan else "")
        + " again, and check the plan's ticks against the work: tick any step that is finished but unticked, and never "
        f"redo a ticked one. Report with `{hwlib.HW_HOME}/bin/hw-employee report` as your rules say.\n"
    )
    try:
        steps = hwlib.parse_plan_steps(Path(plan).read_text(encoding="utf-8", errors="replace")) if plan else []
    except OSError:
        steps = []
    if steps:
        still = [step["line"].strip() for step in steps if not step["done"]]
        said += f"Steps of your plan already ticked: {len(steps) - len(still)}. " + ("Still open:\n" if still else "None is open.\n")
        said += "".join(f"{line[:150]}\n" for line in still)
    if len(said) > LIMIT:
        more = f"\n(Cut here: the plan file holds the rest ({plan}).)\n"
        said = said[: LIMIT - len(more)].rsplit("\n", 1)[0] + more
    return said


if __name__ == "__main__":  # what `reread` runs
    sys.stdout.buffer.write(message(*sys.argv[1:]).encode("utf-8", errors="replace"))
