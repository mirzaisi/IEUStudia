"""Listening to YouTube videos for study plans. A candidate whose captions can't show what it teaches (it has none, they
are in another language, or YouTube's automatic ones are far too short or garbled: videos.caption_problem) is checked
by what is said in it all the same: its original sound track is downloaded (the smallest format, videos.download_audio),
transcribed on this PC with the app's own speech model, kept like captions (videos.remember_heard) and deleted. The
plan then checks it like a video with captions.

Lectures come first: nothing is listened to while one is transcribing or waiting to, and one queued meanwhile stops
the listening (the lecture doesn't wait behind it), and the chat's mic is waited for between passages, as a lecture
does. The speech model (speech_choice): on a PC that can use its NVIDIA card, the one the student picked, on the card
(the lectures' own engine, never a second copy of it); else the small model on the processor, also when the card can't
load the picked one (the engine would go on with it on the processor), but never on a Mac unless "Processor only" is
chosen (its lectures stop there too); without either, nothing is listened to.
A plan listens to at most MAX_VIDEOS videos, to the first LISTEN_S of each (LISTEN_CPU_S on the processor; none
longer than MAX_MINUTES: too much to download), for at most MAX_SOUND_S of sound in all (MAX_SOUND_CPU_S on the
processor) and MAX_WALL_S of its time; each video it leaves out says why ("skipped"). A video whose language YouTube
doesn't say is told apart by the model (Turkish or English): forced into the plan's language, a Turkish lecture came
back as an English translation and was taken for an English video.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from typing import Any, Callable, Optional

from . import unsure
from .cancel import Cancelled
from .paths import app_dir

log = logging.getLogger("studia")

MAX_VIDEOS = 8              # listened to per plan (with its rounds of more searches)
LISTEN_S = 45 * 60          # of a longer video only its start is listened to (and checked)
LISTEN_CPU_S = 20 * 60      # on the processor (a 41-minute video was more than all of MAX_SOUND_CPU_S: never heard)
MAX_MINUTES = 120           # a longer one's sound is too much to download
MAX_SOUND_S = 120 * 60      # sound per plan on the graphics card (large-v3 there: ~2-4 s a minute)
MAX_SOUND_CPU_S = 40 * 60   # on the processor (the small model there: ~10-15 s a minute)
MAX_WALL_S = 12 * 60        # of the plan's time
FAST_CPU_MODEL = "small"    # the model for the processor (engine.models.MODEL_PRESETS)

# why a video wasn't listened to ("skipped"): too_long, limit (MAX_VIDEOS a plan), time (MAX_WALL_S), lectures (they go
# first), no_model (no speech model on this PC), setup (still downloading), refused (YouTube), no_speech, failed


def speech_choice(settings: Any) -> tuple[str, str, str, str]:
    """The speech model to listen with: (model, device preference, where it runs - "cuda", "mps" or "cpu", "") - or
    ("", "", "", "no_model"). Owner's rule (15 Dec 2026): when this PC can use its NVIDIA card or its Mac's GPU - the
    lectures' own check (engine.models.resolve_device with Settings' device; "Processor only" means no) - the model the
    student picked, there: the lectures' own engine, loaded once and shared with them (JobManager.lend_engine). Else
    the small model on the processor (the picked one when it is Small). A picked model not on this PC yet: Small, and
    the log says so (not on a Mac's GPU: there "no_model" until its MLX files are here). A Mac whose GPU can't be
    reached (models.metal_missing: MLX doesn't load, or an Intel Mac) listens only with "Processor only" chosen, as its
    lectures run. Each plan's log says which one it listened with (listen)."""
    from .engine.models import GPU_DEVICES, metal_missing, model_is_downloaded, resolve_device

    model, device = str(getattr(settings, "model", "") or ""), str(getattr(settings, "device", "auto") or "auto")
    where, _ = resolve_device(device)
    gpu = where in GPU_DEVICES
    if not gpu and device.lower() != "cpu" and metal_missing():
        # its lectures stop and offer the processor (Engine.ensure_model): videos never go to Small on the processor
        # behind the student's back either (owner, 19 Dec 2026)
        log.info("Listening: this Mac's graphics processor can't be reached, and Processor only isn't chosen")
        return "", "", "", "no_model"
    # (a Mac's GPU has the model's MLX files, the processor CTranslate2's: models.mlx_model)
    if model and model_is_downloaded(model, on_cpu=not gpu):
        if gpu:
            return model, device, where, ""
        if model == FAST_CPU_MODEL:
            return model, device, "cpu", ""                   # the lectures' own engine
    if where == "mps":
        # a Mac on its GPU never listens with Small behind the student's back (owner, 19 Dec 2026): until the picked
        # model's MLX files are here (the first lecture downloads them), videos wait like on a PC without a model
        log.info("Listening: the picked speech model %s isn't on this Mac's graphics processor yet", model or "-")
        return "", "", "", "no_model"
    small = model_is_downloaded(FAST_CPU_MODEL, on_cpu=True)
    if model and not model_is_downloaded(model, on_cpu=not gpu):
        log.info("Listening: the picked speech model %s isn't on this PC (yet)%s", model,
                 f": {FAST_CPU_MODEL} on the processor instead" if small else "")
    if small:
        return FAST_CPU_MODEL, "cpu", "cpu", ""
    return "", "", "", "no_model"


def languages_for(info: Any, wanted: tuple[str, ...]) -> tuple[str, ...]:
    """The languages to transcribe a video in: the one it is spoken in (with English beside Turkish: Turkish teachers
    say the English terms); when YouTube doesn't say, Turkish and English both, the model telling which one it is (so a
    Turkish video in an English plan is heard as Turkish, and left out as in another language); else every language
    the plan wants."""
    from .videos import _base

    spoken = _base(getattr(info, "language", "") or "")
    bases = tuple(dict.fromkeys(_base(x) for x in wanted)) or ("en",)
    if spoken in bases:
        return ("tr", "en") if spoken == "tr" else (spoken,)
    if not spoken:
        return tuple(dict.fromkeys(("tr", "en", *bases)))
    return bases


class _Either:
    """Cancelled when the plan is stopped, or when a lecture is queued (it goes first): ``is_set`` is all the engine and
    the downloads ask."""

    def __init__(self, cancel: threading.Event, lectures: Callable[[], bool]) -> None:
        self.cancel, self.lectures = cancel, lectures

    def is_set(self) -> bool:
        return self.cancel.is_set() or self.lectures()


Progress = Callable[[int, int, str, float], None]      # (which, of how many, step "download" | "model" | "transcribe", fraction)


def listen(jobs: Any, settings: Any, todo: list[tuple[str, Any, str]], used: dict[str, Any], wanted: tuple[str, ...],
           cancel: threading.Event, progress: Optional[Progress] = None, who: str = "") -> dict[str, dict[str, Any]]:
    """Listens to the videos of ``todo`` - (video id, its VideoInfo, its captions' problem), most important first - as
    far as the plan's limits allow. ``used``: what the plan listened to before (videos, sound_s, wall_s; updated, with
    the "model" and "device" it last listened with). ``who``: the plan, for the log.
    Returns {video id: {"heard": True, "model", "device", "seconds"} or {"skipped": reason code}}; a video heard
    before (videos.heard) costs nothing. Raises Cancelled when the plan is stopped."""
    from . import videos

    out: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    todo = [x for x in todo if not (x[0] in seen or seen.add(x[0]))]
    if not todo:
        return out
    for k in ("videos", "sound_s", "wall_s"):
        used.setdefault(k, 0)
    lectures = (lambda: bool(jobs.busy())) if jobs is not None else (lambda: False)
    either = _Either(cancel, lectures)
    mic_wait = getattr(jobs, "mic_wait", None) if jobs is not None else None
    model, device, on, why = speech_choice(settings) if jobs is not None else ("", "", "", "no_model")
    if why:
        log.info("Plan %s can't listen to its videos: %s", who or "?", why)
    sound_cap = MAX_SOUND_CPU_S if on == "cpu" else MAX_SOUND_S
    upto = min(LISTEN_S, LISTEN_CPU_S) if on == "cpu" else LISTEN_S     # of each video, at most its first this
    stack: Optional[Any] = None                  # the borrowed engine, once a video needs it
    engine: Any = None
    started = time.monotonic()
    folder = app_dir() / "cache" / "listen"
    try:
        for i, (vid, info, problem) in enumerate(todo, 1):
            if cancel.is_set():
                raise Cancelled()
            if videos.heard(vid) is not None:
                out[vid] = {"heard": True, "cached": True}
                continue
            dur = float(getattr(info, "duration_s", 0) or 0)
            part = min(dur, upto) if dur else upto
            skip = (why or ("too_long" if dur > MAX_MINUTES * 60 else "")
                    or ("limit" if used["videos"] >= MAX_VIDEOS else "")
                    or ("time" if used["wall_s"] + (time.monotonic() - started) >= MAX_WALL_S
                        or used["sound_s"] + part > sound_cap else "")
                    or ("lectures" if lectures() else ""))
            if skip:
                out[vid] = {"skipped": skip}
                if skip == "lectures":
                    why = "lectures"                     # the rest wait for nothing either
                continue
            t0 = time.monotonic()

            def step(name: str, frac: float, i: int = i) -> None:
                if progress is not None:
                    progress(i, len(todo), name, frac)

            step("download", 0.0)
            try:
                path = videos.download_audio(vid, folder, cancel=either,
                                             progress=lambda d, n: step("download", d / n if n else 0.0))
            except videos.VideoError as exc:
                if cancel.is_set():
                    raise Cancelled() from exc
                if exc.kind == "cancelled":                 # a lecture was queued
                    out[vid] = {"skipped": "lectures"}
                    why = "lectures"
                    continue
                out[vid] = {"skipped": "refused", "error": str(exc)}
                if exc.kind in videos.BLOCKING_KINDS:      # YouTube refuses this connection: no more downloads now
                    why = "refused"
                continue
            try:
                samples = _decode(path, either, upto)
            except Exception as exc:  # noqa: BLE001 - a damaged or empty download
                if cancel.is_set():
                    raise Cancelled() from exc
                log.info("Couldn't decode the sound of %s: %s", vid, exc)
                out[vid] = {"skipped": "lectures" if lectures() else "failed"}
                continue
            finally:
                _unlink(path)
            if engine is None:
                step("model", 0.0)
                loading = lambda st, frac, d: step("model", frac)       # noqa: E731
                try:
                    stack, engine = _borrow(jobs, model, device, loading, either)
                    if on == "cuda" and not _on_card(engine):
                        # the card couldn't load the picked model (too little memory beside the offline AI, a driver):
                        # the engine went on with it on the processor, much too slow for the card's limits. It is given
                        # back (lend_engine lets the lectures' fallback go, so their next one tries the card again),
                        # and Small on the processor listens, within the processor's limits.
                        log.info("Plan %s: the graphics card couldn't load %s (%s): %s on the processor instead",
                                 who or "?", model, getattr(engine, "gpu_error", "") or "?", FAST_CPU_MODEL)
                        stack.__exit__(None, None, None)
                        stack = engine = None
                        model, device, on = FAST_CPU_MODEL, "cpu", "cpu"
                        sound_cap, upto = MAX_SOUND_CPU_S, min(LISTEN_S, LISTEN_CPU_S)
                        if not _downloaded(FAST_CPU_MODEL):
                            why = "no_model"
                            log.info("Plan %s can't listen to its videos: %s isn't on this PC", who or "?", model)
                            out[vid] = {"skipped": why}
                            continue
                        if used["sound_s"] + (min(dur, upto) if dur else upto) > sound_cap:
                            out[vid] = {"skipped": "time"}             # (the rest too: the processor's limits)
                            continue
                        samples = samples[:int(upto * _SAMPLE_RATE)]   # this video within them too
                        stack, engine = _borrow(jobs, model, device, loading, either)
                    used["model"] = model
                    used["device"] = _where(engine)
                    log.info("Plan %s listens to its videos with %s on the %s", who or "?", model,
                             {"cuda": "graphics card", "mps": "Mac's GPU"}.get(used["device"], "processor"))
                except Exception as exc:  # noqa: BLE001 - lectures came first, or the model doesn't load
                    if stack is not None:
                        stack.__exit__(None, None, None)
                    stack = engine = None
                    if cancel.is_set():
                        raise Cancelled() from exc
                    why = "lectures" if lectures() else str(getattr(exc, "why", "") or "no_model")
                    log.info("Plan %s: no speech model to listen with (%s on %s): %s", who or "?", model, on, exc)
                    out[vid] = {"skipped": why}
                    continue
            step("transcribe", 0.0)

            def heard_step(st: str, frac: float, d: str, step: Callable = step) -> None:
                if mic_wait is not None and st == "transcribe":
                    mic_wait(either)                     # the chat's mic first, between passages (as a lecture)
                step("transcribe", frac)

            try:
                tr = _transcribe(engine, samples, either, languages_for(info, wanted), heard_step)
            except Cancelled:
                if cancel.is_set():
                    raise
                out[vid] = {"skipped": "lectures"}
                why = "lectures"
                continue
            except Exception as exc:  # noqa: BLE001 - e.g. quality.NoSpeech, or the card ran out of memory
                if cancel.is_set():
                    raise Cancelled() from exc
                silent = exc.__class__.__name__ == "NoSpeech"
                (log.info if silent else log.warning)("Listening to %s failed: %s", vid, exc)
                out[vid] = {"skipped": "no_speech" if silent else "failed"}
                continue
            took = time.monotonic() - t0
            cues = [videos.Cue(s.start, s.end, " ".join(s.text.split())) for s in tr.segments
                    if s.text and s.text != "[unclear]" and not unsure.has_guess(s.text)]   # (a guess proves nothing)
            if sum(len(c.text.split()) for c in cues) < 20:
                out[vid] = {"skipped": "no_speech"}
                continue
            lang = max(tr.language_seconds, key=tr.language_seconds.get) if tr.language_seconds else ""
            where = _where(engine, tr.device)
            videos.remember_heard(vid, cues, lang or languages_for(info, wanted)[0], model=tr.model or model,
                                  device=where, why=problem, seconds=round(took, 1),
                                  upto=upto if dur > upto else 0)
            used["videos"] += 1
            used["sound_s"] += round(min(dur, upto) if dur else tr.duration_s, 1)
            out[vid] = {"heard": True, "model": tr.model or model, "device": where, "seconds": round(took, 1)}
            log.info("Plan %s listened to %s (%.0f s of sound) in %.1f s with %s on %s", who or "?", vid, dur, took,
                     model, where)
    finally:
        used["wall_s"] = round(used.get("wall_s", 0) + time.monotonic() - started, 1)
        if stack is not None:
            stack.__exit__(None, None, None)
        shutil.rmtree(folder, ignore_errors=True)
    return out


_SAMPLE_RATE = 16000        # (audio.SAMPLE_RATE: what _decode gives)


def _borrow(jobs: Any, model: str, device: str, progress: Callable, cancel: Any) -> tuple[Any, Any]:
    """The lectures' queue lends the speech model (JobManager.lend_engine), loaded: (its context, the engine). One
    that doesn't load is given back at once."""
    stack = jobs.lend_engine(model, device)
    engine = stack.__enter__()
    try:
        engine.ensure_model(progress, cancel)
    except BaseException:
        stack.__exit__(None, None, None)
        raise
    return stack, engine


def _on_card(engine: Any) -> bool:
    """The engine runs on a graphics processor: an NVIDIA card or a Mac's GPU."""
    return _where(engine) != "cpu"


def _where(engine: Any, fallback: str = "") -> str:
    """Where the engine runs: "cuda", "mps" (a Mac's GPU) or "cpu"."""
    device = str(getattr(engine, "device", "") or fallback or "")
    return "cuda" if device.startswith("cuda") else "mps" if device == "mps" else "cpu"


def _downloaded(model: str) -> bool:
    """The model is on this PC for the processor (a Mac's GPU has MLX files of its own: models.mlx_model)."""
    from .engine.models import model_is_downloaded

    return model_is_downloaded(model, on_cpu=True)


def _decode(path: Any, cancel: Any, upto: float = LISTEN_S) -> Any:
    from .audio import decode_audio

    return decode_audio(path, cancel, max_s=upto)


def _transcribe(engine: Any, samples: Any, cancel: Any, langs: tuple[str, ...], progress: Callable) -> Any:
    """One video's sound through the speech model, on the graphics card's own priority when it runs there (the app
    runs below the others while it works: see winutil.drive_card)."""
    on_card = getattr(engine, "device", "") == "cuda"
    me = threading.get_native_id()
    if on_card:
        _drive([me], True)
    try:
        return engine.transcribe(samples, progress, cancel, {}, languages=langs)
    finally:
        if on_card:
            _drive([me], False)


def _drive(ids: list[int], on: bool) -> None:
    try:
        from .osutil import drive_card

        drive_card(ids, on)
    except Exception:  # noqa: BLE001 - only a priority
        pass


def _unlink(path: Any) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
