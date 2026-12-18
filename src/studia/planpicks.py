"""What a video study plan decides in code, not by the AI: which pages of a file go when not all fit, where in class the
lecturer explained a concept, which videos are worth the student's time, their order, the study days, and how long the
plan's texts may be. Plain functions over the plan's data (plans.py runs them).

The owner's rules for the videos (13 Dec 2026): no two videos that teach the same thing (a later one adds a topic, a
method or a kind of question; the same topic by another channel, a re-upload or a copy is left out), more worked
examples of a topic only when the student asks for extra practice, and the time the student picks is a ceiling, not a
target: the plan ends when its weeks are covered. Each topic is taught once, by the lecturer's own part of class or a
video, whichever is worth its time (14 Dec: the parts of class went in first, filled the time and left no video)."""

from __future__ import annotations

import datetime as dt
import math
import re
import unicodedata
from typing import Any, Callable, Iterable, Optional

LOW_VIEWS = 1_000             # under this a video stays only when no better watched one teaches half of the same
LINE_WORDS = 15               # an item's line: what the student can do after it
SUMMARY_WORDS = 30
LEAD_S = 45                   # a lecture passage starts this much before what it is about, at its paragraph's start
PARAGRAPH_BACK_S = 180        # (a paragraph that began longer ago than this: at LEAD_S itself)
PASSAGE_MAX_S = 45 * 60       # a longer one is a whole lecture, not an explanation
# where a part of a video starts (opening). The owner (18 Dec 2026): parts started mid-video and were hard to follow
# without what came before; start at the beginning, or at least where the context can be understood
SHORT_VIDEO_S = 12 * 60       # a video this short is watched from 0:00
TOP_S = 4 * 60                # a part that starts this near the beginning starts at 0:00
CHAPTER_BACK_S = 8 * 60       # a part starts where its chapter does, when that is at most this much earlier
VIDEO_LEAD_S = 45             # else this much earlier, where a sentence starts
SENTENCE_PAUSE_S = 1.0        # a gap this long between two caption lines is a sentence's end too
DAY_MINUTES = 60              # a study day's videos, when there are days enough
NEAR_S = 180                  # a quote this near the part to watch stretches it; a farther one gets a part of its own
LECTURE_EDGE = 1.3            # the lecturer's own part wins up to this many times a video's minutes per its share of skills
LIKELY_EDGE = 2.0             # (+ 1 minute); for a topic of the question the lecturer announced, up to this many times
NEAR_VALUE = 1.25             # videos this near the best value for time are as good: the one in the plan, else the best


# ------------------------------------------------------------------ which pages of a file go (not all fit)
_EXAMPLE = re.compile(r"\b(?:examples?|exercises?|class activit\w+|problems?|unsolved|quiz\w*|past exam|"
                      r"örnek\w*|alıştırma\w*|soru\w*|etkinlik\w*)\b", re.I)
# "Example 6", "örnek 6" and "6. örnek" are one thing (Turkish speech over English slides), so are question, exercise and
# problem 6. ("5. Örnek 6": the 5 is no example's; "6. Örneğin": "for example")
_NUMBERED = [(kind, re.compile(rf"\b(?:{names})\s+(\d+)\b", re.I), re.compile(rf"\b(\d+)\.\s*(?:{after})\w*\b(?!\s+\d)", re.I))
             for kind, names, after in (("page", "pages?|slides?|sayfa|slayt", "sayfa|slayt"),
                                        ("example", "examples?|örnek", r"örnek|örneğ(?!in\b)"),
                                        ("question", "questions?|exercises?|problems?|soru|alıştırma", "soru|alıştırma|problem"))]
_CASE = re.compile(r"(\bin\s+(?=case\b))?\b(?:cases?|parts?|options?|şık\w*)\s+(\(?)([a-h])\b(?:\s*(?:and|or|ve|veya|,)\s*\(?([a-h])\b)?", re.I)
_WORD = re.compile(r"[^\W_]{4,}|\d+")


def _numbered(text: str) -> set[tuple[str, int]]:
    """The pages, examples and questions ``text`` names by number: {("example", 6)}."""
    return {(kind, int(no)) for kind, *both in _NUMBERED for rx in both for no in rx.findall(text)}


def _cases(text: str) -> set[str]:
    """The cases ``text`` points to: {"c", "d"} for "case C or D". "In case a student asks" and "in this case a wire
    is" point to none: after "in case" a letter counts only in brackets, and so does a small "a" alone anywhere."""
    out: set[str] = set()
    for before, bracket, one, two in _CASE.findall(text):
        if bracket or not before and (two or one != "a"):
            out |= {x.lower() for x in (one, two) if x}
    return out


