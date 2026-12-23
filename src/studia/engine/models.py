"""Whisper model presets, local model storage/download, GPU detection and device selection."""

from __future__ import annotations

import ctypes
import functools
import glob
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Optional

from ..cancel import check
from .. import httpdl
from ..i18n import N_, t
from ..net import plain_session

log = logging.getLogger("studia")

# Sizes are the download size of the CTranslate2 conversion (float16 weights). Labels and descriptions in English:
# t() to show them.
MODEL_PRESETS: dict[str, dict[str, Any]] = {
    "large-v3-turbo": {
        "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "label": N_("Fast & accurate"),
        "description": N_("Nearly the best quality, and fast with an NVIDIA graphics card."),
        "size_mb": 1620,
    },
    "large-v3": {
        "repo": "Systran/faster-whisper-large-v3",
        "label": N_("Maximum accuracy"),
        "description": N_("Best for hard audio and long Turkish passages; the slowest."),
        "size_mb": 3090,
    },
    "medium": {
        "repo": "Systran/faster-whisper-medium",
        "label": N_("Medium"),
        "description": N_("Very slow without an NVIDIA card; with one, pick Fast & accurate."),
        "size_mb": 1530,
    },
    "small": {
        "repo": "Systran/faster-whisper-small",
        "label": N_("Small"),
        "description": N_("For PCs without an NVIDIA card: fast enough, a bit less accurate."),
        "size_mb": 484,
    },
}
MODEL_FILE_PATTERNS = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]

# Speech models a Mac never offers, downloads or keeps in its settings (5.1.1). Medium on a Mac's graphics processor
# (MLX) was both less accurate and slower than Fast & accurate in a Mac benchmark (GitHub, Dec 2026: 12.0% of the words
# wrong against 7.8%). Windows and Linux keep it. A Mac whose settings name it is moved once: config.move_mac_hidden.
MAC_HIDDEN: tuple[str, ...] = ("medium",)


def hidden_models() -> tuple[str, ...]:
    """The speech models this PC doesn't offer (MAC_HIDDEN on a Mac; none elsewhere)."""
    return MAC_HIDDEN if sys.platform == "darwin" else ()


def offered(model: str) -> bool:
    """The speech model is one this PC offers: in MODEL_PRESETS and not hidden here (hidden_models)."""
    return model in MODEL_PRESETS and model not in hidden_models()


def offered_presets() -> dict[str, dict[str, Any]]:
    """MODEL_PRESETS as this PC offers them (a Mac: without Medium), in their order."""
    hidden = hidden_models()
    return {k: v for k, v in MODEL_PRESETS.items() if k not in hidden}


def not_offered_text(model: str) -> str:
    """Why a speech model can't be used here: a Mac's hidden one in plain words, else an unknown one."""
    if model in hidden_models():
        return t("{model} isn't offered on a Mac: {fast} is quicker and more accurate there.",
                 model=t(MODEL_PRESETS[model]["label"]), fast=t(MODEL_PRESETS["large-v3-turbo"]["label"]))
    return t("Unknown model '{model}'.", model=model)

