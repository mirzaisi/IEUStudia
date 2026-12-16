"""A quiz or an exam by the name people give it: "Midterm", "Quiz 3: subspaces", "3. quiz", "vize", "final sınavı" are
the course's own assessments (quizzes.assessments), whatever the plan calls them. The one matcher: the chat's
suggestions, its "/" commands, the Exam room and the quizzes ask it.

It never guesses between two: "Quiz 3" is not "Quiz 13", "Midterm 1" is not "Midterm 2", "Midterm" alone is none of
them when the course has both, and a make-up, a lab quiz or a final project is no exam of the plan.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Optional

# folded text (alerts._fold: lower case, ı as i)
_OTHER = re.compile(r"\bmake-?\s?ups?\b|telafi|mazeret|b[uü]t[uü]nleme|\bresits?\b|\bretakes?\b|\blabs?\b|\blabora|"
                    r"proje|project|portfol|\bjury|j[uü]ri|presentation|sunum|\breport|rapor|\bpaper|essay|[oö]dev|"
                    r"homework|assignment")
_SAME = ((re.compile(r"\b(?:kisa\s*sinav|quizz?)(?:es|imiz|i|e|in|de|den|te|ten)?\b"), "quiz"),
         (re.compile(r"\bmid-?\s?terms?\b|\bara\s*sinav\w*|\byari\s?yil\s*ici\s*sinav\w*|\bviz(?:e|es|em|emiz|eye|ede|enin|eler)\b"),
          "midterm"),
         (re.compile(r"\b(?:donem|dönem|yari\s?yil)\s*sonu(?:\s*sinav\w*)?|\bfinal(?:s|i|e|de|den|in|ler|im|imiz)\b"),
          "final"))
_NTH = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "ilk": 1, "birinci": 1, "ikinci": 2,
        "ucuncu": 3, "üçüncü": 3, "dorduncu": 4, "dördüncü": 4, "besinci": 5, "beşinci": 5, "altinci": 6}
_BEFORE = re.compile(r"\b(?<!week )(?<!weeks )(?:(\d{1,2})\s*(?:\.|st\b|nd\b|rd\b|th\b|['’]?\s?[iuü]nc[iuü]\b)|("
                     + "|".join(_NTH) + r"))\s*(quiz|midterm|final)\b")
_WORDS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
_NO = r"\d{1,2}|" + "|".join(_WORDS) + r"|iii|ii|iv|i"
_EXAM = r"(?:\s+(?:exam(?:ination)?s?|sinav\w*))?"
_NAMED = re.compile(r"\b(quiz|midterm)" + _EXAM + r"\s*(?:no\.?|number|nr\.?|#|-|:|\()?\s*"
                    r"(" + _NO + r")\b(\s*(?:and|ve|&|/|-)\s*\d)?")
_FINAL = re.compile(r"\bfinal\b")
_MIDTERM = re.compile(r"\bmidterm\b")
_QUIZ = re.compile(r"\bquiz")
_BARE_QUIZ = re.compile(r"(?:the |my |this |bu )?quiz")
# the days, times and weeks said with a name are not its number ("Midterm 14 November", "Quiz 3 week 12", "Quiz 3
# hafta 8", "Quiz 3 8. ve 9. hafta"): each is read as "@"
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch|t)?|apr(?:il)?|may(?=\s*(?:\d{4}|[,.)]|$))|june?|july?|aug(?:ust)?|"
          r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|ocak|[sş]ubat|nisan|mayis|haziran|temmuz|"
          r"a[gğ]ustos|eyl[uü]l|ekim|kasim|aralik)(?:['’]?[dt][ae])?\b")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|\b\d{1,2}[:.]\d{2}\b|"
                   r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH + r"(?:,?\s+\d{4}\b)?|"
                   r"\b" + _MONTH + r"\s+\d{1,2}(?:st|nd|rd|th)?\b(?:,?\s+\d{4}\b)?")
# "Quiz 3 December" is Quiz 3 in December, or a quiz on the 3rd: neither for sure (a "Midterm 14" there is none)
_EITHER = re.compile(r"\b(?:quiz\s+\d{1,2}|midterm\s+[1-4])\s+" + _MONTH)
_AND = r"\s*(?:,|-|–|&|and\b|to\b|ve\b|ile\b)"
_WEEKS = (re.compile(r"\b(?:weeks?|hafta\w*)\s*#?\d{1,2}\b\.?(?:(?:" + _AND + r")?\s*\d{1,2}\b\.?)*"),
          re.compile(r"(?<!quiz )(?<!midterm )\b\d{1,2}\s*\.?(?:" + _AND + r"\s*\d{1,2}\s*\.?)+\s*(?:hafta|week)\w*"),
          re.compile(r"\b\d{1,2}(?:\s*\.?\s*(?:ve|and|&)\s*|\.?[-–])\d{1,2}\s*\.?\s*(?:hafta|week)\w*"),
          re.compile(r"\b\d{1,2}(?:st|nd|rd|th|\s*\.)?\s*(?:hafta|week)\w*"))
# what follows a name's ":", "-" or "(" when it starts with a number: the exam's own ("Midterm: 2", "Quiz - 5"), or not
# ("Midterm (2 hours)", "Quiz: one-sample tests")
_OWN_NO = re.compile(r"(" + _NO + r")(?:st|nd|rd|th|\.)?(?![\w-])\s*(?:$|[)\]:;,.@–—-](?!\s*\d))")
_AMOUNT = re.compile(r"\d+\s*(?:%|(?:h|hours?|hrs?|min(?:ute)?s?|points?|pts?|pages?|questions?|saat|dakika|dk|puan|soru|"
                     r"sayfa)\b)")


def _fold(text: Any) -> str:
    from .alerts import _fold

    return " ".join(_fold(re.sub(r"[_+]", " ", str(text or ""))).split())


def _int(no: str) -> int:
    return int(no) if no.isdigit() else _WORDS.get(no) or _ROMAN.get(no) or 0


def _plain(text: str) -> str:
    """Folded text with the exams' words as "quiz", "midterm" and "final", their number after them, and the days and
    weeks as "@"; "" for something that is no exam of the plan."""
    for rx, word in _SAME:
        text = rx.sub(word, text)
    if _EITHER.search(text):
        return ""
    text = _BEFORE.sub(lambda m: f"{m.group(3)} {m.group(1) or _NTH[m.group(2)]} ", _DATE.sub("@", text))
    for rx in _WEEKS:
        text = rx.sub("@", text)
    return text


def _read(text: str) -> Optional[tuple[str, int]]:
    """What a plain text names: ("quiz", 3), ("midterm", 0: no number said), ("final", 0); None for nothing, for
    two of them ("final quiz" too), or for something that is no exam of the plan."""
    if _OTHER.search(text):
        return None
    found: set[tuple[str, int]] = set()
    for m in _NAMED.finditer(text):
        if m.group(3):                                  # "Quiz 3 and 4"
            return None
        found.add((m.group(1), _int(m.group(2))))
    if not any(kind == "midterm" for kind, _ in found) and _MIDTERM.search(text):
        found.add(("midterm", 0))
    if _FINAL.search(text):
        found.add(("final", 0))
    if any(kind != "quiz" for kind, _ in found) and _QUIZ.search(text):       # "the final quiz", "pre-midterm quiz"
        return None
    if not found and _BARE_QUIZ.fullmatch(text.strip(" .!?")):
        found.add(("quiz", 0))
    return found.pop() if len(found) == 1 else None


def named(name: Any) -> Optional[tuple[str, int]]:
    """The assessment a name names. Its topic is left aside: "Quiz 3: the final value theorem" is Quiz 3; its number
    is not: "Midterm: 2" is Midterm 2."""
    text = _plain(_fold(name))
    parts = re.split(r"\s*[:(–—]\s*|\s-\s", text, maxsplit=1)
    hit = _read(parts[0]) if len(parts) > 1 else None
    if not hit:
        return _read(text)
    rest = parts[1].strip()
    if hit[1] or hit[0] == "final":
        return hit
    own = _OWN_NO.match(rest)
    if own:
        return hit[0], _int(own.group(1))
    return None if rest[:1].isdigit() and not _AMOUNT.match(rest) else hit


def _first(es: Iterable[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Of assessments with one name, the one still ahead."""
    es = list(es)
    return next((e for e in es if e.get("ahead")), es[0] if es else None)


