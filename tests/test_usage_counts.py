"""The anonymous usage counts of 5.0 (the owner's decision, 15 Dec): an installed copy downloads tiny files of the
"counts" prerelease, day.txt once a calendar day, week.txt once an ISO week, month.txt once a month, install.txt once
ever (a copy set up with 5.0), and in the week after one f-<part>.txt for each part used; only once the notice was
accepted, only while "Count me in, anonymously" is on, never from source or a test home, never retried in a loop.
5.3 (the owner's decision, 22 Dec): once a month one dev-<kind>.txt, the kind of PC (what can transcribe, who made the
graphics), only once that was said. The workflow's snapshot script makes the public page from GitHub's counters. No
network: GitHub is a stand-in, and so are nvidia-smi and the display adapters."""

import datetime as dt
import importlib.util
import os
import re
import time
import types
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import requests

from studia import __version__, appconfig, hardware, updates, usage

ROOT = Path(usage.__file__).parents[2]
BASE = "https://github.com/mirzaisi/IEUStudia/releases/download/counts/"
HERE = usage.here                              # as it is, before the fixture's stand-in
DEVICE = usage.device
MON = dt.date(2026, 12, 14)                    # a Monday (ISO week 2026-W51)
DEV = "dev-cpu-intel.txt"                      # the fixture's PC: the processor transcribes, Intel graphics
LOOKED = []                                    # each time the fixture's PC was looked at (usage.device)


class GitHub:
    """GitHub as the counts see it: what each request asked for; ``fail_at``: the n-th usage file has no connection;
    ``missing``: files the release doesn't have (404)."""

    def __init__(self, fail_at=None, missing=()):
        self.asked, self.fail_at, self.missing = [], fail_at, set(missing)
        self.cookies = types.SimpleNamespace(set_policy=lambda p: None)
        self.headers = {}

    def get(self, url, **kw):
        before = len(self.files())
        self.asked.append(url)
        if url.startswith(BASE) and self.fail_at is not None and before == self.fail_at:
            raise requests.ConnectionError("offline")
        return types.SimpleNamespace(status_code=404 if url[len(BASE):] in self.missing else 200, close=lambda: None)

    def files(self):
        return [u[len(BASE):] for u in self.asked if u.startswith(BASE)]


@pytest.fixture(autouse=True)
def copy(monkeypatch):
    """An installed copy, set up with 5.3 (its notice accepted, the kind of PC said in it), on Monday 14 December
    2026: a PC whose processor transcribes, with Intel graphics."""
    monkeypatch.setattr(usage, "here", lambda: True)
    monkeypatch.setattr(usage, "_date", lambda: MON)
    monkeypatch.setattr(updates, "_today", lambda: usage._date().isoformat())
    LOOKED.clear()
    monkeypatch.setattr(usage, "device", lambda: LOOKED.append(1) or "cpu-intel")
    usage._noted.clear()
    appconfig.update({"terms_accepted": "2026-12-14", "usage_notice": "setup", "usage_counts": True,
                      "device_told": True})
    yield
    usage._noted.clear()


def on(monkeypatch, day):
    monkeypatch.setattr(usage, "_date", lambda: day)


def count(gh):
    waits = []
    usage.count(session=gh, sleep=waits.append)
    return waits


def test_the_first_count_asks_for_each_file_once_spaced_out_and_this_versions_active_txt():
    gh = GitHub()
    waits = count(gh)
    assert gh.files() == ["day.txt", "week.txt", "month.txt", DEV, "install.txt"]
    assert sum(u.endswith(f"/v{__version__}/active.txt") for u in gh.asked) == 1
    assert waits == [usage.SPACE_S] * 4                       # small pauses between them, none before the first
    count(gh)
    assert len(gh.asked) == 6 and len(LOOKED) == 1            # the same day: nothing again, the PC not looked at


def test_once_a_day_once_a_week_once_a_month_and_install_once_ever(monkeypatch):
    gh = GitHub()
    count(gh)
    on(monkeypatch, MON + dt.timedelta(days=1))               # Tuesday
    count(gh), count(gh)
    on(monkeypatch, MON + dt.timedelta(days=7))               # the next Monday: a new week, the same month
    count(gh)
    on(monkeypatch, dt.date(2027, 1, 1))                      # a Friday in another week, month and year
    count(gh)
    assert gh.files() == ["day.txt", "week.txt", "month.txt", DEV, "install.txt", "day.txt", "day.txt", "week.txt",
                          "day.txt", "week.txt", "month.txt", DEV]
    assert len(LOOKED) == 2                                   # the PC is looked at only when its month's is due


def test_an_updated_copy_is_not_a_new_install():
    appconfig.update({"usage_notice": "told"})                # set up before 5.0, told once after the update
    gh = GitHub()
    count(gh)
    assert "install.txt" not in gh.files() and gh.files() == ["day.txt", "week.txt", "month.txt", DEV]


@pytest.mark.parametrize("cfg", [{"usage_counts": False}, {"terms_accepted": ""}, {"usage_notice": ""}])
def test_nothing_goes_with_the_switch_off_before_the_notice_or_before_the_note(cfg):
    appconfig.update(cfg)
    gh = GitHub()
    usage.used("ask")
    assert usage.count(session=gh, sleep=lambda s: None) == [] and gh.asked == []
    assert "used" not in usage._load()                       # not even the part's key is kept


def test_the_switch_off_also_stops_active_txt():
    appconfig.update({"usage_counts": False})
    assert updates.count_in(session=GitHub()) is False


