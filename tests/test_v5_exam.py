"""One truth about each exam (5.0): the weeks a chat worked out are kept for the quiz once the student presses the
suggestion, and every dialog, the export and the Exam room use them; names match loosely and never wrongly; the chat's
AI knows the assessments and what was made, with the question and not by starting again; Claude's level is raised once."""

import datetime as dt
import json
import types

import pytest
from test_kit import env, export, read  # noqa: F401 - env is a fixture
from test_quizme import DAY, ask, env as quizme_env  # noqa: F401 - a fixture

from studia import ai, chat as chat_mod, effort, exams, made, quizzes
from studia.config import apply_patch, load_settings, save_settings, settings_path
from studia.coursesite import Announcement, Resource, Unit
from studia.domain import Course
from studia.knowledge import course_brief, course_now
from studia.plans import Scope, prep_title
from studia.views import course_detail

TODAY = dt.date.today()
START = TODAY - dt.timedelta(days=TODAY.weekday(), weeks=9)      # week 1's Monday: it is week 10 now


@pytest.fixture
def api(tmp_path):
    """Quiz 3 is in week 12 and no announcement says what it covers (made up after the owner's case); Quiz 13 and two
    syllabus exams are there to be told apart."""
    from studia.api import Api
    from studia.services import Services

    a = Api(Services())
    a._push = lambda e: None
    lib = a._s.lib
    lib.upsert_courses([Course(id="c", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability", term="T")])
    lib.merge_units("c", [Unit(f"u{w}", w, f"Hafta {w}", START + dt.timedelta(weeks=w - 1),
                               START + dt.timedelta(weeks=w - 1, days=6), "",
                               [Resource(f"w{w}", f"Week{w:02d}", f"Week{w:02d}.pdf", "pdf", "pdf", "u", "d")])
                          for w in range(1, 15)], first_sync=True)
    lib.set_course_info("c", syllabus={"language": "English", "outcomes": ["count", "use Bayes"], "grading": [],
                                       "weeks": [{"no": 8, "subject": "Midterm", "preparation": ""},
                                                 {"no": 16, "subject": "Final Exam", "preparation": ""}]})
    lib.merge_announcements("c", [Announcement("a1", "Quizzes", "Dr X", dt.datetime.combine(START, dt.time(9)),
                                               "Quiz 1\nWeek 4\nQuiz 2\nWeek 7\nQuiz 3\nWeek 12")], first_sync=True)
    return a


def _q3(rows):
    return next(e for e in rows if e["key"] == "quiz:3")


def _everywhere(a):
    """Quiz 3's weeks as each tool has them."""
    d = a.course_detail("c")["course"]
    return {"plan": _q3(a.plan_options("c")["assessments"])["weeks"], "quiz": _q3(a.quiz_options("c")["assessments"])["weeks"],
            "export": _q3(a.course_export_options("c")["assessments"])["weeks"], "course": _q3(d["assessments"])["weeks"],
            "room": a.exam_room("c", "quiz:3")["room"]["assessment"]["weeks"]}


# ------------------------------------------------------------------ weeks from a chat
def test_pressed_weeks_are_the_quizs_everywhere_and_undo_takes_them_back(api):
    guess = _everywhere(api)
    assert all(w == [9, 10, 11, 12] for w in guess.values())
    assert api.exam_match("c", "Quiz 3: subspaces")["exam"]["weeks_from"] == "guessed"          # (asking saves nothing)
    assert _everywhere(api) == guess
    r = api.exam_chat_weeks("c", "3. quiz", [10, 3, 9])
    assert r["saved"] and (r["exam"]["key"], r["exam"]["weeks"], r["exam"]["weeks_from"]) == ("quiz:3", [3, 9, 10], "chat")
    assert all(w == [3, 9, 10] for w in _everywhere(api).values())
    assert api.exam_room("c", "quiz:3")["room"]["assessment"]["origin"]["from"] == "chat"
    again = api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    assert again["ok"] and not again["saved"]                                                     # nothing new to say
    assert api.exam_undo_weeks("c", "quiz:3", r["undo"])["exam"]["weeks_from"] == "guessed"
    assert _everywhere(api) == guess


def test_a_cards_weeks_are_saved_while_the_exam_covers_just_them(api):
    """5.3.2 (exam_chat_weeks_saved, the card's done state): a press, its Undo, a second press, the student's own
    weeks, weeks the exam had already and a later announcement; asking saves nothing."""
    saved = lambda weeks, name="Quiz 3": api.exam_chat_weeks_saved("c", name, weeks)["saved"]   # noqa: E731
    guess = _everywhere(api)
    assert not saved([3, 9, 10]) and saved([12, 11, 10, 9]) and _everywhere(api) == guess     # (the guess already)
    r = api.exam_chat_weeks("c", "3. quiz", [3, 9, 10])
    assert saved([10, 3, 9]) and saved([3, 9, 10, 29]) and not saved([9, 10, 11, 12])       # (29: no such week)
    room = api.exam_room("c", "quiz:3")["room"]["assessment"]
    assert room["weeks"] == [3, 9, 10] and room["origin"]["from"] == "chat"                  # the exam plan, its room
    api.exam_undo_weeks("c", "quiz:3", r["undo"])
    assert not saved([3, 9, 10])
    assert api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])["saved"] and saved([3, 9, 10])    # a second press
    api.exam_set_weeks("c", "quiz:3", [11])
    assert not saved([3, 9, 10]) and saved([11])                                              # the student's own
    assert api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])["ask"] and not saved([3, 9, 10])    # (Keep mine)
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10], True)
    assert saved([3, 9, 10])
    api._s.lib.merge_announcements("c", [Announcement("a2", "About Quiz 3", "Dr X", dt.datetime.combine(TODAY, dt.time(0)),
                                                      "Quiz 3 will cover weeks 9 and 10.")], first_sync=False)
    api.exam_set_weeks("c", "quiz:3", [])
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    api._s.lib.merge_announcements("c", [Announcement("a3", "Quiz 3 again", "Dr X", dt.datetime.combine(TODAY, dt.time(1)),
                                                      "Quiz 3 will cover weeks 10 and 11.")], first_sync=False)
    assert not saved([3, 9, 10]) and saved([10, 11])                                          # a later announcement
    assert api.exam_chat_weeks_saved("c", "Quiz 9", [3]) == {"ok": True, "exam": None, "saved": False}
    assert not saved([]) and not saved([29])
    assert not api.exam_chat_weeks_saved("gone", "Quiz 3", [3])["ok"]


