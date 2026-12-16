"""Course files whose name says grades, scores, results or a list of students (materials.private_name) never go to the
AI on their own: not in a chat's choice of files (the whole course, its weeks), not counted as missing nor downloaded
for it, unticked and marked in Make, left out of study guides, plans and the exam room; only a file the student adds
by hand (Include anyway) goes. The files a chat misses are named in its notice. (Made-up names and numbers only.)"""

import datetime as dt
import types

import pytest

from studia import appconfig, chatauto, chatslides, examroom, notices, studypack
from studia.chat import ChatService
from studia.config import Settings
from studia.domain import Course
from studia.library import Library
from studia.materials import allow_students, left_out, name_left_out, private_name
from studia.plans import Scope
from studia.services import Services


@pytest.mark.parametrize("name", [
    "Lab Grades 22.10.26.pdf", "LabGrades.pdf", "lab_grades_v2.xlsx", "Midterm Results", "Quiz 2 scores.pdf",
    "Final marks.pdf", "Attendance week 5.pdf", "Student list.pdf", "Class list - section 3", "Roster.xlsx",
    "Vize Notları.pdf", "Lab Notları", "Final notlari.xlsx", "Not Listesi.pdf", "Vize Sonuçları.pdf",
    "Sınav sonuçları", "Quiz Puanları", "Harf Notu Listesi", "Yoklama 3. hafta", "Öğrenci Listesi.pdf",
    "ÖĞRENCİ LİSTESİ", "Grade distribution", "Score sheet",
    # (r5-chat review: glued to a number or an assessment, one word, all capitals; Turkish ones it missed)
    "Grades22.10.pdf", "Quiz1Scores.pdf", "Midterm1Grades", "midterm1grades.pdf", "Qz3Grades.pdf", "FINALGRADES.PDF",
    "Gradesheet.pdf", "Grading.pdf", "Participants.xlsx", "Marksheet.pdf", "Devamsızlık Listesi", "devamsizlik.xlsx",
    "Not Çizelgesi", "Not Dağılımı", "Vize Not Ortalaması", "Notlandırma", "Telafi notları", "Make-up Notları",
])
def test_a_name_that_says_grades_or_a_class_list_is_private(name):
    assert private_name(name)


@pytest.mark.parametrize("name", [
    "Week06_Student.pdf", "Ders Notları.pdf", "Hafta 5 Notları", "Notlar.pdf", "Lecture notes week 3",
    "Formula Sheet", "Z-score table.pdf", "t scores and confidence intervals", "Gradient descent.pdf",
    "Upgrade guide.pdf", "Remarks on Bayes.pdf", "Bookmarks.pdf", "Quiz 2 solutions.pdf", "Midterm 2025 questions.pdf",
    "Lab 3 handout.pdf", "",
    "Benchmarks.pdf", "Upgrading notes.pdf", "Participation rules.pdf", "Week05.pdf", "Hafta5Notlari.pdf",
])
def test_study_material_is_not(name):
    assert not private_name(name)


def test_title_or_file_name_either_counts():
    assert private_name("Week 6", "lab_grades.pdf") and private_name("Lab Grades", "x.pdf")


def _res(rid, title, ext="pdf"):
    return types.SimpleNamespace(id=rid, title=title, file_name=f"{title}.{ext}", kind="resource", ext=ext,
                                 url=f"https://l/{rid}", download_url=f"https://l/{rid}?dl")


def _unit(uid, pos, title, start, resources):
    s = dt.date.fromisoformat(start) if start else None
    return types.SimpleNamespace(id=uid, position=pos, title=title, start=s, end=s + dt.timedelta(days=6) if s else None,
                                 readings="", resources=resources)


