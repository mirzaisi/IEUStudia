"""5.0, round 4 (study), the Python side, with made-up courses and announcements: an exam's weeks guessed from the
outcomes it was announced with ("Quiz 4 15. hafta LO7–LO8": the weeks that teach them, from the week of the one
before it), a table's coverage column with weeks, a study guide's names (its file, folder and PDF header: Study guide,
not review sheet; one made before keeps its place), what its references can open, card sets named by their weeks, a
cheatsheet's unit kept with its word, and KaTeX written into a kept page (no katex folder beside the student's files)."""

import datetime as dt
import types
from pathlib import Path

from studia import cheatsheet, i18n, quizzes, studypack
from studia.alerts import assessment_plan
from studia.cards import set_title
from studia.outputs.mathmd import katex_tags
from studia.plans import GUIDES_DIR, Scope, _guide_name, prep_title

# a made-up linear algebra course: eight outcomes, sixteen weeks (the eighth and the last are exams)
OUTCOMES = ["reduce a system to its echelon form", "find the inverse of a matrix", "model networks with linear systems",
            "evaluate determinants", "decide the linear independence of vectors", "identify vector spaces and subspaces",
            "compute the eigenvalues of a matrix and its eigenvectors", "describe the inner product"]
TOPICS = {1: "Linear systems, row reduction and echelon form", 2: "The matrix equation Ax=b", 3: "Linear independence",
          4: "Network models", 5: "Matrix operations, the inverse of a matrix", 6: "The invertible matrix theorem", 7: "Determinants",
          8: "Midterm Exam", 9: "Vector spaces and subspaces", 10: "Null spaces, bases", 11: "Dimension and rank",
          12: "Eigenvalues and eigenvectors, diagonalization", 13: "Inner product, length and orthogonality",
          14: "The Gram-Schmidt process", 15: "Semester review", 16: "Final Exam"}


def _course(plan, covered=()):
    weeks = [{"no": n, "topic_en": s, "topic_tr": "", "exam": "Exam" in s, "past": False, "start": "", "end": ""}
             for n, s in TOPICS.items()]
    return {"id": "c", "outcomes_en": OUTCOMES, "outcomes_tr": [], "weeks": weeks,
            "alerts": {"plan": plan, "covered": list(covered)}}


def _ann(body, title="Quiz Takvimi"):
    return {"id": "a1", "title": title, "body": body, "posted_at": "2026-10-05T09:00", "first_seen": ""}


TABLE = ("Sevgili öğrenciler, quiz ve ara sınav takvimi aşağıdaki gibidir.\nSınav\nHafta\nKapsam\n"
         "Quiz 1\n5. hafta\nLO1–LO2\nQuiz 2\n7. hafta\nLO3–LO4\nAra Sınav\n8. hafta\n—\nQuiz 3\n12. hafta\nLO5–LO6\n"
         "Quiz 4\n15. hafta\nLO7–LO8")


# ------------------------------------------------------------------ item 12: the weeks an exam covers
def test_an_outcome_answers_to_the_weeks_whose_topics_name_it():
    d = _course([])
    assert quizzes.lo_weeks(d, [7]) == [12] and quizzes.lo_weeks(d, [8]) == [13]
    assert quizzes.lo_weeks(d, [7, 8]) == [12, 13]
    assert quizzes.lo_weeks(d, [2]) == [5]                      # "matrix" is in four weeks' topics: says nothing
    assert quizzes.lo_weeks(d, []) == [] and quizzes.lo_weeks({"weeks": [], "outcomes_en": OUTCOMES}, [7]) == []
    assert quizzes.lo_weeks(d, [99]) == []


def test_a_quiz_announced_with_its_outcomes_is_guessed_from_the_weeks_that_teach_them():
    """MATH 250-like: Quiz 4 in week 15 with LO7–LO8 was guessed as weeks 13–15 (the weeks since Quiz 3): week 12
    teaches LO7, after Quiz 3 that week."""
    plan = assessment_plan([_ann(TABLE)])
    assert [(e["name"], e["week"], e["los"], e["covers"]) for e in plan if e["kind"] == "quiz"] == \
        [("Quiz 1", 5, [1, 2], []), ("Quiz 2", 7, [3, 4], []), ("Quiz 3", 12, [5, 6], []), ("Quiz 4", 15, [7, 8], [])]
    got = {e["name"]: e for e in quizzes.assessments(_course(plan))}
    q4 = got["Quiz 4"]
    assert (q4["weeks"], q4["weeks_from"], q4["guess_los"]) == ([12, 13, 14, 15], "guessed", True)
    # the others: their outcomes are taught in the weeks guessed already (or before the one before them): as before
    assert (got["Quiz 1"]["weeks"], got["Quiz 1"]["guess_los"]) == ([1, 2, 3, 4, 5], False)
    assert (got["Quiz 2"]["weeks"], got["Quiz 2"]["guess_los"]) == ([6, 7], False)
    assert (got["Quiz 3"]["weeks"], got["Quiz 3"]["guess_los"]) == ([9, 10, 11, 12], False)


