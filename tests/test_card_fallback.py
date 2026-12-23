"""The graphics card fails and the processor takes over: the next lecture really tries the card again, one failure
counts once, and a card that stops working in the middle of a batch doesn't fail the rest of it. A card whose memory
another program holds is waited for, and the queue pauses when it stays full."""

import dataclasses as dc
import threading
import time
from pathlib import Path

import pytest

from studia import hardware, local_llm
from studia import jobs as jobs_mod
from studia.engine.models import CardFull
from test_conn_run import _card_asked_afresh, _smi  # noqa: F401 - an autouse fixture
from test_jobs import FakeEngine, FakePanopto, env, finals, wait_for  # noqa: F401 - env is a fixture

GTX1650 = {"name,memory.total,driver_version,compute_cap": "NVIDIA GeForce GTX 1650, 4096, 566.36, 7.5"}
FELL_BACK = "The GPU could not be used, so transcription runs on the CPU (slower)."


class _Card(FakeEngine):
    """Engine.ensure_model as it goes: each load tries the graphics card first, and fails with the next of ``fails``
    ("": it works); the processor then takes over. ``loads``: where each load went."""
    model_name = "large-v3-turbo"

    def __init__(self, fails, loads, device_pref="auto"):
        super().__init__()
        self.fails, self.loads, self.device_pref = fails, loads, device_pref
        self.loaded, self.device, self.gpu_error, self.device_info = False, "", "", {}

    def ensure_model(self, progress, cancel=None):
        if self.loaded:
            return
        error = self.fails.pop(0) if self.fails else ""
        self.loads.append("cpu" if error else "cuda")
        self.loaded, self.device, self.gpu_error = True, "cpu" if error else "cuda", error
        self.device_info = {"device": self.device, **({"warning": FELL_BACK} if error else {})}
        progress("model-load", 1.0, "ready")

    def unload(self):
        self.loaded, self.device = False, ""


@pytest.fixture
def card(env, monkeypatch):
    """A JobManager whose every engine is a new _Card (as the app makes one), with no model loaded ahead."""
    _smi(monkeypatch, GTX1650)
    monkeypatch.setattr("studia.engine.models.model_is_downloaded", lambda m, **k: False)

    def make(fails, device_pref="auto"):
        jm = env["make"]()
        loads = []
        jm.engine_factory = lambda s: _Card(fails, loads, device_pref)
        return jm, loads

    yield make
    hardware.forget_card_failed()


def _both(env, jm):
    jm.enqueue(["r1", "r2"])
    assert wait_for(lambda: finals(env["events"], "r1") and finals(env["events"], "r2"))
    return {did: finals(env["events"], did)[0] for did in ("r1", "r2")}


def _record():
    return hardware._card_record(hardware._card_now())


@pytest.mark.parametrize("error", ["CUDA failed with error unknown error", "CUDA failed with error out of memory"])
def test_after_the_card_failed_once_the_next_lecture_tries_it_again(env, card, error):
    """3.3.0 kept the processor's engine: the second lecture never tried the card, and an unknown failure counted
    twice, so "IEUStudia uses the processor from now on" came after one failure (with a card that works)."""
    jm, loads = card([error])
    done = _both(env, jm)
    assert loads == ["cpu", "cuda"]                        # the second lecture loaded the model again, on the card
    assert sorted(e["device"] for e in done.values()) == ["cpu", "cuda"]
    assert not [e for e in env["events"] if e.get("type") == "toast"]
    assert _record() == {}                                 # the card worked again: nothing is remembered


