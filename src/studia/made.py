"""What IEUStudia already made for a course, as a chat's AI knows it: a short list (``lines``: the newest finished
videos, study guides, cheatsheets and quizzes, in the course brief: knowledge.py) and, when a question
is about one of them, its text with that question (``asked``), within a budget.

Which one a question means is matched here, without AI, so it works for every provider: the kind ("my cheatsheet",
"formül kâğıdım") with the exam, the weeks or the title it names, else the newest of that kind when the question points
to it ("my cheatsheet", "this study pack", "the plan you made"). A request for a new one brings none.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Optional

LISTED = 8                     # in the brief: the newest
LISTED_CHARS = 900
TEXT_CHARS = 12_000            # with a question: about 3,000 tokens, for all of them together
MOST = 2                       # "compare my plan with my cheatsheet"

# the app's names since 5.0 (the AI says them back to the student); the stored kinds are the old ones
KIND = {"videos": "videos", "prep": "study guide", "pack": "study guide (full)", "sheet": "cheatsheet", "quiz": "practice quiz"}
# how a question calls them (words without their accents: "kâğıdı" → "kagidi")
_GUIDE = r"study guides?|(?<!lab )\bguides?|rehber\w*"
_CALLED = {
    "videos": re.compile(r"\b(?:video (?:study )?plan\w*|study plan\w*|calisma plan\w*|videos?|videolar\w*|"
                         r"(?<!weekly )(?<!course )(?<!haftalik )(?<!ders )plan(?:s|i|im|imi|imda|imdaki|in|da|daki|imin)?)\b"),
    "prep": re.compile(r"\b(?:review sheets?|revision sheets?|tekrar ozet\w*|" + _GUIDE + r")\b"),
    "pack": re.compile(r"\b(?:study packs?|packs?|konu anlatim\w*|" + _GUIDE + r")\b"),
    "sheet": re.compile(r"\b(?:cheat\s?sheets?|cheat\s?sheet(?:im|in|te|de)\w*|formula sheets?|formul kagi\w*|kopya kagi\w*)\b"),
    "quiz": re.compile(r"\b(?:practice (?:quiz(?:zes)?|tests?)|deneme (?:sinav|quiz)\w*|quiz(?:zes)? (?:that )?(?:you|i|we) "
                       r"(?:made|took|did|solved)|(?:my|last|your) quiz(?:zes)?)\b"),
}
# words of any course ("the plan for this week", "in the video"): only the student's own, or the one for an exam
_LOOSE = re.compile(r"videos?|videolar\w*|plan(?!\w* plan)\w*|guides?|rehber\w*")
# it is the student's, or the question points to it: the word right before it, its own ending, or who made it after it
_ADJ = r"(?: (?:own|new|old|last|latest|newest|current|first|second|whole|yeni|eski|son|ilk))*"
_OWN = re.compile(r"\b(?:my|your|our|benim)" + _ADJ + r" $")
_THEIRS = re.compile(r"\b(?:my|your|benim)(?: \w+){1,2} $")               # "my linear algebra cheatsheet"
_POINTS = re.compile(r"\b(?:the|this|that|these|those|last|latest|newest|bu|su|son)" + _ADJ + r" $")
_ENDING = re.compile(r"^(?:my|last|your) |(?:made|took|did|solved)$|"
                     r"(?:plan|kagid|ozet|anlatim|sinav|rehber|quiz|videolar|sheet)(?:lar|ler)?[iu]m(?:[iaeu]\w*|d[ae]\w*)?$")
_POINTING_END = re.compile(r"(?:kagi|plan|ozet|anlatim|sinav)\w*(?:ini|[dt][ae]ki)$")
_MADE = re.compile(r"^ (?:(?:that|which) )?(?:you|i|we|ieustudia|the app) (?:just )?(?:made|built|created|wrote)\b|^ (?:im|imi|imde|imdeki)\b")
_NEW = re.compile(r"^(?:(?:can|could|would) you |please |lutfen |now |simdi )*(?:make|create|build|write|generate|prepare|give) "
                  r"(?:me |us )?(?:a|an|another|new)\b|\b(?:bir|yeni)\b.*\b(?:hazirla|olustur|yap|yaz|uret|cikar)\w*\W*$")
_WEEK = re.compile(r"\bweeks?\s*(\d{1,2})\b|\b(\d{1,2})\s*\.\s*hafta")


def _plain(text: Any) -> str:
    """Folded (alerts._fold), without accents or punctuation but the dots of "3. quiz"."""
    from .alerts import _fold

    s = "".join(c for c in unicodedata.normalize("NFKD", _fold(str(text or ""))) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w.]+", " ", s).split())


def finished(lib: Any, course_id: str) -> list[dict[str, Any]]:
    """The course's finished ones, newest first: {"id", "kind", "title", "focus", "key", "weeks", "date"}."""
    out = []
    for p in lib.plans(course_id):
        sc = p.get("scope") or {}
        kind = sc.get("kind") or "videos"
        if p.get("status") != "done" or kind not in KIND:
            continue
        out.append({"id": p["id"], "kind": kind, "title": " ".join(str(p.get("title") or "").split()),
                    "focus": str(sc.get("focus") or ""), "key": str(sc.get("focus_key") or ""),
                    "weeks": sorted({int(n) for n in sc.get("weeks") or [] if str(n).isdigit()}),
                    "date": str(p.get("created_at") or "")[:10], "at": str(p.get("updated_at") or "")})
    return out


