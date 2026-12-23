"""5.0 round 4, owner's decision: a mic in the chat (talk instead of type), on this PC only, with the speech model the student
picked: press, talk, press again, the words land in the box to check before Send; Turkish or English as spoken. Here:
the lectures' engine lent to it and the lectures held meanwhile, and the window's microphone permission. (Round 6 made
it live: tests/test_r6_mic.py, also the page.)"""

import threading
import types

import pytest

from studia import dictate, features
from studia import jobs as jobs_mod
from studia.config import Settings
from studia.library import Library


@pytest.fixture(autouse=True)
def mic_on(monkeypatch):
    # (turned off in 5.3.0, features.CHAT_MIC: these tests turn it on to test the mic's own code; off: test_mic_off.py)
    monkeypatch.setattr(features, "CHAT_MIC", True)


@pytest.fixture
def jm(tmp_path):
    settings = Settings(output_dir=str(tmp_path / "out"), model="small")
    made = []

    def factory(s):
        made.append(types.SimpleNamespace(model_name=s.model, loaded=True, unload=lambda: None,
                                          ensure_model=lambda *a: None))
        return made[-1]
    m = jobs_mod.JobManager(Library(tmp_path / "lib.db"), None, lambda: settings, factory, lambda e: None,
                            lambda did: {}, lambda *a: [])
    return types.SimpleNamespace(jm=m, settings=settings, made=made)


def test_the_mics_engine_is_the_lectures_own_with_the_chosen_model(jm):
    with jm.jm.dictation_engine() as engine:
        assert engine.model_name == "small"
    with jm.jm.dictation_engine() as again:
        assert again is engine                          # loaded once, shared (no second copy on the card)
    jm.settings.model = "medium"
    with jm.jm.dictation_engine() as engine2:
        assert engine2.model_name == "medium"
    jm.jm.setup_busy = lambda: True
    with pytest.raises(jobs_mod.EngineBusy) as e, jm.jm.dictation_engine():
        pass
    assert e.value.why == "setup"


def test_the_mic_never_takes_a_lecture_running_with_the_model_chosen_before(jm):
    with jm.jm.dictation_engine():
        pass
    jm.jm._engine_users += 1                             # a lecture still transcribes with "small"
    jm.settings.model = "large-v3"
    try:
        with pytest.raises(jobs_mod.EngineBusy) as e, jm.jm.dictation_engine():
            pass
        assert e.value.why == "other"
    finally:
        jm.jm._engine_users -= 1


def test_a_lecture_waits_between_its_passages_while_the_mic_turns_a_clip_into_text(jm):
    job = types.SimpleNamespace(cancel=threading.Event(), paused_s=0.0)
    done = threading.Event()
    with jm.jm.lectures_wait():
        th = threading.Thread(target=lambda: (jm.jm._hold(job, count=True, mic=True), done.set()))
        th.start()
        assert not done.wait(0.6)                        # held while the clip is turned into text
        jm.jm._hold(job)                                 # (a download or a lecture's start never waits for the mic)
    assert done.wait(2)                                  # and on at once after it
    assert job.paused_s >= 0.5                           # (not counted as transcribing time)
    jm.jm._hold(job, mic=True)                           # nothing held: returns at once


def test_from_the_moment_the_mic_is_pressed_a_lecture_waits_after_the_batch_in_hand(jm, monkeypatch):
    # reviewer: on the card (one model call at a time) and on the processor (a batch of Fast & accurate: ~2 minutes)
    # the clip waited behind the lecture's batches. The lecture now stops after its batch while the student talks
    job = types.SimpleNamespace(cancel=threading.Event(), paused_s=0.0)
    done = threading.Event()
    jm.jm.mic_start()
    th = threading.Thread(target=lambda: (jm.jm._hold(job, count=True, mic=True), done.set()))
    th.start()
    assert not done.wait(0.5)                            # the student is still talking
    jm.jm.mic_end(True)                                  # the clip is in
    assert done.wait(2)
    jm.jm.mic_start()
    jm.jm.mic_end(False)                                 # Esc: on at once
    jm.jm._hold(job, mic=True)
    monkeypatch.setattr(jobs_mod, "MIC_HOLD_S", 0.3)      # the page never came back: not held for ever
    jm.jm.mic_start()
    done.clear()
    threading.Thread(target=lambda: (jm.jm._hold(job, mic=True), done.set())).start()
    assert done.wait(2)
    cancelled = types.SimpleNamespace(cancel=threading.Event(), paused_s=0.0)
    jm.jm.mic_start()
    cancelled.cancel.set()
    with pytest.raises(jobs_mod.Cancelled):              # Cancel still works while held
        jm.jm._hold(cancelled, mic=True)
    jm.jm.mic_end(False)