def test_one_failure_counts_once_though_two_lectures_go_on_with_its_engine(env, monkeypatch):
    """The engine can't be let go while a study plan still uses it: the next lecture goes on with it."""
    from test_conn_run import _CardFails

    _smi(monkeypatch, GTX1650)
    env["state"]["engine"] = _CardFails("CUDA failed with error unknown error")    # loaded, and it stays so
    done = _both(env, env["make"]())
    for e in done.values():
        assert e["notes"] == ["Your graphics card couldn't run the speech model this time, so the processor "
                              "transcribed this lecture. The next lecture tries the card again."]
    assert not [e for e in env["events"] if e.get("type") == "toast"]
    assert _record()["count"] == 1 and hardware.card_failed() == {}
    hardware.forget_card_failed()


def test_a_card_that_cant_is_not_tried_again_on_automatic_but_is_when_chosen(env, card):
    cant = "CUDA failed with error no kernel image is available for execution on the device"
    jm, loads = card([cant, cant])
    _both(env, jm)
    assert loads == ["cpu"]                                # remembered at once: the processor's engine is kept
    assert hardware.card_failed()["count"] == 1
    hardware.forget_card_failed()
    env["events"].clear()
    jm, loads = card([cant, cant], device_pref="cuda")     # "Graphics card" in Settings: each lecture tries it first
    done = _both(env, jm)
    assert loads == ["cpu", "cpu"]
    assert all("so each lecture tries it first" in e["notes"][0] for e in done.values())


STOPPED = "CUDA failed with error unspecified launch failure"
STOPPED_NOTE = ("The graphics card stopped working during the batch (a driver update or reset can do this), so the "
                "processor transcribed this lecture. Close IEUStudia and open it again to use the card again.")


class _Stops(_Card):
    """The graphics card fails in the middle of a lecture of ``stop_on``. ``sticky`` (a driver reset, say): as with
    CUDA's sticky errors, the card then fails everything in this process, a fresh model's load too (Engine.ensure_model
    then loads on the processor); else it fails only that lecture's next run (``fault``: the card's words)."""

    def __init__(self, loads, state, stop_on, fault=STOPPED, sticky=True):
        super().__init__([], loads)
        self.state, self.stop_on, self.fault, self.sticky = state, stop_on, fault, sticky

    def ensure_model(self, progress, cancel=None):
        if not self.loaded and self.state.get("broken"):
            self.fails = [self.fault]
        super().ensure_model(progress, cancel)

    def transcribe(self, audio, progress, cancel, meta):
        did = meta["delivery_id"]
        if self.device == "cuda" and (did in self.state["stop_on"] or self.state.get("broken")):
            if not self.sticky:
                self.state["stop_on"].remove(did)
            self.state["broken"] = self.sticky
            raise RuntimeError(self.fault)
        return super().transcribe(audio, progress, cancel, meta)


def _stopping(env, monkeypatch, stop_on, **kw):
    """A JobManager whose every engine is a new _Stops (as the app makes one)."""
    _smi(monkeypatch, GTX1650)
    jm, loads, state = env["make"](), [], {"stop_on": list(stop_on)}
    jm.engine_factory = lambda s: _Stops(loads, state, stop_on, **kw)
    return jm, loads


def test_a_card_that_stops_mid_batch_hands_the_rest_of_it_to_the_processor(env, monkeypatch):
    """3.3.1 kept the engine on the broken card: every lecture after the fault failed within seconds with CUDA's own
    "unspecified launch failure", and the student found the whole overnight batch failed."""
    import datetime as dt

    from studia.domain import Recording

    env["lib"].merge_recordings("c", [Recording(delivery_id=d, course_id="c", folder_id="f", folder_path="", name=d,
                                                start=dt.datetime(2026, 10, 13, 11, i), duration_s=2400, viewer_url="u")
                                      for i, d in enumerate(["r1", "r2", "r3"])], first_sync=False)
    jm, loads = _stopping(env, monkeypatch, ["r2"])
    for did in ("r1", "r2", "r3"):                          # one after the other
        jm.enqueue([did])
        assert wait_for(lambda: finals(env["events"], did))
    done = {did: finals(env["events"], did)[0] for did in ("r1", "r2", "r3")}
    assert [done[d]["stage"] for d in ("r1", "r2", "r3")] == ["done"] * 3
    assert [done[d]["device"] for d in ("r1", "r2", "r3")] == ["cuda", "cpu", "cpu"]
    assert loads == ["cuda", "cpu"]         # loaded again once (on the processor: the card stays broken), then kept
    assert done["r2"]["notes"] == done["r3"]["notes"] == [STOPPED_NOTE]
    assert _record() == {} and not [e for e in env["events"] if e.get("type") == "toast"]     # nothing remembered