def _line(x: dict[str, Any]) -> str:
    from .plans import _week_span

    title = re.sub(r"\breview sheet$", "study guide", x["title"]) if x["kind"] == "prep" else x["title"]     # (plans.prep_title)
    title = title if len(title) <= 70 else title[:69].rstrip() + "…"
    return (f"  {KIND[x['kind']]} “{title}”" + (f", for {x['focus'][:60]}" if x["focus"] else "")
            + (f", {_week_span(x['weeks'])}" if x["weeks"] else "") + f", made {x['date']} (id {x['id']})")


def lines(lib: Any, course_id: str) -> list[str]:
    """The list in the course brief, the newest first."""
    out: list[str] = []
    size = 0
    for x in finished(lib, course_id)[:LISTED]:
        line = _line(x)
        size += len(line) + 1
        if size > LISTED_CHARS:
            break
        out.append(line)
    return out


# ------------------------------------------------------------------ the ones a question is about
def _meant(kind: str, q: str) -> tuple[bool, bool]:
    """How a question (plain) speaks of a kind: (it names it in words that mean nothing else, it means the student's)."""
    plainly = mine = False
    for m in _CALLED[kind].finditer(q):
        word, before, after = m.group(0), q[:m.start()], q[m.end():]
        loose = bool(_LOOSE.fullmatch(word))
        plainly = plainly or not loose
        mine = mine or bool(_OWN.search(before) or _ENDING.search(word) or _MADE.search(after) or not loose and (
            _POINTS.search(before) or _THEIRS.search(before) or _POINTING_END.search(word)))
    return plainly, mine