def test_never_from_source_the_portable_zip_or_a_test_home(monkeypatch):
    # (never monkeypatch.undo() here: it would undo the conftest's STUDIA_HOME too, and reach the real data)
    assert HERE() is False                                    # a test: from source, and STUDIA_HOME is set
    monkeypatch.setattr(updates, "installed", lambda: True)   # even an installed copy, with a test home
    assert HERE() is False


def test_parts_used_go_in_the_next_week_once_and_are_then_forgotten(monkeypatch):
    gh = GitHub()
    for key in ("ask", "ask", "calendar", "not-a-part"):
        usage.used(key)
    count(gh)
    assert not [f for f in gh.files() if f.startswith("f-")]          # not in the week they were used
    st = usage._load()
    assert st["used"] == {"2026-W51": ["ask", "calendar"]}            # keys only: no counts, no content
    on(monkeypatch, MON + dt.timedelta(days=1))
    usage.used("mic")                                                  # still this week
    on(monkeypatch, MON + dt.timedelta(days=8))                        # Tuesday of the next week
    usage.used("export")                                               # (used before that week's first count)
    count(gh)
    assert [f for f in gh.files() if f.startswith("f-")] == ["f-ask.txt", "f-calendar.txt", "f-mic.txt"]
    assert usage._load()["used"] == {"2026-W52": ["export"]}
    count(gh)
    on(monkeypatch, MON + dt.timedelta(days=9))
    count(gh)
    assert len([f for f in gh.files() if f.startswith("f-")]) == 3     # once, then forgotten
    on(monkeypatch, MON + dt.timedelta(days=28))                       # a copy away for weeks: old parts aren't sent
    count(gh)
    assert "f-export.txt" not in gh.files() and usage._load().get("used") == {}


def test_without_a_connection_the_rest_waits_for_the_next_count_and_nothing_loops(monkeypatch):
    usage.used("ask")
    on(monkeypatch, MON + dt.timedelta(days=7))
    gh = GitHub(fail_at=1)                                    # day.txt goes, week.txt meets no connection
    assert usage.count(session=gh, sleep=lambda s: None) == ["day.txt", "week.txt"]
    assert gh.files() == ["day.txt", "week.txt"]              # asked once each: no retry within the count
    gh.fail_at = None
    count(gh)
    assert gh.files()[2:] == ["month.txt", DEV, "install.txt", "f-ask.txt"]   # the rest; week.txt may have reached GitHub
    count(gh)
    assert len(gh.files()) == 6


def test_a_note_that_cant_be_kept_sends_nothing(monkeypatch):
    monkeypatch.setattr(usage, "_save", lambda st: False)
    gh = GitHub()
    assert [usage.count(session=gh, sleep=lambda s: None) for _ in range(3)] == [[], [], []]
    assert gh.files() == []


def test_the_window_and_the_tray_helper_dont_both_count():
    gh = GitHub()
    usage._lock_file().write_text("")                         # the other process is noting its count right now
    assert usage.count(session=gh, sleep=lambda s: None) == [] and gh.files() == []
    os.utime(usage._lock_file(), (time.time() - 120, time.time() - 120))   # left by a process that ended
    count(gh)
    assert gh.files()[:1] == ["day.txt"] and not usage._lock_file().exists()


def test_a_part_noted_while_the_other_process_writes_never_undoes_its_count(monkeypatch):
    """The helper noting "transcribe" read usage.json before the window's count saved "day.txt sent" and wrote the
    old state back: the next count sent day, week, month and install again. Now every write holds usage.lock."""
    gh = GitHub()
    count(gh)
    monkeypatch.setattr(usage, "LOCK_WAIT_S", 0)              # (the short waits for the lock; never time.sleep itself:
    # every thread shares it, and the ones earlier tests left that wait with it then spin and starve this one)
    release = usage._release
    # (in the full run a helper thread left by an earlier test can note a part and release the lock: the planted
    # "other process" lock must stay until the test lifts it)
    monkeypatch.setattr(usage, "_release", lambda: None)
    usage._lock_file().write_text("")                         # the other process is writing usage.json
    usage.used("ask")
    assert not usage._load().get("used") and ("2026-W51", "ask") not in usage._noted   # (waited, then left for later)
    release()
    monkeypatch.setattr(usage, "_release", release)
    usage.used("ask")
    st = usage._load()
    assert st["used"] == {"2026-W51": ["ask"]} and st["day.txt"] == "2026-12-14" and st["install"]
    count(gh)
    assert gh.files() == ["day.txt", "week.txt", "month.txt", DEV, "install.txt"]
    monkeypatch.setattr(usage, "_release", lambda: None)
    usage._lock_file().write_text("")                         # a dropped connection's put-back waits for it too
    usage._put_back(["f-ask.txt"])
    assert "f-ask.txt" not in (usage._load().get("send") or [])
    release()


