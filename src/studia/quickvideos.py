"""Quick videos: YouTube videos for a week (or a few weeks) in about 20 seconds, with no AI.

The topics, best source first:

1. the course's cheatsheets (made with AI earlier): each topic's title is searched, and its items, without their
   LaTeX, are what its videos' captions are searched for;
2. the topics the chat wrote into its video button (``chat`` below: the chat names them in the same answer);
3. the English syllabus' subject for the week, split into its topics ("Independence, Reliability & Bayes" is three),
   with a word of the course's name ("probability") and without what isn't a topic to learn ("Midterm", "review",
   "Team meeting with supervisor"). A week left with none gets no button.

At most MAX_TOPICS a click (the others are offered to search one at a time). Per topic one YouTube search (and a
Turkish one when the student wants Turkish videos), then the best hits are inspected, about 8 videos in all
(videos.inspect: metadata and captions). A video in another language, or whose captions can't show what it teaches, is
left out (nothing is listened to here), and the rest are ranked again on what inspection told: the channel, views and
likes, how much the captions talk about the topic (videos.windows), and since no AI checks them, a penalty under
LOW_VIEWS views. Each topic gets CARDS cards that open the video where the part that talks about the topic can be
followed (a video of SHORT_S or less at its start; else planpicks.opening: the chapter's start, or a sentence's start
a little before), with the line that matched; a video longer than LONG_S only when such a part
is found. A result is kept for 7 days
per course, weeks, topics and language (``cache/videos/quick``).

YouTube is asked about 9-11 times a click (searches and inspections are cached by videos.py for 7 and 30 days).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import threading
import time
from typing import Any, Callable, Iterable, Optional
from urllib.parse import quote_plus

from . import videos, ytprefs
from .i18n import t
from .planpicks import opening

log = logging.getLogger("studia")

VERSION = 2                    # of the cached results (a new one makes the old ones stale; 2: where cards start)
MAX_TOPICS = 3                 # searched a click (from the weeks)
MAX_CHAT_TOPICS = 4            # the chat's own (2-4)
SYLLABUS_TOPICS = 3            # from one week's syllabus subject
CARDS = 2                      # per topic
FIRST_LOOK = 2                 # inspected per topic at first (3 with a single topic)
TOPIC_LOOK = 4                 # per topic in all
MAX_INSPECT = 8                # in all
SEARCH_HITS = 8
LOW_VIEWS, LOW_VIEWS_PENALTY = 500, 2.0      # no AI checks these: a near-unwatched video goes down
LONG_S = 45 * 60               # longer: a card only with a part found to start at
SHORT_S = 10 * 60              # up to this long: opens at its start (the line found still has its own link)
CAPTION_WEIGHT, CAPTION_CAP = 0.25, 12.0     # what the captions say about the topic (windows' score) lifts a video
NO_MENTION_PENALTY = 1.0       # captions that never name the topic
TTL_S = 7 * 86400
LASTING = frozenset({"private", "members", "age", "geo", "upcoming", "payment", "unavailable"})   # a video's own refusal
MAX_TERMS = 24
TR_SUFFIX = "konu anlatımı"    # a Turkish search for a topic known only in English ("topic explained")

Progress = Callable[[str, int, int], None]      # (stage "search" | "inspect", done, total)


# ------------------------------------------------------------------ text
_MATH = re.compile(r"\\\((.*?)\\\)|\\\[(.*?)\\\]|\$\$(.*?)\$\$|\$(.*?)\$", re.S)
_FORMULA = re.compile(r"[=<>≤≥≈∑Σ∫√±×÷→↔∞∂∆Δ/^_|]|\d")
_STOPWORDS = frozenset("a an the of and or to in on for with via by from as at its their into using use vs versus "
                       "how what why when is are be "
                       "ve veya ile için bir bu da de ki ya ne nasıl gibi göre".split())    # (Turkish ones too)
# a syllabus fragment made only of these is not a topic to learn (an exam, a review week, a meeting…)
NOT_TOPICS = frozenset("""introduction intro midterm midterms mid-term final finals exam exams examination quiz quizzes
review reviews revision recap summary overview semester term week weeks meeting meetings team supervisor supervisors
presentation presentations project projects analysis elaboration holiday break close course general information
discussion session sessions plan plans preparation examples applications basics basic part continued
ara sınav sınavı sınavlar vize bütünleme kısa tekrar genel gözden geçirilmesi dönem dönemin tatil bayram
bayramı hafta haftası sunum sunumları proje projesi ders derse dersin giriş tanıtım tanıtımı
""".split())                   # (the Turkish ones for a syllabus in Turkish only: "Ara Sınav", "Dönemin gözden geçirilmesi")


def _fold(word: str) -> str:
    """A word to compare with NOT_TOPICS: "SINAVI", "Sınavı" and "sınavı" alike (casefold alone makes "I" an "i")."""
    return word.replace("İ", "i").casefold().replace("ı", "i")


_NOT_TOPICS = frozenset(_fold(w) for w in NOT_TOPICS)
_NOISE = re.compile(r"\([^)]*\)|\[[^\]]*\]|\b(?:team\s+)?meetings?\s+with\s+(?:the\s+|your\s+)?supervisors?\b", re.I)
_LEAD = re.compile(r"^(?:(?:and|or|the|a|an|ve|ile)\s+|introduction\s+(?:to|of)\s+|intro\s+to\s+)+", re.I)


def strip_tex(text: str) -> str:
    """Text without its LaTeX: maths dropped, commands and braces gone ("Inductor law: \\(v=L\\,di/dt\\)" ->
    "Inductor law:")."""
    s = _MATH.sub(" ", str(text or ""))
    s = re.sub(r"\\[A-Za-z]+\*?", " ", s)
    s = re.sub(r"[{}\\]", " ", s)
    return " ".join(s.split())


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_][\w'’.-]*", text or "")


def content_words(text: str) -> list[str]:
    """The words of a name that say what it is about (not "of", "the", "and")."""
    out = []
    for w in _words(text):
        w = w.strip(".-'’")
        if len(w) >= 2 and w.casefold() not in _STOPWORDS and w.casefold() not in {x.casefold() for x in out}:
            out.append(w)
    return out


def item_terms(item: str) -> list[str]:
    """What a cheatsheet item is called, to find it in captions: "Kirchhoff’s current law: \\(\\sum i=0\\)" ->
    ["Kirchhoff’s current law"]; "Current i = dq/dt (A = C/s); capital I steady" -> ["Current", "capital I steady"].
    A piece that is only a formula gives nothing."""
    s = re.sub(r"\([^)]*\)", " ", strip_tex(item))
    s = s.split(":", 1)[0]
    out = []
    for piece in re.split(r"[;,]|\s+vs\.?\s+", s):
        words = []
        for w in piece.split():
            if _FORMULA.search(w):
                break                              # the name ends where its formula starts
            words.append(w)
        words = [w for w in words if len(w.strip(".-'’")) > 1 or w.isupper()]
        name = " ".join(words).strip(" .-–'’")
        if name and 1 <= len(name.split()) <= 6 and re.search(r"[^\W\d_]{3}", name) and content_words(name):
            out.append(name)
    return out


def _clean_fragment(text: str) -> str:
    s = " ".join(str(text or "").split()).strip(" .:;,-–—")
    for _ in range(3):
        s = _LEAD.sub("", s).strip(" .:;,-–—")
    words = [_fold(w).strip(".-'’") for w in content_words(s)]
    if not words or all(w in _NOT_TOPICS for w in words) or not re.search(r"[^\W\d_]{2}", s):
        return ""
    return " ".join(s.split()[:10])


def split_subject(subject: str, conj: str = "and") -> list[str]:
    """A syllabus week's subject as the topics it names: split at , ; & and "and" ("ve" in Turkish), a header before a
    colon left out ("Combinational logic circuits: Logic gates, Truth tables" -> the two after it), what isn't a topic
    dropped ("Midterm", "review", "(Team Meeting with supervisor)"), a leading "the" / "Introduction to" taken off.
    Two single words joined by "and" stay one topic ("Eigenvalues and eigenvectors")."""
    text = _NOISE.sub(" ", str(subject or ""))
    if ":" in text and text.split(":", 1)[1].strip():
        text = text.split(":", 1)[1]
    out: list[str] = []
    for part in re.split(r"[,;&]", text):
        part = part.strip()
        pieces = re.split(rf"\s+(?:{re.escape(conj)}|and)\s+", part, flags=re.I)
        if len(pieces) == 2 and all(len(p.split()) == 1 for p in pieces):
            pieces = [part]
        for p in pieces:
            p = _clean_fragment(p)
            if p and p.casefold() not in {x.casefold() for x in out}:
                out.append(p)
    return out


def context_of(name: str) -> str:
    """A course name's subject, added to a syllabus topic's search: "Probability for Engineers" -> "probability",
    "Introduction to Electrical Circuits and Electronics for Computer Engineers" -> "electrical circuits",
    "Mühendisler İçin Doğrusal Cebir" -> "doğrusal cebir". "" when the name says nothing usable (abbreviated)."""
    n = re.sub(r"\([^)]*\)", " ", str(name or ""))
    n = re.split(r"\s+(?:için|İçin|icin)\s+", n)[-1]                    # "Mühendisler için Olasılık"
    n = re.split(r"(?i)\s+for\s+", n)[0]                                  # "Probability for Engineers"
    n = re.sub(r"(?i)^(?:an?\s+)?(?:introduction|intro)\s+to\s+|^(?:fundamentals|principles|basics|elements)\s+of\s+", "", n.strip())
    n = re.sub(r"\b(?:I{1,3}|IV|VI{0,3}|\d+)\b", " ", n)
    n = re.split(r"\s*(?:,|&|\band\b|\bve\b|:)\s*", n.strip())[0]
    words = n.split()[:3]
    if not words or any(w.endswith(".") for w in words):
        return ""
    return " ".join(words).replace("İ", "i").lower()


def with_context(fragment: str, context: str) -> str:
    """The search for a syllabus topic: the topic and its course's subject, unless the topic already names it."""
    if not context:
        return fragment
    have = {w.casefold() for w in _words(fragment)}
    if any(w.casefold() in have for w in _words(context)):
        return fragment
    return f"{fragment} {context}"


