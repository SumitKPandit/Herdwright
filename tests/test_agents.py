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
    ("lib/hw/watch.py", "session_start_hook"): "Claude Code's own SessionStart hook (.claude/settings.json)",
    ("lib/hw/watch.py", "deliver_to_pane"): "types into the pane of Claude Code's coordinator, reading its input box",
    ("lib/hw/memory.py", "remember_reply"): "Claude Code's own Stop hook, which names its transcript",
    ("hw", ""): "imports the adapter whose hooks the watch and memory parts serve",
    ("lib/hwgates.py", "suite_tools"): "about the test suite: which of its real-program tests can run on this computer",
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
            if isinstance(node, ast.ImportFrom):
                word = node.module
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
        allowed = set(EXCEPTIONS)
        self.assertEqual({place: named for place, named in found.items() if place not in allowed}, {}, "move it into the agent's adapter")
        self.assertEqual(sorted(allowed - set(found)), [], "no longer names an agent: take it off the list")

    def test_a_new_branch_is_caught_with_its_file_and_function(self):
        source = 'def cmd_new(runtime):\n    if runtime == "opencode":\n        pass\n'
        self.assertEqual(named_agents(source, "lib/hw/new.py"), {("lib/hw/new.py", "cmd_new"): ["'opencode'"]})

    def test_a_name_imported_from_an_adapter_is_caught(self):
        source = "from hwclaude import KEY\n"
        self.assertEqual(named_agents(source, "lib/hw/new.py"), {("lib/hw/new.py", ""): ["hwclaude"]})


def public_names(adapter):
    return {name for name, value in vars(adapter).items() if not name.startswith("_") and not inspect.ismodule(value)}


class InterfaceTests(unittest.TestCase):
    def test_every_adapter_has_the_same_public_names(self):
        for adapter in hwagents.AGENTS.values():
            self.assertEqual(public_names(adapter), public_names(hwagents.DEFAULT), adapter.__name__)


if __name__ == "__main__":
    unittest.main()
