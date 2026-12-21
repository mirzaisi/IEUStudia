"""A course's own content on IEULearn: learning outcomes, weekly topics, grading, the weekly unit plan with
its materials (slides, PDFs, PowerPoints) and the announcements.

All of it is server-rendered HTML: the course page and three panels it loads lazily
(``/student/courses/<id>/overview/unit-plan``, ``…/announcements``). Read-only. The grades and statistics tabs
are read the same way, with GET only: never their tracking pings.
"""

from __future__ import annotations

import dataclasses as dc
import datetime as dt
import hashlib
import html
import json
import logging
import re
from pathlib import Path
from typing import Any, Iterator, Optional

import requests

from .i18n import t
from .ieulearn import BASE, NeedLogin, _cls

log = logging.getLogger("studia")

_FOLD = str.maketrans("İIıŞşÇçĞğÜüÖö", "iiissccgguuoo")
# months by their names and short forms in Turkish and in English: IEULearn writes "23 Eyl - 29 Eyl" for a student
# whose IEULearn is in Turkish, and "23 Sep - 29 Sep" in English (its sign-in page is in English until you switch it)
MONTHS = {name: no for no, names in enumerate((
    "ocak oca january jan", "subat sub february feb", "mart mar march", "nisan nis april apr", "mayis may",
    "haziran haz june jun", "temmuz tem july jul", "agustos agu august aug", "eylul eyl september sept sep",
    "ekim eki october oct", "kasim kas november nov", "aralik ara december dec"), start=1) for name in names.split()}
_FULL = [name for name in MONTHS if len(name) > 4]
_DATE = re.compile(
    r"(?P<iy>\d{4})-(?P<im>\d{1,2})-(?P<id>\d{1,2})"                                  # 2026-09-23
    r"|\b(?P<na>\d{1,2})[./](?P<nb>\d{1,2})(?:[./](?P<ny>\d{4}|\d{2}))?\b"             # 23.09.2026, 9/23/2026, 23.09
    r"|\b(?P<dd>\d{1,2})\.?\s*(?P<dm>[^\W\d_]{3,})\.?(?:,?\s+(?P<dy>\d{4}))?"         # 23 Eyl, 23 Sep 2026
    r"|\b(?P<mm>[^\W\d_]{3,})\.?\s+(?P<md>\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(?P<my>\d{4}))?")   # Sep 23, Sep 23, 2026
_CLOCK = re.compile(r"\s*,?\s*(?:at\s+|saat\s+)?(\d{1,2})[:.](\d{2})(?::\d{2})?(?:\s*([AaPp])\.?[Mm]\.?)?")
_AT = re.compile(r"(?:\bsaat(?:i)?|\bat|@)\s*:?\s*$", re.I)      # what comes before a time: "saat 10.10", "at 10.10"
_undated: set[str] = set()          # courses whose unit plan had a subtitle without a date in it (said once in the log)


def _fold(word: str) -> str:
    """Turkish letters as plain ones, in lower case: "Şub" -> "sub", "NİSAN" -> "nisan", "Ağu" -> "agu"."""
    return word.translate(_FOLD).lower()


def month_of(word: str) -> Optional[int]:
    """A month from its name, its short form or a longer cut of it, in Turkish or English ("Eylül", "Eyl.", "Sept",
    "Agus"); None for any other word ("Hafta", "Week", "Marks")."""
    w = _fold(word.rstrip("."))
    if w in MONTHS:
        return MONTHS[w]
    return MONTHS.get(w[:3]) if len(w) > 3 and any(full.startswith(w) for full in _FULL) else None


def _in_term(month: int, year: int, semester: int) -> int:
    """The calendar year of a month in a term's academic year: fall (semester 1) runs from August of ``year`` to
    February; spring and summer are in ``year`` + 1."""
    return year + (1 if semester != 1 or month < 8 else 0)


def _date_of(m: re.Match, year: int, semester: int, us: bool = False) -> Optional[dt.date]:
    """The date one match of _DATE stands for (None when it is no date: "Hafta 1"). ``us``: a date in numbers is
    month first (9/23/2026, as English IEULearn may write it next to an AM/PM time); day first otherwise, unless the
    second number can't be a month in a date with a slash. With a dot it is day.month as written: "11.30" and "saat
    10.10" are times (Turkish writes them with a dot), not 30 November or 10 October."""
    g = m.groupdict()
    explicit: Optional[int] = None
    if g["iy"]:
        explicit, month, day = int(g["iy"]), int(g["im"]), int(g["id"])
    elif g["na"]:
        day, month = int(g["na"]), int(g["nb"])
        dot = m.group(0)[len(g["na"])] == "."
        if dot and not g["ny"] and _AT.search(m.string, max(0, m.start() - 10), m.start()):
            return None
        if (us and day <= 12) or (month > 12 and not dot):
            day, month = month, day
        if g["ny"]:
            explicit = int(g["ny"]) + (2000 if len(g["ny"]) == 2 else 0)
    elif g["dd"]:
        day, month = int(g["dd"]), month_of(g["dm"]) or 0
        explicit = int(g["dy"]) if g["dy"] else None
    else:
        day, month = int(g["md"]), month_of(g["mm"]) or 0
        explicit = int(g["my"]) if g["my"] else None
    if not 1 <= month <= 12:
        return None
    try:
        return dt.date(explicit or _in_term(month, year, semester), month, day)
    except ValueError:
        return None


def find_dates(text: str, year: int, semester: int) -> list[dt.date]:
    """The dates in a text, in order: "21 Eyl - 27 Eyl", "21 Sep - 27 Sep", "Sep 21 - Sep 27", "21.09.2026 -
    27.09.2026", "2026-09-21". A date without its year is in the course's term (see _in_term)."""
    return [d for d in (_date_of(m, year, semester) for m in _DATE.finditer(text or "")) if d]


