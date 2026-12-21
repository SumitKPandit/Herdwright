# The coordinator's short- and long-term memory of its conversations (T460): `hw memory`, the hooks' remember_*.


MEMORY_INDEX_LINES = 30  # topics the start index names, newest first: it is always loaded, inside CONTEXT_BUDGET_WORDS
MEMORY_INDEX_HEADING = "# Past conversations, newest first (kept by hooks; read one: `bin/hw memory show <topic>`; older ones: `bin/hw memory search <words>`)"


def short_memory_dir():
    """Short-term memory (T460): one file per coordinator session, its user messages and replies, kept by the
    turn-start and arm hooks; not committed, folded into long_memory_dir() at the next session's start."""
    return PROFILE_DIR / ".cache" / "memory"


def long_memory_dir():
    """Long-term memory (T460): one file per conversation topic plus index.md, committed with the profile."""
    return PROFILE_DIR / "memory"


def short_memory_file():
    session = me()["agent_session"]
    return short_memory_dir() / f"{session}.md" if session else None


def remember(who, text):
    """Append one side of a turn to this session's short-term file."""
    if (path := short_memory_file()) and text.strip():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(f"## {who}, {now()}\n{text.strip()}\n\n")


def remember_prompt(data):
    """`hook turn-start`: the user's message. A wake turn has no prompt (no UserPromptSubmit), so it marks nothing
    and its reply is not kept either."""
    if (path := short_memory_file()) and (data.get("prompt") or "").strip():
        remember("User", data["prompt"])
        path.with_suffix(".turn").touch()


def remember_reply(data):
    """`hook arm`: the reply of a turn the user started (remember_prompt marked it)."""
    if not (path := short_memory_file()) or not (mark := path.with_suffix(".turn")).exists():
        return
    mark.unlink()
    remember("Coordinator", last_reply(data.get("transcript_path")))


