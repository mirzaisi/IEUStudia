"""A long chat's earlier turns, made smaller before they are sent again (w-chat, Dec 2026).

What gets the conversation again: a new Claude Code process (after an idle close, a model change, an edit or a crash:
chat.replay_text) and every question to ChatGPT, the Codex CLI and the offline model (ai.ChatGPTSession, which sends
the conversation with each question). Measured on the owner's chat of 18 Dec 2026 (28 questions about one quiz): the
answers held 250k characters, a quarter of them drawings (SVG) that the AI never needs as text again. Claude Code and
ChatGPT do the same thing on their own when a conversation gets long (Claude Code's compaction, ChatGPT's dropping of
old turns); this does it without an extra AI request:

- drawings and the app's action blocks in an answer become a short mark ("[a drawing]"), except in the latest answers;
- answers older than the latest few are cut to their beginning (the first lines say what they were about);
- the questions stay whole (they are short, and they say what the student wanted).
"""

from __future__ import annotations

import json
import re

_DRAWING = re.compile(r"```(?:svg|html)[^\n]*\n[\s\S]*?(?:```|$)")
_ACTION = re.compile(r"```ieustudia(?:-quiz)?\s*([\s\S]*?)(?:```|$)")

FULL_TURNS = 6                 # the latest questions and answers that go whole
OLD_ANSWER_CHARS = 700         # an older answer: its beginning, this long
QUESTION_CHARS = 1500          # a question pasted long (a quote of an answer): its beginning
DIGEST_CHARS = 12_000          # ChatGPT's turns dropped from its conversation, kept as short lines (the newest)


def _action_mark(body: str) -> str:
    try:
        a = json.loads(body.strip())
    except ValueError:
        return "[an app action]"
    if isinstance(a, dict) and a.get("action"):
        return f"[app action: {a.get('action')}]"
    if isinstance(a, dict) and a.get("questions"):
        return "[a practice quiz]"
    return "[an app action]"


def lean(text: str) -> str:
    """An answer without its drawings and action blocks (each a short mark)."""
    text = _DRAWING.sub("[a drawing]", text or "")
    return _ACTION.sub(lambda m: _action_mark(m.group(1)), text).strip()


def short(text: str, most: int) -> str:
    """``text`` cut to about ``most`` characters at a word, marked as shortened."""
    text = (text or "").strip()
    if len(text) <= most:
        return text
    cut = text[:most]
    cut = cut.rsplit(" ", 1)[0] if " " in cut[most // 2:] else cut
    return cut.rstrip() + " … (shortened)"


def compact(turns: list[tuple[str, str]], full: int = FULL_TURNS) -> list[tuple[str, str]]:
    """(question, answer) pairs as they are sent again: the latest ``full`` whole (their drawings too: "show that
    figure again" needs it), the older ones lean and short."""
    out = []
    for i, (q, a) in enumerate(turns):
        if i >= len(turns) - full:
            out.append((q, a))
        else:
            out.append((short(q, QUESTION_CHARS), short(lean(a), OLD_ANSWER_CHARS)))
    return out


def digest_lines(turns: list[tuple[str, str]]) -> str:
    """Turns dropped from a conversation, one short pair each (what was asked, how the answer began)."""
    rows = []
    for q, a in turns:
        rows.append(f"- Student: {short(' '.join(q.split()), 300)}\n  You: {short(' '.join(lean(a).split()), 300)}")
    return "\n".join(rows)


def trim_digest(text: str, most: int = DIGEST_CHARS) -> str:
    """The digest's newest lines within ``most`` characters (whole pairs)."""
    if len(text) <= most:
        return text
    pairs = text.split("\n- Student: ")
    while pairs and len("\n- Student: ".join(pairs)) > most:
        pairs.pop(0)
    out = "\n- Student: ".join(pairs)
    return out if out.startswith("- Student: ") else "- Student: " + out
