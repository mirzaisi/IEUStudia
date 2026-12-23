"""5.0 round 6, owner: the chat's mic writes while you talk ("as ChatGPT or Claude do: not Listening, Stop, then text"),
and only where that is fast enough (a graphics card): "on lower-powered computers just disable it". Python (dictate.Live
with a mocked speech model: the guesses, the language decided once, the long talk fixed in parts, the lectures held
and let go however it ends, where the mic is offered) and the page (mic.js in node with a mocked microphone)."""

import contextlib
import json
import shutil
import subprocess
import time
import types
from pathlib import Path

import numpy as np
import pytest

from studia import dictate, features, i18n
from studia import jobs as jobs_mod
from studia.config import Settings

WEB = Path(i18n.__file__).parent / "web"
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
SR = dictate.SR
WORDS = "the expected value of a random variable is its long run average and the variance tells us how far".split()


class Seg:
    def __init__(self, text, lp=-0.2, start=0.0):
        self.text, self.avg_logprob, self.start = text, lp, start


class FakeWhisper:
    """Two words a second of sound, in the language asked for; records what it was asked."""

    def __init__(self, probs=(("en", 0.95), ("tr", 0.03)), scores=None, fail=False):
        self.probs, self.scores, self.fail = list(probs), scores or {}, fail
        self.calls, self.detects = [], 0

    def detect_language(self, audio):
        self.detects += 1
        best = max(self.probs, key=lambda x: x[1])
        return best[0], best[1], self.probs

    def transcribe(self, audio, language=None, beam_size=1, without_timestamps=True, initial_prompt=None, **kw):
        if self.fail:
            raise RuntimeError("CUDA failed")
        self.calls.append({"lang": language, "beam": beam_size, "n": len(audio), "stamps": not without_timestamps,
                           "prompt": initial_prompt})
        k = max(1, int(len(audio) / SR * 2))
        words = WORDS[:k] if language == "en" else ["bek"] * k
        lp = self.scores.get(language, -0.2)
        if without_timestamps:
            return iter([Seg(" ".join(words), lp)]), None
        half = len(words) // 2           # two sentences: the second starts halfway
        return iter([Seg(" ".join(words[:half]), lp, 0.0), Seg(" ".join(words[half:]), lp, len(audio) / SR / 2)]), None


def fake_jobs(wm, device="cuda", busy=None, load_s=0.0):
    log = []
    engine = types.SimpleNamespace(whisper=wm, device=device, model_name="large-v3-turbo", loaded=True,
                                   ensure_model=lambda *a: time.sleep(load_s))

    class Jobs:
        held = 0

        def setup_busy(self):
            return False

        def engine_loaded(self):
            return True

        def engine_device(self):
            return device

        @contextlib.contextmanager
        def dictation_engine(self, preparing=False):
            if busy:
                raise jobs_mod.EngineBusy("busy", busy)
            yield engine

        @contextlib.contextmanager
        def lectures_wait(self):
            Jobs.held += 1
            log.append("hold")
            try:
                yield
            finally:
                Jobs.held -= 1
                log.append("let go")

        def mic_start(self):
            log.append("start")

        def mic_end(self, used):
            log.append(("end", used))
    j = Jobs()
    j.log = log
    meta = {}
    j.lib = types.SimpleNamespace(meta=meta, get_meta=lambda k: meta.get(k), set_meta=lambda k, v: meta.update({k: v}))
    return j


def pcm(seconds, loud=True):
    x = (np.sin(np.arange(int(SR * seconds)) / 8) * (8000 if loud else 0)).astype("<i2")
    return x.tobytes()


@pytest.fixture(autouse=True)
def mic_on(monkeypatch):
    # (turned off in 5.3.0, features.CHAT_MIC: these tests turn it on to test the mic's own code; off: test_mic_off.py)
    monkeypatch.setattr(features, "CHAT_MIC", True)


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(dictate, "STEP_S", 0.02)
    monkeypatch.setattr(dictate, "speech_span",
                        lambda a, min_s=0.3: (0, len(a)) if len(a) and np.abs(a).max() > 0.01 else None)
    monkeypatch.setattr(dictate, "_drive", lambda ids, on: None)


