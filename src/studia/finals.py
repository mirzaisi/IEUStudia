"""Finals week (5.1): three small helpers made by code, without AI, for the fortnight of the finals.

  finals mode   - every midterm and final still ahead in the next weeks, the nearest first, each with its countdown
                  (or, when the app knows only its week, a "set the day" step: the exam schedule on IEULearn has the
                  day, and a wrong day would move every countdown), and its readiness as the Exam room counts it
                  (examroom.py: lectures transcribed, answers and card reviews, what was made for it; counts, never
                  one percentage). It turns on by itself when the first final is FINALS_DAYS away or nearer.
  today's plan  - at most one of each: the lectures of the nearest exam still to transcribe (they run while you
                  study), the flashcards to study today, the missed questions to redo, and one practice on the
                  weakest week (practice.weak_spots: the week with the most questions still missed, else the first
                  week with material but no practice yet). Each opens the tool that does it.
  study streak  - the days in a row with one study action (a flashcard reviewed, a quiz answered: both kept in the
                  library already, so nothing new is stored), with two freezes: a day missed uses one and the streak
                  stays; seven days in a row give one back. Separate from any daily goal, no lives, and hidden with
                  Settings → Study.
  final grade   - "What do I need on the final?": the student types each part's weight and grade, and the page
                  shows the final score each letter needs on IEU's standard letter scale (oim.ieu.edu.tr, seen 20 Dec
                  2026: AA 90-100 down to DD 60-64, FD 50-59 and FF below are not a pass). The grades stay in this
                  profile's library and never reach the AI (no prompt reads them). A part with no grade typed gets
                  the average of IEULearn's graded work of its kind (coursegrades.prefill), until one is typed.
                  Until every part besides the final has a grade (typed or from IEULearn) the page asks for them,
                  naming those still without one, instead of letters worked out with them at 0 (seven out of reach,
                  or a best letter too low); then the best letter within reach comes first (5.3).
"""

from __future__ import annotations

import datetime as dt
import functools
import json
import logging
import math
from typing import Any, Callable, Iterable, Optional

from .i18n import t

log = logging.getLogger("studia")

FINALS_DAYS = 14                # finals mode turns on when the first final is this many days away or nearer
LIST_DAYS = 28                  # the exams it lists: the midterms and finals this many days ahead at most
EXAM_KINDS = ("midterm", "final")
FREEZES = 2                     # a streak keeps this many freezes at most (Duolingo's tested two)
EARN_EVERY = 7                  # days in a row that give a used freeze back
STREAK_DAYS_BACK = 730          # how far back the streak's days are read
# IEU's standard letter scale (undergraduate): the lowest score of each passing letter
LETTERS = (("AA", 90), ("BA", 85), ("BB", 80), ("CB", 75), ("CC", 70), ("DC", 65), ("DD", 60))
MAX_PARTS = 12


def _safe(fn: Callable[..., Any]) -> Callable[..., Any]:
    """api.safe around the method (api.py is loaded by the time one is called: Api inherits them)."""
    @functools.wraps(fn)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        from .api import safe

        return safe(fn)(self, *args, **kwargs)
    return wrapper


# ------------------------------------------------------------------ finals mode: the exams ahead
def _exact(on: dict[str, Any]) -> bool:
    """The day is known for sure: announced, or set by the student (not a guess from the week or its classes)."""
    return on.get("from") in ("announced", "yours") and bool(on.get("date"))


def _still_ahead(on: dict[str, Any], today: dt.date) -> bool:
    """Not over yet: its day is today or later; one known only by its week, until that week (or exam period) ends."""
    if not on.get("date"):
        return False
    last = on["date"] if _exact(on) or on.get("from") == "class" else on.get("end") or on["date"]
    return str(last)[:10] >= today.isoformat()


