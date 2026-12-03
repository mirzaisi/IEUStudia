"""Transcripts made before a fix of the speech engine (engine_fixes): 2.2's made-up stock phrases taken out of the
saved ones once, in the background, the old file kept first; and the course page's offer to transcribe again the
lectures made before 2.1's read-out numbers. The lectures are made up, shaped like real ones."""

import datetime as dt
import json
import types

import pytest

from studia import engine_fixes, store
from studia.config import CoursePrefs, Settings
from studia.domain import Course, Recording, Segment, Transcript
from studia.engine_fixes import DONE_KEY, TextFixes, clean_saved, dismiss, fix_text, offer, reads_numbers
from studia.library import Library
from studia.paths import transcripts_dir


@pytest.fixture(autouse=True)
def _fresh():
    store._cache.clear()                     # (transcripts of other tests, under the same ids)
    engine_fixes._matter_cache.clear()


def _rec(did, course, day, name="Lecture", hour=9, duration=3000):
    return Recording(delivery_id=did, course_id=course, folder_id="f", folder_path="", name=name,
                     start=dt.datetime(2026, 10, day, hour, 0), duration_s=duration, viewer_url=f"https://v/{did}")


def _transcript(did, segs, engine="2.0", lang_s=None):
    return Transcript(delivery_id=did, segments=[Segment(a, b, text, "en", 0.8) for a, b, text in segs],
                      duration_s=3000, speech_s=60, language_seconds=lang_s or {"en": 60.0}, model="large-v3-turbo",
                      device="cpu", engine_version=engine, created_at=f"2026-10-01T10:00:00 {did}")


def _keep(lib, t):
    """A transcript as the app keeps it: its file, its row (and words) in the library, its lecture done."""
    lib.save_transcript(t, store.save_transcript(t))
    lib.set_status(t.delivery_id, "done")


# a lecture as the engine wrote it before 2.2: "Thank you." made up over the room's noise before class, once over the
# chatter of a pause in the middle, and after class; one said by a student (short, as people say it) stays
THANKS = [(0.0, 3.0, "Thank you."), (3.0, 6.0, "Thank you."), (6.0, 9.0, "Thank you."),
          (9.0, 20.0, "Today we look at Kirchhoff's current law and the node voltages."),
          (20.0, 26.0, "Thank you."),
          (26.0, 40.0, "So the sum of the currents into the node is zero."),
          (40.0, 41.2, "Thank you."),
          (41.2, 50.0, "Now the second example with two resistors in series."),
          (55.0, 60.0, "Thank you.")]
PLAIN = [(0.0, 12.0, "Last week we saw the binomial distribution."), (12.0, 30.0, "Today the Poisson one.")]


def _lib(tmp_path):
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="t", code="EEE 215", name="Circuits"),
                        Course(id="m", title="t", code="MATH 240", name="Probability")])
    lib.merge_recordings("c", [_rec("r1", "c", 7), _rec("r2", "c", 14)], first_sync=True)
    lib.merge_recordings("m", [_rec("r3", "m", 8), _rec("r4", "m", 15)], first_sync=True)
    return lib


# ------------------------------------------------------------------ "text": the saved transcripts
def test_a_saved_transcript_loses_its_made_up_lines_once_and_the_old_file_is_kept(tmp_path):
    lib = _lib(tmp_path)
    _keep(lib, _transcript("r1", THANKS))
    path = store.transcript_path("r1")
    old = path.read_bytes()
    assert clean_saved(lib, "r1")
    t = Transcript.from_json(json.loads(path.read_text(encoding="utf-8")))
    assert [(s.start, s.end, s.text) for s in t.segments] == [
        THANKS[3], (20.0, 26.0, "[unclear]"), THANKS[5], THANKS[6], THANKS[7]]
    assert t.engine_version == "2.0" and t.meta["text_fixes"] == "2.2"     # (made by 2.0, with 2.2's text fix)
    assert t.language_seconds == {"en": 40.0}                   # 60 s less the 20 s of made-up lines
    backup = transcripts_dir() / "before-4.3" / "r1.json"
    assert backup.read_bytes() == old
    assert not list(transcripts_dir().rglob("*.tmp"))
    # the search finds what the file says now
    rows = lib.db.execute("SELECT text FROM transcript_fts WHERE delivery_id='r1' ORDER BY t").fetchall()
    assert [r[0] for r in rows] == [s.text for s in t.segments]
    found = " ".join(r[0] for r in lib.db.execute("SELECT text FROM search_doc WHERE kind='lecture' AND ref='r1'"))
    assert "Kirchhoff" in found and found.count("Thank you") == 1
    row = lib.db.execute("SELECT language_seconds, engine_version FROM transcripts WHERE delivery_id='r1'").fetchone()
    assert json.loads(row[0]) == {"en": 40.0} and row[1] == "2.0"
    # once is enough: again, nothing changes, and the old file kept is still the first one
    assert not clean_saved(lib, "r1")
    assert backup.read_bytes() == old and store.transcript_path("r1").read_bytes() == path.read_bytes()


