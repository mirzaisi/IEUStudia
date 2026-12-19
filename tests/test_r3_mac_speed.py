"""A Mac's lectures (5.0.2, the owner: always the GPU, Fast & accurate, never Small on its own). The speed is measured
from the engine's own batches, logged and shown in the jobs pane, also after a lecture goes on from its checkpoint; a
lecture slower than its own length on the GPU says once what helps, and nothing stops or switches. A GPU that fails
stops the lecture, whose card then offers the processor once; one that stops mid-way is handled as an NVIDIA card's
(a fresh engine on the GPU, from the checkpoint). All with fakes: no real engine, no real Mac."""

import logging
import types

import numpy as np
import pytest

from studia import jobs as jobs_mod
from studia.engine import models
from test_jobs import FakeEngine, env, finals, wait_for  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.mac_gpu        # (fakes the Mac's GPU check itself: conftest.no_real_mac_gpu stays out)


# ------------------------------------------------------------------ 1. the speed (JobManager._pace)
def manager():
    return types.SimpleNamespace(log=logging.getLogger("studia.test"))


def job(**kw):
    return jobs_mod.Job(id="r1", title="x", **kw)


def pace(me, j, ran, elapsed, length=3600.0, device="mps", model="large-v3-turbo"):
    engine = types.SimpleNamespace(model_name=model, device=device)
    return jobs_mod.JobManager._pace(me, j, engine, length, ran, elapsed)


SLOW = "This Mac is transcribing slower than the lecture plays"


def test_the_speed_is_measured_everywhere_and_nothing_stops_on_a_mac(monkeypatch):
    me = manager()
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: False)
    j = job()
    pace(me, j, 0.1, 1000.0)                                    # 360 s of a 1-hour lecture in 1000 s: 0.36x
    assert j.speed == pytest.approx(0.36) and j.view()["speed"] == 0.36 and not j.notes
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    j = job()
    assert pace(me, j, 0.1, 1000.0) is None                     # (5.0.1 raised TooSlow here and switched to Small)
    assert j.speed == pytest.approx(0.36)
    assert not hasattr(jobs_mod, "TooSlow")


def test_a_lecture_slower_than_itself_on_the_gpu_says_once_what_helps(monkeypatch, caplog):
    me = manager()
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    j = job()
    pace(me, j, 0.04, 1000.0)                                   # 144 s of audio: too early to judge
    assert not j.notes and not j.pace_told
    with caplog.at_level(logging.INFO, logger="studia.test"):
        pace(me, j, 0.1, 1000.0)
    assert "Mac speed: large-v3-turbo on mps, 0.36 s of audio a second" in caplog.text
    assert len(j.notes) == 1 and j.notes[0].startswith(SLOW) and "(0.4× real time)" in j.notes[0]
    assert "Plug in the charger" in j.notes[0] and "MacBook Air" in j.notes[0]
    j.pace_told = False                                         # a second run (a fresh engine): logged again, said once
    pace(me, j, 0.2, 2000.0)
    assert len(j.notes) == 1
    for kw in ({"device": "cpu"}, {}):                          # the processor (asked for), and a GPU faster than 1x
        j = job()
        pace(me, j, 0.1, 1000.0 if kw else 100.0, **kw)
        assert not j.notes
    j = job(paused_s=900.0)                                     # 900 s of it paused (pace_paused 0): no work
    pace(me, j, 0.1, 1000.0)
    assert j.speed == pytest.approx(3.6) and not j.notes


def test_a_lecture_that_slows_down_later_still_says_so(monkeypatch, caplog):
    """The speed is logged once per run, but checked after every batch: a MacBook Air fast at first and slower than
    the lecture later (it warms up) still says what helps, once."""
    me = manager()
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    j = job()
    with caplog.at_level(logging.INFO, logger="studia.test"):
        pace(me, j, 0.1, 100.0)                                 # 360 s in 100 s: 3.6x, fine
        assert j.pace_told and not j.notes
        pace(me, j, 0.5, 2000.0)                                # 1800 s in 2000 s: 0.9x now
        pace(me, j, 0.6, 2600.0)
    assert caplog.text.count("Mac speed:") == 1
    assert len(j.notes) == 1 and j.notes[0].startswith(SLOW) and "(0.9× real time)" in j.notes[0]


