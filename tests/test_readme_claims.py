"""Every statement in the user docs (README.md, the front page; docs/reference.md, the reference) is tied to what backs it.

Each file's source carries one HTML comment per block (a paragraph, a list item, a table), inside it or right after it:

    <!-- test: test_file.py::Class.test_name; test_other.py::Class.test_name -->   automated tests in the default run
    <!-- smoke: smoke_opencode.py::Class.test_name -->                              the real-OpenCode smoke run
    <!-- note: why -->      not a tested mechanism: an audience, an observation, a stated limit
    <!-- steps -->          something the reader does, followed by hand before a release

A block without a comment fails, and so does a comment that names a test that does not exist. A class that
`per_runtime` turns into one class per runtime is named by its base name (`Watch` for `WatchOnClaude`). That the named
tests pass is the test run's own business: this file checks that each one is there to be run."""
import ast
import re
import unittest
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
TESTS = HOME / "tests"
MARKER = re.compile(r"<!--\s*(test|smoke|note|steps)\b:?\s*(.*?)\s*-->", re.S)
ITEM = re.compile(r"(- |\d+\. )")
KINDS = {"test": "test_", "smoke": "smoke_"}  # the file name each kind of reference starts with
LINK = re.compile(r"\]\(([^)\s]+)\)")
USER_DOCS = ["README.md", "docs/reference.md"]
PROMISE = "Run a team of coding agents without babysitting them."
FRONT_PAGE_WORDS = 300  # about one screen


def user_docs():
    """The user docs' text, joined."""
    return "\n".join((HOME / doc).read_text() for doc in USER_DOCS)


def blocks(text):
    """The README's blocks as (first line number, text): paragraphs, top-level list items with their continuation
    lines, and tables. Headings are not blocks. A paragraph that is only comments belongs to the block before it."""
    found, current = [], None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            current = None
            continue
        starts_item = ITEM.match(line)
        only_comments = not MARKER.sub("", line).strip()
        if current is None and only_comments and found and not found[-1][2]:
            found[-1][1].append(line)  # a comment paragraph: it backs the block above
            found[-1][2] = True
            continue
        if current is None or starts_item:
            current = [number, [], False]  # the last field: closed by a comment paragraph of its own
            found.append(current)
        current[1].append(line)
    return [(number, "\n".join(lines)) for number, lines, _ in found]


def tests_in(path):
    """{"Class.test_name"} for every test method written in a test file."""
    tree = ast.parse(path.read_text())
    return {f"{node.name}.{item.name}" for node in tree.body if isinstance(node, ast.ClassDef)
            for item in node.body if isinstance(item, ast.FunctionDef) and item.name.startswith("test_")}


def anchor(heading):
    """GitHub's anchor for a heading: lower case, punctuation other than - and _ dropped, spaces to -."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def broken_links(path):
    """The relative links of a markdown file whose target file is missing or whose #anchor names no heading of it."""
    found = []
    for target in LINK.findall(path.read_text()):
        if re.match(r"[a-z]+:", target):
            continue  # a web address or mailto: not ours to check
        name, _, fragment = target.partition("#")
        file = (path.parent / name).resolve() if name else path
        if not file.exists():
            found.append(f"{path.name}: {target}: no such file")
        elif fragment and file.suffix == ".md" and fragment not in {
                anchor(line.lstrip("#")) for line in file.read_text().splitlines() if line.startswith("#")}:
            found.append(f"{path.name}: {target}: no such heading")
    return found


def problems(text, tests_dir=TESTS):
    """Why a README is not fully backed: one line per block without a marker and per reference that names no test."""
    found, known = [], {}
    for number, block in blocks(text):
        markers = MARKER.findall(block)
        if not markers:
            found.append(f"line {number}: nothing backs this block: {block.splitlines()[0][:80]}")
        for kind, body in markers:
            if kind not in KINDS:
                continue
            for ref in filter(None, (part.strip() for part in body.split(";"))):
                name, _, test = ref.partition("::")
                path = tests_dir / name
                if not name.startswith(KINDS[kind]) or not path.is_file():
                    found.append(f"line {number}: `{kind}: {ref}` names no {KINDS[kind]}*.py file in tests/")
                elif test not in known.setdefault(name, tests_in(path)):
                    found.append(f"line {number}: `{kind}: {ref}`: {name} has no such test")
            if not body.strip():
                found.append(f"line {number}: an empty `{kind}:` marker")
    return found