def test_a_plans_prompt_has_the_saved_weeks_not_the_announced_ones(api):
    """The dialogs say weeks 3, 9 and 10, and the AI was told the announced ones."""
    from studia.plans import gather

    api._s.lib.merge_announcements("c", [Announcement("a2", "About Quiz 3", "Dr X", dt.datetime.combine(TODAY, dt.time(0)),
                                                      "Quiz 3 will cover weeks 9 and 10.")], first_sync=False)
    line = lambda: next(x for x in gather(api._s.lib, api._s.settings, "c", Scope(weeks=[9]))["pack"].splitlines()   # noqa: E731
                        if x.startswith("  Quiz 3: week 12"))
    assert line().endswith("covers weeks 9–10")
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    assert line().endswith("covers week 3, weeks 9–10")


def test_undo_goes_back_to_the_chat_before_and_never_over_a_later_choice(api):
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10, 11])
    r = api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    e = api.exam_undo_weeks("c", "quiz:3", r["undo"])["exam"]
    assert (e["weeks"], e["weeks_from"]) == ([3, 9, 10, 11], "chat")
    r = api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    api.exam_set_weeks("c", "quiz:3", [5])
    assert api.exam_undo_weeks("c", "quiz:3", r["undo"])["exam"]["weeks"] == [5]                   # set since: stays


def test_the_students_own_weeks_stay_until_they_say_so(api):
    api.exam_set_weeks("c", "quiz:3", [11])
    r = api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    assert r["ask"] and not r["saved"] and r["weeks"] == [3, 9, 10] and r["exam"]["weeks"] == [11]
    assert _everywhere(api)["plan"] == [11]
    r = api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10], True)
    assert r["saved"] and _everywhere(api)["plan"] == [3, 9, 10]
    e = api.exam_undo_weeks("c", "quiz:3", r["undo"])["exam"]
    assert (e["weeks"], e["weeks_from"]) == ([11], "yours")


