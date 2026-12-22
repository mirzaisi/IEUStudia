"""Small Windows helpers (clipboard, single instance, focus) via ctypes."""

from __future__ import annotations

import contextlib
import ctypes
import ctypes.wintypes as wt
import logging
import os
import queue
import subprocess
import threading
from pathlib import Path
from typing import Iterable, Iterator, Optional

log = logging.getLogger("studia")

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
ERROR_ALREADY_EXISTS = 183


def set_clipboard(text: str) -> bool:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalAlloc.restype = wt.HGLOBAL
    kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
    user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
    data = (text or "").encode("utf-16-le") + b"\x00\x00"
    for _ in range(10):
        if user32.OpenClipboard(None):
            break
        kernel32.Sleep(50)
    else:
        return False
    try:
        user32.EmptyClipboard()
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, data, len(data))
        kernel32.GlobalUnlock(h)
        return bool(user32.SetClipboardData(CF_UNICODETEXT, h))
    finally:
        user32.CloseClipboard()


_mutex = None


def instance_name() -> str:
    """The single-instance lock's name; a separate data folder (``STUDIA_HOME``) is a separate instance."""
    import hashlib

    home = os.environ.get("STUDIA_HOME", "").strip()
    return "Local\\Studia-SingleInstance" + ("-" + hashlib.sha1(home.lower().encode()).hexdigest()[:8] if home else "")


def _instance_file(name: str) -> Path:
    import tempfile

    return Path(tempfile.gettempdir()) / (name.split("\\")[-1] + ".json")


def write_instance(name: str) -> None:
    """Remember which process holds the lock (so a later click can replace it if it got stuck)."""
    import json
    import time

    try:
        _instance_file(name).write_text(json.dumps({"pid": os.getpid(), "started": time.time()}), encoding="utf-8")
    except OSError:
        pass


def read_instance(name: str) -> dict:
    import json

    try:
        d = json.loads(_instance_file(name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def request_open(name: str, target: str) -> None:
    """Ask the running app window to show a page ("course:<id>", "home"): the page goes in a file, then the event
    tells the window to look (see open_request_event)."""
    import json
    import time

    try:
        _instance_file(name).with_name(name.split("\\")[-1] + "-open.json").write_text(
            json.dumps({"target": target, "at": time.time()}), encoding="utf-8")
    except OSError:
        return
    event = open_request_event(name)
    if event:
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.SetEvent.argtypes = kernel32.CloseHandle.argtypes = [wt.HANDLE]
        kernel32.SetEvent(event)
        kernel32.CloseHandle(event)


def open_request_event(name: str) -> int:
    """The named auto-reset event the app window's thread waits on for open requests (0 if Windows says no). When
    no window waits, this makes a new one that goes away with its handle: the request stays in its file."""
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateEventW.restype = wt.HANDLE
    kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
    return kernel32.CreateEventW(None, False, False, name.replace("SingleInstance", "Open")) or 0


def wait_event(event: int, timeout_s: float | None = None) -> bool:
    """Wait for an event to be set (without a timeout: as long as it takes); False if it wasn't or the wait failed."""
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    kernel32.WaitForSingleObject.restype = wt.DWORD
    ms = 0xFFFFFFFF if timeout_s is None else int(timeout_s * 1000)              # INFINITE
    return kernel32.WaitForSingleObject(event, ms) == 0                          # WAIT_OBJECT_0


def take_open_request(name: str) -> str:
    import json
    import time

    f = _instance_file(name).with_name(name.split("\\")[-1] + "-open.json")
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        f.unlink()
    except (OSError, ValueError):
        return ""
    return str(d.get("target") or "") if time.time() - float(d.get("at") or 0) < 60 else ""


def mark_instance(name: str, phase: str) -> None:
    """Note how far start-up got ("window": the WinForms window is being created, "shown"). The start-up window
    (splash.py) reads it to tell a window that got stuck being created from a merely slow start."""
    import json
    import time

    d = read_instance(name)
    if d.get("pid") != os.getpid():
        d = {"pid": os.getpid(), "started": time.time()}
    d.update(phase=phase, phase_at=time.time())
    f = _instance_file(name)
    tmp = f.with_name(f.name + ".tmp")
    try:
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, f)                              # the splash never reads half a file
    except OSError:
        pass


def instance_held(name: str) -> bool:
    """Does a running process hold the single-instance mutex ``name``?"""
    k = ctypes.windll.kernel32
    k.OpenMutexW.restype = ctypes.c_void_p
    h = k.OpenMutexW(0x00100000, False, name)          # SYNCHRONIZE
    if h:
        k.CloseHandle(ctypes.c_void_p(h))
        return True
    return False


def find_class_window(class_name: str) -> int:
    user32 = ctypes.WinDLL("user32")
    user32.FindWindowW.restype = wt.HWND
    user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
    return user32.FindWindowW(class_name, None) or 0


def is_hung(hwnd: int) -> bool:
    user32 = ctypes.WinDLL("user32")
    user32.IsHungAppWindow.argtypes = [wt.HWND]
    return bool(hwnd and user32.IsHungAppWindow(hwnd))


def bring_to_front(hwnd: int) -> None:
    user32 = ctypes.WinDLL("user32")
    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)
    user32.SetForegroundWindow(hwnd)


