"""The anonymous usage counts (the owner's decision, 15 Dec 2026): how many copies of IEUStudia are in use a day, a
week and a month, how many were installed, and which parts were used in a week. Nothing is sent but the download of
a tiny file from the project's own GitHub release "counts" (a prerelease, so never "latest": updates.py's lookup
skips it); GitHub's download counter of each file is the count. (Not named like the "usage" branch that keeps the
page: a tag and a branch of one name make every git command on that name ambiguous.) No ID, no cookie, no content, nothing about the
student: GitHub sees the address of any download, as it does for the update check.

Only an installed copy counts (not a run from source, the portable zip or a test home with STUDIA_HOME), only once
the student accepted the setup's notice, only after this way of counting was said (the setup's notice for a new
copy, one quiet note for a copy from before 5.0: appconfig's usage_notice) and only while Settings → About's "Count
me in, anonymously" is on (appconfig's usage_counts). With it, the per-version active.txt (updates.count_in).

The files, each downloaded by a copy at most:
  day.txt              once a calendar day        week.txt     once an ISO week
  month.txt            once a calendar month      install.txt  once ever, for a copy set up with 5.0 or later
  f-<feature>.txt      once a week for each part used the week before (the keys of FEATURES)
  dev-<kind>.txt       once a calendar month, the kind of PC (DEVICES, 5.3: the owner's decision, 22 Dec 2026)

The kind of PC is what can transcribe and who made the graphics, nothing more (no model, no memory size, no processor
name): "nvidia" (an NVIDIA card the speech model can run on, whatever Settings → Processor says and whether its
NVIDIA libraries are downloaded yet), "mac" (a Mac: Apple's graphics), or the processor and the graphics' maker,
"cpu-nvidia" (an NVIDIA card it can't use), "cpu-amd", "cpu-intel", "cpu-other" (none of these, or not known). It is
found out (device) only when it is due, from what the app already asks: nvidia-smi's answer about the speech model's
card, asked then (hardware.card_fits), and the display adapters' makers (hardware.graphics_brand). As a month's
copies each download one, a month's dev-*.txt give the split. Only for a copy told it is counted (appconfig's
device_told: 5.3's setup notice, or the note after the update).

Which parts were used is kept on this PC as a list of keys per ISO week (usage.json: no counts, no content), sent at
the first count of the next week and then forgotten. A day's, week's or month's file is noted before it goes, so a
count never goes twice; when the connection drops, what wasn't sent yet waits for the next count (never retried in
a loop). A period counts only when it is later than the one noted (a clock set back doesn't count again), and every
write of usage.json, by the window or the tray helper, holds usage.lock. Turned off midway, a count stops. .github/workflows/usage.yml reads the counters every day and keeps them on the repo's "usage" branch
(USAGE.md: the public page)."""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("studia")
TAG = "counts"                      # the GitHub release that holds the files (.github/workflows/usage.yml)
BRANCH = "usage"                    # the branch with the public page (USAGE.md): never the same name as TAG
PERIODS = ("day.txt", "week.txt", "month.txt")
INSTALL = "install.txt"
FEATURES = ("ask", "mic", "transcribe", "make-videos", "make-guide", "make-cheatsheet", "make-review", "make-quiz",
            "make-cards", "quiz-taken", "cards-studied", "exam-page", "calendar", "export")
PLAN_KINDS = {"videos": "make-videos", "pack": "make-guide", "sheet": "make-cheatsheet", "prep": "make-review",
              "quiz": "make-quiz", "cards": "make-cards"}       # plans.Scope.kind → its feature
DEVICES = ("nvidia", "cpu-nvidia", "cpu-amd", "cpu-intel", "cpu-other", "mac")   # dev-<kind>.txt, once a month
SPACE_S = 3.0                       # between two downloads of one count
AHEAD_DAYS = 40                     # a period noted further ahead than this was a wrong clock: forgotten
LOCK_WAIT_S = 0.05                  # between two looks at usage.lock while the other process holds it
_lock = threading.Lock()
_noted: set[tuple[str, str]] = set()   # (week, feature) already in usage.json: no disk write for each card studied


def files() -> list[str]:
    """Every file the "counts" release holds (the workflow makes sure they are there)."""
    return [*PERIODS, INSTALL, *(f"f-{k}.txt" for k in FEATURES), *(f"dev-{k}.txt" for k in DEVICES)]


def url(name: str) -> str:
    from .updates import RELEASES

    return f"{RELEASES}/download/{TAG}/{name}"


# ----------------------------------------------------------------------------- when
def _date() -> dt.date:
    return dt.date.today()