def _norm(text: str) -> str:
    return " ".join(sorted({w.casefold() for w in content_words(text)}))


def _similar(a: str, b: str) -> bool:
    x, y = set(_norm(a).split()), set(_norm(b).split())
    return bool(x and y) and len(x & y) / len(x | y) >= 0.6


# ------------------------------------------------------------------ topics
def _topic(title: str, query: str, source: str, weeks: list[int], *, query_tr: str = "", terms: Iterable[str] = (),
           items: int = 0) -> dict[str, Any]:
    found: list[str] = []
    for x in [title, *content_words(title), *terms]:
        x = " ".join(str(x).split())
        if x and x.casefold() not in {f.casefold() for f in found} and len(found) < MAX_TERMS:
            found.append(x)
    return {"title": title, "query": query, "query_tr": query_tr, "terms": found, "source": source,
            "weeks": sorted(set(weeks)), "items": items}


def sheet_topics(lib: Any, course_id: str) -> list[dict[str, Any]]:
    """The topics of the course's finished cheatsheets, newest sheet first, each with the weeks its sources are from
    (its files' and lectures' weeks; the sheet's weeks when it names none)."""
    out: list[dict[str, Any]] = []
    for p in lib.plans(course_id):
        sc = p.get("scope") or {}
        if sc.get("kind") != "sheet" or p.get("status") != "done":
            continue
        data = (lib.plan(p["id"]) or {}).get("data") or {}
        sheet, g = data.get("topics") or {}, data.get("gather") or {}
        refs = {str(x.get("ref")): x.get("week") for x in [*(g.get("files") or []), *(g.get("lectures") or [])]
                if isinstance(x, dict)}
        span = [int(n) for n in sc.get("weeks") or [w.get("no") for w in g.get("weeks") or []] if str(n).isdigit()]
        turkish = str(sheet.get("language") or "").casefold().startswith(("turk", "türk"))
        for tp in sheet.get("topics") or []:
            if not isinstance(tp, dict) or not str(tp.get("title") or "").strip():
                continue
            title = " ".join(str(tp["title"]).split())
            srcs = tp.get("sources") or {}
            weeks = {refs.get(str(s.get("ref"))) for s in [*(srcs.get("files") or []), *(srcs.get("lectures") or [])]
                     if isinstance(s, dict)}
            weeks = sorted(int(w) for w in weeks if isinstance(w, int)) or span
            items = [str(x) for x in tp.get("items") or [] if x]
            terms = [term for it in items for term in item_terms(it)]
            tr = turkish or videos.looks_turkish(title)
            out.append(_topic(title, "" if tr else title, "sheet", weeks, query_tr=title if tr else "", terms=terms,
                              items=len(items)))
    return out


