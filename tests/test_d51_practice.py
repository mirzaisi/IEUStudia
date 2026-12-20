"""5.1's practice for finals: a card that would come back after its exam is seen before it (on the SM-2 the cards
already use), "How sure are you?" kept with each answer and review (a card the student was sure of and forgot comes
back the next day) and counted as how often they were right then, and mixed practice: the course's quiz questions
mixed across its weeks, its try kept as a try of each quiz the questions come from."""

import datetime as dt
import types

import pytest

from studia import cards, practice
from studia.coursesite import Unit
from studia.domain import Course
from studia.library import Library
from studia.plans import Scope

NOW = dt.datetime(2026, 12, 21, 10, 0)            # a Monday
LEARNT = {"interval": 10.0, "ease": 2.5, "reps": 5, "lapses": 0, "step": -1, "relearn": False, "first": "x",
          "last": "2026-12-11T10:00:00"}
MIDTERM = {"key": "midterm:2", "name": "Midterm 2", "date": "2026-12-25", "weeks": [5, 6]}
FINAL = {"key": "final:0", "name": "Final", "date": "2027-01-08", "weeks": list(range(1, 15))}


def card(i, week=5, **extra):
    return {"id": f"x{i}", "q": f"q{i}", "a": "a", "origin": "lecture", "source": {"day_key": "d"}, "week": week,
            "stressed": False, **extra}


@pytest.fixture
def lib(tmp_path):
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability", term="T")])
    lib.merge_units("c", [Unit("u1", 0, "Week 1", dt.date(2026, 9, 21), dt.date(2026, 9, 27), "", [])],
                    first_sync=True)
    return lib


def put(lib, cid, state):
    with lib._lock:
        lib.db.execute("INSERT INTO card_state(card_id, course_id, due, interval, ease, reps, lapses, step, relearn, "
                       "first, last) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (cid, "c", state["due"], state["interval"], state["ease"], state["reps"], state["lapses"],
                        state["step"], int(state["relearn"]), state["first"], state["last"]))
        lib.db.commit()


# ------------------------------------------------------------------ F2: seen before the exam
def test_an_answer_never_sends_a_card_past_the_day_before_its_exam():
    by = cards.exam_cap(MIDTERM)
    assert by == dt.datetime(2026, 12, 24, 4, 0)                    # the start of the day before
    plain = cards.schedule(LEARNT, "good", NOW)
    assert plain["due"].startswith("2027-01-15") and plain["interval"] == 25
    s = cards.schedule(LEARNT, "good", NOW, by)
    assert s["due"] == "2026-12-24T04:00:00" and s["interval"] == 10    # only its day comes forward: 10 kept
    assert cards.preview(LEARNT, NOW, by)["good"] == 3 * 86400          # the button says "3 days", not "25 days"
    # a learning step stays as it was (minutes), and so does a card already due before the exam
    assert cards.schedule(None, "good", NOW, by)["due"] == "2026-12-21T10:10:00"
    soon = cards.schedule({**LEARNT, "interval": 1.0}, "good", NOW, by)
    assert soon["due"] == "2026-12-23T04:00:00" and soon["interval"] == 2.5
    # the exam tomorrow: the card was just seen today, so it isn't brought back today again
    eve = dt.datetime(2026, 12, 24, 12, 0)
    assert cards.schedule(LEARNT, "good", eve, by)["due"].startswith("2027-01-18")


def test_a_card_pulled_before_an_exam_keeps_the_spacing_it_had_earned():
    # 60 days apart, answered Good two days before an exam: back the day before it, but its interval stays 60, so
    # the next Good after the exam goes on from there (60 x 2.5 = 150), not from the 2 days it waited
    far = {**LEARNT, "interval": 60.0}
    now = dt.datetime(2026, 12, 20, 10, 0)
    by = cards.exam_cap({"date": "2026-12-23"})
    s = cards.schedule(far, "good", now, by)
    assert s["due"] == "2026-12-22T04:00:00" and s["interval"] >= 60
    assert cards.preview(far, now, by)["good"] == 2 * 86400              # the button: "2 days"
    after = cards.schedule(s, "good", dt.datetime(2026, 12, 22, 10, 0))
    assert after["interval"] == 150