@pytest.fixture
def env(tmp_path):
    appconfig.update({"ai_provider": "claude"})
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="t", code="EEE 999", name="Made-up Circuits")])
    units = [_unit("u1", 1, "Week 1", "2026-09-23", [_res("w1", "Week01_Student")]),
             _unit("u2", 2, "Week 2", "2026-09-30", [_res("w2", "Week02_Student"), _res("g2", "Lab Grades 01.10.26")]),
             _unit("u3", 3, "Week 3", "2026-10-07", [_res("w3", "Week03_Student"), _res("g3", "Vize Sonuçları"),
                                                    _res("n3", "Ders Notları")])]
    lib.merge_units("c", units, first_sync=True)
    texts = {"w1": ["resistors and ohms law"], "w2": ["kirchhoff laws"], "w3": ["thevenin equivalent"],
             "g3": ["Lab 1: 85, Lab 2: 90"], "n3": ["notes on norton equivalent"]}
    for rid, pages in texts.items():          # g2 (grades) and w2 are listed on IEULearn, not downloaded
        if rid == "w2":
            continue
        f = tmp_path / f"{rid}.pdf"
        f.write_bytes(b"%PDF-1.4")
        lib.set_material_file(rid, str(f), 8, "u")
        lib.set_material_text(rid, pages)
    ns = types.SimpleNamespace(lib=lib, emit=lambda e: None, output_root=tmp_path / "out", settings=Settings())
    ns.day = types.MethodType(Services.day, ns)
    svc = ChatService(ns)
    yield types.SimpleNamespace(lib=lib, svc=svc, settings=ns.settings)
    svc.shutdown()


def test_a_chat_never_chooses_them_and_never_asks_to_download_them(env):
    cat = chatslides.course_files(env.lib, "c", ["c|2026-10-07|lecture"])
    private = {f["id"] for f in cat["files"] if f["private"]}
    assert private == {"g2", "g3"}                       # listed (so they can be ticked by hand), marked
    for mode in ("lecture", "upto", "all"):
        assert not private & set(cat["modes"][mode]), mode
    assert "n3" in cat["modes"]["all"]                   # "Ders Notları": lecture notes, not grades
    # the whole course: only the study files go; the one not here is named, the grades sheet is not even counted
    col = chatslides.collect(env.lib, "c", [], {"mode": "all"}, can_images=False)
    assert {f["file"]["id"] for f in col["files"]} == {"w1", "w3", "n3"}
    assert col["missing"] == 1 and col["missing_names"] == ["Week02_Student.pdf"] and not col["students"]
    built = chatslides.assemble(col)
    assert built["summary"]["missing_names"] == ["Week02_Student.pdf"]
    out = ChatService._notices(0, [], built, {"mode": "all"}, 0, 0)
    miss = next(n for n in out if n["code"] == "files_missing")
    assert miss["ids"] == ["w2"] and miss["names"] == ["Week02_Student.pdf"] and miss["n"] == 1
    assert "(Week02_Student.pdf)" in notices.markdown(miss)


def test_one_picked_by_hand_goes_only_once_included(env):
    send = {"mode": "pick", "files": ["w1", "g3", "g2"]}
    col = chatslides.collect(env.lib, "c", [], send, can_images=False)
    assert {f["file"]["id"] for f in col["files"]} == {"w1"} and col["missing"] == 0     # g2 isn't downloaded for it
    assert {(x["id"], x.get("named")) for x in col["students"]} == {("g3", True), ("g2", True)}
    assert left_out(env.lib, "g3") and name_left_out(env.lib, {"id": "g3", "title": "Vize Sonuçları"})
    allow_students(env.lib, "g3")                        # Include anyway
    col = chatslides.collect(env.lib, "c", [], send, can_images=False)
    assert {f["file"]["id"] for f in col["files"]} == {"w1", "g3"} and [x["id"] for x in col["students"]] == ["g2"]
    assert not left_out(env.lib, "g3")


def test_the_chat_s_own_picks_and_change_list_leave_them_out(env):
    c = chatauto.Course(env.lib, env.settings, "c", [])
    assert set(c.files_of([2, 3])) == {"w2", "w3", "n3"}
    src = env.svc.sources({"course_id": "c", "question": "week 3"})
    flags = {f["id"]: (f["on"], f["private"]) for f in src["files"]}
    assert flags["g2"] == (False, True) and flags["g3"] == (False, True) and flags["w3"] == (True, False)