def kill_tree(pid: int) -> None:
    """End a process and its children (WebView2 helpers, an AI set-up's installer). taskkill at a normal program's
    priority (_NORMAL): below normal while the app transcribes, it ran into its time-out on a busy PC."""
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(int(pid))], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | _NORMAL)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass


def message_box(text: str, title: str = "IEUStudia", flags: int = 0x40) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, title, flags)


def acquire_single_instance(name: str = "Local\\Studia-SingleInstance", wait_s: float = 0.0) -> bool:
    """True if this is the only running instance. ``wait_s``: wait that long for a closing copy to exit (a restart)."""
    global _mutex
    import time

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wt.HANDLE
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    deadline = time.monotonic() + wait_s
    while True:
        _mutex = kernel32.CreateMutexW(None, False, name)
        if ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
            return True
        if time.monotonic() >= deadline:
            return False
        kernel32.CloseHandle(_mutex)      # our own handle would keep the mutex alive after the other copy exits
        _mutex = None
        time.sleep(0.2)


def release_single_instance() -> None:
    """Let go of the lock before this process ends (the installer of an update checks that IEUStudia isn't running)."""
    global _mutex
    if _mutex:
        ctypes.WinDLL("kernel32").CloseHandle(wt.HANDLE(_mutex))
        _mutex = None


def _main_window(title: str) -> int:
    """The app's WinForms main window (pywebview also creates small helper windows with the same title)."""
    user32 = ctypes.WinDLL("user32")
    found: list[int] = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        if buf.value == title and user32.IsWindowVisible(hwnd):
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            if "WindowsForms" in cls.value:
                found.append(hwnd)
        return True

    user32.EnumWindows(proc(cb), 0)
    return found[0] if found else 0


def own_main_window() -> int:
    """This process's main window (the largest visible WinForms top-level window), 0 if not shown yet.

    Sends no window messages, so it is safe to call from any thread."""
    user32 = ctypes.WinDLL("user32")
    pid = os.getpid()
    best = [0, 0]                                   # hwnd, area
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        owner = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            r = wt.RECT()
            if "WindowsForms" in cls.value and user32.GetWindowRect(hwnd, ctypes.byref(r)):
                area = (r.right - r.left) * (r.bottom - r.top)
                if area > best[1]:
                    best[:] = [hwnd, area]
        return True

    user32.EnumWindows(proc(cb), 0)
    return best[0]


def set_window_icon(hwnd: int, ico: str | Path) -> bool:
    """Title-bar / taskbar icon via posted WM_SETICON messages: never waits, safe from any thread.

    (Setting the WinForms ``Form.Icon`` property from a background thread can deadlock with the UI
    thread, which once froze the window at start-up.)"""
    user32 = ctypes.WinDLL("user32")
    user32.LoadImageW.restype = wt.HANDLE
    user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
    user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    ok = False
    for which, cx, cy in ((1, 11, 12), (0, 49, 50)):     # ICON_BIG: SM_CXICON/SM_CYICON, ICON_SMALL: SM_CXSMICON/…
        icon = user32.LoadImageW(None, str(ico), 1, user32.GetSystemMetrics(cx), user32.GetSystemMetrics(cy), 0x10)
        if icon:                                         # IMAGE_ICON, LR_LOADFROMFILE
            ok = bool(user32.PostMessageW(hwnd, 0x0080, which, icon)) or ok      # WM_SETICON
    return ok


def process_age() -> float:
    """Seconds since this process was created (includes Python's own start-up); 0.0 if unknown."""
    try:
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wt.HANDLE
        ft = ctypes.POINTER(wt.FILETIME)
        kernel32.GetProcessTimes.argtypes = [wt.HANDLE, ft, ft, ft, ft]
        kernel32.GetSystemTimeAsFileTime.argtypes = [ft]
        created, exited, kernel, user, now = (wt.FILETIME() for _ in range(5))
        if not kernel32.GetProcessTimes(kernel32.GetCurrentProcess(), ctypes.byref(created), ctypes.byref(exited),
                                        ctypes.byref(kernel), ctypes.byref(user)):
            return 0.0
        kernel32.GetSystemTimeAsFileTime(ctypes.byref(now))
    except (OSError, ctypes.ArgumentError):
        return 0.0
    ticks = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime   # noqa: E731 - 100 ns units
    return max(0.0, (ticks(now) - ticks(created)) / 1e7)