def test_the_speed_is_logged_once_per_run(monkeypatch, caplog):
    me = manager()
    monkeypatch.setattr(jobs_mod, "_on_mac", lambda: True)
    j = job()
    with caplog.at_level(logging.INFO, logger="studia.test"):
        pace(me, j, 0.1, 100.0)
        pace(me, j, 0.2, 200.0)
    assert caplog.text.count("Mac speed:") == 1 and j.speed == pytest.approx(3.6)


def test_after_a_checkpoint_the_speed_counts_only_what_this_run_did_of_the_whole_lecture():
    """A lecture that went on from its checkpoint with half of it done: the engine used to tell the share of what was
    left (1.0 at the end of the run), so the speed counted the whole lecture's length for half of its work."""
    from studia.engine import transcriber as tr
    from studia.engine.core import Decoded, Unit
    from test_engine_pipeline import FakeDecoder

    sr = tr.SR
    units = [Unit(k * sr, k * sr + 2 * sr) for k in range(8)]     # 8 passages of the same length
    order = tr.sort_by_duration(units, range(8))

    class Resume:                                # stopped after one batch of 4 on the processor
        key = "k"

        def load(self):
            idx = order[:4]
            return [(idx, [[Decoded("en", f"Passage {units[j].start // sr} en.", -0.1, 0.0, 1.2, 6)] for j in idx],
                     [None] * 4, 4)]

        start = add = lambda self, *a: None
        close = lambda self: None              # noqa: E731

    e = tr.Engine("small", languages=("en",))
    e._device, e._decoder = "cpu", FakeDecoder()
    told = []
    e._mine.pace = lambda ran, elapsed: told.append(ran)
    e._decode_units(np.zeros(sr, dtype=np.float32), units, lambda *a: None, None, resume=Resume())
    assert e.resumed_passages == 4 and told == [pytest.approx(0.5)]        # half the lecture, not "all of what was left"
    j = job()
    jobs_mod.JobManager._pace(manager(), j, types.SimpleNamespace(model_name="small", device="cpu"), 3600.0, told[0],
                              900.0)
    assert j.speed == pytest.approx(2.0)                        # 1800 s of the lecture in 900 s


# ------------------------------------------------------------------ 2. whole lectures through the jobs (fakes)
class MacEngine(FakeEngine):
    """Engine.ensure_model on a Mac, as it goes: on the GPU ("mps") unless ``device_pref`` is "cpu"; ``state["broken"]``:
    the GPU can't load it (models.MacGpuFailed); ``state["stops"]``: that many runs on the GPU stop mid-way. ``loads``
    says where each load went."""
    model_name = "large-v3-turbo"

    def __init__(self, settings, loads, state):
        super().__init__()
        self.device_pref, self.loads, self.state = settings.device, loads, state
        self.loaded, self.device, self.gpu_error, self.device_info = False, "", "", {}

    def ensure_model(self, progress, cancel=None):
        if self.loaded:
            return
        progress("model-load", 0.0, "Loading the speech model")
        if self.device_pref != "cpu" and self.state.get("broken"):
            self.loads.append("failed")
            raise models.MacGpuFailed("Your Mac's graphics processor couldn't load the speech model (Metal). Close "
                                      "other apps or restart your Mac, then transcribe the lecture again.")
        self.device = "cpu" if self.device_pref == "cpu" else "mps"
        self.loads.append(self.device)
        self.loaded, self.device_info = True, {"device": self.device}
        progress("model-load", 1.0, "ready")

    def unload(self):
        self.loaded, self.device = False, ""

    def transcribe(self, audio, progress, cancel, meta):
        hold = self.state.get("hold")                # (a slow lecture: until the test lets it go, or it is cancelled)
        while hold is not None and not hold.wait(0.05):
            if cancel.is_set():
                from studia.cancel import Cancelled
                raise Cancelled()
        if self.device == "mps" and self.state.get("stops"):
            self.state["stops"] -= 1
            from studia.engine.mlx_decoder import MlxError      # (MLX's failure on the GPU; nothing else counts)

            raise MlxError(self.state.get("stop_error") or "MPSCommandBuffer error: Internal Error (0000000e)")
        return super().transcribe(audio, progress, cancel, meta)