def test_a_guess_from_outcomes_never_reaches_before_the_one_before_it_and_a_stated_week_wins():
    d = _course([])
    # LO5 is taught in week 3 too (linear independence): Quiz 3 after a midterm in week 8 doesn't go back there
    assert quizzes._guess(d, {"week": 12, "los": [5, 6]}, 9) == ([9, 10, 11, 12], False)
    assert quizzes._guess(d, {"week": 15, "los": []}, 13) == ([13, 14, 15], False)
    # what an announcement says it covers wins over any guess, a single week too
    plan = assessment_plan([_ann(TABLE), _ann("Quiz 4 14. haftanın konularını kapsayacak.", "Quiz 4")])
    q4 = next(e for e in quizzes.assessments(_course(plan)) if e["name"] == "Quiz 4")
    assert (q4["weeks"], q4["weeks_from"]) == ([14], "announced")


def test_a_tables_coverage_column_with_weeks_is_what_each_one_covers():
    rows = "Sınav\nHafta\nKapsam\nQuiz 3\n12. hafta\n9-11. haftalar\nQuiz 4\n15. hafta\n14. hafta"
    plan = assessment_plan([_ann(rows)])
    assert [(e["name"], e["week"], e["covers"]) for e in plan] == [("Quiz 3", 12, [9, 10, 11]), ("Quiz 4", 15, [14])]
    english = assessment_plan([_ann("Exam\nWeek\nCoverage\nQuiz 2\nWeek 7\nWeeks 5-6")])
    assert [(e["name"], e["week"], e["covers"]) for e in english] == [("Quiz 2", 7, [5, 6])]
    # no coverage column: a second week is not taken for one (the held week stays as it was read)
    plain = assessment_plan([_ann("Quiz 3\n12. hafta\n9-11. haftalar")])
    assert [(e["name"], e["week"], e["covers"]) for e in plain] == [("Quiz 3", 12, [])]
    # outcomes in the coverage column: no weeks from them there (they are its outcomes)
    assert [e["covers"] for e in assessment_plan([_ann(TABLE)])] == [[], [], [], [], []]
    # on one line with its header ("Exam | Week | Coverage")
    piped = assessment_plan([_ann("Exam | Week | Coverage\nQuiz 2\nWeek 7\nWeeks 5-6")])
    assert [(e["name"], e["week"], e["covers"]) for e in piped] == [("Quiz 2", 7, [5, 6])]


def test_a_make_up_week_or_a_word_like_topics_is_no_coverage():
    """Review: "Konular" alone turned coverage on, and a make-up's week was read as what it covers."""
    def covers(body):
        return [(e["name"], e["week"], e["covers"]) for e in assessment_plan([_ann(body)])]

    assert covers("Sınav takvimi\nKonular\nAra Sınav\n8. hafta, telafisi 10. hafta") == [("Midterm", 8, [])]
    assert covers("Topics\nQuiz 2\nWeek 7 (make-up Week 9)") == [("Quiz 2", 7, [])]
    assert covers("Scope\nQuiz 2\nWeek 7\nWeek 9") == [("Quiz 2", 7, [])]
    # a coverage column, but the make-up in its own cell, or in the held week's cell: still no coverage
    assert covers("Sınav\nHafta\nKapsam\nAra Sınav\n8. hafta\nTelafi: 10. hafta") == [("Midterm", 8, [])]
    assert covers("Sınav\nHafta\nKapsam\nAra Sınav\n8. hafta, telafisi 10. hafta") == [("Midterm", 8, [])]
    assert covers("Exam\nWeek\nCoverage\nQuiz 2\nWeek 7 weeks 5-6") == [("Quiz 2", 7, [])]
    # "Kapsam" with no week column beside it: a sentence's word, not a column
    assert covers("Kapsam\nQuiz 3\n12. hafta\n9-11. haftalar") == [("Quiz 3", 12, [])]
    # the coverage column's own cell still counts
    assert covers("Sınav\nHafta\nKapsadığı haftalar\nAra Sınav\n8. hafta\n1-7. haftalar") == [("Midterm", 8, list(range(1, 8)))]