def windows_dark_mode() -> bool:
    """Windows is set to dark mode for apps."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def focus_window(title: str) -> bool:
    user32 = ctypes.WinDLL("user32")
    hwnd = _main_window(title)
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, 9 if user32.IsIconic(hwnd) else 5)  # SW_RESTORE / SW_SHOW
    user32.SetForegroundWindow(hwnd)
    return True


class _FlashInfo(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("hwnd", wt.HWND), ("dwFlags", wt.DWORD), ("uCount", wt.UINT),
                ("dwTimeout", wt.DWORD)]


def is_foreground(hwnd: int) -> bool:
    """Is this window the one you're using?"""
    return bool(hwnd) and ctypes.WinDLL("user32").GetForegroundWindow() == hwnd


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def idle_seconds() -> float:
    """Seconds since the last key press, mouse move or touch (0 when Windows can't say). A window in front with the
    screen turned off is still in front: this tells whether anybody is there."""
    try:
        info = _LastInput(ctypes.sizeof(_LastInput), 0)
        if not ctypes.WinDLL("user32").GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        k32 = ctypes.WinDLL("kernel32")
        k32.GetTickCount.restype = wt.DWORD
        return ((k32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0     # (the count wraps after 49.7 days)
    except (AttributeError, OSError):
        return 0.0


def awake_time() -> float:
    """Seconds by a clock that stops while the PC sleeps (time.monotonic counts the sleep on Windows: a closed lid
    would make an AI answer "take too long")."""
    try:
        t = ctypes.c_ulonglong(0)
        if ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(t)):
            return t.value / 1e7                                     # (in 100 ns)
    except (AttributeError, OSError):
        pass
    import time

    return time.monotonic()


def flash_taskbar(hwnd: int) -> None:
    """Flash the taskbar button until the user switches to the window (only when it is in the background)."""
    if not hwnd:
        return
    user32 = ctypes.WinDLL("user32")
    if user32.GetForegroundWindow() == hwnd:
        return
    info = _FlashInfo(ctypes.sizeof(_FlashInfo), hwnd, 0x3 | 0xC, 0, 0)   # FLASHW_ALL | FLASHW_TIMERNOFG
    user32.FlashWindowEx(ctypes.byref(info))


def set_app_id(app_id: str = "Studia.App") -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except (AttributeError, OSError):
        pass


# ----------------------------------------------------------------------------- priority while transcribing
_BELOW_NORMAL, _NORMAL = 0x4000, 0x20
# The programs IEUStudia starts and waits for (nvidia-smi, Edge printing a PDF, the Claude and Codex command lines)
# are started with NORMAL_PRIORITY_CLASS (each module's _NO_WINDOW): started while IEUStudia transcribes, they would
# get its below-normal priority, and on the owner's laptop (12 Nov 2026, a quiet PC) nvidia-smi then didn't answer in
# 20 s (0.4 s at normal), "claude --version" in 60 s (2-5 s) and Edge's print failed after 180 s (23 s).
_prio_lock = threading.Lock()
_low = False
_eco = False                                        # Windows' efficiency mode (see background_work)
_starting = 0                                       # programs being started right now (see normal_priority)


def _priority_class(value: int) -> bool:
    try:
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wt.HANDLE
        k32.SetPriorityClass.argtypes = [wt.HANDLE, wt.DWORD]
        return bool(k32.SetPriorityClass(k32.GetCurrentProcess(), value))
    except (AttributeError, OSError):
        return False


class _PowerThrottling(ctypes.Structure):
    _fields_ = [("Version", wt.ULONG), ("ControlMask", wt.ULONG), ("StateMask", wt.ULONG)]


def _efficiency(on: bool) -> bool:
    """EcoQoS for this process (Windows runs it on the efficient cores at a lower clock), or Windows' own choice."""
    try:
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wt.HANDLE
        k32.SetProcessInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
        state = _PowerThrottling(1, int(on), int(on))         # PROCESS_POWER_THROTTLING_EXECUTION_SPEED
        return bool(k32.SetProcessInformation(k32.GetCurrentProcess(), 4, ctypes.byref(state),   # ProcessPowerThrottling
                                              ctypes.sizeof(state)))
    except (AttributeError, OSError):
        return False


@contextlib.contextmanager
def background_work() -> Iterator[None]:
    """For the tray helper's checks: below-normal priority and EcoQoS, so the programs you use come first and the
    checks use less power. A program started meanwhile (the app) still starts as usual (see normal_priority)."""
    global _eco
    set_low_priority(True)
    with _prio_lock:
        _eco = True
        if not _starting:
            _efficiency(True)
    try:
        yield
    finally:
        with _prio_lock:
            _eco = False
            if not _starting:
                _efficiency(False)
        set_low_priority(False)


# ----------------------------------------------------------------------------- the threads that drive the graphics card
# While IEUStudia transcribes, its process runs below normal, threads included. The thread that hands the graphics card
# its work (CTranslate2's worker: thousands of small steps per batch, each waiting for the card) then waits for a free
# processor behind every program at normal priority, and the card sits idle meanwhile: with other programs busy, a
# lecture took 3.5-5.4x as long as the same Full sync's others. These few threads run as normal programs do instead
# (THREAD_PRIORITY_HIGHEST in a below-normal process is the priority of a normal program's thread), and Windows doesn't
# move them to its slower, power-saving cores. The work on the processor (decoding, finding speech, slides) stays below.
FEEDER_PRIORITY = 2                                 # THREAD_PRIORITY_HIGHEST: base 8 in a below-normal process
_THREAD_SET_INFORMATION, _THREAD_QUERY_LIMITED_INFORMATION = 0x20, 0x800


def native_thread_ids() -> set[int]:
    """The ids of this process's threads, those of native libraries included."""

    class _Entry(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ThreadID", wt.DWORD),
                    ("th32OwnerProcessID", wt.DWORD), ("tpBasePri", wt.LONG), ("tpDeltaPri", wt.LONG),
                    ("dwFlags", wt.DWORD)]

    try:
        k32 = ctypes.WinDLL("kernel32")
        k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        k32.Thread32First.argtypes = k32.Thread32Next.argtypes = [wt.HANDLE, ctypes.c_void_p]
        k32.CloseHandle.argtypes = [wt.HANDLE]
        snap = k32.CreateToolhelp32Snapshot(0x4, 0)               # TH32CS_SNAPTHREAD (every process's)
        if not snap or snap == wt.HANDLE(-1).value:
            return set()
    except (AttributeError, OSError):
        return set()
    pid, out = os.getpid(), set()
    entry = _Entry()
    entry.dwSize = ctypes.sizeof(_Entry)
    try:
        ok = k32.Thread32First(snap, ctypes.byref(entry))
        while ok:
            if entry.th32OwnerProcessID == pid:
                out.add(int(entry.th32ThreadID))
            ok = k32.Thread32Next(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def drive_card(thread_ids: Iterable[int], on: bool = True) -> int:
    """Run these threads as a normal program's (``on``) or as the rest of the process again. How many were set."""
    try:
        k32 = ctypes.WinDLL("kernel32")
        k32.OpenThread.restype = wt.HANDLE
        k32.OpenThread.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        k32.SetThreadPriority.argtypes = [wt.HANDLE, ctypes.c_int]
        k32.SetThreadInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
        k32.CloseHandle.argtypes = [wt.HANDLE]
    except (AttributeError, OSError):
        return 0
    # THREAD_POWER_THROTTLING_EXECUTION_SPEED: controlled, not throttled (always the fast cores' quality of service);
    # off again: Windows decides as for the rest of the process
    state = _PowerThrottling(1, 1 if on else 0, 0)
    n = 0
    for tid in thread_ids:
        h = k32.OpenThread(_THREAD_SET_INFORMATION | _THREAD_QUERY_LIMITED_INFORMATION, False, int(tid))
        if not h:
            continue
        try:
            if k32.SetThreadPriority(h, FEEDER_PRIORITY if on else 0):
                n += 1
            k32.SetThreadInformation(h, 3, ctypes.byref(state), ctypes.sizeof(state))   # ThreadPowerThrottling
        finally:
            k32.CloseHandle(h)
    return n


def calm_thread() -> bool:
    """The calling thread (a background job's: the transcripts' text fixes, the screens read again) below normal for
    good, whatever the process's priority: the programs you use, and the app's window, come first."""
    try:
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentThread.restype = wt.HANDLE
        k32.SetThreadPriority.argtypes = [wt.HANDLE, ctypes.c_int]
        return bool(k32.SetThreadPriority(k32.GetCurrentThread(), -1))      # THREAD_PRIORITY_BELOW_NORMAL
    except (AttributeError, OSError):
        return False


def set_low_priority(on: bool) -> None:
    """Below-normal priority while IEUStudia transcribes: the programs you use come first, and with nothing else
    running the transcription still gets the whole processor."""
    global _low
    with _prio_lock:
        if on != _low and (_starting or _priority_class(_BELOW_NORMAL if on else _NORMAL)):
            _low = on                                # (while a program starts, its end switches)


@contextlib.contextmanager
def normal_priority() -> Iterator[None]:
    """For starting other programs (a PDF viewer, the browser): Windows gives a program started by a process at
    below-normal priority that priority too, for as long as it runs."""
    global _starting
    with _prio_lock:
        _starting += 1
        if _low:
            _priority_class(_NORMAL)
        if _eco:
            _efficiency(False)
    try:
        yield
    finally:
        with _prio_lock:
            _starting -= 1
            if _low and not _starting:
                _priority_class(_BELOW_NORMAL)
            if _eco and not _starting:
                _efficiency(True)


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.ULONG), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR), ("nShow", ctypes.c_int),
                ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p), ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY),
                ("dwHotKey", wt.DWORD), ("hIcon", wt.HANDLE), ("hProcess", wt.HANDLE)]