def test_a_later_announcement_of_the_coverage_wins_over_the_chat(api):
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    api._s.lib.merge_announcements("c", [Announcement("a2", "About Quiz 3", "Dr X", dt.datetime.combine(TODAY, dt.time(0)),
                                                      "Quiz 3 will cover weeks 9 and 10.")], first_sync=False)
    e = _q3(api.course_detail("c")["course"]["assessments"])
    assert (e["weeks"], e["weeks_from"]) == ([9, 10], "announced")
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])                        # pressed knowing it: the student's word
    e = _q3(api.course_detail("c")["course"]["assessments"])
    assert (e["weeks"], e["weeks_from"]) == ([3, 9, 10], "chat")


def _say(a, title, body, aid="a2"):
    a._s.lib.merge_announcements("c", [Announcement(aid, title, "Dr X", dt.datetime.combine(TODAY, dt.time(0)), body)],
                                 first_sync=False)
    return a.course_detail("c")["course"]


@pytest.mark.parametrize("kind,key,title,body,los", [
    ("final", "syllabus:Final Exam:16", "Final Exam", "Final Exam will cover weeks 9 and 10. It tests LO1 and LO2.", [1, 2]),
    ("final", "syllabus:Final Exam:16", "Reminder", "The final will cover weeks 9 and 10.", []),        # (names only its weeks)
    ("final", "syllabus:Final Exam:16", "Hatırlatma", "Final 9. ve 10. haftaları kapsayacaktır.", []),
    ("midterm", "syllabus:Midterm:8", "Midterm", "The midterm will cover weeks 9 and 10. It tests LO1 and LO2.", [1, 2]),
    ("midterm", "syllabus:Midterm:8", "Reminder", "Midterm 1 will cover weeks 9 and 10.", [])])
def test_an_exam_announced_without_its_week_is_the_syllabuss(api, kind, key, title, body, los):
    """One exam, one key: what the announcement says wins over the weeks a chat had, and weeks saved go where every
    dialog reads them."""
    assert api.exam_chat_weeks("c", kind, [2, 3])["exam"]["key"] == key
    d = _say(api, title, body)
    mine = [e for e in exams.every(d, api._s.lib) if e["kind"] == kind]
    assert [(e["key"], e["weeks"], e["weeks_from"], e["los"]) for e in mine] == [(key, [9, 10], "announced", los)]
    opts = {e["key"]: e for e in api.plan_options("c")["assessments"]}
    assert (opts[key]["weeks"], opts[key]["weeks_from"]) == ([9, 10], "announced")
    assert api.exam_match("c", f"{kind} exam")["exam"]["key"] == api.exam_match("c", kind)["exam"]["key"] == key
    room = api.exam_room("c", "midterm:1" if body.startswith("Midterm 1") else f"{kind}:0")["room"]["assessment"]
    assert room["key"] == key and room["origin"]["announcement"] == {"id": "a2", "title": title}
    assert sum(x.strip().lower().startswith(kind) for x in exams.lines(d, api._s.lib)) == 1
    r = api.exam_chat_weeks("c", kind, [3, 9])                            # pressed knowing it
    assert r["saved"] and {e["key"]: e["weeks"] for e in api.plan_options("c")["assessments"]}[key] == [3, 9]


def test_a_second_midterm_announced_without_its_week_is_not_the_first(api):
    d = _say(api, "Midterm 2", "Midterm 2 will cover weeks 9 and 10. It tests LO1.")
    first = next(e for e in d["assessments"] if e["kind"] == "midterm")
    assert first["key"] == "syllabus:Midterm:8" and first["weeks_from"] == "guessed"
    assert api.exam_match("c", "Midterm 2")["exam"]["key"] == "midterm:2"
    assert api.exam_match("c", "Midterm")["exam"]["key"] == api.exam_match("c", "Midterm 1")["exam"]["key"] == "syllabus:Midterm:8"


def test_the_coverage_alone_still_makes_no_assessment(api):
    d = _say(api, "Reminder", "Midterm 2 will cover weeks 9 and 10. Quiz 7 will cover weeks 3 and 4. "
                              "The final step will cover week 5.")
    assert [e["name"] for e in d["alerts"]["plan"]] == ["Quiz 1", "Quiz 2", "Quiz 3"]
    assert len(d["assessments"]) == 5 and not any(e["covers"] for e in d["assessments"])


def test_a_name_with_its_week_is_that_exam(api):
    r = api.exam_chat_weeks("c", "Quiz 3 week 12", [3, 9])
    assert r["saved"] and r["exam"]["key"] == "quiz:3"