def test_a_clock_set_back_doesnt_count_again(monkeypatch):
    gh = GitHub()
    on(monkeypatch, MON + dt.timedelta(days=8))               # Tuesday of the next week
    count(gh)
    on(monkeypatch, MON)                                      # set back a week and a day
    count(gh)
    on(monkeypatch, MON + dt.timedelta(days=8))               # and right again
    count(gh)
    assert gh.files() == ["day.txt", "week.txt", "month.txt", DEV, "install.txt"]
    on(monkeypatch, MON + dt.timedelta(days=9))
    count(gh)
    assert gh.files()[5:] == ["day.txt"]                       # a later day counts as usual
    st = usage._load()
    st.update({"day.txt": "2099-12-31", "week.txt": "2099-W52", "month.txt": "2099-12", "device": "2099-12"})
    usage._save(st)                                            # (noted by a wrong clock)
    count(gh)
    assert gh.files()[6:] == ["day.txt", "week.txt", "month.txt", DEV]   # forgotten, or it would stop the count for years
    assert usage.again("2026-12-15", "2026-12-14", "2027-01-24") and not usage.again("2026-12-14", "2026-12-15", "2027-01-23")
    assert usage.again("2027-W01", "2026-W53", "2027-W06") and usage.again("2027-01", "2026-12", "2027-02")


def test_turning_it_off_during_a_count_stops_the_rest(monkeypatch):
    usage.used("ask")
    on(monkeypatch, MON + dt.timedelta(days=7))
    gh = GitHub()
    asked = usage.count(session=gh, sleep=lambda s: appconfig.update({"usage_counts": False}))
    assert asked == ["day.txt"] and gh.files() == ["day.txt"]           # week, month, install and f-ask.txt: not sent


# ------------------------------------------------------------------ the kind of PC (5.3)
CARD = {"present": True, "name": "NVIDIA GeForce RTX 4070 Laptop GPU", "vram_mb": 8188, "driver": "566.36",
        "compute_cap": "8.9"}
NO_CARD = {"present": False, "name": "", "vram_mb": 0, "driver": "", "compute_cap": ""}


@pytest.mark.parametrize("gpu, brand, kind", [
    (CARD, "intel", "nvidia"),                                         # a laptop's card beside its own graphics
    ({**CARD, "compute_cap": "5.2"}, "", "cpu-nvidia"),                # a GTX 900 card: too old for the model
    ({**CARD, "vram_mb": 2048}, "", "cpu-nvidia"),                     # too little graphics memory
    ({**CARD, "driver": "472.12"}, "", "cpu-nvidia"),                  # a driver too old for CUDA 12
    (NO_CARD, "nvidia", "cpu-nvidia"),                                 # a card without its driver (no nvidia-smi)
    (NO_CARD, "amd", "cpu-amd"), (NO_CARD, "intel", "cpu-intel"), (NO_CARD, "", "cpu-other")])
def test_the_kind_of_pc_comes_from_what_the_app_already_asks(monkeypatch, gpu, brand, kind):
    monkeypatch.setattr(hardware, "nvidia_gpu", lambda: gpu)           # (nvidia-smi's answer, as the speech model's)
    monkeypatch.setattr(hardware, "graphics_brand", lambda: brand)
    monkeypatch.setattr(hardware, "card_failed", lambda g=None: {})
    monkeypatch.setattr(hardware, "MAC", False)
    assert DEVICE() == kind and f"dev-{kind}.txt" in usage.files()


def test_the_kind_of_pc_asks_the_card_now_and_leaves_the_speech_models_answer_alone(monkeypatch):
    """The speech model keeps nvidia-smi's answer for the whole run (hardware._card_now). Taken by the count 20 s after
    the start, a driver updated before the first lecture (as the warning about a failed card says) wasn't seen until a
    restart; and a tray helper running into the next month counted last month's card."""
    hardware._card_now.cache_clear()
    monkeypatch.setattr(hardware, "graphics_brand", lambda: "intel")
    monkeypatch.setattr(hardware, "MAC", False)
    hardware._card_file().write_text('{"name": "%s", "driver": "566.36", "sure": true}' % CARD["name"], encoding="utf-8")
    try:
        now = [CARD]                                                   # failed with this driver: remembered
        monkeypatch.setattr(hardware, "nvidia_gpu", lambda: dict(now[-1]))
        assert DEVICE() == "cpu-nvidia"
        assert hardware._card_now.cache_info().currsize == 0           # the speech model asks its own, when it needs it
        now.append({**CARD, "driver": "572.16"})                       # the driver updated: the card is tried again
        assert DEVICE() == "nvidia"
        assert hardware._card_now()["driver"] == "572.16" and not hardware.card_unusable()   # (the speech model too)
    finally:
        hardware._card_file().unlink(missing_ok=True)
        hardware._card_now.cache_clear()


def test_a_card_that_failed_and_a_mac(monkeypatch):
    monkeypatch.setattr(hardware, "nvidia_gpu", lambda: CARD)
    monkeypatch.setattr(hardware, "graphics_brand", lambda: "intel")
    monkeypatch.setattr(hardware, "MAC", False)
    monkeypatch.setattr(hardware, "card_failed", lambda g=None: {"sure": True})   # failed with this driver: remembered
    assert DEVICE() == "cpu-nvidia"
    monkeypatch.setattr(hardware, "MAC", True)               # IEUStudia.app: Apple silicon only
    assert DEVICE() == "mac"


@pytest.mark.parametrize("device_id, name, maker", [
    ("PCI\\VEN_8086&DEV_A7A0&SUBSYS_0B191028&REV_04", "Intel(R) Iris(R) Xe Graphics", "intel"),
    ("PCI\\VEN_10DE&DEV_2820&SUBSYS_0B191028&REV_A1", "NVIDIA GeForce RTX 4070 Laptop GPU", "nvidia"),
    ("PCI\\VEN_1002&DEV_1681&SUBSYS_3BAA17AA&REV_C7", "AMD Radeon(TM) Graphics", "amd"),
    ("PCI\\VEN_1414&DEV_008C", "Microsoft Basic Render Driver", ""),
    ("ROOT\\BasicDisplay", "Microsoft Basic Display Adapter", ""),
    ("", "AMD Radeon RX 6600", "amd"),                                 # (no device ID: its name)
    ("ACPI\\VEN_QCOM&DEV_043A", "Qualcomm(R) Adreno(TM) X1-85 GPU", "")])