def test_a_model_loaded_only_for_a_cancelled_mic_is_freed_soon(jm, monkeypatch):
    later = []
    monkeypatch.setattr(jm.jm, "_schedule_idle_unload", lambda after=None: later.append(after))
    jm.jm.mic_start()                                    # nothing loaded yet: the mic's press loads it
    with jm.jm.dictation_engine(preparing=True):
        pass
    assert later[-1] is None                             # still talking: the usual 10 minutes
    jm.jm.mic_end(False)                                 # cancelled
    assert later[-1] == jobs_mod.MIC_UNUSED_S
    jm.jm.mic_start()                                    # loaded now: pressed, cancelled while it was still loading
    jm.jm._mic_loads = True
    jm.jm.mic_end(False)
    with jm.jm.dictation_engine(preparing=True):
        pass
    assert later[-1] == jobs_mod.MIC_UNUSED_S
    jm.jm.mic_start()                                    # used for a clip: kept as after a lecture
    with jm.jm.dictation_engine():
        pass
    jm.jm.mic_end(True)
    assert later[-1] is None and not jm.jm._mic_loads


def test_the_mics_card_check_follows_the_loaded_model(jm):
    assert jm.jm.engine_device() == ""                   # nothing loaded: the card check (dictate.live_available)
    with jm.jm.dictation_engine() as engine:
        engine.device = "cpu"                            # the card couldn't load it: on the processor
        assert jm.jm.engine_device() == "cpu"


def fake_jobs():
    ends = []

    class Jobs:
        def setup_busy(self):
            return False

        def engine_loaded(self):
            return True

        def mic_start(self):
            ends.append("start")

        def mic_end(self, used):
            ends.append(used)
    j = Jobs()
    j.ends = ends
    return j


def test_the_mic_says_when_the_chosen_model_isnt_on_this_pc_instead_of_using_another(monkeypatch):
    from studia.engine import models

    monkeypatch.setattr(models, "model_is_downloaded", lambda m, **k: m == "small")     # another one is here
    monkeypatch.setattr(dictate, "live_available", lambda j, s: True)
    jobs = fake_jobs()
    r = dictate.ready(jobs, Settings(model="large-v3-turbo"))
    # (reviewer: Settings has no download of its own; the model comes with the first lecture transcribed)
    assert not r["ready"] and r["why"] == "no_model" and "Transcribe a lecture" in r["error"] and r["label"] == "Fast & accurate"
    assert jobs.ends == []                                # nothing held for a mic that can't be used
    loads = []
    monkeypatch.setattr(dictate, "prepare", lambda j: loads.append(j))
    assert dictate.ready(jobs, Settings(model="small"))["ready"] and loads == [jobs]       # its model loads meanwhile
    assert jobs.ends == ["start"]                         # and a running lecture stops after its batch in hand


def test_the_window_lets_its_own_page_use_the_microphone_as_webview2_asks(monkeypatch):
    # reviewer, in a real WebView2 window: PermissionRequested gives the origin only ("file:///"), never the page's
    # path, so a check of the asking address alone always turned the mic down. The page the window shows (its
    # Source) is checked instead; checked again in a real window afterwards (the page's getUserMedia went through)
    import sys

    from studia import app

    state = types.SimpleNamespace(Allow="allow", Deny="deny")
    core = types.ModuleType("Microsoft.Web.WebView2.Core")
    core.CoreWebView2PermissionState = state
    for name in ("Microsoft", "Microsoft.Web", "Microsoft.Web.WebView2"):
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setitem(sys.modules, "Microsoft.Web.WebView2.Core", core)

    def ask(kind, uri, page):
        args = types.SimpleNamespace(PermissionKind=kind, Uri=uri, State=None, SavesInProfile=True)
        app._on_permission(types.SimpleNamespace(Source=page), args)
        return args.State

    own = (app.WEB / "index.html").as_uri()
    assert ask("Microphone", "file:///", own) == "allow"
    assert ask("Microphone", "file:///", own + "#chat") == "allow"
    assert ask("Microphone", "file:///", "file:///C:/elsewhere/web/index.html") == "deny"   # another file shown
    assert ask("Microphone", "null", own) == "deny"                   # a drawing's sandboxed frame (an opaque origin)
    assert ask("Camera", "file:///", own) == "deny" and ask("ClipboardRead", "file:///", own) == "allow"
    broken = types.SimpleNamespace(PermissionKind="Microphone", Uri="file:///", State=None, SavesInProfile=True)
    app._on_permission(object(), broken)                             # the page shown not known: no microphone
    assert broken.State == "deny"