def exam_rows(lib: Any, settings: Any, jobs: Iterable[dict[str, Any]] = (),
              now: Optional[dt.datetime] = None) -> list[dict[str, Any]]:
    """Every course's midterms and finals still ahead within LIST_DAYS, the nearest first: {"course_id", "code",
    "key", "name", "kind", "when" (examroom.when, with "days"), "needs_day" (only its week or its classes are known),
    "d", "e" (the course and the assessment, for the readiness counts)}."""
    from . import quizzes
    from .cards import remember_exams
    from .examroom import days_left, when
    from .views import course_detail

    now = now or dt.datetime.now()
    today, jobs = now.date(), list(jobs)
    out = []
    for c in lib.courses():
        if not c.code:
            continue
        try:
            d = course_detail(lib, settings, c.id, jobs, now)
        except Exception:  # noqa: BLE001 - one course that can't be read leaves the others
            log.warning("Finals: the course %s could not be read", c.code, exc_info=True)
            continue
        if d is None:
            continue
        try:        # (the course's details are at hand: the exams ahead its cards come before are kept fresh too)
            remember_exams(lib, c.id, d, today)
        except Exception:  # noqa: BLE001 - the list without them
            log.debug("Finals: the exams ahead of %s could not be kept", c.code, exc_info=True)
        for e in quizzes.of(d):
            if e.get("kind") not in EXAM_KINDS:
                continue
            on = when(d, e, lib, today)
            days = days_left(on, today)
            if days is None or days > LIST_DAYS or not _still_ahead(on, today):
                continue
            # (its exam week's first day too: a day set late in a two-week exam period doesn't turn the mode off)
            week = next((w for w in d.get("weeks") or [] if w.get("no") == (e.get("first_week") or e.get("week"))), {})
            starts = min(x for x in (on["date"], week.get("start") or on["date"]) if x)
            out.append({"course_id": c.id, "code": c.code, "key": e["key"], "name": e["name"], "kind": e["kind"],
                        "when": {**on, "days": days}, "needs_day": not _exact(on), "d": d, "e": e,
                        "soon": (dt.date.fromisoformat(starts[:10]) - today).days})
    out.sort(key=lambda x: (x["when"]["date"], x["code"], x["name"]))
    return out


def is_on(rows: Iterable[dict[str, Any]]) -> bool:
    """Finals mode: the first final, or its exam week, is FINALS_DAYS away or nearer."""
    return any(r["kind"] == "final" and r["soon"] <= FINALS_DAYS for r in rows)


def exam_first(lib: Any, settings: Any, jobs: Iterable[dict[str, Any]] = (),
               now: Optional[dt.datetime] = None) -> dict[str, int]:
    """Get lectures ready's order in finals mode (5.3; catchup.queue_order, jobs.enqueue): each recording of an exam's
    weeks -> its exam's place among the exams ahead, the nearest 0 (one two exams share goes with the nearer); empty
    when finals mode is off, so the queue stays newest first. What to transcribe is not changed, only its order."""
    from .examroom import _covered

    rows = exam_rows(lib, settings, jobs, now)
    if not is_on(rows):
        return {}
    out: dict[str, int] = {}
    for place, r in enumerate(rows):
        keys = {x["day_key"] for w in _covered(r["d"], r["e"]) for x in w.get("days") or []}
        for rec in lib.recordings(r["course_id"]):
            if rec.day_key in keys:
                out.setdefault(rec.delivery_id, place)
    return out


def readiness(svc: Any, row: dict[str, Any], jobs: Iterable[dict[str, Any]] = (),
              now: Optional[dt.datetime] = None) -> dict[str, Any]:
    """An exam's readiness as its Exam room counts it (examroom.room's "counts"), with what today's plan needs of it:
    the class days still to transcribe, its missed questions and the weeks of its quizzes."""
    from . import quizzes
    from .examroom import _covered, condensed, material, practice_part

    lib, now = svc.lib, now or dt.datetime.now()
    d, e = row["d"], row["e"]
    running = {j.get("id") for j in jobs}
    busy = {r.day_key for r in lib.recordings(row["course_id"]) if r.delivery_id in running}
    keys = [x["day_key"] for w in _covered(d, e) for x in w.get("days") or []]
    mat = material(d, e, busy, lib.day_reads(keys))
    prac = practice_part(svc, row["course_id"], d, e, now)
    made = condensed(lib, row["course_id"], e, quizzes.of(d))
    try:            # its weeks' items opened on IEULearn (its statistics tab; None: it names none of them)
        from .coursegrades import exam_progress

        opened = exam_progress(lib, row["course_id"], d, e)
    except Exception:  # noqa: BLE001 - the counts without it
        log.debug("Finals: IEULearn's progress for %s could not be counted", row.get("code"), exc_info=True)
        opened = None
    return {"opened": opened, "lectures": {"done": mat["transcribed"], "of": mat["lectures"]},
            "files": {"done": mat["downloaded"], "of": len(mat["files"])},
            "practised": {"answers": prac["answers"], "reviews": prac["cards"]["reviews"]},
            "made": {"done": sum(1 for p in made if p["status"] == "done"), "of": len(made)},
            "missed": prac["missed"], "todo": len(mat["todo"]),
            "_mat": mat, "_prac": prac}