def test_the_graphics_maker_is_only_the_vendor_of_each_adapter(device_id, name, maker):
    assert hardware.graphics_vendor(device_id, name) == maker


INTEL = ("PCI\\VEN_8086&DEV_A7A0&SUBSYS_0B191028&REV_04", "Intel(R) Iris(R) Xe Graphics")


@pytest.mark.parametrize("present, screens, maker", [
    # most laptops with a card: it only renders, the screens are on the laptop's own graphics (EnumDisplayDevicesW
    # doesn't list it), and without its driver nvidia-smi doesn't answer either; SetupAPI has it
    ([INTEL, ("PCI\\VEN_10DE&DEV_25A0&SUBSYS_0B191028&REV_A1", "Microsoft Basic Display Adapter")], [INTEL], "nvidia"),
    ([INTEL, ("PCI\\VEN_1002&DEV_7340&SUBSYS_0B191028&REV_C1", "AMD Radeon RX 5500M")], [INTEL], "amd"),
    ([], [INTEL], "intel"),                                              # SetupAPI can't say: the screens' adapters
    ([], [], "")])
def test_the_graphics_maker_counts_a_card_that_drives_no_screen(monkeypatch, present, screens, maker):
    monkeypatch.setattr(hardware, "WINDOWS", True)
    monkeypatch.setattr(hardware, "_adapters_present", lambda: present)
    monkeypatch.setattr(hardware, "_adapters_on_screens", lambda: screens)
    assert hardware.graphics_brand() == maker


def test_the_graphics_maker_on_this_pc_never_fails():
    assert hardware.graphics_brand() in ("nvidia", "amd", "intel", "")
    if hardware.WINDOWS:                                                 # what Windows says here: names, never an error
        for listed in (hardware._adapters_present(), hardware._adapters_on_screens()):
            assert all(isinstance(i, str) and isinstance(n, str) for i, n in listed)
        # the makers of the adapters with a screen are among those of the ones present (a virtual machine's: neither)
        makers = {hardware.graphics_vendor(*a) for a in hardware._adapters_present()}
        assert not makers or {hardware.graphics_vendor(*a) for a in hardware._adapters_on_screens()} <= makers | {""}


def test_the_kind_of_pc_goes_once_a_month_and_only_its_month_is_noted(monkeypatch):
    gh = GitHub()
    count(gh)
    for day in (1, 7, 17):                                             # later days, later weeks, the same month
        on(monkeypatch, MON + dt.timedelta(days=day))
        count(gh)
    assert gh.files().count(DEV) == 1 and len(LOOKED) == 1
    assert usage._load()["device"] == "2026-12"                        # the month only: not which kind
    assert "cpu-intel" not in usage._state_file().read_text(encoding="utf-8")
    on(monkeypatch, dt.date(2027, 1, 4))
    count(gh)
    assert gh.files().count(DEV) == 2 and len(LOOKED) == 2


def test_the_kind_of_pc_respects_the_switch_and_the_rules_of_the_others(monkeypatch):
    appconfig.update({"usage_counts": False})
    gh = GitHub()
    assert usage.count(session=gh, sleep=lambda s: None) == [] and not LOOKED   # not even looked at (no nvidia-smi)
    appconfig.update({"usage_counts": True})
    monkeypatch.setattr(usage, "here", HERE)                          # from source, with a test home
    assert usage.count(session=gh, sleep=lambda s: None) == [] and not LOOKED and gh.asked == []
    monkeypatch.setattr(usage, "here", lambda: True)
    usage._lock_file().write_text("")                                 # the other process is counting right now
    assert usage.count(session=gh, sleep=lambda s: None) == [] and DEV not in gh.files()
    usage._lock_file().unlink()
    asked = usage.count(session=gh, sleep=lambda s: appconfig.update({"usage_counts": False}))
    assert asked == ["day.txt"] and DEV not in gh.files()             # turned off during the count: it doesn't go


def test_a_kind_of_pc_without_its_file_on_the_release_isnt_asked_again(monkeypatch):
    """The release gets the new files from the workflow (or by hand): until then a 404, noted like any count."""
    gh = GitHub(missing={DEV})
    count(gh)
    assert gh.files() == ["day.txt", "week.txt", "month.txt", DEV, "install.txt"]   # the rest goes on
    for day in (0, 1, 2):
        on(monkeypatch, MON + dt.timedelta(days=day))
        count(gh)
    assert gh.files().count(DEV) == 1 and len(LOOKED) == 1            # never again that month: no loop


def test_without_a_connection_the_kind_of_pc_waits_for_the_next_count():
    gh = GitHub(fail_at=2)                                            # day and week go, month.txt meets no connection
    assert usage.count(session=gh, sleep=lambda s: None) == ["day.txt", "week.txt", "month.txt"]
    assert "device" not in usage._load()                              # not asked: put back, found out again
    gh.fail_at = None
    count(gh)
    assert gh.files()[3:] == [DEV, "install.txt"] and len(LOOKED) == 2
    count(gh)
    assert gh.files().count(DEV) == 1


