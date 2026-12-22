"""Keeping the PC awake through a long batch (Windows): the power request is made afresh every 5 minutes and after
the PC wakes up (Windows ends one after a sleep the user started; a look that comes late by the wall clock is one too,
for a Modern Standby), one thread does it for every request that is on and ends with the last; a batch of lectures
says when the PC runs on its battery (read on a thread of its own while lectures are queued). A Mac or Linux PC does
none of this (caffeinate and systemd-inhibit hold as they are) and reads no battery. The clocks, the requests and the
battery are stand-ins here: nothing sleeps and nothing waits for real minutes."""

from __future__ import annotations

import sys
import threading
import time
import types

import pytest

from studia import aiwait, linuxutil, macutil, osutil
from studia import jobs as jobs_mod
from test_jobs import FakeEngine, env, finals, wait_for  # noqa: F401 - env is a fixture (fake Panopto, engine, library)

windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' power requests")


def _keepers() -> list[threading.Thread]:
    return [th for th in threading.enumerate() if th.name == "keep-awake" and th.is_alive()]


class Power:
    """Windows as the requests see it: the clocks (seconds awake, seconds asleep) and the requests made and ended."""

    def __init__(self) -> None:
        self.awake, self.asleep = 1000.0, 50.0
        self.standby = 0.0                  # time in a standby Windows counts as awake (the wall clock moves on)
        self.made: list[int] = []
        self.dropped: list[int] = []
        self.log: list[str] = []
        self.refuse = False

    def request(self, reason: str):
        if self.refuse:
            return None
        n = len(self.made) + 1
        self.made.append(n)
        self.log.append(f"set {n}")
        return n

    def drop(self, handle) -> None:
        if handle is not None:
            self.dropped.append(handle)
            self.log.append(f"end {handle}")


@pytest.fixture
def win(monkeypatch):
    from studia import winutil

    p = Power()
    monkeypatch.setattr(winutil, "_request", p.request)
    monkeypatch.setattr(winutil, "_drop", p.drop)
    monkeypatch.setattr(winutil, "_clocks", lambda: (p.awake, p.asleep))
    monkeypatch.setattr(winutil, "_wall", lambda: p.awake + p.asleep + p.standby)
    monkeypatch.setattr(winutil, "_keeper", winutil._Keeper())      # (its own: none left on by an earlier test)
    monkeypatch.setattr(winutil, "AWAKE_LOOK_S", 3600.0)             # the thread waits; the test looks itself
    p.mod = winutil
    return p


# ------------------------------------------------------------------ Windows: made afresh on time and after a sleep
@windows
def test_the_request_is_made_afresh_every_5_minutes_awake_and_ends_with_the_job(win):
    k = win.mod.KeepAwake("IEUStudia is transcribing lectures")
    k.on()
    k.on()                                                              # once
    assert win.made == [1] and len(_keepers()) == 1
    win.awake += 299
    assert win.mod._keeper.look() == 0 and win.made == [1]             # not due yet
    win.awake += 1
    assert win.mod._keeper.look() == 1
    assert win.log == ["set 1", "set 2", "end 1"]                       # the new one is set before the old one ends
    win.awake += 120
    assert win.mod._keeper.look() == 0                                  # 5 minutes from the new one
    k.off()
    assert win.dropped == [1, 2] and not _keepers()                     # stopped cleanly: no request, no thread
    k.off()                                                             # twice is fine
    assert win.dropped == [1, 2]


@windows
def test_the_request_is_made_afresh_once_the_pc_has_slept(win):
    """The lid closed and opened again: Windows ended the request with the sleep, and the clock that counts the time
    asleep moved on. The next look (within 30 s of waking up) makes it again; the clocks' own jitter doesn't."""
    k = win.mod.KeepAwake("IEUStudia is working with the AI")
    k.on()
    win.awake, win.asleep = win.awake + 10, win.asleep + 0.05
    assert win.mod._keeper.look() == 0
    win.awake, win.asleep = win.awake + 2, win.asleep + 6 * 3600       # six hours asleep, two seconds awake
    assert win.mod._keeper.look() == 1 and win.made == [1, 2] and win.dropped == [1]
    assert win.mod._keeper.look() == 0                                  # once
    k.off()


