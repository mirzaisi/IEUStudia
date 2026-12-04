"""Clipboard text for "Copy for AI": prompt + compact transcript (no Markdown decoration)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, NamedTuple, Optional, Sequence

from ..domain import Course, Recording
from .common import course_display, format_ts, kind_label, lang_tag, long_date, time_range
from .markdown import part_views
from .prompts import ai_prompt


def _noise(para: Any) -> bool:
    """A paragraph with nothing in it for the AI: only "[unclear]", or at most three words the speech recognition
    was unsure of (mostly its stock phrases in quiet moments), unless the lecturer emphasised it."""
    words = para.text.replace("[unclear]", " ").strip(" .,!?…").split()
    return not words or (para.uncertain and not para.star and len(words) <= 3)


SCREEN_TEXT_MAX = 300      # characters of a screen's words in an AI prompt
# what the screen lines are, for the prompts that have them (exports, quizzes)
SCREEN_LINES = ("Lines starting [Screen n, mm:ss-mm:ss] are the text shown on screen n while the lecturer spoke (its "
                "title and words, read from the slide); when the slide picture is attached, trust the picture.")
# ... as the chats and study notes write them (``names``): a screen by its time and the course file's page it shows
SCREEN_LINES_NAMED = (
    "Lines starting [Screen mm:ss-mm:ss] are the text shown on screen while the lecturer spoke, from then to then (its "
    "title and words, read from the slide), with the page of the course's file it shows when that was found, e.g. "
    "[Screen 34:10-36:40, Week06_Student.pdf p.14]; when the slide picture is attached, trust the picture. Screens "
    "and slides have no numbers of their own: cite what was on screen by its page, e.g. [Week06_Student.pdf p.14], or "
    "by the lecture moment it was shown, never as \"slide N\" or \"screen N\".")

Names = Mapping[str, Mapping[int, tuple[str, int]]]     # recording → {capture number: (file label, page)}: slidepages


def slide_at(part: int, t: float, lecture: str = "") -> str:
    """The moment a captured slide first came on screen, as a lecture moment is cited: "P2 14:05" ("L2 P1 05:10" when
    several class days go together)."""
    return f"{lecture + ' ' if lecture else ''}P{part} {format_ts(t)}"


def page_name(page: Optional[tuple[str, int]]) -> str:
    """A course file's page as a chat labels it ("Week06_Student.pdf p.14"; chatslides), "" for none."""
    return f"{page[0]} p.{page[1]}" if page else ""


def slide_name(page: Optional[tuple[str, int]], part: int, t: float, lecture: str = "") -> str:
    """A captured slide as the lecture text marks it: the course-file page it shows ("Week06_Student.pdf p.14"), else
    the moment it came on screen ("screen at P2 14:05")."""
    return page_name(page) or f"screen at {slide_at(part, t, lecture)}"


def slide_label(page: Optional[tuple[str, int]], part: int, t: float, lecture: str = "") -> str:
    """A captured slide's picture label, one of its own in a chat (two captures of one page differ by their moment):
    "[Week06_Student.pdf p.14 (on screen at P2 14:05)]", "[Screen at P2 14:05]"."""
    at = slide_at(part, t, lecture)
    return f"[{page_name(page)} (on screen at {at})]" if page else f"[Screen at {at}]"


def first_shown(slides: Iterable[Any]) -> dict[int, float]:
    """When each capture first came on screen in its recording (a slide shown again keeps its first time)."""
    out: dict[int, float] = {}
    for s in slides or []:
        if s.index not in out or s.t < out[s.index]:
            out[s.index] = float(s.t)
    return out


def slide_pictures(parts: Iterable[Any], names: Optional[Names], lecture: str = "",
                   n: int = 0) -> list[tuple[str, Path, dict[str, Any]]]:
    """Each captured slide of the transcribed parts once, in order, with its picture on this PC: (slide_label, its
    picture, {"file", "page", "part", "at", "lecture"} for the student's view)."""
    out: list[tuple[str, Path, dict[str, Any]]] = []
    for p in parts:
        if not p.transcript:
            continue
        own = (names or {}).get(p.rec.delivery_id) or {}
        first = first_shown(p.slides)
        seen: set[int] = set()
        for s in p.slides:
            if s.index in seen or not s.path or not os.path.isfile(s.path):
                continue
            seen.add(s.index)
            page = own.get(s.index)
            at = first.get(s.index, s.t)
            out.append((slide_label(page, p.index, at, lecture), Path(s.path),
                        {"file": page[0] if page else "", "page": page[1] if page else 0, "part": p.index,
                         "at": format_ts(at), "lecture": n}))
    return out


