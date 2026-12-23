"""Local transcription engine (faster-whisper / CTranslate2) with English-Turkish code-switching."""

from __future__ import annotations

import contextlib
import dataclasses as dc
import datetime as dt
import logging
import os
import sys
import threading
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any, Callable, Iterator, Optional, Sequence

import numpy as np

from .. import unsure
from ..cancel import Cancelled, check
from ..domain import Segment, Transcript
from ..i18n import num, t, tn
from ..nativeload import LOAD_LOCK, import_onnxruntime
from ..quality import NoSpeech, analyze_audio, analyze_transcript
from .core import (SR, UNCLEAR, DecodeOptions, Decoded, Unit, UnitDecoder, ai_writing, choose, clean_text,
                   hallucination_score, segment_language, sort_by_duration, speech_units, wait_for_ai,
                   without_made_up_lines)
from . import models as _models
from .models import (GPU_DEVICES, MODEL_PRESETS, CardFull, MacGpuFailed, delete_model, detect_gpu, download_model,
                     drop_damaged, local_model_path, model_is_downloaded, model_size_mb, resolve_device,
                     setup_cuda_dlls)

__all__ = ["Engine", "Cancelled", "NoSpeech", "MODEL_PRESETS", "detect_gpu", "model_is_downloaded",
           "delete_model", "ENGINE_VERSION", "Speech", "find_speech"]

# 2.1: numbers read out are kept whole (2.0's cleanup cut "0, 0, 0" to "0"). 2.2: made-up stock phrases ("Thank you."
# over chatter, core.made_up_lines) go. 2.3: speech that gave no words is listened to again (Engine._relisten) and what
# was understood stays, marked "[unclear, may be wrong: …]" (unsure.py); transcribing again is the only way an older
# transcript gets it, and the app does not offer it (the owner, 18 Dec 2026: the library is not transcribed again).
# What each fix means for transcripts made before it: engine_fixes.FIXES.
ENGINE_VERSION = "2.3"
# What a half-done lecture's checkpoint holds (the decoded passages, before finalize) depends on: up only with a
# change before finalize (speech units, prompts, decoding), not with one in finalize such as 2.2's. Its value is in
# the checkpoint's key, so "2.1" keeps the checkpoints of 4.2 (keyed by ENGINE_VERSION "2.1") good after the update.
DECODE_VERSION = "2.1"
MIN_CONF = 0.38                     # below this in both languages a passage makes no sense: it becomes [unclear]
RELISTEN_MIN_S = 1.5                # a passage that gave no words and is this long is listened to again (_relisten)
RELISTEN_SHARE = 0.15               # at most this share of a lecture's passages (the longest first)
RELISTEN_SURE = 0.55                # a second listen this sure keeps its words as they are; below, a marked guess
# Silero VAD's speech threshold: a window is speech above it. A recording where it finds under 8 s of speech is "no
# speech" (quality.analyze_audio). Measured (Nov 2026): a real lecture made as quiet as the owner's 12 "no speech"
# recordings (speech at -64 dBFS over their own hiss), or buried in loud noise, is still found at 0.5 wherever the
# speech model can make out words; a lower threshold found no lecture in any of them: under 0.2 near-silent audio gives
# "speech" that is only hiss (0.15: 5 minutes of it in a 42-minute recording), which the model turns into "Thank you."
# in every window. Those 12 were microphone-off recordings (quality.NEAR_SILENT_DBFS).
VAD_THRESHOLD = 0.5
Progress = Callable[[str, float, str], None]
Pace = Callable[[float, float], None]     # (share of the whole work this run did, seconds it took): Engine.transcribe


def _work(u: Unit) -> float:
    """A passage's share of the transcription time (see _decode_units)."""
    return 1.0 + u.dur / 12.0
log = logging.getLogger("studia")


def _memory_error(exc: BaseException) -> bool:
    """CTranslate2's words for running out of the graphics card's memory (as jobs._out_of_memory reads them)."""
    low = str(exc).lower()
    return "out of memory" in low or "alloc_failed" in low


def _commit_text() -> str:
    """Windows' free and total commit (the memory plus the page file) for an out-of-memory warning in the log: on 23 Dec
    2026 the card's out-of-memory errors came as Windows ran out of it, which only its event log showed. "" on a Mac
    or Linux, or when it can't be read (only a log line: it never raises)."""
    try:
        from ..hardware import commit_gb

        free, total = commit_gb()
        return f"; Windows' commit: {free:.1f} of {total:.1f} GB free" if total else ""
    except Exception:  # noqa: BLE001
        return ""


def cpu_threads() -> int:
    """CTranslate2's threads on the processor: all but two logical processors, at most 8. On a 20-thread laptop i7,
    18 threads were slower than 8 while the PC was in use and took ~45 % more processor time; the transcripts are the
    same (checked on four lectures). NumPy's own threads are left alone here: one thread for the features changed them
    (on the graphics card they are one: _blas_in_this_thread)."""
    return max(1, min((os.cpu_count() or 4) - 2, 8))


# The threads that drive the graphics card run at a normal program's priority while the rest of the app runs below it
# (winutil.drive_card): the card no longer waits whenever other programs keep the processor busy.
RAISE_CARD_THREADS = True
# CTranslate2's workers on the graphics card. With 2, two lectures' batches could run side by side instead of one after
# the other (see jobs.GPU_WORKERS), but each worker needs a batch's working memory of its own, and running out of it
# changes the batches (and the transcripts). One: on the owner's 8 GB RTX 4070 Laptop two (with two lectures at once)
# filled the card to 7.9 GB and made a Full sync of three 16-minute lectures take twice as long (248 s against 124 s).
CARD_REPLICAS = 1


def _drive_card_here() -> None:
    """This thread prepares the graphics card's next batch: it runs as the card's own threads do (see drive_card)."""
    if RAISE_CARD_THREADS:
        from ..osutil import drive_card

        drive_card([threading.get_native_id()])


_blas: Any = None                     # threadpoolctl's view of NumPy's BLAS (OpenBLAS), made once
_blas_lock = threading.Lock()
_blas_users = 0                       # threads inside _blas_in_this_thread now
_blas_saved: list[tuple[Any, int]] = []   # each BLAS library and its thread count before the first of them came in


def _blas_set(lib: Any, n: int) -> None:
    # OpenBLAS's own setter: threadpoolctl's set_num_threads lets only the thread that set a limit change it again, so
    # a restore from the other thread (the features thread and the transcribe thread overlap) would be skipped
    getattr(lib, "_real_set_num_threads", lib.set_num_threads)(n)


