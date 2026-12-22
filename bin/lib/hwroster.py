"""The roster's writes (T489): hire, amend, let go, rehire and propose. A teammate is one file in the profile's `team/` folder
(`hwteam.py` reads it); here it is written. Every write is a whole file or nothing: the new text is checked by the reader,
written beside the file and renamed onto it, and a failed move puts back what it moved. Pure: callers pass the facts
(the runtime, who has an open session), so nothing here reads the database. docs/reference.md describes the commands."""

import colorsys
import os
import shutil

import hwface
import hwteam
import hwvoice
from hwteam import ARCHIVE, COLOUR, HEADER_KEYS, team_folder

GOLDEN_ANGLE = 137.508  # degrees of hue between one proposed colour and the next


class RosterError(Exception):
    """A write that cannot be made: the message is one plain sentence, and nothing was changed."""


def teammate_file(profile, slug):
    return team_folder(profile) / f"{slug}.md"


def archive_folder(profile, slug):
    return team_folder(profile) / ARCHIVE / slug


# ---------------------------------------------------------------- reading what the writes check against


def former_teammates(profile):
    """The Teammates in the archive (removed, and a re-hire brings them back), by slug; a file that cannot be read is skipped."""
    mates = []
    for path in sorted((team_folder(profile) / ARCHIVE).glob("*/*.md")):
        if path.stem != path.parent.name:
            continue
        try:
            mates.append(hwteam.read_file(path))
        except (ValueError, OSError):
            continue
    return mates


def rehire_hint(mate):
    return f"{mate.name} was removed: `bin/hw team rehire {mate.slug}` brings them back with their memory"


# ---------------------------------------------------------------- proposing a name and a colour


def propose(profile, shown=()):
    """{"name", "slug", "colour", "traits", "face"} to start the add dialog with: the first name of the built-in list that no teammate (any
    letter case), no former teammate and none of the slugs `shown` has; the name and slug are None when none is left. The
    colour is a `#rrggbb` no teammate holds (a colour word counts as none). The traits are the two the fewest hold and the face
    starts a block of faces none of the team's is in (T505). Writes nothing."""
    team, _ = hwteam.load_team(profile)
    known = [*team, *former_teammates(profile)]
    names, slugs = {m.name.lower() for m in known}, {m.slug for m in known} | set(shown)
    name = next((n for n in hwteam.PROPOSED_NAMES if hwteam.slug_for(n) not in slugs and n.lower() not in names), None)
    held = {m.colour.lower() for m in team}
    step = len(team)
    while (colour := hue_colour(step)) in held:
        step += 1
    return {
        "name": name,
        "slug": hwteam.slug_for(name) if name else None,
        "colour": colour,
        "traits": hwvoice.propose_traits(team),
        "face": hwface.propose_face(team),
    }


def hue_colour(step):
    """The colour `step` turns of the golden angle round the hue circle, as `#rrggbb`: far from the one before it."""
    red, green, blue = colorsys.hls_to_rgb((step * GOLDEN_ANGLE % 360) / 360, 0.5, 0.6)
    return "#{:02x}{:02x}{:02x}".format(round(red * 255), round(green * 255), round(blue * 255))


# ---------------------------------------------------------------- the checks every write shares


def check_name(profile, name, slug=None, adding=False):
    """The name as written, or a RosterError: it has a letter, is one line, and no teammate has it (a hire: nor a former
    teammate, whose re-hire is the way back). `slug`: the teammate being renamed, who may keep their own name."""
    name = name.strip()
    if not hwteam.slug_for(name) or "\n" in name:
        raise RosterError("the name needs a letter, on one line")
    team, _ = hwteam.load_team(profile)
    for mate in team:
        if mate.slug != slug and (mate.name.lower() == name.lower() or mate.slug == hwteam.slug_for(name)):
            raise RosterError(f"{mate.name} is already on the team")
    for mate in former_teammates(profile) if adding else []:
        if mate.name.lower() == name.lower() or mate.slug == hwteam.slug_for(name):
            raise RosterError(rehire_hint(mate))
    return name


def check_colour(colour):
    if not COLOUR.fullmatch(colour):
        raise RosterError(f"the colour is written #rrggbb, not '{colour}'")
    return colour.lower()


def checked(check, value, *more):
    """`check(value)` with its ValueError as a RosterError (hwvoice and hwface cannot import this module's error)."""
    try:
        return check(value, *more)
    except ValueError as e:
        raise RosterError(str(e)) from None


