"""The Make window's one call (api.create_options, 5.0 step 6): instead of plan_options, pack_options and
quiz_options, everything it offers at once: each week's files with their pages, its lectures, what is not on this PC
and not transcribed, the course-wide files, the assessments with their weeks and keys, the weak spots, the documents'
language and the AI."""

import datetime as dt

import pytest

from studia.coursesite import Announcement, Resource, Unit
from studia.domain import Course

START = dt.date(2026, 9, 14)                 # week 1's Monday


@pytest.fixture
def api(tmp_path):
    from studia.api import Api
    from studia.services import Services

    a = Api(Services())
    a._push = lambda e: None
    lib = a._s.lib
    lib.upsert_courses([Course(id="c", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability", term="T")])
    units = [Unit(f"u{w}", w, f"Hafta {w}", START + dt.timedelta(weeks=w - 1), START + dt.timedelta(weeks=w - 1, days=6), "",
                  [Resource("w7", "Week07", "Week07.pdf", "pdf", "pdf", "u", "d")] if w == 7 else []) for w in range(1, 13)]
    lib.merge_units("c", units, first_sync=True)
    lib.merge_announcements("c", [
        Announcement("a1", "Quizzes", "Dr X", dt.datetime(2026, 9, 20, 9), "Quiz 1\nWeek 4\nQuiz 2\nWeek 7\nQuiz 3\nWeek 12"),
        Announcement("a2", "About Quiz 3", "Dr X", dt.datetime(2026, 11, 2, 9), "Quiz 3 will cover weeks 10 and 11.")],
        first_sync=True)
    return a


def test_one_call_has_what_the_three_dialogs_asked_for(api):
    r = api.create_options("c")
    assert r["ok"] and r["course"]["code"] == "MATH 240"
    week7 = next(w for w in r["weeks"] if w["no"] == 7)
    f = week7["files"][0]
    assert (f["id"], f["name"], f["downloaded"], f["ready"]) == ("w7", "Week07.pdf", False, False) and "pages" in f
    assert week7["missing"] == ["w7"] and week7["todo_days"] == [] and week7["days"] == []
    q3 = next(a for a in r["assessments"] if a["key"] == "quiz:3")
    assert (q3["name"], q3["weeks"]) == ("Quiz 3", [10, 11]) and "on" in q3 and "ahead" in q3
    for key in ("general", "ai", "model", "weak", "quant", "language", "taught_in"):
        assert key in r, key
    assert {"missed", "attempts", "quizzes", "los", "topics"} <= set(r["weak"])
    # the same answer the quiz dialog had, so every old option keeps its data
    assert r == api.quiz_options("c")
    pack = api.pack_options("c")
    assert [w["no"] for w in r["weeks"]] == [w["no"] for w in pack["weeks"]]


def test_a_course_no_longer_in_the_list_says_so(api):
    r = api.create_options("nope")
    assert not r["ok"] and r["error"]
