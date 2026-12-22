"""Only a coding agent's adapter names it: code elsewhere asks the adapter for what differs (T530)."""

import ast
import inspect
import unittest
from pathlib import Path

import _load  # noqa: F401  (drops a worker session's HW_* variables; puts bin/lib on sys.path)
import hwagents

BIN = Path(__file__).resolve().parent.parent / "bin"
ADAPTERS = {adapter.__name__ for adapter in hwagents.AGENTS.values()}
AGENT_WORDS = {word for a in hwagents.AGENTS.values() for word in (a.KEY, a.TITLE, a.SESSION_PREFIX) if word}

# (file under bin/, function): why it may name an agent or use one adapter
EXCEPTIONS = {
    ("lib/hwgates.py", "suite_tools"): "about the test suite: which of its real-program tests can run on this computer",
}
# what the later steps of T530 move; a step removes its own, and this goes with the last one
STILL_TO_MOVE = {
    ("hw", ""),
    ("hw-history", ""),
    ("hw-history", "OpenCode.session"),
    ("hw-history", "character_rows"),
    ("hw-history", "claude_figures"),
    ("hw-history", "default_paths"),
    ("hw-history", "index_sessions"),
    ("hw-history", "session_figures"),
    ("lib/hw/board.py", "choose_opencode_model"),
    ("lib/hw/board.py", "cmd_coordinator"),
    ("lib/hw/board.py", "cmd_open"),
    ("lib/hw/board.py", "coordinator_kit"),
    ("lib/hw/board.py", "open_coordinator"),
    ("lib/hw/board.py", "opencode_last_model"),
    ("lib/hw/configure.py", "cmd_start"),
    ("lib/hw/memory.py", "ask_model"),
    ("lib/hw/spawn.py", "cmd_spawn"),
    ("lib/hw/spawn.py", "hat_kit"),
    ("lib/hw/store.py", "cmd_first_run"),
    ("lib/hw/watch.py", "cmd_watch"),
    ("lib/hwconductor.py", "fresh_session_args"),
    ("lib/hwrunner.py", "start_claude"),
    ("lib/hwrunner.py", "start_opencode"),
}


def named_agents(source, filename):
    """{(filename, function): [what it names]} in one source file; the function "" is the module's own code."""
    found = {}

    def walk(node, where):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            where = f"{where}.{node.name}".lstrip(".")
        named = None
        if isinstance(node, ast.Constant) and node.value in AGENT_WORDS:
            named = repr(node.value)
        elif filename != "lib/hwagents.py":  # the registry is where the adapters are listed
            word = node.id if isinstance(node, ast.Name) else node.name if isinstance(node, ast.alias) else None
            named = word if word in ADAPTERS else None
        if named:
            found.setdefault((filename, where), []).append(named)
        for child in ast.iter_child_nodes(node):
            walk(child, where)

    walk(ast.parse(source), "")
    return found


def python_files():
    for path in sorted(BIN.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.stem in ADAPTERS:
            continue
        source = path.read_text(errors="replace")
        if path.suffix == ".py" or (not path.suffix and "python" in source.partition("\n")[0]):
            yield path.relative_to(BIN).as_posix(), source


class NoAgentNamedOutsideTests(unittest.TestCase):
    def test_code_outside_the_adapters_does_not_name_an_agent(self):
        found = {}
        for filename, source in python_files():
            found |= named_agents(source, filename)
        allowed = set(EXCEPTIONS) | STILL_TO_MOVE
        self.assertEqual({place: named for place, named in found.items() if place not in allowed}, {}, "move it into the agent's adapter")
        self.assertEqual(sorted(allowed - set(found)), [], "no longer names an agent: take it off the list")

    def test_a_new_branch_is_caught_with_its_file_and_function(self):
        source = 'def cmd_new(runtime):\n    if runtime == "opencode":\n        pass\n'
        self.assertEqual(named_agents(source, "lib/hw/new.py"), {("lib/hw/new.py", "cmd_new"): ["'opencode'"]})


class InterfaceTests(unittest.TestCase):
    def test_every_adapter_offers_the_interface_and_nothing_else(self):
        for adapter in hwagents.AGENTS.values():
            public = {name for name, value in vars(adapter).items() if not name.startswith("_") and not inspect.ismodule(value)}
            self.assertEqual(public, set(hwagents.INTERFACE), adapter.__name__)


if __name__ == "__main__":
    unittest.main()