def until(cond, s=3.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < s:
        if cond():
            return True
        time.sleep(0.01)
    return False


def b64(data):
    import base64

    return base64.b64encode(data).decode()


def talk(sid, seconds, step=0.25):
    out = None
    for _ in range(int(seconds / step)):
        out = dictate.live_feed(sid, b64(pcm(step)))
        time.sleep(0.03)
    return out


def test_the_words_come_while_the_student_talks_and_stop_gives_them_at_once(quick):
    wm = FakeWhisper()
    jobs = fake_jobs(wm)
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 1.5)
    assert until(lambda: dictate.live_feed(sid, "")["text"] or dictate.live_feed(sid, "")["tail"])
    v = dictate.live_feed(sid, "")
    assert v["ok"] and v["state"] == "live" and (v["text"] + " " + v["tail"]).strip().startswith("the expected")
    assert all(c["beam"] == 1 for c in wm.calls)         # the guesses: quick ones
    t0 = time.monotonic()
    r = dictate.live_stop(sid, b64(pcm(0.25)))
    assert time.monotonic() - t0 < 1.0
    assert r["ok"] and r["text"].startswith("the expected value") and r["lang"] == "en"
    assert wm.calls[-1]["beam"] == 5 and wm.calls[-1]["n"] == int(1.75 * SR)   # the last pass, careful, over all of it
    assert jobs.log[0] == "hold" and jobs.log[-2:] == ["let go", ("end", True)]  # the lectures waited, and go on
    assert sid not in dictate._sessions


def test_its_language_is_decided_once_from_the_first_seconds_and_kept(quick):
    wm = FakeWhisper(probs=(("tr", 0.96), ("en", 0.02)))
    sid = dictate.live_start(fake_jobs(wm))["id"]
    talk(sid, 3.0)
    assert until(lambda: dictate._sessions[sid].lang == "tr")
    seen = wm.detects
    wm.probs = [("en", 0.99), ("tr", 0.01)]              # later sound sounds English: kept Turkish all the same
    talk(sid, 1.0)
    r = dictate.live_stop(sid)
    assert r["lang"] == "tr" and wm.detects == seen and {c["lang"] for c in wm.calls[-3:]} == {"tr"}


def test_unsure_between_turkish_and_english_both_are_read_once_and_the_surer_kept(quick):
    wm = FakeWhisper(probs=(("tr", 0.5), ("en", 0.45)), scores={"tr": -1.2, "en": -0.3})
    sid = dictate.live_start(fake_jobs(wm))["id"]
    talk(sid, 2.5)
    assert until(lambda: dictate._sessions[sid].lang == "en")
    seen = wm.detects
    talk(sid, 0.5)
    r = dictate.live_stop(sid)
    assert r["lang"] == "en" and wm.calls[-1]["lang"] == "en" and wm.detects == seen


def test_a_long_talk_is_fixed_in_parts_and_read_on_from_there(quick, monkeypatch):
    monkeypatch.setattr(dictate, "COMMIT_S", 1.0)
    wm = FakeWhisper()
    sid = dictate.live_start(fake_jobs(wm))["id"]
    talk(sid, 2.5)
    s = dictate._sessions[sid]
    assert until(lambda: s.fixed)
    assert s.base > 0 and any(c["stamps"] for c in wm.calls)
    talk(sid, 0.5)
    r = dictate.live_stop(sid)
    assert r["ok"] and r["text"].startswith(s.fixed)
    assert wm.calls[-1]["prompt"] and wm.calls[-1]["n"] < int(3.0 * SR)   # only the open part, the fixed words as context


def test_silence_is_nothing_heard_and_never_made_up(quick):
    wm = FakeWhisper()
    sid = dictate.live_start(fake_jobs(wm))["id"]
    for _ in range(6):
        dictate.live_feed(sid, b64(pcm(0.25, loud=False)))
    r = dictate.live_stop(sid)
    assert r == {"ok": False, "why": "nothing", "error": dictate._nothing()} and wm.calls == []


class MixedWhisper(FakeWhisper):
    """A question begun in Turkish, ended in English, decided English: the careful pass in English keeps only its last
    words (as measured in the app), the quick guesses and a pass in Turkish keep them all."""

    def transcribe(self, audio, language=None, beam_size=1, without_timestamps=True, initial_prompt=None, **kw):
        self.calls.append({"lang": language, "beam": beam_size, "n": len(audio)})
        k = max(1, int(len(audio) / SR * 2))
        words = WORDS[k - 2:k] if language == "en" and beam_size == 5 else WORDS[:k]
        return iter([Seg(" ".join(words))]), None


def test_a_question_in_both_languages_keeps_all_its_words_at_stop(quick):
    wm = MixedWhisper()
    sid = dictate.live_start(fake_jobs(wm))["id"]
    talk(sid, 3.0)
    assert until(lambda: len(dictate._sessions[sid].guess.split()) >= 4)
    r = dictate.live_stop(sid)
    assert r["ok"] and r["text"].startswith("the expected value") and len(r["text"].split()) >= 6
    assert [(c["lang"], c["beam"]) for c in wm.calls[-2:]] == [("en", 5), ("tr", 5)]   # read once more, only then


