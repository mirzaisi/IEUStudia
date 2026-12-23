"""5.0, first start (r3-app): what the real app's first start showed (private first-start-check, 15 Dec).

- From source or with STUDIA_HOME, Start with Windows is never read, written or deleted: the setup's Background step
  wrote HKCU Run with the checkout's pythonw (a helper on the real data folder at the next sign-in), and turned off it
  deleted the installed app's entry. Proven here with a stand-in winreg that records every call.
- An app.json saved with a BOM (by hand, in Notepad or PowerShell) no longer resets every app setting.
- No "earlier name: skipped" log line on every STUDIA_HOME start.
- The version is 5.0.0 everywhere it is written."""

import json
import logging
import re
import sys
import types
from pathlib import Path

import pytest

import studia
from studia import appconfig, launch, osutil

ROOT = Path(__file__).resolve().parents[1]


class _Winreg(types.ModuleType):
    """winreg as a recorder: every call is noted; there is no Run entry."""

    HKEY_CURRENT_USER = 1
    REG_SZ = 1
    REG_BINARY = 3
    KEY_QUERY_VALUE = KEY_SET_VALUE = KEY_ALL_ACCESS = 0

    def __init__(self):
        super().__init__("winreg")
        self.calls = []

    def _key(self, name, *args):
        self.calls.append((name, args))
        if name == "OpenKey":
            raise FileNotFoundError(2, "no such key")
        return _Ctx()

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kw: self._key(name, *args)