def read_picture(path):
    """The bytes of the picture file `path` if `hwface.check_picture` takes it, else a RosterError."""
    try:
        if os.stat(path).st_size > hwface.MAX_BYTES:
            raise RosterError(f"{os.path.basename(path)} is over {hwface.MAX_BYTES // 1024} KB")
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise RosterError(f"could not read {path}: {e.strerror or e}") from None
    return checked(hwface.check_picture, data, os.path.basename(path))


def check_text(text, slug, runtime):
    """The Teammate `text` makes, or a RosterError with the reader's own sentence (and the effort rule `team check` uses)."""
    try:
        mate = hwteam.teammate_from_text(text, slug)
    except ValueError as e:
        raise RosterError(str(e)) from None
    if problem := hwteam.effort_problem(mate.effort, runtime):
        raise RosterError(problem)
    return mate


def list_text(words):
    """The header value for a comma list of words (`--roles build,review`, `--skills plan-change,hallmark`), each once."""
    return ", ".join(dict.fromkeys(w.strip() for w in words.split(",") if w.strip()))


def check_one_line(values):
    """A RosterError for a value with a line break (of any kind the reader splits on): it would write a header line of its own."""
    for value in values:
        if value and "".join(str(value).splitlines()) != str(value):
            raise RosterError("a value is written on one line")


def header_text(fields):
    """A new teammate file: the header in the reader's key order, a key with no value left out, and no voice card."""
    check_one_line(fields.values())
    return "---\n" + "".join(f"{key}: {fields[key]}\n" for key in HEADER_KEYS if fields.get(key)) + "---\n"


def with_card_text(card):
    return card + "\n" if card else ""


def replace_card(text, card):
    """`text` with the voice card below its header replaced by `card` (none: removed); the header's bytes stay."""
    lines = text.splitlines(keepends=True)
    end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    return "".join(lines[: end + 1]) + with_card_text(card)


def rewrite_header(text, changes):
    """`text` with the header lines of `changes` ({key: value, or None to remove the key}) replaced, removed or added
    before the closing `---`: every other byte stays, so an edit touches only what it names."""
    check_one_line(changes.values())
    lines = text.splitlines(keepends=True)
    end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    for key, value in changes.items():
        at = next((i for i, line in enumerate(lines[:end]) if line.partition(":")[0].strip() == key), None)
        new = [] if value is None else [f"{key}: {value}\n"]
        if at is None:
            lines[end:end] = new
            end += len(new)
        else:
            lines[at : at + 1] = new
            end += len(new) - 1
    return "".join(lines)


# ---------------------------------------------------------------- doing the writes whole or not at all


def write_whole(path, text):
    """Write `text` (bytes for a picture) as `path` by a file beside it and a rename: the file is the old one or the new one, never half."""
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_bytes(text) if isinstance(text, bytes) else tmp.write_text(text)
        os.replace(tmp, path)
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise RosterError(f"could not write {path.name}: {e.strerror or e}") from None


class Moves:
    """Moves done so far, so that a failed one puts back the ones before it."""

    def __init__(self):
        self.done = []

    def __call__(self, src, dst):
        try:
            os.replace(src, dst)
        except OSError as e:
            self.undo()
            raise RosterError(f"could not move {src.name} to {dst.parent.name}/: {e.strerror or e}") from None
        self.done.append((src, dst))

    def undo(self):
        for src, dst in reversed(self.done):
            try:
                os.replace(dst, src)
            except OSError:
                pass
        self.done.clear()


# ---------------------------------------------------------------- the first turn-on of team mode


STARTER_SIZE = 3


def has_teammate_files(profile):
    """True when the system holds a profile of any teammate: a `team/*.md` (valid or not, any status) or an entry in
    `team/.archive/` (removed teammates are kept for a re-hire). A memory folder with no file beside it is no profile."""
    home = team_folder(profile)
    return any(home.glob("*.md")) or (home / ARCHIVE).is_dir() and any((home / ARCHIVE).iterdir())