def test_a_full_careful_pass_is_not_read_again(quick):
    wm = FakeWhisper()
    sid = dictate.live_start(fake_jobs(wm))["id"]
    talk(sid, 3.0)
    assert until(lambda: len(dictate._sessions[sid].guess.split()) >= 4)
    n = len(wm.calls)
    dictate.live_stop(sid)
    assert [(c["lang"], c["beam"]) for c in wm.calls[n:]] == [("en", 5)]


class MadeUpWhisper(FakeWhisper):
    def __init__(self, line):
        super().__init__()
        self.line = line

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        return iter([Seg(self.line)]), None


@pytest.mark.parametrize("line, kept", [
    ("Altyazı M.K.", ""), ("İzlediğiniz için teşekkürler.", ""), ("Abone olmayı unutmayın!", ""),
    ("Thanks for watching!", ""), ("Bu hafta ne işledik? İzlediğiniz için teşekkürler.", "Bu hafta ne işledik?"),
    ("What is variance? Thank you for watching.", "What is variance?"),
    ("Thanks for watching the lecture, what was the second example?",
     "Thanks for watching the lecture, what was the second example?")])
def test_whispers_made_up_lines_never_reach_the_box(quick, line, kept):
    wm = MadeUpWhisper(line)
    sid = dictate.live_start(fake_jobs(wm))["id"]
    talk(sid, 1.0)
    r = dictate.live_stop(sid)
    assert (r["text"] if r["ok"] else "") == kept and (r["ok"] or r["why"] == "nothing")


def test_the_lectures_go_on_however_the_mic_ends(quick, monkeypatch):
    # Esc
    jobs = fake_jobs(FakeWhisper())
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 0.5)
    dictate.cancel(jobs, sid)
    assert until(lambda: ("end", False) in jobs.log and "let go" in jobs.log)
    # the page went away without a word (closed mid-talk)
    monkeypatch.setattr(dictate, "IDLE_S", 0.2)
    jobs = fake_jobs(FakeWhisper())
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 0.5)
    assert until(lambda: jobs.log[-1] == ("end", False)) and type(jobs).held == 0
    # the model failing on the card: said, not crashed, and the lectures go on
    jobs = fake_jobs(FakeWhisper(fail=True))
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 0.75)
    r = dictate.live_stop(sid)
    assert not r["ok"] and r["why"] in ("bad", "gone")
    assert until(lambda: jobs.log[-1] == ("end", False))
    # the setup still downloading the model
    jobs = fake_jobs(FakeWhisper(), busy="setup")
    sid = dictate.live_start(jobs)["id"]
    assert until(lambda: not dictate.live_feed(sid, "")["ok"])
    # a second press while one is open: the first one ends
    a, b = fake_jobs(FakeWhisper()), fake_jobs(FakeWhisper())
    dictate.live_start(a)
    s2 = dictate.live_start(b)["id"]
    assert until(lambda: a.log and a.log[-1] == ("end", False))
    dictate.live_stop(s2)


def test_the_model_waits_for_loading_and_the_sound_said_meanwhile_is_kept(quick):
    wm = FakeWhisper()
    jobs = fake_jobs(wm, load_s=0.6)
    sid = dictate.live_start(jobs)["id"]
    v = talk(sid, 0.5)
    assert v["state"] == "loading"                       # (the page says: getting ready, keep talking)
    r = dictate.live_stop(sid, b64(pcm(0.5)))
    assert r["ok"] and r["text"] == " ".join(WORDS[:2])  # all of it, from the first word


def test_stop_waits_as_long_as_the_model_still_loads_and_gives_up_cleanly(quick, monkeypatch):
    # a load longer than STOP_WAIT_S (a slow disk or card): what was said is kept, not thrown away
    monkeypatch.setattr(dictate, "STOP_WAIT_S", 0.2)
    wm = FakeWhisper()
    sid = dictate.live_start(fake_jobs(wm, load_s=0.8))["id"]
    talk(sid, 0.5)
    r = dictate.live_stop(sid, b64(pcm(0.5)))
    assert r["ok"] and r["text"] == " ".join(WORDS[:2])
    # loading beyond LOAD_WAIT_S: said, and its thread ends without a pass of its own (the lectures go on)
    monkeypatch.setattr(dictate, "LOAD_WAIT_S", 0.2)
    wm = FakeWhisper()
    jobs = fake_jobs(wm, load_s=0.6)
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 0.5)
    r = dictate.live_stop(sid)
    assert not r["ok"] and r["why"] == "bad"
    assert until(lambda: jobs.log[-1] == ("end", False)) and wm.calls == []


