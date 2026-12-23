"""Talking instead of typing in the chat (web/mic.js): what the student says is written into the chat's box while they
talk, on this PC, with the speech model they picked (Settings → Lectures), in Turkish or English as it was spoken. The
words are read and changed before Send.

Live (5.0, owner: "text appears as you speak, as in ChatGPT or Claude"): the page sends the microphone's sound every
quarter of a second (16 kHz samples, live_feed); a thread of its own (Live) turns the part still being said into text
again every half second and the page shows it, its last words greyed until two guesses agree. Stop sends the last
quarter second and gets the words at once (live_stop: one more pass over the open part, ~0.3 s on the card). Whisper
reads 30 s at a time, so a guess's listening part costs the same for 1 s or 20 s of talk, but its writing grows with the
words (measured, RTX 4070 laptop, Fast & accurate: 190-280 ms for a sentence, 0.4 s at 4 s and 0.8 s at 20 s of talk on
a busy PC): an open part longer than COMMIT_S has its finished sentences fixed and is read on from there. Its language
(Turkish or English) is decided once, from the first seconds of speech, and kept (LOCK_S); a short question stopped
before then keeps the language its last guess had (no extra reads at Stop).

Only on a graphics card (live_available): on a processor one guess took 7.6-11 s (Fast & accurate, i7-13700H), not
live at all, so the mic isn't offered there. A card too slow for it (guesses over SLOW_GUESS_S, with no lecture beside
them) turns the mic off for that model for a week (SLOW_KEEP_S). Nothing leaves the PC and nothing is kept: the sound
is in memory only, its words are not saved or logged (only how long it took). The model is the lectures' own
(jobs.dictation_engine). A lecture being transcribed finishes the batch in hand and waits between its passages while
the mic is on (jobs.mic_start, lectures_wait, mic_end), then goes on. Never another model: without the chosen one on this PC the mic says so.

Turned off for now (5.3.0, owner: too slow even on his PC): features.CHAT_MIC. While it is off nothing here starts,
holds a lecture or loads the speech model (ready, warm, prepare and live_start refuse).
"""

from __future__ import annotations

import base64
import binascii
import logging
import re
import threading
import time
import uuid
from typing import Any, Optional

import numpy as np

from . import features
from .i18n import t

log = logging.getLogger("studia")

SR = 16000
MIN_SPEECH_S = 0.3          # less speech than this: nothing was said
SURE_LANG = 0.85            # Turkish or English this sure (of the two): decoded in that language only
PAD_S = 0.25                # kept around the speech found
STEP_S = 0.4                # a new guess at most this often (each takes ~0.25 s on the card)
LOCK_S = 2.0                # this much speech heard: its language is decided and kept
LANG_S = 3.0                # (from at most this much of it)
COMMIT_S = 20.0             # an open part longer than this: its finished sentences are fixed (Whisper reads 30 s)
MAX_S = 125                 # the page stops at 2 minutes; more sound than this is not taken
IDLE_S = 5.0                # no sound from the page for this long: it was closed, the mic ends
STOP_WAIT_S = 20.0          # Stop waits at most this long for the last pass once the model is loaded
LOAD_WAIT_S = 180.0         # and while it still loads (9-15 s on an RTX 4070 laptop; a slow disk or card takes longer)
PROMPT_CHARS = 200          # the fixed words before the open part, given to the model as context
TAIL_MIN_S = 0.15           # after fixed words, a last sentence this short is still read ("Yes.")
SLOW_GUESS_S = 1.2          # a card whose guesses take longer than this (median, talk under SLOW_UPTO_S) isn't live
SLOW_UPTO_S = 10.0
SLOW_AFTER = 3              # judged from this many guesses (the first one after loading not counted)
SLOW_KEEP_S = 7 * 86400     # the mic stays off for that model this long, then is tried again
SLOW_KEY = "mic_slow"       # (library meta: {model: when})
DROPPED = 0.7               # Stop's careful pass kept fewer words than this share of the last live guess: words dropped
# Whisper's well-known made-up lines (learnt from video subtitles), written for a cough or a click the speech check let
# through: a sentence that is only one of these is never put in the box
MADE_UP = ("Altyazı M.K.", "Altyazı: M.K.", "İzlediğiniz için teşekkürler", "İzlediğiniz için teşekkür ederim",
           "Abone olmayı unutmayın", "Abone olun", "Beğenmeyi unutmayın", "Thanks for watching",
           "Thank you for watching", "Please subscribe", "Don't forget to subscribe",
           "Subtitles by the Amara.org community")


