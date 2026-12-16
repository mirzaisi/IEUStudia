"""What was taught (4.3, taught.py): each lecture's screens matched to the pages of the course's files without AI,
kept as runs of screens on nearby pages; made in the background (below normal priority, never while a lecture is
transcribed, again when the files or the screens change); shown on the lecture page ("Taught from Week02 pp.1–4"),
in the Exam room (how far class got before it, the files of its weeks not seen in the recorded part, the class days
recorded only in part, the scope said in class) and in Export for AI chat. Every course, page and phrase here is made
up."""

import datetime as dt
import sys
import threading
import types

import pytest

from studia import alerts, store, taught
from studia.config import Settings
from studia.domain import Course, Recording, Segment, Transcript
from studia.library import Library
from studia.slides import Slide

# three weeks of made-up lecture notes, each page with words of its own
PAGES = {
    "w1": ["Vectors have magnitude and direction; components along perpendicular axes",
           "The dot product gives projections, angles between vectors and orthogonality tests",
           "Cross product: area of the parallelogram, right hand rule, torque about an axis",
           "Unit vectors normalise a direction; scaling keeps orientation unchanged"],
    "w2": ["Kinematics: displacement, velocity and acceleration as derivatives of position",
           "Projectile motion splits horizontal uniform motion from vertical free fall",
           "Relative velocity between reference frames moving at constant speed",
           "Circular motion: centripetal acceleration points toward the centre of curvature",
           "Graphs of velocity against time: slopes and enclosed areas explained"],
    "w3": ["Newton laws: inertia, force equals mass times acceleration, action reaction pairs",
           "Free body diagrams isolate one object and every external force acting on it",
           "Friction opposes sliding; static and kinetic coefficients bound the tangential force"],
}
TITLES = {"w1": "Week01_Notes", "w2": "Week02_Notes", "w3": "Week03_Notes"}


def _res(rid, title):
    return types.SimpleNamespace(id=rid, title=title, file_name=f"{title}.pdf", kind="resource", ext="pdf",
                                 url=f"https://l/{rid}", download_url=f"https://l/{rid}?dl")


def _unit(uid, pos, title, start, resources):
    s = dt.date.fromisoformat(start)
    return types.SimpleNamespace(id=uid, position=pos, title=title, start=s, end=s + dt.timedelta(days=6), readings="",
                                 resources=resources)


@pytest.fixture
def lib(tmp_path):
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="t", code="PHYS 101", name="Mechanics")])
    starts = {"w1": "2026-09-21", "w2": "2026-09-28", "w3": "2026-10-05"}
    lib.merge_units("c", [_unit(f"u{i}", i, f"Topic {i}", starts[rid], [_res(rid, TITLES[rid])])
                          for i, rid in enumerate(PAGES, 1)], first_sync=True)
    for rid, pages in PAGES.items():
        f = tmp_path / f"{rid}.pdf"
        f.write_bytes(b"%PDF-1.4")
        lib.set_material_file(rid, str(f), 8, "u")
        lib.set_material_text(rid, pages)
    return lib


def _lecture(lib, did, start, minutes, screens, kind_name="Lecture"):
    """A transcribed recording with its screens: [(title, text, shown at, until)] numbered 1, 2, …"""
    rec = Recording(delivery_id=did, course_id="c", folder_id="f", folder_path="", name=f"{kind_name} {did}",
                    start=start, duration_s=minutes * 60, viewer_url=f"https://v/{did}")
    lib.merge_recordings("c", [rec], first_sync=True)
    t = Transcript(delivery_id=did, segments=[Segment(0, 5, "Let us begin.", "en", 0.9)], duration_s=minutes * 60,
                   speech_s=5, language_seconds={"en": 5}, model="m", device="cpu", engine_version="t",
                   created_at=start.isoformat())
    lib.save_transcript(t, store.save_transcript(t))
    lib.set_status(did, "done")
    store.save_slides(did, [Slide(i, a, b, f"slides/{did}-{i}.jpg") for i, (_, _, a, b) in enumerate(screens, 1)])
    store.save_screens(did, {"v": 1, "made": f"{start:%Y-%m-%dT%H:%M:%S}", "times": "exact", "powerpoint": True,
                             "screens": {str(i): {"title": title, "text": text, "from": "powerpoint"}
                                         for i, (title, text, _, _) in enumerate(screens, 1)}})
    return rec


def _shown(rid, *pages, start=0.0, each=300.0):
    return [("", PAGES[rid][p - 1], start + k * each, start + (k + 1) * each) for k, p in enumerate(pages)]


# ----------------------------------------------------------------------------- the matching
def test_screens_land_on_their_pages_in_runs_and_a_lone_stray_is_dropped(lib):
    stray = [("Exam rules", "Bring a calculator and your student card; phones stay in bags", 1500.0, 1600.0),
             ("", "Cross product: area of the parallelogram and the right hand rule", 1600.0, 1700.0),   # (0.84)
             ("", PAGES["w3"][1], 1700.0, 1800.0)]                                                      # (1.0)
    _lecture(lib, "r1", dt.datetime(2026, 9, 30, 9, 0), 100, _shown("w2", 1, 2, 3, 2, 4) + stray)
    doc = taught.map_recording(lib, "r1", "c")
    assert doc["read"] == 8 and doc["matched"] == 7           # the exam-rules slide lands nowhere
    runs = [(r["file"], r["first"], r["last"]) for r in doc["runs"]]
    assert runs[0] == ("w2", 1, 4)                             # (going back a page stays in the run)
    assert [p for _, p in doc["runs"][0]["shown"]] == [1, 2, 3, 2, 4]
    assert doc["runs"][0]["t0"] == 0.0 and doc["runs"][0]["t1"] == 1500.0
    # one screen alone on another file's page: kept only with that page's own words (PowerPoint's, a clean read)
    assert runs[1:] == [("w3", 2, 2)]


