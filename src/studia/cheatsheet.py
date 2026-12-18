"""Cheatsheets: what the student would look up while solving the problems the files and lectures they pick lead to
(formulas, rules, conditions, standard methods), on A4 pages in three columns (two for a midterm), grouped by topic, what
the lecturer stressed first, with when each one applies, maths drawn by KaTeX; no explanations or worked examples (that
is the study pack). Shown in the app and saved as HTML and as a PDF (the study pack's printing: Edge headless, or Qt
WebEngine on Linux without it).

Stages (each one's output is saved with the plan, so a stopped sheet resumes where it stopped):
  gather   - the picked files and lectures (studypack.gather), no AI
  topics   - the topics, the items each one must hold (about entry_target of them) and the pages and lecture passages it
             is taught in (AI, JSON): the list the finished sheet is checked against
  entries  - the entries of a few topics at a time, written from those topics' own material (AI, JSON, two requests
             at once, each saved when it is done), with pictures of its pages whose text says little (a slide's
             formulas or circuit as a picture: sheet_pictures, within SHEET_PICTURES_MAX for the sheet)
  check    - code drops empty and duplicate entries and formulas it can't read; what the list names and no entry
             holds is asked for once more (AI, one request, only when something is missing)
  assemble - the document (HTML) and its PDF, in <course>/Cheatsheets

A cheatsheet is a plan of kind "sheet" (plans.PlanRunner runs it), so the plan list, events, stop and resume are the
plans'; the material chooser (studypack.options), its page's document (studypack.shown_body) and its PDF
(studypack.make_pdf) are the study pack's.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Optional

from . import aiwait
from .cancel import Cancelled
from .doclang import code, date_text, day_text, language_of, span_title, word, writing_in
from .i18n import N_, t, tn
from .notices import ALERTS_JSON
from .outputs.prompts import written_in

STAGES = [("gather", N_("Reading the course material")), ("topics", N_("Listing the formulas and concepts")),
          ("entries", N_("Writing the entries")), ("check", N_("Checking that nothing is missing")),
          ("assemble", N_("Laying out your cheatsheet"))]
LABELS = dict(STAGES)
MAX_TOPICS = 40
MAX_ITEMS = 40                # per topic
WEEK_ENTRIES = 20             # entries a sheet aims at per week, up to three weeks (entry_target)
MIDTERM_ENTRIES = 60          # two pages hold about this many to 80
FINAL_ENTRIES = 100
BATCH_CHARS = 34_000          # material one entries request is written from (~10k tokens)
BATCH_TOPICS = 6              # topics in one entries request
PARALLEL = 2                  # entries requests at once
KINDS = ("formula", "definition", "rule", "method", "unit", "concept")
TAGS = {"definition": "Def", "rule": "Rule", "method": "Method", "unit": "Unit", "concept": "Idea"}

SYSTEM = ("You are an experienced university lecturer making a cheatsheet for a student: a compact reference of "
          "what they would look up while solving this exam's problems, built only on the material you are given, in "
          "its notation. Its words are plain and exact, like a good tutor's margin "
          "notes: no filler, no em dashes. You answer with the JSON asked for, maths in LaTeX, and never ask "
          "questions. " + ALERTS_JSON)


def _str(v: Any, limit: int = 400) -> str:
    return " ".join(str(v or "").split())[:limit]


def _norm(s: Any) -> str:
    return re.sub(r"[\W_]+", "", str(s or "").lower())


# ------------------------------------------------------------------ topics (AI)
def entry_target(facts: dict[str, Any]) -> int:
    """About how many entries the sheet should have: 20 a week up to three weeks, then slower (a midterm of seven
    weeks: 76, two pages), at most FINAL_ENTRIES."""
    n = max(1, len(facts.get("weeks") or []))
    return min(FINAL_ENTRIES, WEEK_ENTRIES * n if n <= 3 else MIDTERM_ENTRIES + 4 * (n - 3))


def topics_prompt(facts: dict[str, Any]) -> str:
    from .memory import in_prompt
    from .stressed import pack_block
    from .studypack import _terms

    return f"""TASK: List everything that belongs on a cheatsheet for the course material below ({facts['span']}): a compact reference a student uses to revise and to solve the course's problems.{in_prompt(facts)}
Answer with one JSON object:
{{"title": "a short title naming the topics (not the course code)",
 "topics": [{{"id": "t1", "title": "…", "items": ["Ohm's law", "voltage divider", "…"],
   "sources": {{"files": [{{"ref": "F1", "pages": [3, 9]}}], "lectures": [{{"ref": "L1", "part": 1, "from": "12:00", "to": "41:30"}}]}}}}]}}