class DictateError(RuntimeError):
    """Said to the student as it is. ``why``: "no_model" (the speech model isn't on this PC), "setup" (still
    downloading), "other" (a lecture runs with the model chosen before), "nothing" (no speech heard), "slow" (the
    model is on the processor: not live), "gone" (the mic ended meanwhile), "bad"."""

    def __init__(self, message: str, why: str) -> None:
        super().__init__(message)
        self.why = why


def model_label(model: str) -> str:
    from .engine.models import MODEL_PRESETS

    return t(MODEL_PRESETS[model]["label"]) if model in MODEL_PRESETS else model


def _nothing() -> str:
    return t("I didn't hear anything. Try again a little closer to the mic.")


def _slow() -> str:
    return t("Live typing needs a graphics card this PC can use for the speech model. Windows' own typing by voice "
             "works: Win+H.")


def _off() -> str:
    """The mic is turned off for now (features.CHAT_MIC): the page never shows it then, so this is never seen there."""
    return t("The mic can't be used in this window.")


def _too_slow_now() -> str:
    return t("This PC's graphics card is too slow for live typing with this speech model, so the mic is off. Windows' "
             "own typing by voice works: Win+H.")


# ------------------------------------------------------------------ where the mic is offered
def live_available(jobs: Any, settings: Any) -> bool:
    """The mic is offered only where its words come while the student talks: the speech model runs on an NVIDIA card
    the app can use. The loaded model's device when it is loaded (a card that couldn't load it put it on the
    processor); else the app's own card check (engine.models.resolve_device without loading the card's libraries:
    nvidia-smi, cuBLAS on this PC, a card not too old and not failed before; Settings → "Processor" never)."""
    if str(getattr(settings, "device", "auto") or "auto").lower() == "cpu":
        return False
    if too_slow(jobs, str(getattr(settings, "model", "") or "")):
        return False
    device = jobs.engine_device() if jobs is not None and hasattr(jobs, "engine_device") else ""
    if device:
        return device == "cuda"
    try:
        return _card_usable(str(getattr(settings, "device", "auto") or "auto").lower())
    except Exception:  # noqa: BLE001 - not known: not offered
        log.debug("The card check for the mic failed", exc_info=True)
        return False


_card_seen: dict[str, tuple[float, bool]] = {}


def _card_usable(pref: str) -> bool:
    """resolve_device's answer for the card, without loading CTranslate2 (asked again after a minute at most)."""
    seen = _card_seen.get(pref)
    if seen and time.monotonic() - seen[0] < 60:
        return seen[1]
    from .engine.models import _card_unusable, cublas_available, detect_gpu

    ok = bool(cublas_available() and detect_gpu(quick=True)["available"] and (pref == "cuda" or not _card_unusable()))
    _card_seen[pref] = (time.monotonic(), ok)
    return ok


def _slow_seen(jobs: Any) -> dict[str, float]:
    import json

    try:
        got = json.loads(jobs.lib.get_meta(SLOW_KEY) or "{}")
    except Exception:  # noqa: BLE001 - no library (tests) or a bad value: none seen
        return {}
    return {str(k): float(v) for k, v in got.items() if isinstance(v, (int, float))} if isinstance(got, dict) else {}


def too_slow(jobs: Any, model: str) -> bool:
    """This model's guesses were too slow on this PC's card in the last SLOW_KEEP_S (mark_slow): no mic for it."""
    when = _slow_seen(jobs).get(model) if jobs is not None and model else None
    return when is not None and 0 <= time.time() - when < SLOW_KEEP_S


