"""A Mac's own GPU transcribes (CTranslate2 4.9.1+, Metal, device "mps"): on the processor a 65-minute lecture took
3 h 22 min with Turbo on an M3 (the Mac tester, PR #19). Windows and Linux choose as before."""
from __future__ import annotations

import sys
import types

import pytest

from studia import hardware
from studia.engine import models

pytestmark = pytest.mark.mac_gpu                       # (fakes the engine itself: conftest.no_real_mac_gpu stays out)


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(models.platform, "machine", lambda: "arm64")
    models.mps_available.cache_clear()
    models.mps_compute_type.cache_clear()
    yield
    models.mps_available.cache_clear()
    models.mps_compute_type.cache_clear()


def ct2(monkeypatch, mps_types):
    def supported(device):
        if device == "mps" and mps_types is not None:
            return list(mps_types)
        raise ValueError(f"unsupported device {device}")
    monkeypatch.setitem(sys.modules, "ctranslate2", types.SimpleNamespace(get_supported_compute_types=supported))


def test_a_mac_with_metal_transcribes_on_its_gpu_in_float16(mac, monkeypatch):
    ct2(monkeypatch, ["float16", "bfloat16", "float32", "int8"])
    assert models.resolve_device("auto") == ("mps", "float16")
    assert models.resolve_device("cuda") == ("mps", "float16")          # "Graphics card" chosen on a Mac: its own GPU
    assert models.resolve_device("cpu") == ("cpu", "int8")


def test_an_older_engine_or_an_intel_mac_stays_on_the_processor(mac, monkeypatch):
    ct2(monkeypatch, None)                                               # 4.8.3: "unsupported device mps"
    assert models.resolve_device("auto") == ("cpu", "int8")
    models.mps_available.cache_clear()
    ct2(monkeypatch, ["float16"])
    monkeypatch.setattr(models.platform, "machine", lambda: "x86_64")
    assert models.resolve_device("auto") == ("cpu", "int8")


def test_windows_never_asks_for_metal(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    models.mps_available.cache_clear()
    monkeypatch.setattr(models, "cublas_available", lambda: False)
    ct2(monkeypatch, ["float16"])
    assert models.mps_available() is False
    assert models.resolve_device("auto") == ("cpu", "int8")
    models.mps_available.cache_clear()


def test_the_setup_recommends_small_on_every_mac_and_turbo_stays_selectable_with_a_warning(mac, monkeypatch):
    """Until a real Mac measures Turbo on its GPU (on GitHub's virtual Mac the GPU was only 1.65x its processor with
    Small, and Turbo took 3 h 22 min on an M3's processor), every Mac is recommended Small."""
    facts = {"windows": {"x64": True, "build": 99999, "linux": True}, "cpu": {"avx": True, "avx2": True},
             "gpu": {"present": False}, "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "/Users/x"},
             "webview2": True}
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])            # (the screen's lines: not what is tested here)
    ct2(monkeypatch, ["float16"])
    a = hardware.assess(facts)
    assert a["recommended_model"] == "small" and a["apple_gpu"] is True and a["gpu"] is False and a["mac"] is True
    assert a["models"]["large-v3-turbo"]["ok"] and not any("NVIDIA graphics card, the processor" in w for w in a["warnings"])
    assert a["models"]["large-v3-turbo"]["note"].startswith("May be slow on a Mac") and "note" not in a["models"]["small"]
    models.mps_available.cache_clear()
    ct2(monkeypatch, None)
    a = hardware.assess(facts)
    assert a["recommended_model"] == "small" and a["apple_gpu"] is False
    assert not a["models"]["large-v3-turbo"]["ok"]                     # (the processor alone: hours per lecture)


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


def test_a_mac_whose_gpu_fails_transcribes_with_small_and_turbo_is_no_longer_recommended(mac, monkeypatch, tmp_path):
    """The setup recommended Turbo for the Mac's GPU, the GPU failed to load it, and the processor took over with the
    same Turbo: hours per lecture. Now Small loads instead (said to the student), and the failure is remembered."""
    from studia.engine import transcriber

    ct2(monkeypatch, ["float16"])
    monkeypatch.setattr(hardware.platform, "mac_ver", lambda: ("15.2", ("", "", ""), "arm64"))
    loaded = []

    class Model:
        def __init__(self, path, device, compute_type, **kw):
            if device == "mps":
                raise RuntimeError("Metal: failed to create the pipeline")
            loaded.append((path, device))
            self.model = types.SimpleNamespace(n_mels=128, unload_model=lambda: None)
            self.supported_languages = ["en", "tr"]

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    monkeypatch.setattr(transcriber, "local_model_path", lambda name: str(tmp_path / name))
    monkeypatch.setattr(transcriber, "import_onnxruntime", lambda: None)
    monkeypatch.setattr(transcriber, "setup_cuda_dlls", lambda: None)
    monkeypatch.setattr(transcriber, "UnitDecoder", lambda wm: None)
    facts = {"windows": {"x64": True, "build": 99999, "linux": True}, "cpu": {"avx": True, "avx2": True},
             "gpu": {"present": False}, "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "/Users/x"},
             "webview2": True}
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])
    assert hardware.assess(facts)["apple_gpu"] is True
    e = transcriber.Engine("large-v3-turbo")
    e.ensure_model(lambda *a: None)
    assert loaded == [(str(tmp_path / "small"), "cpu")] and e.model_name == "small" and e.gpu_tried == "mps"
    assert "Small model (Fast & accurate would take hours" in e.device_info["warning"]
    assert hardware.mac_gpu_failed()["model"] == "large-v3-turbo"
    a = hardware.assess(facts)
    assert a["recommended_model"] == "small" and a["apple_gpu"] is False
    # Small itself: loaded on the processor as it is (and remembered too)
    loaded.clear()
    e = transcriber.Engine("small")
    e.ensure_model(lambda *a: None)
    assert loaded == [(str(tmp_path / "small"), "cpu")] and "Small model" not in e.device_info["warning"]
    # macOS updated: the GPU is tried again (recommended again), and one that runs it is no longer remembered
    monkeypatch.setattr(hardware.platform, "mac_ver", lambda: ("15.3", ("", "", ""), "arm64"))
    assert hardware.apple_gpu() is True
    monkeypatch.setattr(hardware.platform, "mac_ver", lambda: ("15.2", ("", "", ""), "arm64"))
    assert hardware.apple_gpu() is False
    hardware.forget_mac_gpu_failed()
    assert hardware.apple_gpu() is True and hardware.mac_gpu_failed() == {}


def test_the_lecture_says_what_the_mac_s_processor_used_and_the_engine_stays():
    """The lecture's note is the engine's own words (Small instead of Turbo), told once as a toast; the engine that
    fell back is kept (the GPU is tried again at the next start, not before every lecture)."""
    from studia import jobs

    told = []
    me = types.SimpleNamespace(emit=told.append, _card_stopped=False)
    engine = types.SimpleNamespace(gpu_error="Metal failed", gpu_tried="mps", device="cpu", device_pref="auto",
                                   device_info={"warning": "Small instead"})
    assert jobs.JobManager._card_note(me, engine, "small") == "Small instead"
    assert jobs.JobManager._card_note(me, engine, "small") == "Small instead" and len(told) == 1
    assert jobs.JobManager._let_fallback_go(me, engine) is None and not hasattr(me, "_engine")