def about(items: list[dict[str, Any]], question: str) -> list[dict[str, Any]]:
    """Of ``items`` (finished), the ones the question is about: the best of each kind it names, at most MOST."""
    from .exams import named

    q = _plain(question)
    by_id = [x for x in items if re.search(rf"\b{re.escape(_plain(x['id']))}\b", q)]
    if by_id:
        return by_id[:MOST]
    if _NEW.search(q):
        return []
    exam, meant = named(question), {kind: _meant(kind, q) for kind in KIND}
    weeks = {int(a or b) for a, b in _WEEK.findall(q)}
    found: list[tuple[int, int, dict[str, Any]]] = []
    for i, x in enumerate(items):
        if not _CALLED[x["kind"]].search(q):
            continue
        plainly, mine = meant[x["kind"]]
        title = _plain(x["title"])
        score = 4 if len(title) >= 8 and " " in title and title in q else 0
        if not score and exam:
            its = named(x["focus"]) or named(x["title"])
            if its != exam:
                continue
            score = 3
        elif not score and weeks:
            if not (plainly or mine) or not weeks & set(x["weeks"]):
                continue
            score = 2
        elif not score and mine:
            score = 1
        if score:
            found.append((-score, i, x))
    out: list[dict[str, Any]] = []
    guide = bool(re.search(_GUIDE, q))
    for _, _, x in sorted(found, key=lambda f: f[:2]):
        kind = "guide" if guide and x["kind"] in ("prep", "pack") else x["kind"]         # ("my guide": one of them)
        if all(kind != y[0] for y in out):
            out.append((kind, x))
    return [x for _, x in out[:MOST]]


