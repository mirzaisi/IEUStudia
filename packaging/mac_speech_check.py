"""The Mac build's speech check (mac.yml): the app's own engine (engine/selfcheck.py, as a lecture runs it) with Fast &
accurate on Apple's GPU (MLX), on an English and a Turkish clip that macOS's `say` speaks. Each clip's words are
compared with the text spoken (a loose bound on the share of words wrong, MAX_WER: a synthetic voice and a short clip)
and its speed is printed in x real time. It runs the engine from the source (``uv run``) and, with ``--app``, the built
IEUStudia.app's own (``IEUStudia --speech-check``), so the bundled MLX is proven to work. The model downloads once into
STUDIA_HOME (a test data folder in CI). GitHub's runner is a virtual Mac: its speed shows that the GPU path works, not
how fast a student's Mac is. As in the app, the model loads on one thread and the clips are transcribed on another,
and one passage is decoded at a temperature (0.3, best of 3) on a third (engine/selfcheck.py): its words must be the
clip's.

    uv run python packaging/mac_speech_check.py [--app build/dist/IEUStudia.app] [--work build/speech]
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

TEXTS = {
    "en": ("Samantha", "Today we look at the voltage divider. Two resistors in series share the input voltage in "
                       "proportion to their resistance. The output is taken across the second resistor. If both "
                       "resistors are equal, the output is half of the input. This simple circuit appears everywhere, "
                       "from sensors to volume controls, so it is worth understanding well."),
    "tr": ("Yelda", "Bugün gerilim bölücü devresine bakacağız. Seri bağlı iki direnç giriş gerilimini dirençleriyle "
                    "orantılı olarak paylaşır. Çıkış gerilimi ikinci direncin üzerinden alınır. İki direnç eşitse "
                    "çıkış girişin yarısı olur. Bu basit devre sensörlerden ses ayarına kadar her yerde karşımıza "
                    "çıkar, bu yüzden onu iyi anlamak gerekir."),
}
MAX_WER = {"en": 0.20, "tr": 0.35}
MIN_X = 1.0                      # slower than real time on the GPU: something is wrong (the runner did ~9x in Dec 2026)
MIN_SAMPLED_WORDS, MIN_SAMPLED_KNOWN = 10, 0.7      # the temperature decode: words, and the share the clip says


def words(text: str, lang: str) -> list[str]:
    """Lower case (Turkish's I and İ in Turkish), without punctuation."""
    if lang == "tr":
        text = text.replace("I", "ı").replace("İ", "i")
    text = unicodedata.normalize("NFC", text.lower())
    return re.findall(r"[\w']+", text.replace("’", "'"))


def wer(ref: list[str], hyp: list[str]) -> float:
    """The share of the reference's words wrong (substituted, left out or added): edit distance over words."""
    if not ref:
        return 0.0 if not hyp else 1.0
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return row[-1] / len(ref)


def make_clips(work: Path) -> list[tuple[str, str]]:
    """The clips, spoken by macOS's voices as 16 kHz mono WAV files: (language, path) each."""
    work.mkdir(parents=True, exist_ok=True)
    out = []
    for lang, (voice, text) in TEXTS.items():
        aiff, wav = work / f"{lang}.aiff", work / f"{lang}.wav"
        subprocess.run(["say", "-v", voice, "-o", str(aiff), text], check=True)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(wav)], check=True)
        out.append((lang, str(wav)))
    return out


def judge(result: dict[str, Any]) -> list[str]:
    """Each clip's word error rate (added to it as "wer"), and what failed: [] when all is well."""
    bad = []
    if result.get("error"):
        return [f"the model didn't load: {result['error']}"]
    if result.get("device") != "mps":
        bad.append(f"ran on {result.get('device')!r}, not on the Mac's GPU")
    for clip in result.get("clips") or []:
        lang = clip.get("lang", "")
        if clip.get("error"):
            bad.append(f"{lang}: {clip['error']}")
            continue
        clip["wer"] = round(wer(words(TEXTS[lang][1], lang), words(clip.get("text", ""), lang)), 3)
        if clip["wer"] > MAX_WER[lang]:
            bad.append(f"{lang}: {clip['wer']:.0%} of the words wrong (at most {MAX_WER[lang]:.0%})")
        if (clip.get("x_realtime") or 0) < MIN_X:
            bad.append(f"{lang}: {clip.get('x_realtime')}x real time (under {MIN_X}x)")
    if not result.get("clips"):
        bad.append("no clip was transcribed")
    # the temperature decode (0.3, best of 3) on a thread of its own: it ran, and its words are the clip's (it covers
    # only the clip's first part, so only the share of its words that the clip says is checked)
    s = result.get("sampled")
    if result.get("device") == "mps" and not s:
        bad.append("no temperature decode was made")
    elif s and s.get("error"):
        bad.append(f"temperature decode: {s['error']}")
    elif s:
        lang = s.get("lang", "")
        said, got = set(words(TEXTS[lang][1], lang)), words(s.get("text", ""), lang)
        s["known"] = round(sum(w in said for w in got) / len(got), 3) if got else 0.0
        if len(got) < MIN_SAMPLED_WORDS or s["known"] < MIN_SAMPLED_KNOWN:
            bad.append(f"temperature decode: {len(got)} words, {s['known']:.0%} of them the clip's "
                       f"(at least {MIN_SAMPLED_WORDS} and {MIN_SAMPLED_KNOWN:.0%})")
    return bad


def from_source(clips: list[tuple[str, str]]) -> dict[str, Any]:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    from studia.engine.selfcheck import run

    return run(clips)


def from_app(app: Path, clips: list[tuple[str, str]], work: Path) -> dict[str, Any]:
    out = work / "app-result.json"
    out.unlink(missing_ok=True)
    exe = app / "Contents" / "MacOS" / "IEUStudia"
    done = subprocess.run([str(exe), "--speech-check", str(out), *(f"{lang}={wav}" for lang, wav in clips)],
                          timeout=1800)
    if not out.is_file():
        return {"error": f"the app wrote no result (exit code {done.returncode})"}
    return json.loads(out.read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    app = Path(argv[argv.index("--app") + 1]) if "--app" in argv[:-1] else None
    work = Path(argv[argv.index("--work") + 1]) if "--work" in argv[:-1] else Path("build") / "speech"
    clips = make_clips(work)
    runs = {"source": from_source(clips)}
    if app is not None:
        runs["app"] = from_app(app, clips, work)
    failed = {name: judge(result) for name, result in runs.items()}
    (work / "speech-check.json").write_text(json.dumps({"runs": runs, "failed": failed}, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    print(json.dumps(runs, ensure_ascii=False, indent=1))
    for name, result in runs.items():
        for clip in result.get("clips") or []:
            print(f"{name} {clip.get('lang')}: {clip.get('x_realtime')}x real time, {clip.get('wer')} of the words "
                  f"wrong, on {result.get('device')} ({result.get('model')}, MLX {result.get('mlx', '?')})")
        s = result.get("sampled") or {}
        print(f"{name} temperature decode ({s.get('lang')}, on thread {s.get('thread')!r}, loaded on "
              f"{(result.get('threads') or {}).get('load')!r}): {s.get('seconds')} s, {s.get('known')} of its words "
              f"the clip's{', error: ' + s['error'] if s.get('error') else ''}")
    bad = [f"{name}: {b}" for name, b_list in failed.items() for b in b_list]
    for b in bad:
        print(f"::error::{b}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