def test_a_transcript_made_by_22_or_without_made_up_lines_is_left_as_it_is(tmp_path):
    lib = _lib(tmp_path)
    assert fix_text(_transcript("r1", THANKS, engine="2.2")) == (None, [])        # made with the fix
    assert fix_text(_transcript("r1", THANKS, engine="stub")) == (None, [])       # (a test engine's)
    _keep(lib, _transcript("r2", PLAIN))
    before = store.transcript_path("r2").read_bytes()
    assert not clean_saved(lib, "r2")
    assert store.transcript_path("r2").read_bytes() == before
    assert not (transcripts_dir() / "before-4.3").exists()
    assert not clean_saved(lib, "r9")                           # no file


class _Jobs:
    """The queue: a lecture transcribed for the first ``busy`` looks."""

    def __init__(self, busy=0, on_look=None):
        self.left, self.looks, self.on_look = busy, 0, on_look

    def busy(self):
        self.looks += 1
        if self.on_look:
            self.on_look(self.looks)
        self.left -= 1
        return self.left >= 0


def _svc(lib, jobs):
    done = []
    svc = types.SimpleNamespace(lib=lib, jobs=jobs, done=done,
                                write_outputs=lambda did, pack=True: done.append(("day", did, pack)),
                                write_course_pack=lambda cid: done.append(("pack", cid)),
                                emit=lambda e: done.append(("event", e["type"], e["id"], e["day_key"])))
    return svc


def _quick(fixes):
    fixes.PACE_S = fixes.BUSY_S = 0.0
    return fixes


def test_the_background_job_waits_for_transcription_and_writes_each_changed_lecture_once(tmp_path):
    lib = _lib(tmp_path)
    _keep(lib, _transcript("r1", THANKS))
    _keep(lib, _transcript("r2", PLAIN))
    _keep(lib, _transcript("r3", THANKS))
    _keep(lib, _transcript("r4", THANKS, engine="2.2"))        # made by 2.2: not looked at
    jobs = _Jobs(busy=2)
    svc = _svc(lib, jobs)
    fixes = _quick(TextFixes(svc))
    assert fixes.needed() and fixes.todo() == ["r2", "r3", "r1"]       # newest first
    assert fixes.run() == 2
    assert jobs.looks >= 3                                     # it waited while a lecture was transcribed
    assert svc.done == [("day", "r3", False), ("event", "transcript_fixed", "r3", lib.get_recording("r3").day_key),
                        ("day", "r1", False), ("event", "transcript_fixed", "r1", lib.get_recording("r1").day_key),
                        ("pack", "c"), ("pack", "m")]          # each course's study pack once, after its lectures
    assert fixes.changed == ["r3", "r1"]
    assert lib.get_meta(DONE_KEY) == "2.2" and not fixes.needed()      # later starts look no further
    # (started again all the same: nothing changes)
    again = _quick(TextFixes(_svc(lib, _Jobs())))
    assert again.run() == 0


