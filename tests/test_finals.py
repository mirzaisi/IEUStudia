"""Finals week (5.1, finals.py): finals mode turns on two weeks before the first final and lists each midterm and final
ahead with its countdown, a "set the day" step for one known only by its week, and its readiness counts; Today's plan
picks one of each (lectures to transcribe, flashcards, missed questions, the weakest week); the study streak with two
freezes; and What do I need on the final? on IEU's standard letter scale, kept on this PC. A made-up course, no
network."""

import datetime as dt
import json

import pytest

from studia import cards, finals, practice
from studia.coursesite import Resource, Unit
from studia.domain import Course, Recording
from studia.plans import Scope

START = dt.date(2026, 9, 14)                  # week 1's Monday
NOW = dt.datetime(2026, 12, 20, 10, 0)        # a Sunday: the final's exam week (16) starts in 8 days
GRADING = [{"activity": "Quizzes", "number": 4, "weight": 20.0}, {"activity": "Midterm", "number": 1, "weight": 30.0},
           {"activity": "Final Project", "number": 1, "weight": 10.0}, {"activity": "Final Exam", "number": 1, "weight": 40.0}]


def _units():
    files = {3: [Resource("w3", "Week03", "Week03.pdf", "pdf", "pdf", "u", "d")]}
    return [Unit(f"u{w}", w, f"Hafta {w}", START + dt.timedelta(weeks=w - 1), START + dt.timedelta(weeks=w - 1, days=6),
                 "", files.get(w, [])) for w in range(1, 17)]


def _rec(did, day):
    return Recording(delivery_id=did, course_id="c", folder_id="f", folder_path="", name="Lecture", start=day,
                     duration_s=3000, viewer_url=f"https://v/{did}")


