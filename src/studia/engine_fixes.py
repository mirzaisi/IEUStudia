"""What later versions of the speech engine fixed, for the transcripts made before them.

Each fix (FIXES) says what it changed and how a transcript made before it gets it:

- ``"text"``: its stored passages (their text and times) are enough. 2.2's made-up stock phrases ("Thank you." over
  chatter) go, once, in the background (TextFixes): at below-normal priority, never while a lecture is transcribed,
  the old file kept first in ``transcripts\\before-4.3``. Nothing is transcribed again.
- ``"audio"``: only transcribing the lecture again gets it. 2.1 kept numbers read out whole (2.0's cleanup cut
  "0, 0, 0" to "0"). A course page offers it (offer): only when the student presses it, for the lectures of their own
  section the fix can matter for, newest first through the usual queue. Transcribing a lecture again keeps what hangs
  on it as "Transcribe again" always did: marks, chats, stressed moments and plans point at its times, which the same
  recording keeps.
"""

from __future__ import annotations

import bisect
import dataclasses as dc
import json
import logging
import re
import shutil
import threading
from typing import Any, Callable, Optional

from . import store
from .domain import Transcript

log = logging.getLogger("studia")


def version(v: Any) -> Optional[tuple[int, ...]]:
    """An engine version as numbers ("2.1" -> (2, 1)); None for one that isn't ("stub", "")."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)*)\s*", str(v or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


# ----------------------------------------------------------------------------------------------- what each fix is
_NUM = (r"(?:\d+(?:[.,]\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|sıfır|bir|iki|üç|dört|beş|altı|"
        r"yedi|sekiz|dokuz)")
_READ_OUT = re.compile(rf"\b{_NUM}(?:[,;]?\s+{_NUM}\b){{2,}}", re.I)


def reads_numbers(t: Transcript) -> bool:
    """Numbers were read out in the lecture: a passage says three or more in a row ("1, 0, 1", "sıfır bir iki"). In
    a transcript made before 2.1 a read-out with a number said three times in a row lost the repeats ("0, 0, 0, 1" was
    written "0, 1"), so such a lecture is where transcribing it again can matter (49 of the owner's 71 such lectures;
    nearly every lecture has a digit somewhere, which tells nothing)."""
    return any(_READ_OUT.search(s.text or "") for s in t.segments)


def _main_language(t: Transcript) -> str:
    langs = t.language_seconds or {}
    return max(langs, key=lambda k: langs[k]) if langs else ""


def without_made_up(t: Transcript) -> Optional[Transcript]:
    """2.2's fix on a transcript made before it: the made-up stock-phrase lines gone (engine.core.made_up_lines), the
    seconds of each language without them. None when it has none."""
    from .engine.core import without_made_up_lines

    segments, gone = without_made_up_lines(t.segments, _main_language(t))
    if not gone:
        return None
    langs = dict(t.language_seconds or {})
    for s in gone:
        if s.lang in langs:
            langs[s.lang] = round(max(0.0, langs[s.lang] - (s.end - s.start)), 1)
    return dc.replace(t, segments=segments, language_seconds={k: v for k, v in langs.items() if v > 0})


@dc.dataclass(frozen=True)
class Fix:
    engine: str                                   # the engine version that has it
    key: str
    how: str                                      # "text" (TextFixes) or "audio" (offer: transcribe again)
    matters: Callable[[Transcript], bool] = lambda t: True        # "audio": it can matter in this transcript
    apply: Optional[Callable[[Transcript], Optional[Transcript]]] = None    # "text": the transcript fixed (None: as is)
    backup: str = ""                              # "text": the folder in transcripts where the old files are kept


FIXES = (
    Fix("2.1", "numbers", "audio", matters=reads_numbers),
    Fix("2.2", "stock_phrases", "text", apply=without_made_up, backup="before-4.3"),
)


def _before(t_version: Any, fix: Fix) -> bool:
    v = version(t_version)
    return v is not None and v < version(fix.engine)            # type: ignore[operator]


# ----------------------------------------------------------------------------------------------- "audio": the offer
DISMISSED_KEY = "redo_dismissed"       # library meta: {course id: the newest "audio" fix its offer was dismissed for}


def _audio_fix() -> Fix:
    return [f for f in FIXES if f.how == "audio"][-1]


def offer(lib: Any, settings: Any, course_id: str, busy: Any = (), gpu: bool = False) -> dict[str, Any]:
    """The course page's offer to transcribe again the lectures made before the newest "audio" fix: those of the
    student's own section (as Sync course picks them; none while it is unknown in a course of several sections) whose
    old transcript is here, whose recording Panopto still has, and where the fix can matter. ``busy``: lectures in
    the queue now (not offered). {"fix", "lectures": [ids newest first], "days", "audio_s", "work_s", "dismissed"}."""
    from .catchup import speed
    from .sections import available_sections, classify, guess_my_section

    fix = _audio_fix()
    empty = {"fix": fix.key, "engine": fix.engine, "lectures": [], "days": 0, "audio_s": 0, "work_s": 0,
             "dismissed": False}
    course = lib.get_course(course_id)
    if course is None:
        return empty
    with lib._lock:
        old = {r[0]: r[1] for r in lib.db.execute(
            "SELECT t.delivery_id, t.engine_version FROM transcripts t JOIN recordings r ON r.delivery_id=t.delivery_id "
            "WHERE r.course_id=? AND r.gone=0", (course_id,)).fetchall() if _before(r[1], fix)}
    if not old:
        return empty
    recs = lib.recordings(course_id)
    prefs = settings.prefs(course_id)
    my_section = prefs.my_section or guess_my_section(course)
    sections = available_sections(recs)
    several = len(sections) > 1
    if several and not my_section:
        return empty
    mine = classify(course, recs, my_section) if sections else {}
    busy = set(busy)
    picked = []
    for r in recs:
        if (r.delivery_id not in old or r.status != "done" or r.duplicate_of or r.hidden or r.live
                or r.delivery_id in busy or r.delivery_id.startswith("local-")):
            continue
        verdict = mine.get(r.delivery_id)
        if verdict is False or (several and verdict is None):
            continue
        if not _matters(fix, r.delivery_id):
            continue
        picked.append(r)
    picked.sort(key=lambda r: r.start, reverse=True)
    audio = sum(max(0.0, r.duration_s) for r in picked)
    try:
        dismissed = json.loads(lib.get_meta(DISMISSED_KEY) or "{}").get(course_id) == fix.engine
    except (ValueError, AttributeError):
        dismissed = False
    return {**empty, "lectures": [r.delivery_id for r in picked], "days": len({r.day_key for r in picked}),
            "audio_s": round(audio), "work_s": round(audio / speed(gpu, settings.model)), "dismissed": dismissed}


_matter_cache: dict[tuple[str, int, str], bool] = {}      # (file, its mtime, fix) -> it matters there (read once)
_matter_lock = threading.Lock()


def _matters(fix: Fix, delivery_id: str) -> bool:
    """The transcript is here and the fix can matter in it. Its file is read once per change, by itself (not kept
    with the transcripts the app holds: a course page would push the day open out of them)."""
    path = store.transcript_path(delivery_id)
    try:
        key = (str(path), path.stat().st_mtime_ns, fix.key)
    except OSError:
        return False                                  # no transcript here: nothing to keep, transcribe it instead
    with _matter_lock:
        if key in _matter_cache:
            return _matter_cache[key]
    try:
        t = Transcript.from_json(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return False
    got = bool(fix.matters(t))
    with _matter_lock:
        _matter_cache[key] = got
    return got


def dismiss(lib: Any, course_id: str) -> None:
    """The course's offer is not shown again (until a newer "audio" fix)."""
    try:
        seen = json.loads(lib.get_meta(DISMISSED_KEY) or "{}")
        if not isinstance(seen, dict):
            seen = {}
    except ValueError:
        seen = {}
    seen[str(course_id)] = _audio_fix().engine
    lib.set_meta(DISMISSED_KEY, json.dumps(seen))


