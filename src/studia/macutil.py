"""macOS counterparts of :mod:`winutil` and :mod:`tray` (picked by :mod:`osutil`).

Most of :mod:`linuxutil` works on a Mac as it is (the ``flock`` single-instance lock, pywebview's window calls), so
this module takes its names from there and replaces what a Mac does its own way: ``open`` for files and links,
``pbcopy`` for the clipboard, ``osascript`` for message boxes and notifications, ``caffeinate`` to keep the Mac
awake, ``pgrep`` for a process's children. What macOS has but this module doesn't do yet stays off rather than
half-working: there is no icon in the menu bar and no start at login (a LaunchAgent) until the background helper
gets its own Mac version, so the checks run without an icon and only their notifications show.
"""

from __future__ import annotations

import atexit
import contextlib
import logging
import os
import shlex
import signal
import subprocess
import threading
import weakref
from pathlib import Path
from typing import Any, Callable, Optional

from . import linuxutil
from .i18n import t

log = logging.getLogger("studia")
ICON = linuxutil.ICON
EDGE = Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")
MB_OKCANCEL, MB_YESNO = linuxutil.MB_OKCANCEL, linuxutil.MB_YESNO
MB_ICONERROR, MB_ICONWARNING = linuxutil.MB_ICONERROR, linuxutil.MB_ICONWARNING
IDOK, IDCANCEL, IDYES, IDNO = linuxutil.IDOK, linuxutil.IDCANCEL, linuxutil.IDYES, linuxutil.IDNO


def __getattr__(name: str) -> Any:
    """Every name this module doesn't replace is :mod:`linuxutil`'s (the same on a Mac)."""
    if name.startswith("__"):
        raise AttributeError(name)
    return getattr(linuxutil, name)


def _run(cmd: list[str], timeout: float = 10, **kw: Any) -> Optional[subprocess.CompletedProcess]:
    """A command's result, or None when it couldn't be asked (no such tool, a timeout, or anything else that went
    wrong starting it): every caller reads None as "couldn't ask" and goes on with its safe answer."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
    except Exception:
        return None


def _applescript(text: str) -> str:
    """A string literal for AppleScript (its quotes and backslashes escaped)."""
    return '"' + (text or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


# where Homebrew, npm's global tools (through Homebrew's Node.js) and Anthropic's installer put programs
USUAL_BIN = ("/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin", "~/.local/bin")


def usual_path(path: str) -> str:
    """PATH for IEUStudia.app: started from the Finder or the Dock it gets only macOS's own folders (/usr/bin:/bin:
    /usr/sbin:/sbin), not the ones Terminal adds, so the Codex CLI that npm put in Homebrew's folder (and the Node.js it
    needs) would not be found. Those usual folders go after the ones already there."""
    parts = [p for p in (path or "").split(os.pathsep) if p]
    extra = [d for d in (os.path.expanduser(x) for x in USUAL_BIN) if d not in parts]
    return os.pathsep.join(parts + extra)


# ----------------------------------------------------------------------------- the desktop
def message_box(text: str, title: str = "IEUStudia", flags: int = 0x40) -> int:
    """A Windows-style MessageBox through AppleScript's ``display dialog``: IDYES/IDNO for MB_YESNO, IDOK/IDCANCEL
    otherwise. Nobody could answer (no osascript, a session without a screen): the safe choice, as on Linux."""
    buttons = flags & 0xF
    icon = "stop" if flags & 0xF0 == MB_ICONERROR else "caution" if flags & 0xF0 == MB_ICONWARNING else "note"
    if buttons == MB_YESNO:
        names = [t("No"), t("Yes")]
    elif buttons == MB_OKCANCEL:
        names = [t("Cancel"), t("OK")]
    else:
        names = [t("OK")]
    script = (f"display dialog {_applescript(text)} with title {_applescript(title)} with icon {icon} "
              f"buttons {{{', '.join(_applescript(n) for n in names)}}} default button {_applescript(names[-1])}")
    r = _run(["osascript", "-e", script], timeout=3600)
    if r is None:
        log.warning("%s: %s", title, text)
    ok = r is not None and r.returncode == 0 and r.stdout.strip().endswith(names[-1])
    if buttons == MB_YESNO:
        return IDYES if ok else IDNO
    if buttons == MB_OKCANCEL:
        return IDOK if ok else IDCANCEL
    return IDOK


def windows_dark_mode() -> bool:
    """The Mac's appearance is Dark (System Settings → Appearance): ``AppleInterfaceStyle`` is set only then."""
    r = _run(["defaults", "read", "-g", "AppleInterfaceStyle"], timeout=5)
    return r is not None and r.returncode == 0 and "dark" in r.stdout.lower()