def _site(url: str) -> str:
    """A link for the log without its query (a sign-in's carries codes)."""
    import urllib.parse

    u = urllib.parse.urlsplit(url)
    return f"{u.scheme}://{u.netloc}{u.path}"


def _shell_open(target: str, wait_s: float = 20.0) -> tuple[bool, str]:
    """ShellExecuteEx from a thread of its own with COM set up: pywebview's calls come on bare threads that end at
    once, and some default browsers (the Microsoft Store ones among them) are started through COM. No error box and
    no "pick an app" window: a failure comes back here instead."""
    out: dict[str, object] = {}

    def run() -> None:
        ole32 = ctypes.WinDLL("ole32")
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
        shell32.ShellExecuteExW.restype = wt.BOOL
        hr = ole32.CoInitializeEx(None, 0x2 | 0x4)       # COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE
        try:
            info = _ShellExecuteInfo(cbSize=ctypes.sizeof(_ShellExecuteInfo), lpFile=target, nShow=1,
                                     fMask=0x100 | 0x400)  # SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI; SW_SHOWNORMAL
            if shell32.ShellExecuteExW(ctypes.byref(info)):
                out["ok"] = True
            else:
                out["error"] = str(ctypes.WinError(ctypes.get_last_error()))
        except Exception as exc:  # noqa: BLE001 - said by the caller
            out["error"] = str(exc)
        finally:
            if hr in (0, 1):                               # S_OK, S_FALSE: this thread set COM up
                ole32.CoUninitialize()

    th = threading.Thread(target=run, name="open-url", daemon=True)
    th.start()
    th.join(wait_s)
    if th.is_alive():                                      # still starting a browser that takes its time
        return True, ""
    return bool(out.get("ok")), str(out.get("error", ""))


