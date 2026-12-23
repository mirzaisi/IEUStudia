import functools
import os
import sys
import threading
import time
import types

import pytest

_ended: dict[str, int] = {}
_TIMER = threading.Timer
_SLEEP = time.sleep                  # the real one (see isolated_home: no test stands in for it)
_MONOTONIC = time.monotonic          # (the watchdog's own clock: a test's stand-in for time.monotonic doesn't stop it)
_SLEEP_SWAPS = [0]                   # how many stand-ins for time.sleep were put in so far


class _TimeModule(types.ModuleType):
    """The time module, counting every stand-in for its sleep as it goes in (monkeypatch, mock.patch, an assignment):
    so a test whose stand-in is gone again by its end (a "with mock.patch" block) is caught too, not only one whose
    stand-in is still there (isolated_home)."""

    def __setattr__(self, name, value):
        if name == "sleep" and value is not _SLEEP:
            _SLEEP_SWAPS[0] += 1
        super().__setattr__(name, value)


time.__class__ = _TimeModule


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

    sleep_swaps = _SLEEP_SWAPS[0]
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
    swapped = _stood_in_for_sleep(sleep_swaps)   # (before monkeypatch undoes a stand-in it put in: that runs after this)
    _close_apis()
    _end_late_calls()
    _wait_for_answers()
    paths.set_profile_dir("")
    if windows:
        _forget_guard_key()
    if swapped:
        pytest.fail("This test stood in for time.sleep, which every thread shares: the threads earlier tests left that "
                    "wait with it (a chat's reaper, a job's worker) then spin, and on Windows they starve the test's own "
                    "thread (the 5.2.0 release build hung for half an hour in tests/test_usage_counts.py). Replace the "
                    "module's own wait instead: a constant such as usage.LOCK_WAIT_S or a function of its own such as "
                    "api._material_wait.", pytrace=False)


def _stood_in_for_sleep(swaps_before: int) -> bool:
    """A stand-in for time.sleep is still there, or one went in since swaps_before (and maybe out again)."""
    return time.sleep is not _SLEEP or _SLEEP_SWAPS[0] != swaps_before


def _close_apis() -> None:
    """Every Api a test made is closed with it, as the app closes its own when the window closes (Api._close): its
    quiet sync and reminders came due half an hour later in another test, and synced with that test's fake IEULearn
    and saved password (5.3.0 CI: test_app_restart's app, closed at 07:10, signed in twice more in test_sync's
    test_a_refusal_once_then_a_sign_in_that_works_forgets_the_refusal at 07:40)."""
    api = sys.modules.get("studia.api")
    made = getattr(api, "_made", None)
    if made is None:
        return
    for a in list(made):
        a._close()
    made.clear()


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
    _start_watchdog()


# ---------------------------------------------------------------------------------------------- a test that hangs
# The 5.2.0 release build waited half an hour on one test until GitHub stopped it, and the traceback pytest's
# faulthandler_timeout printed didn't say which test: it prints at most 100 threads, newest first, and the thousands of
# tests before had left more than that, so the test's own thread (the oldest) wasn't among them. This watchdog says
# the test's name and its own thread's stack first, then the other threads grouped by what they do. The test is then
# failed with TestTookTooLong and the run goes on, if it runs Python code; one that doesn't stop within WATCH_GRACE_S
# more (stuck in a wait Python can't break: a thread's join, an Event, a queue, a child program, time.sleep on
# Windows), or a second one that runs too long, ends the run there. STUDIA_TEST_TIMEOUT (seconds) changes the limit,
# 0 turns the watchdog off (to step through a test in a debugger). faulthandler_timeout in pyproject.toml stays above
# both: its dump needs no Python thread, for a hang that holds Python's lock so that none can run.
WATCH_LIMIT_S = 300.0               # (the slowest test: ~150 s on a PC busy with other work, far less on GitHub's)
WATCH_GRACE_S = 60.0
_watch = {"test": "", "since": 0.0, "stage": 0, "phase": False, "timeouts": 0, "fd": -1, "limit": WATCH_LIMIT_S}
_watch_lock = threading.Lock()


class TestTookTooLong(pytest.fail.Exception):
    """A test that ran past the watchdog's limit. Not an Exception (the app's own "except Exception" doesn't take
    it), but one of pytest's outcomes: stopped in a fixture's teardown, the test's other teardowns still run (its
    monkeypatch is undone). A plain BaseException skipped them, and its stand-ins stayed for every later test."""

    __test__ = False                 # (not a test class for pytest to collect)

    def __init__(self, *args):
        super().__init__(*(args or (f"The test ran for more than {_watch['limit']:.0f} s: see the threads above "
                                    "(STUDIA_TEST_TIMEOUT changes the limit)",)))