def test_no_login_from_a_netrc_file_goes_with_a_count(monkeypatch):
    """requests adds the github.com login of a .netrc/_netrc file to any request without its own auth, and again
    after a redirect: a header that ties the download to a person."""
    import requests.sessions

    monkeypatch.setattr(requests.sessions, "get_netrc_auth", lambda url, raise_errors=False: ("student", "secret"))
    url = BASE + "day.txt"
    plain = requests.Session().prepare_request(requests.Request("GET", url))
    assert "Authorization" in plain.headers                   # (the stand-in .netrc works)
    s = updates._count_session()
    assert "Authorization" not in s.prepare_request(requests.Request("GET", url)).headers
    moved = s.prepare_request(requests.Request("GET", "https://release-assets.githubusercontent.com/x"))
    moved.headers["Authorization"] = "Basic x"
    s.rebuild_auth(moved, types.SimpleNamespace(request=plain))
    assert "Authorization" not in moved.headers


def test_turning_the_switch_off_forgets_this_weeks_parts(monkeypatch):
    from studia import agent, launch
    from studia.api import Api

    for name in ("startup_enabled", "startup_here"):
        monkeypatch.setattr(launch, name, lambda: False)
    monkeypatch.setattr(agent, "running", lambda: False)

    usage.used("ask")
    assert usage._load()["used"]
    Api.app_config.__wrapped__(types.SimpleNamespace(), {"usage_counts": False})
    assert "used" not in usage._load() and not usage._noted


def test_every_part_has_its_hook_in_the_code():
    src = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "studia").rglob("*.py")) + \
        (ROOT / "src" / "studia" / "web" / "app.js").read_text(encoding="utf-8")
    plans = (ROOT / "src" / "studia" / "plans.py").read_text(encoding="utf-8")
    kinds = re.search(r"s\.kind if s\.kind in \(([^)]*)\)", plans).group(1)
    assert set(usage.PLAN_KINDS) == set(re.findall(r'"(\w+)"', kinds)) and "usage.used_plan(s.kind)" in plans
    for key in set(usage.FEATURES) - set(usage.PLAN_KINDS.values()):
        assert f'usage.used("{key}")' in src or f'"{key}"' in src.split("usage_used", 1)[1], key


# ------------------------------------------------------------------ the release is never taken for a version
class Feed:
    def __init__(self, answer, location):
        self.answer, self.location = answer, location

    def get(self, url, **kw):
        if "api.github.com" in url:
            return types.SimpleNamespace(status_code=200, json=lambda: self.answer, headers={})
        return types.SimpleNamespace(status_code=302, headers={"Location": self.location})


def test_the_update_check_passes_over_the_usage_prerelease():
    rel = {"tag_name": "counts", "prerelease": True, "assets": [{"name": "day.txt", "browser_download_url": "x"}]}
    got = updates._latest(Feed(rel, "https://github.com/mirzaisi/IEUStudia/releases/tag/v5.0.1"))
    assert got["version"] == "5.0.1"
    with pytest.raises(RuntimeError):                         # never "usage" as a version, whatever points at it
        updates._latest(Feed(rel, "https://github.com/mirzaisi/IEUStudia/releases/tag/usage"))


# ------------------------------------------------------------------ the notes
def test_a_copy_from_before_5_0_is_told_once_and_a_new_one_counts_as_installed():
    from studia.api import Api

    appconfig.update({"onboarded": True, "usage_notice": "", "device_told": False, "check_updates": True})
    assert Api._usage_note() == "parts" and usage.allowed() is False  # nothing new counted before the note
    appconfig.update({"usage_notice": "told", "device_told": True})   # (the page, when it showed the note)
    assert Api._usage_note() == "" and usage.allowed() is True
    appconfig.update({"usage_notice": "", "device_told": False, "check_updates": False})  # the old count off: the new too
    assert Api._usage_note() == ""
    cfg = appconfig.load()
    assert cfg.usage_notice == "told" and cfg.usage_counts is False and cfg.device_told
    app = (ROOT / "src" / "studia" / "web" / "app.js").read_text(encoding="utf-8")
    assert "S.boot.usage_note" in app and "usageNote(kind)" in app
    # it stays until pressed (What's New opens at the same start): "told" is saved only by its buttons
    note = app.split("function usageNote(kind)", 1)[1].split("\n  }\n", 1)[0]
    assert "setTimeout" not in note and 'data-act="usage-settings"' in note and "data-usage-ok" in note
    pressed = note.split('addEventListener("click"', 1)[1]
    assert 'call("app_config", told)' in pressed
    assert 'parts ? { usage_notice: "told", device_told: true } : { device_told: true }' in pressed
    assert app.count('usage_notice: "told"') == 1 and app.count("device_told: true") == 2
    api = (ROOT / "src" / "studia" / "api.py").read_text(encoding="utf-8")
    assert '"usage_notice": before.usage_notice or ("told" if before.onboarded else "setup")' in api


def test_a_copy_from_5_0_to_5_2_is_told_once_before_its_kind_of_pc_counts():
    """Its setup's notice said copies and parts, not the kind of PC: that one waits for the note (the others go on)."""
    from studia.api import Api

    appconfig.update({"onboarded": True, "usage_notice": "setup", "device_told": False})
    assert Api._usage_note() == "device" and usage.allowed() is True
    gh = GitHub()
    count(gh)
    assert gh.files() == ["day.txt", "week.txt", "month.txt", "install.txt"] and not LOOKED
    appconfig.update({"device_told": True})                            # (the note was pressed)
    assert Api._usage_note() == ""
    count(gh)                                                          # the same day: only the kind of PC, this month
    assert gh.files()[4:] == [DEV]
    appconfig.update({"device_told": False, "usage_counts": False})    # counts turned off: not told, nothing goes
    assert Api._usage_note() == "" and appconfig.load().device_told    # (the switch's own line says it when turned on)