# ----------------------------------------------------------------------------------------------- "text": in the background
DONE_KEY = "text_fixes"                # library meta: the newest "text" fix every transcript here has been given
MARK = "text_fixes"                    # a transcript's meta: the newest "text" fix given to it (once is enough)
PACKS_KEY = "text_fixes_packs"         # library meta: [course ids] whose study pack a text fix still has to write
_packs_lock = threading.Lock()


def packs_to_write(lib: Any) -> list[str]:
    """The courses a lecture of which a text fix changed, whose study pack isn't written since (PACKS_KEY)."""
    try:
        got = json.loads(lib.get_meta(PACKS_KEY) or "[]")
    except ValueError:
        return []
    return [str(c) for c in got] if isinstance(got, list) else []


def _note_pack(lib: Any, course_id: str, pending: bool) -> None:
    with _packs_lock:
        ids = set(packs_to_write(lib))
        new = ids | {course_id} if pending else ids - {course_id}
        if new != ids:
            lib.set_meta(PACKS_KEY, json.dumps(sorted(new)))


def _text_fixes() -> list[Fix]:
    return [f for f in FIXES if f.how == "text"]


def fix_text(t: Transcript) -> tuple[Optional[Transcript], list[Fix]]:
    """The transcript with the "text" fixes it doesn't have yet (None: nothing changed), and those that changed it."""
    v = version(t.engine_version)
    if v is None:
        return None, []
    done = version((t.meta or {}).get(MARK))
    cur, used = t, []
    for fix in _text_fixes():
        if v >= version(fix.engine) or (done is not None and done >= version(fix.engine)):   # type: ignore[operator]
            continue
        got = fix.apply(cur) if fix.apply else None
        if got is not None:
            cur, used = got, used + [fix]
    if not used:
        return None, []
    return dc.replace(cur, meta={**(cur.meta or {}), MARK: _text_fixes()[-1].engine}), used


