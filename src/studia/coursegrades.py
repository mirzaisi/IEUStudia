"""A course's grades and progress from IEULearn's own tabs ("Notlarım" and "İstatistik"), kept on this PC.

  kept        - read with the course content sync, at most every EVERY per course (two small pages): a tab that
                doesn't read leaves what was kept (coursesite.CourseSite.grades / .statistics; one IEULearn changed
                is said as its other pages are, an HTTP error or a sign-in page only in the log).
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
    """The items of an exam's weeks opened on IEULearn, as its statistics tab counts them: {"done", "of"}; None when
    none of its items or units can be placed in those weeks (nothing to say).

    The weeks are found as the course page's Weeks tab finds a file's (chatslides.own_weeks, views.course_detail):
    an item's own title first ("ABC_101_Week 8-9": weeks 8 and 9; "Hafta 3"; never "Konu 3", a topic), else the
    weeks the course page shows its unit in (the weekly plan's unit with the same id or title: by its dates, or by
    its files' weeks), else, only for a plan without dates, the unit's number ("Konu 5": week 5, as
    materials.unit_week reads an undated unit). IEULearn's "Konu 10" may hold week 11's slides: by the item's title,
    week 11. A tab kept without its items (an older read) counts whole units the same way."""
    from .chatslides import own_weeks
    from .materials import unit_week

    stats = _units(lib, course_id)
    weeks = set(e.get("weeks") or [])
    if not stats or not weeks:
        return None
    # a weekly plan's unit (by id, by title) -> the weeks it is shown in. (Nothing says the statistics tab numbers its
    # units as the weekly plan does: an id is taken when the titles agree too, or one of them has none, or when most
    # of the tab's ids are the plan's, so they are the same numbers; one id that happens to be the same is not.)
    by_id: dict[str, tuple[str, set[int]]] = {}
    by_title: dict[str, set[int]] = {}
    for w in d.get("weeks") or []:
        for u in w.get("units") or []:
            if not isinstance(w.get("no"), int):
                continue
            uid, ut = str(u.get("id") or ""), _fold(u.get("title") or "").strip()
            if uid:
                by_id.setdefault(uid, (ut, set()))[1].add(w["no"])
            if ut:
                by_title.setdefault(ut, set()).add(w["no"])
    ids = {str(s.get("id")) for s in stats if s.get("id")}
    shared = len(ids & set(by_id))
    same_ids = shared >= 2 and 2 * shared > len(ids)

    def place(s: dict[str, Any]) -> Optional[set[int]]:
        st = _fold(s.get("title") or "").strip()
        same = by_id.get(str(s.get("id") or ""))
        if same and (same_ids or not same[0] or not st or same[0] == st):
            return same[1]
        return by_title.get(st) if st else None

    try:
        dated = any(u.get("start_date") for u in lib.units(course_id))
    except Exception:  # noqa: BLE001 - as if dated: the unit's number is then never taken for its week
        dated = True
    done = of = 0
    for s in stats:
        at = place(s)
        if not at and not dated:
            n = unit_week({"title": s.get("title") or ""}, None)
            at = {n} if n else None
        items = [i for i in s.get("items") or [] if isinstance(i, dict)]
        if items:
            for it in items:
                if (own_weeks({"title": str(it.get("title") or "")}) or at or set()) & weeks:
                    of, done = of + 1, done + bool(it.get("done"))
        elif at and at & weeks:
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
    said = isinstance(p.get("of"), int) and isinstance(p.get("done"), int)     # the course's own "x/y"
    out = {"graded": sum(1 for g in items if g.get("graded")), "items": len(items), "overall": p.get("overall"),
           "done": p["done"] if said else sum(int(u.get("done") or 0) for u in units),
           "of": p["of"] if said else sum(int(u["of"]) for u in units)}
    return out if out["items"] or out["of"] or out["overall"] is not None else None
