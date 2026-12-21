"""The team chat's messages (T501): one task post per team task, by the coordinator, and every other message of the task
a reply to it. Pure functions over a database connection, like hwteam.py. A message is never changed or deleted: the
table's triggers (store.py: SCHEMA) refuse it, and it keeps the speaker's name and colour as they were when it was said."""

import sys
from datetime import datetime

import hwlib
import hwface
import hwteam

COORDINATOR = "coordinator"  # the speaker of the coordinator's messages; its shown name is the assistant's (hwlib.assistant_name)
MESSAGE = "id, reply_to, speaker, name, colour, text, at"
LINE_LIMIT = 200  # characters in a teammate's line: one short line (a stand-in until Design says, plan D3)

# The coordinator's own words, in one place so a voice card can replace them later (plan, Zed's voice, P3): until then fixed sentences.
WORDS = {
    "task": "T{task} · {title}",
    "merged": "Merged {branch} into {into}.",
    "handover": "{session}'s build is handed over to a fresh one.",
    "approved": "The plan is approved. The build can start.",
    "relayed": "Passed the user's answer on to {session}.",
}

MOMENTS = ("when you start", "when you finish", "when you are blocked", "when you find a problem")
VOICE_LIMIT = "Your voice is for these chat lines and for summaries only: never for code, plans or findings."


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def is_team_task(conn, task_id):
    """Only a team task has a chat: a task keeps the mode it began in (hwteam.is_team_task)."""
    sessions = conn.execute("SELECT teammate, external FROM sessions WHERE task_id=? ORDER BY id", (task_id,)).fetchall()
    return hwteam.is_team_task(sessions, hwlib.team_mode_on())


def shown_as(speaker):
    """(name, colour) the speaker has now; a teammate whose file cannot be read is shown by the slug, with no colour."""
    if speaker == COORDINATOR:
        return hwlib.assistant_name(), None
    mate = next((m for m in hwteam.read_team(hwlib.PROFILE_DIR) if m.slug == speaker), None)
    return (mate.name, mate.colour or None) if mate else (speaker, None)


def post_task(conn, task_id):
    """The id of the task's post, made now by the coordinator if it has none (a task that began before the chat did); None
    when the task is not a team task. The unique index keeps one post when two writers race."""
    if not is_team_task(conn, task_id):
        return None
    task = conn.execute("SELECT title FROM tasks WHERE id=?", (task_id,)).fetchone()
    if task is None:
        return None
    name, colour = shown_as(COORDINATOR)
    conn.execute(
        "INSERT OR IGNORE INTO team_chat_messages(task_id, reply_to, speaker, name, colour, text, at) VALUES (?, NULL, ?, ?, ?, ?, ?)",
        (task_id, COORDINATOR, name, colour, WORDS["task"].format(task=task_id, title=task["title"]), now()),
    )
    conn.commit()
    return conn.execute("SELECT id FROM team_chat_messages WHERE task_id=? AND reply_to IS NULL", (task_id,)).fetchone()["id"]


def post(conn, task_id, speaker, text):
    """Add `text` as a reply under the task's post, said by `speaker` (a teammate's slug, or COORDINATOR); its id, or None
    when the task is not a team task."""
    post_id = post_task(conn, task_id)
    if post_id is None:
        return None
    name, colour = shown_as(speaker)
    cur = conn.execute(
        "INSERT INTO team_chat_messages(task_id, reply_to, speaker, name, colour, text, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (task_id, post_id, speaker, name, colour, text, now()),
    )
    conn.commit()
    return cur.lastrowid


def thread(conn, task_id):
    """The task's post, then its replies, in the order they were posted (by id: the minute is too coarse)."""
    rows = conn.execute(f"SELECT {MESSAGE} FROM team_chat_messages WHERE task_id=? ORDER BY id", (task_id,))
    return [dict(r) for r in rows]


def with_faces(messages):
    """`messages` each with the `face` and `face_file` its speaker has now (T505): a message keeps the name and colour it was
    said with, but a teammate who has a face is drawn with it everywhere, so the face is read when the chat is shown (`thread_text`,
    read at every spawn, needs none)."""
    team = {m.slug: m for m in hwteam.read_team(hwlib.PROFILE_DIR)}
    return [m | hwface.faces_of(hwlib.PROFILE_DIR, team.get(m["speaker"])) for m in messages]


def channel(conn):
    """Each task's post with its reply count and the time of its last reply (None for none), oldest post first."""
    rows = conn.execute(
        "SELECT p.task_id, p.id, p.speaker, p.name, p.colour, p.text, p.at, COUNT(r.id) AS replies, MAX(r.at) AS last_reply "
        "FROM team_chat_messages p LEFT JOIN team_chat_messages r ON r.reply_to = p.id WHERE p.reply_to IS NULL GROUP BY p.id ORDER BY p.id"
    )
    posts = [{"task": f"T{r['task_id']}", **{k: r[k] for k in r.keys() if k != "task_id"}} for r in rows]
    return posts


def announce(conn, task_id, key, **fields):
    """The coordinator says one of WORDS on the task. A failure is said on stderr and never raised: a chat line must not
    stop a merge, a hand-over, an approval or a relay."""
    try:
        return post(conn, task_id, COORDINATOR, WORDS[key].format(**fields))
    except Exception as e:  # noqa: BLE001 - whatever the chat does, the event it is told about has happened
        print(f"hw: the team chat line for T{task_id} was not posted: {e}", file=sys.stderr)


def announce_task(conn, task_id):
    """The coordinator posts the task's post, guarded like `announce`."""
    try:
        return post_task(conn, task_id)
    except Exception as e:  # noqa: BLE001
        print(f"hw: the team chat post for T{task_id} was not made: {e}", file=sys.stderr)


def thread_text(conn, task_id, words=None):
    """The task's thread as lines `Name: text`, the newest within `words` words (default: what her memory gets,
    hwteam.TEAMMATE_MEMORY_WORDS, read here and not at import: hwteam imports this module's importer), oldest first."""
    words = hwteam.TEAMMATE_MEMORY_WORDS if words is None else words
    lines, used = [], 0
    for m in reversed(thread(conn, task_id)):
        line = f"{m['name']}: {m['text']}"
        used += len(line.split())
        if used > words:
            break
        lines.append(line)
    return "\n".join(reversed(lines))


def rules_text(assistant, messages=""):
    """What a teammate's rules say of the team chat, after her voice card: when to speak and how, whom she waits for, where
    her voice stops and, when there is one, her task's thread."""
    return (
        "## The team chat\n\n"
        "Every task has a thread the whole team reads. Say one short line in it, in your own voice, with "
        f'`hw-employee say "<line>"` (one line, at most {LINE_LIMIT} characters), {", ".join(MOMENTS)}. '
        "Your report in the HW: block is separate and stays as it is. "
        f"When you wait for an answer, say you are waiting for {assistant}, who passes your question on; never address the user. "
        f"{VOICE_LIMIT} `hw-employee chat` prints the thread again.\n\n"
        "### This task's thread\n\n" + (messages or "Nothing has been said yet.")
    )