def page_scores(pages: list[str], said: Iterable[str], shown: Iterable[int] = ()) -> list[float]:
    """How much each page matters for an exam: what was on screen while the lecturer stressed something (``shown``:
    page numbers), what they said then (``said``: its words, an example's number, "case C or D"), and the pages with
    class examples. 0 for a page nothing points to."""
    words = [set(w.lower() for w in _WORD.findall(p)) for p in pages]
    df: dict[str, int] = {}
    for ws in words:
        for w in ws:
            df[w] = df.get(w, 0) + 1
    out = [1.0 if _EXAMPLE.search(p) else 0.0 for p in pages]
    numbered = [_numbered(p) for p in pages]
    for n in set(shown):
        if 1 <= n <= len(pages):
            out[n - 1] += 4
    for text in said:
        for kind, no in _numbered(text):
            for i in range(len(pages)):
                if i + 1 == no if kind == "page" else (kind, no) in numbered[i]:
                    out[i] += 3
        cases = _cases(text)
        mine = {w.lower() for w in _WORD.findall(text)} & set(df)
        weight = {w: math.log(1 + len(pages) / df[w]) for w in mine}
        total = sum(weight.values())
        shares = [sum(weight[w] for w in mine & ws) / total if total else 0.0 for ws in words]
        best = max(shares, default=0.0)
        for i, p in enumerate(pages):
            listed = bool(cases) and all(re.search(rf"(?:^|[\s(]){c}\)", p, re.I) for c in cases)
            if listed:
                out[i] += 2 + shares[i]
            elif len(mine) >= 3 and shares[i] >= 0.4 and shares[i] == best:
                out[i] += 2 * shares[i]
    return out


def file_excerpt(pieces: list[tuple[int, str]], scores: list[float], room: int) -> tuple[str, list[int]]:
    """A file's pages ((number, "[p.7] text")) in ``room`` characters: (text, the numbers of the pages left out). All of
    them when they fit; else first the ones with the highest ``scores``, then pages spread over the whole file, in the
    file's order. A page longer than the whole room gives its start."""
    whole = "\n".join(text for _, text in pieces)
    if len(whole) <= room:
        return whole, []
    note = "(Some pages are left out to fit; the page numbers show which.)"
    size, taken = len(note), {}

    def take(i: int) -> bool:
        nonlocal size
        text = pieces[i][1]
        if i in taken or size + len(text) + 1 > room:
            return False
        taken[i] = text
        size += len(text) + 1
        return True

    first = sorted((i for i in range(len(pieces)) if scores[i] > 0), key=lambda i: (-scores[i], i))
    for i in first:
        take(i)
    for _ in range(4):
        rest = [i for i in range(len(pieces)) if i not in taken]
        if not rest:
            break
        n = min(len(rest), int((room - size) / (sum(len(pieces[i][1]) + 1 for i in rest) / len(rest))))
        if not sum(take(rest[int((j + 0.5) * len(rest) / n)]) for j in range(n)):
            break
    if not taken:
        i = first[0] if first else 0
        cut = " …(cut)"
        taken[i] = pieces[i][1][:max(0, room - size - len(cut) - 1)].rsplit(" ", 1)[0] + cut
    text = "\n".join([note, *(taken[i] for i in sorted(taken))])
    return text, [n for i, (n, _) in enumerate(pieces) if i not in taken]


# ------------------------------------------------------------------ the lecturer's own explanation
def _seconds(stamp: Any) -> Optional[float]:
    s = str(stamp or "").strip().strip("[]")
    if not re.fullmatch(r"\d+(?::\d{1,2}){0,2}", s):
        return None
    n = 0.0
    for part in s.split(":"):
        n = n * 60 + int(part)
    return n


def day_parts(day: str) -> dict[int, str]:
    """A class day's text (ai_copy.compact_day) by recording part: {1: "[00:12] …"}."""
    bits = re.split(r"^## Part (\d+)[^\n]*$", day, flags=re.M)
    return {int(no): text for no, text in zip(bits[1::2], bits[2::2])}


def passage(raw: Any, lectures: list[dict[str, Any]], text_of: Callable[[str], str],
            find: Callable[[str, list[dict[str, Any]]], Optional[tuple[float, str]]]) -> Optional[dict[str, Any]]:
    """Where the AI says the lecturer explained a concept ({"ref", "part", "from", "to", "quote"}), checked against that
    lecture's transcript: the quote is really there (``find``: plans.match_quote), inside the times given, and the
    lecturer does speak in them. It starts LEAD_S early. None when any of it isn't so."""
    raw = raw if isinstance(raw, dict) else {}
    lec = next((x for x in lectures if x["ref"] == str(raw.get("ref") or "").strip()), None)
    a, b = _seconds(raw.get("from")), _seconds(raw.get("to"))
    quote = str(raw.get("quote") or "").strip()
    if lec is None or a is None or b is None or b <= a or len(quote.split()) < 5:
        return None
    parts = day_parts(text_of(lec["day_key"]))
    said = int(raw["part"]) if str(raw.get("part")).isdigit() else 0
    for no in sorted(parts, key=lambda n: (n != said, n)):
        hit = find(quote, [{"start": 0, "text": parts[no]}])
        if hit is None or not a - 90 <= hit[0] <= b + 30:
            continue
        stamps = [(_seconds(m.group(1)) or 0, m.end()) for m in re.finditer(r"^\[(\d+(?::\d{2}){1,2})\]", parts[no], re.M)]
        last = max((s for s, _ in stamps), default=0.0)
        end = min(b, last + 60, a + PASSAGE_MAX_S)
        inside = [line for line in parts[no].split("\n") if (m := re.match(r"\[(\d+(?::\d{2}){1,2})\]", line))
                  and a - 30 <= (_seconds(m.group(1)) or 0) <= end]
        if end - a < 60 or sum(len(x.split()) for x in inside) < 40:
            return None
        want = max(0.0, min(a, hit[0]) - LEAD_S)        # a little before, where the lecturer's paragraph begins
        para = max((s for s, _ in stamps if s <= want), default=0.0)
        start = para if want - para <= PARAGRAPH_BACK_S else want
        return {"day_key": lec["day_key"], "date": lec["date"], "part": no, "start": round(start),
                "end": round(end), "t": round(hit[0]), "quote": hit[1][:240]}
    return None