def _number(e: dict[str, Any]) -> int:
    """The number in its own name ("Midterm 2"), else 0."""
    hit = named(e.get("name"))
    return hit[1] if hit else 0


def every(d: dict[str, Any], lib: Any = None) -> list[dict[str, Any]]:
    """The course's assessments (quizzes.of), and the ones announced without a week (examroom.find) that none of them
    is: a "Final" announced without its week is the syllabus's final (quizzes._told), not a second one, and "the
    midterm" of a course with two is one of them."""
    from . import quizzes
    from .examroom import find

    out = list(quizzes.of(d))
    have = {k for e in out for k in (e["key"], *(e.get("also") or []))}
    kinds = {e["kind"] for e in out}
    for x in (d.get("alerts") or {}).get("plan") or []:
        key = quizzes.assessment_key(x)
        if not x.get("week") and key not in have and (x["kind"] == "quiz" or x["no"] or x["kind"] not in kinds):
            e = find(d, key, lib)
            if e is not None:
                out.append(e)
    return out


def match(d: dict[str, Any], name: Any, lib: Any = None) -> Optional[dict[str, Any]]:
    """The course's assessment ``name`` means (its key works too), or None when none is meant for sure."""
    text = _fold(name)
    if not text:
        return None
    all_ = every(d, lib)
    hit = next((e for e in all_ if e.get("key") == str(name).strip()), None) or \
        _first(e for e in all_ if _fold(e["name"]) == text)
    if hit is not None:
        return hit
    what = named(name)
    if what is None:
        return None
    kind, no = what
    same = [e for e in all_ if e["kind"] == kind]
    if kind == "final":
        return _first(same)
    if no:
        return (next((e for e in same if e.get("no") == no), None)
                or (same[0] if kind == "midterm" and no == 1 and len(same) == 1 and not _number(same[0]) else None))
    if len(same) == 1:
        return same[0]
    plain = [e for e in same if not _number(e)]          # "Midterm" beside "Midterm 2"; two syllabus "Midterm Exam"s
    return _first(plain) if kind == "midterm" and plain else None