def test_runs_follow_the_lecturer_forward_and_back_but_not_far():
    shows = [(i, i * 60.0, (i + 1) * 60.0) for i in range(1, 8)]
    hits = {1: ("a", 2, 0.7), 2: ("a", 3, 0.6), 3: ("b", 5, 0.5), 4: ("a", 12, 0.6), 5: ("a", 13, 0.6),
            6: ("a", 40, 0.95), 7: ("a", 41, 0.5)}
    runs = taught.make_runs(shows, hits)
    # pages 2-3, then a stray of file b (dropped), then 12-13 (forward within JUMP): one run; page 40 starts again
    assert [(r["file"], r["first"], r["last"]) for r in runs] == [("a", 2, 13), ("a", 40, 41)]
    assert "top" not in runs[0]


def test_a_page_found_in_two_files_is_no_match(lib):
    lib.set_material_text("w3", PAGES["w3"] + [PAGES["w1"][1]])     # the same page in week 3's notes
    pages = taught.course_pages(lib, "c")
    assert taught.best_page(pages, taught.grams(PAGES["w1"][1])) is None
    hit = taught.best_page(pages, taught.grams(PAGES["w1"][2]))
    assert hit[:2] == ("w1", 3) and hit[2] > 0.9


def test_a_class_list_is_never_a_page(lib, tmp_path):
    lib.merge_units("c", [_unit("u9", 9, "Results", "2026-10-12", [_res("g1", "Lab marks")])], first_sync=False)
    f = tmp_path / "g1.pdf"
    f.write_bytes(b"%PDF-1.4")
    lib.set_material_file("g1", str(f), 8, "u")
    lib.set_material_text("g1", [" ".join(f"2026{n:05d} vectors magnitude direction" for n in range(25))])
    pages = taught.course_pages(lib, "c")
    assert not any(k[0] == "g1" for k in pages.keys)


def test_turkish_letters_fold_so_a_turkish_slide_finds_its_page():
    assert taught.fold("OLASILIK Dağılımı İŞLEMLER") == "olasilik dagilimi islemler"
    assert taught.grams("Işık") == taught.grams("isik")


# ----------------------------------------------------------------------------- in the background
def test_the_background_worker_maps_once_and_again_when_files_or_screens_change(lib, monkeypatch):
    _lecture(lib, "r1", dt.datetime(2026, 9, 23, 9, 0), 100, _shown("w1", 1, 2, 3))
    _lecture(lib, "r2", dt.datetime(2026, 9, 30, 9, 0), 100, _shown("w2", 2, 3, 4))
    svc = types.SimpleNamespace(lib=lib, jobs=types.SimpleNamespace(busy=lambda: False))
    w = taught.TaughtWorker(svc)
    assert w.todo() == [("r2", "c"), ("r1", "c")]                   # newest first
    for did, cid in w.todo():
        w.make(did, cid)
    assert taught.load("r1")["runs"][0]["file"] == "w1" and w.todo() == []
    # a lecture's screens read again: its map next (poked first, then found by the look-round too)
    store.save_screens("r1", {**store.load_screens("r1"), "made": "2026-12-01T10:00:00"})
    w.poke("r1")
    assert w.todo() == [("r1", "c")]
    w.make("r1", "c")
    # a course file downloaded again (its text read again): every lecture of the course again
    lib.set_material_text("w3", PAGES["w3"] + ["Work and energy: kinetic energy theorem and power delivered"])
    assert sorted(w.todo()) == [("r1", "c"), ("r2", "c")]


def test_the_worker_waits_while_a_lecture_is_transcribed_and_runs_below_normal(lib, monkeypatch):
    _lecture(lib, "r1", dt.datetime(2026, 9, 23, 9, 0), 100, _shown("w1", 1, 2, 3))
    busy = {"now": True}
    svc = types.SimpleNamespace(lib=lib, jobs=types.SimpleNamespace(busy=lambda: busy["now"]))
    w = taught.TaughtWorker(svc)
    calm, waited = [], []
    from studia import osutil

    monkeypatch.setattr(osutil.impl(), "calm_thread", lambda: calm.append(1) or True)

    def wait(s):
        waited.append(s)
        if len(waited) == 3:
            busy["now"] = False                                      # the queue empties
        if taught.load("r1") is not None:
            w._stop.set()
        return w._stop.is_set()
    monkeypatch.setattr(w._stop, "wait", wait)
    w._run(0.0)
    assert calm == [1]                                               # below normal priority, first thing
    assert waited == [0.0, w.BUSY_S, w.BUSY_S, w.PACE_S]             # nothing done while busy
    assert taught.load("r1") is not None


