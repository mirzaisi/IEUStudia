"""The chat's lookups (v501-more, the owner's list, item 16: "the tools should be generalized and usable in every kind
of thing, e.g. even to find a single video").

A chat's AI asks for one by ending its message with a block (```ieustudia {"action": "search", "query": "..."}```);
the app looks it up and sends the result as the next turn, and the answer goes on (chat.ChatService._use_tools, the
same way find_video has since w-chat). Each is read-only and built on what the app already does, without AI or the
network (find_video, YouTube, stays in chat.py):

  search     the course's lecture transcripts and files, as the question's own passages are found (knowledge.retrieve)
  files      the course's files by week, with their pages, and the student's own in this chat (views, chatfiles)
  read_page  a page or a few of a course file, or of one the student added (lib.material_pages, chatfiles)
  exam       a quiz or exam: when, the weeks and topics it covers, its share of the grade, what the lecturer said
             about it (exams, examroom)
  mistakes   the questions the student still misses in practice quizzes, their weak topics and outcomes (practice)
  taught     what a week's classes covered: the file pages shown (taught.py), what the lecturer stressed (stressed.py)

A result is short (RESULT_CHARS at most, ~700 tokens: it goes into the conversation and stays there), says what was
asked and is labelled the way the chat cites ([Week05.pdf p.12]). What the student keeps away from the AI stays away:
a file that lists students or grades (materials.left_out, chatfiles.students). Each returns (the note for the AI, a
record for the line under the answer, chatactions.js)."""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any, Optional

log = logging.getLogger("studia")

NAMES = ("find_video", "search", "files", "read_page", "exam", "mistakes", "taught")
RESULT_CHARS = 2400          # one lookup's result for the AI at most (~700 tokens)
PAGE_CHARS = 1800            # a page's text in read_page
MORE_PAGES = 2               # read_page: the pages after the first it reads at most
FILES_MOST = 40              # files listed


def _cut(text: str, most: int = RESULT_CHARS) -> str:
    return text if len(text) <= most else text[:most].rsplit("\n", 1)[0] + "\n…(cut)"


def _words(x: Any, most: int = 120) -> str:
    return " ".join(str(x or "").split())[:most]


def _int(x: Any) -> Optional[int]:
    try:
        return int(str(x).strip())
    except (TypeError, ValueError):
        return None


def _fold(name: Any) -> str:
    from .materials import _fold_name

    return _fold_name(re.sub(r"\.(pdf|pptx?|docx?|txt|md)$", "", str(name or "").strip(), flags=re.I))


