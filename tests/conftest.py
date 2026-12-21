import functools
import os
import sys
import threading

import pytest

_ended: dict[str, int] = {}
_TIMER = threading.Timer


def _speech_engine_loaded_first() -> None:
    """The real CTranslate2 loads once, before any test, so no test's fake of it (monkeypatch.setitem on sys.modules)
    meets a first load still going on in a thread an earlier test left (models.mps_available on a Mac). Then the
    thread's load failed at ctranslate2.models and took the fake away mid-test (the test got the real engine), and the
    test's teardown put back the half-loaded module, without .models: faster_whisper failed in a later test (a Mac
    runner, 5.0.1: "module 'ctranslate2' has no attribute 'models'"). The real one already loaded, a thread's import
    finds it, or the fake, and loads nothing."""
    try:
        import ctranslate2  # noqa: F401
    except Exception:  # noqa: BLE001 - not on this PC, or its native library doesn't load: nothing to keep whole
        pass


_speech_engine_loaded_first()


def pytest_sessionfinish(session, exitstatus):
    _ended["status"] = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """The run ends here, with the tests' result, without waiting for what thousands of tests leave behind (the
    services' daemon threads, thread pools, native libraries): now and then Python's own shutdown hung for minutes
    after every test had passed, and a CI job would then run until GitHub stops it. STUDIA_TEST_SLOW_EXIT=1 leaves
    the ending to Python, to look into such a hang: a shutdown still going a minute later prints every thread's
    stack to the error output and ends (exit code 1)."""
    if "status" not in _ended:
        return
    if os.environ.get("STUDIA_TEST_SLOW_EXIT") == "1":
        import faulthandler

        faulthandler.dump_traceback_later(60, exit=True)    # its own thread: it also fires late in the shutdown
    else:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(_ended["status"])


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, tmp_path_factory, monkeypatch):
    """Every test gets its own app folder (never the real %LOCALAPPDATA%\\IEUStudia), with the first profile active,
    and its own temp folder (so what the app leaves there, such as its instance file, goes with pytest's files).
    Windows' certificates stay out of the test run: once in, they would stay for every later test."""
    import tempfile

    from studia import i18n, launch, net, paths      # (launch before the env changes: it notes the PC's XDG folder)

    monkeypatch.setenv("STUDIA_HOME", str(tmp_path / "home"))
    if sys.platform != "win32":                  # start at login: the test's own ~/.config/autostart, never the user's
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("STUDIA_LANG", "en")          # the tests read English, also on a Turkish Windows
    i18n.set_language("en")
    if sys.platform != "win32":                  # Linux: a fixed key instead of the desktop keyring (none on CI)
        from studia import linux_secrets

        monkeypatch.setattr(linux_secrets, "_key", lambda: b"k" * 32)
        monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)     # the lock and instance files: in the test's folder
    if sys.platform == "darwin":                 # a Mac: the same, never the login Keychain (it would make an item)
        from studia import mac_secrets

        monkeypatch.setattr(mac_secrets, "_key", _fixed_key)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("temp")))
    monkeypatch.setattr(net, "use_windows_certificates", lambda: None)
    windows = sys.platform == "win32"            # (as the test starts: some tests play Windows on Linux)
    if windows:                                  # start at login: a test key, never the PC's own Run entry
        from studia import launch

        monkeypatch.setattr(launch, "RUN_KEY", GUARD_KEY + r"\Run")
        monkeypatch.setattr(launch, "APPROVED_KEY", GUARD_KEY + r"\StartupApproved\Run")
    paths.set_profile_dir("")
    # an Api's hooks go with its test: left set, a later test's graphics card check called an old Api's _system_info,
    # which made that test's app folder (5.0.2 CI: a "home" folder in test_slide_capture's own files)
    from studia import hardware, health

    monkeypatch.setattr(hardware, "on_card_change", None)
    monkeypatch.setattr(health, "on_change", lambda: None)
    yield tmp_path / "home"
    _end_late_calls()
    _wait_for_answers()
    paths.set_profile_dir("")
    if windows:
        _forget_guard_key()


