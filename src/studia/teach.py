"""Teach me this (4.3.0): a small chat about one thing the student picked in a chat answer, a cheatsheet or a review
sheet, built from only the material it points to (the whole course is never read again for it).

What goes with it (gathered here, no AI):

- a page cited as [Week 1 p.33] (in a review sheet [W1, pp.2–4]): that page and the pages next to it, as text and as
  pictures;
- a moment of a lecture cited as [L9 P2 31:23]: about two minutes of the transcript either side;
- a cheatsheet's topic (or one of its entries): the pages and lecture passages its topic list keeps;
- nothing cited: the few pages and passages the app's search finds best for the words picked (search.py).

A file that lists students never goes (materials.left_out). The request is built once, when the chat starts, and kept
with the chat (its scope's "teach"), so a later question reads the same material (chat.py)."""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
from typing import Any, Optional

from . import ai
from .i18n import date_short, t

log = logging.getLogger("studia")

AROUND_PAGES = 1           # a cited page: it and the pages next to it
AROUND_S = 120             # a cited moment: this many seconds of the transcript either side
FOUND = 3                  # pages and passages from the search, when nothing is cited
MOST_PAGES = 5             # page texts at most
MOST_PICTURES = 4          # page pictures at most (about 800 tokens each)
MOST_PASSAGES = 4          # lecture passages at most
PAGE_CHARS = 3000          # one page's text at most
PASSAGE_CHARS = 7000       # one lecture passage at most (a long one: the stretch nearest the words picked)
RANGE_PAGES = 12           # a cited range longer than this: its first pages only are considered
QUOTE_CHARS = 2400         # the words picked, at most
OUTPUT_TOKENS = 2500       # what the answer writes, about (for the estimate)

# (5.1.0, F7: guided teaching) the check question at the end of the first answer no longer comes with its answer right
# after it: the student is asked to try it, and can ask for a hint or the answer. Bastani et al. 2025 (a field trial at a
# high school in Turkey) found that students who practised with an AI that simply gave answers did worse on the exam
# without it, and a tutor that gave hints rather than answers avoided that harm. A Teach chat kept from before has the
# old rule in its kept instructions (OLD_CHECK_RULE): chat.teach_system puts this one in its place each time, and adds
# the hint ladder (chat.TEACH_GUIDE_LINE) for whatever the student tries later. (CHECK_RULE is SYSTEM's own line, word
# for word: test_teach checks it.)
CHECK_RULE = ("- Then point out the usual mistake or trap, and end with one short question the student can answer to "
              "check they got it. Don't give its answer: ask them to reply with their try, and say in a few words that "
              "they can ask for a hint or for the answer.")
OLD_CHECK_RULE = ("- Then point out the usual mistake or trap, and end with one short question the student can answer "
                  "to check they got it, with its answer after it.")

# (its last rule, "Reply in the language ...", is where chat.teach_system adds the app's lines each time: what the app
# does, the lookups, the question card, the hint ladder, drawing; the student's memory goes at the very end)
SYSTEM = """You are a patient tutor for a university engineering student. The student picked something from their study \
material (a chat answer, a cheatsheet or an exam review sheet) and asked you to teach it to them from zero. Below you \
get only the material it points to: the text of the course file pages it cites (with pictures of the pages when they \
are attached to the student's message) and short excerpts of the lecture transcripts around the moments it cites.

The excerpts are automatic speech-recognition transcripts, mostly English, with Turkish passages tagged [TR]: names, \
symbols and formulas may be misheard, so fix obvious errors from the slides and the context. A line starting '#' \
begins a lecture, '## Part N (hh:mm–hh:mm)' one recording of it, and each paragraph starts with [mm:ss] from the start \
of that part; ⭐ marks moments the lecturer stressed. {screens}

How to teach:
- Assume the student knows nothing about this yet. Start with what it is for and the idea in plain words, then go step \
by step, one small step at a time, defining every symbol the first time it appears.
- Use the lecture's own example and notation when the material has one: the same symbols as the slides and the \
lecturer (if they write e for a voltage, so do you), the same values and figure; work through it fully. Make up a \
small example only when the material has none, and say so.
- Then point out the usual mistake or trap, and end with one short question the student can answer to check they got \
it. Don't give its answer: ask them to reply with their try, and say in a few words that they can ask for a hint or \
for the answer.
- Formulas in LaTeX: $...$ in a sentence, $$...$$ on lines of their own.
- Cite the moments you rely on as {cite} and the pages with their file's name exactly as they are labelled below \
(e.g. [Week05_Student.pdf p.12]), so the student can open them.
- If the material doesn't cover something, say so; you may then use general knowledge, clearly labelled as such.
- Reply in the language the student writes in."""

