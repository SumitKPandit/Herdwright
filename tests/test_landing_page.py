"""The public landing page (docs/index.html, served by GitHub Pages from docs/ on main) claims only what is tested.

A block of the page is each <p>, <li> and <h1>. Like README.md, each carries a marker comment inside it or right
after it: `<!-- test: file.py::Class.test_name; ... -->`, `<!-- steps -->` or `<!-- note: ... -->`. Every feature in
FEATURES (the plan's inventory, ai-workspace/changes/t388-landing-page/plan.md D1) is on one element as
`data-feature="<id>"` with a block inside naming its test. The page loads nothing from the network and refers to its
own files by relative paths, so it opens from GitHub Pages, a static server or the file system alike."""

import html
import json
import math
import re
import shutil
import struct
import subprocess
import unittest
from html.parser import HTMLParser

from test_readme_claims import HOME, KINDS, MARKER, PROMISE, TESTS, tests_in

SITE = HOME / "docs"
PAGE = SITE / "index.html"
REPOSITORY = "https://github.com/SumitKPandit/Herdwright"
REFERENCE = f"{REPOSITORY}/blob/main/docs/reference.md"
OLD_HEADINGS = ("One git worktree per agent", "A guard on every session")  # mechanisms, not benefits (T466 finding 4)
TERMINAL = f"{REPOSITORY}#start"  # README.md Start says what comes after setup
AFTER_SETUP = "What happens after you paste it"
NEEDS = "Terminal on a Mac"  # the one thing the setup command cannot install
WORDS_BEFORE_ROUND_3 = 628  # visible words on the page before T474: a guard against regrowth, not a target (Q1425)
PARAGRAPH_WORDS = 30
ICONS = SITE / "icons"  # Iconoir SVGs, copied once with their licence (T474, Q1422)
ROLES = ("planner", "builder", "tester", "reviewer")  # in task order; no names (Q1415)
DOMAIN = "hw.sumitkpandit.com"
SITE_URL = f"https://{DOMAIN}/"
APACHE = "https://www.apache.org/licenses/LICENSE-2.0"
LOGO = "favicon.svg"  # the one logo file (T419), shown by <img>, never redrawn
LOGO_COLOUR = "#e0612f"
GITHUB_BACKGROUNDS = {"GitHub light": "#ffffff", "GitHub dark": "#0d1117"}  # where README.md is read
BLOCKS = {"p", "li", "h1"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
OUTSIDE = re.compile(r"^([a-z][a-z0-9+.-]*:|//)", re.I)  # a URL with a scheme, or protocol-relative
SCRIPT_URL = re.compile(r"""["'`]\s*((?:https?:|wss?:)?//[^"'`\s]+)""")  # a string in a script that starts as another site's address
XML_NAMESPACE = "http://www.w3.org/"  # names a vocabulary, never fetched
CSS_URL = re.compile(r"""url\(\s*['"]?([^'")]+)""")
CSS_IMPORT = re.compile(r"""@import\s+['"]([^'"]+)""")
FONT_FACE = re.compile(r"@font-face\s*{([^}]*)}")

FEATURES = {  # the features on the page (plan D1 after D11, cut in T474); the rest are in docs/reference.md
    "promise": "test_e2e_loop.py::FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_and_merges",
    "one-coordinator": "test_e2e_loop.py::Record.test_a_task_is_recorded",
    "brief-and-worktree": "test_e2e_loop.py::Spawn.test_a_worker_starts_in_its_own_worktree_with_its_brief",
    "question-once": "test_e2e_loop.py::Watch.test_a_question_is_reported_once_until_acknowledged",
    "four-steps": "test_e2e_loop.py::FourSteps.test_a_task_runs_plan_build_then_qa_and_review_together_and_merges",
    "test-first-plan": "test_hw_plan.py::CheckTests.test_a_plan_without_the_behaviour_to_protect_or_the_new_tests_is_refused",
    "hats": "test_hw_finish.py::FinishTests.test_a_review_that_changed_the_code_is_its_author_and_gives_no_verdict",
    "complete-before-review": "test_hw_assign.py::FourStepTests.test_review_and_qa_wait_for_a_build_on_a_normal_task",
    "merge-gate": "test_hooks.py::ReferenceTransaction.test_unreviewed_work_is_not_merged",
    "coordinator-hands-off": "test_hw_pretool.py::PretoolTests.test_only_git_reads_run_in_a_project_repo",
    "no-outward-posting": "test_hw_deny.py::DecideTests.test_outward_commands_are_denied_by_prefix_whatever_the_program_path_or_env",
    "live-board": "test_hw_board.py::BoardStartTests.test_start_starts_the_board_and_prints_its_link",
    "board-local": "test_hw_board.py::BoardServerTests.test_the_board_listens_on_this_machine_only",
    "tokens": "test_hw_tokens.py::TokenTests.test_status_reads_each_transcript_at_most_once",
    "two-runtimes": "test_hw_setup.py::SetupCase.test_one_runtime_is_enough_and_none_fails_the_run",
    "model-per-step": "test_hw_configure.py::OnClaudeCode.test_each_step_runs_on_its_own_model_and_effort_and_what_it_lacks_is_what_holds_for_every_session",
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
    """("light", css), ("dark", css): docs/site.css split at its dark-scheme block."""
    light, _, dark = (SITE / "site.css").read_text().partition("@media (prefers-color-scheme: dark)")
    return ("light", light), ("dark", dark)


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
        self.assertEqual([" ".join(b["text"].split()) for b in h1], [PROMISE])
        start = next(n for n, (_, attrs, _, _) in enumerate(self.page.elements) if attrs.get("id") == "start")
        features = [
            n
            for n, (_, attrs, _, ancestors) in enumerate(self.page.elements)
            if "data-feature" in attrs and ("section", "start") not in ancestors and not any(t == "footer" for t, _ in ancestors)
        ]
        self.assertEqual(order["h1"], min(features), "the page opens on the promise")
        self.assertLess(max(features), start, "the feature sections come before Start")
        self.assertLess(start, order["footer"], "Start comes before the footer")
        start_links = [attrs.get("href") for tag, attrs, _, ancestors in self.page.elements if tag == "a" and ("section", "start") in ancestors]
        self.assertEqual(start_links, [TERMINAL], "Start: the command again, then what comes after it")
        links = re.findall(rf'<a [^>]*href="{re.escape(TERMINAL)}"[^>]*>(.*?)</a>', self.html, re.S)
        self.assertEqual([" ".join(t.split()) for t in links], [AFTER_SETUP])
        footer = [attrs.get("href") for n, (tag, attrs, _, _) in enumerate(self.page.elements) if tag == "a" and n > order["footer"]]
        self.assertIn(REFERENCE, footer)
        self.assertIn("Apache License 2.0", " ".join(b["text"] for b in self.page.blocks))

    def position(self, test):
        return next(n for n, (tag, attrs, _, _) in enumerate(self.page.elements) if test(tag, attrs))

    def test_the_hero_names_the_pain_before_any_graphic(self):
        hero = [(tag, attrs) for tag, attrs, _, ancestors in self.page.elements if ("section", "top") in ancestors]
        tags = [tag for tag, _ in hero]
        self.assertIn("h1", tags)
        graphics = [n for n, (tag, _) in enumerate(hero) if tag in {"canvas", "img"}]
        self.assertTrue(all(n > tags.index("h1") for n in graphics), "on a phone the h1 comes before any graphic")
        lead = " ".join(b["text"] for b in self.page.blocks if "one-coordinator" in b["features"])
        self.assertIn("babysit", lead.lower(), "the line under the h1 names the pain")

    def test_section_headings_lead_with_the_benefit(self):
        headings = [" ".join(b.split()) for b in re.findall(r"<h2[^>]*>(.*?)</h2>", self.html, re.S)]
        self.assertEqual([h for h in headings if h in OLD_HEADINGS], [])
        self.assertTrue(
            {"brief-and-worktree", "coordinator-hands-off"} <= {attrs.get("data-feature") for _, attrs, _, _ in self.page.elements}, "the blocks stay"
        )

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
                shown = [html.unescape(code.replace("<wbr>", "")).strip() for code in re.findall(r"<code[^>]*>(.*?)</code>", section, re.S)]
                self.assertEqual(shown, [command], "the command of README.md Start, whole")
                self.assertRegex(section, r"</code>\s*<button [^>]*>\s*Copy\s*</button>")
        self.assertNotIn("/releases", self.html, "nothing links a download")
        self.assertNotRegex(self.html, r"(?i)download")

    def test_copy_puts_the_command_on_the_clipboard(self):
        buttons = [attrs for tag, attrs, _, _ in self.page.elements if tag == "button"]
        self.assertEqual(len(buttons), 2, "one in the hero, one in Start")
        for button in buttons:
            self.assertEqual((button.get("type"), "copy" in button.get("class", "").split()), ("button", True))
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

    def test_the_page_shows_one_board_screenshot_in_both_schemes(self):
        shots = [attrs for tag, attrs, _, _ in self.page.elements if tag == "img" and attrs.get("src") != LOGO]
        self.assertEqual([(a["src"], a["width"]) for a in shots], [("board-light.png", "1360")])
        self.assertTrue(shots[0]["alt"].startswith("The Herdwright board in a browser"))
        hero = [(tag, attrs) for tag, attrs, _, ancestors in self.page.elements if ("section", "top") in ancestors]
        sources = [(a.get("srcset"), a.get("media")) for tag, a in hero if tag == "source"]
        self.assertEqual(sources, [("board-dark.png", "(prefers-color-scheme: dark)")])
        self.assertIn(("img", shots[0]), hero, "on the first screen")
        for name in ("board-light.png", "board-dark.png"):
            self.assertEqual(png_width(SITE / name), 1360, name)

    def rule(self, selector):
        return re.search(rf"^{re.escape(selector)} {{([^}}]*)}}", (SITE / "site.css").read_text(), re.M)[1]

    def test_the_hero_copy_is_centred(self):
        text = self.rule(".hero__text")  # T479: the user, 2026-12-18, "The copy in the hero is not centered"
        self.assertRegex(text, r"justify-items:\s*center")
        self.assertRegex(text, r"text-align:\s*center")

    def test_no_screenshot_is_shown_larger_than_its_own_pixels(self):
        # T479: "use the image at it's resolution or lower size, never enlarge": at density D a cap of C css px is C * D
        # device pixels. A cap holds from just above one threshold up to the next, so it is checked at that top density
        css = (SITE / "site.css").read_text()
        steps = [(float(d), int(c)) for d, c in re.findall(r"@media \(resolution > ([\d.]+)dppx\) {\s*:root {\s*--shot-max:\s*(\d+)px", css)]
        self.assertEqual(steps, sorted(steps), "thresholds ascend, so a later rule wins")
        base = int(re.search(r":root {[^}]*--shot-max:\s*(\d+)px", css)[1])
        highest = float(re.search(r"highest density covered: ([\d.]+)", css)[1])
        thresholds = [d for d, _ in steps]
        self.assertEqual(thresholds[:1], [1.0], "the base is for 1x screens only")
        # (cap, the densest screen it applies to): the base up to the first threshold, each step up to the next one
        ranges = list(zip([base] + [c for _, c in steps], thresholds + [highest]))
        for shot in [a for tag, a, _, _ in self.page.elements if tag == "img" and a.get("src") != LOGO]:
            natural = int(shot["width"])
            self.assertEqual(png_width(SITE / shot["src"]), natural, "the width attribute is the file's width")
            for cap, top in ranges:
                with self.subTest(shot["src"], density=top):
                    self.assertLessEqual(cap * top, natural)
        self.assertRegex(self.rule(".shot img"), r"max-width:\s*var\(--shot-max\)")

    def test_the_team_section_shows_the_four_roles_in_order(self):
        self.assertTrue('id="team"' in self.html, "a section id=team")
        section = self.html[self.html.find('id="team"') :]
        section = section[: section.find("</section>")].lower()
        places = [section.find(role) for role in ROLES]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places), "in task order")
        self.assertEqual(problems(self.html), [], "each block names its test")

    def test_the_requirements_are_next_to_the_call_to_action(self):
        line = [b for b in self.page.blocks if NEEDS in b["text"]]
        self.assertEqual(len(line), 1, "one line names the prerequisite")
        self.assertIn("setup installs the rest", line[0]["text"].lower(), "the tools come with setup, not before it")
        self.assertLess(self.html.find(NEEDS), self.html.find("</section>"), "in the hero")

    def test_the_faq_answers_the_objections_before_start(self):
        faq = self.position(lambda tag, attrs: attrs.get("id") == "faq")
        start = self.position(lambda tag, attrs: attrs.get("id") == "start")
        self.assertLess(faq, start)
        questions = [
            " ".join(q.split()) for q in re.findall(r"<h3[^>]*>(.*?)</h3>", self.html[self.html.find('id="faq"') : self.html.find('id="start"')], re.S)
        ]
        self.assertEqual(questions, ["Does it touch my main branch?", "What does it cost?", "What leaves my Mac?"], "what it needs is in the hero (T474)")
        self.assertNotIn("Can my team use it?", questions)
        self.assertIn("Free and open source", self.html)

    def test_the_page_has_one_primary_call_to_action(self):
        primary = [(tag, attrs.get("class", "").split()) for tag, attrs, _, _ in self.page.elements if "btn--primary" in attrs.get("class", "").split()]
        self.assertEqual([(tag, "copy" in classes) for tag, classes in primary], [("button", True)] * 2, "every primary button copies the command")
        hero = [attrs.get("href") for tag, attrs, _, ancestors in self.page.elements if tag == "a" and ("section", "top") in ancestors]
        self.assertNotIn(REPOSITORY, hero, "no View on GitHub button in the hero (Q1423)")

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

    def test_the_icons_are_self_hosted_iconoir(self):
        icons = [attrs.get("class", "").split() for _, attrs, _, _ in self.page.elements if "icon" in attrs.get("class", "").split()]
        self.assertTrue(icons, "the page shows icons")
        css = (SITE / "site.css").read_text()
        for classes in icons:
            names = [c[len("icon--") :] for c in classes if c.startswith("icon--")]
            with self.subTest(classes):
                self.assertEqual(len(names), 1, "one icon--<name> each")
                self.assertTrue((ICONS / f"{names[0]}.svg").is_file())
                self.assertIn(f'url("icons/{names[0]}.svg")', css)
        self.assertIn("Iconoir", (ICONS / "LICENSE").read_text() if (ICONS / "LICENSE").is_file() else "")
        self.assertNotRegex(css, r"url\(['\"]?(https?:)?//", "no icon from the network")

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
        for shot in [a for a in images if a.get("src") != LOGO]:  # real screenshots (T467 D6)
            with self.subTest(shot.get("src")):
                self.assertTrue(shot.get("alt", "").strip(), "a screenshot says what it shows")
                self.assertTrue(shot.get("width") and shot.get("height"), "its size is set: no layout shift")
        self.assertIn("viewport", [attrs.get("name") for tag, attrs, _, _ in self.page.elements if tag == "meta"])

    def test_the_animation_is_decorative_and_stops_for_reduced_motion(self):
        page = self.page
        canvases = [attrs for tag, attrs, _, _ in page.elements if tag == "canvas"]
        self.assertTrue(canvases, "the page draws its graphics (plan D5)")
        self.assertEqual([c for c in canvases if c.get("aria-hidden") != "true"], [], "graphics are decoration")
        scripts = [
            (PAGE.parent / attrs["src"]).read_text()
            for tag, attrs, _, _ in page.elements
            if tag == "script" and attrs.get("src") and attrs["src"] != "copy.js" and not OUTSIDE.match(attrs["src"])
        ]
        self.assertTrue(scripts and all("prefers-reduced-motion" in js for js in scripts))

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

    def test_the_live_tag_passes_contrast_in_both_colour_schemes(self):
        for scheme, block in schemes():
            with self.subTest(scheme):
                ratio = contrast(luminance(variable(block, "--color-live")), luminance(variable(block, "--color-live-soft")))
                self.assertGreaterEqual(ratio, 4.5, f"{scheme}: --color-live on --color-live-soft is {ratio:.2f}:1")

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

    def test_the_header_is_a_full_width_bar(self):
        css = (SITE / "site.css").read_text()
        nav, inner = (re.search(rf"^{re.escape(rule)} {{([^}}]*)}}", css, re.M)[1] for rule in (".nav", ".nav__inner"))
        self.assertRegex(nav, r"position:\s*sticky")
        self.assertRegex(nav, r"top:\s*0\b", "flush with the top")
        self.assertRegex(nav, r"background:\s*var\(--color-paper-2\)", "opaque, so the lanes never show through")
        self.assertNotIn("border-radius", inner, "a bar, not a pill")
        self.assertNotIn("max-width", inner, "as wide as the page's container")

    def test_the_logo_has_enough_contrast_wherever_it_sits(self):
        # WCAG 1.4.11: a graphic needs 3:1 against what is next to it; the user, 2026-12-15: "has enough contrast
        # against background whereever it is placed"
        nav = re.search(r"^\.nav {([^}]*)}", (SITE / "site.css").read_text(), re.M)[1]
        bar = re.search(r"background:\s*var\((--[\w-]+)\)", nav)[1]
        self.assertIn(LOGO_COLOUR, (SITE / LOGO).read_text())
        logo = luminance(LOGO_COLOUR)
        backgrounds = [(f"{scheme} header bar", variable(css, bar)) for scheme, css in schemes()]
        backgrounds += [(f"{scheme} page (footer)", variable(css, "--color-paper")) for scheme, css in schemes()]
        backgrounds += list(GITHUB_BACKGROUNDS.items())
        for where, background in backgrounds:
            with self.subTest(where):
                ratio = contrast(logo, luminance(background))
                self.assertGreaterEqual(ratio, 3, f"{where}: the logo is {ratio:.2f}:1")


if __name__ == "__main__":
    unittest.main()