@pytest.fixture
def mac_jobs(env, monkeypatch):
    monkeypatch.setattr(models, "model_is_downloaded", lambda m, **k: False)       # (nothing loaded ahead)

    def make(**state):
        jm, loads = env["make"](), []
        jm.engine_factory = lambda s: MacEngine(s, loads, state)
        return jm, loads, state
    return make


def _one(env, jm, did="r1", **kw):
    before = len(finals(env["events"], did))
    jm.enqueue([did], **kw)
    assert wait_for(lambda: len(finals(env["events"], did)) > before)
    return finals(env["events"], did)[-1]


def test_a_gpu_that_cant_stops_the_lecture_and_its_card_offers_the_processor_once(env, mac_jobs):
    jm, loads, state = mac_jobs(broken=True)
    end = _one(env, jm)
    assert end["stage"] == "failed" and end["cpu_offer"] is True
    assert end["error"].startswith("Your Mac's graphics processor couldn't load the speech model")
    assert loads == ["failed"] and env["lib"].get_recording("r1").status == "failed"
    # "Transcribe on the processor (slow)": this lecture once on the processor, with the same model; Settings stay
    end = _one(env, jm, cpu=True)
    assert end["stage"] == "done" and end["device"] == "cpu" and end["model"] == "large-v3-turbo"
    assert loads == ["failed", "cpu"] and jm.settings().device == "auto" and jm.settings().model == "large-v3-turbo"
    # the next lecture tries the GPU again (nothing remembered, no processor on its own)
    end = _one(env, jm, "r2")
    assert end["stage"] == "failed" and end["cpu_offer"] and loads == ["failed", "cpu", "failed"]
    state["broken"] = False
    end = _one(env, jm, "r2")
    assert end["stage"] == "done" and end["device"] == "mps" and not end["cpu_offer"]


def _offers(env, jm):
    """What the course page shows after a reload: each recording's processor offer (views.all_course_views)."""
    from studia import views

    return {r["id"]: r["cpu_offer"] for c in views.all_course_views(env["lib"], jm.settings(), jm.snapshot())
            for d in c["days"] for r in d["recordings"]}


def test_the_processor_offer_and_the_processor_run_outlast_a_restart(env, mac_jobs):
    import json
    import threading

    jm, loads, state = mac_jobs(broken=True)
    assert _one(env, jm)["cpu_offer"] is True
    assert jobs_mod.cpu_offer_ids(env["lib"]) == {"r1"} and _offers(env, jm)["r1"] is True    # the page reloaded
    # "Transcribe on the processor", and IEUStudia closes while it runs: the next start goes on on the processor
    state["hold"] = threading.Event()
    assert jm.enqueue(["r1"], cpu=True) == 1
    assert wait_for(lambda: jm.job("r1") is not None and jm.job("r1").stage == "transcribing")
    assert _offers(env, jm)["r1"] is False                     # (being transcribed: no offer on its card)
    assert json.loads(env["lib"].get_meta(jobs_mod.QUEUE_CPU_KEY)) == ["r1"]
    jm.shutdown()
    assert wait_for(lambda: not jm.busy())
    assert json.loads(env["lib"].get_meta(jobs_mod.QUEUE_KEY)) == ["r1"]           # (still a plain list of ids)
    assert json.loads(env["lib"].get_meta(jobs_mod.QUEUE_CPU_KEY)) == ["r1"]
    env["lib"].reset_interrupted()
    again, loads2, _ = mac_jobs(broken=True)                   # the next start; the GPU still can't
    before = len(finals(env["events"], "r1"))
    assert again.leftover() == ["r1"] and again.resume_leftover() == 1
    assert wait_for(lambda: len(finals(env["events"], "r1")) > before)
    end = finals(env["events"], "r1")[-1]
    assert end["stage"] == "done" and loads2 == ["cpu"] and again.settings().device == "auto"
    assert jobs_mod.cpu_offer_ids(env["lib"]) == set() and _offers(env, again)["r1"] is False
    assert json.loads(env["lib"].get_meta(jobs_mod.QUEUE_CPU_KEY)) == []
    # a lecture that fails otherwise takes the offer away too
    again._keep_cpu_offer("r1", True)
    assert jobs_mod.cpu_offer_ids(env["lib"]) == {"r1"}
    again._keep_cpu_offer("r1", False)
    assert jobs_mod.cpu_offer_ids(env["lib"]) == set()


