"""The test run's own guards (tests/conftest.py and the release build's test step): the watchdog that names and
stops a test that runs too long, the check that no test stands in for time.sleep, and the release's second run of
the tests that failed."""
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import conftest
import pytest

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------------------------- a test that runs too long
def test_a_test_stopped_in_its_teardown_still_gets_its_other_teardowns():
    """pytest goes on with a test's other teardowns (its monkeypatch's undo) only after one of its own outcomes: the
    watchdog's TestTookTooLong was a plain BaseException, and a test it stopped in a teardown loop left its stand-ins
    (STUDIA_HOME, tempfile.tempdir, a fake os.replace) in place for every later test."""
    from _pytest.runner import SetupState

    class Item:                                        # a test, as pytest's teardown sees it
        def listchain(self):
            return [self]

        def setup(self):
            pass

        def teardown(self):
            pass

    item, state, done, spinning = Item(), SetupState(), [], threading.Event()

    def slow_teardown():                               # a fixture's teardown that loops past the limit
        spinning.set()
        end = time.monotonic() + 30
        while time.monotonic() < end:
            pass
        done.append("never stopped")

    def watchdog():
        spinning.wait(30)
        conftest._raise_in_main_thread()

    state.setup(item)
    state.addfinalizer(lambda: done.append("monkeypatch undone"), item)     # (set up before it: torn down after it)
    state.addfinalizer(slow_teardown, item)
    threading.Thread(target=watchdog, daemon=True).start()
    with pytest.raises(conftest.TestTookTooLong):
        state.teardown_exact(None)
    assert done == ["monkeypatch undone"]
    assert not isinstance(conftest.TestTookTooLong(), Exception)    # the app's own "except Exception" doesn't take it


def _watching(monkeypatch, **state):
    """A test of its own for the watchdog's look (the real watchdog goes on looking at the real one), 20 s in."""
    watch = dict(conftest._watch, test="tests/test_x.py::test_slow", since=conftest._MONOTONIC() - 20, stage=0,
                 phase=True, timeouts=0)
    watch.update(state)
    seen = {"said": [], "failed": [], "ended": []}
    monkeypatch.setattr(conftest, "_say", seen["said"].append)
    monkeypatch.setattr(conftest, "_raise_in_main_thread", lambda: seen["failed"].append(watch["test"]))
    monkeypatch.setattr(conftest, "_end_run", lambda: seen["ended"].append(watch["test"]))
    monkeypatch.setattr(conftest, "_threads_now", lambda: "the threads\n")
    return watch, seen


def _next_test(watch, name):
    watch.update(test=f"tests/test_x.py::{name}", since=conftest._MONOTONIC() - 20, stage=0, phase=True)


def test_a_test_that_ends_while_the_watchdog_looks_is_not_counted_as_one_that_ran_too_long(monkeypatch):
    """A test that ended in the up to 5 s before the look, or while the threads were written out, was counted: one
    later test that ran too long was then taken for the second, and the run ended at once, without its summary."""
    watch, seen = _watching(monkeypatch)
    monkeypatch.setattr(conftest, "_threads_now", lambda: watch.update(test="") or "the threads\n")
    conftest._look(10.0, watch)
    assert (watch["timeouts"], seen) == (0, {"said": [], "failed": [], "ended": []})
    monkeypatch.setattr(conftest, "_threads_now", lambda: "the threads\n")
    _next_test(watch, "test_hangs")
    conftest._look(10.0, watch)
    assert (seen["failed"], seen["ended"]) == (["tests/test_x.py::test_hangs"], [])     # failed, the run goes on
    assert (watch["timeouts"], watch["stage"]) == (1, 1)
    _next_test(watch, "test_hangs_too")                                    # a second one: the run ends there
    conftest._look(10.0, watch)
    assert (seen["failed"], seen["ended"]) == (["tests/test_x.py::test_hangs"], ["tests/test_x.py::test_hangs_too"])
    assert "a second test that ran too long, so the run ends here" in seen["said"][-1]


def test_a_test_between_its_steps_is_failed_at_the_next_look(monkeypatch):
    """Failed in pytest's own code between its setup, call and teardown, a test ended the whole run without a word
    (pytest takes a stray failure as the run's end): the watchdog waits for its next step."""
    with conftest._watch_lock:                       # (this test's own call is such a step)
        assert conftest._watch["phase"] and conftest._watch["test"].endswith("::" + sys._getframe().f_code.co_name)
    watch, seen = _watching(monkeypatch, phase=False)
    conftest._look(10.0, watch)
    assert (watch["timeouts"], watch["stage"], seen["failed"], seen["said"]) == (0, 0, [], [])
    watch["phase"] = True                                                  # its teardown began
    conftest._look(10.0, watch)
    assert seen["failed"] == ["tests/test_x.py::test_slow"] and watch["stage"] == 1


def test_the_watchdog_says_a_test_in_a_wait_python_cant_break_ends_the_run(monkeypatch):
    """A test blocked in a wait (an Event, a join, a queue, a child program, time.sleep on Windows) never gets the
    failure: the first message said "the run goes on", and the run ended a minute later."""
    watch, seen = _watching(monkeypatch)
    conftest._look(10.0, watch)
    said = seen["said"][0]
    assert "tests/test_x.py::test_slow has run for 20 s (the limit is 10 s): it fails and the run goes on" in said
    assert "unless it waits where Python can't stop it" in said and "the run ends 60 s from now" in said
    assert said.endswith("the threads\n")
    watch["since"] -= 60                                                   # 80 s in, still running: the run ends
    conftest._look(10.0, watch)
    assert seen["ended"] == ["tests/test_x.py::test_slow"] and "the run ends here" in seen["said"][-1]


