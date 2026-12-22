"""A worker's context is compacted in place by its own agent's auto-compaction (T534). Here is what spawn writes into
each agent's kit so that happens at the size, and so the worker reads its brief and plan again afterwards."""

import json
import math
import shlex
import sys
from pathlib import Path

import hwlib

SIZE = 200_000  # `worker_compact_tokens` when the profile sets none (Q1548)
FLOOR = 67_000  # Claude Code takes no window under 100,000 tokens ...
RESERVE = 33_000  # ... and compacts this far under the window it is given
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


def claude_settings(settings, command):
    """`settings` (hwdeny.claude_settings) with the window, and the SessionStart hook that runs `command` (reread) after
    a compaction. The hook stays with the size off: Claude Code may still compact of its own."""
    hook = {"type": "command", "command": command, "timeout": 10}
    settings["hooks"]["SessionStart"] = [{"matcher": "compact", "hooks": [hook]}]
    if level := size():
        settings |= {"autoCompactWindow": level + RESERVE, "autoCompactEnabled": True}
    return settings


def opencode_plugin(config_dir, command):
    """A V2 plugin in the worker's config folder: it says what `command` (reread) prints to the worker's session after a
    compaction, and reports `blocked` when a compaction fails, which ends the worker's turn.
    A sub-agent's session (it has a parent) is left alone. Also removes the buffer an earlier worker of the folder was
    given, before the server reads it."""
    (Path(config_dir) / "opencode.json").unlink(missing_ok=True)
    plugin = Path(config_dir) / "plugins" / "hw-compaction" / "index.js"
    plugin.parent.mkdir(parents=True, exist_ok=True)
    report = [sys.executable, "-B", str(hwlib.HW_HOME / "bin" / "hw-employee"), "report", "blocked"]
    plugin.write_text(f"""import {{ Plugin }} from "@opencode/plugin";
import {{ spawnSync }} from "node:child_process";

const COMMAND = {json.dumps(command)};
const REPORT = {json.dumps(report)};

export default Plugin.define({{
  id: "hw.compaction",
  async setup(ctx) {{
    let told = false;
    const listen = async () => {{
      for await (const event of ctx.event.subscribe({{ types: ["session.compaction.ended", "session.compaction.failed"] }})) {{
        const session = await ctx.session.get({{ sessionID: event.data.sessionID }});
        if (session.parentID) continue;
        if (event.type === "session.compaction.ended") {{
          const text = spawnSync("sh", ["-c", COMMAND], {{ encoding: "utf-8" }}).stdout;
          await ctx.session.synthetic({{ sessionID: event.data.sessionID, text }});
        }} else if (!told) {{
          told = true;
          const why = String(event.data.error?.message ?? "no reason given").replace(/\\s+/g, " ").slice(0, 300);
          const what = `OpenCode could not compact this worker's context, so its turn ended: ${{why}}`;
          const reported = spawnSync(REPORT[0], [...REPORT.slice(1), what], {{ encoding: "utf-8" }});
          if (reported.status !== 0) console.error("hw-compaction could not report", reported.stderr);
        }}
      }}
    }};
    void listen().catch((error) => console.error("hw-compaction stopped", error));
  }},
}});
""")


def opencode_buffer(config_dir, models, model):
    """The worker's opencode.json, which makes OpenCode compact at the size: it keeps `buffer` tokens free below the
    smaller of the model's input and context limits. `models` is the server's GET /api/model; a model it does not list,
    or one no larger than the size, keeps OpenCode's own default."""
    provider, _, name = model.partition("/")
    limit = next((m.get("limit") or {} for m in models if (m.get("providerID"), m.get("id")) == (provider, name)), {})
    window = min((n for n in (limit.get("input"), limit.get("context")) if n), default=0)
    if (level := size()) and window > level:
        config = {"compaction": {"auto": True, "buffer": window - level}}
        (Path(config_dir) / "opencode.json").write_text(json.dumps(config, indent=2) + "\n")


if __name__ == "__main__":  # what `reread` runs
    sys.stdout.buffer.write(message(*sys.argv[1:]).encode("utf-8", errors="replace"))
