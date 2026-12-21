"""A teammate's long-term memory (T506): topic files under `team/<slug>/memory/` that a fold writes from her waiting lines
(`team/<slug>/learnings.md`, hwteam.remember), the record of which topics were used, and the working memory a session
starts with. Plain code, no model: the fold itself (the model call) is in bin/lib/hw/memory.py. docs/reference.md describes it."""

import re
from pathlib import Path

import hwteam
import hwuse

FOLD_AFTER_LINES = 5  # waiting lines that make the next step started for her fold them
FORGET_AFTER_FOLDS = 5  # a topic no working memory and no fold used for this many folds is forgotten: condensed once, file kept
WORD = re.compile(r"[a-z0-9]{4,}")  # shorter words ("the", "fix") say nothing about a topic


def topics_folder(profile, slug):
    return hwteam.team_folder(profile) / slug / "memory"


def topic_files(profile, slug):
    return sorted(topics_folder(profile, slug).glob("*.md"))


def waiting_lines(profile, slug):
    path = hwteam.memory_file(profile, slug)
    return [line for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []


def use_path(profile, slug):
    """Her use record, in .cache (not committed, not archived with her): a lost record forgets nothing."""
    return Path(profile) / ".cache" / "team-memory" / f"{slug}.db"


def use_record(profile, slug):
    return hwuse.UseRecord(use_path(profile, slug))


def forgotten(profile, slug):
    """The slugs of her topics unused for FORGET_AFTER_FOLDS folds."""
    topics = [p.stem for p in topic_files(profile, slug)]
    return use_record(profile, slug).forgotten(topics, FORGET_AFTER_FOLDS) if topics else set()


def split_topic(path):
    """(title, [(label, text)]): a topic file's title and its entries, oldest first, each text on one line."""
    title, *entries = re.split(r"(?m)^(?=## )", path.read_text())
    parsed = []
    for entry in entries:
        label, _, text = entry.partition("\n")
        parsed.append((label.removeprefix("## ").strip(), " ".join(text.split())))
    return title.lstrip("# ").strip(), parsed


def words_of(text):
    return set(WORD.findall(text.lower()))


def matching_topics(profile, slug, task):
    """(slug, title, entries) of each topic that shares a word with `task`, the best match first. Shortcut: word overlap
    over files read each time, upgrade to FTS5 (memory.py: memory_index) past ~200 topics."""
    task_words, found = words_of(task), []
    for path in topic_files(profile, slug):
        title, entries = split_topic(path)
        shared = len(task_words & words_of(" ".join([title, *(f"{label} {text}" for label, text in entries)])))
        if shared:
            found.append((-shared, path.stem, title, entries))
    return [(name, title, entries) for _, name, title, entries in sorted(found, key=lambda f: f[:2])]


def topic_block(title, entries, room):
    """(block, words) of a topic: its title, then its newest entries that fit in `room` words, whole, oldest first;
    None when not even one fits."""
    heading, kept, used = f"### {title}", [], len(f"### {title}".split())
    for label, text in reversed(entries):
        line = f"- {label}: {text}"
        if used + len(line.split()) > room:
            break
        kept.insert(0, line)
        used += len(line.split())
    return ("\n".join([heading, *kept]), used) if kept else None


def working_memory(profile, slug, *task, words=hwteam.TEAMMATE_MEMORY_WORDS):
    """What a session for her starts with, in at most `words` words and never cutting an entry: her waiting lines (the
    newest that fit), then the topics that share words with the task (`task`: its title and description), best match
    first. A topic read into it counts as used."""
    lines = hwteam.memory_text(profile, slug, words)
    room, blocks, used = words - len(lines.split()), [], []
    for name, title, entries in matching_topics(profile, slug, " ".join(task)):
        if block := topic_block(title, entries, room):
            blocks.append(block[0])
            used.append(name)
            room -= block[1]
    if used:
        use_record(profile, slug).mark_used(used)
    return "\n\n".join(part for part in [lines, *blocks] if part)
