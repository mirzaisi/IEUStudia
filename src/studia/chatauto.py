"""The chat without a set-up: what a new chat reads first, picked on this PC with no AI request.

The chat always has the whole course (every transcribed lecture and every slide file; what doesn't fit whole is read
in parts, chat.py). This module only picks what goes *first*, whole, and says it in one line:

1. a quiz or an exam, weeks or a date named in the question ("Quiz 3", "7. hafta", "14 Ekim", "son ders");
2. else the page the student came from (a week, an exam, a lecture);
3. else the lectures that match the question best (the search's ranking); none when nothing matches.

``offer`` does the same for a later question: a week it names that the chat doesn't have whole is offered as
"Add week 7". ``starters`` are the four first questions shown in an empty chat, from the student's own data.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any, Iterable, Optional

from .i18n import language, t

log = logging.getLogger("studia")

MAX_SEARCH_DAYS = 3          # the best-matching lectures put first when the question names nothing
MAX_WEEK = 30

_ORD_EN = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
           "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
           "fifteenth": 15, "sixteenth": 16}
_ORD_TR = {"birinci": 1, "ikinci": 2, "ucuncu": 3, "dorduncu": 4, "besinci": 5, "altinci": 6, "yedinci": 7,
           "sekizinci": 8, "dokuzuncu": 9, "onuncu": 10, "on birinci": 11, "on ikinci": 12, "on ucuncu": 13,
           "on dorduncu": 14, "on besinci": 15, "on altinci": 16}
_MONTH_NAMES = (("january", "ocak"), ("february", "subat"), ("march", "mart"), ("april", "nisan"), ("may", "mayis"),
                ("june", "haziran"), ("july", "temmuz"), ("august", "agustos"), ("september", "eylul"),
                ("october", "ekim"), ("november", "kasim"), ("december", "aralik"))

_JOIN = r"(?:\s*(?:,|-|–|&|\+|/|\band\b|\bto\b|\bve\b|\bile\b|\bila\b|\bor\b|\bveya\b|\bthrough\b)\s*)"
_NUMS = r"\d{1,2}(?:\s*\.)?(?:" + _JOIN + r"\d{1,2}(?:\s*\.)?)*"
# "week 7", "weeks 3, 9 and 10", "weeks 3-5", "hafta 7", "haftalar 8 ve 9"
_WEEK_THEN_NO = re.compile(r"\b(?:weeks?|wk|haftalar|hafta)\s*(?:no\.?\s*)?(?<!\d)(" + _NUMS + r")(?!\d)")
# "7. hafta", "7.hafta", "3-5. haftalar", "7. ve 8. haftada", "3, 9 ve 10. haftalar", "7th week", "the 3rd and 4th weeks"
# (the last number an ordinal: "2 weeks" and "2 hafta sonra" are a length of time)
_ORDINAL = r"\d{1,2}(?:\s*\.|st|nd|rd|th)"
_NO_THEN_WEEK = re.compile(r"(?<![\d.,])((?:\d{1,2}(?:\s*\.|st|nd|rd|th)?" + _JOIN + r")*" + _ORDINAL
                           + r")\s*(?:weeks?|hafta)")
_LAST_N = re.compile(r"\b(?:last|past|previous|son|gecen)\s+(\d{1,2})\s+(?:weeks|hafta)")
_WORD_WEEK = re.compile(r"\b(" + "|".join(sorted(map(re.escape, [*_ORD_EN, *_ORD_TR]), key=len, reverse=True))
                        + r")\s+(?:weeks?|hafta)")
_DMY = re.compile(r"(?<![\d.,/])(\d{1,2})\s*[./]\s*(\d{1,2})(?:\s*[./]\s*(\d{2,4}))?(?![\d.,/])")
# a bare "2.11" is a date only next to a date word ("on 3.11", "17.11 tarihli", "14.10'daki", "the 2.11 lecture"); after
# a numbered thing ("problem 2.11", "örnek 4.10", "eq 3.11", "Problems 2.11 and 3.12") it never is
_DATE_BEFORE = re.compile(r"(?:\bon|\btarih\w*|\bders\w*|\blecture|\bclass|\bdated?)\s*(?:the\s+)?$")
_DATE_AFTER = re.compile(r"^(?:'?[dt][ae](?:ki)?\b|\s*(?:tarih|ders|lecture|class))")
_THING = (r"(?:problem|prob|example|ex|exercise|question|q|soru|ornek|alistirma|section|sec|eq|equation|denklem|chapter"
          r"|ch|bolum|unit|unite|page|p|pp|sayfa|table|tablo|figure|fig|sekil|theorem|teorem|definition|tanim|lemma"
          r"|slide|slayt|part|kisim|madde|homework|hw|odev|step|adim|no)")
_NUMBERED = re.compile(r"\b" + _THING + r"(?:s|lar|ler)?\s*\.?\s*(?:#\s*)?"
                       r"(?:\d{1,2}\s*[./]\s*\d{1,2}\s*(?:,|-|–|&|/|\band\b|\bve\b|\bor\b|\bveya\b)\s*)*$")
_NUMBERED_AFTER = re.compile(r"^\s*(?:numarali|nolu|ornek|soru|problem|denklem|example|exercise|equation)")
_WEEK_NOT = re.compile(r"\b(?:this|last|next|previous|bu|gecen|gelecek|onceki)\s+$")   # "this week 3 topics"
_D_MON = re.compile(r"(?<!\d)(\d{1,2})\s*(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]{3,9})\b")
_MON_D = re.compile(r"\b([a-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?(?!\d)")
_LAST = re.compile(r"\b(?:last|latest|previous|most recent)\s+(?:lecture|class|lesson)\b|\bson\s+ders|\bgecen\s+ders"
                   r"|\ben\s+son\s+ders|\bonceki\s+ders")
_TODAY = re.compile(r"\btoday'?s?\b|\bbugun(?:ku|un)?\b")
_YESTERDAY = re.compile(r"\byesterday'?s?\b|\bdun(?:ku|un)?\b")
_THIS_WEEK = re.compile(r"\bthis\s+week'?s?\b|\bbu\s+hafta(?:ki|nin|da)?\b")
_LAST_WEEK = re.compile(r"\blast\s+week'?s?\b|\bgecen\s+hafta(?:ki|nin|da)?\b|\bprevious\s+week\b")
_NEXT_EXAM = re.compile(r"\b(?:next|upcoming|coming)\s+(quiz|exam|test|midterm)\b"
                        r"|\b(?:siradaki|bir\s+sonraki|sonraki|yaklasan|gelecek)\s+(quiz|sinav|kisa\s+sinav|ara\s+sinav)")


def fold(text: Any) -> str:
    """Lower case without accents, the Turkish letters as plain ones: "Haftadaki Sınav" → "haftadaki sinav"."""
    from .alerts import _fold1

    return _fold1(str(text or ""))


def _numbers(span: str) -> list[int]:
    """The weeks a run of numbers says: "3, 9 and 10" → [3, 9, 10], "3-5" → [3, 4, 5], "8 to 10" → [8, 9, 10]."""
    out: list[int] = []
    for m in re.finditer(r"(\d{1,2})(?:st|nd|rd|th)?\s*\.?\s*(?:(?:-|–|\bto\b|\bila\b|\bthrough\b)\s*(\d{1,2}))?", span):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if a <= b <= a + 8:
            out += range(a, b + 1)
        else:
            out += [a, b] if m.group(2) else [a]
    return [n for n in out if 1 <= n <= MAX_WEEK]


def weeks_in(text: str) -> list[int]:
    """The week numbers a question names, in both languages ("week 7", "7. hafta", "weeks 3-5", "yedinci hafta")."""
    low = fold(text)
    found: list[int] = []
    for rx in (_WEEK_THEN_NO, _NO_THEN_WEEK):
        for m in rx.finditer(low):
            if rx is _WEEK_THEN_NO and _WEEK_NOT.search(low[:m.start()]):
                continue                                   # "this week 3 topics": a count, not week 3
            found += _numbers(m.group(1))
    for m in _WORD_WEEK.finditer(low):
        n = _ORD_EN.get(m.group(1)) or _ORD_TR.get(m.group(1))
        if n:
            found.append(n)
    return sorted(set(found))


def _date(day: int, month: int, year: Optional[int], today: dt.date) -> Optional[dt.date]:
    try:
        if year is None:
            d = dt.date(today.year, month, day)
            if d > today + dt.timedelta(days=60):          # "14 Dec" asked in January: last year's
                d = d.replace(year=today.year - 1)
            return d
        return dt.date(year + 2000 if year < 100 else year, month, day)
    except ValueError:
        return None


def _month(word: str) -> int:
    """A month's number from its name in either language, with a Turkish ending ("ekimde") or cut short ("oct")."""
    for n, names in enumerate(_MONTH_NAMES, start=1):
        if any(word.startswith(x) and len(word) - len(x) <= 4 for x in names) \
                or (len(word) >= 3 and names[0].startswith(word)):          # (not "martingale")
            return n
    return 0


