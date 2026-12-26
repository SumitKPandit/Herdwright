"""The public landing page (docs/index.html, served by GitHub Pages from docs/ on main) claims only what is tested.

A block of the page is each <p>, <li>, <h1>, <td> and <dd>. Like README.md, each carries a marker comment inside it or right
after it: `<!-- test: file.py::Class.test_name; ... -->`, `<!-- steps -->` or `<!-- note: ... -->`. Every feature in
FEATURES is on one element as
`data-feature="<id>"` with a block inside naming its test. The page loads nothing from the network and refers to its
own files by relative paths, so it opens from GitHub Pages, a static server or the file system alike."""

import gzip
import hashlib
import html
import json
import math
import os
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from test_readme_claims import HOME, KINDS, MARKER, PROMISE, TESTS, tests_in

SITE = HOME / "docs"
PAGE = SITE / "index.html"
REPOSITORY = "https://github.com/SumitKPandit/Herdwright"
REFERENCE = f"{REPOSITORY}/blob/main/docs/reference.md"
ADDS = "What does it add to Claude Code or OpenCode on its own?"
SCENE_SOURCES = ("scene.src.js", "stage.js")  # docs/scene/, built into docs/scene.js by its build.sh
SCENE_LIMIT = 170_000  # bytes gzipped
STILLS = {  # (dark, phone) -> file
    (False, False): "still-light.webp",
    (False, True): "still-light-phone.webp",
    (True, False): "still-dark.webp",
    (True, True): "still-dark-phone.webp",
}
OLD_HEADINGS = ("One git worktree per agent", "A guard on every session")  # mechanisms, not benefits (T466 finding 4)
TERMINAL = f"{REPOSITORY}#start"  # README.md Start says what comes after setup
AFTER_SETUP = "What happens after you paste it"
NEEDS = "Terminal on a Mac"  # the one thing the setup command cannot install
WORDS_BEFORE_ROUND_3 = 628  # visible words on the page before T474: a guard against regrowth, not a target (Q1425)
PARAGRAPH_WORDS = 30
ICONS = SITE / "icons"  # Iconoir SVGs, copied once with their licence (T474, Q1422)
STEPS = ("plan", "build", "qa", "review", "merged")  # in task order; no names (Q1415)
HEADLINE = "Your agents write code. Who runs them?"  # the user, T552; README.md keeps PROMISE
DOMAIN = "hw.sumitkpandit.com"
SITE_URL = f"https://{DOMAIN}/"
APACHE = "https://www.apache.org/licenses/LICENSE-2.0"
LOGO = "favicon.svg"  # the one logo file (T419), shown by <img>, never redrawn
LOGO_COLOUR = "#e0612f"
GITHUB_BACKGROUNDS = {"GitHub light": "#ffffff", "GitHub dark": "#0d1117"}  # where README.md is read
BLOCKS = {"p", "li", "h1", "td", "dd"}
TEXT_ON = (  # (text, the ground it sits on)
    ("--color-ink", "--color-paper"),
    ("--color-ink", "--color-field"),
    ("--color-muted", "--color-paper"),
    ("--color-on-second", "--color-second"),
    ("--color-on-action", "--color-action"),
)
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
OUTSIDE = re.compile(r"^([a-z][a-z0-9+.-]*:|//)", re.I)  # a URL with a scheme, or protocol-relative
SCRIPT_URL = re.compile(r"""["'`]\s*((?:https?:|wss?:)?//[^"'`\s]+)""")  # a string in a script that starts as another site's address
XML_NAMESPACE = "http://www.w3.org/"  # names a vocabulary, never fetched
CSS_URL = re.compile(r"""url\(\s*['"]?([^'")]+)""")
CSS_IMPORT = re.compile(r"""@import\s+['"]([^'"]+)""")
FONT_FACE = re.compile(r"@font-face\s*{([^}]*)}")

FEATURES = {  # the features on the page; the rest are in docs/reference.md
    "promise": "test_e2e_loop.py::FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_and_merges",
    "one-coordinator": "test_e2e_loop.py::Record.test_a_task_is_recorded",
    "question-once": "test_e2e_loop.py::Watch.test_a_question_is_reported_once_until_acknowledged",
    "two-checks": "test_hw_conductor.py::ReviewAndQaAfterBuildTests.test_a_finished_build_starts_its_review_and_its_qa",
    "merge-gate": "test_hw_gates.py::MergeGateTests.test_refused_when_one_hat_is_missing_or_has_blockers",
    "brief-and-worktree": "test_e2e_loop.py::Spawn.test_a_worker_starts_in_its_own_worktree_with_its_brief",
    "restart": "test_hw_restore.py::RestartTests.test_a_claude_worker_comes_back_with_its_whole_kit_and_conversation",
    "board-local": "test_hw_board.py::BoardServerTests.test_the_board_listens_on_this_machine_only",
    "opens-anywhere": "test_hw_setup.py::SetupCase.test_setup_makes_a_herdwright_command_that_opens_this_checkout_from_anywhere",
    "two-runtimes": "test_hw_setup.py::SetupCase.test_one_runtime_is_enough_and_none_fails_the_run",
    "no-outward-posting": "test_hw_deny.py::DecideTests.test_outward_commands_are_denied_by_prefix_whatever_the_program_path_or_env",
    "setup-check": "test_hw_setup.py::SetupCase.test_in_a_terminal_one_yes_installs_every_missing_tool",
    "licence": "test_hw_release.py::LicenceTests.test_licence_is_the_unmodified_apache_2_text",
}


