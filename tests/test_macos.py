"""The macOS pieces (osutil's Mac branch, macutil, the Mac branches of paths, i18n and hardware), checked on any
system: the commands a Mac runs (osascript, defaults, sysctl, vm_stat, pgrep, ps) are stood in for with what they
print there."""

from __future__ import annotations

import io
import os
import subprocess
import types
from pathlib import Path

import pytest

from studia import hardware, i18n, launch, linuxutil, mac_secrets, macutil, osutil, paths, secrets_store

REAL_KEY = mac_secrets._key                       # (on a Mac the conftest puts a fixed key in its place)


def _done(stdout: str = "", code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, stdout, "")


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(osutil, "WINDOWS", False)
    monkeypatch.setattr(osutil, "MAC", True)


# ------------------------------------------------------------------ osutil
def test_a_mac_gets_macutil_and_linuxutil_s_names_it_doesn_t_replace(mac):
    """macutil replaces only what a Mac does its own way: the single-instance lock (flock) and pywebview's window
    calls are linuxutil's, as on Linux."""
    assert osutil.impl() is macutil
    assert osutil.message_box is macutil.message_box and osutil.KeepAwake is macutil.KeepAwake
    assert osutil.Tray is macutil.Tray and osutil.Notifier is macutil.Notifier
    assert osutil.acquire_single_instance is linuxutil.acquire_single_instance
    assert osutil.bring_to_front is linuxutil.bring_to_front


def test_linux_still_gets_linuxutil(monkeypatch):
    monkeypatch.setattr(osutil, "WINDOWS", False)
    monkeypatch.setattr(osutil, "MAC", False)
    assert osutil.impl() is linuxutil and osutil.message_box is linuxutil.message_box


# ------------------------------------------------------------------ macutil
@pytest.mark.parametrize("flags, answer, want", [
    (macutil.MB_YESNO, "button returned:Yes", macutil.IDYES),
    (macutil.MB_YESNO, "button returned:No", macutil.IDNO),
    (macutil.MB_OKCANCEL, "button returned:OK", macutil.IDOK),
    (macutil.MB_OKCANCEL, "button returned:Cancel", macutil.IDCANCEL),
    (0x40, "button returned:OK", macutil.IDOK),
])
def test_a_message_box_answers_as_windows_does(monkeypatch, flags, answer, want):
    monkeypatch.setattr(macutil, "_run", lambda cmd, **kw: _done(answer))
    assert macutil.message_box("Text", flags=flags) == want


def test_a_message_box_nobody_can_answer_is_the_safe_choice(monkeypatch):
    monkeypatch.setattr(macutil, "_run", lambda cmd, **kw: None)
    assert macutil.message_box("Delete?", flags=macutil.MB_YESNO) == macutil.IDNO


def test_a_message_box_s_quotes_cannot_end_the_script(monkeypatch):
    """The text goes into AppleScript as a string: a quote or backslash in it (a file name) stays text."""
    seen = []
    monkeypatch.setattr(macutil, "_run", lambda cmd, **kw: seen.append(cmd) or _done("button returned:OK"))
    macutil.message_box('Can\'t open "a\\b.pdf"', title='Say "hi"', flags=macutil.MB_ICONERROR)
    script = seen[0][2]
    assert 'display dialog "Can\'t open \\"a\\\\b.pdf\\""' in script and 'with title "Say \\"hi\\""' in script
    assert "with icon stop" in script


def test_dark_mode_is_the_appearance_setting(monkeypatch):
    monkeypatch.setattr(macutil, "_run", lambda cmd, **kw: _done("Dark\n"))
    assert macutil.windows_dark_mode()
    monkeypatch.setattr(macutil, "_run", lambda cmd, **kw: _done("", 1))       # unset: Light
    assert not macutil.windows_dark_mode()