def test_a_lecture_that_cannot_be_mapped_waits_for_a_change(lib, monkeypatch):
    _lecture(lib, "r1", dt.datetime(2026, 9, 23, 9, 0), 100, _shown("w1", 1, 2, 3))
    _lecture(lib, "r2", dt.datetime(2026, 9, 30, 9, 0), 100, _shown("w2", 2, 3, 4))
    good = store.load_screens("r1")
    store.screens_path("r1").write_text('{"v": 1, "screens": {"1": {"title": "x"', encoding="utf-8")   # cut short
    real_save = taught.save

    def boom(did, doc):
        if did == "r2":
            raise OSError("disk full")
        real_save(did, doc)
    monkeypatch.setattr(taught, "save", boom)
    svc = types.SimpleNamespace(lib=lib, jobs=types.SimpleNamespace(busy=lambda: False))
    w = taught.TaughtWorker(svc)
    made, waited, again = [], [], []
    real_make = w.make
    monkeypatch.setattr(w, "make", lambda did, cid: made.append(did) or real_make(did, cid))

    def wait(s):
        waited.append(s)
        if len(waited) > 20:                                         # (it would go round for good)
            w._stop.set()
        return w._stop.is_set()

    def cv_wait(s):
        again.append(s)
        w._stop.set()
    monkeypatch.setattr(w._stop, "wait", wait)
    monkeypatch.setattr(w._cv, "wait", cv_wait)
    w._run(0.0)
    # each tried once, then the look-round finds nothing to do and waits AGAIN_S, not PACE_S on and on
    assert made == ["r2", "r1"] and waited == [0.0, w.PACE_S, w.PACE_S] and again == [w.AGAIN_S]
    assert w.todo() == [] and taught.load("r1") is None and taught.load("r2") is None
    # poked, or its screens read again: tried again
    w.poke("r2")
    assert w.todo() == [("r2", "c")]
    store.save_screens("r1", {**good, "made": "2026-12-01T10:00:00"})
    assert w.todo() == [("r1", "c")]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows thread priorities")
def test_the_worker_thread_really_runs_below_normal(lib):
    # (the real call, in a real thread: a bare windll call passes GetCurrentThread's handle cut to 32 bits and fails)
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentThread.restype = wintypes.HANDLE
    k32.GetThreadPriority.argtypes = [wintypes.HANDLE]
    w = taught.TaughtWorker(types.SimpleNamespace(lib=lib, jobs=None))
    seen = {}

    def wait(s):                                                     # (its first wait, in its own thread)
        seen["priority"] = k32.GetThreadPriority(k32.GetCurrentThread())
        w._stop.set()
        return True
    w._stop.wait = wait
    t = threading.Thread(target=w._run, args=(0.0,))
    t.start()
    t.join(10)
    assert seen["priority"] == -1                                    # THREAD_PRIORITY_BELOW_NORMAL


# ----------------------------------------------------------------------------- the lecture page
def test_the_lecture_page_says_which_file_and_pages_it_taught_from(lib):
    from studia.views import day_detail

    rec = _lecture(lib, "r1", dt.datetime(2026, 9, 30, 9, 0), 100, _shown("w2", 1, 2, 3, 4, start=120.0))
    taught.save("r1", taught.map_recording(lib, "r1", "c"))
    d = day_detail(lib, Settings(), rec.day_key, {})
    assert [(x["id"], x["name"], x["first"], x["last"], x["part"]) for x in d["taught"]] == [("w2", "Week02_Notes", 1, 4, 1)]
    assert d["taught"][0]["spans"][0]["from"] == "02:00" and d["taught"][0]["spans"][0]["to"] == "22:00"
    assert taught.screen_pages("r1") == {1: ("w2", 1), 2: ("w2", 2), 3: ("w2", 3), 4: ("w2", 4)}
    # no map yet (a lecture read before 4.3, not reached by the background yet): no chips
    rec2 = _lecture(lib, "r2", dt.datetime(2026, 10, 7, 9, 0), 100, _shown("w3", 1, 2))
    assert day_detail(lib, Settings(), rec2.day_key, {})["taught"] == []


# ----------------------------------------------------------------------------- the Exam room
def _course(lib, now):
    from studia.views import course_detail

    return course_detail(lib, Settings(), "c", [], now)


MIDTERM = {"key": "midterm:1", "kind": "midterm", "no": 1, "name": "Midterm", "week": 4, "weeks": [1, 2, 3],
           "weeks_from": "guessed", "guessed": [1, 2, 3], "covers": [], "sources": [], "files": [], "ahead": False}


def _three_lectures(lib):
    for did, day, rid, pages, minutes in (("r1", 23, "w1", (1, 2, 3, 4), 110), ("r2", 30, "w2", (1, 2, 3), 105),
                                          ("r3", 2, "w2", (3, 4), 40)):
        month = 9 if day > 20 else 10
        _lecture(lib, did, dt.datetime(2026, month, day, 9, 0), minutes, _shown(rid, *pages))
        taught.save(did, taught.map_recording(lib, did, "c"))


