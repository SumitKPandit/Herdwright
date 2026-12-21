"""The team chat's messages (T501): one task post per team task, by the coordinator, and every other message of the task
a reply to it. Pure functions over a database connection, like hwteam.py. A message is never changed or deleted: the
table's triggers (store.py: SCHEMA) refuse it, and it keeps the speaker's name and colour as they were when it was said."""

from datetime import datetime

import hwlib
import hwteam

COORDINATOR = "coordinator"  # the speaker of the coordinator's messages; its shown name is the assistant's (hwlib.assistant_name)
MESSAGE = "id, reply_to, speaker, name, colour, text, at"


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
        (task_id, COORDINATOR, name, colour, f"T{task_id} · {task['title']}", now()),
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


def channel(conn):
    """Each task's post with its reply count and the time of its last reply (None for none), oldest post first."""
    rows = conn.execute(
        "SELECT p.task_id, p.id, p.speaker, p.name, p.colour, p.text, p.at, COUNT(r.id) AS replies, MAX(r.at) AS last_reply "
        "FROM team_chat_messages p LEFT JOIN team_chat_messages r ON r.reply_to = p.id WHERE p.reply_to IS NULL GROUP BY p.id ORDER BY p.id"
    )
    return [{"task": f"T{r['task_id']}", **{k: r[k] for k in r.keys() if k != "task_id"}} for r in rows]