@pytest.mark.parametrize("before", [{"usage_notice": ""}, {"usage_notice": "setup"}])   # from before 5.0, 5.0 to 5.2
def test_a_copy_that_never_counts_isnt_told_it_counts(monkeypatch, before):
    """From source or the portable zip nothing is counted: no note that something now is, and nothing noted, so an
    installed copy using the same folder still says it."""
    from studia.api import Api

    appconfig.update({"onboarded": True, "check_updates": True, "device_told": False, **before})
    monkeypatch.setattr(usage, "here", HERE)                           # from source, with a test home
    assert Api._usage_note() == ""
    cfg = appconfig.load()
    assert cfg.usage_notice == before["usage_notice"] and not cfg.device_told and cfg.usage_counts
    monkeypatch.setattr(usage, "here", lambda: True)                   # installed
    assert Api._usage_note() == ("parts" if not before["usage_notice"] else "device")


def test_the_texts_say_what_is_counted():
    setup = (ROOT / "src" / "studia" / "web" / "setup.js").read_text(encoding="utf-8")
    notice = setup.split("const NOTICE", 1)[1].split("St.NOTICE", 1)[0]
    # (the kind of graphics is its maker and whether the speech model can use it: dev-nvidia or dev-cpu-nvidia). The
    # setup's notice, Settings → About's switch and both notes after an update say the same facts in the same words:
    # the Settings row said only "the kind of graphics", the notice had no "once a month"
    said = "once a month, the kind of graphics (its maker, and whether it can transcribe)"
    assert f"copies in use, parts used and, {said}. No ID, nothing about you." in notice
    app = (ROOT / "src" / "studia" / "web" / "app.js").read_text(encoding="utf-8")
    note = app.split("function usageNote", 1)[1].split("\n  }\n", 1)[0]
    assert f'"IEUStudia now also counts parts used and, {said}, without any ID.' in note
    assert f'"IEUStudia now also counts, {said}, without any ID.' in note
    row = setup.split('"Count me in, anonymously"', 1)[1].split("\n", 1)[0]
    assert '"usage_counts"' in row and "IEUStudia#privacy" in row
    assert f"count copies in use, parts used and, {said}. No ID, nothing about you." in row
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    privacy = readme.split("## Privacy", 1)[1].split("\n## ", 1)[0]
    assert f"copies in use, parts used and, {said}, with no ID" in " ".join(privacy.split())
    page = " ".join(_script("usage_snapshot").HOW_TO_READ.split())
    assert "once a month one `dev-<kind>.txt` for its kind of graphics" in page
    assert "**Kind of graphics** is its maker" in page and "whether it can transcribe the lectures" in page
    for said in ("day.txt", "week.txt", "month.txt", "install.txt", "f-<part>.txt", "IP address", "Count me in",
                 "https://github.com/mirzaisi/IEUStudia/blob/usage/USAGE.md", "dev-<kind>.txt", "Once a month",
                 "no model, no memory size, no processor name", *(f"`dev-{k}.txt`" for k in usage.DEVICES)):
        assert said in " ".join(privacy.split()), said


# ------------------------------------------------------------------ the workflow, the page, the script
def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_workflow_runs_daily_and_keeps_the_release_a_prerelease():
    wf = (ROOT / ".github" / "workflows" / "usage.yml").read_text(encoding="utf-8")
    assert 'cron: "17 21 * * *"' in wf and "workflow_dispatch:" in wf and "contents: write" in wf
    assert "--prerelease --latest=false" in wf and "actions/checkout@v5" in wf
    assert "usage_snapshot.py --files" in wf and "usage_snapshot.py --releases" in wf
    assert "--target" not in wf             # (a scheduled run's event has no repository: the default branch is used)
    snap = _script("usage_snapshot")
    assert snap.files() == usage.files() and (snap.TAG, snap.BRANCH) == (usage.TAG, usage.BRANCH)


def test_the_release_tag_and_the_page_branch_never_share_a_name():
    """Both were "usage": from the second run on, "usage" meant the tag (main's commit), so the history started from
    nothing and `git push origin usage` failed ("matches more than one"). The branch is named in full as well."""
    assert usage.TAG != usage.BRANCH and usage.BRANCH == "usage"
    wf = (ROOT / ".github" / "workflows" / "usage.yml").read_text(encoding="utf-8")
    assert f"gh release create {usage.TAG} " in wf and f"gh release upload {usage.TAG} " in wf
    assert "git fetch --no-tags --depth=1 origin +refs/heads/usage:refs/remotes/origin/usage" in wf
    assert "git worktree add -B usage out refs/remotes/origin/usage" in wf
    assert "git push origin HEAD:refs/heads/usage" in wf and "ls-remote --exit-code origin refs/heads/usage" in wf
    assert not re.search(r"git (fetch|push|worktree add)[^\n]* usage(:usage)?\s*$", wf, re.M)   # never the bare name
    assert "https://github.com/mirzaisi/IEUStudia/blob/usage/USAGE.md" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "/refs/heads/usage/data/usage.csv" in _script("usage").HISTORY