def test_the_exam_room_says_how_far_class_got_and_what_it_did_not_show(lib):
    _three_lectures(lib)
    now = dt.datetime(2026, 10, 20, 12, 0)
    d = _course(lib, now)
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert part["reached"] == {"id": "w2", "name": "Week02_Notes", "page": 4, "pages": 5, "week": 2,
                               "date": "2026-10-02", "day_key": "c|2026-10-02|lecture"}
    assert part["last"] == {"date": "2026-10-02", "day_key": "c|2026-10-02|lecture", "mapped": True}
    assert part["not_shown"] == [{"id": "w3", "name": "Week03_Notes", "week": 3}]    # (never "not examinable")
    # 40 minutes on a course whose class days are usually 105-110: recorded only in part
    assert part["short"] == [{"date": "2026-10-02", "day_key": "c|2026-10-02|lecture", "minutes": 40, "usual": 105}]
    # ... and that was the last class: the rest of it may have started week 3's file, so no "Use weeks 1–2"
    assert part["suggest"] is None


def test_a_grades_sheet_of_a_later_week_is_no_file_not_taught_yet(lib):
    """(r5-chat review) A week-tagged "Lab Grades" was listed as a file class hadn't reached: told by its name now,
    as a class list is by what it holds. (A made-up name.)"""
    _three_lectures(lib)
    now = dt.datetime(2026, 10, 20, 12, 0)
    d = _course(lib, now)
    week3 = next(w for w in d["weeks"] if w["no"] == 3)
    week3["units"][0]["materials"].append({"id": "g3", "title": "Lab Grades 07.10.26", "file_name": "LabGrades.pdf",
                                           "pages": 1, "text": "done", "gone": False})
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert part["not_shown"] == [{"id": "w3", "name": "Week03_Notes", "week": 3}]


def test_use_weeks_is_offered_for_a_midterm_whose_last_class_was_recorded_whole(lib):
    _three_lectures(lib)
    _lecture(lib, "r4", dt.datetime(2026, 10, 7, 9, 0), 110, _shown("w2", 4, 5))   # (week 3: still on week 2's file)
    taught.save("r4", taught.map_recording(lib, "r4", "c"))
    now = dt.datetime(2026, 10, 20, 12, 0)
    d = _course(lib, now)
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert part["last"]["date"] == "2026-10-07" and part["reached"]["page"] == 5 and part["suggest"] == [1, 2]
    # announced weeks are the lecturer's: no button; a quiz is held in a class: no button either
    assert taught.exam_part(lib, Settings(), d, {**MIDTERM, "weeks_from": "announced"}, {"date": "2026-10-14"},
                            now.date())["suggest"] is None
    quiz = {**MIDTERM, "key": "quiz:1", "kind": "quiz", "name": "Quiz 1"}
    assert taught.exam_part(lib, Settings(), d, quiz, {"date": "2026-10-14"}, now.date())["suggest"] is None


def test_a_course_with_long_and_short_class_days_is_judged_by_each_weekday(lib):
    # Mondays 110 minutes, Thursdays 50 (the third Thursday a holiday), all recorded whole
    for did, day, minutes, rid in (("m1", "2026-09-21", 110, "w1"), ("t1", "2026-09-24", 50, "w1"),
                                   ("m2", "2026-09-28", 110, "w2"), ("t2", "2026-10-01", 50, "w2"),
                                   ("m3", "2026-10-05", 110, "w3")):
        _lecture(lib, did, dt.datetime.fromisoformat(day + "T09:00"), minutes, _shown(rid, 1, 2))
        taught.save(did, taught.map_recording(lib, did, "c"))
    now = dt.datetime(2026, 10, 11, 12, 0)
    d = _course(lib, now)
    assert taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-12"}, now.date())["short"] == []
    # a weekday seen once (a make-up Saturday) goes by the course's usual day (the median of all: 80 here)
    _lecture(lib, "s1", dt.datetime(2026, 10, 10, 9, 0), 20, _shown("w3", 1, 2))
    part = taught.exam_part(lib, Settings(), _course(lib, now), MIDTERM, {"date": "2026-10-12"}, now.date())
    assert [(x["date"], x["minutes"], x["usual"]) for x in part["short"]] == [("2026-10-10", 20, 80)]
    # a Thursday cut short is still named, against the usual Thursday
    _lecture(lib, "t3", dt.datetime(2026, 10, 8, 9, 0), 20, _shown("w3", 2, 3))
    part = taught.exam_part(lib, Settings(), _course(lib, now), MIDTERM, {"date": "2026-10-12"}, now.date())
    assert ("2026-10-08", 20, 50) in [(x["date"], x["minutes"], x["usual"]) for x in part["short"]]


def test_a_class_being_recorded_now_is_one_still_to_come(lib):
    from studia.domain import Recording

    for did, day, rid in (("r1", "2026-09-24", "w1"), ("r2", "2026-10-01", "w2")):
        _lecture(lib, did, dt.datetime.fromisoformat(day + "T09:00"), 110, _shown(rid, 1, 2, 3))
        taught.save(did, taught.map_recording(lib, did, "c"))
    now = dt.datetime(2026, 10, 8, 9, 40)                          # during class, the day before the midterm
    for did, minutes in (("live0", 0), ("live30", 30)):              # (Panopto's length grows while it records)
        rec = Recording(delivery_id=did, course_id="c", folder_id="f", folder_path="", name="Lecture live",
                        start=dt.datetime(2026, 10, 8, 9, 0), duration_s=minutes * 60, viewer_url="https://v/l", live=True)
        lib.merge_recordings("c", [rec], first_sync=True)
        part = taught.exam_part(lib, Settings(), _course(lib, now), MIDTERM, {"date": "2026-10-09"}, now.date())
        assert part["short"] == [] and part["unmapped"] == []        # not "recorded only in part (0 of 110 min)"
        assert part["left"] == 1 and part["suggest"] is None           # "so far …, with 1 more class before it"
        assert part["reached"]["date"] == "2026-10-01"
        lib.set_hidden(did, True)