def test_a_short_question_keeps_its_last_guess_language_at_stop(quick):
    # under LOCK_S of speech and unsure (a Turkish question with English terms): no language check nor two more passes
    # at Stop, only the careful one, in the language its guesses had
    wm = FakeWhisper(probs=(("tr", 0.55), ("en", 0.45)))
    sid = dictate.live_start(fake_jobs(wm))["id"]
    talk(sid, 1.0)
    s = dictate._sessions[sid]
    assert until(lambda: wm.calls and s._seen == s._n)       # (every guess made)
    time.sleep(0.05)
    assert s.lang is None and s.lang_guess == "tr"
    seen, n = wm.detects, len(wm.calls)
    r = dictate.live_stop(sid)
    assert r["ok"] and r["lang"] == "tr" == s.lang
    assert wm.detects == seen and wm.calls[n:] == [{"lang": "tr", "beam": 5, "n": int(1.0 * SR), "stamps": False,
                                                    "prompt": None}]
    # stopped before any guess: one language check, the likelier kept, no extra passes
    wm = FakeWhisper(probs=(("tr", 0.55), ("en", 0.45)))
    s = dictate.Live(fake_jobs(wm))
    s.feed(pcm(1.0))
    s._stop = True
    s.thread.start()
    s.thread.join(3)
    assert s.final and s.lang == "tr" and wm.detects == 1 and len(wm.calls) == 1


def test_a_last_short_sentence_after_fixed_words_is_still_read(quick, monkeypatch):
    asked = []
    monkeypatch.setattr(dictate, "speech_span", lambda a, min_s=0.3: asked.append(min_s) or (0, len(a)))
    monkeypatch.setattr(dictate, "COMMIT_S", 1.0)
    sid = dictate.live_start(fake_jobs(FakeWhisper()))["id"]
    talk(sid, 2.5)
    s = dictate._sessions[sid]
    assert until(lambda: s.fixed)
    dictate.live_stop(sid)
    assert asked[-1] == dictate.TAIL_MIN_S < dictate.MIN_SPEECH_S and set(asked[:-1]) == {dictate.MIN_SPEECH_S}


class SlowWhisper(FakeWhisper):
    def __init__(self, took, **kw):
        super().__init__(**kw)
        self.took = took

    def transcribe(self, audio, **kw):
        time.sleep(self.took)
        return super().transcribe(audio, **kw)


def test_a_card_too_slow_for_live_typing_turns_the_mic_off_for_that_model(quick, monkeypatch):
    monkeypatch.setattr(dictate, "SLOW_GUESS_S", 0.05)
    jobs = fake_jobs(SlowWhisper(0.08))
    jobs.engine_device = lambda: "cuda"
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 2.5, step=0.1)
    assert until(lambda: dictate._sessions[sid].slow)
    r = dictate.live_stop(sid)
    assert r["ok"] and r["text"] and r["slow"] and "Win+H" in r["error"]   # the words still come, then it says so
    assert until(lambda: dictate.too_slow(jobs, "large-v3-turbo"))
    assert not dictate.live_available(jobs, Settings(model="large-v3-turbo"))
    assert dictate.live_available(jobs, Settings(model="small"))           # another model: tried
    from studia.engine import models

    monkeypatch.setattr(models, "model_is_downloaded", lambda m, **k: True)
    r = dictate.ready(jobs, Settings(model="large-v3-turbo"))
    assert not r["ready"] and r["why"] == "slow" and r["error"] == dictate._too_slow_now() and "start" not in jobs.log
    # a week later it is tried again
    seen = json.loads(jobs.lib.meta[dictate.SLOW_KEY])
    jobs.lib.meta[dictate.SLOW_KEY] = json.dumps({k: v - dictate.SLOW_KEEP_S - 1 for k, v in seen.items()})
    assert dictate.live_available(jobs, Settings(model="large-v3-turbo"))


def test_a_card_is_not_judged_slow_beside_a_lecture_or_when_fast(quick, monkeypatch):
    monkeypatch.setattr(dictate, "SLOW_GUESS_S", 0.05)
    jobs = fake_jobs(SlowWhisper(0.08))
    jobs.busy = lambda: True                                  # a lecture's batches share the card meanwhile
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 2.5, step=0.1)
    r = dictate.live_stop(sid)
    assert r["ok"] and "slow" not in r and dictate.SLOW_KEY not in jobs.lib.meta
    jobs = fake_jobs(SlowWhisper(0.0))
    sid = dictate.live_start(jobs)["id"]
    talk(sid, 2.5, step=0.1)
    r = dictate.live_stop(sid)
    assert r["ok"] and "slow" not in r and dictate.SLOW_KEY not in jobs.lib.meta