def _sure_month(word: str) -> bool:
    return not word.startswith("may") or word.startswith("mayis")       # "you may", "maybe"


def dated(text: str, today: dt.date) -> list[tuple[dt.date, bool]]:
    """The days a question names, each with whether it surely is one: "14 Oct", "October 14", "14 Ekim", "14/10/2026",
    "on 3.11", "17.11 tarihli", "today" are; a bare "2.11" and the English "may" ("Problem 2 may be wrong") are only
    maybe a day. After a numbered thing ("problem 2.11", "örnek 4.10") a number is never one."""
    low = fold(text)
    out: dict[dt.date, bool] = {}

    def add(d: Optional[dt.date], sure: bool, at: int, end: int) -> None:
        if d is None or _NUMBERED.search(low[:at]) or _NUMBERED_AFTER.search(low[end:]):
            return
        out[d] = out.get(d, False) or sure

    for m in _D_MON.finditer(low):
        mon = _month(m.group(2))
        if mon:
            add(_date(int(m.group(1)), mon, None, today),
                _sure_month(m.group(2)) or bool(_DATE_BEFORE.search(low[:m.start()])), m.start(1), m.end())
    for m in _MON_D.finditer(low):
        mon = _month(m.group(1))
        if mon:
            add(_date(int(m.group(2)), mon, None, today), _sure_month(m.group(1)), m.start(1), m.end())
    for m in _DMY.finditer(low):
        day, mon = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else None
        if 1 <= mon <= 12 and 1 <= day <= 31:
            d = _date(day, mon, year, today)
            if d and abs((d - today).days) <= 200:          # "1.5 saat" is no date of this term
                sure = year is not None or bool(_DATE_BEFORE.search(low[:m.start()]) or _DATE_AFTER.search(low[m.end():]))
                add(d, sure, m.start(), m.end())
    if _TODAY.search(low):
        out[today] = True
    if _YESTERDAY.search(low):
        out[today - dt.timedelta(days=1)] = True
    return sorted(out.items())