def _end_late_calls(seconds: float = 10.0) -> None:
    """What a test leaves to run later ends with it, while its folder is still set: timers not yet run are cancelled
    (Api.get_bootstrap's _system_info six seconds after the start), and the setup's download thread and the
    _system_info threads are waited for. Before, they ran in a later test and made its app folder."""
    import time

    end, me = time.monotonic() + seconds, threading.current_thread()
    while True:
        late = []
        for th in threading.enumerate():
            if th is me:
                continue
            if isinstance(th, _TIMER):           # (the real class: some tests put a fake in threading.Timer)
                th.cancel()
                late.append(th)
            elif th.name == "setup-download" or th.name.endswith("(_system_info)"):
                late.append(th)
        if not late or time.monotonic() >= end:
            return
        for th in late:
            try:
                th.join(max(0.0, end - time.monotonic()))
            except RuntimeError:             # still starting (threading.enumerate lists those too): the next look
                time.sleep(0.01)


def _wait_for_answers(seconds: float = 10.0) -> None:
    """A test that asks a chat something and doesn't wait for the answer left its thread (chat.py _answer) running
    into the next one, without this test's folder: paths.py then refused it ("A test reached the real data folder").
    Its service was told to stop by its own fixture; here the thread gets to its end while the folder is still set."""
    import threading
    import time

    end = time.monotonic() + seconds
    for th in threading.enumerate():
        if th.name == "chat" and th is not threading.current_thread():
            th.join(max(0.0, end - time.monotonic()))


GUARD_KEY = r"Software\IEUStudiaTests\Guard"


@functools.lru_cache(maxsize=1)
def _fixed_key() -> bytes:
    """The tests' Keychain key on a Mac (cached like the real one, so ``_key.cache_clear()`` still works)."""
    return b"k" * 32


def _forget_guard_key() -> None:
    """What a test left in the test key goes with it (the next test starts with start at login off)."""
    import winreg

    from studia import launch

    for sub in (r"\StartupApproved\Run", r"\Run", r"\StartupApproved", ""):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, GUARD_KEY + sub, 0, winreg.KEY_ALL_ACCESS) as k:
                winreg.DeleteValue(k, launch.RUN_VALUE)
        except OSError:
            pass
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, GUARD_KEY + sub)
        except OSError:
            pass


@pytest.fixture(autouse=True)
def no_real_mac_gpu(request, monkeypatch):
    """On a real Apple silicon Mac (GitHub's Mac runner too) the speech engine finds Apple's GPU, and the tests written
    for an NVIDIA card or the processor saw "mps". They see no Mac GPU unless they ask for the real check
    (tests/test_mac_gpu.py: @pytest.mark.mac_gpu, which fakes the engine itself); and without it the engine doesn't
    refuse the processor as it would on a Mac whose GPU can't be reached (models.metal_missing), nor does a settings
    file's Small become Turbo (config.raise_mac_model: the tests written for Windows keep the model they saved), nor is
    Medium hidden (engine.models.MAC_HIDDEN, 5.1.1: those tests pick and load it as on Windows)."""
    import sys

    if sys.platform != "darwin" or request.node.get_closest_marker("mac_gpu"):
        return
    from studia import config
    from studia.engine import models

    def no_gpu() -> bool:
        return False
    no_gpu.cache_clear = lambda: None          # (as the real one: tests clear its cache between cases)
    monkeypatch.setattr(models, "mps_available", no_gpu)
    monkeypatch.setattr(models, "metal_missing", lambda: False)
    monkeypatch.setattr(config, "raise_mac_model", lambda raw: ("", "done"))
    monkeypatch.setattr(models, "MAC_HIDDEN", ())


def pytest_configure(config):
    config.addinivalue_line("markers", "mac_gpu: the test handles the Mac's own GPU check itself (no_real_mac_gpu "
                                       "stays out)")


@pytest.fixture(autouse=True)
def cards_clock_away_from_four(monkeypatch):
    """A study day starts at 04:00 (cards.DAY_STARTS), so a card learnt at 03:51 comes back at 04:01, in the next
    one: a test that grades cards and then reads today's run failed on GitHub's runner at 03:51. From 02:00 to 06:00
    the cards' clock runs 8 hours ahead; at other times it is the real one."""
    import datetime as dt
    import types

    from studia import cards

    if not 2 <= dt.datetime.now().hour < 6:
        return

    class Later(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime.now(tz) + dt.timedelta(hours=8)

    monkeypatch.setattr(cards, "dt", types.SimpleNamespace(datetime=Later, date=dt.date, time=dt.time,
                                                           timedelta=dt.timedelta))
