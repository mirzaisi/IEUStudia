"""A Mac always transcribes on its own GPU (CTranslate2 4.9.4+, Metal, device "mps") with Fast & accurate (the owner,
Dec 2026): on the processor a 65-minute lecture took 3 h 22 min with Turbo on an M3 (the Mac tester, PR #19). A GPU
that fails is tried once more, then the lecture stops and its card offers the processor once; nothing falls back to
the processor or to Small on its own. Windows and Linux choose as before."""
from __future__ import annotations

import json
import sys
import types

import numpy as np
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


FACTS = {"windows": {"x64": True, "build": 99999, "linux": True, "mac": True}, "cpu": {"avx": True, "avx2": True},
         "gpu": {"present": False}, "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "/Users/x"},
         "webview2": True}


# ------------------------------------------------------------------ where it runs
def test_a_mac_with_metal_transcribes_on_its_gpu_in_float16(mac, monkeypatch):
    ct2(monkeypatch, ["float16", "bfloat16", "float32", "int8"])
    assert models.resolve_device("auto") == ("mps", "float16")
    assert models.resolve_device("cuda") == ("mps", "float16")          # "Graphics card" chosen on a Mac: its own GPU
    assert models.resolve_device("cpu") == ("cpu", "int8")
    assert models.metal_missing() is False


def test_an_older_engine_or_an_intel_mac_has_no_gpu(mac, monkeypatch):
    ct2(monkeypatch, None)                                               # 4.8.3: "unsupported device mps"
    assert models.resolve_device("auto") == ("cpu", "int8")
    assert models.metal_missing() is True                                # (Apple silicon: its lectures stop, see below)
    models.mps_available.cache_clear()
    ct2(monkeypatch, ["float16"])
    monkeypatch.setattr(models.platform, "machine", lambda: "x86_64")
    assert models.resolve_device("auto") == ("cpu", "int8") and models.metal_missing() is False


