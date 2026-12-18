"""5.0.1, the Mac (owner: "it's unusable on Mac now"; a tester's M3: Turbo on the processor took 3 h 22 min for a
65-minute lecture, Small about 8 minutes). A lecture going much slower than its own length with a model other than
Small stops and is transcribed with Small (once), which then becomes the model and is remembered on that Mac; the
speed is measured from the engine's own batches, logged, and shown in the jobs pane. All with fakes: no real engine,
no real Mac."""

import datetime as dt
import logging
import sys
import time
import types

import numpy as np
import pytest

from studia import hardware
from studia import jobs as jobs_mod
from studia.config import Settings
from studia.domain import Course, Recording, Segment, Transcript
from studia.library import Library

pytestmark = pytest.mark.mac_gpu        # (fakes the Mac's GPU check itself: conftest.no_real_mac_gpu stays out)


def wait_for(cond, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


# ------------------------------------------------------------------ 1. the guard itself (JobManager._pace)
def manager():
    told = []
    me = types.SimpleNamespace(log=logging.getLogger("studia.test"), emit=told.append)
    return me, told


def job(**kw):
    return jobs_mod.Job(id="r1", title="x", **kw)


def pace(me, j, model, ran, elapsed, length=3600.0, device="mps"):
    engine = types.SimpleNamespace(model_name=model, device=device)
    return jobs_mod.JobManager._pace(me, j, engine, length, ran, elapsed)


def test_the_speed_is_measured_everywhere_and_only_a_mac_stops_a_slow_lecture(monkeypatch):
    me, _ = manager()
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: False)
    j = job()
    pace(me, j, "large-v3-turbo", 0.1, 1000.0)                  # 360 s of a 1-hour lecture in 1000 s: 0.36x
    assert j.speed == pytest.approx(0.36)
    assert j.view()["speed"] == 0.36                            # (the jobs pane shows it while transcribing)
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    with pytest.raises(jobs_mod.TooSlow) as got:
        pace(me, job(), "large-v3-turbo", 0.1, 1000.0)
    assert got.value.model == "large-v3-turbo" and got.value.device == "mps"
    assert got.value.speed == pytest.approx(0.36) and got.value.projected_s == pytest.approx(10000.0)


def test_the_guard_waits_for_the_first_minutes_and_leaves_small_and_a_lecture_near_its_end_alone(monkeypatch, caplog):
    me, _ = manager()
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    pace(me, job(), "large-v3-turbo", 0.04, 1000.0)                # 144 s of audio: too early to judge
    pace(me, job(), "large-v3-turbo", 0.1, 400.0)                  # 4000 s for 3600 s: slower than 1x, under 1.5x
    with caplog.at_level(logging.INFO, logger="studia.test"):
        pace(me, job(), "small", 0.1, 1000.0)                      # Small itself: nothing to go on with
    assert "Mac speed: small on mps, 0.36 s of audio a second" in caplog.text
    pace(me, job(), "large-v3-turbo", 0.85, 9000.0)                # nearly done: finishing costs less
    pace(me, job(switched=True), "large-v3-turbo", 0.1, 1000.0)    # once per lecture
    j = job(paused_s=900.0)                                        # 900 s of it paused (pace_paused 0): no work
    pace(me, j, "large-v3-turbo", 0.1, 1000.0)
    assert j.speed == pytest.approx(3.6)


def test_a_slow_check_is_made_once_per_run(monkeypatch, caplog):
    me, _ = manager()
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    j = job()
    with caplog.at_level(logging.INFO, logger="studia.test"):
        pace(me, j, "small", 0.1, 100.0)
        pace(me, j, "small", 0.2, 200.0)
    assert caplog.text.count("Mac speed:") == 1 and j.speed == pytest.approx(3.6)