Rules:
- Choose by one question: would the student look this up while solving the problems this exam can ask? The problems are the ones the lecturer points to, the class examples and activities, the exercises. Put in the formulas, rules, conditions, standard methods and tables those problems need, each named in a few words, each item once.
- Leave out what those problems don't use: lists of symbols or notation, how to wire or use instruments, what earlier weeks or courses already taught (unless a problem here needs it), history, and what every student of the course knows (basic algebra, SI prefixes). Nothing outside the material.
- About {entry_target(facts)} items in all. Fewer when the problems need fewer. Two forms of one formula are one item.
- Order: the topics the lecturer stressed or tied to an exam first, then the others in the course's order; 2-15 topics, and in each the item needed most often first.
- "sources": the file pages ([first, last]) and lecture passages (part, from–to as m:ss or h:mm:ss) each topic is taught in. Use only the references (F…, L…) listed below.
- Titles and items in {facts.get('language') or 'English'}.{_terms(facts)}
{pack_block(facts)}
=== COURSE MATERIAL ===
{facts['pack']}"""


def clean_topics(raw: Any, facts: dict[str, Any]) -> dict[str, Any]:
    """The AI's list, checked: topics with a title and at least one item, items named once in the whole sheet, known
    references only (studypack.clean_sources), at most MAX_TOPICS topics of MAX_ITEMS items. A list far over what was
    asked for (twice entry_target, at least 60) loses the last items of its longest topics."""
    from .studypack import clean_sources

    if not isinstance(raw, dict):
        raw = {}
    topics, seen = [], set()
    for x in raw.get("topics") or []:
        if not isinstance(x, dict) or not _str(x.get("title")) or len(topics) >= MAX_TOPICS:
            continue
        items = []
        for it in x.get("items") or []:
            name = _str(it.get("name") if isinstance(it, dict) else it, 120)
            if name and _norm(name) and _norm(name) not in seen:
                seen.add(_norm(name))
                items.append(name)
        if items:
            topics.append({"id": f"t{len(topics) + 1}", "title": _str(x.get("title"), 100), "items": items[:MAX_ITEMS],
                           "sources": clean_sources(x.get("sources"), facts)})
    if not topics:
        raise RuntimeError(t("The AI found nothing to put on the cheatsheet. Try again."))
    most = max(60, 2 * entry_target(facts))
    for _ in range(sum(len(tp["items"]) for tp in topics) - most):
        max(topics, key=lambda tp: len(tp["items"]))["items"].pop()
    return {"title": _str(raw.get("title"), 140) or span_title(facts), "topics": topics,
            "language": facts.get("language") or "", "taught_in": facts.get("taught_in") or ""}


# ------------------------------------------------------------------ entries (AI)
def merge_sources(topics: list[dict[str, Any]]) -> dict[str, list]:
    """The sources of several topics as one: the page ranges of a file joined, each lecture passage once."""
    ranges: dict[str, list[list[int]]] = {}
    for tp in topics:
        for s in tp["sources"]["files"]:
            ranges.setdefault(s["ref"], []).append(list(s["pages"]))
    files = []
    for ref, rs in ranges.items():
        joined: list[list[int]] = []
        for a, b in sorted(rs):
            if joined and a <= joined[-1][1] + 1:
                joined[-1][1] = max(joined[-1][1], b)
            else:
                joined.append([a, b])
        files += [{"ref": ref, "pages": r} for r in joined]
    lectures, seen = [], set()
    for tp in topics:
        for s in tp["sources"]["lectures"]:
            key = (s["ref"], s["part"], s["from"], s["to"])
            if key not in seen:
                seen.add(key)
                lectures.append(s)
    return {"files": files, "lectures": lectures}


def material(lib: Any, course_id: str, facts: dict[str, Any], topics: list[dict[str, Any]]) -> str:
    """The pages and lecture passages some topics are taught in (the gathered material when they name none)."""
    from .studypack import chapter_material

    return chapter_material(lib, course_id, facts, {"sources": merge_sources(topics)})


# ------------------------------------------------------------------ the pages that are pictures (EE slides' formulas)
SHEET_PICTURES = 8            # pictures one entries request reads at most (~800 tokens each)
SHEET_PICTURES_MAX = 40       # and the whole sheet (shared by its requests)
SHORT_PAGE = 200              # a page with less text than this (its title, a few labels) says the rest in pictures
BARE_PAGE = 80                # one with less than this (its title only) says all of it in pictures: read first
_WORKED = re.compile(r"^\W*(?:examples?|örnek\w*|exercises?|alıştırma\w*|problems?|questions?|soru\w*|quiz\w*|"
                     r"homework|ödev\w*)\b", re.I)


def _order(label: str) -> tuple[Any, ...]:
    """A picture's place in the material: "[F2 p.13]" after "[F2 p.9]", "[L1 part 2, slide 4]" after the files'."""
    return tuple(int(x) if x.isdigit() else x for x in re.findall(r"\d+|[A-Z]", label))


def _spread(items: list[Any], k: int) -> list[Any]:
    """``k`` of ``items`` spread over all of them (in their order)."""
    if k <= 0:
        return []
    if len(items) <= k:
        return list(items)
    return [items[int((i + 0.5) * len(items) / k)] for i in range(k)]


def _topic_pictures(lib: Any, facts: dict[str, Any], tp: dict[str, Any], texts: dict[str, list[str]],
                    seen: set[str]) -> list[list[tuple[str, Any]]]:
    """A topic's pages whose text says little, as (label, what to draw), best first: the ones that teach with their
    title only (all of it is pictures), the ones that teach with a few words more, worked examples. Of a slide built
    up step by step (the same text on pages in a row) only its last, complete page. The slides captured in its
    lecture passages only when its files have none (a topic taught only in class)."""
    from . import store

    files = {f["ref"]: f for f in facts["files"]}
    lectures = {x["ref"]: x for x in facts["lectures"]}
    bare: list[tuple[str, Any]] = []
    teach: list[tuple[str, Any]] = []
    worked: list[tuple[str, Any]] = []

    def add(label: str, what: Any, text: str) -> None:
        seen.add(label)
        (worked if _WORKED.match(text) else bare if len(text) < BARE_PAGE else teach).append((label, what))
    for s in tp["sources"]["files"]:
        f = files.get(s["ref"]) or {}
        if not f.get("pdf") or not f.get("path") or not Path(f["path"]).is_file():
            continue
        if f["id"] not in texts:
            texts[f["id"]] = [" ".join((p or "").split()) for p in lib.material_pages(f["id"])]
        pages = texts[f["id"]]
        a, b = s["pages"]
        for n in range(a, min(b, len(pages)) + 1):
            text, label = pages[n - 1], f"[{f['ref']} p.{n}]"
            if len(text) >= SHORT_PAGE or label in seen or ("pictures" in f and n not in f["pictures"]):
                continue
            if n < b and n < len(pages) and pages[n] == text:
                continue                    # the next page is the same slide with more of it shown
            add(label, (Path(f["path"]), n), text)
    if bare or teach or worked:
        return [bare, teach, worked]
    for s in tp["sources"]["lectures"]:
        x = lectures.get(s["ref"]) or {}
        for part in x.get("parts") or []:
            if s["part"] and part["part"] != s["part"]:
                continue
            screens = (store.load_screens(part["delivery_id"]) or {}).get("screens") or {}
            shown: set[int] = set()
            for sl in store.load_slides(part["delivery_id"]):
                label = f"[{x['ref']} part {part['part']}, slide {sl.index}]"
                if sl.index in shown or label in seen or not sl.path or not Path(sl.path).is_file():
                    continue
                if sl.end < (s["from"] or 0) - 30 or (s["to"] is not None and sl.t > s["to"] + 30):
                    continue
                text = " ".join(str((screens.get(str(sl.index)) or {}).get("text") or "").split())
                if len(text) >= SHORT_PAGE:
                    continue
                shown.add(sl.index)
                add(label, Path(sl.path), text)
    return [bare, teach, worked]


def sheet_pictures(lib: Any, facts: dict[str, Any], topics: list[dict[str, Any]],
                   most: int = SHEET_PICTURES) -> list[tuple[str, Path]]:
    """The pages of these topics' material whose text says little, as pictures for the entries' writer (EE slides
    hold their formulas, circuits and tables as pictures the text never has): at most ``most``, shared out among the
    topics and spread over each one's pages. [("[F1 p.23]", picture)]"""
    from .materials import page_image
    from .studypack import PICTURE_WIDTH

    texts: dict[str, list[str]] = {}
    seen: set[str] = set()
    lists = [_topic_pictures(lib, facts, tp, texts, seen) for tp in topics]
    sizes = [sum(len(x) for x in kinds) for kinds in lists]
    quota, left = [0] * len(lists), most
    while left > 0 and any(q < n for q, n in zip(quota, sizes)):
        for i, n in enumerate(sizes):
            if left > 0 and quota[i] < n:
                quota[i] += 1
                left -= 1
    out: list[tuple[str, Path]] = []
    for kinds, q in zip(lists, quota):
        chosen: list[tuple[str, Any]] = []
        for pages in kinds:                     # the best kind first, each spread over the topic's pages
            chosen += _spread(pages, q - len(chosen))
        for label, what in sorted(chosen, key=lambda c: _order(c[0])):
            if isinstance(what, Path):
                out.append((label, what))
                continue
            try:
                img = page_image(what[0], what[1], width=PICTURE_WIDTH)
            except Exception:  # noqa: BLE001 - a page that can't be drawn: written from its text
                img = None
            if img:
                out.append((label, Path(img)))
    return out


def ask_with_pictures(prompt: str, pictures: list[dict[str, Any]], *, model: str, effort: str,
                      cancel: Optional[threading.Event]) -> tuple[Any, dict]:
    """ai.ask_json with pictures after the prompt (the same answer read, asked once more when it isn't JSON)."""
    from .ai import ai_name, one_shot, parse_json

    content = [{"type": "text", "text": prompt}, *pictures]
    res = one_shot(SYSTEM, content, model, effort, cancel, None, 900)
    data = parse_json(res["text"])
    if data is None:
        again = one_shot(SYSTEM, [{"type": "text", "text": prompt + "\n\nReply with the JSON object only."},
                                  *pictures], model, effort, cancel, None, 900)
        for k, v in (again.get("usage") or {}).items():
            if isinstance(v, (int, float)):
                res["usage"][k] = res["usage"].get(k, 0) + v
        data = parse_json(again["text"])
        if data is None:
            raise RuntimeError(t("{ai}'s answer could not be read (it was not valid JSON). Try again.", ai=ai_name()))
    return data, res


def make_batches(sizes: list[int], limit: int = BATCH_CHARS, most: int = BATCH_TOPICS) -> list[list[int]]:
    """Consecutive topics (their material ``sizes``) in groups of at most ``most`` with about ``limit`` characters."""
    out: list[list[int]] = []
    cur: list[int] = []
    size = 0
    for i, n in enumerate(sizes):
        if cur and (size + n > limit or len(cur) >= most):
            out.append(cur)
            cur, size = [], 0
        cur.append(i)
        size += n
    if cur:
        out.append(cur)
    return out