def test_one_stray_screen_of_a_later_week_does_not_move_how_far_class_got(lib):
    # week 2's class shows one slide of week 3's file (its own words: kept as a one-screen run)
    _lecture(lib, "r1", dt.datetime(2026, 9, 23, 9, 0), 110, _shown("w1", 1, 2, 3, 4))
    _lecture(lib, "r2", dt.datetime(2026, 9, 30, 9, 0), 110,
             _shown("w2", 1, 2, 3) + [("", PAGES["w3"][2], 900.0, 1000.0)])
    for did in ("r1", "r2"):
        taught.save(did, taught.map_recording(lib, did, "c"))
    assert [(r["file"], r["first"], len(r["shown"])) for r in taught.load("r2")["runs"]] == [("w2", 1, 3), ("w3", 3, 1)]
    now = dt.datetime(2026, 10, 20, 12, 0)
    d = _course(lib, now)
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert (part["reached"]["id"], part["reached"]["page"], part["reached"]["week"]) == ("w2", 3, 2)
    assert part["not_shown"] == [{"id": "w3", "name": "Week03_Notes", "week": 3}]
    assert part["suggest"] == [1, 2]
    # the lecture page and the export still name its page
    assert taught.screen_pages("r2")[4] == ("w3", 3)
    # "only today's topics" said that day: its week, not the stray slide's too
    d["alerts"] = {**d["alerts"], "scopes": [{"rel": "only", "week": 0, "from_start": False, "kind": "midterm",
                                              "text": "The midterm is on today's topics.", "hl": [18, 32],
                                              "day_key": "c|2026-09-30|lecture", "part": 1, "t": 600.0, "ts": "10:00",
                                              "date": "2026-09-30T09:10"}]}
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert part["spoken"][0]["weeks"] == [2]


def test_before_the_exam_it_counts_from_the_classes_so_far(lib):
    _three_lectures(lib)
    now = dt.datetime(2026, 9, 30, 18, 0)                          # the evening of the second class
    d = _course(lib, now)
    for w in d["weeks"]:                                           # (Wednesdays and Fridays, by the usual schedule)
        w["classes"] = [{"date": x, "end": "11:00"} for x in ("2026-10-02", "2026-10-07", "2026-10-09")
                        if w["start"] <= x <= w["end"]]
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert part["reached"]["page"] == 3 and part["reached"]["date"] == "2026-09-30"
    assert part["left"] == 3 and part["suggest"] is None            # class isn't over before it: no button yet


def test_the_scope_said_in_class_gives_its_weeks_with_the_page_reached(lib):
    _three_lectures(lib)
    now = dt.datetime(2026, 10, 20, 12, 0)
    d = _course(lib, now)
    said = {"rel": "upto", "week": 0, "from_start": True, "kind": "midterm", "text": "Study everything up to today.",
            "hl": [17, 28], "day_key": "c|2026-09-30|lecture", "part": 1, "t": 600.0, "ts": "10:00",
            "date": "2026-09-30T09:10"}
    d["alerts"] = {**d["alerts"], "scopes": [said]}
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    s = part["spoken"][0]
    assert s["weeks"] == [1, 2] and s["reached"]["page"] == 3 and s["use"] is True
    # "up to and including week 3", said twice that day: one line, the one that names the week
    d["alerts"]["scopes"] = [said, {**said, "rel": "week", "week": 3, "text": "From week one up to week 3."}]
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert [(x["rel"], x["weeks"], x["use"]) for x in part["spoken"]] == [("upto", [1, 2], True), ("week", [1, 2, 3], False)]
    # said about a quiz, or after the exam: not this midterm's
    d["alerts"]["scopes"] = [{**said, "kind": "quiz"}, {**said, "date": "2026-10-16T09:00"}]
    assert taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())["spoken"] == []
    # only today's topics: that day's file's week
    d["alerts"]["scopes"] = [{**said, "rel": "only", "kind": "midterm", "from_start": False}]
    assert taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())["spoken"][0]["weeks"] == [2]


def test_export_marks_each_screen_with_its_page_and_the_kit_says_taught_up_to(lib):
    _three_lectures(lib)
    now = dt.datetime(2026, 10, 20, 12, 0)
    d = _course(lib, now)
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    lines = taught.kit_lines(part, {"w2": "F2"})
    assert lines[0].startswith("- Taught up to: F2 (Week02_Notes) p.4, as far as the recorded lectures show "
                               "(class reached it on Fri 2 Oct).")
    assert "may still have been taught" in lines[0]
    assert lines[1] == "- Not seen in the recorded lectures yet: Week03_Notes."
    assert taught.kit_lines(None, {}) == []


