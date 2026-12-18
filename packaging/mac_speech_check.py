"""The Mac build's speech check (mac.yml): the same short English clip (macOS's own `say` voice) transcribed with the
small model on Apple's GPU (Metal, "mps") and on the processor, with the times and the words of each. GitHub's runner
is a virtual Mac, so its times only show that the GPU path works, not how fast a student's Mac is."""
from __future__ import annotations

import json
import sys
import time
import wave

import numpy as np
from faster_whisper import WhisperModel


def samples(wav: str) -> np.ndarray:
    """16 kHz mono float32, read here as the app does (it decodes audio itself; faster-whisper's own decoder is not used)."""
    with wave.open(wav, "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return (data.astype(np.float32) / 32768.0)


def run(device: str, compute: str, wav: str) -> dict:
    t0 = time.monotonic()
    try:
        model = WhisperModel("small", device=device, compute_type=compute, cpu_threads=4)
        loaded = time.monotonic() - t0
        t1 = time.monotonic()
        segments, _ = model.transcribe(samples(wav), language="en", beam_size=5)
        text = " ".join(s.text.strip() for s in segments)
        return {"device": device, "load_s": round(loaded, 1), "transcribe_s": round(time.monotonic() - t1, 1),
                "text": text}
    except Exception as exc:  # noqa: BLE001 - reported, the build goes on
        return {"device": device, "error": repr(exc)[:400]}


if __name__ == "__main__":
    wav = sys.argv[1]
    out = [run("mps", "float16", wav), run("cpu", "int8", wav)]
    print(json.dumps(out, indent=1))
    sys.exit(0 if "error" not in out[0] and out[0].get("text") else 1)