def compact_day(course: Course, recordings: Iterable[Recording], transcripts: Any, slides: Any = None,
                label: str = "", only_starred: bool = False, screens: str = "full",
                names: Optional[Names] = None) -> str:
    """One class day as compact text. ``label`` (e.g. "L2") prefixes the heading when several days are
    combined; ``only_starred`` keeps just the paragraphs the lecturer emphasised (⭐). Paragraphs with nothing in
    them (``_noise``) are left out. ``screens``: the screen lines (part_lines) with their words ("full"), their
    titles only ("titles", for a request that is tight: the offline AI, a whole-course chat near its limit) or none.
    ``names``: each capture's course-file page (slidepages.names): the captured slides and screens are then named by
    their page or their moment, never by their number (part_lines)."""
    recs = sorted(recordings, key=lambda r: r.start)
    parts = [p for p in part_views(recs, transcripts, slides) if p.transcript]
    if not parts:
        return ""
    head = (f"# {label + ' · ' if label else ''}{course_display(course)} · {kind_label(parts[0].rec.kind)} · "
            f"{long_date(parts[0].rec.start.date())}")
    if course.instructor:
        head += f" · Lecturer: {course.instructor}"
    lines = [head]
    for p in parts:
        paras = part_lines(p, only_starred, screens, names, label)
        if not paras and only_starred:
            continue
        lines.append(f"\n## Part {p.index} ({time_range(p.rec)})")
        lines += paras
    if only_starred and len(lines) == 1:
        lines.append("(Nothing was marked as emphasised in this lecture.)")
    return "\n".join(lines)


def screen_line(n: int, t0: float, t1: float, screen: Optional[dict], titles_only: bool = False,
                again: bool = False, name: Optional[str] = None) -> str:
    """A screen of the timeline (screens.py) as the AI reads it: "[Screen 12, 34:10-36:40] title · text", its text
    on one line and capped; "(writing not read)" when OCR read nothing on it; "" when nothing was read (no OCR), and
    with ``titles_only`` for a screen whose words were read but that has no title (OCR's: its words are left out).
    With ``name`` (the course-file page it shows, "" for none) the screen goes without its number:
    "[Screen 34:10-36:40, Week06_Student.pdf p.14] title · text"."""
    s = screen or {}
    title = " ".join(str(s.get("title") or "").split())
    text = "; ".join(" ".join(x.split()) for x in str(s.get("text") or "").splitlines() if x.strip())
    if s.get("from") == "none" or not s:
        return ""
    unread = not text                        # (said from its own words: not when they are only left out here)
    if again or titles_only:
        text = ""
    if len(text) > SCREEN_TEXT_MAX:
        text = text[:SCREEN_TEXT_MAX].rsplit(" ", 1)[0].rstrip(" ;,") + " …"
    body = " · ".join(x for x in (title, text) if x)
    if not body:
        if again:
            return ""
        body = "(writing not read)" if s.get("from") == "ocr" and unread else ""
    if not body:
        return ""
    head = (f"Screen {n}, {format_ts(t0)}-{format_ts(t1)}" if name is None
            else f"Screen {format_ts(t0)}-{format_ts(t1)}" + (f", {name}" if name else ""))
    return f"[{head}] {body}{' (shown again)' if again else ''}"


def _screen_lines(p: Any, screens: str, own: Optional[Mapping[int, tuple[str, int]]] = None
                  ) -> dict[int, tuple[str, str]]:
    """{paragraph number: (the screen line that goes before it, the page it names)} for one recording: each span of a
    screen before the first paragraph said while it was on (its spans and words: the recording's slide index and
    screen timeline). ``own``: its captures' pages (named screen lines, screen_line's ``name``), None for numbers."""
    from .. import store

    if screens == "none" or not p.paragraphs or p.rec is None:
        return {}
    doc = store.load_screens(p.rec.delivery_id)
    if not doc or not doc.get("screens"):
        return {}
    spans = sorted(p.slides or store.load_slides(p.rec.delivery_id), key=lambda s: s.t)
    if not spans:
        return {}
    out: dict[int, tuple[str, str]] = {}
    shown: set[int] = set()                  # screens described already: a span of one shown again gets its title
    done: set[int] = set()                   # spans (by place) whose line is written
    k = 0
    for i, para in enumerate(p.paragraphs):
        at = para.start + 0.5
        while k + 1 < len(spans) and spans[k + 1].t <= at:
            k += 1
        s = spans[k]
        if not s.t <= at < s.end or k in done:
            continue
        done.add(k)
        name = None if own is None else page_name(own.get(s.index))
        line = screen_line(s.index, s.t, s.end, doc["screens"].get(str(s.index)), screens == "titles",
                           again=s.index in shown, name=name)
        shown.add(s.index)
        if line:
            out[i] = (line, name or "")
    return out