def start_team(profile, runtime):
    """The first turn-on of team mode (T507): when no teammate file exists, hire three Mid all-rounders with the names and
    colours `propose` gives, all or none. Returns their Teammates; an empty list when it is not a first turn-on."""
    if has_teammate_files(profile):
        return []
    made_team = not team_folder(profile).exists()
    mates = []
    try:
        for _ in range(STARTER_SIZE):
            proposal = propose(profile)
            mates.append(hire(profile, runtime, proposal["name"], proposal["colour"], "mid", "all"))
    except RosterError:
        for mate in mates:
            teammate_file(profile, mate.slug).unlink(missing_ok=True)
            shutil.rmtree(team_folder(profile) / mate.slug, ignore_errors=True)
        if made_team:
            shutil.rmtree(team_folder(profile), ignore_errors=True)
        raise
    return mates


# ---------------------------------------------------------------- the five writes


def hire(profile, runtime, name, colour, seniority, roles, model="", effort="", traits=None, face=None, picture=None):
    """Write a new teammate: `team/<slug>.md` and the folder for their memory; the slug comes from the name. The voice card
    is made from `traits` (ids as written, `direct, concise`) and is empty without; `face` is the number as written and
    `picture` the bytes of her own picture (read_picture). A model or effort is written only when given (a teammate
    without follows their level). Returns the Teammate."""
    name = check_name(profile, name, adding=True)
    slug = hwteam.slug_for(name)
    fields = {"name": name, "colour": check_colour(colour), "seniority": seniority, "roles": list_text(roles), "status": "active"}
    fields |= {"model": model, "effort": effort}
    ids = checked(hwvoice.check_traits, traits) if traits is not None else []
    fields |= {"traits": ", ".join(ids), "face": str(checked(hwface.check_face, face)) if face is not None else ""}
    text = header_text(fields) + with_card_text(hwvoice.voice_card(ids))
    mate = check_text(text, slug, runtime)
    path = teammate_file(profile, slug)
    if path.exists() or (path.parent / slug).exists():
        raise RosterError(f"{slug}.md is already in the team folder: remove or fix it by hand")
    made_team = not team_folder(profile).exists()
    try:
        team_folder(profile).mkdir(parents=True, exist_ok=True)
        write_whole(path, text)
        (path.parent / slug).mkdir()
        if picture:
            write_whole(path.parent / slug / hwface.FACE_FILE, picture)
    except (RosterError, OSError) as e:
        path.unlink(missing_ok=True)
        shutil.rmtree(path.parent / slug, ignore_errors=True)  # `hire` found no such folder above
        if made_team:
            shutil.rmtree(team_folder(profile), ignore_errors=True)
        raise e if isinstance(e, RosterError) else RosterError(f"could not add {name}: {e.strerror or e}") from None
    return mate


def ensure_memory_folder(profile, slug):
    """Make `team/<slug>/` for a teammate written by hand (`hire` makes it for a hired one); one that exists is left as it is."""
    try:
        (team_folder(profile) / slug).mkdir(exist_ok=True)
    except OSError as e:
        raise RosterError(f"could not make the memory folder of {slug}: {e.strerror or e}") from None


def usable(profile, slug):
    """The Teammate `slug`, or a RosterError saying why there is none (no such file, or a file that is not valid)."""
    team, problems = hwteam.load_team(profile)
    if mate := next((m for m in team if m.slug == slug), None):
        return mate
    if problem := dict(problems).get(f"{slug}.md"):
        raise RosterError(f"{slug}.md is not valid: {problem}")
    raise RosterError(f"no teammate {slug} (bin/hw team list)")


def amend(profile, runtime, slug, changes, picture=None, drop_picture=False):
    """Change the header lines of teammate `slug` named in `changes` ({key: value, None to remove}) and nothing else; new
    `traits` (or none) replace the voice card too, which is refused for a card written by hand. `picture`: the bytes of her
    new own picture, `drop_picture`: remove it. Refused for a teammate who is leaving."""
    mate = usable(profile, slug)
    if mate.status == "leaving":
        raise RosterError(f"{mate.name} is leaving: a teammate who has been removed cannot be changed")
    changes = dict(changes)
    if "name" in changes:
        changes["name"] = check_name(profile, changes["name"], slug=slug)
    if "colour" in changes:
        changes["colour"] = check_colour(changes["colour"])
    if "roles" in changes:
        changes["roles"] = list_text(changes["roles"])
    if changes.get("skills") is not None:
        changes["skills"] = list_text(changes["skills"])
    if "traits" in changes and mate.voice_card and not mate.traits:
        raise RosterError(f"{mate.name}'s voice card is written by hand: edit team/{slug}.md to change it")
    ids = []
    if changes.get("traits") is not None:
        ids = checked(hwvoice.check_traits, changes["traits"])
        changes["traits"] = ", ".join(ids)
    if changes.get("face") is not None:
        changes["face"] = str(checked(hwface.check_face, changes["face"]))
    path = teammate_file(profile, slug)
    text = rewrite_header(path.read_text(), changes)
    if "traits" in changes:
        text = replace_card(text, hwvoice.voice_card(ids))
    check_text(text, slug, runtime)
    write_whole(path, text)
    if picture:
        ensure_memory_folder(profile, slug)
        write_whole(team_folder(profile) / slug / hwface.FACE_FILE, picture)
    elif drop_picture:
        (team_folder(profile) / slug / hwface.FACE_FILE).unlink(missing_ok=True)


