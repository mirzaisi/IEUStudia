"""5.0 round 5 (transcription track): the page's calls never wait for a new thread while a big library loads; a lecture
with no speech is its own state, left out of every "not transcribed" count; every page's count of lectures comes
from one function (views.lecture_counts) and agrees; the log says which streams were tried, how each lecture was
transcribed and each AI job's start and end, and "UI loaded" only once. Made-up data only."""

import datetime as dt
import logging
import threading
import time
import types

import pytest

from studia.config import Settings
from studia.coursesite import Unit
from studia.domain import Course, Recording
from studia.library import Library


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


# ------------------------------------------------------------------ 1. the page's calls on threads started ahead
def test_page_calls_run_on_threads_started_ahead():
    from studia.callpool import CallThreads

    pool = CallThreads(ready=2, name="t-call")
    assert wait_for(lambda: pool._idle == 2)
    started = []
    real_start = threading.Thread.start

    def counting_start(self):
        started.append(self.name)
        return real_start(self)

    gate, seen = threading.Event(), []
    threading.Thread.start = counting_start
    try:
        for n in ("a", "b"):                      # two calls, two idle threads: no thread is started for them
            pool.submit(lambda n=n: (gate.wait(5), seen.append(n)))
        assert started == []
        pool.submit(lambda: seen.append("c"))    # all busy (long calls): one more thread, as pywebview did
        assert len(started) == 1 and pool.threads == 3
    finally:
        threading.Thread.start = real_start
    assert wait_for(lambda: seen == ["c"])
    gate.set()
    assert wait_for(lambda: sorted(seen) == ["a", "b", "c"])
    assert wait_for(lambda: pool._idle == 3)     # the extra thread stays for later calls


def test_pywebview_util_starts_its_threads_on_the_pool():
    from studia import callpool

    ran = threading.Event()
    util = types.SimpleNamespace(Thread=threading.Thread)
    assert callpool.pool_page_threads(util) and not callpool.pool_page_threads(util)     # once
    th = util.Thread(target=ran.set)
    th.start()                                   # (pywebview's util.js_bridge_call does only this)
    assert ran.wait(5) and threading.current_thread().name != "page-call"
    assert util.Thread is callpool.PooledThread


# ------------------------------------------------------------------ 2-3. no speech, and one count of lectures
NO_SPEECH = [{"code": "no_speech", "level": "error", "message": "No speech was found in this recording (only noise or "
                                                                "music). Check it on Panopto."}]


def _rec(did, day, hour=9, duration=3000):
    return Recording(delivery_id=did, course_id="a", folder_id="f", folder_path="", name="Lecture",
                     start=dt.datetime(2026, 10, day, hour, 0), duration_s=duration, viewer_url=f"https://v/{did}")


@pytest.fixture
def lib(tmp_path):
    """A made-up course: Mon 5 Oct transcribed; Wed 7 Oct two parts transcribed, one with no speech; Mon 12 Oct three
    parts with no speech (the 20 Oct case); Wed 14 Oct not transcribed yet; Fri 16 Oct (two parts) one part done."""
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="a", title="2026-1 MADE 101 P 1", code="MADE 101", name="Made-up Course", section="1")])
    lib.merge_recordings("a", [_rec("a1", 5), _rec("b1", 7), _rec("b2", 7, 10), _rec("b3", 7, 11),
                               _rec("c1", 12), _rec("c2", 12, 10), _rec("c3", 12, 11), _rec("d1", 14),
                               _rec("e1", 16), _rec("e2", 16, 10)], first_sync=True)
    for did in ("a1", "b1", "b2", "e1"):
        lib.set_status(did, "done")
    for did in ("b3", "c1", "c2", "c3"):
        lib.set_status(did, "failed", NO_SPEECH[0]["message"])
        lib.set_warnings(did, NO_SPEECH)
    lib.merge_units("a", [Unit("u1", 0, "Hafta 1", dt.date(2026, 10, 5), dt.date(2026, 10, 11), "", []),
                          Unit("u2", 1, "Hafta 2", dt.date(2026, 10, 12), dt.date(2026, 10, 18), "", [])], first_sync=True)
    return lib