# ------------------------------------------------------------------ today's plan
def weakest_week(lib: Any, course_id: str, e: dict[str, Any], mat: dict[str, Any],
                 prac: dict[str, Any]) -> Optional[dict[str, Any]]:
    """The exam's week to practise today: the one with the most questions still missed (practice.weak_spots; a
    question without a source counts for its quiz's week when that quiz is of one week), else the first of its weeks
    with something to practise from (a lecture transcribed or a file on this PC) that no quiz tried yet covers.
    {"week", "why": "missed" | "new", "n" (missed questions in it), "quiz" (a finished quiz of that week alone, to
    practise again: its id, else "")}; None when every week went fine."""
    from .practice import quiz_results, weak_spots

    weeks = list(e.get("weeks") or [])
    if not weeks:
        return None
    found = quiz_results(lib, course_id)
    scope_weeks = {pid: sorted({int(n) for n in ((x.get("brief") or {}).get("scope") or {}).get("weeks") or []
                                if str(n).isdigit()}) for pid, x in found.items()}
    count: dict[int, int] = {}
    for x in weak_spots(lib, course_id, most=200)["missed"]:
        src = x.get("source") or {}
        wk = int(src["week"]) if str(src.get("week") or "").isdigit() else None
        if wk is None and len(scope_weeks.get(x["plan_id"]) or []) == 1:
            wk = scope_weeks[x["plan_id"]][0]
        if wk in weeks:
            count[wk] = count.get(wk, 0) + 1
    own = {q["weeks"][0]: q["id"] for q in reversed(prac.get("quizzes") or [])
           if q.get("status") == "done" and len(q.get("weeks") or []) == 1}
    if count:
        wk = max(sorted(count), key=lambda w: count[w])
        return {"week": wk, "why": "missed", "n": count[wk], "quiz": own.get(wk, "")}
    tried = {int(n) for q in prac.get("quizzes") or [] if q.get("tries") for n in q.get("weeks") or []
             if str(n).isdigit()}
    readable = {x["week"] for x in mat.get("days") or [] if x.get("any_done")} | \
        {f["week"] for f in mat.get("files") or [] if f.get("downloaded") and f.get("week")}
    for wk in weeks:
        if wk in readable and wk not in tried:
            return {"week": wk, "why": "new", "n": 0, "quiz": own.get(wk, "")}
    return None


def today_plan(svc: Any, rows: list[dict[str, Any]], ready: dict[str, dict[str, Any]],
               now: Optional[dt.datetime] = None) -> list[dict[str, Any]]:
    """At most one item of each kind, for the nearest exam that has it, in this order: "transcribe" (its lectures
    still to transcribe: they take a while, so they start first), "cards" (its course's flashcards for today:
    cards.summary's due and new, the cards pulled before an exam ahead among them, as the session Start opens counts
    them), "mistakes" (its missed questions still open) and "weak" (one practice on its weakest week). Each: {"kind",
    "course_id", "code", "key", "name" (the exam's), "n", "days" and "audio" for "transcribe" (its class days, which its
    Transcribe queues, and each one's length in seconds, for the time it says: 5.3), and "week", "why", "quiz" for
    "weak"}. ``ready``: each row's readiness, by "<course id>|<key>"."""
    from .cards import deck, remember_exams, summary

    lib, now = svc.lib, now or dt.datetime.now()
    out: dict[str, dict[str, Any]] = {}
    decks: dict[str, int] = {}

    def item(kind: str, r: dict[str, Any], **more: Any) -> None:
        out.setdefault(kind, {"kind": kind, "course_id": r["course_id"], "code": r["code"], "key": r["key"],
                              "name": r["name"], **more})

    for r in rows:
        x = ready.get(f"{r['course_id']}|{r['key']}")
        if x is None:
            continue
        if x["todo"]:
            secs = {d["day_key"]: d["duration_s"] for d in x["_mat"]["days"]}
            item("transcribe", r, n=x["todo"], days=list(x["_mat"]["todo"]),
                 audio={k: secs.get(k, 0) for k in x["_mat"]["todo"]})
        if "cards" not in out:
            if r["course_id"] not in decks:
                try:
                    decks[r["course_id"]] = summary(lib, deck(svc, r["course_id"]), r["course_id"], now,
                                                    new_per_day=svc.settings.cards_per_day,
                                                    exams=remember_exams(lib, r["course_id"], r.get("d"),
                                                                         now.date()))["today"]
                except Exception:  # noqa: BLE001 - the plan without that course's cards
                    log.warning("Finals: the flashcards of %s could not be read", r["code"], exc_info=True)
                    decks[r["course_id"]] = 0
            if decks[r["course_id"]]:
                item("cards", r, n=decks[r["course_id"]])
        if x["missed"]:
            item("mistakes", r, n=x["missed"])
        if "weak" not in out:
            try:
                w = weakest_week(lib, r["course_id"], r["e"], x["_mat"], x["_prac"])
            except Exception:  # noqa: BLE001 - the plan without it
                log.warning("Finals: the weakest week of %s could not be worked out", r["code"], exc_info=True)
                w = None
            if w:
                item("weak", r, **w)
    return [out[k] for k in ("transcribe", "cards", "mistakes", "weak") if k in out]