def rel(day, week, month, install, parts=None, active=0, setup=0, devices=None):
    assets = [{"name": n, "download_count": c} for n, c in
              (("day.txt", day), ("week.txt", week), ("month.txt", month), ("install.txt", install))]
    assets += [{"name": f"f-{k}.txt", "download_count": c} for k, c in (parts or {}).items()]
    assets += [{"name": f"dev-{k}.txt", "download_count": c} for k, c in (devices or {}).items()]
    return [{"tag_name": "counts", "prerelease": True, "assets": assets},
            {"tag_name": "v5.0.0", "assets": [{"name": "active.txt", "download_count": active},
                                              {"name": "IEUStudia-Setup-5.0.0.exe", "download_count": setup},
                                              {"name": "IEUStudia-Setup.exe", "download_count": 1}]},
            {"tag_name": "v5.0.1", "draft": True, "assets": [{"name": "active.txt", "download_count": 99}]}]


def test_the_snapshot_keeps_each_day_and_writes_the_page(tmp_path):
    snap = _script("usage_snapshot")
    days = [  # (date, the counters at the end of that day)
        (dt.date(2026, 12, 13), rel(0, 0, 0, 0)),                                  # Sunday: the first run
        (dt.date(2026, 12, 14), rel(10, 10, 10, 2, active=10, setup=3)),
        (dt.date(2026, 12, 15), rel(22, 14, 12, 3, active=22, setup=4)),
        (dt.date(2026, 12, 20), rel(35, 14, 13, 3, active=35, setup=4)),           # Sunday: the week's end
        (dt.date(2026, 12, 21), rel(40, 30, 20, 4, {"ask": 6, "calendar": 2}, active=40, setup=5)),
    ]
    for day, releases in days:
        snap.run(releases, tmp_path, day)
    snap.run(rel(41, 31, 21, 4, {"ask": 7, "calendar": 2}, active=41, setup=5), tmp_path, dt.date(2026, 12, 21))  # again
    csv = (tmp_path / "data" / "usage.csv").read_text(encoding="utf-8")
    assert csv.startswith("date,file,count\n") and csv.count("2026-12-21,counts/day.txt,") == 1
    assert "v5.0.1" not in csv                                                       # a draft isn't counted
    history = snap.read_csv(csv)
    f = snap.figures(history)
    assert f["day"] == 6 and f["day_all"] == 6                # 41 - 35 (the snapshot of 20 December)
    w51, w52 = f["weeks"][1], f["weeks"][0]
    assert (w51["week"], w51["active"], w51["installs"], w51["installer"]) == ("2026-W51", 14, 3, 4)
    assert w52["week"] == "2026-W52" and w52["so_far"] and w52["active"] == 17
    assert w51["parts"]["ask"] == 7 and w51["parts_so_far"]  # sent in the week after: W51's parts
    assert f["last_week"] == 14 and f["month"] is None    # (no snapshot from before December)
    daily, weekly = snap.series(history)
    assert daily == [(dt.date(2026, 12, 14), 10), (dt.date(2026, 12, 15), 12), (dt.date(2026, 12, 21), 6)]
    assert weekly == [(MON, 14)]                              # (20 December has no snapshot of the day before)
    page = (tmp_path / "USAGE.md").read_text(encoding="utf-8")
    for said in ("# IEUStudia usage", "| 2026-W51 | 14 | 3 | 4 |", "Asked a question in a chat", "Copies, not people",
                 "| on 2026-12-21, every version (`active.txt`) | 6 |", "Copies older than 5.0",
                 "releases/tag/counts",
                 "one student with IEUStudia on two\n  PCs is 2", "The maker's own copy counts", "bots", "usage.svg"):
        assert said in page, said
    assert "—" not in page
    svg = ET.fromstring((tmp_path / "usage.svg").read_text(encoding="utf-8"))
    assert svg.tag.endswith("svg") and len(svg.findall(".//{http://www.w3.org/2000/svg}path")) == 2


def test_the_snapshot_page_before_two_days():
    snap = _script("usage_snapshot")
    history = {dt.date(2026, 12, 15): snap.snapshot(rel(0, 0, 0, 0))}
    assert "Not enough days yet" in snap.svg(history)
    page = snap.markdown(history)
    assert "| on 2026-12-15 | - |" in page
    assert "## Kind of graphics, month by month" in page and "Not known yet." in page.split("## Kind of graphics", 1)[1]