def last_reply(transcript_path):
    """The text of the last assistant entry of a Claude Code transcript ('' when there is none)."""
    reply = ""
    try:
        with open(transcript_path or "", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") == "assistant":
                    content = entry.get("message", {}).get("content") or []
                    text = "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
                    reply = text or reply
    except OSError:
        pass
    return reply


def previous_memories():
    """Short-term files of earlier sessions, waiting to be folded."""
    own = short_memory_file()
    return [p for p in sorted(short_memory_dir().glob("*.md")) if p != own]


def fold_in_background(path):
    """Fold one earlier session's short-term file without holding up the start (`memory fold`)."""
    log = (PROFILE_DIR / ".cache" / "memory-fold.log").open("a")
    subprocess.Popen(
        [sys.executable, str(HW_HOME / "bin" / "hw"), "memory", "fold", str(path)],
        stdout=log,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        env=os.environ | {"HW_PROFILE_DIR": str(PROFILE_DIR)},
    )


FOLD_PROMPT = """You fold the conversation below, between an engineering lead (User) and their assistant Herdwright
(Coordinator), into Herdwright's long-term memory. Follow the rules of the `learn` skill below for what is worth keeping.
Answer with one JSON object and nothing else:
{{"topics": [{{"slug": "kebab-case-name", "title": "one line", "text": "what was said and decided, with the user's own
words where they matter, enough to pick the conversation up later"}}],
 "lessons": ["a working rule the user stated, one line, with their words"],
 "knowledge": [{{"file": "path under knowledge/, e.g. repos/<repo>.md or people.md", "text": "a durable fact"}}]}}
A rule goes only in lessons, a fact only in knowledge, never also in a topic. Tasks and their progress are recorded
elsewhere: leave them out. Lists may be empty.

The learn skill:
{learn}

Topics already in memory (reuse a slug to add to that topic):
{index}

The conversation:
{conversation}"""


def fold_model(conversation):
    """The model's answer for one fold (FOLD_PROMPT)."""
    learn = (HW_HOME / ".claude" / "skills" / "learn" / "SKILL.md").read_text()
    index = long_memory_dir() / "index.md"
    return ask_model(FOLD_PROMPT.format(learn=learn, index=index.read_text() if index.exists() else "(none)", conversation=conversation))


def ask_model(prompt):
    """`claude -p` on `prompt`, run as a worker (HW_SESSION) in an empty folder so no coordinator start or memory
    hook runs in it; its answer."""
    with tempfile.TemporaryDirectory() as folder:
        run = subprocess.run(
            ["claude", "-p", "--output-format", "text"],
            input=prompt,
            capture_output=True,
            text=True,
            cwd=folder,
            env=os.environ | {"HW_SESSION": "memory-fold"},
            timeout=600,
        )
    if run.returncode:
        raise ValueError(f"claude -p exited {run.returncode}: {run.stderr.strip()[:300]}")
    return run.stdout


def fold_answer(raw):
    """The model's answer, checked before anything is written: slugs are plain names, knowledge files stay inside
    the profile's knowledge/ folder (core is never touched)."""
    answer = json.loads(re.sub(r"^```(json)?|```$", "", raw.strip(), flags=re.M))
    topics, lessons, knowledge = answer.get("topics", []), answer.get("lessons", []), answer.get("knowledge", [])
    for t in topics:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", t["slug"]):
            raise ValueError(f"topic name {t['slug']!r} is not kebab-case")
    root = (PROFILE_DIR / "knowledge").resolve()
    for k in knowledge:
        k["file"] = k["file"].removeprefix("knowledge/")  # the model often names the folder too (QA, 2026-12-17)
        if not (root / k["file"]).resolve().is_relative_to(root):
            raise ValueError(f"knowledge file {k['file']!r} is outside {root}")
    return topics, lessons, knowledge


def write_topics(topics, folder):
    """Add each topic's entry to its file in `folder`; the slugs written (the fold counts them as used and writes the index)."""
    folder.mkdir(parents=True, exist_ok=True)
    for t in topics:
        path = folder / f"{t['slug']}.md"
        new = not path.exists()
        with path.open("a") as f:
            f.write((f"# {t['title'].strip()}\n" if new else "") + f"\n## {now()[:10]}\n{t['text'].strip()}\n")
        consolidate(path)
    return [t["slug"] for t in topics]


MEMORY_FORGET_AFTER_FOLDS = 10  # a topic unused for this many folds (about as many sessions) leaves the start index (T481)


def use_record():
    """What memory has used and how many folds ago, in .cache (not committed); a lost record forgets nothing."""
    return hwuse.UseRecord(PROFILE_DIR / ".cache" / "memory-use.db")


def forgotten_topics():
    """Slugs of the topics unused for MEMORY_FORGET_AFTER_FOLDS folds: out of the start index, still searchable."""
    slugs = [p.stem for p in long_memory_dir().glob("*.md") if p.name != "index.md"]
    return use_record().forgotten(slugs, MEMORY_FORGET_AFTER_FOLDS)


def write_index():
    """Write the start index: the newest topics (by when they last changed) that were used within the last
    MEMORY_FORGET_AFTER_FOLDS folds, at most MEMORY_INDEX_LINES and only as many as the room left in the context
    budget allows (Q1376), none and no file when there is no room. Returns (older topics left out, forgotten topics
    left out); both are found with `memory search`."""
    index = long_memory_dir() / "index.md"
    unused = forgotten_topics()
    topics = sorted((p for p in long_memory_dir().glob("*.md") if p != index and p.stem not in unused), key=lambda p: -p.stat().st_mtime_ns)
    words, budget = context_words()
    room = budget - sum(n for name, n in words.items() if name != index.name) - len(MEMORY_INDEX_HEADING.split())
    lines = []
    for path in topics[:MEMORY_INDEX_LINES]:
        line = f"- {path.stem}: {path.read_text().splitlines()[0].lstrip('# ').strip()}"
        if (room := room - len(line.split())) < 0:
            break
        lines.append(line)
    if lines:
        index.write_text("\n".join([MEMORY_INDEX_HEADING, *lines]) + "\n")
    else:
        index.unlink(missing_ok=True)
    return len(topics) - len(lines), len(unused)


MEMORY_TOPIC_WORDS = 1500  # size cap of one topic file; past it its oldest entries are condensed (Q1375)


def condense_model(entries):
    return ask_model(
        "Condense these dated notes of one conversation topic between an engineering lead and their "
        "assistant into one short summary. Keep decisions, the user's own words where they matter, names "
        "and dates. Answer with the summary only.\n\n" + entries
    )


def consolidate(path):
    """Past MEMORY_TOPIC_WORDS, a topic keeps its newest entries (up to half the cap) and one dated summary of the
    rest; the originals stay in git history (Q1375)."""
    text = path.read_text()
    if len(text.split()) <= MEMORY_TOPIC_WORDS:
        return
    title, *entries = re.split(r"(?m)^(?=## )", text)
    kept, words = [], 0
    for entry in reversed(entries):
        if kept and words + len(entry.split()) > MEMORY_TOPIC_WORDS // 2:
            break
        kept.insert(0, entry)
        words += len(entry.split())
    old = entries[: len(entries) - len(kept)]
    if old:
        condense(path, title, old, kept)


def condense(path, title, old, kept):
    """Rewrite a topic file as its title, one dated summary of the entries `old`, then the entries `kept`."""
    up_to = re.match(r"## (?:Summary of entries up to )?(\S+)", old[-1]).group(1)
    summary = f"## Summary of entries up to {up_to}\n{condense_model(''.join(old)).strip()}\n\n"
    path.write_text(title + summary + "".join(kept))


def condense_forgotten_topics(folder, forgotten):
    """Each forgotten topic of `folder` is condensed into one summary, once (it is then a single summary, which is skipped).
    A failure does not undo the fold that found it: the topic is tried again at the next fold."""
    for slug in forgotten:
        path = folder / f"{slug}.md"
        title, *entries = re.split(r"(?m)^(?=## )", path.read_text())
        if entries and not (len(entries) == 1 and entries[0].startswith("## Summary of entries up to ")):
            try:
                condense(path, title, entries, [])
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                print(f"hw: memory: could not condense the forgotten topic {slug}: {e}; tried again at the next fold", file=sys.stderr)


def memory_index():
    """The search index of long-term memory (FTS5, in .cache: rebuilt from the topic files, which stay the record),
    brought up to date with the files first: a changed file is indexed again, a removed one dropped."""
    conn = sqlite3.connect(PROFILE_DIR / ".cache" / "memory-index.db")
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS topics USING fts5(slug UNINDEXED, title, text, tokenize='porter')")
    conn.execute("CREATE TABLE IF NOT EXISTS seen(slug TEXT PRIMARY KEY, mtime INTEGER)")
    seen = dict(conn.execute("SELECT slug, mtime FROM seen"))
    files = {p.stem: p for p in long_memory_dir().glob("*.md") if p.name != "index.md"}
    with conn:
        for slug in seen.keys() - files.keys():
            conn.execute("DELETE FROM topics WHERE slug = ?", (slug,))
            conn.execute("DELETE FROM seen WHERE slug = ?", (slug,))
        for slug, path in files.items():
            if seen.get(slug) != (mtime := path.stat().st_mtime_ns):
                text = path.read_text()
                conn.execute("DELETE FROM topics WHERE slug = ?", (slug,))
                conn.execute("INSERT INTO topics VALUES (?,?,?)", (slug, text.splitlines()[0].lstrip("# "), text))
                conn.execute("INSERT OR REPLACE INTO seen VALUES (?,?)", (slug, mtime))
    return conn


def memory_search(words):
    """The ten topics that best match `words` (bm25), one line each with a snippet."""
    query = " ".join('"' + w.replace('"', '""') + '"' for w in words)
    (PROFILE_DIR / ".cache").mkdir(parents=True, exist_ok=True)
    conn = memory_index()
    try:
        hits = conn.execute(
            "SELECT slug, title, snippet(topics, 2, '', '', '…', 12) FROM topics WHERE topics MATCH ? ORDER BY bm25(topics, 0, 5, 1) LIMIT 10", (query,)
        ).fetchall()
    finally:
        conn.close()
    for slug, title, snip in hits:
        print(f"{slug}: {title} — {' '.join(snip.split())}")
    use_record().mark_used([slug for slug, _, _ in hits])


def lessons_waiting_file():
    return PROFILE_DIR / "lessons-waiting.md"


def write_lessons(lessons):
    """Append lessons to lessons.md while they fit the context budget (the start index gives way first, it is written
    after); the rest wait in lessons-waiting.md, not always loaded, and every fold tries them again (Q1378)."""
    waiting = lessons_waiting_file()
    queue = (waiting.read_text().splitlines() if waiting.exists() else []) + [f"- {l.strip()}" for l in lessons]
    words, budget = context_words()
    room = budget - sum(n for name, n in words.items() if name != "index.md")
    fits = []
    for line in queue:
        if (room := room - len(line.split())) < 0:
            break
        fits.append(line)
    if fits:
        with (PROFILE_DIR / "lessons.md").open("a") as f:
            f.write("".join(f"{l}\n" for l in fits))
    if rest := queue[len(fits) :]:
        waiting.write_text("".join(f"{l}\n" for l in rest))
    else:
        waiting.unlink(missing_ok=True)


def write_knowledge(knowledge):
    for k in knowledge:
        path = PROFILE_DIR / "knowledge" / k["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(f"\n{k['text'].strip()}\n")


def memory_fold(path):
    """Fold one short-term file into long-term memory, lessons.md and knowledge/; delete it only after every write
    succeeded. It is renamed while it folds, so a second start does not fold it too; a failed fold puts it back."""
    folding = path.with_suffix(".folding")
    path.rename(folding)
    try:
        topics, lessons, knowledge = fold_answer(fold_model(folding.read_text()))
        write_lessons(lessons)
        written = write_topics(topics, long_memory_dir())
        write_knowledge(knowledge)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        folding.rename(path)
        die(f"memory fold {path.name}: {e}; the short-term file is kept for the next start")
    use = use_record()  # only after every write succeeded: a failed fold is folded again and must not count twice
    use.count_fold()
    use.mark_used(written)
    folding.unlink()
    condense_forgotten_topics(long_memory_dir(), forgotten_topics())
    write_index()


TEAM_FOLD_PROMPT = """You fold the lines below into the long-term memory of a teammate on an engineering team. Each
line is what she learned at the end of one step of a task. Keep what a later step of hers could use again (how the repos
work, what the user prefers, mistakes to avoid), grouped into topics of one subject each. Leave out what only matters to
the one task it came from. Answer with one JSON object and nothing else:
{{"topics": [{{"slug": "kebab-case-name", "title": "one line", "text": "what to remember, in your own plain words, with the
names, commands and dates that matter"}}]}}
The list may be empty.

Topics already in her memory (reuse a slug to add to that topic):
{index}

The lines:
{lines}"""
TEAM_FOLD_STALE_SECONDS = 900  # a set-aside file this old belongs to a fold that died (ask_model gives up after 600 s)


def team_fold_model(lines, index):
    """The model's answer for one fold of a teammate's lines (TEAM_FOLD_PROMPT)."""
    return ask_model(TEAM_FOLD_PROMPT.format(lines=lines, index=index))


def team_fold_in_background(slug):
    """Fold one teammate's waiting lines without holding up the start of her step (`team fold`)."""
    (PROFILE_DIR / ".cache").mkdir(exist_ok=True)
    log = (PROFILE_DIR / ".cache" / "memory-fold.log").open("a")
    subprocess.Popen(
        [sys.executable, str(HW_HOME / "bin" / "hw"), "team", "fold", slug],
        stdout=log,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        env=os.environ | {"HW_PROFILE_DIR": str(PROFILE_DIR)},
    )


def put_back(path, folding):
    """Her set-aside lines go back in front of the ones that arrived meanwhile; nothing when her folder is gone (she was removed)."""
    if path.parent.is_dir():
        path.write_text(folding.read_text() + (path.read_text() if path.exists() else ""))
        folding.unlink()


def team_fold(slug):
    """Fold teammate `slug`'s waiting lines into her topic files (`team fold`); delete them only after every write
    succeeded. Her file is set aside while the model works, so a line that arrives meanwhile is kept and a second fold
    does not take it; a failed fold puts the lines back. Never makes her folder: a removed teammate's fold changes nothing."""
    mate = roster_write(lambda: hwroster.usable(PROFILE_DIR, slug))
    path = hwteam.memory_file(PROFILE_DIR, slug)
    folding = path.with_suffix(".folding")
    if folding.exists():
        if time.time() - folding.stat().st_mtime < TEAM_FOLD_STALE_SECONDS:
            die(f"team fold {slug}: a fold of {mate.name}'s memory is already under way")
        put_back(path, folding)  # the fold that set it aside died
    lines = hwteammemory.waiting_lines(PROFILE_DIR, slug)
    if not lines:
        return print(f"{mate.name} has nothing waiting to fold.")
    path.rename(folding)
    os.utime(folding)  # when this fold began, not when her last line was written
    try:
        index = "\n".join(f"- {p.stem}: {hwteammemory.split_topic(p)[0]}" for p in hwteammemory.topic_files(PROFILE_DIR, slug)) or "(none)"
        topics = fold_answer(team_fold_model(folding.read_text(), index))[0]
        if not path.parent.is_dir():
            raise OSError(f"{mate.name} was removed while it ran")
        written = write_topics(topics, hwteammemory.topics_folder(PROFILE_DIR, slug))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        put_back(path, folding)
        die(f"team fold {slug}: {e}; her lines are kept for the next fold")
    use = hwteammemory.use_record(PROFILE_DIR, slug)  # only after every write succeeded: a failed fold is folded again and must not count twice
    use.idle_of([p.stem for p in hwteammemory.topic_files(PROFILE_DIR, slug)])  # a topic seen now counts its idle folds from this one
    use.count_fold()
    use.mark_used(written)
    folding.unlink()
    condense_forgotten_topics(hwteammemory.topics_folder(PROFILE_DIR, slug), hwteammemory.forgotten(PROFILE_DIR, slug))
    print(f"Folded {len(lines)} line{'s' * (len(lines) != 1)} of {mate.name}'s memory into {len(written)} topic{'s' * (len(written) != 1)}.")


def cmd_memory(args):
    """memory fold <file> | memory show <topic> | memory search <words> — the coordinator's long-term memory (T460)."""
    if args[:1] == ["search"] and len(args) > 1:
        return memory_search(args[1:])
    if args[:1] == ["fold"] and len(args) == 2:
        return memory_fold(Path(args[1]))
    if args[:1] == ["show"] and len(args) == 2 and re.fullmatch(r"[a-z0-9-]+", args[1]):
        path = long_memory_dir() / f"{args[1]}.md"
        if not path.exists():
            die(f"no topic {args[1]!r} in {long_memory_dir()} (its index.md names them)")
        print(path.read_text(), end="")
        use_record().mark_used([args[1]])
        return
    die("memory fold <file> | memory show <topic> | memory search <words>")