def lecture_items(concepts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The plan's items from the student's own lectures: one for each passage, passages that overlap joined."""
    out: list[dict[str, Any]] = []
    for c in concepts:
        p = c.get("lecture")
        if not p or not c.get("in_scope", True):
            continue
        same = next((x for x in out if (x["lecture"]["day_key"], x["lecture"]["part"]) == (p["day_key"], p["part"])
                     and p["start"] < x["lecture"]["end"] and x["lecture"]["start"] < p["end"]), None)
        if same is None:
            out.append({"lecture": dict(p), "concepts": [c["id"]], "role": "required"})
        else:
            same["concepts"].append(c["id"])
            same["lecture"]["start"] = min(same["lecture"]["start"], p["start"])
            same["lecture"]["end"] = max(same["lecture"]["end"], p["end"])
    return out


# ------------------------------------------------------------------ the videos
Skills = dict[str, dict[str, set[str]]]            # {video: {concept: the skills it was seen teaching}}


def _good(row: dict[str, Any]) -> bool:
    return row.get("state", "verified") == "verified" and row.get("coverage") in ("full", "partial")


def _taught(rows: dict[str, list[dict[str, Any]]], concepts: list[dict[str, Any]]) -> Skills:
    """(A concept without skills counts as one skill, "".)"""
    skills = {c["id"]: c.get("skills") or [] for c in concepts}
    out: Skills = {}
    for cid, rs in rows.items():
        for r in rs:
            mine = {s for s in r.get("skills") or [] if s in skills.get(cid, [])} if skills.get(cid) else {""}
            if _good(r) and mine:
                out.setdefault(r["video"], {})[cid] = mine
    return out


def _flat(per: dict[str, set[str]]) -> set[tuple[str, str]]:
    return {(cid, s) for cid, ss in per.items() for s in ss}


def drop_unwatched(rows: dict[str, list[dict[str, Any]]], concepts: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """``rows`` without the videos under LOW_VIEWS views that a better watched video can stand in for: one that teaches
    at least half of the same skills, decently. The student's preferred channels, and videos whose views aren't known,
    always stay, and one that goes still stays for a concept nothing else teaches."""
    taught = _taught(rows, concepts)
    about: dict[str, dict[str, Any]] = {}
    for rs in rows.values():
        for r in rs:
            about.setdefault(r["video"], r)
    low = {v for v, r in about.items() if r.get("views") is not None and r["views"] < LOW_VIEWS and not r.get("preferred")}
    strong = [v for v, r in about.items() if (r.get("views") or 0) >= LOW_VIEWS and v in taught
              and int(r.get("quality") or 3) >= 3]
    gone = set()
    for v in low & set(taught):
        mine = _flat(taught[v])
        if any(2 * len(mine & _flat(taught[w])) >= len(mine) for w in strong):
            gone.add(v)
    alone = {cid for cid in rows if not any(cid in per for v, per in taught.items() if v not in gone)}
    return {cid: [r for r in rs if r["video"] not in gone or cid in alone] for cid, rs in rows.items()}


# a re-upload's title says so, or carries the copy's quality; these words don't make two videos different
_COPY_WORDS = {"reupload", "reuploaded", "re", "upload", "uploaded", "hd", "fullhd", "uhd", "4k", "official", "updated",
               "remastered", "copy", "mirror", "new"}


_FILLER = {"the", "an", "and"}


def _title_words(title: Any) -> set[str]:
    """A title's words but the copy words; "C++" and "C#" stay apart from "C", and "<" from ">"."""
    folded = unicodedata.normalize("NFKD", str(title or "").casefold())
    words = re.findall(r"[^\W_]+[+#]*|[<>=≤≥≠]", "".join(ch for ch in folded if not unicodedata.combining(ch)))
    return {w for w in words if w not in _COPY_WORDS | _FILLER and not re.fullmatch(r"\d{3,4}p", w)}


def same_upload(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two videos ({"title", "duration_s"}) are one upload twice: a re-upload, or a copy on another channel. The
    same words in the title but for the copy words ("re-upload", "HD", "1080p" ...), and the same length (within 3 %).
    One word apart is two videos: "insert" and "delete", "known" and "unknown", "part 1" and "part 2". With a length
    unknown, only a title of four words or more."""
    wa, wb = _title_words(a.get("title")), _title_words(b.get("title"))
    if not wa or wa != wb:
        return False
    da, db = float(a.get("duration_s") or 0), float(b.get("duration_s") or 0)
    if not (da and db):
        return len(wa) >= 4
    return abs(da - db) <= max(10.0, 0.03 * max(da, db))


def first_uploads(entries: list[Any], about: Callable[[Any], dict[str, Any]] = lambda e: e) -> list[Any]:
    """``entries`` (best first) without the copies of an earlier one (same_upload; ``about``: an entry's title and
    length as a dict)."""
    out: list[Any] = []
    for e in entries:
        if not any(same_upload(about(x), about(e)) for x in out):
            out.append(e)
    return out


def drop_copies(rows: dict[str, list[dict[str, Any]]], concepts: list[dict[str, Any]],
                kept: Iterable[str] = ()) -> dict[str, list[dict[str, Any]]]:
    """``rows`` with one of each upload: of a video uploaded twice (same_upload) the one the plan being updated has
    (``kept``), else a preferred channel's, one with LOW_VIEWS views or more, the one seen teaching the most, the most
    watched. A copy goes from a concept only where the one kept is there too and was seen teaching all the copy was."""
    taught = _taught(rows, concepts)
    about: dict[str, dict[str, Any]] = {}
    for rs in rows.values():
        for r in rs:
            about.setdefault(r["video"], r)
    kept = set(kept)

    def key(v: str) -> tuple[Any, ...]:
        r = about[v]
        return (v not in kept, not r.get("preferred"), (r.get("views") or 0) < LOW_VIEWS,
                -len(_flat(taught.get(v, {}))), -(r.get("views") or 0), v)

    heads: list[str] = []
    first: dict[str, str] = {}                     # a copy: the upload it repeats
    for v in sorted(about, key=key):
        w = next((w for w in heads if same_upload(about[w], about[v])), None)
        if w is None:
            heads.append(v)
        else:
            first[v] = w
    has = {cid: {r["video"] for r in rs} for cid, rs in rows.items()}

    def copy_in(v: str, cid: str) -> bool:
        w = first.get(v)
        return w is not None and w in has[cid] and taught.get(v, {}).get(cid, set()) <= taught.get(w, {}).get(cid, set())

    return {cid: [r for r in rs if not copy_in(r["video"], cid)] for cid, rs in rows.items()}


def rank_key(r: dict[str, Any], total: int = 0, kept: Iterable[str] = ()) -> tuple[Any, ...]:
    """The order of a concept's candidates: what was seen teaching all of it, then quality (a mistake costs one), how
    viewers received it and how many watched it, then how many skills it teaches (``total``, over all concepts). With
    everything before equal, a video of the plan being updated (``kept``) and a preferred channel come first."""
    quality = int(r.get("quality") or 0) - bool(r.get("errors"))
    views = int(math.log10(r["views"])) if r.get("views") else 0
    return (r.get("state", "verified") != "verified", r.get("coverage") != "full", -quality, r["video"] not in set(kept),
            not r.get("preferred"), -float(r.get("received") or 0), -views, -(total or len(r.get("skills") or [])))


_LEC = ""                     # (a concept's option: its own passage of class)
_RANK = {"core": 0, "supporting": 1, "prerequisite": 2}


def importance(c: dict[str, Any], at: dict[str, int]) -> tuple[Any, ...]:
    """A concept's place when not all fit (the smallest first): the topics of the question the lecturer announced (the
    surest first), the student's focus, core before supporting before prerequisite, then the order to study (``at``)."""
    return (not c.get("likely"), c.get("likely") or 0, not c.get("focus"), _RANK.get(c.get("importance"), 1),
            at.get(c["id"], len(at)))


def _rough(it: dict[str, Any], best: dict[tuple[str, str], dict[str, Any]]) -> int:
    """An item's minutes when no one says better: a lecture part's length, a video's parts for its concepts."""
    if it.get("lecture"):
        return max(1, round((it["lecture"]["end"] - it["lecture"]["start"]) / 60))
    return max(1, sum(int(best[(it["video"], c)].get("minutes") or 0) for c in it["concepts"] if (it["video"], c) in best))


def choose(concepts: list[dict[str, Any]], rows: dict[str, list[dict[str, Any]]], order: list[str],
           minutes: int = 0, kept: Iterable[str] = (), practice: bool = False,
           cost: Optional[Callable[[dict[str, Any]], int]] = None) -> list[dict[str, Any]]:
    """The plan's items: [{"lecture" or "video", "concepts", "role", "practice", "backup_of"}], in ``minutes`` (the
    student's time: a ceiling, never a target; 0: none; ``cost``: an item's minutes as the page will show them).

    Every in-scope concept is taught once, by the item with the best value for its time: the lecturer's own part of
    class (lecture_items) or a verified video, whose minutes count per skill it teaches. The lecture part wins when it
    is about as short (LECTURE_EDGE; LIKELY_EDGE for a topic of the question the lecturer announced); among videos about
    as good (NEAR_VALUE) one already in the plan, else the best (rank_key). One item may teach several concepts; a
    lecture part and a video for one concept would be the same thing twice. When not all fit, the concepts go in by
    importance, the most important first, each while all those in fit on their shortest items together; the least
    important that don't fit go. Then, the most important first, a concept gets back its better item when the time
    allows (an announced one on the lecturer's part stays on it). Then a video for two skills or more its concept's video
    leaves out, if it fits (a video already in the plan: for one). The time left adds nothing more, but with
    ``practice`` (the student asked for extra practice) each concept gets one more video that works through examples of
    it ("practice": True) while it fits. Each video may have one backup ("Didn't get it? Try this"), not counted. A
    concept with nothing to watch gets its likeliest unchecked video, optional; the extra concepts (not in scope) one
    optional video each while there is time. What no item teaches is left for a note (untaught)."""
    by_id = {c["id"]: c for c in concepts}
    taught = _taught(rows, concepts)
    kept = set(kept)
    best = {(r["video"], cid): r for cid, rs in rows.items() for r in rs}
    need = {c["id"]: set(c.get("skills") or [""]) for c in concepts if c.get("in_scope", True)}
    at = {cid: i for i, cid in enumerate(order)}
    todo = [cid for cid in order if cid in need]
    ceiling = minutes if minutes > 0 else math.inf
    measure = cost or (lambda it: _rough(it, best))
    memo: dict[tuple[Any, ...], int] = {}

    def gives(v: str) -> set[tuple[str, str]]:
        return {(cid, s) for cid, s in _flat(taught[v]) if cid in need}

    def ranked(cid: str) -> list[str]:
        rs = sorted((r for r in rows.get(cid) or [] if r["video"] in taught and cid in taught[r["video"]]),
                    key=lambda r: rank_key(r, len(gives(r["video"])), kept))
        return list(dict.fromkeys(r["video"] for r in rs))

    def options(cid: str) -> list[str]:
        return [_LEC] * bool(by_id[cid].get("lecture")) + ranked(cid)

    Plan = dict[str, list[str]]                    # {concept: what teaches it, its main item first}

    def build(plan: Plan) -> list[dict[str, Any]]:
        out = lecture_items([by_id[c] for c in todo if c in plan and plan[c][0] == _LEC])
        of: dict[str, list[str]] = {}
        for c in todo:
            for v in plan.get(c, []):
                if v != _LEC:
                    of.setdefault(v, []).append(c)
        return out + [{"video": v, "concepts": cs, "role": "required"} for v, cs in of.items()]

    def spent(items: list[dict[str, Any]]) -> int:
        n = 0
        for it in items:
            p = it.get("lecture")
            key = ("", p["day_key"], p["part"], p["start"], p["end"]) if p else (it["video"], tuple(it["concepts"]))
            if key not in memo:
                memo[key] = measure(it)
            n += memo[key]
        return n

    def total(plan: Plan, cid: str = "", now: Optional[list[str]] = None) -> int:
        return spent(build({**plan, cid: now} if cid else plan))

    def worse(v: str, cid: str) -> float:          # what its minutes are worth less: a weak or wrong explanation
        r = best[(v, cid)]
        q = int(r.get("quality") or 3)
        return (1.0 if q >= 4 else 1.25 if q == 3 else 1.6) * (1.5 if r.get("errors") else 1.0) * (0.8 if v in kept else 1.0)

    def pick(plan: Plan, cid: str) -> str:
        """The concept's item of best value for its time, with the others of ``plan`` as they are. A video's minutes for
        the concept count even when the plan already plays them for another one: a video that costs nothing more but
        teaches part of the concept does not beat the lecturer's part."""
        base, opts = total(plan), options(cid)
        names = ranked(cid)
        values = {v: max(total(plan, cid, [v]) - base, int(best[(v, cid)].get("minutes") or 1))
                  / (len(taught[v][cid] & need[cid]) / len(need[cid])) * worse(v, cid) for v in names}
        if values:
            low = min(values.values())
            inside = {x.get("video") for x in build(plan)}
            video = min((v for v in names if values[v] <= low * NEAR_VALUE + 0.5),
                        key=lambda v: (v not in inside, names.index(v)))
        if _LEC in opts:
            edge = LIKELY_EDGE if by_id[cid].get("likely") else LECTURE_EDGE
            if not values or total(plan, cid, [_LEC]) - base <= edge * values[video] + 1:
                return _LEC
        return video

    def together(a: str, b: str) -> bool:          # their passages of class make one lecture part
        p, q = by_id[a].get("lecture"), by_id[b].get("lecture")
        return bool(p and q) and (p["day_key"], p["part"]) == (q["day_key"], q["part"]) \
            and p["start"] < q["end"] and q["start"] < p["end"]

    def shortest(plan: Plan, liked: Plan) -> Plan:
        """``plan`` on the items of the fewest minutes in all (at equal minutes the ones ``liked``): one concept moved
        at a time, and the concepts of one lecture part all onto it or all off it together (alone, each would keep
        the part that the others make cheap)."""
        plan = dict(plan)
        for _ in range(2 * len(plan) + 2):
            moved = False
            for cid in list(plan):
                now = plan[cid][0]
                o = min(options(cid), key=lambda o: (total(plan, cid, [o]), o != liked[cid][0], o != now))
                if o != now:
                    plan[cid], moved = [o], True
            for cid in [c for c in plan if by_id[c].get("lecture")]:
                group = [c for c in plan if c == cid or together(c, cid)]
                if len(group) < 2:
                    continue
                for trial in ({**plan, **{c: [_LEC] for c in group}},
                              {**plan, **{c: [min((o for o in options(c) if o != _LEC), default=_LEC,
                                                  key=lambda o: total(plan, c, [o]))] for c in group}}):
                    if total(trial) < total(plan):
                        plan, moved = trial, True
            if not moved:
                break
        return plan

    plan: Plan = {}
    for cid in todo:                               # each concept once, in the order to study
        if options(cid):
            plan[cid] = [pick(plan, cid)]
    rank = sorted(plan, key=lambda c: importance(by_id[c], at))
    if total(plan) > ceiling:
        liked, plan = plan, {}
        for cid in rank:                           # the most important first, all on their shortest items if need be
            trial = shortest({**plan, cid: liked[cid]}, liked)
            if total(trial) <= ceiling:
                plan = trial
        if not plan and rank:                      # nothing fits: the most important one, longer as it is
            plan[rank[0]] = [min(options(rank[0]), key=lambda o: total({}, rank[0], [o]))]
        for cid in rank:                           # with the time it needs, its better item (the most important first)
            if cid in plan and not (by_id[cid].get("likely") and plan[cid][0] == _LEC):
                o = pick({c: x for c, x in plan.items() if c != cid}, cid)
                if o != plan[cid][0] and total(plan, cid, [o]) <= ceiling:
                    plan[cid] = [o]
    for cid in rank:                               # the skills its video leaves out: another video, if it fits
        while cid in plan and plan[cid][0] != _LEC:
            left = need[cid] - {s for v in plan[cid] for s in taught[v].get(cid, set())}
            inside = {x.get("video") for x in build(plan)}
            more = [((total(plan, cid, [*plan[cid], v]) - total(plan)) / len(taught[v][cid] & left) * worse(v, cid), i, v)
                    for i, v in enumerate(ranked(cid)) if v not in plan[cid]
                    and len(taught[v][cid] & left) >= (1 if v in inside else 2)]
            fits = [m for m in more if total(plan, cid, [*plan[cid], m[2]]) <= ceiling]
            if not fits:
                break
            low = min(fits)[0]
            v = min((m for m in fits if m[0] <= low * NEAR_VALUE + 0.5), key=lambda m: (m[2] not in inside, m[1]))[2]
            plan[cid] = [*plan[cid], v]
    out = build(plan)
    used = {it["video"] for it in out if it.get("video")}
    time = spent(out)
    for cid in (c for c in todo if c in plan and practice):     # more worked examples, only when asked for
        r = next((best[(v, cid)] for v in ranked(cid) if v not in used and best[(v, cid)].get("examples")
                  and int(best[(v, cid)].get("quality") or 3) >= 3 and not best[(v, cid)].get("errors")), None)
        if r is not None:
            it = {"video": r["video"], "concepts": [cid], "role": "required", "practice": True}
            if time + measure(it) <= ceiling:
                time += measure(it)
                used.add(r["video"])
                out.append(it)
    backed: set[str] = set()
    for it in [x for x in out if x.get("video") and not x.get("practice")]:     # "Didn't get it? Try this"
        mine = {(cid, s) for cid in it["concepts"] if cid not in backed for s in taught[it["video"]][cid]}
        others = []
        for cid in it["concepts"]:
            for v in ranked(cid):
                r = best[(v, cid)]
                if v not in used and int(r.get("quality") or 3) >= 3 and not r.get("errors") \
                        and 2 * len(_flat(taught[v]) & mine) >= len(mine) > 0:
                    others.append((-len(_flat(taught[v]) & mine), rank_key(r, len(gives(v)), kept), v))
        if others:
            v = min(others)[-1]
            used.add(v)
            theirs = [cid for cid in it["concepts"] if cid in taught[v] and cid not in backed]
            backed |= set(theirs)
            out.append({"video": v, "concepts": theirs, "role": "alternative", "backup_of": it["video"]})
    for cid in (c for c in todo if not options(c)):             # nobody could look inside these: the likeliest
        r = min((r for r in rows.get(cid) or [] if not _good(r) and r["video"] not in used
                 and (r.get("preferred") or (r.get("views") or LOW_VIEWS) >= LOW_VIEWS)),
                key=lambda r: rank_key(r), default=None)
        if r is not None:
            used.add(r["video"])
            out.append({"video": r["video"], "concepts": [cid], "role": "optional"})
    for cid in (c for c in order if c in by_id and c not in need):
        if any(cid in taught.get(v, {}) for v in used):
            continue
        v = next((v for v in ranked(cid) if v not in used), None)
        took = (best[(v, cid)].get("minutes") or 0) if v else 0
        if v and time + took <= ceiling:
            time += took
            used.add(v)
            out.append({"video": v, "concepts": [cid], "role": "optional", "extra": True})
    return out


def untaught(concepts: list[dict[str, Any]], items: list[dict[str, Any]],
             rows: dict[str, list[dict[str, Any]]]) -> dict[str, list[str]]:
    """What the chosen items leave for a note: {concept: its skills no item about it teaches} ([] for a concept without
    skills that has no item). The lecturer's own part teaches all of its concepts; a concept that did not fit in the
    time is here with all of its skills."""
    taught = _taught(rows, concepts)
    chosen = [it for it in items if it.get("video") and it["role"] != "alternative"]
    lectured = {c for it in items if it.get("lecture") for c in it["concepts"]}
    out = {}
    for c in concepts:
        if not c.get("in_scope", True) or c["id"] in lectured:
            continue
        have = {s for it in chosen if c["id"] in it["concepts"] for s in taught.get(it["video"], {}).get(c["id"], ())}
        left = [s for s in c.get("skills") or [""] if s not in have]
        if left:
            out[c["id"]] = [s for s in left if s]
    return out


# ------------------------------------------------------------------ order and days
def study_order(concepts: list[dict[str, Any]]) -> list[str]:
    """The concepts in the order to study them: what the lecturer announced first (each after what it needs), then the
    others in the course's order, the extras last."""
    by_id = {c["id"]: c for c in concepts}
    out: list[str] = []

    def add(cid: str, above: tuple[str, ...] = ()) -> None:
        if cid in out or cid in above or cid not in by_id:
            return
        for n in by_id[cid].get("needs") or []:
            add(n, (*above, cid))
        out.append(cid)

    for c in sorted((c for c in concepts if c.get("likely")), key=lambda c: c["likely"]):
        add(c["id"])
    for scoped in (True, False):
        for c in concepts:
            if c.get("in_scope", True) is scoped or (scoped and c.get("in_scope", True)):
                add(c["id"])
    return out


def _place(it: dict[str, Any], at: dict[str, int]) -> int:
    return min((at.get(c, len(at)) for c in it["concepts"]), default=len(at))


def in_order(items: list[dict[str, Any]], order: list[str]) -> list[dict[str, Any]]:
    """The items numbered in the order to study: by their earliest concept, the lecturer's own explanation before the
    first video about what it explains, the optional ones of other topics last. The backups ("Didn't get it? Try this") come after them all, each
    with the number of the one it stands in for: shown under that one, they leave no hole in 1, 2, 3 …"""
    at = {cid: i for i, cid in enumerate(order)}
    main = [it for it in items if it["role"] != "alternative" and "lecture" not in it]
    main.sort(key=lambda it: (it["role"] == "optional" and bool(it.get("extra")), _place(it, at)))
    for lec in sorted((it for it in items if "lecture" in it), key=lambda it: _place(it, at), reverse=True):
        # at its earliest concept's place, or before an earlier video about one of its concepts (a practice video of
        # its later concept does not pull it down the list)
        i = min((i for i, it in enumerate(main) if set(it["concepts"]) & set(lec["concepts"])
                 or _place(it, at) >= _place(lec, at)), default=len(main))
        main.insert(i, lec)
    out = [{**it, "n": n, "alternative_to": None} for n, it in enumerate(main, 1)]
    numbers = {it["video"]: it["n"] for it in out if it.get("video")}
    backups = sorted((b for b in items if b["role"] == "alternative" and b.get("backup_of") in numbers),
                     key=lambda b: numbers[b["backup_of"]])
    return out + [{**b, "n": n, "alternative_to": numbers[b["backup_of"]]} for n, b in enumerate(backups, len(out) + 1)]


def study_days(items: list[dict[str, Any]], today: dt.date, deadline: str = "") -> list[dict[str, Any]]:
    """The items over the days from today to the day before the deadline (the exam's day), in their order, about
    DAY_MINUTES a day (more when there are too few days): [{"day", "date", "items", "minutes"}]. The exam day itself
    stays free. Without an exam: DAY_MINUTES a day, at most a week."""
    todo = [it for it in items if it["role"] in ("required", "prerequisite")]
    total = sum(it["minutes"] for it in todo)
    try:
        days = (dt.date.fromisoformat(deadline[:10]) - today).days
    except ValueError:
        days = 7
    if days <= 0 or not todo:
        return []
    days = max(1, min(days, -(-total // DAY_MINUTES)))
    out: list[dict[str, Any]] = [{"items": [], "minutes": 0}]
    left = total
    for it in todo:
        day, rest = out[-1], days - len(out) + 1
        if day["items"] and rest > 1 and day["minutes"] + it["minutes"] / 2 > (left + day["minutes"]) / rest:
            day = {"items": [], "minutes": 0}
            out.append(day)
        day["items"].append(it["n"])
        day["minutes"] += it["minutes"]
        left -= it["minutes"]
    for i, d in enumerate(out):
        when = today + dt.timedelta(days=i)
        d.update(date=when.isoformat(), day=f"{when:%a} {when.day} {when:%b}")
    return out


def with_proofs(segs: list[list[float]], times: Iterable[float], dur: float) -> list[list[float]]:
    """The parts to watch, stretched (or one more added) so that every moment a skill was seen being taught is inside."""
    out = [list(s) for s in segs]
    for at in sorted(times):
        if any(a <= at <= b for a, b in out):
            continue
        near = min(out, key=lambda s: min(abs(s[0] - at), abs(s[1] - at)), default=None)
        a, b = max(0.0, at - 20), at + 60 if not dur else min(dur, at + 60)
        if near is not None and min(abs(near[0] - at), abs(near[1] - at)) <= NEAR_S:
            near[0], near[1] = min(near[0], a), max(near[1], b)
        else:
            out.append([a, min(dur, at + 90) if dur else at + 90])
        out.sort()
    merged: list[list[float]] = []
    for a, b in sorted(out):
        if merged and a <= merged[-1][1] + 30:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def _get(x: Any, key: str, default: Any = None) -> Any:
    return x.get(key, default) if isinstance(x, dict) else getattr(x, key, default)


def opening(at: float, dur: float = 0.0, chapters: Iterable[Any] = (), cues: Iterable[Any] = ()) -> float:
    """Where to start watching a part of a video that is about something from ``at`` on, so the student hears what it
    needs first: 0:00 for a short video (SHORT_VIDEO_S) or a part near the beginning (TOP_S); else the start of the
    chapter it is in, when that begins at most CHAPTER_BACK_S earlier; else about VIDEO_LEAD_S earlier, where a
    sentence starts (``cues``: the captions' lines, {"start", "end", "text"}; a line after one ending in . ? ! or after
    a pause), never in the middle of a caption line. ``chapters`` and ``cues``: dicts or videos.py's objects."""
    at = max(0.0, float(at or 0))
    if at <= TOP_S or (dur and dur <= SHORT_VIDEO_S):
        return 0.0
    ch = max((c for c in chapters if float(_get(c, "start", 0) or 0) <= at + 1), default=None,
             key=lambda c: float(_get(c, "start", 0) or 0))
    if ch is not None and at - float(_get(ch, "start", 0) or 0) <= CHAPTER_BACK_S:
        return max(0.0, float(_get(ch, "start", 0) or 0))
    want = max(0.0, at - VIDEO_LEAD_S)
    lines = sorted(((float(_get(c, "start", 0) or 0), float(_get(c, "end", 0) or 0), str(_get(c, "text", "") or ""))
                    for c in cues), key=lambda c: c[0])
    if not lines:
        return want
    starts = [i for i in range(1, len(lines)) if at - 2 * VIDEO_LEAD_S <= lines[i][0] <= at - 15
              and (re.search(r"[.?!][\"')\]]*\s*$", lines[i - 1][2]) or lines[i][0] - lines[i - 1][1] >= SENTENCE_PAUSE_S)]
    if starts:                                    # the sentence start nearest to the lead-in
        return lines[min(starts, key=lambda i: abs(lines[i][0] - want))][0]
    return max((s for s, _, _ in lines if s <= want), default=want)      # at least a caption line's start


def openings(segs: list[list[float]], dur: float = 0.0, chapters: Iterable[Any] = (),
             cues: Iterable[Any] = ()) -> list[list[float]]:
    """The parts to watch, each starting where it can be followed (opening), parts that then meet joined."""
    chapters, cues = list(chapters), list(cues)
    out = sorted([opening(a, dur, chapters, cues), b] for a, b in segs)
    merged: list[list[float]] = []
    for a, b in out:
        if merged and a <= merged[-1][1] + 30:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


# ------------------------------------------------------------------ the plan's words
# how the app works inside: not in a text for the student (the page has its one "How was this checked?" link). Phrases,
# not bare words: a subspace is checked too, an angle has a supplement and a gene a transcript. (plans.js has _READ's)
_READ = (r"\b(?:captions?|subtitles?)\b|\baltyazı\w*|\bwritten supplements?\b|\bsee the supplements?\b(?! (?:of|angle))"
         r"|\b(?:video|lecture|recording)(?:['’]s)? (?:transcript|excerpt)s?\b"
         r"|\b(?:transcript|excerpt)s? (?:of|from) the (?:video|lecture|recording)\b"
         r"|\b(?:transcript|excerpt)s? (?:(?:does|do|did)(?:n['’]t| not)|never|only) (?:show|say|mention|cover)"
         r"|\b(?:shown|said|seen|heard|mentioned|covered|visible|checked) (?:in|through|by) the (?:transcript|excerpt)s?\b"
         r"|\b(?:transcript|excerpt)s? (?:(?:was|is|were|are|gets?) (?:cut|truncated)|(?:ends?|stops?) (?:before|here|early))\b"
         r"|\b(?:alıntı|transkript)\w* (?:\w+ )?(?:görün|gösteril|geçmi|kesil|yok\b)")
INSIDE = re.compile(_READ + r"|\b(?:listed|missing) skills?\b|\bskills? (?:is|are|was|were) (?:not )?(?:covered|listed|seen|missing|checked)\b"
                    r"|\b(?:cover|teach|show)(?:s|es|ed)? (?:(?:all|most|some|none) )?(?:of )?(?:the|its|these) skills?\b"
                    r"|\b(?:videos?|plans?|items?|it|they) (?:was|were|has been|have been) checked\b"
                    r"|\bchecked (?:against|by|with) (?:your (?:course|slides|lectures)|the (?:ai|app))\b"
                    r"|\b(?:listelenen|eksik|tüm) beceri|\bbeceri\w* (?:kapsa|öğret|gösteril|eksik)|\bek açıklama(?:lar)?(?:da|ya|a)\b"
                    r"|\b(?:video|plan)\w* (?:\w+ ){0,2}kontrol edil(?:di|miş)", re.I)
OF_CAPTIONS = re.compile(_READ, re.I)          # a "mistake" or a remark about the text that was read, not the video
_END = re.compile(r"(?<=[.!?])\s+")


def plain(text: Any) -> str:
    """``text`` without its sentences about how the app works inside."""
    return " ".join(s for s in _END.split(" ".join(str(text or "").split())) if s and not INSIDE.search(s))


def plain_note(text: Any) -> str:
    """A note's Markdown without its sentences about captions and the like; its lines and formulas stay."""
    lines = [" ".join(s for s in _END.split(line) if not OF_CAPTIONS.search(s)) if OF_CAPTIONS.search(line) else line
             for line in str(text or "").strip().split("\n")]
    return "\n".join(lines).strip()


def shorten(text: str, words: int) -> str:
    """At most ``words`` words of ``text``: its whole sentences that fit, else its start (no formula cut open)."""
    if len(text.split()) <= words:
        return text
    out: list[str] = []
    for s in _END.split(text):
        if len(" ".join([*out, s]).split()) > words:
            break
        out.append(s)
    if out:
        return " ".join(out)
    cut = " ".join(text.split()[:words])
    if cut.count("$") % 2:
        cut = cut[:cut.rindex("$")]
    stop = max(cut.rfind(x) for x in (",", ";", ":"))
    return (cut[:stop] if stop > len(cut) / 2 else cut).rstrip(" ,;:.") + "…"


def line_for(text: Any, skills: list[str], name: str = "") -> str:
    """An item's one line: the AI's, when it is about the student and short enough to keep, else made of the first
    things the item teaches."""
    said = plain(text)
    if said:
        return shorten(said, LINE_WORDS)
    out = ""
    for s in skills or [name]:
        more = f"{out}, {s}" if out else s
        if out and len(more.split()) > LINE_WORDS:
            break
        out = more
    out = shorten(out, LINE_WORDS)
    return out[:1].upper() + out[1:] + ("." if out and out[-1] not in ".…!?" else "")
