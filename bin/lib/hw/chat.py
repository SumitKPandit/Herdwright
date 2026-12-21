# bin/hw part: chat. It runs inside bin/hw's own namespace (see PARTS there), not as a module of its own.
CHAT_USAGE = 'usage: hw chat show T<id> [--json] | say T<id> "<text>"'


def cmd_chat(args):
    """chat show T<id> [--json] — what was said on the task, the coordinator's task post first and then every reply, oldest
    first; --json prints the messages as a list for a program.
    chat say T<id> "<text>" — the coordinator says something on the task (needs the lock). Says nothing, and succeeds, when the
    task is not a team task: a task has a chat only when it began in team mode."""
    if args[:1] == ["show"] and len(args) in (2, 3) and args[2:] in ([], ["--json"]):
        return chat_show(task_number(args[1]), as_json=bool(args[2:]))
    if args[:1] == ["say"] and len(args) == 3:
        return chat_say(task_number(args[1]), args[2])
    die(CHAT_USAGE)


def chat_show(tid, as_json):
    conn = db()
    messages = hwchat.with_faces(hwchat.thread(conn, tid))
    if as_json:
        return print(json.dumps(messages, indent=2))
    if not messages:
        print(f"T{tid} has no chat.")
    for m in messages:
        print(f"{m['at']}  {m['name']}: {m['text']}")


def chat_say(tid, text):
    require_lock()
    if not text.strip():
        die("chat say: nothing to say")
    conn = db()
    get_task(conn, tid)
    hwchat.post(conn, tid, hwchat.COORDINATOR, text)
