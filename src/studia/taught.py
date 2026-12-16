"""What was taught (4.3): each lecture's screens matched to the pages of the course's files, without AI.

A lecture's screens (screens.py: ``<delivery>.screens.json``, each slide's or board's words as PowerPoint or the
screen reader gave them) are set against every page of the course's files (lib.material_pages) as character trigrams
weighted by TF-IDF (``Pages``: made once per course and kept while its files stay the same). A screen lands on a
page when their likeness (cosine) is at least MATCH and MARGIN above the best page elsewhere (another file, or more
than DUP pages away in the same one: a deck's build-up steps are near copies of each other). One screen alone can land
wrong (an exam-rules slide on a week-1 page), so only runs are kept: RUN_MIN or more screens in one file, each going
back at most NEAR pages or forward at most JUMP (worked examples a few pages each), or one screen with its page's own
words (SURE: PowerPoint's text, a clean reading). They are kept as ``<delivery>.taught.json`` next to its screens::

    {"v": 1, "made": "2026-12-03T20:10:00", "files": "<the course files' signature>", "screens": "<screens.json's made>",
     "read": 41, "matched": 33,
     "runs": [{"file": "52897", "first": 1, "last": 15, "t0": 125.0, "t1": 2710.5, "shown": [[3, 1], [4, 2]]}]}

``read``: the screens with enough words to match; ``shown``: each screen of a run (its number in the timeline) and the
page it landed on. Measured on a student's four courses (Dec 2026, 97 lectures): 79 % of the screens with words land on
a page, 77 % in runs; of 30 in runs with the lowest likeness (under 0.6) checked by eye, 28 in the right file and
topic. A lecture takes 20-450 ms, a course's pages 0.2-0.7 s once.

Made in the background (TaughtWorker), one lecture at a time, below normal priority and never while a lecture is
transcribed: the lectures whose screens were read since, and once each lecture read before 4.3. A map is made again
when the course's files change (a week's slides downloaded later) or the lecture's screens are read again.

Shown where students look, without AI: the lecture page ("Taught from Week06_Student pp.1–15", ``day_chips``), the
Exam room (``exam_part``: how far class got by the last class before it, the files of its weeks not seen in the
recorded part, class days recorded only in part, and the lecturer's spoken scope, alerts.scope_cue), and Export for
AI chat ("(≈ F3 p.18)" after each screen, ``screen_pages``; "Taught up to" in 00 Start here.md, ``kit_lines``). It
never says "not examinable": a page not seen in a recorded lecture may still have been taught (on the board, in a part
not recorded, in another section)."""

from __future__ import annotations

import collections
import dataclasses as dc
import datetime as dt
import hashlib
import json
import logging
import math
import re
import statistics
import threading
import time
import unicodedata
from typing import Any, Callable, Iterable, Optional

from . import store

log = logging.getLogger("studia")

MAP_V = 1
PAGE_MIN = 30           # trigrams a page needs to be matched against (a title page, a blank one: left out)
SCREEN_MIN = 25         # ... and a screen to be matched at all
MATCH = 0.35            # the likeness a screen needs with its page
MARGIN = 0.03           # ... above the best page elsewhere
DUP = 2                 # pages this close in the same file aren't "elsewhere" (a slide's build-up steps)
NEAR = 4                # a run of screens in one file goes back this many pages at most (the lecturer goes back)
JUMP = 10               # ... and forward this many (worked examples a few pages each, pages the reader missed)
RUN_MIN = 2             # screens a run needs to be kept
SURE = 0.9              # ... unless its screen has the page's own words (PowerPoint's text, a clean reading)
SHORT = 0.6             # a class day recorded under this share of its usual length is "recorded only in part"


# ----------------------------------------------------------------------------- words as trigrams
def fold(text: str) -> str:
    """Lower case without accents, the Turkish dotless i as i: "Olasılık Dağılımı" → "olasilik dagilimi"."""
    s = unicodedata.normalize("NFKD", str(text or "").replace("İ", "i").replace("I", "i").lower().replace("ı", "i"))
    return "".join(c for c in s if not unicodedata.combining(c))


def grams(text: str) -> collections.Counter:
    """The character trigrams of the words of three letters or more, each word with its edges ("_bin", "nom_")."""
    out: collections.Counter = collections.Counter()
    for w in re.sub(r"[^a-z0-9]+", " ", fold(text)).split():
        if len(w) >= 3:
            w = f"_{w}_"
            out.update(w[i:i + 3] for i in range(len(w) - 2))
    return out


