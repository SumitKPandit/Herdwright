"""The team engine (T483): a teammate is one file in the profile's `team/` folder, and the picking rule gives each step
to a free teammate whose roles include it. Pure functions: callers pass in the facts (the files, the sessions, the pins),
so nothing here reads the database or starts anything. docs/reference.md describes the file and the rule."""

import re
import unicodedata
from collections import namedtuple
from dataclasses import dataclass
from pathlib import Path

import hwemployee as emp
import hwface
import hwlib
import hwvoice

SENIORITIES = ("junior", "mid", "senior")
STATUSES = ("active", "paused", "leaving")  # leaving: finishes the step she is on, takes no new one
HEADER_KEYS = ("name", "colour", "seniority", "model", "effort", "roles", "skills", "status", "traits", "face")
SLUG = re.compile(r"[a-z][a-z0-9]{0,15}")  # the file's name, and the front of her session's handle (`maya-review-t9`)
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")
ALL_ROLES = "all"
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")  # what the colour picker sends; a hand-made file may hold any word (read_file does not check)
ARCHIVE = ".archive"  # team/.archive/<slug>/ holds a removed teammate's file and memory; no slug can start with a dot
PROPOSED_NAMES = (
    "Ada",
    "Grace",
    "Linus",
    "Margaret",
    "Alan",
    "Hedy",
    "Dennis",
    "Barbara",
)  # the add dialog proposes the first one nobody holds (T489, chosen by Herdwright)


@dataclass(frozen=True)
class Teammate:
    slug: str
    name: str
    roles: frozenset
    colour: str = ""
    seniority: str = "mid"
    model: str = ""
    effort: str = ""
    skills: tuple = ()
    status: str = "active"
    voice_card: str = ""
    traits: tuple = ()  # T505: ticked traits; the card below the header is made from them (hwvoice.py)
    face: object = None  # T505: an int, the number the app draws as her face, or None for the letter on her colour (`int | None` fails on python 3.9)


def team_folder(profile):
    return Path(profile) / "team"