@windows
def test_the_request_is_made_afresh_after_a_standby_windows_counts_as_awake(win, monkeypatch):
    """A Modern Standby (S0 low power idle) that Windows' count of the time asleep may not leave out: this app stood
    still meanwhile, so the keeper's next look comes late by the wall clock, and that renews the request too. A look
    on time doesn't; one Windows refuses then is tried again at the next look."""
    k = win.mod.KeepAwake("IEUStudia is transcribing lectures")
    k.on()
    monkeypatch.setattr(win.mod, "AWAKE_LOOK_S", 30.0)                 # (the thread still waits its hour)
    win.awake += 44
    assert win.mod._keeper.look() == 0                                  # 14 s late: a busy PC, no sleep
    win.standby += 60                                                   # the lid closed for a minute
    win.awake += 30
    assert win.mod._keeper.look() == 1 and win.made == [1, 2] and win.dropped == [1]
    win.awake += 30
    assert win.mod._keeper.look() == 0                                  # once
    win.standby += 120
    win.awake += 30
    win.refuse = True
    assert win.mod._keeper.look() == 0 and win.dropped == [1]
    win.refuse = False
    win.awake += 30                                                     # on time now, and still owed
    assert win.mod._keeper.look() == 1 and win.made == [1, 2, 3] and win.dropped == [1, 2]
    k.off()


@windows
def test_a_request_windows_refuses_keeps_the_old_one_and_is_tried_again(win):
    k = win.mod.KeepAwake("IEUStudia is transcribing lectures")
    k.on()
    win.awake += 600
    win.refuse = True
    assert win.mod._keeper.look() == 0 and win.dropped == []           # the first one still holds
    win.refuse = False
    assert win.mod._keeper.look() == 1 and win.made == [1, 2] and win.dropped == [1]
    k.off()


@windows
def test_one_thread_renews_every_request_and_ends_with_the_last(win, monkeypatch):
    """A batch of lectures and an AI run at once: one thread looks for both; it goes on while one is on, ends with
    the last, and starts again with the next. Left to run, it renews by itself."""
    lectures = win.mod.KeepAwake("IEUStudia is transcribing lectures")
    ai = win.mod.KeepAwake("IEUStudia is working with the AI")
    lectures.on()
    ai.on()
    assert len(_keepers()) == 1
    lectures.off()
    assert len(_keepers()) == 1                                         # the AI run still goes on
    monkeypatch.setattr(win.mod, "AWAKE_LOOK_S", 0.01)
    win.awake += 300
    ai.off()                                                            # (the thread was waiting the long wait)
    assert not _keepers()
    ai.on()                                                             # a new run: a new thread, with short looks
    assert len(_keepers()) == 1
    win.awake += 300
    assert wait_for(lambda: len(win.made) == 4, 5)                      # lectures 1, AI 2, AI again 3, renewed 4
    ai.off()
    assert not _keepers() and win.dropped[-2:] == [3, 4]


@windows
def test_an_ai_run_s_request_is_renewed_and_ends_with_the_run(win, monkeypatch):
    """aiwait's one request for every AI run (a study pack takes half an hour) is renewed as a batch's is, and the
    run's end stops it."""
    monkeypatch.setattr(aiwait, "_awake", None)
    monkeypatch.setattr(aiwait, "_awake_n", 0)
    with aiwait.tracking(threading.Event(), types.SimpleNamespace(where="pack")):
        assert win.made == [1] and len(_keepers()) == 1
        win.awake += 300
        assert win.mod._keeper.look() == 1
    assert win.dropped == [1, 2] and not _keepers()