def test_the_exam_page_and_the_chat_say_the_guess_came_from_its_outcomes():
    from studia.examroom import _origin
    from studia.exams import lines

    plan = assessment_plan([_ann(TABLE)])
    d = _course(plan)
    every = quizzes.assessments(d)
    q4 = next(e for e in every if e["name"] == "Quiz 4")
    assert _origin(every, q4) == {"from": "guessed", "since": "", "announcement": None, "los": [7, 8]}
    q3 = next(e for e in every if e["name"] == "Quiz 3")
    assert _origin(every, q3)["los"] == []
    line = next(x for x in lines({**d, "assessments": every}) if x.startswith("  Quiz 4:"))
    assert "covers weeks 12–15 (only the app's guess: nobody said it, from the weeks that teach its outcomes LO7, LO8)" in line


# ------------------------------------------------------------------ item 3: the study guide's names
def test_a_study_guide_is_named_one_in_its_file_folder_and_pdf(tmp_path, monkeypatch):
    from studia.domain import Course

    sc = Scope.from_json({"kind": "prep", "weeks": [5, 6], "focus": "Quiz 2"})
    assert prep_title(sc, {"weeks": [{"no": 5}]}) == "Quiz 2 study guide" and GUIDES_DIR == "Study guides"
    assert prep_title(Scope.from_json({"kind": "prep"}), {"weeks": [{"no": 5}, {"no": 6}]}) == "Weeks 5–6 study guide"
    # one made before 5.0 keeps its file and its folder; its PDF says the 5.0 name
    assert _guide_name("2026-11-04 - Weeks 1–7 review sheet") == "Weeks 1–7 study guide"
    assert _guide_name("2026-11-04 - Weeks 1–7 review sheet (2)") == "Weeks 1–7 study guide (2)"
    assert _guide_name("2026-11-04 - Quiz 2 study guide") == "Quiz 2 study guide"
    old = tmp_path / "Review sheets" / "2026-11-04 - Weeks 1–7 review sheet.md"
    old.parent.mkdir()
    old.write_text("x", encoding="utf-8")
    pages = []

    def fake_print(page, pdf):
        pages.append(Path(page).read_text(encoding="utf-8"))
        Path(pdf).write_bytes(b"%PDF fake")
        return True

    monkeypatch.setattr(studypack, "print_pdf", fake_print)
    s = types.SimpleNamespace(lib=types.SimpleNamespace(get_course=lambda cid: Course(id="c", title="t", code="EEE 215", name="Circuits")))
    plan = {"id": "p", "course_id": "c", "status": "done", "created_at": "2026-11-04T18:10:38",
            "result": {"kind": "prep", "title": "x", "file": str(old), "markdown": "## Practice\n\n> **Solution.** 6."}}
    assert studypack.make_pdf(s, plan) == old.with_suffix(".pdf")             # (beside its old file, where it is)
    assert "· Study guide</div><h1>Weeks 1–7 study guide</h1>" in pages[-1] and "review sheet" not in pages[-1].lower()
    turkish = {**plan, "result": {**plan["result"], "markdown": "## Pratik\n\nŞu soruyu çöz: bir devrenin gücü nedir? Çözümünü adım adım göster, birimlerini yaz."}}
    studypack.make_pdf(s, turkish)
    assert "· Çalışma notu</div>" in pages[-1]


def test_a_guides_references_name_the_files_and_lectures_it_read():
    from studia.api import Api

    lib = types.SimpleNamespace(get_material=lambda rid: {"w5": {"file_name": "EEE 215 Week 5 v3.pdf", "title": "Week 5"}}.get(rid))
    me = types.SimpleNamespace(_s=types.SimpleNamespace(lib=lib))
    facts = {"materials_used": [{"id": "w5", "title": "Week 5", "week": 5}, {"id": "", "title": "?"}],
             "days_used": [{"ref": "L1", "day_key": "c|2026-10-28|lecture", "date": "2026-10-28", "week": 6, "urls": {}}]}
    assert Api._guide_refs(me, facts) == {"files": [{"id": "w5", "name": "EEE 215 Week 5 v3.pdf", "title": "Week 5"}],
                                          "days": [{"day_key": "c|2026-10-28|lecture", "date": "2026-10-28", "ref": "L1"}]}


