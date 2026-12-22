"""From 4.3.0 to this version: what a 4.3.0 copy does to find and install it, and what this version takes over from a
4.3.0 install (its update.json and app.json, the names the installer and Windows know it by).

4.3.0's own updater is read from the git tag v4.3.0 and run here against a pretend GitHub: it is the code students
have, so it is what has to find this release. Without the tag (a shallow checkout, as in CI) those tests are skipped."""

import datetime as dt
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

from studia import __version__, updates

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/mirzaisi/IEUStudia"
NEW = __version__
INSTALLER = b"MZ pretend installer of this version"


def _at_43(path: str) -> str:
    try:
        out = subprocess.run(["git", "show", f"v4.3.0:{path}"], cwd=ROOT, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        out = None
    if out is None or out.returncode != 0:
        pytest.skip("the git tag v4.3.0 isn't in this checkout")
    return out.stdout.decode("utf-8")


@pytest.fixture
def updater_43(monkeypatch):
    """updates.py as 4.3.0 has it, as a module of the studia package, believing it is 4.3.0 and installed."""
    src = _at_43("src/studia/updates.py")
    assert src.count("from . import __version__\n") == 1
    src = src.replace("from . import __version__\n", '__version__ = "4.3.0"\n')
    spec = importlib.util.spec_from_loader("studia._updates_430", loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "studia"
    monkeypatch.setitem(sys.modules, "studia._updates_430", mod)
    exec(compile(src, "updates.py@v4.3.0", "exec"), mod.__dict__)
    monkeypatch.setattr(mod, "installed", lambda: True)
    return mod


def _sums_as_release_yml_writes(names_and_bytes: dict[str, bytes]) -> str:
    """SHA256SUMS.txt as release.yml writes it: '"{0}  {1}" -f <lowercase hash>, <name>', Set-Content (CRLF)."""
    return "".join(f"{hashlib.sha256(b).hexdigest()}  {n}\r\n" for n, b in names_and_bytes.items())


ASSETS = (f"IEUStudia-Setup-{NEW}.exe", "IEUStudia-Setup.exe", f"IEUStudia-{NEW}-portable.zip", "SHA256SUMS.txt",
          "active.txt")


class GitHub:
    """GitHub as 4.3.0's updater sees it, with this version's release as release.yml makes it."""

    def __init__(self, api_status=200, api=None, latest_tag=f"v{NEW}"):
        self.api_status, self.latest_tag, self.asked = api_status, latest_tag, []
        self.api = api if api is not None else {
            "tag_name": f"v{NEW}", "html_url": f"{REPO}/releases/tag/v{NEW}", "body": "notes", "prerelease": False,
            "assets": [{"name": n, "browser_download_url": f"{REPO}/releases/download/v{NEW}/{n}"} for n in ASSETS]}
        self.sums = _sums_as_release_yml_writes({f"IEUStudia-Setup-{NEW}.exe": INSTALLER,
                                                 "IEUStudia-Setup.exe": INSTALLER,
                                                 f"IEUStudia-{NEW}-portable.zip": b"zip"})

    def get(self, url, **kw):
        self.asked.append(url)
        if "api.github.com" in url:
            return types.SimpleNamespace(status_code=self.api_status, json=lambda: self.api, headers={})
        if url.endswith("/releases/latest"):
            return types.SimpleNamespace(status_code=302, headers={"Location": f"{REPO}/releases/tag/{self.latest_tag}"})
        if url.endswith("SHA256SUMS.txt"):
            return types.SimpleNamespace(status_code=200, text=self.sums, raise_for_status=lambda: None)
        raise AssertionError(url)


# ----------------------------------------------------------------------------- 4.3.0 finds this version
def test_43_finds_this_release_and_its_installer_from_the_api(updater_43):
    assert updater_43.newer(NEW) and updater_43.newer(NEW, "4.3.0") and not updater_43.newer("4.3.0")
    st = updater_43.check(force=True, session=GitHub())
    assert st["available"] and st["version"] == NEW and st["can_install"] and not st["error"]
    latest = updater_43._load()["latest"]
    assert latest["installer"].endswith(f"/v{NEW}/IEUStudia-Setup-{NEW}.exe") and latest["sums"].endswith("SHA256SUMS.txt")


def test_43_finds_it_without_the_api_too(updater_43):
    st = updater_43.check(force=True, session=GitHub(api_status=403))       # the API's hourly limit, shared
    assert st["available"] and st["version"] == NEW and st["can_install"]


def test_43_checks_the_installer_against_the_sums_release_yml_writes(updater_43, monkeypatch):
    from studia import httpdl

    site = GitHub()
    monkeypatch.setattr(updater_43, "_session", lambda: site)
    monkeypatch.setattr(updater_43, "_room_for_update", lambda: None)
    updater_43.check(force=True, session=site)

    def fake_download(url, dest, **kw):
        dest.write_bytes(INSTALLER)
        return dest

    monkeypatch.setattr(httpdl, "download", fake_download)
    path = updater_43.download()
    assert path.name == f"IEUStudia-Setup-{NEW}.exe" and path.read_bytes() == INSTALLER
    # and run_installer's name pattern takes this version's number from that name (its attempt, its log)
    assert re.match(r"IEUStudia-Setup-(.+?)\.exe$", path.name).group(1) == NEW


@pytest.mark.parametrize("tag", ["counts", "usage"])
def test_43_never_takes_the_counts_release_or_the_usage_branch_for_a_version(updater_43, tag):
    """GitHub never calls a prerelease the latest; were it ever to, or the "latest" link to point at the counts, 4.3.0
    finds no version number in the tag and installs nothing (no installer, no "available")."""
    api = {"tag_name": tag, "html_url": f"{REPO}/releases/tag/{tag}", "body": "", "prerelease": True,
           "assets": [{"name": "day.txt", "browser_download_url": f"{REPO}/releases/download/{tag}/day.txt"}]}
    for site in (GitHub(api=api), GitHub(api_status=403, latest_tag=tag)):
        st = updater_43.check(force=True, session=site)
        assert not st["available"] and not st["can_install"] and st["error"]


# ----------------------------------------------------------------------------- the release build makes what 4.3.0 asks for
def test_release_yml_and_the_installer_make_the_files_43_looks_for():
    yml = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    iss = (ROOT / "packaging" / "IEUStudia.iss").read_text(encoding="utf-8")
    assert "OutputBaseFilename=IEUStudia-Setup-{#AppVersion}" in iss          # IEUStudia-Setup-<version>.exe
    assert '"/DAppVersion=$version"' in yml
    assert '-ne "v$version"' in yml                                          # the tag is v<__version__>
    # each file in SHA256SUMS.txt as "<lowercase sha256>  <name>", the versioned installer among them
    assert '"{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name' in yml
    assert '$_.Name -like "IEUStudia-*$version*"' in yml
    attached = yml.split("files: |", 1)[1]
    for f in ("build/installer/IEUStudia-Setup-*.exe", "build/installer/SHA256SUMS.txt", "build/installer/active.txt"):
        assert f in attached
    assert 'tags: ["v*"]' in yml                                             # (the "counts" tag builds nothing)
    assert re.fullmatch(r"\d+\.\d+\.\d+", NEW) and updates._parse(NEW) > updates._parse("4.3.0")


def test_the_counts_release_is_made_a_prerelease_never_the_latest():
    yml = (ROOT / ".github" / "workflows" / "usage.yml").read_text(encoding="utf-8")
    make = next(line for line in yml.splitlines() if "gh release create" in line)
    assert "--prerelease" in make and "--latest=false" in make
    assert not re.match(r"v\d", "counts")                                    # never a v* tag (release.yml)


# ----------------------------------------------------------------------------- this version takes over 4.3.0's files
def _today() -> str:
    return dt.date.today().isoformat()


def test_update_json_from_43_after_the_update(monkeypatch):
    """update.json as 4.3.0 leaves it when it starts the installer: no failed update said, "What's new" once, and the
    day's count it already sent isn't sent again by this version on the same day."""
    from studia import appconfig

    state = {"ran": "4.3.0", "tried_at": 1.0, "checked_at": 1.0, "error": "", "counted_on": _today(),
             "latest": {"version": NEW, "tag": f"v{NEW}", "notes": "n", "page": f"{REPO}/releases/tag/v{NEW}",
                        "installer": f"{REPO}/releases/download/v{NEW}/IEUStudia-Setup-{NEW}.exe",
                        "sums": f"{REPO}/releases/download/v{NEW}/SHA256SUMS.txt"},
             "attempt": {"version": NEW, "at": 1.0}, "told": NEW}
    updates._state_file().write_text(json.dumps(state, indent=2), encoding="utf-8")
    st = updates.status()
    assert not st["available"] and "failed" not in st and st.get("state") != "error" and st["current"] == NEW
    assert updates.note_version() == "4.3.0" and updates.note_version() == ""
    assert "attempt" not in updates._load()
    appconfig.update({"terms_accepted": "2026-11-01", "usage_counts": True})

    class NoNet:
        def get(self, url, **kw):
            raise AssertionError(f"counted twice on one day: {url}")

    assert updates.count_in(NoNet()) is False
    assert updates.tell_once(NEW) is False                                   # 4.3.0's helper already told it


def test_app_json_from_43_counts_nothing_before_the_note_and_respects_an_update_check_turned_off():
    from studia import appconfig, usage
    from studia.api import Api

    old = {"onboarded": True, "terms_accepted": "2026-10-01", "ai_provider": "", "codex_model": "", "local_model": "",
           "tray": True, "start_with_windows": True, "notify_recordings": True, "notify_announcements": True,
           "notify_materials": True, "notify_reminders": True, "sync_minutes": 30, "check_updates": False,
           "pending_downloads": [], "language": "", "version": 1}
    appconfig._path().write_text(json.dumps(old), encoding="utf-8")
    cfg = appconfig.load()
    assert cfg.onboarded and cfg.tray and cfg.start_with_windows and not cfg.check_updates and cfg.sync_minutes == 30
    assert cfg.usage_notice == "" and not usage.allowed(cfg)
    assert Api._usage_note() == ""                       # update check off in 4.3.0 (and with it its count): stays off
    assert not appconfig.load().usage_counts


# ----------------------------------------------------------------------------- the names Windows and the installer know
def test_names_the_installer_and_windows_know(monkeypatch):
    from studia import launch, secrets_store

    iss = (ROOT / "packaging" / "IEUStudia.iss").read_text(encoding="utf-8")
    assert "AppId={{8E1B7D57-5C2A-4F07-9E33-3C9A1D2B7F11}" in iss              # 5.0 installs over 4.3, not beside it
    assert r"DefaultDirName={localappdata}\Programs\IEUStudia" in iss
    assert "PrivilegesRequired=lowest" in iss
    assert "RegDeleteValue(HKCU, 'Software\\Microsoft\\Windows\\CurrentVersion\\Run', 'IEUStudia')" in iss
    assert "FindWindowByClassName('IEUStudiaTray')" in iss
    assert launch.RUN_VALUE == "IEUStudia"
    assert secrets_store._ENTROPY == b"LectureScribe/secrets/v1"            # secrets.bin of 4.3 (and earlier) opens
    tray_now = (ROOT / "src" / "studia" / "tray.py").read_text(encoding="utf-8")
    assert 'class_name: str = "IEUStudiaTray"' in tray_now
    if sys.platform == "win32":
        from studia import winutil

        monkeypatch.delenv("STUDIA_HOME", raising=False)
        assert f"AppMutex={winutil.instance_name()}" in iss                 # Setup waits for the window to close


def test_the_same_names_as_43(monkeypatch):
    assert 'RUN_VALUE = "IEUStudia"' in _at_43("src/studia/launch.py")
    assert 'b"LectureScribe/secrets/v1"' in _at_43("src/studia/secrets_store.py")
    assert 'class_name: str = "IEUStudiaTray"' in _at_43("src/studia/tray.py")
    assert 'storage_path=str(app_dir() / "webview")' in _at_43("src/studia/app.py")    # the window's own storage
    assert 'storage_path=str(app_dir() / "webview")' in (ROOT / "src" / "studia" / "app.py").read_text(encoding="utf-8")
    if sys.platform == "win32":
        from studia import winutil

        monkeypatch.delenv("STUDIA_HOME", raising=False)
        name = winutil.instance_name()                                      # 5.0 sees a running 4.3 (and back)
        assert '"' + name.replace("\\", "\\\\") + '"' in _at_43("src/studia/winutil.py")