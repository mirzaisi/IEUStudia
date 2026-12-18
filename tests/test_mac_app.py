"""IEUStudia.app on a Mac (the release's .dmg, packaging/IEUStudia-mac.spec and .github/workflows/mac.yml), checked on
any system with a stand-in ``sys``: it counts as an installed copy (update checks, the anonymous counts), a run from
source still never does, and its update is the new .dmg, opened in the Finder for the student to drag over the old app,
never a Windows installer."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import types

import pytest

from studia import i18n, launch, updates, usage

APP_EXE = "/Applications/IEUStudia.app/Contents/MacOS/IEUStudia"
DMG = b"pretend disk image of 9.9.0"
DMG_SUM = f"{hashlib.sha256(DMG).hexdigest()}  IEUStudia-9.9.0-mac.dmg\n"
BASE = "https://github.com/mirzaisi/IEUStudia/releases/download/v9.9.0"
NAMES = ("IEUStudia-Setup-9.9.0.exe", "SHA256SUMS.txt", "IEUStudia-9.9.0-mac.dmg", "IEUStudia-9.9.0-mac.dmg.sha256")
API_ANSWER = {"tag_name": "v9.9.0", "html_url": "https://github.com/mirzaisi/IEUStudia/releases/tag/v9.9.0",
              "body": "New", "assets": [{"name": n, "browser_download_url": f"{BASE}/{n}"} for n in NAMES]}


class Site:
    """GitHub as the updater sees it (the API, or only the "latest" redirect) and the .dmg's checksum file."""

    def __init__(self, api_status=200, sums=DMG_SUM, missing=()):
        self.api_status, self.sums, self.asked, self.missing, self.headed = api_status, sums, [], missing, []

    def head(self, url, **kw):
        """Is a release file there (the 403 fallback asks before it offers the .dmg)? ``missing``: not yet."""
        assert kw.get("allow_redirects") and kw.get("timeout")
        self.headed.append(url)
        return types.SimpleNamespace(status_code=404 if url.rsplit("/", 1)[-1] in self.missing else 200)

    def get(self, url, **kw):
        self.asked.append(url)
        if "api.github.com" in url:
            return types.SimpleNamespace(status_code=self.api_status, json=lambda: API_ANSWER, headers={})
        if url.endswith("/releases/latest"):
            return types.SimpleNamespace(status_code=302, headers={"Location": "https://github.com/mirzaisi/IEUStudia/releases/tag/v9.9.0"})
        if url.endswith(".sha256"):
            return types.SimpleNamespace(status_code=200, text=self.sums, raise_for_status=lambda: None)
        raise AssertionError(url)


def _as(monkeypatch, platform="darwin", frozen=True, exe=APP_EXE):
    """updates.py as it runs somewhere else: a Mac's app, a run from source, Windows..."""
    fake = types.SimpleNamespace(platform=platform, executable=exe)
    if frozen:
        fake.frozen = True
    monkeypatch.setattr(updates, "sys", fake)


@pytest.fixture
def mac_app(monkeypatch):
    _as(monkeypatch)


# ------------------------------------------------------------------ which copy this is
def test_the_mac_app_is_an_installed_copy(mac_app):
    assert updates.mac_app() and updates.installed()


@pytest.mark.parametrize("platform, frozen, exe", [
    ("darwin", False, "/Users/me/IEUStudia/.venv/bin/python3"),               # from source on a Mac
    ("darwin", True, "/Users/me/dist/IEUStudia/IEUStudia"),                   # a bare build folder, not an app
    ("linux", True, "/opt/IEUStudia.app/Contents/MacOS/IEUStudia"),          # not a Mac
    ("win32", True, r"C:\Users\me\Downloads\IEUStudia\IEUStudia.exe"),       # Windows' portable zip
])
def test_other_copies_are_not_the_mac_app(monkeypatch, platform, frozen, exe):
    _as(monkeypatch, platform, frozen, exe)
    assert not updates.mac_app() and not updates.installed()


def test_an_installed_windows_copy_is_still_one(monkeypatch, tmp_path):
    exe = tmp_path / "IEUStudia.exe"
    (tmp_path / "unins000.exe").write_bytes(b"x")
    _as(monkeypatch, "win32", True, str(exe))
    assert updates.installed() and not updates.mac_app()
    assert updates.update_files("9.9.0") == ("IEUStudia-Setup-9.9.0.exe", "SHA256SUMS.txt")