def _edge() -> str:
    """Microsoft Edge's program, on every Windows 10 and 11 PC (unless removed)."""
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
                exe = str(winreg.QueryValueEx(k, "")[0]).strip('"')
            if exe and Path(exe).is_file():
                return exe
        except OSError:
            pass
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        exe = Path(base or "-") / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if base and exe.is_file():
            return str(exe)
    return ""


def _default_browser(scheme: str) -> tuple[bool, str]:
    """The program Windows opens ``scheme`` links with, as (known, program). known False: Windows didn't say, so
    only the shell can tell. program "": none is set, or it was removed. Asking first matters: the shell answers a
    link without a program with a "Pick an app" window and reports success, and http and https have separate
    settings (a PC can have only https set)."""
    try:
        query = ctypes.WinDLL("shlwapi").AssocQueryStringW
        query.argtypes = [wt.DWORD, ctypes.c_int, wt.LPCWSTR, wt.LPCWSTR, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
        query.restype = ctypes.c_long
        buf, size = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        hr = query(0x1000 | 0x20, 2, scheme, "open", buf, ctypes.byref(size))   # IS_PROTOCOL | NOTRUNCATE; EXECUTABLE
    except (OSError, AttributeError, ValueError):
        return False, ""
    if hr == 0:
        program = buf.value
        gone = "windowsapps" not in program.lower() and not Path(program).is_file()   # Store apps can't be looked at
        return True, "" if gone else program
    return (True, "") if hr & 0xFFFFFFFF == 0x80070483 else (False, "")         # ERROR_NO_ASSOCIATION


def _start(program: str, url: str) -> bool:
    try:
        subprocess.Popen([program, url], close_fds=True)
        log.info("Opened %s with %s", _site(url), Path(program).name)
        return True
    except OSError as exc:
        log.warning("%s did not start: %s", Path(program).name, exc)
        return False


def _elevated() -> bool:
    """Run as administrator. A browser started from here would run so too, and can't reach the browser already open."""
    try:
        return bool(ctypes.WinDLL("shell32").IsUserAnAdmin())
    except (OSError, AttributeError):
        return False


def elevated() -> bool:
    """IEUStudia runs as administrator."""
    return _elevated()


def edge_available() -> bool:
    """Microsoft Edge can be started on this PC (its program, or its microsoft-edge: link): "Open in Microsoft Edge"."""
    return bool(_edge()) or bool(_default_browser("microsoft-edge")[1])


def _edge_open(url: str) -> tuple[bool, str]:
    """Microsoft Edge on this link, whatever the default browser is: its program, else its microsoft-edge: link (as
    the signed-in user through Explorer when IEUStudia runs as administrator). Not on a PC without Edge (no program,
    and Windows says nothing opens its links): handed to Windows, that link only brings up a "Pick an app" window,
    and Explorer always starts, so Edge would be said to have been asked."""
    edge = _edge()
    if not edge:
        known, handler = _default_browser("microsoft-edge")
        if known and not handler:
            return False, "Microsoft Edge is not on this PC"
    if _elevated() and _start("explorer.exe", "microsoft-edge:" + url):
        return True, ""
    if edge and _start(edge, url):
        return True, ""
    return _shell_open("microsoft-edge:" + url)


_BROWSERS = {"chrome.exe": "Google Chrome", "msedge.exe": "Microsoft Edge", "brave.exe": "Brave", "firefox.exe": "Firefox",
             "opera.exe": "Opera", "vivaldi.exe": "Vivaldi", "iexplore.exe": "Internet Explorer", "arc.exe": "Arc",
             "librewolf.exe": "LibreWolf", "waterfox.exe": "Waterfox", "chromium.exe": "Chromium", "zen.exe": "Zen"}


def browser_name(program: str) -> str:
    """A browser's name to show ("Brave"), from its program's path ("" for none)."""
    if not program:
        return ""
    p = Path(program.strip('"'))
    exe, low = p.name.lower(), program.lower()
    if exe == "launcher.exe" and "opera" in low:
        return "Opera"
    if exe == "browser.exe" and "yandex" in low:
        return "Yandex Browser"
    return _BROWSERS.get(exe) or (p.stem[:1].upper() + p.stem[1:])


def default_browsers() -> dict[str, str]:
    """The browsers Windows opens https and http links with, by name (for a report: no paths, which hold the user's
    name)."""
    out = {}
    for scheme in ("https", "http"):
        known, program = _default_browser(scheme)
        out[scheme] = ((browser_name(program) + (" (Store app)" if "windowsapps" in program.lower() else ""))
                       if program else "none set" if known else "unknown")
    return out


def open_default_apps() -> bool:
    """Windows' Settings at Default apps, where the default browser is chosen."""
    try:
        with normal_priority():
            os.startfile("ms-settings:defaultapps")  # type: ignore[attr-defined]
        return True
    except OSError as exc:
        log.warning("Windows' Default apps settings did not open: %s", exc)
        return False


def _allow_front() -> None:
    """We are in front (the user just clicked): so may the browser be."""
    try:
        ctypes.WinDLL("user32").AllowSetForegroundWindow(wt.DWORD(0xFFFFFFFF))   # ASFW_ANY
    except (OSError, AttributeError):
        pass


def _one_way(url: str, way: str) -> dict:
    """open_link with one way only: "default", the default browser's program started with the link (not a Store app,
    which only the shell starts); "edge", Microsoft Edge; "shell", Windows' own open of the link (it picks the
    program). ok False: that way can't start anything on this PC."""
    if way == "edge":
        ok, error = _edge_open(url)
        if not ok:
            log.warning("Microsoft Edge did not open %s: %s", _site(url), error or "not on this PC")
        return {"ok": ok, "browser": "Microsoft Edge", "via": "edge", "why": ""}
    scheme = url.partition(":")[0].lower()
    known, program = _default_browser(scheme)
    if way == "default":
        # the browser that opens https links is the one in use (an http link is IEUStudia's own sign-in page)
        exe = (_default_browser("https")[1] if scheme == "http" else "") or program
        if not exe or "windowsapps" in exe.lower():
            return {"ok": False, "browser": browser_name(exe), "via": "default", "why": "" if exe else "no_default"}
        ok = _start("explorer.exe", url) if _elevated() else _start(exe, url)   # (Explorer: as the signed-in user)
        return {"ok": ok, "browser": browser_name(exe), "via": "default", "why": ""}
    if way != "shell":
        raise ValueError(way)
    if known and not program:          # no program for these links: the shell would answer with a "Pick an app" window
        return {"ok": False, "browser": "", "via": "shell", "why": "no_default"}
    if _elevated():
        ok, error = _start("explorer.exe", url), ""
    else:
        ok, error = _shell_open(url)
    if not ok:
        log.warning("Windows did not open %s: %s", _site(url), error or "no reason given")
    return {"ok": ok, "browser": browser_name(program), "via": "shell", "why": ""}


def open_link(url: str, way: str = "") -> dict:
    """Open a web page in the default browser, allowed to come to the front: {"ok", "browser" (its name, "" when not
    known), "via" ("default", "https", "explorer", "edge"), "why" ("" or why the default browser wasn't used:
    "no_default", Windows has no working one, none set or one that was removed; "default_failed", it didn't start)}.
    Then Microsoft Edge is used. ok False: nothing could be started; the caller says so and offers the link to copy.
    ``way``: that way only (see _one_way), for Open the page again and Open in Microsoft Edge."""
    with normal_priority():
        _allow_front()
        if way:
            return _one_way(url, way)
        scheme = url.partition(":")[0].lower()
        known, program = _default_browser(scheme)
        https = _default_browser("https")[1] if scheme == "http" else ""
        log.info("Opening %s; default browser: %s", _site(url), program or ("none" if known else "not known"))
        if _elevated() and _start("explorer.exe", url):    # explorer runs as the signed-in user, and passes it on
            return {"ok": True, "browser": browser_name(program or https), "via": "explorer", "why": ""}
        # an http link (IEUStudia's own sign-in page): the browser that opens https links is the one in use; a PC can
        # have http set to another one, or to one that was removed
        if https and https != program and "windowsapps" not in https.lower() and _start(https, url):
            return {"ok": True, "browser": browser_name(https), "via": "https", "why": ""}
        why = ""
        if program or not known:
            ok, error = _shell_open(url)
            if ok:
                return {"ok": True, "browser": browser_name(program), "via": "default", "why": ""}
            log.warning("The default browser did not open %s: %s", _site(url), error or "no reason given")
            why = "default_failed"
        else:
            log.warning("Windows has no working browser set for %s links", scheme)
            why = "no_default"
        ok, error = _edge_open(url)
        if ok:
            return {"ok": True, "browser": "Microsoft Edge", "via": "edge", "why": why}
        log.warning("No browser could be started for %s: %s", _site(url), error or "no reason given")
        return {"ok": False, "browser": "", "via": "", "why": why}


def open_in_browser(url: str) -> bool:
    """Open a web page in the default browser (or Microsoft Edge, see open_link). False when nothing could be
    started: the caller says so and offers the link to copy."""
    return bool(open_link(url)["ok"])


def open_path(path: str | Path) -> None:
    with normal_priority():
        os.startfile(str(path))  # type: ignore[attr-defined]


def reveal(path: str | Path) -> None:
    p = Path(path)
    with normal_priority():
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.startfile(str(p))  # type: ignore[attr-defined]


class TaskbarProgress:
    """The window's taskbar button as a progress bar (ITaskbarList3), set from one thread of its own. Cosmetic: if
    Windows says no, nothing happens."""

    OFF, INDETERMINATE, NORMAL, ERROR, PAUSED = 0x0, 0x1, 0x2, 0x4, 0x8

    def __init__(self) -> None:
        self._q: "queue.Queue[tuple[int, int, float]]" = queue.Queue()
        self._thread: threading.Thread | None = None
        self._dead = False                             # Windows said no: nothing more is queued

    def set(self, hwnd: int, state: int, fraction: float = 0.0) -> None:
        if not hwnd or self._dead:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="taskbar", daemon=True)
            self._thread.start()
        self._q.put((hwnd, state, max(0.0, min(1.0, fraction))))

    def _run(self) -> None:
        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]

        try:
            ole32 = ctypes.windll.ole32
            ole32.CoInitializeEx(None, 0x2)                                   # COINIT_APARTMENTTHREADED
            clsid, iid = GUID(), GUID()
            ole32.CLSIDFromString("{56FDF344-FD6D-11d0-958A-006097C9A090}", ctypes.byref(clsid))   # TaskbarList
            ole32.CLSIDFromString("{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}", ctypes.byref(iid))     # ITaskbarList3
            obj = ctypes.c_void_p()
            if ole32.CoCreateInstance(ctypes.byref(clsid), None, 0x1, ctypes.byref(iid), ctypes.byref(obj)) != 0:
                self._dead = True
                return
            vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]

            def method(index: int, *args: type) -> ctypes._CFuncPtr:
                return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *args)(vtable[index])

            hr_init = method(3)
            set_value = method(9, wt.HWND, ctypes.c_ulonglong, ctypes.c_ulonglong)
            set_state = method(10, wt.HWND, ctypes.c_int)
            hr_init(obj)
        except (AttributeError, OSError, ValueError):
            self._dead = True
            return
        shown = None
        while True:
            hwnd, state, fraction = self._q.get()
            while not self._q.empty():                 # only the newest counts
                hwnd, state, fraction = self._q.get_nowait()
            now = (hwnd, state, round(fraction * 1000))
            if now == shown:                           # a job's progress comes 4 times a second; the bar moves less
                continue
            shown = now
            try:
                set_state(obj, hwnd, state)
                if state in (self.NORMAL, self.PAUSED, self.ERROR):
                    set_value(obj, hwnd, now[2], 1000)
            except OSError:
                shown = None