class Page(HTMLParser):
    """One read of a page: its blocks with their markers, its elements in order, its links and its inline CSS."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.blocks = []  # {"tag", "line", "text", "markers", "features"}
        self.elements = []  # (tag, attrs dict, position, ancestors' tags and ids), in document order
        self.css, self.json_ld = [], []
        self.open, self.open_blocks, self.last_closed = [], [], None
        self.in_style = False
        self.feed(html)
        self.close()

    def features(self):
        return {attrs["data-feature"] for tag, attrs, _ in self.open if "data-feature" in attrs}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.last_closed = None
        self.elements.append((tag, attrs, self.getpos(), [(t, a.get("id")) for t, a, _ in self.open]))
        if tag not in VOID:
            self.open.append((tag, attrs, self.getpos()))
        if tag in BLOCKS:
            self.open_blocks.append({"tag": tag, "line": self.getpos()[0], "text": "", "markers": [], "features": self.features()})
        self.in_style = tag == "style"

    def handle_startendtag(self, tag, attrs):
        self.elements.append((tag, dict(attrs), self.getpos(), [(t, a.get("id")) for t, a, _ in self.open]))
        self.last_closed = None

    def handle_endtag(self, tag):
        self.in_style = False
        while self.open and self.open[-1][0] != tag and tag in {t for t, _, _ in self.open}:
            self.open.pop()  # an element closed implicitly, as <p> by its parent's end
        if self.open and self.open[-1][0] == tag:
            self.open.pop()
        if tag in BLOCKS and self.open_blocks and self.open_blocks[-1]["tag"] == tag:
            self.last_closed = self.open_blocks.pop()
            self.blocks.append(self.last_closed)

    def handle_data(self, data):
        if self.open and self.open[-1][0] == "script" and self.open[-1][1].get("type") == "application/ld+json":
            self.json_ld.append(data)
        if self.in_style:
            self.css.append(data)
        for block in self.open_blocks:
            block["text"] += data
        if data.strip():
            self.last_closed = None

    def handle_comment(self, data):
        markers = MARKER.findall(f"<!--{data}-->")
        for block in self.open_blocks:
            block["markers"] += markers
        if not self.open_blocks and self.last_closed is not None and not self.last_closed["markers"]:
            self.last_closed["markers"] += markers  # a comment right after a block backs it


class VisibleWords(HTMLParser):
    """The words a reader sees: the body's text, without scripts, styles and comments."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.words, self.in_body, self.hidden = [], False, 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.in_body = self.in_body or tag == "body"
        self.hidden += tag in {"script", "style"}

    def handle_endtag(self, tag):
        self.hidden -= tag in {"script", "style"}

    def handle_data(self, data):
        if self.in_body and not self.hidden:
            self.words += data.split()


def test_refs(block):
    return [ref.strip() for kind, body in block["markers"] if kind in KINDS for ref in body.split(";") if ref.strip()]


def problems(html, tests_dir=TESTS):
    """Why a page is not fully backed: one line per block without a marker and per reference that names no test."""
    found, known = [], {}
    for block in Page(html).blocks:
        where = f"line {block['line']}"
        if not block["markers"]:
            found.append(f"{where}: nothing backs this block: {' '.join(block['text'].split())[:80]}")
        for ref in test_refs(block):
            name, _, test = ref.partition("::")
            path = tests_dir / name
            if not name.startswith("test_") or not path.is_file():
                found.append(f"{where}: `{ref}` names no test_*.py file in tests/")
            elif test not in known.setdefault(name, tests_in(path)):
                found.append(f"{where}: `{ref}`: {name} has no such test")
    return found


def stylesheets(page, html_path=PAGE):
    """The local CSS files a page links."""
    return [
        (html_path.parent / attrs["href"]).resolve()
        for tag, attrs, _, _ in page.elements
        if tag == "link" and "stylesheet" in attrs.get("rel", "") and not OUTSIDE.match(attrs.get("href", ""))
    ]


def css_files(page):
    """(the file a URL in it is relative to, CSS text) for the page's inline CSS and each stylesheet it links."""
    return [(PAGE, css) for css in page.css] + [(css, css.read_text()) for css in stylesheets(page) if css.is_file()]


def oklch(value):
    match = re.fullmatch(r"oklch\(\s*([0-9.]+)%\s+([0-9.]+)\s+([0-9.]+)\s*\)", value)
    lightness, chroma, hue = (float(match[i]) for i in (1, 2, 3))
    return lightness / 100, chroma, math.radians(hue)