# ------------------------------------------------------------------ 2. what it remembers (hardware)
@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(hardware.platform, "mac_ver", lambda: ("15.2", ("", "", ""), "arm64"))
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(
        __version__="4.9.3", get_supported_compute_types=lambda d: ["float16"]))
    from studia.engine import models

    models.mps_available.cache_clear()
    monkeypatch.setattr(models.platform, "machine", lambda: "arm64")
    yield
    models.mps_available.cache_clear()


FACTS = {"windows": {"x64": True, "build": 99999, "linux": True, "mac": True}, "cpu": {"avx": True, "avx2": True},
         "gpu": {"present": False}, "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "/Users/x"},
         "webview2": True}


def test_a_model_too_slow_on_this_mac_is_remembered_and_the_setup_says_so(mac, monkeypatch):
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])
    assert hardware.mac_too_slow() == {}
    hardware.remember_mac_too_slow("large-v3-turbo", "mps", 0.42)
    assert hardware.mac_too_slow()["large-v3-turbo"]["speed"] == 0.42
    a = hardware.assess(FACTS)
    assert a["recommended_model"] == "small"
    assert any("Fast & accurate transcribed slower than the lecture itself, so IEUStudia uses Small" in w
               for w in a["warnings"])
    assert a["models"]["large-v3-turbo"]["ok"]                            # still selectable
    assert a["models"]["large-v3-turbo"]["note"] == "Too slow on this Mac when tried, so Small is used."
    assert a["models"]["large-v3"]["note"].startswith("May be slow on a Mac")
    # macOS (or CTranslate2) updated: measured again, not remembered
    monkeypatch.setattr(hardware.platform, "mac_ver", lambda: ("15.3", ("", "", ""), "arm64"))
    assert hardware.mac_too_slow() == {}


def test_nothing_is_remembered_off_a_mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    hardware.remember_mac_too_slow("large-v3-turbo", "cpu", 0.3)
    assert hardware.mac_too_slow() == {}


# ------------------------------------------------------------------ 3. a whole lecture through the jobs (fakes)
class PacedEngine:
    """A fake engine on a Mac's GPU: a model other than Small goes at 0.2x real time."""

    def __init__(self, model):
        self.model_name, self.loaded, self.unloaded, self.used, self.device = model, True, False, False, "mps"

    def ensure_model(self, progress, cancel=None):
        progress("model-load", 1.0, "ready")

    def unload(self):
        self.unloaded = True

    def transcribe(self, audio, progress, cancel, meta, speech=None, pace=None):
        self.used = True
        length = len(audio) / 16000
        if pace is not None:
            pace(0.5, 2.5 * length if self.model_name != "small" else 0.05 * length)
        progress("transcribe", 0.5, "half")
        return Transcript(delivery_id=meta["delivery_id"], segments=[Segment(0, 1, "hi", "en", 0.9)], duration_s=length,
                          speech_s=1, language_seconds={"en": 1}, model=self.model_name, device="mps",
                          engine_version="t", created_at="2026-12-18T10:00:00", meta=dict(meta, quality={}))


class FakePanopto:
    def __init__(self, session):
        pass

    def delivery_info(self, did):
        return {"Delivery": {"Duration": 60.0, "SessionName": "x"}}

    def media_sources(self, did, info):
        from studia.panopto import MediaSource

        return [MediaSource("audio_podcast", "https://x/loud")]

    def screen_sources(self, info):
        return []

    def has_sound(self, src):
        return None

    def download(self, src, dest, progress, cancel=None, prefer="audio"):
        dest.write_text("loud")
        progress(10, 10)
        return dest


class FakeSync:
    def worker_session(self):
        return object()

    def absorb(self, s):
        pass

    def ensure_panopto(self, cid=None):
        pass


