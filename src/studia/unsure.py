"""Speech the transcription only partly understood, kept as its best guess and plainly marked.

The owner (18 Dec 2026): in places where he could clearly hear the lecturer, the transcript had nothing at all. Speech
the speech model made little sense of used to go without a trace, or as a bare "[unclear]". Now the engine listens to
it once more (engine.transcriber), and what it understood stays in the text as "[unclear, may be wrong: …]": in the
stored transcript itself, so every reader of the text gets the mark with it (the page, Copy for AI, the chats, notes,
study guides, exports, old versions of the app), and nobody takes the guess for what was said. A plain "[unclear]"
still marks speech of which nothing was understood.

Plain strings only: the engine and the outputs both import it."""

from __future__ import annotations

import re

UNCLEAR = "[unclear]"
OPEN = "[unclear, may be wrong: "
_MARKED = re.compile(r"\[unclear, may be wrong: ([^\]]*)\]")

# what the marks mean, for every prompt that sends a transcript to an AI
AI_NOTE = ("[unclear] marks speech the transcription could not make out; \"[unclear, may be wrong: …]\" is its best "
           "guess at speech it only partly understood: the words inside may be wrong, so never present them as what "
           "was certainly said (say it is unclear when you use them)")


def mark(text: str) -> str:
    """A guess as the transcript keeps it: "[unclear, may be wrong: we take the derivative]" (brackets inside become
    round ones)."""
    return f"{OPEN}{' '.join(str(text or '').replace('[', '(').replace(']', ')').split())}]"


def guesses(text: str) -> list[str]:
    """The guessed words in a text, in order."""
    return _MARKED.findall(text or "")


def has_guess(text: str) -> bool:
    return OPEN in (text or "")


def without(text: str, by: str = " ") -> str:
    """The text without its guesses and its bare [unclear] marks (each one ``by``): what was surely said."""
    out = _MARKED.sub(by, (text or "").replace(UNCLEAR, by))
    return " ".join(out.split()) if by == " " else out


def split(text: str) -> list[tuple[str, bool]]:
    """The text as pieces in order: (words, False) said surely, (words, True) a guess."""
    out: list[tuple[str, bool]] = []
    at = 0
    for m in _MARKED.finditer(text or ""):
        if m.start() > at:
            out.append((text[at:m.start()], False))
        out.append((m.group(1), True))
        at = m.end()
    if at < len(text or ""):
        out.append((text[at:], False))
    return out