_FORMAT = """Answer with one JSON object:
{"topics": [{"id": "t1", "entries": [
  {"kind": "formula", "name": "Voltage divider", "tex": "v_2 = \\\\frac{R_2}{R_1 + R_2}\\\\,v_s", "text": "",
   "where": [{"sym": "v_s", "means": "source voltage (V)"}], "when": "R_1 and R_2 in series, no load on $v_2$", "covers": ["voltage divider"]},
  {"kind": "method", "name": "Nodal analysis", "tex": "", "text": "1) pick a reference node 2) KCL at each other node 3) solve $G\\\\mathbf{v} = \\\\mathbf{i}$", "where": [], "when": "", "covers": ["nodal analysis"]}]}]}
Rules:
- kind: "formula", "definition", "rule" (a theorem, law, property or identity), "method" (a standard procedure), "unit" (a unit, constant or conversion) or "concept" (a key idea in one line).
- name: what it is, in at most 6 words.
- tex: the formula in LaTeX without dollars ("" if there is none). Related forms may share one entry with \\\\begin{aligned}…\\\\end{aligned}; matrices with pmatrix or bmatrix, piecewise definitions with cases, units upright (\\\\,\\\\mathrm{V}, \\\\Omega).
- text: at most 25 plain words, maths in $...$, only what the formula doesn't already say ("" if nothing). A definition: the definition itself. A method: its steps as "1) … 2) … 3) …" (at most 5).
- where: the symbols of tex a student could misread, each with its meaning and unit (sym in LaTeX without dollars; means is plain text of at most 12 words with any maths, units like $\\\\Omega$ too, in $...$), at most 4. A symbol is explained once on the whole sheet: not again in later entries. [] when none.
- when: only a condition under which it holds or is used, without "if", starting in lowercase but keeping names and abbreviations as they are written (RC, RL, RLC, DC, KCL, Thevenin), e.g. "$\\\\alpha > \\\\omega_0$", "no load on the output", "source-free RL circuit"; "" if none. Never a remark or a description.
- covers: the items of the list above that this entry holds, written exactly as in the list.
- Every entry has a name and a tex or a text. No two entries the same, nor one that only says another's formula again. No explanations, derivations or worked examples.
- Before you answer, compare your entries with each other: the same quantity has the same sign, direction, unit and condition everywhere. Where two disagree, work it out from the material and correct the wrong one; where the sign depends on a convention (passive sign, reference direction), say which in "when".
- The material's notation; every backslash doubled as JSON needs."""


def entries_prompt(sheet: dict[str, Any], topics: list[dict[str, Any]], mat: str, span: str,
                   missing: Optional[dict[str, list[str]]] = None, pictures: Optional[list[str]] = None) -> str:
    if missing:
        head = (f'TASK: These items are missing from the cheatsheet "{sheet["title"]}" ({span}). Write the entries '
                "that hold them, from the course material below (nothing else: the rest is already there).\n"
                + "\n".join(f"{tp['id']} · {tp['title']}: {'; '.join(missing[tp['id']])}"
                            for tp in topics if missing.get(tp["id"])))
    else:
        head = (f'TASK: Write the entries of these topics of the cheatsheet "{sheet["title"]}" ({span}), from their '
                "course material below. A cheatsheet is a compact reference for revising and solving the course's "
                "problems: formulas and short statements only.\nTopics, each with the items it must hold:\n"
                + "\n".join(f"{tp['id']} · {tp['title']}: {'; '.join(tp['items'])}" for tp in topics)
                + "\nEvery item must be in an entry of its topic, and nothing else goes on the sheet: no symbol lists, no "
                  "instrument wiring, no basics of earlier weeks. One entry may hold two items that belong together.")
    if pictures:
        head += ("\nThe pages of this material whose text says little are attached as pictures, labelled "
                 + ", ".join(pictures) + ": their formulas, circuits and tables are not in the text below. Read them "
                 "and put what they hold on the sheet like the text's, in their notation (a worked example's numbers "
                 "are not entries).")
    return (f"{head}\n{_FORMAT}\n- {written_in(sheet.get('language', ''), sheet.get('taught_in', ''))}\n\n"
            f"=== THE COURSE MATERIAL OF THESE TOPICS ===\n{mat}")


_CONTROL = {9: "\\t", 12: "\\f", 8: "\\b", 13: "\\r"}      # "\t", "\f"… JSON read where LaTeX meant \times, \frac
_BAD_TEX = re.compile(r"\\(?:begin|end)\{document\}|\\(?:input|include|write|def|newcommand|renewcommand|href|url)"
                      r"(?![A-Za-z])|\$")


def balanced(tex: str) -> bool:
    """Braces, \\begin/\\end and \\left/\\right that close: a formula KaTeX can read as a whole."""
    depth = 0
    for m in re.finditer(r"\\.|[{}]", tex):
        if m.group(0) == "{":
            depth += 1
        elif m.group(0) == "}":
            depth -= 1
            if depth < 0:
                return False
    if depth:
        return False
    if sorted(re.findall(r"\\begin\{([\w*]+)\}", tex)) != sorted(re.findall(r"\\end\{([\w*]+)\}", tex)):
        return False
    return len(re.findall(r"\\left(?![A-Za-z])", tex)) == len(re.findall(r"\\right(?![A-Za-z])", tex))


def clean_tex(v: Any) -> str:
    """A formula as LaTeX without its dollars; "" when there is none or it can't be drawn as a whole."""
    s = str(v or "").translate(_CONTROL).strip()
    for _ in range(2):
        for a, b in (("$$", "$$"), ("\\[", "\\]"), ("\\(", "\\)"), ("$", "$")):
            if s.startswith(a) and s.endswith(b) and len(s) > len(a) + len(b):
                s = s[len(a):-len(b)].strip()
    s = re.sub(r"^\\displaystyle\s*", "", s)
    # a new row that starts with "[" ("\\ [LC] = s^2") is read by KaTeX as a row gap ("\\[4pt]"): keep it a bracket
    s = re.sub(r"(?<!\\)((?:\\\\)+)(\s*)\[(?!\s*-?[\d.]+\s*(?:pt|em|ex|mm|cm|in|mu|px|bp)\s*\])", r"\1{}\2[", s)
    if not s or len(s) > 900 or _BAD_TEX.search(s) or not balanced(s):
        return ""
    return s


_BARE_TEX = re.compile(r"(?:\\[A-Za-z]+(?:\{[^{}$]*\})*(?:[_^](?:\{[^{}$]*\}|[A-Za-z0-9]))*)+")


_DOLLAR = re.compile(r"(?<!\\)\$")


def _cut(s: str, limit: int) -> str:
    """``s`` in at most ``limit`` characters: all of it when it fits, else cut before the word or the formula the
    limit falls in, with "…" (a formula cut in half would print as its LaTeX)."""
    if len(s) <= limit:
        return s
    end = limit - 1
    dollars = [m.start() for m in _DOLLAR.finditer(s, 0, end)]
    if len(dollars) % 2:                                 # inside a formula: before it
        end = dollars[-1]
    elif not s[end].isspace():                           # inside a word: before it
        end = max(0, s.rfind(" ", 0, end)) or end
    out = s[:end].rstrip(" ,;:(")
    return out + "…" if out else _DOLLAR.sub("", s[:limit - 1]) + "…"     # (one formula longer than it all)


def _line(v: Any, limit: int) -> str:
    """A short text with $...$ maths in at most ``limit`` characters (see :func:`_cut`): its control characters as
    the backslashes they were, dollars that pair up, and LaTeX written outside a formula ("resistance (\\Omega)")
    made one."""
    from .studypack import _MATH

    s = _str(str(v or "").translate(_CONTROL), 10 ** 6)
    if len(_DOLLAR.findall(s)) % 2:
        s = _DOLLAR.sub("", s)                          # a formula that doesn't close: its text, not a broken one
    s = _cut(s, limit)
    if "\\" not in s:
        return s
    bare = lambda part: _BARE_TEX.sub(lambda m: f"\\({m.group(0)}\\)", part)   # noqa: E731
    out, i = [], 0
    for m in _MATH.finditer(s):
        out += [bare(s[i:m.start()]), m.group(0)]
        i = m.end()
    return "".join(out) + bare(s[i:])


