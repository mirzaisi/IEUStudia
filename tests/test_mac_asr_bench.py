"""The Mac speech benchmark's scoring (packaging/mac_asr_bench.py): both sides are normalised the same way, numbers in
digits count as the words `say` reads, and peak memory is read from macOS's `/usr/bin/time -l`. The benchmark itself
runs only on a Mac (.github/workflows/mac-asr-bench.yml)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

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


def test_turkish_km():
    assert bench.normalise("2 saatte 160 km yol, 80km", "tr") == "iki saatte yüz altmış kilometre yol seksen kilometre"


def test_broken_decodes_counted():
    assert bench.garbage("ok [unclear] fine !!!!!!!! and !!!! [unclear, may be wrong: x] wow!") == \
        {"unclear": 2, "bangs": 2}


def test_unclear_marks_are_not_words():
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


def test_results_table_and_ratios():
    results = [
        {"name": "app-mps-en", "lecture": "en", "device_used": "mps/float16", "batch": 4, "beam": 5, "load_s": 9.5,
         "peak_footprint_mb": 3100, "steps": {"cold": {"seconds": 60.0, "speed": 2.2, "wer": 5.0},
                                               "warm": {"seconds": 40.0, "speed": 3.3, "wer": 5.0},
                                               "full": {"seconds": 200.0, "speed": 3.0, "wer": 4.5}}},
        {"name": "mlx-en", "lecture": "en", "device_used": "mlx Device(gpu, 0)/float16", "batch": 1, "beam": 1,
         "steps": {"cold": {"seconds": 20.0, "speed": 6.6}, "warm": {"seconds": 10.0, "speed": 13.2},
                   "full": {"seconds": 50.0, "speed": 12.0, "wer": 6.0}}},
        {"name": "app-cpu-en", "lecture": "en", "device_used": "cpu/int8", "steps": {"cold": {"seconds": 160.0,
                                                                                               "speed": 0.8}}},
        {"name": "app-mps-tr", "lecture": "tr", "error": "Traceback ...\nRuntimeError: Metal | failed"},
        {"name": "mlx-tr", "lecture": "tr", "skipped": "not started: the time budget was used up"},
        {"name": "ct2-probe", "kind": "probe", "ct2_version": "4.9.3", "device_used": "mps/float16",
         "probe": {"minimal": {"ok": True, "seconds": 1.5}, "app_b4": {"ok": False, "seconds": 0.2,
                                                                     "error": "IndexError: vector"}}},
    ]
    report = {"hardware": {"gpu": "Apple Paravirtual device", "paravirtual": True, "ctranslate2": "4.9.4"},
              "results": results,
              "models": {"ct2": {"repo": "a/b", "revision": "0123456789"}, "mlx": {"repo": "c/d", "error": "x"}},
              "lectures": {"en": {"seconds": 600.0, "words": 1488, "voices": ["Samantha", "Daniel"],
                                  "excerpt_seconds": 125.0}}}
    report["ratios"] = bench.ratios(results)
    assert any("app-mps-en is 4.00x the processor's speed" in r for r in report["ratios"])
    assert any("MLX is 4.00x app-mps-en's speed" in r for r in report["ratios"])
    assert any("whole file: app-mps-en 200 s vs mlx-en 50 s (4.00x)" in r for r in report["ratios"])
    md = bench.table(report)
    assert "| app-mps-en | mps/float16 | 4 / 5 | 9.5 | 60.0 | 40.0 | 200.0 | 3.00 | 5.0 | 4.5 |  | 3100 |" in md
    assert "| app-cpu-en | cpu/int8 |" in md and "0.80 (2-min cold)" in md
    assert "RuntimeError: Metal / failed" in md and "time budget was used up" in md
    assert "a/b@01234567" in md and "virtual GPU" in md
    assert "| ct2-probe | mps/float16 (CT2 4.9.3) |" in md
    assert "- minimal: ok, 1.5 s" in md and "- app_b4: FAILED (IndexError: vector)" in md


def test_fix_changes_only_what_it_names():
    """The probe's change for the app's candidates (apply_fix): one argument of generate() left out, or beam 1; the
    rest of the model is the real one."""
    calls = []

    class Real:
        is_multilingual = True

        def generate(self, enc, prompts, **kw):
            calls.append(kw)
            return ["result"]

    class Eng:
        def __init__(self):
            self._decoder = type("Dec", (), {})()
            self._decoder.ct2 = Real()

    kw = dict(beam_size=5, return_scores=True, return_no_speech_prob=True, suppress_blank=True, suppress_tokens=[1])
    eng = Eng()
    bench.apply_fix(eng, "drop:return_no_speech_prob")
    assert eng._decoder.ct2.generate("enc", [[1]], **kw) == ["result"] and eng._decoder.ct2.is_multilingual
    assert calls[-1] == dict(beam_size=5, return_scores=True, suppress_blank=True, suppress_tokens=[1])
    eng = Eng()
    bench.apply_fix(eng, "drop:suppress_tokens")
    eng._decoder.ct2.generate("enc", [[1]], **kw)
    assert calls[-1] == dict(beam_size=5, return_scores=True, return_no_speech_prob=True)
    eng = Eng()
    bench.apply_fix(eng, "beam1")
    eng._decoder.ct2.generate("enc", [[1]], **kw)
    assert calls[-1]["beam_size"] == 1
    eng = Eng()
    bench.apply_fix(eng, "batch1")
    assert eng._batch_size() == 1


def test_lectures_are_long_enough():
    """About 10 minutes of English at 150 words a minute, and about as long in Turkish."""
    en = sum(len(p.split()) for p in bench.EN_PARAGRAPHS)
    tr = sum(len(p.split()) for p in bench.TR_PARAGRAPHS)
    assert en >= 1400 and tr >= 900
    assert not any(ch.isdigit() for p in bench.EN_PARAGRAPHS + bench.TR_PARAGRAPHS for ch in p)