def steps_text(open_steps):
    """ "the build of T21 and the qa of T22" for the `{"task", "hat"}` of each open session."""
    return " and ".join(f"the {step['hat']} of T{step['task']}" for step in open_steps)


def let_go(profile, slug, open_steps):
    """Remove teammate `slug`: archived at once when no session of theirs is open, else marked `leaving` (they finish the
    step, `sweep` archives them when the last session closes). Returns the sentence that says which."""
    mate = usable(profile, slug)
    if mate.status == "leaving" and open_steps:
        raise RosterError(f"{mate.name} is already leaving, after {steps_text(open_steps)}: nothing changed")
    if open_steps:
        path = teammate_file(profile, slug)
        write_whole(path, rewrite_header(path.read_text(), {"status": "leaving"}))
        return f"{mate.name} leaves after {steps_text(open_steps)}; their memory is archived then"
    archive(profile, mate)
    return f"{mate.name} has left; their memory is archived (`bin/hw team rehire {slug}` brings them back)"


def archive(profile, mate):
    """Move `team/<slug>.md` and the memory folder into `team/.archive/<slug>/`; a failed move leaves both where they were."""
    slug, home, dest = mate.slug, team_folder(profile), archive_folder(profile, mate.slug)
    if dest.exists():
        raise RosterError(f"{ARCHIVE}/{slug} is already in the team folder: move it away by hand first")
    made = not dest.parent.exists()
    move = Moves()
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if (home / slug).is_dir():
            move(home / slug, dest)
        else:
            dest.mkdir()
        move(teammate_file(profile, slug), dest / f"{slug}.md")
    except (RosterError, OSError) as e:
        for folder in (dest, dest.parent if made else dest):
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        raise e if isinstance(e, RosterError) else RosterError(f"could not archive {mate.name}: {e.strerror or e}") from None


def sweep(profile, busy):
    """Archive each teammate who is `leaving` and has no open session (`busy`: the slugs that have one). The names archived."""
    team, _ = hwteam.load_team(profile)
    left = [m for m in team if m.status == "leaving" and m.slug not in busy]
    for mate in left:
        archive(profile, mate)
    return [m.name for m in left]


def rehire(profile, slug):
    """Bring back former teammate `slug`, active, with the memory they had. Returns the Teammate."""
    former = {m.slug: m for m in former_teammates(profile)}
    if slug not in former:
        names = ", ".join(former) or "none"
        raise RosterError(f"no former teammate {slug} (former teammates: {names})")
    mate = former[slug]
    team, _ = hwteam.load_team(profile)
    if teammate_file(profile, slug).exists() or (team_folder(profile) / slug).exists():
        raise RosterError(f"{slug} is already in the team folder: nothing changed")
    if other := next((m for m in team if m.name.lower() == mate.name.lower()), None):
        raise RosterError(f"{other.name} is already on the team: {mate.name} cannot come back under the same name")
    home, dest = team_folder(profile), archive_folder(profile, slug)
    text = rewrite_header((dest / f"{slug}.md").read_text(), {"status": "active"})
    tmp = home / f".{slug}.md.tmp"
    move = Moves()
    try:
        tmp.write_text(text)
        move(dest, home / slug)
        move(tmp, teammate_file(profile, slug))
    except OSError as e:
        tmp.unlink(missing_ok=True)
        raise RosterError(f"could not bring {mate.name} back: {e.strerror or e}") from None
    except RosterError:
        tmp.unlink(missing_ok=True)
        raise
    (home / slug / f"{slug}.md").unlink(missing_ok=True)  # the archived copy that came along with the memory
    return mate