def brief(d: dict[str, Any], e: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """An assessment for the page: what a suggestion needs of it. ``listed``: among the dialogs' "For …"."""
    from . import quizzes

    if e is None:
        return None
    return {"key": e["key"], "name": e["name"], "kind": e["kind"], "weeks": list(e.get("weeks") or []),
            "weeks_from": e.get("weeks_from") or "", "ahead": bool(e.get("ahead")),
            "date": (e.get("on") or {}).get("date") or e.get("date") or "",
            "listed": any(x["key"] == e["key"] for x in quizzes.of(d))}


# ------------------------------------------------------------------ as the chat's AI reads them (knowledge.py)
_FROM = {"yours": "set by the student", "announced": "announced by the lecturer", "chat": "saved by the student from a chat",
         "guessed": "only the app's guess: nobody said it"}


def lines(d: dict[str, Any], lib: Any = None) -> list[str]:
    """One line for each quiz and exam: when it is, the weeks it covers and where they come from, its outcomes."""
    from .examroom import when
    from .plans import _week_span

    out = []
    for e in every(d, lib):
        on = e.get("on") or when(d, e, lib)
        day = on.get("date") or ""
        if on.get("from") == "class":
            held = "in class on " + " or ".join([day, *(on.get("others") or [])]) + " (the exact day was not announced)"
        elif on.get("from") == "week":
            held = f"from {day} to {on.get('end') or day} (the exam schedule has the exact day)"
        elif day:
            held = f"on {day}" + (f" at {on['time']}" if on.get("time") else "") \
                + (" (the day the student set)" if on.get("from") == "yours" else "")
        else:
            held = ""
        when_ = ", ".join(x for x in (f"week {e['week']}" if e.get("week") else "", held) if x) or "day not known"
        weeks = e.get("weeks") or []
        origin = _FROM.get(e.get("weeks_from") or "", "")
        if e.get("weeks_from") == "guessed" and e.get("guess_los"):
            origin += f", from the weeks that teach its outcomes LO{', LO'.join(map(str, e.get('los') or []))}"
        covers = f"covers {_week_span(weeks)} ({origin})" if weeks else "what it covers is not known"
        los = f"; outcomes LO{', LO'.join(map(str, e['los']))}" if e.get("los") else ""
        out.append(f"  {e['name']}: {when_}{'' if e.get('ahead') else ', over'}; {covers}{los}")
    return out