def posted_when(text: str, today: Optional[dt.date] = None) -> Optional[dt.datetime]:
    """When an announcement was posted, from its card: "19.10.2026 15:53" (IEULearn in Turkish), and as another
    language may write it: "10/19/2026 3:53 PM", "19 Oct 2026 15:53", "Oct 19, 2026, 3:53 PM", "2026-10-19 15:53".
    Without a time it is the start of that day; without a year, the last such day up to today."""
    today = today or dt.date.today()
    us = bool(re.search(r"\d\s*[AaPp]\.?[Mm]\b", text or ""))
    for m in _DATE.finditer(text or ""):
        day = _date_of(m, today.year, 1, us)
        if day is None:
            continue
        if not any(m.group(k) for k in ("iy", "ny", "dy", "my")):              # no year written
            try:
                day = day.replace(year=today.year)
                if day > today:
                    day = day.replace(year=today.year - 1)
            except ValueError:                                                 # 29 February
                continue
        c = _CLOCK.match(text, m.end())
        hour, minute = (int(c.group(1)), int(c.group(2))) if c else (0, 0)
        if c and c.group(3):
            hour = hour % 12 + (12 if c.group(3).lower() == "p" else 0)
        try:
            return dt.datetime(day.year, day.month, day.day, hour, minute)
        except ValueError:
            continue
    return None


@dc.dataclass
class Outcome:
    no: int
    text: str


@dc.dataclass
class WeekTopic:
    no: int
    topic: str


@dc.dataclass
class GradeItem:
    name: str
    count: int
    weight: float          # percent of the final grade


@dc.dataclass
class Overview:
    description: str = ""
    outcomes: list[Outcome] = dc.field(default_factory=list)
    weeks: list[WeekTopic] = dc.field(default_factory=list)
    grading: list[GradeItem] = dc.field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return dc.asdict(self)

    @staticmethod
    def from_json(d: dict[str, Any]) -> "Overview":
        return Overview(d.get("description", ""), [Outcome(**o) for o in d.get("outcomes", [])],
                        [WeekTopic(**w) for w in d.get("weeks", [])], [GradeItem(**g) for g in d.get("grading", [])])


@dc.dataclass
class Resource:
    id: str
    title: str
    file_name: str = ""
    kind: str = ""           # pdf | presentation | document | link | …
    ext: str = ""
    url: str = ""
    download_url: str = ""


@dc.dataclass
class Assignment:
    """An assignment of IEULearn's assignment tool: in the weekly plan (the day it is due, ticked once it is done) and
    in the course's assignments panel (the day and time it is due, and its state)."""
    id: str
    title: str
    due: str = ""            # "2026-11-04T15:40" (the time IEULearn gives), "2026-11-04" (the day only) or ""
    state: str = ""          # IEULearn's group: pending, submitted, graded, … ("" from the weekly plan)
    done: bool = False       # sent: IEULearn says so (or ticks it in the weekly plan)
    url: str = ""            # where it opens on IEULearn
    unit_id: str = ""        # the weekly plan's unit it is in ("" when only the assignments panel lists it)


@dc.dataclass
class Unit:
    id: str
    position: int
    title: str
    start: Optional[dt.date] = None
    end: Optional[dt.date] = None
    readings: str = ""
    resources: list[Resource] = dc.field(default_factory=list)
    assignments: list[Assignment] = dc.field(default_factory=list)    # (not files: never counted as such)


@dc.dataclass
class Announcement:
    id: str
    title: str
    author: str
    posted_at: Optional[dt.datetime]
    body: str
    files: list[Resource] = dc.field(default_factory=list)     # its attached files (Library keeps them as course files)