PICTURES_HEADER = "Pictures of the course file pages named in the material, in order:"

_TS = r"\d{1,2}:\d{2}(?::\d{2})?"
_BRACKET = re.compile(r"\[([^\[\]\n]{1,200})\]")
_LECTURE = re.compile(r"^(?:L(\d+)\s*)?P(?:art)?\s*(\d+)[,\s]+(.+)$")
_TIME = re.compile(rf"({_TS})(?:\s*[–-]\s*({_TS}))?")
_PAGES = re.compile(r"^(.*?)[,\s]*\bpp?\.\s*(\d[\d\s,–-]*)$")


# ------------------------------------------------------------------ the references in the words picked
def _secs(ts: str) -> float:
    s = 0
    for x in ts.split(":"):
        s = s * 60 + int(x)
    return float(s)


def _page_list(text: str) -> list[int]:
    """ "2–4" → [2, 3, 4]; "27, 32, 39" → [27, 32, 39]; "10, 22–23" → [10, 22, 23] (a long range: its first pages)."""
    out: list[int] = []
    for piece in re.split(r"\s*,\s*", text.strip(" ,")):
        m = re.fullmatch(r"(\d+)(?:\s*[–-]\s*(\d+))?", piece.strip())
        if not m:
            continue
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        out += [p for p in range(a, min(max(a, b), a + RANGE_PAGES - 1) + 1) if p not in out]
    return out


def parse_refs(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The lecture moments and the pages the text cites, in brackets as the app's AIs write them: ([{"l": 9 (0: the
    chat's only lecture), "part": 2, "t": 1883.0, "t2": None or the end of a range}], [{"name": "Week 1", "pages":
    [33]}]). "[p.5]" after a named page is a page of the same file; anything else in brackets is left alone."""
    lectures: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    last = ""
    for inner in _BRACKET.findall(text or ""):
        for group in inner.split(";"):
            g = group.replace("⭐", "").strip()
            m = _LECTURE.match(g)
            if m and m.group(3) and not _TIME.sub("", m.group(3)).strip(" ,–-"):     # nothing but times after it
                for tm in _TIME.finditer(m.group(3)):
                    lectures.append({"l": int(m.group(1) or 0), "part": int(m.group(2)), "t": _secs(tm.group(1)),
                                     "t2": _secs(tm.group(2)) if tm.group(2) else None})
                continue
            m = _PAGES.match(g)
            if m:
                name = m.group(1).strip(" ,") or last
                nums = _page_list(m.group(2))
                if name and nums:
                    pages.append({"name": name, "pages": nums})
                    last = name
    return lectures, pages


def _words(s: str) -> list[str]:
    return re.findall(r"[^\W\d_]+|\d+", (s or "").lower())


def _matches(label: str, name: str) -> bool:
    """Does a file named ``name`` answer to the label a citation gives it ("Week 1" for "MATH_250_Week 1.pdf", "W1"
    for "Week01_Student.pdf", "Revision" for "Revision MTv1.pdf")? Its words one after the other in the name: a
    number the same number, a word the start of a word."""
    def words(s: str) -> list[str]:
        s = re.sub(r"\.(?:pdf|pptx?|docx?)$", "", s, flags=re.I)
        return [x for w in _words(s) for x in re.findall(r"[a-z]+|\d+", w)]      # "week01" → "week", "01"

    def same(w: str, x: str) -> bool:
        if w.isdigit() or x.isdigit():
            return w.isdigit() and x.isdigit() and int(w) == int(x)
        return w.startswith(x)
    want, have = words(label), words(name)
    return bool(want) and any(all(same(have[i + j], x) for j, x in enumerate(want))
                              for i in range(len(have) - len(want) + 1))


def find_file(files: list[dict[str, Any]], label: str) -> Optional[dict[str, Any]]:
    """The course file a citation's label names: its own name first, else the shortest name that answers to it."""
    low = label.strip().lower()
    for f in files:
        name = (f.get("file_name") or f.get("title") or "").lower()
        if low in (name, re.sub(r"\.[a-z0-9]+$", "", name)):
            return f
    fits = [f for f in files if _matches(label, f.get("file_name") or f.get("title") or "")]
    return min(fits, key=lambda f: len(f.get("file_name") or f.get("title") or "")) if fits else None