def test_on_the_processor_it_isnt_live_and_says_so(quick):
    jobs = fake_jobs(FakeWhisper(), device="cpu")       # the card couldn't load the model
    s = dictate.Live(jobs)
    s.thread.start()
    s.thread.join(3)
    v = s.view()
    assert not v["ok"] and v["why"] == "slow" and "Win+H" in v["error"] and jobs.log[-1] == ("end", False)


def test_the_mic_is_offered_only_where_its_words_come_live(monkeypatch):
    from studia.engine import models

    s = Settings(device="auto")
    jobs = types.SimpleNamespace(engine_device=lambda: "cuda")
    assert dictate.live_available(jobs, s)
    jobs.engine_device = lambda: "cpu"                    # loaded on the processor: not live
    assert not dictate.live_available(jobs, s)
    assert not dictate.live_available(jobs, Settings(device="cpu"))
    jobs.engine_device = lambda: ""                       # not loaded: the app's own card check
    card = {"cublas": True, "gpu": True, "unusable": False}
    monkeypatch.setattr(models, "cublas_available", lambda: card["cublas"])
    monkeypatch.setattr(models, "detect_gpu", lambda quick=False: {"available": card["gpu"] and quick})
    monkeypatch.setattr(models, "_card_unusable", lambda: card["unusable"])
    for case, want in (({}, True), ({"cublas": False}, False), ({"gpu": False}, False), ({"unusable": True}, False)):
        dictate._card_seen.clear()
        card.update({"cublas": True, "gpu": True, "unusable": False, **case})
        assert dictate.live_available(jobs, s) is want, case
    dictate._card_seen.clear()
    card["unusable"] = True                               # an old card chosen in Settings: tried, as the lectures do
    assert dictate.live_available(jobs, Settings(device="cuda"))
    dictate._card_seen.clear()


def test_without_a_card_the_mic_is_not_ready_and_nothing_is_held(monkeypatch):
    from studia.engine import models

    monkeypatch.setattr(models, "model_is_downloaded", lambda m, **k: True)
    monkeypatch.setattr(dictate, "live_available", lambda j, s: False)
    jobs = fake_jobs(None, device="cpu")
    r = dictate.ready(jobs, Settings())
    assert not r["ready"] and r["why"] == "slow" and "Win+H" in r["error"] and jobs.log == []
    loads = []
    monkeypatch.setattr(dictate, "prepare", lambda j: loads.append(j))
    assert not dictate.warm(jobs, Settings()) and not loads
    monkeypatch.setattr(dictate, "live_available", lambda j, s: True)
    jobs.engine_loaded = lambda: False
    assert dictate.warm(jobs, Settings()) and loads == [jobs]     # Ask opened: the model loads before the press
    jobs.engine_loaded = lambda: True
    assert not dictate.warm(jobs, Settings())


def test_the_greyed_words_are_those_the_last_two_guesses_dont_agree_on():
    assert dictate.settled("", "the expense") == ("", "the expense")
    assert dictate.settled("the expense", "the expected value") == ("the", "expected value")
    assert dictate.settled("The expected value", "the expected, value of") == ("the expected, value", "of")
    assert dictate.settled("a b", "a b") == ("a", "b")      # the last word may still grow


def test_the_api_has_the_mic_calls():
    from studia.api import Api

    for name in ("dictate_available", "dictate_warm", "dictate_ready", "dictate_start", "dictate_feed", "dictate_stop",
                 "dictate_cancel"):
        assert callable(getattr(Api, name)), name
    assert not hasattr(Api, "dictate")                    # (the whole-clip call is gone)