def mark_slow(jobs: Any, model: str) -> None:
    import json

    seen = _slow_seen(jobs)
    seen[model] = time.time()
    try:
        jobs.lib.set_meta(SLOW_KEY, json.dumps(seen))
    except Exception:  # noqa: BLE001 - not kept: judged again next time
        log.debug("Couldn't keep the mic's slow card", exc_info=True)


def ready(jobs: Any, settings: Any) -> dict[str, Any]:
    """Can the mic's words be written now? {"ready": bool, "why", "error", "model", "label"}. When it can, a lecture
    being transcribed finishes the batch in hand while the student talks and then waits (jobs.mic_start: until the
    words are in, the mic is cancelled, or 135 s), and a model on this PC that isn't loaded starts loading (prepare)."""
    from .engine.models import model_is_downloaded

    model = str(getattr(settings, "model", "") or "")
    out: dict[str, Any] = {"ready": False, "why": "", "error": "", "model": model, "label": model_label(model)}
    if not features.CHAT_MIC:            # turned off for now (5.3.0): nothing held, nothing loaded
        out.update(why="off", error=_off())
    elif jobs is not None and jobs.setup_busy():
        out.update(why="setup", error=t("The speech model is still downloading. Try the mic once it's done."))
    elif not model or not model_is_downloaded(model):
        # (it comes with the first lecture transcribed: Settings has no download of its own)
        out.update(why="no_model", error=t("Your speech model isn't on this PC yet. Transcribe a lecture and it "
                                           "downloads."))
    elif not live_available(jobs, settings):
        out.update(why="slow", error=_too_slow_now() if too_slow(jobs, model) else _slow())
    else:
        out["ready"] = True
        if jobs is not None and hasattr(jobs, "mic_start"):
            jobs.mic_start()
        prepare(jobs)
    return out


def warm(jobs: Any, settings: Any) -> bool:
    """The chat's box is shown with the mic in it: its speech model loads now, unless it is loaded already (a cold load
    took 12-14 s in the app on an RTX 4070 laptop: pressed first, the words came only then). Freed as after a lecture,
    10 minutes after its last use. True: it loads."""
    from .engine.models import model_is_downloaded

    model = str(getattr(settings, "model", "") or "")
    if (not features.CHAT_MIC or jobs is None or jobs.setup_busy() or jobs.engine_loaded() or not model
            or not model_is_downloaded(model) or not live_available(jobs, settings)):
        return False
    prepare(jobs)
    return True


def cancel(jobs: Any, sid: str = "") -> None:
    """The mic was pressed but nothing is sent (Esc, the chat left, the microphone refused): its live part stops, the
    lectures go on, and a model loaded only for it is freed soon (jobs.mic_end)."""
    s = _sessions.pop(sid, None) if sid else None
    if s is not None:
        s.cancel()
    if jobs is not None and hasattr(jobs, "mic_end"):
        jobs.mic_end(False)


_preparing = threading.Lock()


def prepare(jobs: Any) -> None:
    """Load the chosen speech model in the background (the mic was pressed: by the time the microphone is on it is
    there, or nearly). Not when it is loaded, or loading already."""
    if not features.CHAT_MIC or jobs is None or jobs.engine_loaded() or not _preparing.acquire(blocking=False):
        return

    def run() -> None:
        try:
            with jobs.dictation_engine(preparing=True) as engine:
                engine.ensure_model(lambda *a: None, None)
        except Exception:  # noqa: BLE001 - the live part tries again and says what is wrong
            log.info("Loading the speech model for the mic failed", exc_info=True)
        finally:
            _preparing.release()

    threading.Thread(target=run, name="mic-model", daemon=True).start()