def test_an_exam_the_course_does_not_have_and_weeks_it_does_not_have_save_nothing(api):
    assert api.exam_chat_weeks("c", "Quiz 9", [3]) == {"ok": True, "exam": None, "saved": False}
    assert not api.exam_chat_weeks("c", "Quiz 3", [29])["saved"] and not api.exam_chat_weeks("c", "Quiz 3", [])["saved"]
    assert _everywhere(api)["plan"] == [9, 10, 11, 12]


# ------------------------------------------------------------------ names
@pytest.mark.parametrize("name,want", [
    ("Quiz 3", "Quiz 3"), ("quiz 3: subspaces", "Quiz 3"), ("Quiz 3 (subspaces)", "Quiz 3"), ("3. quiz", "Quiz 3"),
    ("Quiz #3", "Quiz 3"), ("the third quiz", "Quiz 3"), ("üçüncü quiz", "Quiz 3"), ("quiz:3", "Quiz 3"),
    ("Quiz 13", "Quiz 13"), ("13. quiz", "Quiz 13"), ("Quiz 1", "Quiz 1"), ("Quiz 2", None), ("Quiz 33", None),
    ("Quiz", None), ("Quiz 3 and 13", None), ("lab quiz 3", None), ("Quiz 3 make-up", None),
    ("Midterm", "Midterm Exam"), ("midterm exam", "Midterm Exam"), ("vize", "Midterm Exam"), ("Ara Sınav", "Midterm Exam"),
    ("Midterm 1", "Midterm Exam"), ("Midterm 2", None),
    ("Final", "Final Exam"), ("final sınavı", "Final Exam"), ("FİNAL SINAVI", "Final Exam"), ("Final Project", None),
    ("", None), ("week 3", None),
    # its number after a dash, a colon or in brackets
    ("Midterm - 2", None), ("Midterm: 2", None), ("Midterm (2)", None), ("Midterm Exam - 2", None), ("Midterm: II", None),
    ("Midterm (2nd)", None), ("Midterm - 1", "Midterm Exam"), ("Quiz - 5", None), ("Quiz: 5", None), ("Quiz - 3", "Quiz 3"),
    ("Quiz (13): subspaces", "Quiz 13"), ("Midterm: 2 and 3", None), ("Midterm (2 hours)", "Midterm Exam"),
    ("Midterm: one-sample tests", "Midterm Exam"), ("Quiz 3 - 13 things", "Quiz 3"),
    # a quiz named after an exam is no exam of the plan
    ("Final quiz", None), ("the final quiz", None), ("pre-final exam quiz", None), ("pre-midterm quiz", None),
    ("vize quizi", None), ("Final: quiz questions", "Final Exam"),
    # weeks and days are no number of its own
    ("Quiz 3 week 12", "Quiz 3"), ("Quiz 3 weeks 3, 9, 10", "Quiz 3"), ("Quiz 3 hafta 8", "Quiz 3"),
    ("Quiz 3 8. ve 9. hafta", "Quiz 3"), ("8. hafta 3. quiz", "Quiz 3"), ("week 8. Quiz 3", "Quiz 3"),
    ("Quiz 3, 8. hafta", "Quiz 3"), ("Quiz 3 / 12 December", "Quiz 3"), ("Quiz 3 12 Aralık 2026", "Quiz 3"),
    ("Quiz 3 2026-12-14 10:30", "Quiz 3"), ("Midterm 14 November", "Midterm Exam"), ("vize 14 Kasım", "Midterm Exam"),
    ("Midterm: 14 November", "Midterm Exam"), ("midterm 8. hafta", "Midterm Exam"), ("Midterm week 8", "Midterm Exam"),
    ("Midterm 2 week 8", None), ("Midterm 2 14 November", None), ("Midterm 2 may be late", None),
    ("Quiz 3. hafta", None), ("quiz 3-4. hafta", None), ("quiz 3 ve 4. hafta", None), ("Quiz 3 December", None),
    ("Midterm 2 December", None), ("Quiz 3 may be hard", "Quiz 3"),
])
def test_the_one_matcher(name, want):
    d = {"assessments": [{"key": f"quiz:{n}", "kind": "quiz", "no": n, "name": f"Quiz {n}", "ahead": True} for n in (1, 3, 13)]
         + [{"key": "syllabus:Midterm Exam:8", "kind": "midterm", "no": 0, "name": "Midterm Exam", "ahead": True},
            {"key": "syllabus:Final Exam:16", "kind": "final", "no": 0, "name": "Final Exam", "ahead": True}]}
    assert (exams.match(d, name) or {}).get("name") == want