def test_the_kit_names_the_weeks_said_in_class_as_they_are_in_english():
    from studia import i18n

    # "only today's topics" gives the weeks of that day's files, which can skip one (week 8: the midterm week)
    part = {"reached": None, "spoken": [{"date": "2026-11-18T09:40", "text": "The next quiz will be on today's topics.",
                                         "weeks": [7, 9]}]}
    want = ["- Said in class on Wed 18 Nov: \"The next quiz will be on today's topics.\" (that is weeks 7 and 9)."]
    assert taught.kit_lines(part, {}) == want
    i18n.set_language("tr")
    try:
        assert taught.kit_lines(part, {}) == want                     # (the zip's files are English)
    finally:
        i18n.set_language("en")
    assert [taught._en_weeks(w) for w in ([4], [1, 2, 3, 4, 5, 6], [7, 9], [1, 2, 3, 5], [1, 3, 5, 6])] == [
        "week 4", "weeks 1 to 6", "weeks 7 and 9", "weeks 1 to 3 and 5", "weeks 1, 3 and 5 to 6"]


def test_transcript_by_screen_names_the_page_each_screen_shows(lib):
    from studia.course_export import Day, by_screen

    rec = _lecture(lib, "r1", dt.datetime(2026, 9, 30, 9, 0), 30, _shown("w2", 1, 2, each=600.0))
    t = Transcript(delivery_id="r1", segments=[Segment(10, 20, "Displacement first.", "en", 0.9),
                                               Segment(700, 710, "Now projectiles.", "en", 0.9)],
                   duration_s=1800, speech_s=20, language_seconds={"en": 20}, model="m", device="cpu",
                   engine_version="t", created_at="2026-09-30T10:00:00")
    shots = {"r1": [Slide(1, 0.0, 600.0, "s/1.jpg", "s1"), Slide(2, 600.0, 1200.0, "s/2.jpg", "s2")]}
    day = Day(key=rec.day_key, date=rec.start.date(), kind="lecture", recs=[rec], done=["r1"], todo=[], parts=1,
              duration_s=1800)
    course = Course(id="c", title="t", code="PHYS 101", name="Mechanics")
    md = by_screen(course, day, {"r1": t}, shots, {"s1": "a.jpg", "s2": "b.jpg"}, {("r1", 1): "F2 p.1"})
    assert "## Part 1, screen 1 (00:00 to 10:00) (≈ F2 p.1)" in md
    assert "## Part 1, screen 2 (10:00 to 20:00)\n" in md