def asked(lib: Any, course_id: str, question: str, skip: Any = (),
          chars: int = TEXT_CHARS) -> tuple[str, list[tuple[str, str]]]:
    """What goes with a question about one the course has: its text (the parts that match the question first when it is
    long), and those that went whole as (id, changed). ``skip``: the ones the AI has whole already."""
    picked = [x for x in about(finished(lib, course_id), question) if (x["id"], x["at"]) not in set(skip)]
    parts, whole = [], []
    for x in picked:
        full = text_of(lib.plan(x["id"]) or {})
        if not full.strip():
            continue
        body = fit(full, question, chars // len(picked))
        if body == full:
            whole.append((x["id"], x["at"]))
        parts.append(f"=== {_line(x).strip()} ===\n" + ("" if body == full else "(Only a part of it: it is long.)\n") + body)
    if not parts:
        return "", []
    return ("The student already has this in IEUStudia, and the question seems to be about it. Its text:\n\n"
            + "\n\n".join(parts)), whole


def fit(text: str, question: str, chars: int) -> str:
    """``text`` within ``chars``: whole, else its headings and the blocks with the most of the question's words, in
    their order ("[…]" where some are left out)."""
    if len(text) <= chars:
        return text
    words = {w[:6] for w in re.findall(r"\w{4,}", _plain(question))}
    blocks = [b for b in re.split(r"\n{2,}", text) if b.strip()]
    score = [sum(1 for w in words if w in _plain(b)) + (2 if b.startswith("#") else 0) for b in blocks]
    keep: set[int] = set()
    room = chars
    for i in sorted(range(len(blocks)), key=lambda i: (-score[i], i)):
        if len(blocks[i]) + 8 <= room:
            keep.add(i)
            room -= len(blocks[i]) + 8
    if not keep:
        return text[:max(0, chars - 2)].rstrip() + " …"
    out, last = [], -1
    for i in sorted(keep):
        if i != last + 1:
            out.append("[…]")
        out.append(blocks[i])
        last = i
    return "\n\n".join(out + (["[…]"] if last != len(blocks) - 1 else []))


# ------------------------------------------------------------------ their text
def text_of(plan: dict[str, Any]) -> str:
    """A finished one as plain Markdown for the AI: what the student sees, without the app's own checks."""
    r, data = plan.get("result") or {}, plan.get("data") or {}
    kind = (plan.get("scope") or {}).get("kind") or "videos"
    make = {"videos": _videos, "prep": lambda r, d: str(r.get("markdown") or ""), "pack": _pack, "sheet": _sheet,
            "quiz": _quiz}.get(kind)
    return make(r, data).strip() if make else ""


def _videos(r: dict[str, Any], data: dict[str, Any]) -> str:
    from .videos import fmt_ts

    names = {c.get("id"): c.get("name") or "" for c in r.get("concepts") or []}
    out = [str(r.get("summary") or "")]
    cp = r.get("completeness") or {}
    head = cp.get("headline_en") or cp.get("headline")                # (a plan from before 5.0)
    if head:
        out.append(str(head))
    elif cp.get("missing_list"):
        out.append(f"Not covered by it: {'; '.join(map(str, cp['missing_list']))}.")
    elif cp.get("complete"):
        out.append(f"It covers everything it found in {cp.get('goal_en') or cp.get('goal') or 'its weeks'}.")
    if names:
        out.append("## Topics\n\n" + "\n".join(
            f"- {c.get('name')}" + (f": {'; '.join(map(str, c['skills']))}" if c.get("skills") else "")
            for c in r.get("concepts") or []))
    if r.get("items"):
        out.append("## Videos and lecture parts" if any(it.get("kind") == "lecture" for it in r["items"]) else "## Videos")
    for it in r.get("items") or []:
        own = it.get("kind") == "lecture"                  # a part of the student's own lecture, not a video (5.0)
        part = "" if it.get("whole") else f", watch {fmt_ts(it.get('start') or 0)} to {fmt_ts(it.get('end') or 0)}"
        out.append(f"#{it.get('n')} “{it.get('title')}”" + ("" if own else f" ({it.get('channel')})")
                   + f", {it.get('minutes')} min{part}, {it.get('role')}. "
                   f"Teaches: {'; '.join(names.get(c) or '' for c in it.get('concepts') or [])}. {it.get('why') or ''}"
                   + (f" Limits: {it['limits']}" if it.get("limits") else "") + f" {it.get('url') or ''}")
    if r.get("schedule"):
        out.append("## Schedule\n\n" + "\n".join(
            f"- {s.get('day')}: {', '.join(f'#{n}' for n in s.get('items') or [])}" for s in r["schedule"]))
    for s in r.get("supplements") or []:
        out.append(f"## {s.get('name') or 'Not in a video'}\n\n{s.get('text') or ''}")
    for p in r.get("practice") or []:
        out.append(f"Practice: {p.get('question')}\nAnswer: {p.get('answer') or ''}")
    return "\n\n".join(x for x in out if x.strip())


def _pack(r: dict[str, Any], data: dict[str, Any]) -> str:
    sections = data.get("sections") or {}
    return "\n\n".join(f"## {c.get('title')}\n\n{sections.get(c.get('id')) or ''}" for c in r.get("chapters") or [])


def _sheet(r: dict[str, Any], data: dict[str, Any]) -> str:
    from .cheatsheet import _all_entries

    entries = _all_entries(data)
    out = []
    for tp in (data.get("topics") or {}).get("topics") or []:
        rows = [f"- {e.get('name')}" + (f": ${e['tex']}$" if e.get("tex") else "") + (f" {e['text']}" if e.get("text") else "")
                + (f" (when {e['when']})" if e.get("when") else "") for e in entries.get(tp.get("id")) or []]
        if rows:
            out.append(f"## {tp.get('title')}\n\n" + "\n".join(rows))
    return "\n\n".join(out)


def _quiz(r: dict[str, Any], data: dict[str, Any]) -> str:
    gone = set(r.get("removed") or [])
    out = []
    for q in r.get("questions") or []:
        if q.get("n") in gone:
            continue
        opts = q.get("options") or []
        right = q.get("answer")
        out.append(f"{len(out) + 1}. {q.get('q')}" + "".join(f"\n   {chr(65 + i)}) {o}" for i, o in enumerate(opts))
                   + (f"\n   Answer: {chr(65 + right)}" if opts and isinstance(right, int) else
                      f"\n   Answer: {q['model']}" if q.get("model") else "") + (f". {q['why']}" if q.get("why") else ""))
    return "\n\n".join(out)


def note(lib: Any, course_id: str) -> Optional[str]:
    """The list under its heading, for the brief; None when nothing was made."""
    rows = lines(lib, course_id)
    return "\n".join(["Already made in IEUStudia for this course (newest first; its text comes with a question about "
                      "one):", *rows]) if rows else None