def run(lib: Any, settings: Any, chat: dict[str, Any], block: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """One lookup (not find_video) for this chat: the note for its AI and the record kept with the answer."""
    action = str(block.get("action") or "")
    course_id = str(chat.get("course_id") or "")
    rec: dict[str, Any] = {"action": action}
    if not course_id:
        return f"{action}: this chat is about no course, so there is nothing to look up.", {**rec, "found": 0}
    try:
        if action == "search":
            return search(lib, course_id, block)
        if action == "files":
            return files(lib, settings, course_id, block, chat.get("id") or "")
        if action == "read_page":
            return read_page(lib, course_id, block, chat.get("id") or "")
        if action == "exam":
            return exam(lib, settings, course_id, block)
        if action == "mistakes":
            return mistakes(lib, settings, course_id, block)
        if action == "taught":
            return taught(lib, settings, course_id, block)
    except Exception as exc:  # noqa: BLE001 - said to the AI, the answer goes on
        log.warning("Lookup %s failed", action, exc_info=True)
        return f"{action}: the app could not look this up now ({type(exc).__name__}). Say so in one sentence.", \
            {**rec, "error": str(exc)[:200] or type(exc).__name__}
    return f"{action}: no such lookup.", {**rec, "found": 0}


# ------------------------------------------------------------------ search
def search(lib: Any, course_id: str, block: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    from .knowledge import retrieve

    q = _words(block.get("query") or block.get("topic"))
    rec: dict[str, Any] = {"action": "search", "query": q, "found": 0}
    if not q:
        return "search: no query was given, so nothing was searched.", rec
    text, sources = retrieve(lib, course_id, q, max_chars=RESULT_CHARS - 200, limit=4)
    if not text:
        return f"search \"{q}\": nothing in the course's lecture transcripts or files matches.", rec
    body = text.split("\n\n", 1)[1] if "\n\n" in text else text        # (without retrieve's own heading)
    rec.update(found=len(sources), sources=sources[:8])
    return _cut(f"search \"{q}\": {len(sources)} passages found by keyword search (some may be off the point; cite "
                f"the ones you use as labelled):\n\n{body}"), rec


# ------------------------------------------------------------------ files
def _course_files(lib: Any, settings: Any, course_id: str) -> list[dict[str, Any]]:
    """The course's files as the course page lists them, each once: {"id", "name", "week", "pages", "downloaded"}
    (the ones whose name says grades or a class list left out)."""
    from .materials import private_file
    from .views import course_detail

    d = course_detail(lib, settings, course_id) or {}
    out, seen = [], set()
    for w in d.get("weeks") or []:
        for u in w.get("units") or []:
            for m in u.get("materials") or []:
                if m["id"] not in seen and not m.get("gone") and not private_file(lib, m):
                    seen.add(m["id"])
                    out.append({"id": m["id"], "name": m.get("file_name") or m.get("title") or "", "week": w["no"],
                                "pages": int(m.get("pages") or 0), "downloaded": bool(m.get("downloaded"))})
    for u in d.get("general") or []:
        for m in u.get("materials") or []:
            if m["id"] not in seen and not m.get("gone") and not private_file(lib, m):
                seen.add(m["id"])
                out.append({"id": m["id"], "name": m.get("file_name") or m.get("title") or "", "week": None,
                            "pages": int(m.get("pages") or 0), "downloaded": bool(m.get("downloaded"))})
    return out


def _uploads(chat_id: str) -> list[dict[str, Any]]:
    """The files the student added to this chat that may go to the AI (not one listing students unless they said)."""
    from . import chatfiles

    if not chat_id:
        return []
    try:
        rows = chatfiles.listing(chat_id)
    except Exception:  # noqa: BLE001
        return []
    return [m for m in rows if m.get("kind") != "image" and (m.get("students_ok") or not chatfiles.students(chat_id, m))]


def files(lib: Any, settings: Any, course_id: str, block: dict[str, Any], chat_id: str = "") -> tuple[str, dict[str, Any]]:
    week = _int(block.get("week"))
    rec: dict[str, Any] = {"action": "files", "week": week, "found": 0}
    rows = [f for f in _course_files(lib, settings, course_id) if week is None or f["week"] == week]
    lines = []
    for f in rows[:FILES_MOST]:
        where = f"week {f['week']}" if f["week"] else "course-wide"
        state = f"{f['pages']} pages" if f["pages"] else "not downloaded yet" if not f["downloaded"] else "not read yet"
        lines.append(f"- {f['name']} ({where}, {state})")
    mine = _uploads(chat_id)
    if mine:
        lines.append("The student's own files in this chat:")
        lines += [f"- {m.get('name')} ({m.get('pages') or 0} pages)" for m in mine[:10]]
    rec["found"] = len(rows) + len(mine)
    if not lines:
        return (f"files{f' of week {week}' if week else ''}: the course has no files" + (" for that week." if week else ".")), rec
    head = f"files{f' of week {week}' if week else ''}: {len(rows)} course files" + \
        (f" (the first {FILES_MOST})" if len(rows) > FILES_MOST else "") + \
        ". Read one with read_page; one not downloaded can be fetched with download_files."
    return _cut(head + "\n" + "\n".join(lines)), rec


# ------------------------------------------------------------------ read_page
def _match(name: str, rows: list[dict[str, Any]], key: str = "name") -> Optional[dict[str, Any]]:
    want = _fold(name)
    if not want:
        return None
    folded = [(_fold(r.get(key)), r) for r in rows]
    return (next((r for f, r in folded if f == want), None)
            or next((r for f, r in folded if f.startswith(want) or want.startswith(f) and f), None)
            or next((r for f, r in folded if want in f), None))


def read_page(lib: Any, course_id: str, block: dict[str, Any], chat_id: str = "") -> tuple[str, dict[str, Any]]:
    from . import chatfiles
    from .materials import left_out

    name = _words(block.get("file") or block.get("name"), 160)
    first = max(1, _int(block.get("page")) or 1)
    last = _int(block.get("to")) or first
    last = min(max(first, last), first + MORE_PAGES)
    rec: dict[str, Any] = {"action": "read_page", "file": name, "page": first, "found": 0}
    if not name:
        return "read_page: no file was named. List them with files.", rec
    mats = [{"id": m["resource_id"], "name": m.get("file_name") or m.get("title") or "", "title": m.get("title") or ""}
            for m in lib.materials(course_id)]
    hit = _match(name, mats) or _match(name, mats, "title")
    pages: list[str] = []
    if hit is not None:
        if left_out(lib, hit["id"]):
            return (f"read_page \"{hit['name']}\": the app keeps this file away from the AI (it lists students or "
                    f"grades). Say so; the student can open it themselves."), {**rec, "file": hit["name"]}
        pages = lib.material_pages(hit["id"])
        label = hit["name"]
    else:
        up = _match(name, _uploads(chat_id))
        if up is None:
            names = ", ".join(m["name"] for m in mats[:15])
            return f"read_page \"{name}\": the course has no file of that name. Its files include: {names}", rec
        label = up.get("name") or name
        try:
            pages = chatfiles._pages(chatfiles.folder(chat_id) / up["id"])
        except (OSError, ValueError, KeyError):
            pages = []
    rec["file"] = label
    if not pages or not any(p.strip() for p in pages):
        return (f"read_page \"{label}\": its text is not on this PC yet (not downloaded, or a scan without text). "
                "Offer download_files for its week."), rec
    if first > len(pages):
        return f"read_page \"{label}\": it has {len(pages)} pages, so there is no page {first}.", rec
    last = min(last, len(pages))
    out, used = [], 0
    for n in range(first, last + 1):
        text = " ".join((pages[n - 1] or "").split()) or "(no text on this page: a picture or a figure)"
        piece = f"[{label} p.{n}] {text[:PAGE_CHARS]}" + ("…" if len(text) > PAGE_CHARS else "")
        if out and used + len(piece) > RESULT_CHARS * 2:
            last = n - 1
            break
        out.append(piece)
        used += len(piece)
    rec.update(found=len(out), to=last)
    return f"read_page \"{label}\" ({len(pages)} pages):\n" + "\n\n".join(out), rec


# ------------------------------------------------------------------ exam
def exam(lib: Any, settings: Any, course_id: str, block: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    from . import exams, examroom
    from .views import course_detail

    name = _words(block.get("name") or block.get("focus") or block.get("exam"))
    rec: dict[str, Any] = {"action": "exam", "name": name, "found": 0}
    d = course_detail(lib, settings, course_id)
    if d is None:
        return "exam: the course is no longer in the student's list.", rec
    rows = exams.lines(d, lib)
    e = exams.match(d, name, lib) if name else None
    if e is None:
        listed = "\n".join(rows) or "  (none announced or in the syllabus)"
        return _cut((f"exam \"{name}\": no quiz or exam of that name. " if name else "exam: ")
                    + "The course's quizzes and exams:\n" + listed), {**rec, "listed": len(rows)}
    rec.update(name=e["name"], found=1)
    out = [f"exam \"{e['name']}\":"]
    line = next((x for x in rows if x.strip().startswith(f"{e['name']}:")), "")
    if line:
        out.append(line.strip())
    on = e.get("on") or examroom.when(d, e, lib)
    left = examroom.days_left(on)
    if left is not None and left >= 0:
        out.append(f"Days left: {left} (today is {dt.date.today().isoformat()}).")
    nos = set(e.get("weeks") or [])
    for w in d.get("weeks") or []:
        if w["no"] in nos:
            topic = w.get("topic_en") or w.get("topic_tr") or ", ".join(u["title"] for u in w.get("units") or [])
            out.append(f"  Week {w['no']}: {_words(topic, 160)}")
    share = examroom.grade_share(d.get("grading") or [], e)
    if share:
        out.append(f"Share of the grade: {share['each']:g}%" + (f" (of {share['weight']:g}% for {share['number']})"
                                                                 if share.get("number", 0) > 1 else ""))
    said = examroom.said(d, e, most=4)
    if said:
        out.append("What the lecturer said about it (newest first):")
        out += [f"  [{str(a.get('date') or '')[:10]}] {_words(a.get('text'), 260)}" for a in said]
    return _cut("\n".join(out)), rec


# ------------------------------------------------------------------ mistakes
def mistakes(lib: Any, settings: Any, course_id: str, block: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    from .practice import weak_spots
    from .views import course_detail

    focus = _words(block.get("focus") or block.get("name"))
    rec: dict[str, Any] = {"action": "mistakes", "focus": focus, "found": 0}
    d = course_detail(lib, settings, course_id) or {}
    w = weak_spots(lib, course_id, focus, outcomes=d.get("outcomes_en") or [], most=6)
    if not w["attempts"]:
        return "mistakes: the student has not done a practice quiz in this course yet (Make → Practice quiz).", rec
    rec["found"] = w["open"]
    out = [f"mistakes{f' for {focus}' if focus else ''}: {w['open']} questions still missed, from {w['attempts']} "
           f"tries of {w['quizzes']} practice quizzes."]
    if w["topics"]:
        out.append("Weak topics: " + "; ".join(f"{r['name']} ({r['right']:g} of {r['tried']} right)" for r in w["topics"][:6]))
    if w["los"]:
        out.append("Weak outcomes: " + "; ".join(f"LO{r['no']}" + (f" {_words(r.get('text'), 80)}" if r.get("text") else "")
                                                 + f" ({r['right']:g} of {r['tried']})" for r in w["los"][:4]))
    if w["missed"]:
        out.append("Latest missed questions:")
        for x in w["missed"]:
            bits = [_words(x["q"], 220)]
            if x.get("skipped"):
                bits.append("skipped")
            elif x.get("chose"):
                bits.append(f"chose: {_words(x['chose'], 100)}")
            elif x.get("typed"):
                bits.append(f"wrote: {_words(x['typed'], 100)}")
            if x.get("right"):
                bits.append(f"right: {_words(x['right'], 120)}")
            out.append("- " + " | ".join(bits))
    return _cut("\n".join(out)), rec


# ------------------------------------------------------------------ taught
def taught(lib: Any, settings: Any, course_id: str, block: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    from . import stressed
    from .taught import day_chips, own_days
    from .views import course_detail

    week = _int(block.get("week"))
    rec: dict[str, Any] = {"action": "taught", "week": week, "found": 0}
    d = course_detail(lib, settings, course_id) or {}
    w = next((x for x in d.get("weeks") or [] if x["no"] == week), None)
    if w is None:
        nos = [x["no"] for x in d.get("weeks") or []]
        return (f"taught: give a week of the course ({nos[0]}–{nos[-1]})." if nos else "taught: the course has no weeks."), rec
    topic = w.get("topic_en") or w.get("topic_tr") or ", ".join(u["title"] for u in w.get("units") or [])
    out = [f"taught, week {week} ({w.get('start') or '?'} to {w.get('end') or '?'})" + (f": {_words(topic, 200)}" if topic else "")]
    start, end = w.get("start") or "", w.get("end") or w.get("start") or ""
    done = {x["day_key"]: x for x in w.get("days") or []}
    days = [x for x in own_days(lib, settings, course_id) if start and start <= x["date"] <= end]
    items = [it for it in stressed.course_items(lib, course_id) if it.get("kind") != "not_needed"]
    for x in days:
        v = done.get(x["day_key"]) or {}
        state = "transcribed" if v.get("transcribed") else "partly transcribed" if v.get("any_done") else "not transcribed"
        out.append(f"- {x['date']} ({x['kind']}, {state}):")
        chips = day_chips(lib, course_id, list(enumerate(x["ids"], 1)))
        for c in chips[:4]:
            pages = f"p.{c['first']}" if c["first"] == c["last"] else f"pp.{c['first']}–{c['last']}"
            spans = ", ".join(f"part {s['part']} {s['from']}–{s['to']}" for s in c["spans"][:3])
            out.append(f"  taught from [{c['name']} {pages}] ({spans})")
        if not chips and v.get("any_done"):
            out.append("  (no slides matched to the course files for this class)")
        for it in [it for it in items if it.get("day_key") == x["day_key"]][:3]:
            out.append(f"  stressed, part {it.get('part') or 1} {it.get('ts') or ''}: {_words(it.get('text'), 180)}")
    if not days:
        out.append("No recorded class in this week.")
    rec["found"] = len(days)
    return _cut("\n".join(out)), rec