# A Mac with Apple silicon runs the speech model on its graphics processor with Apple's MLX (engine/mlx_decoder.py; the
# owner, 19 Dec 2026): mlx-community's conversions of the same Whisper weights, and the CTranslate2 model's
# tokenizer.json (the same token ids), each at a pinned revision and checked against its SHA-256 here. Each entry:
# (repo, revision, file, bytes, SHA-256). They go in models/<model>-mlx; the CTranslate2 files (the processor's) are
# downloaded only when a lecture runs there ("Processor only", or the processor once after the GPU failed).
MLX_FILES: dict[str, list[tuple[str, str, str, int, str]]] = {
    "large-v3-turbo": [
        ("mlx-community/whisper-large-v3-turbo", "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb", "config.json", 268,
         "b34fc29e4e11e0a25e812775dd67f4dd16fc2c8eb43d28ae25ff7d660ecb6379"),
        ("mlx-community/whisper-large-v3-turbo", "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb", "weights.safetensors",
         1613977612, "951ed3fc1203e6a62467abb2144a96ce7eafca8fa77e3704fdb8635ff3e7f8a6"),
        ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", "tokenizer.json",
         2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
    ],
    "large-v3": [
        ("mlx-community/whisper-large-v3-mlx", "49e6aa286ad60c14352c404340ded53710378a11", "config.json", 269,
         "34982ce6ae286095000f82ae9583b3431639e8b092bf60c961f203745e6500e3"),
        ("mlx-community/whisper-large-v3-mlx", "49e6aa286ad60c14352c404340ded53710378a11", "weights.npz", 3083520416,
         "05ff791ce3630fae47e7c51004e9666204d786246ec07cac6110af768099b40d"),
        ("Systran/faster-whisper-large-v3", "edaa852ec7e145841d8ffdb056a99866b5f0a478", "tokenizer.json", 2480617,
         "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca"),
    ],
    "medium": [
        ("mlx-community/whisper-medium-mlx", "7fc08c4eac4c316526498f147dfdee6f6303f975", "config.json", 268,
         "3ff0b3f17a5a3a614327ffd835a3c8f6c78f39cbd39e84dbff4b0ae267c4d2e4"),
        ("mlx-community/whisper-medium-mlx", "7fc08c4eac4c316526498f147dfdee6f6303f975", "weights.npz", 1524924912,
         "10b597c2bcb1bcc38b2d3d24cd4f0885f461a7cd70e8444d6ad5a763ece549ea"),
        ("Systran/faster-whisper-medium", "08e178d48790749d25932bbc082711ddcfdfbc4f", "tokenizer.json", 2203239,
         "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    ],
    "small": [
        ("mlx-community/whisper-small-mlx", "45f3915923c7a79a5a5b5a7d909d39aeb0e5630e", "config.json", 266,
         "e8f58e638208af66d5d5d67801259dc7a12d199e971967a9f9d33a8e3635668e"),
        ("mlx-community/whisper-small-mlx", "45f3915923c7a79a5a5b5a7d909d39aeb0e5630e", "weights.npz", 481307592,
         "55b6674c9b339702d486e2b1573839a66f8ec8f821ed2886993ef717a86b09f5"),
        ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", "tokenizer.json", 2203239,
         "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
    ],
}


def _settings_device() -> str:
    """Settings' device ("auto" | "cuda" | "cpu"), read from the file as it is (no settings load: nothing else runs)."""
    try:
        from ..paths import settings_path

        raw = json.loads(settings_path().read_text(encoding="utf-8-sig"))
        return str(raw.get("device") or "auto").lower() if isinstance(raw, dict) else "auto"
    except Exception:  # noqa: BLE001 - no file yet, or unreadable: as the settings then are
        return "auto"


def mlx_model(on_cpu: Optional[bool] = None) -> bool:
    """The speech model's files on this PC are MLX's: a Mac whose graphics processor runs it (mps_available), for a
    lecture that isn't on the processor. ``on_cpu``: it runs on the processor (True) or not (False); None: as Settings'
    device says ("Processor only"). Windows and Linux: never."""
    if not mps_available():
        return False
    if on_cpu is None:
        on_cpu = _settings_device() == "cpu"
    return not on_cpu


def model_size_mb(model: str, on_cpu: Optional[bool] = None) -> int:
    """The download's size in MB: of the MLX files on a Mac's GPU (mlx_model), else of the CTranslate2 model."""
    if mlx_model(on_cpu) and model in MLX_FILES:
        return round(sum(f[3] for f in MLX_FILES[model]) / 1e6)
    return int(MODEL_PRESETS[model]["size_mb"])


def _mlx_dir(model: str) -> Path:
    if model not in MLX_FILES:
        raise ValueError(t("Unknown model '{model}'.", model=model))
    return _models_root() / f"{model}-mlx"


def _mlx_complete(model: str) -> bool:
    d = _mlx_dir(model)
    try:
        return (d / ".complete").is_file() and all((d / f[2]).stat().st_size == f[3] for f in MLX_FILES[model])
    except OSError:
        return False


def _models_root() -> Path:
    try:
        from ..paths import app_dir

        base = app_dir()
    except ImportError:  # paths module unavailable (e.g. isolated engine use)
        base = Path(os.environ.get("STUDIA_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "IEUStudia")
    p = Path(base) / "models"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _repo(model: str) -> str:
    if model not in MODEL_PRESETS:
        raise ValueError(t("Unknown model '{model}'.", model=model))
    return MODEL_PRESETS[model]["repo"]


def _complete(d: Path) -> bool:
    return (d / "model.bin").is_file() and (d / "config.json").is_file() and (d / "tokenizer.json").is_file()


def _hf_cache_path(model: str) -> Optional[Path]:
    """Path of the model in the Hugging Face cache if it is fully downloaded there."""
    try:
        from huggingface_hub import snapshot_download

        p = Path(snapshot_download(_repo(model), allow_patterns=MODEL_FILE_PATTERNS, local_files_only=True))
        return p if _complete(p) else None
    except Exception:  # noqa: BLE001 - not cached / hub unavailable
        return None


def local_model_path(model: str, on_cpu: Optional[bool] = None) -> Optional[Path]:
    """Where the model is on disk (our own folder first, then the shared HF cache), or None. On a Mac's GPU
    (mlx_model) its MLX files, only in IEUStudia's own folder."""
    if mlx_model(on_cpu):
        return _mlx_dir(model) if _mlx_complete(model) else None
    own = _models_root() / model
    if _complete(own) and (own / ".complete").exists():
        return own
    return _hf_cache_path(model)


def _hf_cache_dir(model: str) -> Path:
    """The model's folder in the shared Hugging Face cache (there or not)."""
    env = os.environ
    root = Path(env.get("HF_HUB_CACHE") or (Path(env["HF_HOME"]) / "hub" if env.get("HF_HOME") else
                                             Path.home() / ".cache" / "huggingface" / "hub"))
    return root / f"models--{_repo(model).replace('/', '--')}"


def _hf_cache_has(model: str) -> bool:
    """The model is complete in the Hugging Face cache — a plain folder check (importing huggingface_hub to ask
    takes ~1 s, too slow for the settings page)."""
    snaps = _hf_cache_dir(model) / "snapshots"
    try:
        return any(_complete(d) for d in snaps.iterdir() if d.is_dir())
    except OSError:
        return False


def model_is_downloaded(model: str, on_cpu: Optional[bool] = None) -> bool:
    if mlx_model(on_cpu):
        return model in MLX_FILES and _mlx_complete(model)
    own = _models_root() / model
    return (_complete(own) and (own / ".complete").exists()) or _hf_cache_has(model)


def own_copy(model: str) -> bool:
    """IEUStudia has a copy of the model of its own, complete in its own folder, not only in the shared Hugging Face
    cache (Settings → Storage offers to remove only an own copy). On a Mac either copy counts: the MLX one its GPU uses,
    or the processor's (CTranslate2) one, e.g. Small from before 5.0.2 or Turbo downloaded for a lecture on the processor;
    removing it removes both (delete_model)."""
    own = _models_root() / model
    if _complete(own) and (own / ".complete").exists():
        return True
    return model in MLX_FILES and _mlx_complete(model)


def own_size_mb(model: str) -> int:
    """The MB IEUStudia's own copies of the model take on disk (on a Mac the MLX and the processor's copy together;
    what is there of a download not finished too): what removing it frees."""
    total = 0
    for d in (_models_root() / model, _models_root() / f"{model}-mlx"):
        try:
            total += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        except OSError:
            pass
    return round(total / 1e6)


_download_locks: dict[str, threading.Lock] = {}       # one download of a model at a time (see download_model)
_download_locks_guard = threading.Lock()


def _download_lock(key: str, cancel: Optional[threading.Event]) -> threading.Lock:
    with _download_locks_guard:
        lock = _download_locks.setdefault(key, threading.Lock())
    while not lock.acquire(timeout=0.25):
        check(cancel)
    return lock


def _damaged_text() -> str:
    return t("The speech model's download was damaged. Transcribe the lecture again: it downloads afresh.")


def download_model(model: str, progress: Callable[[int, int], None],
                   cancel: Optional[threading.Event] = None, on_cpu: Optional[bool] = None) -> Path:
    """Download the model files into %LOCALAPPDATA%\\IEUStudia\\models\\<model> (resumable). A lecture's own download
    and the setup's ("Download now") would write the same part files: the second one waits for the first (and can
    still be cancelled meanwhile), then finds the model there. On a Mac's GPU (mlx_model) the MLX files instead. A
    model this PC doesn't offer (a Mac's Medium: hidden_models) is never downloaded: ValueError says why."""
    if model in hidden_models():
        raise ValueError(not_offered_text(model))
    if mlx_model(on_cpu):
        return _download_mlx(model, progress, cancel)
    repo = _repo(model)
    lock = _download_lock(model, cancel)
    try:
        target = _models_root() / model
        if _complete(target) and (target / ".complete").exists():      # already there (another download just got it)
            size = sum(f.stat().st_size for f in target.iterdir() if f.is_file())
            progress(size, size)
            return target
        target.mkdir(parents=True, exist_ok=True)
        session = plain_session()
        session.headers["User-Agent"] = "IEUStudia (+https://github.com/mirzaisi/IEUStudia)"
        info = session.get(f"https://huggingface.co/api/models/{repo}", params={"blobs": "true"}, timeout=30)
        from ..components import fetch_checked, hf_files, hf_sha256

        files = hf_files(info, repo, MODEL_FILE_PATTERNS)        # (its API changing is said as that: health)
        if not any(name == "model.bin" for name, _ in files):
            raise RuntimeError(t("Model files for {model} were not found on Hugging Face.", model=model))
        hashes = hf_sha256(info)          # model.bin's: checked before the model counts as downloaded
        grand_total = sum(size for _, size in files) or MODEL_PRESETS[model]["size_mb"] * 1024 * 1024
        done_before = 0
        for name, size in sorted(files, key=lambda f: f[1]):
            check(cancel)
            dest = target / name
            base = done_before

            def cb(done: int, total: int, base: int = base) -> None:
                progress(base + done, grand_total)

            fetch_checked(f"https://huggingface.co/{repo}/resolve/main/{name}", dest, hashes.get(name, ""),
                          _damaged_text(), session=session, progress=cb, cancel=cancel)
            done_before += size or dest.stat().st_size
        (target / ".complete").write_text(json.dumps({"repo": repo}), encoding="utf-8")
        progress(grand_total, grand_total)
        return target
    finally:
        lock.release()


def _download_mlx(model: str, progress: Callable[[int, int], None], cancel: Optional[threading.Event]) -> Path:
    """The model's MLX files (MLX_FILES) into models/<model>-mlx, each checked against its SHA-256 (resumable)."""
    target = _mlx_dir(model)
    files = MLX_FILES[model]
    total = sum(f[3] for f in files)
    lock = _download_lock(f"{model}-mlx", cancel)
    try:
        if _mlx_complete(model):
            progress(total, total)
            return target
        target.mkdir(parents=True, exist_ok=True)
        session = plain_session()
        session.headers["User-Agent"] = "IEUStudia (+https://github.com/mirzaisi/IEUStudia)"
        from ..components import fetch_checked

        done_before = 0
        for repo, revision, name, size, sha in sorted(files, key=lambda f: f[3]):
            check(cancel)

            def cb(done: int, _total: int, base: int = done_before) -> None:
                progress(base + done, total)

            fetch_checked(f"https://huggingface.co/{repo}/resolve/{revision}/{name}", target / name, sha,
                          _damaged_text(), session=session, progress=cb, cancel=cancel)
            done_before += size
        (target / ".complete").write_text(json.dumps({"repo": files[0][0], "revision": files[0][1]}), encoding="utf-8")
        progress(total, total)
        return target
    finally:
        lock.release()


def check_mlx_files(model: str, path: Path) -> None:
    """After the Mac's GPU failed to load the model twice (not for lack of memory): IEUStudia's own MLX files that
    don't match their SHA-256 are deleted and ModelDamaged is raised (the next lecture downloads them afresh);
    otherwise nothing happens."""
    from ..components import _sha256

    if model not in MLX_FILES or Path(path) != _mlx_dir(model):
        return
    for _repo_, _rev, name, size, sha in MLX_FILES[model]:
        f = Path(path) / name
        try:
            ok = f.stat().st_size == size and _sha256(f) == sha
        except OSError:
            ok = False
        if not ok:
            log.warning("The speech model %s's file %s doesn't match: its files are deleted, to be downloaded afresh",
                        model, name)
            (Path(path) / ".complete").unlink(missing_ok=True)
            shutil.rmtree(path, ignore_errors=True)
            raise ModelDamaged(t("The speech model's files on this PC were damaged, so IEUStudia deleted them. "
                                 "Transcribe the lecture again: the model downloads afresh."))


class ModelDamaged(RuntimeError):
    """The speech model IEUStudia downloaded didn't load (its files on this PC are damaged): they were deleted, so the
    next lecture downloads it afresh. The message says so."""


class MacGpuFailed(RuntimeError):
    """A Mac's graphics processor (Metal) couldn't run the speech model: it failed to load it, also when tried again,
    or Metal can't be reached at all. Nothing falls back on its own (the owner, Dec 2026: on a Mac always the GPU):
    the lecture stops with this message, and its card offers to transcribe it once on the processor (jobs.py)."""


class CardFull(RuntimeError):
    """The speech model didn't load on an NVIDIA card for its memory, and the caller asked for no processor instead
    (Engine.ensure_model's ``card_only``: jobs.py waits for a card that has run this model). The words are CTranslate2's
    own."""


def drop_damaged(model: str, path: Path, exc: BaseException) -> None:
    """The model at ``path`` didn't load on the processor: when it is IEUStudia's own download (not the shared Hugging
    Face cache, which other programs may use) and the error isn't about memory or a file another program holds, its
    files are deleted and ModelDamaged is raised. Otherwise nothing happens (the caller raises ``exc``)."""
    text = str(exc).lower()
    if (Path(path) != _models_root() / model or isinstance(exc, (MemoryError, OSError))
            or any(w in text for w in ("bad_alloc", "out of memory", "unable to open", "permission", "access is denied"))):
        return
    log.warning("The speech model %s didn't load (%s): its files are deleted, to be downloaded afresh", model, exc)
    (Path(path) / ".complete").unlink(missing_ok=True)       # first: never "downloaded" with a file missing
    shutil.rmtree(path, ignore_errors=True)
    raise ModelDamaged(t("The speech model's files on this PC were damaged, so IEUStudia deleted them. Transcribe the "
                         "lecture again: the model downloads afresh.")) from exc


def delete_model(model: str) -> None:
    """Remove IEUStudia's own copies (on a Mac its MLX files too). A copy only in the shared Hugging Face cache (another
    program downloaded it, and may use it) is left there, and the error says so (Settings → Storage shows it)."""
    own = _models_root() / model
    mlx = _models_root() / f"{model}-mlx" if model in MLX_FILES else None
    gone = False
    for d in (own, mlx):
        if d is not None and d.exists():
            (d / ".complete").unlink(missing_ok=True)       # (first: never "downloaded" with a file missing)
            shutil.rmtree(d, ignore_errors=True)
            gone = True
    if not gone and _hf_cache_has(model):
        raise RuntimeError(t("IEUStudia didn't download this speech model: it uses the copy in the shared Hugging Face "
                             "cache, which other programs may need too, so it leaves it there. If nothing else uses "
                             "it, you can delete {folder} yourself.", folder=str(_hf_cache_dir(model))))


# ----------------------------------------------------------------------------- GPU / device

@functools.lru_cache(maxsize=1)
def setup_cuda_dlls() -> list[str]:
    """Make cuBLAS/cuDNN DLLs findable on Windows (CUDA toolkit or pip `nvidia-*` wheels); on Linux, load the
    shared libraries before CTranslate2 asks for them by name."""
    if sys.platform != "win32":
        return _preload_linux_cuda()
    dirs: list[str] = []
    try:  # downloaded on first start into <app data>/cuda (see components.py)
        from ..components import cuda_dir

        if (cuda_dir() / "cublas64_12.dll").is_file():
            dirs.append(str(cuda_dir()))
    except Exception:  # noqa: BLE001
        pass
    try:  # pip wheels: site-packages/nvidia/<lib>/bin
        import nvidia  # type: ignore

        for base in nvidia.__path__:
            dirs += [d for d in glob.glob(os.path.join(base, "*", "bin")) if os.path.isdir(d)]
    except ImportError:
        pass
    for key, val in os.environ.items():
        if key.upper().startswith("CUDA_PATH") and val:
            for sub in ("bin", os.path.join("bin", "x64")):
                d = os.path.join(val, sub)
                if os.path.isdir(d) and d not in dirs:
                    dirs.append(d)
    added = []
    for d in dirs:
        try:
            os.add_dll_directory(d)
            added.append(d)
        except OSError:
            pass
    if added:
        os.environ["PATH"] = os.pathsep.join(added + [os.environ.get("PATH", "")])
    return added


def _preload_linux_cuda() -> list[str]:
    """Load cuBLAS and cuDNN (ours or the pip wheels', see components.cuda_sources) globally: CTranslate2 opens
    them by soname, which then finds the copies already loaded, without LD_LIBRARY_PATH."""
    import ctypes

    try:
        from ..components import cuda_sources

        dirs = cuda_sources()
    except Exception:  # noqa: BLE001
        return []
    order = ("libcublasLt.so", "libcublas.so", "libcudnn.so", "libcudnn_")    # dependencies first
    libs = sorted((f for d in dirs for f in Path(d).glob("lib*.so.*")),
                  key=lambda f: next((i for i, p in enumerate(order) if f.name.startswith(p)), len(order)))
    for f in libs:
        try:
            ctypes.CDLL(str(f), mode=ctypes.RTLD_GLOBAL)
        except OSError:
            log.debug("could not load %s", f, exc_info=True)
    return dirs


@functools.lru_cache(maxsize=1)
def _start_cuda_driver() -> bool:
    """Start NVIDIA's driver through ctypes, which lets go of Python's lock (the GIL) meanwhile. CTranslate2's first
    call starts it too but keeps the lock: in a full sync that took ~1 s (Windows' loader busy with other libraries),
    and the window waited all along. Started here, CTranslate2 finds it running. True if it started."""
    try:
        lib = ctypes.WinDLL("nvcuda.dll") if sys.platform == "win32" else ctypes.CDLL("libcuda.so.1")
        return lib.cuInit(0) == 0
    except (OSError, AttributeError):            # no NVIDIA driver: CTranslate2 then says so as before
        return False


@functools.lru_cache(maxsize=2)             # both forms (quick for the display and the offline AI)
def detect_gpu(quick: bool = False) -> dict[str, Any]:
    """{"available": bool, "name": str, "vram_mb": int} for the first NVIDIA GPU usable by CTranslate2.
    ``quick``: only ask nvidia-smi (for the display; loading CTranslate2 takes ~1 s and is checked when
    transcribing anyway)."""
    result: dict[str, Any] = {"available": False, "name": "", "vram_mb": 0}
    if not quick:
        setup_cuda_dlls()
        _start_cuda_driver()
        try:
            import ctranslate2

            if ctranslate2.get_cuda_device_count() < 1:
                return result
            result["available"] = True
        except Exception:  # noqa: BLE001
            return result
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=8,
            # a normal program's priority: started below normal while the app transcribes, nvidia-smi didn't answer
            # (winutil._NORMAL)
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "NORMAL_PRIORITY_CLASS", 0),
        )
        first = (out.stdout or "").strip().splitlines()[0]
        name, mem = [x.strip() for x in first.split(",")[:2]]
        result.update(available=True, name=name, vram_mb=int(float(mem)))
    except Exception:  # noqa: BLE001
        if result["available"]:
            result["name"] = "NVIDIA GPU"
    return result


def reset_gpu_cache() -> None:
    """Forget what was found (after the GPU libraries were downloaded)."""
    setup_cuda_dlls.cache_clear()
    detect_gpu.cache_clear()


def cublas_available() -> bool:
    try:
        from ..components import cuda_ready

        return cuda_ready()
    except Exception:  # noqa: BLE001
        return True


def resolve_device(preference: str) -> tuple[str, str]:
    """(device, compute_type) for a user preference of "auto" | "cuda" | "cpu". The GPU is used only when its
    libraries (cuBLAS) are on this PC: without them CTranslate2 loads the model and then fails mid-way."""
    pref = (preference or "auto").lower()
    # an Apple silicon Mac: its GPU, through Apple's MLX ("mps" is the app's name for a Mac's GPU; engine/mlx_decoder.py,
    # float16). On the processor a lecture took hours (an M3: 3 h 22 min for 65 minutes with Turbo), so the speech model
    # never falls back to it on its own (transcriber.Engine.ensure_model). Without MLX a Mac goes on below (no NVIDIA
    # card there): the speech model refuses that unless "Processor only" is chosen (metal_missing); the offline AI and
    # the rest use the processor.
    if pref != "cpu" and sys.platform == "darwin" and mps_available():
        return "mps", "float16"
    if pref != "cpu" and cublas_available() and detect_gpu()["available"] and (pref == "cuda" or not _card_unusable()):
        return "cuda", cuda_compute_type()
    return "cpu", "int8"


# where a model runs on a graphics processor. An NVIDIA card that fails falls back to the processor; a Mac's GPU never
# does on its own (transcriber.Engine.ensure_model)
GPU_DEVICES = ("cuda", "mps")


def metal_missing() -> bool:
    """A Mac whose GPU the speech model can't reach (MLX doesn't load or finds no Metal: a damaged install, or an Intel
    Mac): its lectures stop and say so instead of taking hours on the processor, unless "Processor only" is chosen."""
    return sys.platform == "darwin" and not mps_available()


def intel_mac() -> bool:
    return sys.platform == "darwin" and platform.machine() != "arm64"


@functools.lru_cache(maxsize=1)
def mps_available() -> bool:
    """A Mac's GPU can run the speech model: Apple silicon, and MLX loads and reaches Metal (mlx_decoder.available).
    CTranslate2's own Metal ("mps") is not used for speech: on GitHub's Mac runner it crashed ("IndexError: vector")
    or wrote broken text (Dec 2026)."""
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return False
    from .mlx_decoder import available

    return available()


def _card_unusable() -> bool:
    """The card is too old for CTranslate2, or failed to run the model with this driver (hardware.card_unusable)."""
    try:
        from ..hardware import card_unusable

        return card_unusable()
    except Exception:  # noqa: BLE001 - never stops a model from loading
        return False


@functools.lru_cache(maxsize=4)
def cuda_compute_type(prefer: tuple[str, ...] = ("float16", "int8_float16", "int8_float32", "int8")) -> str:
    """The first of ``prefer`` this graphics card computes well: float16 needs a GeForce 20 series or newer;
    older cards (GTX 10 series) get an int8 type instead of failing and falling back to the processor."""
    try:
        import ctranslate2

        supported = set(ctranslate2.get_supported_compute_types("cuda"))
    except Exception:  # noqa: BLE001
        return prefer[0]
    return next((ct for ct in prefer if ct in supported), "float32")
