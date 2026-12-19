"""The Mac build's speech check (mac.yml): a short English clip (macOS's own `say` voice) transcribed with Fast &
accurate (large-v3-turbo, the same model the app uses, which faster-whisper downloads here into the runner's Hugging
Face cache) on Apple's GPU (Metal, "mps"), the path every Mac takes, with its load time, its speed in seconds of audio
a second, and its words. ``--cpu`` adds the processor for comparison.
GitHub's runner is a virtual Mac, so its times only show that the GPU path works, not how fast a student's Mac is."""
from __future__ import annotations

import json
import sys
import time
import wave

import numpy as np
from faster_whisper import WhisperModel

MODEL = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"     # (engine.models.MODEL_PRESETS["large-v3-turbo"])


def samples(wav: str) -> np.ndarray:
    """16 kHz mono float32, read here as the app does (it decodes audio itself; faster-whisper's own decoder is not used)."""
    with wave.open(wav, "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return (data.astype(np.float32) / 32768.0)


def run(device: str, compute: str, wav: str) -> dict:
    audio = samples(wav)
    t0 = time.monotonic()
    try:
        model = WhisperModel(MODEL, device=device, compute_type=compute, cpu_threads=4)
        loaded = time.monotonic() - t0
        t1 = time.monotonic()
        segments, _ = model.transcribe(audio, language="en", beam_size=5)
        text = " ".join(s.text.strip() for s in segments)
        took = time.monotonic() - t1
        return {"model": "large-v3-turbo", "device": device, "compute": compute, "load_s": round(loaded, 1),
                "audio_s": round(len(audio) / 16000, 1), "transcribe_s": round(took, 1),
                "audio_s_per_s": round(len(audio) / 16000 / took, 2) if took > 0 else None, "text": text}
    except Exception as exc:  # noqa: BLE001 - reported, the build goes on
        return {"model": "large-v3-turbo", "device": device, "error": repr(exc)[:400]}


if __name__ == "__main__":
    wav = sys.argv[1]
    out = [run("mps", "float16", wav)]
    if "--cpu" in sys.argv[2:]:
        out.append(run("cpu", "int8", wav))
    print(json.dumps(out, indent=1))
    sys.exit(0 if "error" not in out[0] and out[0].get("text") else 1)