@windows
def test_the_real_request_is_made_renewed_and_ended(monkeypatch):
    """Windows' own calls (PowerCreateRequest, PowerSetRequest, PowerClearRequest, CloseHandle) on this PC, with only
    the clock moved on."""
    from studia import winutil

    monkeypatch.setattr(winutil, "_keeper", winutil._Keeper())
    monkeypatch.setattr(winutil, "AWAKE_LOOK_S", 3600.0)
    awake, asleep = winutil._clocks()
    assert awake > 0 and asleep >= 0 and abs(awake - winutil.awake_time()) < 5
    k = winutil.KeepAwake("IEUStudia test")
    k.on()
    first = k._handle
    assert first
    monkeypatch.setattr(winutil, "_clocks", lambda: (awake + 301, asleep))
    assert winutil._keeper.look() == 1 and k._handle and k._handle != first
    k.off()
    assert k._handle is None and not _keepers()


# ------------------------------------------------------------------ Windows: the battery
@windows
@pytest.mark.parametrize("line, battery", [(0, True), (1, False), (255, False), (None, False)])
def test_the_battery_is_windows_ac_line(monkeypatch, line, battery):
    from studia import winutil

    monkeypatch.setattr(winutil, "_power_status",
                        lambda: None if line is None else types.SimpleNamespace(ACLineStatus=line, BatteryFlag=8))
    assert winutil.on_battery() is battery


@windows
def test_this_pc_s_battery_is_read():
    from studia import winutil

    assert winutil.on_battery() in (True, False)


# ------------------------------------------------------------------ a batch of lectures on battery
class Ticking(FakeEngine):
    """A slow lecture that keeps reporting its progress until the test lets it go."""

    def __init__(self) -> None:
        super().__init__()
        self.go = threading.Event()

    def transcribe(self, audio, progress, cancel, meta):
        i = 0
        while not self.go.wait(0.02):
            i += 1
            progress("transcribe", min(0.9, i / 1000), f"Transcribing passage {i} of 1000")
        return super().transcribe(audio, progress, cancel, meta)


def _queues(events):
    return [e for e in events if e.get("type") == "queue"]


def _no_awake(env):
    env["mp"].setattr(jobs_mod, "KeepAwake", lambda reason: types.SimpleNamespace(on=lambda: None, off=lambda: None))


def _power_lookers() -> list[threading.Thread]:
    return [th for th in threading.enumerate() if th.name == "power-look" and th.is_alive()]


class Quiet(FakeEngine):
    """A lecture in a long passage on the processor: no progress at all until the test lets it go."""

    def __init__(self) -> None:
        super().__init__()
        self.go = threading.Event()

    def transcribe(self, audio, progress, cancel, meta):
        self.go.wait(20)
        return super().transcribe(audio, progress, cancel, meta)


@pytest.mark.parametrize("engine", [Ticking, Quiet])
def test_a_batch_says_it_runs_on_battery_from_its_start_and_when_that_changes(env, engine):
    """Also while no lecture reports progress (Quiet: a long passage, or the downloads waiting for the connection):
    the battery is read on a thread of its own, which ends with the batch."""
    power = {"battery": True}
    env["mp"].setattr(jobs_mod, "on_battery", lambda: power["battery"])
    env["mp"].setattr(jobs_mod, "POWER_LOOK_S", 0.02)
    env["mp"].setattr(jobs_mod, "WINDOWS", True)                        # (the thread is Windows' only)
    _no_awake(env)
    before = set(_power_lookers())                                      # (one an earlier file's batch left waiting)
    env["state"]["engine"] = eng = engine()
    jm = env["make"]()
    jm.enqueue(["r1", "r2"], batch=True)
    assert _queues(env["events"])[-1]["battery"] is True                # said as the batch starts
    assert wait_for(lambda: jm.job("r2") is not None and jm.job("r2").stage == "transcribing")
    assert len(set(_power_lookers()) - before) == 1
    power["battery"] = False                                            # plugged in
    assert wait_for(lambda: _queues(env["events"])[-1]["battery"] is False)
    power["battery"] = True                                             # unplugged again
    assert wait_for(lambda: _queues(env["events"])[-1]["battery"] is True)
    eng.go.set()
    # (the batch's last queue event, with no lectures left, comes after busy() turns false: waited for itself)
    def ended():
        return [e for e in _queues(env["events"]) if not e["jobs"]]

    assert wait_for(lambda: not jm.busy() and ended() and ended()[-1]["battery"] is False, 30), (
        jm.busy(), [(e["battery"], [j["id"] for j in e["jobs"]]) for e in _queues(env["events"])[-5:]])
    assert {f["stage"] for i in ("r1", "r2") for f in finals(env["events"], i)} == {"done"}
    assert wait_for(lambda: not set(_power_lookers()) - before)         # the batch is over: nothing reads it


