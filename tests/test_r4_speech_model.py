"""5.0 round 4 (owner): "while transcribing, make sure the model the user selected is definitely the one used". Each lecture
is transcribed with the model chosen when it starts (a new choice never mixed into a lecture half done, the earlier
model let go of), a half-done lecture's checkpoint is its model's own, Settings refuse a model that doesn't exist and say
when the lecture being transcribed keeps the one it started with."""

import datetime as dt
import time
import types

import numpy as np
import pytest

from studia import jobs as jobs_mod
from studia.config import Settings
from studia.domain import Course, Recording, Segment, Transcript
from studia.library import Library


def wait_for(cond, timeout=30.0):      # (a loaded PC: other tests run beside these)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class ModelEngine:
    """A fake engine that remembers which model it was made for (services._make_engine passes settings.model)."""

    def __init__(self, model):
        self.model_name, self.loaded, self.unloaded, self.used = model, True, False, False

    def ensure_model(self, progress, cancel=None):
        progress("model-load", 1.0, "ready")

    def unload(self):
        self.unloaded = True

    def transcribe(self, audio, progress, cancel, meta):
        self.used = True
        progress("transcribe", 0.5, "half")
        return Transcript(delivery_id=meta["delivery_id"], segments=[Segment(0, 1, "hi", "en", 0.9)], duration_s=1,
                          speech_s=1, language_seconds={"en": 1}, model=self.model_name, device="cpu", engine_version="t",
                          created_at="2026-12-15T10:00:00", meta=dict(meta, quality={}))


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
    settings = Settings(output_dir=str(tmp_path / "out"), parallel_downloads=1, capture_slides=False, model="small")
    made, events = [], []

    def factory(s):
        made.append(ModelEngine(s.model))
        return made[-1]
    m = jobs_mod.JobManager(lib, FakeSync(), lambda: settings, factory, events.append, lambda did: {}, lambda *a: [])
    return types.SimpleNamespace(jm=m, settings=settings, made=made, events=events, lib=lib)


def finals(events, did):
    return [e for e in events if e.get("type") == "job" and e.get("id") == did and e.get("final")]


def test_each_lecture_is_transcribed_with_the_model_chosen_then_and_a_new_choice_is_never_mixed_with_the_old(jm):
    jm.jm.enqueue(["r1"])
    assert wait_for(lambda: finals(jm.events, "r1"))
    assert {e.model_name for e in jm.made} == {"small"}                 # (the speech search makes one too: the same)
    assert finals(jm.events, "r1")[0]["model"] == "small"
    first = [e for e in jm.made if e.used]
    jm.settings.model = "large-v3-turbo"                 # chosen in Settings → Lectures afterwards
    jm.jm.enqueue(["r2"])
    assert wait_for(lambda: finals(jm.events, "r2"))
    assert finals(jm.events, "r2")[0]["model"] == "large-v3-turbo"
    used = [e for e in jm.made if e.used]
    assert [e.model_name for e in used] == ["small", "large-v3-turbo"] and first[0].unloaded   # the earlier one let go
    assert {e.model_name for e in jm.made} == {"small", "large-v3-turbo"}                       # never another one


def test_the_checkpoint_of_a_half_done_lecture_is_the_models_own():
    from studia.engine.transcriber import Engine
    from studia.engine.core import Unit

    audio = np.zeros(16000 * 3, dtype=np.float32)
    units = [Unit(0, 16000)]
    a = Engine("small", "cpu")._checkpoint("r1", audio, units, 1.0)
    b = Engine("large-v3-turbo", "cpu")._checkpoint("r1", audio, units, 1.0)
    assert a is not None and b is not None and a.key != b.key        # another model's passages are never taken over


def test_settings_refuse_an_unknown_model_and_say_when_a_running_lecture_keeps_the_one_it_started_with():
    from studia.api import Api
    from studia.services import Services

    api = Api(Services())
    api._push = lambda e: None
    api._system_info = lambda: None
    r = api.update_settings({"model": "whisper-tiny-made-up"})
    assert not r["ok"] and "whisper-tiny-made-up" in r["error"]
    assert api._s.settings.model != "whisper-tiny-made-up"
    api._s.jobs.snapshot = lambda: [{"id": "r1", "stage": "transcribing", "model": "large-v3-turbo"}]
    r = api.update_settings({"model": "small"})
    assert r["ok"] and r["settings"]["model"] == "small"
    assert r["note"] == "The lecture being transcribed now finishes with Fast & accurate. The next ones use Small."
    api._s.jobs.snapshot = lambda: []
    assert "note" not in api.update_settings({"model": "small"})


def test_a_settings_file_naming_a_model_it_doesnt_know_uses_the_default_and_says_so():
    # reviewer: an old or hand-edited settings.json with an unknown model made every lecture fail with "Unknown model"
    import json

    from studia import config
    from studia.paths import settings_path

    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"model": "whisper-made-up", "device": "cpu"}), encoding="utf-8")
    s = config.load_settings()
    assert s.model == Settings().model == "large-v3-turbo" and s.device == "cpu"
    assert config.replaced_model() == "whisper-made-up"
    from studia.services import Services

    notes = Services().notes
    assert any("isn't one IEUStudia knows, so it uses Fast & accurate" in n for n in notes)
    path.write_text(json.dumps({"model": "small"}), encoding="utf-8")
    assert config.load_settings().model == "small" and config.replaced_model() == ""       # a known one: as it is


# ------------------------------------------------------------------ 2. the page's calls and the window's thread