def clean_entry(e: Any) -> Optional[dict[str, Any]]:
    """One entry as the AI wrote it, checked; None when it is empty (no name, or neither formula nor text)."""
    if not isinstance(e, dict):
        return None
    covers = [_str(c, 120) for c in (e.get("covers") if isinstance(e.get("covers"), list) else []) if _str(c)][:12]
    tex, text = clean_tex(e.get("tex")), _line(e.get("text"), 320)
    name = _line(e.get("name"), 90) or (covers[0] if covers else "")
    if not name or not (tex or text):
        return None
    kind = str(e.get("kind", "")).strip().lower()
    kind = kind if kind in KINDS else "formula" if tex else "concept"
    where = []
    for w in e.get("where") if isinstance(e.get("where"), list) else []:
        if isinstance(w, dict):
            sym, means = w.get("sym") or w.get("symbol"), w.get("means") or w.get("meaning")
        elif isinstance(w, (list, tuple)) and len(w) == 2:
            sym, means = w
        else:
            sym, _, means = str(w).partition(":")
        sym, means = clean_tex(sym), _line(means, 160)      # (a unit like ($\mathrm{V}$) is 14 of them)
        if sym and means and len(where) < 8:
            where.append({"sym": sym, "means": means})
    when = re.sub(r"^(?:if|when|only if|valid if|valid when)\s+", "", _line(e.get("when"), 200), flags=re.I)
    return {"kind": kind, "name": name, "tex": tex, "text": text, "where": where, "when": when, "covers": covers}


def _key(e: dict[str, Any]) -> str:
    """What makes two entries the same: their formula (spacing and braces around one character ignored), else their
    name and text."""
    if e["tex"]:
        tex = re.sub(r"\s+|\\[,;:! ]|\\left(?![A-Za-z])|\\right(?![A-Za-z])|\\displaystyle", "", e["tex"])
        return "T" + re.sub(r"([_^])\{(\w)\}", r"\1\2", tex)
    return "X" + _norm(e["name"]) + "|" + _norm(e["text"])


def clean_entries(raw: Any, topics: list[dict[str, Any]], seen: set[str], stats: dict[str, int]) -> dict[str, list]:
    """The entries the AI wrote for ``topics``: {topic id: [entry]}, each checked (clean_entry); entries already on
    the sheet (``seen``, updated) and empty ones are dropped and counted in ``stats``. An entry filed under a topic
    that was not asked for goes to the first one."""
    ids = {tp["id"] for tp in topics}
    out: dict[str, list] = {tp["id"]: [] for tp in topics}
    groups = raw.get("topics") if isinstance(raw, dict) else raw
    for g in groups if isinstance(groups, list) else []:
        if not isinstance(g, dict):
            continue
        tid = str(g.get("id", "")).strip()
        tid = tid if tid in ids else topics[0]["id"]
        for e in g.get("entries") if isinstance(g.get("entries"), list) else []:
            ok = clean_entry(e)
            if ok is None:
                stats["empty"] = stats.get("empty", 0) + 1
                continue
            k = _key(ok)
            if k in seen:
                stats["duplicates"] = stats.get("duplicates", 0) + 1
                continue
            seen.add(k)
            out[tid].append(ok)
    return out


def missing_items(topics: list[dict[str, Any]], entries: dict[str, list]) -> dict[str, list[str]]:
    """The items of the list no entry holds (by what the entries say they cover, or their names): {topic id: [item]}."""
    keys = {k for es in entries.values() for e in es for k in [_norm(c) for c in e["covers"]] + [_norm(e["name"])] if k}

    def held(item: str) -> bool:
        k = _norm(item)
        return any(k == x or (len(k) >= 5 and k in x) or (len(x) >= 5 and x in k) for x in keys)

    out = {tp["id"]: [i for i in tp["items"] if not held(i)] for tp in topics}
    return {k: v for k, v in out.items() if v}


# ------------------------------------------------------------------ the document
CSS_FILE = Path(__file__).resolve().parent / "web" / "cheatsheet.css"
_SHORT = re.compile(r"\\(?:frac|dfrac|tfrac|sum|prod|int|iint|oint|lim|begin|binom|over|underbrace|overbrace|sqrt\{.{10,})")
# A formula too wide for its column is made smaller, down to 70%; one that would need more is broken over lines after
# its = and + (KaTeX's own break points: class cs-wrap) at its size, and only a piece still too wide is made smaller,
# down to 55%. Nothing is cut off. (web/cheatsheet.js fit() is the same for the app's page.)
FIT_JS = ("(function(){function fit(){document.querySelectorAll('.cs-doc .cs-tex, .cs-doc .cs-x').forEach(function(el){"
          "el.style.fontSize='';el.classList.remove('cs-wrap');var w=el.clientWidth,s=el.scrollWidth;if(!w||s<=w+1)"
          "return;if(100*w/s<70&&el.classList.contains('cs-tex')){el.classList.add('cs-wrap');s=el.scrollWidth;"
          "if(s<=w+1)return;}el.style.fontSize=Math.max(55,Math.floor(100*w/s))+'%';});}fit();"
          "if(document.fonts&&document.fonts.ready)document.fonts.ready.then(fit);window.StudiaSheetFit=fit;})();")


# How a sheet is drawn: raised when the code draws it differently (entry_html, document_body), as changes of the
# stylesheet and of FIT_JS are seen by themselves. A finished sheet laid out with another is laid out again from its
# saved data, no AI, before its PDF is opened or saved (studypack.make_pdf).
LAYOUT = 6           # 2 (4.0): conditions keep their names, wide formulas are broken over lines instead of cut;
                     # 3 (4.0): a formula keeps the punctuation after it on its line;
                     # 4 (4.1.2): the words IEUStudia writes and the dates in the sheet's language, <html lang>
                     # (doclang.writing_in);
                     # 5 (4.3): where each topic was taught under its heading (not on paper), a star on the topics
                     # the lecturer stressed, and math.js's copying of formulas as TeX in the file;
                     # 6 (5.0): a unit in brackets kept with its word, KaTeX inside the file (no katex folder)


def layout() -> str:
    return f"{LAYOUT}-{hashlib.sha1(CSS_FILE.read_bytes() + FIT_JS.encode()).hexdigest()[:12]}"


def _esc(s: Any) -> str:
    return html.escape(str(s or ""), quote=False)


def _rich(text: str) -> str:
    """A short text: escaped, **bold** and *italic*, its $...$ formulas as written (KaTeX draws them)."""
    from .studypack import _MATH, _inline

    keep: list[str] = []

    def hold(m: re.Match) -> str:
        keep.append(m.group(0))
        return f"\x00{len(keep) - 1}\x00"

    return _keep_units(_inline(_MATH.sub(hold, text.replace("\x00", "")), keep))


# a unit in brackets after its word ("resistance ($\Omega$)", "power (W)", "time (s)"): kept on one line with the
# word, as the column is narrow and a line broke between "(" and "Ω)"
_UNIT = re.compile(r"([^\s<>()]+)\s+(\(⁠?(?:\$[^$<>\n]{1,60}\$|\\\([^<>\n]{1,60}?\\\)|[^()\s<>$⁠]{1,16})"
                   r"⁠?\))(?![^<]*>)")


def _keep_units(text: str) -> str:
    return _UNIT.sub(r'<span class="cs-nb">\1 \2</span>', text)


# a condition that starts with one of these words reads on after "if" in lowercase ("Series RLC circuit" → "if series
# RLC circuit"); any other capital stays: a name ("Thevenin resistance", "Bayes' theorem") or a symbol ("A is
# invertible")
_COMMON_START = set("""series parallel source-free no not all each every both any either the an linear nonlinear ideal
    initial steady small large constant zero finite infinite for in at on with without under after before between using
    only one two three several independent dependent discrete continuous mutually positive negative real complex square
    sinusoidal natural forced open short first second higher lower low high equal same different given known there its
    this these those sum product""".split())


def _condition(when: str) -> str:
    m = re.match(r"([A-Z][a-z]+(?:-[a-z]+)*)(?![\w'’])", when)
    return when[0].lower() + when[1:] if m and m.group(1).lower() in _COMMON_START else when