def test_the_background_job_stops_when_the_app_closes_and_a_failure_is_tried_again_next_start(tmp_path, monkeypatch):
    lib = _lib(tmp_path)
    for did in ("r1", "r2", "r3"):
        _keep(lib, _transcript(did, THANKS))
    fixes = _quick(TextFixes(_svc(lib, None)))
    fixes.svc.jobs = _Jobs(busy=99, on_look=lambda n: n == 2 and fixes.shutdown())   # closed while transcribing
    assert fixes.run() == 0 and lib.get_meta(DONE_KEY) is None
    assert not (transcripts_dir() / "before-4.3").exists()
    real = engine_fixes.clean_saved

    def clean(lib_, did):
        if did == "r3":
            raise OSError("the file is held by another program")
        return real(lib_, did)

    monkeypatch.setattr(engine_fixes, "clean_saved", clean)
    fixes = _quick(TextFixes(_svc(lib, _Jobs())))
    assert fixes.run() == 2 and sorted(fixes.changed) == ["r1", "r2"]     # one failing never stops the others
    assert lib.get_meta(DONE_KEY) is None and fixes.needed()           # looked at again at the next start
    monkeypatch.setattr(engine_fixes, "clean_saved", real)
    fixes = _quick(TextFixes(_svc(lib, _Jobs())))
    assert fixes.run() == 1 and fixes.changed == ["r3"] and lib.get_meta(DONE_KEY) == "2.2"


def test_a_library_that_fails_leaves_the_file_unmarked_and_the_next_start_puts_the_search_right(tmp_path,
                                                                                                monkeypatch):
    """The library's words for the search come before the file's mark: cut off between the two (the library locked,
    the app ending), the next start does both again, so the search never keeps the lines taken out."""
    lib = _lib(tmp_path)
    _keep(lib, _transcript("r1", THANKS))
    before = store.transcript_path("r1").read_bytes()
    real = lib.update_transcript_text

    def locked(t, moved_marks=None):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(lib, "update_transcript_text", locked)
    fixes = _quick(TextFixes(_svc(lib, _Jobs())))
    assert fixes.run() == 0 and lib.get_meta(DONE_KEY) is None
    assert store.transcript_path("r1").read_bytes() == before            # not marked: done again next start
    monkeypatch.setattr(lib, "update_transcript_text", real)
    fixes = _quick(TextFixes(_svc(lib, _Jobs())))
    assert fixes.run() == 1 and lib.get_meta(DONE_KEY) == "2.2"
    t = store.load_transcript("r1")
    rows = lib.db.execute("SELECT text FROM transcript_fts WHERE delivery_id='r1' ORDER BY t").fetchall()
    assert [r[0] for r in rows] == [s.text for s in t.segments] and len(rows) == 5
    assert ("pack", "c") in fixes.svc.done


# a lecture whose paragraphs (the day page's) start elsewhere once its made-up lines go: one opened by a "Thank you."
# between pauses, one made only of one, a run of short ones in English between two Turkish sentences (three paragraphs
# before, one after)
MARKED = [(0.0, 9.0, "Today we look at Kirchhoff's current law.", "en"),
          (20.0, 26.0, "Thank you.", "en"),
          (27.5, 40.0, "So the sum of the currents into the node is zero.", "en"),
          (50.0, 56.0, "Thank you.", "en"),
          (60.0, 66.0, "Şimdi ikinci örneğe bakalım.", "tr"),
          (66.2, 66.8, "Thank you.", "en"), (66.9, 67.5, "Thank you.", "en"), (67.6, 68.2, "Thank you.", "en"),
          (68.3, 80.0, "İki direnç seri bağlı, akımları aynı.", "tr")]


def _marked(did):
    return Transcript(delivery_id=did, segments=[Segment(a, b, text, lang, 0.8) for a, b, text, lang in MARKED],
                      duration_s=3000, speech_s=60, language_seconds={"en": 40.0, "tr": 20.0}, model="large-v3",
                      device="cpu", engine_version="2.0", created_at=f"2026-10-01T10:00:00 {did}")


