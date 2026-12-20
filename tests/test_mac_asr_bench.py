"""The Mac speech benchmark's scoring and report (packaging/mac_asr_bench.py): both sides are normalised the same way,
numbers in digits count as the words `say` reads, broken passages are counted, peak memory is read from macOS's
`/usr/bin/time -l`, and the models are compared on the same files. The benchmark itself runs only on a Mac
(.github/workflows/mac-asr-bench.yml)."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import numpy as np

SCRIPT = Path(__file__).resolve().parents[1] / "packaging" / "mac_asr_bench.py"


def _bench():
    spec = importlib.util.spec_from_file_location("mac_asr_bench", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bench = _bench()


def test_number_words():
    assert bench.en_words(0) == "zero"
    assert bench.en_words(63) == "sixty three"
    assert bench.en_words(200) == "two hundred"
    assert bench.en_words(1250) == "one thousand two hundred fifty"
    assert bench.tr_words(12) == "on iki"
    assert bench.tr_words(160) == "yüz altmış"
    assert bench.tr_words(1250) == "bin iki yüz elli"
    assert bench.tr_words(2000000) == "iki milyon"


def test_english_normalised_like_the_reference():
    ref = "a resistor of four kilo ohms, and about sixty three percent."
    hyp = "A resistor of 4 kilo-ohms and about 63%!"
    assert bench.normalise(hyp, "en") == "a resistor of four kilo ohms and about sixty three percent"
    assert bench.normalise(ref, "en") == bench.normalise(hyp, "en")
    assert bench.normalise("3.5 V and 1,000 ohms", "en") == "three point five v and one thousand ohms"
    assert bench.normalise("Kirchhoff's law", "en") == "kirchhoffs law"


def test_turkish_normalised_like_the_reference():
    assert bench.normalise("İki saatte 160 kilometre, %50 ve 3,5 VOLT.", "tr") == \
        "iki saatte yüz altmış kilometre yüzde elli ve üç virgül beş volt"
    assert bench.normalise("Kirchhoff'un yasası; ILIK", "tr") == "kirchhoffun yasası ılık"
    assert bench.normalise("on iki'yi 12'yi", "tr") == "on ikiyi on ikiyi"
    assert bench.normalise("2 saatte 160 km yol, 80km", "tr") == "iki saatte yüz altmış kilometre yol seksen kilometre"


def test_broken_decodes_counted():
    assert bench.garbage("ok [unclear] fine !!!!!!!! and !!!! [unclear, may be wrong: x] wow!") == \
        {"unclear": 2, "bangs": 2}
    hyp = "we take [unclear] the [unclear, may be wrong: derivative now] here"
    assert bench.normalise(hyp, "en") == "we take the derivative now here"


def test_score_without_jiwer(monkeypatch):
    import builtins

    real = builtins.__import__

    def no_jiwer(name, *a, **k):
        if name == "jiwer":
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_jiwer)
    s = bench.score("the time constant is two hundred milliseconds", "The time constant is 200 ms.", "en")
    assert s["ref_words"] == 7 and s["hyp_words"] == 7      # "200" counts as "two hundred"
    assert s["wer"] == round(100 / 7, 2)                    # "milliseconds" -> "ms": one edit
    assert bench.score("", "anything", "en") == {}
    assert bench.runs("a b c", "a b", "en") == {}           # (broken passages need jiwer's alignment)


def test_lost_and_made_up_runs(monkeypatch):
    """Runs of RUN_WORDS or more words missing (a lost passage) or added in a row, from jiwer's alignment."""
    chunk = types.SimpleNamespace
    out = types.SimpleNamespace(substitutions=1, deletions=9, insertions=7, alignments=[[
        chunk(type="equal", ref_start_idx=0, ref_end_idx=10, hyp_start_idx=0, hyp_end_idx=10),
        chunk(type="delete", ref_start_idx=10, ref_end_idx=16, hyp_start_idx=10, hyp_end_idx=10),
        chunk(type="delete", ref_start_idx=20, ref_end_idx=23, hyp_start_idx=12, hyp_end_idx=12),
        chunk(type="insert", ref_start_idx=30, ref_end_idx=30, hyp_start_idx=20, hyp_end_idx=27),
        chunk(type="substitute", ref_start_idx=40, ref_end_idx=41, hyp_start_idx=40, hyp_end_idx=41)]])
    seen = []
    monkeypatch.setitem(sys.modules, "jiwer", types.SimpleNamespace(
        process_words=lambda ref, hyp: seen.append((ref, hyp)) or out))
    got = bench.runs("Two hundred, ohms.", "", "en")
    assert seen == [("two hundred ohms", "<empty>")]
    assert got == {"sub": 1, "del": 9, "ins": 7, "lost_runs": 1, "lost_words": 6, "added_runs": 1, "added_words": 7}