def test_a_card_waiting_past_its_exam_is_due_the_day_before_and_counted_so(lib):
    put(lib, "x1", {**LEARNT, "due": "2027-01-10T04:00:00"})                # after the midterm: pulled
    put(lib, "x2", {**LEARNT, "due": "2026-12-22T04:00:00"})                # before it: stays
    put(lib, "x3", {**LEARNT, "due": "2027-01-10T04:00:00", "last": "2026-12-24T09:00:00"})   # seen on the day
    put(lib, "x4", {**LEARNT, "due": "2027-01-10T04:00:00", "step": 0})     # in learning: its minutes
    put(lib, "x5", {**LEARNT, "due": "2027-02-10T04:00:00"})                # week 9: the final's
    deck = [card(1), card(2), card(3), card(4), card(5, week=9), card(6, week=None, weeks=[5, 6])]
    st = cards.states_before_exams(cards.states(lib, "c"), deck, [MIDTERM, FINAL])
    assert st["x1"]["due"] == "2026-12-24T04:00:00" and st["x1"]["pulled"] == "Midterm 2"
    assert "pulled" not in st["x2"] and "pulled" not in st["x3"] and "pulled" not in st["x4"]
    assert st["x5"]["due"] == "2027-01-07T04:00:00" and st["x5"]["pulled"] == "Final"
    assert cards.exam_for(deck[5], [MIDTERM]) == MIDTERM                # (a missed question: all its quiz's weeks)
    assert cards.exam_for(card(7, week=None, weeks=[4, 5]), [MIDTERM]) is None
    # nothing written: the next review writes its own
    assert cards.states(lib, "c")["x1"]["due"] == "2027-01-10T04:00:00"
    # the day before the midterm: x1 is among today's; the counts say for which exam
    eve = dt.datetime(2026, 12, 24, 9, 0)
    s = cards.summary(lib, deck, "c", eve, exams=[MIDTERM, FINAL])
    assert (s["due"], s["pulled"], s["pulled_for"]) == (2, 1, "Midterm 2")       # x1 pulled, x2 due anyway
    assert cards.summary(lib, deck, "c", eve)["due"] == 1                         # (without the exams: x2 only)
    assert cards.week_counts(lib, deck, "c", eve, exams=[MIDTERM])[5]["today"] == 2
    assert cards.week_counts(lib, deck, "c", eve)[5]["today"] == 1
    run = cards.session(lib, deck, "c", eve, exams=[MIDTERM, FINAL])
    one = next(c for c in run if c["id"] == "x1")
    assert one["state"]["pulled"] == "Midterm 2" and one["exam"] == "Midterm 2" and one["by"] == "2026-12-24T04:00:00"
    # its answer, with "by" sent back, keeps it before the exam (here: the exam is tomorrow, so it waits as it would)
    g = cards.grade(lib, "c", "x1", "good", NOW, by=one["by"])
    assert g["due"] == "2026-12-24T04:00:00" and g["interval"] == 10
    assert cards.grade(lib, "c", "x2", "good", NOW, by="not a date")["due"] > "2027"   # (a bad one: none)


def test_the_exams_ahead_are_kept_with_their_days_and_the_past_ones_left_out(lib):
    d = {"id": "c", "weeks": [{"no": 15, "start": "2027-01-04", "end": "2027-01-10", "classes": []}],
         "assessments": [
             {"key": "midterm:2", "name": "Midterm 2", "kind": "midterm", "week": 13, "weeks": [5, 6],
              "date": "2026-12-25"},
             {"key": "final:0", "name": "Final", "kind": "final", "week": 15, "weeks": [1, 2, 3]},   # only its week
             {"key": "quiz:2", "name": "Quiz 2", "kind": "quiz", "week": 8, "weeks": [6], "date": "2026-11-10"},
             {"key": "quiz:4", "name": "Quiz 4", "kind": "quiz", "week": 13, "weeks": [], "date": "2026-12-23"}]}
    got = cards.remember_exams(lib, "c", d, today=dt.date(2026, 12, 21))
    assert [(e["name"], e["date"], e["weeks"]) for e in got] == [("Midterm 2", "2026-12-25", [5, 6]),
                                                                  ("Final", "2027-01-04", [1, 2, 3])]
    assert cards.exams_ahead(lib, "c", dt.date(2026, 12, 21)) == got
    assert [e["name"] for e in cards.exams_ahead(lib, "c", dt.date(2026, 12, 26))] == ["Final"]
    # the day the student set wins over the week's first day
    from studia import examroom
    examroom.set_day(lib, "c", "final:0", "2027-01-07")
    assert cards.remember_exams(lib, "c", d, today=dt.date(2026, 12, 21))[1]["date"] == "2027-01-07"
    assert cards.remember_exams(lib, "c", None, today=dt.date(2026, 12, 21))[1]["date"] == "2027-01-07"
    lib.set_meta("card-exams:c", "not json")
    assert cards.exams_ahead(lib, "c") == []