def finals(svc: Any, jobs: Iterable[dict[str, Any]] = (), now: Optional[dt.datetime] = None) -> dict[str, Any]:
    """Finals mode for the page: {"on", "exams" (each with its countdown, "needs_day" and readiness counts),
    "plan" (today's plan)}; off: no exams and no plan (nothing is counted)."""
    now, jobs = now or dt.datetime.now(), list(jobs)
    rows = exam_rows(svc.lib, svc.settings, jobs, now)
    if not is_on(rows):
        return {"on": False, "exams": [], "plan": []}
    ready: dict[str, dict[str, Any]] = {}
    for r in rows:
        try:
            ready[f"{r['course_id']}|{r['key']}"] = readiness(svc, r, jobs, now)
        except Exception:  # noqa: BLE001 - that exam without its counts
            log.warning("Finals: the readiness of %s %s could not be counted", r["code"], r["name"], exc_info=True)
    exams = []
    for r in rows:
        x = ready.get(f"{r['course_id']}|{r['key']}")
        w = r["when"]
        exams.append({"course_id": r["course_id"], "code": r["code"], "key": r["key"], "name": r["name"],
                      "kind": r["kind"], "when": {k: w.get(k) for k in ("date", "time", "from", "end", "days")},
                      "needs_day": r["needs_day"],
                      "counts": {k: v for k, v in x.items() if not k.startswith("_")} if x else None})
    return {"on": True, "exams": exams, "plan": today_plan(svc, rows, ready, now)}


# ------------------------------------------------------------------ the study streak
def study_day_of(stamp: str) -> Optional[dt.date]:
    """The study day a time belongs to (cards.study_day: from 04:00; 01:30 is still the evening before's)."""
    from .cards import DAY_STARTS

    try:
        at = dt.datetime.fromisoformat(str(stamp)[:19])
    except ValueError:
        return None
    return (at - dt.timedelta(hours=DAY_STARTS)).date()


def study_days(lib: Any, today: dt.date) -> set[dt.date]:
    """The study days with a flashcard reviewed or a quiz try saved, of every course, STREAK_DAYS_BACK at most."""
    since = (today - dt.timedelta(days=STREAK_DAYS_BACK)).isoformat()
    with lib._lock:
        rows = lib.db.execute("SELECT at FROM card_reviews WHERE at>=? UNION ALL "
                              "SELECT finished_at FROM quiz_attempts WHERE finished_at>=?", (since, since)).fetchall()
    return {d for d in (study_day_of(r[0]) for r in rows if r[0]) if d is not None}