def _start_watchdog() -> None:
    try:
        limit = float(os.environ.get("STUDIA_TEST_TIMEOUT", "") or WATCH_LIMIT_S)
    except ValueError:
        limit = WATCH_LIMIT_S
    if limit <= 0:
        return
    try:
        _watch["fd"] = os.dup(2)      # the real error output (pytest captures fd 2 while a test runs)
    except OSError:
        return
    _watch["limit"] = limit
    threading.Thread(target=_watch_tests, args=(limit,), name="test-watchdog", daemon=True).start()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    with _watch_lock:
        _watch.update(test=item.nodeid, since=_MONOTONIC(), stage=0, phase=False)
    yield
    with _watch_lock:
        _watch.update(test="", stage=0, phase=False)


# The test is failed only inside its setup, call or teardown, where pytest takes the failure and reports it. Between
# them it is in pytest's own code (its report), and failing it there ended the whole run without a word (pytest takes
# a stray failure as the run's end): the watchdog then looks again 5 s later. (trylast: inside pytest's own wrappers)
def _in_phase():
    with _watch_lock:
        _watch["phase"] = True
    yield
    with _watch_lock:
        _watch["phase"] = False


@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_setup(item):
    yield from _in_phase()


@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_call(item):
    yield from _in_phase()


@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_teardown(item, nextitem):
    yield from _in_phase()


def _say(text: str) -> None:
    try:
        os.write(_watch["fd"], text.encode("utf-8", "replace"))
    except OSError:
        pass


def _threads_now() -> str:
    """The test's own thread in full, then the others grouped by their stack (the innermost frames)."""
    import traceback

    frames, main, me = sys._current_frames(), threading.main_thread().ident, threading.get_ident()
    names = {th.ident: th.name for th in threading.enumerate()}
    out = []
    if main in frames:
        out.append("The test's thread (most recent call last):\n" + "".join(traceback.format_stack(frames[main])))
    groups: dict[str, list[str]] = {}
    for ident, frame in frames.items():
        if ident not in (main, me):
            groups.setdefault("".join(traceback.format_stack(frame, limit=6)), []).append(names.get(ident, "?"))
    for stack, who in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        shown = ", ".join(sorted(set(who))[:4])
        out.append(f"{len(who)} other thread(s) ({shown}), innermost calls:\n{stack}")
    return "\n".join(out) + "\n"


def _watch_tests(limit: float) -> None:
    tick = threading.Event()                    # (never set: a 5-second wait no stand-in for time.sleep touches)
    while not tick.wait(5.0):
        _look(limit)


def _look(limit: float, watch: dict = _watch) -> None:
    """The watchdog's look at the test that runs (every 5 s)."""
    with _watch_lock:
        test, since, stage = watch["test"], watch["since"], watch["stage"]
    if not test:
        return
    ran = _MONOTONIC() - since
    if stage == 0 and ran >= limit:
        threads = _threads_now()                # (before the lock: with hundreds of threads left it takes a while)
        with _watch_lock:
            # a test that ended meanwhile (in the 5 s, or while the threads were written out) didn't run too long:
            # counted, it made a later test's one timeout the second one, which ended the run at once
            if (watch["test"], watch["since"]) != (test, since) or not watch["phase"]:
                return
            watch["timeouts"] += 1
            last = watch["timeouts"] > 1
            if not last:
                watch["stage"] = 1
                _raise_in_main_thread()
        if last:
            _say(f"\n\n======== {test} has run for {ran:.0f} s (the limit is {limit:.0f} s): a second test that ran "
                 f"too long, so the run ends here ========\n{threads}")
            _end_run()
            return
        _say(f"\n\n======== {test} has run for {ran:.0f} s (the limit is {limit:.0f} s): it fails and the run goes on, "
             "unless it waits where Python can't stop it (a thread's join, an Event, a queue, a child program, "
             f"time.sleep on Windows): then the run ends {WATCH_GRACE_S:.0f} s from now ========\n{threads}")
    elif stage == 1 and ran >= limit + WATCH_GRACE_S:
        _say(f"\n\n======== {test} still runs {ran:.0f} s on (failing it didn't stop it): the run ends here "
             f"========\n{_threads_now()}")
        _end_run()


def _raise_in_main_thread() -> None:
    import ctypes

    ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(threading.main_thread().ident),
                                               ctypes.py_object(TestTookTooLong))


def _end_run() -> None:
    for stream in (sys.__stdout__, sys.__stderr__):
        try:
            stream.flush()
        except (AttributeError, OSError, ValueError):
            pass
    os._exit(1)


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