class ReadmeClaims(unittest.TestCase):
    def test_every_block_is_backed_by_a_test_or_says_what_else_it_is(self):
        for doc in USER_DOCS:
            with self.subTest(doc):
                self.assertEqual(problems((HOME / doc).read_text()), [])

    def test_a_claim_without_a_test_and_a_test_that_does_not_exist_are_both_caught(self):
        here = "test_readme_claims.py::ReadmeClaims.test_every_path_the_table_names_exists"
        backed = f"# Title\n\nIt does a thing.\n<!-- test: {here} -->\n\n- It does another.\n  <!-- test: {here} -->\n"
        self.assertEqual(problems(backed), [])
        self.assertEqual(problems(backed + "\nIt also makes coffee.\n"), ["line 9: nothing backs this block: It also makes coffee."])
        self.assertEqual(problems(backed + "- A new bullet.\n"), ["line 8: nothing backs this block: - A new bullet."])
        self.assertEqual(problems(f"It flies.\n<!-- test: {here}_not -->\n"),
                         [f"line 1: `test: {here}_not`: test_readme_claims.py has no such test"])
        self.assertEqual(problems("It flies.\n<!-- test: test_missing.py::A.test_b -->\n"),
                         ["line 1: `test: test_missing.py::A.test_b` names no test_*.py file in tests/"])
        self.assertEqual(problems(f"It flies.\n<!-- smoke: {here} -->\n"),  # a default-run test is not a smoke check
                         [f"line 1: `smoke: {here}` names no smoke_*.py file in tests/"])
        self.assertEqual(problems("It flies.\n<!-- test: -->\n"), ["line 1: an empty `test:` marker"])
        self.assertEqual(problems("One.\n<!-- note: a limit -->\n\nTwo.\n\n<!-- steps -->\n\n| a |\n|---|\n\n<!-- note: x -->\n"), [])

    def test_every_path_the_table_names_exists(self):
        rows = [line for line in user_docs().splitlines() if line.startswith("| `")]
        self.assertGreater(len(rows), 8)
        for row in rows:
            for path in re.findall(r"`([^`]+)`", row.split("|")[1]):
                self.assertTrue((HOME / path).exists(), path)

    def test_it_names_nobody_but_the_author_and_keeps_the_stated_limits(self):
        readme = " ".join(user_docs().split())
        for said in ("**The guards are not a sandbox.** They stop ordinary commands and refuse what they cannot read; they are not proof against a "
                     "session that deliberately works around them, for example by writing a program and running it.",
                     "a write made by a program the guard does not know as a file writer (`python3 -c …`, `gzip`, `tar`, `uniq`, `awk`, "
                     "`sort -o`, a script file), also behind a wrapper the guard does not list",
                     "only the wrappers listed in `bin/lib/hwshell.py` are looked through",
                     "During testing the free OpenCode models hit an account-wide usage limit (HTTP 429)",
                     "**The mechanisms are tested; the model's obedience is not guaranteed.**",
                     "followed a strict five-step order in 2 of 3 runs", "Copyright 2026 Sumit Kumar Pandit"):
            self.assertIn(said, readme)
        self.assertIsNone(re.search(r"\b[A-Z]{2,}-\d+\b|@[a-z0-9-]+\.[a-z]{2,}", readme))  # no ticket key, no address

    def test_every_link_in_the_user_docs_resolves(self):
        self.assertEqual([problem for doc in USER_DOCS for problem in broken_links(HOME / doc)], [])
        self.assertEqual(anchor("What the guards are, and what they are not"), "what-the-guards-are-and-what-they-are-not")

    def test_the_front_page_fits_one_screen(self):
        words = len(re.sub(r"<!--.*?-->|<[^>]+>", "", (HOME / "README.md").read_text(), flags=re.S).split())  # tags are not words
        self.assertLessEqual(words, FRONT_PAGE_WORDS)

    def test_the_front_page_says_what_it_is_what_you_see_and_how_to_start(self):
        readme = (HOME / "README.md").read_text()
        start = re.search(r"^## Start\b.*?(?=^## |\Z)", readme, re.M | re.S)
        self.assertIsNotNone(start, "a `## Start` section")
        self.assertEqual(len(re.findall(r"^\d+\. ", start.group(0), re.M)), 3)  # exactly three steps
        recording = [block for _, block in blocks(readme)
                     if "](docs/demo-script.md)" in block and re.search(r"<!--\s*note:[^>]*recording", block)]
        self.assertTrue(recording, "a recording slot: a block marked as a note about the recording, linking the script")
        places = [readme.find(PROMISE), readme.find("\n## What you will see\n"), start.start(),
                  readme.find(recording[0]), readme.find("](docs/reference.md")]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places))  # in this order

    def test_the_front_page_leads_with_the_app_download(self):
        readme = (HOME / "README.md").read_text()
        start = re.search(r"^## Start\b.*?(?=^## |\Z)", readme, re.M | re.S).group(0)
        steps = re.findall(r"^\d+\. .*?(?=^\d+\. |\Z)", start, re.M | re.S)
        self.assertIn("https://github.com/SumitKPandit/Herdwright/releases/latest", steps[0], "step 1 downloads the app")
        self.assertIn("right-click", steps[0].lower(), "and names the first-open step")
        self.assertNotIn("git clone", steps[0])
        self.assertIn("git clone", start, "the clone is the second path")


if __name__ == "__main__":
    unittest.main()
