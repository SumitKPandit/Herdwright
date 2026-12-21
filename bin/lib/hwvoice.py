"""A teammate's voice (T505): eight traits ticked in checkboxes, each one sentence, and the voice card code makes of them.
Pure, like hwteam.py. The user never writes a text block: the file holds `traits: direct, concise` and the card below its
header is made from that line. docs/reference.md describes the traits and the card."""

TRAITS = {
    "warm": "friendly and kind; you say what went well.",
    "dry": "deadpan with a light touch of humour, never sarcastic.",
    "direct": "you say the point first and plainly.",
    "concise": "the fewest words that say it; one short line where one will do.",
    "curious": "you say what you noticed or wondered about on the way.",
    "careful": "you say how sure you are and what you checked.",
    "encouraging": "you cheer the team on when a step finishes.",
    "playful": "light and a little fun; an occasional pun.",
}
MAX_TRAITS = 3
SCOPE = "Your voice, in chat lines and summaries only (never in code, plans or findings):"  # D8: part of the generated card, not of every card
PROPOSED = 2  # how many traits the add dialog starts with


def check_traits(text):
    """The trait ids of `text` (`direct, concise`), each once, in the order written; raises ValueError with one sentence."""
    if "".join(text.splitlines()) != text:
        raise ValueError("traits are written on one line")
    ids = list(dict.fromkeys(w.strip().lower() for w in text.split(",") if w.strip()))
    unknown = [i for i in ids if i not in TRAITS] or ["no trait"] * (not ids)
    if unknown:
        raise ValueError(f"{', '.join(unknown)} is not a trait: the traits are {', '.join(TRAITS)}")
    if len(ids) > MAX_TRAITS:
        raise ValueError(f"a teammate has at most three traits, not {len(ids)}")
    return ids


def voice_card(traits):
    """The voice card of `traits` (ids): the scope sentence and one line per trait; "" for none."""
    return "\n".join([SCOPE, *(f"- {t.capitalize()}: {TRAITS[t]}" for t in traits)]) if traits else ""


def propose_traits(team):
    """The `PROPOSED` traits the fewest teammates of `team` hold, the list's order on ties."""
    held = [t for mate in team for t in mate.traits]
    return sorted(TRAITS, key=lambda t: (held.count(t), list(TRAITS).index(t)))[:PROPOSED]