@pytest.fixture
def jm(tmp_path, monkeypatch):
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="t", code="EEE 215", name="n")])
    lib.merge_recordings("c", [Recording(delivery_id=d, course_id="c", folder_id="f", folder_path="", name=d,
                                         start=dt.datetime(2026, 10, 13, 11, i), duration_s=2400, viewer_url="u")
                               for i, d in enumerate(["r1", "r2"])], first_sync=True)
    monkeypatch.setattr(jobs_mod, "Panopto", FakePanopto)
    monkeypatch.setattr(jobs_mod, "_memory_gb", lambda: 8.0)
    monkeypatch.setattr(jobs_mod, "decode_audio", lambda p, cancel=None: np.full(16000, 0.5, dtype=np.float32))
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    monkeypatch.setattr(jobs_mod, "MAC_GUARD_AFTER_S", 0.1)          # (a 1-second fake lecture)
    remembered = []
    monkeypatch.setattr(hardware, "remember_mac_too_slow", lambda *a: remembered.append(a))
    monkeypatch.setattr(hardware, "mac_too_slow", lambda: {"large-v3-turbo": {"speed": 0.25}})
    settings = Settings(output_dir=str(tmp_path / "out"), parallel_downloads=1, capture_slides=False,
                        model="large-v3-turbo")
    made, events = [], []

    def factory(s):
        made.append(PacedEngine(s.model))
        return made[-1]
    m = jobs_mod.JobManager(lib, FakeSync(), lambda: settings, factory, events.append, lambda did: {}, lambda *a: [])
    m.choose_model = lambda model: setattr(settings, "model", model)
    return types.SimpleNamespace(jm=m, settings=settings, made=made, events=events, lib=lib, remembered=remembered)


def finals(events, did):
    return [e for e in events if e.get("type") == "job" and e.get("id") == did and e.get("final")]


def test_a_lecture_too_slow_with_turbo_on_a_mac_is_finished_with_small_and_small_becomes_the_model(jm):
    jm.jm.enqueue(["r1"])
    assert wait_for(lambda: finals(jm.events, "r1"))
    end = finals(jm.events, "r1")[0]
    assert end["stage"] == "done" and end["model"] == "small"
    used = [e for e in jm.made if e.used]
    assert [e.model_name for e in used] == ["large-v3-turbo", "small"] and used[0].unloaded
    assert jm.settings.model == "small"                                  # Small is the model now
    assert jm.remembered == [("large-v3-turbo", "mps", pytest.approx(0.2))]
    said = "Fast & accurate was going slower than the lecture itself on this Mac (0.2× real time)"
    toasts = [e for e in jm.events if e.get("type") == "toast" and said in e["message"]]
    assert len(toasts) == 1 and "Small is now the speech model in Settings" in toasts[0]["message"]
    assert any(said in n for n in end["notes"])                          # the jobs pane
    assert [w["code"] for w in jm.lib.warnings("r1")] == ["mac_slow"]   # the lecture's own note
    assert [e for e in jm.events if e.get("type") == "settings"] == [
        {"type": "settings", "patch": {"model": "small"}, "slow": {"large-v3-turbo": {"speed": 0.25}}}]
    # the next lecture: Small from the start, nothing switched or said again
    jm.jm.enqueue(["r2"])
    assert wait_for(lambda: finals(jm.events, "r2"))
    assert finals(jm.events, "r2")[0]["model"] == "small" and len(jm.remembered) == 1
    assert len([e for e in jm.events if e.get("type") == "toast"]) == 1


def test_off_a_mac_a_slow_lecture_just_goes_on(jm, monkeypatch):
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: False)
    jm.jm.enqueue(["r1"])
    assert wait_for(lambda: finals(jm.events, "r1"))
    assert finals(jm.events, "r1")[0]["model"] == "large-v3-turbo" and jm.settings.model == "large-v3-turbo"
    assert not jm.remembered and jm.lib.warnings("r1") == []


def test_an_engine_that_cant_be_told_its_pace_is_used_as_before():
    assert jobs_mod._takes_pace(PacedEngine("small").transcribe)
    assert not jobs_mod._takes_pace(lambda audio, progress, cancel, meta: None)
    assert jobs_mod._takes_pace(lambda audio, progress, cancel=None, meta=None, **kw: None)     # (the stub engine)
