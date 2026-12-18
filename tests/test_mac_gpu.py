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


def test_the_setup_recommends_turbo_on_a_mac_whose_gpu_runs_it(mac, monkeypatch):
    facts = {"windows": {"x64": True, "build": 99999, "linux": True}, "cpu": {"avx": True, "avx2": True},
             "gpu": {"present": False}, "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "/Users/x"},
             "webview2": True}
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])            # (the screen's lines: not what is tested here)
    ct2(monkeypatch, ["float16"])
    a = hardware.assess(facts)
    assert a["recommended_model"] == "large-v3-turbo" and a["apple_gpu"] is True and a["gpu"] is False
    assert a["models"]["large-v3-turbo"]["ok"] and not any("NVIDIA graphics card, the processor" in w for w in a["warnings"])
    models.mps_available.cache_clear()
    ct2(monkeypatch, None)
    a = hardware.assess(facts)
    assert a["recommended_model"] == "small" and a["apple_gpu"] is False