def test_windows_never_asks_for_metal(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    models.mps_available.cache_clear()
    monkeypatch.setattr(models, "cublas_available", lambda: False)
    ct2(monkeypatch, ["float16"])
    assert models.mps_available() is False and models.metal_missing() is False
    assert models.resolve_device("auto") == ("cpu", "int8")
    models.mps_available.cache_clear()


# ------------------------------------------------------------------ the setup
def test_the_setup_recommends_turbo_on_every_mac_and_never_mentions_small(mac, monkeypatch):
    monkeypatch.setattr(hardware, "_summary", lambda *a: [])            # (the screen's lines: not what is tested here)
    ct2(monkeypatch, ["float16"])
    a = hardware.assess(FACTS)
    assert a["recommended_model"] == "large-v3-turbo" and a["apple_gpu"] is True and a["gpu"] is False and a["mac"]
    assert all(m["ok"] for m in a["models"].values()) and not any("note" in m for m in a["models"].values())
    assert not a["warnings"]
    # 5.0.1's memories of a slow Turbo or of a GPU failure (mac-slow.json, mac-gpu.json) are no longer read at all
    assert not any(hasattr(hardware, n) for n in ("mac_too_slow", "mac_gpu_failed", "remember_mac_too_slow"))
    # Metal can't be reached: still Turbo, and a Mac warning naming Metal (no Small, no "processor transcribes")
    models.mps_available.cache_clear()
    ct2(monkeypatch, None)
    a = hardware.assess({**FACTS, "ram_gb": 6})
    assert a["recommended_model"] == "large-v3-turbo" and a["apple_gpu"] is False
    assert a["models"]["large-v3-turbo"]["ok"]
    assert any("can't reach your Mac's graphics processor (Metal)" in w for w in a["warnings"])
    assert not any("small" in w.lower() for w in a["warnings"])         # (under 8 GB too: only "close other apps")


def test_the_setup_s_graphics_line_names_the_mac_s_gpu(mac, monkeypatch):
    ct2(monkeypatch, ["float16"])
    facts = {**FACTS, "cpu": {"avx": True, "avx2": True, "name": "Apple M3", "cores": 8}, "ram_installed_gb": 16,
             "windows": {**FACTS["windows"], "version": "15.2"}}
    row = next(r for r in hardware.assess(facts)["summary"] if r["label"] == "Graphics")
    assert row == {"label": "Graphics", "value": "Your Mac's graphics processor (Apple silicon)", "ok": "yes"}
    models.mps_available.cache_clear()
    ct2(monkeypatch, None)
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
    ct2(monkeypatch, ["float16"])
    facts = {"windows": {"x64": True, "build": 99999}, "cpu": {"avx": True, "avx2": True}, "gpu": {"present": False},
             "ram_gb": 16, "disk": {"data_free_gb": 100, "data_dir": "C:\\x"}, "webview2": "1"}
    a = hardware.assess(facts)
    assert a["recommended_model"] == "small" and a["mac"] is False and a["apple_gpu"] is False
    assert not a["models"]["large-v3-turbo"]["ok"] and not any("Metal" in w for w in a["warnings"])
    assert hardware.assess(FACTS)["mac"] is True                       # (a Mac's facts: a Mac)


# ------------------------------------------------------------------ loading on the Mac's GPU (Engine.ensure_model)
@pytest.fixture
def engine(mac, monkeypatch, tmp_path):
    """Engine.ensure_model with a fake faster-whisper: ``plan[(model, device)]`` lists what each load does in turn
    (an exception to raise, or None: it loads); ``loads`` says where each load went."""
    from studia.engine import transcriber

    ct2(monkeypatch, ["float16"])
    plan: dict[tuple[str, str], list] = {}
    loads: list[tuple[str, str]] = []
    fetched: list[str] = []

    class Model:
        def __init__(self, path, device, compute_type, **kw):
            name = path.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
            loads.append((name, device))
            todo = plan.get((name, device)) or []
            fail = todo.pop(0) if todo else None
            self.model = types.SimpleNamespace(n_mels=128, unload_model=lambda: None)
            self.supported_languages = ["en", "tr"]
            self.fail_encode = fail

        def encode(self, feats):
            if self.fail_encode is not None:
                raise self.fail_encode

    def local(name):
        fetched.append(name)
        (tmp_path / name).mkdir(exist_ok=True)
        return str(tmp_path / name)

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    monkeypatch.setattr(transcriber, "local_model_path", local)
    monkeypatch.setattr(models, "_models_root", lambda: tmp_path)     # (they are IEUStudia's own downloads)
    monkeypatch.setattr(transcriber, "import_onnxruntime", lambda: None)
    monkeypatch.setattr(transcriber, "setup_cuda_dlls", lambda: None)
    monkeypatch.setattr(transcriber, "UnitDecoder", lambda wm: None)
    return types.SimpleNamespace(Engine=transcriber.Engine, plan=plan, loads=loads, fetched=fetched, tmp=tmp_path)


def test_a_gpu_that_fails_once_is_tried_again_on_the_gpu(engine):
    engine.plan[("large-v3-turbo", "mps")] = [RuntimeError("Metal: failed to create the pipeline")]
    e = engine.Engine("large-v3-turbo")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo", "mps"), ("large-v3-turbo", "mps")]
    assert e.device == "mps" and e.model_name == "large-v3-turbo" and not e.gpu_error and not e._warning


def test_maximum_accuracy_that_doesnt_fit_is_tried_as_fast_and_accurate_on_the_gpu(engine):
    engine.plan[("large-v3", "mps")] = [RuntimeError("Metal: failed to allocate buffer (out of memory)")]
    e = engine.Engine("large-v3")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3", "mps"), ("large-v3-turbo", "mps")]
    assert e.device == "mps" and e.model_name == "large-v3-turbo"
    assert e.device_info["warning"] == ("Maximum accuracy didn't fit in this Mac's memory, so Fast & accurate "
                                        "transcribed this lecture.")


def test_maximum_accuracy_that_failed_otherwise_doesnt_blame_the_memory(engine):
    engine.plan[("large-v3", "mps")] = [RuntimeError("Metal: failed to create the pipeline")]
    e = engine.Engine("large-v3")
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3", "mps"), ("large-v3-turbo", "mps")] and e.model_name == "large-v3-turbo"
    assert e.device_info["warning"] == ("Maximum accuracy couldn't be loaded on this Mac's graphics processor, so Fast "
                                        "& accurate transcribed this lecture.")


def test_a_gpu_that_fails_twice_stops_the_lecture_never_the_processor_or_small(engine):
    full = RuntimeError("Metal: out of memory")
    engine.plan[("large-v3-turbo", "mps")] = [full, full]
    e = engine.Engine("large-v3-turbo")
    with pytest.raises(models.MacGpuFailed, match="didn't have enough free memory"):
        e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo", "mps")] * 2 and not e.loaded       # (memory: no file check either)
    assert "small" not in engine.fetched and e.gpu_tried == "mps"


def test_a_gpu_error_not_about_memory_has_the_files_checked_on_the_processor_first(engine):
    odd = RuntimeError("Metal: failed to create the pipeline")
    engine.plan[("large-v3-turbo", "mps")] = [odd, odd]
    e = engine.Engine("large-v3-turbo")
    with pytest.raises(models.MacGpuFailed) as got:
        e.ensure_model(lambda *a: None)
    assert str(got.value).startswith("Your Mac's graphics processor couldn't load the speech model (Metal: failed to "
                                     "create the pipeline)")
    # the files load on the processor (only checked, then let go): the GPU's own failure; the model isn't loaded
    assert engine.loads == [("large-v3-turbo", "mps"), ("large-v3-turbo", "mps"), ("large-v3-turbo", "cpu")]
    assert not e.loaded and (engine.tmp / "large-v3-turbo").is_dir()


def test_damaged_files_found_after_a_gpu_failure_are_deleted_to_be_downloaded_again(engine, monkeypatch):
    odd = RuntimeError("Metal: failed to create the pipeline")
    engine.plan[("large-v3-turbo", "mps")] = [odd, odd]
    from faster_whisper import WhisperModel

    class Damaged(WhisperModel):
        def __init__(self, path, device, compute_type, **kw):
            super().__init__(path, device, compute_type, **kw)
            if device == "cpu":
                raise RuntimeError("Unsupported model binary version: the file is corrupted")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Damaged))
    e = engine.Engine("large-v3-turbo")
    with pytest.raises(models.ModelDamaged):
        e.ensure_model(lambda *a: None)
    assert not (engine.tmp / "large-v3-turbo").exists()


