"""Video study plans. For a course and a scope (weeks, an upcoming quiz, extra topics, what the student finds hard),
find YouTube videos that really teach what the course material asks for, look into what they say (not their titles), and
build the list to watch, in order: the lecturer's own explanations (only when the student asks for them), the fewest
good videos that teach everything, a
short note for what no video teaches, a checklist and practice drawn from the course material.

Stages (each one's output is saved, so an interrupted plan resumes where it stopped):
  gather   - the course material for the scope: outcomes, weekly topics, slides/PDF text, lectures (no AI)
  concepts - every topic of the weeks as one concept each, with the skills it takes (including the cases the
             material practises), what it needs first, whether the focus (a quiz's outcomes) needs it, where in class
             the lecturer explained it, YouTube queries, caption terms and practice from the material; and the question
             types the lecturer announced, with their evidence (AI)
  search   - YouTube search per concept (yt-dlp)
  inspect  - captions and chapters of the best candidates (yt-dlp)
  listen   - the candidates whose captions can't show what they teach (none, another language, automatic ones far
             too short or garbled) are listened to: their sound only is downloaded, transcribed on this PC and
             deleted (listen.py); the transcript is then read like captions
  verify   - which videos really teach each concept and which of its skills, where, with quotes from the captions
             and the mistakes they show (AI, light model)
  more     - a concept without any video gets more searches (other words, Turkish, the skills themselves), more
             candidates and another check
  assemble - the videos, their parts, order and days are chosen in code (planpicks.py); the AI writes the words: a
             line per item, the notes, the checklist

The AI's answers are checked in code: quotes must be found in the captions (a lecture's in its transcript), a skill
counts for a video only with a quote of it teaching that skill, and what the plan covers is computed from those. The
check reads parts of a video, so a skill it did not see there is never said to be missing from the video.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
import json
import logging
import math
import re
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterable, Optional

from . import planpicks as picks, store, ytprefs
from .cancel import Cancelled
from .i18n import N_, language, t, tn
from .memory import in_prompt, make_block
from .notices import ALERTS_JSON, ALERTS_MD
from .outputs.prompts import STYLE, written_in
from .callpool import spawn

log = logging.getLogger("studia")

STAGES = [                                           # labels in English: t() to show them
    ("gather", N_("Reading the course material")),
    ("concepts", N_("Working out what you need to learn")),
    ("search", N_("Searching YouTube")),
    ("inspect", N_("Looking into the videos")),
    ("listen", N_("Listening to some videos")),
    ("verify", N_("Comparing the videos with your course")),
    ("more", N_("Looking for videos for what isn't covered yet")),
    ("assemble", N_("Putting your videos together")),
]
STAGE_NAMES = [s for s, _ in STAGES]
PREP_STAGES = [("gather", N_("Reading the course material")), ("write", N_("Writing your study guide"))]
LABELS = dict(STAGES + PREP_STAGES)
PACK_CHARS = 160_000          # course material sent for the concept list (~52k tokens; pack_room)
LECTURES_SHARE = 0.38         # of the room the lectures keep when files and lectures don't all fit
DAY_CHARS = 12_000            # _shares' and _fit_days' cap when none is given
DAY_MIN = 1_500               # a lecture day that would get less is left out (and the plan says so)
CANDIDATES = 5                # kept per concept after the search
INSPECT = 3                   # inspected per concept the focus needs
INSPECT_EXTRA = 2             # inspected per extra concept (a topic of these weeks the focus does not ask for)
MAX_VIDEOS = 40               # inspected in total
CROSS = 2                     # long videos found for other concepts, also checked for a concept when they talk about it
CROSS_MIN_S = 10 * 60         # (they often teach several topics in one go: one good video instead of three)
CROSS_SCORE = 6.0             # how much they must talk about it (videos.windows score)
PREFERRED_SEARCHED = 3        # the student's preferred channels searched themselves for each topic
VERIFY_BATCH = 3              # concepts per verification request
VERIFY_PARALLEL = 3           # verification requests at once (each one waits ~1–2 min for the model)
EXCERPT_CHARS = 2_000         # caption text per part sent for verification (~2 minutes of speech)
MAX_CONCEPTS = 28
VERIFY_MODEL = "haiku"
PROOF_WORDS = 5               # a skill's quote shorter than this proves little
LIKELY = 4                    # question types the lecturer announced, at most
# more: a concept no video was found for gets more searches and candidates, round after round, until it has one or a
# round finds nothing new to check
MORE_ROUNDS = 3
MORE_QUERIES = 4              # new searches the AI writes per concept (two a round, plus a Turkish one with both)
MORE_PER_CONCEPT = 3          # new candidates inspected per concept and round
MORE_CROSS = 2                # videos already read for other concepts, also checked for one when they talk about it
MORE_VIDEOS = 36              # inspected in all the rounds together
MORE_PAIRS = 12               # (concept, video) pairs per verification request (about a first check's size)
MORE_REQUESTS = 6             # verification requests in all the rounds together

SYSTEM = ("You are an expert university tutor who builds video study plans for an engineering student. You work only "
          "from the material you are given, you never invent facts about videos, and you answer with one JSON object "
          "in exactly the requested shape (no Markdown around it). " + ALERTS_JSON)


@dc.dataclass
class Scope:
    kind: str = "videos"         # "videos": a video study plan; "prep": an exam review sheet (no videos)
    weeks: list[int] = dc.field(default_factory=list)
    focus: str = ""              # an assessment from the course's plan, e.g. "Quiz 2", or one typed as it is
    focus_key: str = ""          # and its key (quizzes.assessment_key): two of one name ("Midterm Exam") stay apart
    los: list[int] = dc.field(default_factory=list)   # learning outcomes to focus on
    topics: str = ""             # extra topics to recap
    difficulties: str = ""       # what the student finds hard
    minutes: int = 180           # viewing time: a ceiling, the plan ends when its weeks are covered
    deadline: str = ""           # YYYY-MM-DD: plans from before 5.0 only (the days now end before the exam's day)
    allow_tr: bool = False       # Turkish videos too (older plans; now video_lang != "en")
    model: str = ""              # Claude model for the concept list and the plan ("" = the app's setting)
    effort: str = ""             # reasoning level for them, a review sheet, study pack or cheatsheet ("" = Settings')
    verify_effort: str = ""      # reasoning level for checking the videos ("" = Settings')
    extras: bool = False         # with a focus: also videos for the topics of these weeks the focus does not ask for
    extra_practice: bool = False  # also a video with more worked examples of each topic (planpicks.choose)
    # parts of the student's own lectures (Panopto) may teach a topic too. Off by default: the owner asked on 18 Dec 2026
    # for YouTube videos unless the student asks for their lectures (Make's switch, or "from my lectures" in the chat)
    own_lectures: bool = False
    video_lang: str = ""         # the videos' language: "en", "tr" or "both" (ytprefs.LANGS)
    files: list[str] = dc.field(default_factory=list)   # a study pack: the files picked (empty: all of the weeks)
    days: list[str] = dc.field(default_factory=list)    # and the lectures (day keys)
    picked: bool = False         # the chooser's ticks: then an empty files/days list means none of them
    # with picked days, "not transcribed" still counts every class day of your section in the weeks, as Make does
    # (views.todo_days): the chooser only offers days with something to read, so its picks never hold the missing ones
    whole_weeks: bool = False
    questions: int = 0           # a practice quiz (quizzes.py): how many questions (0: its default)
    qtypes: str = ""             # and which kinds: "mixed", "mc", "short", "problems"
    weak: bool = False           # a quiz on the student's weak spots (practice.weak_spots): the material narrowed
    avoid: list[str] = dc.field(default_factory=list)   # questions such a quiz must not ask again (right twice)
    stressed_ids: list[str] = dc.field(default_factory=list)   # a quiz on the stressed moments the student picked

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Scope":
        names = {f.name for f in dc.fields(cls)}
        s = cls(**{k: v for k, v in (d or {}).items() if k in names})
        s.weeks = sorted({int(w) for w in s.weeks or [] if str(w).isdigit()})
        s.los = sorted({int(n) for n in s.los or [] if str(n).isdigit()})
        s.minutes = max(15, min(1200, int(s.minutes or 180)))
        s.focus = " ".join(str(s.focus or "").split())[:100]       # (an exam the app doesn't know keeps the name typed)
        # pack/sheet: studypack/cheatsheet.py; quiz/cards: the Practice tab's quizzes and cards from files
        s.kind = s.kind if s.kind in ("videos", "prep", "pack", "sheet", "quiz", "cards") else "videos"
        s.questions = int(s.questions) if str(s.questions).isdigit() else 0
        if s.video_lang not in ("en", "tr", "both"):
            s.video_lang = "both" if s.allow_tr else "en"
        s.allow_tr = s.video_lang != "en"
        s.files = [str(x) for x in s.files or []]
        s.days = [str(x) for x in s.days or []]
        s.weak = bool(s.weak)
        s.extra_practice = s.extra_practice is True or str(s.extra_practice).lower() in ("1", "true")
        s.own_lectures = s.own_lectures is True or str(s.own_lectures).lower() in ("1", "true")
        s.avoid = [str(x)[:600] for x in s.avoid or [] if str(x).strip()][:60]
        s.stressed_ids = [str(x) for x in s.stressed_ids or []][:40]
        return s

    def to_json(self) -> dict[str, Any]:
        return dc.asdict(self)


def main_model(scope: "Scope", settings: Any) -> str:
    """The model for the concept list, the plan, review sheets and study packs: the plan's own, else the settings'."""
    return scope.model or getattr(settings, "plan_model", "") or getattr(settings, "ai_model", "") or "sonnet"


def model_shown(model: str, level: str = "") -> str:
    """Who does a step, as its progress text names it: Claude's model ("Sonnet · Low"), the ChatGPT model chosen in
    Settings with its reasoning level ("GPT-6.1-Sol · Extra high"), or the offline model - never a Claude model name
    while the AI is ChatGPT (``model`` is the app's Claude model level, which ChatGPT doesn't use)."""
    from .ai import _codex_model, provider
    from .effort import LABELS

    p = provider()
    lv = t(LABELS[level]) if level in LABELS else ""
    if p == "chatgpt":
        from . import appconfig
        from .chatgpt import _models_path

        try:
            rows = json.loads(_models_path().read_text(encoding="utf-8")).get("models") or []
        except (OSError, ValueError, AttributeError):
            rows = []
        chosen = appconfig.load().codex_model
        row = next((r for r in rows if isinstance(r, dict) and r.get("slug") == chosen), None) or \
            next((r for r in rows if isinstance(r, dict) and r.get("slug")), None)
        name = (row or {}).get("display_name") or (row or {}).get("slug") or "ChatGPT"
    elif p == "codex":
        name = _codex_model() or "ChatGPT"
    elif p == "local":
        return t("Offline model")
    else:
        name = (model or "sonnet").title()
    return f"{name} · {lv}" if lv else name


def levels(scope: "Scope", settings: Any) -> tuple[str, str]:
    """The reasoning levels (effort.py) of the plan or pack itself and of checking the videos: the plan's own, else
    (a ChatGPT plan from before) the one its model level meant, else the settings'."""
    from .effort import resolve

    return (resolve("plan", scope.effort, legacy=scope.model, settings=settings),
            resolve("verify", scope.verify_effort, settings=settings))


def _capital(s: str) -> str:
    """``s`` with a capital first letter (in Turkish, i → İ)."""
    first = "İ" if s[:1] == "i" and language() == "tr" else s[:1].upper()
    return first + s[1:]


_TR_LETTERS = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
_CAP_HEAD = re.compile(r"""^([\s"'“‘«(\[¿¡#*-]*)(\S)(\S*)""")


def shown_cap(s: str) -> str:
    """A name shown on the screen (a YouTube title in "Looking into: …") with a big first letter when its first word is
    written all in small letters, as ui5.js's St.cap does: "vx8 atmos 3 hours" → "Vx8 atmos 3 hours". "iPhone", "eBay"
    and a link stay as they are; Turkish rules (i → İ) only when it has Turkish letters (a Turkish app shows English
    titles too). Only what is shown: the title kept stays as YouTube wrote it."""
    text = str(s or "")
    m = _CAP_HEAD.match(text)
    if (not m or not m[2].islower() or any(ch.isupper() for ch in m[3])
            or re.match(r"(?:https?:|www\.)", text.strip(), re.I)):
        return text
    big = "İ" if m[2] == "i" and _TR_LETTERS.search(text) else m[2].upper()
    return m[1] + big + text[m.end(2):]


def _week_span(weeks: list[int], shown: bool = False) -> str:
    """"week 3, weeks 5–7": in English for the AI and the exported files, ``shown`` in the language shown."""
    if not weeks:
        return t("all weeks so far") if shown else "all weeks so far"
    runs: list[list[int]] = []
    for w in weeks:
        if runs and w == runs[-1][1] + 1:
            runs[-1][1] = w
        else:
            runs.append([w, w])
    if shown:
        return ", ".join(t("week {n}", n=a) if a == b else t("weeks {a}–{b}", a=a, b=b) for a, b in runs)
    return ", ".join(f"week {a}" if a == b else f"weeks {a}–{b}" for a, b in runs)


# ------------------------------------------------------------------ gather (no AI)
_STARRED = re.compile(r"\[[\d:]+\] (?:\(slide \d+\) )?(?:\[\w+\] )?⭐ ")     # a compact_day line the lecturer emphasised