def test_the_mac_app_counts_and_a_run_from_source_never_does(monkeypatch, mac_app):
    """The anonymous counts (usage.here): IEUStudia.app counts like an installed Windows copy; a test home never."""
    assert not usage.here()                                   # (the tests' STUDIA_HOME)
    home = os.environ["STUDIA_HOME"]
    try:                                                      # (here() only reads it: nothing else runs meanwhile)
        os.environ["STUDIA_HOME"] = ""
        counted = usage.here()
        _as(monkeypatch, "darwin", False, "/Users/me/IEUStudia/.venv/bin/python3")
        from_source = usage.here()
    finally:
        os.environ["STUDIA_HOME"] = home
    assert counted and not from_source


def test_the_mac_app_starts_its_helper_from_inside_the_app(monkeypatch):
    """The background helper and a restart run the app's own executable (no python, no -m)."""
    monkeypatch.setattr(launch, "sys", types.SimpleNamespace(frozen=True, executable=APP_EXE, platform="darwin"))
    assert launch.app_command("--agent") == [APP_EXE, "--agent"]


def test_the_mac_app_finds_programs_where_terminal_would():
    """Started from the Finder, an app gets only macOS's own folders on PATH: Homebrew's (npm's Codex CLI and the
    Node.js it needs) and ~/.local/bin (Claude Code) come after them, once."""
    from studia import macutil

    home_bin = os.path.expanduser("~/.local/bin")
    got = macutil.usual_path(os.pathsep.join(["/usr/bin", "/bin", "/usr/local/bin"])).split(os.pathsep)
    assert got == ["/usr/bin", "/bin", "/usr/local/bin", "/opt/homebrew/bin", "/opt/homebrew/sbin", home_bin]
    assert macutil.usual_path("").split(os.pathsep)[0] == "/opt/homebrew/bin"


@pytest.mark.parametrize("mac, frozen, widened", [(True, True, True), (True, False, False), (False, True, False)])
def test_only_the_mac_app_widens_its_path(monkeypatch, mac, frozen, widened):
    import sys

    from studia import app

    monkeypatch.setattr(app, "MAC", mac)
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(app, "_unblock_bundle", lambda: [])
    monkeypatch.setattr(app, "_selftest", lambda out: 0)
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", "/bin"]))
    with pytest.raises(SystemExit):
        app.main(["--selftest"])
    assert ("/opt/homebrew/bin" in os.environ["PATH"].split(os.pathsep)) is widened


# ------------------------------------------------------------------ looking for a new version
@pytest.mark.parametrize("api_status", [200, 403])                           # 403: GitHub's hourly limit, shared
def test_a_mac_looks_for_the_new_dmg_not_the_windows_installer(mac_app, api_status):
    st = updates.check(force=True, session=Site(api_status=api_status))
    assert st["available"] and st["can_install"] and st["mac"]
    latest = json.loads(updates._state_file().read_text(encoding="utf-8"))["latest"]
    assert latest["installer"] == f"{BASE}/IEUStudia-9.9.0-mac.dmg"
    assert latest["sums"] == f"{BASE}/IEUStudia-9.9.0-mac.dmg.sha256"


@pytest.mark.parametrize("missing", [("IEUStudia-9.9.0-mac.dmg", "IEUStudia-9.9.0-mac.dmg.sha256"),
                                     ("IEUStudia-9.9.0-mac.dmg",), ("IEUStudia-9.9.0-mac.dmg.sha256",)])
def test_a_rate_limited_look_offers_the_dmg_only_once_it_is_there(mac_app, missing):
    """GitHub's API said no (403): the files' addresses come from the tag alone, and mac.yml adds the .dmg later (or
    never, if the Mac build fails): until both are there, no Update button, and no error either."""
    site = Site(api_status=403, missing=missing)
    st = updates.check(force=True, session=site)
    assert st["available"] and not st["can_install"] and not st["error"]
    assert f"{BASE}/IEUStudia-9.9.0-mac.dmg" in site.headed or f"{BASE}/IEUStudia-9.9.0-mac.dmg.sha256" in site.headed
    latest = json.loads(updates._state_file().read_text(encoding="utf-8"))["latest"]
    assert latest["installer"] == "" and latest["sums"] == ""


def test_a_rate_limited_look_that_cannot_ask_offers_no_dmg(mac_app):
    class Offline(Site):
        def head(self, url, **kw):
            raise OSError("no network")

    st = updates.check(force=True, session=Offline(api_status=403))
    assert st["available"] and not st["can_install"] and not st["error"]