def moved_starts(old: Any, new: Any) -> dict[float, float]:
    """The paragraphs (the day page's, outputs.paragraphs) of passages ``old`` that start elsewhere in passages
    ``new``: {old start: new start}, to 0.1 s as a mark keeps them (a mark shows on the paragraph starting at its
    time). The new one is the paragraph that holds the old one's first passage still there: the one that covers the
    old start's time, or, when the line that opened it went, the one its next words are in. A paragraph made only of
    lines taken out has none."""
    from .outputs.paragraphs import build_paragraphs

    after = build_paragraphs(new)
    now = {round(q.start, 1) for q in after}
    kept = sorted(s.start for s in new if (s.text or "").strip())
    out: dict[float, float] = {}
    for p in build_paragraphs(old):
        at = round(p.start, 1)
        if at in now:
            continue
        k = bisect.bisect_left(kept, p.start - 1e-6)
        if k == len(kept) or kept[k] > p.end + 1e-6:
            continue                                  # none of its passages is left
        first = kept[k]
        to = next((q for q in after if q.start - 1e-6 <= first <= q.end + 1e-6), None)
        if to is not None:
            out[at] = round(to.start, 1)
    return out


def clean_saved(lib: Any, delivery_id: str) -> bool:
    """One saved transcript gets the "text" fixes it doesn't have: the old file kept first (in the newest fix's
    backup folder, once), its course noted for a new study pack (PACKS_KEY), its words for the search, its seconds
    per language and the student's marks on a paragraph that now starts elsewhere (moved_starts) in the library, then
    the new file, written whole or not at all and marked as fixed. In that order: cut off anywhere (the app ends, the
    library is locked), the file isn't marked yet and the next start does it all again (each step gives the same
    result twice). True when it changed."""
    path = store.transcript_path(delivery_id)
    if not path.is_file():
        return False
    store.forget(delivery_id)                       # (read from the file itself, not a copy kept in memory)
    t = store.load_transcript(delivery_id)
    if t is None:
        return False
    fixed, used = fix_text(t)
    if fixed is None:
        return False
    keep = path.parent / used[-1].backup / path.name
    if not keep.exists():
        keep.parent.mkdir(parents=True, exist_ok=True)
        tmp = keep.with_name(keep.name + ".tmp")
        shutil.copyfile(path, tmp)
        tmp.replace(keep)
    rec = lib.get_recording(delivery_id)
    if rec is not None:
        _note_pack(lib, rec.course_id, True)
    lib.update_transcript_text(fixed, moved_marks=moved_starts(t.segments, fixed.segments))
    store.save_transcript(fixed)
    log.info("Transcript %s fixed (%s): %d passages, %d before", delivery_id, ", ".join(f.key for f in used),
             len(fixed.segments), len(t.segments))
    return True