def dates_in(text: str, today: dt.date, sure: bool = False) -> list[dt.date]:
    """The days a question names (``sure``: only the ones that surely are: ``dated``)."""
    return [d for d, s in dated(text, today) if s or not sure]


def _week_no_of(d: dt.date, weeks: list[dict[str, Any]]) -> Optional[int]:
    for w in weeks:
        if w.get("start") and w["start"] <= d.isoformat() <= (w.get("end") or w["start"]):
            return int(w["no"])
    return None


class Course:
    """What the chooser knows of one course: its weeks with their transcribed lectures, its assessments and slide
    files (built once per pick from views.course_detail; nothing is read from a transcript)."""

    def __init__(self, lib: Any, settings: Any, course_id: str, transcribed: Iterable[str],
                 today: Optional[dt.date] = None) -> None:
        from . import quizzes
        from .views import course_detail, todo_days

        self.lib, self.course_id = lib, course_id
        self.today = today or dt.date.today()
        self.d = course_detail(lib, settings, course_id) or {"weeks": [], "id": course_id}
        self.done = list(transcribed)                    # the transcribed class days, in lecture order
        done = set(self.done)
        self.weeks = self.d.get("weeks") or []
        self.week_days: dict[int, list[str]] = {}
        self.day_week: dict[str, int] = {}
        self.missing: dict[int, int] = {}                # lectures of a week not transcribed yet
        for w in self.weeks:
            for x in w.get("days") or []:
                if x["day_key"] in done:
                    self.week_days.setdefault(int(w["no"]), []).append(x["day_key"])
                    self.day_week[x["day_key"]] = int(w["no"])
                elif todo_days([x]):         # (views.lecture_counts' "todo": the one count of lectures to transcribe)
                    self.missing[int(w["no"])] = self.missing.get(int(w["no"]), 0) + 1
        try:
            self.exams = quizzes.assessments(self.d, lib) if self.d.get("weeks") else []
        except Exception:  # noqa: BLE001 - the chat works without the course's assessments
            log.debug("No assessments for the chat's pick", exc_info=True)
            self.exams = []
        self.d["assessments"] = self.exams               # (exams.match reads them from here)
        self._files: Optional[list[dict[str, Any]]] = None

    @property
    def files(self) -> list[dict[str, Any]]:
        """The course's slide files with their weeks (chatslides.course_files)."""
        if self._files is None:
            from . import chatslides

            try:
                self._files = chatslides.course_files(self.lib, self.course_id, [])["files"]
            except Exception:  # noqa: BLE001
                log.debug("No slide files for the chat's pick", exc_info=True)
                self._files = []
        return self._files

    def days_of(self, weeks: Iterable[int]) -> list[str]:
        want = set(weeks)
        return [k for k in self.done if self.day_week.get(k) in want]

    def files_of(self, weeks: Iterable[int]) -> list[str]:
        want = set(weeks)            # (never one whose name says grades or a class list: chatslides "private")
        return [f["id"] for f in self.files if want & set(f.get("weeks") or []) and not f.get("private")]

    def exam(self, text: str) -> Optional[dict[str, Any]]:
        """The quiz or exam a question names ("Quiz 3", "vizeye", "the next quiz")."""
        from . import exams

        low = fold(text)
        nxt = _NEXT_EXAM.search(low)
        if nxt:
            word = nxt.group(1) or nxt.group(2) or ""
            kind = "quiz" if word in ("quiz", "kisa sinav", "test") else "midterm" if word in ("midterm", "ara sinav") else ""
            ahead = [e for e in self.exams if e.get("ahead") and (not kind or e["kind"] == kind)]
            if ahead:
                return ahead[0]
        try:
            return exams.match(self.d, text, self.lib) if self.exams else None
        except Exception:  # noqa: BLE001
            log.debug("Could not match an exam in the question", exc_info=True)
            return None

    def exam_by_key(self, key: str) -> Optional[dict[str, Any]]:
        return next((e for e in self.exams if e.get("key") == key), None)

    def current_week(self) -> Optional[int]:
        return _week_no_of(self.today, self.weeks)

    def latest_day(self) -> Optional[str]:
        return self.done[-1] if self.done else None

    def date_days(self, dates: list[tuple[dt.date, bool]]) -> tuple[list[str], list[int]]:
        """The lectures on these days, else (no lecture that day, and surely a day: ``dated``) the weeks they fall in."""
        days: list[str] = []
        weeks: list[int] = []
        for d, sure in dates:
            on = [k for k in self.done if _key_date(k) == d]
            if on:
                days += on
            elif sure:
                n = _week_no_of(d, self.weeks)
                if n:
                    weeks.append(n)
        return days, weeks