# ------------------------------------------------------------------ the material
def _course_files(lib: Any, course_id: str) -> list[dict[str, Any]]:
    """The course's downloaded files the AI may read (never one that lists students)."""
    from .materials import left_out

    out = []
    for m in lib.materials(course_id):
        if not m.get("local_path") or left_out(lib, m["resource_id"], m.get("local_path") or ""):
            continue
        out.append(m)
    return out


def _is_pdf(m: dict[str, Any]) -> bool:
    path = m.get("local_path") or ""
    return str(path).lower().endswith(".pdf") and os.path.isfile(path)


class _Lectures:
    """Class days' compact text (compact_day), each loaded once."""

    def __init__(self, lib: Any, course_id: str) -> None:
        self.lib, self.course_id = lib, course_id
        self._days: dict[str, tuple[str, str, Any, list, dict]] = {}

    def day(self, day_key: str) -> Optional[tuple[str, str, Any, list, dict]]:
        """(its heading, its text, its course, recordings, transcripts), or None when it isn't transcribed."""
        if day_key not in self._days:
            from . import slidepages
            from .outputs.ai_copy import compact_day
            from .studypack import _lecture

            course, recs, trans, _ = _lecture(self.lib, self.course_id, day_key)
            # (its screens by the course file's page they show, never by their number: slidepages)
            names = slidepages.names(self.lib, self.course_id, [r.delivery_id for r in recs or []])
            text = compact_day(course, recs, trans, names=names) if course is not None and recs and trans else ""
            if not text:
                return None
            head = text.split("\n", 1)[0]
            self._days[day_key] = (head, text, course, recs, trans)
        return self._days.get(day_key)

    def part_of(self, rec: Any) -> int:
        """A recording's part number in its class day (as the transcripts cite it)."""
        from .outputs.markdown import part_views

        d = self.day(rec.day_key)
        if d is None:
            return 0
        return next((p.index for p in part_views(d[3], d[4]) if p.rec.delivery_id == rec.delivery_id), 0)


def _near(text: str, quote: str) -> Optional[float]:
    """The time of the paragraph of a lecture passage nearest the words picked (search.overlap), if any matches."""
    from .search import overlap

    lines = [ln for ln in text.split("\n") if re.match(rf"\[{_TS}\]", ln)]
    if not lines or not quote.strip():
        return None
    try:
        scores = overlap(quote, lines)
    except Exception:  # noqa: BLE001 - its middle then
        return None
    best = max(range(len(lines)), key=lambda i: scores[i])
    if not scores[best]:
        return None
    return _secs(re.match(rf"\[({_TS})\]", lines[best]).group(1))


def _passage(lectures: _Lectures, day_key: str, part: int, a: float, b: Optional[float], quote: str) -> str:
    """The lines of a lecture between ``a`` and ``b`` seconds of ``part`` (0: every part); a long one only around
    the paragraph that matches the words picked best (its start when none does), at most PASSAGE_CHARS."""
    from .studypack import _slice

    d = lectures.day(day_key)
    if d is None:
        return ""
    text = _slice(d[1], part, a, b).strip()
    if len(text) > PASSAGE_CHARS:
        at = _near(text, quote)
        at = a if at is None else at
        text = _slice(d[1], part, max(0.0, at - AROUND_S), at + AROUND_S).strip()
    if len(text) > PASSAGE_CHARS:
        text = text[:PASSAGE_CHARS].rsplit("\n", 1)[0] + "\n…"
    return text if re.search(rf"\[{_TS}\]", text) else ""


def _clock(s: float) -> str:
    s = int(round(s))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"


def _day_date(day_key: str) -> Optional[dt.date]:
    try:
        return dt.date.fromisoformat(day_key.split("|")[1])
    except (IndexError, ValueError):
        return None


def _plain(quote: str) -> str:
    """The words picked without their citations and formula signs (for the search)."""
    s = _BRACKET.sub(" ", quote or "")
    return " ".join(re.sub(r"[$\\{}^_]", " ", s).split())