def test_a_card_that_fails_again_on_a_fresh_model_says_so_in_plain_words(env, monkeypatch):
    jm, loads = _stopping(env, monkeypatch, ["r1", "r1"], sticky=False)
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    final = finals(env["events"], "r1")[0]
    assert final["stage"] == "failed" and "CUDA" not in final["error"] and loads == ["cuda", "cuda"]
    assert final["error"].startswith("The graphics card stopped working while this lecture was transcribed")
    jm.enqueue(["r2"])                                      # the next lecture: a fresh model, on the card again
    assert wait_for(lambda: finals(env["events"], "r2"))
    assert finals(env["events"], "r2")[0]["stage"] == "done" and finals(env["events"], "r2")[0]["device"] == "cuda"
    assert loads == ["cuda", "cuda", "cuda"]


def test_a_card_out_of_memory_with_one_passage_is_tried_again_with_a_fresh_model(env, monkeypatch):
    """Another program took the card's memory: the fresh model fits again, and the card goes on (nothing is
    remembered, nothing said)."""
    jm, loads = _stopping(env, monkeypatch, ["r1"], fault="CUDA failed with error out of memory", sticky=False)
    done = _both(env, jm)
    assert [done[d]["stage"] for d in ("r1", "r2")] == ["done", "done"]
    assert [done[d]["device"] for d in ("r1", "r2")] == ["cuda", "cuda"] and loads == ["cuda", "cuda"]
    assert not done["r1"]["notes"] and not jm._card_stopped and _record() == {}


# ------------------------------------------------------------------ another program holds the card's memory
FULL = "CUDA failed with error out of memory"
WAITING = "The graphics card's memory is full: another program may be using it. Trying again in 1 min."
STAYED = "Paused: the graphics card's memory stayed full."


class _Full(FakeEngine):
    """Another program holds the graphics card's memory: the next ``state["full"]`` runs run out of it, each after
    ``state["batches"]`` batches of the lecture's 10 passages (0: at once, as on a card too small for the model).
    ``state["error"]`` makes what the card says (out of memory by default, or a fault); ``state["device"]``: "cuda",
    or a Mac's "mps". ``state["at_load"]``: what each load in turn found ("full": the card's memory, so the
    processor took over, as in Engine.ensure_model, or CardFull when only the card was asked for: "full" in
    ``loads``; after the list, the card works). ``device_pref``: Settings' (the processor: the card isn't tried).
    ``loads``: where each engine loaded; ``state["ran"]``: where each one transcribed."""
    model_name = "large-v3-turbo"

    def __init__(self, loads, state, device_pref="auto"):
        super().__init__()
        self.loads, self.state, self.device_pref = loads, state, device_pref
        self.loaded, self.device, self.gpu_error, self.device_info = False, "", "", {}

    def ensure_model(self, progress, cancel=None, card_only=False):
        if self.loaded:
            return
        self.device = "cpu" if self.device_pref == "cpu" else self.state.get("device", "cuda")
        if self.device != "cpu" and (self.state.get("at_load") or [""]).pop(0) == "full":
            if card_only:
                self.loads.append("full")
                raise CardFull(FULL)
            self.device, self.gpu_error = "cpu", FULL
        self.loads.append(self.device)
        self.loaded, self.device_info = True, {"device": self.device}
        progress("model-load", 1.0, "ready")

    def unload(self):
        self.loaded, self.device = False, ""

    def transcribe(self, audio, progress, cancel, meta):
        self.state.setdefault("ran", []).append(self.device)
        if self.device == "cpu":
            return super().transcribe(audio, progress, cancel, meta)
        for k in range(self.state.get("batches", 0)):
            progress("transcribe", 0.05 + 0.088 * (k + 1), f"Transcribing passage {k + 1} of 10")
        if self.state.get("full", 0) > 0:
            self.state["full"] -= 1
            raise self.state.get("error", lambda: RuntimeError(FULL))()
        return super().transcribe(audio, progress, cancel, meta)