def test_a_queue_stored_by_an_earlier_version_goes_on_as_before(env, mac_jobs):
    import json

    env["lib"].set_meta(jobs_mod.QUEUE_KEY, json.dumps(["r1"]))  # (5.0.1: no processor list)
    jm, loads, _ = mac_jobs()
    assert jm.leftover() == ["r1"] and jm.resume_leftover() == 1
    assert wait_for(lambda: finals(env["events"], "r1"))
    assert finals(env["events"], "r1")[-1]["device"] == "mps" and loads == ["mps"]


def test_asking_for_the_processor_for_a_lecture_still_waiting_counts(env, mac_jobs):
    import threading

    from test_jobs import _more

    _more(env, ["r3"])
    jm, loads, state = mac_jobs()
    state["hold"] = threading.Event()
    jm.enqueue(["r1", "r3"])
    assert wait_for(lambda: any(jm.job(i) is not None and jm.job(i).stage == "transcribing" for i in ("r1", "r3")))
    waiting = next(i for i in ("r1", "r3") if jm.job(i).where != "run")
    assert jm.enqueue([waiting], cpu=True) == 1 and jm.job(waiting).cpu      # (the toast says it goes there)
    assert jm.enqueue([waiting], cpu=True) == 0                              # already so: nothing new
    jm.cancel(None)
    assert wait_for(lambda: not jm.busy())


def test_a_mac_gpu_that_stops_mid_lecture_goes_on_with_a_fresh_engine_on_the_gpu(env, mac_jobs):
    """As an NVIDIA card's: the engine goes, a fresh one loads (on the GPU again: never the processor on its own) and
    the lecture goes on from its checkpoint."""
    jm, loads, state = mac_jobs(stops=1)
    end = _one(env, jm)
    assert end["stage"] == "done" and end["device"] == "mps" and loads == ["mps", "mps"]
    assert not jm._card_stopped and not end["notes"]


def test_a_mac_gpu_that_stops_again_ends_in_plain_words_and_the_processor_offer(env, mac_jobs):
    jm, loads, state = mac_jobs(stops=2)
    end = _one(env, jm)
    assert end["stage"] == "failed" and end["cpu_offer"] is True and loads == ["mps", "mps"]
    assert end["error"].startswith("Your Mac's graphics processor stopped while this lecture was transcribed")
    assert "MPSCommandBuffer" not in end["error"] and not jm._card_stopped
    end = _one(env, jm, cpu=True)
    assert end["stage"] == "done" and end["device"] == "cpu"


FIT_NOTE = "Maximum accuracy didn't fit in this Mac's memory, so Fast & accurate transcribed this lecture."


def test_maximum_accuracy_that_runs_out_of_memory_mid_lecture_goes_on_as_fast_and_accurate(env, monkeypatch):
    """As at its load (Engine._mac_again): the second try is Turbo, said in the lecture's note; Settings stay."""
    monkeypatch.setattr(models, "model_is_downloaded", lambda m, **k: False)
    jm, loads, made = env["make"](model="large-v3"), [], []
    state = {"stops": 1, "stop_error": "out of memory: [metal::malloc] Attempting to allocate 2147483648 bytes"}

    def engine(s):
        e = MacEngine(s, loads, state)
        e.model_name = s.model
        made.append(s.model)
        return e
    jm.engine_factory = engine
    end = _one(env, jm)
    assert end["stage"] == "done" and end["device"] == "mps" and end["model"] == "large-v3-turbo"
    assert made[-1] == "large-v3-turbo" and made.count("large-v3-turbo") == 1 and loads == ["mps", "mps"]
    assert end["notes"] == [FIT_NOTE] and jm.settings().model == "large-v3"
    # not about memory: the same model again (a fresh engine), nothing said
    made.clear()
    state.update(stops=1, stop_error="")
    end = _one(env, jm, "r2")
    assert end["stage"] == "done" and end["model"] == "large-v3" and set(made) == {"large-v3"}
    assert not end["notes"] and loads == ["mps"] * 4