# ------------------------------------------------------------------ the page
HARNESS = """
const web = %(web)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
const listeners = {}, els = {};
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat"
  : k === "querySelector" ? (s) => els[s] || stub()
  : k === "querySelectorAll" ? () => []
  : k === "getElementById" ? (id) => els["#" + id] || null
  : k === "createElement" ? () => ({ classList: { add() {} }, attrs: {}, setAttribute(a, v) { this.attrs[a] = v; }, remove() { delete els["#" + this.id]; } })
  : k === "activeElement" ? null
  : k === "addEventListener" ? (n, f) => { (listeners[n] = listeners[n] || []).push(f); } : stub() });
const store = %(store)s;
globalThis.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem(k, v) { store[k] = String(v); } };
const calls = [];
let micAllowed = true, node = null;
const stream = { getTracks: () => [{ stop() { calls.push(["track-stop"]); } }] };
Object.defineProperty(globalThis, "navigator", { configurable: true, writable: true, value: { userAgent: "node", platform: "Win32", mediaDevices: { getUserMedia: async (c) => {
  calls.push(["getUserMedia", c]); if (!micAllowed) { const e = new Error("no"); e.name = "NotAllowedError"; throw e; } return stream; } } } });
const conn = () => ({ connect() {}, disconnect() {} });
globalThis.AudioContext = class { constructor(o) { this.sampleRate = (o && o.sampleRate) || 48000; this.state = "running"; calls.push(["ctx", this.sampleRate]);
  this.audioWorklet = { addModule: async () => {} }; this.destination = {}; }
  createMediaStreamSource() { return conn(); } createGain() { return { gain: {}, ...conn() }; }
  createAnalyser() { return { ...conn(), getByteTimeDomainData() {} }; } close() { calls.push(["ctx-close"]); } };
// (the worklet: asked to flush, it sends the tenth of a second it still holds, then "flushed")
globalThis.AudioWorkletNode = class { constructor() { node = this; this.port = { postMessage: (m) => { calls.push(["worklet", m]);
  if (m === "flush") Promise.resolve().then(() => { this.port.onmessage({ data: new Float32Array(1600).fill(0.2) }); this.port.onmessage({ data: "flushed" }); }); } }; }
  connect() {} disconnect() {} };
// (the window's own listeners and the timers are kept, never run by themselves: windowStart runs mic.js's own)
const winOn = {}, timers = [];
globalThis.addEventListener = (n, f) => { (winOn[n] = winOn[n] || []).push(f); };
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
const later = setTimeout;
globalThis.setInterval = () => 0; globalThis.setTimeout = (f) => { timers.push(f); return 0; }; globalThis.clearInterval = () => {};
for (const f of ["i18n.js", "icons.js", "app.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
const boot = %(boot)s;                                 // (get_bootstrap's "mic": features.CHAT_MIC; null: not loaded yet)
if (boot) S.boot = { ...(S.boot || {}), ...boot };
const toasts = [];
St.toast = (m, level, action) => toasts.push([m, level, action ? action.act : null]);
St.sendChat = () => { calls.push(["send", els["#chat-input"].value]); };
const had = Object.fromEntries(Object.entries(listeners).map(([k, v]) => [k, v.length]));
const hadWin = (winOn.pywebviewready || []).length, hadTimers = timers.length;
require(web + "/mic.js");
const mine = (k) => (listeners[k] || []).slice(had[k] || 0);
// the window is ready and three seconds pass: mic.js's own start-up check runs (and nothing else of app.js)
const windowStart = () => { (winOn.pywebviewready || []).slice(hadWin).forEach((f) => f()); timers.slice(hadTimers).forEach((f) => f()); };
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const spy = (name, answer) => { St.mocks[name] = (...a) => { calls.push([name, ...a]); return typeof answer === "function" ? answer(...a) : answer; }; };
const strip = (h) => h.replace(/<[^>]+>/g, " ").replace(/\\s+/g, " ").trim();
const box = { classList: { on: new Set(), add(c) { this.on.add(c); }, remove(c) { this.on.delete(c); } } };
const ta = els["#chat-input"] = { id: "chat-input", value: "Explain", style: {}, parentElement: box, focus() {}, setSelectionRange() {}, closest: () => null,
  dispatchEvent(e) { calls.push(["input", e.type]); }, insertAdjacentElement(where, d) { els["#mic-draft"] = d; } };
els["#mic"] = { outerHTML: "", contains: () => false };
let words = { ok: true, state: "live", text: "the variance", tail: "in week" };
spy("dictate_available", { ok: true, live: true });
spy("dictate_warm", { ok: true, loading: true });
spy("dictate_ready", { ok: true, ready: true, why: "", error: "", model: "large-v3-turbo", label: "Fast & accurate" });
spy("dictate_start", { ok: true, id: "s1" });
spy("dictate_feed", () => words);
spy("dictate_stop", { ok: true, text: "the variance in week 3", lang: "en" });
spy("dictate_cancel", { ok: true });
const out = {};
(async () => {
%(body)s
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


MIC_ON = {"mic": True}


def run(tmp_path, body, store=None, boot=MIC_ON):
    """``boot``: what get_bootstrap gave the page (the mic on, as these tests need it); None: not loaded yet."""
    script = tmp_path / "r6.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "body": body, "store": json.dumps(store or {}),
                                 "boot": json.dumps(boot)}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@node
def test_the_words_show_in_the_box_while_talking_then_land_there_on_stop(tmp_path):
    out = run(tmp_path, """
  St.micBtn(); await tick();                               // (asks once whether the mic is offered here)
  out.idle = St.micBtn();
  await A.mic(); await tick();
  out.state1 = St.mic.state; out.listening = strip(St.micBtn());
  out.hint = strip(St.micDraft());
  node.port.onmessage({ data: new Float32Array(1600).fill(0.1) });   // a tenth of a second of sound
  St.micFeed(); await tick();
  out.draft = St.micDraft(); out.on = [...box.classList.on];
  out.aria = els["#mic-draft"].attrs;
  words = { ok: true, state: "loading", text: "", tail: "" }; St.micFeed(); await tick();
  out.loading = strip(St.micDraft());
  St.mocks.dictate_stop = (...a) => { calls.push(["dictate_stop", ...a]); out.writing = strip(St.micBtn()); return { ok: true, text: "the variance in week 3", lang: "en" }; };
  A.mic(); await tick(60);
  out.state2 = St.mic.state; out.box = ta.value; out.input = S.chat.input; out.on2 = [...box.classList.on];
  out.used = !!store["studia-mic-used"]; out.live = store["studia-mic-live"];
  out.calls = calls.filter((x) => x[0].startsWith("dictate") || x[0] === "ctx" || x[0] === "track-stop" || x[0] === "worklet").map((x) => x[0] === "dictate_feed" ? [x[0], x[1], x[2].length > 0] : x[0] === "dictate_stop" ? [x[0], x[1], x[2].length] : x);