def syllabus_topics(week: dict[str, Any], context_en: str, context_tr: str) -> list[dict[str, Any]]:
    """A week's topics from its syllabus subject (English; the Turkish one alone when there is no English line: an
    English line left with no topic, "Midterm Exam" or "Semester review", leaves the week with none)."""
    en, tr = str(week.get("topic_en") or ""), str(week.get("topic_tr") or "")
    no = int(week.get("no") or 0)
    if ":" not in en and ":" in tr and not videos.looks_turkish(tr) and _similar(en, tr):
        en = tr          # the Turkish field holds the same English line with its header's colon (split at it)
    frs_tr = split_subject(tr, "ve") if tr and tr != en and videos.looks_turkish(tr) else []
    frs_en = split_subject(en)
    out = []
    if not frs_en:
        if content_words(en):
            return []    # the English line was left out on purpose: its Turkish one ("Ara Sınav") is the same
        for f in frs_tr[:SYLLABUS_TOPICS]:
            out.append(_topic(f, "", "syllabus", [no], query_tr=with_context(f, context_tr)))
        return out
    paired = len(frs_tr) == len(frs_en)        # "Bağımsızlık, güvenilirlik ve Bayes teoremi" names the same three
    for i, f in enumerate(frs_en[:SYLLABUS_TOPICS]):
        f_tr = frs_tr[i] if paired else ""
        out.append(_topic(f, with_context(f, context_en), "syllabus", [no],
                          query_tr=with_context(f_tr, context_tr) if f_tr else "",
                          terms=[f_tr, *content_words(f_tr)] if f_tr else ()))
    return out


