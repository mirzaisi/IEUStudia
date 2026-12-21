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


def test_storage_on_a_mac_shows_and_removes_a_model_s_processor_copy_too(mac, monkeypatch, tmp_path):
    """Settings → Storage: the processor's (CTranslate2) copy of a model (Small from 5.0.1, or Turbo downloaded for a
    lecture on the processor) counts as the model's own on a Mac too, with the size of both copies; removing it
    removes both."""
    from studia import components

    metal(monkeypatch, True)
    monkeypatch.setattr(models, "_settings_device", lambda: "auto")
    root = tmp_path / "models"
    ct2 = root / "small"
    ct2.mkdir()
    for name, size in (("model.bin", 3000), ("config.json", 10), ("tokenizer.json", 20), (".complete", 2)):
        (ct2 / name).write_bytes(b"x" * size)
    assert not models.model_is_downloaded("small")                    # (not the GPU's: its MLX copy isn't here)
    assert models.own_copy("small") and components.own_speech_model("small")
    assert models.own_size_mb("small") == 0                           # (3 KB)
    (ct2 / "model.bin").write_bytes(b"x" * 2_000_000)
    mlx = root / "small-mlx"
    mlx.mkdir()
    (mlx / "weights.npz").write_bytes(b"x" * 1_000_000)               # (a GPU download not finished: counted too)
    assert models.own_size_mb("small") == 3
    row = next(m for m in components.catalog()["speech"] if m["id"] == "small")
    assert row["own"] is True and row["ready"] is False and row["disk_mb"] == 3
    other = next(m for m in components.catalog()["speech"] if m["id"] == "large-v3")
    assert other["own"] is False and other["disk_mb"] == 0
    assert "medium" not in {m["id"] for m in components.catalog()["speech"]}     # (5.1.1: not offered on a Mac)
    models.delete_model("small")
    assert not ct2.exists() and not mlx.exists() and not models.own_copy("small")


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


def test_maximum_accuracy_that_failed_otherwise_has_its_own_files_checked_before_turbo(engine, monkeypatch):
    """Not about memory: large-v3's own MLX files may be damaged. Checked (damaged ones deleted, downloaded afresh with
    the next lecture), and Turbo still transcribes this one; a memory failure checks nothing."""
    engine.plan["large-v3-mlx"] = [mlx_decoder.MlxError("[METAL] Command buffer execution failed")]
    e = engine.Engine("large-v3")
    e.ensure_model(lambda *a: None)
    assert engine.checked == ["large-v3"] and e.model_name == "large-v3-turbo" and e.loaded
    assert engine.loads == [("large-v3-mlx", "mlx"), ("large-v3-turbo-mlx", "mlx")]

    def damaged(name, path):
        engine.checked.append(name)
        raise models.ModelDamaged("The speech model's files on this PC were damaged")
    monkeypatch.setattr(models, "check_mlx_files", damaged)
    engine.checked.clear()
    engine.plan["large-v3-mlx"] = [mlx_decoder.MlxError("[METAL] Command buffer execution failed")]
    e = engine.Engine("large-v3")
    e.ensure_model(lambda *a: None)                       # (deleted: nothing stops this lecture)
    assert engine.checked == ["large-v3"] and e.model_name == "large-v3-turbo" and e.device == "mps"
    assert e.device_info["warning"].startswith("Maximum accuracy couldn't be loaded on this Mac's graphics processor")
    engine.checked.clear()
    engine.plan["large-v3-mlx"] = [mlx_decoder.MlxError("out of memory: [metal::malloc] Attempting to allocate")]
    engine.Engine("large-v3").ensure_model(lambda *a: None)
    assert engine.checked == []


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