""")
    assert 'data-act="mic"' in out["idle"] and "Talk instead of typing" in out["idle"]
    assert out["state1"] == "listening" and out["listening"].startswith("Listening… 0:00")
    assert out["hint"] == "Explain Start talking…"
    assert ('<span class="mic-said">the variance</span><span class="mic-gap" aria-hidden="true"> </span>'
            '<span class="mic-tail" aria-hidden="true">in week</span>') in out["draft"]   # (greyed: not read out)
    assert out["draft"].startswith('<span class="mic-before" aria-hidden="true">Explain </span>')
    assert out["on"] == ["mic-on"] and out["aria"] == {"aria-live": "polite"}  # the box as it will be, typed text first
    assert out["loading"] == "Explain Getting ready… keep talking."
    assert out["writing"] == "Getting ready…"                  # Stop while the model still loads: it says so
    assert out["state2"] == "idle" and out["box"] == "Explain the variance in week 3" == out["input"] and out["on2"] == []
    assert out["used"] and out["live"] == "1"
    names = [c[0] for c in out["calls"]]
    assert names[0] == "dictate_available" and "dictate_warm" not in names    # never used here: not loaded ahead
    assert ["ctx", 16000] in out["calls"] and ["dictate_feed", "s1", True] in out["calls"]
    assert names.index("dictate_ready") < names.index("dictate_start") < names.index("dictate_stop")
    # Stop takes what the worklet still held (a tenth of a second: 1600 samples, base64 of 3200 bytes)
    assert names.index("worklet") < names.index("dictate_stop")
    assert ["dictate_stop", "s1", 4268] in out["calls"] and "track-stop" in names    # and the microphone is let go


@node
def test_where_it_isnt_live_there_is_no_mic(tmp_path):
    out = run(tmp_path, """
  spy("dictate_available", { ok: true, live: false });
  out.before = St.micBtn(); await tick();
  out.after = St.micBtn();
  out.warmed = calls.some((x) => x[0] === "dictate_warm");
""")
    assert out["before"] == out["after"] == '<span id="mic" hidden></span>' and not out["warmed"]


@node
def test_the_sound_goes_as_16_khz_16_bit_samples(tmp_path):
    out = run(tmp_path, """
  const dec = (b) => { const s = Buffer.from(b, "base64"); return Array.from({ length: s.length / 2 }, (_, i) => s.readInt16LE(i * 2)); };
  out.same = dec(St.micPcm([new Float32Array([0, 0.5, -0.5, 1, -1])], 16000));
  out.down = dec(St.micPcm([new Float32Array(4800).fill(0.25)], 48000)).length;     // a tenth of a second at 48 kHz
""")
    assert out["same"] == [0, 16383, -16384, 32767, -32768]
    assert out["down"] == 1600


@node
def test_esc_throws_the_words_away_and_a_failure_is_said(tmp_path):
    out = run(tmp_path, """
  St.micBtn(); await tick();
  await A.mic(); await tick();
  St.micFeed(); await tick();
  mine("keydown").forEach((f) => f({ key: "Escape", preventDefault() {}, stopPropagation() {} }));
  await tick();
  out.esc = [St.mic.state, ta.value, calls.filter((x) => x[0] === "dictate_cancel").map((x) => x[1]), !!els["#mic-draft"], calls.some((x) => x[0] === "dictate_stop")];
  await A.mic(); await tick();
  words = { ok: false, why: "slow", error: "Live typing needs a graphics card." };
  St.micFeed(); await tick();
  out.fail = [St.mic.state, toasts.slice(), St.micBtn()];