@pytest.fixture
def api(tmp_path):
    """MATH 240: a midterm (week 8, over) and a final exam (week 16) from the syllabus; two lectures in week 2 (one
    transcribed) and one in week 3, week 3's slides on this PC."""
    from studia.api import Api
    from studia.services import Services

    a = Api(Services())
    a._push = lambda e: None
    lib = a._s.lib
    lib.upsert_courses([Course(id="c", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability", term="T")])
    lib.merge_units("c", _units(), first_sync=True)
    lib.set_course_info("c", syllabus={"language": "English", "outcomes": ["count", "use Bayes"], "grading": GRADING,
                                       "weeks": [{"no": 8, "subject": "Midterm", "preparation": ""},
                                                 {"no": 16, "subject": "Final Exam", "preparation": ""}]})
    lib.merge_recordings("c", [_rec("r1", dt.datetime(2026, 9, 21, 9)), _rec("r2", dt.datetime(2026, 9, 23, 9)),
                               _rec("r3", dt.datetime(2026, 9, 30, 9))], first_sync=True)
    lib.set_status("r1", "done")
    p = tmp_path / "Week03.pdf"
    p.write_bytes(b"%PDF")
    lib.set_material_file("w3", str(p), 10, "u")
    return a


def _finals(api, now=NOW):
    return finals.finals(api._s, (), now)


def _quiz(lib, pid, weeks, qs):
    lib.create_plan(pid, "c", Scope(kind="quiz", weeks=weeks).to_json(), title=pid)
    lib.update_plan(pid, status="done", result={"questions": qs})


def _q(n, week=None):
    q = {"n": n, "type": "mc", "q": f"Question {n}?", "options": ["a", "b", "c", "d"], "answer": 0, "los": [1], "topic": f"T{n}"}
    if week:
        q["source"] = {"kind": "lecture", "day_key": "c|2026-09-21|lecture", "part": 1, "t": 10, "week": week}
    return q


# ------------------------------------------------------------------ finals mode
def test_finals_mode_turns_on_two_weeks_before_the_first_final(api):
    off = _finals(api, dt.datetime(2026, 12, 7, 10, 0))                 # the final's week is 21 days away
    assert off == {"on": False, "exams": [], "plan": []}
    r = _finals(api)
    assert r["on"] and [x["name"] for x in r["exams"]] == ["Final Exam"]   # (the midterm is over)
    x = r["exams"][0]
    assert x["when"]["date"] == "2026-12-28" and x["when"]["days"] == 8 and x["when"]["from"] == "week"
    assert x["needs_day"] is True                                         # only its week: the student sets the day
    assert x["counts"]["lectures"] == {"done": 1, "of": 3} and x["counts"]["files"] == {"done": 1, "of": 1}
    assert x["counts"]["practised"] == {"answers": 0, "reviews": 0} and x["counts"]["made"] == {"done": 0, "of": 0}
    assert "%" not in json.dumps(x["counts"])                             # counts, never one percentage
    # the day set (the exam schedule's): a countdown to it, and no "set the day" any more; the mode stays on, as its
    # exam week is still 8 days away
    assert api.exam_set_day("c", x["key"], "2027-01-05")["ok"]
    y = _finals(api)["exams"][0]
    assert (y["when"]["date"], y["when"]["days"], y["needs_day"]) == ("2027-01-05", 16, False)
    # a day already behind it: not listed
    assert _finals(api, dt.datetime(2027, 1, 6, 10, 0))["exams"] == []


def test_get_lectures_ready_puts_the_exams_weeks_first_only_in_finals_mode(api, monkeypatch):
    """5.3: in finals mode each lecture of the final's weeks gets its exam's place (the nearest 0); off, none, so Get
    lectures ready stays newest first. The places go to the queue with the batch."""
    import threading

    lib, s = api._s.lib, api._s.settings
    assert finals.exam_first(lib, s, (), dt.datetime(2026, 12, 7, 10, 0)) == {}          # 21 days before: off
    got = finals.exam_first(lib, s, (), NOW)
    assert {"r1", "r2", "r3"} <= set(got) and set(got.values()) == {0}
    # the batch gets them (and the order queue_order made with them)
    monkeypatch.setattr(finals, "exam_first", lambda lib, settings, jobs=(), now=None: {"r2": 0})
    asked, done = [], threading.Event()
    api._s.jobs.enqueue = lambda ids, batch=False, first=None: asked.append((list(ids), batch, first)) or len(ids)
    api._s.jobs.queue_event = lambda: {"type": "queue"}
    api._push = lambda e: e.get("type") == "catchup" and e.get("phase") in ("done", "error") and done.set()
    api._run_sync = lambda quiet=False: (api._sync_lock.release(), True)[1]
    assert api.catch_up(["c"], False)["ok"] and done.wait(10)
    assert asked == [(["r2", "r3"], True, {"r2": 0})]                     # (r1 is transcribed: not queued)


def test_the_api_answers_with_ok(api, monkeypatch):
    monkeypatch.setattr(finals, "finals", lambda svc, jobs=(), now=None: {"on": False, "exams": [], "plan": []})
    assert api.finals() == {"ok": True, "on": False, "exams": [], "plan": []}


# ------------------------------------------------------------------ today's plan
def test_todays_plan_has_one_of_each_for_the_nearest_exam(api, monkeypatch):
    lib = api._s.lib
    _quiz(lib, "q2", [2], [_q(1, 2), _q(2, 2), _q(3)])
    _quiz(lib, "q3", [3], [_q(1, 3), _q(2, 3)])
    practice.save_attempt(lib, "q2", "c", {"answers": [{"n": 1, "got": 0, "chose": 1}, {"n": 2, "got": 0, "chose": 2},
                                                       {"n": 3, "got": 0, "chose": 1}]})
    practice.save_attempt(lib, "q3", "c", {"answers": [{"n": 1, "got": 0, "chose": 1}, {"n": 2, "got": 1, "chose": 0}]})
    deck = [{"id": f"x{i}", "q": f"q{i}", "a": "a", "origin": "files", "source": {}, "week": 3, "stressed": False}
            for i in range(3)]
    monkeypatch.setattr(cards, "deck", lambda svc, cid: deck)
    plan = _finals(api)["plan"]
    assert [p["kind"] for p in plan] == ["transcribe", "cards", "mistakes", "weak"]
    by = {p["kind"]: p for p in plan}
    assert by["transcribe"]["n"] == 2 and by["transcribe"]["name"] == "Final Exam"      # r2 and r3
    # (5.3) its class days, which its Transcribe queues from Home, with each one's length for the time it says
    assert by["transcribe"]["days"] == ["c|2026-09-23|lecture", "c|2026-09-30|lecture"]
    assert by["transcribe"]["audio"] == {"c|2026-09-23|lecture": 3000, "c|2026-09-30|lecture": 3000}
    assert by["cards"]["n"] == 3                                                         # three new cards today
    assert by["mistakes"]["n"] == 4
    # the weakest week: week 2 has two questions still missed (the third has no source and its quiz is of week 2: three)
    assert (by["weak"]["week"], by["weak"]["why"], by["weak"]["n"], by["weak"]["quiz"]) == (2, "missed", 3, "q2")


def test_todays_plan_counts_the_cards_pulled_before_the_exam_as_the_session_does(api, monkeypatch):
    lib = api._s.lib
    deck = [{"id": "x1", "q": "q1", "a": "a", "origin": "files", "source": {}, "week": 3, "stressed": False}]
    monkeypatch.setattr(cards, "deck", lambda svc, cid: deck)
    with lib._lock:     # learnt, waiting until February: after the final, so it is pulled to the day before it
        lib.db.execute("INSERT INTO card_state(card_id, course_id, due, interval, ease, reps, lapses, step, relearn, "
                       "first, last) VALUES('x1','c','2027-02-01T04:00:00',40,2.5,4,0,-1,0,'2026-10-01T10:00:00',"
                       "'2026-12-01T10:00:00')")
        lib.db.commit()
    eve = dt.datetime(2026, 12, 27, 10, 0)                               # the day before the final's week starts
    plan = {p["kind"]: p for p in _finals(api, eve)["plan"]}
    kept = cards.exams_ahead(lib, "c", eve.date())                       # (the list read the course: kept fresh)
    assert [e["name"] for e in kept] == ["Final Exam"]
    assert plan["cards"]["n"] == cards.summary(lib, deck, "c", eve, exams=kept)["today"] == 1
    assert cards.summary(lib, deck, "c", eve)["today"] == 0              # (without the exam: nothing due today)


def test_home_works_out_the_exams_ahead_once_when_none_were_kept_yet(api, monkeypatch):
    # just updated to 5.1, the course's Practice tab not opened yet: Home's counts work them out once
    from studia import views

    lib, read = api._s.lib, []
    real = views.course_detail
    monkeypatch.setattr(views, "course_detail", lambda lib_, s, cid, *a, **k: read.append(cid) or real(lib_, s, cid, *a, **k))
    assert lib.get_meta("card-exams:c") is None
    assert api.practice_summary()["ok"]
    assert read == ["c"] and isinstance(json.loads(lib.get_meta("card-exams:c")), list)
    # from then on read as kept (Practice, the Exam room and Finals keep them fresh)
    assert api.practice_summary()["ok"] and read == ["c"]


def test_with_no_mistakes_the_weak_week_is_the_first_one_not_practised_yet(api):
    lib = api._s.lib
    _quiz(lib, "q2", [2], [_q(1, 2)])
    practice.save_attempt(lib, "q2", "c", {"answers": [{"n": 1, "got": 1, "chose": 0}]})
    w = {p["kind"]: p for p in _finals(api)["plan"]}["weak"]
    assert (w["week"], w["why"], w["quiz"]) == (3, "new", "")          # week 3: its slides are here, no quiz on it
    assert "mistakes" not in {p["kind"] for p in _finals(api)["plan"]}


# ------------------------------------------------------------------ the study streak
D = dt.date(2026, 12, 20)


def _days(*back):
    return {D - dt.timedelta(days=n) for n in back}


@pytest.mark.parametrize("back,want", [
    ((), (0, 2, False)),                                 # nothing yet
    ((0,), (1, 2, True)),
    ((1, 2, 3), (3, 2, False)),                          # today isn't over: the streak stands
    ((0, 2, 3), (3, 1, True)),                           # yesterday missed: a freeze kept it
    ((0, 3, 4), (3, 0, True)),                           # two days missed: both freezes
    ((0, 4, 5, 6), (1, 2, True)),                        # three missed: it started again today, with both freezes
])
def test_a_streak_keeps_on_through_two_missed_days(back, want):
    s = finals.streak(_days(*back), D)
    assert (s["days"], s["freezes"], s["today"]) == want and s["max"] == 2


def test_seven_days_in_a_row_give_a_freeze_back():
    s = finals.streak(_days(*range(1, 8), *range(9, 13)), D)     # four days, one missed, then seven in a row
    assert s["days"] == 11 and s["frozen"] == [(D - dt.timedelta(days=8)).isoformat()]
    assert s["freezes"] == 2                                          # used one, the seven days after gave it back
    s = finals.streak(_days(1, 3, 4), D)
    assert (s["days"], s["freezes"]) == (3, 1) and s["best"] == 3


def test_the_streak_counts_flashcard_reviews_and_quiz_tries_by_study_day(api):
    lib = api._s.lib
    night = dt.datetime.combine(dt.date.today() - dt.timedelta(days=2), dt.time(1, 30))
    with lib._lock:
        lib.db.execute("INSERT INTO card_reviews(card_id, course_id, at, grade, interval) VALUES('x','c',?,?,1)",
                       (night.isoformat(timespec="seconds"), "good"))    # 01:30 is still the evening before's study day
        lib.db.commit()
    lib.create_plan("q", "c", Scope(kind="quiz", weeks=[2]).to_json(), title="q")
    practice.save_attempt(lib, "q", "c", {"answers": [{"n": 1, "got": 1}]})       # now: today
    today = finals.study_day_of(dt.datetime.now().isoformat())
    days = finals.study_days(lib, today)
    assert days == {night.date() - dt.timedelta(days=1), today}
    assert finals.study_day_of("2026-12-19T03:59:00") == dt.date(2026, 12, 18)
    assert finals.study_day_of("2026-12-19T04:00:00") == dt.date(2026, 12, 19) and finals.study_day_of("junk") is None
    r = api.study_streak()
    assert r["ok"] and r["show"] is True and r["today"] is True and r["days"] >= 1
    api.update_settings({"show_streak": False})
    assert api.study_streak()["show"] is False


# ------------------------------------------------------------------ what the final needs
def test_the_syllabus_parts_mark_the_final_exam_not_the_final_project():
    parts = finals.syllabus_parts(GRADING)
    assert [(p["name"], p["weight"], p["final"]) for p in parts] == [
        ("Quizzes", 20.0, False), ("Midterm", 30.0, False), ("Final Project", 10.0, False), ("Final Exam", 40.0, True)]
    none = finals.syllabus_parts([{"activity": "Homework", "number": 1, "weight": 100}])
    assert none[-1] == {"name": "Final exam", "weight": None, "grade": None, "final": True}


def test_each_letter_says_the_final_score_it_needs_on_ieus_standard_scale():
    parts = [{"name": "Quizzes", "weight": 20, "grade": 80, "final": False},
             {"name": "Midterm", "weight": 30, "grade": 60, "final": False},
             {"name": "Project", "weight": 10, "grade": 90, "final": False},
             {"name": "Final", "weight": 40, "grade": None, "final": True}]
    r = finals.needed(finals.clean_parts(parts))            # so far 16 + 18 + 9 = 43 of 60
    assert r["ok"] and r["total"] == 100 and r["points"] == 43 and r["empty"] == 0
    got = {x["letter"]: (x["need"], x["state"]) for x in r["letters"]}
    assert [x["letter"] for x in r["letters"]] == ["AA", "BA", "BB", "CB", "CC", "DC", "DD"]
    assert got["AA"] == (118, "out") and got["BA"] == (105, "out") and got["BB"] == (93, "need")
    assert got["CC"] == (68, "need") and got["DD"] == (43, "need")      # (60 - 43) / 0.4 = 42.5: rounded up
    easy = finals.needed(finals.clean_parts([{**p, "grade": 100} if not p["final"] else p for p in parts]))
    assert {x["letter"]: x["state"] for x in easy["letters"]}["DD"] == "any"        # 60 already: any score


def test_before_any_grade_the_page_is_told_to_ask_for_them_then_the_best_letter_and_whats_missing():
    """5.3: with nothing graded every letter is out of reach, a panic screen: "graded" 0 of "parts" tells the page to
    ask for the grades instead, and while "missing" names a part (one with no name by its place) the page asks for
    that one (at 0 the best letter would read too low). A grade filled in from IEULearn counts as one. "best" is the
    highest letter still within reach."""
    parts = [{"name": "Quizzes", "weight": 20, "grade": None, "final": False},
             {"name": "", "weight": 30, "grade": None, "final": False},
             {"name": "Project", "weight": 0, "grade": None, "final": False},      # (no weight: nothing to type)
             {"name": "Final", "weight": 50, "grade": None, "final": True}]
    r = finals.needed(parts)
    assert r["ok"] and (r["parts"], r["graded"], r["empty"]) == (2, 0, 2) and r["missing"] == ["Quizzes", "Part 2"]
    assert all(x["state"] == "out" for x in r["letters"]) and r["best"] is None
    # IEULearn's average of the graded quizzes, filled in (coursegrades.prefill): that part is graded now
    filled = [{**parts[0], "grade": 90.0, "auto": {"n": 2, "names": ["Quiz 1", "Quiz 2"]}}, *parts[1:]]
    r = finals.needed(filled)
    assert (r["graded"], r["missing"]) == (1, ["Part 2"])
    assert r["best"] == {"letter": "DC", "from": 65, "need": 94, "state": "need"}    # (65 - 18) / 0.5 = 94; CC 104
    r = finals.needed([filled[0], {**parts[1], "name": "Midterm", "grade": 70}, *parts[2:]])
    assert (r["graded"], r["empty"], r["missing"]) == (2, 0, [])
    assert r["best"] == {"letter": "BA", "from": 85, "need": 92, "state": "need"}    # (85 - 18 - 21) / 0.5 = 92
    # every letter reached whatever the final: AA is the best
    rich = finals.needed([{"name": "Q", "weight": 90, "grade": 100, "final": False}, {"name": "F", "weight": 10, "final": True}])
    assert rich["best"]["letter"] == "AA" and rich["best"]["state"] == "any"
    # the final alone is the grade: nothing to type, every letter says its score
    only = finals.needed(finals.syllabus_parts([{"activity": "Final Exam", "weight": 100}]))
    assert only["parts"] == 0 and only["best"] == {"letter": "AA", "from": 90, "need": 90, "state": "need"}


def test_typed_numbers_are_kept_safe_and_one_part_is_the_final():
    parts = finals.clean_parts([{"name": " Quiz ", "weight": "25,5", "grade": "120", "final": False},
                                {"name": "x" * 200, "weight": "abc", "grade": "", "final": False},
                                {"name": "Final", "weight": "40%", "grade": 70, "final": True},
                                {"name": "Final 2", "weight": 10, "final": True}, "junk"])
    assert parts[0] == {"name": "Quiz", "weight": 25.5, "grade": 100.0, "final": False}
    assert parts[1]["weight"] is None and parts[1]["grade"] is None and len(parts[1]["name"]) == 80
    assert parts[2] == {"name": "Final", "weight": 40.0, "grade": None, "final": True}     # (the final's grade is the answer)
    assert parts[3]["final"] is False and len(parts) == 4
    r = finals.needed(parts)
    assert r["total"] == 75.5 and r["empty"] == 1                 # "Final 2" (the one with no weight isn't counted)
    assert finals.needed([{"name": "A", "weight": 50, "grade": 50, "final": False}])["why"] == "no_final"
    assert finals.needed([{"name": "F", "weight": None, "grade": None, "final": True}])["why"] == "no_weight"


def test_the_final_is_never_cut_by_the_most_parts():
    # 11 parts and the final, then "Add a part" (it goes before the final): 13, cut to 12 with the final kept last
    parts = [{"name": f"Quiz {i}", "weight": 5, "grade": 80, "final": False} for i in range(1, 12)]
    parts += [{"name": "New", "weight": "", "grade": "", "final": False}, {"name": "Final", "weight": 45, "final": True}]
    got = finals.clean_parts(parts)
    assert len(got) == finals.MAX_PARTS and got[-1]["name"] == "Final" and got[-1]["final"]
    assert [p["name"] for p in got[:-1]] == [f"Quiz {i}" for i in range(1, 12)]
    assert finals.needed(got)["ok"]
    # a syllabus with more weighted rows than that keeps its final (or the one added for it) too
    rows = [{"activity": f"Lab {i}", "weight": 2} for i in range(1, 16)] + [{"activity": "Final Exam", "weight": 40}]
    assert [p["name"] for p in finals.syllabus_parts(rows)][-2:] == ["Lab 11", "Final Exam"]
    assert len(finals.syllabus_parts(rows)) == finals.MAX_PARTS
    labs = finals.syllabus_parts([{"activity": f"Lab {i}", "weight": 5} for i in range(1, 16)])
    assert len(labs) == finals.MAX_PARTS and labs[-1]["final"] and labs[-1]["name"] == "Final exam"


def test_the_grades_are_kept_on_this_pc_and_back_to_the_syllabus_on_request(api):
    r = api.final_grades("c")
    assert r["ok"] and r["saved"] is False and r["parts"][-1]["final"] and r["result"]["ok"]
    parts = [dict(p) for p in r["parts"]]
    parts[0]["grade"] = 90
    s = api.final_grades_set("c", parts)
    assert s["saved"] and s["parts"][0]["grade"] == 90.0
    assert api.final_grades("c")["parts"][0]["grade"] == 90.0               # kept in this profile's library
    assert json.loads(api._s.lib.get_meta("final-grades:c"))["parts"][0]["grade"] == 90.0
    back = api.final_grades_set("c", [])
    assert back["saved"] is False and back["parts"][0]["grade"] is None
    assert api.final_grades_set("nope", parts)["ok"] is False
    assert api.final_grades("nope")["ok"] is False


def test_no_prompt_reads_the_grades():
    """The grades never reach the AI: no module but finals.py reads where they are kept."""
    from pathlib import Path

    src = Path(finals.__file__).parent
    readers = [p.name for p in src.rglob("*.py") if "final-grades:" in p.read_text(encoding="utf-8")]
    assert readers == ["finals.py"]