def test_a_process_and_its_children_are_ended(monkeypatch):
    children = {"10": "11\n12\n", "11": "13\n", "12": "", "13": ""}
    monkeypatch.setattr(macutil, "_run", lambda cmd, **kw: _done(children[cmd[-1]], 0 if children[cmd[-1]] else 1))
    killed = []
    monkeypatch.setattr(macutil.signal, "SIGKILL", 9, raising=False)              # (Windows' signal has none)
    monkeypatch.setattr(macutil.os, "kill", lambda pid, sig: killed.append(pid))
    macutil.kill_tree(10)
    assert set(killed) == {10, 11, 12, 13} and killed[-1] == 10            # the children first


@pytest.mark.parametrize("etime, seconds", [("05:06", 306.0), ("01:02:03", 3723.0), ("2-01:00:00", 176400.0),
                                            ("", 0.0)])
def test_a_process_s_age_is_read_from_ps(monkeypatch, etime, seconds):
    monkeypatch.setattr(macutil, "_run", lambda cmd, **kw: _done(f"   {etime}\n"))
    assert macutil.process_age() == seconds


def test_files_open_and_show_in_the_finder(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(linuxutil, "_detached", lambda cmd: started.append(cmd) or True)
    f = tmp_path / "notes.pdf"
    f.write_text("x")
    macutil.open_path(f)
    macutil.reveal(f)
    macutil.reveal(tmp_path)
    assert started == [["open", str(f)], ["open", "-R", str(f)], ["open", str(tmp_path)]]


def test_the_sign_in_command_runs_in_terminal_with_its_variables(monkeypatch):
    """Terminal starts the command in its own shell: the variables the caller set travel in the command line,
    quoted, and the ones already the same aren't repeated. The script goes to osascript on its standard input, never
    on its command line (``ps`` shows that to every program)."""
    started = []

    class Stdin(io.StringIO):
        def close(self):
            started.append(self.getvalue())

    monkeypatch.setattr(macutil.subprocess, "Popen",
                        lambda cmd, **kw: started.append(cmd) or types.SimpleNamespace(stdin=Stdin()))
    monkeypatch.setenv("HOME_SAME", "x")
    assert macutil.run_in_terminal(["/opt/claude", "auth login"],
                                   env={**os.environ, "CLAUDE_CONFIG_DIR": "/Users/a b/c", "HOME_SAME": "x"})
    assert started[0] == ["osascript", "-"]
    script = started[1]
    assert "do script \"CLAUDE_CONFIG_DIR='/Users/a b/c' /opt/claude 'auth login'\"" in script
    assert "HOME_SAME" not in script


def test_the_mac_stays_awake_only_while_this_process_lives(monkeypatch):
    started = []

    class Proc:
        def poll(self):
            return None

        def terminate(self):
            started.append("stopped")

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(macutil.subprocess, "Popen", lambda cmd, **kw: started.append(cmd) or Proc())
    k = macutil.KeepAwake("transcribing")
    k.on()
    k.on()
    k.off()
    assert started == [["caffeinate", "-i", "-w", str(os.getpid())], "stopped"]


def test_start_at_login_says_it_isn_t_there_yet(mac, monkeypatch):
    """No LaunchAgent before the background helper's Mac version: asking for it answers False (and logs why), it is
    never reported on, and turning it off is fine."""
    assert not launch.startup_enabled()
    assert launch.set_startup(True) is False
    macutil.set_startup(False)


def test_a_background_thread_gets_the_mac_s_background_priority(monkeypatch):
    """A Mac's setpriority takes no thread id (linuxutil's nice would miss the thread): PRIO_DARWIN_THREAD with
    PRIO_DARWIN_BG lowers the calling thread, and without them (an older Python) nothing is pretended."""
    calls = []
    monkeypatch.setattr(macutil.os, "PRIO_DARWIN_THREAD", 3, raising=False)
    monkeypatch.setattr(macutil.os, "PRIO_DARWIN_BG", 0x1000, raising=False)
    monkeypatch.setattr(macutil.os, "setpriority", lambda which, who, value: calls.append((which, who, value)),
                        raising=False)
    assert macutil.calm_thread() and calls == [(3, 0, 0x1000)]
    monkeypatch.delattr(macutil.os, "PRIO_DARWIN_THREAD")
    assert not macutil.calm_thread()


def test_edge_opens_only_when_it_is_installed(monkeypatch):
    started = []
    monkeypatch.setattr(linuxutil, "_detached", lambda cmd: started.append(cmd) or True)
    monkeypatch.setattr(macutil, "EDGE", Path("/nowhere/Microsoft Edge"))
    assert macutil.open_link("https://x.test", "edge")["ok"] is False and not started
    assert macutil.open_link("https://x.test", "shell")["ok"] is False


# ------------------------------------------------------------------ paths, language
def test_a_mac_keeps_the_data_in_application_support(monkeypatch, tmp_path):
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    monkeypatch.setattr(paths.Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))              # not a Mac's
    assert paths._local_root() == tmp_path / "Library" / "Application Support"