def test_the_mac_s_gpu_batches_what_fits_and_gives_its_cache_back_after_each_lecture(engine, monkeypatch):
    e = engine.Engine("large-v3-turbo")
    e.ensure_model(lambda *a: None)
    assert e._batch_size() == 4                                      # (a model that says nothing: as before)
    e._wm = types.SimpleNamespace(max_batch=lambda most=4: 2, supported_languages=["en", "tr"], unload=lambda: None)
    assert e._batch_size() == 2
    cleared = []
    monkeypatch.setattr(mlx_decoder, "clear_cache", lambda: cleared.append(1))
    monkeypatch.setattr(e, "_checkpoint", lambda *a: None)

    def decode(*a):
        raise mlx_decoder.MlxError("[METAL] Command buffer execution failed")

    monkeypatch.setattr(e, "_decode_units", decode)
    speech = types.SimpleNamespace(seconds=0.0, units=[], warnings=[], stats={}, gain=1.0)
    with pytest.raises(mlx_decoder.MlxError):
        e.transcribe(np.zeros(16000, np.float32), lambda *a: None, None, speech=speech)
    assert cleared == [1]                                            # (also when the lecture failed)
    monkeypatch.setattr(e, "_decode_units", lambda *a: ([], []))
    e.transcribe(np.zeros(16000, np.float32), lambda *a: None, None, speech=speech)
    assert cleared == [1, 1]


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

    keys: list = []

    def key(seed):
        return np.array([0, seed], dtype=np.uint32)

    def split(k, num=2):
        return np.array([[k[1] + 1 + i, k[1] + 7 + i] for i in range(num)], dtype=np.uint32)

    def categorical(logits, key=None):
        # a decode's own key, never MLX's global one (made on another thread, it can't be used on this one)
        assert key is not None, "sampled with MLX's global key"
        keys.append(np.array(key).tolist())
        rng = np.random.default_rng(int(np.array(key).sum()))
        p = softmax(logits)
        return np.array([rng.choice(len(row), p=row) for row in p])

    mx = types.SimpleNamespace(array=lambda x, dtype=None: np.array(x), float16=np.float16, float32=np.float32,
                               softmax=softmax, logsumexp=logsumexp, argmax=np.argmax, repeat=np.repeat,
                               take_along_axis=np.take_along_axis, eval=lambda *a: None,
                               random=types.SimpleNamespace(categorical=categorical, key=key, split=split), keys=keys)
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
    make.mx = mx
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
    # each step drew with a key of this decode's own, split afresh at every step (MLX's global key, made on the thread
    # that loaded the model, fails on another since MLX 0.31.2)
    keys = mlx_dec.mx.keys
    assert keys and len({tuple(k) for k in keys}) == len(keys)


def test_a_temperature_decode_holds_only_the_rows_that_fit_in_the_gpu_s_memory(mlx_dec):
    """best_of tries are rows of their own: three passages of three tries each, with room for three rows at a time,
    are decoded a passage at a time, each still with its three tries."""
    from studia.engine.core import DecodeOptions

    dec, net, enc = mlx_dec({0: [10, 11], 1: [12], 2: [20, 21, 22]})
    dec.wm.max_rows = lambda: 3
    out = dec.generate(enc, mlx_dec.units, ["en"] * 3, DecodeOptions(temperature=0.3, best_of=3))
    assert [len(s) for s in net.seen] == [3, 3, 3] and out[0].text == "w10 w11" and out[2].text.startswith("w20")
    net.seen.clear()
    dec.generate(enc, mlx_dec.units, ["en"] * 3, DecodeOptions())  # greedy: one row a passage, all three at once
    assert [len(s) for s in net.seen] == [3]


def test_a_mistake_in_the_decoder_s_own_code_is_not_the_gpu_s_failure(mlx_dec, monkeypatch):
    from studia.engine.core import DecodeOptions

    dec, net, enc = mlx_dec({0: [10, 11], 1: [12], 2: [20]})
    for error in (IndexError, TypeError, AttributeError, AssertionError, KeyError, ValueError):
        monkeypatch.setattr(mlx_decoder, "penalize", lambda *a, e=error: (_ for _ in ()).throw(e("ours")))
        with pytest.raises(error) as got:
            dec.generate(enc, mlx_dec.units, ["en"] * 3, DecodeOptions(repetition_penalty=1.2))
        assert not isinstance(got.value, mlx_decoder.MlxError)
    # MLX's own failure (the network raising) is the GPU's
    net.decoder = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("[metal::malloc] Resource limit (499000) exceeded."))
    with pytest.raises(mlx_decoder.MlxError, match="^out of memory: "):
        dec.generate(enc, mlx_dec.units, ["en"] * 3, DecodeOptions())