def _text(fragment: str) -> str:
    """HTML fragment -> plain text with paragraph breaks."""
    s = re.sub(r"(?i)<br\s*/?>", "\n", fragment or "")
    s = re.sub(r"(?i)</(p|div|li|h\d|tr)>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    s = re.sub(r"[ \t ]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", "\n".join(line.strip() for line in s.splitlines()))
    return s.strip()


def _inner(page: str, cls: str) -> str:
    m = re.search(rf'class="{re.escape(cls)}"[^>]*>(.*?)</', page, re.S)
    return _text(m.group(1)) if m else ""


def parse_overview(page: str) -> Overview:
    ov = Overview()
    m = re.search(r'class="ov-intro-lo-list"[^>]*>(.*?)</ol>', page, re.S)
    if m:
        for no, text in re.findall(r'class="ov-intro-lo-no"[^>]*>\s*(\d+)\.?\s*</span>\s*'
                                   r'<span class="ov-intro-lo-text"[^>]*>(.*?)</span>', m.group(1), re.S):
            ov.outcomes.append(Outcome(int(no), _text(text)))
    for no, topic in re.findall(r'class="ov-ects-week-no"[^>]*>\s*(\d+)\s*</span>\s*'
                                r'<span class="ov-ects-week-topic"[^>]*>(.*?)</span>', page, re.S):
        if not any(w.no == int(no) for w in ov.weeks):
            ov.weeks.append(WeekTopic(int(no), _text(topic)))
    for item in re.findall(r'<li class="ov-ects-assess-item"[^>]*>(.*?)</li>', page, re.S):
        name = _inner(item, "ov-ects-assess-name")
        count = re.search(r'class="ov-ects-assess-count"[^>]*>\s*(\d+)', item)
        pct = re.search(r'class="ov-ects-assess-pct"[^>]*>\s*([\d.,]+)\s*%', item)
        if name:
            ov.grading.append(GradeItem(name, int(count.group(1)) if count else 1,
                                        float(pct.group(1).replace(",", ".")) if pct else 0.0))
    d = re.search(r'class="ov-intro-paragraph"[^>]*>(.*?)</p>', page, re.S)
    ov.description = _text(d.group(1)) if d else ""
    return ov


def term_year(course_title: str) -> tuple[int, int]:
    """``"2026-1 MATH 240 …"`` -> (2026, 1): academic year 2026-27, first (fall) semester."""
    m = re.match(r"\s*(\d{4})-(\d)", course_title or "")
    if m:
        return int(m.group(1)), int(m.group(2))
    today = dt.date.today()
    return (today.year if today.month >= 8 else today.year - 1), (1 if today.month >= 8 or today.month == 1 else 2)


# a unit of the weekly plan, and an announcement's card: their attributes in any order, with other classes beside
# their own (a small change of IEULearn's markup is read as before, not said as a change)
_UNIT_OPEN = re.compile(rf'(?=<article\b(?=[^>]*{_cls("curriculum-item")}))')
_ANN_CARD = re.compile(rf'<article\b(?=[^>]*{_cls("ov-ann-card")})[^>]*>(.*?)</article>', re.S)


def parse_unit_plan(page: str, course_title: str = "") -> list[Unit]:
    year, sem = term_year(course_title)
    units: list[Unit] = []
    blocks = _UNIT_OPEN.split(page)
    for block in blocks:
        head = re.match(r'<article\b[^>]*?\bdata-item-id="(\d+)"', block)
        if not head:
            continue
        title = re.search(r'class="ovup-title-text"[^>]*title="([^"]*)"', block)
        title = html.unescape(title.group(1)).strip() if title else _inner(block, "item-title")
        sub = re.search(r'class="item-subtitle"[^>]*>(.*?)</div>', block, re.S)
        start = end = None
        if sub:
            words = _text(sub.group(1))
            dates = find_dates(words, year, sem)
            start = dates[0] if dates else None
            end = dates[1] if len(dates) > 1 else None
            if start and end and end < start:          # a unit across New Year
                end = end.replace(year=end.year + 1)
            if words and start is None and course_title not in _undated:
                _undated.add(course_title)             # the weeks then come from numbered titles only: said, once
                log.warning("A unit of %s has no date IEUStudia can read: %r", course_title[:40], words[:60])
        desc = re.search(r'class="ovup-syl-desc-body"[^>]*>(.*?)</div>', block, re.S)
        unit = Unit(head.group(1), len(units), title, start, end, _text(desc.group(1)) if desc else "")
        unit.assignments = _plan_assignments(block, unit.id, year, sem)
        for raw in re.findall(r'data-rv-payload="([^"]+)"', block):
            try:
                p = json.loads(html.unescape(raw))
            except ValueError:
                continue
            if not p.get("id"):
                continue
            unit.resources.append(Resource(str(p["id"]), str(p.get("title") or p.get("file_name") or ""),
                                           str(p.get("file_name") or ""), str(p.get("type") or ""),
                                           str(p.get("file_ext") or "").lower(), str(p.get("url") or ""),
                                           str(p.get("download_url") or "")))
        units.append(unit)
    return units


def date_matches(text: str) -> Iterator[re.Match]:
    """_DATE's matches in ``text``, each place tried: in "Son teslim 04 Kas" the word before the day ("teslim 04", read
    as month and day) would otherwise take the day away from "04 Kas"."""
    pos = 0
    while True:
        m = _DATE.search(text or "", pos)
        if m is None:
            return
        yield m
        pos = m.start() + 1


def _due(text: str, year: int, semester: int) -> str:
    """When an assignment is due, from IEULearn's words for it: "Son teslim: 21 Eki" (the weekly plan: the day only),
    "Son teslim 04 Kas 2026, 15:40", "04.11.2026 15:40", "11/04/2026 3:40 PM" (the assignments panel). "" if none."""
    text = text or ""
    us = bool(re.search(r"\d\s*[AaPp]\.?[Mm]\b", text))
    for m in date_matches(text):
        day = _date_of(m, year, semester, us)
        if day is None:
            continue
        c = _CLOCK.match(text, m.end())
        if c:
            hour, minute = int(c.group(1)), int(c.group(2))
            if c.group(3):
                hour = hour % 12 + (12 if c.group(3).lower() == "p" else 0)
            if hour < 24 and minute < 60:
                return f"{day.isoformat()}T{hour:02d}:{minute:02d}"
        return day.isoformat()
    return ""


def _attr(tag: str, name: str) -> str:
    m = re.search(rf'\b{re.escape(name)}\s*=\s*"([^"]*)"', tag or "")
    return html.unescape(m.group(1)).strip() if m else ""


_PLAN_ASG = re.compile(r'(?is)<li\b([^>]*\bdata-syl-kind="assignment"[^>]*)>(.*?)</li>')


def _plan_assignments(block: str, unit_id: str, year: int, semester: int) -> list[Assignment]:
    """A unit's assignments in the weekly plan: <li data-syl-kind="assignment" data-syl-id="2838"> with its name, "Son
    teslim: 04 Kas" and, once it is sent, IEULearn's tick (is-sim-done)."""
    out = []
    for attrs, body in _PLAN_ASG.findall(block or ""):
        aid = _attr(attrs, "data-syl-id")
        if not aid:
            continue
        name = re.search(r'class="ovup-syl-item-name"[^>]*>(.*?)</span>', body, re.S)
        title = _attr(name.group(0), "title") if name else ""
        desc = re.search(r'class="ovup-syl-item-desc"[^>]*>(.*?)</span>', body, re.S)
        link = re.search(r'<a\b[^>]*\bclass="ovup-syl-item"[^>]*>', body)
        out.append(Assignment(aid, title or (_text(name.group(1)) if name else ""),
                              _due(_text(desc.group(1)) if desc else "", year, semester), "",
                              "is-sim-done" in _attr(attrs, "class").split(),
                              _attr(link.group(0), "href") if link else "", unit_id))
    return out


_ASG_CARD = re.compile(r'(?is)<article\b([^>]*\bclass="[^"]*\bsa-card\b[^"]*"[^>]*)>(.*?)</article>')
_ASG_ROW = re.compile(r'(?is)<tr\b[^>]*>(.*?)</tr>')
# its state, as the panel groups it: these are sent (one sent back for a revision is not)
DONE_STATES = {"submitted", "graded", "late", "approved", "returned", "done", "completed"}


def parse_assignments(page: str, course_title: str = "") -> list[Assignment]:
    """The course's assignments panel (/student/courses/<id>/overview/assignments): a card for each assignment
    (article.sa-card, data-sa-id, data-sa-group: pending, submitted, graded…) with "Son teslim 04 Kas 2026, 15:40",
    and the table of all of them (its due column "04.11.2026 15:40", "Gönderdi"/"Gönderilmedi")."""
    year, sem = term_year(course_title)
    rows: dict[str, tuple[str, Optional[bool]]] = {}           # id → (due, sent: the table's pill)
    for row in _ASG_ROW.findall(page or ""):
        link = re.search(r'href="[^"]*/student/assignments?/(\d+)[/"?#]', row)
        cells = [_text(c) for c in re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", row)]
        if not link or len(cells) < 3:
            continue
        pill = re.search(r'sa-submit-pill[^"]*\bis-(yes|no)\b', row)
        rows[link.group(1)] = (_due(cells[2], year, sem), (pill.group(1) == "yes") if pill else None)
    out = []
    for attrs, body in _ASG_CARD.findall(page or ""):
        aid = _attr(attrs, "data-sa-id")
        if not aid:
            continue
        group = _attr(attrs, "data-sa-group").lower()
        title = _attr(body, "data-sa-title")
        if not title:
            name = re.search(r'class="st-assign-title"[^>]*>(.*?)</span>\s*<span class="st-assign-meta', body, re.S)
            inner = re.sub(r'<span class="st-assign-group".*?</span>', "", name.group(1), flags=re.S) if name else ""
            title = _text(inner)
        due, sent = rows.get(aid, ("", None))
        if not due:          # the card's line: "<course> · Son teslim 04 Kas 2026, 15:40" (not the date it opens)
            meta = re.search(r'st-assign-meta-sep[^>]*>.*?</span>(.*?)</span>', body, re.S)
            line = _text(meta.group(1)) if meta else ""
            if line and not re.search(r"ba[sş]lama|start|open", line, re.I):
                due = _due(line, year, sem)
        chip = re.search(r'class="st-assign-chip\b([^"]*)"', body)
        done = (bool(sent) or group in DONE_STATES or bool(chip and "--done" in chip.group(1))) and group != "revision"
        out.append(Assignment(aid, title, due, group, done, f"{BASE}/student#assignments/{aid}"))
    return out


def assignments_problem(page: str, items: list[Assignment]) -> str:
    """What doesn't add up on a course's assignments panel ("" when it reads as IEUStudia knows it): no panel, cards
    or a count IEUStudia can't read, or assignments without the day they are due."""
    if 'class="sa-page' not in (page or ""):
        return "no assignments panel"
    cards = _count(page, r"\bdata-sa-id=")
    total = re.search(r'class="sa-stat-text"[^>]*>\s*<b>\s*(\d+)', page)
    said = max(cards, int(total.group(1)) if total else 0)
    if said > len(items):
        return f"{said} assignments on the page, {len(items)} read"
    if items and not any(a.due for a in items):
        return f"{len(items)} assignments without the day they are due"
    if not items and not total and "sa-empty" not in page:
        return "an assignments panel without assignments, a count or its empty note"
    return ""


# ------------------------------------------------------------------ the course's grades and progress
# The course page's "Notlarım" (my grades) and "İstatistik" (statistics) tabs, read with the course's other panels.
# Seen on the owner's account on 21 Dec 2026 (private notes): a table of every graded thing (type, status, date, a
# score such as "100 / 100", a percentage; filters Tümü / Ödevler / Sınavlar / SCORM / Forum / Manuel) and the overall
# progress with "x/y içerik tamamlandı" for each unit. Written against made-up pages of that shape: the readers go by
# a table's headers (any order, any missing) and by the words in a cell, not by class names.

@dc.dataclass
class GradeEntry:
    """One row of the grades tab."""
    id: str
    name: str
    kind: str = ""           # assignment | exam | scorm | forum | manual | "" (as the row's type says)
    status: str = ""         # IEULearn's words for its state ("Notlandı", "Bekliyor"), as written
    date: str = ""           # ISO day, or ""
    score: Optional[float] = None
    out_of: Optional[float] = None
    percent: Optional[float] = None    # 0-100: score / out_of, else the percentage column
    graded: bool = False


_KINDS = (("scorm", ("scorm",)), ("forum", ("forum",)), ("manual", ("manuel", "manual")),
          ("exam", ("sinav", "exam", "test", "quiz")), ("assignment", ("odev", "assignment", "homework")))
# a column by the words of its header (folded): the percentage, status, type and date before the score ("Puan
# Yüzdesi" is a percentage, "Not Durumu" a status, "Etkinlik Türü" a type, "Not Tarihi" a date), the name last.
# A word of 3 letters or fewer, or with a pattern in it, is a whole word ("tur\w*": "Tür", "Türü").
_COLUMNS = (("percent", ("yuzde", "percent", "%", "oran")), ("status", ("durum", "status", "state")),
            ("kind", (r"tur\w*", "tip", "type", "kategori", "category")), ("date", ("tarih", "date", "teslim", "due")),
            ("score", ("puan", "not", "score", "grade", "point", "mark")),
            ("name", ("etkinlik", "aktivite", "activity", "item", "ad", "baslik", "name", "title", "icerik")))
_SCORE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*/\s*(\d+(?:[.,]\d+)?)\s*$")
_PCT = re.compile(r"%\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*%")
_NUMBER = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*$")
_PENDING = re.compile(r"bekl|pending|waiting|not graded|ungraded|notlanmad|degerlendirilmedi")
_STATUS = re.compile(r"notland|puanland|degerlendir|bekl|gonder|teslim|graded|pending|submitted|waiting|not graded|"
                     r"missing|late|gecik|tamam")


def _num_of(s: str) -> Optional[float]:
    try:
        return float(s.replace(",", "."))
    except (TypeError, ValueError):
        return None


def _kind_of(text: str) -> str:
    w = _fold(text or "")
    return next((k for k, words in _KINDS if any(x in w for x in words)), "")


def _column(header: str) -> str:
    w = _fold(header or "")
    for col, words in _COLUMNS:
        if any((x in w) if x == "%" or (len(x) > 3 and x.isalpha()) else re.search(rf"\b{x}\b", w) for x in words):
            return col
    return ""


def _cells(row: str) -> list[str]:
    return [_text(c) for c in re.findall(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>", row)]


def parse_grades(page: str, course_title: str = "") -> list[GradeEntry]:
    """The grades tab's table: a row for each graded thing (its name, type, status, date, "100 / 100", "%100").
    Columns are found by their headers; a table without them by what a cell holds (a score "x / y", a percentage, a
    date, a type's word). A row without a name, or with nothing but a name, is no grade."""
    year, sem = term_year(course_title)
    out: list[GradeEntry] = []
    for table in re.findall(r"(?is)<table\b[^>]*>(.*?)</table>", page or ""):
        rows = re.findall(r"(?is)<tr\b([^>]*)>(.*?)</tr>", table)
        cols: dict[int, str] = {}
        for attrs, body in rows:
            if re.search(r"(?i)<th\b", body):
                cols = {i: c for i, c in enumerate(_column(h) for h in _cells(body)) if c}
                break
        for attrs, body in rows:
            if re.search(r"(?i)<th\b", body) and not re.search(r"(?i)<td\b", body):
                continue
            cells = _cells(body)
            if len(cells) < 2:
                continue
            got: dict[str, str] = {}
            for i, cell in enumerate(cells):
                col = cols.get(i, "")
                if not col:                 # no header for it: by what it holds (the first words are its name)
                    f = _fold(cell)
                    col = ("score" if _SCORE.match(cell) else "percent" if _PCT.search(cell) and len(cell) < 12
                           else "date" if find_dates(cell, year, sem) and len(cell) < 24
                           else "name" if "name" not in got and not _NUMBER.match(cell) and cell not in ("-", "\u2013", "\u2014")
                           else "kind" if _kind_of(cell) and len(cell) < 20
                           else "status" if _STATUS.search(f) and len(cell) < 30 else "")
                if col and cell and col not in got:
                    got[col] = cell
            name = got.get("name", "")
            if not name or len(got) < 2:
                continue
            e = GradeEntry("", name[:120])
            link = re.search(r'/student/(?:assignments?|exams?|quiz(?:zes)?|scorms?)/(\d+)', body)
            rid = _attr(f"<x {attrs}>", "data-id") or _attr(f"<x {attrs}>", "data-item-id")
            e.id = (link.group(1) if link else "") or rid or hashlib.sha1(name.encode("utf-8")).hexdigest()[:12]
            hint = " ".join(_attr(f"<x {attrs}>", a) for a in ("data-type", "data-kind", "data-filter", "data-category"))
            e.kind = _kind_of(got.get("kind", "")) or _kind_of(hint)
            e.status = got.get("status", "")[:40]
            dates = find_dates(got.get("date", ""), year, sem)
            e.date = dates[0].isoformat() if dates else ""
            sc = got.get("score", "")
            m = _SCORE.match(sc)
            if m:
                e.score, e.out_of = _num_of(m.group(1)), _num_of(m.group(2))
            elif _NUMBER.match(sc):
                e.score = _num_of(sc)
            pm = _PCT.search(got.get("percent", "")) or (_PCT.search(sc) if not m else None)
            if e.score is not None and e.out_of:
                e.percent = round(100 * e.score / e.out_of, 2)
            elif pm:
                e.percent = _num_of(pm.group(1) or pm.group(2))
            elif e.score is not None and "percent" not in got and e.score <= 100:
                e.percent = e.score             # a bare score with no "out of": out of 100
            if e.percent is not None:
                e.percent = max(0.0, min(100.0, e.percent))
            e.graded = e.percent is not None and not _PENDING.search(_fold(e.status))
            out.append(e)
    return out


def _empty_grades_table(page: str) -> bool:
    """A grades table with nothing in it: its headers name a grade's columns (a name and a score, percentage or
    status) and no row has cells of a grade (a "Henüz not yok" row across the table is no grade). Any other table, a
    word such as "empty" in the page's styles or scripts, or a page without a table is not an empty grades tab."""
    for table in re.findall(r"(?is)<table\b[^>]*>(.*?)</table>", page or ""):
        rows = re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", table)
        if any(len(re.findall(r"(?i)<td\b", r)) > 1 for r in rows):
            continue
        head = next((r for r in rows if re.search(r"(?i)<th\b", r)), "")
        cols = {_column(h) for h in _cells(head)}
        if "name" in cols and cols & {"score", "percent", "status"}:
            return True
    return False


def grades_problem(page: str, items: list[GradeEntry]) -> str:
    """What doesn't add up on the grades tab ("" when it reads, or is a grades table with no rows yet): no grades
    table, or rows not read. Anything not "" is None for the sync, which keeps the grades read before."""
    rows = sum(len(re.findall(r"(?i)<td\b", r)) > 1 for r in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", page or ""))
    if not rows:
        return "" if _empty_grades_table(page) else "no grades table"
    if not items:
        return f"{rows} rows on the grades tab, none read"
    return ""


@dc.dataclass
class UnitProgress:
    title: str
    done: int
    of: int
    id: str = ""


@dc.dataclass
class Progress:
    overall: Optional[float] = None          # percent, as IEULearn says it
    units: list[UnitProgress] = dc.field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return dc.asdict(self)


_PCT_AFTER = r"\D{0,40}?(?:%\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*%)"
# the overall progress: by its own words first ("Genel İlerleme", "Overall progress"), else any progress with a %
_OVERALL = (re.compile(r"(?:genel ilerleme|genel tamamlanma|overall progress|overall completion|total progress|"
                       r"toplam ilerleme|overall|genel)" + _PCT_AFTER),
            re.compile(r"(?:ilerleme|progress|tamamlanma|completion)" + _PCT_AFTER))
_UNIT_DONE = re.compile(r"(\d+)\s*(?:/|of)\s*(\d+)\s*(?:icerik|content|items?|ogeler?|materyal|material|"
                        r"aktivite|activit)\w*"
                        r"|(?:icerik|content|items?|ogeler?|materyal|material)\w*\D{0,25}?(\d+)\s*(?:/|of)\s*(\d+)")
_UNIT_BLOCK = re.compile(r'(?is)<(li|div|article|section|tr)\b([^>]*\bdata-(?:unit|item|curriculum)-id="([^"]+)"[^>]*)>')


def parse_statistics(page: str) -> Progress:
    """The statistics tab: the overall progress ("Genel İlerleme %72", "Overall progress 72%") and each unit's
    "x/y içerik tamamlandı" ("3 of 5 items completed"), with the unit's name from the line before it (or the same
    line) and its id when the block has one. A line about assignments ("Ödevler 2/4") is not a unit's."""
    # (a space after each inline element: "<span>Hafta 3</span><span>0/6 içerik</span>" is not "Hafta 30/6")
    text = _text(re.sub(r"(?i)</(span|b|strong|small|a|td|th|em|i|label)>", r" </\1>", page or ""))
    p = Progress()
    m = _OVERALL[0].search(_fold(text)) or _OVERALL[1].search(_fold(text))
    if m:
        p.overall = max(0.0, min(100.0, _num_of(m.group(1) or m.group(2)) or 0.0))
    ids: dict[str, str] = {}        # a unit's title (folded) -> its id, from blocks that carry one
    for tag in _UNIT_BLOCK.finditer(page or ""):
        rest = page[tag.end():tag.end() + 1500]
        title = re.search(r'(?is)<(?:h\d|span|div|b|strong|a|td)\b[^>]*>([^<]{2,})<', rest)
        if title:
            ids.setdefault(_fold(html.unescape(title.group(1)).strip()), tag.group(3))
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    for i, line in enumerate(lines):
        f = _fold(line)
        u = _UNIT_DONE.search(f)
        if not u:
            continue
        done, of = (int(u.group(1)), int(u.group(2))) if u.group(1) else (int(u.group(3)), int(u.group(4)))
        if of <= 0 or done > of:
            continue
        before = line[:u.start()].strip(" :·-–|")
        title = before if len(before) > 2 and not re.fullmatch(r"[\d\s/%.,]+", before) else ""
        j = i - 1
        while not title and j >= 0:
            cand = lines[j]
            if not _UNIT_DONE.search(_fold(cand)) and not re.fullmatch(r"[%\d\s/.,]+", cand) and len(cand) > 2:
                title = cand
            j -= 1
            if i - j > 3:
                break
        title = title[:120]
        p.units.append(UnitProgress(title, done, of, ids.get(_fold(title), "")))
    return p


def statistics_problem(page: str, p: Progress) -> str:
    if p.overall is None and not p.units:
        return "no overall progress or units' counts on the statistics tab"
    return ""


_LINK = re.compile(r'(?is)<a\b[^>]*?\bhref\s*=\s*"(https?://[^"]+)"[^>]*>(.*?)</a>')


def _keep_links(fragment: str) -> str:
    """An announcement's links with their addresses, which plain text would lose: "<a href=U>T</a>" → "T (U)", or
    U alone where T is the address, so a Teams link or an attached file (a.ov-ann-file) still opens."""
    def one(m: re.Match) -> str:
        url, inner = m.group(1), m.group(2)
        text = _text(inner)
        return inner if html.unescape(url) in text else f"{inner} ({url})" if text else url
    return _LINK.sub(one, fragment or "")


_ANN_FILE = re.compile(r'(?is)<a\b([^>]*\bclass="[^"]*\bov-ann-file\b[^"]*"[^>]*)>(.*?)</a>')


def _attachments(fragment: str) -> list[Resource]:
    """An announcement's attached files (a.ov-ann-file: "Quiz1 - Solutions.pdf", 142 KB), each with its link (it
    needs the IEULearn session, as a weekly plan's files do)."""
    out: list[Resource] = []
    for attrs, inner in _ANN_FILE.findall(fragment or ""):
        href = re.search(r'\bhref\s*=\s*"([^"]+)"', attrs)
        if not href:
            continue
        url = html.unescape(href.group(1)).strip()
        name = re.search(r'class="ov-ann-file-name"[^>]*>(.*?)</span>', inner, re.S)
        title = re.search(r'\btitle\s*=\s*"([^"]*)"', attrs)
        file_name = (_text(name.group(1)) if name else "") or (html.unescape(title.group(1)).strip() if title else "")
        file_name = file_name or url.rstrip("/").rsplit("/", 1)[-1]
        stem, dot, ext = file_name.rpartition(".")
        ext = ext.lower() if dot and stem and len(ext) <= 8 and ext.isalnum() else ""
        out.append(Resource("", stem if ext else file_name, file_name, "announcement", ext, url, url))
    return out


def parse_announcements(page: str) -> list[Announcement]:
    out: list[Announcement] = []
    for card in _ANN_CARD.findall(page):
        title = re.search(r'class="ov-ann-card-title"[^>]*>(.*?)</h4>', card, re.S)
        title_text = _text(re.sub(r'<span class="ov-badge-new".*?</span>', "", title.group(1), flags=re.S)) if title else ""
        meta = re.search(r'class="ov-ann-card-meta"[^>]*>(.*?)</div>', card, re.S)
        spans = [_text(s) for s in re.findall(r"<span[^>]*>(.*?)</span>", meta.group(1), re.S)] if meta else []
        author = spans[0] if spans else ""
        found = [w for w in (posted_when(s) for s in spans) if w]
        when = found[-1] if found else None            # (the date comes after the author's name)
        body = re.search(r'class="st-ov-ann-full"[^>]*>(.*)', card, re.S)
        # each attached file on a line of its own: side by side, the first one's address ran into the next file's name
        html_body = _ANN_FILE.sub(lambda m: f"{m.group(0)}<br>", body.group(1)) if body else ""
        body_text = _text(_keep_links(html_body)) if body else ""
        key = hashlib.sha1(f"{title_text}|{author}|{when}".encode("utf-8")).hexdigest()[:16]
        if title_text or body_text:
            out.append(Announcement(key, title_text, author, when, body_text, _attachments(body.group(1) if body else "")))
    return out


def _count(page: str, pattern: str) -> int:
    return len(re.findall(pattern, page or ""))


def overview_problem(page: str, ov: Overview) -> str:
    """What doesn't add up on a course's page ("" when it reads as IEUStudia knows it): none of the parts the outcomes,
    weeks and grading come from, or parts whose items IEUStudia can't read. A course without outcomes is fine."""
    if "ov-intro" not in page and "ov-ects" not in page:
        return "no outcomes, weekly topics or grading parts on the course page"
    for marker, got, name in (('class="ov-intro-lo-no"', ov.outcomes, "learning outcomes"),
                              ('class="ov-ects-week-no"', ov.weeks, "weekly topics"),
                              ('class="ov-ects-assess-item"', ov.grading, "grading items")):
        if page.count(marker) and not got:
            return f"{page.count(marker)} {name} on the page, none read"
    return ""


def unit_plan_problem(page: str, units: list[Unit]) -> str:
    """What doesn't add up on a weekly unit plan ("" when it reads as IEUStudia knows it): no plan at all, units or
    files IEUStudia can't read. An empty plan IEULearn says is empty is fine, and so is one that holds only
    assignments or folders so far (a lab or project course before its first slides): its items are counted as files
    by IEULearn's own mark for them, data-syl-kind="resource" (every item on a page without that mark)."""
    items = len(_UNIT_OPEN.findall(page or ""))
    files = (_count(page, r'data-syl-kind="resource"') if "data-syl-kind=" in (page or "")
             else _count(page, r'class="ovup-syl-item"'))
    payloads, read = _count(page, r"data-rv-payload="), sum(len(u.resources) for u in units)
    if "ovup-syl" not in page and not items:
        return "no unit plan on the page"
    if items > len(units):
        return f"{items} units on the page, {len(units)} read"
    if not units and "ovup-syl-empty" not in page:
        return "a unit plan without units and without its empty note"
    if units and all(not u.title for u in units):
        return f"{len(units)} units without their titles"
    if payloads > read:
        return f"{payloads} files on the page, {read} read"
    if files and not payloads:
        return f"{files} files on the page without what IEUStudia reads them from"
    return ""


def announcements_problem(page: str, items: list[Announcement]) -> str:
    """What doesn't add up on a course's announcements ("" when they read as IEUStudia knows them): no announcements
    panel, or announcements on it but none read. (The panel may hold fewer than its count says: only none is odd.)"""
    if 'class="ov-ann' not in page:
        return "no announcements panel"
    count = re.search(r'class="ov-ann-count"[^>]*>\s*(\d+)', page)
    said = max(int(count.group(1)) if count else 0, _count(page, r'class="ov-ann-card-title"'))
    if said and not items:
        return f"{said} announcements on the page, none read"
    if not items and not count and "ov-ann-empty" not in page:
        return "an announcements panel without announcements, a count or its empty note"
    return ""


# the words a panel's address may have, after "unit-plan", "announcements" and "assignments" as it is now (English
# and Turkish: IEULearn names its pages in English, and may not always)
_PANEL_WORDS = {"unit-plan": ("unit-plan", "unitplan", "unit_plan", "curriculum", "syllabus", "ders-plani", "plan"),
                "announcements": ("announcement", "duyuru", "news"),
                "assignments": ("assignment", "odev", "homework"),
                "grades": ("grade", "notlar", "score", "puan", "gradebook"),
                "statistics": ("statistic", "istatistik", "progress", "ilerleme")}
_LINKED = re.compile(r"""["'](?:https?://learn\.ieu\.edu\.tr)?(/student/[^"'\s<>]+)["']""")
_moved_panels: dict[str, str] = {}      # a panel read from another address: that address ({id}: the course's number)


def panel_link(page: str, course_id: str, panel: str) -> Optional[str]:
    """Where a course page says one of its panels is (a link, or the address it loads it from: data-url, hx-get,
    src…): the first address of that course whose words name the panel. None when there is none."""
    links = [html.unescape(m.group(1)) for m in _LINKED.finditer(page or "")]
    # (never a "/ping" address: the statistics tab's own pings are IEULearn's time tracking, never asked for)
    mine = [u for u in dict.fromkeys(links) if re.search(rf"/{re.escape(course_id)}(?!\d)", u)
            and not re.search(r"/ping\b", u)]
    for word in _PANEL_WORDS.get(panel, (panel,)):
        for u in mine:
            if word in _fold(u.split("?")[0].split("#")[0]):
                return u.split("#")[0]
    return None


class CourseClosed(RuntimeError):
    """IEULearn sent a course's page elsewhere (to the course list): the course isn't open to students yet, or you
    no longer have access to it. That course only: signing in again wouldn't change it."""


class CourseSite:
    def __init__(self, session: requests.Session) -> None:
        self.s = session

    def _get(self, path: str) -> str:
        from urllib.parse import urljoin, urlparse

        from .ieulearn import Busy

        r = self.s.get(f"{BASE}{path}", allow_redirects=False, timeout=(6, 30))
        if r.status_code in (301, 302, 303, 307, 308):
            where = urlparse(urljoin(BASE + "/", r.headers.get("Location") or "")).path
            if "/login" in where:           # (a course you can't open goes to /student/courses: not an expired session)
                raise NeedLogin(t("Your IEULearn session has expired."))
            raise CourseClosed(t("IEULearn didn't open this course's page: the course may not be open to students "
                                 "yet, or you no longer have access to it."))
        if r.status_code >= 500:
            raise Busy(t("IEULearn isn't responding right now (it may be down for maintenance). Try again later."))
        if r.status_code == 429:
            raise Busy(t("IEULearn is busy right now (too many requests). Try again in a few minutes."))
        r.raise_for_status()
        return r.text

    def _panel(self, course_id: str, panel: str, part: str, quiet: bool = False) -> str:
        """One of the panels the course page loads (``panel``: "unit-plan", "announcements", "assignments"). When
        its address answers 404 or 410, the course page itself is asked where the panel is now (a link to it, as the
        page loads it): found, the panel is read from there (and that address is used for the other courses too);
        not found while the course page opens, the panel's address changed (said as a change of ``part``, for that
        course). A course page that doesn't open either is the course gone: its own error, as before. ``quiet``: a
        panel whose address isn't confirmed yet (grades, statistics): not found is its HTTP error, never a change."""
        path = _moved_panels.get(panel, "/student/courses/{id}/overview/" + panel).format(id=course_id)
        try:
            return self._get(path)
        except requests.HTTPError as exc:
            status = getattr(exc.response, "status_code", 0)
            if status not in (404, 410):
                raise
            try:
                course_page = self._get(f"/student/courses/{course_id}")
            except Exception:  # noqa: BLE001 - the course itself is gone: the panel's own error says it
                raise exc from None
            other = panel_link(course_page, course_id, panel)
            if other is None or other == path:
                if quiet or overview_problem(course_page, parse_overview(course_page)):
                    raise exc from None             # (not a course page IEUStudia knows: nothing more to say)
                from .ieulearn import changed, page_shape

                raise changed(part, f"the {panel} panel answered HTTP {status} and the course page doesn't link it "
                                    f"({page_shape(course_page)})", where=course_id) from None
            log.warning("IEULearn's %s panel answered %d; reading it from %s instead", panel, status,
                        other.replace(course_id, "<id>"))
            page = self._get(other)
            if "{" not in other and "}" not in other:
                _moved_panels[panel] = other.replace(f"/{course_id}", "/{id}", 1)
            return page

    # Each part is checked against what its page should hold: one that doesn't add up raises ieulearn.PageChanged
    # (noted in health), so the course keeps what it had instead of an empty plan, no announcements or no outcomes.
    def overview(self, course_id: str) -> Overview:
        page = self._get(f"/student/courses/{course_id}")
        ov = parse_overview(page)
        return self._checked("course_page", page, overview_problem(page, ov), ov, course_id)

    def unit_plan(self, course_id: str, course_title: str = "") -> list[Unit]:
        page = self._panel(course_id, "unit-plan", "unit_plan")
        units = parse_unit_plan(page, course_title)
        return self._checked("unit_plan", page, unit_plan_problem(page, units), units, course_id)

    def announcements(self, course_id: str) -> list[Announcement]:
        page = self._panel(course_id, "announcements", "announcements")
        items = parse_announcements(page)
        return self._checked("announcements", page, announcements_problem(page, items), items, course_id)

    def assignments(self, course_id: str, course_title: str = "") -> list[Assignment]:
        """The course's assignments with the day and time each is due (a small panel, about 10 KB)."""
        page = self._panel(course_id, "assignments", "assignments")
        items = parse_assignments(page, course_title)
        return self._checked("assignments", page, assignments_problem(page, items), items, course_id)

    # The grades and statistics tabs: their addresses follow the other panels' (/student/courses/<id>/overview/
    # <panel>). "statistics" was seen in the browser; "grades" is TO CONFIRM WITH A REAL SESSION (the tab is
    # "Notlarım"; another address is found from the course page's link to it when this one answers 404). Only GET:
    # the tab's "statistics/ping" POSTs are IEULearn's time tracking and are never sent. Until both are confirmed a
    # page that doesn't read is never said as IEULearn changing (no health warning): None, and the log says why.
    GRADES_PANEL = "grades"
    STATISTICS_PANEL = "statistics"

    def grades(self, course_id: str, course_title: str = "") -> Optional[list[GradeEntry]]:
        """The course's graded things (None: the tab didn't read; [] it says there are none yet). The guessed
        address answering with a page that isn't the grades tab is looked up on the course page too, as a 404 is."""
        page = self._panel(course_id, self.GRADES_PANEL, "grades", quiet=True)
        items = parse_grades(page, course_title)
        problem = grades_problem(page, items)
        if problem and self.GRADES_PANEL not in _moved_panels:
            guessed = f"/student/courses/{course_id}/overview/{self.GRADES_PANEL}"
            try:
                other = panel_link(self._get(f"/student/courses/{course_id}"), course_id, self.GRADES_PANEL)
                there = self._get(other) if other and other != guessed else ""
            except Exception as exc:  # noqa: BLE001 - an extra: the first page's own problem is what the log says
                log.info("IEULearn's course page didn't say where its grades tab is: %s", exc.__class__.__name__)
                other, there = None, ""
            found = parse_grades(there, course_title) if there else []
            if other and there and not grades_problem(there, found):
                log.warning("IEULearn's grades address answered another page; reading it from %s instead",
                            other.replace(course_id, "<id>"))
                if "{" not in other and "}" not in other:
                    _moved_panels[self.GRADES_PANEL] = other.replace(f"/{course_id}", "/{id}", 1)
                return found
        return self._soft("grades", page, problem, items)

    def statistics(self, course_id: str) -> Optional[Progress]:
        """The course's progress on IEULearn (None: the tab didn't read)."""
        page = self._panel(course_id, self.STATISTICS_PANEL, "statistics", quiet=True)
        p = parse_statistics(page)
        return self._soft("statistics", page, statistics_problem(page, p), p)

    @staticmethod
    def _soft(part: str, page: str, problem: str, value: Any) -> Any:
        """``value`` when its page adds up; else None, said in the log only (with the page's shape, nothing personal)."""
        if not problem:
            return value
        from .ieulearn import page_shape

        log.info("IEULearn's %s tab wasn't read: %s (%s)", part, problem, page_shape(page))
        return None

    @staticmethod
    def _checked(part: str, page: str, problem: str, value: Any, course_id: str = "") -> Any:
        """``value`` when its page adds up; else what the page is: IEULearn's sign-in form (the session ran out), a
        maintenance page (busy for a while), or a page that changed (health: for that course; the other courses'
        pages reading fine don't make it over)."""
        from . import health
        from .ieulearn import Busy, _sign_in_form, changed, page_shape, under_maintenance

        if problem:
            if ("password" in page or "loginForm" in page) and _sign_in_form(page) is not None:
                raise NeedLogin(t("Your IEULearn session has expired."))
            # (a course's own words may say "bakım": only a page without these)
            roots = ("ovup-syl", "curriculum-item", "ov-ann", "ov-intro", "ov-ects", "sa-page")
            if under_maintenance(page) and not any(r in page for r in roots):
                raise Busy(t("IEULearn isn't responding right now (it may be down for maintenance). Try again later."))
            raise changed(part, f"{problem} ({page_shape(page)})", where=course_id)
        health.ok("ieulearn", part, where=course_id)
        return value


def cover_file(url: str) -> Path:
    """Where a course's dashboard cover picture is cached (keyed by its URL, which carries a version)."""
    from .paths import app_dir

    return app_dir() / "cache" / "covers" / f"{hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]}.jpg"


def fetch_cover(url: str) -> Optional[Path]:
    """Cache a cover picture (a public ~20 KB image) for the Home page; None if it isn't an image."""
    path = cover_file(url)
    if path.is_file():
        return path
    r = requests.get(url, timeout=20)
    if not r.ok or not r.headers.get("content-type", "").startswith("image/"):
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(path)
    return path
