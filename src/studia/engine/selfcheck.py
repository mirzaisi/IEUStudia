"""A speech check of this install: the app's own engine (as a lecture runs it: speech found, both languages decoded,
the language chosen, the checks for made-up text) on short WAV clips, with its load time and its speed. The Mac build
runs it from the built app (``IEUStudia --speech-check``, packaging/mac_speech_check.py in mac.yml), so the bundled MLX
is proven to work on Apple's GPU. The model is downloaded into the app's data folder the first time (STUDIA_HOME in CI).

As in the app, the model loads on one thread ("model-preload") and the clips are transcribed on another ("transcribe"):
MLX 0.31.2 and newer refuse an array not computed yet on any thread but the one that made it. Then one passage is
decoded at a temperature (0.3, best of 3, as a retry of an unclear passage is) on a third thread ("study-plan"), so
sampling is proven to work away from the thread that loaded the model too.
"""

from __future__ import annotations

import json
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

import numpy as np

SR = 16000
SAMPLED_S = 28.0                    # the temperature decode's passage: at most this long (a 30-second window)


def samples(wav: str) -> np.ndarray:
    """A 16 kHz mono 16-bit WAV file as float32 samples."""
    with wave.open(str(wav), "rb") as w:
        if w.getframerate() != SR or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{wav}: not 16 kHz mono 16-bit")
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def on_thread(name: str, fn: Callable[[], Any]) -> Any:
    """``fn()`` on a new thread called ``name``, waited for: its result, or its error raised here."""
    box: dict[str, Any] = {}

    def go() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # noqa: BLE001 - raised in the caller's thread
            box["error"] = exc

    th = threading.Thread(target=go, name=name, daemon=True)
    th.start()
    th.join()
    if "error" in box:
        raise box["error"]
    return box.get("value")


def sampled(engine: Any, audio: np.ndarray, lang: str) -> dict[str, Any]:
    """The clip's first SAMPLED_S seconds decoded at temperature 0.3, best of 3 (Engine._retry_bad's first retry), with
    the engine's own decoder, on this thread."""
    from .core import DecodeOptions, Unit

    dec = engine._decoder
    unit = Unit(0, int(min(len(audio), SAMPLED_S * SR)))
    t0 = time.monotonic()
    enc = dec.encode(dec.features(audio, [unit]))
    got = dec.generate(enc, [unit], [lang], DecodeOptions(temperature=0.3, best_of=3))[0]
    return {"lang": lang, "audio_s": round(unit.dur, 1), "seconds": round(time.monotonic() - t0, 1),
            "text": got.text.strip(), "avg_logprob": round(float(got.avg_logprob), 3),
            "thread": threading.current_thread().name}


def run(clips: Sequence[tuple[str, str]], model: str = "large-v3-turbo", device: str = "auto") -> dict[str, Any]:
    """``clips``: (language, WAV path) each. Returns {"model", "device", "compute", "load_s", "threads", "clips":
    [{"lang", "audio_s", "seconds", "x_realtime", "text", "languages"} or {"lang", "error"}], "sampled": {"lang",
    "audio_s", "seconds", "text", "avg_logprob", "thread"} or {"error"}}, or {"error"} when the model didn't load."""
    from .transcriber import Engine

    out: dict[str, Any] = {"model": model, "clips": []}
    engine = Engine(model, device)
    t0 = time.monotonic()
    try:
        on_thread("model-preload", lambda: engine.ensure_model(lambda *a: None))
    except Exception as exc:  # noqa: BLE001 - reported
        out["error"] = f"{exc.__class__.__name__}: {exc}"[:600]
        return out
    out.update(load_s=round(time.monotonic() - t0, 1), device=engine.device, compute=engine.device_info["compute_type"],
               model=engine.model_name, threads={"load": "model-preload", "transcribe": "transcribe"})
    if engine.device == "mps":
        from .mlx_decoder import version

        out["mlx"] = version()
    first: Optional[tuple[str, np.ndarray]] = None
    for lang, wav in clips:
        clip: dict[str, Any] = {"lang": lang, "wav": Path(wav).name}
        try:
            audio = samples(wav)
            first = first or (lang, audio)
            clip["audio_s"] = round(len(audio) / SR, 1)
            t1 = time.monotonic()
            got = on_thread("transcribe", lambda: engine.transcribe(audio, lambda *a: None, None))
            took = time.monotonic() - t1
            clip.update(seconds=round(took, 1), x_realtime=round(len(audio) / SR / took, 2) if took > 0 else None,
                        text=" ".join(s.text for s in got.segments).strip(), languages=got.language_seconds)
        except Exception as exc:  # noqa: BLE001 - reported
            clip["error"] = f"{exc.__class__.__name__}: {exc}"[:600]
        out["clips"].append(clip)
    if first is not None and getattr(engine, "_decoder", None) is not None:
        lang, audio = first
        try:
            out["sampled"] = on_thread("study-plan", lambda: sampled(engine, audio, lang))
        except Exception as exc:  # noqa: BLE001 - reported
            out["sampled"] = {"lang": lang, "error": f"{exc.__class__.__name__}: {exc}"[:600]}
    engine.unload()
    return out


def main(args: Sequence[str]) -> int:
    """``IEUStudia --speech-check OUT.json [--model NAME] LANG=CLIP.wav ...``: run() into OUT.json. 0 when the model
    loaded, every clip gave words and the temperature decode didn't fail."""
    import logging

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    rest = list(args)
    target = rest.pop(0) if rest else ""
    model: Optional[str] = None
    if "--model" in rest[:-1]:
        i = rest.index("--model")
        model = rest[i + 1]
        del rest[i:i + 2]
    clips = [tuple(a.split("=", 1)) for a in rest if "=" in a]
    result = run(clips, model or "large-v3-turbo")       # type: ignore[arg-type]
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if target:
        Path(target).write_text(text, encoding="utf-8")
    print(text, flush=True)
    ok = ("error" not in result and all(c.get("text") for c in result["clips"]) and bool(result["clips"])
          and "error" not in (result.get("sampled") or {}))
    return 0 if ok else 1