def test_make_marks_them_and_never_downloads_them(env):
    opts = studypack.options(env.lib, env.settings, "c")
    files = {f["id"]: f for w in opts["weeks"] for f in w["files"]}
    assert files["g2"]["students"] and files["g2"]["named"] and not files["g2"]["downloaded"]
    assert files["g3"]["students"] and files["g3"]["named"]
    assert not files["n3"]["students"] and not files["w3"]["named"]
    week2 = next(w for w in opts["weeks"] if w["no"] == 2)
    assert week2["missing"] == ["w2"]                    # the grades sheet isn't fetched for Make


def test_a_study_guide_s_material_leaves_them_out(env):
    scope = Scope(kind="pack", weeks=[2, 3])
    got = studypack.gather(env.lib, env.settings, "c", scope)
    ids = {f["id"] for f in got["files"]}
    assert "g3" not in ids and {"w3", "n3"} <= ids
    assert {m["id"] for m in got["materials_missing"]} == {"w2"}          # not the grades sheet: never fetched for it
    assert {m["id"] for m in got["materials_students"]} == {"g2", "g3"}


def test_the_exam_room_doesn_t_count_or_fetch_them():
    d = {"weeks": [{"no": 2, "days": [], "units": [{"materials": [
        {"id": "w2", "title": "Week02_Student", "file_name": "Week02_Student.pdf", "downloaded": False},
        {"id": "g2", "title": "Lab Grades 01.10.26", "file_name": "Lab Grades 01.10.26.pdf", "downloaded": False}]}]}],
         "general": [{"materials": [{"id": "a1", "title": "Quiz 1 Results", "file_name": "q1.pdf", "downloaded": False}]}]}
    out = examroom.material(d, {"weeks": [2], "files": ["a1"]})
    assert [f["id"] for f in out["files"]] == ["w2"] and out["missing"] == ["w2"]


# ------------------------------------------------------------------ r5-chat review
ANN_URL = "https://learn.ieu.edu.tr/student/announcements/77/file/0"
ANN_FILE = "ann-c-77-0"
OK_URL = "https://learn.ieu.edu.tr/student/announcements/78/file/0"
OK_FILE = "ann-c-78-0"


@pytest.fixture
def ann(tmp_path):
    """The course with Quiz 3's results attached to an announcement under a plain file name ("EEE999_Q3.pdf"), and
    Quiz 3's solutions attached to another (all made up)."""
    from studia.api import Api
    from studia.coursesite import Announcement, Resource, Unit

    appconfig.update({"ai_provider": "claude"})
    a = Api(Services())
    a._push = lambda e: None
    lib = a._s.lib
    lib.upsert_courses([Course(id="c", title="2026-1 EEE 999 P 1", code="EEE 999", name="Made-up Circuits", term="T")])
    start = dt.date(2026, 9, 14)
    lib.merge_units("c", [Unit(f"u{w}", w, f"Hafta {w}", start + dt.timedelta(weeks=w - 1),
                               start + dt.timedelta(weeks=w - 1, days=6), "",
                               [Resource(f"w{w}", f"Week{w:02d}", f"Week{w:02d}.pdf", "pdf", "pdf", "u", "d")])
                          for w in range(1, 13)], first_sync=True)
    lib.merge_announcements("c", [
        Announcement("q", "Quizzes", "Dr X", dt.datetime(2026, 9, 20, 9), "Quiz 1\nWeek 4\nQuiz 2\nWeek 7\nQuiz 3\nWeek 10"),
        Announcement("r", "Quiz 3 Sonuçları", "Dr X", dt.datetime(2026, 11, 20, 9),
                     f"Sonuçlar ekte.\nEEE999_Q3.pdf 80 KB ({ANN_URL})",
                     [Resource("", "EEE999_Q3", "EEE999_Q3.pdf", "announcement", "pdf", ANN_URL, ANN_URL)]),
        Announcement("s", "Quiz 3 solutions", "Dr X", dt.datetime(2026, 11, 21, 9),
                     f"Attached.\nQ3_sol.pdf 80 KB ({OK_URL})",
                     [Resource("", "Q3_sol", "Q3_sol.pdf", "announcement", "pdf", OK_URL, OK_URL)])], first_sync=True)
    yield a
    a._s.chat.shutdown()