def test_a_lecture_with_no_speech_is_its_own_state_and_every_count_agrees(lib):
    from studia import examroom, plans, practice, studypack, views
    from studia.plans import Scope

    s = Settings(min_duration_s=60)
    d = views.course_detail(lib, s, "a")
    days = {x["date"]: x for w in d["weeks"] for x in w["days"]}
    assert views.silent_day(days["2026-10-12"]) and not views.silent_day(days["2026-10-07"])
    c = d["counts"]
    # lectures: 5, 7, 14, 16 Oct (12 Oct has no speech); done: 5 and 7; to transcribe: 14 and 16
    assert (c["lectures"], c["days_done"], c["days_no_sound"], c["lectures_todo"]) == (4, 2, 1, 2)
    # (16 Oct is partly done: readable, still "not transcribed" everywhere, as the header's "2 / 4" counts it)
    assert views.lecture_counts(x for w in d["weeks"] for x in w["days"]) == {
        "lectures": 4, "done": 2, "readable": 3, "silent": 1, "live": 0, "todo": 2}
    # From your lecturer: "2 lectures of yours aren't transcribed yet" (it said 3: the silent one too)
    fake = types.SimpleNamespace(_s=types.SimpleNamespace(lib=lib, settings=s))
    assert practice.PracticeApi._stressed(fake, "a", d)["untranscribed"] == c["lectures_todo"]
    # Make: the same days to transcribe, the silent one said as "no speech"
    opts = studypack.options(lib, s, "a", d)
    todo = [k for w in opts["weeks"] for k in w["todo_days"]]
    assert len(todo) == c["lectures_todo"] and not any("|2026-10-12" in k or k.endswith("2026-10-12") for k in todo)
    assert [x["silent"] for w in opts["weeks"] for x in w["days"] if x["date"] == "2026-10-12"] == [True]
    # the guide's and the cheatsheet's banner: "not transcribed" without the silent day (it said one more), the day
    # partly done in it (Make counted it, the banner didn't)
    for facts in (studypack.gather(lib, s, "a", Scope(kind="sheet", weeks=[1, 2])),
                  plans.gather(lib, s, "a", Scope(kind="prep", weeks=[1, 2]))):
        assert sorted(x["date"] for x in facts["days_missing"]) == ["2026-10-14", "2026-10-16"]
        assert len(facts["days_missing"]) == len(todo) == c["lectures_todo"]
    # the exam page: the silent day apart, not missing
    m = examroom.material(d, {"weeks": [1, 2]})
    assert (m["lectures"], m["transcribed"], m["silent"], len(m["todo"])) == (4, 2, 1, 2)


def test_try_again_on_a_silent_lecture_is_in_its_menu_and_its_state_is_quiet():
    from pathlib import Path

    js = (Path(__file__).parents[1] / "src" / "studia" / "web" / "course.js").read_text(encoding="utf-8")
    assert 'data-act="menu-silent"' in js and '"menu-silent": (el)' in js and 'label: t("Try again")' in js
    app = (Path(__file__).parents[1] / "src" / "studia" / "web" / "app.js").read_text(encoding="utf-8")
    # one quiet state for every list (tile, Lectures tab, Home, digest), no warning pill
    assert 'const silentPill = () => `<span class="lec-quiet"' in app and "St.silentPill()" in js


def test_the_chat_line_counts_its_slide_files_as_the_notice_does():
    from studia.chat import ChatService

    fake = types.SimpleNamespace(course_days=lambda cid: [], _day_weeks=lambda cid, keys: {})
    ctx = {"files": {"files": [{"id": str(i), "label": f"W{i}.pdf"} for i in range(5)], "missing": 9}}
    r = ChatService.reading_of(fake, "", {}, ctx)
    assert (r["files"], r["files_missing"]) == (5, 9)        # "5 of 14 slide files" beside "9 aren't on this PC"
    js = (__import__("pathlib").Path(__file__).parents[1] / "src" / "studia" / "web" / "chatauto.js").read_text(
        encoding="utf-8")
    assert '"{sent} of {n} slide file"' in js and "r.files + r.files_missing" in js