def test_a_rate_limited_look_on_windows_asks_nothing_more(monkeypatch, tmp_path):
    """Windows' installer is uploaded with the release itself (release.yml): the fallback stays as it was."""
    (tmp_path / "unins000.exe").write_bytes(b"x")
    _as(monkeypatch, "win32", True, str(tmp_path / "IEUStudia.exe"))
    site = Site(api_status=403, missing=NAMES)
    st = updates.check(force=True, session=site)
    assert st["available"] and st["can_install"] and site.headed == []
    latest = json.loads(updates._state_file().read_text(encoding="utf-8"))["latest"]
    assert latest["installer"] == f"{BASE}/IEUStudia-Setup-9.9.0.exe"


def test_a_release_without_a_dmg_yet_offers_only_its_page(mac_app):
    """mac.yml adds the .dmg a little after release.yml makes the release: until then the Update button stays away
    (the release page is still offered)."""
    API_ANSWER_NO_DMG = {**API_ANSWER, "assets": [a for a in API_ANSWER["assets"] if "mac" not in a["name"]]}

    class NoDmg(Site):
        def get(self, url, **kw):
            if "api.github.com" in url:
                return types.SimpleNamespace(status_code=200, json=lambda: API_ANSWER_NO_DMG, headers={})
            return super().get(url, **kw)

    st = updates.check(force=True, session=NoDmg())
    assert st["available"] and not st["can_install"] and st["page"].endswith("/tag/v9.9.0")


def test_the_dmg_is_used_only_when_its_checksum_matches(monkeypatch, mac_app):
    from studia import httpdl

    monkeypatch.setattr(updates, "_session", lambda: Site())
    updates.check(force=True, session=Site())

    def fake_download(url, dest, **kw):
        dest.write_bytes(fake_download.payload)
        return dest

    monkeypatch.setattr(httpdl, "download", fake_download)
    fake_download.payload = DMG
    path = updates.download()
    assert path.name == "IEUStudia-9.9.0-mac.dmg" and path.read_bytes() == DMG
    fake_download.payload = b"something else"
    with pytest.raises(RuntimeError, match="checksum doesn't match") as failed:
        updates.download()
    assert not path.exists()
    assert "disk image" in str(failed.value) and "installer" not in str(failed.value)


@pytest.mark.parametrize("exe, stopped", [
    ("/Volumes/IEUStudia/IEUStudia.app/Contents/MacOS/IEUStudia", True),               # run from the .dmg itself
    ("/private/var/folders/x/T/AppTranslocation/1A2B/d/IEUStudia.app/Contents/MacOS/IEUStudia", True),
    (APP_EXE, False),
])
def test_a_copy_not_in_applications_says_to_move_it_first(monkeypatch, exe, stopped):
    """Run from the mounted .dmg or from App Translocation, its free space would be the read-only image's: the update
    says to drag IEUStudia to Applications first, not to free up space."""
    import shutil as sh

    _as(monkeypatch, exe=exe)
    updates.check(force=True, session=Site())
    monkeypatch.setattr(updates, "_session", lambda: Site())
    monkeypatch.setattr(sh, "disk_usage", lambda p: types.SimpleNamespace(free=0))   # a read-only image: no room
    with pytest.raises(RuntimeError) as failed:
        updates.download()
    said = str(failed.value)
    assert updates.not_in_place() is stopped
    if stopped:
        assert "Applications" in said and "free" not in said.lower()
    else:
        assert "free disk space" in said


# ------------------------------------------------------------------ updating
class _Mac:
    """``open`` and ``osascript`` as the update runs them; ``opens``: how ``open`` ends."""

    def __init__(self, opens=0, ps=""):
        self.opens, self.ran, self.started, self.ps, self.listed = opens, [], [], ps, []

    def run(self, cmd, **kw):
        if cmd[0] == "ps":                                          # the process list (the helper is stopped first)
            self.listed.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, self.ps, "")
        self.ran.append(cmd)
        if isinstance(self.opens, BaseException):
            raise self.opens
        return subprocess.CompletedProcess(cmd, self.opens, "", "no such file" if self.opens else "")

    def popen(self, cmd, **kw):
        self.started.append(cmd)
        return types.SimpleNamespace()