def test_two_midterms_stay_two():
    d = {"assessments": [{"key": f"midterm:{n}", "kind": "midterm", "no": n, "name": f"Midterm {n}", "ahead": True} for n in (1, 2)]}
    assert [(exams.match(d, x) or {}).get("name") for x in ("Midterm 1", "2. vize", "Midterm", "Midterm 3")] == \
        ["Midterm 1", "Midterm 2", None, None]


def test_an_exam_the_app_does_not_know_keeps_its_name_to_the_document():
    sc = Scope.from_json({"kind": "prep", "weeks": [3, 9], "focus": "  Quiz 5:  subspaces ", "deadline": "2026-12-18"})
    assert (sc.focus, sc.deadline) == ("Quiz 5: subspaces", "2026-12-18")
    assert prep_title(sc, {"weeks": [{"no": 3}]}) == "Quiz 5: subspaces study guide"
    assert quizzes._focus({"assessments": [], "syllabus": {}}, sc)["name"] == "Quiz 5: subspaces"


# ------------------------------------------------------------------ what the chat's AI reads
def test_the_brief_says_each_exams_weeks_and_calls_a_guess_a_guess(api):
    s = api._s
    text = course_brief(s.lib, s.settings, "c")
    line = next(x for x in text.splitlines() if x.startswith("  Quiz 3:"))
    assert "week 12" in line and "weeks 9–12" in line and "guess" in line
    assert "  Final Exam:" in text and "  Midterm:" in text                                       # (the syllabus's too)
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    line = next(x for x in course_now(s.lib, s.settings, "c").splitlines() if x.startswith("  Quiz 3:"))
    assert "covers week 3, weeks 9–10 (saved by the student from a chat)" in line


def _plan(lib, pid, kind, title, text="", **scope):
    lib.create_plan(pid, "c", {"kind": kind, **scope}, title)
    lib.update_plan(pid, status="done", result={"markdown": text})


def test_what_was_made_is_listed_and_found_in_both_languages(api):
    lib = api._s.lib
    _plan(lib, "p1", "prep", "Quiz 2 review sheet", "## Key ideas\n\nBayes.", focus="Quiz 2", weeks=[5, 6])
    _plan(lib, "p2", "prep", "Quiz 3 review sheet", "## Key ideas\n\nSubspaces.", focus="Quiz 3", weeks=[9, 10])
    _plan(lib, "p3", "sheet", "Weeks 9–10 cheatsheet", weeks=[9, 10])
    lib.create_plan("p4", "c", {"kind": "prep", "weeks": [1]}, "Not finished")
    brief = course_brief(lib, api._s.settings, "c")
    assert "study guide “Quiz 3 study guide”" in brief and "(id p2)" in brief and "Not finished" not in brief
    assert "review sheet" not in brief                          # (the AI says these names back to the student)
    items = made.finished(lib, "c")
    ids = lambda q: sorted(x["id"] for x in made.about(items, q))                                 # noqa: E731
    assert ids("Is my review sheet for quiz 3 enough?") == ids("Quiz 3 rehberim yeterli mi?") == ["p2"]
    assert ids("quiz 2 tekrar özetimde Bayes var mı?") == ["p1"]
    assert ids("Formül kâğıdımda ne eksik?") == ids("what is missing on my cheatsheet?") == ["p3"]
    assert ids("make me a review sheet for quiz 3") == ids("When is quiz 3?") == []
    text, whole = made.asked(lib, "c", "Is my review sheet for quiz 3 enough?")
    assert "Subspaces." in text and [x[0] for x in whole] == ["p2"]