def test_the_battery_is_read_at_most_every_30_seconds(env):
    reads = []
    env["mp"].setattr(jobs_mod, "on_battery", lambda: reads.append(1) or False)
    env["mp"].setattr(jobs_mod, "WINDOWS", True)
    _no_awake(env)
    env["state"]["engine"] = engine = Ticking()
    jm = env["make"]()
    jm.enqueue(["r1"])
    assert wait_for(lambda: jm.job("r1") is not None and jm.job("r1").stage == "transcribing")
    time.sleep(0.3)                                                     # ~15 progress reports
    assert len(reads) == 1 and jobs_mod.POWER_LOOK_S == 30.0            # only the batch's start read it
    engine.go.set()
    assert wait_for(lambda: not jm.busy(), 20)


def test_a_mac_or_linux_batch_starts_no_battery_thread(env):
    env["mp"].setattr(jobs_mod, "WINDOWS", False)
    env["mp"].setattr(jobs_mod, "POWER_LOOK_S", 0.02)
    _no_awake(env)
    before = set(_power_lookers())
    env["state"]["engine"] = engine = Ticking()
    jm = env["make"]()
    jm.enqueue(["r1", "r2"], batch=True)
    assert wait_for(lambda: jm.job("r2") is not None and jm.job("r2").stage == "transcribing")   # (the newest first)
    assert set(_power_lookers()) <= before
    engine.go.set()
    assert wait_for(lambda: not jm.busy(), 20)


# ------------------------------------------------------------------ a Mac or Linux: nothing of this runs
def _boom(*a, **k):
    raise AssertionError("nothing is started to read the battery")


def test_a_mac_or_linux_reads_no_battery(monkeypatch):
    monkeypatch.setattr(linuxutil.subprocess, "run", _boom)
    monkeypatch.setattr(linuxutil.subprocess, "Popen", _boom)
    assert linuxutil.on_battery() is False
    monkeypatch.setattr(osutil, "WINDOWS", False)
    for mac in (True, False):
        monkeypatch.setattr(osutil, "MAC", mac)
        assert osutil.on_battery is linuxutil.on_battery and osutil.on_battery() is False


class _Proc:
    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0


def test_a_mac_s_or_linux_s_keep_awake_starts_no_renewing_thread(monkeypatch):
    """caffeinate and systemd-inhibit hold until they are ended: no request to make afresh, no thread."""
    before = set(_keepers())
    monkeypatch.setattr(macutil.subprocess, "Popen", lambda cmd, **kw: _Proc())
    monkeypatch.setattr(linuxutil.subprocess, "Popen", lambda cmd, **kw: _Proc())
    monkeypatch.setattr(linuxutil.shutil, "which", lambda name: "/usr/bin/" + name)
    for make in (macutil.KeepAwake, linuxutil.KeepAwake):
        k = make("IEUStudia is transcribing lectures")
        k.on()
        assert set(_keepers()) <= before and not hasattr(k, "renew")
        k.off()
