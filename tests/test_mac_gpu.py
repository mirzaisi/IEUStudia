"""A Mac always transcribes on its own GPU with Fast & accurate (the owner, Dec 2026), through Apple's MLX
(engine/mlx_decoder.py; CTranslate2's own Metal crashed or wrote broken text on GitHub's Mac runner): on the processor
a 65-minute lecture took 3 h 22 min with Turbo on an M3 (the Mac tester, PR #19). A GPU that fails is loaded afresh once
more, then the lecture stops and its card offers the processor once; nothing falls back to the processor or to Small
on its own. Windows and Linux choose as before. MLX can't run here: it is faked where the app calls it."""
from __future__ import annotations

import json
import math
import sys
import threading
import types

import numpy as np
import pytest

from studia import hardware
from studia.engine import mlx_decoder, models

pytestmark = pytest.mark.mac_gpu                       # (fakes the engine itself: conftest.no_real_mac_gpu stays out)


@pytest.fixture
def mac(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(models.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(models, "_models_root", lambda: tmp_path / "models")
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hf-cache"))     # (not this PC's own: it may hold the models)
    monkeypatch.setattr(models, "cublas_available", lambda: False)     # (nor its NVIDIA card: a Mac has none)
    (tmp_path / "models").mkdir()
    models.mps_available.cache_clear()
    yield
    models.mps_available.cache_clear()


def metal(monkeypatch, ok: bool) -> None:
    """MLX loads and finds Metal (``ok``), or not."""
    monkeypatch.setattr(mlx_decoder, "available", lambda: ok)
    models.mps_available.cache_clear()


FACTS = {"windows": {"x64": True, "build": 99999, "linux": True, "mac": True}, "cpu": {"avx": True, "avx2": True},
         "gpu": {"present": False}, "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "/Users/x"},
         "webview2": True}


# ------------------------------------------------------------------ where it runs
def test_a_mac_with_mlx_transcribes_on_its_gpu_in_float16(mac, monkeypatch):
    metal(monkeypatch, True)
    assert models.resolve_device("auto") == ("mps", "float16")
    assert models.resolve_device("cuda") == ("mps", "float16")          # "Graphics card" chosen on a Mac: its own GPU
    assert models.resolve_device("cpu") == ("cpu", "int8")
    assert models.metal_missing() is False


def test_a_mac_without_mlx_and_an_intel_mac_have_no_gpu(mac, monkeypatch):
    metal(monkeypatch, False)
    assert models.resolve_device("auto") == ("cpu", "int8")
    assert models.metal_missing() is True and not models.intel_mac()   # (its lectures stop, see below)
    metal(monkeypatch, True)
    monkeypatch.setattr(models.platform, "machine", lambda: "x86_64")
    assert models.resolve_device("auto") == ("cpu", "int8")
    assert models.metal_missing() is True and models.intel_mac()        # an Intel Mac stops and offers the processor too


def test_windows_never_asks_for_mlx(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(mlx_decoder, "available", lambda: pytest.fail("asked MLX on Windows"))
    models.mps_available.cache_clear()
    monkeypatch.setattr(models, "cublas_available", lambda: False)
    assert models.mps_available() is False and models.metal_missing() is False
    assert models.resolve_device("auto") == ("cpu", "int8") and models.mlx_model() is False
    models.mps_available.cache_clear()


# ------------------------------------------------------------------ the setup
def test_the_setup_recommends_turbo_on_every_mac_and_never_mentions_small(mac, monkeypatch):
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])            # (the screen's lines: not what is tested here)
    metal(monkeypatch, True)
    a = hardware.assess(FACTS)
    assert a["recommended_model"] == "large-v3-turbo" and a["apple_gpu"] is True and a["gpu"] is False and a["mac"]
    assert all(m["ok"] for m in a["models"].values()) and not any("note" in m for m in a["models"].values())
    assert not a["warnings"]
    assert not any(hasattr(hardware, n) for n in ("mac_too_slow", "mac_gpu_failed", "remember_mac_too_slow"))
    # MLX can't reach Metal: still Turbo, and a Mac warning naming Metal (no Small, no "processor transcribes")
    metal(monkeypatch, False)
    a = hardware.assess({**FACTS, "ram_gb": 6})
    assert a["recommended_model"] == "large-v3-turbo" and a["apple_gpu"] is False
    assert a["models"]["large-v3-turbo"]["ok"]
    assert any("can't reach your Mac's graphics processor (Metal)" in w for w in a["warnings"])
    assert not any("small" in w.lower() for w in a["warnings"])         # (under 8 GB too: only "close other apps")


def test_the_setup_s_graphics_line_names_the_mac_s_gpu(mac, monkeypatch):
    metal(monkeypatch, True)
    facts = {**FACTS, "cpu": {"avx": True, "avx2": True, "name": "Apple M3", "cores": 8}, "ram_installed_gb": 16,
             "windows": {**FACTS["windows"], "version": "15.2"}}
    row = next(r for r in hardware.assess(facts)["summary"] if r["label"] == "Graphics")
    assert row == {"label": "Graphics", "value": "Your Mac's graphics processor (Apple silicon)", "ok": "yes"}
    metal(monkeypatch, False)
    row = next(r for r in hardware.assess(facts)["summary"] if r["label"] == "Graphics")
    assert row["ok"] == "warn" and "Metal" in row["value"] and "NVIDIA" not in row["value"]


def test_windows_and_linux_keep_turbo_with_a_card_and_no_mac_notes(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])
    monkeypatch.setattr(hardware, "card_failed", lambda gpu=None: {})
    facts = {"windows": {"x64": True, "build": 99999}, "cpu": {"avx": True, "avx2": True},
             "gpu": {"present": True, "driver": "566.36", "vram_mb": 8188, "compute_cap": "8.9", "name": "RTX"},
             "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "C:\\x"}, "webview2": "1"}
    a = hardware.assess(facts)
    assert a["recommended_model"] == "large-v3-turbo" and a["mac"] is False
    assert not any("note" in m for m in a["models"].values())
    a = hardware.assess({**facts, "gpu": {"present": False}})          # no card: Small, as before
    assert a["recommended_model"] == "small" and not a["models"]["large-v3-turbo"]["ok"]


def test_a_pcs_facts_are_judged_as_that_pc_also_on_a_mac(mac, monkeypatch):
    """The verdict goes by the facts (a Mac's say "mac"), not by what runs the check: the tests' Windows facts on
    GitHub's Mac runner were judged as a Mac's (Turbo without a card, a Metal warning)."""
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])
    metal(monkeypatch, True)
    facts = {"windows": {"x64": True, "build": 99999}, "cpu": {"avx": True, "avx2": True}, "gpu": {"present": False},
             "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "C:\\x"}, "webview2": "1"}
    a = hardware.assess(facts)
    assert a["recommended_model"] == "small" and a["mac"] is False and a["apple_gpu"] is False
    assert not a["models"]["large-v3-turbo"]["ok"] and not any("Metal" in w for w in a["warnings"])
    assert hardware.assess(FACTS)["mac"] is True                       # (a Mac's facts: a Mac)


# ------------------------------------------------------------------ the model's files on a Mac
def test_a_mac_s_gpu_has_mlx_files_of_its_own_pinned_and_checked(mac, monkeypatch, tmp_path):
    """mlx-community's weights and the CTranslate2 model's tokenizer, at pinned revisions, each checked against its
    SHA-256, in models/<model>-mlx; the sizes the setup and Settings show are theirs. "Processor only" (Settings) or
    a lecture on the processor uses the CTranslate2 files as before."""
    from studia import components

    metal(monkeypatch, True)
    monkeypatch.setattr(models, "_settings_device", lambda: "auto")
    for key, files in models.MLX_FILES.items():
        assert {f[2] for f in files} >= {"config.json", "tokenizer.json"} and any(f[2].startswith("weights.") for f in files)
        assert all(len(f[1]) == 40 and len(f[4]) == 64 for f in files)                 # (a revision, a SHA-256)
        assert abs(models.model_size_mb(key) - models.MODEL_PRESETS[key]["size_mb"]) < 10
    assert models.MLX_FILES["large-v3-turbo"][1][:2] == ("mlx-community/whisper-large-v3-turbo",
                                                        "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb")
    assert models.model_size_mb("large-v3-turbo") == 1617 and models.model_size_mb("large-v3-turbo", on_cpu=True) == 1620
    assert models.mlx_model() and not models.model_is_downloaded("large-v3-turbo")
    fetched = []

    def fetch(url, dest, sha, damaged, **kw):
        fetched.append((url, sha))
        size = next(f[3] for f in models.MLX_FILES["small"] if f[2] == dest.name)
        with open(dest, "wb") as f:
            f.truncate(size)
        kw["progress"](size, size)

    monkeypatch.setattr(components, "fetch_checked", fetch)
    seen = []
    path = models.download_model("small", lambda done, total: seen.append((done, total)))
    assert path == tmp_path / "models" / "small-mlx" and (path / ".complete").is_file()
    assert [u for u, _ in fetched] == [
        "https://huggingface.co/mlx-community/whisper-small-mlx/resolve/45f3915923c7a79a5a5b5a7d909d39aeb0e5630e/config.json",
        "https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120/tokenizer.json",
        "https://huggingface.co/mlx-community/whisper-small-mlx/resolve/45f3915923c7a79a5a5b5a7d909d39aeb0e5630e/weights.npz"]
    assert all(len(sha) == 64 for _, sha in fetched) and seen[-1][0] == seen[-1][1] == sum(f[3] for f in models.MLX_FILES["small"])
    assert models.model_is_downloaded("small") and models.local_model_path("small") == path
    assert models.own_copy("small") and components.own_speech_model("small")
    assert not models.model_is_downloaded("small", on_cpu=True)       # (the processor's files aren't here)
    monkeypatch.setattr(models, "_settings_device", lambda: "cpu")     # "Processor only"
    assert not models.mlx_model() and not models.model_is_downloaded("small")
    assert models.model_size_mb("small") == models.MODEL_PRESETS["small"]["size_mb"]
    (tmp_path / "models" / "small").mkdir()
    models.delete_model("small")                                       # both copies go
    assert not path.exists() and not (tmp_path / "models" / "small").exists()


def test_damaged_mlx_files_are_deleted_and_good_ones_kept(mac, monkeypatch, tmp_path):
    import hashlib

    from studia import components

    d = tmp_path / "models" / "small-mlx"
    d.mkdir()
    data = {"config.json": b"{}", "tokenizer.json": b"t", "weights.npz": b"w"}
    files = [("r", "0" * 40, name, len(body), hashlib.sha256(body).hexdigest()) for name, body in data.items()]
    monkeypatch.setitem(models.MLX_FILES, "small", files)
    for name, body in data.items():
        (d / name).write_bytes(body)
    (d / ".complete").write_text("{}")
    models.check_mlx_files("small", d)                                 # (all good: nothing happens)
    assert d.is_dir() and components._sha256(d / "weights.npz") == files[2][4]
    models.check_mlx_files("small", tmp_path / "elsewhere")            # (not IEUStudia's own: never deleted)
    (d / "weights.npz").write_bytes(b"x")
    with pytest.raises(models.ModelDamaged):
        models.check_mlx_files("small", d)
    assert not d.exists()


# ------------------------------------------------------------------ loading on the Mac's GPU (Engine.ensure_model)
@pytest.fixture
def engine(mac, monkeypatch, tmp_path):
    """Engine.ensure_model with MLX faked: ``plan[model]`` lists what each load does in turn (an exception to raise,
    or None: it loads); ``loads`` says what each load was. The processor's path has a fake faster-whisper."""
    from studia.engine import transcriber

    metal(monkeypatch, True)
    plan: dict[str, list] = {}
    loads: list[tuple[str, str]] = []
    fetched: list[tuple[str, bool]] = []
    checked: list[str] = []

    def load(path):
        name = str(path).replace("\\", "/").rsplit("/", 1)[-1]
        loads.append((name, "mlx"))
        todo = plan.get(name) or []
        fail = todo.pop(0) if todo else None
        if fail is not None:
            raise fail
        return types.SimpleNamespace(supported_languages=["en", "tr"], unload=lambda: None)

    class Model:                        # faster-whisper on the processor
        def __init__(self, path, device, compute_type, **kw):
            loads.append((str(path).replace("\\", "/").rsplit("/", 1)[-1], device))
            self.model = types.SimpleNamespace(n_mels=128, unload_model=lambda: None)
            self.supported_languages = ["en", "tr"]

    def local(name, on_cpu=None):
        fetched.append((name, bool(on_cpu)))
        d = tmp_path / "models" / (name if on_cpu else f"{name}-mlx")
        d.mkdir(exist_ok=True)
        return d

    monkeypatch.setattr(mlx_decoder, "load", load)
    monkeypatch.setattr(mlx_decoder, "MlxDecoder", lambda wm: ("mlx decoder", wm))
    monkeypatch.setattr(models, "check_mlx_files", lambda name, path: checked.append(name))
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    monkeypatch.setattr(transcriber, "local_model_path", local)
    monkeypatch.setattr(transcriber, "import_onnxruntime", lambda: None)
    monkeypatch.setattr(transcriber, "setup_cuda_dlls", lambda: None)
    monkeypatch.setattr(transcriber, "UnitDecoder", lambda wm: ("ct2 decoder", wm))
    monkeypatch.setattr(models, "cublas_available", lambda: False)
    return types.SimpleNamespace(Engine=transcriber.Engine, plan=plan, loads=loads, fetched=fetched, checked=checked)


def test_the_mac_s_gpu_loads_the_mlx_model_and_decodes_with_mlx(engine):
    e = engine.Engine("large-v3-turbo")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo-mlx", "mlx")] and engine.fetched == [("large-v3-turbo", False)]
    assert e.device == "mps" and e.device_info["compute_type"] == "float16" and e._decoder[0] == "mlx decoder"
    assert e.languages == ("en", "tr") and not e.gpu_error


def test_a_gpu_that_fails_once_is_loaded_afresh_on_the_gpu(engine):
    engine.plan["large-v3-turbo-mlx"] = [mlx_decoder.MlxError("[METAL] Command buffer execution failed")]
    e = engine.Engine("large-v3-turbo")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo-mlx", "mlx")] * 2
    assert e.device == "mps" and e.model_name == "large-v3-turbo" and not e.gpu_error and not e._warning


def test_maximum_accuracy_that_doesnt_fit_is_tried_as_fast_and_accurate_on_the_gpu(engine):
    engine.plan["large-v3-mlx"] = [mlx_decoder.MlxError("out of memory: [metal::malloc] Attempting to allocate")]
    e = engine.Engine("large-v3")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-mlx", "mlx"), ("large-v3-turbo-mlx", "mlx")]
    assert e.device == "mps" and e.model_name == "large-v3-turbo"
    assert e.device_info["warning"] == ("Maximum accuracy didn't fit in this Mac's memory, so Fast & accurate "
                                        "transcribed this lecture.")


def test_maximum_accuracy_that_failed_otherwise_doesnt_blame_the_memory(engine):
    engine.plan["large-v3-mlx"] = [mlx_decoder.MlxError("[METAL] Command buffer execution failed")]
    e = engine.Engine("large-v3")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-mlx", "mlx"), ("large-v3-turbo-mlx", "mlx")] and e.model_name == "large-v3-turbo"
    assert e.device_info["warning"] == ("Maximum accuracy couldn't be loaded on this Mac's graphics processor, so Fast "
                                        "& accurate transcribed this lecture.")


def test_a_gpu_that_fails_twice_stops_the_lecture_never_the_processor_or_small(engine):
    full = mlx_decoder.MlxError("out of memory: [METAL] Insufficient Memory")
    engine.plan["large-v3-turbo-mlx"] = [full, full]
    e = engine.Engine("large-v3-turbo")
    with pytest.raises(models.MacGpuFailed, match="didn't have enough free memory"):
        e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo-mlx", "mlx")] * 2 and not e.loaded     # (memory: no file check either)
    assert engine.checked == [] and all(not cpu for _, cpu in engine.fetched) and e.gpu_tried == "mps"
    assert not any(name == "small" for name, _ in engine.fetched)


def test_a_gpu_error_not_about_memory_has_the_files_checked_first(engine):
    odd = mlx_decoder.MlxError("[METAL] Command buffer execution failed: Internal Error")
    engine.plan["large-v3-turbo-mlx"] = [odd, odd]
    e = engine.Engine("large-v3-turbo")
    with pytest.raises(models.MacGpuFailed) as got:
        e.ensure_model(lambda *a: None)
    assert str(got.value).startswith("Your Mac's graphics processor couldn't load the speech model ([METAL] Command "
                                     "buffer execution failed")
    assert engine.checked == ["large-v3-turbo"] and not e.loaded
    assert engine.loads == [("large-v3-turbo-mlx", "mlx")] * 2                    # (never the processor)


def test_without_metal_a_mac_s_lecture_stops_before_anything_downloads_unless_processor_only(engine, monkeypatch):
    metal(monkeypatch, False)
    e = engine.Engine("large-v3-turbo", device="auto")
    with pytest.raises(models.MacGpuFailed, match=r"can't reach your Mac's graphics processor \(Metal\)"):
        e.ensure_model(lambda *a: None)
    assert engine.fetched == [] and engine.loads == []
    e = engine.Engine("large-v3-turbo", device="cpu")           # "Processor only" (or the lecture card's button)
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo", "cpu")] and e.device == "cpu" and e._decoder[0] == "ct2 decoder"
    assert engine.fetched == [("large-v3-turbo", True)]          # (the processor's own files)


def test_an_intel_mac_s_lecture_stops_and_says_why(engine, monkeypatch):
    monkeypatch.setattr(models.platform, "machine", lambda: "x86_64")
    models.mps_available.cache_clear()
    with pytest.raises(models.MacGpuFailed, match="only on a Mac with Apple silicon"):
        engine.Engine("large-v3-turbo").ensure_model(lambda *a: None)


def test_the_processor_offer_on_a_mac_with_mlx_uses_the_processor_s_files(engine):
    e = engine.Engine("large-v3-turbo", device="cpu")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo", "cpu")] and engine.fetched == [("large-v3-turbo", True)]


# ------------------------------------------------------------------ MLX's decoding (a fake MLX on NumPy)
def _fake_mx():
    """The part of mlx.core the decoder uses, on NumPy (MLX itself runs only on a Mac)."""
    def softmax(x, axis=-1):
        e = np.exp(x - np.max(x, axis=axis, keepdims=True))
        return e / e.sum(axis=axis, keepdims=True)

    def logsumexp(x, axis=-1, keepdims=False):
        m = np.max(x, axis=axis, keepdims=True)
        out = m + np.log(np.exp(x - m).sum(axis=axis, keepdims=True))
        return out if keepdims else np.squeeze(out, axis)

    rng = np.random.default_rng(1)

    def categorical(logits):
        p = softmax(logits)
        return np.array([rng.choice(len(row), p=row) for row in p])

    mx = types.SimpleNamespace(array=lambda x, dtype=None: np.array(x), float16=np.float16, float32=np.float32,
                               softmax=softmax, logsumexp=logsumexp, argmax=np.argmax, repeat=np.repeat,
                               take_along_axis=np.take_along_axis, eval=lambda *a: None,
                               random=types.SimpleNamespace(categorical=categorical))
    return mx


V, EOT, SOT, NOSPEECH, TRANSCRIBE, NOTS = 60, 50, 51, 52, 53, 54
LANG = {"en": 55, "tr": 56}


class _Tok:
    def decode(self, ids):
        return " ".join(f"w{i}" for i in ids if i < EOT)


class _Net:
    """A decoder that writes passage k's script (the encoder output's row k holds k): ``script[k]`` are the tokens it
    is sure of, one a step, then the end. ``seen``: the prompts it was given."""

    def __init__(self, script, lang_logits=None):
        self.script, self.lang_logits, self.seen = script, lang_logits or {}, []

    def decoder(self, inputs, enc, kv_cache=None):
        step = 0 if kv_cache is None else kv_cache + 1
        if kv_cache is None:
            self.seen.append(np.array(inputs).tolist())
        rows, width = np.array(inputs).shape
        logits = np.zeros((rows, width, V), dtype=np.float32)
        for r in range(rows):
            k = int(enc[r, 0, 0])
            seq = self.script[k]
            tok = seq[step] if step < len(seq) else EOT
            logits[r, -1, tok] = 8.0
            logits[r, :, NOSPEECH] = 0.5 * k               # the no-speech token at every place (it is read at <|sot|>)
            logits[r, -1, 7] = 7.9 if k == 2 else 0.0       # passage 2 nearly says w7 too (sampling may pick it)
        return logits, step, None

    def logits(self, tokens, enc):
        out = np.zeros((enc.shape[0], 1, V), dtype=np.float32)
        for r in range(enc.shape[0]):
            for lang, value in self.lang_logits.get(int(enc[r, 0, 0]), {}).items():
                out[r, 0, LANG[lang]] = value
        return out


@pytest.fixture
def mlx_dec(monkeypatch):
    from studia.engine.core import Unit

    mx = _fake_mx()
    monkeypatch.setitem(sys.modules, "mlx", types.SimpleNamespace(core=mx))
    monkeypatch.setitem(sys.modules, "mlx.core", mx)

    def make(script, lang_logits=None):
        dec = mlx_decoder.MlxDecoder.__new__(mlx_decoder.MlxDecoder)
        net = _Net(script, lang_logits)
        hf = types.SimpleNamespace(token_to_id=lambda s: LANG.get(s.strip("<|>")))
        dec.wm = types.SimpleNamespace(model=net, hf_tokenizer=hf)
        dec.max_length = 448
        suppress = np.zeros(V, np.float32)
        suppress[[SOT, NOSPEECH, TRANSCRIBE, NOTS, *LANG.values()]] = -np.inf
        blank = np.zeros(V, np.float32)
        blank[[EOT, 3]] = -np.inf                     # (token 3 is " ")
        dec._suppress, dec._blank = suppress, blank
        dec._eot, dec._sot, dec._no_speech = EOT, SOT, NOSPEECH
        dec._lock = threading.Lock()
        dec.tokenizer = lambda lang: _Tok()
        dec.prompt = lambda lang, previous=True: ([9, 9] if previous else []) + [SOT, LANG[lang], TRANSCRIBE, NOTS]
        enc = np.zeros((len(script), 4, 2), dtype=np.float32)
        for k in range(len(script)):
            enc[k, 0, 0] = k
        return dec, net, enc

    make.units = [Unit(0, 16000 * 4), Unit(0, 16000 * 2), Unit(0, 16000 * 3)]
    return make


def test_mlx_decodes_each_passage_greedily_in_its_language(mlx_dec):
    from studia.engine.core import DecodeOptions

    dec, net, enc = mlx_dec({0: [10, 11, 12], 1: [], 2: [20, 21]})
    out = dec.generate(enc, mlx_dec.units, ["en", "tr", "en"], DecodeOptions(beam_size=5))
    assert [d.lang for d in out] == ["en", "tr", "en"]
    # passage 1 would end at once, which the first step forbids (Whisper's blank rule): its likeliest other token
    # (w0: the rest are all alike) comes first, unsure, then the end
    assert [d.text for d in out] == ["w10 w11 w12", "w0", "w20 w21"]
    assert [d.n_tokens for d in out] == [3, 1, 2]
    # passages decoded per language, each with its own prompt (the "previous text" one, then <|sot|> lang ...)
    assert net.seen == [[[9, 9, SOT, LANG["en"], TRANSCRIBE, NOTS]] * 2, [[9, 9, SOT, LANG["tr"], TRANSCRIBE, NOTS]]]
    # the mean log-probability counts the end too (as Whisper's): sure tokens give nearly 0, the forced one far less
    # (passage 2 nearly says w7 instead: less sure)
    assert -0.05 < out[0].avg_logprob <= 0 and out[0].avg_logprob > out[2].avg_logprob > out[1].avg_logprob
    assert out[1].avg_logprob < -1.0
    # the no-speech probability is read at <|sot|> (the fake makes it grow with the passage)
    assert out[2].no_speech_prob > out[1].no_speech_prob > out[0].no_speech_prob
    assert out[0].compression_ratio > 0


def test_mlx_stops_at_the_token_budget_and_skips_the_previous_text_prompt_when_asked(mlx_dec):
    from studia.engine.core import DecodeOptions, RelistenOptions, Unit

    dec, net, enc = mlx_dec({0: list(range(10, 50)), 1: [10], 2: [11]})
    short = [Unit(0, 16000), Unit(0, 16000), Unit(0, 16000)]       # 1 s: 1 * 14 + 24 = 38 tokens at most
    out = dec.generate(enc, short, ["en"] * 3, DecodeOptions(tokens_per_second=14.0))
    assert out[0].n_tokens == 38
    dec.generate(enc, short, ["en"] * 3, RelistenOptions(prompt=False))
    assert net.seen[-1][0] == [SOT, LANG["en"], TRANSCRIBE, NOTS]


def test_mlx_samples_best_of_tries_at_a_temperature_and_keeps_the_likeliest(mlx_dec):
    from studia.engine.core import DecodeOptions

    dec, net, enc = mlx_dec({0: [10, 11], 1: [12], 2: [20, 21, 22]})
    out = dec.generate(enc, mlx_dec.units, ["en"] * 3, DecodeOptions(temperature=1.0, best_of=3))
    assert len(net.seen[0]) == 9                                     # three tries a passage
    assert [d.lang for d in out] == ["en"] * 3 and out[0].text == "w10 w11"
    assert all(d.avg_logprob <= 0 for d in out)


def test_repetition_penalty_and_no_repeat_ngrams_as_ctranslate2():
    from studia.engine.core import DecodeOptions

    logits = np.array([[2.0, -2.0, 1.0, 0.5]], dtype=np.float32)
    out = mlx_decoder.penalize(logits, [[0, 1]], DecodeOptions(repetition_penalty=2.0))
    assert out.tolist() == [[1.0, -4.0, 1.0, 0.5]] and logits[0, 0] == 2.0      # (a copy)
    out = mlx_decoder.penalize(logits, [[2, 3, 1, 2, 3]], DecodeOptions(no_repeat_ngram_size=3))
    assert math.isinf(out[0, 1]) and out[0, 0] == 2.0                 # "3 1" can't follow "2 3" again
    out = mlx_decoder.penalize(logits, [[0, 3]], DecodeOptions(no_repeat_ngram_size=1))
    assert math.isinf(out[0, 0]) and math.isinf(out[0, 3]) and out[0, 2] == 1.0


def test_mlx_language_prior_between_the_two_languages(mlx_dec):
    dec, net, enc = mlx_dec({0: [], 1: []}, {0: {"en": 2.0, "tr": 0.0}, 1: {"en": 0.0, "tr": 0.0}})
    p = dec.language_prior(enc, ["en", "tr"])
    assert p[0]["en"] == pytest.approx(math.exp(2) / (math.exp(2) + 1)) and p[1] == {"en": 0.5, "tr": 0.5}
    assert dec.language_prior(enc, ["xx"]) == [None, None]


def test_mlx_errors_come_out_as_the_gpu_s_and_memory_is_said_so():
    with pytest.raises(mlx_decoder.MlxError) as got:
        with mlx_decoder._mlx_errors():
            raise RuntimeError("[METAL] Command buffer execution failed: Insufficient Memory")
    assert str(got.value).startswith("out of memory: ") and isinstance(got.value, RuntimeError)
    with pytest.raises(mlx_decoder.MlxError, match="^shape mismatch$"):
        with mlx_decoder._mlx_errors():
            raise ValueError("shape mismatch")
    assert mlx_decoder.memory_error("[metal::malloc] Attempting to allocate 9 GB")


# ------------------------------------------------------------------ the lecture (jobs.py)
def test_a_gpu_error_mid_lecture_counts_as_the_mac_s_gpu_stopping():
    from studia import jobs
    from studia.quality import NoSpeech

    mps, cuda = types.SimpleNamespace(device="mps"), types.SimpleNamespace(device="cuda")
    assert jobs._card_stopped(mps, mlx_decoder.MlxError("[METAL] Command buffer execution failed"))
    assert jobs._card_stopped(mps, RuntimeError("MPSCommandBuffer error: Internal Error"))
    assert not jobs._card_stopped(mps, jobs.ModelFailed("x")) and not jobs._card_stopped(mps, NoSpeech("x"))
    assert not jobs._card_stopped(cuda, RuntimeError("something else"))            # (CUDA keeps its own words)
    assert jobs._card_stopped(cuda, RuntimeError("CUDA failed with error unspecified launch failure"))
    assert jobs._card_stopped_text(RuntimeError("x"), "mps").startswith("Your Mac's graphics processor stopped")
    assert "ran out of memory" in jobs._card_stopped_text(mlx_decoder.MlxError("out of memory: x"), "mps")


def test_the_mac_s_note_about_maximum_accuracy_is_told_once():
    from studia import jobs

    told = []
    me = types.SimpleNamespace(emit=told.append, _card_stopped=False)
    engine = types.SimpleNamespace(gpu_error="", device="mps", device_pref="auto",
                                   device_info={"warning": "Maximum accuracy didn't fit"})
    assert jobs.JobManager._card_note(me, engine, "large-v3-turbo") == "Maximum accuracy didn't fit"
    assert jobs.JobManager._card_note(me, engine, "large-v3-turbo") == "Maximum accuracy didn't fit" and len(told) == 1
    engine = types.SimpleNamespace(gpu_error="", device="mps", device_pref="auto", device_info={})
    assert jobs.JobManager._card_note(me, engine, "large-v3-turbo") == "" and len(told) == 1


# ------------------------------------------------------------------ the rest that runs on a GPU
def test_listening_to_videos_on_a_mac_uses_the_picked_model_on_its_gpu(monkeypatch):
    from studia import listen

    monkeypatch.setattr(models, "resolve_device", lambda pref: ("mps", "float16") if pref != "cpu" else ("cpu", "int8"))
    asked = []
    monkeypatch.setattr(models, "model_is_downloaded", lambda m, on_cpu=None: asked.append((m, on_cpu)) or True)
    s = types.SimpleNamespace(model="large-v3-turbo", device="auto")
    assert listen.speech_choice(s) == ("large-v3-turbo", "auto", "mps", "")
    assert asked == [("large-v3-turbo", False)]                        # (its MLX files)
    s = types.SimpleNamespace(model="large-v3-turbo", device="cpu")             # "Processor only": Small, as before
    assert listen.speech_choice(s) == ("small", "cpu", "cpu", "")
    assert ("small", True) in asked                                    # (the processor's files)
    assert listen._where(types.SimpleNamespace(device="mps")) == "mps" and listen._on_card(types.SimpleNamespace(device="mps"))
    assert listen._where(types.SimpleNamespace(device="cuda:0")) == "cuda"
    assert listen._where(types.SimpleNamespace(device="cpu")) == "cpu"


def test_the_catch_up_estimate_counts_the_mac_s_gpu_as_a_gpu():
    from studia import catchup
    from studia.api import Api

    loaded = types.SimpleNamespace(loaded=True, device_info={"device": "mps"})
    me = types.SimpleNamespace(_s=types.SimpleNamespace(settings=types.SimpleNamespace(device="auto"),
                                                        jobs=types.SimpleNamespace(_engine=loaded)))
    assert Api._gpu(me) == "mps"
    me._s.settings.device = "cpu"
    assert Api._gpu(me) == ""
    info = {"gpu": {"available": True, "libraries": True, "used": True, "apple": True, "mac": True}}
    me = types.SimpleNamespace(_s=types.SimpleNamespace(
        settings=types.SimpleNamespace(device="auto"), jobs=types.SimpleNamespace(_engine=None),
        lib=types.SimpleNamespace(get_meta=lambda k: json.dumps(info))))
    assert Api._gpu(me) == "mps"
    info["gpu"].pop("apple")
    assert Api._gpu(me) == "cuda"
    # a conservative guess for MLX (GitHub's virtual M1: ~9x in one language), below an NVIDIA card's
    assert 1.0 < catchup.speed("mps", "large-v3-turbo") == catchup.SPEED["mps"]["large-v3-turbo"] < 9.0
    assert catchup.speed(True, "large-v3-turbo") == 22.0 and catchup.speed(False, "large-v3-turbo") == 1.0
    assert catchup.summary([], "mps")["gpu"] is True


def test_the_offline_ai_uses_the_mac_s_processor():
    from studia import local_llm

    assert local_llm._llm_device("mps") == "cpu"                      # (CTranslate2's Metal wrote broken text)
    assert local_llm._llm_device("cuda") == "cuda" and local_llm._llm_device("cpu") == "cpu"


# ------------------------------------------------------------------ the Mac build's speech check (mac.yml)
def _speech_check_script():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parent.parent / "packaging" / "mac_speech_check.py"
    spec = importlib.util.spec_from_file_location("mac_speech_check", path)
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    return check


def test_the_speech_check_runs_the_app_s_engine_and_judges_its_words(monkeypatch, tmp_path):
    """packaging/mac_speech_check.py: the app's own engine (engine/selfcheck.py) on an English and a Turkish clip;
    each clip's words against the text spoken (a loose bound) and its speed; it fails off the Mac's GPU."""
    import wave

    from studia.engine import selfcheck

    check = _speech_check_script()
    assert check.words("İki direnç EŞİTSE, çıkış.", "tr") == ["iki", "direnç", "eşitse", "çıkış"]
    assert check.wer(["a", "b", "c", "d"], ["a", "x", "c"]) == 0.5
    wav = tmp_path / "en.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(np.zeros(32000, dtype=np.int16).tobytes())

    class Engine:
        def __init__(self, model, device):
            self.model_name, self.device, self.device_info = model, "mps", {"compute_type": "float16"}

        def ensure_model(self, progress):
            pass

        def transcribe(self, audio, progress, cancel):
            import time

            time.sleep(0.05)                      # (a clock that ticks coarsely would see no time at all)
            text = check.TEXTS["en"][1]
            return types.SimpleNamespace(segments=[types.SimpleNamespace(text=text)], language_seconds={"en": 2.0})

        def unload(self):
            pass

    from studia.engine import transcriber

    monkeypatch.setattr(transcriber, "Engine", Engine)
    monkeypatch.setattr(mlx_decoder, "version", lambda: "0.32.5")
    got = selfcheck.run([("en", str(wav))])
    assert got["device"] == "mps" and got["mlx"] == "0.32.5" and got["clips"][0]["audio_s"] == 2.0
    assert check.judge(got) == [] and got["clips"][0]["wer"] == 0.0
    assert got["clips"][0]["x_realtime"] > check.MIN_X
    got["clips"][0]["text"] = "Today we look at something else entirely."
    got["device"] = "cpu"
    bad = check.judge(got)
    assert any("not on the Mac's GPU" in b for b in bad) and any("of the words wrong" in b for b in bad)
    assert check.judge({"error": "MacGpuFailed: x", "clips": []}) == ["the model didn't load: MacGpuFailed: x"]
    out = tmp_path / "result.json"
    assert selfcheck.main([str(out), f"en={wav}"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["clips"][0]["text"].startswith("Today we look")