# ----------------------------------------------------------------------------- the course's pages
def files_sig(lib: Any, course_id: str) -> str:
    """What the course's pages are made from: its files with their text read (a file downloaded again, or a new
    week's file, changes it)."""
    rows = sorted((m["resource_id"], int(m.get("pages") or 0), m.get("downloaded_at") or "")
                  for m in lib.materials(course_id) if m.get("text_status") == "done")
    return hashlib.sha1(repr(rows).encode("utf-8")).hexdigest()[:16]


@dc.dataclass
class Pages:
    """The course's pages as TF-IDF trigram vectors, by trigram: the pages that have it and its weight in each."""
    sig: str
    keys: list[tuple[str, int]]                       # (file, page number) of each page matched against
    idf: dict[str, float]
    post: dict[str, tuple[Any, Any]]                  # trigram → (page positions, weights): numpy arrays
    block: list[tuple[int, int]]                      # each page's file: its first position and the one after its last

    @property
    def unknown(self) -> float:                       # the weight of a trigram no page has
        return math.log(len(self.keys) + 1) + 1


def build_pages(lib: Any, course_id: str, sig: str = "") -> Pages:
    import numpy as np

    keys: list[tuple[str, int]] = []
    vecs: list[collections.Counter] = []
    df: collections.Counter = collections.Counter()
    from .materials import private_file, text_lists_students

    for m in sorted(lib.materials(course_id), key=lambda m: m["resource_id"]):
        if m.get("text_status") != "done" or private_file(lib, m):     # (grades by its or its announcement's name)
            continue
        texts = lib.material_pages(m["resource_id"])
        if text_lists_students(texts):                # a class list: never a lecture's page (and kept out of it)
            continue
        for n, text in enumerate(texts, 1):
            g = grams(text)
            if sum(g.values()) >= PAGE_MIN:
                keys.append((m["resource_id"], n))
                vecs.append(g)
                df.update(g.keys())
    total = len(keys)
    idf = {k: math.log((total + 1) / (v + 1)) + 1 for k, v in df.items()}
    lists: dict[str, tuple[list[int], list[float]]] = collections.defaultdict(lambda: ([], []))
    for i, g in enumerate(vecs):
        v = {k: (1 + math.log(x)) * idf[k] for k, x in g.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        for k, x in v.items():
            a, b = lists[k]
            a.append(i)
            b.append(x / norm)
    post = {k: (np.array(a, dtype=np.int32), np.array(b, dtype=np.float64)) for k, (a, b) in lists.items()}
    block: list[tuple[int, int]] = []
    start = 0
    for i in range(total + 1):
        if i == total or (i and keys[i][0] != keys[i - 1][0]):
            block += [(start, i)] * (i - start)
            start = i
    return Pages(sig or files_sig(lib, course_id), keys, idf, post, block)


_pages: dict[tuple[str, str], Pages] = {}          # (home's library, course) → its pages, while its files stay the same
_pages_lock = threading.Lock()


def course_pages(lib: Any, course_id: str, sig: str = "") -> Pages:
    sig = sig or files_sig(lib, course_id)
    key = (str(getattr(lib, "path", "")), course_id)
    with _pages_lock:
        hit = _pages.get(key)
    if hit is not None and hit.sig == sig:
        return hit
    made = build_pages(lib, course_id, sig)
    with _pages_lock:
        _pages[key] = made
    return made


def best_page(pages: Pages, g: collections.Counter) -> Optional[tuple[str, int, float]]:
    """The page a screen's trigrams land on: (file, page, likeness), or None when none is close enough or another
    page elsewhere is about as close."""
    import numpy as np

    if not pages.keys:
        return None
    v = {k: (1 + math.log(x)) * pages.idf.get(k, pages.unknown) for k, x in g.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    s = np.zeros(len(pages.keys))
    for k, x in v.items():
        p = pages.post.get(k)
        if p is not None:
            s[p[0]] += (x / norm) * p[1]
    i = int(np.argmax(s))
    top = float(s[i])
    if top < MATCH:
        return None
    rid, page = pages.keys[i]
    a, b = pages.block[i]
    for j in range(a, b):                              # its own neighbourhood isn't "elsewhere"
        if abs(pages.keys[j][1] - page) <= DUP:
            s[j] = 0.0
    if top - float(s.max()) < MARGIN:
        return None
    return rid, page, round(top, 3)


# ----------------------------------------------------------------------------- one lecture
def taught_path(delivery_id: str) -> Any:
    return store.transcripts_dir() / f"{delivery_id}.taught.json"


def load(delivery_id: str) -> Optional[dict[str, Any]]:
    """A recording's map (the module's doc), None when it has none or it can't be read."""
    try:
        doc = json.loads(taught_path(delivery_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("runs"), list) else None


def save(delivery_id: str, doc: dict[str, Any]) -> None:
    path = taught_path(delivery_id)
    # (a name of its own per thread: the chat page and a lecture's page can map the same lecture at the same moment)
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    with open(tmp, "wb") as f:
        f.write(json.dumps(doc, ensure_ascii=False).encode("utf-8"))
    store._swap_in(tmp, path)


def _shows(delivery_id: str) -> list[tuple[int, float, float]]:
    """The recording's screens in time order, (number, start, end), a screen shown again right after itself once.
    From the timeline's own file: its times are known even where a picture was deleted since."""
    from .slides import load_index

    out: list[list[Any]] = []
    for s in sorted(load_index(store.slides_path(delivery_id)), key=lambda s: (s.t, s.index)):
        if out and out[-1][0] == s.index:
            out[-1][2] = max(out[-1][2], s.end)
        else:
            out.append([s.index, float(s.t), float(s.end)])
    return [(int(i), round(a, 1), round(b, 1)) for i, a, b in out]


def _goes_on(run: dict[str, Any], rid: str, first: int, last: int) -> bool:
    """Do pages first…last of file ``rid`` carry on this run (forward up to JUMP pages, back up to NEAR)?"""
    return run["file"] == rid and run["first"] - NEAR <= last and first <= run["last"] + JUMP


def make_runs(shows: list[tuple[int, float, float]], hits: dict[int, tuple[str, int, float]]) -> list[dict[str, Any]]:
    """The runs of screens on nearby pages of one file (a screen that landed nowhere doesn't break one), those of
    RUN_MIN screens or more (or one screen with its page's own words), then neighbours of one file joined (a stray
    screen between them dropped)."""
    runs: list[dict[str, Any]] = []
    cur: Optional[dict[str, Any]] = None
    for index, t0, t1 in shows:
        hit = hits.get(index)
        if hit is None:
            continue
        rid, page, score = hit
        if cur is not None and _goes_on(cur, rid, page, page):
            cur["first"], cur["last"] = min(cur["first"], page), max(cur["last"], page)
            cur["t1"] = t1
            cur["shown"].append([index, page])
            cur["top"] = max(cur["top"], score)
        else:
            cur = {"file": rid, "first": page, "last": page, "t0": t0, "t1": t1, "shown": [[index, page]], "top": score}
            runs.append(cur)
    out: list[dict[str, Any]] = []
    for r in runs:
        if len({i for i, _ in r["shown"]}) < RUN_MIN and r["top"] < SURE:
            continue
        del r["top"]
        last = out[-1] if out else None
        if last is not None and _goes_on(last, r["file"], r["first"], r["last"]):
            last.update(first=min(last["first"], r["first"]), last=max(last["last"], r["last"]), t1=r["t1"])
            last["shown"] += r["shown"]
        else:
            out.append(r)
    return out


def map_recording(lib: Any, delivery_id: str, course_id: str, pages: Optional[Pages] = None) -> Optional[dict[str, Any]]:
    """A recording's map, made now (None when its screens were never read)."""
    doc = store.load_screens(delivery_id)
    if doc is None:
        return None
    pages = pages or course_pages(lib, course_id)
    hits: dict[int, tuple[str, int, float]] = {}
    read = 0
    for k, s in (doc.get("screens") or {}).items():
        if not isinstance(s, dict) or not str(k).isdigit():
            continue
        g = grams(f"{s.get('title') or ''} {s.get('text') or ''}")
        if sum(g.values()) < SCREEN_MIN:
            continue
        read += 1
        got = best_page(pages, g)
        if got is not None:
            hits[int(k)] = got
    return {"v": MAP_V, "made": dt.datetime.now().replace(microsecond=0).isoformat(), "files": pages.sig,
            "screens": str(doc.get("made") or ""), "read": read, "matched": len(hits),
            "runs": make_runs(_shows(delivery_id), hits)}


def stale(delivery_id: str, sig: str) -> bool:
    """Is the recording's map missing or out of date (other course files, its screens read again)?"""
    doc = load(delivery_id)
    if doc is None or doc.get("v") != MAP_V or doc.get("files") != sig:
        return True
    screens = store.load_screens(delivery_id) or {}
    return str(screens.get("made") or "") != str(doc.get("screens") or "")


def _stamp(delivery_id: str) -> int:
    try:
        return store.screens_path(delivery_id).stat().st_mtime_ns
    except OSError:
        return 0


# ----------------------------------------------------------------------------- in the background
class TaughtWorker:
    """Makes the maps in the background: a lecture whose screens were just read first (``poke``), then every
    transcribed lecture whose map is missing or out of date (newest first: once for the lectures read before 4.3),
    looked at again every AGAIN_S. One lecture at a time, below normal priority, never while a lecture is being
    transcribed (the work waits for the queue to empty)."""

    START_S = 120.0      # after the app starts
    PACE_S = 0.5         # between two lectures (one takes ~20-300 ms)
    BUSY_S = 30.0        # a lecture is being transcribed: looked at again after this
    AGAIN_S = 600.0      # every lecture looked at again (a file read since, screens read again)

    def __init__(self, svc: Any) -> None:
        self.svc = svc
        self._cv = threading.Condition()
        self._poked: "collections.OrderedDict[str, None]" = collections.OrderedDict()
        self._seen: dict[str, tuple[str, int]] = {}     # lecture → (files' signature, its screens' stamp) found current
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.made = 0

    def start(self, delay: Optional[float] = None) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, args=(self.START_S if delay is None else delay,),
                                        name="taught", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        with self._cv:
            self._cv.notify_all()

    def poke(self, delivery_id: str) -> None:
        """A lecture's screens were (read) again: its map next, once nothing is being transcribed."""
        with self._cv:
            self._poked[str(delivery_id)] = None
            self._cv.notify_all()

    def _busy(self) -> bool:
        jobs = getattr(self.svc, "jobs", None)
        return bool(jobs is not None and jobs.busy())

    def _run(self, delay: float) -> None:
        try:
            from .osutil import calm_thread

            calm_thread()                                  # below normal: what the student does comes first
        except Exception:  # noqa: BLE001 - only a priority
            log.debug("The map's thread stays at its priority", exc_info=True)
        self._stop.wait(delay)
        while not self._stop.is_set():
            if self._busy():
                self._stop.wait(self.BUSY_S)
                continue
            try:
                todo = self.todo()
            except Exception:  # noqa: BLE001 - the library busy or changed: looked at again later
                log.warning("Finding the lectures to map failed", exc_info=True)
                todo = []
            for did, course_id in todo:
                if self._stop.is_set() or self._busy():
                    break
                self.make(did, course_id)
                self._stop.wait(self.PACE_S)
            if not todo:
                with self._cv:
                    if not self._poked and not self._stop.is_set():
                        self._cv.wait(self.AGAIN_S)

    def todo(self) -> list[tuple[str, str]]:
        """The lectures to map now: those poked, then those whose map is missing or out of date, newest first."""
        lib = self.svc.lib
        with self._cv:
            poked = list(self._poked)
            self._poked.clear()
        done = lib.transcribed_ids()
        sigs: dict[str, str] = {}
        out: list[tuple[str, str]] = []
        for did in poked:
            rec = lib.get_recording(did)
            if rec is not None and did in done:
                out.append((did, rec.course_id))
        known = {d for d, _ in out}
        for rec in sorted((r for r in lib.recordings() if r.delivery_id in done), key=lambda r: r.start, reverse=True):
            did = rec.delivery_id
            if did in known:
                continue
            stamp = _stamp(did)
            if not stamp:
                continue                                   # its screens were never read
            if rec.course_id not in sigs:
                sigs[rec.course_id] = files_sig(lib, rec.course_id)
            key = (sigs[rec.course_id], stamp)
            if self._seen.get(did) == key:
                continue
            if stale(did, key[0]):
                out.append((did, rec.course_id))
            else:
                self._seen[did] = key
        return out

    def make(self, delivery_id: str, course_id: str) -> Optional[dict[str, Any]]:
        """Map one lecture now and keep it (None when its screens were never read, or it failed). One that can't be
        mapped (its screens' file unreadable, its map not saved) is tried again only when its screens or the course's
        files change, it is poked or the app starts again: not on every look-round, twice a second."""
        lib = self.svc.lib
        sig: Optional[str] = None
        stamp = 0
        try:
            sig = files_sig(lib, course_id)
            stamp = _stamp(delivery_id)
            doc = map_recording(lib, delivery_id, course_id, course_pages(lib, course_id, sig))
            if doc is None:
                self._seen[delivery_id] = (sig, stamp)
                return None
            save(delivery_id, doc)
            self._seen[delivery_id] = (sig, stamp)
            self.made += 1
            return doc
        except Exception:  # noqa: BLE001 - one lecture never stops the others
            log.warning("Mapping the screens of %s to the course's pages failed", delivery_id, exc_info=True)
            if sig is not None:
                self._seen[delivery_id] = (sig, stamp)
            return None


# ----------------------------------------------------------------------------- the lecture page
def _names(lib: Any, course_id: str) -> dict[str, dict[str, Any]]:
    return {m["resource_id"]: m for m in lib.materials(course_id, include_gone=True)}


def _file_name(m: dict[str, Any]) -> str:
    return str(m.get("title") or m.get("file_name") or "")


def day_chips(lib: Any, course_id: str, parts: Iterable[tuple[int, str]]) -> list[dict[str, Any]]:
    """A class day's "Taught from Week06_Student pp.1–15": each file its screens landed on, in the order class got to
    it, with its pages (first to last) and each stretch (part, times, pages). ``parts``: (part number, recording)."""
    from .outputs.common import format_ts

    names = _names(lib, course_id)
    out: dict[str, dict[str, Any]] = {}
    for part, did in parts:
        for r in (load(did) or {}).get("runs") or []:
            m = names.get(r.get("file"))
            if m is None:
                continue
            c = out.get(r["file"])
            if c is None:
                c = out[r["file"]] = {"id": r["file"], "name": _file_name(m), "pages": int(m.get("pages") or 0),
                                      "first": r["first"], "last": r["last"], "part": part, "t": r["t0"], "spans": []}
            c["first"], c["last"] = min(c["first"], r["first"]), max(c["last"], r["last"])
            c["spans"].append({"part": part, "t0": r["t0"], "t1": r["t1"], "from": format_ts(r["t0"]),
                               "to": format_ts(r["t1"]), "first": r["first"], "last": r["last"]})
    return list(out.values())


def screen_pages(delivery_id: str) -> dict[int, tuple[str, int]]:
    """Each screen of a lecture that landed on a page in one of its runs: number → (file, page)."""
    out: dict[int, tuple[str, int]] = {}
    for r in (load(delivery_id) or {}).get("runs") or []:
        for index, page in r.get("shown") or []:
            out.setdefault(int(index), (str(r["file"]), int(page)))
    return out


# ----------------------------------------------------------------------------- the Exam room
def own_days(lib: Any, settings: Any, course_id: str) -> list[dict[str, Any]]:
    """The student's class days, oldest first: {"day_key", "date", "kind", "ids" (the parts of their own section,
    in time order), "duration_s", "live" (a part still being recorded)}. As the course page counts them: no
    duplicate, hidden or too short part; another section's own day left out; a day two sections share, only your
    section's parts when you follow yours."""
    from .sections import available_sections, classify, guess_my_section

    course = lib.get_course(course_id)
    if course is None:
        return []
    recs = lib.recordings(course_id)
    prefs = settings.prefs(course_id)
    sections = available_sections(recs)
    mine = classify(course, recs, prefs.my_section or guess_my_section(course)) if sections else {}
    follow = len(sections) > 1 and prefs.show_mode != "all"
    least = float(getattr(settings, "min_duration_s", 0) or 0)
    by_day: dict[str, list[Any]] = collections.defaultdict(list)
    for r in recs:
        if r.duplicate_of or r.hidden or 0 < r.duration_s < least or not r.day_key:
            continue
        by_day[r.day_key].append(r)
    out = []
    for key, rs in by_day.items():
        flags = [mine.get(r.delivery_id) for r in rs]
        if all(f is False for f in flags):
            continue
        own = sorted([r for r in rs if mine.get(r.delivery_id) is not False] if follow else rs, key=lambda r: r.start)
        bits = (key.split("|") + ["", ""])[:3]
        out.append({"day_key": key, "date": bits[1], "kind": (bits[2] or "lecture").lower(),
                    "ids": [r.delivery_id for r in own], "duration_s": float(sum(r.duration_s for r in own)),
                    "live": any(r.live for r in own)})
    return sorted(out, key=lambda x: (x["date"], x["day_key"]))


def _week_of(d: dict[str, Any], day: str) -> Optional[int]:
    for w in d.get("weeks") or []:
        if w.get("start") and w["start"] <= day <= (w.get("end") or w["start"]):
            return int(w["no"])
    return None


def _file_weeks(d: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The course's weekly files: id → {"id", "name", "week" (the first week it is listed in), "pages", "text"}."""
    out: dict[str, dict[str, Any]] = {}
    for w in sorted(d.get("weeks") or [], key=lambda w: w["no"]):
        for u in w.get("units") or []:
            for m in u.get("materials") or []:
                out.setdefault(m["id"], {"id": m["id"], "name": m.get("title") or m.get("file_name") or "",
                                         "week": int(w["no"]), "pages": int(m.get("pages") or 0),
                                         "text": m.get("text") == "done", "gone": bool(m.get("gone")),
                                         "title": m.get("title") or "", "file_name": m.get("file_name") or ""})
    return out


def _several(run: dict[str, Any]) -> bool:
    """A run of RUN_MIN screens or more. One screen alone (kept with its page's own words, SURE) shows on the lecture
    page and in the export, but never says how far class got: a lecturer shows one slide of a later week's file (an
    outline, a slide two files share) long before class gets there."""
    return len({i for i, _ in run.get("shown") or []}) >= RUN_MIN


def _reached(days: list[dict[str, Any]], weekly: dict[str, dict[str, Any]], upto: str) -> Optional[dict[str, Any]]:
    """How far class got by the end of ``upto`` (a day): the furthest page of a weekly file, by its week then its
    page, that a run of a lecture's screens landed on."""
    best: Optional[dict[str, Any]] = None
    for x in days:
        if x["date"] > upto or x["kind"] == "lab":
            continue
        for r in x["runs"]:
            f = weekly.get(r["file"])
            if f is None or not _several(r):
                continue
            if best is None or (f["week"], r["last"]) > (best["week"], best["page"]):
                best = {"id": f["id"], "name": f["name"], "page": int(r["last"]), "pages": f["pages"],
                        "week": f["week"], "date": x["date"], "day_key": x["day_key"]}
    return best


def usual_lengths(rows: Iterable[tuple[str, float, str]], least: int = 1) -> Callable[[str, str], float]:
    """A class day's usual length in seconds, to tell a day recorded only in part, from the class days ``rows``
    ((date, duration_s, kind)): of its kind, the median of its weekday's days when that weekday has two or more (a
    course that meets 2 hours on Monday and Wednesday and 1 on Friday), else the median of all the kind's days; 0 for
    a kind with fewer than ``least`` days (no usual day yet). Used as ``usual(kind, date)`` by the Exam room
    (_usual_lengths) and the cheatsheet's Taught in line (cheatsheet._usual_days)."""
    by_kind: dict[str, list[tuple[int, float]]] = collections.defaultdict(list)
    for day, s, kind in rows:
        by_kind[kind].append((dt.date.fromisoformat(day).weekday(), float(s)))
    whole: dict[str, float] = {}
    each: dict[tuple[str, int], float] = {}
    for kind, held in by_kind.items():
        if len(held) < max(1, least):
            continue
        whole[kind] = statistics.median([s for _, s in held])
        by_day: dict[int, list[float]] = collections.defaultdict(list)
        for wd, s in held:
            by_day[wd].append(s)
        each.update({(kind, wd): statistics.median(v) for wd, v in by_day.items() if len(v) >= 2})

    def usual(kind: str, day: str) -> float:
        if kind not in whole:
            return 0.0
        return each.get((kind, dt.date.fromisoformat(day).weekday()), whole[kind])

    return usual


def _usual_lengths(days: list[dict[str, Any]]) -> Callable[[str], float]:
    """A class day's usual length (seconds) by its date, of the course's class days other than labs (usual_lengths;
    0 with none held yet)."""
    usual = usual_lengths((x["date"], x["duration_s"], "class") for x in days
                          if x["kind"] != "lab" and x["duration_s"] > 0 and not x.get("live"))
    return lambda day: usual("class", day)


def _scope_weeks(d: dict[str, Any], e: dict[str, Any], s: dict[str, Any], days: list[dict[str, Any]],
                 weekly: dict[str, dict[str, Any]]) -> tuple[list[int], Optional[dict[str, Any]]]:
    """The weeks a scope said in class gives (and the page class had reached by then, for "up to today")."""
    day = str(s.get("date") or "")[:10]
    said_in = _week_of(d, day)
    page = None
    if s.get("rel") == "only":
        that = [weekly[r["file"]]["week"] for x in days if x["date"] == day for r in x["runs"]
                if r["file"] in weekly and _several(r)]
        return (sorted(set(that)) or ([said_in] if said_in else [])), None
    if s.get("rel") == "week":
        last = int(s.get("week") or 0) or None
    else:
        page = _reached(days, weekly, day)
        last = page["week"] if page else said_in
    if not last:
        return [], None
    first = 1 if s.get("from_start") else int(s.get("first") or 0) or min(e.get("weeks") or [last])   # ("weeks 3 to 6")
    return (list(range(first, last + 1)) if first <= last else []), page


def exam_part(lib: Any, settings: Any, d: dict[str, Any], e: dict[str, Any], on: dict[str, Any],
              today: dt.date) -> Optional[dict[str, Any]]:
    """What the Exam room says of what was taught before an assessment (None: nothing to say):
      reached   - how far class got by the last class before it ({"id", "name", "page", "pages", "week", "date"}; runs
                  of RUN_MIN screens or more only, as for not_shown and the weeks of "only today's topics"),
      last      - that last class ({"date", "day_key", "mapped"}) and ``left``: classes still to come before it
                  (today's, while it is being recorded, too),
      not_shown - the files of its weeks after that week that no recorded lecture showed (``more``: how many else),
      short     - its weeks' class days recorded only in part ({"date", "day_key", "minutes", "usual"}: against the
                  usual length of that weekday's classes, _usual_lengths),
      unmapped  - its weeks' transcribed class days whose screens landed on no page,
      suggest   - the weeks up to the one reached, to use with one click (a midterm or the final only, when its
                  weeks were not announced, class is over before it and the last class was recorded whole and its
                  screens were matched),
      spoken    - what the lecturer said in class about its scope, with the weeks that gives."""
    from .examroom import _about, _every

    days = own_days(lib, settings, d["id"])
    if not days:
        return None
    exam_day = str(on.get("date") or "")[:10] or "9999-12-31"
    cut = min(exam_day, (today + dt.timedelta(days=1)).isoformat())
    done = lib.transcribed_ids()
    before = []
    for x in days:
        if x["date"] >= cut:
            continue
        docs = [load(i) for i in x["ids"]]
        before.append({**x, "runs": [r for doc in docs if doc for r in doc.get("runs") or []],
                       "mapped": any(docs), "done": bool(x["ids"]) and all(i in done for i in x["ids"])})
    weekly = _file_weeks(d)
    lectures = [x for x in before if x["kind"] != "lab"]
    last_day = lectures[-1] if lectures else None
    reached = _reached(before, weekly, "9999-12-31")
    nos = set(e.get("weeks") or [])
    usual_of = _usual_lengths(days)

    def pending(x: dict[str, Any]) -> bool:          # still being recorded (or not started): no length to judge yet
        return bool(x.get("live")) or x["duration_s"] <= 0

    def in_part(x: dict[str, Any]) -> bool:          # recorded only in part
        usual = usual_of(x["date"])
        return bool(usual) and not pending(x) and x["duration_s"] < SHORT * usual

    short, unmapped = [], []
    for x in lectures:
        if _week_of(d, x["date"]) not in nos or pending(x):
            continue
        if in_part(x):
            short.append({"date": x["date"], "day_key": x["day_key"], "minutes": round(x["duration_s"] / 60),
                          "usual": round(usual_of(x["date"]) / 60)})
        elif x["done"] and x["mapped"] and not x["runs"]:
            unmapped.append({"date": x["date"], "day_key": x["day_key"]})
    from .materials import private_name, text_lists_students

    seen = {r["file"] for x in before for r in x["runs"] if _several(r)}     # (one stray slide: not seen as taught)
    later = []
    if reached:
        later = sorted((f for f in weekly.values() if f["week"] in nos and f["week"] > reached["week"] and f["text"]
                        and not f["gone"] and f["id"] not in seen), key=lambda f: (f["week"], f["name"]))
        # (a class's marks, by its name or by what it holds: no file to be taught)
        later = [f for f in later if not private_name(f.get("title"), f.get("file_name"))
                 and not text_lists_students(lib.material_pages(f["id"]))]
    left = sum(1 for w in d.get("weeks") or [] for c in w.get("classes") or []
               if today.isoformat() < c["date"] < exam_day)
    # (today's class, still being recorded: one more to come, not a class "recorded only in part" or with no page)
    left += sum(1 for x in lectures if pending(x) and x["date"] >= today.isoformat())
    last = ({"date": last_day["date"], "day_key": last_day["day_key"], "mapped": bool(last_day["runs"])}
            if last_day else None)
    suggest = None
    # (not for a quiz: it is in a class, and what is taught that day before it may be in it; not when the last class
    # was recorded only in part: the rest of it may have started the next week's file)
    if (reached and last and last["mapped"] and any(_several(r) for r in last_day["runs"]) and not in_part(last_day)
            and not left and e.get("weeks_from") != "announced" and e.get("kind") in ("midterm", "final")):
        first = min(nos) if nos else 1
        weeks = list(range(first, reached["week"] + 1))
        if weeks and weeks != sorted(nos):
            suggest = weeks
    spoken: list[dict[str, Any]] = []
    every = _every(d, e)
    for s in (d.get("alerts") or {}).get("scopes") or []:
        day = str(s.get("date") or "")[:10]
        if not day or day > exam_day or day > today.isoformat():
            continue
        if not _about(d, e, every, {"category": s.get("kind"), "date": s.get("date"), "title": "", "text": s.get("text")}):
            continue
        weeks, page = _scope_weeks(d, e, s, before, weekly)
        if not weeks:
            continue
        same = next((x for x in spoken if x["date"][:10] == day and x["weeks"] == weeks), None)
        if same is not None:                          # said twice that day: the one that names the week, with the page
            if s.get("rel") == "week" and same["rel"] != "week":
                same.update({k: s.get(k) for k in ("rel", "text", "hl", "part", "t", "ts", "day_key", "date")})
            same["reached"] = same["reached"] or page
            continue
        if len(spoken) >= 2:
            continue
        spoken.append({"kind": s.get("kind"), "rel": s.get("rel"), "text": s.get("text") or "", "hl": s.get("hl"),
                       "date": s.get("date"), "day_key": s.get("day_key"), "part": s.get("part"), "t": s.get("t"),
                       "ts": s.get("ts"), "other_section": s.get("other_section") or "",
                       "other_section_en": s.get("other_section_en") or "", "weeks": weeks,
                       "reached": page})
    for x in spoken:
        x["use"] = x["weeks"] != sorted(nos)
    if not (reached or short or unmapped or spoken):
        return None
    return {"reached": reached, "last": last, "left": left,
            "not_shown": [{"id": f["id"], "name": f["name"], "week": f["week"]} for f in later[:4]],
            "more": max(0, len(later) - 4), "short": short, "unmapped": unmapped, "suggest": suggest,
            "spoken": spoken, "days": len(lectures), "mapped": sum(1 for x in lectures if x["runs"])}


# ----------------------------------------------------------------------------- Export for AI chat
def _en_weeks(nos: Iterable[int]) -> str:
    """[1..6] → "weeks 1 to 6", [7, 9] → "weeks 7 and 9", [1, 2, 3, 5] → "weeks 1 to 3 and 5" (English like the zip's
    other files, whatever the app's language: examroom.weeks_label's runs, without t())."""
    runs: list[list[int]] = []
    for n in sorted(set(nos)):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    if not runs:
        return ""
    if len(runs) == 1 and runs[0][0] == runs[0][1]:
        return f"week {runs[0][0]}"
    bits = [str(a) if a == b else f"{a} to {b}" for a, b in runs]
    return "weeks " + (bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1])


def kit_lines(part: Optional[dict[str, Any]], refs: dict[str, str]) -> list[str]:
    """The exam kit's "Taught up to" lines (English, like the zip's other files): how far the recorded lectures got
    before it, and the scope the lecturer said in class. ``refs``: a file's "F3"."""
    from .course_export import _en_day

    if not part:
        return []
    out = []
    r = part.get("reached")
    if r:
        name = f"{refs[r['id']]} ({r['name']})" if r["id"] in refs else r["name"]
        when = _en_day(dt.date.fromisoformat(r["date"]), year=False)
        out.append(f"- Taught up to: {name} p.{r['page']}, as far as the recorded lectures show (class reached it on "
                   f"{when}). A page not seen there may still have been taught (on the board, or in a part that "
                   "wasn't recorded).")
        if part.get("not_shown"):
            out.append("- Not seen in the recorded lectures yet: " + ", ".join(
                (f"{refs[f['id']]} ({f['name']})" if f["id"] in refs else f["name"]) for f in part["not_shown"]) + ".")
    for s in part.get("spoken") or []:
        when = _en_day(dt.date.fromisoformat(str(s["date"])[:10]), year=False)
        span = _en_weeks(s["weeks"])                  # ("only today's topics" can skip a week: 7 and 9, not 7 to 9)
        other = f", in {s['other_section_en']}'s lecture" if s.get("other_section_en") else ""
        out.append(f"- Said in class on {when}{other}: \"{' '.join(str(s['text']).split())}\" (that is {span}).")
    return out