class TextFixes:
    """Gives the transcripts made before a "text" fix that fix, one after the other, in the background: after the
    app has started, in a thread below normal priority, waiting while a lecture is transcribed. Each changed lecture's
    files (its day's Markdown and subtitles, its course's study pack) are written again: its day's at once, its
    course's pack once, at the end of the run, also one the app's closing cut short (PACKS_KEY keeps the courses
    left for the next start). Once every transcript has them, the library says so (DONE_KEY) and later starts look no
    further."""

    START_S = 120.0            # after the app starts
    PACE_S = 0.5               # between two lectures
    BUSY_S = 30.0              # a lecture is transcribed: looked at again after this long

    def __init__(self, svc: Any) -> None:
        self.svc = svc
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.changed: list[str] = []

    def needed(self) -> bool:
        last = _text_fixes()[-1].engine if _text_fixes() else ""
        return bool(last) and (self.svc.lib.get_meta(DONE_KEY) != last or bool(packs_to_write(self.svc.lib)))

    def start(self, delay: Optional[float] = None) -> None:
        if self._thread is not None or not self.needed():
            return
        self._thread = threading.Thread(target=self._run, args=(self.START_S if delay is None else delay,),
                                        name="text-fixes", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()

    def _wait_quiet(self) -> bool:
        """Wait while a lecture is being transcribed; False when the app closes meanwhile."""
        jobs = getattr(self.svc, "jobs", None)
        while jobs is not None and jobs.busy():
            if self._stop.wait(self.BUSY_S):
                return False
        return not self._stop.is_set()

    def _run(self, delay: float) -> None:
        try:
            from .osutil import calm_thread

            calm_thread()
        except Exception:  # noqa: BLE001 - only a priority
            log.debug("The text fixes' thread stays at its priority", exc_info=True)
        if self._stop.wait(delay):
            return
        try:
            self.run()
        except Exception:  # noqa: BLE001 - tried again at the next start
            log.exception("Fixing the text of earlier transcripts failed")

    def todo(self) -> list[str]:
        """The transcripts made before the newest "text" fix, newest first."""
        last = version(_text_fixes()[-1].engine)
        lib = self.svc.lib
        with lib._lock:
            rows = lib.db.execute("SELECT t.delivery_id, t.engine_version FROM transcripts t LEFT JOIN recordings r "
                                  "ON r.delivery_id=t.delivery_id ORDER BY r.start DESC").fetchall()
        return [r[0] for r in rows if (v := version(r[1])) is not None and v < last]   # type: ignore[operator]

    def run(self) -> int:
        """Every transcript that needs it (the thread's work; also called directly). How many changed."""
        failed = 0
        try:
            for did in self.todo():
                if not self._wait_quiet():
                    return len(self.changed)
                try:
                    if not clean_saved(self.svc.lib, did):
                        continue
                except Exception:  # noqa: BLE001 - one transcript never stops the others (tried again next start)
                    log.warning("Fixing the text of %s failed", did, exc_info=True)
                    failed += 1
                    continue
                self.changed.append(did)
                rec = self.svc.lib.get_recording(did)
                if rec is not None:
                    self._write(lambda: self.svc.write_outputs(did, pack=False))
                    self._tell(did, rec.day_key)
                self._stop.wait(self.PACE_S)
        finally:
            self._write_packs()
        if not failed and not self._stop.is_set():
            self.svc.lib.set_meta(DONE_KEY, _text_fixes()[-1].engine)
        log.info("Text fixes: %d earlier transcripts changed%s", len(self.changed),
                 f", {failed} failed" if failed else "")
        return len(self.changed)

    def _write_packs(self) -> None:
        """The study pack of each course noted (PACKS_KEY): this run's, and those an earlier run cut short left. Each
        is taken off the list once written (or once its writing failed: written with the next change, as a day's)."""
        try:
            cids = packs_to_write(self.svc.lib)
        except Exception:  # noqa: BLE001 - the next start
            log.warning("The study packs to write after a text fix are unknown", exc_info=True)
            return
        for cid in cids:
            self._write(lambda: self.svc.write_course_pack(cid))
            try:
                _note_pack(self.svc.lib, cid, False)
            except Exception:  # noqa: BLE001 - written again at the next start: no harm
                log.warning("Noting the study pack of %s as written failed", cid, exc_info=True)

    @staticmethod
    def _write(fn: Callable[[], Any]) -> None:
        try:
            fn()
        except OSError as exc:                   # a file open in another program: written with the next change
            log.info("Writing the files after a text fix failed: %s", exc)
        except Exception:  # noqa: BLE001
            log.warning("Writing the files after a text fix failed", exc_info=True)

    def _tell(self, did: str, day_key: str) -> None:
        try:
            self.svc.emit({"type": "transcript_fixed", "id": did, "day_key": day_key})
        except Exception:  # noqa: BLE001 - cosmetic
            log.debug("Telling the page failed", exc_info=True)