def entry_html(e: dict[str, Any], explained: Optional[set[str]] = None) -> str:
    """One entry: its kind (not for a formula), name, formula (in the line when it is short), text, symbols and
    conditions. A symbol already ``explained`` (by an entry before it in its topic) is not explained again."""
    tag = word(TAGS[e["kind"]]) if e["kind"] in TAGS else None
    explained = set() if explained is None else explained
    where = [w for w in e["where"] if re.sub(r"\s+", "", w["sym"]) not in explained]
    explained.update(re.sub(r"\s+", "", w["sym"]) for w in where)
    when = _condition(e["when"])
    inline = e["tex"] and len(e["tex"]) <= 34 and not _SHORT.search(e["tex"])
    out = [f'<div class="cs-e cs-{e["kind"]}"><div class="cs-h">'
           + (f'<i class="cs-k">{tag}</i>' if tag else "") + f'<b class="cs-n">{_rich(e["name"])}</b>'
           + (f' <span class="cs-x">\\({_esc(e["tex"])}\\)</span>' if inline else "") + "</div>"]
    if e["tex"] and not inline:
        out.append(f'<div class="cs-tex">\\[{_esc(e["tex"])}\\]</div>')
    if e["text"]:
        out.append(f'<div class="cs-t">{_rich(e["text"])}</div>')
    if where:
        out.append('<div class="cs-w">' + " · ".join(f'<span>\\({_esc(w["sym"])}\\) {_rich(w["means"])}</span>'
                                                      for w in where) + "</div>")
    if when:
        out.append(f'<div class="cs-if"><b>{word("if")}</b> {_rich(when)}</div>')
    return "".join(out) + "</div>"


def material_line(meta: dict[str, Any]) -> str:
    """What the sheet was made from, short: the weeks, the files (the first few by name) and the lectures' dates."""
    files = [f["name"] for f in meta.get("files") or []]
    days = [day_text(x["date"]) for x in meta.get("lectures") or []]
    parts = [meta["span"]]
    if files:
        names = ", ".join(files[:5])
        parts.append(word("{list} and {n} more files", list=names, n=len(files) - 5) if len(files) > 5 else names)
    if days:
        names = ", ".join(days[:8])
        names = word("{list} and {n} more", list=names, n=len(days) - 8) if len(days) > 8 else names
        parts.append(word("lecture {list}" if len(days) == 1 else "lectures {list}", list=names))
    return " · ".join(parts)


# ------------------------------------------------------------------ where each topic was taught (no AI)
SHORT_DAY = 0.6               # a class day whose transcribed recording is under this share of the course's usual day
                              # is incomplete: a topic not heard in it may still have been taught
USUAL_DAYS = 5                # class days of a kind needed for "the course's usual day"


def _own_days(d: Optional[dict[str, Any]]) -> dict[Any, list[dict[str, Any]]]:
    """The student's own section's recorded class days of a course (its course_detail), by week number."""
    out: dict[Any, list[dict[str, Any]]] = {}
    for w in (d or {}).get("weeks") or []:
        for day in w.get("days") or []:
            if day.get("mine") is not False and not day.get("live") and (day.get("duration_s") or 0) > 0:
                out.setdefault(w.get("no"), []).append(day)
    return out


def _usual_days(lib: Any, settings: Any, course_id: str) -> tuple[Callable[[str, str], float], dict[str, Any]]:
    """The course's usual class day in seconds, as ``usual(kind, date)`` ("lecture", …; 0 for none): from the
    lengths of the student's own section's days of that kind, when there are USUAL_DAYS of them or more, the median of
    that weekday's days when it has two or more (2 hours on Monday and Wednesday, 1 on Friday: a Friday is whole at
    1 hour), else of all of them (taught.usual_lengths, as the Exam room judges a day); and the course_detail it was
    worked out from ({} when it can't be read: nothing is said about the topic's lectures then)."""
    from .taught import usual_lengths
    from .views import course_detail

    try:
        d = course_detail(lib, settings, course_id) or {}
    except Exception:  # noqa: BLE001 - nothing is said about incomplete days then
        return (lambda kind, day: 0.0), {}
    rows = [(str(day["date"]), float(day["duration_s"]), str(day["day_key"]).rsplit("|", 1)[-1])
            for days in _own_days(d).values() for day in days]
    return usual_lengths(rows, least=USUAL_DAYS), d


def _heard_s(lib: Any, x: dict[str, Any]) -> float:
    """How much of a gathered lecture was transcribed, in seconds (its parts' recordings)."""
    total = 0.0
    for p in x.get("parts") or []:
        rec = lib.get_recording(p.get("delivery_id") or "")
        total += float(getattr(rec, "duration_s", 0) or 0)
    return total


def _lecture_note(lib: Any, facts: dict[str, Any], weeks: set, usual: Callable[[str, str], float],
                  d: dict[str, Any]) -> tuple[str, str]:
    """What a topic with no lecture passage says about its weeks' lectures (week by week: one week the sheet read
    whole doesn't speak for another): ("unheard", "") when every own-section class day recorded in each of its weeks
    was read whole by the sheet (in its lectures, not cut to an excerpt, not left out) and is at least SHORT_DAY of the
    course's usual day for its kind and weekday (_usual_days); else the first day that keeps it from saying so:
    ("incomplete", day) for a recording too short
    (what was transcribed of a day it read, the whole recording of one it didn't; or a course with no usual day yet),
    ("unread", day) for one the sheet didn't read whole (not transcribed, not picked, cut or left out); ("", "") when a
    week had no recorded class day of the student's section (nothing is claimed about it) or the course can't be
    read."""
    read = {x["day_key"]: x for x in facts.get("lectures") or []}
    partly = set(facts.get("cut") or []) | set(facts.get("left_out") or [])
    own = _own_days(d)
    gaps: list[tuple[str, str]] = []
    whole = bool(d)
    for w in sorted(weeks):
        days = own.get(w) or []
        if not days:
            whole = False
        for day in days:
            x = read.get(day["day_key"])
            kind = str(day["day_key"]).rsplit("|", 1)[-1]
            heard = _heard_s(lib, x) if x else float(day["duration_s"])
            length = usual(kind, day["date"])
            if length and heard < SHORT_DAY * length:
                gaps.append((day["date"], "incomplete"))    # (reading it whole wouldn't make it whole)
            elif x is None or x.get("ref") in partly:
                gaps.append((day["date"], "unread"))
            elif not length:
                gaps.append((day["date"], "incomplete"))    # (a course without a usual day yet: "unheard" isn't claimed)
    if gaps:
        day, note = min(gaps)
        return note, day
    return ("unheard", "") if whole else ("", "")


def _passage_has(m: dict[str, Any], x: dict[str, Any], s: dict[str, Any]) -> bool:
    """Is the stressed moment ``m`` said in the lecture passage ``s`` (of the gathered lecture ``x``)?"""
    if m.get("day_key") != x["day_key"] or (s.get("part") and s["part"] != m.get("part")):
        return False
    t0 = float(s.get("from") or 0)
    t1 = s.get("to")
    return t0 - 30 <= float(m.get("t") or 0) <= (float(t1) + 30 if t1 is not None else 1e12)