def test_the_page_and_the_script_show_the_kind_of_pc_a_month(tmp_path, capsys, monkeypatch):
    """Each copy downloads one dev-<kind>.txt a month: a month's are its copies, split by kind."""
    snap, mod = _script("usage_snapshot"), _script("usage")
    assert snap.devices() == list(usage.DEVICES)
    first = {"nvidia": 1, "cpu-intel": 2, "cpu-amd": 1}
    now = {"nvidia": 1, "cpu-intel": 3, "cpu-amd": 1, "mac": 1}
    snap.run(rel(0, 0, 0, 0), tmp_path, dt.date(2026, 11, 30))       # the day before December
    snap.run(rel(5, 5, 5, 1, devices=first), tmp_path, dt.date(2026, 12, 1))
    snap.run(rel(9, 6, 6, 1, devices=now), tmp_path, dt.date(2026, 12, 2))
    f = snap.figures(snap.read_csv((tmp_path / "data" / "usage.csv").read_text(encoding="utf-8")))
    assert f["devices"] == {"nvidia": 1, "cpu-nvidia": 0, "cpu-amd": 1, "cpu-intel": 3, "cpu-other": 0, "mac": 1}
    assert set(f["last_devices"].values()) == {None}                  # (no snapshot from before November)
    assert snap.split(f["devices"])["cpu-intel"] == (3, 50) and snap.split({"mac": 0}) == {"mac": None}
    page = (tmp_path / "USAGE.md").read_text(encoding="utf-8")
    kinds = page.split("## Kind of graphics, month by month", 1)[1].split("\n## ", 1)[0]
    assert "| Kind of graphics | 2026-11 | 2026-12 (so far) |" in kinds
    assert "| Processor: Intel graphics | - | 3 (50%) |" in kinds and "| An NVIDIA card that can transcribe | - | 1 (17%) |" in kinds
    # (a card that can: also with Settings → Processor chosen, or before the NVIDIA libraries are downloaded)
    read = " ".join(page.split("## How to read this", 1)[1].split())
    assert "also when Settings has the processor transcribe or the NVIDIA libraries aren't downloaded yet" in read
    assert "| A Mac (Apple's graphics) | - | 1 (17%) |" in kinds and "| Processor: other or unknown graphics | - | 0 (0%) |" in kinds
    assert "Kind of graphics" in page.split("## How to read this", 1)[1] and "—" not in page
    monkeypatch.setattr(mod, "via_gh", lambda: rel(9, 6, 6, 1, devices=now))
    assert mod.main(["--csv", str(tmp_path / "data" / "usage.csv")]) == 0
    out = capsys.readouterr().out
    assert ("kind of PC, this month so far (2026-12): nvidia 1 (17%), cpu-nvidia 0 (0%), cpu-amd 1 (17%), "
            "cpu-intel 3 (50%), cpu-other 0 (0%), mac 1 (17%)") in out
    assert "kind of PC, last month (2026-11): not known" in out and "dev-cpu-intel.txt 3" in out


def test_a_missing_snapshot_shows_dash_not_a_wrong_week():
    """Without Sunday's snapshot, week 51 was read up to Saturday (too low) and week 52 got Sunday's downloads (too
    high, more copies than counted in that week)."""
    snap = _script("usage_snapshot")
    history = {d: snap.snapshot(rel(*c)) for d, c in [
        (dt.date(2026, 12, 13), (0, 0, 0, 0)), (dt.date(2026, 12, 19), (30, 10, 10, 2)),   # Saturday
        (dt.date(2026, 12, 21), (50, 25, 12, 2))]}                                          # Monday; no Sunday
    f = snap.figures(history)
    assert f["weeks"][1]["week"] == "2026-W51" and f["weeks"][1]["active"] is None
    assert f["week"] is None and f["last_week"] is None and f["day"] is None
    assert snap.series(history) == ([], [])
    history[dt.date(2026, 12, 20)] = snap.snapshot(rel(40, 12, 11, 2))
    f = snap.figures(history)
    assert (f["last_week"], f["week"], f["day"]) == (12, 13, 10)


def test_a_late_run_is_still_dated_by_the_day_it_is_for():
    snap = _script("usage_snapshot")
    utc = dt.timezone.utc
    assert snap.snapshot_day(dt.datetime(2026, 12, 15, 21, 17, tzinfo=utc)) == dt.date(2026, 12, 15)   # on time
    assert snap.snapshot_day(dt.datetime(2026, 12, 16, 2, 40, tzinfo=utc)) == dt.date(2026, 12, 15)    # hours late
    assert snap.snapshot_day(dt.datetime(2026, 12, 16, 21, 17, tzinfo=utc)) == dt.date(2026, 12, 16)   # the next


def test_usage_py_json_has_the_kept_days_too(tmp_path, capsys, monkeypatch):
    import json

    mod, snap = _script("usage"), _script("usage_snapshot")
    snap.run(rel(0, 0, 0, 0), tmp_path, dt.date(2026, 12, 13))
    snap.run(rel(4, 4, 4, 1), tmp_path, dt.date(2026, 12, 14))
    monkeypatch.setattr(mod, "via_gh", lambda: rel(4, 4, 4, 1))
    assert mod.main(["--json", "--csv", str(tmp_path / "data" / "usage.csv")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["counts"]["day.txt"] == 4 and out["history"]["day"] == 4 and out["releases"][0]["tag"] == "v5.0.0"


def test_usage_py_prints_the_usage_release_and_the_kept_days(tmp_path, capsys, monkeypatch):
    mod = _script("usage")
    releases = rel(5, 5, 5, 1, {"ask": 2}, active=5)
    assert [r["tag"] for r in mod.counts(releases)] == ["v5.0.0", "v5.0.1"]     # not the counts release
    assert mod.usage_totals(releases)["day.txt"] == 5 and mod.usage_totals([]) == {}
    snap = _script("usage_snapshot")
    snap.run(rel(0, 0, 0, 0), tmp_path, dt.date(2026, 12, 13))
    snap.run(rel(4, 4, 4, 1), tmp_path, dt.date(2026, 12, 14))
    snap.run(rel(9, 9, 9, 2), tmp_path, dt.date(2026, 12, 15))
    monkeypatch.setattr(mod, "via_gh", lambda: releases)
    assert mod.main(["--csv", str(tmp_path / "data" / "usage.csv")]) == 0
    out = capsys.readouterr().out
    assert "The counts release (totals so far): day.txt 5" in out
    assert "active copies on 2026-12-15: 5" in out and re.search(r"2026-W51\s+9\s+2", out)