def test_a_mac_update_opens_the_dmg_and_says_to_drag_the_app(monkeypatch, tmp_path, mac_app):
    mac = _Mac()
    monkeypatch.setattr(updates.subprocess, "run", mac.run)
    monkeypatch.setattr(updates.subprocess, "Popen", mac.popen)
    dmg = tmp_path / "IEUStudia-9.9.0-mac.dmg"
    assert updates.run_installer(dmg) is True
    assert mac.ran == [["open", str(dmg)]]                          # the Finder mounts it and shows its window
    assert len(mac.started) == 1 and mac.started[0][:2] == ["osascript", "-e"]
    assert "Drag IEUStudia onto Applications" in mac.started[0][2] and "Replace" in mac.started[0][2]
    assert not any(str(c).startswith("/SILENT") for cmd in mac.ran + mac.started for c in cmd)   # never Inno Setup


def test_a_mac_update_stops_only_this_app_s_own_helper_first(monkeypatch, tmp_path, mac_app):
    """The background helper (IEUStudia --agent) would keep the old app in use (the Finder can refuse Replace): it is
    stopped before the .dmg opens; other programs, another app with a similar name and this process never are."""
    import signal

    me = os.getpid()
    ps = "\n".join([
        f"  {me} {APP_EXE}",                                                     # this process
        f"  501 {APP_EXE} --agent --at-login",                                   # the helper: stopped
        "  502 /Applications/Safari.app/Contents/MacOS/Safari",
        f"  503 {APP_EXE}2 --agent",                                             # another app's executable
        f"  504 /usr/bin/python3 {APP_EXE} --agent",                              # only named in a command
        "  505 /Users/me/Downloads/IEUStudia.app/Contents/MacOS/IEUStudia --agent",   # another copy's helper
        "garbage line",
    ])
    mac = _Mac(ps=ps)
    monkeypatch.setattr(updates.subprocess, "run", mac.run)
    monkeypatch.setattr(updates.subprocess, "Popen", mac.popen)
    killed, gone = [], set()

    def fake_kill(pid, sig):
        if sig == 0:                                                # still there?
            if pid in gone:
                raise ProcessLookupError(pid)
            return
        assert not mac.ran, "the helper is stopped before the .dmg opens"
        killed.append((pid, sig))
        gone.add(pid)

    monkeypatch.setattr(updates.os, "kill", fake_kill)
    assert updates.run_installer(tmp_path / "IEUStudia-9.9.0-mac.dmg") is True
    assert killed == [(501, signal.SIGTERM)]
    assert mac.listed and mac.ran == [["open", str(tmp_path / "IEUStudia-9.9.0-mac.dmg")]]


def test_a_helper_that_does_not_end_when_asked_is_ended(monkeypatch, mac_app):
    import signal

    mac = _Mac(ps=f"501 {APP_EXE} --agent")
    monkeypatch.setattr(updates.subprocess, "run", mac.run)
    sent = []
    monkeypatch.setattr(updates.os, "kill", lambda pid, sig: sent.append((pid, sig)))
    updates._stop_own_helpers(wait_s=0.2)
    assert sent[0] == (501, signal.SIGTERM) and sent[-1] == (501, getattr(signal, "SIGKILL", signal.SIGTERM))


def test_no_process_is_stopped_off_a_mac(monkeypatch, tmp_path):
    (tmp_path / "unins000.exe").write_bytes(b"x")
    _as(monkeypatch, "win32", True, str(tmp_path / "IEUStudia.exe"))
    monkeypatch.setattr(updates.subprocess, "run", lambda *a, **k: pytest.fail("no process list on Windows"))
    assert updates._own_processes() == []


@pytest.mark.parametrize("opens", [1, OSError("no open"), subprocess.TimeoutExpired("open", 60)])
def test_a_dmg_the_finder_could_not_open_is_false(monkeypatch, tmp_path, mac_app, opens):
    mac = _Mac(opens)
    monkeypatch.setattr(updates.subprocess, "run", mac.run)
    monkeypatch.setattr(updates.subprocess, "Popen", mac.popen)
    assert updates.run_installer(tmp_path / "IEUStudia-9.9.0-mac.dmg") is False
    assert mac.started == []                                        # no "drag it" message for nothing to drag


