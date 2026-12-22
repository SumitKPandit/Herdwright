"""What the adapters' transcript readers count with: only names of tools, token counts, timestamps and the first
word(s) of a shell command, never message text (bin/hw-history)."""

import os
import re
from collections import Counter
from datetime import datetime

import hwlib


class Unreadable(Exception):
    """A transcript that cannot be indexed; its message is the reason recorded in the index."""


MISSING = "missing"
SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\n|\|)\s*")
PLAIN_WORD = re.compile(r"[A-Za-z0-9._/+~-]{1,120}")
PROGRAM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,39}")
SUBCOMMAND = re.compile(r"[a-z][a-z-]{0,19}[0-9]{0,2}")
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
# programs whose next word is data (a path, a pattern, a variable, text), never a subcommand: the program alone is kept
NO_SUBCOMMAND = frozenset(
    """
    awk basename cat cd chmod chown cp curl cut diff dirname du echo env exec export file find for grep head if jq less
    ln ls mkdir mv mysql open printf psql read realpath rm rmdir scp sed sleep sort source ssh stat tail tee test time
    timeout touch tr true false type uniq unset until wc wget which while xargs""".split()
)


def command_head(command):
    """`git status`, `npm run`, `pytest` from a shell command; None when its program word is not a plain name."""
    for segment in SEGMENT_SPLIT.split(command or ""):
        words = segment.split()
        while words and ASSIGNMENT.match(words[0]):
            words.pop(0)
        if not words or words[0] == "cd":
            continue
        first = words[0]
        if not PLAIN_WORD.fullmatch(first):
            return None
        program = first.rstrip("/").rsplit("/", 1)[-1]
        if not PROGRAM.fullmatch(program) or hwlib.find_secret(program):
            return None
        if program in NO_SUBCOMMAND:
            return program
        if len(words) > 1 and SUBCOMMAND.fullmatch(words[1]) and not hwlib.find_secret(words[1]):
            return f"{program} {words[1]}"
        return program
    return None


def empty_counts():
    return {
        "calls": Counter(),
        "commands": Counter(),
        "messages": {},
        "models": Counter(),
        "start": None,
        "end": None,
        "context": None,
        "named": None,
        "prompted": False,
    }


def last_context(counts):
    """The context of the last call in counts (input + cache read + cache write), or None without a call."""
    last = next(reversed(counts["messages"].values()), None)
    return last and last["input"] + last["cache_read"] + last["cache_write"]


def local_day(ts):
    """The local date (YYYY-MM-DD) of a transcript's ISO timestamp, or None."""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d")  # "Z": Python 3.11
    except (AttributeError, TypeError, ValueError):
        return None


def number(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def count_command(counts, tool_input):
    """Count the head of a shell tool's command; anything else in its input is never looked at."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    head = command_head(command) if isinstance(command, str) else None
    if head:
        counts["commands"][head] += 1


def fingerprint(paths):
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append([str(p), st.st_size, st.st_mtime_ns])
        except OSError:
            out.append([str(p), None, None])
    return out


def brief_names_session(session_number, task_number):
    """The words a spawned session's first prompt names it with (bin/lib/hw/spawn.py writes them, each adapter that reads prompts looks for them)."""
    return f"for session S{session_number} / task T{task_number}"


NAMES_SESSION = re.compile(r"for session S(\d+) / task T\d+")


def named_in(text):
    """The session number a prompt names in the words of brief_names_session, or None."""
    found = NAMES_SESSION.search(text)
    return int(found.group(1)) if found else None


FILE_READERS = frozenset({"cat", "head", "tail", "sed"})  # shell programs whose last plain word is the file they read


def shell_read_paths(command):
    """The file each shell read (cat, head, tail, sed) in command reads: its path word, or None when that word is not
    plain (a variable, a quote). A reader with no file (it reads a pipe) is no read, nor is `sed -i` (it writes).
    shortcut: paths compare as written, so a relative and an absolute path to one file are two files; resolve them
    against the session's working folder if that undercount matters."""
    for segment in SEGMENT_SPLIT.split(command):
        words = segment.split()
        while words and ASSIGNMENT.match(words[0]):
            words.pop(0)
        program = words[0].rsplit("/", 1)[-1] if words else None
        if program not in FILE_READERS or (program == "sed" and any(w.startswith(("-i", "--in-place")) for w in words)):
            continue
        args = read_arguments(program, words[1:])
        if args and not args[-1].isdigit():  # a bare number is a line count (`head -n 20`): it reads a pipe
            yield args[-1] if PLAIN_WORD.fullmatch(args[-1]) else None


def read_arguments(program, words):
    """A reader's words without its flags, redirections (`2>&1`, `>out`, and the target after a bare `>`) and sed's
    script."""
    args, after_output_redirect = [], False
    for w in words:
        if not (after_output_redirect or w.startswith("-") or "<" in w or ">" in w):
            args.append(w)
        after_output_redirect = w.endswith(">")
    return args[1:] if program == "sed" else args