def streak(days: Iterable[dt.date], today: dt.date) -> dict[str, Any]:
    """The streak on ``today`` from the days studied: {"days" (in a row, the days a freeze covered not counted),
    "freezes" (left, "max" at most: FREEZES), "today" (today already counts), "frozen" (the days a freeze covered in this
    streak, ISO), "best"}. Walked day by day from the first: a day studied adds one (every EARN_EVERY in a row give
    back a used freeze); a day missed uses a freeze and the streak stays; with none left it starts again, with both
    freezes. Today is not over, so it is never missed."""
    have = {d for d in days if d <= today}
    out = {"days": 0, "freezes": FREEZES, "max": FREEZES, "today": today in have, "frozen": [], "best": 0}
    if not have:
        return out
    n, freezes, run, best, frozen = 0, FREEZES, 0, 0, []
    d = min(have)
    while d <= today:
        if d in have:
            n, run = n + 1, run + 1
            if run % EARN_EVERY == 0 and freezes < FREEZES:
                freezes += 1
        elif d == today:
            pass
        elif n and freezes:
            freezes, run = freezes - 1, 0
            frozen.append(d.isoformat())
        else:
            n, run, freezes, frozen = 0, 0, FREEZES, []
        best = max(best, n)
        d += dt.timedelta(days=1)
    return {**out, "days": n, "freezes": freezes, "frozen": frozen, "best": best}


# ------------------------------------------------------------------ what the final needs
def _meta(course_id: str) -> str:
    return f"final-grades:{course_id}"


def _num(v: Any, low: float = 0.0, high: float = 100.0) -> Optional[float]:
    """A number typed in a box (a comma for the decimal point too), kept between low and high; None for none."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        x = float(str(v).replace(",", ".").replace("%", "").strip())
    except ValueError:
        return None
    if math.isnan(x) or math.isinf(x):
        return None
    return round(max(low, min(high, x)), 2)


def syllabus_parts(grading: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The parts the syllabus's grading lists, the final exam marked (a "Final Project" or "Final Jury" is no final
    exam: examroom.grade_share); one "Final exam" part of no weight added when the grading has none."""
    from .examroom import _FINAL, _NOT_EXAM

    out, final = [], False
    for g in grading or []:
        name = str(g.get("activity") or "").strip()[:80]
        w = _num(g.get("weight"))
        if not name or w is None:
            continue
        is_final = not final and bool(_FINAL.search(name)) and not _NOT_EXAM.search(name)
        final = final or is_final
        out.append({"name": name, "weight": w, "grade": None, "final": is_final})
    if not final:
        out.append({"name": t("Final exam"), "weight": None, "grade": None, "final": True})
    return _at_most(out)