def test_without_metal_a_mac_s_lecture_stops_before_anything_downloads_unless_processor_only(engine, monkeypatch):
    models.mps_available.cache_clear()
    ct2(monkeypatch, None)
    e = engine.Engine("large-v3-turbo", device="auto")
    with pytest.raises(models.MacGpuFailed, match=r"can't reach your Mac's graphics processor \(Metal\)"):
        e.ensure_model(lambda *a: None)
    assert engine.fetched == [] and engine.loads == []
    e = engine.Engine("large-v3-turbo", device="cpu")           # "Processor only" (or the lecture card's button)
    e.ensure_model(lambda *a: None)
    assert engine.loads == [("large-v3-turbo", "cpu")] and e.device == "cpu"


# ------------------------------------------------------------------ the lecture (jobs.py)
def test_a_gpu_error_mid_lecture_counts_as_the_mac_s_gpu_stopping():
    from studia import jobs
    from studia.quality import NoSpeech

    mps, cuda = types.SimpleNamespace(device="mps"), types.SimpleNamespace(device="cuda")
    assert jobs._card_stopped(mps, RuntimeError("MPSCommandBuffer error: Internal Error"))
    assert not jobs._card_stopped(mps, jobs.ModelFailed("x")) and not jobs._card_stopped(mps, NoSpeech("x"))
    assert not jobs._card_stopped(cuda, RuntimeError("something else"))            # (CUDA keeps its own words)
    assert jobs._card_stopped(cuda, RuntimeError("CUDA failed with error unspecified launch failure"))
    assert jobs._card_stopped_text(RuntimeError("x"), "mps").startswith("Your Mac's graphics processor stopped")
    assert "ran out of memory" in jobs._card_stopped_text(RuntimeError("out of memory"), "mps")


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
    monkeypatch.setattr(models, "model_is_downloaded", lambda m: True)
    s = types.SimpleNamespace(model="large-v3-turbo", device="auto")
    assert listen.speech_choice(s) == ("large-v3-turbo", "auto", "mps", "")
    s = types.SimpleNamespace(model="large-v3-turbo", device="cpu")             # "Processor only": Small, as before
    assert listen.speech_choice(s) == ("small", "cpu", "cpu", "")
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
    assert catchup.speed("mps", "large-v3-turbo") == catchup.SPEED["mps"]["large-v3-turbo"]
    assert catchup.speed(True, "large-v3-turbo") == 22.0 and catchup.speed(False, "large-v3-turbo") == 1.0
    assert catchup.summary([], "mps")["gpu"] is True


def test_the_offline_ai_uses_the_mac_s_gpu_only_when_it_offers_int8(monkeypatch):
    from studia import local_llm

    ct2(monkeypatch, ["float16", "float32"])
    assert local_llm._llm_device("mps") == "cpu"
    ct2(monkeypatch, ["float16", "int8"])
    assert local_llm._llm_device("mps") == "mps"
    assert local_llm._llm_device("cuda") == "cuda" and local_llm._llm_device("cpu") == "cpu"


def test_the_speech_check_of_the_mac_build_runs_turbo_on_the_gpu(monkeypatch, tmp_path):
    """packaging/mac_speech_check.py (mac.yml): Fast & accurate on "mps", with its speed; the processor only when
    asked (--cpu)."""
    import importlib.util
    import wave
    from pathlib import Path

    made = []

    class Model:
        def __init__(self, name, device, compute_type, **kw):
            made.append((name, device, compute_type))

        def transcribe(self, audio, language, beam_size):
            return [types.SimpleNamespace(text=" Today we look at the voltage divider.")], None

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    path = Path(__file__).parent.parent / "packaging" / "mac_speech_check.py"
    spec = importlib.util.spec_from_file_location("mac_speech_check", path)
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    wav = tmp_path / "clip.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(np.zeros(32000, dtype=np.int16).tobytes())
    out = check.run("mps", "float16", str(wav))
    assert made == [("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "mps", "float16")]
    assert out["model"] == "large-v3-turbo" and out["audio_s"] == 2.0 and "audio_s_per_s" in out
    assert out["text"] == "Today we look at the voltage divider."