# ----------------------------------------------------------------------------- the scope said in class
SCOPES = [
    # English
    ("The midterm covers everything from week one up to and including week 6.", "week", 6, True),
    ("So the exam is from week one up to and included, week 5.", "week", 5, True),
    ("Please study until the end of week seven for the midterm.", "week", 7, False),
    ("For the quiz, study everything up to today.", "upto", 0, False),
    ("The final exam includes this lecture too.", "upto", 0, False),
    ("Today's topics are also included in the midterm.", "upto", 0, False),
    ("Everything we have covered so far will be on the exam.", "upto", 0, False),
    ("Study from the beginning up to now, there will be twenty questions.", "upto", 0, True),
    ("The quiz next week will be on today's topics.", "only", 0, False),
    # Turkish
    ("Ara sınav bugüne kadar işlediğimiz konuları kapsıyor.", "upto", 0, False),
    ("Sınavda bu derse kadar olan her şey var.", "upto", 0, False),
    ("Quizde bugünkü konular da dahil.", "upto", 0, False),
    ("Şu ana kadar gördüğümüz her şeyden sınavda sorumlusunuz.", "upto", 0, False),
    ("Kısa sınav bugünkü konulardan olacak.", "only", 0, False),
    ("Final 7. haftaya kadar olan konuları kapsar.", "week", 7, False),
    ("Ara sınav ilk haftadan 6. haftanın sonuna kadar.", "week", 6, True),
    ("Sınav baştan bugüne kadar olan konulardan.", "upto", 0, True),
    # the midterm called "vize", "-ten/-tan", ordinals, "ilk 6 hafta"
    ("Vize bugüne kadar olan konulardan olacak.", "upto", 0, False),
    ("Vizede bugüne kadar işlediğimiz her şey var.", "upto", 0, False),
    ("Quiz bugünkü dersten olacak.", "only", 0, False),
    ("Kısa sınav bugün anlattığım konulardan.", "only", 0, False),
    ("Vize 6. hafta dahil.", "week", 6, False),
    ("Vize altıncı haftaya kadar.", "week", 6, False),
    ("Vizeye ilk 6 haftanın konuları dahil.", "week", 6, True),
    ("Sınav bu haftanın sonuna kadar olan konulardan.", "upto", 0, False),
    # "the first six weeks", "weeks 1 to 6"; a negation after the cue in English is no negation of it
    ("The midterm covers the first six weeks.", "week", 6, True),
    ("The midterm will cover weeks 1 to 6.", "week", 6, True),
    ("For the midterm, from week one to week six.", "week", 6, True),
    ("The quiz covers weeks 3 to 5.", "week", 5, False),
    ("We will cover up to week 6 in the midterm, maybe not all of week 6.", "week", 6, False),
    ("You are responsible for everything up to today in the midterm.", "upto", 0, False),
    # "from the beginning" in the sentence before, about something else: not from week 1
    ("Let me solve this again from the beginning. For the quiz, study everything up to today.", "upto", 0, False),
    # a last week said goes before "the first N weeks" said earlier; a range or the first weeks with a scope word
    ("The first two weeks were review, the quiz covers up to week 5.", "week", 5, False),
    ("For the midterm, the first two weeks are less important, but study up to week 6.", "week", 6, False),
    ("The first two weeks are not on the midterm, it covers weeks 3 to 6.", "week", 6, False),
    ("The midterm will be on weeks 1 to 6.", "week", 6, True),
    ("For the quiz, study weeks 3 to 5.", "week", 5, False),
    ("You are responsible for the first five weeks in the midterm.", "week", 5, True),
    ("Your midterm covers weeks one through six.", "week", 6, True),
    ("Ara sınav ilk altı haftayı kapsıyor.", "week", 6, True),
    ("Vizede ilk 6 hafta var.", "week", 6, True),
    ("Vize 6 haftaya kadar olan konulardan.", "week", 6, False),
    # a negation in another clause of the sentence is no negation of the scope
    ("Don't forget, the midterm will cover everything up to today.", "upto", 0, False),
    ("You don't have to memorize the formulas, the midterm covers everything up to this week.", "upto", 0, False),
    ("There is no class on Thursday, so the quiz will cover everything up to this week.", "upto", 0, False),
    ("The midterm is not cumulative, it covers up to week 6.", "week", 6, False),
    ("The exam won't be easy, it includes everything up to this week.", "upto", 0, False),
    ("The quiz covers up to week 4 and I will not give a formula sheet.", "week", 4, False),
    ("Bu haftaya kadar olan konular sınava dahil, başka konu yok.", "upto", 0, False),
    ("Final sınavında bugüne kadar işlediğimiz tüm konular var, sadece son bölüm yok.", "upto", 0, False),
    ("Bugüne kadar olan konular sınava dahil, hesap makinesi yok.", "upto", 0, False),
    # what is in it said as places, parts, "what I told you", or only the exam named next to it
    ("Sınav bugüne kadar işlediğimiz yerlerden olacak.", "upto", 0, False),
    ("Quiz bugüne kadar anlattıklarımdan olacak.", "upto", 0, False),
    ("Sınav bu haftaya kadar olan kısımdan.", "upto", 0, False),
    ("Ara sınavda bu derse kadar gördüğümüz bölümler var.", "upto", 0, False),
    ("Final sınavı şu ana kadar olan yerlerden olacak.", "upto", 0, False),
    ("Vize bugüne kadar olan bölümlerden olacak.", "upto", 0, False),
    ("Midterm sınavı bugüne kadar.", "upto", 0, False),
    ("The midterm questions will be up to today.", "upto", 0, False),
    ("We will have the midterm next week, up to today's lecture.", "upto", 0, False),
    ("The quiz, up to this lecture.", "upto", 0, False),
    ("The final includes everything up to today.", "upto", 0, False),
]


@pytest.mark.parametrize("text,rel,week,from_start", SCOPES)
def test_a_scope_said_in_class_is_heard_in_english_and_turkish(text, rel, week, from_start):
    cue = alerts.scope_cue(text)
    assert cue is not None, text
    assert (cue["rel"], cue["week"], cue["from_start"]) == (rel, week, from_start)
    a, b = cue["span"]
    assert 0 <= a < b <= len(text)                                   # (its place in the text as said, to highlight)