def test_peak_memory_from_time_l():
    out = """
       61.23 real        40.10 user         3.50 sys
          2147483648  maximum resident set size
                   0  average shared memory size
          3221225472  peak memory footprint
"""
    got = bench.parse_time_l(out)
    assert got == {"peak_rss_mb": 2048, "peak_footprint_mb": 3072, "wall_s": 61.23, "user_s": 40.1, "sys_s": 3.5}


def test_voices_picked():
    voices = [("Daniel", "en_GB"), ("Eddy (English (US))", "en_US"), ("Samantha", "en_US"), ("Yelda", "tr_TR")]
    assert bench.pick_voices(voices) == (["Samantha", "Daniel"], "Yelda")
    assert bench.pick_voices([("Alex", "en_US"), ("Fred", "en_US")]) == (["Alex", "Fred"], None)


def test_lectures_are_long_enough():
    """About 10 minutes of English at 150 words a minute, and about as long in Turkish."""
    en = sum(len(p.split()) for p in bench.EN_PARAGRAPHS)
    tr = sum(len(p.split()) for p in bench.TR_PARAGRAPHS)
    assert en >= 1400 and tr >= 900
    assert not any(ch.isdigit() for p in bench.EN_PARAGRAPHS + bench.TR_PARAGRAPHS for ch in p)


def test_noisy_and_room_copies():
    """The noise is at the SNR asked for, the room copy keeps the loudness and smears the sound (an echo), and the
    same seed gives the same copy."""
    rng = np.random.default_rng(1)
    x = np.zeros(4 * bench.SR)
    x[bench.SR:2 * bench.SR] = 8000 * np.sin(np.arange(bench.SR) * 2 * np.pi * 220 / bench.SR)
    noisy = bench.with_noise(x, 15.0, 3)
    snr = 10 * np.log10(np.mean(x[np.abs(x) > 1] ** 2) / np.mean((noisy - x) ** 2))
    assert abs(snr - 15.0) < 0.3
    room = bench.room_copy(x + rng.normal(0, 1, len(x)))
    assert abs(np.sqrt(np.mean(room ** 2)) / np.sqrt(np.mean(x ** 2)) - 1) < 0.05
    after = room[2 * bench.SR + 800:2 * bench.SR + 4000]             # the echo goes on after the tone stops
    assert np.sqrt(np.mean(after ** 2)) > 100
    assert np.array_equal(bench.room_copy(x), bench.room_copy(x))


def test_the_app_models_are_the_pinned_ones():
    files = bench.mlx_files()
    assert {"large-v3-turbo", "large-v3", "medium"} <= set(files) and set(bench.MODELS) <= set(files)
    for model in bench.MODELS:
        assert all(len(rev) == 40 and len(sha) == 64 and size > 0 for _repo, rev, _name, size, sha in files[model])


def test_files_in_order():
    lectures = {lang: {"files": {"excerpt": f"{lang}-x", "clean": f"{lang}-c", "noisy": f"{lang}-n",
                                 "room": f"{lang}-r"}} for lang in ("en", "tr")}
    assert bench.jobs_for(lectures) == [("excerpt-en", "en-x"), ("en-clean", "en-c"), ("tr-clean", "tr-c"),
                                        ("en-noisy", "en-n"), ("tr-noisy", "tr-n"), ("en-room", "en-r"),
                                        ("tr-room", "tr-r")]