def test_fast_and_accurate_that_runs_out_of_memory_mid_lecture_is_tried_once_more_as_it_is(env, mac_jobs):
    jm, loads, state = mac_jobs(stops=2, stop_error="out of memory: [METAL] Insufficient Memory")
    end = _one(env, jm)
    assert end["stage"] == "failed" and end["cpu_offer"] is True and loads == ["mps", "mps"]
    assert end["error"].startswith("Your Mac's graphics processor ran out of memory") and not end["notes"]


def test_an_imported_file_the_gpu_couldnt_transcribe_offers_the_processor_too(env, mac_jobs, tmp_path):
    from studia.api import Api

    f = tmp_path / "talk.m4a"
    f.write_text("loud")                            # (the fake decoder reads it)
    jm, loads, state = mac_jobs(broken=True)
    did = jm.enqueue_local(f)
    assert did.startswith(jobs_mod.LOCAL_PREFIX) and jm.local_path(did) == f
    assert wait_for(lambda: finals(env["events"], did))
    end = finals(env["events"], did)[-1]
    assert end["stage"] == "failed" and end["local"] and end["cpu_offer"] is True and loads == ["failed"]
    # its toast's (and the jobs pane's) "Transcribe on the processor (slow)": the api the pane calls, with its id
    me = types.SimpleNamespace(_s=types.SimpleNamespace(lib=env["lib"], jobs=jm),
                               _courses_dirty=types.SimpleNamespace(set=lambda: None), _push=lambda e: None)
    assert Api.transcribe.__wrapped__(me, [did], True) == {"ok": True, "queued": 1}
    assert wait_for(lambda: len(finals(env["events"], did)) > 1)
    end = finals(env["events"], did)[-1]
    assert end["stage"] == "done" and end["device"] == "cpu" and loads == ["failed", "cpu"]
    assert jm.settings().device == "auto"
    assert Api.transcribe.__wrapped__(me, ["local-unknown"], True) == {"ok": True, "queued": 0}    # (not this session's)


def test_the_page_offers_the_processor_for_an_imported_file_that_failed_on_the_gpu():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "src" / "studia" / "web" / "app.js").read_text(encoding="utf-8")
    toast = js[js.index("} else if (e.final && e.local) {"):]
    toast = toast[:toast.index("function onAi(")]
    assert 'e.stage === "failed" && e.cpu_offer ?' in toast and 'act: "tx-cpu", data: { id: e.id }' in toast
    assert '"local", "cpu_offer",' in js                                      # (kept for the jobs pane's list)
    pane = js[js.index("function qpDoneHTML()"):js.index("function qpFinToggle(")]
    assert 'x.local && x.stage === "failed" && x.cpu_offer ?' in pane and 'data-act="tx-cpu"' in pane


def test_the_api_queues_a_lecture_once_on_the_processor():
    from studia.api import Api

    asked = []
    me = types.SimpleNamespace(_s=types.SimpleNamespace(
        lib=types.SimpleNamespace(get_recording=lambda i: types.SimpleNamespace(live=False)),
        jobs=types.SimpleNamespace(enqueue=lambda ids, **kw: asked.append((ids, kw)) or len(ids),
                                   queue_event=lambda: {}),
    ), _courses_dirty=types.SimpleNamespace(set=lambda: None), _push=lambda e: None)
    assert Api.transcribe.__wrapped__(me, ["r1"], True) == {"ok": True, "queued": 1}
    assert Api.transcribe.__wrapped__(me, ["r2"]) == {"ok": True, "queued": 1}
    assert asked == [(["r1"], {"cpu": True}), (["r2"], {})]


def test_an_engine_that_cant_be_told_its_pace_is_used_as_before():
    assert not jobs_mod._takes_pace(FakeEngine().transcribe)
    assert jobs_mod._takes_pace(lambda audio, progress, cancel, meta, pace=None: None)
    assert jobs_mod._takes_pace(lambda audio, progress, cancel=None, meta=None, **kw: None)     # (the stub engine)