@pytest.mark.parametrize("text", [
    "We have been doing circuits up to now. Next we start with electronics.",
    "Any questions up to now? The quiz is next week.",
    "Bugüne kadar anlaşıldı mı? Sınav haftaya.",
    "Bugüne kadar çok konu işledik.",
    "Today's lecture is about friction.",
    "Read week 6 before the lab.",
    # progress told in the past, with the exam named only after it
    "Up to now we have covered first order circuits. The quiz is next week.",
    "Until now we have studied Fourier series. This will be important in the final.",
    "Up to now we studied resistors only.",
    "Bugüne kadar gördüğümüz örnekler kolaydı, vizede daha zor sorular çıkacak.",
    "Bugüne kadar çalıştığımız örnekler çok basitti. Vizede daha zor sorular olacak.",
    # said with a negation
    "The quiz will not include today's topics.",
    "Bu derse kadar olan konular sınava dahil değil.",
    "There is no quiz until week 4.",
    "We will not have the midterm until week eight.",
    "The midterm does not include this week.",
    "Bugünkü konular dahil değil, vizede sorumlu değilsiniz.",
    "The quiz won't cover anything until week 5.",
    # "2 haftaya kadar" is "within two weeks"; other things done "until today"
    "Sınav sonuçları 2 haftaya kadar açıklanır.",
    "Sınav kağıtlarını 2 haftaya kadar okurum.",
    "Bugüne kadar ödevlerinizi teslim edin, sınav haftası yoğun olacak.",
    "I will be in my office until today evening, ask me about the exam.",
    "Through today's example we will see a typical exam question.",
    "I will post the homework solutions until this week ends; the quiz is on Friday.",
    # when an exam is held, what was done in which weeks: weeks without a scope word governing them
    "In the first two weeks we studied vectors and matrices, the midterm is in week 8.",
    "The midterm exams are in weeks 8 to 9, so there is no lecture then.",
    "For the first two weeks there is no quiz.",
    "Your midterm will be in the 8th week, the final exam in weeks 15 to 16.",
    "İlk iki hafta giriş yaptık, vize 8. haftada.",
    "The midterm will be held in weeks 8 to 9 of the semester.",
    "During weeks 8 to 9 we have the midterm exams.",
    "The final exam is in weeks 15 to 16.",
    "Homework for weeks 3 to 4 is due before the midterm.",
    "Midterm week is week 8 to 9 in the calendar.",
    "The first two weeks are not on the midterm.",
    "We did weeks 1 to 4 already, the midterm is coming.",
    "Quiz 2 will be in week 7 to 8, I will tell you the date.",
    "In the first three weeks of the course we will do limits, the quiz is in week 4.",
    "The quiz in week 5 will not cover the first two weeks.",
    "For the quiz, we spent the first three weeks on limits, now derivatives.",
    "This week 2 to 3 problems from the homework will be on the quiz.",
    "For the quiz, submit your homework of weeks 3 to 4 too.",
    "In week 2 - 3 hours of lab, for the quiz.",
    # a negation in the cue's own clause, a Turkish verb said with -mA-
    "Everything up to today is not on the quiz, only the new chapter.",
    "Everything up to this week really won't be on the quiz.",
    "The midterm will not include anything after week 6.",
    "Bugüne kadar olan konular sınavda çıkmayacak.",
    "Bu haftaya kadar olan konuları vizeye dahil etmeyeceğim.",
    "Bugünkü konular vizeye dahil olmayacak.",
    "Bugünkü konular vizede sorulmayacak.",
    "6. haftaya kadar ödev yok, sonra quiz var.",
    # the exam's grades, past progress, something else done until today
    "Vize notları 1. haftaya kadar açıklanacak.",
    "Up to today, the midterm grades are not announced.",
    "Until today, nobody asked about the midterm.",
    "We have studied everything up to this week. The midterm is next week.",
    "Bugüne kadar çalıştığımız konular kolaydı.",
])
def test_talk_about_the_class_itself_is_no_scope(text):
    assert alerts.scope_cue(text) is None


def test_only_todays_topics_is_a_quizs_scope_never_a_midterms_or_the_finals(lib):
    rec = _lecture(lib, "r1", dt.datetime(2026, 10, 7, 9, 0), 100, _shown("w3", 1, 2))
    t = Transcript(delivery_id="r1", segments=[
        Segment(0, 8, "You will see a question from today's lecture in the final exam.", "en", 0.9),
        Segment(600, 610, "One of the midterm questions will be on today's topic.", "en", 0.9),
        Segment(1200, 1210, "The quiz next week will be on today's topics.", "en", 0.9),
    ], duration_s=6000, speech_s=30, language_seconds={"en": 30}, model="m", device="cpu", engine_version="t",
        created_at="2026-10-07T12:00:00")
    lib.save_transcript(t, store.save_transcript(t))
    found = alerts._find([rec], {"r1"}, [])
    assert [(s["kind"], s["rel"], s["ts"]) for s in found["scopes"]] == [("quiz", "only", "20:00")]


def test_weeks_said_from_one_to_another_start_at_the_first_said(lib):
    _three_lectures(lib)
    now = dt.datetime(2026, 10, 20, 12, 0)
    d = _course(lib, now)
    cue = alerts.scope_cue("The midterm covers weeks 2 to 3.")
    assert (cue["rel"], cue["first"], cue["week"], cue["from_start"]) == ("week", 2, 3, False)
    d["alerts"] = {**d["alerts"], "scopes": [{**cue, "kind": "midterm", "text": "The midterm covers weeks 2 to 3.",
                                              "hl": cue["span"], "day_key": "c|2026-09-30|lecture", "part": 1,
                                              "t": 600.0, "ts": "10:00", "date": "2026-09-30T09:10"}]}
    part = taught.exam_part(lib, Settings(), d, MIDTERM, {"date": "2026-10-14"}, now.date())
    assert part["spoken"][0]["weeks"] == [2, 3]


def test_the_heads_up_keeps_the_scopes_with_their_moment(lib):
    rec = _lecture(lib, "r1", dt.datetime(2026, 10, 7, 9, 0), 100, _shown("w3", 1, 2))
    t = Transcript(delivery_id="r1", segments=[
        Segment(0, 8, "Good morning, today we finish Newton's laws.", "en", 0.9),
        Segment(1200, 1210, "For the midterm, study everything up to today.", "en", 0.9),
    ], duration_s=6000, speech_s=18, language_seconds={"en": 18}, model="m", device="cpu", engine_version="t",
        created_at="2026-10-07T12:00:00")
    lib.save_transcript(t, store.save_transcript(t))
    found = alerts._find([rec], {"r1"}, [])
    assert [(s["kind"], s["rel"], s["day_key"], s["ts"]) for s in found["scopes"]] == [("midterm", "upto", rec.day_key, "20:00")]
    s = found["scopes"][0]
    assert s["text"][s["hl"][0]:s["hl"][1]] == "up to today"