def kill_tree(pid: int) -> None:
    """End a process and its children (``pgrep -P`` for each one's children: a Mac has no /proc)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return
    todo, tree = [pid], []
    while todo:
        p = todo.pop()
        tree.append(p)
        r = _run(["pgrep", "-P", str(p)], timeout=5)
        if r is not None:
            todo += [int(c) for c in r.stdout.split() if c.isdigit()]
    for p in reversed(tree):
        with contextlib.suppress(OSError):
            os.kill(p, signal.SIGKILL)


def process_age() -> float:
    """Seconds since this process was created (``ps`` says how long it has run); 0.0 if unknown."""
    r = _run(["ps", "-o", "etime=", "-p", str(os.getpid())], timeout=5)
    if r is None or r.returncode:
        return 0.0
    try:
        days, _, rest = r.stdout.strip().rpartition("-")
        parts = [int(x) for x in rest.split(":")]
        while len(parts) < 3:
            parts.insert(0, 0)
        return float((int(days or 0) * 24 + parts[0]) * 3600 + parts[1] * 60 + parts[2])
    except ValueError:
        return 0.0


# ----------------------------------------------------------------------------- files, links, clipboard
def edge_available() -> bool:
    """Microsoft Edge is installed (in /Applications): then "Open in Microsoft Edge" is offered."""
    return EDGE.is_file()


def open_link(url: str, way: str = "") -> dict[str, Any]:
    """open_in_browser, answered as winutil.open_link does. ``way``: "edge", Microsoft Edge if it is installed;
    "shell" is the default browser here too, so it isn't one more way (ok False); "default" or "", the default."""
    if way == "edge":
        ok = edge_available() and linuxutil._detached(["open", "-a", "Microsoft Edge", url])
        return {"ok": ok, "browser": "Microsoft Edge", "via": "edge", "why": ""}
    if way == "shell":
        return {"ok": False, "browser": "", "via": "shell", "why": ""}
    ok = linuxutil.open_in_browser(url)
    return {"ok": ok, "browser": "", "via": "default" if ok else "", "why": ""}


def default_browsers() -> dict[str, str]:
    return {"default": "unknown"}                # (Launch Services doesn't say it without a helper)


def open_path(path: str | Path) -> None:
    linuxutil._detached(["open", str(path)])


def reveal(path: str | Path) -> None:
    """Show a file selected in the Finder (``open -R``), or open a folder."""
    p = Path(path)
    linuxutil._detached(["open", "-R", str(p)] if p.is_file() else ["open", str(p)])


def set_clipboard(text: str) -> bool:
    r = _run(["pbcopy"], input=text or "", env={**os.environ, "LANG": "en_US.UTF-8"})
    return r is not None and r.returncode == 0


def run_in_terminal(cmd: list[str], env: Optional[dict[str, str]] = None) -> bool:
    """Run a command (a CLI's sign-in) in a new Terminal window the user can type in. Terminal starts it in its own
    shell, so the variables the caller sets in ``env`` are written into the command. The script goes to osascript on
    its standard input: as an ``-e`` argument, a token in those variables would show in ``ps`` to every program."""
    extra = {k: v for k, v in (env or {}).items() if os.environ.get(k) != v}
    line = " ".join([*(f"{k}={shlex.quote(v)}" for k, v in extra.items()), *(shlex.quote(c) for c in cmd)])
    script = f'tell application "Terminal"\nactivate\ndo script {_applescript(line)}\nend tell'
    try:
        proc = subprocess.Popen(["osascript", "-"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True, text=True)
        with proc.stdin:
            proc.stdin.write(script)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------------------- background work
def calm_thread() -> bool:
    """The calling thread (a background job's) at background priority for good: macOS's own setting for one thread
    (``PRIO_DARWIN_THREAD`` with ``PRIO_DARWIN_BG``: lower CPU and disk priority). A Mac's ``setpriority`` takes no
    thread id as Linux's does, so linuxutil's nice of 10 would never reach the thread. False when Python has neither."""
    which, value = getattr(os, "PRIO_DARWIN_THREAD", None), getattr(os, "PRIO_DARWIN_BG", None)
    if which is None or value is None:
        return False
    try:
        os.setpriority(which, 0, value)
        return True
    except OSError:
        return False


# ----------------------------------------------------------------------------- sleep
class KeepAwake:
    """While on, the Mac doesn't sleep for being idle (``caffeinate -i`` for this process: it ends with it, also
    after a crash or a kill). On and off from any thread."""

    def __init__(self, reason: str) -> None:
        self._reason = reason
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()

    def on(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            try:
                self._proc = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, close_fds=True)
                _awake.add(self)
            except OSError:
                self._proc = None

    def off(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(5)


_awake: "weakref.WeakSet[KeepAwake]" = weakref.WeakSet()


@atexit.register
def _all_awake_off() -> None:
    for k in list(_awake):
        k.off()


# ----------------------------------------------------------------------------- notifications (tray.py's interface)
def _notify(title: str, text: str, on_click: Callable[[], None]) -> None:
    """A notification through AppleScript's ``display notification``. Clicking it can't call ``on_click`` (it opens
    Script Editor's sender, not IEUStudia): the background helper's own Mac version will, with a real sender."""
    script = f"display notification {_applescript(text[:255])} with title {_applescript(title[:63])}"
    threading.Thread(target=_run, args=(["osascript", "-e", script],), name="notification", daemon=True).start()


class Tray(linuxutil.Tray):
    """The background checks without a menu bar icon (yet): notifications go to the Notification Centre."""

    def notify(self, title: str, text: str, payload: Any = None) -> None:
        _notify(title, text, lambda: self.on_open(payload))


class Notifier(linuxutil.Notifier):
    def notify(self, title: str, text: str, payload: Any = None) -> None:
        _notify(title, text, lambda: self.on_click(payload))


# ----------------------------------------------------------------------------- start at login
def startup_enabled() -> bool:
    return False                                 # (a LaunchAgent comes with the background helper's Mac version)


def set_startup(on: bool, cmd: Optional[list[str]] = None) -> None:
    """Not on a Mac yet: turning it on says so (launch.set_startup logs it and answers False); off is already so."""
    if on:
        raise OSError("starting at login isn't available on macOS yet")