# ------------------------------------------------------------------ item 4: a card set's name
def test_a_card_set_is_named_by_its_weeks_short():
    assert set_title([5, 6]) == "Weeks 5–6 cards" and set_title([5]) == "Week 5 cards"
    assert set_title([], ["EEE 215 Week 5 v3.pdf", "EEE 215 Week 6 examples.pdf", "x.pdf"]) == "Cards from EEE 215 Week 5 v3.pdf +2"
    assert set_title([]) == "Cards"
    # (review) one made for an exam is named by it
    assert set_title([5, 6], focus="Quiz 2") == "Quiz 2 cards" and set_title([], focus=" ") == "Cards"
    i18n.set_language("tr")
    try:
        assert set_title([5, 6]) == "5–6. haftalar için kartlar"
        assert set_title([5, 6], focus="Quiz 2") == "Quiz 2 için kartlar"
    finally:
        i18n.set_language("en")


def test_my_study_names_an_old_card_set_by_its_weeks(tmp_path):
    from studia.api import Api
    from studia.domain import Course
    from studia.services import Services

    a = Api(Services())
    a._push = lambda e: None
    lib = a._s.lib
    lib.upsert_courses([Course(id="c", title="2026-1 EEE 215", code="EEE 215", name="Circuits", term="T")])
    lib.create_plan("k1", "c", {"kind": "cards", "weeks": [5, 6], "files": ["w5"]}, "Cards from EEE 215 Week 5 v3.pdf, EEE 215 Week 6…")
    lib.update_plan("k1", status="done", title="Cards from EEE 215 Week 5 v3.pdf, EEE 215 Week 6…")
    lib.create_plan("k2", "c", {"kind": "cards", "weeks": [5, 6], "focus": "Quiz 2", "files": ["w5"]}, "x")
    lib.update_plan("k2", status="done", title="Cards from EEE 215 Week 5 v3.pdf")
    rows = {x["id"]: x for x in a.study_list()["items"]}
    assert rows["k1"]["title"] == "Weeks 5–6 cards" and rows["k2"]["title"] == "Quiz 2 cards"
    assert rows["k1"]["course_code"] == "EEE 215"                     # (beside it in My study and Carry on)


# ------------------------------------------------------------------ item 7: a unit stays with its word
def test_a_unit_in_brackets_stays_with_its_word():
    e = {"kind": "formula", "name": "Power", "tex": "p = vi", "text": "", "when": "",
         "where": [{"sym": "R", "means": "resistance ($\\Omega$)"}, {"sym": "p", "means": "power (W), absorbed"}]}
    html = cheatsheet.entry_html(e)
    assert '<span class="cs-nb">resistance (⁠$\\Omega$⁠)</span>' in html
    assert '<span class="cs-nb">power (W)</span>, absorbed' in html
    assert cheatsheet._keep_units("a (b c) d") == "a (b c) d"                       # (words in brackets: no unit)
    assert ".cs-nb { white-space: nowrap; }" in cheatsheet.CSS_FILE.read_text(encoding="utf-8")


# ------------------------------------------------------------------ item 11: no katex folder beside a kept page
def test_a_kept_page_has_katex_inside_it_and_nothing_beside_it(tmp_path):
    folder = tmp_path / "Cheatsheets"
    folder.mkdir()
    tags = katex_tags(folder)
    assert list(folder.iterdir()) == []                                          # only the student's own files there
    assert 'src="katex/' not in tags and 'href="katex/' not in tags and "file:" not in tags and "url(fonts/" not in tags
    assert tags.count("data:font/woff2;base64,") == 20 and "StudiaMath.renderMath(document.body)" in tags
    assert "Copyright (c)" in tags and "Khan Academy" in tags                     # (KaTeX's MIT notice goes with it)
    body = tags.split("</style>", 1)[1]
    assert body.count("<script>") == body.count("</script>") == 4                # (no "</script" inside ends one early)
    assert katex_tags(folder) == tags                                            # (made once, kept)