# ------------------------------------------------------------------ 4. the log
def test_an_ai_job_says_its_start_and_end_without_content(caplog):
    from studia import aiwait

    cancel = threading.Event()
    w = aiwait.Wait(where="quiz", provider="chatgpt", model="made-up-model", level="medium")
    with caplog.at_level(logging.INFO, logger="studia"):
        with aiwait.tracking(cancel, w):
            w.begin(size=4096)
            w.tokens(321)
            w.end()
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("AI job")]
    assert lines[0] == "AI job started: quiz with chatgpt made-up-model (medium)"
    assert lines[1].startswith("AI job done: quiz with chatgpt made-up-model (medium) in ")
    assert lines[1].endswith("1 request, 4 KB sent, 321 tokens written")

    with caplog.at_level(logging.INFO, logger="studia"), pytest.raises(RuntimeError):
        with aiwait.tracking(cancel, aiwait.Wait(where="cards")):
            raise RuntimeError("made-up failure")
    assert any(r.getMessage().startswith("AI job failed: cards") for r in caplog.records)


def test_the_chats_reading_logs_its_requests(caplog):
    from studia import aiwait
    from studia.chatread import _PartWaits

    cancel, w = threading.Event(), _PartWaits()
    with caplog.at_level(logging.INFO, logger="studia"):
        with aiwait.tracking(cancel, w):
            for _ in range(2):
                w.begin(size=2048, provider="claude", model="made-up")
                w.text("x" * 700)                  # no token count from the AI: guessed from the characters
                w.end()
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("AI job done"))
    assert line.startswith("AI job done: chat reading with claude made-up in ")
    assert line.endswith("2 requests, 4 KB sent, 400 tokens written")


def test_ui_loaded_is_logged_once():
    from pathlib import Path

    src = (Path(__file__).parents[1] / "src" / "studia" / "app.py").read_text(encoding="utf-8")
    assert '(log.info if loads[0] == 1 else log.debug)("UI loaded' in src


def test_the_streams_tried_are_logged_with_their_levels(caplog):
    """The first stream silent, the camera stream silent too: one line says both, with their levels."""
    import numpy as np

    from studia import jobs

    job = jobs.Job(id="made-up", title="Made-up")
    quiet = np.full(16000 * 30, 10 ** (-70 / 20), dtype=np.float32)
    srcs = [types.SimpleNamespace(kind="audio_podcast", url="u1"), types.SimpleNamespace(kind="hls", url="u2")]

    class P:
        def media_sources(self, did, info):
            return srcs

        def screen_sources(self, info):
            return []

        def download(self, src, dest, prog, cancel, prefer="audio"):
            dest.write_bytes(b"x")

    m = jobs.JobManager.__new__(jobs.JobManager)
    m.log = logging.getLogger("studia")
    m.lib = types.SimpleNamespace(get_recording=lambda did: None)
    m.sync = types.SimpleNamespace(absorb=lambda s: None)
    m.settings = lambda: Settings(capture_slides=False)
    m._panopto = lambda job: (P(), None, {})
    m._update = lambda *a, **k: None
    m._take_audio_place = lambda job: None
    m._unlink = lambda p: None
    orig_decode, orig_probe = jobs.decode_audio, jobs.hls.audio_peak_dbfs
    jobs.decode_audio = lambda path, cancel=None: quiet.copy()
    jobs.hls.audio_peak_dbfs = lambda s, url: -71.0
    try:
        with caplog.at_level(logging.INFO, logger="studia"):
            m._prepare(job)
    finally:
        jobs.decode_audio, jobs.hls.audio_peak_dbfs = orig_decode, orig_probe
    line = next(r.getMessage() for r in caplog.records if "stream" in r.getMessage() and "tried" in r.getMessage())
    assert "audio_podcast: silent, peak -70 dBFS, average -70 dBFS" in line
    assert "hls: silent too, peak -71 dBFS" in line and "first stream's silent audio is used" in line