def _week(d: dt.date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _periods(d: dt.date) -> dict[str, str]:
    return {"day.txt": d.isoformat(), "week.txt": _week(d), "month.txt": d.strftime("%Y-%m")}


def again(now: str, noted: Any, ahead: str) -> bool:
    """A period counts again only when it is later than the one noted ("2026-12-14", "2026-W51", "2026-12": their
    strings sort as the periods do), so a clock set back and forward again doesn't count twice. One noted beyond
    ``ahead`` (AHEAD_DAYS from today) came from a clock that was wrong: forgotten, or it would stop the count for long.
    (updates.count_in uses it for active.txt too.)"""
    return not isinstance(noted, str) or not noted or now > noted or noted > ahead


# ----------------------------------------------------------------------------- may it count
def here() -> bool:
    """An installed copy (IEUStudia.app on a Mac counts as one), run as itself: not from source, not the portable zip,
    not with a test home."""
    from . import updates

    return updates.installed() and not os.environ.get("STUDIA_HOME", "").strip()


def allowed(cfg: Any = None) -> bool:
    from . import appconfig

    cfg = cfg or appconfig.load()
    return bool(cfg.usage_counts and cfg.terms_accepted and cfg.usage_notice) and here()


# ----------------------------------------------------------------------------- what is known
def _state_file() -> Path:
    from .paths import app_dir

    return app_dir() / "usage.json"


def _load() -> dict[str, Any]:
    try:
        d = json.loads(_state_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: dict[str, Any]) -> bool:
    p = _state_file()
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        return True
    except OSError:
        log.debug("Could not save %s", p, exc_info=True)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def _lock_file() -> Path:
    return _state_file().with_name("usage.lock")


def _claim() -> bool:
    """usage.json's note, by one process at a time (a lock left by a process that ended goes after a minute)."""
    p = _lock_file()
    for _ in range(2):
        try:
            os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return True
        except FileExistsError:
            try:
                if time.time() - p.stat().st_mtime < 60:
                    return False
                p.unlink()
            except OSError:
                return False
        except OSError:
            return False
    return False


def _release() -> None:
    try:
        _lock_file().unlink()
    except OSError:
        pass


def _claimed(tries: int) -> bool:
    """_claim, waiting a moment for the other process (it holds the lock only while it reads and writes the file)."""
    for i in range(tries):
        if _claim():
            return True
        if i + 1 < tries:
            time.sleep(LOCK_WAIT_S)
    return False


def used(feature: str) -> None:
    """A part of the app was used: its key is kept for this week (only the key). Never raises, never slows the page
    (at most a quarter of a second when the other process is writing usage.json; then the next use notes it)."""
    if feature not in FEATURES:
        return
    week = _week(_date())
    if (week, feature) in _noted:
        return
    try:
        if not allowed():
            return
        with _lock:
            if not _claimed(5):                   # read and written under the file's lock: a count's note isn't undone
                return
            try:
                st = _load()
                weeks = st.get("used") if isinstance(st.get("used"), dict) else {}
                keys = [k for k in weeks.get(week) or [] if k in FEATURES]
                if feature not in keys:
                    weeks[week] = keys + [feature]
                    st["used"] = weeks
                    if not _save(st):
                        return
            finally:
                _release()
        _noted.add((week, feature))
    except Exception:  # noqa: BLE001 - only a count
        log.debug("Could not note a part used", exc_info=True)


def used_plan(kind: str) -> None:
    used(PLAN_KINDS.get(kind, ""))


def forget() -> None:
    """The switch was turned off: the parts kept for this week and anything waiting to go are dropped."""
    with _lock:
        _noted.clear()
        held = _claimed(40)                       # (up to 2 s; without it, dropped all the same)
        try:
            st = _load()
            if st.pop("used", None) is not None or st.pop("send", None) is not None:
                _save(st)
        finally:
            if held:
                _release()


# ----------------------------------------------------------------------------- the kind of PC
def device() -> str:
    """This PC's kind, one of DEVICES: what can transcribe, and who made the graphics (see the top)."""
    from . import hardware

    if hardware.MAC:
        return "mac"                              # (IEUStudia.app is Apple silicon only)
    # nvidia-smi asked now, not the speech model's answer kept for the run (hardware._card_now): that one would be
    # last month's in a tray helper left running, and taken this early it would hide a driver updated before the
    # first lecture of the run from the speech model
    gpu = hardware.nvidia_gpu()
    if hardware.card_fits(gpu):
        return "nvidia"
    maker = "nvidia" if gpu.get("present") else hardware.graphics_brand()
    return f"cpu-{maker}" if f"cpu-{maker}" in DEVICES else "cpu-other"


def _device_due(cfg: Any, today: dt.date) -> str:
    """The kind of PC when this month's isn't counted yet ("" otherwise, or when it can't be found out): looked at
    before the count takes usage.lock, so nvidia-smi never holds the lock (the count notes it again under the lock)."""
    if not cfg.device_told:
        return ""
    month, ahead = today.strftime("%Y-%m"), (today + dt.timedelta(days=AHEAD_DAYS)).strftime("%Y-%m")
    if not again(month, _load().get("device"), ahead):
        return ""
    try:
        kind = device()
    except Exception:  # noqa: BLE001 - only a count: not this time
        log.debug("The kind of PC couldn't be found out", exc_info=True)
        return ""
    return kind if kind in DEVICES else ""


# ----------------------------------------------------------------------------- counting
def _due(st: dict[str, Any], cfg: Any, today: dt.date, kind: str = "") -> list[str]:
    """What this count downloads, noted in ``st`` as sent (the caller saves it before anything goes). ``kind``: the
    kind of PC, when its month's count was found due (_device_due)."""
    out: list[str] = []
    now, ahead = _periods(today), _periods(today + dt.timedelta(days=AHEAD_DAYS))
    for name in PERIODS:
        if again(now[name], st.get(name), ahead[name]):
            out.append(name)
            st[name] = now[name]
    if kind in DEVICES and cfg.device_told and again(now["month.txt"], st.get("device"), ahead["month.txt"]):
        out.append(f"dev-{kind}.txt")             # (only the month is noted: not which kind)
        st["device"] = now["month.txt"]
    weeks = st.get("used") if isinstance(st.get("used"), dict) else {}
    last = _week(today - dt.timedelta(days=7))
    if "week.txt" in out:                         # a new week: last week's parts go, and older ones are forgotten
        send = [f"f-{k}.txt" for k in weeks.get(last) or [] if k in FEATURES]
        st["send"] = list(dict.fromkeys([*(st.get("send") or []), *send]))
        weeks = {w: k for w, k in weeks.items() if w == now["week.txt"]}
        st["used"] = weeks
    if not st.get("install") and cfg.usage_notice == "setup":
        out.append(INSTALL)
        st["install"] = now["day.txt"]
    pending = [n for n in st.get("send") or [] if isinstance(n, str) and n.startswith("f-")]
    out += pending
    st["send"] = []
    return out


def _put_back(names: list[str]) -> None:
    """Not sent (the connection dropped): these go with the next count."""
    if not names:
        return
    with _lock:
        if not _claimed(40):                      # (the other process is writing: these wait for no count then)
            return
        try:
            st = _load()
            for name in names:
                if name in PERIODS or name == INSTALL:
                    st.pop("install" if name == INSTALL else name, None)
                elif name.startswith("dev-"):
                    st.pop("device", None)        # (found out again at the next count)
                else:
                    st["send"] = list(dict.fromkeys([*(st.get("send") or []), name]))
            _save(st)
        finally:
            _release()


def count(session: Any = None, sleep: Callable[[float], None] = time.sleep) -> list[str]:
    """The counts that are due now (called with the update look, by the app's loop and the background helper,
    whether or not the update check is on). The names of the files asked for. The switch is looked at again before
    each file: turned off meanwhile, the rest doesn't go."""
    from . import appconfig, updates

    cfg = appconfig.load()
    if not allowed(cfg):
        return []
    s = session or updates._count_session()
    updates.count_in(s)                           # this version's active.txt, once a day (its own note)
    today = _date()
    kind = _device_due(cfg, today)
    with _lock:
        if not _claim():                          # the window and the tray helper at the same moment: one counts
            return []
        try:
            st = _load()
            due = _due(st, cfg, today, kind)
            if not due or not _save(st):          # a note that can't be kept sends nothing, or every look would count
                return []
        finally:
            _release()
    asked: list[str] = []
    for i, name in enumerate(due):
        if i:
            sleep(SPACE_S)
            if not allowed():                     # "Count me in" turned off during the pauses: nothing more goes
                log.info("Usage count stopped: turned off")
                break
        try:
            r = s.get(url(name), timeout=(10, 20))
            asked.append(name)
            close = getattr(r, "close", None)
            if close is not None:
                close()
            # (the release or this file isn't there yet: the workflow adds what usage_snapshot.py --files lists. A 404
            # is noted as sent all the same: never asked again before its next period, so never a loop)
            if getattr(r, "status_code", 0) != 200:
                log.debug("Usage count: HTTP %s for %s", getattr(r, "status_code", 0), name)
        except Exception as exc:  # noqa: BLE001 - offline, blocked: the rest waits for the next count
            asked.append(name)                            # (it may have reached GitHub: not again)
            log.debug("Usage count stopped at %s: %s", name, exc)
            _put_back(due[i + 1:])
            break
    if asked:
        log.info("Counted in anonymously: %s", ", ".join(asked))
    return asked