def work_area() -> tuple[float, float, float, float]:
    """The primary screen's usable area (without the taskbar) as (left, top, width, height) in 96-dpi pixels, the unit
    pywebview places and sizes windows in; all 0 if unknown."""
    user32 = ctypes.windll.user32
    r = wt.RECT()
    if not user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0):      # SPI_GETWORKAREA
        return 0.0, 0.0, 0.0, 0.0
    scale = 1.0
    try:                                     # a DPI-aware process gets physical pixels
        if user32.IsProcessDPIAware():
            scale = (user32.GetDpiForSystem() or 96) / 96
    except (AttributeError, OSError):
        pass
    return r.left / scale, r.top / scale, (r.right - r.left) / scale, (r.bottom - r.top) / scale


class _ReasonContext(ctypes.Structure):
    _fields_ = [("Version", wt.ULONG), ("Flags", wt.DWORD), ("SimpleReasonString", wt.LPWSTR),
                ("_rest", ctypes.c_byte * 16)]           # the union's detailed form is larger


# Windows ends a power request after a sleep the user started (the lid, the power button, Start's Sleep), and on a
# Modern Standby laptop on battery 5 minutes after the sleep timeout (Microsoft's notes on PowerSetRequest): a request
# made once when a batch started no longer held after the lid was closed and opened again. So while it is on, it is
# made afresh every AWAKE_REFRESH_S of time awake and as soon as the PC has slept (seen within AWAKE_LOOK_S of waking
# up). Nothing keeps a closed lid from sleeping the PC: the page says so where a long batch starts.
# A sleep is seen two ways: Windows' count of the time asleep grew (_clocks), or a look came late by the wall clock
# (_wall), as when this app stood still in a Modern Standby. Microsoft says the count leaves out "sleep or hibernation";
# whether it leaves out a Modern Standby (S0 low power idle) it doesn't say, and the wall clock moves on through both.
AWAKE_REFRESH_S = 300.0
AWAKE_LOOK_S = 30.0
_SLEPT_S = 5.0                     # the time asleep grew this much since the request was made: the PC slept
_LATE_S = 15.0                     # a look this much later than AWAKE_LOOK_S: the app stood still (a thread a busy PC
                                   # keeps waiting comes a few seconds late at most: Windows lets it run within ~4 s)