def _filling(env, monkeypatch, **state):
    """A JobManager whose every engine is a new _Full (as the app makes one), waiting a moment for the card's memory."""
    _smi(monkeypatch, GTX1650)
    monkeypatch.setattr("studia.engine.models.model_is_downloaded", lambda m, **k: False)     # (none loaded ahead)
    monkeypatch.setattr(jobs_mod, "OOM_WAITS_S", (0.05, 0.05))
    jm, loads = env["make"](), []
    jm.engine_factory = lambda s: _Full(loads, state, s.device)
    return jm, loads, state


def _said(env, did, detail):
    return [e for e in env["events"] if e.get("type") == "job" and e.get("id") == did and not e.get("final")
            and (e.get("detail") or "").startswith(detail)]


def _toasts(env):
    return [e for e in env["events"] if e.get("type") == "toast"]


@pytest.mark.parametrize("shown", ["by its passages", "by a lecture before"])
def test_a_card_whose_memory_another_program_holds_is_waited_for(env, monkeypatch, shown):
    """23 Dec 2026, the owner's 8 GB card with Blender and an emulator on it: a lecture ran out of memory again with
    a fresh model and failed, and the next ones loaded a model and failed the same way. A card that has run the model
    (some of this lecture's passages, or a lecture before it) is waited for now, and the lecture goes on."""
    jm, loads, state = _filling(env, monkeypatch, batches=3 if shown == "by its passages" else 0)
    if shown == "by a lecture before":
        jm.enqueue(["r2"])
        assert wait_for(lambda: finals(env["events"], "r2"))
    state["full"] = 3                  # the engine it starts with, the fresh one, and the one after the first wait
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "done" and end["device"] == "cuda" and not end["error"] and not end["notes"]
    waited = _said(env, "r1", WAITING)
    assert len(waited) == 2 and all(e["stage"] == "transcribing" and e["step"] == "turn" for e in waited)
    assert loads == ["cuda"] * 4 and not jm.paused() and not _toasts(env)
    assert not jm._card_stopped and _record() == {}           # only full: nothing remembered


def test_cancel_ends_the_wait_for_the_cards_memory_at_once(env, monkeypatch):
    jm, loads, state = _filling(env, monkeypatch, batches=3, full=99)
    monkeypatch.setattr(jobs_mod, "OOM_WAITS_S", (60.0,))
    jm.enqueue(["r1"])
    assert wait_for(lambda: _said(env, "r1", WAITING))
    asked = time.monotonic()
    jm.cancel("r1")
    assert wait_for(lambda: finals(env["events"], "r1"), timeout=3)
    assert finals(env["events"], "r1")[0]["stage"] == "cancelled" and time.monotonic() - asked < 2
    assert loads == ["cuda", "cuda"]


def test_a_pause_holds_the_wait_for_the_cards_memory(env, monkeypatch):
    jm, loads, state = _filling(env, monkeypatch, batches=3, full=2)
    monkeypatch.setattr(jobs_mod, "OOM_WAITS_S", (1.0,))
    jm.enqueue(["r1"])
    assert wait_for(lambda: _said(env, "r1", WAITING))
    jm.pause(True)
    time.sleep(1.5)                    # longer than the wait: still holding
    assert loads == ["cuda", "cuda"] and not finals(env["events"], "r1")
    jm.pause(False)
    assert wait_for(lambda: finals(env["events"], "r1"))
    assert finals(env["events"], "r1")[0]["stage"] == "done" and loads == ["cuda"] * 3