# -------------------------------------------------------------------------------- a stand-in for time.sleep
def test_a_stand_in_for_time_sleep_gone_again_by_the_tests_end_is_caught_too():
    """Only a stand-in still there at the test's end was caught: one in a "with mock.patch" block made the threads
    earlier tests left spin as much while it lasted (the 5.2.0 release build's half-hour hang)."""
    before, real = conftest._SLEEP_SWAPS[0], time.sleep
    try:
        with mock.patch("time.sleep", lambda s: real(s)):          # (one that still waits: no thread spins meanwhile)
            pass
        assert time.sleep is real
        assert conftest._SLEEP_SWAPS[0] == before + 1 and conftest._stood_in_for_sleep(before)
        time.sleep = real                                           # putting the real one back is no stand-in
        assert conftest._SLEEP_SWAPS[0] == before + 1
    finally:
        conftest._SLEEP_SWAPS[0] = before                           # (this test's own: isolated_home doesn't fail it)
    assert not conftest._stood_in_for_sleep(before)


# ------------------------------------------------------------------------------- an Api a test leaves behind
def test_an_api_a_test_made_starts_no_sync_after_its_test(monkeypatch):
    """5.3.0 CI: test_app_restart's app, closed 30 minutes earlier, still had its quiet sync, which came due in
    test_sync and signed in to that test's fake IEULearn with its saved password (five sign-ins instead of three).
    Every Api a test made is closed with it (conftest._close_apis): its quiet sync ends and syncs nothing more."""
    import types

    from studia import api as api_mod

    monkeypatch.setattr(api_mod, "AUTO_SYNC_S", 0.0)          # a turn at every look at the clock...
    monkeypatch.setattr(api_mod, "STEP_S", 0.01)              # ...every 10 ms
    a = api_mod.Api()
    a._services = types.SimpleNamespace(sync=types.SimpleNamespace(has_credentials=lambda: True))
    synced = []
    a._run_sync = lambda quiet=False: synced.append(quiet) or a._sync_lock.release()
    loop = threading.Thread(target=a._auto_sync_loop, name="auto-sync", daemon=True)
    loop.start()
    end = time.monotonic() + 10
    while not synced and time.monotonic() < end:
        time.sleep(0.01)
    assert synced and synced[0] is True and a in api_mod._made           # it syncs, quietly, while its test runs
    conftest._close_apis()                                    # (what isolated_home does at the test's end)
    loop.join(5)
    assert not loop.is_alive() and a not in api_mod._made
    n = len(synced)
    time.sleep(0.1)
    assert len(synced) == n


# ------------------------------------------------------------------------ the release's second run of the tests
def _release_test_step() -> str:
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    step = wf.split("      - name: Tests\n", 1)[1].split("\n      - name:", 1)[0]
    return "\n".join(line[10:] for line in step.split("        run: |\n", 1)[1].splitlines())


@pytest.mark.skipif(sys.platform != "win32", reason="the release is built on Windows")
@pytest.mark.parametrize("first, noted, second, code, runs", [
    (1, True, 0, 0, 2),          # tests failed and were noted: they run once more and pass
    (1, True, 1, 1, 2),          # ... or fail again
    (1, False, 0, 1, 1),         # the watchdog ended the run (exit 1, nothing noted): nothing runs again
    (3, True, 0, 1, 1),          # pytest's own error after a noted failure: not just that one again (the rest never ran)
])
def test_the_release_runs_the_failed_tests_again_only_after_a_run_that_got_to_its_end(tmp_path, first, noted,
                                                                                       second, code, runs):
    """A run that stopped on the way (the watchdog, a crash, pytest's own error) fails the step at once: a second run
    of the failures it had noted could pass, and the release was then built on a run that never got to its end."""
    if noted:
        (tmp_path / ".pytest_cache" / "v" / "cache").mkdir(parents=True)
        (tmp_path / ".pytest_cache" / "v" / "cache" / "lastfailed").write_text("{}", encoding="utf-8")
    script = tmp_path / "step.ps1"                                  # the step as GitHub runs it (shell: pwsh)
    script.write_text("$ErrorActionPreference = 'stop'\n"
                      "function uv { Write-Host \"uv $args\"; $global:LASTEXITCODE = $(if ($args -contains '--lf') "
                      f"{{ {second} }} else {{ {first} }}) }}\n"
                      + _release_test_step()
                      + "\nif ((Test-Path -LiteralPath variable:\\LASTEXITCODE)) { exit $LASTEXITCODE }\n",
                      encoding="utf-8")
    shell = shutil.which("pwsh") or shutil.which("powershell")
    done = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                          cwd=tmp_path, capture_output=True, text=True, timeout=120)
    calls = [line for line in done.stdout.splitlines() if line.startswith("uv ")]
    assert (done.returncode, len(calls)) == (code, runs), done.stdout + done.stderr
    assert calls[0] == "uv run pytest -q --durations=25"
    if runs == 2:
        assert calls[1] == "uv run pytest -q --lf --lfnf=none"
    elif code:
        assert "::error::The tests stopped before their end" in done.stdout