def _clocks() -> tuple[float, float]:
    """(seconds awake, seconds asleep) since Windows started: the interrupt time without the time asleep, and the tick
    count less that (it counts the time asleep). Its own reading, not awake_time's: tests put a stand-in there."""
    try:
        k32 = ctypes.windll.kernel32
        k32.GetTickCount64.restype = ctypes.c_ulonglong
        t = ctypes.c_ulonglong(0)
        if k32.QueryUnbiasedInterruptTime(ctypes.byref(t)):
            awake = t.value / 1e7                                    # (in 100 ns)
            return awake, max(0.0, k32.GetTickCount64() / 1000 - awake)
    except (AttributeError, OSError):
        pass
    import time

    return time.monotonic(), 0.0


def _wall() -> float:
    """The wall clock (seconds): it moves on through every sleep and standby, whatever Windows' counts leave out. A
    clock set forward only renews a request early."""
    import time

    return time.time()


def _request(reason: str) -> Optional[int]:
    """A new "the system is required" power request with this reason, set (its handle); None if Windows refused."""
    try:
        k32 = ctypes.windll.kernel32
        k32.PowerCreateRequest.restype = wt.HANDLE
        ctx = _ReasonContext(0, 0x1, reason)                         # POWER_REQUEST_CONTEXT_VERSION, SIMPLE_STRING
        handle = k32.PowerCreateRequest(ctypes.byref(ctx))
        if not handle or handle == wt.HANDLE(-1).value:
            return None
        if k32.PowerSetRequest(wt.HANDLE(handle), 1):                # PowerRequestSystemRequired
            return handle
        k32.CloseHandle(wt.HANDLE(handle))
    except (AttributeError, OSError):
        pass
    return None