def _file(wer, words, secs, audio=600.0, **kw):
    edits = round(wer * words / 100)
    return {"wer": wer, "cer": wer / 3, "ref_words": words, "sub": edits, "del": 0, "ins": 0, "seconds": secs,
            "audio_s": audio, "speed": round(audio / secs, 2), "unclear": 0, "bangs": 0, "lost_runs": 0,
            "lost_words": 0, "added_runs": 0, "added_words": 0, "mlx_peak_mb": 2500, **kw}


def test_report_compares_with_fast_and_accurate():
    turbo = {"model": "large-v3-turbo", "model_used": "large-v3-turbo", "device": "mps", "compute": "float16",
             "load_s": 3.2, "batch": 4, "download_mb": 1617, "peak_footprint_mb": 3900,
             "files": {"excerpt-en": _file(1.0, 300, 30.0, 120.0), "en-clean": _file(2.0, 1000, 100.0),
                       "tr-clean": _file(6.0, 1000, 100.0, unclear=2, lost_runs=1, lost_words=9)}}
    large = {"model": "large-v3", "model_used": "large-v3", "device": "mps", "compute": "float16", "load_s": 8.0,
             "batch": 2, "download_mb": 3086, "peak_footprint_mb": 5200,
             "files": {"excerpt-en": _file(1.0, 300, 90.0, 120.0), "en-clean": _file(1.0, 1000, 300.0),
                       "tr-clean": _file(3.0, 1000, 300.0)}}
    medium = {"model": "medium", "skipped": "not started: the time budget was used up"}
    failed = {"model": "small", "error": "Traceback ...\nRuntimeError: the app loaded x | y"}
    assert bench.totals(turbo) == {"files": 2, "audio_s": 1200.0, "seconds": 200.0, "speed": 6.0, "wer": 4.0,
                                   "unclear": 2, "lost_runs": 1, "lost_words": 9}
    results = [turbo, large, medium, failed]
    report = {"hardware": {"gpu": "Apple Paravirtual device", "paravirtual": True, "mlx": "0.32.5",
                           "metal_device": {"max_recommended_working_set_size": 5 * 2 ** 30}},
              "lectures": {"en": {"seconds": 600.0, "words": 1000, "voices": ["Samantha", "Daniel"]},
                           "tr": {"seconds": 600.0, "words": 1000, "voices": ["Yelda"]}},
              "results": results, "ratios": bench.ratios(results)}
    assert any("large-v3 takes 3.00x Fast & accurate's time here (600 s vs 200 s)" in r and "about 15 minutes" in r
               for r in report["ratios"])
    assert "large-v3: 2.00 % of words wrong in all files vs 4.00 % (-2.00 points)" in report["ratios"]
    md = bench.table(report)
    assert "virtual GPU" in md and "MLX 0.32.5" in md and "5.0 GB" in md
    assert ("| Fast & accurate (large-v3-turbo) | large-v3-turbo mps/float16 | 1617 | 3.2 | 4 | 30.0 | 2 | 1200 | 200 "
            "| 6.00 | 4.00 | 2 | 1 (9) | 3900 | 2500 |") in md
    assert "| Medium |" in md and "time budget was used up" in md and "RuntimeError: the app loaded x / y" in md
    assert "| tr | clean | large-v3-turbo | 6.0 | 2.0 | 60 / 0 / 0 | 2 | 0 | 1 (9) | 0 (0) | 100.0 | 6.00 | 2500 |" in md
    assert md.index("| en | 2-min excerpt (cold) | large-v3-turbo") < md.index("| en | clean | large-v3-turbo")
    assert md.index("| en | clean | large-v3 |") < md.index("| tr | clean | large-v3-turbo")