def test_mlx_is_held_to_the_gpu_s_working_set_and_a_model_that_wont_fit_isnt_loaded(monkeypatch, tmp_path):
    """Metal reports running out of memory on a thread of its own, where nothing can catch it (the app stops): MLX is
    held to the GPU's recommended working set, its cache to 1 GB at most, and a model that wouldn't fit isn't loaded
    (Maximum accuracy then runs as Fast & accurate: Engine._mac_again)."""
    told: dict = {}
    mx = types.SimpleNamespace(gpu="gpu", device_info=lambda d=None: {"max_recommended_working_set_size": 5_000_000_000},
                               set_memory_limit=lambda n: told.__setitem__("memory", n),
                               set_cache_limit=lambda n: told.__setitem__("cache", n))
    monkeypatch.setitem(sys.modules, "mlx", types.SimpleNamespace(core=mx))
    monkeypatch.setitem(sys.modules, "mlx.core", mx)
    assert mlx_decoder.gpu_budget() == 5_000_000_000
    assert mlx_decoder.set_limits() == 5_000_000_000 and told == {"memory": 5_000_000_000, "cache": 625_000_000}
    mx.device_info = lambda d=None: {"max_recommended_working_set_size": 64_000_000_000}
    assert mlx_decoder.set_limits() and told["cache"] == mlx_decoder.CACHE_LIMIT        # (1 GB at most)
    mx.device_info = lambda d=None: {}
    told.clear()
    assert mlx_decoder.set_limits() == 0 and told == {}                                  # (unknown: MLX's own)

    # what a model needs: its weights' file, a passage's encoding and decoding, and a margin
    large = {"n_mels": 128, "n_audio_ctx": 1500, "n_audio_state": 1280, "n_audio_head": 20, "n_audio_layer": 32,
             "n_vocab": 51866, "n_text_ctx": 448, "n_text_state": 1280, "n_text_head": 20, "n_text_layer": 32}
    turbo = {**large, "n_text_layer": 4}
    d = tmp_path / "m"
    d.mkdir()
    (d / "config.json").write_text(json.dumps({**large, "model_type": "whisper"}), encoding="utf-8")
    (d / "weights.npz").write_bytes(b"w" * 1000)
    dims = types.SimpleNamespace(**large)
    assert mlx_decoder.needs(d) == (1000 + mlx_decoder.encode_bytes(dims) + mlx_decoder.decode_bytes(dims)
                                    + mlx_decoder.RESERVE)
    assert mlx_decoder.needs(tmp_path / "none") == 0                                     # (its load says what is wrong)
    weights = {m: next(f[3] for f in models.MLX_FILES[m] if f[2].startswith("weights.")) for m in ("large-v3", "large-v3-turbo")}

    def need(m, cfg):
        dm = types.SimpleNamespace(**cfg)
        return weights[m] + mlx_decoder.encode_bytes(dm) + mlx_decoder.decode_bytes(dm) + mlx_decoder.RESERVE

    assert 4.0e9 < need("large-v3", large) < 5.0e9 and 2.3e9 < need("large-v3-turbo", turbo) < 3.0e9

    # load: a model that doesn't fit is refused before anything is loaded, in words that say it is about memory
    monkeypatch.setattr(mlx_decoder, "set_limits", lambda: 4_000_000_000)
    monkeypatch.setattr(mlx_decoder, "needs", lambda path: 4_500_000_000)
    monkeypatch.setattr(mlx_decoder, "MlxWhisper", lambda *a: pytest.fail("loaded a model that doesn't fit"))
    with pytest.raises(mlx_decoder.MlxError) as got:
        mlx_decoder.load(d)
    assert str(got.value) == "out of memory: the model needs about 4.5 GB of the graphics processor's 4.0 GB"
    assert mlx_decoder.memory_error(str(got.value))


def test_a_batch_on_the_mac_s_gpu_holds_only_the_passages_that_fit():
    turbo = types.SimpleNamespace(n_mels=128, n_audio_ctx=1500, n_audio_state=1280, n_audio_head=20, n_audio_layer=32,
                                  n_vocab=51866, n_text_ctx=448, n_text_state=1280, n_text_head=20, n_text_layer=4)
    wm = mlx_decoder.MlxWhisper.__new__(mlx_decoder.MlxWhisper)
    wm.dims, wm.weights_bytes = turbo, 1_600_000_000
    wm.budget = 0                                                      # unknown: as before
    assert wm.max_batch() == 4 and wm.max_rows() == 0
    wm.budget = 16_000_000_000
    assert wm.max_batch() == 4 and wm.max_rows() > 100
    wm.budget = 3_200_000_000                                          # ~1 GB left: one or two passages
    per = mlx_decoder.encode_bytes(turbo) + mlx_decoder.decode_bytes(turbo)
    assert wm.max_batch() == (3_200_000_000 - 1_600_000_000 - mlx_decoder.RESERVE) // per == 1
    wm.budget = 1_000_000_000                                          # nothing left: still one at a time
    assert wm.max_batch() == 1 and wm.max_rows() == 1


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