def _drop(handle: Optional[int]) -> None:
    """A request made by _request ends: cleared, and its handle closed."""
    if handle is None:
        return
    try:
        k32 = ctypes.windll.kernel32
        k32.PowerClearRequest(wt.HANDLE(handle), 1)
        k32.CloseHandle(wt.HANDLE(handle))
    except (AttributeError, OSError):
        pass


class KeepAwake:
    """While on, Windows' idle timer does not put the PC to sleep (the screen may still turn off; closing a laptop's
    lid still sleeps it). Listed by ``powercfg /requests`` with the reason. On and off from any thread. While on, the
    request is made afresh every AWAKE_REFRESH_S and after the PC wakes up (renew, from _Keeper's thread); off ends it
    and, with the last one on, that thread."""

    def __init__(self, reason: str) -> None:
        self._reason = reason
        self._handle: Optional[int] = None     # the request set now (None: off)
        self._made = (0.0, 0.0)                # _clocks() when it was made
        self._woke = False                     # a late look saw a sleep: renewed at the next look Windows allows it
        self._keeper: Optional[_Keeper] = None
        self._lock = threading.Lock()

    def on(self) -> None:
        with self._lock:
            if self._handle is not None:
                return
            self._handle = _request(self._reason)
            if self._handle is None:
                return
            self._made, self._woke = _clocks(), False
            self._keeper = _keeper
            _keeper.add(self)

    def off(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
            keeper = self._keeper
        if handle is not None:
            if keeper is not None:
                keeper.discard(self)       # (outside the lock: the keeper's thread may be waiting for it in renew)
            _drop(handle)

    def renew(self, woke: bool = False) -> bool:
        """Made afresh if it is on and due: AWAKE_REFRESH_S awake since it was made, or the PC slept since (its count
        of the time asleep grew, or ``woke``: the keeper's look came late). The new request is set before the old one
        ends (no moment without one); if Windows refuses it the old one stays and the next look tries again. True when
        it was renewed."""
        with self._lock:
            if self._handle is None:
                return False
            self._woke = self._woke or woke
            now = _clocks()
            why = ("the PC slept" if now[1] - self._made[1] >= _SLEPT_S
                   else "the app stood still: the PC slept or was in standby" if self._woke
                   else "every 5 minutes" if now[0] - self._made[0] >= AWAKE_REFRESH_S else "")
            if not why:
                return False
            new = _request(self._reason)
            if new is None:
                return False
            old, self._handle, self._made, self._woke = self._handle, new, now, False
        _drop(old)
        (log.debug if why.startswith("every") else log.info)("Keeping the PC awake: the request was made afresh (%s)",
                                                             why)
        return True


class _Keeper:
    """One thread for every KeepAwake that is on: it looks every AWAKE_LOOK_S and renews those due. It starts with the
    first one turned on and ends with the last one turned off (off waits for it, so nothing of it runs on)."""

    def __init__(self) -> None:
        self._on: set[KeepAwake] = set()
        self._lock = threading.Lock()
        self._stop: Optional[threading.Event] = None
        self._thread: Optional[threading.Thread] = None
        self._looked = 0.0                     # _wall() at the last look, or when the thread started

    def add(self, k: KeepAwake) -> None:
        with self._lock:
            self._on.add(k)
            if self._stop is None:
                self._looked = _wall()
                self._stop = threading.Event()
                self._thread = threading.Thread(target=self._run, args=(self._stop,), name="keep-awake", daemon=True)
                self._thread.start()

    def discard(self, k: KeepAwake) -> None:
        with self._lock:
            if k._handle is None:              # (not if it was turned on again meanwhile)
                self._on.discard(k)
            if self._on or self._stop is None:
                return
            stop, thread = self._stop, self._thread
            self._stop = self._thread = None
        stop.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(5.0)

    def look(self) -> int:
        """Renew those due now; how many were. A look more than _LATE_S later than AWAKE_LOOK_S after the last one,
        by the wall clock, means this app stood still meanwhile (the PC slept, or was in a Modern Standby that
        Windows' count of the time asleep may not leave out): every one on is renewed then."""
        at = _wall()
        with self._lock:
            on = list(self._on)
            woke, self._looked = at - self._looked > AWAKE_LOOK_S + _LATE_S, at
        return sum(1 for k in on if k.renew(woke))

    def _run(self, stop: threading.Event) -> None:
        while not stop.wait(AWAKE_LOOK_S):
            try:
                self.look()
            except Exception:  # noqa: BLE001 - the request made first stays
                log.debug("Renewing the keep-awake request failed", exc_info=True)


_keeper = _Keeper()


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", wt.DWORD), ("BatteryFullLifeTime", wt.DWORD)]


def _power_status() -> Optional[_PowerStatus]:
    s = _PowerStatus()
    try:
        return s if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) else None
    except (AttributeError, OSError):
        return None


def on_battery() -> bool:
    """The PC runs on its battery now (unplugged): GetSystemPowerStatus's AC line is off. False when it is plugged in,
    has no battery, or Windows can't say (the line is then unknown, 255)."""
    s = _power_status()
    return s is not None and s.ACLineStatus == 0