def test_a_plan_goes_only_with_a_question_that_points_to_it(api):
    """The plan for this week, in the video: words of any course, and the newest plan went with them."""
    lib = api._s.lib
    _plan(lib, "p1", "videos", "Heaps and hashing", weeks=[9])
    _plan(lib, "p2", "sheet", "Weeks 9–10 cheatsheet", weeks=[9, 10])
    _plan(lib, "p3", "videos", "Subspaces for the quiz", focus="Quiz 3", weeks=[10])
    items = sorted(made.finished(lib, "c"), key=lambda x: x["id"], reverse=True)                  # (p3 the newest)
    ids = lambda q: sorted(x["id"] for x in made.about(items, q))                                 # noqa: E731
    for q in ("What is the plan for this week?", "In the video, what is said?", "What does that video say in week 9?",
              "bu hafta plan ne?", "Videoda ne diyor?", "Is this the plan of the lecturer?", "What is on this week's plan?",
              "Is a cheatsheet allowed in the exam?", "In my opinion the videos are long", "Which guide should I follow?"):
        assert ids(q) == [], q
    for q in ("Is my plan enough?", "What comes first in this video plan?", "planım yeterli mi?", "Is the plan you made enough?",
              "Çalışma planımda ne var?", "Which of my videos is the longest?"):
        assert ids(q) == ["p3"], q                                                                 # the newest
    for q in ("What is missing on the cheatsheet?", "cheatsheet'imde ne eksik?", "Explain my linear algebra cheatsheet",
              "Is there a cheatsheet for week 9?", "Formül kâğıdındaki üçüncü formül ne?"):
        assert ids(q) == ["p2"], q
    assert ids("Is the video for quiz 3 enough?") == ["p3"] and ids("Is Heaps and hashing the right plan?") == ["p1"]


def test_a_video_plans_text_says_what_is_the_students_lecture_and_what_is_missing():
    import plan_cases

    r = plan_cases.new_plan()
    text = made.text_of({"scope": {"kind": "videos"}, "result": r})
    n = next(it["n"] for it in r["items"] if it.get("kind") == "lecture")
    assert f"#{n} “Your lecture of 2026-11-04, part 1”, 12 min" in text and "()" not in text
    assert "## Videos and lecture parts" in text and "(Algo Lectures)" in text and "It covers everything it found in weeks 6–8." in text
    r["completeness"].update(complete=False, missing_list=["spot clustering (Linear probing)"])
    assert "Not covered by it: spot clustering (Linear probing)." in made.text_of({"scope": {"kind": "videos"}, "result": r})
    old = made.text_of({"scope": {"kind": "videos"}, "result": plan_cases.old_plan()})
    assert "Complete for Quiz 2" in old and "## Videos\n" in old


def test_the_list_and_the_text_stay_small(api):
    lib = api._s.lib
    for n in range(20):
        _plan(lib, f"q{n}", "prep", f"Review sheet {n}", "\n\n".join(f"## Part {i}\n\n" + "word " * 200 for i in range(40)), weeks=[n % 14 + 1])
    assert len(made.lines(lib, "c")) <= made.LISTED and len("\n".join(made.lines(lib, "c"))) <= made.LISTED_CHARS
    text, whole = made.asked(lib, "c", "Is my last review sheet enough?")
    assert 0 < len(text) < made.TEXT_CHARS + 500 and whole == []


def test_claudes_process_gets_the_news_with_a_question_and_is_not_started_again(api):
    """The course's information changed, or a plan is asked about: it goes with the question, once."""
    lib, svc = api._s.lib, chat_mod.ChatService(api._s)
    chat = {"id": "x", "course_id": "c", "scope": {}}
    session = types.SimpleNamespace(course_now=svc._course_now(chat), made_given=set())       # (no seed: Claude keeps it)
    assert svc._course_news(chat, session, "When is it?", [], False)[:2] == ("", "")
    _plan(lib, "p2", "prep", "Quiz 3 review sheet", "Subspaces.", focus="Quiz 3", weeks=[9, 10])
    api.exam_chat_weeks("c", "Quiz 3", [3, 9, 10])
    news, about, given, now = svc._course_news(chat, session, "Is my quiz 3 review sheet enough?", [], False)
    assert "saved by the student from a chat" in news and "Subspaces." in about
    session.course_now, session.made_given = now, given
    assert svc._course_news(chat, session, "Is my quiz 3 review sheet enough?", [], False)[:2] == ("", "")
    other = types.SimpleNamespace(course_now=now, made_given=set(), seed=[])                  # one that keeps nothing
    history = [{"role": "user", "text": "Is my quiz 3 review sheet enough?"}]
    assert "Subspaces." in svc._course_news(chat, other, "And its second part?", history, False)[1]