class Row(NamedTuple):
    """A line of part_rows: the line, the slide on screen once it is read ("" when not named or not known yet), what
    the line itself says is on screen ("" for nothing), whether it is a paragraph, and where a mark would go in a
    paragraph that has none (after its "[mm:ss] "; -1 otherwise)."""
    line: str
    on: str
    said: str
    para: bool
    at: int


def part_lines(p: Any, only_starred: bool = False, screens: str = "full", names: Optional[Names] = None,
               lecture: str = "") -> list[str]:
    """One recording's paragraphs as compact_day writes them: "[mm:ss] (slide N) [TR] ⭐ text", each screen of its
    timeline before the first paragraph said while it was on ("[Screen 12, 34:10-36:40] title · text"; see
    compact_day for ``screens``). With ``only_starred`` (the emphasised moments only) there are no screen lines.

    With ``names`` (slidepages.names; ``lecture``: "L2" when several class days go together) a captured slide is
    never named by its number: a paragraph says which page is on screen, "(Week06_Student.pdf p.14)", or when it
    matches none, the moment it came on screen, "(screen at P2 14:05)", and only where that changes (a screen line
    that names the page says it already); a screen line names its page, "[Screen 34:10-36:40, Week06_Student.pdf
    p.14]"."""
    return [r.line for r in part_rows(p, only_starred, screens, names, lecture)]


def with_mark(row: Row) -> str:
    """A paragraph read apart from the lines before it (a piece of a lecture read on its own) with the slide on
    screen said again, "[12:34] (Week06_Student.pdf p.14) text", when it carries no mark of its own."""
    if not row.para or row.at < 0 or not row.on:
        return row.line
    return f"{row.line[:row.at]}({row.on}) {row.line[row.at:]}"


def part_rows(p: Any, only_starred: bool = False, screens: str = "full", names: Optional[Names] = None,
              lecture: str = "") -> list[Row]:
    """part_lines, each line with the slide on screen when it is read (Row): a piece of the lecture read on its own
    (chat.lecture_pieces) starts with it said again (with_mark)."""
    named = names is not None
    own = ((names or {}).get(p.rec.delivery_id) or {}) if named and p.rec is not None else {}
    lines = _screen_lines(p, screens, own if named else None) if not only_starred else {}
    first = first_shown(p.slides) if named else {}
    on = ""                                  # (named) the slide the text last said was on screen
    out: list[Row] = []
    for i, para in enumerate(p.paragraphs):
        if (para.star or not only_starred) and not _noise(para):
            if i in lines:
                on = lines[i][1] or on
                out.append(Row(lines[i][0], on, lines[i][1], False, -1))
            tag = lang_tag(para.lang)
            marks = (f"[{tag}] " if tag else "") + ("⭐ " if para.star else "") + ("⚠ " if para.uncertain else "")
            slide = ""
            if para.slide is not None and not named:
                slide = f"(slide {para.slide}) "
            elif para.slide is not None:
                name = slide_name(own.get(para.slide), p.index, first.get(para.slide, para.start), lecture)
                if name != on:
                    slide, on = f"({name}) ", name
            head = f"[{format_ts(para.start)}] "
            out.append(Row(f"{head}{slide}{marks}{para.text}", on, slide[1:-2] if slide and named else "", True,
                           -1 if slide else len(head)))
        elif i in lines and i + 1 < len(p.paragraphs):      # (a paragraph left out: its screen goes with the next)
            lines.setdefault(i + 1, lines[i])
    return out


def build_ai_text(template: str, course: Course, days: Sequence[tuple[Sequence[Recording], Any]],
                  slides: Optional[Any] = None, lang: Optional[Callable[[str], dict[str, str]]] = None) -> str:
    """"Copy for AI" and the AI pack: the prompt, then the lectures as compact text. ``lang``: the language the AI is
    asked to write in, from the lectures' text (Services.doc_language, as the app's own notes); English without it."""
    body = "\n\n".join(t for t in (compact_day(course, recs, trans, slides) for recs, trans in days) if t)
    prompt = ai_prompt(template, **(lang(body) if lang and body else {}))
    if not prompt:
        return body
    if "\n[Screen " in body:
        prompt += f"\n\n{SCREEN_LINES}"
    return f"{prompt}\n\n=== LECTURE TRANSCRIPT ===\n\n{body}\n"