class _Ctx:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def pc_run_key(monkeypatch):
    """The PC's own Run key (conftest moves it to a test key), with winreg a recorder: a write would only be noted."""
    fake = _Winreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(launch, "RUN_KEY", launch._PC_RUN_KEY)
    monkeypatch.setattr(launch, "APPROVED_KEY", r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run")
    monkeypatch.setattr(osutil, "WINDOWS", True)
    return fake


@pytest.mark.parametrize("mode", ["studia_home", "source", "source_with_home"])
def test_from_source_or_a_test_home_the_run_entry_is_never_touched(pc_run_key, monkeypatch, mode):
    from studia import agent
    from studia.api import Api
    from studia.services import Services

    monkeypatch.setattr(sys, "frozen", mode == "studia_home", raising=False)
    if mode == "source":
        monkeypatch.delenv("STUDIA_HOME")
    assert not launch.startup_here()
    assert launch.set_startup(True) is False             # not done: it isn't this copy's
    assert launch.set_startup(False) is True             # (nothing to turn off here)
    assert launch.startup_enabled() is False
    launch.refresh_startup()
    if mode != "source":                                 # (the app's settings need its own data folder)
        monkeypatch.setattr(agent, "ensure_running", lambda: True)
        monkeypatch.setattr(agent, "running", lambda: True)
        api = Api(Services())
        monkeypatch.setattr(api, "_system_info", lambda: None)
        r = api.app_config({"tray": True, "start_with_windows": True})        # the Background step's Continue
        assert r["ok"] and r["startup"] is False and r["startup_here"] is False
        r = api.app_config({"tray": False})                                     # its switches off
        assert r["ok"] and r["startup_here"] is False
    assert pc_run_key.calls == []


def test_from_source_app_json_keeps_the_installed_apps_start_with_windows(pc_run_key, monkeypatch):
    """(review) The registry was left alone, but app.json, which the installed app also reads, was still written: the
    setup's Continue and "Turn them on" saved start_with_windows false, so the installed app's Settings said off
    while its Run entry still started it. Now only the copy that owns the entry changes that setting."""
    from studia import agent
    from studia.api import Api
    from studia.services import Services

    monkeypatch.setattr(sys, "frozen", True, raising=False)          # STUDIA_HOME set: as from a test home
    appconfig.update({"tray": True, "start_with_windows": True})     # as the installed app saved it
    monkeypatch.setattr(agent, "ensure_running", lambda: True)
    monkeypatch.setattr(agent, "running", lambda: True)
    api = Api(Services())
    monkeypatch.setattr(api, "_system_info", lambda: None)
    r = api.app_config({"tray": True, "start_with_windows": False, "notify_materials": True})
    assert r["ok"] and r["app"]["notify_materials"]
    assert appconfig.load().start_with_windows is True
    r = api.app_config({"start_with_windows": False})                # only that: nothing is changed
    assert r["ok"] and appconfig.load().start_with_windows is True
    assert pc_run_key.calls == []


def test_from_source_the_tray_neither_offers_nor_saves_start_with_windows(pc_run_key, monkeypatch):
    import threading

    from studia import agent

    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.delenv("STUDIA_HOME")
    monkeypatch.setattr(appconfig, "update", lambda patch: saved.append(patch))
    monkeypatch.setattr(agent, "ui_running", lambda: False)
    monkeypatch.setattr(agent, "confirm_stop", lambda: True)
    saved, stopped = [], []
    helper = types.SimpleNamespace(paused=False, asking=False, stop=threading.Event(), wake=threading.Event(),
                                   tray=types.SimpleNamespace(stop=lambda: stopped.append(1)))
    monkeypatch.setattr(sys.modules["studia.i18n"], "load_language", lambda: None)
    assert agent.CMD_STARTUP not in [c for c, *_ in agent.Helper._menu(helper)]
    agent.Helper._command(helper, agent.CMD_STARTUP)                 # (a menu opened before): nothing
    assert saved == []
    agent.Helper._command(helper, agent.CMD_QUIT)                    # off: the tray only
    assert saved == [{"tray": False}] and stopped == [1]
    assert pc_run_key.calls == []


def test_on_linux_a_test_home_never_writes_the_users_autostart(monkeypatch):
    """(review) On Linux STUDIA_HOME left ~/.config/autostart open: the checkout's helper at the next login. Only
    STUDIA_HOME counts there (IEUStudia only runs from source on Linux); a test's own XDG folder still may."""
    calls = []
    monkeypatch.setattr(osutil, "WINDOWS", False)
    monkeypatch.setitem(osutil.__dict__, "set_startup", lambda on, cmd=None: calls.append(on))   # (setitem: undone by deleting, so osutil keeps finding it through __getattr__ afterwards)
    monkeypatch.setitem(osutil.__dict__, "startup_enabled", lambda: calls.append("read") or True)
    if launch._PC_XDG:
        monkeypatch.setenv("XDG_CONFIG_HOME", launch._PC_XDG)
    else:
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert not launch.startup_here()
    assert launch.set_startup(True) is False and launch.set_startup(False) is True
    assert launch.startup_enabled() is False and calls == []
    monkeypatch.delenv("STUDIA_HOME")                                 # from source, the user's own run: as before
    assert launch.startup_here() and launch.set_startup(True) and calls == [True]


def test_the_setup_is_told_start_with_windows_is_not_this_copys(monkeypatch):
    from studia.api import Api
    from studia.services import Services

    monkeypatch.setattr(osutil, "WINDOWS", True)
    monkeypatch.setattr(launch, "RUN_KEY", launch._PC_RUN_KEY)       # (startup_here is asked only; nothing is written)
    monkeypatch.setattr(launch, "startup_enabled", lambda: False)
    api = Api(Services())
    assert api.setup_state()["startup_here"] is False
    assert api.get_bootstrap()["startup_here"] is False


def test_a_release_still_writes_its_run_entry(pc_run_key, monkeypatch):
    """(the guard is not always on: an installed copy without STUDIA_HOME changes it as before)"""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.delenv("STUDIA_HOME")
    assert launch.startup_here()
    launch.set_startup(True)
    assert [c for c, _ in pc_run_key.calls][:2] == ["CreateKey", "SetValueEx"]


def test_an_app_json_with_a_bom_keeps_every_setting():
    p = appconfig._path()
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps({"onboarded": True, "terms_accepted": "2026-12-15", "ai_provider": "chatgpt", "language": "tr"})
    p.write_bytes(b"\xef\xbb\xbf" + body.encode("utf-8"))           # as PowerShell 5.1 and Notepad may save it
    cfg = appconfig.load()
    assert cfg.onboarded and cfg.terms_accepted == "2026-12-15" and cfg.ai_provider == "chatgpt" and cfg.language == "tr"
    appconfig.update({"tray": True})                                # the next save keeps them too
    again = appconfig.load()
    assert again.onboarded and again.ai_provider == "chatgpt" and again.tray


def test_settings_json_with_a_bom_is_read():
    from studia import config

    p = config.settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps({"model": "small"}).encode("utf-8"))
    assert config.load_settings().model == "small"


def test_the_earlier_names_move_is_logged_only_when_something_happened(caplog):
    from studia import app

    with caplog.at_level(logging.INFO, logger="studia"):
        app.say_legacy_move("skipped")                  # every STUDIA_HOME start
        app.say_legacy_move("none")
        assert "earlier name" not in caplog.text
        app.say_legacy_move("moved")
    assert "Data folder of the app's earlier name: moved" in caplog.text


def test_the_version_is_the_same_everywhere():
    assert studia.__version__ == "5.3.1"
    assert re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1) == "5.3.1"
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    assert re.search(r'name = "studia"\nversion = "([^"]+)"', lock).group(1) == "5.3.1"