def _key_date(key: str) -> Optional[dt.date]:
    try:
        return dt.date.fromisoformat((key.split("|") + ["", ""])[1][:10])
    except ValueError:
        return None


def _exam_brief(e: dict[str, Any]) -> dict[str, Any]:
    return {"key": e.get("key") or "", "name": e.get("name") or "", "weeks": list(e.get("weeks") or []),
            "weeks_from": e.get("weeks_from") or "", "date": (e.get("on") or {}).get("date") or e.get("date") or ""}


def _words(question: str) -> str:
    """What a question is about: a "/quiz 3 …" by the words after it (its number is how many, not "Quiz 3")."""
    from .chatquiz import command

    quiz = command(question or "")
    return quiz["topics"] if quiz else question or ""


def pick(c: Course, question: str = "", came_from: Any = None) -> dict[str, Any]:
    """What goes first for ``question`` (may be empty: an empty chat's line) asked from the page ``came_from``
    ({"kind": "week", "week": 7}, {"kind": "exam", "key"}, {"kind": "day", "day_key"}; anything else: none).

    {"how": "exam" | "weeks" | "date" | "page" | "search" | "course", "weeks", "days" (the lectures first),
    "files" (the slide files first), "exam" (named or from its page), "missing" (lectures of those weeks not
    transcribed yet), "day" (the one lecture it is about: a lecture's page, "the last lecture", its date; else "")}.
    A lecture and an exam together ("What from 19 November matters for Quiz 3?", or Quiz 3 asked from a lecture's
    page): that lecture first, then the exam's weeks."""
    text = _words(question)
    page = came_from if isinstance(came_from, dict) else {}
    kind = page.get("kind")
    here = str(page["day_key"]) if kind == "day" and page.get("day_key") in c.done else ""
    out: dict[str, Any] = {"how": "course", "weeks": [], "days": [], "files": [], "exam": None, "missing": 0, "day": ""}

    def with_weeks(how: str, weeks: list[int], exam: Optional[dict[str, Any]] = None,
                   days: Optional[list[str]] = None) -> dict[str, Any]:
        weeks = sorted(set(weeks))
        first = list(dict.fromkeys((days or []) + c.days_of(weeks)))
        return {**out, "how": how, "weeks": weeks, "days": first, "files": c.files_of(weeks),
                "exam": _exam_brief(exam) if exam else None, "missing": sum(c.missing.get(n, 0) for n in weeks)}

    if text.strip():
        named = weeks_in(text)
        if named:
            return with_weeks("weeks", named)
        e = c.exam(text)
        if e is not None and e.get("weeks"):
            # (the exam's own date is when it is, not a lecture asked about)
            held = (e.get("on") or {}).get("date") or e.get("date") or ""
            on = c.date_days([(d, s) for d, s in dated(text, c.today) if d.isoformat() != held])[0]
            on = [here] if here and (not on or here in on) else on
            res = with_weeks("exam", list(e["weeks"]), e, days=on)
            own = c.files_of({c.day_week[k] for k in on if k in c.day_week})
            return {**res, "files": list(dict.fromkeys(own + res["files"])), "day": on[0] if len(on) == 1 else ""}
        low = fold(text)
        if _LAST.search(low) and c.latest_day():
            day = c.latest_day()
            n = c.day_week.get(day)
            return {**with_weeks("date", [n] if n else [], days=[day]), "days": [day], "day": day}
        last_n = _LAST_N.search(low)
        now = c.current_week() or max(c.week_days, default=0)
        if last_n and now and 1 <= int(last_n.group(1)) <= 8:
            return with_weeks("weeks", list(range(max(1, now - int(last_n.group(1)) + 1), now + 1)))
        if _THIS_WEEK.search(low) or _LAST_WEEK.search(low):
            now = c.current_week()
            if now:
                n = now - 1 if _LAST_WEEK.search(low) else now
                back = not c.days_of([n]) and _THIS_WEEK.search(low) and c.days_of([n - 1])
                if back:
                    n -= 1                                   # nothing taught this week yet: the week before
                if n >= 1:                                   # (and this week's lectures not transcribed yet, said)
                    res = with_weeks("weeks", [n])
                    return {**res, "missing": res["missing"] + c.missing.get(now, 0)} if back else res
        dates = dated(text, c.today)
        if dates:
            days, weeks = c.date_days(dates)
            if here in days and not weeks and len({_key_date(k) for k in days}) == 1:
                days = [here]                                # (a lab that day too: the one whose page it is)
            if days or weeks:
                own = sorted({c.day_week[k] for k in days if k in c.day_week} | set(weeks))
                res = with_weeks("date", own, days=days)
                return {**res, "days": list(dict.fromkeys(days + c.days_of(weeks))),
                        "day": days[0] if len(days) == 1 and not weeks else ""}
    if kind == "week" and str(page.get("week") or "").isdigit():
        return with_weeks("page", [int(page["week"])])
    if kind == "exam" and page.get("key"):
        e = c.exam_by_key(str(page["key"]))
        if e is not None and e.get("weeks"):
            return with_weeks("page", list(e["weeks"]), e)
    if kind in ("days", "exam") and isinstance(page.get("days"), list):    # a page's own lectures (an exam page's, when its exam isn't known)
        days = [k for k in c.done if k in {str(x) for x in page["days"]}]
        if days:
            weeks = sorted({c.day_week[k] for k in days if k in c.day_week})
            return {**with_weeks("page", weeks, days=days), "days": days}
    if here:
        n = c.day_week.get(here)
        return {**with_weeks("page", [n] if n else [], days=[here]), "days": [here], "day": here}
    if text.strip():
        best = search_days(c, text)
        if best:
            return {**out, "how": "search", "days": best}
    return out