def test_the_ai_can_offer_to_save_an_exams_weeks():
    text = chat_mod.system_prompt(1, "full", False)
    assert "exam_weeks" in text and "get_ready" in text


def test_an_answers_buttons_are_marked_as_naming_all_the_weeks(quizme_env):
    """Only then does pressing one save its weeks: an answer from before 5.0 has no mark (chatactions.js)."""
    chat = quizme_env.svc.create("c", [DAY])
    with_ = 'Weeks 3 and 9.\n```ieustudia\n{"action": "prep_pack", "focus": "Quiz 3", "weeks": [3, 9]}\n```'
    e, _ = ask(quizme_env, chat["id"], "Which weeks?", with_)
    assert e["usage"]["all_weeks"] is True
    assert quizme_env.lib.chat_messages(chat["id"])[1]["usage"]["all_weeks"] is True
    e, _ = ask(quizme_env, chat["id"], "Thanks", "Good luck!")
    assert "all_weeks" not in e["usage"]


def test_the_exported_brief_says_the_weeks_came_from_a_chat(env):
    e = next(x for x in course_detail(env.lib, env.settings, "c")["assessments"] if x["key"] == "quiz:2")
    quizzes.set_weeks(env.lib, "c", "quiz:2", [1, 3], "chat", e)
    start = read(export(env, weeks=[1, 3], focus="quiz:2"), "00 Start here.md")
    assert "- It covers: week 1, week 3 (as I settled it in a chat in IEUStudia)." in start


# ------------------------------------------------------------------ Claude's reasoning
def _saved(**raw):
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    settings_path().write_text(json.dumps(raw), encoding="utf-8")
    return load_settings()


def _levels(**claude):
    return {"ai_effort": {**{f"{p}.{u}": "low" for p in ("chatgpt", "codex", "claude") for u in effort.USES},
                          **{f"local.{u}": "off" for u in effort.USES}, **{f"claude.{k}": v for k, v in claude.items()}}}


def test_a_saved_low_is_raised_once_and_a_later_low_stays():
    s = _saved(**_levels())
    assert [s.ai_effort[f"claude.{u}"] for u in effort.USES] == ["medium", "medium", "low", "low"]
    assert all(s.ai_effort[f"{p}.{u}"] == "low" for p in ("chatgpt", "codex") for u in effort.USES)
    assert all(s.ai_effort[f"local.{u}"] == "off" for u in effort.USES) and s.claude_raised == "new"
    s = apply_patch(s, {"claude_raised": "done"})                                  # the page's "Got it"
    s = apply_patch(s, {"ai_effort": {**s.ai_effort, "claude.chat": "low"}})
    save_settings(s)
    s = load_settings()
    assert (s.ai_effort["claude.chat"], s.ai_effort["claude.plan"], s.claude_raised) == ("low", "medium", "done")


def test_low_chosen_before_the_line_is_dismissed_stays_too():
    s = _saved(**_levels())
    save_settings(apply_patch(s, {"ai_effort": {**s.ai_effort, "claude.chat": "low"}}))
    s = load_settings()
    assert s.ai_effort["claude.chat"] == "low" and s.claude_raised == "new"


def test_a_chosen_higher_level_and_a_new_student_are_told_nothing():
    s = _saved(**_levels(chat="high", plan="xhigh"))
    assert (s.ai_effort["claude.chat"], s.ai_effort["claude.plan"], s.claude_raised) == ("high", "xhigh", "done")
    settings_path().unlink()
    s = load_settings()
    assert s.ai_effort["claude.chat"] == "medium" and s.claude_raised == "done"
    s = apply_patch(s, {"ai_effort": {**s.ai_effort, "claude.chat": "low"}})       # a first choice of Low is one
    save_settings(s)
    assert load_settings().ai_effort["claude.chat"] == "low"


def test_the_page_repeats_the_defaults():
    import re
    from pathlib import Path

    js = (Path(effort.__file__).parent / "web" / "effort.js").read_text(encoding="utf-8")
    cloud = dict(re.findall(r'(\w+): "(\w+)"', re.search(r"const CLOUD = \{(.*?)\}", js).group(1)))
    assert cloud == effort.defaults("claude") == effort.defaults("chatgpt") and "claude: CLOUD" in js
    assert ai._thinking_env("haiku", "medium") and not ai._thinking_env("haiku", "high")