def test_a_card_that_stays_full_pauses_the_queue_and_continue_tries_again(env, monkeypatch):
    """After the last wait the queue pauses, once said in a toast; the lecture stays first, not failed. Continue tries
    it again at once, and the waits start over."""
    jm, loads, state = _filling(env, monkeypatch, batches=3, full=5)
    jm.enqueue(["r1"])
    assert wait_for(lambda: _said(env, "r1", STAYED))
    toasts = _toasts(env)
    assert len(toasts) == 1 and toasts[0]["level"] == "warning" and toasts[0]["message"].startswith(STAYED)
    assert toasts[0]["message"].endswith("Close programs that use it (games, video editors, virtual machines), then "
                                         "press Continue.")
    job = jm.job("r1")
    assert jm.paused() and job.where == "run" and job.stage == "transcribing" and not finals(env["events"], "r1")
    assert env["lib"].get_recording("r1").status == "transcribing"
    assert loads == ["cuda"] * 4 and state["full"] == 1 and len(_said(env, "r1", WAITING)) == 2
    # the queue bar says why it is paused for as long as it is (the toast goes after a few seconds)
    queue = [e for e in env["events"] if e.get("type") == "queue"]
    assert queue[-1]["paused"] and queue[-1]["pause_note"] == toasts[0]["message"] == jm.pause_note()
    jm.pause(False)                    # Continue: one more out of memory, a wait (not a pause), then it goes on
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "done" and loads == ["cuda"] * 6 and len(_said(env, "r1", WAITING)) == 3
    assert len(_toasts(env)) == 1 and not jm.paused() and jm.pause_note() == ""
    resumed = next(e for e in env["events"][env["events"].index(queue[-1]) + 1:] if e.get("type") == "queue")
    assert not resumed["paused"] and resumed["pause_note"] == ""


def test_a_pause_of_the_students_own_says_no_reason(env, monkeypatch):
    jm, loads, state = _filling(env, monkeypatch, batches=3, full=2)
    monkeypatch.setattr(jobs_mod, "OOM_WAITS_S", (1.0,))
    jm.enqueue(["r1"])
    assert wait_for(lambda: _said(env, "r1", WAITING))
    jm.pause(True)
    assert jm.paused() and jm.pause_note() == "" and jm.queue_event()["pause_note"] == ""
    jm.pause(False)
    assert wait_for(lambda: finals(env["events"], "r1"))


def test_a_fresh_model_that_cant_load_on_the_full_card_waits_instead_of_starting_over_on_the_processor(env,
                                                                                                   monkeypatch):
    """A fresh model that couldn't get the card's memory loaded on the processor (Engine.ensure_model), whose
    checkpoint key is another: the card's passages were thrown away and the lecture was transcribed again from its
    first passage on the processor (hours with Maximum accuracy). On a card that has run the model it waits now, and
    the model isn't loaded on the processor only to be dropped again (CardFull). Its line keeps how far it got (the
    fresh model's load said 0 % for the whole wait)."""
    jm, loads, state = _filling(env, monkeypatch, batches=3, full=1, at_load=["", "full", "full"])
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "done" and end["device"] == "cuda" and not end["error"] and not end["notes"]
    assert loads == ["cuda", "full", "full", "cuda"] and state["ran"] == ["cuda", "cuda"]
    waited = _said(env, "r1", WAITING)
    assert len(waited) == 2 and not jm.paused() and not _toasts(env)
    assert [e["progress"] for e in waited] == [round(0.05 + 0.088 * 3, 3)] * 2         # its 3 passages of 10
    assert not jm._card_stopped and _record() == {}


