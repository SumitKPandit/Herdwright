"""Tidy proposals for the profile's lessons and knowledge files (`bin/hw tidy`): duplicate lines, lines that cite
Herdwright code (which may enforce them now) and "as of" facts gone stale. Pure functions: the files' text, Herdwright's
home and today in, items or new text out. Nothing here writes a file."""
import re
from datetime import date

LONG_LINE_WORDS = 6  # shorter lines are labels and fragments, too short to call duplicates
OVERLAP = 0.7  # shared words over all words of two lines
STALE_DAYS = 30
LIST_MARK = re.compile(r"^\s*(?:[-*+>]|\d+[.)])\s+")
CITED_PATH = re.compile(r"(?<![\w.-])((?:bin|hooks|templates)/[\w.-]*[\w-])")
TEST_NAME = re.compile(r"\btest_\w+")
TEST_DEF = re.compile(r"^\s*def (test_\w+)", re.M)
AS_OF = re.compile(r"\bas of (\d{4}-\d{2}-\d{2})", re.I)


class Line:
    def __init__(self, file, number, text, heading, in_code):
        self.file, self.number, self.text, self.heading, self.in_code = file, number, text, heading, in_code
        self.words = set(re.findall(r"\w+", LIST_MARK.sub("", text).lower()))
        self.long = len(LIST_MARK.sub("", text).split()) >= LONG_LINE_WORDS  # split on spaces: a URL is one word

    @property
    def where(self):
        return f"{self.file}:{self.number}"

    def prose(self):
        """Running text: not blank, a heading, a table row or inside a ``` block."""
        return bool(self.text.strip()) and not self.heading and not self.in_code and not self.text.lstrip().startswith("|")


def read_lines(file, text):
    """Every line of one file, numbered from 1, knowing whether it is a heading or inside a ``` block."""
    lines, in_code = [], False
    for n, text_line in enumerate(text.splitlines(), 1):
        fence = text_line.lstrip().startswith("```")
        lines.append(Line(file, n, text_line, text_line.startswith("#"), in_code or fence))
        in_code ^= fence
    return lines


def words_of(lines):
    return sum(len(line.text.split()) for line in lines)  # as `bin/lib/hw/watch.py: context_words` counts


def item(kind, lines, reason):
    return {"kind": kind, "file": lines[0].file, "lines": [[line.number, line.text] for line in lines],
            "reason": reason, "words": words_of(lines)}


def overlap(a, b):
    return len(a & b) / len(a | b) if a | b else 0  # a line of marks only has no words to share


def duplicates(files):
    """A long line that shares at least OVERLAP of its words with an earlier one (files come in rank order: the one
    kept first) is a duplicate of it. Read-only files (the manual) are only kept, never proposed."""
    kept, items = [], []
    for name, text, editable in files:
        for line in read_lines(name, text):
            if not line.prose() or not line.long:
                continue
            first = next((k for k in kept if overlap(k.words, line.words) >= OVERLAP), None)
            if first and editable:
                items.append(item("duplicate", [line], f"repeats {first.where}: {first.text.strip()}")
                             | {"keeps": [first.file, first.number]})
            else:
                kept.append(line)
    return items


def enforced(files, home, always):
    """A line of an always-loaded file citing a `bin/`, `hooks/` or `templates/` file that is in Herdwright, or a test
    Herdwright defines. A folder enforces nothing, and a knowledge file describing code is not a lesson."""
    tests = {name for f in sorted((home / "tests").glob("*.py")) for name in TEST_DEF.findall(f.read_text())}
    items = []
    for name, text, _ in files:
        for line in read_lines(name, text) if name in always else []:
            if not line.prose():
                continue
            cited = [p for p in CITED_PATH.findall(line.text) if (home / p).is_file()]
            cited += [t for t in TEST_NAME.findall(line.text) if t in tests]
            if cited:
                items.append(item("enforced", [line], f"cites {', '.join(dict.fromkeys(cited))}, which may enforce it now"))
    return items


def as_of(text):
    try:
        return date.fromisoformat(AS_OF.search(text)[1])
    except (TypeError, ValueError):
        return None


def section(lines, i):
    """The heading at lines[i] and every line up to the next heading of its level or above, trailing blanks left."""
    level = len(lines[i].text) - len(lines[i].text.lstrip("#"))
    end = next((j for j in range(i + 1, len(lines))
                if lines[j].heading and not lines[j].in_code
                and len(lines[j].text) - len(lines[j].text.lstrip("#")) <= level), len(lines))
    while end > i + 1 and not lines[end - 1].text.strip():
        end -= 1
    return lines[i:end]


def stale(files, today):
    """An "as of <date>" fact more than STALE_DAYS old; on a heading, the whole section goes with it."""
    items = []
    for name, text, editable in files:
        lines = read_lines(name, text) if editable else []
        for i, line in enumerate(lines):
            day = None if line.in_code else as_of(line.text)
            if day and (today - day).days > STALE_DAYS:
                dropped = section(lines, i) if line.heading else [line]
                items.append(item("stale", dropped, f"as of {day}, {(today - day).days} days ago"))
    return items


def proposals(files, home, today, always):
    """The items, numbered by their place: duplicates, then enforced lines, then stale facts. A line already in an
    earlier duplicate or enforced item is not proposed again; stale items are rewritten by hand, never applied, so they
    are all shown (addendum-2). files: [(name, text, editable)] in the rank order of keeping; always: the names of the
    always-loaded files."""
    taken, items = set(), []
    for found in duplicates(files) + enforced(files, home, always):
        lines = {(found["file"], n) for n, _ in found["lines"]}
        if not lines & taken:
            taken |= lines
            items.append(found)
    return items + stale(files, today)


def drops_every_copy(chosen):
    """(duplicate's number, other's number, file:line) when one chosen item drops the line a chosen duplicate keeps,
    so applying both would delete the content entirely (addendum-2); else None. chosen: [(number, item)]."""
    dropped = {(it["file"], n): number for number, it in chosen for n, _ in it["lines"]}
    for number, it in chosen:
        other = dropped.get(tuple(it.get("keeps", ())))
        if other:
            return number, other, "{}:{}".format(*it["keeps"])
    return None


def drop(text, lines):
    """text without the given [number, text] lines, or None when the file no longer holds them as they were."""
    kept = text.splitlines(keepends=True)
    for number, expected in lines:
        if number > len(kept) or kept[number - 1].rstrip("\r\n") != expected:
            return None
    gone = {number for number, _ in lines}
    return "".join(line for n, line in enumerate(kept, 1) if n not in gone)