def chat_topics(names: Any, weeks: Iterable[int]) -> list[dict[str, Any]]:
    """The topics the chat put in its video button (2-4 short names, written to be searched on YouTube): searched as
    written whatever the language setting ("Schrödinger equation" looks Turkish to looks_turkish, and a Turkish name
    is the Turkish search too)."""
    out: list[dict[str, Any]] = []
    for x in names if isinstance(names, list) else []:
        name = " ".join(strip_tex(str(x or "")).split())[:80].strip(" .")
        if name and content_words(name) and not any(_similar(name, o["title"]) for o in out):
            tr = videos.looks_turkish(name)
            out.append(_topic(name, name, "chat", list(weeks), query_tr=name if tr else ""))
    return out[:MAX_CHAT_TOPICS]


def usable(topic: dict[str, Any], lang: str) -> bool:
    """Whether a topic can be searched in the student's language: an English search for English videos (a topic known
    only in Turkish can't be), any for Turkish ones ("<topic> konu anlatımı" when it has no Turkish name)."""
    return bool(topic["query"]) if lang == "en" else bool(topic["query"] or topic["query_tr"])


def _detail(lib: Any, settings: Any, course_id: str) -> dict[str, Any]:
    from .views import course_detail

    d = course_detail(lib, settings, course_id)
    if d is None:
        raise KeyError(t("This course is no longer in your list."))
    return d