def search_days(c: Course, text: str) -> list[str]:
    """The lectures whose paragraphs match the question best (the search page's ranking), at most MAX_SEARCH_DAYS."""
    from .search import passages

    try:
        found = passages(c.lib, text, c.course_id, kinds=("lecture",), limit=120)
    except Exception:  # noqa: BLE001 - nothing matched is fine
        log.debug("search for the chat's pick failed", exc_info=True)
        return []
    score: dict[str, int] = {}
    recs: dict[str, Any] = {}
    done = set(c.done)
    for rank, (h, _text, _extra) in enumerate(found):
        if h.ref not in recs:
            recs[h.ref] = c.lib.get_recording(h.ref)
        rec = recs[h.ref]
        if rec is None or rec.day_key not in done:
            continue
        score[rec.day_key] = score.get(rec.day_key, 0) + max(1, 120 - rank)
    return [k for k, _ in sorted(score.items(), key=lambda x: -x[1])[:MAX_SEARCH_DAYS]]


def offer(c: Course, question: str, whole: Iterable[str]) -> Optional[dict[str, Any]]:
    """A later question that names weeks (or a quiz) whose lectures the chat doesn't have whole: {"weeks", "days"}
    to offer as "Add week 7". None when it has them, or they aren't transcribed."""
    question = _words(question)
    weeks = weeks_in(question)
    if not weeks:
        e = c.exam(question)
        weeks = list(e["weeks"]) if e is not None and e.get("weeks") else []
    have = set(whole)
    lacking = [n for n in sorted(set(weeks)) if any(k not in have for k in c.days_of([n]))]
    if not lacking:
        return None
    return {"weeks": lacking, "days": [k for k in c.days_of(lacking) if k not in have]}