""")
    assert out["esc"] == ["idle", "Explain", ["s1"], False, False]
    assert out["fail"][0] == "idle" and out["fail"][1] == [["Live typing needs a graphics card.", "info", None]]
    assert out["fail"][2] == '<span id="mic" hidden></span>'            # not offered from then on


@node
def test_send_while_listening_stops_and_sends_the_words(tmp_path):
    out = run(tmp_path, """
  const M = St.mic;
  const enter = () => { let held = false; const e = { key: "Enter", target: ta, preventDefault() { held = true; }, stopImmediatePropagation() {}, stopPropagation() {} };
    mine("keydown").forEach((f) => f(e)); return held; };
  out.idle = enter();                                      // (the mic off: Enter is app.js's own)
  St.micBtn(); await tick();
  await A.mic(); await tick();
  St.micFeed(); await tick();
  out.listening = enter(); await tick(60);
  out.after = [M.state, ta.value, calls.filter((x) => x[0] === "send").map((x) => x[1]), toasts.slice()];
  // Send pressed again while the last words are being written: they go once they're in
  ta.value = "";
  St.mocks.dictate_stop = () => new Promise((r) => later(() => r({ ok: true, text: "and the mean", lang: "en" }), 40));
  await A.mic(); await tick();
  A.mic(); await tick(5);
  out.writing = [M.state, enter()]; await tick(80);
  out.sent = calls.filter((x) => x[0] === "send").map((x) => x[1]);
  // nothing heard: nothing sent
  St.mocks.dictate_stop = () => ({ ok: false, why: "nothing", error: "I didn't hear anything." });
  await A.mic(); await tick(); enter(); await tick(60);
  out.nothing = calls.filter((x) => x[0] === "send").length;
""")
    assert out["idle"] is False
    assert out["listening"] is True
    assert out["after"] == ["idle", "Explain the variance in week 3", ["Explain the variance in week 3"], []]
    assert out["writing"] == ["writing", True] and out["sent"][-1] == "and the mean"
    assert out["nothing"] == 2


@node
def test_its_model_loads_ahead_only_for_students_who_use_the_mic(tmp_path):
    body = """
  St.micBtn(); await tick(); St.micBtn(); St.micBtn(); await tick();
  out.shown = calls.filter((x) => x[0] === "dictate_warm").length;
  mine("pointerover").forEach((f) => f({ target: { closest: (s) => (s === "#mic" ? {} : null) } }));
  mine("focusin").forEach((f) => f({ target: { closest: (s) => (s === "#mic" ? {} : null) } }));
  out.hover = calls.filter((x) => x[0] === "dictate_warm").length;
  await A.mic(); await tick(); A.mic(); await tick(60);       // used: loaded ahead once more, next time the box shows
  St.micBtn(); St.micBtn(); await tick();
  out.used = calls.filter((x) => x[0] === "dictate_warm").length;
"""
    never = run(tmp_path, body)
    recent = run(tmp_path, body, {"studia-mic-used": str(int(time.time() * 1000) - 86400000), "studia-mic-live": "1"})
    old = run(tmp_path, body, {"studia-mic-used": str(int(time.time() * 1000) - 30 * 86400000)})
    assert (never["shown"], never["hover"], never["used"]) == (0, 1, 2)      # the pointer on the mic: it loads then
    assert (recent["shown"], recent["hover"], recent["used"]) == (1, 1, 2)   # once, however often the box is drawn
    assert (old["shown"], old["hover"]) == (0, 1)


@node
def test_the_mic_is_there_when_the_box_is_first_drawn_as_last_known(tmp_path):
    out = run(tmp_path, "out.first = St.micBtn();", {"studia-mic-live": "1"})
    assert 'data-act="mic"' in out["first"]
    out = run(tmp_path, "out.first = St.micBtn();", {"studia-mic-live": "0"})
    assert out["first"] == '<span id="mic" hidden></span>'


@node
def test_a_card_found_too_slow_turns_the_mic_off_after_the_words(tmp_path):
    out = run(tmp_path, """
  St.micBtn(); await tick();
  spy("dictate_stop", { ok: true, text: "the variance", lang: "en", slow: true, error: "too slow: Win+H" });
  await A.mic(); await tick(); A.mic(); await tick(60);
  out.r = [ta.value, toasts.slice(), St.micBtn(), store["studia-mic-live"]];
""")
    assert out["r"] == ["Explain the variance", [["too slow: Win+H", "info", None]], '<span id="mic" hidden></span>', "0"]
