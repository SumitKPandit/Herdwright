"""A teammate's face (T505): a number the app draws as a friendly face on her colour, or the user's own picture, kept as
`team/<slug>/face.png` in her memory folder (so the archive and a re-hire carry it). Pure checks, like hwteam.py; the writes
are in hwroster.py. The app makes every picture a 256 x 256 PNG first; here nothing else is accepted: no SVG (it can hold
script), nothing that is not a PNG by its first bytes. docs/reference.md describes the limits."""

import struct

import hwteam

FACE_FILE = "face.png"
MAX_FACE = 999_999
MAX_BYTES = 300 * 1024
MAX_SIDE = 512
BLOCK = 6  # faces the add dialog shows at once: a proposal is the first block none of the team's faces is in
PNG_START = b"\x89PNG\r\n\x1a\n"


def check_face(text):
    """The face number of `text`, or a ValueError with one sentence."""
    if not text.isascii() or not text.isdigit() or int(text) > MAX_FACE:
        raise ValueError(f"the face is a number from 0 to {MAX_FACE}, not '{text.strip()}'")
    return int(text)


def check_picture(data, name="the picture"):
    """`data` (a file's bytes) if it is a square PNG of at most 512 x 512 and 300 KB, else a ValueError with one sentence."""
    if not data.startswith(PNG_START):
        raise ValueError(f"{name} is not a PNG")
    if len(data) > MAX_BYTES:
        raise ValueError(f"{name} is over {MAX_BYTES // 1024} KB")
    if data[12:16] != b"IHDR" or len(data) < 24:
        raise ValueError(f"{name} is not a readable PNG")
    width, height = struct.unpack(">II", data[16:24])
    if width != height:
        raise ValueError(f"{name} is not square ({width} x {height})")
    if not 0 < width <= MAX_SIDE:
        raise ValueError(f"{name} is at most {MAX_SIDE} x {MAX_SIDE} ({width} x {height})")
    return data


def propose_face(team):
    """The first face of the first block of `BLOCK` faces (0, 6, 12, ...) that none of `team` holds a face in."""
    taken = {mate.face // BLOCK for mate in team if mate.face is not None}
    return next(block for block in range(len(taken) + 1) if block not in taken) * BLOCK


def face_file(profile, slug):
    """The path of teammate `slug`'s own picture, or None when she has none."""
    path = hwteam.team_folder(profile) / slug / FACE_FILE
    return str(path) if path.is_file() else None


def faces_of(profile, mate):
    """{"face", "face_file"} of Teammate `mate` for a JSON row (both None for no teammate: the coordinator, a file that cannot be read)."""
    return {"face": mate.face if mate else None, "face_file": face_file(profile, mate.slug) if mate else None}