def gather(lib: Any, course_id: str, quote: str, days: list[str] = (), topic: Optional[dict[str, Any]] = None,
           facts: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """What a Teach me this request reads: {"pages": [{"id", "name", "page", "text", "pdf", "cited"}], "passages":
    [{"day_key", "part", "from", "to", "text"}], "how": "refs" (its citations), "topic" (a cheatsheet topic's sources),
    "search" or "" (nothing found), "l_map": {its L number: the day}}. ``days``: the chat's class days in order (its
    L1, L2, …); ``topic`` and ``facts``: a cheatsheet topic and what the sheet was made from (its F1, L1 references):
    its sources go too when the words cite something (a selection with its Taught in line keeps its lecture minutes)."""
    files = _course_files(lib, course_id)
    by_id = {m["resource_id"]: m for m in files}
    lectures = _Lectures(lib, course_id)
    days = list(days or [])
    want_pages: list[tuple[dict[str, Any], int, bool, int]] = []      # (file, page, cited, its neighbours each side)
    want_spans: list[tuple[str, int, float, Optional[float]]] = []
    l_map: dict[int, str] = {}
    how = ""
    lect_refs, page_refs = parse_refs(quote)
    for r in page_refs:
        f = find_file(files, r["name"])
        if f is None:
            continue
        for p in r["pages"]:
            want_pages.append((f, p, True, AROUND_PAGES))
    for r in lect_refs:
        day = days[r["l"] - 1] if r["l"] and 0 < r["l"] <= len(days) else days[0] if not r["l"] and len(days) == 1 else None
        if day is None:
            continue
        if r["l"]:
            l_map[r["l"]] = day
        b = r["t2"] if r["t2"] is not None else r["t"]
        want_spans.append((day, r["part"], max(0.0, r["t"] - AROUND_S), b + AROUND_S))
    if want_pages or want_spans:
        how = "refs"
    if topic and facts:          # a cheatsheet's topic: the sources its topic list keeps (also when the words picked
        fs = {f["ref"]: f for f in facts.get("files") or []}       # cite pages: its Taught in line, say)
        ls = {x["ref"]: x for x in facts.get("lectures") or []}
        src = topic.get("sources") or {}
        for s in src.get("files") or []:
            f = by_id.get((fs.get(s.get("ref")) or {}).get("id", ""))
            if f is not None and s.get("pages"):
                a, b = int(s["pages"][0]), int(s["pages"][-1])
                want_pages += [(f, p, True, 0) for p in range(a, min(b, a + RANGE_PAGES - 1) + 1)]
        for s in src.get("lectures") or []:
            x = ls.get(s.get("ref"))
            if x:
                want_spans.append((x["day_key"], int(s.get("part") or 0), float(s.get("from") or 0),
                                   None if s.get("to") is None else float(s["to"])))
        how = how or ("topic" if want_pages or want_spans else "")
    if not want_pages and not want_spans and _plain(quote):        # nothing cited: what the search finds best
        from .search import passages as found

        try:
            hits = found(lib, _plain(quote)[:600], course_id)
        except Exception:  # noqa: BLE001 - nothing found then
            log.debug("Teach me this: the search failed", exc_info=True)
            hits = []
        pages = [h for h, _, _ in hits if h.kind == "file" and h.field == "body" and h.ref in by_id][:2]
        talks = [h for h, _, _ in hits if h.kind == "lecture"][:FOUND - len(pages)]
        for h in pages:
            want_pages.append((by_id[h.ref], int(h.sub), True, 0))
        for h in talks:
            rec = lib.get_recording(h.ref)
            part = lectures.part_of(rec) if rec is not None else 0
            if part:
                at = float(h.sub or 0)
                want_spans.append((rec.day_key, part, max(0.0, at - AROUND_S), at + AROUND_S))
        how = "search" if want_pages or want_spans else ""

    # the pages: the cited ones with their neighbours (a search's page alone), the cited first when there are many
    texts: dict[str, list[str]] = {}
    picked: dict[tuple[str, int], tuple[dict[str, Any], int, bool]] = {}
    for f, p, cited, around in want_pages:
        for q in range(p - around, p + around + 1):
            key = (f["resource_id"], q)
            if q >= 1:                      # (a page cited and next to another cited one: cited)
                picked[key] = (f, q, (q == p and cited) or (key in picked and picked[key][2]))
    chosen = list(picked.values())
    if len(chosen) > MOST_PAGES:                     # too many: the cited pages that match the words picked best
        chosen = _best_pages(lib, chosen, quote, texts)
    pages_out = []
    for f, p, cited in chosen:
        if f["resource_id"] not in texts:
            texts[f["resource_id"]] = lib.material_pages(f["resource_id"])
        pages = texts[f["resource_id"]]
        if not 1 <= p <= len(pages):
            continue
        text = " ".join((pages[p - 1] or "").split())
        pages_out.append({"id": f["resource_id"], "name": f.get("file_name") or f.get("title") or "", "page": p,
                          "text": text[:PAGE_CHARS] + (" …" if len(text) > PAGE_CHARS else ""),
                          "pdf": f["local_path"] if _is_pdf(f) else "", "cited": cited})

    # the passages: spans of one part that overlap become one
    spans: list[list[Any]] = []
    for day, part, a, b in sorted(want_spans, key=lambda x: (x[0], x[1], x[2])):
        if spans and spans[-1][0] == day and spans[-1][1] == part and spans[-1][3] is not None \
                and a <= spans[-1][3] + 30:
            spans[-1][3] = None if b is None else max(spans[-1][3], b)
            continue
        spans.append([day, part, a, b])
    passages_out = []
    for day, part, a, b in spans[:MOST_PASSAGES]:
        text = _passage(lectures, day, part, a, b, _plain(quote))
        if text:                                 # (its times as it goes: a long one was cut to the stretch that matters)
            times = [_secs(x) for x in re.findall(rf"^\[({_TS})\]", text, flags=re.M)]
            passages_out.append({"day_key": day, "part": part, "from": min(times, default=a),
                                 "to": max(times, default=b if b is not None else a), "text": text})
    return {"pages": pages_out, "passages": passages_out, "how": how if pages_out or passages_out else "",
            "l_map": l_map}


def _best_pages(lib: Any, chosen: list[tuple[dict[str, Any], int, bool]], quote: str,
                texts: dict[str, list[str]]) -> list[tuple[dict[str, Any], int, bool]]:
    """MOST_PAGES of the pages, the cited ones first and among them those whose text has more of the words picked,
    kept in their order."""
    from .search import overlap

    for f, _, _ in chosen:
        if f["resource_id"] not in texts:
            texts[f["resource_id"]] = lib.material_pages(f["resource_id"])
    page_text = [(texts[f["resource_id"]][p - 1] if 1 <= p <= len(texts[f["resource_id"]]) else "") for f, p, _ in chosen]
    try:
        scores = overlap(_plain(quote), page_text) if _plain(quote) else [0.0] * len(chosen)
    except Exception:  # noqa: BLE001 - in their order then
        scores = [0.0] * len(chosen)
    rank = sorted(range(len(chosen)), key=lambda i: (not chosen[i][2], -scores[i], i))[:MOST_PAGES]
    return [chosen[i] for i in sorted(rank)]


# ------------------------------------------------------------------ the request
def day_order(material: dict[str, Any]) -> list[str]:
    """The class days of the passages in lecture order (the teach chat's L1, L2, …)."""
    keys = list(dict.fromkeys(x["day_key"] for x in material["passages"]))
    return sorted(keys, key=lambda k: (str(_day_date(k) or ""), k))


def material_text(lib: Any, course_id: str, material: dict[str, Any]) -> str:
    """The material as the AI reads it: the pages' text under [file p.N], then the lecture passages under their
    lecture's heading (with L1, L2, … when there are several)."""
    lectures = _Lectures(lib, course_id)
    order = day_order(material)
    out: list[str] = []
    if material["pages"]:
        out.append("=== COURSE FILE PAGES ===")
        for p in material["pages"]:
            out.append(f"\n[{p['name']} p.{p['page']}]\n{p['text'] or '(no text on this page: see its picture)'}")
    if material["passages"]:
        out.append("\n=== LECTURE EXCERPTS ===")
        for n, key in enumerate(order, 1):
            d = lectures.day(key)
            head = d[0] if d else f"# {key}"
            if len(order) > 1:
                head = head.replace("# ", f"# L{n} · ", 1)
            out.append("\n" + head)
            for x in (x for x in material["passages"] if x["day_key"] == key):
                out.append(x["text"])
    return "\n".join(out).strip()


def renumber(quote: str, l_map: dict[int, str], order: list[str]) -> str:
    """The words picked with their lecture citations in the teach chat's own numbering ("[L9 P2 31:23]" becomes
    "[P2 31:23]" when it has one lecture, "[L2 P2 31:23]" when that lecture is its second)."""
    if not l_map:
        return quote

    def one(m: re.Match) -> str:
        day = l_map.get(int(m.group(1)))
        if day is None or day not in order:
            return m.group(0)
        return "" if len(order) == 1 else f"L{order.index(day) + 1} "
    return re.sub(r"\bL(\d+)\s+(?=P(?:art)?\s*\d)", one, quote)


def system_prompt(n_days: int, material: str) -> str:
    from .outputs.ai_copy import SCREEN_LINES_NAMED

    cite = "[L1 P2 05:10] (lecture, part, time)" if n_days > 1 else "[P2 14:05] (part, time)"
    return SYSTEM.format(screens=SCREEN_LINES_NAMED, cite=cite) + "\n\n" + (
        material or "(No material was found for it: say so, then teach it from general knowledge, clearly labelled as "
                    "such.)")


def sources(material: dict[str, Any]) -> list[dict[str, Any]]:
    """What the request reads, for the dialog: each file with its pages, each lecture passage with its day and time."""
    out: list[dict[str, Any]] = []
    for p in material["pages"]:
        prev = out[-1] if out and out[-1]["kind"] == "page" and out[-1]["id"] == p["id"] else None
        if prev is not None and prev["pages"][-1] == p["page"] - 1:
            prev["pages"].append(p["page"])
            prev["picture"] = prev["picture"] or bool(p["pdf"] and p["cited"])
            continue
        out.append({"kind": "page", "id": p["id"], "name": p["name"], "pages": [p["page"]],
                    "picture": bool(p["pdf"] and p["cited"])})
    for s in out:
        a, b = s["pages"][0], s["pages"][-1]
        s["label"] = t("{file}, page {page}", file=s["name"], page=a) if a == b \
            else t("{file}, pages {first}–{last}", file=s["name"], first=a, last=b)
    for x in material["passages"]:
        d = _day_date(x["day_key"])
        span = f"{_clock(x['from'])}–{_clock(x['to'])}" if x["to"] is not None and x["to"] > x["from"] else _clock(x["from"])
        out.append({"kind": "lecture", "day_key": x["day_key"], "part": x["part"], "t": x["from"],
                    "label": t("Lecture of {day}, part {part}, {time}", day=date_short(d) if d else x["day_key"],
                               part=x["part"] or 1, time=span)})
    return out


def pictures(material: dict[str, Any], can: bool) -> list[list[Any]]:
    """The cited pages that go as pictures too: [[label, pdf, page]] (none when the AI reads text only)."""
    if not can:
        return []
    out = [[f"[{p['name']} p.{p['page']}]", p["pdf"], p["page"]] for p in material["pages"] if p["pdf"] and p["cited"]]
    return out[:MOST_PICTURES]


def build(lib: Any, course_id: str, quote: str, days: list[str] = (), topic: Optional[dict[str, Any]] = None,
          facts: Optional[dict[str, Any]] = None, can_pictures: bool = True) -> dict[str, Any]:
    """Everything a Teach me this chat starts with: {"system", "pictures", "days" (its class days, L1, L2, …),
    "question" (the student's first message, in the language shown), "sources", "how", "tokens" (what its first
    question reads, about)}."""
    quote = (quote or "").strip()
    if len(quote) > QUOTE_CHARS:
        quote = quote[:QUOTE_CHARS].rsplit(" ", 1)[0] + " …"
    material = gather(lib, course_id, quote, days, topic, facts)
    order = day_order(material)
    system = system_prompt(len(order), material_text(lib, course_id, material))
    question = t("Teach me this from zero, step by step: {quote}", quote=renumber(quote, material["l_map"], order))
    pics = pictures(material, can_pictures)
    per = ai.chars_per_token()
    tokens = ai.text_tokens(system + question, per) + ai.PROMPT_OVERHEAD + len(pics) * ai.IMAGE_TOKENS
    return {"system": system, "pictures": pics, "days": order, "question": question, "sources": sources(material),
            "how": material["how"], "tokens": tokens, "output": OUTPUT_TOKENS}