def _at_most(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """MAX_PARTS parts at most, in their order, the final always among them (it is often the last: cut, the page
    would say no part is the final)."""
    if len(parts) <= MAX_PARTS:
        return parts
    fin = next((p for p in parts if p["final"]), None)
    keep = [p for p in parts if not p["final"]][:MAX_PARTS - (1 if fin else 0)]
    return [p for p in parts if p is fin or any(p is k for k in keep)]


def clean_parts(parts: Any) -> list[dict[str, Any]]:
    """The parts the page sent, made safe: a name, a weight and a grade between 0 and 100 (or none), and one final
    (the first marked, else none)."""
    out, final = [], False
    for p in parts if isinstance(parts, list) else []:
        if not isinstance(p, dict):
            continue
        is_final = bool(p.get("final")) and not final
        final = final or is_final
        out.append({"name": str(p.get("name") or "").strip()[:80], "weight": _num(p.get("weight")),
                    "grade": None if is_final else _num(p.get("grade")), "final": is_final})
    return _at_most(out)


def needed(parts: list[dict[str, Any]]) -> dict[str, Any]:
    """The final score each letter needs: the course grade is every part's weight times its grade, over all the
    weights (a part left empty counts as 0, so the need is never too low). {"ok", "why" ("no_final": no part is the
    final; "no_weight": the final has no weight), "total" (the weights added up), "final_weight", "points" (what the
    parts typed give, of the total), "parts" (the parts besides the final with a weight), "graded" (those of them with
    a grade: typed, or filled in from IEULearn), "empty" (those without one), "missing" (their names, in order), "best"
    (the highest letter still within reach, as in "letters"; None when even 100 on the final reaches none),
    "letters": [{"letter", "from", "need" (whole points, rounded up), "state": "need" | "any" (reached whatever the
    final) | "out" (more than 100)}]}. While "missing" names a part the page asks for its grade instead of showing the
    letters: at 0 they read out of reach (a panic screen before a grade is in) or the best one too low."""
    fin = next((p for p in parts if p.get("final")), None)
    total = round(sum(p.get("weight") or 0 for p in parts), 2)
    base = {"ok": False, "why": "", "total": total, "final_weight": 0, "points": 0, "parts": 0, "graded": 0,
            "empty": 0, "missing": [], "best": None, "letters": []}
    if fin is None:
        return {**base, "why": "no_final"}
    wf = fin.get("weight") or 0
    if wf <= 0:
        return {**base, "why": "no_weight"}
    others = [p for p in parts if p is not fin and (p.get("weight") or 0) > 0]
    points = sum(p["weight"] * (p.get("grade") or 0) / 100 for p in others)
    letters = []
    for letter, low in LETTERS:
        x = (low * total / 100 - points) / wf * 100
        need = math.ceil(round(x, 6))
        letters.append({"letter": letter, "from": low, "need": max(0, need),
                        "state": "any" if need <= 0 else "out" if need > 100 else "need"})
    # (a part left without a name is said by its place in the list: "Part 2")
    missing = [str(p.get("name") or "").strip() or t("Part {n}", n=i) for i, p in enumerate(parts, 1)
               if any(p is o for o in others) and p.get("grade") is None]
    return {**base, "ok": True, "final_weight": wf, "points": round(points, 2), "parts": len(others),
            "graded": len(others) - len(missing), "empty": len(missing), "missing": missing,
            "best": next((x for x in letters if x["state"] != "out"), None), "letters": letters}


def saved_parts(lib: Any, course_id: str) -> Optional[list[dict[str, Any]]]:
    try:
        raw = json.loads(lib.get_meta(_meta(course_id)) or "null")
    except ValueError:
        return None
    return clean_parts(raw.get("parts")) if isinstance(raw, dict) and raw.get("parts") else None


# ------------------------------------------------------------------ the page's bridge (api.Api inherits it)
class FinalsApi:
    """Finals mode, the study streak and What do I need on the final?"""

    _s: Any

    @_safe
    def finals(self) -> dict[str, Any]:
        """Finals mode: the exams ahead with their countdowns and readiness, and today's plan (off: nothing)."""
        return {"ok": True, **finals(self._s, self._s.jobs.snapshot())}

    @_safe
    def study_streak(self) -> dict[str, Any]:
        """The study streak today (``show``: Settings → Study's switch)."""
        today = study_day_of(dt.datetime.now().isoformat()) or dt.date.today()
        return {"ok": True, "show": bool(getattr(self._s.settings, "show_streak", True)),
                **streak(study_days(self._s.lib, today), today)}

    def _grades(self, course_id: str, parts: Optional[list[dict[str, Any]]], saved: bool) -> dict[str, Any]:
        """The parts with IEULearn's graded work filled in where no grade was typed (coursegrades.prefill: never
        saved as typed, so it follows IEULearn), and what the final needs with them."""
        from .coursegrades import graded_items, prefill

        try:
            items = graded_items(self._s.lib, course_id)
            parts = prefill(parts or [], items) if parts else parts
        except Exception:  # noqa: BLE001 - the parts as typed
            log.warning("Final grades: IEULearn's grades could not be filled in", exc_info=True)
            items = []
        filled = sum(1 for p in parts or [] if p.get("auto"))
        return {"ok": True, "parts": parts, "saved": saved, "result": needed(parts or []),
                "letters": [{"letter": k, "from": v} for k, v in LETTERS],
                "ieulearn": {"graded": sum(1 for g in items if g.get("graded")), "filled": filled}}

    @_safe
    def final_grades(self, course_id: str) -> dict[str, Any]:
        """The parts of the course's grade: the ones the student saved, else the syllabus's; and what the final needs."""
        from .views import course_detail

        cid = str(course_id or "")
        mine = saved_parts(self._s.lib, cid)
        if mine is not None:
            return self._grades(cid, mine, True)
        d = course_detail(self._s.lib, self._s.settings, cid)
        if d is None:
            return {"ok": False, "error": t("This course is no longer in your list.")}
        return self._grades(cid, syllabus_parts(d.get("grading") or []), False)

    @_safe
    def final_grades_set(self, course_id: str, parts: Any = None) -> dict[str, Any]:
        """The parts as the student typed them, kept on this PC (none: back to the syllabus's); what the final needs."""
        cid = str(course_id or "")
        if self._s.lib.get_course(cid) is None:
            return {"ok": False, "error": t("This course is no longer in your list.")}
        if not parts:
            self._s.lib.set_meta(_meta(cid), "")
            return self.final_grades(cid)
        mine = clean_parts(parts)
        self._s.lib.set_meta(_meta(cid), json.dumps({"parts": mine}, ensure_ascii=False))
        return self._grades(cid, mine, True)