def test_a_mac_never_takes_an_earlier_name_s_data_folder(monkeypatch, tmp_path):
    """No version was ever called Studia or LectureScribe on a Mac: a "Studia" folder in Application Support is
    another app's, and moving it into IEUStudia's would take that app's data."""
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    monkeypatch.setattr(paths, "_local_root", lambda: tmp_path)
    (tmp_path / "Studia").mkdir()
    (tmp_path / "Studia" / "library.db").write_text("another app's")
    assert paths._legacy_data() is None


@pytest.mark.parametrize("out, lang", [('(\n    "tr-TR",\n    "en-US"\n)\n', "tr"), ('(\n    "en-GB",\n    "tr-TR"\n)', "en"),
                                       ("", "en")])
def test_a_mac_s_language_is_its_first_preferred_one(monkeypatch, out, lang):
    """Opened from the Finder an app gets no LANG: the language is System Settings' first preferred one."""
    monkeypatch.setattr(i18n.sys, "platform", "darwin")
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: _done(out))
    assert i18n.windows_language() == lang


# ------------------------------------------------------------------ hardware
VM_STAT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               20000.
Pages active:                            300000.
Pages inactive:                          200000.
Pages speculative:                         5000.
Pages purgeable:                          10000.
File-backed pages:                        50000.
"""


def _sysctl(values):
    return lambda name: values.get(name, "")


def test_apple_silicon_can_transcribe_without_avx(monkeypatch):
    """AVX is an x86 instruction set: Apple silicon runs the speech engine on NEON. Counted as missing, the setup
    blocked every M-series Mac with "this processor can't run the speech recognition"."""
    monkeypatch.setattr(hardware.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(hardware, "_sysctl", _sysctl({"machdep.cpu.brand_string": "Apple M3"}))
    cpu = hardware._mac_cpu()
    assert cpu["name"] == "Apple M3" and cpu["avx"] and cpu["avx2"]
    facts = {"windows": {"name": "macOS", "version": "15.1", "build": 0, "linux": True, "mac": True, "x64": True},
             "cpu": cpu, "ram_gb": 16.0, "ram_free_gb": 9.0, "ram_installed_gb": 0.0,
             "gpu": {"present": False, "name": "", "vram_mb": 0, "driver": "", "compute_cap": ""}, "webview2": "",
             "disk": {"data_dir": "/Users/x/Library/Application Support/IEUStudia", "data_free_gb": 100.0}}
    report = hardware.assess(facts)
    assert report["ok"], report["blockers"]
    assert report["summary"][0]["value"] == "macOS 15.1" and report["summary"][0]["ok"] == "yes"


def test_an_intel_mac_says_which_vector_instructions_it_has(monkeypatch):
    monkeypatch.setattr(hardware.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(hardware, "_sysctl", _sysctl({"machdep.cpu.brand_string": "Intel(R) Core(TM) i5",
                                                      "machdep.cpu.features": "FPU SSE4.2 AVX1.0",
                                                      "machdep.cpu.leaf7_features": "SMEP AVX2 BMI2"}))
    assert hardware._mac_cpu()["avx"] and hardware._mac_cpu()["avx2"]
    monkeypatch.setattr(hardware, "_sysctl", _sysctl({"machdep.cpu.features": "FPU SSE4.2"}))
    assert not hardware._mac_cpu()["avx"]


def test_a_mac_s_memory_is_read_from_sysctl_and_vm_stat(monkeypatch):
    monkeypatch.setattr(hardware, "_sysctl", _sysctl({"hw.memsize": str(16 * hardware.GB)}))
    monkeypatch.setattr(hardware.subprocess, "run", lambda cmd, **kw: _done(VM_STAT))
    total, free = hardware._mac_memory()
    assert total == 16.0
    assert free == pytest.approx((20000 + 200000 + 10000) * 16384 / hardware.GB)       # (file-backed: in inactive)


# ------------------------------------------------------------------ the sign-in (Keychain)
class FakeSecurity:
    """macOS's ``security`` tool with one Keychain item, as it answers: exit 44 when the item isn't there."""

    def __init__(self, stored: str | None = None, add_fails: bool = False):
        self.stored, self.add_fails, self.calls = stored, add_fails, []

    def __call__(self, cmd, input="", **kw):
        self.calls.append((cmd, input))
        if cmd[1] == "find-generic-password":
            return _done(self.stored + "\n") if self.stored is not None else _done("", 44)
        if cmd[1] == "-i" and not self.add_fails:
            self.stored = input.split(" -w ", 1)[1].strip()
        return _done("")


@pytest.fixture
def keychain(monkeypatch):
    """The real Keychain code, with ``security`` stood in for by each test."""
    monkeypatch.setattr(mac_secrets, "_key", REAL_KEY)
    monkeypatch.setattr(secrets_store, "MAC", True)
    REAL_KEY.cache_clear()
    yield mac_secrets
    REAL_KEY.cache_clear()


def test_the_sign_in_is_encrypted_with_a_key_made_in_the_keychain(keychain, monkeypatch, tmp_path):
    """The first save makes the key and stores it in the Keychain; the next start reads it back and opens the file.
    The key goes to ``security`` on its standard input, never on a command line other programs can see."""
    pytest.importorskip("cryptography")                                            # (installed except on Windows)
    fake = FakeSecurity()
    monkeypatch.setattr(keychain.subprocess, "run", fake)
    secrets_store.set_credentials("student", "pässword", folder=tmp_path)
    assert b"student" not in (tmp_path / "secrets.bin").read_bytes()
    assert all(fake.stored not in " ".join(cmd) for cmd, _ in fake.calls)
    keychain._key.cache_clear()
    assert secrets_store._load(tmp_path)["password"] == "pässword"


def test_without_a_keychain_nothing_is_stored_and_the_reason_is_an_os_error(keychain, monkeypatch, tmp_path):
    monkeypatch.setattr(keychain.subprocess, "run", FakeSecurity(add_fails=True))
    with pytest.raises(OSError):
        keychain._key()


def test_a_key_in_the_keychain_that_can_t_be_used_is_never_replaced(keychain, monkeypatch):
    """What it encrypted (the sign-in, ChatGPT's) would be lost for good: say so, and leave the item."""
    fake = FakeSecurity(stored="not a key")
    monkeypatch.setattr(keychain.subprocess, "run", fake)
    with pytest.raises(OSError, match="can't use"):
        keychain._key()
    assert not any(cmd[1] == "-i" for cmd, _ in fake.calls)


def test_a_file_the_keychain_s_key_doesn_t_open_is_not_a_passing_failure():
    """A ChatGPT sign-in this account can't open any more is set aside (sign in again), as on Linux: only a Keychain
    that isn't there right now may pass."""
    from studia import chatgpt

    assert not chatgpt._passing(OSError("the Keychain's key doesn't open this file (another user's, or the key "
                                        "was removed)"))
    assert not chatgpt._passing(OSError("not a file IEUStudia encrypted on this Mac"))


def test_the_self_test_reports_a_mac_s_blas_without_failing_on_it(tmp_path, monkeypatch):
    """NumPy's arm64 build on a Mac uses Apple's Accelerate, which threadpoolctl doesn't list: the BLAS check is for
    the graphics card path (none on a Mac), so there it is reported and the self-test still passes."""
    import importlib
    import json
    import sys

    import threadpoolctl

    from studia import app, ocr

    monkeypatch.setattr(importlib, "import_module", lambda name: types.SimpleNamespace(__version__="ok"))
    vad = tmp_path / "faster_whisper" / "assets" / "silero_vad_v6.onnx"
    vad.parent.mkdir(parents=True)
    vad.write_bytes(b"onnx")
    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(__file__=str(vad.parent.parent / "x.py")))
    monkeypatch.setattr(ocr, "self_check", lambda: {"ok": True, "status": "skipped", "why": ""})
    monkeypatch.setattr(threadpoolctl, "threadpool_info", lambda: [])
    monkeypatch.setattr(app, "_speech_check", lambda: {"cpu": ["int8"]})        # (its own test: test_mac_app.py)
    out = tmp_path / "selftest.json"
    monkeypatch.setattr(app, "MAC", True)
    assert app._selftest(str(out)) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["blas"]["libraries"] == []
    monkeypatch.setattr(app, "MAC", False)
    assert app._selftest(str(out)) == 1