def test_errors_mlx_raises_come_out_as_the_gpu_s_and_memory_is_said_so():
    """Errors MLX raises in the calling thread (Metal's own failure on its completion thread can't be caught: it is
    kept from happening, see test_mlx_is_held_to_the_gpu_s_working_set...)."""
    with pytest.raises(mlx_decoder.MlxError) as got:
        with mlx_decoder._mlx_errors():
            raise RuntimeError("[malloc] Unable to allocate 9663676416 bytes.")
    assert str(got.value).startswith("out of memory: ") and isinstance(got.value, RuntimeError)
    with pytest.raises(mlx_decoder.MlxError, match="^out of memory: MemoryError$"):
        with mlx_decoder._mlx_errors():
            raise MemoryError()
    with pytest.raises(mlx_decoder.MlxError, match=r"^\[METAL\] Command buffer execution failed: Internal Error$"):
        with mlx_decoder._mlx_errors():
            raise RuntimeError("[METAL] Command buffer execution failed: Internal Error")
    # anything else is a mistake of IEUStudia's own: as it is
    for error in (ValueError, IndexError, TypeError, AttributeError, AssertionError, KeyError, NotImplementedError):
        with pytest.raises(error) as other:
            with mlx_decoder._mlx_errors():
                raise error("shape mismatch")
        assert not isinstance(other.value, mlx_decoder.MlxError)
    assert mlx_decoder.memory_error("[metal::malloc] Attempting to allocate 9 GB")


# ------------------------------------------------------------------ the lecture (jobs.py)
def test_a_gpu_error_mid_lecture_counts_as_the_mac_s_gpu_stopping():
    from studia import jobs
    from studia.quality import NoSpeech

    mps, cuda = types.SimpleNamespace(device="mps"), types.SimpleNamespace(device="cuda")
    assert jobs._card_stopped(mps, mlx_decoder.MlxError("[METAL] Command buffer execution failed"))
    assert not jobs._card_stopped(mps, jobs.ModelFailed("x")) and not jobs._card_stopped(mps, NoSpeech("x"))
    # a mistake in IEUStudia's own code is said as it is, not as "the graphics processor stopped"
    for mistake in (RuntimeError("generator raised StopIteration"), IndexError("list index out of range"),
                    TypeError("x"), AttributeError("x"), AssertionError(), KeyError("x"), ValueError("x")):
        assert not jobs._card_stopped(mps, mistake)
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
    # the picked model's MLX files not here yet: no listening, never Small on the processor behind the student's back
    monkeypatch.setattr(models, "model_is_downloaded", lambda m, on_cpu=None: bool(on_cpu))
    assert listen.speech_choice(types.SimpleNamespace(model="large-v3-turbo", device="auto")) == ("", "", "", "no_model")
    assert listen._where(types.SimpleNamespace(device="mps")) == "mps" and listen._on_card(types.SimpleNamespace(device="mps"))
    assert listen._where(types.SimpleNamespace(device="cuda:0")) == "cuda"
    assert listen._where(types.SimpleNamespace(device="cpu")) == "cpu"