def test_a_mark_on_a_paragraph_that_now_starts_elsewhere_moves_with_it(tmp_path):
    """A mark sits at its paragraph's start (the day page shows it there). Where the line that opened the paragraph
    went, the mark goes to where its words start now; where the paragraph became part of the one before, to that
    one's start, unless a mark is there already; on a paragraph made only of made-up lines it stays as it was (it
    still reads well in the day's list of marks: its text is kept)."""
    from studia.outputs.paragraphs import build_paragraphs

    lib = _lib(tmp_path)
    t = _marked("r1")
    assert engine_fixes.moved_starts(t.segments, fix_text(t)[0].segments) == {20.0: 27.5, 68.3: 60.0}
    _keep(lib, t)
    for at in (0.0, 20.0, 50.0, 60.0, 66.2, 68.3):
        lib.set_mark("r1", at, f"the passage at {at}")
    lib.set_mark("r1", 20.0, note="ask about this")
    _keep(lib, _marked("r2"))
    lib.set_mark("r2", 68.3, "the passage at 68.3")
    assert clean_saved(lib, "r1") and clean_saved(lib, "r2")
    marks = {(m["delivery_id"], m["t"]): (m["text"], m["note"]) for m in lib.marks()}
    assert marks == {("r1", 0.0): ("the passage at 0.0", ""), ("r1", 27.5): ("the passage at 20.0", "ask about this"),
                     ("r1", 50.0): ("the passage at 50.0", ""), ("r1", 60.0): ("the passage at 60.0", ""),
                     ("r1", 66.2): ("the passage at 66.2", ""),
                     ("r1", 68.3): ("the passage at 68.3", ""),       # (60.0 has one: this one stays)
                     ("r2", 60.0): ("the passage at 68.3", "")}
    starts = {round(p.start, 1) for p in build_paragraphs(store.load_transcript("r1").segments)}
    assert starts == {0.0, 27.5, 60.0}
    assert not clean_saved(lib, "r1") and {m["t"] for m in lib.marks(["r1"])} == {0.0, 27.5, 50.0, 60.0, 66.2, 68.3}


def test_the_study_pack_of_a_course_changed_before_the_app_closed_is_still_written(tmp_path):
    """Closed halfway: the packs of the courses changed so far are written as the run stops; one the app's end cut off
    (their list is in the library) is written at the next start, even with every transcript fixed by then."""
    lib = _lib(tmp_path)
    _keep(lib, _transcript("r1", THANKS))                  # (course c)
    _keep(lib, _transcript("r3", THANKS))                  # (course m, newer: first)
    fixes = _quick(TextFixes(_svc(lib, None)))
    fixes.svc.jobs = _Jobs(busy=0, on_look=lambda n: n == 2 and fixes.shutdown())    # closed after the first one
    assert fixes.run() == 1 and fixes.changed == ["r3"]
    assert ("pack", "m") in fixes.svc.done and engine_fixes.packs_to_write(lib) == []
    fixes = _quick(TextFixes(_svc(lib, _Jobs())))         # the next start: r3 is done, r1 changes
    assert fixes.run() == 1 and [x for x in fixes.svc.done if x[0] == "pack"] == [("pack", "c")]
    assert lib.get_meta(DONE_KEY) == "2.2" and not fixes.needed()
    # the app ended between a lecture's new text and its course's pack: the course is noted before the file changes
    _keep(lib, _transcript("r2", THANKS))
    assert clean_saved(lib, "r2") and engine_fixes.packs_to_write(lib) == ["c"]
    fixes = _quick(TextFixes(_svc(lib, _Jobs())))
    assert fixes.needed() and fixes.run() == 0
    assert fixes.svc.done == [("pack", "c")] and engine_fixes.packs_to_write(lib) == [] and not fixes.needed()


# ------------------------------------------------------------------ "audio": the offer to transcribe again
READ_OUT = [(0.0, 9.0, "The truth table reads 0, 0, 0, 1 for the AND gate."), (9.0, 20.0, "Then we add a column.")]


def test_numbers_read_out_are_three_or_more_in_a_row():
    def says(text):
        return reads_numbers(_transcript("x", [(0.0, 5.0, text)]))

    assert says("The code is 1 0 1 1 here.") and says("one, two, three") and says("sıfır bir bir")
    assert says("The matrix has 2, 3, 4 on its diagonal")
    assert not says("Example 3 on page 12.") and not says("In 2026 we have 2 quizzes.")