def test_an_announcement_s_title_says_its_file_is_grades(ann):
    """(1) "Quiz 3 Sonuçları" with "EEE999_Q3.pdf": the file's own name says nothing, its announcement's title does.
    It is tied to no quiz ("For Quiz 3" never ticks it, the exam room never fetches it), Make marks it, and no
    chat picks it, counts it missing or offers to download it. The solutions beside it are still tied."""
    from studia import quizzes, views
    from studia.materials import private_file

    lib, s = ann._s.lib, ann._s.settings
    assert private_file(lib, lib.get_material(ANN_FILE)) and not private_file(lib, lib.get_material(OK_FILE))
    assert left_out(lib, ANN_FILE) and not left_out(lib, OK_FILE)
    d = views.course_detail(lib, s, "c")
    q3 = next(e for e in d["assessments"] if e["key"] == "quiz:3")
    assert q3["files"] == [OK_FILE]
    assert quizzes.tied_files(d, d["assessments"]).get(ANN_FILE) is None
    room = examroom.material(d, {**q3, "files": [ANN_FILE, OK_FILE]})
    assert ANN_FILE not in {f["id"] for f in room["files"]} and ANN_FILE not in room["missing"]
    gen = {f["id"]: f for f in studypack.general_files(lib, d)}
    assert gen[ANN_FILE]["named"] and gen[ANN_FILE]["students"] and not gen[OK_FILE]["named"]
    assert gen[ANN_FILE]["for"] == [] and gen[OK_FILE]["for"] == ["quiz:3"]
    cat = chatslides.course_files(lib, "c", [])
    assert ANN_FILE not in cat["modes"]["all"] and OK_FILE in cat["modes"]["all"]
    assert next(f for f in cat["files"] if f["id"] == ANN_FILE)["private"]
    col = chatslides.collect(lib, "c", [], {"mode": "all"}, can_images=False)
    assert "EEE999_Q3.pdf" not in col["missing_names"] and ANN_FILE not in {x["id"] for x in col["students"]}


def test_include_anyway_on_a_name_still_checks_what_the_file_holds(env, tmp_path):
    """(2) Include anyway after the warning about a file's name lets it in by its name only: once it is here and lists
    40 student numbers, the warning about what it holds still comes (its own Include anyway lets it in)."""
    from studia.materials import allow_named

    lib = env.lib
    assert name_left_out(lib, lib.get_material("g2"))
    allow_named(lib, "g2")
    assert not name_left_out(lib, lib.get_material("g2")) and not left_out(lib, "g2")     # (not here yet)
    f = tmp_path / "g2.pdf"
    f.write_bytes(b"%PDF-1.4")
    lib.set_material_file("g2", str(f), 8, "u")
    lib.set_material_text("g2", ["\n".join(f"{20220900000 + 41 * n} {50 + n}" for n in range(40))])
    assert left_out(lib, "g2")
    col = chatslides.collect(lib, "c", [], {"mode": "pick", "files": ["g2"]}, can_images=False)
    assert [(x["id"], x.get("named")) for x in col["students"]] == [("g2", None)]       # the content warning now
    allow_students(lib, "g2")
    assert not left_out(lib, "g2")
    # ... and an Include anyway is for the chats it is picked in by hand: never the "all" of a whole-course chat
    cat = chatslides.course_files(lib, "c", [])
    assert "g2" not in cat["modes"]["all"] and next(f for f in cat["files"] if f["id"] == "g2")["private"]


def test_a_file_included_by_its_name_and_not_here_is_offered_for_download(env):
    """A grades-named file picked by hand and included after the name warning: counted missing, named and in the
    notice's Download (it goes through the check of what it holds once here); before that, neither."""
    from studia.materials import allow_named

    send = {"mode": "pick", "files": ["w1", "g2"]}
    built = chatslides.assemble(chatslides.collect(env.lib, "c", [], send, can_images=False))
    assert built["summary"]["missing"] == 0 and built["summary"]["missing_ids"] == []
    allow_named(env.lib, "g2")
    built = chatslides.assemble(chatslides.collect(env.lib, "c", [], send, can_images=False))
    out = ChatService._notices(0, [], built, send, 0, 0)
    miss = next(n for n in out if n["code"] == "files_missing")
    assert miss["ids"] == ["g2"] and miss["names"] == ["Lab Grades 01.10.26.pdf"]