"""A course's grades and progress from IEULearn's own tabs ("Notlarım" and "İstatistik"), kept on this PC.

  kept        - read with the course content sync, at most every EVERY per course (two small pages), quietly: a tab
                that doesn't read leaves what was kept (coursesite.CourseSite.grades / .statistics).
  prefill     - What do I need on the final? (finals.py): each part of the syllabus's grading gets the average of
                IEULearn's graded items of its kind ("Lab 3", "Lab 4" → Laboratory) when the student has not typed
                that grade. A prefilled grade is never saved as the student's: it follows IEULearn until they type
                one. Like the grades they type, these stay in this profile's library and never reach the AI (no
                prompt reads them, and course_detail, which prompts and exports read, doesn't carry them).
  progress    - the units' "x/y içerik tamamlandı" for an exam's weeks (Finals readiness: opened on IEULearn), and the
                course's totals for its page.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
import json
import logging
import re
from typing import Any, Iterable, Optional

from .coursesite import _fold

log = logging.getLogger("studia")

EVERY = dt.timedelta(hours=3)        # a course's grades and statistics tabs are read at most this often


def _key(course_id: str) -> str:
    return f"ieulearn-grades:{course_id}"


def _tried_key(course_id: str) -> str:
    return f"ieulearn-grades-tried:{course_id}"


def due(lib: Any, course_id: str, now: Optional[dt.datetime] = None) -> bool:
    """Read this course's tabs at this sync: not tried for EVERY (a tab that failed waits as long: it is cheap that way)."""
    try:
        return (now or dt.datetime.now()) - dt.datetime.fromisoformat(lib.get_meta(_tried_key(course_id)) or "") > EVERY
    except ValueError:
        return True