def _shares(budget: int, sizes: list[int], cap: int = DAY_CHARS) -> list[int]:
    """``budget`` split as evenly as it goes: all of a text (at most ``cap``) when that is less than an equal share,
    equal shares of the rest for the others."""
    out, left = [0] * len(sizes), budget
    order = sorted(range(len(sizes)), key=lambda i: sizes[i])
    for n, i in enumerate(order):
        out[i] = max(0, min(sizes[i], cap, left // (len(order) - n)))
        left -= out[i]
    return out


def _fit_days(sizes: list[int], heads: list[int], budget: int, cap: int = DAY_CHARS,
              least: int = DAY_MIN) -> tuple[list[int], dict[int, int]]:
    """Which lecture days (or files) go into the pack and the characters each gets (at most ``cap``): every one, when
    each gets at least ``least`` (or all of a shorter one); else the short ones and as many of the others as fit,
    spread over the scope (the ones left out are reported)."""
    def spread(days: list[int], n: int) -> list[int]:
        return [days[round(j * (len(days) - 1) / max(1, n - 1))] for j in range(n)]

    short = [i for i, size in enumerate(sizes) if size <= least]
    long = [i for i, size in enumerate(sizes) if size > least]
    tries = [short + spread(long, n) for n in range(len(long), -1, -1)]
    tries += [spread(list(range(len(sizes))), n) for n in range(len(sizes), 0, -1)]   # too many short ones
    for keep in tries:
        keep = sorted(set(keep))
        shares = _shares(budget - sum(heads[i] for i in keep), [sizes[i] for i in keep], cap)
        if keep and all(s >= min(sizes[i], least) for i, s in zip(keep, shares)):
            return keep, dict(zip(keep, shares))
    return [], {}


def _excerpt(day: str, room: int) -> str:
    """A class day (``compact_day``'s text) in ``room`` characters: all of it when it fits, else its ⭐ paragraphs
    first, then paragraphs spread over all its parts - in the order they were said."""
    if len(day) <= room:
        return day
    lines = day.split("\n")
    note = "(Excerpts: the moments the lecturer emphasised (⭐) and passages from across the whole lecture.)"
    fixed, units = [0], []                       # the headings and blank lines; the paragraphs (with any run-on line)
    for i, line in enumerate(lines[1:], 1):
        if line.startswith("["):
            units.append([i])
        elif line.startswith("#") or not line.strip() or not units:
            fixed.append(i)
        else:
            units[-1].append(i)
    cost = [sum(len(lines[i]) + 1 for i in u) for u in units]
    size = sum(len(lines[i]) + 1 for i in fixed) + len(note) + 1
    taken: set[int] = set()

    def take(k: int) -> bool:
        nonlocal size
        if k in taken or size + cost[k] > room:
            return False
        taken.add(k)
        size += cost[k]
        return True

    for k, u in enumerate(units):
        if _STARRED.match(lines[u[0]]):
            take(k)
    for _ in range(4):                           # evenly spread picks; again into what is left
        rest = [k for k in range(len(units)) if k not in taken]
        n = min(len(rest), int((room - size) / (sum(cost[k] for k in rest) / len(rest)))) if rest else 0
        added = sum(take(rest[int((j + 0.5) * len(rest) / n)]) for j in range(n))
        if not added:
            break
    keep = set(fixed) | {i for k in taken for i in units[k]}
    body = [line for i, line in enumerate(lines) if i in keep]
    return "\n".join([body[0], note, *body[1:]])


def pack_room(scope: Scope, settings: Any) -> int:
    """The most course material one request carries: PACK_CHARS, less when the model's window is smaller (it also holds
    the answer and the reasoning before it)."""
    from . import appconfig, chatlimits
    from .ai import CHARS_PER_TOKEN, CHARS_PER_TOKEN_BY

    p = appconfig.load().ai_provider
    p = p if p in ("chatgpt", "codex") else "claude"          # (plans need one of these)
    window = chatlimits.of(p, main_model(scope, settings)).window
    return min(PACK_CHARS, int(window * 0.55 * CHARS_PER_TOKEN_BY.get(p, CHARS_PER_TOKEN)))


def _stressed_in(lib: Any, course_id: str, recs: list[Any], trans: Any) -> tuple[list[str], set[tuple[str, int]]]:
    """What the lecturer stressed in a class day: the words of each starred paragraph with its neighbours, and the
    course-file pages on screen then ((file, page), where the captured slides were matched to one)."""
    from . import slidepages
    from .outputs.markdown import part_views

    said: list[str] = []
    shown: set[tuple[str, int]] = set()
    try:
        ids = [r.delivery_id for r in recs]
        names = slidepages.names(lib, course_id, ids)
        for p in part_views(recs, trans, {d: store.load_slides(d) for d in ids if names.get(d)}):
            for i, para in enumerate(p.paragraphs):
                if para.star:
                    said.append(" ".join(x.text for x in p.paragraphs[max(0, i - 1):i + 2])[:1_200])
                    page = (names.get(p.rec.delivery_id) or {}).get(para.slide)
                    shown |= {(page[0], page[1])} if page else set()
    except Exception:  # noqa: BLE001 - the pages are then picked by what is on them
        log.debug("what was stressed could not be read", exc_info=True)
    return said, shown


def gather(lib: Any, settings: Any, course_id: str, scope: Scope) -> dict[str, Any]:
    """The course material for the scope as one text (for the concept list) and the facts the later stages use. Files
    and lectures go whole when they fit; else they share the room, each with what the lecturer stressed first, then
    passages from all over it (planpicks.file_excerpt, _excerpt)."""
    from .chatslides import label_of
    from .outputs.ai_copy import compact_day
    from .outputs.common import select_parts
    from .stressed import _pack_line, for_pack
    from .views import course_detail, todo_days

    d = course_detail(lib, settings, course_id)
    if d is None:
        raise KeyError(t("This course is no longer in your list."))
    course = lib.get_course(course_id)
    weeks = [w for w in d["weeks"] if not scope.weeks or w["no"] in scope.weeks]
    if not scope.weeks:                                       # default: everything up to this week
        weeks = [w for w in weeks if w["past"] or w["current"]] or d["weeks"]
    plan = (d.get("alerts") or {}).get("plan") or []
    out = [f"COURSE: {d['code']} — {d['syllabus'].get('name') or d['display_name']}"]
    if d.get("objectives"):
        out.append(f"Course objectives: {d['objectives']}")
    if d["outcomes_en"]:
        out.append("LEARNING OUTCOMES (English syllabus numbering):")
        out += [f"  LO{i}: {lo}" for i, lo in enumerate(d["outcomes_en"], 1)]
    if d["outcomes_tr"] and d["outcomes_tr"] != d["outcomes_en"]:
        out.append("LEARNING OUTCOMES on IEULearn (Turkish; numbering may differ):")
        out += [f"  LO{i}: {lo}" for i, lo in enumerate(d["outcomes_tr"], 1)]
    if plan:
        # (the weeks the student set, or saved from a chat, over the announced ones: what every dialog shows, exams.py)
        from .exams import every
        from .quizzes import assessment_key

        theirs = {k: e["weeks"] for e in every(d, lib) if e.get("weeks_from") in ("yours", "chat")
                  for k in (e["key"], *(e.get("also") or []))}
        plan = [{**e, "covers": theirs.get(assessment_key(e)) or e.get("covers") or []} for e in plan]
        out.append("ASSESSMENTS ANNOUNCED BY THE LECTURER:")
        out += [f"  {e['name']}: week {e['week'] or '?'}" + (f", covers {_week_span(e['covers'])}" if e.get("covers") else "")
                + (f", covers LO{', LO'.join(map(str, e['los']))}" if e["los"] else "") for e in plan]
    out.append("WEEKS IN SCOPE:")
    for w in weeks:
        topic = " / ".join(x for x in (w["topic_en"], w["topic_tr"]) if x) or ", ".join(u["title"] for u in w["units"])
        out.append(f"  Week {w['no']} ({w['start']} to {w['end']}): {topic}" + (f" — readings: {w['readings']}" if w["readings"] else ""))
    # (also what another week's lecture or announcement says of the assessment the plan is for, by its name)
    keys = [a for a in (d.get("alerts") or {}).get("items", []) if a["category"] != "important"
            and (any(w["start"] and w["start"] <= a["date"][:10] <= (w["end"] or w["start"]) for w in weeks)
                 or (scope.focus and scope.focus.lower() in a["text"].lower()))]
    if keys:
        out.append("WHAT THE LECTURER SAID ABOUT ASSESSMENTS:")
        out += [f"  [{a['category']}] {a['text'][:300]}" for a in keys[:12]]
    from .materials import left_out, name_left_out
    from .studypack import file_where, general_files

    # the lectures first: what was stressed in them says which pages matter most when not all fit
    done = lib.transcribed_ids()
    recs = lib.recordings(course_id)
    days, days_missing = [], []
    said: list[str] = []
    shown: set[tuple[str, int]] = set()
    for w in weeks:
        for day in reversed(w["days"]):          # in the order they were taught (the course page: newest first)
            # "not transcribed" as Make and the course header count it (views.todo_days: no speech isn't missing)
            if todo_days([day]):
                days_missing.append({"day_key": day["day_key"], "date": day["date"], "week": w["no"]})
            if not day["any_done"]:
                continue
            day_recs = [r for r in recs if r.day_key == day["day_key"]]
            trans = store.load_transcripts([r.delivery_id for r in day_recs if r.delivery_id in done])
            full = compact_day(course, day_recs, trans)
            if full:
                ref = f"L{len(days) + 1}"
                urls = {str(i): r.viewer_url for i, r in enumerate(select_parts(day_recs, trans), 1)}
                days.append(({"ref": ref, "day_key": day["day_key"], "date": day["date"], "week": w["no"], "urls": urls},
                             f"\n=== LECTURE {ref} (week {w['no']}) ===\n", full))
                words, pages = _stressed_in(lib, course_id, day_recs, trans)
                said += words
                shown |= pages
    tied = [m for m in for_pack(lib, course_id, d["weeks"], [w["no"] for w in weeks], [x for x, _, _ in days])
            if m["kind"] == "exam"]
    if tied:
        out.append("WHAT THE LECTURER TIED TO AN EXAM IN CLASS (quotes):")
        out += [_pack_line(m) for m in tied[:12]]

    missing, files, students = [], [], []
    seen: set[str] = set()                  # a unit for two weeks ("Hafta 6 ve 7") is in both: its files once

    def add_file(m: dict[str, Any], about: dict[str, Any]) -> None:
        if name_left_out(lib, m):                # grades or a class list by its name: never read, nor downloaded for it
            students.append(about)
            return
        if not m["downloaded"] or m["text"] != "done":
            missing.append(about)
            return
        if left_out(lib, m["id"]):               # a class list: classmates' numbers never go to the AI
            students.append(about)
            return
        pages = [" ".join(page.split()) for page in lib.material_pages(m["id"])]
        if any(pages):
            files.append((about, f"\n=== FILE ({file_where(about)}): {m['file_name'] or m['title']} ===\n", pages,
                          [n for label, n in shown if label == label_of(m)]))

    for w in weeks:
        for u in w["units"]:
            for m in u["materials"]:
                if m["id"] in seen:
                    continue
                seen.add(m["id"])
                add_file(m, {"id": m["id"], "title": m["title"], "week": w["no"]})
    # the course-wide and announcement files the student picked (scope.files; a plan's weeks bring all of theirs)
    general = {m["id"]: m for u in d.get("general") or [] for m in u.get("materials") or []}
    for g in (general_files(lib, d, check=False) if scope.files else []):
        if g["id"] in scope.files and g["id"] not in seen:
            seen.add(g["id"])
            add_file(general[g["id"]], {"id": g["id"], "title": g["title"], "week": g["week"], "group": g["group"]})
    # everything whole when it fits. When not, the files get what they need as long as the lectures keep LECTURES_SHARE
    # of the room (or all they need), and each side shares its part evenly: a short one leaves its share to the others
    room = pack_room(scope, settings)
    budget = room - sum(len(x) + 1 for x in out)
    spoken = sum(len(head) + 1 + len(full) for _, head, full in days)
    pieces = [[(n, f"[p.{n}] {page}") for n, page in enumerate(pages, 1) if page] for _, _, pages, _ in files]
    sizes = [sum(len(x) + 1 for _, x in p) for p in pieces]
    fkeep, frooms = _fit_days(sizes, [len(head) + 1 for _, head, _, _ in files],
                              max(0, budget - min(spoken, int(budget * LECTURES_SHARE))), cap=room)
    used, cut = [], []
    for i in fkeep:
        about, head, pages, on_screen = files[i]
        scores = picks.page_scores(pages, said, on_screen) if frooms[i] < sizes[i] else [0.0] * len(pages)
        text, left = picks.file_excerpt(pieces[i], [scores[n - 1] for n, _ in pieces[i]], frooms[i])
        out.append(head + text)
        used.append(about)
        cut += [{**about, "pages": left}] if left else []
    budget = room - sum(len(x) + 1 for x in out)
    keep, rooms = _fit_days([len(full) for _, _, full in days], [len(head) + 1 for _, head, _ in days], budget, cap=room)
    for i in keep:
        _, head, full = days[i]
        out.append(head + _excerpt(full, rooms[i]))
    pack = "\n".join(out)
    from .doclang import document_language

    return {"pack": pack, "chars": len(pack), "materials_used": used, "materials_missing": missing,
            "materials_students": students,                      # left out: they list students (materials.left_out)
            "materials_cut": cut,                                # read in part, with the pages that did not fit
            **document_language(d, settings, {"pack": pack}),       # the plan's (review sheet's) language, the course's
            "materials_left_out": [about for i, (about, *_) in enumerate(files) if i not in frooms],
            "days_used": [days[i][0] for i in keep], "days_missing": days_missing,
            "days_left_out": [d for i, (d, _, _) in enumerate(days) if i not in rooms],
            "course": {"id": course_id, "code": d["code"], "name": d["display_name"]},
            "weeks": [{"no": w["no"], "start": w["start"], "end": w["end"], "topic": w["topic_en"] or w["topic_tr"]}
                      for w in weeks],
            "los_en": d["outcomes_en"], "los_tr": d["outcomes_tr"], "assessments": plan,
            "student": make_block(lib, course_id)}            # the student's memory (Settings → Chat memory)


def exam_day(lib: Any, settings: Any, course_id: str, scope: Scope, today: Optional[dt.date] = None) -> str:
    """The day to be ready before: of the quiz or exam the plan is for (examroom.when: announced, the student's own, its
    week's class days). With only its week known, or several class days, the first day after today it may be on. "" for
    none, and when it is over. Read when the days are planned, not in gather: it moves with today."""
    if not (scope.focus or scope.focus_key):
        return ""
    from .examroom import find, when
    from .views import course_detail

    d, today = course_detail(lib, settings, course_id), today or dt.date.today()
    e = d and ((scope.focus_key and find(d, scope.focus_key, lib)) or (scope.focus and find(d, scope.focus, lib)))
    if not e:
        return ""
    on, now = when(d, e, lib, today), today.isoformat()
    day = on["date"]
    if on["from"] == "week" and day <= now:
        day = min((today + dt.timedelta(days=1)).isoformat(), on.get("end") or day)
    elif day == now and on["others"]:
        day = on["others"][0]
    return day if day >= now else ""


def _scope_text(scope: Scope, facts: dict[str, Any]) -> str:
    parts = [f"Scope: {_week_span([w['no'] for w in facts['weeks']])}"]
    if scope.focus:
        parts.append(f"preparing for: {scope.focus}")
    if scope.los:
        parts.append("focus learning outcomes: " + ", ".join(f"LO{n}" for n in scope.los))
    if scope.topics.strip():
        parts.append(f"extra topics to recap: {scope.topics.strip()}")
    if scope.difficulties.strip():
        parts.append(f"the student finds these hard: {scope.difficulties.strip()}")
    return " · ".join(parts)


def focused(scope: Scope) -> bool:
    """Whether the plan prepares for something narrower than its weeks (a quiz, chosen outcomes)."""
    return bool(scope.focus or scope.los)


def target(scope: Scope, weeks: Optional[list[int]] = None, shown: bool = False) -> str:
    """What the plan is for, in words: "Quiz 2 (LO1, LO2)", "the focus outcomes (LO3)" or "weeks 4–5" (in English for
    the AI; ``shown``: in the language shown, for the student)."""
    los = ", ".join(f"LO{n}" for n in scope.los)
    if scope.focus:
        return scope.focus + (f" ({los})" if los else "")
    if los:
        return t("the focus outcomes ({los})", los=los) if shown else f"the focus outcomes ({los})"
    return _week_span(scope.weeks if weeks is None else weeks, shown)


def searched(c: dict[str, Any], scope: Scope) -> bool:
    """Whether a concept gets videos: everything the focus needs, the extras only when asked for."""
    return c.get("in_scope", True) or scope.extras or not focused(scope)


# ------------------------------------------------------------------ concepts (AI)
def query_count(scope: Scope, in_scope: bool = True) -> int:
    """How many of a concept's queries are searched: 2 (an explanation, a worked example) - with both languages
    also the Turkish one; an extra topic gets one (two with both languages)."""
    both = scope.video_lang == "both"
    return (3 if both else 2) if in_scope else (2 if both else 1)


def concept_queries(c: dict[str, Any], scope: Scope) -> list[str]:
    """The searches made for a concept (with both languages its last query is the Turkish one: always kept)."""
    qs, n = c.get("queries") or [], query_count(scope, c.get("in_scope", True))
    if scope.video_lang == "both" and len(qs) > n:
        return [*qs[:n - 1], qs[-1]]
    return qs[:n]


def concepts_prompt(scope: Scope, facts: dict[str, Any]) -> str:
    queries = {
        "en": 'queries (2 YouTube searches in English: one for a clear university-level explanation that names the '
              'subject, e.g. "linear algebra pivot columns free variables", and one for a worked example)',
        "tr": 'queries (2 YouTube searches in Turkish - the student wants Turkish videos: one for a clear '
              'university-level explanation that names the subject, e.g. "lineer cebir pivot sütunları serbest '
              'değişkenler", and one for a worked example, e.g. "... örnek soru çözümü")',
        "both": 'queries (3 YouTube searches - the student wants videos in English and in Turkish: in English one for a '
                'clear university-level explanation that names the subject, e.g. "linear algebra pivot columns free '
                'variables", and one for a worked example; then one in Turkish, e.g. "lineer cebir pivot sütunları '
                'örnek soru çözümü")'}[scope.video_lang]
    terms = ("in English" if scope.video_lang == "en" else
             "in English and the same in Turkish, as Turkish teachers say them (e.g. \"eigenvalue\", \"özdeğer\"), "
             "so they are found in Turkish captions too; up to 14 in all")
    if focused(scope):
        what = target(scope)
        serves = (f"the focus outcomes ({', '.join(f'LO{n}' for n in scope.los)})" if scope.los
                  else f"what {what} covers (see the assessments and what the lecturer said)")
        in_scope = (f"in_scope: true if {what} needs the concept — it serves {serves}, or the concepts that do clearly "
                    f"build on it; false for topics of these weeks that {what} does not ask for (they become optional "
                    f"extras). Decide from the outcomes and the lecturer's words, not from the week alone. An "
                    f"application of a method (e.g. network flow or circuits solved with linear systems) is in scope "
                    f"only when the outcomes or the lecturer name it.")
    else:
        in_scope = "in_scope: true for every concept (the student wants everything in these weeks)."
    return f"""TASK: List what the student must learn for this scope, as concepts to study with videos.
Rules:
- Go through the material of every week in scope and list EVERY topic it teaches, so that nothing is silently left out. Each concept is ONE teachable unit: one idea, one procedure or one application. Never lump topics together: e.g. "network flow", "electrical circuits", "migration models" and "Leontief models" are four concepts, not one "applications" concept. 6–{MAX_CONCEPTS} concepts (fewer for a single week), in the order they should be learned, prerequisites first.
- {in_scope}
- skills: 2–6 things the student must be able to DO for the concept, including the cases the material practises or tests that one basic example would miss (e.g. a rectangular matrix, a column without a pivot, an inconsistent system, a parameter that changes the number of solutions, the 2×2 shortcut as well as the general method). Short phrases.
- needs: the ids of the concepts in your list that must be understood before this one ([] if none).
- lecture: where the lecturer explains the concept in class, from the LECTURE texts below: {{"ref": "L1", "part": 2, "from": "13:10", "to": "23:30", "quote": "8-20 words copied word for word from where the explanation is"}}. The tightest passage that holds the whole explanation, usually 3-20 minutes; null when the lecturer only names it or no lecture has it.
- For each concept also: id ("c1", "c2", …), name (plain language), summary (what the student must be able to do; 1–2 sentences), weeks (week numbers), los (outcome numbers from the English list; [] if unclear), kind ("concept", "procedure" or "application"), importance ("core", "supporting" or "prerequisite" — prerequisite only if the material clearly assumes it), focus (true if it matches what the student finds hard), cues (2–4 ways an exam question signals that the concept is needed), terms (4–8 words or short phrases a teacher would SAY when explaining the concept and its skills, {terms}; used to find them in video captions), {queries}.
- practice: for every in-scope concept, one question DRAWN FROM THE COURSE MATERIAL (an example, exercise or slide), preferring its harder skills, with a short worked answer and its source (file and page, or lecture date). Maths in LaTeX between dollars, every backslash doubled as JSON needs (e.g. "$P(A\\\\mid B)=\\\\frac{{P(A\\\\cap B)}}{{P(B)}}$").
- likely: at most {LIKELY} question types that will probably be asked, most certain first, only with evidence in the material: the lecturer said it will be asked or is important for the exam (also when the exam was only mentioned in class and is in no list), a class activity or example they pointed to, a past question. Each: type (the kind of question, at most 10 words), concepts (the ids it needs to be solved), quote (8-25 words of the evidence, copied word for word), where (file and page, or lecture and time). [] when the material shows none.
- gaps: what the scope needs but the material does not show, in one sentence ("" if nothing).
Return JSON: {{"concepts": [{{"id": "c1", "name": "", "summary": "", "weeks": [], "los": [], "kind": "", "importance": "", "in_scope": true, "focus": false, "needs": [], "skills": [], "cues": [], "terms": [], "queries": [], "lecture": null}}], "likely": [{{"type": "", "concepts": ["c1"], "quote": "", "where": ""}}], "practice": [{{"concept": "c1", "question": "", "answer": "", "source": ""}}], "gaps": ""}}

{_scope_text(scope, facts)}{in_prompt(facts)}

=== COURSE MATERIAL ===
{facts['pack']}"""


def clean_concepts(raw: Any, scope: Optional[Scope] = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """The concept list, checked: unique ids, known values, lists of strings - and the scope enforced: without a
    focus everything is in scope; with focus outcomes, a concept tied only to other outcomes is an extra (unless
    the focus builds on it)."""
    raw = raw if isinstance(raw, dict) else {}
    scope = scope or Scope()
    concepts, seen = [], set()
    for i, c in enumerate(raw.get("concepts") or [], 1):
        if not isinstance(c, dict) or not str(c.get("name") or "").strip():
            continue
        cid = str(c.get("id") or f"c{i}").strip() or f"c{i}"
        if cid in seen:
            cid = f"c{i}"
        seen.add(cid)
        lst = lambda k: [str(x).strip() for x in c.get(k) or [] if str(x).strip()]   # noqa: E731
        ints = lambda k: [int(x) for x in c.get(k) or [] if str(x).strip().isdigit()]   # noqa: E731
        importance = c.get("importance") if c.get("importance") in ("core", "supporting", "prerequisite") else "core"
        los = ints("los")
        in_scope = c.get("in_scope") is not False
        if not focused(scope):
            in_scope = True
        elif scope.los and los and not set(los) & set(scope.los) and importance != "prerequisite":
            in_scope = False
        concepts.append({"id": cid, "name": str(c["name"]).strip(), "summary": str(c.get("summary") or "").strip(),
                         "weeks": ints("weeks"), "los": los,
                         "kind": c.get("kind") if c.get("kind") in ("procedure", "application") else "concept",
                         "importance": importance, "in_scope": in_scope,
                         "focus": bool(c.get("focus")), "needs": lst("needs"), "skills": list(dict.fromkeys(lst("skills")))[:6],
                         "cues": lst("cues")[:4], "terms": lst("terms")[:14],
                         "queries": lst("queries")[:3] or [str(c["name"]).strip()]})
    concepts = concepts[:MAX_CONCEPTS]
    if not concepts:
        raise RuntimeError(t("The AI found no concepts in the material for this scope."))
    if not any(c["in_scope"] for c in concepts):        # an outcome mix-up: better a broad plan than an empty one
        for c in concepts:
            c["in_scope"] = True
    ids = {c["id"] for c in concepts}
    for c in concepts:
        c["needs"] = [x for x in c["needs"] if x in ids and x != c["id"]]
    practice = [{"concept": str(p.get("concept") or ""), "question": str(p.get("question") or "").strip(),
                 "answer": str(p.get("answer") or "").strip(), "source": str(p.get("source") or "").strip()}
                for p in raw.get("practice") or [] if isinstance(p, dict) and str(p.get("question") or "").strip()]
    practice = [p for p in practice if p["concept"] in ids or not p["concept"]]
    rank = {c["id"]: (not c["in_scope"], i) for i, c in enumerate(concepts)}
    practice.sort(key=lambda p: rank.get(p["concept"], (True, len(rank))))
    return concepts, practice, str(raw.get("gaps") or "").strip()


def clean_likely(raw: Any, concepts: list[dict[str, Any]], pack: str, days: Iterable[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """The question types the lecturer announced: at most LIKELY, each about listed concepts and with its evidence
    really in the material ``pack``. Their concepts are marked (``likely``: 1 for the surest) and in scope. A lecture
    is named by its date (``days``), not by the pack's "L2"."""
    by_id = {c["id"]: c for c in concepts}
    dates = {d["ref"]: d["date"] for d in days if d.get("ref")}
    out: list[dict[str, Any]] = []
    for x in _listed((raw if isinstance(raw, dict) else {}).get("likely")):
        if not isinstance(x, dict) or len(out) >= LIKELY:
            continue
        of = [c for c in dict.fromkeys(str(c) for c in _listed(x.get("concepts"))) if c in by_id]
        kind, quote = " ".join(str(x.get("type") or "").split())[:120], str(x.get("quote") or "").strip().strip("\"“”'")
        hit = match_quote(quote, [{"start": 0, "text": pack}]) if len(_words(quote)) >= 4 else None
        if not of or not kind or hit is None:
            continue
        where = re.sub(r"\bL(\d+)\b", lambda m: dates.get(m.group(0), m.group(0)), " ".join(str(x.get("where") or "").split()))
        out.append({"type": kind, "concepts": of, "quote": hit[1][:240], "where": where[:80]})
        for cid in of:
            by_id[cid]["likely"] = by_id[cid].get("likely") or len(out)
            by_id[cid]["in_scope"] = True
    return out


def add_lectures(raw: Any, concepts: list[dict[str, Any]], days: list[dict[str, Any]],
                 text_of: Callable[[str], str]) -> None:
    """Puts on each concept the passage of class where the lecturer explained it (``lecture``: planpicks.passage),
    when the AI named one and the transcript bears it out."""
    texts: dict[str, str] = {}

    def text(key: str) -> str:
        if key not in texts:
            texts[key] = text_of(key)
        return texts[key]

    said = {str(c.get("id") or ""): c.get("lecture") for c in _listed((raw if isinstance(raw, dict) else {}).get("concepts"))
            if isinstance(c, dict)}
    for c in concepts:
        found = picks.passage(said.get(c["id"]), [d for d in days if d.get("ref")], text, match_quote)
        if found:
            c["lecture"] = found


# ------------------------------------------------------------------ quotes: what the captions really say
_STAMP = re.compile(r"\[(\d+(?::\d{2}){1,2})\]")
_TOKEN = re.compile(r"\[(\d+(?::\d{2}){1,2})\]|[^\W_]+")      # a time mark, or a word
_SENTENCE = re.compile(r"(?<=[.!?;:])\s+")


def _secs(stamp: str) -> int:
    s = 0
    for part in stamp.split(":"):
        s = s * 60 + int(part)
    return s


def _norm(word: str) -> str:
    folded = unicodedata.normalize("NFKD", word.casefold())
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def _words(text: str) -> list[str]:
    return [_norm(m.group()) for m in _TOKEN.finditer(str(text or "")) if not m.group(1)]


def _run(q: list[str], part: dict[str, Any]) -> tuple[int, float, str]:
    """The longest run of the words ``q`` (in order) in a caption excerpt: (length, when it was said - from the
    excerpt's "[m:ss]" marks, before the first one its start -, the captions' own words for it)."""
    text = str(part.get("text") or "")
    when = float(part.get("start") or 0)
    words: list[tuple[str, float, int, int]] = []
    for m in _TOKEN.finditer(text):
        if m.group(1):
            when = float(_secs(m.group(1)))
        else:
            words.append((_norm(m.group()), when, m.start(), m.end()))
    best, end = 0, -1
    prev = [0] * (len(q) + 1)
    for i, (w, *_) in enumerate(words):
        cur = [0] * (len(q) + 1)
        for j, x in enumerate(q):
            if w == x:
                cur[j + 1] = prev[j] + 1
                if cur[j + 1] > best:
                    best, end = cur[j + 1], i
        prev = cur
    if not best:
        return 0, 0.0, ""
    first, last = words[end - best + 1], words[end]
    return best, first[1], _sentence(text, first[2], last[3])


def _sentence(text: str, a: int, b: int, before: int = 100, after: int = 140) -> str:
    """``text[a:b]`` widened to the sentence around it when its ends are near (the captions' own words for context),
    without the time marks."""
    seg = text[max(0, a - before):a]
    stops = list(re.finditer(r"[.!?\]]\s", seg))
    lo = max(0, a - before) + stops[-1].end() if stops else a
    m = re.search(r"[.!?](?=\s|$)", text[b:b + after])
    hi = b + m.end() if m else b
    return " ".join(_STAMP.sub(" ", text[lo:hi]).split())


def match_quote(quote: str, parts: list[dict[str, Any]]) -> Optional[tuple[float, str]]:
    """Where ``quote`` is in the caption excerpts ``parts``: (time, the captions' exact words) - or None when they
    don't contain it (most of its words in a row, case and punctuation aside), i.e. it is not a real quote. A quote
    stitched together from several sentences keeps its longest sentence that is really there."""
    tries = [quote, *(s for s in _SENTENCE.split(str(quote or "")) if s.strip() != str(quote).strip())]
    best: Optional[tuple[int, float, str]] = None
    for n, piece in enumerate(tries):
        q = _words(piece)
        if not q or (n and len(q) < 5):                 # a stray short sentence proves little
            continue
        need = len(q) if len(q) < 4 else max(4, math.ceil(0.6 * len(q)))
        for part in parts or []:
            hit = _run(q, part)
            if hit[0] >= need and (best is None or hit[0] > best[0]):
                best = hit
        if best and n == 0:
            break                                       # the whole quote is there
    return (best[1], best[2]) if best else None


def find_quote(quote: str, parts: list[dict[str, Any]]) -> Optional[float]:
    """When ``quote`` was said (see :func:`match_quote`), or None if the captions don't contain it."""
    m = match_quote(quote, parts)
    return m[0] if m else None


# ------------------------------------------------------------------ verify (Claude, light model)
def verify_prompt(batch: list[dict[str, Any]], videos: dict[str, dict[str, Any]], excerpts: dict[str, dict[str, list]]) -> str:
    from .videos import fmt_ts

    blocks = []
    for c in batch:
        lines = [f"CONCEPT {c['id']} — {c['name']}: {c['summary']} (terms: {', '.join(c['terms'])})"]
        if c.get("skills"):
            lines.append("  skills: " + "; ".join(f"{i}) {s}" for i, s in enumerate(c["skills"], 1)))
        for vid, wins in (excerpts.get(c["id"]) or {}).items():
            v = videos.get(vid) or {}
            chapters = " · ".join(f"{fmt_ts(ch['start'])} {ch['title']}" for ch in v.get("chapters", [])[:12])
            kind = ("transcribed from its sound by IEUStudia" if v.get("caption_kind") == "speech"
                    else v.get("caption_kind") or "none")
            lines.append(f"  VIDEO {vid} — \"{v.get('title', '')}\" by {v.get('channel', '')} · {fmt_ts(v.get('duration_s', 0))}"
                         f" · captions: {kind} {v.get('caption_lang', '')}")
            if chapters:
                lines.append(f"    chapters: {chapters}")
            for w in wins:
                lines.append(f"    caption excerpt {fmt_ts(w['start'])}–{fmt_ts(w['end'])}: \"{w['text']}\"")
        blocks.append("\n".join(lines))
    return f"""TASK: For each concept, judge each candidate YouTube video ONLY from the evidence given: its chapters and caption excerpts ("[m:ss]" marks the time; automatic captions and transcripts can contain recognition errors). Does the video actually TEACH the concept and its skills the way the course needs them?
For every (concept, video) pair return:
- coverage: "full" (teaches the concept and every listed skill), "partial" (teaches some of the skills, or only part of the concept), "none" (does not teach it, or only names it).
- You read only parts of each video. A skill you don't see in them may well be taught elsewhere in it: leave it out of "skills", and never write that the video lacks it.
- skills: every listed skill the excerpts show it TEACHING or working through (not one it only names), each as its number n, the time t in seconds and a quote of 8–25 words copied word for word from the excerpt where it does that, e.g. {{"n": 2, "t": 312, "quote": "so to standardize it we subtract the mean and then divide by the standard deviation"}}. A skill without such a quote does not count.
- start, end: seconds of the part that teaches it (from the [m:ss] marks and the chapters); every quote's time lies inside it.
- level ("intro", "course" or "advanced"); examples (true if it works through an example or problem); quality (1–5: clarity and correctness as far as the captions show).
- quotes: 1–2 short quotes copied word for word from the excerpts (at most 20 words each) that show the teaching of the concept, each with t, its time in seconds.
- errors: mistakes of the presenter that the captions show (a wrong sign, rule or definition, an arithmetic slip), each with t and what is wrong and the correct version, e.g. {{"t": 754, "text": "says det = ad + bc; it is ad − bc"}}. Recognition errors are NOT mistakes, nor is anything left out. Usually [].
- note: at most 8 words about the video itself, e.g. "different notation", "very fast"; nothing about captions, excerpts or what was not shown; usually "".
Reply with the JSON on a single line (no indentation, no code fence, nothing else): {{"verdicts": [{{"concept": "c1", "video": "VIDEO_ID", "coverage": "partial", "skills": [{{"n": 1, "t": 0, "quote": ""}}], "start": 0, "end": 0, "level": "course", "examples": true, "quality": 4, "quotes": [{{"t": 0, "text": ""}}], "errors": [], "note": ""}}]}}

""" + "\n\n".join(blocks)


def _skill_number(value: Any, count: int) -> int:
    """A skill's number in a verdict (1-based), or 0 when it isn't one of the ``count`` listed."""
    try:
        n = int(str(value).strip())
    except (TypeError, ValueError):
        return 0
    return n if 1 <= n <= count else 0


def clean_verdicts(raw: Any, asked: dict[str, set[str]], videos: dict[str, dict[str, Any]],
                   concepts: Optional[list[dict[str, Any]]] = None,
                   excerpts: Optional[dict[str, dict[str, list]]] = None) -> dict[str, dict[str, dict]]:
    """The verdicts, checked: only the pairs asked about, parts within the video, "full" only with every skill, and
    only the quotes that really are in the captions shown (with their time from there). A skill counts as taught only
    with its own quote of the video teaching it (``proofs``: {skill: {"t", "text"}}, the captions' words); the skills
    the AI named without one are kept apart (``claimed``: all it named). A video the AI says teaches the concept but
    no quote of which is found in the captions doesn't count (coverage "none", ``unproven``)."""
    skills_of = {c["id"]: c.get("skills") or [] for c in concepts or []}
    out: dict[str, dict[str, dict]] = {}
    for v in (raw.get("verdicts") if isinstance(raw, dict) else None) or []:
        if not isinstance(v, dict):
            continue
        cid, vid = str(v.get("concept") or ""), str(v.get("video") or "")
        if vid not in asked.get(cid, set()):
            continue                                              # only pairs we asked about
        dur = float((videos.get(vid) or {}).get("duration_s") or 0)
        try:
            start, end = max(0.0, float(v.get("start") or 0)), float(v.get("end") or dur)
        except (TypeError, ValueError):
            start, end = 0.0, dur
        if dur:
            end = min(end, dur) if end > start else dur
        try:
            quality = max(1, min(5, int(v.get("quality") or 3)))
        except (TypeError, ValueError):
            quality = 3
        said = v.get("coverage") if v.get("coverage") in ("full", "partial", "none") else "none"
        coverage = said
        skills = skills_of.get(cid, [])
        parts = (excerpts or {}).get(cid, {}).get(vid) or []
        claimed: list[str] = []
        proofs: dict[str, dict[str, Any]] = {}
        nums = v.get("skills")
        for s in (nums if isinstance(nums, list) else list(range(1, len(skills) + 1)) if said == "full" else []):
            n = _skill_number(s.get("n") if isinstance(s, dict) else s, len(skills))
            if not n:
                continue
            skill = skills[n - 1]
            claimed += [skill] if skill not in claimed else []
            text = str((s.get("quote") or s.get("text") or "") if isinstance(s, dict) else "").strip().strip("\"“”'")
            hit = match_quote(text, parts) if len(_words(text)) >= PROOF_WORDS else None
            if hit and skill not in proofs:
                proofs[skill] = {"t": round(hit[0]), "text": hit[1][:240]}         # the captions' words
        taught = [s for s in skills if s in proofs]
        quotes = []
        for q in v.get("quotes") or []:
            text = str((q.get("text") if isinstance(q, dict) else q) or "").strip().strip("\"“”'")
            hit = match_quote(text, parts) if text else None
            if hit and all(abs(hit[0] - x["t"]) > 5 for x in quotes):
                quotes.append({"t": round(hit[0]), "text": hit[1][:240]})      # the captions' words, not the AI's
        unproven = said != "none" and not quotes and not proofs
        if said == "none" or unproven:
            coverage, taught = "none", []
        elif said == "full" and len(taught) < len(skills):
            coverage = "partial"                                  # "full" means every skill, each with its quote
        elif said == "partial" and skills and len(taught) == len(skills):
            coverage = "full"
        errors = []
        for e in v.get("errors") or []:
            text = str((e.get("text") if isinstance(e, dict) else e) or "").strip()
            if not text or picks.OF_CAPTIONS.search(text):      # (the recognition's mistake, not the presenter's)
                continue
            try:
                at = max(0.0, float(e.get("t") or 0)) if isinstance(e, dict) else start
            except (TypeError, ValueError):
                at = start
            errors.append({"t": round(min(at, dur) if dur else at), "text": text[:240]})
        proofs = {s: p for s, p in proofs.items() if s in taught}
        evidence = quotes[0]["text"] if quotes else next(iter(proofs.values()), {}).get("text", "")
        out.setdefault(cid, {})[vid] = {
            "coverage": coverage, "skills": taught, "proofs": proofs, "claimed": claimed if said != "none" else [],
            "said": said, "unproven": unproven,
            "start": round(start), "end": round(end), "level": str(v.get("level") or "course"),
            "examples": bool(v.get("examples")), "quality": quality, "quotes": quotes[:2], "errors": errors[:3],
            "evidence": evidence, "note": picks.plain(v.get("note"))[:120]}
    return out


# ------------------------------------------------------------------ assemble: the items (code), their words (AI)
def choose_items(scope: Scope, concepts: list[dict], rows: dict[str, list[dict]],
                 previous: Iterable[str] = ()) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """The plan's items in the order to study (planpicks.choose: each concept once, by the lecturer's own part or a
    good video, whichever is worth its time, one copy of each, in the student's time) and what they leave for a note
    ({concept: its skills no chosen item teaches}). The lecturer's parts only when the student asked for them
    (``scope.own_lectures``); else every concept is taught by YouTube videos (the passages stay saved with the concepts,
    for an Update that asks for them)."""
    previous = list(previous)
    if not scope.own_lectures:
        concepts = [{k: v for k, v in c.items() if k != "lecture"} for c in concepts]
    order = picks.study_order(concepts)
    rows = picks.drop_unwatched(picks.drop_copies(rows, concepts, previous), concepts)
    by = {(r["video"], cid): r for cid, rs in rows.items() for r in rs}
    skills = {c["id"]: c.get("skills") or [] for c in concepts}

    def parts(it: dict[str, Any]) -> dict[str, Any]:   # the parts to watch: where each of its concepts is taught
        rs = [by[(it["video"], cid)] for cid in it["concepts"]]
        return {**it, "segments": [[r["start"], r["end"]] for r in rs]} if all(r["state"] == "verified" for r in rs) else it

    def cost(it: dict[str, Any]) -> int:               # its minutes, as finalize will count them
        if it.get("lecture"):
            return max(1, round((it["lecture"]["end"] - it["lecture"]["start"]) / 60))
        seen = {cid: by[(it["video"], cid)] for cid in it["concepts"]}
        head = next(iter(seen.values()), {})
        dur = float(head.get("duration_s") or 0)
        return _minutes(_parts(parts(it), dur, seen, skills, head.get("chapters") or ()), dur)

    items = picks.choose(concepts, rows, order, scope.minutes, previous, scope.extra_practice, cost)
    items = [parts(it) if it.get("video") else it for it in items]
    return picks.in_order(items, order), picks.untaught(concepts, items, rows)


def assemble_prompt(scope: Scope, facts: dict[str, Any], concepts: list[dict], items: list[dict],
                    notes: dict[str, list[str]], rows: Optional[dict[str, list[dict]]] = None) -> str:
    """The request for the plan's words: a line for each of its chosen ``items``, and the ``notes`` it needs
    (choose_items)."""
    by_id = {c["id"]: c for c in concepts}
    by = {(r["video"], cid): r for cid, rs in (rows or {}).items() for r in rs}
    lines = []
    for it in items:
        names = ", ".join(by_id[c]["name"] for c in it["concepts"] if c in by_id)
        if it.get("lecture"):
            p = it["lecture"]
            lines.append(f"{it['n']}. the student's own lecture of {p['date']}, part {p['part']}: {names}")
            continue
        parts = [by.get((it["video"], c)) or {} for c in it["concepts"]]
        head = next((r for r in parts if r), {})
        skills = list(dict.fromkeys(s for r in parts for s in r.get("skills") or []))
        lines.append(f"{it['n']}. video \"{head.get('title', '')}\" ({head.get('channel', '')}): {names}"
                     + (f"; teaches: {'; '.join(skills)}" if skills else "")
                     + (f" (a second explanation, for who didn't get {it['alternative_to']})" if it.get("alternative_to") else ""))
    wanted = [f"{cid} {by_id[cid]['name']}: {'; '.join(left) or by_id[cid]['summary']}" for cid, left in notes.items()]
    checklist = [f"{c['id']} {c['name']}: {c['summary']}" for c in concepts if c.get("in_scope", True)]
    return f"""TASK: Build the final video study plan: write its texts. The items and their order are already chosen; the student sees your words beside them.
- title: what the plan teaches, at most 8 words, without the course code.
- summary: at most {picks.SUMMARY_WORDS} words: what the plan teaches and in which order.
- items: for every item its "line": what the student will be able to do after it, about 10 words, at most {picks.LINE_WORDS}, starting with a verb (e.g. "Decide whether a set is a subspace with the three tests."). Concrete, no praise, nothing about what the item lacks.
- notes: for every entry under NOTES TO WRITE one note that teaches exactly those points: at most 60 words, then one small worked example. Correct and complete in itself (Markdown; maths in LaTeX, $...$ in a sentence and $$...$$ on lines of their own, every backslash doubled as JSON needs). No other notes.
- checklist: for every concept, "explain": the idea in one plain sentence (at most 20 words), and "recognize": 1-2 signs that a question needs it (at most 10 words each).
- Say each thing once. Write as a tutor to the student. Never say how the plan was made: no word about captions, excerpts, transcripts, checking, skills, supplements or the AI. No filler, no hype, no em dashes. {written_in(facts.get('language', ''), facts.get('taught_in', ''))}
Return JSON: {{"title": "", "summary": "", "items": [{{"n": 1, "line": ""}}], "notes": [{{"concept": "c1", "text": ""}}], "checklist": [{{"concept": "c1", "explain": "", "recognize": [""]}}]}}

{_scope_text(scope, facts)}. Course: {facts['course']['code']}, {facts['course']['name']}.{in_prompt(facts)}
ITEMS:
{chr(10).join(lines) or '(none)'}

NOTES TO WRITE:
{chr(10).join(wanted) or '(none)'}

CONCEPTS:
{chr(10).join(checklist)}"""


def _count(n: Any) -> str:
    """1234 -> "1.2k", 1_731_857 -> "1.7M" (for the AI)."""
    n = int(n or 0)
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if n >= size:
            return f"{n / size:.1f}".rstrip("0").rstrip(".") + unit
    return str(n)


def _video_ref(value: Any, videos: dict[str, dict]) -> str:
    """The video an item means: its id - also when the AI wrote a link or put words around it."""
    text = str(value or "").strip()
    if text in videos:
        return text
    return next((w for w in re.findall(r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{11}(?![A-Za-z0-9_-])", text) if w in videos),
                text)


def _chapter_for(v: dict[str, Any], terms: list[str]) -> Optional[dict[str, Any]]:
    """The chapter whose title names the most of ``terms`` (None when none does): where to open an unchecked video."""
    from .videos import _terms, _tokens

    tl = _terms(terms)
    best, top = None, 0.0
    for ch in v.get("chapters") or []:
        title = " ".join(_tokens(str(ch.get("title") or "")))
        score = sum(term.weight for term in tl if term.rx.search(title))
        if score > top:
            best, top = ch, score
    return best


def _segments(it: dict[str, Any], dur: float) -> list[list[float]]:
    """An item's parts to watch, within the video, with a little lead-in, sorted and merged (gaps under 30 s)."""
    raw = it.get("segments")
    if not isinstance(raw, list) or not raw:
        raw = [[it.get("start"), it.get("end")]]
    out = []
    for s in raw:
        if isinstance(s, dict):
            a, b = s.get("start"), s.get("end")
        elif isinstance(s, (list, tuple)) and len(s) >= 2:
            a, b = s[0], s[1]
        else:
            continue
        try:
            a = max(0.0, float(a or 0))
            b = float(b) if b not in (None, "") else dur
        except (TypeError, ValueError):
            continue
        if dur and (b <= a or b > dur):
            b = dur
        if b <= a:
            continue
        out.append([max(0.0, a - 20) if a > 40 else 0.0, b])          # a little lead-in
    if not out:
        return [[0.0, dur]]
    out.sort()
    merged = [out[0]]
    for a, b in out[1:]:
        if a <= merged[-1][1] + 30:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def _overlaps(segs: list[list[float]], start: float, end: float) -> bool:
    return any(a < end and start < b for a, b in segs)


def _parts(it: dict[str, Any], dur: float, seen: dict[str, dict], skills: dict[str, list[str]],
           chapters: Iterable[Any] = (), cues: Iterable[Any] = ()) -> list[list[float]]:
    """An item's parts to watch as the plan shows them: its own (_segments), the part teaching each of its concepts
    (``seen``: their verdicts) added when outside them, stretched over every moment a skill was seen being taught,
    each starting where it can be followed (planpicks.openings: 0:00 in a short video, else its chapter's or a
    sentence's start)."""
    return picks.openings(_taught_parts(it, dur, seen, skills), dur, chapters, cues)


def _taught_parts(it: dict[str, Any], dur: float, seen: dict[str, dict], skills: dict[str, list[str]]) -> list[list[float]]:
    segs = _segments(it, dur)
    for c, vd in seen.items():
        if vd.get("coverage") not in ("full", "partial"):
            continue
        if not _overlaps(segs, vd["start"], vd["end"]):              # the teaching part must be in the plan
            segs = _segments({"segments": [*segs, [vd["start"], vd["end"]]]}, dur)
        proofs = vd.get("proofs") or {}
        segs = picks.with_proofs(segs, [proofs[s]["t"] for s in vd.get("skills") or [] if s in skills.get(c, []) and s in proofs], dur)
    return segs


def _minutes(segs: list[list[float]], dur: float) -> int:
    secs = sum(b - a for a, b in segs)
    return max(1, round(secs / 60)) if secs > 0 else max(1, round(dur / 60))


def caption_lines(vid: str, langs: tuple[str, ...]) -> list[Any]:
    """A video's caption lines (or what the app heard of it), from the inspection cached on this PC; [] when there is
    none: where a part starts then goes by its chapters and a fixed lead-in alone."""
    from . import videos

    try:
        info = videos._cached_info(vid, langs)
        return list(videos.with_heard(info, langs).cues) if info is not None else []
    except Exception as exc:  # noqa: BLE001 - only where a part starts depends on it
        log.debug("Caption lines of %s: %s", vid, exc)
        return []


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def lecture_row(it: dict[str, Any], urls: dict[str, str]) -> dict[str, Any]:
    """An item from the student's own lecture: the passage (planpicks.passage) as the page and the file show it.
    ``urls``: each recording part's address on Panopto."""
    p = it["lecture"]
    url = urls.get(str(p["part"])) or ""
    url = f"{url}{'&' if '?' in url else '?'}start={p['start']}" if url else ""
    return {"kind": "lecture", "video": "", "day_key": p["day_key"], "date": p["date"], "part": p["part"],
            "title": f"Your lecture of {p['date']}, part {p['part']}", "channel": "", "channel_id": "", "url": url,
            "duration_s": p["end"] - p["start"], "start": p["start"], "end": p["end"], "whole": False,
            "segments": [{"start": p["start"], "end": p["end"], "url": url}],
            "minutes": max(1, round((p["end"] - p["start"]) / 60)), "extra": False, "teaches": [], "state": "lecture",
            "quotes": [{"t": p["t"], "text": p["quote"], "url": ""}], "errors": []}


def finalize(raw: Any, concepts: list[dict], videos: dict[str, dict], practice: list[dict], gaps: str, *,
             items: Optional[list[dict]] = None, verdicts: Optional[dict[str, dict[str, dict]]] = None,
             notes: Optional[dict[str, list[str]]] = None, scope: Optional[Scope] = None, goal: str = "", goal_en: str = "",
             blocked: Optional[Callable[[str, str], bool]] = None, likely: Optional[list[dict]] = None,
             lectures: Optional[list[dict]] = None, today: Optional[dt.date] = None, exam_day: str = "",
             previous: Optional[dict[str, Any]] = None,
             cues_of: Optional[Callable[[str], Iterable[Any]]] = None) -> dict[str, Any]:
    """The plan as it is saved and shown: the chosen ``items`` (choose_items; without them the AI's own list) with
    exact titles, channels, views, links and parts from the real data, what each teaches from the ``verdicts``, the
    AI's words (``raw``) kept short and free of how the app works inside, the days up to the one before the
    ``exam_day`` (the scope's own deadline, of plans from before 5.0, no longer counts), the real total of minutes and
    what changed since the ``previous`` version. Every moment a skill
    was seen being taught is inside the part to watch: the part is stretched, or one more added. A part starts where
    it can be followed (_parts; ``cues_of``: a video's caption lines, when they are at hand, for a sentence's start)."""
    from .videos import watch_url

    raw = raw if isinstance(raw, dict) else {}
    scope, today = scope or Scope(), today or dt.date.today()
    by_id = {c["id"]: c for c in concepts}
    urls = {x["day_key"]: {str(k): v for k, v in (x.get("urls") or {}).items()} for x in lectures or []}
    written = {str(x.get("n")): x for x in _listed(raw.get("items")) if isinstance(x, dict)}
    out: list[dict[str, Any]] = []
    by_n: dict[Any, int] = {}
    for it in items if items is not None else _listed(raw.get("items")):
        if not isinstance(it, dict):
            continue
        listed = [c for c in dict.fromkeys(str(x) for x in it.get("concepts") or []) if c in by_id]
        n = len(out) + 1
        words = written.get(str(it.get("n"))) or {}
        said = words.get("line") or words.get("why")
        if it.get("lecture"):
            by_n[it.get("n", n)] = n
            out.append({**lecture_row(it, urls.get(it["lecture"]["day_key"]) or {}), "n": n, "concepts": listed,
                        "weeks": sorted({w for c in listed for w in by_id[c].get("weeks") or []}), "role": "required",
                        "alternative_to": None, "why": picks.line_for(said, [by_id[c]["name"] for c in listed])})
            continue
        vid = _video_ref(it.get("video"), videos)
        v = videos.get(vid)
        if v is None or v.get("error") or v.get("wrong_lang"):
            continue
        if blocked is not None and blocked(v.get("channel_id", ""), v.get("channel", "")):
            continue
        dur = float(v.get("duration_s") or 0)
        seen = {c: vd for c in listed if (vd := ((verdicts or {}).get(c) or {}).get(vid))}
        concepts_of = [c for c in listed if (seen.get(c) or {}).get("coverage") != "none"]
        if listed and not concepts_of:
            continue                                  # looked into: it teaches none of them
        segs = _parts(it, dur, {c: seen[c] for c in concepts_of if c in seen}, {c: by_id[c].get("skills") or [] for c in concepts_of},
                      v.get("chapters") or (), cues_of(vid) if cues_of else ())
        teaches = []
        for c in concepts_of:
            vd, skills = seen.get(c), by_id[c].get("skills") or []
            if vd and vd.get("coverage") in ("full", "partial"):
                got = [s for s in vd.get("skills") or [] if s in skills]
                proofs = vd.get("proofs") or {}
                teaches.append({"concept": c, "state": vd["coverage"], "skills": got,
                                "not_seen": [s for s in skills if s not in got],    # (in the parts read: not "missing")
                                "proofs": [{"skill": s, "t": proofs[s]["t"], "text": proofs[s]["text"],
                                            "url": watch_url(vid, proofs[s]["t"])} for s in got if s in proofs]})
            else:
                teaches.append({"concept": c, "state": "unchecked", "skills": [], "not_seen": list(skills)})
        found = [seen[c] for c in concepts_of if c in seen]
        heard = [*(q for vd in found for q in vd.get("quotes") or []),
                 *({"t": p["t"], "text": p["text"], "skill": s} for vd in found for s, p in (vd.get("proofs") or {}).items())]
        quotes: list[dict[str, Any]] = []
        for q in sorted(heard, key=lambda q: q["t"]):                 # each moment once (a skill's quote names it)
            same = next((x for x in quotes if abs(x["t"] - q["t"]) <= 5), None)
            if same is None:
                quotes.append({**q, "url": watch_url(vid, q["t"])})
            elif q.get("skill") and not same.get("skill"):
                same["skill"] = q["skill"]
        errors = sorted({e["t"]: {**e, "url": watch_url(vid, e["t"])} for vd in found for e in vd.get("errors") or []
                         if not picks.OF_CAPTIONS.search(e["text"])}.values(), key=lambda e: e["t"])
        whole = len(segs) == 1 and segs[0][0] == 0 and (not dur or segs[0][1] >= dur - 15)
        state = "verified" if any(x["state"] in ("full", "partial") for x in teaches) else "unverified"
        extra = bool(concepts_of) and not any(by_id[c].get("in_scope", True) for c in concepts_of)
        role = it.get("role") if it.get("role") in ("required", "prerequisite", "optional", "alternative") else "required"
        if extra and role in ("required", "prerequisite"):
            role = "optional"                         # the focus does not ask for it
        chapter = None
        if state != "verified" and whole:             # not looked into: open it where its chapters say the topic starts
            chapter = _chapter_for(v, [x for c in concepts_of for x in [*(by_id[c].get("terms") or []), by_id[c]["name"]]])
        by_n[it.get("n", n)] = n
        out.append({
            "n": n, "video": vid, "title": v.get("title", ""), "channel": v.get("channel", ""),
            "channel_id": v.get("channel_id", ""), "view_count": v.get("view_count"), "like_count": v.get("like_count"),
            "upload_date": v.get("upload_date", ""),
            "weeks": sorted({w for c in concepts_of for w in by_id[c].get("weeks") or []}),
            "chapter": {"start": round(chapter["start"]), "title": chapter["title"]} if chapter else None,
            "url": watch_url(vid, (chapter["start"] if chapter else segs[0][0]) or None), "duration_s": dur,
            "start": round(segs[0][0]), "end": round(segs[-1][1]), "whole": whole,
            "segments": [{"start": round(a), "end": round(b), "url": watch_url(vid, a or None)} for a, b in segs],
            "minutes": _minutes(segs, dur), "practice": bool(it.get("practice")),
            "role": role, "alternative_to": it.get("alternative_to"), "concepts": concepts_of, "extra": extra,
            "why": picks.line_for(said, [s for x in teaches for s in x["skills"]] or [by_id[c]["name"] for c in concepts_of]),
            "teaches": teaches, "state": state, "quotes": quotes[:6], "errors": errors[:3]})
    for it in out:
        if it["alternative_to"] is not None:
            it["alternative_to"] = by_n.get(it["alternative_to"])
    names = {c["id"]: c["name"] for c in concepts}
    supplements: list[dict[str, Any]] = []            # (the page calls them notes; plans from before 5.0 use this name)
    for s in [*_listed(raw.get("notes")), *_listed(raw.get("supplements"))]:
        cid = str(s.get("concept") or "") if isinstance(s, dict) else ""
        text = picks.plain_note(s.get("text")) if cid in by_id else ""
        if text and (notes is None or cid in notes) and not any(x["concept"] == cid for x in supplements):
            supplements.append({"concept": cid, "name": names[cid], "text": text})
    order = {cid: i for i, cid in enumerate(picks.study_order(concepts))}
    supplements.sort(key=lambda s: order[s["concept"]])
    coverage = _coverage(concepts, out, supplements)
    checklist = []
    for x in _listed(raw.get("checklist")):
        c = by_id.get(str(x.get("concept"))) if isinstance(x, dict) else None
        if c is not None:                             # (nothing plain left of the AI's words: the concept's own)
            checklist.append({"concept": c["id"], "name": c["name"], "explain": picks.plain(x.get("explain")) or c["summary"],
                              "recognize": [r for r in (picks.plain(r) for r in _listed(x.get("recognize"))) if r][:2] or c["cues"][:2]})
    for c in concepts:
        if c.get("in_scope", True) and not any(x["concept"] == c["id"] for x in checklist):
            checklist.append({"concept": c["id"], "name": c["name"], "explain": c["summary"], "recognize": c["cues"][:2]})
    checklist.sort(key=lambda x: order[x["concept"]])
    total = sum(it["minutes"] for it in out if it["role"] in ("required", "prerequisite"))
    return {
        "title": str(raw.get("title") or "Video study plan").strip(),
        "summary": picks.shorten(picks.plain(raw.get("summary")), picks.SUMMARY_WORDS),
        "items": out, "schedule": picks.study_days(out, today, exam_day),
        "total_minutes": total,
        "optional_minutes": sum(it["minutes"] for it in out if it["role"] == "optional"),
        "coverage": coverage, "checklist": checklist, "supplements": supplements, "practice": practice,
        "likely": likely or [], "completeness": completeness(coverage, scope, goal, total, goal_en),
        "concepts": [{k: c.get(k, d) for k, d in (("id", ""), ("name", ""), ("summary", ""), ("importance", "core"),
                                                  ("focus", False), ("weeks", []), ("los", []), ("in_scope", True),
                                                  ("skills", []), ("likely", 0))} for c in concepts],
        "gaps": picks.plain(gaps), "changes": changes_since(previous, out),
    }


def done_line(result: dict[str, Any]) -> str:
    """A finished plan's line in the list: its videos, the parts of the student's own lectures apart (as the plan's
    page counts them), and the minutes."""
    watch = [it for it in result["items"] if it["role"] != "alternative"]
    own = sum(1 for it in watch if it.get("kind") == "lecture")
    n, minutes = len(watch) - own, result["total_minutes"]
    if not own:
        return tn(n, "{n} video · {minutes} min", "{n} videos · {minutes} min", minutes=minutes)
    parts = tn(own, "{n} part of your lectures", "{n} parts of your lectures")
    return (tn(n, "{n} video", "{n} videos") + " + " if n else "") + parts + " · " + t("{m} min", m=minutes)


def changes_since(previous: Optional[dict[str, Any]], items: list[dict[str, Any]]) -> dict[str, list]:
    """What an update changed: the numbers of the new videos and the titles of the ones no longer in the plan. (A new
    second explanation is left out: the page shows it under its video, without a number.)"""
    old = {it.get("video"): it.get("title", "") for it in (previous or {}).get("items") or [] if it.get("video")}
    if not old:
        return {"added": [], "replaced": [], "removed": []}
    now = {it["video"] for it in items if it["video"]}
    return {"added": [it["n"] for it in items if it["video"] and it["video"] not in old and it["role"] != "alternative"], "replaced": [],
            "removed": [title for vid, title in old.items() if vid not in now]}


def _coverage(concepts: list[dict], items: list[dict], supplements: list[dict]) -> list[dict[str, Any]]:
    """Per concept and skill, how the plan covers it, from what its items were seen teaching: each skill by "video" (a
    required item), "optional" (only an optional one or a backup), "note" or "missing"; the concept "verified" (all of
    it on video), "partial", "note", "unverified" (only a video nobody could look into), "missing", or "skipped": an
    extra the plan leaves out. ``lecture``: the lecturer's own explanation is in the plan."""
    noted = {s["concept"] for s in supplements}
    out = []
    for c in concepts:
        cid, skills = c["id"], c.get("skills") or []
        its = [it for it in items if cid in it["concepts"] and it["state"] != "lecture"]
        taught = [(it, x) for it in its for x in it["teaches"] if x["concept"] == cid and x["state"] in ("full", "partial")]
        rows = []
        for s in skills:
            ns = [it["n"] for it, x in taught if s in x["skills"]]
            core = any(it["role"] in ("required", "prerequisite") for it, x in taught if s in x["skills"])
            rows.append({"text": s, "items": ns,
                         "how": "video" if core else "optional" if ns else "note" if cid in noted else "missing"})
        whole = all(r["how"] in ("video", "optional") for r in rows) if rows else any(x["state"] == "full" for _, x in taught)
        state = ("verified" if taught and whole else "partial" if taught else "note" if cid in noted
                 else "unverified" if its else "missing")
        if not c.get("in_scope", True) and state == "missing":
            state = "skipped"
        out.append({"concept": cid, "name": c["name"], "in_scope": c.get("in_scope", True), "state": state,
                    "lecture": any(cid in it["concepts"] for it in items if it["state"] == "lecture"),
                    "items": [it["n"] for it in its], "skills": rows, "note": cid in noted})
    return out


def completeness(coverage: list[dict], scope: Scope, goal: str, required_minutes: int,
                 goal_en: str = "") -> dict[str, Any]:
    """What the plan covers of what it is for, counted over the skills of the in-scope concepts (a concept without
    skills counts as one). Only what is ``missing`` (on no video, in no note, not in the lecturer's part) is shown."""
    units = []
    for cv in coverage:
        if not cv["in_scope"]:
            continue
        rows = [(r["text"], r["how"]) for r in cv["skills"]] or [
            ("", {"verified": "video", "partial": "video", "note": "note"}.get(cv["state"], "missing"))]
        units += [(cv["name"], s, "lecture" if how == "missing" and cv.get("lecture") else how) for s, how in rows]
    count = {k: sum(1 for u in units if u[2] == k) for k in ("video", "optional", "note", "lecture", "missing")}
    return {"goal": goal or target(scope, shown=True), "goal_en": goal_en or target(scope),
            "complete": bool(units) and not count["missing"], "skills": len(units), **count,
            "missing_list": [f"{s} ({name})" if s else name for name, s, how in units if how == "missing"][:15],
            "extras": [{"name": cv["name"], "items": cv["items"], "state": cv["state"]} for cv in coverage if not cv["in_scope"]],
            "focused": focused(scope), "budget": scope.minutes, "required_minutes": required_minutes}


def notes_after(result: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    """Where each note belongs among the items: {item number: its notes}, after the last item about its concept, else
    after the items of the concepts studied before it (0: before the first item). The page does the same (plans.js)."""
    last: dict[str, int] = {}
    for it in result.get("items") or []:
        for c in it.get("concepts") or [] if it["role"] != "alternative" else []:
            last[c] = it["n"]
    order = [x["concept"] for x in result.get("checklist") or []]
    out: dict[int, list[dict[str, Any]]] = {}
    for s in result.get("supplements") or []:
        before = order[:order.index(s["concept"])] if s["concept"] in order else []
        at = last.get(s["concept"]) or max((last.get(c, 0) for c in before), default=0)
        out.setdefault(at, []).append(s)
    return out


def missing_line(result: dict[str, Any]) -> str:
    """What the plan or review sheet couldn't use: until the student fetches it, or because it did not all fit. In
    English for its file ("" when nothing)."""
    def some(n: Any, what: str) -> str:
        return f"{n} {what}{'s' if n != 1 else ''}"

    days, files = _listed(result.get("days_missing")), _listed(result.get("materials_missing"))
    bits = []
    if days:
        weeks = sorted({d["week"] for d in days if d.get("week")})
        bits.append(some(len(days), "lecture") + (f" of {_week_span(weeks)}" if weeks else "") + " (not transcribed)")
    if files:
        bits.append(f"{some(len(files), 'file')} (not on this PC)")
    for key, what in (("days_left_out", "lecture"), ("materials_left_out", "file")):
        bits += [f"{some(result[key], what)} (did not fit)"] if result.get(key) else []
    out = [f"Not used: {', '.join(bits)}."] if bits else []
    n = result.get("materials_cut") or 0
    out += [f"{some(n, 'file')} {'was' if n == 1 else 'were'} read only in part."] if n else []
    return " ".join(out)


def plan_markdown(result: dict[str, Any], course: dict[str, Any], scope: Scope) -> str:
    """The plan as a Markdown file (Obsidian / VS Code / any editor), laid out as the page shows it."""
    from .videos import fmt_ts

    out = [f"# {result['title']}", "", f"*{course.get('code', '')}, {course.get('name', '')} · {_week_span(scope.weeks)}"
           + (f" · for {scope.focus}" if scope.focus else "") + f" · made with IEUStudia on {dt.date.today().day} {dt.date.today():%b %Y}*", ""]
    if result.get("summary"):
        out += [result["summary"], ""]
    cp, items = result.get("completeness") or {}, result["items"]
    if missing_line(result):
        out += [f"> {missing_line(result)}", ""]
    if cp.get("missing_list"):
        out += [f"> Read these in your slides: {'; '.join(cp['missing_list'])}.", ""]
    gone = [str(r.get("old", "") if isinstance(r, dict) else r) for r in (result.get("changes") or {}).get("removed") or []]
    if gone:
        out += [f"> No longer in the plan: {'; '.join(gone)}.", ""]
    out += [f"## Watch ({result['total_minutes']} min)", ""]
    if len(result.get("schedule") or []) > 1:
        out += [" · ".join(f"**{s['day']}** {', '.join(map(str, s['items']))}" for s in result["schedule"]), ""]
    likely = {c for x in result.get("likely") or [] for c in x.get("concepts") or []}
    after = notes_after(result)
    numbers = {it["n"] for it in items if it["role"] != "alternative"}
    backups = [it for it in items if it["role"] == "alternative" and it.get("alternative_to") in numbers]
    main = [it for it in items if it not in backups]

    def part(it: dict[str, Any]) -> str:
        if it.get("whole"):
            return ""
        segs = it.get("segments") or [{"start": it["start"], "end": it["end"], "url": it["url"]}]
        return " · " + ", ".join(f"[{fmt_ts(s['start'])}–{fmt_ts(s['end'])}]({s['url']})" if s.get("url") else
                                 f"{fmt_ts(s['start'])}–{fmt_ts(s['end'])}" for s in segs)

    def notes(n: int) -> list[str]:
        return [x for s in after.get(n) or [] for x in ("", f"**Note: {s['name']}**", "", s["text"], "")]

    out += notes(0)
    for it in main:
        name = f"[{it['title']}]({it['url']})" if it["url"] else it["title"]
        out.append(f"{it['n']}. **{name}**{', ' + it['channel'] if it['channel'] else ''} · {it['minutes']} min{part(it)}"
                   + (" · optional" if it["role"] == "optional" else " · extra practice" if it.get("practice")
                      else " · likely in the exam" if likely & set(it["concepts"]) else ""))
        out += [f"   - {it['why']}"] if it.get("why") else []
        out += [f"   - Mistake at [{fmt_ts(e['t'])}]({e['url']}): {e['text']}" for e in (it.get("errors") or [])[:1]]
        out += [f"   - Didn't get it? Try this: [{b['title']}]({b['url']}), {b['channel']} · {b['minutes']} min{part(b)}"
                for b in backups if b["alternative_to"] == it["n"]]
        out += notes(it["n"])
    out += ["", "## Checklist", ""]
    out += [f"- [ ] **{x['name']}**: {x['explain']}" + (f" *{'; '.join(x['recognize'])}*" if x["recognize"] else "")
            for x in result["checklist"]]
    if result.get("practice"):
        out += ["", "## Practice (from your course material)", ""]
        for i, p in enumerate(result["practice"], 1):
            out += [f"**{i}. {p['question']}**" + (f" *({p['source']})*" if p.get("source") else ""), "",
                    f"> {p['answer']}".replace("\n", "\n> "), ""]
    out += ["", "## How was this checked?", "", "An AI read what the videos say at these moments. It can be wrong.", ""]
    for it in items:
        said = [f"[{fmt_ts(q['t'])}]({q['url']}) “{q['text']}”" if q.get("url") else f"{fmt_ts(q['t'])} “{q['text']}”"
                for q in (it.get("quotes") or [])[:4]]
        said += [f"mistake at [{fmt_ts(e['t'])}]({e['url']}): {e['text']}" for e in (it.get("errors") or [])[1:]]
        out += [f"- {it['title']}: {' · '.join(said)}"] if said else []
    if cp.get("extras"):
        out += ["", f"Also in these weeks, not on {cp.get('goal_en') or 'this'}: {', '.join(x['name'] for x in cp['extras'])}."]
    if result.get("gaps"):
        out += ["", f"Not in your material: {result['gaps']}"]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip() + "\n"


# ------------------------------------------------------------------ exam review sheet (one request)
SYSTEM_PREP = ("You are an experienced university tutor writing exam preparation material for a student. You use only "
               "the course material you are given (say so when it is thin instead of inventing), you write Markdown "
               "with LaTeX maths ($...$ in a sentence, $$...$$ on lines of their own), and you deliver the complete "
               "sheet without asking questions.\n" + STYLE + "\n\n" + ALERTS_MD)


GUIDES_DIR = "Study guides"          # a course's folder of them (5.0; those made before stay in "Review sheets")


def prep_title(scope: Scope, facts: dict[str, Any], shown: bool = False) -> str:
    """"Quiz 2 study guide": in English for its file, ``shown`` in the language shown."""
    what = scope.focus or _capital(_week_span([w["no"] for w in facts["weeks"]], shown))
    return t("{what} study guide", what=what) if shown else f"{what} study guide"


def _guide_name(stem: str) -> str:
    """A study guide's title from its file's name: "2026-11-04 - Weeks 1–7 review sheet" → "Weeks 1–7 study guide"
    (one made before 5.0 keeps its file and folder, under the old name)."""
    title = stem.split(" - ", 1)[-1] if " - " in stem else stem
    return re.sub(r"\breview sheet(?=$| \(\d+\)$)", "study guide", title)


def prep_words(weeks: int) -> int:
    """How long a review sheet is, without its practice: about 900 words for up to three weeks, more for a midterm
    (seven weeks: 1,700) or a final, at most 2,500."""
    return min(2_500, 900 + 200 * max(0, weeks - 3))


def prep_prompt(scope: Scope, facts: dict[str, Any]) -> str:
    n = len(facts.get("weeks") or [])
    words = prep_words(n)
    types = "2-4" if n <= 3 else "4-8"
    return f"""TASK: Write an exam review sheet for the scope below, from the course material only.
Length: about {words} words without the practice. Say each thing once, in the place where the student needs it.
Use exactly these sections:
## What to expect
{types} question types, the one the lecturer announced or stressed most first. One line each: the type, then the evidence: one short quote of the lecturer with its date, or the class example, past question or outcome that points to it. Say "likely" only where the evidence does.
## How to solve them
One ### subsection per question type, in the same order. In each: how to recognise it (one line), the steps (numbered), one worked example with the material's own numbers where it has them, and the one trap that costs marks there.
## Formulas
A small table: the formula and when it applies. Only formulas these questions use.
## Practice
3-5 questions in the course's style, the announced type first. After each, its worked solution as a block quote starting with "**Solution.**".
Rules:
- Only what this exam's outcomes and weeks ask for. A method, rule or trap appears once: no list of common mistakes, no checklist, no recap.
- Nothing about the files or lectures you received, what is cut off or missing, or how you wrote the sheet.
- After a fact that is worth looking up, its place in brackets: file and page, or lecture date.
{written_in(facts.get('language', ''), facts.get('taught_in', ''))}

{_scope_text(scope, facts)}{in_prompt(facts)}

=== COURSE MATERIAL ===
{facts['pack']}"""


def prep_pdf(s: Any, plan: dict[str, Any]) -> Optional[Path]:
    """A finished review sheet as a PDF in the app's document look (the Export menu's, outputs/doc.py), next to its
    Markdown file under the same name; printed again each time (it is one request's writing, so it is quick)."""
    import tempfile

    from .outputs import doc as D
    from .studypack import _print_to, made_on

    r = plan.get("result") or {}
    md_path = Path(str(r.get("file") or ""))
    if plan.get("status") != "done" or not r.get("markdown") or not md_path.name:
        return None
    from .doclang import word, writing_in

    course = s.lib.get_course(plan["course_id"])
    title = _guide_name(md_path.stem) if " - " in md_path.stem else (r.get("title") or "Study guide")
    day = made_on(plan)
    line = missing_line(r)
    lang = "tr" if D.turkish(r["markdown"]) else "en"
    with writing_in(lang):
        kicker = word("Study guide")
    doc = D.Doc(title, kicker=kicker, course=course.code if course else "",
                subtitle=f"Made with IEUStudia on {day.day} {day:%b %Y}",
                blocks=[D.Markdown((f"> {line}\n\n" if line else "") + r["markdown"], top=1)], lang=lang)
    pdf = md_path.with_suffix(".pdf")
    with tempfile.TemporaryDirectory(prefix="ieus-sheet-") as tmp:
        page = Path(tmp) / "sheet.html"
        page.write_bytes(D.to_html(doc).encode("utf-8"))
        try:
            pdf.parent.mkdir(parents=True, exist_ok=True)
            return pdf if _print_to(page, pdf) else None
        except OSError:
            log.warning("The study guide's PDF could not be made", exc_info=True)
            return None


# ------------------------------------------------------------------ the stages' pieces
def find_terms(c: dict[str, Any], missing: Optional[list[str]] = None) -> list[str]:
    """What to look for in a video's captions for a concept: its terms, its skills (``missing``: only those no checked
    video teaches yet) and its name."""
    return [*c.get("terms", []), *(c.get("skills", []) if missing is None else missing), c["name"]]


def video_row(info: Any, langs: tuple[str, ...]) -> dict[str, Any]:
    """What a plan keeps of an inspected video - or of why YouTube refused it -, with whether it is in the plan's
    languages and, when it is, what is wrong with its captions (videos.caption_problem; "" when nothing)."""
    from . import videos

    if isinstance(info, Exception):
        return {"error": str(info), "error_kind": str(getattr(info, "kind", "error"))}
    row = {"title": info.title, "channel": info.channel, "duration_s": info.duration_s,
           "caption_kind": info.caption_kind, "caption_lang": info.caption_lang,
           "has_captions": info.has_captions, "upload_date": info.upload_date,
           "view_count": info.view_count, "like_count": getattr(info, "like_count", None),
           "channel_id": getattr(info, "channel_id", ""), "language": getattr(info, "language", ""),
           "chapters": [{"start": ch.start, "end": ch.end, "title": ch.title} for ch in info.chapters],
           "caption_problem": "", "heard": dict(getattr(info, "heard", None) or {})}
    if not videos.in_languages(info, langs):
        row["wrong_lang"] = True                              # spoken in another language: not a candidate
    else:
        row["caption_problem"] = videos.caption_problem(info, langs)
    return row


def excerpt_parts(info: Any, terms: list[str], top: int) -> list[dict[str, Any]]:
    """The parts of a video's captions that talk most about ``terms``, as timed text for the verification - the
    opening when no term is found (it still tells a lot)."""
    from . import videos

    wins = videos.windows(info, terms, top=top)
    if not wins and info.cues:
        wins = [{"start": 0.0, "end": min(info.duration_s or 180, 180), "score": 0}]
    return [videos.stamped_part(info, w["start"], w["end"], limit=EXCERPT_CHARS) for w in wins]


def no_video(concepts: list[dict[str, Any]], verdicts: dict[str, dict[str, dict]]) -> dict[str, list[str]]:
    """The in-scope concepts no video teaches anything of: {concept id: its skills}."""
    return {c["id"]: list(c.get("skills") or []) for c in concepts if c.get("in_scope", True)
            and not any(vd.get("coverage") in ("full", "partial") for vd in (verdicts.get(c["id"]) or {}).values())}


def more_queries_prompt(scope: Scope, facts: dict[str, Any], concepts: list[dict[str, Any]],
                        gaps: dict[str, list[str]], tried: dict[str, list[str]]) -> str:
    """For the concepts with gaps: new YouTube searches, aimed at what no checked video teaches yet."""
    lang = {"en": "in English", "tr": "in Turkish, with the words Turkish teachers use",
            "both": "in English, and the last one in Turkish with the words Turkish teachers use (e.g. \"özdeğer\")"}
    lines = []
    for c in concepts:
        if c["id"] not in gaps:
            continue
        missing = gaps[c["id"]]
        lines.append(f"{c['id']} — {c['name']}: {c['summary']}")
        lines.append("   not taught by any video checked so far: " + ("; ".join(missing) if missing else "the concept itself"))
        lines.append("   already searched: " + "; ".join(f"\"{q}\"" for q in tried.get(c["id"], [])))
    return f"""TASK: YouTube searches for what the videos checked so far do not teach. For each concept below write {MORE_QUERIES} new YouTube searches, best first, {lang[scope.video_lang]}, that would find a video teaching exactly what is still missing: first a narrow one for the missing skills themselves (e.g. "normal approximation binomial continuity correction"), then ones that say it differently from the searches already made (other words a teacher would use, "example", "exam problem", the name of the method). 3–8 words each, naming the subject; never one already searched.
Reply with the JSON on a single line: {{"searches": [{{"concept": "c1", "queries": ["", ""]}}]}}

Course: {facts['course']['code']} — {facts['course']['name']}
""" + "\n".join(lines)


def clean_more_queries(raw: Any, gaps: dict[str, list[str]], tried: dict[str, list[str]]) -> dict[str, list[str]]:
    """The AI's new searches: only for concepts with gaps, none already made, at most MORE_QUERIES each (and one more
    in Turkish with both languages)."""
    out: dict[str, list[str]] = {}
    for x in (raw.get("searches") if isinstance(raw, dict) else None) or []:
        if not isinstance(x, dict) or str(x.get("concept") or "") not in gaps:
            continue
        cid = str(x["concept"])
        done = {" ".join(q.casefold().split()) for q in tried.get(cid, [])}
        qs = []
        for q in x.get("queries") or []:
            q = " ".join(str(q or "").split())[:120]
            if q and " ".join(q.casefold().split()) not in done and q not in qs:
                qs.append(q)
        out[cid] = qs[:MORE_QUERIES + 1]
    return out


def fallback_queries(c: dict[str, Any], missing: list[str]) -> list[str]:
    """Searches made in code when the AI wrote none: the concept with each missing skill, then with an example."""
    name = c["name"]
    qs = [" ".join(f"{name} {s}".split()[:9]) for s in missing[:2]]
    return qs + [f"{name} example problem", f"{name} explained"]


def _hit(h: dict[str, Any]) -> Any:
    """A search hit kept in a plan (a dict) as the object videos.rank takes."""
    return SimpleNamespace(**{"description": "", "channel_id": "", "like_count": None, "view_count": None,
                              "duration_s": 0.0, "channel": "", "title": "", **h})


def _upload(h: Any) -> dict[str, Any]:
    """A search hit's title and length, for planpicks.same_upload."""
    return {"title": h.title, "duration_s": h.duration_s}


def _hit_json(h: Any) -> dict[str, Any]:
    return h.to_json() if hasattr(h, "to_json") else dict(vars(h))


OWN_LECTURES_NOTED = "plans_own_lectures"      # meta: older video plans' lecture parts were noted in their scope


def keep_own_lectures(lib: Any) -> int:
    """Video plans made before 5.0.1 had no ``own_lectures`` (their lecturer's parts were always allowed); it now
    defaults to False, so an Update of such a plan replaced its lecture parts with YouTube videos. A plan of then whose
    result has parts of the student's own lectures gets ``own_lectures: True`` in its scope (once, at the first start
    of 5.0.1), and its Update keeps them unless the student turns them off; one without keeps the new default. Returns
    how many plans were changed."""
    if lib.get_meta(OWN_LECTURES_NOTED):
        return 0
    n = 0
    for brief in lib.plans():
        sc = brief.get("scope") or {}
        if (sc.get("kind") or "videos") != "videos" or "own_lectures" in sc:
            continue
        items = ((lib.plan(brief["id"]) or {}).get("result") or {}).get("items") or []
        if any(isinstance(it, dict) and it.get("kind") == "lecture" for it in items):
            lib.set_plan_scope(brief["id"], {**sc, "own_lectures": True})
            n += 1
    lib.set_meta(OWN_LECTURES_NOTED, "1")
    if n:
        log.info("%d video plan(s) from before 5.0.1 keep their lecture parts on Update", n)
    return n


# ------------------------------------------------------------------ the runner
class PlanRunner:
    """Builds plans one at a time on a background thread; progress goes out as ``{"type": "plan", ...}`` events."""

    def __init__(self, services: Any, ask: Optional[Callable[..., tuple[Any, dict]]] = None,
                 ask_text: Optional[Callable[..., dict]] = None) -> None:
        self._s = services
        self._ask = ask                  # tests replace Claude with these two
        self._ask_text = ask_text
        self._lock = threading.Lock()
        self._queue: list[str] = []
        self._cancel: dict[str, threading.Event] = {}
        self._waits: dict[str, Any] = {}  # the run's wait, said with its events (aiwait: what the AI does now)
        self._worker: Optional[Any] = None       # (callpool.Spawned: alive until _work returns)
        if not getattr(services, "beside_app", False):      # (a command line next to the open app: its plans run)
            services.lib.pause_running_plans()
            try:
                keep_own_lectures(services.lib)
            except Exception:  # noqa: BLE001 - only an Update's default for an older plan
                log.warning("Older plans' lecture parts couldn't be noted", exc_info=True)

    # ---- public
    def create(self, course_id: str, scope: dict[str, Any], parent_id: str = "") -> str:
        scope = dict(scope or {})
        if scope.get("video_lang") not in ytprefs.LANGS and not scope.get("allow_tr"):
            scope["video_lang"] = ytprefs.load().lang             # the language chosen in Settings
        s = Scope.from_json(scope)
        s.deadline = ""                               # a new plan's days end before its exam, with none no date
        from .ai import provider
        from .effort import LEGACY, OPENAI

        if provider() in OPENAI and s.model:          # ChatGPT has no Claude model: the plan keeps only its level
            if not s.effort and parent_id and s.model in LEGACY:
                s.effort = LEGACY[s.model]            # a new version of a plan from before reasoning levels
            s.model = ""
        pid = uuid.uuid4().hex[:12]
        self._s.lib.create_plan(pid, course_id, s.to_json(), "", parent_id)
        from . import usage

        usage.used_plan(s.kind)
        return pid

    def start(self, plan_id: str, from_stage: str = "") -> None:
        plan = self._s.lib.plan(plan_id)
        if plan is None:
            raise KeyError(t("This no longer exists."))
        if from_stage in STAGE_NAMES:                 # redo a stage and everything after it
            data = plan["data"]
            for st in STAGE_NAMES[STAGE_NAMES.index(from_stage):]:
                data.pop(st, None)
                for extra in {"verify": ("verify_parts",), "more": ("more_parts",), "listen": ("listened",),
                              "search": ("search_failed",)}.get(st, ()):
                    data.pop(extra, None)                # its finished requests (what it listened to) too
            self._s.lib.update_plan(plan_id, data=data)
        with self._lock:
            if plan_id in self._queue or plan_id in self._cancel:
                return
            self._queue.append(plan_id)
            self._cancel[plan_id] = threading.Event()
            if self._worker is None or not self._worker.is_alive():
                self._worker = spawn(self._work, "plans")      # (callpool: Make never waits for the loader)
        self._s.lib.update_plan(plan_id, status="queued", message=t("Waiting…"), error="")
        self._emit(plan_id)

    def cancel(self, plan_id: str) -> None:
        with self._lock:
            ev = self._cancel.get(plan_id)
            if plan_id in self._queue:
                self._queue.remove(plan_id)
                self._cancel.pop(plan_id, None)
                self._s.lib.update_plan(plan_id, status="paused", message=t("Stopped: resume to continue"))
                self._emit(plan_id)
        if ev is not None:
            ev.set()

    def busy(self) -> bool:
        with self._lock:
            return bool(self._cancel)

    def shutdown(self) -> None:
        with self._lock:
            events = list(self._cancel.values())
            self._queue.clear()
        for ev in events:
            ev.set()

    # ---- the work
    def _work(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._worker = None
                    return
                plan_id = self._queue.pop(0)
                cancel = self._cancel.get(plan_id) or threading.Event()
            try:
                self._tracked(plan_id, cancel)
            except Cancelled:
                self._s.lib.update_plan(plan_id, status="paused", message=t("Stopped: resume to continue"))
            except Exception as exc:  # noqa: BLE001 - reported on the plan
                log.exception("Plan %s failed", plan_id)
                # the page's notice (notices.js) adds that Resume goes on from this step, keeping the steps done
                self._s.lib.update_plan(plan_id, status="error", error=str(exc) or exc.__class__.__name__,
                                        message=t("Something went wrong"))
            finally:
                with self._lock:
                    self._cancel.pop(plan_id, None)
                self._waits.pop(plan_id, None)
                self._emit(plan_id)

    def _tracked(self, plan_id: str, cancel: threading.Event) -> None:
        """The run, with a wait every AI request it makes reports to (aiwait): sending, thinking, writing, retries,
        the time left; each plan event carries it."""
        from . import aiwait
        from .ai import ai_name, provider

        sc = (self._s.lib.plan_brief(plan_id) or {}).get("scope") or {}
        kind = sc.get("kind") or "videos"
        # (the model and level the scope asked for, so the log's start line names them; each request sets its own)
        wait = aiwait.Wait(lambda snap: self._emit(plan_id, wait=snap), ai=ai_name(), provider=provider(),
                           model=str(sc.get("model") or getattr(self._s.settings, "ai_model", "") or ""),
                           level=str(sc.get("effort") or ""), kind=kind, where=kind)
        self._waits[plan_id] = wait
        with aiwait.tracking(cancel, wait):
            self._run(plan_id, cancel)

    def _emit(self, plan_id: str, **extra: Any) -> None:
        p = self._s.lib.plan_brief(plan_id)
        if p is None:
            return
        wait = self._waits.get(plan_id)
        if wait is not None and "wait" not in extra and p.get("status") == "running":
            wait.set_kind(f"{(p.get('scope') or {}).get('kind') or 'videos'}.{p.get('stage') or ''}")   # (its speeds)
            extra["wait"] = wait.snapshot()
        self._s.emit({"type": "plan", "id": plan_id, "course_id": p["course_id"], "status": p["status"],
                      "stage": p["stage"], "progress": p["progress"], "message": p["message"], "error": p["error"],
                      "title": p["title"], "kind": (p.get("scope") or {}).get("kind", ""), **extra})

    def _ask_json(self, prompt: str, model: str, cancel: threading.Event, level: str = "") -> tuple[Any, dict]:
        from .ai import ask_json

        return (self._ask or ask_json)(SYSTEM, prompt, model=model, effort=level, cancel=cancel)

    def _stage(self, plan_id: str, name: str, progress: float, message: str = "") -> None:
        label = t(LABELS[name])
        self._s.lib.update_plan(plan_id, status="running", stage=name, progress=round(progress, 3),
                                message=message or label + "…")
        self._emit(plan_id)

    def _run(self, plan_id: str, cancel: threading.Event) -> None:
        from . import videos

        plan = self._s.lib.plan(plan_id)
        if plan is None:
            return
        scope = Scope.from_json(plan["scope"])
        data: dict[str, Any] = plan["data"] or {}
        usage: dict[str, dict[str, int]] = plan["usage"] or {}
        model = main_model(scope, self._s.settings)
        verify_with = getattr(self._s.settings, "verify_model", "") or VERIFY_MODEL
        level, verify_level = levels(scope, self._s.settings)
        verify_shown = model_shown(verify_with, verify_level)

        def save(**more: Any) -> None:
            self._s.lib.update_plan(plan_id, data=data, usage=usage, **more)

        def add_usage(stage: str, res: dict[str, Any]) -> None:
            u = usage.setdefault(stage, {})
            for k, v in (res.get("usage") or {}).items():
                u[k] = u.get(k, 0) + int(v or 0)
            u["model"] = res.get("model", "")

        def check() -> None:
            if cancel.is_set():
                raise Cancelled()

        if scope.kind in ("pack", "sheet", "quiz", "cards"):     # stages of their own (a quiz: quizzes.py, cards: cards.py)
            from . import cards, cheatsheet, quizzes, studypack

            {"pack": studypack, "sheet": cheatsheet, "quiz": quizzes, "cards": cards}[scope.kind].run(
                self, plan, scope, data, usage, model, cancel)
            return
        # gather
        if "gather" not in data:
            self._stage(plan_id, "gather", 0.02)
            data["gather"] = gather(self._s.lib, self._s.settings, plan["course_id"], scope)
            if plan.get("parent_id") and scope.kind == "videos":
                data.update(self._reusable(plan["parent_id"], scope, data["gather"]))
            save()
        facts = data["gather"]
        check()
        if scope.kind == "prep":
            self._write_prep(plan, scope, facts, model, cancel, add_usage, save, data)
            return
        # concepts
        if "concepts" not in data:
            self._stage(plan_id, "concepts", 0.08, t("Working out what you need to learn ({model})…", model=model_shown(model, level)))
            raw, res = self._ask_json(concepts_prompt(scope, facts), model, cancel, level)
            from .studypack import lecture_text

            concepts, practice, gaps = clean_concepts(raw, scope)
            likely = clean_likely(raw, concepts, facts["pack"], facts["days_used"])
            add_lectures(raw, concepts, facts["days_used"], lambda key: lecture_text(self._s.lib, plan["course_id"], key))
            first = {c["id"]: c.get("likely") or LIKELY + 1 for c in concepts}       # the announced type's question first
            practice.sort(key=lambda p: first.get(p["concept"], LIKELY + 2))
            add_usage("concepts", res)
            data["concepts"] = {"concepts": concepts, "practice": practice, "gaps": gaps, "likely": likely}
            save()
        concepts = data["concepts"]["concepts"]
        todo_c = [c for c in concepts if searched(c, scope)]
        qs_of = {c["id"]: concept_queries(c, scope) for c in todo_c}         # extras: fewer searches
        prefs = ytprefs.load()                    # the channels the student prefers / never wants (read once per run)
        langs = ytprefs.caption_langs(scope.video_lang)
        check()
        # search
        if "search" not in data:
            queries = sorted({q for c in todo_c for q in qs_of[c["id"]]})
            done_q = [0]

            def on_search(n: int, total: int, label: str) -> None:
                done_q[0] = n
                self._stage(plan_id, "search", 0.25 + 0.15 * n / max(1, total),
                            t("Searching YouTube: “{query}” ({n}/{total})", query=label, n=n, total=total))

            self._stage(plan_id, "search", 0.25, tn(len(todo_c), "Searching YouTube for {n} concept…",
                                                    "Searching YouTube for {n} concepts…"))
            found = videos.search_many(queries, limit=8, cancel=cancel, progress=on_search)
            # the preferred channels are also searched themselves (their first few, with each topic's first query)
            mine = [(ch["id"], qs_of[c["id"]][0]) for c in todo_c if c.get("in_scope", True) and qs_of[c["id"]]
                    for ch in prefs.allow[:PREFERRED_SEARCHED]]
            if mine:
                self._stage(plan_id, "search", 0.4, t("Searching your preferred channels…"))
                own = videos.channel_search_many(mine, cancel=cancel)
            else:
                own = {}
            check()
            cands: dict[str, list[dict]] = {}
            failures = 0
            for c in todo_c:
                hits, seen = [], set()
                results = [found.get(q) for q in qs_of[c["id"]]]
                results += [own.get(key) for key in mine if key[1] == (qs_of[c["id"]] or [""])[0]]
                for res_q in results:
                    if isinstance(res_q, Exception) or res_q is None:
                        failures += 1
                        continue
                    for h in res_q:
                        if h.id not in seen:
                            seen.add(h.id)
                            hits.append(h)
                ranked = videos.rank(hits, c["terms"] + [c["name"]], allow=prefs.is_allowed, block=prefs.is_blocked,
                                     lang="" if scope.video_lang == "both" else scope.video_lang)
                ranked = picks.first_uploads(ranked, _upload)[:CANDIDATES]          # a re-upload: not looked into
                cands[c["id"]] = [h.to_json() for h in ranked]
            if failures and not any(cands.values()):
                err = next((r for r in found.values() if isinstance(r, Exception)), None)
                raise RuntimeError(t("YouTube search failed: {error}", error=err) if err else t("YouTube search failed."))
            data["search"] = cands
            data["search_failed"] = {q: r.kind for q, r in found.items() if isinstance(r, videos.VideoError)}
            save()
        cands = data["search"]
        check()
        # inspect
        if "inspect" not in data:
            order = sorted(todo_c, key=lambda c: (not c.get("in_scope", True), c["importance"] != "core", not c["focus"]))
            per = {c["id"]: INSPECT if c.get("in_scope", True) else INSPECT_EXTRA for c in todo_c}
            ids: list[str] = []
            for c in order:
                for h in cands.get(c["id"], [])[:per[c["id"]]]:
                    if h["id"] not in ids and len(ids) < MAX_VIDEOS:
                        ids.append(h["id"])

            def on_inspect(n: int, total: int, label: str) -> None:
                self._stage(plan_id, "inspect", 0.40 + 0.13 * n / max(1, total),
                            t("Looking into: {title} ({n}/{total})", title=shown_cap(label[:60]), n=n, total=total))

            self._stage(plan_id, "inspect", 0.40, tn(len(ids), "Looking into {n} video…",
                                                     "Looking into {n} videos…"))
            infos = videos.inspect_many(ids, langs=langs, cancel=cancel, progress=on_inspect)
            check()

            def usable(vid: str) -> bool:
                info = infos.get(vid)
                return info is not None and not isinstance(info, Exception) and videos.in_languages(info, langs)

            # a video in another language (or one YouTube refused) leaves its concept short: its next candidates
            next_ids: list[str] = []
            for c in order:
                hs = [h["id"] for h in cands.get(c["id"], [])]
                need = per[c["id"]] - sum(1 for v in hs if v in infos and usable(v))
                for v in hs:
                    if need <= 0 or len(ids) + len(next_ids) >= MAX_VIDEOS:
                        break
                    if v not in infos:
                        next_ids += [v] if v not in next_ids else []
                        need -= 1
            if next_ids:
                self._stage(plan_id, "inspect", 0.53, tn(len(next_ids), "Looking into {n} video…",
                                                         "Looking into {n} videos…"))
                infos.update(videos.inspect_many(next_ids, langs=langs, cancel=cancel))
                check()
            chosen = {c["id"]: [h["id"] for h in cands.get(c["id"], []) if h["id"] in infos and usable(h["id"])][:per[c["id"]]]
                      for c in todo_c}
            vids: dict[str, dict] = {}
            excerpts: dict[str, dict[str, list]] = {}
            hear: dict[str, dict[str, Any]] = {}            # chosen videos whose captions can't show what they teach
            for vid, info in infos.items():
                vids[vid] = video_row(info, langs)
                if vids[vid].get("error") or vids[vid].get("wrong_lang"):
                    continue                                 # refused, or spoken in another language: not a candidate
                for c in order:
                    if vid not in chosen[c["id"]]:
                        continue
                    if vids[vid]["caption_problem"]:
                        hear.setdefault(vid, {"video": vid, "problem": vids[vid]["caption_problem"], "concepts": []})
                        hear[vid]["concepts"].append(c["id"])
                    if info.has_captions:                    # (poor captions too: they are all there is if not heard)
                        excerpts.setdefault(c["id"], {})[vid] = excerpt_parts(info, find_terms(c),
                                                                              3 if c.get("in_scope", True) else 2)
            lectures = [(vid, info) for vid, info in infos.items() if not isinstance(info, Exception)
                        and info.has_captions and (info.duration_s or 0) >= CROSS_MIN_S
                        and not vids[vid].get("wrong_lang") and not vids[vid].get("caption_problem")]
            for c in todo_c:                       # long lectures found for one concept often teach the next ones too
                if not c.get("in_scope", True):
                    continue
                scored = []
                for vid, info in lectures:
                    if vid in excerpts.get(c["id"], {}):
                        continue
                    wins = videos.windows(info, find_terms(c), top=2)
                    if wins and wins[0]["score"] >= CROSS_SCORE:
                        scored.append((wins[0]["score"], vid, info, wins))
                for _, vid, info, wins in sorted(scored, key=lambda s: -s[0])[:CROSS]:
                    excerpts.setdefault(c["id"], {})[vid] = [videos.stamped_part(info, w["start"], w["end"],
                                                                                 limit=EXCERPT_CHARS) for w in wins]
            for c in todo_c:                                           # search-only metadata for uninspected candidates
                for h in cands.get(c["id"], []):
                    vids.setdefault(h["id"], {"title": h["title"], "channel": h["channel"], "duration_s": h["duration_s"],
                                              "caption_kind": "", "caption_lang": "", "has_captions": False,
                                              "view_count": h.get("view_count"), "channel_id": h.get("channel_id", ""),
                                              "chapters": [], "uninspected": True})
            data["inspect"] = {"videos": vids, "excerpts": excerpts, "listen": list(hear.values())}
            save()
        vids = data["inspect"]["videos"]
        excerpts = data["inspect"]["excerpts"]
        check()
        by_id = {c["id"]: c for c in todo_c}
        # listen: the chosen videos whose captions can't show what they teach
        if "listen" not in data:
            todo = [x for x in data["inspect"].get("listen") or [] if x.get("video") in vids]
            data["listen"] = self._listen(plan_id, "listen", todo, vids, excerpts, by_id, langs, data, cancel, save)
            save()
        check()
        # verify
        if "verify" not in data:
            todo = [c for c in todo_c if excerpts.get(c["id"])]
            batches = [todo[i:i + VERIFY_BATCH] for i in range(0, len(todo), VERIFY_BATCH)]
            finished: dict[str, dict] = data.setdefault("verify_parts", {})   # kept when the plan stops before the end
            work = [(" ".join(c["id"] for c in b), b, {c["id"]: excerpts[c["id"]] for c in b}) for b in batches]
            self._judge(plan_id, "verify", work, vids, finished, (verify_with, verify_level, verify_shown), cancel,
                        save, add_usage, (0.62, 0.74))
            check()
            verdicts: dict[str, dict] = {}
            for k, _, _ in work:
                for cid, per in finished.get(k, {}).items():
                    verdicts.setdefault(cid, {}).update(per)
            data["verify"] = verdicts
            data.pop("verify_parts", None)
            save()
        check()
        # more: what no checked video teaches yet
        if "more" not in data:
            data["more"] = self._more(plan_id, scope, facts, todo_c, cands, qs_of, vids, excerpts, data["verify"], prefs,
                                      langs, data, cancel, save, add_usage, (verify_with, verify_level, verify_shown))
            data.pop("more_parts", None)
            save()
        more = data["more"]
        vids = {**vids, **(more.get("videos") or {})}
        excerpts = {cid: {**(excerpts.get(cid) or {}), **((more.get("excerpts") or {}).get(cid) or {})}
                    for cid in {*excerpts, *(more.get("excerpts") or {})}}
        verdicts = {cid: {**(data["verify"].get(cid) or {}), **((more.get("verdicts") or {}).get(cid) or {})}
                    for cid in {*data["verify"], *(more.get("verdicts") or {})}}
        check()
        # assemble
        candidates: dict[str, list[dict]] = {}
        for c in todo_c:
            rows = []
            hits = {h["id"]: h for h in [*cands.get(c["id"], []), *((more.get("hits") or {}).get(c["id"]) or [])]}
            for vid in [*hits, *(v for v in excerpts.get(c["id"], {}) if v not in hits)]:   # + lectures checked for it
                v = vids.get(vid) or {}
                if not v or v.get("error") or v.get("wrong_lang"):
                    continue
                h = hits.get(vid) or {}
                if prefs.is_blocked(v.get("channel_id") or h.get("channel_id", ""), v.get("channel") or h.get("channel", "")):
                    continue                                  # blocked since the search
                vd = (verdicts.get(c["id"]) or {}).get(vid)
                if vd and vd["coverage"] == "none":
                    continue
                views, likes = v.get("view_count") or h.get("view_count"), v.get("like_count")
                base = {"video": vid, "title": v.get("title") or h.get("title", ""), "channel": v.get("channel") or h.get("channel", ""),
                        "duration_s": v.get("duration_s") or h.get("duration_s") or 0, "views": views, "likes": likes,
                        "preferred": prefs.is_allowed(v.get("channel_id") or h.get("channel_id", ""), v.get("channel") or h.get("channel", "")),
                        "received": videos.reception(views, likes), "chapters": v.get("chapters") or []}
                if vd:
                    rows.append({**base, "state": "verified", **vd, "minutes": max(1, round((vd["end"] - vd["start"]) / 60))})
                elif not v.get("has_captions"):
                    rows.append({**base, "state": "unverified", "unread": bool(v.get("uninspected"))})
            if any(r["state"] == "verified" for r in rows):
                rows = [r for r in rows if r["state"] == "verified"]       # the others only when nobody could look inside any
            candidates[c["id"]] = rows
        previous = (self._s.lib.plan(plan["parent_id"]) or {}).get("result") if plan.get("parent_id") else None
        items, notes = choose_items(scope, todo_c, candidates,
                                    [it.get("video", "") for it in (previous or {}).get("items") or []])
        self._stage(plan_id, "assemble", 0.88, t("Putting your videos together ({model})…", model=model_shown(model, level)))
        raw, res = self._ask_json(assemble_prompt(scope, facts, concepts, items, notes, candidates), model, cancel, level)
        add_usage("assemble", res)
        result = finalize(raw, concepts, vids, data["concepts"]["practice"], data["concepts"]["gaps"], items=items,
                          verdicts=verdicts, notes=notes, scope=scope,
                          goal=target(scope, [w["no"] for w in facts["weeks"]], shown=True),
                          goal_en=target(scope, [w["no"] for w in facts["weeks"]]), blocked=prefs.is_blocked,
                          likely=data["concepts"].get("likely"), lectures=facts["days_used"], previous=previous,
                          exam_day=exam_day(self._s.lib, self._s.settings, plan["course_id"], scope),
                          cues_of=lambda vid: caption_lines(vid, langs))
        try:                                     # the channels' pictures for the plan's cards (cached for a month)
            pics = videos.channels([it["channel_id"] for it in result["items"] if it.get("channel_id")], cancel=cancel)
        except Exception as exc:  # noqa: BLE001 - a missing picture never fails a plan
            log.info("Channel pictures: %s", exc)
            pics = {}
        for it in result["items"]:
            ch = pics.get(it.get("channel_id") or "")
            it["channel_avatar"] = ch.avatar if ch else ""
        from .videos import BLOCKING_KINDS

        refused = {*(data.get("search_failed") or {}).values(), *(more.get("failed") or {}).values(),
                   *(v.get("error_kind") for v in vids.values())}
        # YouTube stopped answering (a bot check) and some concept has no video: worth an update later
        result["refused"] = bool(refused & set(BLOCKING_KINDS) and no_video(todo_c, verdicts))
        result["materials_missing"] = facts.get("materials_missing", [])
        result["days_missing"] = facts.get("days_missing", [])
        result["days_used"] = len(facts.get("days_used", []))
        result["days_left_out"] = len(facts.get("days_left_out", []))
        result["materials_used"] = len(facts.get("materials_used", []))
        result["materials_left_out"] = len(facts.get("materials_left_out", []))
        result["materials_cut"] = len(facts.get("materials_cut", []))
        try:
            result["file"] = str(self._write_markdown(plan, result, facts, scope, data, save))
        except OSError:
            log.warning("Could not write the plan file", exc_info=True)
        save(result=result, title=result["title"], status="done", stage="done", progress=1.0,
             message=done_line(result))

    def _judge(self, plan_id: str, stage: str, work: list[tuple[str, list[dict], dict[str, dict[str, list]]]],
               vids: dict[str, dict], finished: dict[str, dict], who: tuple[str, str, str], cancel: threading.Event,
               save: Callable[..., None], add_usage: Callable[[str, dict], None], span: tuple[float, float]) -> None:
        """The verification requests of ``work`` - (key, concepts, their caption parts per video) - VERIFY_PARALLEL at
        a time; each one's checked verdicts go into ``finished`` under its key (saved at once: a plan stopped meanwhile
        keeps them). ``who``: the model, its reasoning level and how the progress names them."""
        model, level, shown = who
        lo, hi = span
        left = [w for w in work if w[0] not in finished]

        def judge(w: tuple[str, list[dict], dict[str, dict[str, list]]]) -> tuple[dict, dict]:
            _, batch, parts = w
            asked = {c["id"]: set(parts.get(c["id"], {})) for c in batch}
            raw, res = self._ask_json(verify_prompt(batch, vids, parts), model, cancel, level)
            return clean_verdicts(raw, asked, vids, batch, parts), res

        say = (lambda n, total: t("Comparing the videos with your course ({n}/{total}, {model})…", n=n, total=total,
                                  model=shown)) if stage == "verify" else \
            (lambda n, total: t("Comparing more videos with your course ({n}/{total}, {model})…", n=n, total=total,
                                model=shown))
        if stage == "verify":
            first = tn(len(left), "Comparing the videos with your course ({n} request, {model})…",
                       "Comparing the videos with your course ({n} requests, {model})…", model=shown)
        else:
            first = say(len(work) - len(left), len(work))
        from . import aiwait

        self._stage(plan_id, stage, lo + (hi - lo) * (len(work) - len(left)) / max(1, len(work)), first)
        aiwait.of(cancel).units(len(work) - len(left), len(work), VERIFY_PARALLEL)   # (the time left of the checks)
        with ThreadPoolExecutor(max_workers=VERIFY_PARALLEL, thread_name_prefix="plan-verify") as pool:
            futures = {pool.submit(judge, w): w for w in left}
            try:
                for f in as_completed(futures):
                    per_concept, res = f.result()
                    add_usage(stage, res)
                    finished[futures[f][0]] = per_concept
                    save()
                    n = sum(w[0] in finished for w in work)
                    self._stage(plan_id, stage, lo + (hi - lo) * n / len(work), say(n, len(work)))
                    aiwait.of(cancel).units(n, len(work), VERIFY_PARALLEL)
            except BaseException:
                for f in futures:              # one failed: don't start the ones still waiting
                    f.cancel()
                raise

    def _more(self, plan_id: str, scope: Scope, facts: dict[str, Any], todo_c: list[dict], cands: dict[str, list[dict]],
              qs_of: dict[str, list[str]], base_vids: dict[str, dict], base_excerpts: dict[str, dict[str, list]],
              base_verdicts: dict[str, dict[str, dict]], prefs: Any, langs: tuple[str, ...], data: dict[str, Any],
              cancel: threading.Event, save: Callable[..., None], add_usage: Callable[[str, dict], None],
              who: tuple[str, str, str]) -> dict[str, Any]:
        """More searches, candidates and checks for the concepts no video was found for at all (a missing skill gets a
        note): round after round (at most MORE_ROUNDS), each gets new searches (the AI's; made in code when the AI
        wrote none), its best new candidates - also the ones the first search found but didn't read, and videos read
        for other concepts that talk about it -, listening where their captions can't be used, and a check; until each
        has a video or a round finds nothing new to check. Returns what was found: {"videos", "excerpts", "verdicts",
        "hits", "queries", "rounds", "failed"}. The rounds' finished requests are kept in data["more_parts"] (a plan
        stopped meanwhile goes on from them: the searches and videos come from the cache)."""
        from . import videos

        parts = data.setdefault("more_parts", {})
        by_id = {c["id"]: c for c in todo_c}
        mv: dict[str, dict] = {}                                      # the videos read in these rounds
        mx: dict[str, dict[str, list]] = {}                           # their caption parts, per concept
        mvd: dict[str, dict[str, dict]] = {}                          # their verdicts
        hits_of: dict[str, list[dict]] = {}                           # the new candidates, per concept
        tried = {cid: list(qs) for cid, qs in qs_of.items()}
        rounds: list[dict[str, Any]] = []
        failed: dict[str, str] = {}
        requests = inspected = 0
        lang = "" if scope.video_lang == "both" else scope.video_lang

        def norm(q: str) -> str:
            return " ".join(q.casefold().split())

        def row(vid: str) -> dict[str, Any]:
            return {**(base_vids.get(vid) or {}), **(mv.get(vid) or {})}

        def asked(cid: str) -> set[str]:
            return {*(base_verdicts.get(cid) or {}), *(mvd.get(cid) or {}), *(base_excerpts.get(cid) or {}),
                    *(mx.get(cid) or {})}

        def without_video() -> dict[str, list[str]]:
            now = {cid: {**(base_verdicts.get(cid) or {}), **(mvd.get(cid) or {})} for cid in {*base_verdicts, *mvd}}
            return no_video(todo_c, now)

        for r in range(1, MORE_ROUNDS + 1):
            if cancel.is_set():
                raise Cancelled()
            gaps = without_video()
            if not gaps or (r > 1 and requests >= MORE_REQUESTS):     # (nothing more can be checked: no searches either)
                break
            searching = r == 1 or inspected < MORE_VIDEOS     # no new video can be read: only the ones read, again
            # what matters most first (the plan's limits may not reach the last ones): what the lecturer announced, what
            # the focus needs, the core concepts
            rank = {"core": 0, "supporting": 1, "prerequisite": 2}
            gaps = dict(sorted(gaps.items(), key=lambda g: (not by_id[g[0]].get("likely"), not by_id[g[0]].get("in_scope", True),
                                                            not by_id[g[0]].get("focus"),
                                                            rank.get(by_id[g[0]].get("importance"), 1))))
            lo, hi = 0.74 + 0.04 * (r - 1), 0.74 + 0.04 * r
            self._stage(plan_id, "more", lo, tn(len(gaps), "Searching again for {n} topic without a video…",
                                                "Searching again for {n} topics without a video…"))
            if "queries" not in parts:                                # the AI's searches, once for all the rounds
                try:
                    raw, res = self._ask_json(more_queries_prompt(scope, facts, todo_c, gaps, tried), who[0], cancel,
                                              who[1])
                    add_usage("more", res)
                    parts["queries"] = clean_more_queries(raw, gaps, tried)
                except Cancelled:
                    raise
                except Exception as exc:  # noqa: BLE001 - the searches are made in code then
                    if cancel.is_set():
                        raise Cancelled() from exc
                    log.warning("The AI wrote no more searches (%s): made in code", exc)
                    parts["queries"] = {}
                save()
            new_q: dict[str, list[str]] = {}
            for cid, missing in gaps.items():
                ai = list(parts["queries"].get(cid) or [])
                if scope.video_lang == "both" and len(ai) > 1:
                    ai = [ai[0], ai[-1], *ai[1:-1]]                    # (its Turkish one, the last, comes early)
                done = {norm(q) for q in tried.get(cid, [])}
                fresh = [q for q in dict.fromkeys([*ai, *fallback_queries(by_id[cid], missing)]) if norm(q) not in done]
                new_q[cid] = fresh[:2] if searching else []
                tried.setdefault(cid, []).extend(new_q[cid])
            queries = sorted({q for qs in new_q.values() for q in qs})

            def on_search(n: int, total: int, label: str) -> None:
                self._stage(plan_id, "more", lo + (hi - lo) * 0.25 * n / max(1, total),
                            t("Searching YouTube for what isn't covered yet: “{query}” ({n}/{total})", query=label,
                              n=n, total=total))

            found = videos.search_many(queries, limit=8, cancel=cancel, progress=on_search) if queries else {}
            failed.update({q: res.kind for q, res in found.items() if isinstance(res, videos.VideoError)})
            mine = [(ch["id"], new_q[cid][0]) for cid in gaps if new_q.get(cid) and by_id[cid].get("in_scope", True)
                    for ch in prefs.allow[:PREFERRED_SEARCHED]]
            own = videos.channel_search_many(mine, cancel=cancel) if mine else {}
            if cancel.is_set():
                raise Cancelled()
            pairs: dict[str, list[str]] = {}
            for cid, missing in gaps.items():
                c = by_id[cid]
                pool: list[Any] = []
                for q in new_q.get(cid, []):
                    got = found.get(q)
                    pool += [] if got is None or isinstance(got, Exception) else list(got)
                for key, got in own.items():
                    if new_q.get(cid) and key[1] == new_q[cid][0] and not isinstance(got, Exception):
                        pool += list(got)
                pool += [_hit(h) for h in cands.get(cid, []) if (base_vids.get(h["id"]) or {}).get("uninspected")]
                skip, uniq = asked(cid), {}
                for h in pool:
                    bad = row(h.id).get("error") or row(h.id).get("wrong_lang")
                    if h.id not in skip and not bad and h.id not in uniq:
                        uniq[h.id] = h
                pick = videos.rank(list(uniq.values()), find_terms(c, missing), allow=prefs.is_allowed,
                                   block=prefs.is_blocked, lang=lang)
                pick = picks.first_uploads(pick, _upload)[:MORE_PER_CONCEPT]
                known = {h["id"] for h in hits_of.get(cid, [])}
                hits_of.setdefault(cid, []).extend(_hit_json(h) for h in pick if h.id not in known)
                pairs[cid] = [h.id for h in pick]
            ids = [vid for vid in dict.fromkeys(v for vs in pairs.values() for v in vs)
                   if vid not in mv and (vid not in base_vids or base_vids[vid].get("uninspected"))]
            ids = ids[:max(0, MORE_VIDEOS - inspected)]

            def on_inspect(n: int, total: int, label: str) -> None:
                self._stage(plan_id, "more", lo + (hi - lo) * (0.25 + 0.2 * n / max(1, total)),
                            t("Looking into: {title} ({n}/{total})", title=shown_cap(label[:60]), n=n, total=total))

            infos = videos.inspect_many(ids, langs=langs, cancel=cancel, progress=on_inspect) if ids else {}
            inspected += len(ids)
            for vid, info in infos.items():
                mv[vid] = video_row(info, langs)
            if cancel.is_set():
                raise Cancelled()
            # videos read before (for another concept) that talk about what is missing, and the new ones
            readable = [vid for vid in dict.fromkeys([*base_vids, *mv]) if row(vid).get("has_captions")
                        and not row(vid).get("wrong_lang") and not row(vid).get("error")
                        and not row(vid).get("caption_problem")]
            known_infos = videos.inspect_many([v for v in readable if v not in infos], langs=langs, cancel=cancel)
            known_infos.update(infos)
            for cid, missing in gaps.items():
                pairs[cid] = [v for v in pairs[cid] if v in known_infos or v in mv]
                scored = []
                for vid in readable:
                    info = known_infos.get(vid)
                    if vid in asked(cid) or vid in pairs[cid] or info is None or isinstance(info, Exception):
                        continue
                    wins = videos.windows(info, find_terms(by_id[cid], missing), top=1)
                    if wins and wins[0]["score"] >= CROSS_SCORE:
                        scored.append((wins[0]["score"], vid))
                pairs[cid] += [vid for _, vid in sorted(scored, key=lambda x: -x[0])[:MORE_CROSS]]
            hear: dict[str, dict[str, Any]] = {}
            for cid, missing in gaps.items():
                for vid in pairs[cid]:
                    rw = row(vid)
                    if rw.get("error") or rw.get("wrong_lang"):
                        continue
                    info = known_infos.get(vid)
                    if rw.get("caption_problem") and vid in mv:
                        hear.setdefault(vid, {"video": vid, "problem": rw["caption_problem"], "concepts": []})
                        hear[vid]["concepts"].append(cid)
                    if info is not None and not isinstance(info, Exception) and info.has_captions:
                        mx.setdefault(cid, {})[vid] = excerpt_parts(info, find_terms(by_id[cid], missing), 3)
            listened = self._listen(plan_id, "more", list(hear.values()), mv, mx, by_id, langs, data, cancel, save,
                                    missing=gaps, span=(lo + (hi - lo) * 0.45, lo + (hi - lo) * 0.65))
            work: list[tuple[str, list[dict], dict[str, dict[str, list]]]] = []
            batch: list[dict] = []
            part: dict[str, dict[str, list]] = {}
            for cid in gaps:
                new = {vid: x for vid, x in (mx.get(cid) or {}).items() if vid not in (mvd.get(cid) or {})}
                if not new:
                    continue
                if batch and sum(len(x) for x in part.values()) + len(new) > MORE_PAIRS:
                    work.append((f"r{r} " + " ".join(f"{k}:{','.join(sorted(v))}" for k, v in part.items()), batch, part))
                    batch, part = [], {}
                batch.append(by_id[cid])
                part[cid] = new
            if batch:
                work.append((f"r{r} " + " ".join(f"{k}:{','.join(sorted(v))}" for k, v in part.items()), batch, part))
            work = work[:max(0, MORE_REQUESTS - requests)]
            rounds.append({"round": r, "gaps": {cid: len(m) for cid, m in gaps.items()}, "queries": new_q,
                           "inspected": len(ids), "heard": len(listened["heard"]),
                           "pairs": sum(len(x) for _, _, ps in work for x in ps.values()), "requests": len(work)})
            if not work:
                break                                                  # nothing new to check: the search is exhausted
            finished = parts.setdefault("verdicts", {})
            self._judge(plan_id, "more", work, {**base_vids, **mv}, finished, who, cancel, save, add_usage,
                        (lo + (hi - lo) * 0.65, hi))
            requests += len(work)
            for k, _, _ in work:
                for cid, per in finished.get(k, {}).items():
                    mvd.setdefault(cid, {}).update(per)
            save()
        return {"videos": mv, "excerpts": mx, "verdicts": mvd, "hits": hits_of, "rounds": rounds, "failed": failed,
                "queries": {cid: qs[len(qs_of.get(cid, [])):] for cid, qs in tried.items() if qs[len(qs_of.get(cid, [])):]}}

    def _listen(self, plan_id: str, stage: str, todo: list[dict[str, Any]], vids: dict[str, dict],
                excerpts: dict[str, dict[str, list]], by_id: dict[str, dict], langs: tuple[str, ...],
                data: dict[str, Any], cancel: threading.Event, save: Callable[..., None],
                missing: Optional[dict[str, list[str]]] = None, span: tuple[float, float] = (0.55, 0.62)) -> dict:
        """Listens to the videos of ``todo`` ([{"video", "problem", "concepts"}], most important first) as far as the
        plan's limits allow (listen.py), and reads what was heard like captions: the videos' rows in ``vids`` and their
        parts in ``excerpts`` (for each concept that chose them) are made from it. ``missing``: per concept, only the
        skills to look for (a round of more searches). Returns {"heard": [ids], "skipped": {id: why}}."""
        from . import listen as hearing, videos

        out: dict[str, Any] = {"heard": [], "skipped": {}}
        if not todo:
            return out
        used = data.setdefault("listened", {})
        lo, hi = span
        steps = {"download": N_("downloading its sound"), "model": N_("loading the speech model"),
                 "transcribe": N_("transcribing it")}
        shown = [0.0, ""]                      # when the progress was last saved, and of what (a download's every chunk
                                               # calls it: twice a second is plenty)

        def progress(i: int, n: int, step: str, frac: float) -> None:
            now, what = time.monotonic(), f"{i} {step}"
            if what == shown[1] and now - shown[0] < 0.5:
                return
            shown[0], shown[1] = now, what
            head = tn(n, "Listening to {n} video: {i} of {n}",
                      "Listening to {n} videos: {i} of {n}", i=i)
            self._stage(plan_id, stage, lo + (hi - lo) * (i - 1 + max(0.0, min(1.0, frac))) / max(1, n),
                        f"{head} · {t(steps.get(step, steps['transcribe']))}")

        rows = {x["video"]: x for x in todo}
        heard = hearing.listen(getattr(self._s, "jobs", None), self._s.settings,
                               [(vid, SimpleNamespace(duration_s=(vids.get(vid) or {}).get("duration_s") or 0,
                                                     language=(vids.get(vid) or {}).get("language") or ""),
                                 x.get("problem", "")) for vid, x in rows.items()],
                               used, langs, cancel, progress, who=plan_id)
        save()
        for vid, res in heard.items():
            x = rows[vid]
            if not res.get("heard"):
                vids[vid]["listen"] = {"skipped": res.get("skipped") or "failed"}
                out["skipped"][vid] = vids[vid]["listen"]["skipped"]
                continue
            try:
                info = videos.inspect(vid, langs=langs, cancel=cancel)        # (from the cache: with what was heard)
            except videos.VideoError as exc:
                log.info("Couldn't read %s again after listening: %s", vid, exc)
                vids[vid]["listen"] = {"skipped": "failed"}
                out["skipped"][vid] = "failed"
                continue
            vids[vid] = {**vids[vid], **video_row(info, langs), "listen": {"heard": True}}
            for cid in x.get("concepts") or []:
                c = by_id.get(cid)
                if c is not None and info.has_captions:
                    excerpts.setdefault(cid, {})[vid] = excerpt_parts(
                        info, find_terms(c, (missing or {}).get(cid)), 3 if c.get("in_scope", True) else 2)
            out["heard"].append(vid)
        return out

    def _reusable(self, parent_id: str, scope: Scope, facts: dict[str, Any]) -> dict[str, Any]:
        """The finished stages of the plan being updated, when only the viewing time, extra practice or the deadline
        changed and the course material is the same: the concepts and the checked videos would be the same, so only
        the plan itself is built again."""
        parent = self._s.lib.plan(parent_id) or {}
        old = parent.get("data") or {}

        def rest(s: Scope) -> dict[str, Any]:
            return {**s.to_json(), "minutes": 0, "deadline": "", "extra_practice": False}

        same = old.get("gather") == json.loads(json.dumps(facts))          # as it was saved
        if not same or rest(Scope.from_json(parent.get("scope") or {})) != rest(scope):
            return {}
        out: dict[str, Any] = {}
        for st in STAGE_NAMES[1:-1]:                    # concepts … more (a plan from before listening: up to inspect)
            if st not in old:
                partial = {"verify": "verify_parts", "more": "more_parts"}.get(st, "")
                if partial in old:
                    out[partial] = old[partial]
                break
            out[st] = old[st]
            extra = {"search": "search_failed", "listen": "listened"}.get(st, "")
            if extra in old:
                out[extra] = old[extra]
        return out

    def _write_prep(self, plan: dict[str, Any], scope: Scope, facts: dict[str, Any], model: str,
                    cancel: threading.Event, add_usage: Callable[[str, dict], None], save: Callable[..., None],
                    data: Optional[dict[str, Any]] = None) -> None:
        """An exam review sheet: one request that writes a Markdown sheet from the gathered material."""
        from .ai import one_shot

        pid = plan["id"]
        self._stage(pid, "write", 0.15, t("Writing your study guide ({model})…", model=model_shown(model, levels(scope, self._s.settings)[0])))
        progress = [0.15, 0.0]

        def on_text(so_far: str) -> None:       # the sheet is long: show that it is being written
            now = time.monotonic()
            if now - progress[1] > 1.5:
                progress[1] = now
                progress[0] = min(0.95, 0.15 + len(so_far) / 30_000)
                self._stage(pid, "write", progress[0],
                            t("Writing your study guide… ({k}k characters)", k=len(so_far) // 1000))

        prompt = prep_prompt(scope, facts)
        run = self._ask_text or one_shot
        res = run(SYSTEM_PREP, [{"type": "text", "text": prompt}], model, levels(scope, self._s.settings)[0], cancel,
                  on_text)
        add_usage("write", res)
        md = (res.get("text") or "").strip()
        if len(md) < 200:
            raise RuntimeError(t("The AI returned an empty study guide. Try again."))
        title = prep_title(scope, facts, shown=True)
        english = prep_title(scope, facts)                     # the file's name and heading stay English
        result = {"kind": "prep", "title": title, "markdown": md,
                  "materials_missing": facts.get("materials_missing", []),
                  "materials_used": len(facts.get("materials_used", [])), "days_used": len(facts.get("days_used", [])),
                  "days_missing": facts.get("days_missing", []), "days_left_out": len(facts.get("days_left_out", [])),
                  "materials_left_out": len(facts.get("materials_left_out", [])),
                  "materials_cut": len(facts.get("materials_cut", []))}
        line = missing_line(result)
        try:
            result["file"] = str(self._write_file(plan, english, f"# {english}\n\n*{facts['course']['code']} · made with "
                                                  f"IEUStudia on {dt.date.today().day} {dt.date.today():%b %Y}*\n\n"
                                                  + (f"> {line}\n\n" if line else "") + f"{md}\n", GUIDES_DIR,
                                                  data, save))
        except OSError:
            log.warning("Could not write the study guide's file", exc_info=True)
        save(result=result, title=title, status="done", stage="done", progress=1.0, message=t("Study guide ready"))

    def _write_file(self, plan: dict[str, Any], title: str, text: str, sub: str,
                    data: Optional[dict[str, Any]] = None, save: Callable[[], None] = lambda: None) -> Path:
        """<course>/<sub>/<date> - <title>.md: a name of its own (studypack.file_stem: " (2)" when another plan's file
        has it), kept in ``data`` and saved before the file is written, so writing again keeps it."""
        from .outputs.mathmd import dollar_math
        from .outputs.writer import course_dir
        from .studypack import file_stem

        course = self._s.lib.get_course(plan["course_id"])
        folder = course_dir(self._s.output_root, course, self._s.lib.courses(True)) / sub
        folder.mkdir(parents=True, exist_ok=True)
        data = {} if data is None else data
        if not data.get("stem"):
            file_stem(plan, title, folder, (".md",), data)          # a long title keeps its .md
            save()
        path = folder / (data["stem"] + ".md")
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(dollar_math(text).encode("utf-8"))
        tmp.replace(path)
        return path

    def _write_markdown(self, plan: dict[str, Any], result: dict[str, Any], facts: dict[str, Any], scope: Scope,
                        data: Optional[dict[str, Any]] = None, save: Callable[[], None] = lambda: None) -> Path:
        return self._write_file(plan, result["title"], plan_markdown(result, facts["course"], scope), "Study plans",
                                data, save)


def estimate(lib: Any, settings: Any, course_id: str, scope: dict[str, Any]) -> dict[str, Any]:
    """Rough cost before running: tokens per stage and what the plan will be based on."""
    from .ai import PROMPT_OVERHEAD, chars_per_token

    s, per = Scope.from_json(scope), chars_per_token()
    if s.kind in ("pack", "sheet"):
        from . import cheatsheet, studypack

        return (cheatsheet if s.kind == "sheet" else studypack).estimate(lib, settings, course_id, s)
    facts = gather(lib, settings, course_id, s)
    pack = int(facts["chars"] / per) + PROMPT_OVERHEAD + 900
    if s.kind == "prep":
        return {"main_model": main_model(s, settings), "verify_model": "", "main_input": pack,
                "effort": levels(s, settings)[0], "verify_effort": "", "verify_requests": 0,
                "main_output": 2500 + 2 * prep_words(len(facts["weeks"])), "verify_input": 0, "verify_output": 0, "concepts": 0, "weeks": facts["weeks"],
                "materials_used": facts["materials_used"], "materials_missing": facts["materials_missing"],
                "days_used": facts["days_used"], "days_left_out": facts["days_left_out"],
                "language": facts["language"], "taught_in": facts["taught_in"],       # (the dialog's line)
                "minutes": t("about 1–3 minutes")}
    n = max(6, min(MAX_CONCEPTS, 4 + 3 * len(facts["weeks"])))
    m = n if not focused(s) or s.extras else max(4, round(n * 0.6))          # the concepts that get videos
    batches = -(-m // VERIFY_BATCH)
    excerpts_in = int((INSPECT + 1) * 2.5 * EXCERPT_CHARS / per)   # per concept: ~4 videos, 2–3 parts each
    verify_in = batches * (PROMPT_OVERHEAD + 900 + VERIFY_BATCH * excerpts_in)
    # the more searches: about one concept in six has no video after the first check; for them the searches' request,
    # then their new candidates checked MORE_PAIRS at a time
    pairs = -(-m // 6) * (MORE_PER_CONCEPT + 1)
    more = min(MORE_REQUESTS, -(-pairs // MORE_PAIRS))
    more_in = PROMPT_OVERHEAD + 50 * m + more * (PROMPT_OVERHEAD + 900 + int(MORE_PAIRS * 2.5 * EXCERPT_CHARS / per))
    assemble_in = PROMPT_OVERHEAD + 900 + m * 150
    effort, verify_effort = levels(s, settings)
    return {"main_model": main_model(s, settings), "verify_model": getattr(settings, "verify_model", "") or VERIFY_MODEL,
            "effort": effort, "verify_effort": verify_effort, "verify_requests": batches + 1 + more,
            "main_input": pack + assemble_in, "main_output": n * 280 + 1500 + 2500 + m * 60, "verify_input": verify_in + more_in,
            "verify_output": (batches * VERIFY_BATCH * 4 + pairs) * 220 + 60 * m, "concepts": n,
            "weeks": facts["weeks"], "materials_used": facts["materials_used"],
            "materials_missing": facts["materials_missing"], "days_used": facts["days_used"],
            "days_left_out": facts["days_left_out"], "language": facts["language"], "taught_in": facts["taught_in"],
            # measured on three weeks of 20 concepts each (ChatGPT, medium): 12–19 minutes, of which listening and the
            # more searches 4–9
            "minutes": t("about 10–20 minutes")}