# ------------------------------------------------------------------ F4: how sure
def test_a_card_forgotten_when_sure_comes_back_the_next_day_and_the_review_says_how_sure(lib):
    put(lib, "x1", {**LEARNT, "interval": 30.0, "due": "2026-12-21T04:00:00"})
    put(lib, "x2", {**LEARNT, "interval": 30.0, "due": "2026-12-21T04:00:00"})
    sure = cards.grade(lib, "c", "x1", "again", NOW, sure="sure")
    plain = cards.grade(lib, "c", "x2", "again", NOW, sure="guess")
    assert sure["interval"] == 1 and plain["interval"] == 15
    back = cards.grade(lib, "c", "x1", "good", NOW + dt.timedelta(minutes=10))
    assert back["due"] == "2026-12-22T04:00:00"                                  # tomorrow, not in 15 days
    assert cards.grade(lib, "c", "x2", "good", NOW + dt.timedelta(minutes=10))["due"].startswith("2027-01-05")
    cards.grade(lib, "c", "x1", "good", NOW, cram=True, sure="unsure")
    cards.grade(lib, "c", "x2", "easy", NOW, sure="very")                        # (not a level: kept as none)
    with lib._lock:
        rows = lib.db.execute("SELECT card_id, sure, cram FROM card_reviews ORDER BY rowid").fetchall()
    assert [tuple(r) for r in rows] == [("x1", "sure", 0), ("x2", "guess", 0), ("x1", "", 0), ("x2", "", 0),
                                        ("x1", "unsure", 1), ("x2", "", 0)]


def test_how_sure_counts_quiz_answers_and_card_reviews(lib):
    lib.create_plan("q1", "c", Scope(kind="quiz", weeks=[5]).to_json(), "Quiz")
    lib.update_plan("q1", status="done", result={"questions": [{"n": 1, "type": "mc", "q": "One?"}]})
    row = practice.save_attempt(lib, "q1", "c", {"answers": [
        {"n": 1, "got": 1, "chose": 0, "sure": "sure"}, {"n": 2, "got": 0, "chose": 1, "sure": "sure"},
        {"n": 3, "got": 0.5, "sure": "unsure"}, {"n": 4, "got": 1, "chose": 2, "sure": "maybe"},
        {"n": 5, "got": 0, "chose": 1, "from": {"plan_id": "x", "n": 9}}]})
    kept = row["answers"]
    assert kept[0]["sure"] == "sure" and "sure" not in kept[3] and "from" not in kept[4]
    put(lib, "k1", {**LEARNT, "due": "2026-12-21T04:00:00"})
    cards.grade(lib, "c", "k1", "good", dt.datetime.now(), sure="sure")
    cards.grade(lib, "c", "k1", "again", dt.datetime.now(), sure="guess")
    cal = practice.calibration(lib, "c")
    assert cal["sure"] == {"n": 3, "right": 2} and cal["unsure"] == {"n": 1, "right": 0}
    assert cal["guess"] == {"n": 1, "right": 0} and cal["n"] == 5
    assert practice.calibration(lib, "c", now=dt.datetime.now() + dt.timedelta(days=40))["n"] == 0