def stored(lib: Any, course_id: str) -> dict[str, Any]:
    """{"grades": [GradeEntry as a dict], "grades_at", "progress": {"overall", "units"}, "progress_at"} as kept."""
    try:
        d = json.loads(lib.get_meta(_key(course_id)) or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def keep(lib: Any, course_id: str, grades: Optional[list[Any]], progress: Any,
         now: Optional[dt.datetime] = None) -> None:
    """What this sync read of the tabs (None: not read, the kept one stays)."""
    stamp = (now or dt.datetime.now()).isoformat(timespec="seconds")
    lib.set_meta(_tried_key(course_id), stamp)
    if grades is None and progress is None:
        return
    d = stored(lib, course_id)
    if grades is not None:
        d.update(grades=[dc.asdict(g) if dc.is_dataclass(g) else dict(g) for g in grades], grades_at=stamp)
    if progress is not None:
        d.update(progress=progress.to_json() if hasattr(progress, "to_json") else dict(progress), progress_at=stamp)
    lib.set_meta(_key(course_id), json.dumps(d, ensure_ascii=False))


# ------------------------------------------------------------------ prefill What do I need on the final?
# kinds of graded work, by words of a grading part's name or an item's name (folded); a part may name two
# ("Homework / Quizzes")
FAMILIES = (
    ("lab", r"\blab|laborat"),
    ("quiz", r"quiz|kisa sinav"),
    ("homework", r"homework|\bhw\b|assignment|\bodev|problem set"),
    ("midterm", r"midterm|mid-term|mid term|ara sinav|arasinav|\bvize"),
    ("project", r"project|\bproje"),
    ("presentation", r"presentation|sunum"),
    ("report", r"report|rapor"),
    ("participation", r"participation|katilim|attendance|\bdevam"),
)
_ORDINALS = {"first": 1, "1st": 1, "birinci": 1, "second": 2, "2nd": 2, "ikinci": 2, "third": 3, "3rd": 3,
             "ucuncu": 3, "fourth": 4, "4th": 4, "dorduncu": 4}


def families(name: str) -> set[str]:
    w = _fold(name or "")
    return {f for f, rx in FAMILIES if re.search(rx, w)}


def number(name: str) -> Optional[int]:
    """The number a name gives its part or item: "Midterm 2", "2. Ara Sınav", "Second Midterm", "Midterm II"."""
    w = _fold(name or "")
    m = re.search(r"\b(\d{1,2})\b", w)
    if m:
        return int(m.group(1))
    for word, n in _ORDINALS.items():
        if re.search(rf"\b{word}\b", w):
            return n
    m = re.search(r"\b(i{1,3}|iv)\s*$", w)
    return {"i": 1, "ii": 2, "iii": 3, "iv": 4}[m.group(1)] if m else None


def _item_families(item: dict[str, Any]) -> set[str]:
    f = families(item.get("name", ""))
    if not f and item.get("kind") == "assignment":     # an assignment named by its topic: homework
        f = {"homework"}
    return f


def prefill(parts: list[dict[str, Any]], items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The parts with the grades IEULearn has filled in where the student typed none: each graded item goes to the
    one part of its kind (by number when there are two: "Midterm 1" / "Midterm 2"; none when it can't tell), and the
    part's grade is its items' average percentage. Such a part gets "auto": {"n", "names"}. The final never."""
    graded = [i for i in items if isinstance(i, dict) and i.get("graded") and i.get("percent") is not None]
    if not graded:
        return parts
    fams = [set() if p.get("final") else families(p.get("name", "")) for p in parts]
    got: dict[int, list[dict[str, Any]]] = {}
    for it in graded:
        f = _item_families(it)
        if not f:              # (a "Final" of IEULearn's, or work of no kind a part names: left to the student)
            continue
        at = [i for i, pf in enumerate(fams) if pf & f]
        if len(at) > 1:
            n = number(it.get("name", ""))
            at = [i for i in at if n is not None and number(parts[i].get("name", "")) == n]
        if len(at) == 1:
            got.setdefault(at[0], []).append(it)
    out = []
    for i, p in enumerate(parts):
        its = got.get(i)
        if its and not p.get("final") and p.get("grade") is None:
            avg = sum(float(x["percent"]) for x in its) / len(its)
            p = {**p, "grade": round(avg, 2), "auto": {"n": len(its), "names": [str(x.get("name", ""))[:60]
                                                                               for x in its][:8]}}
        out.append(p)
    return out


def graded_items(lib: Any, course_id: str) -> list[dict[str, Any]]:
    return [g for g in stored(lib, course_id).get("grades") or [] if isinstance(g, dict)]


# ------------------------------------------------------------------ progress
def _units(lib: Any, course_id: str) -> list[dict[str, Any]]:
    p = stored(lib, course_id).get("progress") or {}
    return [u for u in p.get("units") or [] if isinstance(u, dict) and (u.get("of") or 0) > 0]


def exam_progress(lib: Any, course_id: str, d: dict[str, Any], e: dict[str, Any]) -> Optional[dict[str, int]]:
    """The items of an exam's weeks opened on IEULearn, as its statistics tab counts them: {"done", "of"} over the
    units of those weeks it names (by id, else by title); None when it names none of them (nothing to say)."""
    stats = _units(lib, course_id)
    weeks = set(e.get("weeks") or [])
    if not stats or not weeks:
        return None
    mine = [u for w in d.get("weeks") or [] if w.get("no") in weeks for u in w.get("units") or []]
    ids = {str(u.get("id")) for u in mine if u.get("id")}
    titles = {_fold(u.get("title") or "").strip() for u in mine if u.get("title")}
    seen, done, of = set(), 0, 0
    for s in stats:
        key = s.get("id") or _fold(s.get("title") or "").strip()
        if key in seen or not (str(s.get("id") or "") in ids or _fold(s.get("title") or "").strip() in titles):
            continue
        seen.add(key)
        done, of = done + int(s.get("done") or 0), of + int(s["of"])
    return {"done": done, "of": of} if of else None


def summary(lib: Any, course_id: str) -> Optional[dict[str, Any]]:
    """For the course page: {"graded", "items", "overall", "done", "of"}; None when nothing was kept."""
    d = stored(lib, course_id)
    if not d:
        return None
    items = [g for g in d.get("grades") or [] if isinstance(g, dict)]
    units = _units(lib, course_id)
    p = d.get("progress") or {}
    out = {"graded": sum(1 for g in items if g.get("graded")), "items": len(items),
           "overall": p.get("overall"), "done": sum(int(u.get("done") or 0) for u in units),
           "of": sum(int(u["of"]) for u in units)}
    return out if out["items"] or out["of"] or out["overall"] is not None else None