def test_a_lecture_whose_model_cant_load_on_a_card_that_ran_it_this_session_waits_too(env, monkeypatch):
    """The owner's choice (23 Dec 2026, "Kart için de beklesin"): the card transcribed a lecture with this model, the
    model was freed meanwhile (idle), and the next lecture's model can't load on the card because another program
    holds its memory. It waits for the card instead of transcribing on the processor (hours with Maximum accuracy)."""
    jm, loads, state = _filling(env, monkeypatch, batches=0, at_load=["", "full", "full", "full"])
    jm.enqueue(["r2"])
    assert wait_for(lambda: finals(env["events"], "r2"))
    assert wait_for(lambda: jm.unload_engine())        # (freed while idle, as after IDLE_UNLOAD_S)
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "done" and end["device"] == "cuda" and not end["error"] and not end["notes"]
    # its own load, the fresh one at once, then one after each wait (none of them on the processor)
    assert loads == ["cuda", "full", "full", "full", "cuda"] and state["ran"] == ["cuda", "cuda"]
    assert len(_said(env, "r1", WAITING)) == 2 and not jm.paused() and not _toasts(env)
    assert not jm._card_stopped and _record() == {}


def test_a_card_that_never_ran_the_model_still_hands_the_lecture_to_the_processor(env, monkeypatch):
    """Out of memory from the first batch on, then a fresh model that can't load on the card: the processor
    transcribes the lecture, as before (it had no passages on the card to lose)."""
    jm, loads, state = _filling(env, monkeypatch, batches=0, full=1, at_load=["", "full"])
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "done" and end["device"] == "cpu" and not end["error"]
    assert loads == ["cuda", "cpu"] and state["ran"] == ["cuda", "cpu"] and not _said(env, "r1", WAITING)


@pytest.mark.parametrize("when", ["at Continue", "after a wait"])
def test_the_processor_chosen_while_a_lecture_waits_for_the_card_is_used(env, monkeypatch, when):
    """The settings were read once when the lecture started: a student who chose the processor in Settings while the
    queue was paused for the card still got the card at Continue, waited again and was paused again, the whole queue
    behind it. The device chosen meanwhile is used now; the lecture keeps its speech model (api._model_note)."""
    jm, loads, state = _filling(env, monkeypatch, batches=3, full=99)
    if when == "after a wait":
        monkeypatch.setattr(jobs_mod, "OOM_WAITS_S", (1.0,))
    settings = {"now": jm.settings()}
    started = settings["now"].model
    jm.settings = lambda: settings["now"]
    make, asked = jm.engine_factory, []
    jm.engine_factory = lambda s: asked.append((s.model, s.device)) or make(s)
    jm.enqueue(["r1"])
    assert wait_for(lambda: _said(env, "r1", STAYED if when == "at Continue" else WAITING))
    other = "large-v3" if started != "large-v3" else "large-v3-turbo"
    settings["now"] = dc.replace(settings["now"], device="cpu", model=other)
    if when == "at Continue":
        jm.pause(False)
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "done" and end["device"] == "cpu" and not end["error"] and not end["notes"]
    assert loads == ["cuda"] * (4 if when == "at Continue" else 2) + ["cpu"] and state["ran"][-1] == "cpu"
    assert (started, "cpu") in asked and other not in [m for m, _ in asked]
    assert not jm.paused() and len(_toasts(env)) == (when == "at Continue")


class _Gen:
    """The offline AI's CTranslate2 generator."""
    unloaded = False

    def unload_model(self):
        self.unloaded = True