def starters(c: Course, came_from: Any = None) -> list[dict[str, Any]]:
    """Up to four first questions in the student's own words, from their own data: what is in the next quiz or exam
    and a video plan for it (asked in words, so the chat is seen to make things), this week's topic, what the lecturer
    stressed, and this week (or the last lecture). Asked from a lecture (``came_from`` {"kind": "day"}): about that
    lecture (lecture_starters)."""
    from .i18n import date_short

    page = came_from if isinstance(came_from, dict) else {}
    if page.get("kind") == "day" and page.get("day_key") in c.done:
        return lecture_starters(c, str(page["day_key"]))
    out: list[dict[str, Any]] = []
    ahead = [e for e in c.exams if e.get("ahead")]
    now = c.current_week()
    topic = _topic(c, now)
    if ahead:
        e = ahead[0]
        when = (e.get("on") or {}).get("date") or e.get("date") or ""
        out.append({"kind": "exam", "text": t("What's in {exam}?", exam=e["name"]), "exam": _exam_brief(e),
                    "date": when, "weeks": list(e.get("weeks") or []), "guessed": e.get("weeks_from") == "guessed"})
        # what can be asked for in words: sent, the chat starts the plan at once (chat.py's "now")
        out.append({"kind": "make", "make": "videos", "text": t("Make videos for {exam}", exam=e["name"]),
                    "exam": _exam_brief(e)})
    if topic:
        out.append({"kind": "topic", "text": t("Explain {topic} simply", topic=topic), "week": now})
    if c.done:
        out.append({"kind": "stressed", "text": t("What did my lecturer stress?"), "lectures": len(c.done)})
    if now and (c.days_of([now]) or c.missing.get(now)):
        out.append({"kind": "week", "text": t("What did I miss this week?"), "week": now,
                    "missing": c.missing.get(now, 0), "lectures": len(c.days_of([now]))})
    elif c.latest_day():
        d = _key_date(c.latest_day() or "")
        out.append({"kind": "last", "text": t("Sum up the last lecture"), "date": d.isoformat() if d else "",
                    "label": date_short(d) if d else ""})
    return out[:4]