def split_file(text):
    """({key: value} of the header, the voice card) of a teammate file; raises ValueError naming what is wrong."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("the file must start with a header between `---` lines")
    try:
        end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration:
        raise ValueError("the header never closes: it needs a second `---` line") from None
    header = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        if not colon or key.strip() not in HEADER_KEYS:
            raise ValueError(f"header line '{line.strip()}' is not `key: value` with a key of {', '.join(HEADER_KEYS)}")
        header[key.strip()] = value.strip()
    return header, "\n".join(lines[end + 1 :]).strip()


def read_file(path):
    """The Teammate in `path` (the slug is the file's name); raises ValueError naming the problem."""
    return teammate_from_text(path.read_text(), path.stem)


def slug_for(name):
    """The handle a teammate called `name` gets: its letters and digits, lower case, from the first letter, at most 16;
    "" when the name has no letter."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", plain).lstrip("0123456789")[:16]


def teammate_from_text(text, slug):
    """The Teammate that `text` (a file's content) makes of handle `slug`; raises ValueError naming the problem."""
    header, voice_card = split_file(text)
    if not SLUG.fullmatch(slug):
        raise ValueError(f"'{slug}' is not a valid handle: lowercase letters and digits, starting with a letter, at most 16")
    if not header.get("name"):
        raise ValueError("the header has no `name:`")
    words = [w.strip() for w in header.get("roles", "").split(",") if w.strip()]
    if not words:
        raise ValueError(f"the header has no `roles:` (one or more of {', '.join(emp.hat_names())}, or {ALL_ROLES})")
    roles = frozenset(emp.hat_names()) if words == [ALL_ROLES] else frozenset(words)
    if unknown := sorted(roles - set(emp.hat_names())):
        raise ValueError(f"unknown role {', '.join(unknown)}: the roles are {', '.join(emp.hat_names())}, or {ALL_ROLES}")
    seniority, status = header.get("seniority", "mid"), header.get("status", "active")
    if seniority not in SENIORITIES:
        raise ValueError(f"seniority {seniority} is not one of {', '.join(SENIORITIES)}")
    if status not in STATUSES:
        raise ValueError(f"status {status} is not one of {', '.join(STATUSES)}")
    skills = tuple(w.strip() for w in header.get("skills", "").split(",") if w.strip())
    if bad := [s for s in skills if not SKILL_NAME.fullmatch(s)]:
        raise ValueError(f"skill {bad[0]} is not a skill name")
    traits = tuple(hwvoice.check_traits(header["traits"])) if "traits" in header else ()
    face = hwface.check_face(header["face"]) if "face" in header else None
    return Teammate(
        slug=slug,
        name=header["name"],
        roles=roles,
        colour=header.get("colour", ""),
        seniority=seniority,
        model=header.get("model", ""),
        effort=header.get("effort", ""),
        skills=skills,
        status=status,
        voice_card=voice_card,
        traits=traits,
        face=face,
    )


def load_team(profile):
    """(the teammates of `profile`'s team folder by slug, [(file name, problem)] for each file that is not valid). Read
    afresh every time: a file edited by hand holds at once. No folder: an empty team, and nothing is created."""
    team, problems, names = [], [], {}
    for path in sorted(team_folder(profile).glob("*.md")):
        try:
            mate = read_file(path)
        except (ValueError, OSError) as e:
            problems.append((path.name, str(e)))
            continue
        if mate.name.lower() in names:
            problems.append((path.name, f"the name {mate.name} is also used by {names[mate.name.lower()]}"))
            continue
        names[mate.name.lower()] = path.name
        team.append(mate)
    return team, problems


def read_team(profile):
    return load_team(profile)[0]


def check_team(profile, runtime):
    """[(file name, problem)] of every file that cannot be used on `runtime`: what `load_team` refuses, and an effort the
    runtime does not take (OpenCode has no effort: its variant is set in config/opencode.json)."""
    team, problems = load_team(profile)
    problems += [(f"{mate.slug}.md", problem) for mate in team if (problem := effort_problem(mate.effort, runtime))]
    return sorted(problems)


def effort_problem(effort, runtime):
    """Why `effort` cannot be a teammate's on `runtime`, or None."""
    if effort and runtime == "opencode":
        return f"effort {effort}: OpenCode takes no effort here, set \"variant\" in config/opencode.json"
    if effort and effort not in hwlib.EFFORTS:
        return f"effort {effort} is not an effort of Claude Code: {', '.join(hwlib.EFFORTS)}"
    return None


# ---------------------------------------------------------------- the picking rule

Pick = namedtuple("Pick", "outcome teammate reason")  # outcome: pick (teammate is her slug), wait, refuse
ENDED_SESSION = ("closed", "failed")  # a session in any other state keeps its teammate busy (store.py: SESSION_STATES), unless parked
PARKED_SESSION = "parked"  # what a session waiting on the user or on Herdwright reports to the rule (hw/team.py: team_facts): she is free for other work
OWN_BUILD = {"review": "nobody reviews their own build", "qa": "nobody tests their own build"}  # the hats that never go to a task's builder
AUTHOR_CHECKED_HATS = tuple(OWN_BUILD)
NO_PIN = "-"


def pick_teammate(team, history, tid, hat, pins):
    """Who is given the `hat` step of task `tid`: a Pick of "pick" and her slug, "wait" (someone could take it, all are
    busy: it can wait) or "refuse" (nobody ever could: it cannot wait). `history`: every session of a teammate, as
    dicts of teammate, task_id, hat, status and updated_at; `pins`: the task's {hat: slug}. A teammate is free when
    none of her sessions is open (a parked one, waiting on the user or on Herdwright, is not); a builder of the task never takes its review or QA; a pin is kept unless the rule
    forbids it, and then nobody else is picked in her place. Among the free, the longest idle goes first, then the slug."""
    busy = {h["teammate"] for h in history if h["status"] not in (*ENDED_SESSION, PARKED_SESSION)}
    parked = {h["teammate"] for h in history if h["status"] == PARKED_SESSION}
    built = {h["teammate"] for h in history if h["task_id"] == tid and h["hat"] == "build"}
    if pinned := pins.get(hat):
        return pinned_pick(team, hat, tid, pinned, busy, built)
    able = [m for m in team if m.status == "active" and hat in m.roles]
    if not able:
        return Pick("refuse", None, f"no active teammate has the {hat} role")
    fit = [m for m in able if hat not in AUTHOR_CHECKED_HATS or m.slug not in built]
    if not fit:
        return Pick("refuse", None, f"every active teammate with the {hat} role built T{tid}: {OWN_BUILD[hat]}")
    if not (free := [m for m in fit if m.slug not in busy]):
        return Pick("wait", None, f"every teammate who could take {hat} of T{tid} is busy: {', '.join(m.name for m in fit)}")
    last = {}
    for h in history:
        last[h["teammate"]] = max(last.get(h["teammate"], ""), h["updated_at"])
    chosen = min(free, key=lambda m: (last.get(m.slug, ""), m.slug))
    why = f"has the {hat} role, free, longest idle" + ("" if chosen.slug in last else " (has not worked yet)")
    return Pick("pick", chosen.slug, why + (", her other step is parked" if chosen.slug in parked else ""))


def pinned_pick(team, hat, tid, slug, busy, built):
    """pick_teammate for a step the user gave to `slug`: the rule's refusals and her being busy, and nothing else."""
    mate = next((m for m in team if m.slug == slug), None)
    if mate is None:
        return Pick("refuse", None, f"no teammate {slug} (hw team list)")
    if mate.status != "active":
        return Pick("refuse", None, f"{mate.name} is {mate.status} and takes no new step")
    if hat not in mate.roles:
        return Pick("refuse", None, f"{mate.name} has no {hat} role")
    if hat in AUTHOR_CHECKED_HATS and slug in built:
        return Pick("refuse", None, f"{mate.name} built T{tid}: {OWN_BUILD[hat]}")
    if slug in busy:
        return Pick("wait", None, f"pinned to {mate.name}, who is busy")
    return Pick("pick", slug, f"pinned: {hat} of T{tid} was given to {mate.name}")


def current_pins(texts):
    """{hat: slug} from a task's `pin` events (`<hat>: <slug>`, oldest first): the latest of a hat wins, `-` removes it."""
    pins = {}
    for text in texts:
        hat, _, slug = text.partition(": ")
        if slug == NO_PIN:
            pins.pop(hat, None)
        else:
            pins[hat] = slug
    return pins


def is_team_task(sessions, team_mode):
    """Whether a task's next step is the team's: it keeps the mode it started in (its first session that Herdwright
    started has a teammate or not); a task with none yet takes the setting. `sessions`: the task's, oldest first."""
    own = [s for s in sessions if not s["external"]]
    return bool(own[0]["teammate"]) if own else team_mode


def rules_block(mate, memory="", chat=""):
    """What a session for `mate` is told about who she is, after the worker rules and the hat's charter: her voice card
    and, when she has one, her memory (memory_text) and what she is told of the team chat (hwchat.rules_text)."""
    return f"# You are {mate.name}\n\n{mate.voice_card}" + (f"\n\n## Your memory\n\n{memory}" if memory else "") + (f"\n\n{chat}" if chat else "")


# ---------------------------------------------------------------- her memory

TEAMMATE_MEMORY_WORDS = 1000  # how much of her memory a session starts with; below memory.py's MEMORY_TOPIC_WORDS (1,500)


def memory_file(profile, slug):
    return team_folder(profile) / slug / "learnings.md"


def memory_text(profile, slug, words=TEAMMATE_MEMORY_WORDS):
    """The newest lines of her memory that fit in `words` words, oldest first; "" when she has none. The file is never cut."""
    path = memory_file(profile, slug)
    lines, kept, used = (path.read_text().splitlines() if path.is_file() else []), [], 0
    for line in reversed([line for line in lines if line.strip()]):
        if used + len(line.split()) > words:
            break
        kept.append(line)
        used += len(line.split())
    return "\n".join(reversed(kept))


def remember(profile, slug, tid, sid, learnings, date):
    """Add what session S<sid> of T<tid> learned to her memory as one dated line, once. Nothing when she has no folder
    (a teammate who was removed, or a hand-made file with no memory folder): this never makes one."""
    path = memory_file(profile, slug)
    line = f"- {date} T{tid} S{sid}: {' '.join(learnings.split())}"
    if path.parent.is_dir() and line.split(" ", 2)[2] not in (path.read_text() if path.is_file() else ""):
        with path.open("a") as f:
            f.write(line + "\n")