def luminance(value):
    """WCAG relative luminance of an oklch(...) or #rrggbb colour."""
    if value.startswith("#"):
        srgb = [int(value[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    else:
        lightness, chroma, hue = oklch(value)
        a, b = chroma * math.cos(hue), chroma * math.sin(hue)
        cone = (
            (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3,
            (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3,
            (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3,
        )
        rgb = (
            4.0767416621 * cone[0] - 3.3077115913 * cone[1] + 0.2309699292 * cone[2],
            -1.2684380046 * cone[0] + 2.6097574011 * cone[1] - 0.3413193965 * cone[2],
            -0.0041960863 * cone[0] - 0.7034186147 * cone[1] + 1.7076147010 * cone[2],
        )
        linear = [max(0.0, min(1.0, channel)) for channel in rgb]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first, second):
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


def setup_command():
    """The one terminal command README.md Start gives: the page shows it and copies it."""
    return re.search(r"`(curl [^`]+install\.sh \| sh)`", (HOME / "README.md").read_text())[1]


def png_width(path):
    return struct.unpack(">I", path.read_bytes()[16:20])[0]  # the IHDR chunk's width


def variable(css, name):
    return re.search(rf"{re.escape(name)}:\s*([^;]+);", css).group(1).strip()


def schemes():
    """("light", css), ("dark", css): docs/tokens.css split at its dark-scheme block."""
    light, _, dark = (SITE / "tokens.css").read_text().partition("@media (prefers-color-scheme: dark)")
    return ("light", light), ("dark", dark)


def scene_source():
    return "".join((SITE / "scene" / name).read_text() for name in SCENE_SOURCES)


def without_comments(script):
    return re.sub(r"/\*.*?\*/|(?<![:\w])//[^\n]*", "", script, flags=re.S)


class LandingPageTests(unittest.TestCase):
    @property
    def html(self):
        self.assertTrue(PAGE.is_file(), f"{PAGE.relative_to(HOME)} does not exist")
        return PAGE.read_text()

    @property
    def page(self):
        return Page(self.html)

    def test_every_feature_in_the_inventory_has_its_place_and_its_test(self):
        places = [attrs["data-feature"] for _, attrs, _, _ in self.page.elements if "data-feature" in attrs]
        self.assertEqual(sorted(places), sorted(FEATURES), "each feature on exactly one element")
        for feature, test in FEATURES.items():
            with self.subTest(feature):
                named = {ref for block in self.page.blocks if feature in block["features"] for ref in test_refs(block)}
                self.assertIn(test, named)

    def test_the_page_opens_on_the_promise_and_ends_on_how_to_start(self):
        order = {tag: n for n, (tag, attrs, _, _) in reversed(list(enumerate(self.page.elements)))}
        h1 = [b for b in self.page.blocks if b["tag"] == "h1"]
        self.assertEqual([" ".join(b["text"].split()) for b in h1], [HEADLINE])
        start = next(n for n, (_, attrs, _, _) in enumerate(self.page.elements) if attrs.get("id") == "start")
        features = [
            n
            for n, (_, attrs, _, ancestors) in enumerate(self.page.elements)
            if "data-feature" in attrs and ("section", "start") not in ancestors and not any(t == "footer" for t, _ in ancestors)
        ]
        self.assertEqual(order["h1"], min(features), "the page opens on the headline")
        self.assertLess(max(features), start, "the feature sections come before Start")
        self.assertLess(start, order["footer"], "Start comes before the footer")
        start_links = [attrs.get("href") for tag, attrs, _, ancestors in self.page.elements if tag == "a" and ("section", "start") in ancestors]
        self.assertEqual(start_links, [TERMINAL, "update.html"], "Start: the command again, what comes after it, and the update for who has it")
        links = re.findall(rf'<a [^>]*href="{re.escape(TERMINAL)}"[^>]*>(.*?)</a>', self.html, re.S)
        self.assertEqual([" ".join(t.split()) for t in links], [AFTER_SETUP])
        footer = [attrs.get("href") for n, (tag, attrs, _, _) in enumerate(self.page.elements) if tag == "a" and n > order["footer"]]
        self.assertIn(REFERENCE, footer)
        self.assertIn("Apache License 2.0", " ".join(b["text"] for b in self.page.blocks))

    def position(self, test):
        return next(n for n, (tag, attrs, _, _) in enumerate(self.page.elements) if test(tag, attrs))

    def test_the_headline_comes_before_any_graphic(self):
        tags = [tag for tag, _ in self.hero()]
        graphics = [n for n, tag in enumerate(tags) if tag in {"canvas", "img"}]
        self.assertTrue(graphics)
        self.assertLess(tags.index("h1"), min(graphics), "on a phone the h1 comes before any graphic")

    def test_section_headings_lead_with_the_benefit(self):
        headings = [" ".join(b.split()) for b in re.findall(r"<h2[^>]*>(.*?)</h2>", self.html, re.S)]
        self.assertEqual([h for h in headings if h in OLD_HEADINGS], [])

    def test_the_page_does_not_advertise_its_own_tests(self):
        self.assertNotIn("every-claim-tested", [attrs.get("data-feature") for _, attrs, _, _ in self.page.elements])
        self.assertNotIn(f"{REPOSITORY}/blob/main/tests/test_landing_page.py", self.html)

    def hero(self):
        return [(tag, attrs) for tag, attrs, _, ancestors in self.page.elements if ("section", "top") in ancestors]

    def test_the_page_offers_the_terminal_setup_command_not_the_app(self):
        command = setup_command()
        self.assertEqual(command, f"curl -fsSL {SITE_URL}install.sh | sh")
        self.assertTrue((SITE / "install.sh").is_file(), "the site serves what the command downloads")
        for place in ("top", "start"):
            with self.subTest(place):
                section = self.html[self.html.find(f'id="{place}"') :]
                section = section[: section.find("</section>")]
                shown = [html.unescape(code.replace("<wbr>", "")).strip() for code in re.findall(r'<div class="command">\s*<code>(.*?)</code>', section, re.S)]
                self.assertEqual(shown, [command], "the command of README.md Start, whole")
                self.assertRegex(section, r"</code>\s*<button [^>]*>(?:(?!</button>).)*<span>Copy</span\s*>\s*</button\s*>".replace(".", "[\\s\\S]"))
        self.assertNotIn("/releases", self.html, "nothing links a download")
        self.assertNotRegex(self.html, r"(?i)download")

    def test_copy_puts_the_command_on_the_clipboard(self):
        buttons = [attrs for tag, attrs, _, _ in self.page.elements if tag == "button" and "copy" in attrs.get("class", "").split()]
        self.assertEqual(len(buttons), 2, "one in the hero, one in Start")
        for button in buttons:
            self.assertEqual(button.get("type"), "button")
            self.assertIn("hidden", button, "without JavaScript there is no button, and the command can still be selected")
        self.assertIn("copy.js", [attrs.get("src") for tag, attrs, _, _ in self.page.elements if tag == "script"])
        script = (SITE / "copy.js").read_text()
        for step in ("button.hidden = false", "navigator.clipboard.writeText(", "previousElementSibling", "command.textContent", '"Copied"'):
            self.assertIn(step, script)

    def test_the_setup_command_wraps_only_at_a_space_a_slash_or_a_hyphen(self):
        codes = re.findall(r'<div class="command">.*?<code>(.*?)</code>', self.html, re.S)
        self.assertEqual(len(codes), 2)
        for code in codes:
            self.assertIn("https://<wbr>hw.sumitkpandit.com/<wbr>install.sh", code)
        self.assertIn("overflow-wrap: normal", self.rule(".command code"))

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_refused_copy_selects_the_command(self):
        before = """
            const code = {textContent: "the command"};
            const button = {previousElementSibling: code, addEventListener: (name, run) => (button.press = run)};
            globalThis.document = {querySelectorAll: () => [button]};
            const clipboard = {writeText: () => Promise.reject(new Error("refused"))};
            Object.defineProperty(globalThis, "navigator", {value: {clipboard}});
            let selected = null;
            globalThis.getSelection = () => ({selectAllChildren: (node) => (selected = node)});
        """
        after = "button.press(); setTimeout(() => console.log(selected === code));"
        r = subprocess.run(["node", "-e", before + (SITE / "copy.js").read_text() + after], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "true"), r.stderr)

    def screenshots(self):
        """The <img>s that show the product: not the logo, not a still of the scene."""
        images = [attrs for tag, attrs, _, _ in self.page.elements if tag == "img"]
        return [a for a in images if a.get("src") != LOGO and not a.get("src", "").startswith("still-")]

    def test_the_page_shows_one_board_screenshot_in_both_schemes(self):
        shots = self.screenshots()
        self.assertEqual([(a["src"], a["width"]) for a in shots], [("board-light.png", "1480")])
        self.assertTrue(shots[0]["alt"].startswith("The Herdwright board"))
        section = [(tag, attrs) for tag, attrs, _, ancestors in self.page.elements if ("section", "board") in ancestors]
        self.assertIn(("img", shots[0]), section, "in its own section")
        self.assertEqual([(a.get("srcset"), a.get("media")) for tag, a in section if tag == "source"], [("board-dark.png", "(prefers-color-scheme: dark)")])
        for name in ("board-light.png", "board-dark.png"):
            self.assertEqual(png_width(SITE / name), 2 * 1480, f"{name}: twice the density")

    def rule(self, selector):
        return re.search(rf"^{re.escape(selector)} {{([^}}]*)}}", (SITE / "site.css").read_text(), re.M)[1]

    def test_no_screenshot_is_shown_larger_than_its_own_pixels(self):
        # T479: "use the image at it's resolution or lower size, never enlarge": at density D a cap of C css px is C * D
        # device pixels. A cap holds from just above one threshold up to the next, so it is checked at that top density
        css = (SITE / "site.css").read_text()
        steps = [(float(d), int(c)) for d, c in re.findall(r"@media \(resolution > ([\d.]+)dppx\) {\s*:root {\s*--shot-max:\s*(\d+)px", css)]
        self.assertEqual(steps, sorted(steps), "thresholds ascend, so a later rule wins")
        base = int(re.search(r":root {[^}]*--shot-max:\s*(\d+)px", css)[1])
        highest = float(re.search(r"highest density covered: ([\d.]+)", css)[1])
        thresholds = [d for d, _ in steps]
        # (cap, the densest screen it applies to): the base up to the first threshold, each step up to the next one
        ranges = list(zip([base] + [c for _, c in steps], thresholds + [highest]))
        for shot in self.screenshots():
            natural = png_width(SITE / shot["src"])
            for cap, top in ranges:
                with self.subTest(shot["src"], density=top):
                    self.assertLessEqual(cap * top, natural)
        self.assertRegex(self.rule(".shot img"), r"max-width:\s*var\(--shot-max\)")

    def scene(self):
        """The figure that holds the scene: its attributes."""
        return next((attrs for tag, attrs, _, _ in self.page.elements if tag == "figure" and "data-scene" in attrs), {})

    def test_the_scene_tells_the_four_steps_in_order(self):
        label = self.scene().get("aria-label", "").lower()
        places = [label.find(step) for step in STEPS]
        self.assertNotIn(-1, places, label)
        self.assertEqual(places, sorted(places), "in task order")

    def test_the_requirements_are_next_to_the_call_to_action(self):
        line = [b for b in self.page.blocks if NEEDS in b["text"]]
        self.assertEqual(len(line), 1, "one line names the prerequisite")
        self.assertIn("setup installs the rest", line[0]["text"].lower(), "the tools come with setup, not before it")
        self.assertLess(self.html.find(NEEDS), self.html.find("</section>"), "in the hero")

    def test_the_page_answers_the_objections(self):
        blocks = {feature: " ".join(b["text"].split()) for b in self.page.blocks for feature in b["features"] if test_refs(b)}
        self.assertIn("worktree", blocks["brief-and-worktree"], "my main branch")
        self.assertIn("Refused until", blocks["merge-gate"], "my main branch")
        self.assertIn("Free", blocks["two-runtimes"], "what it costs")
        self.assertIn("post outward", blocks["no-outward-posting"], "what leaves my Mac")
        self.assertIn("runs on your machine", blocks["board-local"], "what leaves my Mac")
        self.assertIn("Free and open source", self.html)

    def test_the_page_has_one_primary_call_to_action(self):
        css = (SITE / "site.css").read_text()
        filled = re.findall(r"^([^\n{}]+) {[^}]*background: var\(--color-action\)", css, re.M)
        self.assertEqual(filled, [".copy"], "only the button that copies the command has the action colour")
        header = [(attrs.get("href"), attrs.get("class")) for tag, attrs, _, ancestors in self.page.elements if tag == "a" and ("header", None) in ancestors]
        self.assertEqual(header, [("#top", "brand"), (REPOSITORY, None)], "one plain link beside the name")
        self.assertNotIn("a", [tag for tag, _ in self.hero()])

    def test_the_page_says_less_than_today(self):
        self.assertLess(len(VisibleWords(self.html).words), WORDS_BEFORE_ROUND_3)
        long = [" ".join(b["text"].split())[:60] for b in self.page.blocks if b["tag"] == "p" and len(b["text"].split()) > PARAGRAPH_WORDS]
        self.assertEqual(long, [], f"no paragraph over {PARAGRAPH_WORDS} words")

    def test_the_one_prerequisite_is_next_to_the_command(self):
        top = [b for b in self.page.blocks if b["line"] < self.position_line('id="top"', "</section>") and NEEDS in b["text"]]
        self.assertTrue(top, "a hero line names what the command needs")
        self.assertIn(
            "test_hw_setup.py::SetupCase.test_in_a_terminal_one_yes_installs_every_missing_tool",
            test_refs(top[0]),
            "setup installs the rest, and a test says so",
        )

    def position_line(self, start, end):
        """The line number of `end`'s first occurrence after `start`."""
        at = self.html.find(end, self.html.find(start))
        return self.html.count("\n", 0, at) + 1

    def icons(self, markup):
        """The Iconoir names of the inline icons in a piece of the page, in order; None for shapes that are in no file."""
        files = {tuple(re.findall(r'\bd="([^"]+)"', f.read_text())): f.stem for f in ICONS.glob("*.svg")}
        svgs = re.findall(r"<svg\b[^>]*>.*?</svg\s*>", markup, re.S)
        return [files.get(tuple(re.findall(r'\bd="([^"]+)"', svg))) for svg in svgs]

    def test_the_icons_are_self_hosted_iconoir(self):
        shown = self.icons(self.html)
        self.assertTrue(shown, "the page shows icons")
        self.assertNotIn(None, shown, "each has the shapes of a file in docs/icons/")
        self.assertEqual(sorted({f.stem for f in ICONS.glob("*.svg")} - set(shown)), [], "no file is left over")
        self.assertIn("Iconoir", (ICONS / "LICENSE").read_text())
        for file, css in css_files(self.page):
            self.assertNotRegex(css, r"mask[\w-]*:\s*url", f"{file.name}: Chrome refuses a mask on a file when the page is opened as a file")

    def test_the_icons_mark_the_rows_and_links_in_one_size(self):
        rows = re.findall(r'<th scope="row"\s*>(.*?)</th\s*>', self.html, re.S)
        self.assertEqual([self.icons(row) for row in rows], [["chat-bubble-question"], ["shield-check"], ["git-merge"], ["page-edit"], ["restart"]])
        self.assertEqual([self.icons(term) for term in re.findall(r"<dt>(.*?)</dt\s*>", self.html, re.S)], [["coins"], ["lock"]])
        for address, icon in ((REPOSITORY, "github"), (REFERENCE, "open-book")):
            links = re.findall(rf'<a\s+href="{re.escape(address)}"\s*>(.*?)</a\s*>', self.html, re.S)
            self.assertTrue(links)
            self.assertEqual([self.icons(link) for link in links], [[icon]] * len(links))
        svgs = [attrs for tag, attrs, _, _ in self.page.elements if tag == "svg"]
        self.assertEqual({(a.get("width"), a.get("height"), a.get("stroke-width"), a.get("aria-hidden")) for a in svgs}, {("24", "24", "1.5", "true")})

    def test_a_copied_command_shows_a_check(self):
        for button in re.findall(r'<button[^>]*class="copy".*?</button\s*>', self.html, re.S):
            self.assertEqual(self.icons(button), ["copy", "check"])
        script = (SITE / "copy.js").read_text()
        self.assertIn('button.querySelector("span").textContent = "Copied"', script, "only the word changes, so the icons stay")
        self.assertIn('classList.add("is-copied")', script)
        css = (SITE / "site.css").read_text()
        self.assertRegex(css, r"\.is-copied \.icon-after[^{]*{\s*display: block")
        self.assertRegex(self.rule(".copy"), r"min-width: 7\.5rem", "wide enough for Copied")

    def test_the_copy_button_keeps_its_place_until_its_script_shows_it(self):
        css = " ".join((SITE / "site.css").read_text().split())
        self.assertIn("@media (scripting: enabled) { .copy[hidden] { display: inline-flex !important; visibility: hidden; } }", css)

    def test_every_claim_is_backed_by_a_test_that_exists(self):
        self.assertEqual(problems(self.html), [])

    def test_a_claim_without_a_test_and_a_test_that_does_not_exist_are_both_caught(self):
        here = "test_landing_page.py::LandingPageTests.test_every_claim_is_backed_by_a_test_that_exists"
        backed = f"<h1>Title<!-- note: a title --></h1>\n<p>It does a thing.</p>\n<!-- test: {here} -->\n<ul><li>Another. <!-- test: {here} --></li></ul>\n"
        self.assertEqual(problems(backed), [])
        self.assertEqual(problems(backed + "<p>It also makes coffee.</p>\n"), ["line 5: nothing backs this block: It also makes coffee."])
        self.assertEqual(problems(f"<p>It flies.</p><!-- test: {here}_not -->"), [f"line 1: `{here}_not`: test_landing_page.py has no such test"])
        self.assertEqual(
            problems("<p>It flies.<!-- test: test_missing.py::A.test_b --></p>"), ["line 1: `test_missing.py::A.test_b` names no test_*.py file in tests/"]
        )

    def test_a_claim_in_a_table_cell_or_a_definition_needs_its_test_too(self):
        page = "<table><tr><th>Speed</th><td>It flies.</td></tr></table>\n<dl><dt>Taste</dt><dd>It makes coffee.</dd></dl>"
        self.assertEqual(problems(page), ["line 1: nothing backs this block: It flies.", "line 2: nothing backs this block: It makes coffee."])

    def test_the_comparison_answers_what_it_adds_and_each_claim_names_its_test(self):
        section = self.html[self.html.find('id="adds"') :].partition("</section>")[0]
        self.assertEqual([" ".join(h.split()) for h in re.findall(r"<h2[^>]*>(.*?)</h2>", section, re.S)], [ADDS])
        cells = [attrs for tag, attrs, _, ancestors in self.page.elements if tag == "td" and ("section", "adds") in ancestors]
        alone, ours = ([a for a in cells if a.get("data-as") == side] for side in ("On its own", "With Herdwright"))
        self.assertTrue(cells and len(alone) == len(ours) == len(cells) / 2, "two cells a row")
        claims = [b for b in Page(f'<section id="adds"{section}</section>').blocks if b["features"]]
        self.assertEqual(len(claims), len(ours))
        self.assertTrue(all(test_refs(b) for b in claims), "each Herdwright cell names its test")
        self.assertEqual(problems(section), [])

    def test_start_says_herdwright_opens_it_from_any_folder(self):
        start = self.html[self.html.find('id="start"') :]
        line = [b for b in Page(start).blocks if "opens-anywhere" in b["features"]]
        self.assertEqual([" ".join(b["text"].split()) for b in line], ["After setup, herdwright opens it from any folder."])
        self.assertIn(FEATURES["opens-anywhere"], test_refs(line[0]))

    def test_the_scene_loads_after_the_page_and_only_where_it_can_run(self):
        self.assertEqual(self.scene().get("data-scene"), "scene.js")
        self.assertNotIn("scene.js", [attrs.get("src") for tag, attrs, _, _ in self.page.elements if tag in {"script", "link"}])
        script = (SITE / "page.js").read_text()
        for condition in ("(prefers-reduced-motion: reduce)", 'getContext("webgl2")', 'addEventListener("load"', "dataset.scene"):
            self.assertIn(condition, script)

    def test_a_still_stands_in_for_the_scene_in_both_themes_and_widths(self):
        stills = [(tag, a) for tag, a, _, _ in self.page.elements if (a.get("srcset") or a.get("src") or "").startswith("still-")]
        self.assertEqual({a.get("srcset") or a.get("src") for _, a in stills}, set(STILLS.values()))
        self.assertEqual([tag for tag, _ in stills], ["source"] * 3 + ["img"], "one <picture>, so only one still loads")
        for (dark, phone), name in STILLS.items():
            with self.subTest(name):
                media = next(a.get("media", "") for _, a in stills if name in (a.get("srcset"), a.get("src")))
                self.assertEqual(("dark" in media, "max-width" in media), (dark, phone))
                self.assertEqual((SITE / name).read_bytes()[8:12], b"WEBP")
        self.assertIn("aspect-ratio: 1", self.rule(".scene"), "its size is reserved")
        self.assertTrue(self.scene().get("aria-label"), "the figure's label tells the story, so the still itself is silent")
        self.assertEqual(stills[-1][1].get("alt"), "")

    def test_the_scene_has_a_pause_button_and_stops_out_of_view_and_in_a_hidden_tab(self):
        pause = [attrs for tag, attrs, _, _ in self.page.elements if tag == "button" and "data-pause" in attrs]
        self.assertEqual([(a.get("type"), a.get("aria-label"), "hidden" in a) for a in pause], [("button", "Pause the animation", True)])
        self.assertRegex(scene_source(), r"if \([^)]*paused \|\| !seen \|\| document\.hidden\) return")
        for sign in ("IntersectionObserver", "visibilitychange", "Play the animation"):
            self.assertIn(sign, scene_source())

    def test_the_scene_is_built_from_its_source_and_within_its_size(self):
        built = (SITE / "scene.js").read_bytes()
        self.assertLessEqual(len(gzip.compress(built, 9)), SCENE_LIMIT)
        first = built.split(b"\n", 1)[0].decode()
        self.assertIn("three.js 0.188.0", first)
        self.assertIn(hashlib.sha256(scene_source().encode()).hexdigest(), first, "docs/scene.js is older than its source: run docs/scene/build.sh")
        self.assertIn("three@0.188.0", (SITE / "scene" / "build.sh").read_text())

    def test_the_library_in_the_scene_is_licensed(self):
        self.assertIn("three.js authors", (SITE / "scene" / "LICENSE-three.txt").read_text())
        self.assertIn("docs/scene/LICENSE-three.txt", (HOME / "THIRD_PARTY_LICENSES.md").read_text())

    def test_the_switch_is_two_labelled_buttons_with_one_pressed(self):
        page = self.page.elements
        group = next(attrs for tag, attrs, _, _ in page if attrs.get("class") == "switch")
        self.assertEqual((group.get("role"), "hidden" in group), ("group", True), "without JavaScript there is no switch")
        self.assertTrue(group.get("aria-label"))
        sides = [(attrs.get("type"), attrs["data-mode"], attrs.get("aria-pressed")) for tag, attrs, _, _ in page if tag == "button" and "data-mode" in attrs]
        self.assertEqual(sides, [("button", "0", "false"), ("button", "1", "true")])
        self.assertEqual(re.findall(r"data-mode[^>]*>([^<]+)</button", self.html), ["On its own", "With Herdwright"])

    def test_the_switch_moves_by_itself_until_the_visitor_chooses(self):
        source = scene_source()
        self.assertRegex(source, r"!chosen && time - since > HOLD\[goal\]")
        self.assertIn("chosen = true", source)
        self.assertRegex(source, r"HOLD = \[7, 13\]", "seconds on its own, seconds with Herdwright")

    def test_the_gate_opens_only_after_both_checks_and_closes_as_it_opens(self):
        def times(name):
            found = re.search(rf"{name} = (\[[^;=]*?\])(?:;|,\s+[A-Z])", scene_source())[1]
            return json.loads(re.sub(r",\s*\]", "]", found))

        opens, moves, shuts, passes = (times(name) for name in ("OPEN", "GO", "SHUT", "PASS"))
        turn = float(re.search(r"PASS_TURN = ([\d.]+)", scene_source())[1])
        self.assertLessEqual(max(max(pair) for pair in passes) + turn, opens[0] + 1e-9, "both have passed before it moves")
        self.assertTrue(any(qa < review for qa, review in passes) and any(qa > review for qa, review in passes), "either may be first")
        self.assertLessEqual(opens[1], moves[0], "open before the card moves")
        self.assertAlmostEqual(opens[1] - opens[0], shuts[1] - shuts[0], msg="it closes over the time it opened in")
        self.assertRegex(scene_source(), r"ease\(span\(part, \.\.\.OPEN\)\) \* \(1 - ease\(span\(part, \.\.\.SHUT\)\)\)", "with the same easing")

    def test_the_scene_controls_sit_with_the_scene(self):
        controls = [ancestors for tag, attrs, _, ancestors in self.page.elements if tag == "button" and {"data-mode", "data-pause"} & set(attrs)]
        self.assertEqual(len(controls), 3)
        for ancestors in controls:
            self.assertIn(("div", "scene"), ancestors)
            self.assertNotIn("header", [tag for tag, _ in ancestors])

    def test_the_controls_show_only_while_the_scene_runs(self):
        source = scene_source()
        self.assertIn('querySelectorAll(".switch, [data-pause]")', source, "one place shows and hides them")
        self.assertEqual(re.findall(r"\.hidden = [^;)]+", source), [".hidden = !on"])
        self.assertGreater(source.index("  show(true);"), source.index("\n  build();"), "after the first frame is drawn")
        self.assertIn("Promise.allSettled(fonts", source, "one missing font does not cost the scene")

    def test_reduced_motion_turned_on_during_a_visit_stops_the_scene(self):
        source = scene_source()
        self.assertIn('calm = matchMedia("(prefers-reduced-motion: reduce)")', source)
        self.assertIn('matchMedia(calm.media).addEventListener("change", settle)', source)
        self.assertIn("!calm.matches && !chosen && ", source, "nor does the switch move by itself")

    def test_a_lost_graphics_context_brings_the_still_back(self):
        source = scene_source()
        self.assertRegex(source, r'"webglcontextlost", \(\) => show\(false\)')
        self.assertRegex(source, r'"webglcontextrestored", \(\) => \(?draw\(\), show\(true\)')
        self.assertRegex(source, r"if \(!live \|\| ", "nothing is drawn meanwhile")

    def test_a_theme_change_frees_the_old_scene(self):
        body = scene_source().split("function build() {")[1]
        self.assertLess(body.index(".dispose()"), body.index("new Scene()"))

    def test_the_scene_controls_wrap_and_keep_their_place(self):
        for selector in (".controls", ".switch"):
            self.assertIn("flex-wrap: wrap", self.rule(selector), selector)
        self.assertIn("flex: none", self.rule(".pause"), "never squeezed")
        self.assertIn("min-height: 48px", self.rule(".pause"))
        reserved = r"@media \(scripting: enabled\) {\s*\.controls \[hidden\] {[^}]*visibility: hidden"
        self.assertRegex((SITE / "site.css").read_text(), reserved, "so nothing moves when they appear")

    def test_the_board_picture_says_what_needs_input(self):
        alt = self.screenshots()[0]["alt"]
        self.assertIn("three things that need input", alt)
        for one in ("question", "plan", "review"):
            self.assertIn(one, alt)

    def test_a_failed_scene_build_leaves_no_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools, work = Path(tmp, "bin"), Path(tmp, "work")
            tools.mkdir()
            work.mkdir()
            for name, script in (("npm", "exit 1"), ("mktemp", f'mkdir "{work}/made" && echo "{work}/made"')):
                (tools / name).write_text(f"#!/bin/sh\n{script}\n")
                (tools / name).chmod(0o755)
            path = f"{tools}{os.pathsep}{os.environ['PATH']}"
            r = subprocess.run(["sh", SITE / "scene" / "build.sh", Path(tmp, "out.js")], env={**os.environ, "PATH": path}, capture_output=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(list(work.iterdir()), [])

    def test_nothing_on_the_page_plays_or_pins_with_the_scroll(self):
        for name, script in (("page.js", (SITE / "page.js").read_text()), ("the scene", scene_source())):
            self.assertNotRegex(without_comments(script), r"(?i)scroll", name)
        for file, css in css_files(self.page):
            self.assertNotRegex(css, r"position:\s*(sticky|fixed)|animation-timeline", file.name)

    def loaded(self):
        """(file, reference) for everything the page and its CSS load: src, <link href>, url(...), @import."""
        page = self.page
        found = [
            (PAGE, attrs[key])
            for tag, attrs, _, _ in page.elements
            for key in ("src", "href")
            if key in attrs and (key == "src" or (tag == "link" and attrs.get("rel") != "canonical"))
        ]  # canonical names, never loads
        return found + [(file, ref) for file, css in css_files(page) for ref in CSS_URL.findall(css) + CSS_IMPORT.findall(css)]

    def test_the_page_loads_nothing_from_the_network(self):
        self.assertEqual([ref for _, ref in self.loaded() if OUTSIDE.match(ref.strip())], [])

    def test_no_script_of_the_page_fetches_from_another_site(self):
        scripts = sorted(SITE.glob("*.js"))
        self.assertTrue(scripts)
        for script in scripts:
            with self.subTest(script.name):
                self.assertEqual([url for url in SCRIPT_URL.findall(script.read_text()) if not url.startswith(XML_NAMESPACE)], [])
        self.assertEqual(SCRIPT_URL.findall('fetch("https://a.example/x"); import(`//b.example/y`) // a comment'), ["https://a.example/x", "//b.example/y"])

    def test_every_local_file_the_page_refers_to_exists_by_a_relative_path(self):
        links = [(PAGE, attrs["href"]) for tag, attrs, _, _ in self.page.elements if tag == "a" and "href" in attrs]
        for file, ref in self.loaded() + links:
            ref = ref.strip().split("#")[0].split("?")[0]
            if not ref or OUTSIDE.match(ref):
                continue
            with self.subTest(ref):
                self.assertFalse(ref.startswith("/"), "a leading / breaks under the file system")
                self.assertTrue((file.parent / ref).resolve().is_file())

    def test_every_font_the_page_loads_is_bundled_and_licensed(self):
        faces = [(file, face) for file, css in css_files(self.page) for face in FONT_FACE.findall(css)]
        self.assertTrue(faces, "the page bundles its fonts")
        licences = (HOME / "THIRD_PARTY_LICENSES.md").read_text()
        for file, face in faces:
            for ref in CSS_URL.findall(face):
                with self.subTest(ref):
                    font = (file.parent / ref).resolve()
                    self.assertTrue(font.is_file() and SITE in font.parents)
                    self.assertIn(str(font.relative_to(HOME)), licences)

    def test_github_pages_serves_the_site_as_it_is(self):
        self.assertTrue((SITE / ".nojekyll").is_file())
        self.assertEqual((SITE / "CNAME").read_text().strip(), DOMAIN)

    def test_the_page_has_the_structure_a_screen_reader_needs(self):
        tags = [tag for tag, _, _, _ in self.page.elements]
        html = next(attrs for tag, attrs, _, _ in self.page.elements if tag == "html")
        self.assertTrue(html.get("lang"))
        self.assertEqual(tags.count("h1"), 1)
        levels = [int(tag[1]) for tag in tags if re.fullmatch(r"h[1-6]", tag)]
        self.assertEqual([b for a, b in zip(levels, levels[1:]) if b > a + 1], [], "heading levels never skip")
        for video in [attrs for tag, attrs, _, _ in self.page.elements if tag == "video"]:
            self.assertTrue(video.get("poster") and video.get("aria-label"), "a video has a poster and says what it shows")
        images = [attrs for tag, attrs, _, _ in self.page.elements if tag == "img"]
        self.assertTrue(all(a.get("alt") == "" for a in images if a.get("src") == LOGO), "the logo is decoration")
        for shot in self.screenshots():  # real screenshots (T467 D6)
            with self.subTest(shot.get("src")):
                self.assertTrue(shot.get("alt", "").strip(), "a screenshot says what it shows")
                self.assertTrue(shot.get("width") and shot.get("height"), "its size is set: no layout shift")
        self.assertIn("viewport", [attrs.get("name") for tag, attrs, _, _ in self.page.elements if tag == "meta"])

    def test_the_animation_is_decorative_and_stops_for_reduced_motion(self):
        page = self.page
        canvases = [attrs for tag, attrs, _, _ in page.elements if tag == "canvas"]
        self.assertTrue(canvases, "the page draws its graphics (plan D5)")
        self.assertEqual([c for c in canvases if c.get("aria-hidden") != "true"], [], "graphics are decoration")
        self.assertIn("page.js", [attrs.get("src") for tag, attrs, _, _ in page.elements if tag == "script"])
        self.assertIn("(prefers-reduced-motion: reduce)", (SITE / "page.js").read_text(), "with reduced motion the scene never loads")
        self.assertNotIn("animation:", re.sub(r"animation: none", "", "".join(css for _, css in css_files(page))), "nothing else on the page moves")

    def test_the_page_follows_the_system_light_or_dark_setting(self):
        self.assertRegex("\n".join(css for _, css in css_files(self.page)), r"prefers-color-scheme:\s*dark")

    def meta(self, page, key):
        """The content of the <meta> whose name or property is key."""
        return next((attrs.get("content") for tag, attrs, _, _ in page.elements if tag == "meta" and key in (attrs.get("name"), attrs.get("property"))), None)

    def test_the_page_tells_search_engines_what_it_is(self):
        page = self.page
        title = re.search(r"<title>(.*?)</title>", self.html, re.S)
        self.assertTrue(title and title.group(1).strip())
        self.assertTrue(50 <= len(self.meta(page, "description") or "") <= 160)
        canonical = [attrs.get("href") for tag, attrs, _, _ in page.elements if tag == "link" and attrs.get("rel") == "canonical"]
        self.assertEqual(canonical, [SITE_URL])
        for key in ("og:title", "og:description", "og:type", "og:image"):
            with self.subTest(key):
                self.assertTrue(self.meta(page, key))
        self.assertEqual(self.meta(page, "og:url"), SITE_URL)
        self.assertEqual(self.meta(page, "twitter:card"), "summary_large_image")

    def test_the_twitter_card_mirrors_the_open_graph_values(self):
        page = self.page
        self.assertEqual(self.meta(page, "twitter:card"), "summary_large_image")
        for twitter, og in (
            ("twitter:title", "og:title"),
            ("twitter:description", "og:description"),
            ("twitter:image", "og:image"),
            ("twitter:image:alt", "og:image:alt"),
        ):
            with self.subTest(twitter):
                self.assertEqual(self.meta(page, twitter), self.meta(page, og))

    def test_open_graph_names_the_site_and_its_locale(self):
        page = self.page
        self.assertEqual(self.meta(page, "og:site_name"), "Herdwright")
        self.assertEqual(self.meta(page, "og:locale"), "en_US")

    def test_every_text_colour_is_readable_in_both_colour_schemes(self):
        for scheme, css in schemes():
            for text, ground in TEXT_ON:
                with self.subTest(scheme, text=text, ground=ground):
                    self.assertGreaterEqual(contrast(luminance(variable(css, text)), luminance(variable(css, ground))), 4.5)

    def test_the_structured_data_states_only_true_facts(self):
        data = [json.loads(block) for block in self.page.json_ld]
        self.assertEqual(len(data), 1)
        self.assertEqual(
            {k: v for k, v in data[0].items() if k != "applicationCategory"},
            {
                "@context": "https://schema.org",
                "@type": "SoftwareApplication",
                "name": "Herdwright",
                "description": PROMISE,
                "url": SITE_URL,
                "license": APACHE,
                "sameAs": REPOSITORY,
            },
        )

    def test_robots_and_the_sitemap_point_at_the_site(self):
        robots = (SITE / "robots.txt").read_text()
        self.assertRegex(robots, r"User-agent: \*\s+Allow: /")
        self.assertIn(f"Sitemap: {SITE_URL}sitemap.xml", robots)
        self.assertIn(f"<loc>{SITE_URL}</loc>", (SITE / "sitemap.xml").read_text())

    def test_the_share_image_is_bundled_and_the_size_link_previews_use(self):
        image = self.meta(self.page, "og:image") or ""
        self.assertTrue(image.startswith(SITE_URL), image)
        png = (SITE / image[len(SITE_URL) :]).read_bytes()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", png[16:24]), (1200, 630))

    def test_the_tab_icon_is_the_chosen_four_dot_mark(self):
        # the user's choice of 2026-12-15 (T418 round 2, candidate 6: "Formation, pack")
        svg = (SITE / "favicon.svg").read_text()
        circles = [(m["cx"], m["cy"], m["r"]) for m in (dict(re.findall(r'(\w+)="([^"]*)"', c)) for c in re.findall(r"<circle\b([^>]*)>", svg))]
        self.assertEqual(circles, [("25.5", "16", "5.25"), ("14.5", "8", "4.25"), ("14.5", "24", "4.25"), ("5", "16", "3.75")])
        self.assertIn('fill="#e0612f"', svg)
        self.assertNotIn("stroke", svg)
        self.assertEqual(re.findall(r"<title>([^<]*)</title>", svg), ["Herdwright"])

    def test_the_animation_never_holds_back_the_text(self):
        scripts = [attrs for tag, attrs, _, _ in self.page.elements if tag == "script" and attrs.get("src")]
        self.assertEqual([s["src"] for s in scripts if "defer" not in s and "async" not in s], [])

    def test_the_logo_is_in_the_header_the_footer_and_the_readme(self):
        for place in ("header", "footer"):
            with self.subTest(place):
                logos = [
                    attrs
                    for tag, attrs, _, ancestors in self.page.elements
                    if tag == "img" and any(t == place for t, _ in ancestors) and ("a", None) in ancestors
                ]
                self.assertEqual([attrs.get("src") for attrs in logos], [LOGO], f"one logo in the {place}'s brand link")
        readme = (HOME / "README.md").read_text()
        first = re.match(r"\s*<img\b([^>]*)>", readme)
        self.assertTrue(first, "README.md opens with the logo")
        src = dict(re.findall(r'(\w+)="([^"]*)"', first[1])).get("src", "")
        self.assertEqual((HOME / src).resolve(), (SITE / LOGO).resolve(), "a relative path GitHub renders")

    def test_the_logo_has_enough_contrast_wherever_it_sits(self):
        # WCAG 1.4.11: a graphic needs 3:1 against what is next to it; the user, 2026-12-15: "has enough contrast
        # against background whereever it is placed"
        self.assertIn(LOGO_COLOUR, (SITE / LOGO).read_text())
        logo = luminance(LOGO_COLOUR)
        backgrounds = [(f"{scheme} {ground}", variable(css, ground)) for scheme, css in schemes() for ground in ("--color-paper", "--color-field")]
        backgrounds += list(GITHUB_BACKGROUNDS.items())
        for where, background in backgrounds:
            with self.subTest(where):
                ratio = contrast(logo, luminance(background))
                self.assertGreaterEqual(ratio, 3, f"{where}: the logo is {ratio:.2f}:1")


if __name__ == "__main__":
    unittest.main()