def lecture_starters(c: Course, day_key: str) -> list[dict[str, Any]]:
    """The first questions of a chat asked from a lecture's page: its summary, what was stressed in it, its week's
    topic, and what of it matters for the next exam that covers its week (else practice questions on it: sent as
    "send", a "/quiz" the student can play, when the AI can write one). ``pick`` puts that lecture first for each."""
    from .i18n import date_short, day_month

    d = _key_date(day_key)
    if d is None:
        return []
    when = day_month(d, long=True)                       # "14 October" / "14 Ekim" (read back by ``dated``)
    n = c.day_week.get(day_key)
    out: list[dict[str, Any]] = [
        {"kind": "last", "text": t("Sum up the lecture of {date}", date=when), "date": d.isoformat(), "label": date_short(d)},
        {"kind": "stressed", "text": t("What did my lecturer stress on {date}?", date=when), "lectures": 1}]
    topic = _topic(c, n, fallback=False) if n else ""
    if topic:
        out.append({"kind": "topic", "text": t("Explain {topic} simply", topic=topic), "week": n, "lecture": True})
    exam = next((e for e in c.exams if e.get("ahead") and n in (e.get("weeks") or [])), None)
    if exam is not None:
        out.append({"kind": "exam", "text": t("What from {date} matters for {exam}?", date=when, exam=exam["name"]),
                    "exam": _exam_brief(exam), "date": (exam.get("on") or {}).get("date") or exam.get("date") or "",
                    "weeks": list(exam.get("weeks") or []), "guessed": exam.get("weeks_from") == "guessed"})
    else:
        out.append({"kind": "practice", "text": t("Give me 3 practice questions on {date}", date=when),
                    "send": f"/quiz 3 {t('the lecture of {day}', day=when)}"})
    return out[:4]


def _topic(c: Course, now: Optional[int], fallback: bool = True) -> str:
    """This week's topic (the last taught week's when nothing is planned for this one, unless not ``fallback``), in
    the page's language."""
    tr = language() == "tr"
    for n in ([now] if now else []) + (sorted(c.week_days, reverse=True)[:1] if fallback else []):
        w = next((x for x in c.weeks if x["no"] == n), None)
        if w is None or w.get("exam"):
            continue
        topic = (w.get("topic_tr") if tr else w.get("topic_en")) or w.get("topic_en") or w.get("topic_tr") or ""
        topic = " ".join(topic.split()).strip(" .")
        if topic and len(topic) <= 80:
            return topic[:1].lower() + topic[1:] if not tr and not topic[:2].isupper() else topic
    return ""