@contextlib.contextmanager
def _blas_in_this_thread() -> Iterator[None]:
    """A context in which NumPy's BLAS does its work in the calling thread alone, for a batch's features on the
    graphics card. Its helper threads run at the process's below-normal priority while IEUStudia transcribes, and the
    features' one matrix product waited for them: with other programs busy (a browser, a build, another app's work),
    the card sat idle and a lecture took 5-14x as long (owner's RTX 4070 Laptop, 12 Nov 2026: decode 119-160 s
    against 23-29 s for a 7.5-minute test lecture; in the app 2.4-3.1x realtime against ~20x the week before). On the
    processor (CPU transcription) NumPy's threads are left as they are: there the whole app runs below normal alike,
    and one thread changed the features in the last bit.
    BLAS's thread count is the process's: the first thread in sets 1 and the last one out puts back what it was, so
    the transcribe thread's batch and the features thread's next one overlapping (every lecture's first batch) can't
    leave it at 1 for the rest of the session (a later transcription on the processor then wouldn't be as before)."""
    global _blas, _blas_users, _blas_saved
    entered = False
    try:
        with _blas_lock:
            if _blas is None:
                from threadpoolctl import ThreadpoolController

                _blas = ThreadpoolController()
            if _blas_users == 0:
                libs = [c for c in _blas.lib_controllers if getattr(c, "user_api", "") == "blas"]
                _blas_saved = [(c, int(c.get_num_threads())) for c in libs]
                try:
                    for c, _ in _blas_saved:
                        _blas_set(c, 1)
                except Exception:
                    for c, n in _blas_saved:          # (as it was: none of it half done)
                        with contextlib.suppress(Exception):
                            _blas_set(c, n)
                    _blas_saved = []
                    raise
            _blas_users += 1
            entered = True
    except Exception:  # noqa: BLE001 - only speed: without it, as before
        log.debug("BLAS's threads could not be limited", exc_info=True)
    try:
        yield
    finally:
        if entered:
            with _blas_lock:
                _blas_users -= 1
                if _blas_users == 0:
                    for c, n in _blas_saved:
                        try:
                            _blas_set(c, n)
                        except Exception:  # noqa: BLE001
                            log.debug("BLAS's threads could not be put back", exc_info=True)
                    _blas_saved = []


def _ai_on_gpu() -> bool:
    """The offline AI model is loaded on the graphics card (it shares the card's memory with the speech model)."""
    ai = sys.modules.get(f"{__package__.rpartition('.')[0]}.local_llm")      # never imported: no model loaded either
    if ai is None:
        return False
    from ..components import LLM_PRESETS

    return any(ai.device_of(k) == "cuda" for k in LLM_PRESETS)


@dc.dataclass
class Speech:
    """Where the speech is in a recording, and what the audio checks found (see find_speech)."""
    spans: list[tuple[int, int]]
    units: list[Unit]
    warnings: list[dict[str, Any]]
    stats: dict[str, Any]
    gain: float
    seconds: float                   # how long finding it took


def _units(audio: np.ndarray, cancel: Optional[threading.Event]) -> tuple[list[tuple[int, int]], list[Unit]]:
    from faster_whisper.vad import VadOptions

    from .vad import get_speech_timestamps

    if len(audio) < SR // 2:
        return [], []
    check(cancel)
    opts = VadOptions(threshold=VAD_THRESHOLD, min_speech_duration_ms=200, min_silence_duration_ms=300,
                      speech_pad_ms=200, max_speech_duration_s=14.0)
    speech = get_speech_timestamps(audio, opts)
    check(cancel)
    return [(int(s["start"]), int(s["end"])) for s in speech], speech_units(speech)


def find_speech(audio: np.ndarray, cancel: Optional[threading.Event] = None, expected_duration: float = 0.0) -> Speech:
    """Find the speech (Silero VAD, on one processor thread) and check the audio. It needs no model: the download
    threads run it while the lecture before is transcribed. Raises quality.NoSpeech for a recording without speech."""
    t0 = time.monotonic()
    spans, units = _units(audio, cancel)
    took = time.monotonic() - t0
    log.info("%d speech units, %.0fs of speech in %.0fs of audio", len(units), sum(u.dur for u in units),
             len(audio) / SR)
    # safeguards: raises quality.NoSpeech for silent recordings, boosts quiet ones
    warnings, stats, gain = analyze_audio(audio, spans, expected_duration)
    return Speech(spans, units, warnings, stats, gain, took)