def test_a_mac_whose_gpu_cant_be_reached_listens_only_with_processor_only(mac, monkeypatch):
    """Its lectures stop and offer the processor (models.metal_missing): study plans never listen with Small on the
    processor behind the student's back either. "Processor only" chosen: Small there, as before (15 Dec rule)."""
    from studia import listen

    monkeypatch.setattr(models, "model_is_downloaded", lambda m, on_cpu=None: True)
    for machine, ok in (("arm64", False), ("x86_64", True)):        # MLX doesn't reach Metal; an Intel Mac
        monkeypatch.setattr(models.platform, "machine", lambda m=machine: m)
        metal(monkeypatch, ok)
        assert models.metal_missing() is True
        for model in ("large-v3-turbo", "small"):
            for device in ("auto", "cuda"):
                s = types.SimpleNamespace(model=model, device=device)
                assert listen.speech_choice(s) == ("", "", "", "no_model")
        s = types.SimpleNamespace(model="large-v3-turbo", device="cpu")
        assert listen.speech_choice(s) == ("small", "cpu", "cpu", "")
        assert listen.speech_choice(types.SimpleNamespace(model="small", device="cpu")) == ("small", "cpu", "cpu", "")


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

    threads: dict = {}
    from studia.engine.core import Decoded

    class Decoder:                                # the engine's own decoder, for the temperature decode
        def features(self, audio, units):
            threads["features"] = (threading.current_thread().name, units[0].end)
            return np.zeros((1, 128, 3000), np.float32)

        def encode(self, feats):
            return feats

        def generate(self, enc, units, langs, opts):
            threads["sampled"] = (threading.current_thread().name, opts.temperature, opts.best_of, langs)
            return [Decoded("en", "Today we look at the voltage divider. Two resistors in series share the input "
                                  "voltage.", -0.2, 0.0, 1.2, 20)]

    class Engine:
        def __init__(self, model, device):
            self.model_name, self.device, self.device_info = model, "mps", {"compute_type": "float16"}
            self._decoder = Decoder()

        def ensure_model(self, progress):
            threads["load"] = threading.current_thread().name

        def transcribe(self, audio, progress, cancel):
            import time

            threads["transcribe"] = threading.current_thread().name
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
    # as in the app: loaded on one thread, transcribed on another, sampled (0.3, best of 3) on a third
    me = threading.current_thread().name
    assert threads["load"] == "model-preload" and threads["transcribe"] == "transcribe" and me not in threads.values()
    assert threads["sampled"] == ("study-plan", 0.3, 3, ["en"]) and threads["features"] == ("study-plan", 32000)
    assert got["sampled"]["thread"] == "study-plan" and got["sampled"]["text"]
    assert check.judge(got) == [] and got["clips"][0]["wer"] == 0.0 and got["sampled"]["known"] == 1.0
    assert got["clips"][0]["x_realtime"] > check.MIN_X
    got["clips"][0]["text"] = "Today we look at something else entirely."
    got["device"] = "cpu"
    bad = check.judge(got)
    assert any("not on the Mac's GPU" in b for b in bad) and any("of the words wrong" in b for b in bad)
    assert check.judge({"error": "MacGpuFailed: x", "clips": []}) == ["the model didn't load: MacGpuFailed: x"]
    # the temperature decode: missing, failed, or not the clip's words
    got["device"] = "mps"
    got["clips"][0]["text"] = check.TEXTS["en"][1]
    assert check.judge({**got, "sampled": None}) == ["no temperature decode was made"]
    assert check.judge({**got, "sampled": {"lang": "en", "error": "RuntimeError: There is no Stream(gpu, 1) in "
                                           "current thread"}}) == [
        "temperature decode: RuntimeError: There is no Stream(gpu, 1) in current thread"]
    assert check.judge({**got, "sampled": {"lang": "en", "text": "oh oh oh oh oh oh oh oh oh oh oh oh"}})[0].startswith(
        "temperature decode: 12 words, 0% of them the clip's")
    out = tmp_path / "result.json"
    assert selfcheck.main([str(out), f"en={wav}"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["clips"][0]["text"].startswith("Today we look")
    # the app's own check fails too when the temperature decode did
    monkeypatch.setattr(Decoder, "generate", lambda *a: (_ for _ in ()).throw(RuntimeError("no stream")))
    assert selfcheck.main([str(tmp_path / "bad.json"), f"en={wav}"]) == 1
    assert "no stream" in json.loads((tmp_path / "bad.json").read_text(encoding="utf-8"))["sampled"]["error"]


def test_the_licences_of_mlx_and_mlx_whisper_go_with_the_source_and_both_apps():
    """engine/mlx_model.py is copied from mlx-whisper (MIT) and the Mac app bundles MLX (MIT): their notices are in
    THIRD-PARTY-NOTICES.txt, which both builds carry (the Mac one MLX's package metadata too), and mac.yml checks it."""
    from pathlib import Path

    root = Path(__file__).parent.parent
    notices = (root / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
    assert notices.count("Copyright © 2023 Apple Inc.") == 2 and "Copyright (c) 2022 OpenAI" in notices
    assert notices.count("Permission is hereby granted, free of charge") == 3 and "mlx-whisper 0.4.3" in notices
    mac = (root / "packaging" / "IEUStudia-mac.spec").read_text(encoding="utf-8")
    assert 'ROOT / "THIRD-PARTY-NOTICES.txt"' in mac and 'copy_metadata("mlx")' in mac
    assert 'ROOT / "THIRD-PARTY-NOTICES.txt"' in (root / "packaging" / "IEUStudia.spec").read_text(encoding="utf-8")
    assert "THIRD-PARTY-NOTICES.txt is not in the app" in (root / ".github" / "workflows" / "mac.yml").read_text(
        encoding="utf-8")
    assert "THIRD-PARTY-NOTICES.txt" in (root / "src" / "studia" / "engine" / "mlx_model.py").read_text(encoding="utf-8")
