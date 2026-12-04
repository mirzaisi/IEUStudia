"""A slide captured from a lecture's video, named the way the student reads it: by the page of the course's file it
shows ("Week06_Student.pdf p.14", the label a chat gives that file's page too), else by the moment it came on screen
("P2 14:05"), never by its number among the recording's captures. "Slide 7" (the 7th picture taken of that video) was
read as page 7 of the week's file, and the AI talked about the wrong slide.

Which page a capture shows comes from the lecture's taught map (taught.py: its runs of screens, each screen by its
number in the slide index, the same number as the capture's, with the page it landed on). Only screens that landed on
a page in one of those runs get a page; the others are named by their time. A map that is missing, or made before the
lecture's screens were read again, is made on the spot when a chat or study notes are built (``refresh``), within
FRESH_S and not while a lecture is being transcribed; the rest is left to the background worker (taught.TaughtWorker)
and the time names stand in until then. A map out of date only because the course's files changed is still used: a
page of a file already there rarely moves."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Iterable, Optional

from . import store

log = logging.getLogger("studia")

FRESH_S = 3.0        # making maps on the spot, at most this long per chat or notes built (one lecture: 20-450 ms,
                     # the course's pages 0.2-0.7 s once); a lecture left over gets its map from the background worker

_known: dict[str, tuple[int, int]] = {}     # a lecture's screens file → (its time, its map's) found current
_lock = threading.Lock()


def _mtime(path: Any) -> int:
    try:
        return os.stat(path).st_mtime_ns
    except (OSError, ValueError):
        return 0


def busy(svc: Any) -> bool:
    """Is a lecture being transcribed (the app's job queue: nothing is mapped on the spot then)?"""
    jobs = getattr(svc, "jobs", None)
    try:
        return bool(jobs is not None and jobs.busy())
    except Exception:  # noqa: BLE001 - not known: taken as not busy
        return False


def _needs_now(delivery_id: str) -> bool:
    """Is the recording's map missing, of an older kind, or made before its screens were read again (its capture
    numbers may be other captures now)? A map out of date only because the course's files changed is still used
    (names): it is made again by the background worker, not while the student waits."""
    from . import taught

    doc = taught.load(delivery_id)
    if doc is None or doc.get("v") != taught.MAP_V:
        return True
    screens = store.load_screens(delivery_id) or {}
    return str(screens.get("made") or "") != str(doc.get("screens") or "")


def refresh(lib: Any, course_id: str, delivery_ids: Iterable[str], budget: Optional[float] = None,
            busy: bool = False) -> int:
    """Make now the taught maps of these recordings that are missing or whose screens were read again since (as the
    background worker would), for at most ``budget`` seconds (FRESH_S). Returns how many were made. A map out of date
    only because the course's files changed (a week's file downloaded again, its text read) is left to the
    background worker: remaking every map of the course on each chat opened while a sync brings files in would cost
    seconds each time and rebuild the chat's material. Nothing is made while a lecture is being transcribed
    (``busy``: the worker waits for that too); the slides are named by their time until then. A recording found
    current is not looked at again until its screens or its map change."""
    from . import taught

    if busy:
        return 0
    budget = FRESH_S if budget is None else budget
    sig = None
    made = 0
    start = time.monotonic()
    for did in dict.fromkeys(str(d) for d in delivery_ids):
        where = str(store.screens_path(did))
        shot = _mtime(where)
        if not shot:
            continue                                  # its screens were never read: there is nothing to match
        key = (shot, _mtime(taught.taught_path(did)))
        with _lock:
            if _known.get(where) == key:
                continue
        if _needs_now(did):
            if time.monotonic() - start > budget:
                continue                              # (left to the background worker; looked at again next time)
            try:
                if sig is None:
                    sig = taught.files_sig(lib, course_id)
                doc = taught.map_recording(lib, did, course_id, taught.course_pages(lib, course_id, sig))
                if doc is not None:
                    taught.save(did, doc)
                    made += 1
            except Exception:  # noqa: BLE001 - its slides are named by their time instead
                log.warning("Mapping the screens of %s to the course's pages failed", did, exc_info=True)
            key = (shot, _mtime(taught.taught_path(did)))
        with _lock:
            _known[where] = key
    return made


SLACK_S = 0.15       # a run's times are kept to 0.1 s (taught._shows)


def _fits(doc: dict[str, Any], shows: list[tuple[int, float, float]]) -> bool:
    """Does the map still fit the recording's slide index (``shows``: taught._shows, read now)? Each of its runs
    starts when its first capture came on screen and ends when its last one went, and each capture it puts on a page
    is shown, under the same number, within the run. A capture taken again renumbers the slides before its screens
    are read again (and if reading them fails, the old screens and map stay until later): the old numbers then point
    to other pictures, and a slide would be named by a page it doesn't show."""
    starts: dict[int, list[float]] = {}
    ends: dict[int, list[float]] = {}
    spans: dict[int, list[tuple[float, float]]] = {}
    for index, t0, t1 in shows:
        starts.setdefault(index, []).append(t0)
        ends.setdefault(index, []).append(t1)
        spans.setdefault(index, []).append((t0, t1))
    for r in doc.get("runs") or []:
        shown = [int(i) for i, _ in r.get("shown") or []]
        if not shown:
            continue
        t0, t1 = float(r.get("t0") or 0), float(r.get("t1") or 0)
        if not any(abs(x - t0) <= SLACK_S for x in starts.get(shown[0], [])):
            return False
        if not any(abs(x - t1) <= SLACK_S for x in ends.get(shown[-1], [])):
            return False
        for index in shown:
            if not any(a <= t1 + SLACK_S and b >= t0 - SLACK_S for a, b in spans.get(index, [])):
                return False
    return True


def names(lib: Any, course_id: str, delivery_ids: Iterable[str]) -> dict[str, dict[int, tuple[str, int]]]:
    """The course-file page each recording's captured slides show: {recording: {capture number: ("Week06_Student.pdf",
    14)}} (the file as a chat labels its pages, chatslides.label_of; outputs/ai_copy.page_name), only captures whose
    screen landed on a page in one of the map's runs. Two captures of one page get the same page. A map that no
    longer fits the recording's captures (made before its screens were read again, or one whose captures were
    renumbered since, _fits) is not used: its numbers may be other captures now."""
    from . import taught
    from .chatslides import label_of

    files: dict[str, dict[str, Any]] | None = None
    out: dict[str, dict[int, tuple[str, int]]] = {}
    for did in dict.fromkeys(str(d) for d in delivery_ids):
        doc = taught.load(did)
        if not doc or not doc.get("runs"):
            continue
        screens = store.load_screens(did)
        if screens is not None and str(screens.get("made") or "") != str(doc.get("screens") or ""):
            continue
        if not _fits(doc, taught._shows(did)):
            continue
        if files is None:
            files = {str(m["resource_id"]): m for m in lib.materials(course_id, include_gone=True)}
        own: dict[int, tuple[str, int]] = {}
        for r in doc["runs"]:
            m = files.get(str(r.get("file")))
            if m is None:
                continue
            for index, page in r.get("shown") or []:
                own.setdefault(int(index), (label_of(m), int(page)))
        if own:
            out[did] = own
    return out


def stamp(delivery_id: str) -> int:
    """When the recording's map was last written (0: it has none), for what a chat's material is built from."""
    from . import taught

    return _mtime(taught.taught_path(delivery_id))