# ------------------------------------------------------------------ turning sound into words
def speech_span(audio: np.ndarray, min_s: float = MIN_SPEECH_S) -> Optional[tuple[int, int]]:
    """Where the speech is (first start to last end, with a little around it), or None when there is less than
    ``min_s`` of it."""
    from faster_whisper.vad import VadOptions

    from .engine.vad import get_speech_timestamps
    from .nativeload import import_onnxruntime

    if len(audio) < SR * min_s:
        return None
    import_onnxruntime()                 # (never while the speech model's libraries load: nativeload)
    spans = get_speech_timestamps(audio, VadOptions(threshold=0.5, min_speech_duration_ms=150,
                                                    min_silence_duration_ms=400, speech_pad_ms=150))
    if not spans or sum(int(s["end"]) - int(s["start"]) for s in spans) < SR * min_s:
        return None
    pad = int(PAD_S * SR)
    return max(0, int(spans[0]["start"]) - pad), min(len(audio), int(spans[-1]["end"]) + pad)


def language_odds(wm: Any, audio: np.ndarray) -> tuple[str, float]:
    """Turkish or English, whichever the model finds likelier, and how sure it is of it between the two (0.5-1)."""
    try:
        _, _, probs = wm.detect_language(audio)
    except Exception:  # noqa: BLE001 - English then, not sure
        log.debug("Language detection for the mic failed", exc_info=True)
        return "en", 0.5
    p = {k: float(v) for k, v in probs if k in ("en", "tr")}
    en, tr = p.get("en", 0.0), p.get("tr", 0.0)
    if en + tr <= 0:
        return "en", 0.5
    best = "tr" if tr > en else "en"
    return best, max(en, tr) / (en + tr)


def _decode(wm: Any, audio: np.ndarray, lang: str, beam: int, prompt: str = "",
            stamps: bool = False) -> tuple[str, float, list[tuple[float, str]]]:
    """The words in ``lang``, how sure the model was of them (mean log-probability per token) and, with ``stamps``,
    each sentence's start (seconds) and words."""
    segments, _ = wm.transcribe(audio, language=lang, task="transcribe", beam_size=beam, vad_filter=False,
                                condition_on_previous_text=False, without_timestamps=not stamps,
                                initial_prompt=prompt or None)
    texts, parts, score, n = [], [], 0.0, 0
    for s in segments:                          # (a generator: the work happens here)
        text = _real(" ".join(str(s.text or "").split()))
        if text:
            texts.append(text)
            parts.append((float(getattr(s, "start", 0.0) or 0.0), text))
            w = max(1, len(text.split()))
            score += float(getattr(s, "avg_logprob", -1.0)) * w
            n += w
    return " ".join(texts).strip(), (score / n if n else -99.0), parts


def _plain(s: str) -> str:
    """Lower case, no accents or marks ("İzlediğiniz için" → "izlediginiz icin")."""
    import unicodedata

    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


_MADE_UP = {_plain(p) for p in MADE_UP}


def _real(text: str) -> str:
    """``text`` without its sentences that are only one of Whisper's made-up lines (MADE_UP)."""
    if not text:
        return text
    kept = [p for p in re.split(r"(?<=[.!?])\s+", text) if _plain(p) not in _MADE_UP]
    return " ".join(kept).strip()


