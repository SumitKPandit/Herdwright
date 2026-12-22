"""A worker's context is compacted in place by its own agent's auto-compaction (T534). Here is what spawn writes into
each agent's kit so that happens at the size, and so the worker reads its brief and plan again afterwards."""

import json
import shlex
from pathlib import Path

import hwlib

SIZE = 200_000  # `worker_compact_tokens` when the profile sets none (Q1548)
FLOOR = 67_000  # Claude Code takes no window under 100,000 tokens ...
RESERVE = 33_000  # ... and compacts this far under the window it is given
SLACK = 25_000  # a context this far past the size was not brought down


def size():
    """The context size, in tokens, at which a worker is compacted: `worker_compact_tokens` in the profile's settings
    (a number, FLOOR at least, or "off": None), SIZE when absent."""
    value = hwlib.settings().get("worker_compact_tokens", SIZE)
    return None if value == "off" else max(int(value), FLOOR)


def reread(brief, plan, status):
    """What a worker is told after its context was compacted."""
    return (
        f"Your context was compacted. Carry on where you were; do not start over. First read your brief ({brief})"
        + (f" and your plan ({plan})" if plan else "")
        + " again, and check the plan's ticks against the work: tick any step that is finished but unticked, and never "
        f"redo a ticked one. Your status file is still {status}."
    )


def claude_settings(settings, text):
    """`settings` (hwdeny.claude_settings) with the window, and the SessionStart hook that says `text` after a
    compaction. The hook stays with the size off: Claude Code may still compact of its own."""
    hook = {"type": "command", "command": f"printf '%s\\n' {shlex.quote(text)}", "timeout": 10}
    settings["hooks"]["SessionStart"] = [{"matcher": "compact", "hooks": [hook]}]
    if level := size():
        settings |= {"autoCompactWindow": level + RESERVE, "autoCompactEnabled": True}
    return settings


def opencode_plugin(config_dir, text, status):
    """A V2 plugin in the worker's config folder: it says `text` to a session that was compacted, and writes one
    `blocked:` line to the status file when a compaction fails, which ends the worker's turn."""
    Path(status).parent.mkdir(parents=True, exist_ok=True)
    plugin = Path(config_dir) / "plugins" / "hw-compaction" / "index.js"
    plugin.parent.mkdir(parents=True, exist_ok=True)
    plugin.write_text(f"""import {{ Plugin }} from "@opencode/plugin";
import {{ appendFileSync }} from "node:fs";

const TEXT = {json.dumps(text)};
const STATUS = {json.dumps(str(status))};

export default Plugin.define({{
  id: "hw.compaction",
  async setup(ctx) {{
    let told = false;
    const listen = async () => {{
      for await (const event of ctx.event.subscribe({{ types: ["session.compaction.ended", "session.compaction.failed"] }})) {{
        if (event.type === "session.compaction.ended") {{
          await ctx.session.synthetic({{ sessionID: event.data.sessionID, text: TEXT }});
        }} else if (!told) {{
          told = true;
          const why = String(event.data.error?.message ?? "no reason given").replace(/\\s+/g, " ").slice(0, 300);
          appendFileSync(STATUS, `blocked: OpenCode could not compact this worker's context, so its turn ended: ${{why}}\\n`);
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
