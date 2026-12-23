"""5.3.0, owner: "turn off the voice typing, it is very slow even on my PC". The chat's mic stays in the code behind one
switch (features.CHAT_MIC), off by default: no mic button in the chat's box (also for a student whose page kept
studia-mic-live and studia-mic-used from earlier use), nothing asked or loaded ahead for it, every dictate_* call
refuses, no speech model loaded and no lecture held, and the window doesn't let the page use the microphone. The mic's
own tests turn it on (tests/test_r4_mic.py, tests/test_r6_mic.py)."""

import time
import types

import pytest

from studia import dictate, features
from studia.config import Settings

from test_r6_mic import node, run


def test_the_switch_is_off_by_default():
    assert features.CHAT_MIC is False


class Untouched:
    """Jobs that fail the test if the mic holds a lecture or loads the speech model."""

    def __init__(self):
        self.touched = []

    def __getattr__(self, name):
        def call(*a, **k):
            self.touched.append(name)
            raise AssertionError(f"the mic touched jobs.{name} while it is turned off")
        return call


def test_every_dictate_call_refuses_and_nothing_is_loaded_or_held(monkeypatch):
    from studia.api import Api

    jobs = Untouched()
    services = types.SimpleNamespace(jobs=jobs, settings=Settings(model="large-v3-turbo"))
    api = type("Bare", (Api,), {"__init__": lambda self: None, "_s": services})()
    used = []
    for name in ("live_available", "warm", "ready", "live_start", "live_feed", "live_stop", "cancel", "prepare"):
        monkeypatch.setattr(dictate, name, lambda *a, _n=name, **k: used.append(_n))
    monkeypatch.setattr("studia.usage.used", lambda key: used.append(("usage", key)))
    assert api.dictate_available() == {"ok": True, "live": False, "off": True}
    assert api.dictate_warm()["loading"] is False and api.dictate_ready()["ready"] is False
    for name, args in (("dictate_warm", ()), ("dictate_ready", ()), ("dictate_start", ()), ("dictate_feed", ("s1", "AAAA")),
                       ("dictate_stop", ("s1", "AAAA")), ("dictate_cancel", ("s1",))):
        r = getattr(api, name)(*args)
        assert r["ok"] is False and r["why"] == "off" and r["error"], name
    assert used == [] and jobs.touched == []            # dictate.py never asked, nothing counted


def test_dictate_itself_refuses_too(monkeypatch):
    from studia.engine import models

    monkeypatch.setattr(models, "model_is_downloaded", lambda m, **k: True)
    monkeypatch.setattr(dictate, "live_available", lambda j, s: True)     # (a fast card: still off)
    jobs = Untouched()
    jobs.setup_busy = lambda: False
    jobs.engine_loaded = lambda: False
    r = dictate.ready(jobs, Settings(model="large-v3-turbo"))
    assert not r["ready"] and r["why"] == "off" and r["error"]
    assert dictate.warm(jobs, Settings(model="large-v3-turbo")) is False
    dictate.prepare(jobs)
    s = dictate.live_start(jobs)
    assert not s["ok"] and s["why"] == "off" and not dictate._sessions
    time.sleep(0.1)                                      # (a model load would run in a thread of its own)
    assert jobs.touched == []                            # no mic_start, no dictation_engine, no lectures_wait


def test_the_window_never_lets_a_page_use_the_microphone():
    from studia import app

    own = (app.WEB / "index.html").as_uri()
    assert not app.permission_answer("file:///", "Microphone", own)
    assert not app.permission_answer("file:///", "Microphone", own + "#chat")
    assert app.permission_answer("file:///", "ClipboardRead", own)       # (the rest as before)


def test_the_first_screen_says_the_mic_is_off(monkeypatch):
    from studia.api import Api
    from studia.services import Services

    api = Api(Services())
    monkeypatch.setattr(api, "_system_info", lambda: None)
    assert api.get_bootstrap()["mic"] is False
    monkeypatch.setattr(features, "CHAT_MIC", True)
    assert api.get_bootstrap()["mic"] is True


# ------------------------------------------------------------------ the page
BODY = """
  windowStart(); await tick();                     // (the window ready, three seconds later: its start-up check)
  out.first = St.micBtn(); await tick();
  out.again = St.micBtn(); await tick();
  mine("pointerover").forEach((f) => f({ target: { closest: (s) => (s === "#mic" ? {} : null) } }));
  mine("focusin").forEach((f) => f({ target: { closest: (s) => (s === "#mic" ? {} : null) } }));
  await A.mic(); await tick();
  out.state = St.mic.state;
  out.calls = calls.map((x) => x[0]);
  out.store = store;
"""


@node
@pytest.mark.parametrize("store", [{}, {"studia-mic-live": "1"},
                                   {"studia-mic-live": "1", "studia-mic-used": str(int(time.time() * 1000) - 60000)}],
                         ids=["new", "live-kept", "used-yesterday"])
@pytest.mark.parametrize("boot", [None, {}, {"mic": False}], ids=["no-boot-yet", "boot-without-mic", "off"])
def test_the_chat_box_has_no_mic_and_nothing_is_asked_or_loaded(tmp_path, store, boot):
    out = run(tmp_path, BODY, store, boot=boot)
    assert out["first"] == out["again"] == '<span id="mic" hidden></span>'
    assert out["state"] == "idle" and out["calls"] == []          # no dictate_available, no dictate_warm, no microphone
    kept = {k: v for k, v in out["store"].items() if k.startswith("studia-mic")}
    assert kept == store                                            # (what the page kept is left as it was)


@node
def test_with_the_switch_on_the_same_steps_do_ask_so_the_test_above_can_fail(tmp_path):
    # (the control: the start-up check, the hover and the press reach dictate_* once the first screen says "mic")
    out = run(tmp_path, BODY, {"studia-mic-live": "1", "studia-mic-used": str(int(time.time() * 1000) - 60000)})
    assert "mic-btn" in out["again"]
    assert out["calls"][:2] == ["dictate_available", "dictate_warm"] and "dictate_ready" in out["calls"]


def test_the_browser_preview_has_no_mic_either():
    # (the preview's made-up get_bootstrap has no "mic": the page there is as the app's, without it)
    import re

    from test_r6_mic import WEB

    src = (WEB / "app.js").read_text(encoding="utf-8")
    mock = src[src.index("get_bootstrap: () =>"):src.index("update_settings: (p) =>")]
    assert "tx_speed" in mock and not re.search(r"\bmic\s*:", mock)