def test_a_mac_update_not_dragged_in_is_said_the_mac_way_at_the_next_start(monkeypatch, tmp_path, mac_app):
    from studia import __version__

    updates.check(force=True, session=Site())
    updates.note_version()
    mac = _Mac()
    monkeypatch.setattr(updates.subprocess, "run", mac.run)
    monkeypatch.setattr(updates.subprocess, "Popen", mac.popen)
    assert updates.run_installer(tmp_path / "IEUStudia-9.9.0-mac.dmg")
    st = updates.status()                                           # the next start: the old app still runs
    assert st["failed"] == "9.9.0" and st["state"] == "error" and st["can_install"]
    assert "drag IEUStudia onto Applications" in st["error"] and __version__ in st["error"]
    assert "Windows" not in st["error"] and "antivirus" not in st["error"]


def test_old_dmgs_are_tidied(mac_app):
    d = updates._dir()
    for name in ("IEUStudia-1.0.0-mac.dmg", "IEUStudia-1.0.0-mac.dmg.part0", "IEUStudia-99.0.0-mac.dmg"):
        (d / name).write_bytes(b"x")
    updates.cleanup()
    assert sorted(p.name for p in d.iterdir()) == ["IEUStudia-99.0.0-mac.dmg"]


# ------------------------------------------------------------------ the build's self-test
def test_the_self_test_loads_the_speech_library_itself():
    """The self-test (mac.yml and release.yml run it on the build) asks CTranslate2's native library what this
    processor can run: an import alone would pass with a library that doesn't load."""
    from studia import app

    speech = app._speech_check()
    assert "int8" in speech["cpu"] or "float32" in speech["cpu"], speech


def test_the_self_test_of_the_mac_app_fails_when_it_doesn_t_know_it_is_one(tmp_path, monkeypatch):
    import importlib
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
    monkeypatch.setattr(app, "_speech_check", lambda: {"cpu": ["int8"]})
    monkeypatch.setattr(app, "MAC", True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    out = tmp_path / "selftest.json"
    _as(monkeypatch)                                          # IEUStudia.app/Contents/MacOS/IEUStudia
    assert app._selftest(str(out)) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["mac_app"]["app"] is True
    _as(monkeypatch, exe="/Users/me/dist/IEUStudia/IEUStudia")   # a bare build folder: its updates would go wrong
    assert app._selftest(str(out)) == 1
    monkeypatch.setattr(app, "_speech_check", lambda: {"why": "dlopen failed"})
    _as(monkeypatch)
    assert app._selftest(str(out)) == 1


# ------------------------------------------------------------------ the update dialog
@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_update_dialog_says_the_mac_steps(tmp_path):
    from test_update_page import SCRIPT, WEB

    head = SCRIPT.split("out.failed =")[0]
    script = tmp_path / "update-mac.js"
    script.write_text((head + """
boot({ current: "3.2.2", available: true, version: "3.3.0", can_install: true, error: "", mac: true });
window.__lsEvent({ type: "update", state: "installing", mac: true });
out.mac = els["#overlay"].innerHTML;
boot({ current: "3.2.2", available: true, version: "3.3.0", can_install: true, error: "", mac: false });
window.__lsEvent({ type: "update", state: "installing" });
out.windows = els["#overlay"].innerHTML;
console.log(JSON.stringify(out));
""") % {"web": json.dumps(WEB.as_posix())}, encoding="utf-8")
    run = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout.strip().splitlines()[-1])
    assert "Finder" in out["mac"] and "Applications" in out["mac"] and "restarts by itself" not in out["mac"]
    assert "restarts by itself" in out["windows"] and "Finder" not in out["windows"]


def test_the_mac_words_have_turkish():
    i18n.set_language("tr")
    try:
        for text in ("IEUStudia closes now and the new version opens in a Finder window. Drag IEUStudia onto "
                     "Applications, choose Replace, then open it again.",
                     "Drag IEUStudia onto Applications in the window that just opened, choose Replace, then open "
                     "IEUStudia again. Everything of yours stays.",
                     "IEUStudia couldn't open the update. The release page has the new version: download the .dmg "
                     "there and drag IEUStudia onto Applications.",
                     "{version} isn't in place yet, so you still have {current}. Press Update now again: in the window "
                     "that opens, drag IEUStudia onto Applications and choose Replace.",
                     "This IEUStudia runs from the disk image or from Downloads, so it can't be updated there. "
                     "Quit it, drag IEUStudia onto Applications, open it from Applications, then press Update now "
                     "again.",
                     "The downloaded disk image isn't the released file (its checksum doesn't match), so it wasn't "
                     "opened. Nothing changed; try again later."):
            assert i18n.t(text) != text, text
    finally:
        i18n.set_language("en")