@pytest.mark.parametrize("writing", [False, True])
def test_the_offline_ais_idle_copy_on_the_card_goes_before_a_lecture_waits(env, monkeypatch, writing):
    """IEUStudia's own offline AI on the card (qwen3-4b takes ~5.2 GB of 8 GB) kept the speech model off it: the
    lecture waited, and the queue paused naming games and video editors, while the AI sat idle. Its copy goes now (it
    loads again when next asked) and the lecture is tried again at once. While it writes an answer it stays, and the
    lecture waits as before."""
    gen = _Gen()
    monkeypatch.setattr(local_llm, "_loaded", {"qwen3-4b": {"device": "cuda", "gen": gen, "used": 0.0}})
    monkeypatch.setattr(local_llm, "_writing", int(writing))
    jm, loads, state = _filling(env, monkeypatch, batches=3, full=2)
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "done" and end["device"] == "cuda" and loads == ["cuda"] * 3 and not _toasts(env)
    assert len(_said(env, "r1", WAITING)) == writing and gen.unloaded != writing
    assert ("qwen3-4b" in local_llm._loaded) == writing


def test_the_pause_toast_comes_only_when_the_lecture_paused_the_queue_itself(env, monkeypatch):
    """A second lecture's thread that reached the same pause said it again (two toasts for one pause). Each waiting
    line keeps how far its lecture got."""
    jm, loads, state = _filling(env, monkeypatch)
    FakePanopto.gate = threading.Event()               # r1 stays in the queue meanwhile: there is a queue to pause
    jm.enqueue(["r1"])
    first, second = jobs_mod.Job(id="r2", title="r2"), jobs_mod.Job(id="local-x", title="x", local_path=Path("x"))
    threads = [threading.Thread(target=jm._wait_for_card, args=(job, len(jobs_mod.OOM_WAITS_S), 0.3), daemon=True)
               for job in (first, second)]
    threads[0].start()
    assert wait_for(lambda: _said(env, "r2", STAYED))
    assert jm.paused() and len(_toasts(env)) == 1
    threads[1].start()
    assert wait_for(lambda: _said(env, "local-x", STAYED))
    assert len(_toasts(env)) == 1 and jm.pause_note() == _toasts(env)[0]["message"]
    assert [e["progress"] for e in _said(env, "r2", STAYED) + _said(env, "local-x", STAYED)] == [0.3, 0.3]
    assert jm.pause(False) and not jm.pause(False)     # (True: this call let the queue go on)
    for th in threads:
        th.join(3)
        assert not th.is_alive()
    FakePanopto.gate.set()
    assert wait_for(lambda: finals(env["events"], "r1"))


STOPPED_TEXT = "The graphics card stopped working while this lecture was transcribed"
FULL_TEXT = "The graphics card ran out of memory while this lecture was transcribed: another program may be using it."


@pytest.mark.parametrize("batches, fault, said", [(0, FULL, FULL_TEXT), (3, STOPPED, STOPPED_TEXT)])
def test_a_card_that_never_ran_the_model_or_has_a_fault_fails_at_once_as_before(env, monkeypatch, batches, fault,
                                                                                said):
    """Out of memory from the first batch on (a card too small for the model: nobody waits for memory that never
    comes), or a fault of the card itself: the fresh model's try is the last, in plain words."""
    jm, loads, state = _filling(env, monkeypatch, batches=batches, full=2, error=lambda: RuntimeError(fault))
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "failed" and end["error"].startswith(said) and loads == ["cuda", "cuda"]
    assert not _said(env, "r1", WAITING) and not _toasts(env) and not jm.paused()


def test_a_macs_gpu_out_of_memory_mid_lecture_still_ends_as_before(env, monkeypatch):
    from studia.engine import mlx_decoder

    jm, loads, state = _filling(env, monkeypatch, batches=3, full=2, device="mps",
                                error=lambda: mlx_decoder.MlxError("out of memory: [METAL] Insufficient Memory"))
    jm.enqueue(["r1"])
    assert wait_for(lambda: finals(env["events"], "r1"))
    end = finals(env["events"], "r1")[0]
    assert end["stage"] == "failed" and end["cpu_offer"] and loads == ["mps", "mps"]
    assert end["error"].startswith("Your Mac's graphics processor ran out of memory")
    assert not _said(env, "r1", WAITING) and not jm.paused()