def taught_in(lib: Any, settings: Any, facts: dict[str, Any], sheet: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Where each topic of a sheet was taught, from the sources its topic list keeps (no AI; sheets made before
    4.3 too): {topic id: {"files": [{"id", "name", "pages"}], "lectures": [{"day_key", "date", "part", "parts",
    "from", "to"}], "stressed": [the stressed.py moments said in those passages that stand out (TOP_SCORE), best
    first], "note", "day"}}. A topic with no
    lecture passage (_lecture_note): "unheard" when the sheet read each of its weeks' own-section lectures whole and
    they were recorded whole, "incomplete" (and the first such ``day``) when one of them is under SHORT_DAY of the
    course's usual day, "unread" (and the day) when the sheet didn't read one of them whole (not transcribed, not
    picked, cut or left out); no note when the sheet read no lecture of its weeks (nothing to say about them)."""
    from .stressed import TOP_SCORE, course_items

    cid = (facts.get("course") or {}).get("id") or ""
    files = {f["ref"]: f for f in facts.get("files") or []}
    lectures = {x["ref"]: x for x in facts.get("lectures") or []}
    try:                    # (a weak cue this lecturer says all the time doesn't stand out: no star for it)
        moments = [m for m in course_items(lib, cid) if m.get("kind") != "not_needed"
                   and float(m.get("score") or 1) >= TOP_SCORE] if cid else []
    except Exception:  # noqa: BLE001 - a sheet without stars is still a sheet
        moments = []
    usual: Optional[Callable[[str, str], float]] = None
    detail: dict[str, Any] = {}
    out: dict[str, dict[str, Any]] = {}
    for tp in sheet.get("topics") or []:
        src = tp.get("sources") or {}
        fs = [{"id": files[s["ref"]].get("id", ""), "name": files[s["ref"]].get("name", ""), "pages": list(s["pages"])}
              for s in src.get("files") or [] if s.get("ref") in files and s.get("pages")]
        ls, said = [], []
        for s in src.get("lectures") or []:
            x = lectures.get(s.get("ref"))
            if not x:
                continue
            ls.append({"day_key": x["day_key"], "date": x["date"], "part": s.get("part") or 0,
                       "parts": len(x.get("parts") or []), "from": s.get("from") or 0, "to": s.get("to")})
            said += [m for m in moments if _passage_has(m, x, s) and m not in said]
        note, day = "", ""
        if not ls:
            weeks = {files[s["ref"]].get("week") for s in src.get("files") or [] if s.get("ref") in files} - {None}
            if any(x.get("week") in weeks for x in [*(facts.get("lectures") or []), *(facts.get("days_missing") or [])]):
                if usual is None:
                    usual, detail = _usual_days(lib, settings, cid)
                note, day = _lecture_note(lib, facts, weeks, usual, detail)
        said.sort(key=lambda m: -float(m.get("score") or 1))
        out[tp["id"]] = {"files": fs, "lectures": ls, "note": note, "day": day,
                         "stressed": [{k: m.get(k) for k in ("day_key", "part", "t", "ts", "text", "kind", "score")}
                                      for m in said]}
    return out


def _taught(s: Any, facts: dict[str, Any], sheet: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """taught_in, or nothing when a sheet's saved data can't be read for it (the sheet shows without those lines)."""
    try:
        return taught_in(s.lib, s.settings, facts, sheet)
    except Exception:  # noqa: BLE001 - a sheet without its Taught in lines is still a sheet
        import logging

        logging.getLogger("studia").warning("Where the cheatsheet's topics were taught could not be worked out",
                                            exc_info=True)
        return {}


def _short_name(name: str, course: str) -> str:
    """A course file's name as the sheet shows it: without its extension and its course code ("EEE 215 Week 5
    v3.pdf" → "Week 5 v3")."""
    stem = re.sub(r"\.(?:pdf|pptx?|docx?|txt|md)$", "", name or "", flags=re.I).strip()
    chunks = re.findall(r"[^\W\d_]+|\d+", (course or "").split(" · ")[0])
    short = re.sub(r"^" + r"[\s_-]*".join(map(re.escape, chunks)) + r"[\s_-]+", "", stem, flags=re.I) if chunks else stem
    # (what is left must still name the file: "EEE242_03" stays itself, not "03")
    return short if len(re.sub(r"[\W\d_]", "", short)) >= 3 else stem or name


def _clock(s: Any) -> str:
    """A time in a lecture part, short: "4:10", "44:37", "1:02:05"."""
    from .outputs.common import format_ts

    ts = format_ts(float(s or 0))
    return ts[1:] if len(ts) == 5 and ts[0] == "0" else ts


def taught_html(info: dict[str, Any], meta: dict[str, Any], app: bool = False) -> str:
    """A topic's "Taught in" line under its heading: its pages and lecture passages (in the app buttons that open
    the page or the moment; in the file text, left out on paper), what the lecturer stressed in them, or that it was
    not heard in the recorded lectures / that a recording of its week is incomplete / that the sheet didn't read a
    lecture of its week in full."""
    cid = meta.get("course_id") or ""
    parts: list[str] = []

    def ref(label: str, cite: str, act: str, title: str, data: dict[str, Any]) -> str:
        if not app:
            return f'<span class="cs-ref">{_esc(label)}</span>'
        attrs = "".join(f' data-{k}="{html.escape(str(v))}"' for k, v in data.items())
        return (f'<button type="button" class="cs-ref" data-act="{act}"{attrs} data-cite="{html.escape(cite)}" '
                f'title="{html.escape(title)}">{_esc(label)}</button>')
    for f in info.get("files") or []:
        a, b = f["pages"][0], f["pages"][-1]
        pages = f"p.{a}" if a == b else f"p.{a}–{b}"
        parts.append(ref(f"{_short_name(f['name'], meta.get('course', ''))} {pages}", f"{f['name']} {pages}", "pr-page",
                         word("Open {name} at page {page}", name=f["name"], page=a),
                         {"cid": cid, "id": f["id"], "page": a}))
    for x in info.get("lectures") or []:
        label = day_text(x["date"])
        if x["part"] and x.get("parts", 1) > 1:
            label += ", " + word("part {n}", n=x["part"])
        span = ""
        if x.get("to") is not None:
            span = f"{_clock(x['from'])}–{_clock(x['to'])}"
        elif x.get("from"):
            span = word("from {time}", time=_clock(x["from"]))
        cite = f"{word('lecture {list}', list=date_text(x['date']))}, {word('part {n}', n=x['part'] or 1)}" + (f", {span}" if span else "")
        parts.append(ref(f"{label} {span}".strip(), cite, "pr-moment",
                         word("Open the lecture at {time}", time=_clock(x["from"])),
                         {"day": x["day_key"], "part": x["part"] or 1, "t": round(float(x["from"] or 0))}))
    said = info.get("stressed") or []
    if said and app:
        m = said[0]
        parts.append(f'<button type="button" class="cs-ref cs-said" data-act="pr-moment" data-day="{html.escape(str(m["day_key"]))}" '
                     f'data-part="{m["part"]}" data-t="{round(float(m["t"] or 0))}" title="{html.escape(chr(8220) + str(m["text"])[:300] + chr(8221))}">'
                     f'★ {word("stressed in class")}</button>')
    if info.get("note") == "unheard":
        parts.append(f'<span class="cs-unheard">{word("not heard in the recorded lectures")}</span>')
    elif info.get("note") == "incomplete":
        parts.append(f'<span class="cs-gap">{word("the recording of {day} is incomplete", day=day_text(info["day"]))}</span>')
    elif info.get("note") == "unread":
        parts.append(f'<span class="cs-gap">{word("the lecture of {day} wasn't read in full", day=day_text(info["day"]))}</span>')
    if not parts:
        return ""
    return f'<div class="cs-src"><span class="cs-src-k">{word("Taught in")}</span> {" · ".join(parts)}</div>'


def document_body(sheet: dict[str, Any], entries: dict[str, list], meta: dict[str, Any], app: bool = False) -> str:
    """The sheet: a title line (course, title, material, date), then its topics in order, each a heading and its
    entries (a heading is kept with its first entry: never alone at the foot of a column). The words IEUStudia writes
    in it are in the sheet's language (``meta["language"]``, doclang.writing_in). ``meta["taught"]``: where each
    topic was taught (taught_in): a line under its heading (``app``: buttons that open the page or the moment) and a
    star when the lecturer stressed it."""
    with writing_in(meta.get("language", "")):
        return _document_body(sheet, entries, meta, app)


def _document_body(sheet: dict[str, Any], entries: dict[str, list], meta: dict[str, Any], app: bool = False) -> str:
    out = [f'<header class="cs-head"><div class="cs-title"><span class="cs-course">{_esc(meta["course"])}</span>'
           f'<span class="cs-kind">{word("Cheatsheet")}</span><b>{_esc(sheet["title"])}</b></div>'
           f'<div class="cs-meta">{_esc(material_line(meta))} · {_esc(meta["date"])}</div></header><div class="cs-cols">']
    n = 0
    taught = meta.get("taught") or {}
    for tp in sheet["topics"]:
        es = entries.get(tp["id"]) or []
        if not es:
            continue
        n += 1
        explained: set[str] = set()                       # symbols are explained once per topic
        info = taught.get(tp["id"]) or {}
        said = info.get("stressed") or []
        star = (f'<span class="cs-star" title="{html.escape(word("stressed in class"))}">★</span>' if said else "")
        out.append(f'<section class="cs-topic{" cs-stressed" if said else ""}" id="{tp["id"]}"><div class="cs-keep">'
                   f'<h2><span class="n">{n}</span>{_esc(tp["title"])}{star}</h2>{taught_html(info, meta, app) if info else ""}'
                   f'{entry_html(es[0], explained)}</div>'
                   f'{"".join(entry_html(e, explained) for e in es[1:])}</section>')
    return "".join(out) + "</div>"


def document_html(body: str, title: str, folder: Optional[Path] = None, language: str = "") -> str:
    """The sheet as a page of its own (the file and the PDF): A4 in three columns, KaTeX (written into the page when
    it is kept, ``folder`` given, so it works anywhere with nothing beside it; else the app's), and formulas too wide for their column made smaller (the page
    is laid out at the PDF's width, so what fits on screen fits on paper). ``language``: the sheet's."""
    from .outputs.mathmd import katex_tags

    css = CSS_FILE.read_text(encoding="utf-8")
    return (f'<!doctype html><html lang="{code(language)}"><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
            f'<style>{css}</style></head><body class="cs-page"><article class="cs-doc">{body}</article>'
            f"{katex_tags(folder)}<script>{FIT_JS}</script></body></html>")


def meta_of(facts: dict[str, Any], made: Optional[dt.date] = None) -> dict[str, Any]:
    """What the title line says, in the sheet's language: its weeks and the day it was made."""
    c = facts["course"]
    language = language_of(facts)
    with writing_in(language):
        return {"course": " · ".join(x for x in (c.get("code"), c.get("name")) if x), "course_id": c.get("id") or "",
                "span": span_title(facts),
                "files": facts["files"], "lectures": facts["lectures"], "date": date_text(made or dt.date.today()),
                "language": language}


def files_for(s: Any, plan: dict[str, Any], title: str, data: Optional[dict[str, Any]] = None) -> tuple[Path, Path]:
    """Where a cheatsheet's files go: <course>/Cheatsheets/<date> - <title>.html and .pdf (studypack.file_stem: with
    ``data``, a name no other cheatsheet has, kept there)."""
    from .outputs.writer import course_dir
    from .studypack import file_stem

    course = s.lib.get_course(plan["course_id"])
    folder = course_dir(s.output_root, course, s.lib.courses(True)) / "Cheatsheets"
    stem = file_stem(plan, title, folder, (".html", ".pdf"), data)
    return folder / f"{stem}.html", folder / f"{stem}.pdf"


def pdf_pages(pdf: Path) -> int:
    try:
        import pypdfium2 as pdfium

        from .materials import PDFIUM_LOCK

        with PDFIUM_LOCK:
            doc = pdfium.PdfDocument(str(pdf))
            try:
                return len(doc)
            finally:
                doc.close()
    except Exception:  # noqa: BLE001 - only shown as a number
        return 0


def assemble(s: Any, plan: dict[str, Any], sheet: dict[str, Any], facts: dict[str, Any],
             entries: dict[str, list], checks: dict[str, Any], data: Optional[dict[str, Any]] = None,
             made: Optional[dt.date] = None) -> dict[str, Any]:
    """Write the document and its PDF; the result the app shows. ``made``: the day it says it was made (today)."""
    from .studypack import _print_to, _write

    made = made or dt.date.today()
    html_path, pdf_path = files_for(s, plan, sheet["title"], data)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    meta = meta_of(facts, made)
    meta["taught"] = _taught(s, facts, sheet)
    _write(html_path, document_html(document_body(sheet, entries, meta), sheet["title"], html_path.parent,
                                    meta["language"]))
    pdf_ok = False
    try:
        pdf_ok = _print_to(html_path, pdf_path) and pdf_path.is_file()
    except Exception:  # noqa: BLE001 - the sheet is still shown in the app
        import logging

        logging.getLogger("studia").warning("The cheatsheet's PDF could not be made", exc_info=True)
    shown = [tp for tp in sheet["topics"] if entries.get(tp["id"])]
    return {"kind": "sheet", "title": sheet["title"], "file": str(html_path), "pdf": str(pdf_path) if pdf_ok else "",
            "pages": pdf_pages(pdf_path) if pdf_ok else 0, "layout": layout(), "made": made.isoformat(),
            "topics": [{"id": tp["id"], "title": tp["title"], "entries": len(entries[tp["id"]])} for tp in shown],
            "entries": sum(len(v) for v in entries.values()), "items": sum(len(tp["items"]) for tp in sheet["topics"]),
            "uncovered": [i for v in (checks.get("missing") or {}).values() for i in v],
            "repaired": checks.get("repaired", 0), "duplicates": checks.get("duplicates", 0),
            "empty": checks.get("empty", 0), "files": len(facts["files"]), "lectures": len(facts["lectures"]),
            "cut": facts.get("cut") or [], "files_cut": facts.get("files_cut") or [],
            "materials_missing": facts["materials_missing"], "days_missing": facts["days_missing"]}


def shown_body(s: Any, plan: dict[str, Any]) -> str:
    """The sheet's body for the app's page (the same HTML as its file; where each topic was taught as buttons that
    open the page or the moment)."""
    from .studypack import made_on

    data = plan.get("data") or {}
    sheet, facts = data.get("topics"), data.get("gather")
    if not sheet or not facts:
        return ""
    meta = meta_of(facts, made_on(plan))
    meta["taught"] = _taught(s, facts, sheet)
    return document_body(sheet, _all_entries(data), meta, app=True)


def _all_entries(data: dict[str, Any]) -> dict[str, list]:
    """The entries of every batch and of the repair, by topic, in the list's order."""
    out: dict[str, list] = {tp["id"]: [] for tp in (data.get("topics") or {}).get("topics", [])}
    for part in [*(data.get("entries") or {}).values(), (data.get("check") or {}).get("entries") or {}]:
        for tid, es in part.items():
            out.setdefault(tid, []).extend(es)
    return out


# ------------------------------------------------------------------ the stages (run by plans.PlanRunner)
def run(runner: Any, plan: dict[str, Any], scope: Any, data: dict[str, Any], usage: dict[str, Any], model: str,
        cancel: threading.Event) -> None:
    """Build (or resume) the cheatsheet ``plan``; every finished stage and batch is saved at once."""
    from .ai import PLAN_AIS, ask_json, provider
    from .plans import model_shown
    from .studypack import _level, _usage_add, gather, picture_blocks

    pid, s = plan["id"], runner._s
    level = _level(scope, s.settings)
    shown = model_shown(model, level)       # "GPT-6.1-Sol · High", "Sonnet · Low"
    lock = threading.Lock()

    def stage(name: str, progress: float, message: str = "") -> None:
        s.lib.update_plan(pid, status="running", stage=name, progress=round(progress, 3),
                          message=message or t(LABELS[name]) + "…")
        runner._emit(pid)

    def save(**more: Any) -> None:
        with lock:
            s.lib.update_plan(pid, data=data, usage=usage, **more)

    def check() -> None:
        if cancel.is_set():
            raise Cancelled()

    def ask(prompt: str, pictures: Optional[list[dict[str, Any]]] = None) -> tuple[Any, dict]:
        if not pictures:
            return (runner._ask or ask_json)(SYSTEM, prompt, model=model, effort=level, cancel=cancel)
        if runner._ask is not None:              # (tests: a stand-in for the AI)
            return runner._ask(SYSTEM, prompt, model=model, effort=level, cancel=cancel, pictures=pictures)
        return ask_with_pictures(prompt, pictures, model=model, effort=level, cancel=cancel)

    def pictures_of(group: list[dict[str, Any]], most: int) -> tuple[list[dict[str, Any]], list[str]]:
        """The pages of these topics' material whose text says little, as pictures (an AI that reads them), and
        their labels for the prompt."""
        if most <= 0 or provider() not in PLAN_AIS:
            return [], []
        blocks = picture_blocks(sheet_pictures(s.lib, facts, group, most))
        return blocks, [b["text"] for b in blocks if b.get("type") == "text"]

    # gather
    if "gather" not in data:
        stage("gather", 0.02)
        data["gather"] = gather(s.lib, s.settings, plan["course_id"], scope)
        save()
    facts = data["gather"]
    if not facts["files"] and not facts["lectures"]:
        raise RuntimeError(t("None of the picked files is on this PC and none of the lectures is transcribed yet."))
    check()
    # topics: what the sheet must hold
    if "topics" not in data:
        stage("topics", 0.06, t("Listing the formulas and concepts ({model})…", model=shown))
        raw, res = ask(topics_prompt(facts))
        _usage_add(usage, "topics", res)
        data["topics"] = clean_topics(raw, facts)
        save(title=data["topics"]["title"])
    sheet = data["topics"]
    topics = sheet["topics"]
    check()
    # entries, a few topics at a time
    if "batches" not in data:
        sizes = [len(material(s.lib, plan["course_id"], facts, [tp])) if tp["sources"]["files"] or
                 tp["sources"]["lectures"] else 4_000 for tp in topics]
        data["batches"] = [[topics[i]["id"] for i in b] for b in make_batches(sizes)]
        save()
    batches: list[list[str]] = data["batches"]
    done: dict[str, dict[str, list]] = data.setdefault("entries", {})
    stats: dict[str, Any] = data.setdefault("checks", {})
    seen = {_key(e) for part in done.values() for es in part.values() for e in es}
    left = [i for i in range(len(batches)) if str(i) not in done]
    by_id = {tp["id"]: tp for tp in topics}
    if left:
        def progress() -> None:
            stage("entries", 0.2 + 0.6 * len(done) / len(batches),
                  t("Writing the entries ({model})…", model=shown) if len(batches) == 1 else
                  t("Writing the entries: part {n} of {total} ({model})…", n=min(len(done) + 1, len(batches)),
                    total=len(batches), model=shown))
            aiwait.of(cancel).units(len(done), len(batches), PARALLEL)      # the parts still to come (time left)

        per = min(SHEET_PICTURES, SHEET_PICTURES_MAX // len(batches))     # the sheet's pictures shared by its parts

        def write(i: int) -> tuple[int, Any, dict]:
            group = [by_id[x] for x in batches[i]]
            blocks, labels = pictures_of(group, per)
            raw, res = ask(entries_prompt(sheet, group, material(s.lib, plan["course_id"], facts, group), facts["span"],
                                          pictures=labels), blocks)
            return i, raw, res

        def keep(f: Any) -> None:
            i, raw, res = f.result()
            with lock:
                if str(i) not in done:
                    done[str(i)] = clean_entries(raw, [by_id[x] for x in batches[i]], seen, stats)
                    _usage_add(usage, "entries", res)

        progress()
        failed: Optional[BaseException] = None
        with ThreadPoolExecutor(max_workers=PARALLEL, thread_name_prefix="sheet-write") as pool:
            futures = [pool.submit(write, i) for i in left]
            try:
                for f in as_completed(futures):
                    keep(f)
                    save()
                    progress()
            except BaseException as exc:  # noqa: BLE001 - raised again below
                failed = exc
                for f in futures:
                    f.cancel()
        if failed is not None:                       # a batch that was finished meanwhile is kept
            for f in futures:
                if f.done() and not f.cancelled() and f.exception() is None:
                    keep(f)
            save()
            raise failed
    check()
    # check: what the list names and no entry holds, asked for once more
    if "check" not in data:
        missing = missing_items(topics, _all_entries(data))
        fixed: dict[str, list] = {}
        if missing:
            stage("check", 0.84, tn(sum(len(v) for v in missing.values()), "Adding {n} missing item ({model})…",
                                    "Adding {n} missing items ({model})…", model=shown))
            group = [tp for tp in topics if tp["id"] in missing]
            blocks, labels = pictures_of(group, SHEET_PICTURES // 2)
            raw, res = ask(entries_prompt(sheet, group, material(s.lib, plan["course_id"], facts, group),
                                          facts["span"], missing, labels), blocks)
            _usage_add(usage, "check", res)
            fixed = clean_entries(raw, group, seen, stats)
        data["check"] = {"entries": fixed}
        after = missing_items(topics, _all_entries(data))
        stats["repaired"] = sum(len(v) for v in missing.values()) - sum(len(v) for v in after.values())
        stats["missing"] = after
        save()
    check()
    # assemble
    stage("assemble", 0.92)
    entries = _all_entries(data)
    if not data.get("stem"):
        files_for(s, plan, sheet["title"], data)                  # its file name, kept before anything is written
        save()
    result = assemble(s, plan, sheet, facts, entries, stats, data)
    message = tn(result["entries"], "{n} entry", "{n} entries")
    if result["pages"]:
        message += " · " + tn(result["pages"], "{n} page", "{n} pages")
    save(result=result, title=result["title"], status="done", stage="done", progress=1.0, message=message)


def progress_info(data: dict[str, Any]) -> dict[str, Any]:
    """For the plan page while a sheet is being made: the stages done and its topics (written or not)."""
    topics = (data.get("topics") or {}).get("topics", [])
    written = {tid for part in (data.get("entries") or {}).values() for tid in part}
    steps = {"gather": "gather" in data, "topics": bool(topics),
             "entries": bool(data.get("batches")) and all(str(i) in (data.get("entries") or {})
                                                           for i in range(len(data["batches"]))),
             "check": "check" in data}
    return {"stages_done": [k for k, ok in steps.items() if ok],
            "chapters": [{"id": tp["id"], "title": tp["title"], "done": tp["id"] in written} for tp in topics]}


# ------------------------------------------------------------------ the cost, before it starts
def estimate(lib: Any, settings: Any, course_id: str, scope: Any) -> dict[str, Any]:
    """Roughly what a cheatsheet costs: tokens in and out, requests and time."""
    from .ai import IMAGE_TOKENS, PROMPT_OVERHEAD, chars_per_token
    from .plans import main_model
    from .studypack import _level, gather

    per = chars_per_token()
    facts = gather(lib, settings, course_id, scope)
    full = facts["full_chars"]
    batches = max(1, -(-int(full * 0.8) // BATCH_CHARS))           # pages of a file are often shared by topics
    repair = 1
    # the pages whose text says little, as pictures (at most): a PDF with pictures on its pages
    pictures = min(SHEET_PICTURES_MAX, batches * SHEET_PICTURES) if any(
        f.get("pdf") and f.get("pictures", True) for f in facts["files"]) else 0
    tokens_in = (facts["chars"] / per + PROMPT_OVERHEAD + 600) \
        + batches * (min(full, BATCH_CHARS) / per + PROMPT_OVERHEAD + 1_400) \
        + repair * (BATCH_CHARS / 2 / per + PROMPT_OVERHEAD + 1_000) + pictures * IMAGE_TOKENS
    tokens_out = 1_500 + entry_target(facts) * 175 + batches * 600 + repair * 800
    a = 2 + round(batches * 1.5 / PARALLEL) + repair
    return {"main_model": main_model(scope, settings), "effort": _level(scope, settings),
            "main_input": int(tokens_in), "main_output": int(tokens_out), "requests": 1 + batches + repair, "chapters": batches, "files": len(facts["files"]),
            "lectures": len(facts["lectures"]), "materials_missing": facts["materials_missing"],
            "days_missing": facts["days_missing"], "files_cut": facts["files_cut"],
            "language": facts["language"], "taught_in": facts["taught_in"],       # (the dialog's line)
            "minutes": t("about {a}–{b} minutes", a=a, b=a * 2)}