# ------------------------------------------------------------------ review fixes (r5-tx, second round)
def test_the_banners_count_what_make_counts_with_the_scope_the_page_sends(lib):
    """Make sends the sheet, the pack and the quiz only the days with something to read (create.js setWeeks) and
    picked: their banner counted missing days among those only (1 where Make said 2)."""
    from pathlib import Path

    from studia import studypack, views
    from studia.plans import Scope

    s = Settings(min_duration_s=60)
    d = views.course_detail(lib, s, "a")
    opts = studypack.options(lib, s, "a", d)
    todo = sorted(k for w in opts["weeks"] for k in w["todo_days"])
    ready = [x["day_key"] for w in opts["weeks"] for x in w["days"] if x["ready"] and x["mine"]]    # (create.js:117)
    assert len(todo) == 2 == d["counts"]["lectures_todo"]
    for kind in ("sheet", "pack", "quiz"):
        f = studypack.gather(lib, s, "a", Scope(kind=kind, weeks=[1, 2], days=ready, picked=True, whole_weeks=True))
        assert sorted(x["day_key"] for x in f["days_missing"]) == todo, kind
    # cards read no lectures: none of them "not transcribed"; a quiz on one lecture: only that one's state
    assert studypack.gather(lib, s, "a", Scope(kind="cards", weeks=[1, 2], days=[], picked=True))["days_missing"] == []
    one = next(k for k in todo if k in ready)                 # (16 Oct: partly done, so it can be picked)
    f = studypack.gather(lib, s, "a", Scope(kind="quiz", weeks=[2], days=[one], picked=True))
    assert [x["day_key"] for x in f["days_missing"]] == [one]
    js = (Path(__file__).parents[1] / "src" / "studia" / "web" / "create.js").read_text(encoding="utf-8")
    assert js.count("whole_weeks: true") == 2                 # pack/sheet, and the quiz that isn't a preset


def test_from_your_lecturer_counts_only_your_section_when_every_section_is_shown(tmp_path):
    from studia import practice, views
    from studia.config import CoursePrefs

    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="b", title="2026-1 EEE 215 0 - 1", code="EEE 215", name="Circuits", section="0 - 1")])
    rec = lambda did, day, sec: Recording(delivery_id=did, course_id="b", folder_id="f", folder_path="",  # noqa: E731
                                          name=f"EEE 215 Section {sec}", start=dt.datetime(2026, 10, day, 9, 0),
                                          duration_s=3000, viewer_url=f"https://v/{did}")
    lib.merge_recordings("b", [rec("m1", 5, 3), rec("m2", 12, 3), rec("o1", 6, 1), rec("o2", 13, 1), rec("o3", 7, 2)],
                         first_sync=True)
    lib.set_status("m1", "done")
    lib.merge_units("b", [Unit("u1", 0, "Hafta 1", dt.date(2026, 10, 5), dt.date(2026, 10, 11), "", []),
                          Unit("u2", 1, "Hafta 2", dt.date(2026, 10, 12), dt.date(2026, 10, 18), "", [])], first_sync=True)
    for mode in ("mine", "all"):
        s = Settings(min_duration_s=60, course_prefs={"b": CoursePrefs(my_section="3", show_mode=mode)})
        d = views.course_detail(lib, s, "b")
        days = [x for w in d["weeks"] for x in w["days"]]
        assert d["counts"]["lectures_todo"] == 1 == len(views.todo_days(days)), mode     # (12 Oct: yours, to do)
        fake = types.SimpleNamespace(_s=types.SimpleNamespace(lib=lib, settings=s))
        assert practice.PracticeApi._stressed(fake, "b", d)["untranscribed"] == 1, mode
    assert d["counts"]["days"] == 5                           # (all: the header still shows every section's days)


