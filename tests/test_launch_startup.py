"""Start with Windows: IEUStudia reads Windows' own switch for it (Task Manager's Startup apps), turns that on again
when it is asked to in IEUStudia, and a registry write Windows or an antivirus refuses is said, never an error that
stops the setup's Background step ('[WinError 5]', and Continue did nothing)."""

import sys

import pytest

from studia import appconfig, launch

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the Windows Run key")
BASE = r"Software\IEUStudiaTests"


def _delete_tree(winreg, path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            subs = []
            i = 0
            while True:
                try:
                    subs.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
        for sub in subs:
            _delete_tree(winreg, path + "\\" + sub)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except OSError:
        pass


@pytest.fixture
def keys(monkeypatch):
    """The Run key and Windows' switches in a throwaway key (never the real ones)."""
    import winreg

    monkeypatch.setattr(launch, "RUN_KEY", BASE + r"\Run")
    monkeypatch.setattr(launch, "APPROVED_KEY", BASE + r"\StartupApproved\Run")
    yield winreg
    _delete_tree(winreg, BASE)


def _switch(winreg, first_byte):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, launch.APPROVED_KEY) as k:
        winreg.SetValueEx(k, launch.RUN_VALUE, 0, winreg.REG_BINARY, bytes([first_byte]) + bytes(11))


def test_a_test_without_its_own_key_never_reaches_the_pcs_run_entry():
    """Every test's start at login goes to a test key (conftest), so a test that forgets to move it (one written for
    another system, say) can't leave the PC starting the test's Python at sign-in."""
    import winreg

    real = r"Software\Microsoft\Windows\CurrentVersion\Run"
    assert launch.RUN_KEY.startswith(BASE) and launch.APPROVED_KEY.startswith(BASE)

    def stamp():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, real) as k:
            return winreg.QueryInfoKey(k)[2]

    before = stamp()
    assert launch.set_startup(True) is True and launch.startup_enabled()
    assert stamp() == before
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, launch.RUN_KEY) as k:
        assert winreg.QueryValueEx(k, launch.RUN_VALUE)[0]


def test_windows_own_startup_apps_switch_is_read_and_turned_on_again_when_asked(keys):
    winreg = keys
    assert launch.set_startup(True) is True and launch.startup_enabled()
    _switch(winreg, 3)                                   # turned off in Task Manager → Startup apps
    assert not launch.startup_enabled()                  # Windows skips it: not shown as on (the tray's tick, Settings)
    assert launch.set_startup(True) is True and launch.startup_enabled()   # asked for in IEUStudia: on in Windows too
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, launch.APPROVED_KEY) as k:
        with pytest.raises(FileNotFoundError):
            winreg.QueryValueEx(k, launch.RUN_VALUE)
    _switch(winreg, 2)                                   # on in Task Manager
    assert launch.startup_enabled()
    assert launch.set_startup(False) is True and not launch.startup_enabled()


def test_a_refused_registry_write_is_said_and_never_stops_the_setup(keys, monkeypatch):
    from studia import agent
    from studia.api import Api
    from studia.services import Services

    winreg = keys

    def refused(*args, **kwargs):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(winreg, "CreateKey", refused)
    assert launch.set_startup(True) is False             # no exception: logged, and False
    monkeypatch.setattr(agent, "ensure_running", lambda: True)
    monkeypatch.setattr(agent, "running", lambda: True)
    api = Api(Services())
    monkeypatch.setattr(api, "_system_info", lambda: None)
    r = api.app_config({"tray": True, "start_with_windows": True, "notify_materials": True})
    assert r["ok"] and r["startup"] is False                       # the page says what to do and goes on
    assert r["app"]["notify_materials"] and appconfig.load().notify_materials     # the rest is saved


def _run_value(winreg):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, launch.RUN_KEY) as k:
        return winreg.QueryValueEx(k, launch.RUN_VALUE)[0]


def _released(monkeypatch, tmp_path, cfg):
    """As a release runs: no STUDIA_HOME (the app folder in the test's own LOCALAPPDATA), with these app settings."""
    from studia import paths

    monkeypatch.delenv("STUDIA_HOME")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    paths._legacy_in_use.cache_clear()
    appconfig.save(cfg)


def test_the_run_entry_follows_a_portable_copy_in_a_new_folder(keys, monkeypatch, tmp_path):
    from studia import agent

    winreg = keys
    old = tmp_path / "IEUStudia-4.0.0-portable" / "IEUStudia.exe"
    new = tmp_path / "IEUStudia-4.1.0-portable" / "IEUStudia.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(old))
    assert launch.set_startup(True)                      # the set-up of the first copy
    _switch(winreg, 3)                                   # then turned off in Task Manager → Startup apps
    monkeypatch.setattr(agent, "running", lambda: True)  # (the old copy's helper may hold the lock)
    monkeypatch.setattr(sys, "executable", str(new))     # the new zip, in its own folder
    _released(monkeypatch, tmp_path, appconfig.AppConfig(tray=True, start_with_windows=True))
    agent.ensure_running()
    assert _run_value(winreg) == launch._quote([str(new), "--agent", "--at-login"])
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, launch.APPROVED_KEY) as k:
        assert winreg.QueryValueEx(k, launch.RUN_VALUE)[0][0] == 3      # the student's choice in Windows stays


@pytest.mark.parametrize("case", ["source", "studia_home", "off", "no_entry"])
def test_the_run_entry_is_left_alone(keys, monkeypatch, tmp_path, case):
    from studia import agent

    winreg = keys
    monkeypatch.setattr(sys, "frozen", case != "source", raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "a" / "IEUStudia.exe"))
    if case != "no_entry":
        assert launch.set_startup(True)
    before = _run_value(winreg) if case != "no_entry" else None
    cfg = appconfig.AppConfig(tray=True, start_with_windows=case != "off")
    monkeypatch.setattr(agent, "running", lambda: True)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "b" / "IEUStudia.exe"))
    if case == "studia_home":
        appconfig.save(cfg)
    else:
        _released(monkeypatch, tmp_path, cfg)
    agent.ensure_running()
    if case == "no_entry":
        with pytest.raises(OSError):
            _run_value(winreg)
    else:
        assert _run_value(winreg) == before