@pytest.mark.mac_gpu                         # (its own platform: conftest leaves the Mac alone)
def test_a_mac_transcribes_with_turbo_like_windows(monkeypatch):
    """The owner (Dec 2026): a Mac always transcribes on its graphics processor, with Fast & accurate by default."""
    import sys

    from studia.config import Settings

    monkeypatch.setattr(sys, "platform", "darwin")
    assert Settings().model == "large-v3-turbo"
    assert Settings(model="small").model == "small"                            # (one picked in Settings stays)
    monkeypatch.setattr(sys, "platform", "win32")
    assert Settings().model == "large-v3-turbo"


@pytest.mark.mac_gpu
def test_a_mac_on_small_from_5_0_1_moves_to_turbo_once_and_says_so(monkeypatch, tmp_path):
    """5.0.1 recommended Small on a Mac: the update moves it to Fast & accurate once (the page says it until "Got it");
    Small chosen again later stays, a Mac on another model or on "Processor only" only gets the mark, and Windows and
    Linux are left alone."""
    import json
    import sys

    from studia import config

    path = tmp_path / "settings.json"
    monkeypatch.setattr(config, "settings_path", lambda: path)
    monkeypatch.setattr(sys, "platform", "darwin")
    path.write_text(json.dumps({"model": "small", "output_dir": str(tmp_path)}), encoding="utf-8")
    s = config.load_settings()
    assert (s.model, s.mac_model_raised) == ("large-v3-turbo", "new")
    assert config.replaced_model() == ""                                       # (not "a model it doesn't know")
    config.save_settings(s)
    assert config.load_settings().mac_model_raised == "new"                    # said until the page's "Got it"
    s = config.apply_patch(s, {"mac_model_raised": "done"})
    s = config.apply_patch(s, {"model": "small"})                              # chosen by hand afterwards: stays
    config.save_settings(s)
    assert (config.load_settings().model, config.load_settings().mac_model_raised) == ("small", "done")
    # a Mac on another model: nothing moves, nothing to say
    path.write_text(json.dumps({"model": "large-v3", "output_dir": str(tmp_path)}), encoding="utf-8")
    assert (config.load_settings().model, config.load_settings().mac_model_raised) == ("large-v3", "done")
    # a Mac set to "Processor only": Small stays (Turbo would take hours there), nothing to say
    path.write_text(json.dumps({"model": "small", "device": "cpu", "output_dir": str(tmp_path)}), encoding="utf-8")
    assert (config.load_settings().model, config.load_settings().mac_model_raised) == ("small", "done")
    # Windows (and Linux): Small stays Small, no mark
    monkeypatch.setattr(sys, "platform", "win32")
    path.write_text(json.dumps({"model": "small", "output_dir": str(tmp_path)}), encoding="utf-8")
    assert (config.load_settings().model, config.load_settings().mac_model_raised) == ("small", "")