def _word(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def settled(before: str, now: str) -> tuple[str, str]:
    """``now`` split into the words the last guess agreed on (shown as they are) and the rest (greyed: it may still
    change while the student talks)."""
    a, b = before.split(), now.split()
    k = 0
    while k < min(len(a), len(b)) and _word(a[k]) == _word(b[k]):
        k += 1
    if k == len(b) and k:                       # all agreed: the last word may still grow ("vari" → "variance")
        k -= 1
    return " ".join(b[:k]), " ".join(b[k:])


def _join(a: str, b: str) -> str:
    return f"{a} {b}".strip() if a and b else a or b


class Live:
    """One press of the mic: the sound so far, the words fixed, the open part's last guess. Its thread (run) owns the
    speech model while the mic is on; the page's calls only add sound and read the words."""

    def __init__(self, jobs: Any) -> None:
        self.id = uuid.uuid4().hex
        self.jobs = jobs
        self._cv = threading.Condition()
        self._chunks: list[np.ndarray] = []
        self._n = 0                     # samples heard
        self._seen = 0                  # samples the last guess covered
        self.base = 0                   # where the open part starts (samples)
        self.fixed = ""                 # the words before it (fixed)
        self.guess = ""                 # the open part's last guess
        self.before = ""                # the one before it
        self.lang: Optional[str] = None  # decided (kept from then on)
        self.lang_guess = ""
        self.state = "loading"          # loading → live → done | error | cancelled
        self.why = ""
        self.error = ""
        self.final: Optional[str] = None
        self._stop = False
        self._fed = time.monotonic()
        self._live_at = 0.0             # when the model was ready (Stop's wait for the last pass counts from then)
        self.guesses = 0
        self.model = ""
        self._took: list[float] = []    # how long the live guesses took (the card's speed: SLOW_GUESS_S)
        self.slow = False
        self.thread = threading.Thread(target=self.run, name="mic-live", daemon=True)

    # ---- the page's side
    def feed(self, pcm: bytes) -> None:
        x = np.frombuffer(pcm[: len(pcm) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
        with self._cv:
            self._fed = time.monotonic()
            room = MAX_S * SR - self._n
            if len(x) and room > 0 and not self._stop:
                x = x[:room]
                self._chunks.append(x)
                self._n += len(x)
            self._cv.notify_all()

    def view(self) -> dict[str, Any]:
        with self._cv:
            if self.state in ("error", "cancelled"):
                return {"ok": False, "why": self.why or "gone", "error": self.error or _nothing()}
            text, tail = settled(self.before, self.guess)
            return {"ok": True, "state": self.state, "text": _join(self.fixed, text), "tail": tail,
                    "lang": self.lang or self.lang_guess}

    def stop(self, pcm: bytes = b"") -> dict[str, Any]:
        """The last bit of sound, then the words: waits for the open part's last pass, and before it for the model
        still loading (LOAD_WAIT_S: the words said meanwhile are kept, not thrown away after STOP_WAIT_S)."""
        if pcm:
            self.feed(pcm)
        with self._cv:
            self._stop = True
            self._cv.notify_all()
            t0 = time.monotonic()
            while self.final is None and self.state not in ("error", "cancelled"):
                now = time.monotonic()
                if now - t0 > LOAD_WAIT_S or (self.state != "loading" and now - max(t0, self._live_at) > STOP_WAIT_S):
                    break
                self._cv.wait(0.05)
            if self.final is None and self.state not in ("error", "cancelled"):
                self._fail(t("That took too long. Try the mic again."), "bad")     # (its thread ends at its next step)
            if self.final is None:
                return {"ok": False, "why": self.why or "gone", "error": self.error or _nothing()}
            slow = {"slow": True, "error": _too_slow_now()} if self.slow else {}
            if not self.final:
                return {"ok": False, "why": "nothing", "error": _nothing()}
            return {"ok": True, "text": self.final, "lang": self.lang or self.lang_guess, **slow}

    def cancel(self) -> None:
        with self._cv:
            if self.state not in ("done", "error"):
                self.state = "cancelled"
            self._cv.notify_all()

    def _fail(self, message: str, why: str) -> None:
        self.state, self.error, self.why = "error", message, why
        self._cv.notify_all()

    # ---- its own thread
    def run(self) -> None:
        from .jobs import EngineBusy

        started, used = time.monotonic(), False
        try:
            with self.jobs.lectures_wait(), self.jobs.dictation_engine() as engine:
                engine.ensure_model(lambda *a: None, None)
                wm = getattr(engine, "whisper", None)
                if wm is None:
                    raise DictateError(t("The speech model couldn't be used for the mic."), "bad")
                if getattr(engine, "device", "") != "cuda":     # (the card couldn't load it: not live)
                    raise DictateError(_slow(), "slow")
                self.model = str(getattr(engine, "model_name", "") or "")
                me = threading.get_native_id()
                _drive([me], True)              # its own priority on the card, as a lecture's batches
                try:
                    with self._cv:
                        if self.state == "loading":
                            self.state = "live"
                            self._live_at = time.monotonic()
                            self._cv.notify_all()
                    used = self._loop(wm)
                finally:
                    _drive([me], False)
        except EngineBusy as exc:
            with self._cv:
                self._fail(str(exc), exc.why)
        except DictateError as exc:
            with self._cv:
                self._fail(str(exc), exc.why)
        except Exception:  # noqa: BLE001 - the mic says so; a lecture never notices
            log.warning("The mic's live typing failed", exc_info=True)
            with self._cv:
                self._fail(t("The speech model couldn't be used for the mic."), "bad")
        finally:
            _sessions.pop(self.id, None)
            if hasattr(self.jobs, "mic_end"):
                self.jobs.mic_end(used)          # (the model stays as after a lecture when used)
            if used:
                log.info("Mic: %.1f s of sound written live (%d guesses, %.1f s in all)", self._n / SR, self.guesses,
                         time.monotonic() - started)
            if self.slow and self.model:
                log.info("Mic: a guess took %.1f s on this card (over %.1f s): not live, the mic is off for %s",
                         sorted(self._took)[len(self._took) // 2], SLOW_GUESS_S, self.model)
                mark_slow(self.jobs, self.model)

    def _loop(self, wm: Any) -> bool:
        """Guess the open part again whenever STEP_S of new sound is in; once Stop came, a last careful pass. True when
        the words were given."""
        last = 0.0
        while True:
            with self._cv:
                while True:
                    if self.state in ("cancelled", "error"):      # (Esc, or Stop gave up waiting)
                        return False
                    if self._stop:
                        break
                    if time.monotonic() - self._fed > IDLE_S:     # the page went away without a word
                        self.state = "cancelled"
                        return False
                    if self._n - self._seen >= STEP_S * SR / 2 and time.monotonic() - last >= STEP_S:
                        break
                    self._cv.wait(0.05)
                final, n = self._stop, self._n
                audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
                self._chunks = [audio] if len(audio) else []
            last = time.monotonic()
            self._pass(wm, audio[:n], final)
            if not final:
                self._timed(time.monotonic() - last, n)
            if final:
                with self._cv:
                    if self.state in ("cancelled", "error"):
                        return False
                    self.state = "done"
                    self._cv.notify_all()
                return True

    def _timed(self, took: float, n: int) -> None:
        """A live guess took ``took`` seconds: SLOW_AFTER of them (the first after loading not counted, talk under
        SLOW_UPTO_S, no lecture beside them) over SLOW_GUESS_S at the median: this card isn't live (mark_slow)."""
        busy = getattr(self.jobs, "busy", None)
        if self.guesses <= 1 or n > SLOW_UPTO_S * SR or self.slow or (callable(busy) and busy()):
            return
        self._took.append(took)
        if len(self._took) >= SLOW_AFTER and sorted(self._took)[len(self._took) // 2] > SLOW_GUESS_S:
            self.slow = True

    def _pass(self, wm: Any, audio: np.ndarray, final: bool) -> None:
        part = audio[self.base:]
        # (after fixed words the student is talking: a last short sentence, "Yes.", is still read)
        span = speech_span(part, TAIL_MIN_S) if final and self.fixed else speech_span(part)
        self.guesses += 1
        if span is None:
            with self._cv:
                self._seen = len(audio)
                if final:
                    self.final = self.fixed
                elif not self.fixed:
                    self.guess = self.before = ""
            return
        x = part[span[0]:span[1]]
        if self.lang is None:
            if final and self.lang_guess and len(x) < 2 * LOCK_S * SR:
                # a short question stopped before its language was decided: its last guess's, no more reads at Stop
                # (a language check and, unsure, two more passes took Stop over 0.7 s)
                self.lang = self.lang_guess
            else:
                best, sure = language_odds(wm, x[: int(LANG_S * SR)])
                if sure >= SURE_LANG or (final and len(x) < LOCK_S * SR):
                    if final or len(x) >= LOCK_S * SR:
                        self.lang = best
                    else:
                        self.lang_guess = best
                elif len(x) >= LOCK_S * SR:
                    self.lang = self._likelier(wm, x)
                else:
                    self.lang_guess = best
        lang = self.lang or self.lang_guess or "en"
        prompt = self.fixed[-PROMPT_CHARS:]
        if not final and len(x) > COMMIT_S * SR:
            text, _, parts = _decode(wm, x, lang, 5, prompt, stamps=True)
            if len(parts) >= 2:              # all but the sentence still being said are fixed
                done = " ".join(p[1] for p in parts[:-1])
                with self._cv:
                    self.fixed = _join(self.fixed, done)
                    self.base += span[0] + int(parts[-1][0] * SR)
                    self.guess = self.before = parts[-1][1]
                    self._seen = len(audio)
                return
        else:
            text, _, _ = _decode(wm, x, lang, 5 if final else 1, prompt)
            if final:
                text = self._kept_all(wm, x, lang, prompt, text)
        with self._cv:
            self._seen = len(audio)
            if final:
                self.final = _join(self.fixed, text)
            else:
                self.before, self.guess = self.guess, text
            self._cv.notify_all()

    def _kept_all(self, wm: Any, x: np.ndarray, lang: str, prompt: str, text: str) -> str:
        """Stop's careful pass in one language leaves out what was said in the other (measured: "Hocam, bu haftaki
        Laplace transform konusunu ... I did not understand the second example." read in English kept only its last
        sentence, while the live guesses had all of it): with far fewer words than the last live guess, the open part
        is read once more in the other language, kept when it has the words the guess had (~0.3 s more, only then)."""
        live = len(self.guess.split())
        if live < 4 or len(text.split()) >= DROPPED * live:
            return text
        other = _decode(wm, x, "en" if lang == "tr" else "tr", 5, prompt)[0]
        n = len(other.split())
        return other if n > len(text.split()) and n >= DROPPED * live else text

    def _likelier(self, wm: Any, x: np.ndarray) -> str:
        """Not sure between Turkish and English: both read once, the surer one kept."""
        en = _decode(wm, x, "en", 1)[1]
        tr = _decode(wm, x, "tr", 1)[1]
        return "tr" if tr > en else "en"


_sessions: dict[str, Live] = {}


def live_start(jobs: Any) -> dict[str, Any]:
    """The microphone is on (after ready): its live part starts. {"ok", "id"}. Another one still open is ended."""
    if not features.CHAT_MIC:
        return {"ok": False, "why": "off", "error": _off()}
    for old in list(_sessions.values()):
        old.cancel()
    s = Live(jobs)
    _sessions[s.id] = s
    s.thread.start()
    return {"ok": True, "id": s.id}


def _pcm(data_b64: str) -> bytes:
    try:
        return base64.b64decode(str(data_b64 or ""), validate=False)
    except (binascii.Error, ValueError):
        return b""


def live_feed(sid: str, data_b64: str) -> dict[str, Any]:
    """A quarter second more of sound (16 kHz, 16-bit, base64): the words so far {"ok", "text", "tail", "state"}."""
    s = _sessions.get(str(sid or ""))
    if s is None:
        return {"ok": False, "why": "gone", "error": _nothing()}
    s.feed(_pcm(data_b64))
    return s.view()


def live_stop(sid: str, data_b64: str = "") -> dict[str, Any]:
    """Stop: the last bit of sound, then all the words {"ok", "text", "lang"} (or {"ok": False, "why", "error"})."""
    s = _sessions.get(str(sid or ""))
    if s is None:
        return {"ok": False, "why": "gone", "error": _nothing()}
    return s.stop(_pcm(data_b64))


def _drive(ids: list[int], on: bool) -> None:
    try:
        from .osutil import drive_card

        drive_card(ids, on)
    except Exception:  # noqa: BLE001 - only a priority
        pass