def candidates(lib: Any, settings: Any, course_id: str, lang: str = "en",
               detail: Optional[dict[str, Any]] = None) -> dict[int, list[dict[str, Any]]]:
    """Every week's topics, best source first: its cheatsheet topics (the ones about that week alone first, then the
    fullest), else its syllabus topics. {week: [topic]}; a week with none is left out."""
    d = detail or _detail(lib, settings, course_id)
    course = lib.get_course(course_id)
    ctx_en = context_of((d.get("syllabus") or {}).get("name") or "")
    ctx_tr = context_of(getattr(course, "name", "") or "")
    sheets = [tp for tp in sheet_topics(lib, course_id) if usable(tp, lang)]
    out: dict[int, list[dict[str, Any]]] = {}
    for w in d.get("weeks") or []:
        no = int(w.get("no") or 0)
        mine = [(i, tp) for i, tp in enumerate(sheets) if no in tp["weeks"]]
        mine.sort(key=lambda x: (len(x[1]["weeks"]) > 1, -x[1]["items"], x[0]))
        picked: list[dict[str, Any]] = []
        for _, tp in mine:
            if not any(_similar(tp["title"], o["title"]) for o in picked):
                picked.append(tp)
        if not picked:
            picked = [tp for tp in syllabus_topics(w, ctx_en, ctx_tr) if usable(tp, lang)]
        if picked:
            out[no] = picked
    return out