def test_an_older_library_gets_the_sure_column(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    db = sqlite3.connect(str(path))
    db.execute("CREATE TABLE card_reviews(card_id TEXT, course_id TEXT, at TEXT, grade TEXT, interval REAL)")
    db.execute("INSERT INTO card_reviews VALUES('k', 'c', '2026-11-01T10:00:00', 'good', 3)")
    db.commit()
    db.close()
    lib = Library(path)
    cols = {r[1] for r in lib.db.execute("PRAGMA table_info(card_reviews)")}
    assert {"cram", "sure"} <= cols
    assert lib.db.execute("SELECT sure FROM card_reviews").fetchone()[0] == ""


# ------------------------------------------------------------------ F3: mixed practice
def qs(week, n, kind="problem"):
    return [{"n": i, "type": kind, "q": f"Week {week} problem {i}?", "model": "1", "steps": ["1"],
             "source": {"kind": "file", "id": "r1", "name": "W.pdf", "page": i, "week": week}} for i in range(1, n + 1)]


def quiz(lib, pid, weeks, questions, created):
    lib.create_plan(pid, "c", Scope(kind="quiz", weeks=weeks).to_json(), f"Quiz {pid}")
    lib.update_plan(pid, status="done", result={"title": f"Quiz {pid}", "questions": questions})
    with lib._lock:
        lib.db.execute("UPDATE plans SET created_at=? WHERE id=?", (created, pid))
        lib.db.commit()


def test_mixed_practice_takes_the_next_question_from_another_week(lib):
    quiz(lib, "a", [5], qs(5, 4), "2026-11-01T10:00:00")
    quiz(lib, "b", [6], qs(6, 3) + [{"n": 9, "type": "mc", "q": "Week 5 problem 1?", "options": ["1", "2"], "answer": 0,
                                     "source": {"week": 6}}], "2026-11-02T10:00:00")      # (asked before: once)
    quiz(lib, "c7", [7, 8], [{"n": 1, "type": "short", "q": "No week of its own?", "model": "x"}], "2026-11-03T10:00:00")
    practice.save_attempt(lib, "a", "c", {"answers": [{"n": 1, "got": 1}, {"n": 2, "got": 0}]})
    lib.update_plan("b", result={**lib.plan("b")["result"], "removed": [3]})
    m = practice.mixed(lib, "c", seed="s")
    q = m["quiz"]
    assert m["weeks"] == 2 and m["questions"] == 6 and q["id"] == "mix:c" and q["result"]["coverage"]["mixed"]
    order = [(x["source"]["week"], x["from"]["plan_id"], x["from"]["n"]) for x in q["result"]["questions"]]
    assert [x["n"] for x in q["result"]["questions"]] == list(range(1, 7))
    weeks = [w for w, _, _ in order]
    assert sum(a == b for a, b in zip(weeks, weeks[1:])) == 1         # twice in a row only once week 6 has run out
    assert weeks == [5, 6, 5, 6, 5, 5]                                # (the week with more left goes first)
    five = [n for w, _, n in order if w == 5]
    assert five == [2, 3, 4, 1]                                       # missed first, never answered, then right
    assert ("b", 3) not in {(p, n) for _, p, n in order}                  # (removed)
    assert q["result"]["coverage"]["kinds"] == {"problem": 6}
    assert practice.mixed(lib, "c", seed="s")["quiz"] == q                # the same seed: the same order
    assert len(practice.mixed(lib, "c", most=3)["quiz"]["result"]["questions"]) == 3
    assert practice.mixed(lib, "c", weeks={6})["weeks"] == 1


def test_a_mixed_try_is_kept_as_a_try_of_each_quiz_its_questions_come_from(lib):
    from studia.practice import PracticeApi

    quiz(lib, "a", [5], qs(5, 2), "2026-11-01T10:00:00")
    quiz(lib, "b", [6], qs(6, 2), "2026-11-02T10:00:00")
    api = PracticeApi()
    api._s = types.SimpleNamespace(lib=lib, settings=types.SimpleNamespace(mistake_cards=True, cards_per_day=20),
                                   day_files=lambda k: {})
    api._ai_cancel = None
    m = practice.mixed(lib, "c", seed="x")["quiz"]
    answers = [{"n": q["n"], "got": 1 if q["from"]["n"] == 1 else 0, "mark": "self", "sure": "sure", "from": q["from"]}
               for q in m["result"]["questions"]]
    r = api.mixed_attempt("c", {"answers": answers, "started_at": "2026-12-21T10:00:00"})
    assert r["ok"] and sorted(a["plan_id"] for a in r["attempts"]) == ["a", "b"]
    tries = {a["plan_id"]: a for a in practice.attempts(lib, course_id="c")}
    assert sorted(tries["a"]["only"]) == [1, 2] and tries["a"]["total"] == 2
    assert sorted(a["n"] for a in tries["a"]["answers"]) == [1, 2] and tries["a"]["score"] == 1
    assert all(a["sure"] == "sure" and "from" not in a for a in tries["b"]["answers"])
    assert len(r["carded"]) == 2                                           # the missed one of each joins the cards
    assert {x["plan_id"] for x in practice.mistakes(lib, "c")} == {"a", "b"}
    assert api.mixed_attempt("c", {"answers": [{"n": 1, "got": 0, "from": {"plan_id": "gone", "n": 1}}]})["ok"] is False