def _offer_lib(tmp_path):
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="a", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability", section="1"),
                        Course(id="b", title="2026-1 EEE 215 0 - 1", code="EEE 215", name="Circuits",
                               section="0 - 1")])
    lib.merge_recordings("a", [_rec(f"a{d}", "a", d) for d in (5, 12, 14, 19, 21, 26, 27, 28)], first_sync=True)
    lib.merge_recordings("b", [_rec("b1", "b", 6, "EEE 215 Section 1"), _rec("b2", "b", 6, "EEE 215 Section 3", 13),
                               _rec("b3", "b", 13, "EEE 215 Section 1"),
                               _rec("b4", "b", 13, "EEE 215 Section 3", 13)], first_sync=True)
    for did in ("a5", "a14", "a21", "a26", "a27", "b1", "b2", "b3", "b4"):
        _keep(lib, _transcript(did, READ_OUT))
    _keep(lib, _transcript("a12", PLAIN))                       # no numbers read out: the fix can't matter
    _keep(lib, _transcript("a19", READ_OUT, engine="2.1"))      # made with the fix
    _keep(lib, _transcript("a28", READ_OUT, engine="stub"))
    lib.set_hidden("a21", True)
    with lib._lock:
        lib.db.execute("UPDATE recordings SET gone=1 WHERE delivery_id='a26'")      # Panopto no longer has it
        lib.db.commit()
    return lib


def test_the_offer_is_the_own_sections_lectures_before_the_fix_where_numbers_were_read_out(tmp_path):
    lib = _offer_lib(tmp_path)
    s = Settings()
    got = offer(lib, s, "a", busy={"a14"})                     # a14 is in the queue now
    assert got["lectures"] == ["a27", "a5"]                     # newest first
    assert got["fix"] == "numbers" and got["engine"] == "2.1" and got["days"] == 2
    assert got["audio_s"] == 6000 and got["work_s"] == 6000     # (a laptop's processor: about as long as the audio)
    assert offer(lib, s, "a", gpu=True)["work_s"] == round(9000 / 22.0)     # a14 too, on a graphics card
    assert not got["dismissed"]
    # several sections and yours unknown: nothing offered (as Sync course holds them back)
    assert offer(lib, s, "b")["lectures"] == []
    s.course_prefs["b"] = CoursePrefs(my_section="3")
    assert offer(lib, s, "b")["lectures"] == ["b4", "b2"]
    assert offer(lib, s, "nope")["lectures"] == []


def test_a_dismissed_offer_stays_dismissed_for_that_course_only(tmp_path):
    lib = _offer_lib(tmp_path)
    s = Settings()
    dismiss(lib, "a")
    assert offer(lib, s, "a")["dismissed"] and offer(lib, s, "a")["lectures"]     # (still there, not shown)
    s.course_prefs["b"] = CoursePrefs(my_section="3")
    assert not offer(lib, s, "b")["dismissed"]
    lib.set_meta(engine_fixes.DISMISSED_KEY, "not json")
    assert not offer(lib, s, "a")["dismissed"]


def test_the_offer_is_queued_through_the_usual_queue_and_hidden_per_course(isolated_home):
    from studia.api import Api
    from studia.services import Services

    api = Api(Services())
    lib = api._s.lib
    lib.upsert_courses([Course(id="a", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability", section="1")])
    lib.merge_recordings("a", [_rec("a5", "a", 5), _rec("a12", "a", 12), _rec("a19", "a", 19)], first_sync=True)
    for did in ("a5", "a12", "a19"):
        _keep(lib, _transcript(did, READ_OUT))
    asked = []
    api._s.jobs.enqueue = lambda ids, batch=False: asked.append((list(ids), batch)) or len(ids)
    api._s.jobs.active_ids = lambda: {"a19"}                   # in the queue already
    api._push = lambda evt: None
    api._s.jobs.queue_event = lambda: {}
    got = api.redo_offer("a")
    assert got["ok"] and got["lectures"] == ["a12", "a5"] and got["days"] == 2 and not got["dismissed"]
    # as "Transcribe again" (the same queue: a failed new try keeps the transcript), after what is asked one by one
    assert api.redo_start("a") == {"ok": True, "queued": 2} and asked == [(["a12", "a5"], True)]
    assert api.redo_dismiss("a") == {"ok": True} and api.redo_offer("a")["dismissed"]