def test_a_call_that_starts_work_does_not_wait_for_a_thread_to_start():
    """A thread start that waits (Windows' loader lock held while a library loads, made up here as a 0.4 s start)
    is the spawner's wait, not the page call's."""
    from studia import callpool

    callpool.start_spawner()
    real_start = threading.Thread.start
    ran = threading.Event()

    def slow_start(self):
        if self.name != "thread-starter":
            time.sleep(0.4)
        return real_start(self)

    threading.Thread.start = slow_start
    try:
        t0 = time.monotonic()
        h = callpool.spawn(lambda x, y=0: (time.sleep(0.05), ran.set()), "made-up", args=(1,), kwargs={"y": 2})
        took = time.monotonic() - t0
        assert took < 0.1 and h.is_alive()                    # alive at once: a second Make doesn't start another
        assert ran.wait(5)
    finally:
        threading.Thread.start = real_start
    assert wait_for(lambda: not h.is_alive())


def test_the_page_started_threads_go_through_the_spawner():
    from pathlib import Path

    src = Path(__file__).parents[1] / "src" / "studia"
    for name, what in (("chat.py", 'spawn(self._answer, "chat"'), ("jobs.py", 'spawn(self._load_ahead, "model-preload")'),
                       ("jobs.py", 'spawn(self._gpu_loop'), ("plans.py", 'self._worker = spawn(self._work, "plans")'),
                       ("practice.py", 'spawn(run, "stressed")'), ("checks.py", 'spawn(run, "quizmark")'),
                       ("api.py", 'spawn(run, "claude")'), ("api.py", 'spawn(run, "digest")'),
                       ("api.py", 'spawn(self._run_sync, "sync")')):
        assert what in (src / name).read_text(encoding="utf-8"), (name, what)


def test_from_your_lecturer_and_make_say_their_ai_job_in_the_log():
    from pathlib import Path

    src = Path(__file__).parents[1] / "src" / "studia"
    assert 'aiwait.tracking(cancel, aiwait.Wait(kind="stressed", where="stressed"' in (src / "practice.py").read_text(
        encoding="utf-8")
    assert 'model=str(sc.get("model") or getattr(self._s.settings, "ai_model", "")' in (src / "plans.py").read_text(
        encoding="utf-8")


def test_a_silent_only_stream_has_its_level_logged(caplog):
    import numpy as np

    from studia import jobs

    job = jobs.Job(id="made-up", title="Made-up")
    quiet = np.full(16000 * 30, 10 ** (-70 / 20), dtype=np.float32)

    class P:
        def media_sources(self, did, info):
            return [types.SimpleNamespace(kind="audio_podcast", url="u1")]

        def screen_sources(self, info):
            return []

        def download(self, src, dest, prog, cancel, prefer="audio"):
            dest.write_bytes(b"x")

    m = jobs.JobManager.__new__(jobs.JobManager)
    m.log = logging.getLogger("studia")
    m.lib = types.SimpleNamespace(get_recording=lambda did: None)
    m.sync = types.SimpleNamespace(absorb=lambda s: None)
    m.settings = lambda: Settings(capture_slides=False)
    m._panopto = lambda job: (P(), None, {})
    m._update = lambda *a, **k: None
    m._take_audio_place = lambda job: None
    m._unlink = lambda p: None
    orig = jobs.decode_audio
    jobs.decode_audio = lambda path, cancel=None: quiet.copy()
    try:
        with caplog.at_level(logging.INFO, logger="studia"):
            m._prepare(job)
    finally:
        jobs.decode_audio = orig
    line = next(r.getMessage() for r in caplog.records if "streams tried" in r.getMessage())
    assert "1 of 1 streams tried: audio_podcast: silent, peak -70 dBFS, average -70 dBFS, used" in line


def test_a_silent_lecture_looks_quiet_not_waiting_and_the_week_menu_counts_as_transcribe_week():
    from pathlib import Path

    js = (Path(__file__).parents[1] / "src" / "studia" / "web" / "course.js").read_text(encoding="utf-8")
    assert '${dd.any_done ? "" : silent ? "silent" : "waiting"}' in js and 'silent ? "ban" : "clock"' in js
    assert '<span class="week-chip silent"' in js
    assert "const todo = w.days.filter(txCan).length;" in js