class Engine:
    """Load a Whisper model once and transcribe many recordings with it."""

    def __init__(self, model: str = "large-v3-turbo", device: str = "auto",
                 languages: Sequence[str] = ("en", "tr"), log: Optional[logging.Logger] = None) -> None:
        if not _models.offered(model):          # (unknown, or a Mac's Medium: models.hidden_models)
            raise ValueError(_models.not_offered_text(model))
        self.model_name = model
        self.device_pref = device
        self.languages = tuple(dict.fromkeys(l.strip().lower() for l in languages if l.strip())) or ("en",)
        self.log = log or logging.getLogger("studia")
        self._wm = None
        self._decoder: Optional[UnitDecoder] = None
        self._device = "cpu"
        self._compute = "int8"
        self._warning = ""
        self.gpu_error = ""                  # why the graphics card couldn't load the model ("": it could, or not tried)
        self.gpu_tried = ""                  # the GPU that failed ("cuda", or "mps": a Mac's)
        self._lock = threading.Lock()
        self._last_dominant = "en"
        self._mine = threading.local()       # per transcribing thread (two lectures may share the model on the card)
        self._oom_batch = 0
        self._card_full = ""                 # the card's out-of-memory error, until a call on it works again
        self.card_threads: set[int] = set()  # the native threads that drive the graphics card (see drive_card)

    # ------------------------------------------------------------------ model lifecycle
    @property
    def loaded(self) -> bool:
        return self._wm is not None

    @property
    def whisper(self) -> Any:
        """The loaded faster-whisper model (None before ensure_model): the chat's mic turns a short clip into text with
        it (dictate.py), between a lecture's own batches when one is being transcribed. On a Mac's GPU the MLX model
        (mlx_decoder.MlxWhisper), which the mic doesn't use (it is live only on an NVIDIA card)."""
        return self._wm

    @property
    def resumed_passages(self) -> int:
        """How many passages of this thread's last lecture came from its checkpoint (not transcribed by this run)."""
        return getattr(self._mine, "resumed", 0)

    @property
    def device(self) -> str:
        """Where the loaded model runs ("cuda", "mps": a Mac's GPU with MLX, or "cpu"); "" before it is loaded."""
        return self._device if self._wm is not None else ""

    @property
    def device_info(self) -> dict[str, Any]:
        gpu = detect_gpu()
        return {"device": self._device, "compute_type": self._compute,
                "gpu": gpu.get("name", "") if self._device == "cuda" else "", "warning": self._warning}

    def ensure_model(self, progress: Progress, cancel: Optional[threading.Event] = None,
                     card_only: bool = False) -> None:
        """Download (the first time) and load the model. On an NVIDIA card a load that fails there loads on the
        processor instead (gpu_error says why). ``card_only``: the card has run this model (jobs.py waits for its
        memory): a load there that fails for its memory raises CardFull instead, without loading the whole model on
        the processor only for it to be dropped again. Any other failure still falls back."""
        with self._lock:
            if self._wm is not None:
                return
            # a Mac's GPU runs the model with MLX (its own files: models.mlx_model); everything else with CTranslate2
            mlx = self.device_pref != "cpu" and _models.mps_available()

            def fetch(name: str) -> Any:
                found = local_model_path(name, on_cpu=not mlx)
                if found is not None:
                    return found
                size = model_size_mb(name, on_cpu=not mlx)
                progress("model-download", 0.0, t("Downloading the {model} model (~{size} MB, one time)",
                                                  model=name, size=size))

                def cb(done: int, total: int) -> None:
                    frac = done / total if total else 0.0
                    progress("model-download", frac,
                             t("Downloading model {done} / {total} MB", done=num(done / 1e6), total=num(total / 1e6)))

                return download_model(name, cb, cancel, on_cpu=not mlx)

            if self.device_pref != "cpu" and _models.metal_missing():
                # a Mac whose GPU can't be reached: hours per lecture on the processor, never started on its own (the
                # lecture's card offers the processor once: jobs.py)
                self.gpu_tried = "mps"
                self.gpu_error = "Metal is not available"
                if _models.intel_mac():
                    raise MacGpuFailed(t("IEUStudia transcribes quickly only on a Mac with Apple silicon (M1 or "
                                         "newer). This Mac has an Intel processor, so this lecture wasn't "
                                         "transcribed."))
                raise MacGpuFailed(t("IEUStudia can't reach your Mac's graphics processor (Metal), so this lecture "
                                     "wasn't transcribed. Updating macOS or installing IEUStudia again usually fixes "
                                     "this."))
            path = fetch(self.model_name)
            check(cancel)
            progress("model-load", 0.0, t("Loading the speech model"))
            if mlx:
                self._load_mlx(path, fetch, progress, cancel)
                return
            # the speech search's onnxruntime first, then the card's libraries: the two loading at the same time held
            # up the whole app (nativeload)
            import_onnxruntime()
            with LOAD_LOCK:
                setup_cuda_dlls()
                from faster_whisper import WhisperModel

                from ..osutil import drive_card, native_thread_ids

                device, compute = resolve_device(self.device_pref)
                threads = 1 if device == "cuda" else cpu_threads()   # on the card, more threads only spin waiting
                t0 = time.monotonic()
                t_read = 0.0
                before = native_thread_ids() if device == "cuda" and RAISE_CARD_THREADS else set()
                wm: Any = None
                try:
                    wm = WhisperModel(str(path), device=device, compute_type=compute, cpu_threads=threads,
                                      num_workers=CARD_REPLICAS if device == "cuda" else 1)
                    t_read = time.monotonic() - t0
                    if device == "cuda":       # surface missing cuBLAS/cuDNN now, not mid-job
                        wm.encode(np.zeros((1, wm.model.n_mels, 3000), dtype=np.float32))
                        if before:
                            # CTranslate2's worker (and the driver's threads), started by this load: Python's own
                            # threads started meanwhile (a download's parts) are not among them
                            self.card_threads = (native_thread_ids() - before
                                                 - {t.native_id for t in threading.enumerate()})
                            drive_card(self.card_threads)
                except Exception as exc:  # noqa: BLE001
                    if device != "cuda":
                        drop_damaged(self.model_name, path, exc)        # its files damaged: downloaded afresh next
                        raise
                    if card_only and _memory_error(exc):
                        # what loaded is freed now: the error's frames (faster_whisper's encode, when the warm-up ran
                        # out) keep the model object itself while the lecture waits for the card
                        if wm is not None:
                            with contextlib.suppress(Exception):
                                wm.model.unload_model()
                        wm = None
                        drive_card(self.card_threads, False)
                        self.card_threads = set()
                        self.log.warning("The graphics card's memory is full: the speech model didn't load on it (%s)",
                                         exc)
                        raise CardFull(str(exc)) from exc
                    self.log.warning("GPU initialisation failed, falling back to CPU: %s", exc)
                    self.gpu_error = str(exc) or exc.__class__.__name__     # (jobs.py remembers a card that can't)
                    self.gpu_tried = device
                    self._warning = t("The GPU could not be used, so transcription runs on the CPU (slower).")
                    device, compute = "cpu", "int8"
                    drive_card(self.card_threads, False)
                    self.card_threads = set()
                    try:
                        wm = WhisperModel(str(path), device=device, compute_type=compute, cpu_threads=cpu_threads())
                        t_read = time.monotonic() - t0
                    except Exception as cpu_exc:  # noqa: BLE001
                        drop_damaged(self.model_name, path, cpu_exc)
                        raise
            self._wm, self._device, self._compute = wm, device, compute
            self._oom_batch = 0          # a batch that ran out of GPU memory stays smaller until the model unloads
            self._card_full = ""
            self._decoder = UnitDecoder(wm)
            supported = set(getattr(wm, "supported_languages", []) or [])
            if supported:
                self.languages = tuple(l for l in self.languages if l in supported) or ("en",)
            took = time.monotonic() - t0
            self.log.info("Model %s loaded on %s/%s in %.1fs (read %.1f s, first pass %.1f s; %d threads drive the "
                          "card)", self.model_name, device, compute, took, t_read, took - t_read,
                          len(self.card_threads))
            progress("model-load", 1.0, t("Model ready (GPU)") if device in GPU_DEVICES else t("Model ready (CPU)"))

    MAC_SMALLER = {"large-v3": "large-v3-turbo"}     # a Mac's GPU that couldn't load this tries that one instead

    def _load_mlx(self, path: Any, fetch: Callable[[str], Any], progress: Progress,
                  cancel: Optional[threading.Event]) -> None:
        """The model on a Mac's GPU with MLX (engine/mlx_decoder.py): loaded and tried once; one that fails is loaded
        afresh once more (_mac_again). Never the processor or Small on its own (the owner, Dec 2026)."""
        from . import mlx_decoder

        t0 = time.monotonic()
        wm: Any = None
        error = ""
        with LOAD_LOCK:
            try:
                wm = mlx_decoder.load(path)
            except Exception as exc:  # noqa: BLE001 - tried again below, outside LOAD_LOCK
                error = str(exc) or exc.__class__.__name__
        if error:
            wm = self._mac_again(path, fetch, error, cancel)
        self._wm, self._device, self._compute = wm, "mps", "float16"
        self.gpu_error = self.gpu_tried = ""          # a Mac's GPU runs it (again): an earlier failure is over
        self._oom_batch = 0
        self._decoder = mlx_decoder.MlxDecoder(wm)
        supported = set(getattr(wm, "supported_languages", []) or [])
        if supported:
            self.languages = tuple(l for l in self.languages if l in supported) or ("en",)
        budget = int(getattr(wm, "budget", 0) or 0)
        self.log.info("Model %s loaded on the Mac's GPU (MLX %s, float16) in %.1fs; GPU memory budget %.1f GB, %d "
                      "passages a batch", self.model_name, mlx_decoder.version(), time.monotonic() - t0, budget / 1e9,
                      self._batch_size())
        progress("model-load", 1.0, t("Model ready (GPU)"))

    def _mac_again(self, path: Any, fetch: Callable[[str], Any], error: str, cancel: Optional[threading.Event]) -> Any:
        """A Mac's GPU failed to load the model (``error``): loaded afresh once more there, after what the failed try
        held is freed; Maximum accuracy (large-v3, 3 GB on the GPU) is tried as Fast & accurate instead, which the
        lecture's note says. If that fails too and the error isn't about memory, the model's files are checked against
        their SHA-256: damaged ones are deleted (ModelDamaged: downloaded afresh next time). Never the processor or Small
        on its own (the owner, Dec 2026): MacGpuFailed, in plain words. Returns the loaded model."""
        import gc

        from . import mlx_decoder

        name = self.MAC_SMALLER.get(self.model_name, self.model_name)
        self.log.warning("The Mac's GPU couldn't load %s (%s): trying %s on it once more", self.model_name, error, name)
        gc.collect()
        mlx_decoder.clear_cache()
        if name != self.model_name and not mlx_decoder.memory_error(error):
            # not for lack of memory: Maximum accuracy's own files may be damaged. Damaged ones are deleted (downloaded
            # afresh with the next lecture), and Fast & accurate still transcribes this one
            try:
                _models.check_mlx_files(self.model_name, path)
            except _models.ModelDamaged:
                self.log.warning("The speech model %s's MLX files were damaged: deleted, to be downloaded afresh",
                                 self.model_name)
        if name != self.model_name:
            path = fetch(name)               # (outside LOAD_LOCK: it may download)
            check(cancel)
        with LOAD_LOCK:
            try:
                wm = mlx_decoder.load(path)
            except Exception as exc:  # noqa: BLE001
                again = str(exc) or exc.__class__.__name__
                self.gpu_error, self.gpu_tried = again, "mps"
                self.log.warning("The Mac's GPU couldn't load %s again: %s", name, again)
                memory = isinstance(exc, MemoryError) or mlx_decoder.memory_error(again)
                wm = None
                mlx_decoder.clear_cache()
                if not memory:
                    _models.check_mlx_files(name, path)      # raises ModelDamaged when its files are damaged
                if memory:
                    raise MacGpuFailed(t("Your Mac's graphics processor didn't have enough free memory for the speech "
                                         "model. Close other apps, then transcribe the lecture again.")) from exc
                raise MacGpuFailed(t("Your Mac's graphics processor couldn't load the speech model ({error}). Close "
                                     "other apps or restart your Mac, then transcribe the lecture again.",
                                     error=again[:160].rstrip("."))) from exc
        if name != self.model_name:          # (said by why the first try failed: its memory, or something else)
            from .mlx_decoder import memory_error

            self._warning = (t("Maximum accuracy didn't fit in this Mac's memory, so Fast & accurate transcribed this "
                               "lecture.") if memory_error(error) else
                             t("Maximum accuracy couldn't be loaded on this Mac's graphics processor, so Fast & "
                               "accurate transcribed this lecture."))
            self.model_name = name
        return wm

    def unload(self) -> None:
        """Release the model (and its GPU memory)."""
        with self._lock:
            if self._wm is not None:
                try:
                    if hasattr(self._wm, "unload"):          # MLX's (a Mac's GPU): its cached memory goes too
                        self._wm.unload()
                    else:
                        self._wm.model.unload_model()
                except Exception:  # noqa: BLE001 - dropping the reference frees it anyway
                    pass
            self._wm = None
            self._decoder = None
            self._oom_batch = 0
            self._card_full = ""
            self.card_threads = set()

    find_speech = staticmethod(find_speech)

    # ------------------------------------------------------------------ transcription
    def transcribe(self, audio: np.ndarray, progress: Progress, cancel: Optional[threading.Event],
                   meta: Optional[dict[str, Any]] = None, speech: Optional[Speech] = None,
                   languages: Optional[Sequence[str]] = None, pace: Optional[Pace] = None) -> Transcript:
        """``speech``: find_speech's result for this audio, when a download thread found it already. ``languages``:
        the languages to decode this recording in (of those the model knows), instead of the engine's own - e.g. one
        for a YouTube video spoken in it (a study plan listening to it): each one more costs a decoding pass.
        ``pace``: told after each batch the share of the whole recording's work this run has done (after a checkpoint,
        not what was done before it) and the seconds it took (waits for the offline AI left out): jobs.JobManager._pace,
        the speed the jobs pane shows."""
        if self._wm is None or self._decoder is None:
            self.ensure_model(progress, cancel)
        assert self._wm is not None and self._decoder is not None
        langs = tuple(dict.fromkeys(x for x in (languages or ()) if x in self.languages
                                    or x in (getattr(self._wm, "supported_languages", None) or ())))
        self._mine.languages = langs or self.languages
        self._mine.pace = pace
        meta = dict(meta or {})
        timings: dict[str, float] = {}
        duration = len(audio) / SR

        if speech is None:
            progress("vad", 0.02, t("Finding speech"))
            speech = find_speech(audio, cancel, float(meta.get("expected_duration") or 0.0))
        timings["vad"] = speech.seconds
        units, warnings, stats = speech.units, speech.warnings, speech.stats
        speech_s = sum(u.dur for u in units)
        if speech.gain != 1.0:
            audio = np.clip(audio * speech.gain, -1.0, 1.0)

        t0 = time.monotonic()
        resume = self._checkpoint(str(meta.get("delivery_id") or ""), audio, units, speech.gain)
        try:
            decoded, best_conf = self._decode_units(audio, units, progress, cancel, resume)
        finally:
            if self._device == "mps":        # a Mac's GPU: what MLX cached for this lecture goes back to the Mac
                from .mlx_decoder import clear_cache

                clear_cache()
        timings["decode"] = time.monotonic() - t0
        # the speed per model and device, in every log (a Mac tester's too: what the GPU or processor really did)
        self.log.info("Decoded %.0f s of audio (%.0f s of speech) in %.1f s with %s on %s/%s: %.2f s of audio a "
                      "second", duration, speech_s, timings["decode"], self.model_name, self._device, self._compute,
                      duration / max(0.01, timings["decode"]))

        t0 = time.monotonic()
        progress("finalize", 0.97, t("Cleaning up"))
        segments: list[Segment] = []
        lang_secs: Counter[str] = Counter()
        dominant = getattr(self._mine, "dominant", self._last_dominant)     # this lecture's (see _decode_units)

        def unclear(u: Unit, conf: float) -> None:
            if segments and segments[-1].text == UNCLEAR and u.start / SR - segments[-1].end < 3.0:
                segments[-1].end = round(u.end / SR, 2)
                return
            segments.append(Segment(start=round(u.start / SR, 2), end=round(u.end / SR, 2), text=UNCLEAR,
                                    lang=dominant, conf=round(conf, 3)))

        for u, d, top in zip(units, decoded, best_conf):
            if d is None:
                continue
            if d.unsure:                    # a second listen's guess (_relisten): kept, and marked so
                text = clean_text(d.text)
                if text:
                    lang = segment_language(d)
                    segments.append(Segment(start=round(u.start / SR, 2), end=round(u.end / SR, 2),
                                            text=unsure.mark(text), lang=lang, conf=round(d.conf, 3)))
                    lang_secs[lang] += u.dur
                continue
            if hallucination_score(d, u.dur) >= 0.75:
                if u.dur >= 4.0 and top < 0.45:
                    unclear(u, top)
                continue
            if top < MIN_CONF:  # neither language makes sense of it: say so instead of inventing words
                if u.dur >= 3.0:
                    unclear(u, top)
                continue
            text = clean_text(d.text)
            if not text:
                continue
            lang = segment_language(d)
            segments.append(Segment(start=round(u.start / SR, 2), end=round(u.end / SR, 2), text=text,
                                    lang=lang, conf=round(d.conf, 3)))
            lang_secs[lang] += u.dur
        # the made-up stock phrases of the decodes chosen ("Thank you." over chatter): gone, or [unclear] inside speech
        segments, gone = without_made_up_lines(segments, dominant)
        for s in gone:
            lang_secs[s.lang] -= s.end - s.start
        lang_secs = Counter({k: v for k, v in lang_secs.items() if v > 0.05})
        post_warnings, post_stats = analyze_transcript(segments, speech_s)
        meta["quality"] = {"warnings": warnings + post_warnings, "stats": {**stats, **post_stats}}
        timings["finalize"] = time.monotonic() - t0
        progress("finalize", 1.0, t("Done"))
        # the checkpoint stays until the transcript is saved (jobs.py deletes it then): a save that fails (a full disk,
        # a file held by an antivirus) doesn't cost the whole transcription again
        info = self.device_info
        return Transcript(
            delivery_id=str(meta.get("delivery_id", "")),
            segments=segments,
            duration_s=round(duration, 2),
            speech_s=round(speech_s, 2),
            language_seconds={k: round(v, 1) for k, v in lang_secs.most_common()},
            model=self.model_name,
            device=info["device"] + (f" ({info['gpu']})" if info.get("gpu") else ""),
            engine_version=ENGINE_VERSION,
            created_at=dt.datetime.now().isoformat(timespec="seconds"),
            timings={k: round(v, 2) for k, v in timings.items()},
            meta=meta,
        )

    # ------------------------------------------------------------------ internals
    def _languages(self) -> tuple[str, ...]:
        """The languages this thread's recording is decoded in (see transcribe)."""
        return getattr(self._mine, "languages", None) or self.languages

    def _batch_size(self) -> int:
        if self._device == "mps":
            # a Mac's GPU: 4, or fewer when the model leaves less of its memory (mlx_decoder.MlxWhisper.max_batch;
            # Metal running out of memory stops the whole app, not only the batch)
            fit = getattr(self._wm, "max_batch", None)
            return max(1, int(fit(4))) if callable(fit) else 4
        if self._device != "cuda":
            return 4
        vram = detect_gpu().get("vram_mb") or 8000
        if self.model_name in ("large-v3", "medium"):
            # 8 spreads the cost of each decoding step (large-v3 then needs ~6.2 GB): not next to the offline AI
            return (4 if _ai_on_gpu() else 8) if vram >= 7500 else 2
        if self.model_name == "large-v3-turbo" and vram < 5000:
            return 4                     # batch 8 needs ~3.4 GB: more than a 4 GB card has to spare
        return 16 if vram >= 7500 else 8

    def _features(self, audio: np.ndarray, units: Sequence[Unit]) -> np.ndarray:
        """A batch's log-Mel features: on the graphics card with NumPy's BLAS in this (raised) thread alone
        (_blas_in_this_thread), on the processor as before."""
        if self._device != "cuda":
            return self._decoder.features(audio, units)
        with _blas_in_this_thread():
            return self._decoder.features(audio, units)

    def _encode_generate(self, audio: np.ndarray, batch: list[Unit], langs_per_pass: list[list[str]],
                         opts: DecodeOptions, feats: Optional[np.ndarray] = None,
                         priors: Optional[list] = None) -> list[list[Decoded]]:
        """Encode once, generate once per language pass. Halves the batch on CUDA out-of-memory. ``feats``: the
        batch's features, when they were computed ahead. ``priors``: gets the language-ID head's prior of each
        passage (UnitDecoder.language_prior) appended.

        On the graphics card, the first call after it ran out of memory that fails with another error (23 Dec 2026:
        "parallel_for failed: cudaErrorInvalidDevice: invalid device ordinal", and the card worked on afterwards) raises
        it as the out-of-memory error it follows. That call can be the half batch, the second listen after the retries
        stopped, or the next lecture's first batch after its second listen stopped: the second listen, the retries and
        jobs.py know that error (a fresh model, plain words), and CUDA's raw text failed two lectures. A Mac's GPU and
        the processor keep their own errors."""
        dec = self._decoder
        assert dec is not None
        try:
            enc = dec.encode(self._features(audio, batch) if feats is None else feats)
            lid = dec.language_prior(enc, self._languages()) if priors is not None else []
            passes = [dec.generate(enc, batch, langs, opts) for langs in langs_per_pass]
        except RuntimeError as exc:
            if self._device == "cuda":
                if _memory_error(exc):
                    self._card_full = str(exc) or "CUDA failed with error out of memory"
                elif self._card_full:
                    raise RuntimeError(f"{self._card_full} (then: {exc})") from exc
            if "out of memory" not in str(exc).lower() or len(batch) == 1:
                raise
            half = len(batch) // 2
            self.log.warning("GPU out of memory with %d passages per batch; retrying with %d%s", len(batch), half,
                             _commit_text() if self._device == "cuda" else "")
            self._oom_batch = half
            a = self._encode_generate(audio, batch[:half], [l[:half] for l in langs_per_pass], opts, priors=priors)
            b = self._encode_generate(audio, batch[half:], [l[half:] for l in langs_per_pass], opts, priors=priors)
            return [x + y for x, y in zip(a, b)]
        self._card_full = ""             # (a call on the card worked: what running out of memory left is gone)
        if priors is not None:
            priors.extend(lid)
        return passes

    def _card_is_full(self, exc: BaseException) -> bool:
        """The graphics card ran out of memory (CTranslate2's error on an NVIDIA card; not a Mac's GPU, whose MLX
        errors stop the lecture as before, nor the processor)."""
        return self._device == "cuda" and isinstance(exc, RuntimeError) and _memory_error(exc)

    def _make_way_for_ai(self, frac: float, progress: Progress, cancel: Optional[threading.Event]) -> float:
        """Before a batch: while the offline AI writes on the processor, it goes first (not when a graphics card or a
        Mac's GPU transcribes: they don't share the processor's work). The seconds waited."""
        if self._device in GPU_DEVICES or not ai_writing():
            return 0.0
        progress("transcribe", frac, t("Waiting while the offline AI writes"))
        return wait_for_ai(cancel)

    def _checkpoint(self, delivery_id: str, audio: np.ndarray, units: list[Unit], gain: float) -> Optional[Any]:
        """The lecture's checkpoint (engine/checkpoint.py), keyed by everything that changes its passages; the
        decoding options join the key in _decode_units. None without a recording to tie it to. Not IEUStudia's
        version: updating between closing and Resume kept nothing of a lecture half done. Not ENGINE_VERSION either:
        a fix in finalize (2.2's) runs on the passages the checkpoint holds; DECODE_VERSION goes up with a change to
        those passages, and the prompts are in the key."""
        if not delivery_id or not units:
            return None
        from . import checkpoint
        from .core import PROMPTS

        try:
            t0 = time.monotonic()
            ct2 = sys.modules.get("ctranslate2")
            if self._device == "mps":      # MLX on a Mac's GPU (not CTranslate2's Metal: its passages were broken)
                from .mlx_decoder import version

                lib = f"mlx {version()}"
            else:
                lib = getattr(ct2, "__version__", "")
            key = checkpoint.make_key(
                v=checkpoint.VERSION, id=delivery_id, audio=checkpoint.audio_digest(audio), gain=gain,
                units=[(u.start, u.end) for u in units], model=self.model_name, engine=DECODE_VERSION, prompts=PROMPTS,
                device=self._device, compute=self._compute, languages=list(self._languages()),
                card_workers=CARD_REPLICAS if self._device == "cuda" else 1,     # (how the card's batches run)
                ct2=lib,                                    # the processor's threads, or the graphics card itself
                where=detect_gpu().get("name", "") if self._device == "cuda" else cpu_threads())
            self.log.debug("Checkpoint key made in %.2fs", time.monotonic() - t0)
            return checkpoint.Checkpoint(delivery_id, key)
        except Exception:  # noqa: BLE001 - only a way to go on later
            self.log.info("No checkpoint for %s", delivery_id, exc_info=True)
            return None

    def _decode_units(self, audio: np.ndarray, units: list[Unit], progress: Progress,
                      cancel: Optional[threading.Event], resume: Optional[Any] = None
                      ) -> tuple[list[Optional[Decoded]], list[float]]:
        """``resume``: the lecture's checkpoint (see _checkpoint): batches done before are taken from it, and each
        batch done now is added to it."""
        n = len(units)
        self._mine.resumed = 0
        if n == 0:
            return [], []
        langs = list(self._languages())
        opts = DecodeOptions(batch_size=self._batch_size(), beam_size=5 if self._device in GPU_DEVICES else 2)
        cands: list[list[Decoded]] = [[] for _ in range(n)]
        # large-v3-turbo's language-ID head, read off the encoder pass it already made (~0.3 s per 15 minutes on the
        # graphics card), helps choose the language: on 4 real lecture windows, English passages tagged Turkish fell
        # from 9 to 5 and the word error rate from 13.3 to 12.8 %. The other models' language-ID hears Turkish in a
        # Turkish lecturer's English: any weight made them worse.
        lid = self.model_name == "large-v3-turbo" and len(langs) > 1
        priors: list[Optional[dict[str, float]]] = [None] * n
        order = sort_by_duration(units, range(n))
        done = 0
        started = time.monotonic()
        # what a passage costs: one encoder pass (always 30 s of audio, however short the passage), plus decoding
        # that grows with its length (measured on a laptop processor: encoding is about 12 s of decoding)
        work_total = sum(_work(u) for u in units) or 1.0
        work_done = 0.0
        i = 0
        if resume is not None:
            from .checkpoint import make_key

            resume.key = make_key(base=resume.key, opts=dc.asdict(opts), lid=lid)
            kept = []
            for idx, got_c, got_p, size in resume.load():
                if idx != order[i:i + len(idx)] or len(got_c) != len(idx) or len(got_p) != len(idx):
                    break                         # not this lecture's batches after all: from here on, again
                for j, c, p in zip(idx, got_c, got_p):
                    cands[j], priors[j] = list(c), p
                kept.append((idx, got_c, got_p, size))
                i += len(idx)
                work_done += sum(_work(units[j]) for j in idx)
                # an earlier run out of memory on the graphics card made its batches smaller: the passages left are
                # batched as they were then (only ever smaller: another lecture may have run out of memory since)
                if size < opts.batch_size:
                    self._oom_batch = min(self._oom_batch or size, size)
            resume.start(kept)
            done = self._mine.resumed = i
            if i:
                self.log.info("Going on from a checkpoint: %d of %d passages were done", i, n)
                progress("transcribe", 0.05 + 0.88 * work_done / work_total,
                         t("Going on where it stopped: passage {done} of {n}", done=done, n=n))
        work_before = work_done            # the time left counts the speed of this run only
        # on the graphics card the processor computes the next batch's features while this batch runs (on the
        # processor itself that would only compete with CTranslate2's threads)
        ahead = (ThreadPoolExecutor(1, thread_name_prefix="features", initializer=_drive_card_here)
                 if self._device == "cuda" else None)
        nxt: Optional[tuple[list[int], Future]] = None
        try:
            while i < n:
                check(cancel)
                # the offline AI writing on the processor goes first (the time left leaves the wait out)
                started += self._make_way_for_ai(0.05 + 0.88 * work_done / work_total, progress, cancel)
                size = min(opts.batch_size, self._oom_batch or opts.batch_size)
                idx = order[i:i + size]
                batch = [units[j] for j in idx]
                # computed ahead for this very batch? (an out-of-memory split changes the batches after it)
                feats = nxt[1].result() if nxt is not None and nxt[0] == idx else None
                nxt = None
                if ahead is not None and i + size < n:
                    nidx = order[i + size:i + 2 * size]
                    nxt = (nidx, ahead.submit(self._features, audio, [units[j] for j in nidx]))
                got: Optional[list] = [] if lid else None
                passes = self._encode_generate(audio, batch, [[lang] * len(batch) for lang in langs], opts, feats,
                                               priors=got)
                for results in passes:
                    for j, d in zip(idx, results):
                        cands[j].append(d)
                for j, p in zip(idx, got or []):
                    priors[j] = p
                if resume is not None:            # with the size the next batch has (smaller after out of memory)
                    resume.add(idx, [cands[j] for j in idx], [priors[j] for j in idx],
                               min(opts.batch_size, self._oom_batch or opts.batch_size))
                i += len(idx)
                done += len(idx)
                work_done += sum(_work(u) for u in batch)
                frac = work_done / work_total
                elapsed = time.monotonic() - started
                ran = (work_done - work_before) / max(1e-9, work_total - work_before)
                eta = elapsed / ran * (1 - ran) if ran > 0.05 else None
                pace = getattr(self._mine, "pace", None)
                if pace is not None:          # (jobs.JobManager._pace: the speed shown, of the whole lecture's length)
                    pace((work_done - work_before) / work_total, elapsed)
                # the time left is an untranslated marker that jobs.py takes off (the page says it in its language)
                progress("transcribe", 0.05 + 0.88 * frac, t("Transcribing passage {done} of {n}", done=done, n=n)
                         + (f" · ~{int(eta)}s left" if eta else ""))
        finally:
            if ahead is not None:
                ahead.shutdown(wait=True, cancel_futures=True)
            if resume is not None:            # cancelled or failed: what is done stays for the next run
                resume.close()

        dominant = self._dominant(cands, units)
        self._last_dominant = self._mine.dominant = dominant
        chosen: list[Optional[Decoded]] = [choose(c, units[k].dur, dominant, priors[k]) if c else None
                                           for k, c in enumerate(cands)]
        best_conf = [max((d.conf for d in c if hallucination_score(d, units[k].dur) < 0.75), default=0.0)
                     for k, c in enumerate(cands)]
        self._mine.retries_full = False
        chosen = self._retry_bad(audio, units, chosen, opts, cancel, progress, best_conf)
        if not self._mine.retries_full:   # (the card full in the retries: it would be in the second listen too)
            chosen = self._relisten(audio, units, cands, chosen, best_conf, opts, cancel, progress)
        return chosen, best_conf

    def _relisten(self, audio: np.ndarray, units: list[Unit], cands: list[list[Decoded]],
                  chosen: list[Optional[Decoded]], best_conf: list[float], opts: DecodeOptions,
                  cancel: Optional[threading.Event], progress: Progress = lambda *a: None) -> list[Optional[Decoded]]:
        """A second listen to the speech that would leave no words (the owner, 18 Dec 2026: places he could clearly
        hear had nothing in the transcript). Measured on his 121 lectures (large-v3): a median 2.3 % of the speech
        found, and in one lecture of ten over 22 %, ended with no words at all, not even [unclear]: passages under
        MIN_CONF in both languages, or dropped as made up (hallucination_score), whose words went with them.

        Those of RELISTEN_MIN_S or longer (the longest first, at most RELISTEN_SHARE of the passages: on the
        processor each one is another encoder pass) are decoded again without the "previous text" prompt (on quiet
        speech Whisper repeats it, or says "Thank you."), in each language, and on the graphics card sampled at a
        temperature as well. The best decode of all is then kept: as it is when it is sure (RELISTEN_SURE), else as a
        marked guess (Decoded.unsure: "[unclear, may be wrong: …]") when core.guessable; else the passage stays as
        before ([unclear], or nothing for a short one). ``best_conf`` is raised for the passages kept.

        The graphics card running out of memory here ends the second listen early: what it heard so far is kept (a
        group whose sampled decode failed keeps its plain one), and the rest stay as without it. On 23 Dec 2026 such an
        error, with another program using the card, threw away a lecture whose passages were all decoded."""
        from .core import RelistenOptions, guessable

        lost = [k for k, d in enumerate(chosen) if d is not None and units[k].dur >= RELISTEN_MIN_S
                and (best_conf[k] < MIN_CONF or hallucination_score(d, units[k].dur) >= 0.75)]
        if not lost:
            return chosen
        lost = sorted(lost, key=lambda k: -units[k].dur)[:max(1, int(RELISTEN_SHARE * len(units)))]
        lost.sort()
        self.log.info("Listening again to %d passages that gave no words", len(lost))
        langs = list(self._languages())
        size = max(1, min(opts.batch_size, self._oom_batch or opts.batch_size))
        plain = RelistenOptions(beam_size=opts.beam_size, batch_size=size, prompt=False)
        sampled = RelistenOptions(temperature=0.4, best_of=3, batch_size=size, prompt=False)
        out = list(chosen)
        for g in range(0, len(lost), size):
            check(cancel)
            idx = lost[g:g + size]
            frac = 0.95 + 0.02 * g / len(lost)
            self._make_way_for_ai(frac, progress, cancel)
            progress("transcribe", frac, tn(len(lost), "Listening again to {n} unclear passage",
                                            "Listening again to {n} unclear passages"))
            batch = [units[k] for k in idx]
            passes = [[lang] * len(batch) for lang in langs]
            full: Optional[BaseException] = None
            try:
                heard = self._encode_generate(audio, batch, passes, plain)
            except RuntimeError as exc:
                if not self._card_is_full(exc):
                    raise
                self._relisten_stopped(g, len(lost), exc)
                break
            if self._device == "cuda":                 # (cheap on the card; on the processor one more encoder pass)
                own = [[chosen[k].lang for k in idx]]  # type: ignore[union-attr]
                try:
                    heard += self._encode_generate(audio, batch, own, sampled)
                except RuntimeError as exc:
                    if not self._card_is_full(exc):
                        raise
                    full = exc                         # (this group's plain decodes are still used, below)
            for j, k in enumerate(idx):
                dur = units[k].dur
                tries = [d for d in [*cands[k], *(res[j] for res in heard)] if d is not None and d.text]
                sure = [d for d in tries if d.conf >= RELISTEN_SURE and hallucination_score(d, dur) < 0.75]
                if sure:
                    out[k] = max(sure, key=lambda d: d.conf)
                    best_conf[k] = max(best_conf[k], out[k].conf)
                    continue
                maybe = [d for d in tries if guessable(d, dur)]
                if maybe:
                    best = max(maybe, key=lambda d: d.conf)
                    out[k] = dc.replace(best, unsure=True)
            if full is not None:
                self._relisten_stopped(g + len(idx), len(lost), full)
                break
        return out

    def _relisten_stopped(self, done: int, of: int, exc: BaseException) -> None:
        """The card ran out of memory in the second listen (_relisten) after ``done`` of its ``of`` passages."""
        self.log.warning("The graphics card ran out of memory while listening again: %d of %d passages were listened "
                         "to again, the rest stay as they were (%s)%s", done, of, exc, _commit_text())

    @staticmethod
    def _dominant(cands: list[list[Decoded]], units: list[Unit]) -> str:
        votes: Counter[str] = Counter()
        for c, u in zip(cands, units):
            if len(c) > 1:
                best = max(c, key=lambda d: d.avg_logprob)
                second = sorted(d.avg_logprob for d in c)[-2]
                if best.avg_logprob - second > 0.05:
                    votes[best.lang] += u.dur
            elif c:
                votes[c[0].lang] += u.dur
        return votes.most_common(1)[0][0] if votes else "en"

    def _retry_bad(self, audio: np.ndarray, units: list[Unit], chosen: list[Optional[Decoded]],
                   opts: DecodeOptions, cancel: Optional[threading.Event],
                   progress: Progress = lambda *a: None,
                   best_conf: Optional[list[float]] = None) -> list[Optional[Decoded]]:
        """Re-decode units with repetition loops / very low confidence using temperature fallback. A passage below
        MIN_CONF in both languages (``best_conf``) is not retried: it becomes [unclear] whatever a retry finds, and on
        the processor every retry costs another encoder pass. The graphics card running out of memory ends the retries:
        the passages keep what they have (the main pass is done, and is not thrown away for them), and the second listen
        is left out (_decode_units)."""
        dec = self._decoder
        assert dec is not None
        bad = [k for k, d in enumerate(chosen)
               if d is not None and d.text and (d.compression_ratio > 2.4 or d.avg_logprob < -1.0)
               and hallucination_score(d, units[k].dur) < 0.75 and (best_conf is None or best_conf[k] >= MIN_CONF)]
        if not bad:
            return chosen
        self.log.info("Retrying %d low-quality passages", len(bad))
        size = max(1, min(opts.batch_size, self._oom_batch or opts.batch_size))
        first = len(bad)
        for round_no, temp in enumerate((0.3, 0.6)):
            if not bad:
                break
            still = []
            by_lang: dict[str, list[int]] = {}
            for k in bad:
                by_lang.setdefault(chosen[k].lang, []).append(k)  # type: ignore[union-attr]
            groups = [ks[i:i + size] for ks in by_lang.values() for i in range(0, len(ks), size)]
            for g, idx in enumerate(groups):
                check(cancel)
                frac = 0.93 + 0.02 * (round_no + g / len(groups)) / 2
                self._make_way_for_ai(frac, progress, cancel)          # a retry is a batch too: the AI goes first
                progress("transcribe", frac,
                         tn(first, "Checking {n} unclear passage again", "Checking {n} unclear passages again"))
                self._make_way_for_ai(frac, progress, cancel)          # again: a pause just ended may find the AI writing
                batch = [units[k] for k in idx]
                langs = [chosen[k].lang for k in idx]  # type: ignore[union-attr]
                try:
                    retry = self._encode_generate(audio, batch, [langs], DecodeOptions(temperature=temp, best_of=3))[0]
                except RuntimeError as exc:
                    if not self._card_is_full(exc):
                        raise
                    self.log.warning("The graphics card ran out of memory while checking passages again: the rest keep "
                                     "what they have, and the second listen is left out (%s)%s", exc, _commit_text())
                    self._mine.retries_full = True
                    return chosen
                for k, d in zip(idx, retry):
                    old = chosen[k]
                    assert old is not None
                    better = d.text and d.compression_ratio <= 2.4 and d.avg_logprob > old.avg_logprob
                    if better:
                        chosen[k] = d
                    if chosen[k].compression_ratio > 2.4 or chosen[k].avg_logprob < -1.0:  # type: ignore[union-attr]
                        still.append(k)
            bad = still
        return chosen