def choose(by_week: dict[int, list[dict[str, Any]]], weeks: Iterable[int], most: int = MAX_TOPICS,
           only: Optional[list[str]] = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The topics to search for these weeks (taken in turn from each week, so a few weeks all get some) and the ones
    left for later; ``only``: just the topics of these titles (one picked from those left: the others are still left,
    and the first ones come back with the weeks' own click)."""
    lists = [by_week.get(int(n), []) for n in sorted({int(n) for n in weeks})]
    ordered: list[dict[str, Any]] = []
    for i in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if i < len(x) and not any(x[i] is o or _similar(x[i]["title"], o["title"]) for o in ordered):
                ordered.append(x[i])
    if only:
        wanted = {" ".join(str(o).split()).casefold() for o in only}
        picked = [tp for tp in ordered if tp["title"].casefold() in wanted][:most]
        return picked, [tp for tp in ordered[most:] if not any(tp is x for x in picked)]
    return ordered[:most], ordered[most:]


def weeks_with_topics(lib: Any, settings: Any, course_id: str) -> dict[str, Any]:
    """For the course page: {week: how many topics} for the weeks Quick videos can search."""
    lang = ytprefs.load().lang
    found = candidates(lib, settings, course_id, lang)
    return {"weeks": {str(no): len(tps) for no, tps in found.items()}, "lang": lang}


# ------------------------------------------------------------------ the videos
def _queries(tp: dict[str, Any], lang: str) -> list[str]:
    qs = []
    if lang in ("en", "both") and tp["query"]:
        qs.append(tp["query"])
    if lang in ("tr", "both"):
        qs.append(tp["query_tr"] or f"{tp['query']} {TR_SUFFIX}")
    return [q for q in dict.fromkeys(qs) if q.strip()]


def _search_url(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def judge(info: videos.VideoInfo, tp: dict[str, Any], lang: str, langs: tuple[str, ...],
          prefs: Optional[ytprefs.Prefs] = None) -> Optional[dict[str, Any]]:
    """An inspected video as a card for a topic, with its score - None when it can't be one: another language,
    captions that can't show what it teaches, a blocked channel, or longer than LONG_S with no part about the
    topic to start at."""
    if not videos.in_languages(info, langs) or videos.caption_problem(info, langs):
        return None
    rank_terms = tp["terms"][:8]
    scored = videos.ranked([info], rank_terms, allow=prefs.is_allowed if prefs else None,
                           block=prefs.is_blocked if prefs else None, lang=lang if lang in ("en", "tr") else "")
    if not scored:
        return None                                         # its channel is blocked
    wins = videos.windows(info, tp["terms"], top=1)
    if not wins and info.duration_s > LONG_S:
        return None                                         # a long lecture with no part about it: nowhere to start
    score = scored[0][1] + (CAPTION_WEIGHT * min(wins[0]["score"], CAPTION_CAP) if wins else -NO_MENTION_PENALTY)
    if info.view_count is not None and info.view_count < LOW_VIEWS:
        score -= LOW_VIEWS_PENALTY
    found, end = (wins[0]["start"], wins[0]["end"]) if wins else (0.0, 0.0)
    line = videos.best_line(info, tp["terms"], found, end) if wins else None
    chapter = ""
    if wins and not line:      # the part is a chapter named after the topic, its captions not saying the words
        ch = max((c for c in info.chapters if c.start <= found + 1), key=lambda c: c.start, default=None)
        if ch is not None:
            line, chapter = {"start": ch.start, "text": ch.title}, ch.title
    # a short video is watched from its start; else where the part can be followed: its chapter's start, or a
    # sentence's start a little before (planpicks.opening; the owner, 18 Dec 2026: no starts in the middle of things)
    part = bool(wins) and info.duration_s > SHORT_S         # a part of it is about the topic: watched from there
    start = found if part else 0.0
    if start:
        start = opening(start, info.duration_s, info.chapters, info.cues)
    # (its opening may be the video's own start, its first chapter: the part still ends where it did)
    return {"video": info.id, "title": info.title, "channel": info.channel, "channel_id": info.channel_id,
            "duration_s": info.duration_s, "view_count": info.view_count, "like_count": info.like_count,
            "caption_kind": info.caption_kind, "caption_lang": info.caption_lang,
            "start": round(start, 1), "end": round(end, 1) if part else 0.0,
            "url": videos.watch_url(info.id, start or None),
            "line": line["text"] if line else "", "line_at": line["start"] if line else None,
            "line_url": videos.watch_url(info.id, max(0.0, line["start"] - 1)) if line else "", "chapter": chapter,
            "score": round(score, 3), "long": info.duration_s > LONG_S}


def _found(lib: Any, settings: Any, course_id: str, weeks: list[int], topics: list[dict[str, Any]], lang: str,
           progress: Optional[Progress], cancel: Optional[threading.Event]) -> dict[str, Any]:
    prefs = ytprefs.load()
    langs = ytprefs.caption_langs(lang)
    t0 = time.monotonic()
    qs = {i: _queries(tp, lang) for i, tp in enumerate(topics)}
    every = list(dict.fromkeys(q for x in qs.values() for q in x))

    def step(stage: str) -> Optional[Callable[[int, int, str], None]]:
        return (lambda done, total, _label: progress(stage, done, total)) if progress else None

    found = videos.search_many(every, SEARCH_HITS, workers=4, cancel=cancel, progress=step("search"))
    failed = [r for r in found.values() if isinstance(r, videos.VideoError)]
    if every and len(failed) == len(every):
        raise failed[0]                                     # YouTube refused (a bot check, no connection…)
    order: dict[int, list[str]] = {}
    for i, tp in enumerate(topics):
        hits: dict[str, Any] = {}
        for q in qs[i]:
            for h in found.get(q) if isinstance(found.get(q), list) else []:
                hits.setdefault(h.id, h)
        ranked = videos.ranked(list(hits.values()), tp["terms"][:8], allow=prefs.is_allowed, block=prefs.is_blocked,
                               lang=lang if lang in ("en", "tr") else "")
        order[i] = [h.id for h, _ in ranked]
    infos: dict[str, Any] = {}
    looked: dict[int, int] = {i: 0 for i in order}
    cards: dict[int, list[dict[str, Any]]] = {i: [] for i in order}

    def refused() -> bool:
        # YouTube asked for a bot check or rate-limited a search or an inspection: as in videos._run_many, it is not
        # asked again in this click (only the videos inspected before, kept by videos.py, are read)
        return any(isinstance(r, videos.VideoError) and r.kind in videos.BLOCKING_KINDS
                   for r in [*found.values(), *infos.values()])

    def look(per: dict[int, int]) -> None:
        want: list[str] = []
        cached_only = refused()
        for i, n in per.items():
            while n > 0 and looked[i] < len(order[i]) and len(infos) + len(want) < MAX_INSPECT:
                vid = order[i][looked[i]]
                looked[i] += 1
                if vid in infos or vid in want or (cached_only and videos._cached_info(vid, langs) is None):
                    continue
                want.append(vid)
                n -= 1
        if want:
            infos.update(videos.inspect_many(want, workers=4, langs=langs, cancel=cancel, progress=step("inspect")))

    def judge_all() -> None:
        shown: set[str] = set()
        for i, tp in enumerate(topics):
            got = [judge(infos[v], tp, lang, langs, prefs) for v in order[i][:looked[i]]
                   if isinstance(infos.get(v), videos.VideoInfo)]
            got = sorted((c for c in got if c and c["video"] not in shown), key=lambda c: -c["score"])[:CARDS]
            cards[i] = got
            shown |= {c["video"] for c in got}

    first = 3 if len(topics) == 1 else FIRST_LOOK
    look({i: first for i in order})
    judge_all()
    short = {i: min(CARDS - len(cards[i]), TOPIC_LOOK - looked[i]) for i in order if len(cards[i]) < CARDS}
    if any(n > 0 for n in short.values()) and len(infos) < MAX_INSPECT:
        look({i: n for i, n in short.items() if n > 0})
        judge_all()
    blocked = next((r for r in [*found.values(), *infos.values()]
                    if isinstance(r, videos.VideoError) and r.kind in videos.BLOCKING_KINDS), None)
    # kept for 7 days only when nothing failed for now (no connection, a timeout, a bot check): a private or
    # removed video stays so, a search that didn't answer may answer the next time. A topic left with no card
    # because its search came back empty isn't kept either: videos.py doesn't keep an empty page (it may be a
    # hiccup), so the next click asks that search alone again
    complete = (not failed and all(r.kind in LASTING for r in infos.values() if isinstance(r, videos.VideoError))
                and all(cards[i] or all(isinstance(found.get(q), list) and found[q] for q in qs[i]) for i in order))
    out_topics = []
    for i, tp in enumerate(topics):
        q = qs[i][0] if qs[i] else tp["title"]
        err = next((str(found[x]) for x in qs[i] if isinstance(found.get(x), videos.VideoError)), "")
        out_topics.append({"title": tp["title"], "source": tp["source"], "weeks": tp["weeks"], "query": q,
                           "search_url": _search_url(q), "cards": cards[i],
                           "error": err if not cards[i] else ""})
    ids = [c["video"] for x in out_topics for c in x["cards"]]
    took = time.monotonic() - t0
    log.info("Quick videos for %s weeks %s: %d topics, %d searches, %d videos inspected, %d cards (%.1f s)",
             course_id, weeks, len(topics), len(every), len(infos), len(ids), took)
    return {"topics": out_topics, "playlist": videos.playlist_url(ids) if len(ids) > 1 else "",
            "searches": len(every), "inspected": len(infos), "seconds": round(took, 1),
            "blocked": str(blocked) if blocked else "", "complete": complete}


# ------------------------------------------------------------------ the whole click, cached
def _cache_path(key: str):
    return videos._cache_dir() / "quick" / f"{hashlib.sha1(key.encode('utf-8')).hexdigest()}.json"


def _key(course_id: str, weeks: list[int], topics: list[dict[str, Any]], lang: str) -> str:
    return json.dumps([VERSION, course_id, sorted(weeks), lang, [[tp["query"], tp["query_tr"]] for tp in topics]],
                      ensure_ascii=False)


def _cached(key: str) -> Optional[dict[str, Any]]:
    path = _cache_path(key)
    data = videos._read_json(path) if videos._fresh(path, TTL_S) else None
    return data if isinstance(data, dict) and data.get("key") == key else None


def _not_blocked(result: dict[str, Any]) -> dict[str, Any]:
    """A kept result as the student's channel lists say now (a channel blocked since is left out)."""
    prefs = ytprefs.load()
    topics = [{**x, "cards": [c for c in x["cards"]
                              if not prefs.is_blocked(c.get("channel_id", ""), c.get("channel", ""))]}
              for x in result.get("topics") or []]
    ids = [c["video"] for x in topics for c in x["cards"]]           # Play all: what is still shown
    return {**result, "topics": topics, "playlist": videos.playlist_url(ids) if len(ids) > 1 else ""}


class _Click:
    """A click being searched: the same click made meanwhile waits for it and gets what it ended with."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.result: Optional[dict[str, Any]] = None
        self.error: Optional[videos.VideoError] = None


_running: dict[str, _Click] = {}
_running_lock = threading.Lock()


def plan(lib: Any, settings: Any, course_id: str, weeks: Iterable[int] = (), *, chat: Any = None,
         only: Optional[list[str]] = None) -> dict[str, Any]:
    """What a click would search, at once (no YouTube): the topics, the ones left for later, the key of the result
    and the result itself when it was found in the last 7 days."""
    lang = ytprefs.load().lang
    weeks = sorted({int(n) for n in weeks if str(n).lstrip("-").isdigit()})
    d = _detail(lib, settings, course_id)
    topics = [tp for tp in chat_topics(chat, weeks) if usable(tp, lang)] if chat else []
    more: list[dict[str, Any]] = []
    if not topics:                                  # (a chat button without topics: its weeks')
        chat = None
        if not weeks:
            cur = next((w for w in d.get("weeks") or [] if w.get("current")), None)
            weeks = [int(cur["no"])] if cur else []
        topics, more = choose(candidates(lib, settings, course_id, lang, d), weeks, only=only)
    key = _key(course_id, weeks, topics, lang)
    cached = _cached(key) if topics else None
    return {"course": {"id": course_id, "code": d.get("code", ""), "name": d.get("display_name", "")},
            "weeks": weeks, "lang": lang, "key": key, "chat": bool(chat),
            "topics": [{k: tp[k] for k in ("title", "source", "weeks")} for tp in topics],
            "more": [{k: tp[k] for k in ("title", "source", "weeks")} for tp in more],
            "result": _not_blocked(cached) if cached else None, "_topics": topics}


def find(lib: Any, settings: Any, course_id: str, weeks: Iterable[int] = (), *, chat: Any = None,
         only: Optional[list[str]] = None, progress: Optional[Progress] = None,
         cancel: Optional[threading.Event] = None) -> dict[str, Any]:
    """The videos for a click (:func:`plan`'s, with ``result`` filled in), from the last 7 days' result when there is
    one. The same click made again while it runs waits for it instead of asking YouTube twice, and gets what it
    ended with (also a result that isn't kept, or YouTube's refusal). Raises videos.VideoError when YouTube refused
    every search."""
    p = plan(lib, settings, course_id, weeks, chat=chat, only=only)
    topics, key = p.pop("_topics"), p["key"]
    if p["result"] is not None or not topics:
        return p
    with _running_lock:
        running = _running.get(key)
        mine = running is None
        if running is None:
            running = _running[key] = _Click()
    if not mine:
        if running.done.wait(180):
            if running.error is not None and running.error.kind != "cancelled":
                raise videos.VideoError(str(running.error), running.error.kind)
            if running.result is not None:
                return {**p, "result": _not_blocked(running.result)}
        cached = _cached(key)        # (still running after 3 minutes, or it was cancelled: this click searches)
        if cached is not None:
            return {**p, "result": _not_blocked(cached)}
    try:
        result = _found(lib, settings, course_id, p["weeks"], topics, p["lang"], progress, cancel)
        result.update(key=key, made_at=dt.datetime.now().isoformat(timespec="seconds"))
        if result["complete"] and any(x["cards"] for x in result["topics"]):
            videos._write_json(_cache_path(key), result)
        if mine:
            running.result = result
        return {**p, "result": _not_blocked(result)}
    except videos.VideoError as exc:
        if mine:
            running.error = exc
        raise
    finally:
        if mine:
            with _running_lock:
                _running.pop(key, None)
            running.done.set()
