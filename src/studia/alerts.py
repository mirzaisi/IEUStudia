"""What the lecturer said about quizzes, the midterm, the final, projects, homework and schedule changes (plus
other moments they stressed): found in the transcribed lectures and the IEULearn announcements of a course with
English + Turkish cue phrases, newest first. No AI involved, so it is instant and free, and every lecture item
links back to the exact moment in the transcript.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import threading
import unicodedata
from collections import defaultdict
from typing import Any, Iterable, Optional

from . import __version__, store
from .outputs.common import format_ts, is_too_short
from .outputs.highlights import _tr_lower
from .outputs.markdown import part_views

# (key, label, English cues, Turkish cues — matched on Turkish-lowercased text). Order = priority of the main category.
CATEGORIES: list[tuple[str, str, str, str]] = [
    ("final", "Final",
     r"\bfinal exams?\b|\bfinals? week\b|\b(?:in|on|for|before|after|until|till) the final\b(?!\s+(?!exams?\b)[a-z])|"
     r"\bthe final (?:includes?|covers?|will (?:include|cover))\b",
     r"\bfinal sınav\w*|\bfinal(?:de|da|e|den|dan|i|ı)\b"),
    ("midterm", "Midterm", r"\bmid-?terms?\b", r"\bara sınav\w*|\bvize\w*"),
    ("quiz", "Quiz", r"\b(?:pop )?quiz(?:zes)?\b", r"\bquiz\w*|\bküçük sınav\w*|\bkısa sınav\w*"),
    ("project", "Project",
     r"\b(?:your|the|a|our|term|group|final|course|semester|class|mini|team) projects?\b|\bprojects? (?:report|proposal|"
     r"deadline|presentation|submission|groups?|teams?|topics?|is due|are due|will be)\b|\bterm papers?\b|\blab reports?\b",
     r"\bproje(?:si|niz|nizi|nizin|ler|leri|yi|de|ye|nin)?\b|\brapor(?:u|unuz|unuzu|ları|larınızı)?\b"),
    ("homework", "Homework",
     r"\bhomeworks?\b|\bproblem sets?\b|\b(?:your|this|next|first|second|third|last) assignments?\b|"
     r"\bassignments? (?:is|are|will)\b|\bdue (?:date|on|next|by|tomorrow|tonight|today|this)\b|\bdeadlines?\b|"
     r"\b(?:your|late|online) submissions?\b|\bsubmissions? (?:deadline|date|link|portal|is|are|will)\b|"
     r"\bsubmit (?:it|them|your|before|by|until|via|through|online)\b",
     r"\bödev\w*|\bteslim\w*|\bson gün\w*|\bson tarih\w*"),
    ("exam", "Exam",
     r"\bexams?\b|\bexaminations?\b|\bwill be asked\b|\bi will ask\b|\bon the (?:test|exam)\b(?!\s+statistic)|"
     r"\b(?:you are|you're) (?:not )?responsible for\b|\bwill (?:not )?be (?:covered|included) (?:in|on)\b|"
     r"\blearning outcomes? \d|\bL\.?O\.? ?\d",
     r"\bsınav\w*|\bsorarım\b|\bsoracağım\b|\bsorumlusunuz\b|\bsorumlu (?:olacaksınız|değilsiniz)\b|\bbütünleme\w*"),
    ("schedule", "Schedule",
     r"\bno (?:class|lecture)\b|\b(?:class|classes|lecture|quiz|exam) (?:is|are|was|has been|will be) cancell?ed\b|"
     r"\bmake-?up (?:class|lecture|exam|quiz)\b|\breschedul\w*|\bpostpone\w*|\boffice hours?\b|\bclassroom (?:change|changed)\b",
     r"\bders yok\b|\biptal\w*|\btelafi\w*|\berteleme\w*|\bertelen\w*|\bderslik\w*"),
    ("important", "Important",
     r"\bimportant\b|\bcrucial\b|\bessential\b|\bpay attention\b|\bbe careful\b|\bdon'?t forget\b|\bdo not forget\b|"
     r"\bremember this\b|\bkeep in mind\b|\bcommon mistake\b|\bmake sure you\b",
     r"\bönemli\w*|\bdikkat\w*|\bunutmayın\w*|\bunutmayalım\b|\baklınızda\w*|\bmutlaka\b|\bkesinlikle\b"),
]
_RE = [(k, re.compile(en, re.I), re.compile(tr)) for k, _, en, tr in CATEGORIES]
_ANY_EN = re.compile("|".join(f"(?:{en})" for _, _, en, _ in CATEGORIES), re.I)   # one pass rules out most paragraphs
_ANY_TR = re.compile("|".join(f"(?:{tr})" for _, _, _, tr in CATEGORIES))
LABELS = {k: label for k, label, _, _ in CATEGORIES}
MAX_ITEMS = 120
SAME_POINT_S = 120      # the same category again within two minutes of a lecture = the same point, keep the first
# Each course's heads-up is kept in the library (meta "alerts:<course id>"), so a start doesn't read and scan every
# transcript again. Bump this when the matching or the items change (a new release finds them again anyway).
ALERTS_VERSION = 9          # 2: the plan's assessments carry the day an announcement gave; 3: a bare
                            # "I will ask" / "soracağım" is an exam cue only with an exam named; 4: the weeks an
                            # announcement says an assessment covers ("covers"); 5: the scope said in class ("scopes");
                            # 6: no negated or past-progress scope, vize, "weeks 1 to 6" (a scope's "first");
                            # 7: a range or "the first N weeks" only with a scope word governing it, a negation in
                            # the cue's clause only, "işlediğimiz yerler", "the final includes …"; 8: "covered",
                            # "the final will cover …"; 9 (5.0): a table's coverage column with weeks ("Kapsam" beside "Hafta"; not a make-up's week)

log = logging.getLogger("studia")
_cache: dict[str, tuple[Any, dict[str, Any]]] = {}
_cache_lock = threading.Lock()


def _turkish(text: str, lang: str) -> bool:
    return lang == "tr" or any(c in text for c in "çğışöüÇĞİŞÖÜ")


def matches(text: str, lang: str = "en") -> dict[str, tuple[int, int]]:
    """{category: (start, end) of its first cue} in priority order (final … important)."""
    if not text:
        return {}
    low = _tr_lower(text) if _turkish(text, lang) else None
    if not _ANY_EN.search(text) and (low is None or not _ANY_TR.search(low)):
        return {}
    out: dict[str, tuple[int, int]] = {}
    for key, en, tr in _RE:
        if key == "exam":
            m = _exam_cue(text, low, en, tr)
        else:
            m = en.search(text) or (tr.search(low) if low is not None else None)
        if m:
            out[key] = m.span()
    return out


# a passing "I will ask" / "soracağım" (the lecturer will ask the coordinator, a student asks a question) is no
# exam hint: it counts only when the paragraph names an exam too
_BARE_ASK = re.compile(r"i will ask|sorarım|soracağım")
_EXAM_NAMED_EN = re.compile(r"\b(?:exams?|examinations?|midterms?|final exams?|quiz(?:zes)?)\b", re.I)
_EXAM_NAMED_TR = re.compile(r"\bsınav\w*|\bvize\w*|\bfinal(?:de|da|e|i)?\b|\bquiz\w*|\bbütünleme\w*")


def _exam_cue(text: str, low: Optional[str], en: re.Pattern, tr: re.Pattern) -> Optional[re.Match]:
    named = bool(_EXAM_NAMED_EN.search(text) or (low is not None and _EXAM_NAMED_TR.search(low)))
    for rx, src in ((en, text), (tr, low)):
        for m in (rx.finditer(src) if src is not None else ()):
            if named or not _BARE_ASK.fullmatch(m.group(0).lower()):
                return m
    return None


def categories(text: str, lang: str = "en") -> list[str]:
    return list(matches(text, lang))


# ------------------------------------------------------------------ the scope said in class (4.3)
# "From the beginning of the term, that means week one, up to today, and also included", "that quiz is going to be on
# today's topics", "bugüne kadar işlediğimiz konular dahil", "up to and including week 6": a cut-off said in class, with
# a quiz or an exam named in the passage or the one next to it. It is read on text folded one letter for one (_fold1:
# "bugüne" → "bugune", "İ"/"I"/"ı" → "i"), so a match's place is its place in the passage. taught.py turns it into
# weeks (the day said, then the weeks and the page class had reached by then); the Exam room offers them with the quote.
# Lecture talk that only sounds like one is no scope: past progress ("up to now we have covered circuits"), a negation
# ("the quiz will not include today's topics", "bu derse kadar olan konular dahil değil"), "no quiz until week 4",
# "sonuçlar 2 haftaya kadar açıklanır" (within two weeks), a question from today's lecture in the final, when an exam
# is held or what was done ("the midterm exams are in weeks 8 to 9", "in the first two weeks we studied vectors").
_NUMBER_WORDS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen "
                                            "fourteen fifteen sixteen".split(), start=1)}
_TR_NUMBERS = {w: i for i, w in enumerate("bir iki uc dort bes alti yedi sekiz dokuz on".split(), start=1)}
_TR_NUMBERS.update({f"on {w}": 10 + i for w, i in list(_TR_NUMBERS.items())[:6]})            # on bir … on altı
_TR_ORDINALS = {w: i for i, w in enumerate("birinci ikinci ucuncu dorduncu besinci altinci yedinci sekizinci "
                                           "dokuzuncu onuncu".split(), start=1)}
_TR_ORDINALS.update({f"on {w}": 10 + i for w, i in list(_TR_ORDINALS.items())[:6]})          # on birinci … on altıncı


def _words(table: dict[str, int]) -> str:
    """A table's words as alternatives, the longest first ("sixteen" before "six", "on bir" before "on")."""
    return "|".join(w.replace(" ", r"\s+") for w in sorted(table, key=len, reverse=True))


_NUM = r"(?:\d{1,2}|" + _words(_NUMBER_WORDS) + r")"
_TR_NUM = r"(?:\d{1,2}|" + _words(_TR_NUMBERS) + r")"
# a Turkish ordinal: "6." or "6'ncı" (a bare "6" only before the topics: "2 haftaya kadar" is "within two weeks",
# "6 haftaya kadar olan konular" is no time span), "altıncı"
_TR_ORD = r"(?:(?<![\d.])\d{1,2}\s*(?:\.|['’]?[iu]?nc[iu]\b)|\b(?:" + _words(_TR_ORDINALS) + r"))"
# an explicit last week: "up to (and including) week 6", "until the end of week six", "weeks 1 to 6", "the first six
# weeks", "6. haftaya kadar", "altıncı haftanın sonuna kadar", "6. hafta dahil", "ilk 6 hafta", "6 haftaya kadar olan
# konular". A range or the first weeks is a scope only with a scope word governing it (scope_cue: _GOVERN_EN/_TR).
_SCOPE_WEEK = re.compile(r"\b(?:up\s+(?:to|until)|until|till|through|thru)\s+(?:and\s+includ\w*\s*[.,]?\s*)?"
                         r"(?:the\s+(?:end\s+of\s+)?)?week\s*(?P<en>" + _NUM + r")\b"
                         r"|\bweeks?\s+(?P<a>" + _NUM + r")(?:\s+(?:to|through|thru|until|till)\s+|\s*[-–]\s*)"
                         r"(?:week\s+)?(?P<b>" + _NUM + r")\b"
                         r"|\bfirst\s+(?P<first>" + _NUM + r")\s+weeks\b|\bilk\s+(?P<ilk>" + _TR_NUM + r")\s+hafta"
                         r"|(?P<tr>" + _TR_ORD + r")\s*hafta(?:ya|nin\s+sonuna)\s+kadar\b"
                         r"|(?P<trd>" + _TR_ORD + r")\s*hafta(?:\s+d[ae])?\s+dahil"
                         r"|(?<![\w.])(?P<trn>" + _TR_NUM + r")\s*haftaya\s+kadar(?=(?:ki|\s+olan)\s+(?:konu|her\s+sey|"
                         r"yer|kisim|kism|bolum|unite))")
# what must govern a range or "the first N weeks" for it to be a scope: a scope word right before it in its clause
# ("covers weeks 1 to 6", "on the first six weeks", "from weeks 1 to 6", "study weeks 3 to 5", "responsible for the
# first five weeks"; not "is"/"are": "midterm week is week 8 to 9", "the midterm exams are in weeks 8 to 9"), and for
# "ilk N hafta" kapsa/dahil/sorumlu/var within two words after it ("ilk altı haftayı kapsıyor", "ilk 6 hafta var";
# not "ilk iki hafta giriş yaptık")
_GOVERN_EN = re.compile(r"\b(?:cover(?:s|ing)?|includ(?:e|es|ing)|on|from|about|study|studying|responsible\s+for)\s+"
                        r"(?:all\s+(?:of\s+)?|everything\s+(?:in|from)\s+)?(?:the\s+)?$")
_GOVERN_TR = re.compile(r"^\w*(?:\s+\w+){0,2}?\s*(?:kaps|dahil|sorumlu|var\b)")
# the day it is said is the last ("up to today", "bu derse kadar", "today's topics are included"; not "until this week
# ends")
_SCOPE_UPTO = re.compile(
    r"\b(?:up\s+(?:to|until)|until|till|through)\s+(?:and\s+includ\w*\s+)?(?:today|now|this\s+(?:lecture|class|lesson|"
    r"session|week|point))\b(?!\s+(?:ends?|is\s+over|finishes))"
    r"|\b(?:including|included|includes|include)\s+(?:today|this\s+(?:lecture|class|lesson|week))\b"
    r"|\btoday'?s?\s+(?:topics?|lectures?|class|lesson|material|subjects?)\s+(?:(?:is|are|will|be|also|too|as\s+well)\s+)*"
    r"(?:included|on\s+the\s+(?:exam|quiz|midterm|final))"
    r"|\beverything\s+(?:that\s+)?we(?:'ve|\s+have)?\s+(?:covered|done|seen|learned|learnt|discussed)\s+(?:so\s+far|until\s+now|"
    r"up\s+to\s+now|till\s+now)\b"
    r"|\bbugune\s+kadar(?:ki)?\b|\bbu\s+(?:derse|haftaya|konuya|gune|noktaya)\s+kadar(?:ki)?\b|\bsu\s+ana\s+kadar(?:ki)?\b"
    r"|\bbu\s+haftanin\s+sonuna\s+kadar(?:ki)?\b"
    r"|\bbugunku\s+(?:ders|konu)\w*\s+(?:de\s+|da\s+)?dahil|\bbugun\s+(?:isledigimiz|anlattigim|gordugumuz)\s+"
    r"konu\w*\s+(?:de\s+|da\s+)?dahil")
# only that day's topics ("the quiz is going to be on today's topics", "quiz bugünkü konulardan", "bugünkü dersten"):
# a quiz's scope only (_find; "a question from today's lecture in the final" is no cut-off)
_SCOPE_ONLY = re.compile(r"\b(?:on|about|from|covers?|covering)\s+(?:the\s+)?(?:topics?\s+(?:of|from)\s+)?today'?s?\s+"
                         r"(?:topics?|lectures?|class|lesson|material|subjects?)\b"
                         r"|\bbugunku\s+(?:ders|konu)\w*(?:den|dan|ten|tan)\b"
                         r"|\bbugun\s+(?:isledigimiz|anlattigim|gordugumuz)\s+konu\w*(?:den|dan|ten|tan)\b")
# from the term's start ("from the beginning of the term, that means week one", "baştan", "ilk haftadan")
_FROM_START = re.compile(r"\bfrom\s+(?:the\s+)?(?:very\s+)?(?:beginning|start|first\s+week|week\s+(?:one|1))\b"
                         r"|\bstarting\s+(?:from\s+)?(?:the\s+)?(?:beginning|week\s+(?:one|1))\b|\b(?:en\s+)?bastan\b"
                         r"|\bilk\s+haftadan\b|(?<![\d.])1\s*\.?\s*haftadan\b|\bdonem(?:in)?\s+basindan\b")
# a question about the class, not the exam ("any questions so far?", "is it clear up to now?", "anlaşıldı mı?")
_CHECKING = re.compile(r"\b(?:any|have\s+(?:a|any)|do\s+you\s+have)\s+(?:questions?|problems?|comments?)\b|\bclear\b|"
                       r"\bunderstand|\banlasild|\bsoru(?:su|nuz)?\s+var\s+mi")
# a negation is looked for in the cue's own clause: the sentence cut at , ; : and at so/but/because/ama/fakat/çünkü
# (transcripts join clauses with commas: "Don't forget, the midterm covers everything up to today" and "bu haftaya kadar
# olan konular sınava dahil, başka konu yok" are scopes)
_CLAUSE_END = re.compile(r"[,;:]|\b(?:so|but|because|ama|fakat|cunku)\b")
# English before the cue ("there is no quiz until week 4", "won't cover"; not "No, …" or "not only"), or a negated
# "is/will" just after it, as its own predicate ("everything up to today is not on the quiz"; not "the quiz covers up
# to week 4 and I will not give a formula sheet"); Turkish after it ("… dahil değil", "… quiz yok", the -mA- of a
# verb: "çıkmayacak", "dahil etmeyeceğim", "kapsamaz", "sorulmasın"; not the question tag "değil mi")
_NEG_EN = re.compile(r"\bnot\b(?!\s+only)|\bnever\b|\bcannot\b|\bno\b(?!\s*,)|n['’]t\b")
_NEG_EN_AFTER = re.compile(r"\W*(?:(?!(?:and|or|then|i|we|you|they|he|she|it)\b)\w+\W+){0,2}?"
                           r"(?:(?:is|are|was|were|will|would|do|does|did)\s+not\b|"
                           r"(?:isn|aren|wasn|weren|won|wouldn|don|doesn|didn)['’]t\b)")
_NEG_TR = re.compile(r"\bdegil(?!\s+mi\b)\w*|\byok\b|\b\w+m[ae](?:y[ae]c[ae][kg]\w*|z(?:lar|ler)?\b|d[iu]\w*|s[iu]n\b)")
# an exam word that is about something else: its papers, results, grades, date or room ("vize notları 1. haftaya kadar
# açıklanacak")
_NOT_ITS_TOPICS = (r"(?!\s+(?:papers?|results?|grades?|dates?|rooms?|halls?|notlar\w*|sonuc\w*|kagit\w*|"
                   r"tarih\w*)\b)")
# words that make it about the exam, in the cue's sentence or the one before ("we have been doing circuits up to now"
# is not a scope; "please study from the beginning up to now" is). Not progress told in the past ("we have covered",
# "we studied", "çalıştığımız"), and whole words ("examples" is no exam).
_SCOPE_SAYS = re.compile(r"\b(?:stud(?:y|ying)|(?:exams?|quiz\w*|midterms?|finals?|sinav\w*|vize\w*|butunleme\w*)\b"
                         + _NOT_ITS_TOPICS + r"|responsible|cover(?:s|ing)?|(?:be|is|are|been)\s+covered|includ\w*|"
                         r"ask(?:ed)?|calis(?!tik\b|tigimiz)\w*|sorumlu\w*|dahil\w*|kapsa\w*|sorulacak\w*|"
                         r"cikacak\w*)\b")
# "up to today" says what is in it, in its own sentence: everything, the topics, included, covers, study, "the midterm
# is …", "konular", "her şey", "işlediğimiz yerler", "bölümler", "anlattıklarım" ("bugüne kadar gördüğümüz örnekler
# kolaydı, vizede daha zor sorular çıkacak" is no scope; not a bare "questions": "a typical exam question")
_SCOPE_WHAT = re.compile(r"\b(?:everything|all\s+(?:the\s+)?(?:topics?|material|chapters?)|topics?|material|chapters?|"
                         r"subjects?|includ\w*|cover(?:s|ing)?|(?:be|is|are|been)\s+covered|stud(?:y|ying)|responsible|"
                         r"(?:for|in|on)\s+the\s+(?:exams?|quiz\w*|midterms?|finals?)|"
                         r"(?:exams?|quiz\w*|midterms?|finals?)\s+(?:is|are|will\s+be|covers?)|"
                         r"(?:exams?|quiz\w*|midterms?|finals?)\s+questions?\s+(?:are|will\s+be)|"
                         r"konu\w*|her\s+sey\w*|hepsi\w*|tum\w*|dahil\w*|kapsa\w*|sorumlu\w*|calisin\w*|"
                         r"yer(?:ler)?\w*|kisim\w*|kism\w*|bolum\w*|unite\w*|(?:anlatt|isled|gord)\w*(?:ler|lar)\w*)\b")
# else "up to today" is a scope when an exam is named in its clause or the one before ("we will have the midterm next
# week, up to today's lecture", "midterm sınavı bugüne kadar"; not "exam question", "exam results") and its clause tells
# no progress in the past ("bugüne kadar gördüğümüz örnekler kolaydı", "we did")
_EXAM_HERE = re.compile(r"\b(?:exams?|quiz\w*|midterms?|finals?|sinav\w*|vize\w*)\b"
                        r"(?!\s+(?:questions?|examples?|papers?|results?|grades?|dates?|rooms?|halls?|notlar\w*|"
                        r"sonuc\w*|kagit\w*|sorular\w*|tarih\w*))")
_PAST = re.compile(r"\b(?!simdi\b|kendi\b|haydi\b)\w+(?:y?d|t)[iu](?:k|m|n|niz|nuz)?\b|\b(?:was|were|did|had)\b")
SCOPE_KINDS = ("final", "midterm", "quiz", "exam")
SCOPE_RELS = ("week", "only", "upto")
# a word every cut-off has, looked for first (most passages have none: the heads-up reads every passage of a course)
_SCOPE_ANY = re.compile(r"up\s+(?:to|until)|until|till|through|thru|includ|today|everything|kadar|dahil|bug[uü]n|"
                        r"first\s+\w+\s+weeks|weeks?\s+\w+\s*(?:to\b|[-–])|hafta")
_FOLD1 = str.maketrans({"I": "i", "İ": "i", "ı": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g", "ü": "u", "Ü": "u",
                        "ö": "o", "Ö": "o", "ç": "c", "Ç": "c", "â": "a", "Â": "a", "î": "i", "Î": "i", "û": "u", "Û": "u"})


def _fold1(text: str) -> str:
    """Lower case without accents, one letter for one (a match's place stays its place in the text)."""
    low = text.translate(_FOLD1).lower()
    if low.isascii() and len(low) == len(text):
        return low
    out = []
    for c in text:
        if c in "Iİı":
            out.append("i")
            continue
        d = unicodedata.normalize("NFKD", c.lower()[:1] or c)
        out.append(next((x for x in d if not unicodedata.combining(x)), c)[:1] or c)
    return "".join(out)


def _number(said: str, table: dict[str, int]) -> int:
    """ "6", "six", "altı", "6.", "6'ncı", "on birinci" → the number."""
    digits = re.match(r"\d+", said)
    return int(digits.group()) if digits else table.get(" ".join(said.split()), 0)


def _weeks_said(m: re.Match) -> tuple[int, int, bool]:
    """An explicit cue's (first week said or 0, last week, from week 1)."""
    g = m.groupdict()
    if g["a"]:
        first = _number(g["a"], _NUMBER_WORDS)
        return first, _number(g["b"], _NUMBER_WORDS), first == 1
    if g["first"] or g["ilk"]:
        return 1, _number(g["first"], _NUMBER_WORDS) if g["first"] else _number(g["ilk"], _TR_NUMBERS), True
    if g["en"]:
        return 0, _number(g["en"], _NUMBER_WORDS), False
    if g["trn"]:
        return 0, _number(g["trn"], _TR_NUMBERS), False
    return 0, _number(g["tr"] or g["trd"], _TR_ORDINALS), False


def _clause(low: str, a: int, b: int, start: int, end: int) -> tuple[int, int]:
    """Where the clause around ``low[start:end]`` starts and ends, within its sentence ``low[a:b]``."""
    cs = a
    for m in _CLAUSE_END.finditer(low, a, start):
        cs = m.end()
    m = _CLAUSE_END.search(low, end, b)
    return cs, (m.start() if m else b)


def scope_cue(text: str, rels: tuple[str, ...] = SCOPE_RELS) -> Optional[dict[str, Any]]:
    """A cut-off said in class in this passage: {"rel": "week" (an explicit last week, "week"), "upto" (up to the day
    it was said) or "only" (that day's topics), "week", "first" (the first week, when one was said: "weeks 3 to 6"),
    "from_start" (from week 1), "span" (the cue's place)}; None for none, for one in a question about the class ("any
    questions up to now?") and for one said with a negation in its clause ("there is no quiz until week 4"). Of the
    explicit weeks said, a last week ("up to week 5") goes before a range ("weeks 3 to 6") and a range before "the first
    N weeks", whatever their order ("the first two weeks were review, the quiz covers up to week 5"). ``rels``: the
    kinds looked for."""
    if not text or not _SCOPE_ANY.search(text.lower()):
        return None
    low = _fold1(text)
    for rel, rx in (("week", _SCOPE_WEEK), ("only", _SCOPE_ONLY), ("upto", _SCOPE_UPTO)):
        if rel not in rels:
            continue
        found: list[tuple[tuple[int, int], dict[str, Any]]] = []
        for m in rx.finditer(low):
            a = max([low.rfind(x, 0, m.start()) for x in ".!?\n"]) + 1
            ends = [i for i in (low.find(x, m.end()) for x in ".!?\n") if i >= 0]
            b = min(ends) if ends else len(low)
            sentence = low[a:b + 1]
            ca, cb = _clause(low, a, b, m.start(), m.end())
            if (_CHECKING.search(sentence) or _NEG_EN.search(low[ca:m.end()]) or _NEG_EN_AFTER.match(low[m.end():cb])
                    or _NEG_TR.search(low[m.start():cb])):
                continue
            before = max([low.rfind(x, 0, max(0, a - 1)) for x in ".!?\n"]) + 1
            if not _SCOPE_SAYS.search(low[before:b + 1]):
                continue
            if rel == "upto" and not _SCOPE_WHAT.search(sentence):
                pa = _clause(low, a, b, ca - 1, ca - 1)[0] if ca > a else ca          # (the clause before)
                if not _EXAM_HERE.search(low[pa:cb]) or _PAST.search(low[ca:cb]):
                    continue
            prio = 0
            if rel == "week":
                g = m.groupdict()
                if g["a"] or g["first"]:
                    if not _GOVERN_EN.search(low[ca:m.start()]):
                        continue
                    prio = 1 if g["a"] else 2
                elif g["ilk"]:
                    if not _GOVERN_TR.search(low[m.end():cb]):
                        continue
                    prio = 2
            first, week, from_start = _weeks_said(m) if rel == "week" else (0, 0, False)
            if rel == "week" and not (1 <= week <= 20 and first <= week):
                continue
            # from week 1: said in its sentence, or in the one before when that one is about the exam too ("let me
            # solve it again from the beginning. For the quiz, study everything up to today" is not)
            prev = low[before:a]
            from_start = from_start or bool(_FROM_START.search(sentence)) or bool(
                _SCOPE_SAYS.search(prev) and _FROM_START.search(low[before:b + 1]))
            found.append(((prio, m.start()), {"rel": rel, "week": week, "first": first, "from_start": from_start,
                                              "span": [m.start(), m.end()]}))
        if found:
            return min(found, key=lambda f: f[0])[1]
    return None


def scope_kind(*texts: str) -> str:
    """The quiz or exam a passage (or else the ones next to it) names: "final", "midterm", "quiz", "exam" or "". With
    the Turkish names too, a passage without a Turkish letter included ("Vize 6. hafta dahil.")."""
    for text in texts:
        cats = matches(text or "", "tr")
        kind = next((k for k in SCOPE_KINDS if k in cats), "")
        if kind:
            return kind
    return ""


def _excerpt(text: str, span: tuple[int, int], limit: int) -> tuple[str, list[int]]:
    """About ``limit`` characters around the cue, snapped to a sentence or word start; returns the excerpt and
    where the cue sits inside it (for highlighting)."""
    a, b = span
    if len(text) <= limit:
        return text, [a, b]
    start = max(0, a - limit // 3)
    end = min(len(text), start + limit)
    start = max(0, end - limit)
    if start > 0:
        cut = max([text.rfind(sep, start, a) + len(sep) for sep in (". ", "? ", "! ", "\n") if text.rfind(sep, start, a) >= 0],
                  default=-1)
        if cut > 0:
            start = cut
        else:
            sp = text.find(" ", start)
            start = sp + 1 if 0 <= sp < a else start
    if end < len(text):
        sp = text.rfind(" ", b, end)
        end = sp if sp > b else end
    seg = text[start:end]
    lead = len(seg) - len(seg.lstrip())
    pre = "…" if start > 0 else ""
    out = pre + seg.strip() + ("…" if end < len(text) else "")
    off = len(pre) + (a - start - lead)
    return out, [off, off + (b - a)]


def _tidy(text: str) -> str:
    """Announcement text for an excerpt: no separator lines (-----, ____), no **bold** markers, no blank lines."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^\s*[-_=*~·.]{3,}\s*$", "", text)
    text = re.sub(r"[-_=~]{4,}", " ", text)
    return re.sub(r"[ \t]*\n\s*", "\n", text).strip()


def _item(cats: dict[str, tuple[int, int]], text: str, limit: int, **extra: Any) -> dict[str, Any]:
    main = next(iter(cats))
    excerpt, hl = _excerpt(text, cats[main], limit)
    return {"category": main, "categories": list(cats), "text": excerpt, "hl": hl, **extra}


def _signature(lib: Any, course_id: str, recs: list[Any], done: set[str]) -> tuple[Any, list[dict[str, Any]]]:
    """Everything the heads-up is found from: the transcripts (by their file's time), what of each recording the
    parts and the items use, and the announcements."""
    files = []
    for r in recs:
        if r.delivery_id in done:
            try:
                files.append((r.delivery_id, store.transcript_path(r.delivery_id).stat().st_mtime_ns))
            except OSError:
                files.append((r.delivery_id, 0))
    flags = tuple(sorted((r.delivery_id, r.start.isoformat(), r.kind, r.viewer_url, bool(r.hidden),
                          r.duplicate_of or "", is_too_short(r)) for r in recs))
    anns = lib.announcements(course_id)
    return (tuple(sorted(files)), flags,
            tuple((a["id"], a["posted_at"], a["first_seen"], bool(a["is_new"]), a["title"], a["body"])
                  for a in anns)), anns


def _kept(lib: Any, course_id: str, key: str) -> Optional[dict[str, Any]]:
    """The heads-up kept in the library at an earlier start, if it was found from the same signature."""
    try:
        saved = json.loads(lib.get_meta(f"alerts:{course_id}") or "null")
    except Exception:  # noqa: BLE001 - only a shortcut: find it again
        log.debug("kept heads-up unreadable", exc_info=True)
        return None
    return saved["result"] if isinstance(saved, dict) and saved.get("key") == key else None


def _keep(lib: Any, course_id: str, key: str, result: dict[str, Any]) -> None:
    try:
        lib.set_meta(f"alerts:{course_id}", json.dumps({"key": key, "result": result}, ensure_ascii=False))
    except Exception:  # noqa: BLE001 - found again at the next start
        log.debug("heads-up not kept", exc_info=True)


def course_alerts(lib: Any, course_id: str, recordings: Optional[Iterable[Any]] = None) -> dict[str, Any]:
    """{"items": [...newest first], "counts": {category: n}, "total": n} for one course (cached, also between
    starts, until a transcript, a recording or an announcement changes)."""
    recs = list(recordings if recordings is not None else lib.recordings(course_id))
    done = lib.transcribed_ids()
    sig, anns = _signature(lib, course_id, recs, done)
    with _cache_lock:
        hit = _cache.get(course_id)
        if hit and hit[0] == sig:
            return hit[1]
    key = hashlib.sha256(repr((ALERTS_VERSION, __version__, sig)).encode("utf-8")).hexdigest()
    result = _kept(lib, course_id, key)
    if result is None:
        result = _find(recs, done, anns)
        _keep(lib, course_id, key, result)
    with _cache_lock:
        _cache[course_id] = (sig, result)
    return result


def _find(recs: list[Any], done: set[str], anns: list[dict[str, Any]]) -> dict[str, Any]:
    """Read the course's transcripts and announcements for the heads-up (course_alerts keeps what this finds)."""
    by_day: dict[str, list[Any]] = defaultdict(list)
    for r in recs:
        by_day[r.day_key].append(r)
    items: list[dict[str, Any]] = []
    scopes: list[dict[str, Any]] = []
    for key, day_recs in by_day.items():
        ids = [r.delivery_id for r in day_recs if r.delivery_id in done]
        if not ids:
            continue
        for p in part_views(day_recs, store.load_transcripts(ids)):
            last: dict[str, float] = {}
            paras = p.paragraphs
            for i, para in enumerate(paras):
                cue = scope_cue(para.text)
                kind = scope_kind(para.text, *(x.text for x in paras[max(0, i - 1):i + 2] if x is not para)) if cue else ""
                if cue and kind and cue["rel"] == "only" and kind != "quiz":
                    # (only that day's topics: a quiz's scope; "a question from today's lecture in the final" is none)
                    cue = scope_cue(para.text, rels=("week", "upto"))
                if cue and kind:
                    excerpt, hl = _excerpt(para.text, tuple(cue["span"]), 260)
                    scopes.append({"kind": kind, "rel": cue["rel"], "week": cue["week"], "first": cue["first"],
                                   "from_start": cue["from_start"],
                                   "text": excerpt, "hl": hl, "lang": para.lang, "day_key": key, "part": p.index,
                                   "t": round(para.start, 1), "ts": format_ts(para.start), "viewer_url": p.rec.viewer_url,
                                   "date": (p.rec.start + dt.timedelta(seconds=para.start)).isoformat(timespec="minutes")})
                cats = matches(para.text, para.lang)
                if not cats:
                    continue
                main = next(iter(cats))
                if para.start - last.get(main, -1e9) < SAME_POINT_S:
                    last[main] = para.start
                    continue
                last[main] = para.start
                date = (p.rec.start + dt.timedelta(seconds=para.start)).isoformat(timespec="minutes")
                items.append(_item(cats, para.text, 260, source="lecture", lang=para.lang, day_key=key, part=p.index,
                                   t=round(para.start, 1), ts=format_ts(para.start), viewer_url=p.rec.viewer_url,
                                   date=date))
    for a in anns:
        body = _tidy(a["body"] or "") or a["title"]
        title_cats = matches(a["title"])
        body_cats = matches(body)
        if not title_cats and not body_cats:
            continue
        order = list(title_cats) + [k for k in body_cats if k not in title_cats]   # the title says what it's about
        main = order[0]
        if main in body_cats:
            excerpt, hl = _excerpt(body, body_cats[main], 320)
        else:
            excerpt, hl = body[:320] + ("…" if len(body) > 320 else ""), [0, 0]
        items.append({"category": main, "categories": order, "text": excerpt, "hl": hl, "source": "announcement",
                      "title": a["title"], "lang": "tr" if _turkish(body, "") else "en", "announcement_id": a["id"],
                      "date": a["posted_at"] or a["first_seen"] or "", "is_new": bool(a["is_new"])})
    items.sort(key=lambda x: x["date"] or "", reverse=True)
    counts: dict[str, int] = defaultdict(int)
    for it in items:
        counts[it["category"]] += 1
    scopes.sort(key=lambda x: x["date"], reverse=True)
    plan, covered = _announced(anns)
    return {"items": items[:MAX_ITEMS], "counts": dict(counts), "total": len(items), "plan": plan, "covered": covered,
            "scopes": scopes[:40]}


# ------------------------------------------------------------------ the assessment plan: which week, which LOs
# Lecturers post it as a table (cells become lines: "Quiz 1" / "5. hafta" / "LO1–LO2"), as list items, as prose
# ("quizzes … in weeks 3, 5, 10 and 12") or in a note about one quiz ("About Quiz 1": "… Learning Outcome 2 …").
# The text is folded first (_fold), so the patterns spell ı as i.
# a month after a day ("Midterm - 2 December", "Quiz 2 - 3 Kasım", "3 Ara" as IEULearn shortens it): that day is no
# midterm or quiz number. In "Midterm 1 Nov 3" the day comes after the month; "may" is the month only where it can't
# be the verb ("Midterm 2 may be…"), and a Turkish month only as a word of its own or with a suffix ("Kasımda").
_MONTH = (r"(?:(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|oca|[sş]ub|nis|haz|tem|a[gğ]u|eyl|eki|kas)\b|ara\b(?!\s*sinav)|"
          r"may\b(?=\s*(?:$|[^\w\s]|\d|(?:at|in|on|will|is|covers|covering|"
          r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?|pazartesi|sali|[cç]ar[sş]amba|"
          r"per[sş]embe|cuma(?:rtesi)?|pazar)\b))|"
          r"(?:ocak|[sş]ubat|mart|nisan|mayis|haziran|temmuz|a[gğ]ustos|eyl[uü]l|ekim|kasim|aralik)(?:[dt][ae]n?)?\b)"
          r"(?!\s*\.?\s*\d{1,2}(?![\d:]|\.\d))")
# a midterm and its number: "Midterm 1", "Midterm Exam 2", "Midterm-1", "Midterm II", "1. vize", "ara sınavı 2"
# (a Roman numeral only where it ends the name, so "the midterm I will…" is no "Midterm 1" and the ı of "Ara Sınavı"
# no I; "2 hours", "2 saatlik", "3. şube" and a date such as "2.12.2026" give no number, "Midterm 1 study guide" does)
_MID = (r"(?:([1-3])\s*\.\s*)?(ara sinavi?|midterm|vize)(?:\s*(?:exam(?:ination)?|sinavi))?"
        r"(?:\s*[#-]?\s*([1-3]\b(?![./:]\d)(?!\s*\.?\s*(?:hafta|g[uü]n|oturum|[sş]ube|saat|(?:th|st|nd|rd|hours?)\b|"
        + _MONTH + r"))|(?<=[\s#-])i{1,3}\b(?=\s*(?:$|[:,./()–—-]|week|hafta))))?")
_A_NAME = re.compile(r"^(?:(quiz|kisa sinav|küçük sinav)\s*#?\s*(\d{1,2})\b|" + _MID + r"|(final)\b)")
_A_ANY = re.compile(r"\b(?:(quiz)\s*#?\s*(\d{1,2})\b|" + _MID + r"|(final)(?= exam| sinav))")
# another assessment named further on in a row: "Quiz 1: Week 3, Quiz 2: Week 5", "Midterm: Week 8. Quiz 2: Week 10."
_NEXT_NAME = re.compile(r"[,;.]\s+(?=(?:quiz|kisa sinav|küçük sinav)\s*#?\s*\d{1,2}\b|(?:[1-3]\s*\.\s*)?"
                        r"(?:ara sinavi?|midterm|vize)\b|final\b)")
# ordinals, written the way the rest reads them: "1st Quiz 4th Week" → "quiz 1 week 4", "the 10th week" → "the week
# 10", "2nd midterm" and "second midterm" → "midterm 2", and a row starting "1. Quiz" (Turkish) → "quiz 1"
_ORDINAL = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\s+(quiz|week|midterm)\b")
_WORD_ORDINAL = re.compile(r"\b(first|second|third|fourth|fifth)\s+(quiz|midterm)\b")
_NTH = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
_DOT_QUIZ = re.compile(r"(?m)^(\d{1,2})\s*\.\s*(quiz)\b")
# "week 5" (not "weeks 1-4": that is what it covers, not when it is held)
_WEEK = re.compile(r"\b(\d{1,2})\s*\.\s*hafta|\bweek\s*(\d{1,2})\b|\bhafta\s*(\d{1,2})\b")
_IN_LIST = re.compile(r"\d{1,2}\s*\.?\s*(?:,|ve|and|&)\s*$")      # "3., 5., 10. ve 12. hafta": a list of weeks
# "1-7. haftalar": the weeks it covers (three weeks or more; "8-9. haftalarda" is a two-week exam period, held in its
# last week; not a time or a date before a dash: "14:00 - 10. hafta", "12.11.2025 - 8. hafta")
_RANGE_TO = re.compile(r"(?<![\d.:/])(\d{1,2})\s*\.?\s*[-–]\s*$")
_TR_COVERS = re.compile(r"[\w'’]*\s+(?:\w+\s+){0,2}?(?:konu|kapsa)")   # "5. haftanın konularını kapsar": what it covers
_LO_RANGE = re.compile(r"\blo\s*(\d{1,2})\s*[–—-]\s*(?:lo\s*)?(\d{1,2})\b")
_LO_ONE = re.compile(r"\b(?:los?|learning outcomes?|öğrenme çiktisi)\s*(\d{1,2})\b")
_QUIZ_WEEKS = re.compile(r"\bquiz\w*\b[^.]{0,200}?\bweeks?\s+((?:\d{1,2}\s*(?:,|and|&)\s*)+\d{1,2})\b")
# the same in Turkish: "Quiz 1–4 / 3., 5., 10. ve 12. haftalarda", "Quizler 3., 5., 10. ve 12. haftalarda yapılır" (every
# week an ordinal: in "Quiz 3, 8. ve 9. haftaların…" the 3 is the quiz), not "… 2., 4. ve 6. haftaların konularını
# kapsar" or "… haftalarda işlenen konular" (what they cover)
_QUIZ_WEEKS_TR = re.compile(r"\bquiz\w*\b[^.]{0,200}?((?:\d{1,2}\s*\.\s*(?:,|ve)\s*)+\d{1,2})\s*\.\s*"
                            r"hafta(?:lar(?:da)?|da)\b(?!\s*(?:\w+\s+){0,2}?(?:konu|kapsa))")
# a sentence saying when an assessment it names is held: "Quiz 2 has been moved to week 10", "the midterm will be held
# in the 8th week", "Quiz 2 10. haftaya ertelendi" (not what it covers, and not a make-up, its results or "not held")
_HELD = re.compile(r"\b(?:held|given|takes? place|taking place|postponed|moved|rescheduled|shifted|delayed)\b"
                   r"(?:(?!cover|includ|kapsa)[^.;\n]){0,40}?\b(?:to|in|on|during|until|into)\s+(?:the\s+)?week\s*(\d{1,2})\b"
                   r"|\b(\d{1,2})\s*\.\s*hafta(?:ya|da)\s+(?:\w+\s+){0,2}?(?:ertelen|al[iı]n|ta[sş][iı]n|yap[iı]l|"
                   r"ger[cç]ekle[sş])")
_NOT_WHEN = re.compile(r"make-?up|telafi|mazeret|b[uü]t[uü]nleme|results?|grades?|scores?|sonu[cç]|\bnot\b|cannot|"
                       r"n't\b|cancel|iptal")
# where a sentence ends ("10. haftaya" and "1. vize" go on)
_SENTENCE = re.compile(r"\n|[;!?](?=\s|$)|\.(?=\s|$)(?!\s*(?:hafta|vize|ara sinav))")
_QUIZ_NOS = re.compile(r"\bquiz(?:zes)?\s*#?\s*(\d{1,2}(?:\s*(?:,|and|&|ve|-|–|to|through)\s*(?:quiz\s*)?#?\s*"
                       r"\d{1,2}\b(?![./:]\d)(?![^\S\n]*" + _MONTH + r"))*)\b")   # (a month in the next cell isn't)
# "… will cover the topics of weeks 2, 4, 6 and 8": what the quizzes cover, not when they are held
_COVERS = re.compile(r"\bcover\w*\s+(?:(?!(?:held|given|take|taken|place|scheduled|be|on|during)\b)\w+\s+){0,6}"
                     r"weeks?\s*$")
_ROMAN = {"i": 1, "ii": 2, "iii": 3}
# the day an assessment is held on, as an announcement says it ("2. quizimiz 6 Kasım Cuma günü yapılacaktır", "Our 2nd
# quiz will be held on Friday, November 6", "Midterm sınavımız 8 Kasım Pazar 17:30", a row "Quiz 2 / 3 Kasım"); not a
# day its papers are shown or its results come, a make-up, a holiday that moved it, or what it covers
_NOT_ON = re.compile(r"make-?up|telafi|mazeret|b[uü]t[uü]nleme|results?|grades?|scores?|sonu[cç]|\bnot(?:lar)?\w*|"
                     r"papers?|k[aâ]g[iı]t|kagit|incele|review|itiraz|solutions?|[cç][oö]z[uü]m|answers?|cevap|cover|"
                     r"kapsa|cancel|iptal|n't\b|\bno (?:quiz|exam|midterm|final)|yap[iı]lmayacak|holiday|tatil|bayram")
# the weeks an assessment covers, as an announcement says it: "Quiz 3 will cover weeks 8 and 9", "Quiz 2 covers the
# topics of weeks 1-4", "3. quiz 8. ve 9. haftaları kapsar", "Quiz 1-4 sırasıyla 2., 4., 6. ve 8. haftaların konularını
# kapsayacaktır", "Ara sınavın kapsamı: 1-7. haftalar" (folded text)
_EN_LIST = r"(\d{1,2}(?:\s*(?:,\s*and|,|and|&|-|–|to|through)\s*\d{1,2}\b(?![./:]\d))*)"     # ("3, 5, and 7" too)
_TR_LIST = r"(\d{1,2}(?:\s*(?:\.\s*)?(?:,|ve|-|–|ile)\s*\d{1,2})*)"   # (each gap read one way only: no blow-up)
_COVER_WEEKS = re.compile(r"\b(?:cover\w*|includ\w*)\s+(?:(?!(?:held|given|take|taken|place|scheduled|be|on|during)\b)"
                          r"\w+\s+){0,6}?weeks?\s+" + _EN_LIST + r"\b"
                          r"|(?<![\d.])" + _TR_LIST + r"\s*\.\s*hafta\w*\s+(?:\w+\s+){0,2}?(?:konu|kapsa|i[sş]len)"
                          r"|\bkapsam\w*\s*:?\s*(?:\w+\s+){0,2}?" + _TR_LIST + r"\s*\.\s*hafta")
# where the sentence naming it starts: also after a number ("… held in week 4. Quiz 2 will cover …"), but not in a
# Turkish ordinal that goes on ("8. ve 9. haftalar", "8. haftada", "1. ara sınav")
_COVER_CUT = re.compile(r"\n|[;!?](?=\s|$)|(?<!\d)\.(?=\s|$)|(?<=\d)\.(?=\s|$)(?!\s*(?:hafta|ve\b|ile\b|veya\b|ya\s+da\b|"
                        r"ara\s+sinav|vize|konu|[uü]nite|b[oö]l[uü]m|d[oö]nem|s[iı]nav|[sş]ube|[-–,]|\d))")
# what it doesn't cover ("all topics except week 7", "Quiz 5 will not cover week 11", "7. hafta hariç", "11. haftanın
# konularını kapsamayacak"): an exclusion or a "not" between the cover word and its weeks, or just before the cover
# word, makes them no weeks it covers; "weeks 1-7 except week 5" and "5. hafta hariç 1-7. haftalar" leave week 5 out
_NOT_BEFORE = re.compile(r"(?:\bnot|n[’']t|\bnever|\bno\s+longer)(?:\s+(?!(?:and|but|or|so|it)\b)\w+){0,2}\s*$")
_EXCLUDING = (r"except(?:\s+for)?|excluding|exclude[sd]?|other\s+than|apart\s+from|aside\s+from|besides|but\s+not|"
              r"without|minus|outside(?:\s+of)?")
_NOT_BETWEEN = re.compile(r"\b(?:" + _EXCLUDING + r"|but|not|never)\b|n[’']t\b")
_EN_EXCEPT = re.compile(r"\b(?:" + _EXCLUDING + r"|not)\s+(?:(?:the\s+)?(?:topics?|material|content|chapters?|lectures?|"
                        r"subjects?)\s+(?:of|from|in)\s+)?(?:the\s+)?weeks?\s*" + _EN_LIST)
_TR_EXCEPT = re.compile(r"(?<![\d.])" + _TR_LIST + r"\s*\.\s*hafta\w*\s+(?:\w+\s+)?(?:hari[cç]|d[iı][sş][iı]nda|"
                        r"haricinde)")
# a sentence about the assessment the one before named ("Quiz 3 is in week 10. It covers …", "… Sınav 7. haftaya kadar …")
_IT = re.compile(r"\b(?:it|(?:this|that|the(?:\s+next)?|next)\s+(?:quiz|exam|test|midterm|one)|bu(?:\s+(?:s[iı]nav|quiz))?|"
                 r"s[iı]nav|quiz)\b")
_TR_NOT = re.compile(r"kapsam(?:a[yzmd]|[iı]yor)|kapsam\s+d[iı][sş]|de[gğ]il|sorulma|[cç][iı]kma[yz]|"
                     r"dahil\s+(?:edilme|olma)|girme[yz]")
# a cover phrase about the class, not the assessment ("After the quiz we will cover week 12", "Next lecture will cover
# week 11", "10. haftanın konusu quizden sonra işlenecek"): another one in the announcement says more
_TAUGHT = re.compile(r"\b(?:we|lectures?|class(?:es)?|lessons?)(?:'ll|\s+(?:will|shall|have|had|are|were|going|to|then|"
                     r"also|now|already|just|still))*\s+$")
_OTHER_TIME = re.compile(r"\b(?:after|following)\s+(?:(?:the|this|that|our)\s+)?(?:quiz|exam|midterm|final|test)|"
                         r"\b(?:next|last|previous|following|today'?s?)\s+(?:lecture|class|lesson|week)|\bsonra\b|"
                         r"\b(?:gelecek|[oö]n[uü]m[uü]zdeki|sonraki|ge[cç]en)\s+(?:ders|hafta)")
# a range with "week" twice or with one end ("week 1" understood), written the way _COVER_WEEKS reads it: "from week 1
# to week 7" → "weeks 1 to 7", "week 3 and week 5" → "weeks 3 and 5", "(all topics) up to week 7", "until week 7",
# "through week 7" → "weeks 1 to 7", "before week 8" → "weeks 1 to 7"; "1. haftadan 7. haftaya" → "1-7. haftaya",
# "7. haftaya kadar" → "1-7. haftaya kadar", "8. haftadan önceki" → "1-7. hafta"
_TWO_WEEKS = re.compile(r"(?:\b(from|between)\s+(?:the\s+)?)?\bweeks?\s*(\d{1,2})\s*(,|and|&|-|–|to|through|until|till|"
                        r"up\s+to)\s*(?:the\s+)?weeks?\s*(\d{1,2})\b")
# a list going on with "week" again ("weeks 3 and 5 and week 7", "weeks 1 to 3 and week 5"), ending with "and"
_ITEM = r"(?:(?:the\s+)?weeks?\s*)?\d{1,2}\b(?![./:]\d)"
_WEEK_CHAIN = re.compile(r"\bweeks?\s*\d{1,2}\b(?![./:]\d)(?:\s*(?:,\s*and|,|and|&|-|–|to|through)\s*" + _ITEM + r")*"
                         r"\s*,?\s*(?:and|&)\s*" + _ITEM)
_UP_TO = re.compile(r"\b(?:up\s+(?:to|until)(?:\s+and\s+including)?|until|till|through|thru|to\s+the\s+end\s+of)\s+"
                    r"(?:the\s+(?:end\s+of\s+)?)?week\s*(\d{1,2})\b")
_BEFORE = re.compile(r"\b(?:before|prior\s+to|up\s+to\s+(?:but\s+)?(?:not\s+including|excluding))\s+(?:the\s+)?"
                     r"(?:start\s+of\s+)?week\s*(\d{1,2})\b")
_TR_TWO = re.compile(r"(\d{1,2})\s*\.\s*hafta(?:dan|lardan)\s+(?:itibaren\s+)?(\d{1,2})\s*\.\s*hafta")
_TR_UP_TO = re.compile(r"(?<![\d.])(\d{1,2})(?=\s*\.\s*hafta(?:ya|nin sonuna)\s+kadar\b)")
_TR_BEFORE = re.compile(r"(?<![\d.-])(\d{1,2})\s*\.\s*hafta(?:(?:dan|lardan)\s+[oö]nce\w*|\s+[oö]ncesi\w*)")
# "The final will cover weeks 9 and 10", "Final 9. ve 10. haftaları kapsar": the exam without the word (_A_ANY asks for
# it elsewhere: "the final step")
_FINAL_COVERS = re.compile(r"\bfinal(?:de|in)?\s+(?:(?:will|shall|is\s+going\s+to|also|only|just|mainly)\s+)*$")
# one end of a range only ("from week 3 onwards", "3. haftadan sonraki konular"): not a week it covers
_FROM_ONLY = re.compile(r"\b(?:from|after|since|beyond|starting(?:\s+(?:with|from|at))?)\s+(?:the\s+)?weeks?\s*$")
_ON_ONLY = re.compile(r"\s*(?:onwards?|and\s+(?:after|later|beyond|onwards?)|or\s+later)\b")
_TR_FROM_ONLY = re.compile(r"\s*\.\s*hafta\w*?(?:d[ae]n|t[ae]n)\b|\s*\.\s*hafta\w*\s+(?:itibaren|sonra)")
_EACH = re.compile(r"respectively|s[iı]ras[iı]yla|\beach\b")
_TR_NTH = {"ilk": 1, "birinci": 1, "ikinci": 2, "üçüncü": 3, "ucuncu": 3, "dördüncü": 4, "dorduncu": 4}
_TR_ORDINAL = re.compile(r"\b(\d{1,2})\s*\.\s*(quiz)\w*|\b(" + "|".join(_TR_NTH) + r")\s+(quiz|ara sinav|vize)\w*")
_CLOCK_NEAR = re.compile(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b(?:\s*([ap])\.?m\b)?")
# a table with a column for what each one covers ("Sınav | Hafta | Kapsam", "Exam | Week | Coverage"): a row's cell
# after the one with the week it is held in is that column's ("Quiz 4 | 15. hafta | 13-14. haftalar"). The column is
# known by its heading in the table's header, beside a week column: a word like "Konular" or "Topics" alone says
# nothing (a list of topics, a schedule's notes)
_COVER_WORD = re.compile(r"(?:kapsam|kapsad[iı][gğ][iı] (?:konular|haftalar)|kapsanan haftalar|coverage|covered weeks)")
_HEAD_WEEK = re.compile(r"(?:hafta|haftas[iı]|week|weeks|tarih|date)")
_HEAD_CELLS = re.compile(r"\s*(?:\||\t|\s{2,})\s*")
_ROW_WEEKS = re.compile(r"(?<![\d.:/-])(\d{1,2})(?:\s*\.?\s*[-–]\s*(\d{1,2}))?\s*\.\s*hafta\w*"
                        r"|\bweeks?\s*(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\b")
# a make-up's or a resit's week is not what it covers ("8. hafta, telafisi 10. hafta", "Week 7 (make-up Week 9)")
_MAKE_UP = re.compile(r"telafi|make[- ]?up|b[uü]t[uü]nleme|re-?sit|retake")


def _coverage_column(lines: list[str]) -> bool:
    """Whether a table's header has a coverage column beside a week column: "Sınav / Hafta / Kapsam" (each its own
    line, as a table is read) or "Exam | Week | Coverage" on one line."""
    def word(rx: re.Pattern, s: str) -> bool:
        return bool(rx.fullmatch(s.strip(" :*")))

    for i, ln in enumerate(lines):
        cells = [c for c in _HEAD_CELLS.split(ln) if c]
        if len(cells) > 1 and any(word(_COVER_WORD, c) for c in cells) and any(word(_HEAD_WEEK, c) for c in cells):
            return True
        if word(_COVER_WORD, ln) and any(word(_HEAD_WEEK, x) for x in lines[max(0, i - 3):i] + lines[i + 1:i + 3]):
            return True
    return False


def _row_covers(cells: list[str], week: Optional[int]) -> list[int]:
    """In a table row with a coverage column (its cells), the weeks of the cell after the one with the week it is
    held in: ["", "15. hafta", "13-14. haftalar"] → [13, 14]; "15. hafta LO7–LO8" → [] (its outcomes, not weeks).
    Never from the held week's own cell, nor from a make-up's ("telafisi 10. hafta"). One week or range only."""
    def weeks_of(cell: str) -> list[list[int]]:
        out = []
        for m in _ROW_WEEKS.finditer(cell):
            a = int(m.group(1) or m.group(3))
            b = int(m.group(2) or m.group(4) or a)
            out.append(list(range(a, b + 1)) if 0 <= b - a <= 15 else [a])
        return out

    if not week:
        return []
    held = next((i for i, c in enumerate(cells) if [week] in weeks_of(c)), None)
    if held is None:
        return []
    found = [w for c in cells[held + 1:] if not _MAKE_UP.search(c) for w in weeks_of(c)]
    return [n for n in found[0] if 1 <= n <= 20] if len(found) == 1 else []


def _turkish_ordinals(text: str) -> str:
    """"2. quizimiz" → "quiz 2", "ilk quizimiz" → "quiz 1", "ikinci ara sınav" → "ara sinav 2" (folded text); not
    "week 8. Quiz 3" (a sentence that ends with a week; the Turkish "bu hafta 2. quiz" is this week's Quiz 2)."""
    def one(m: re.Match) -> str:
        if m.group(1):
            if re.search(r"\bweek\s*$", text[max(0, m.start() - 8):m.start()]):
                return m.group(0)
            return f"{m.group(2)} {m.group(1)}"
        return f"{m.group(4)} {_TR_NTH[m.group(3)]}"
    return _TR_ORDINAL.sub(one, text)


def _held_on(text: str, near: tuple[int, int], posted: str) -> tuple[str, str]:
    """The one day (and time) ``text`` gives for the assessment named at ``near`` (its span): ("2026-11-06",
    "17:30"), or ("", "") for none, several, or one far from the name. A day without a year is the one after the
    announcement (a day two months before it: the next year's)."""
    from .coursesite import _date_of, date_matches

    try:
        ref = dt.date.fromisoformat((posted or "")[:10])
    except ValueError:
        ref = dt.date.today()
    found: list[tuple[dt.date, int]] = []
    for m in date_matches(text):
        if not (near[1] - 40 <= m.start() <= near[1] + 80 or near[0] - 40 <= m.end() <= near[0]):
            continue
        if m.start() < near[1] and m.end() > near[0]:          # part of the name: "1. ara sınav", "Quiz 2 may be"
            continue
        d = _date_of(m, ref.year, 1)
        if d is None:
            continue
        if not any(m.group(k) for k in ("iy", "ny", "dy", "my")):        # no year written
            try:
                d = d.replace(year=ref.year)
                if d < ref - dt.timedelta(days=60):
                    d = d.replace(year=ref.year + 1)
            except ValueError:
                continue
        if ref - dt.timedelta(days=3) <= d <= ref + dt.timedelta(days=200):
            found.append((d, m.end()))
    if len({d for d, _ in found}) != 1:
        return "", ""
    day, end = found[0]
    clock = _CLOCK_NEAR.search(text, end, end + 30)
    if not clock:
        return day.isoformat(), ""
    hour = int(clock.group(1)) % (12 if clock.group(3) else 24) + (12 if clock.group(3) == "p" else 0)
    return day.isoformat(), f"{hour:02d}:{clock.group(2)}"


def _quiz_numbers(text: str) -> list[int]:
    """The quiz numbers a sentence names: "Quiz 3 and Quiz 4" → [3, 4], "quizzes 2-4" and "Quizzes 2 to 4" →
    [2, 3, 4]; not the day of "Quiz 2 - 3 November"."""
    out: list[int] = []
    for q in _QUIZ_NOS.findall(text):
        for a, b in re.findall(r"(\d{1,2})(?:\s*(?:[-–]|to|through)\s*(?:quiz\s*)?#?\s*(\d{1,2}))?", q):
            lo, hi = int(a), int(b or a)
            out += list(range(lo, hi + 1)) if 0 <= hi - lo <= 12 else [lo]
    return out


def _fold(text: str) -> str:
    """Lower case for matching, with the Turkish i's folded to "i": "QUIZ", "Midterm" and "kısa sınav" all match."""
    return _tr_lower(text).replace("ı", "i")


def _los(text: str) -> set[int]:
    out: set[int] = set()
    for a, b in _LO_RANGE.findall(text):
        lo, hi = sorted((int(a), int(b)))
        if hi - lo <= 12:
            out.update(range(lo, hi + 1))
    out.update(int(n) for n in _LO_ONE.findall(text))
    return out


def _ordinals(text: str) -> str:
    """Folded text with its ordinals as the patterns read them (see _ORDINAL)."""
    text = _ORDINAL.sub(r"\2 \1", text)
    text = _WORD_ORDINAL.sub(lambda m: f"{m.group(2)} {_NTH[m.group(1)]}", text)
    return _DOT_QUIZ.sub(r"\2 \1", text)


def _week(text: str) -> Optional[int]:
    """The week an assessment is held in: "week 5", "5. hafta", "hafta 5"; not a week it covers ("covers week 5",
    "5. haftanın konularını kapsar") or a week of a list ("3., 5., 10. ve 12. haftalarda": read as a list below)."""
    for m in _WEEK.finditer(text):
        if m.group(1):                                       # "5. hafta"
            r = _RANGE_TO.search(text, 0, m.start())
            if _IN_LIST.search(text, 0, m.start()) or _TR_COVERS.match(text, m.end()) or \
                    r and int(m.group(1)) - int(r.group(1)) >= 2:
                continue
        elif _COVERS.search(text, 0, m.start(m.lastindex or 0)):     # "… covers (the topics of) week 5"
            continue
        n = int(next(g for g in m.groups() if g))
        return n if 1 <= n <= 20 else None
    return None


def _pairs(line: str) -> list[tuple[re.Match, str]]:
    """A row naming several assessments, each with its own week ("Quiz 1: Week 3, Quiz 2: Week 5"): each name and
    what follows it; [] for a row that isn't one."""
    cuts = [m.end() for m in _NEXT_NAME.finditer(line)]
    out: list[tuple[re.Match, str]] = []
    for a, b in zip([0, *cuts], [*cuts, len(line)]):
        part = line[a:b]                                     # (_A_NAME's ^ holds only at a string's start)
        m = _A_NAME.match(part)
        if not m or _week(part[m.end():]) is None:
            return []
        out.append((m, part[m.end():]))
    return out if len(out) > 1 else []


def _assessment(m: re.Match) -> tuple[str, int]:
    quiz, no, before, mid, after, _ = m.groups()
    if quiz:
        return "quiz", int(no)
    n = before or after or "0"
    return ("midterm", int(n) if n.isdigit() else _ROMAN[n]) if mid else ("final", 0)


def _week_list(text: str) -> list[int]:
    """"8 and 9" → [8, 9], "1-4" and "1 to 4" → [1, 2, 3, 4], "2., 4. ve 6" → [2, 4, 6] (weeks 1 to 20)."""
    out: list[int] = []
    span = False
    for tok in re.findall(r"\d{1,2}|-|–|\bto\b|\bthrough\b", text):
        if tok.isdigit():
            n = int(tok)
            if span and out and 0 < n - out[-1] <= 15:
                out += range(out[-1] + 1, n + 1)
            else:
                out.append(n)
            span = False
        else:
            span = True
    return sorted({n for n in out if 1 <= n <= 20})


def _ranges(text: str) -> str:
    """Folded text with its week ranges as _COVER_WEEKS reads them (see _TWO_WEEKS)."""
    def two(m: re.Match) -> str:
        span = m.group(1) or m.group(3) not in (",", "and", "&")
        return f"weeks {m.group(2)} {'to' if span else 'and'} {m.group(4)}"

    def up_to(m: re.Match) -> str:                     # (not the end of a range already: "1-7. haftaya kadar")
        return m.group(0) if re.search(r"\d\s*\.?\s*[-–]\s*$", text[:m.start()]) else f"1-{m.group(1)}"

    def chain(m: re.Match) -> str:                     # "weeks 3 and 5 and week 7" → "weeks 3 and 5 and 7"
        first = re.match(r"weeks?\s*(\d{1,2})", m.group(0))
        return f"weeks {first.group(1)}" + re.sub(r"(?:the\s+)?weeks?\s*(?=\d)", "", m.group(0)[first.end():])

    def before(m: re.Match, form: str) -> str:         # "before week 8" → weeks 1 to 7 (not "before week 1")
        n = int(m.group(1))
        return form.format(n - 1) if n >= 2 else "the start"
    text = _WEEK_CHAIN.sub(chain, _TWO_WEEKS.sub(two, text))
    text = _BEFORE.sub(lambda m: before(m, "weeks 1 to {}"), text)
    text = _UP_TO.sub(lambda m: f"weeks 1 to {m.group(1)}", text)
    text = _TR_BEFORE.sub(lambda m: before(m, "1-{}. hafta"), text)
    text = _TR_TWO.sub(r"\1-\2. hafta", text)
    return _TR_UP_TO.sub(up_to, text)


def _left_out(body: str, m: re.Match, g: int, start: int, end: int) -> Optional[set[int]]:
    """The weeks the sentence body[start:end] says the cover match ``m`` (its list in group ``g``) leaves out: None
    when its own weeks are what is left out or not covered ("all topics except week 7", "Quiz 5 will not cover week
    11", "7. hafta hariç", "11. haftanın konularını kapsamayacak"), else the weeks excepted elsewhere in the sentence
    ("weeks 1-7, except week 5": {5}), maybe none."""
    if g == 1:                                         # English: "… cover … weeks 8 and 9"
        if _NOT_BEFORE.search(body, start, m.start()) or _NOT_BETWEEN.search(body, m.start(), m.start(g)):
            return None
        out: set[int] = set()
        for x in _EN_EXCEPT.finditer(body, start, end):
            if x.start(1) == m.start(g):
                return None
            out.update(_week_list(x.group(1)))
        return out
    after = " ".join(body[m.end():end].split(",")[0].split(" ")[:5])     # Turkish: the verb follows ("… kapsamayacak")
    if _TR_NOT.search(body[m.start(g):m.end()] + after) or (g == 3 and _TR_NOT.search(body, m.start(), m.start(g))):
        return None
    out = set()
    for x in _TR_EXCEPT.finditer(body, start, end):
        if x.start(1) == m.start(g):
            return None
        out.update(_week_list(x.group(1)))
    return out


def _covers(body: str, named: list[re.Match]) -> list[tuple[tuple[str, int], list[int]]]:
    """What the assessments ``body`` names cover: [((kind, no), weeks)], from "Quiz 3 will cover weeks 8 and 9" and the
    Turkish "3. quiz 8. ve 9. haftaları kapsar" (body folded, Turkish ordinals read: "quiz 3"). Several quizzes get a
    week each only when it says "respectively" ("sırasıyla"); one the sentence doesn't name is the title's. One end
    of a range alone ("from week 3 onwards") is no week it covers, nor is a week it leaves out (_left_out). Of several
    for one assessment, the first of those that name it wins, and one about the class (_TAUGHT, _OTHER_TIME) only when
    no other is said ("It covers weeks 8-10. Next lecture will cover week 11.": weeks 8-10)."""
    best: dict[tuple[str, int], tuple[tuple[int, bool], list[int]]] = {}

    def keep(key: tuple[str, int], weeks: list[int], rank: tuple[int, bool]) -> None:
        if key not in best or rank < best[key][0]:
            best[key] = (rank, weeks)
    body = _ranges(body)
    for m in _COVER_WEEKS.finditer(body):
        g = next(i for i in range(1, 4) if m.group(i))
        text = m.group(g)
        weeks = _week_list(text)
        if not weeks:
            continue
        if text.strip().isdigit() and (_TR_FROM_ONLY.match(body, m.end(g)) if g > 1 else
                                       _FROM_ONLY.search(body, max(0, m.start(g) - 40), m.start(g))
                                       or _ON_ONLY.match(body, m.end(g))):
            continue
        cut = [c.end() for c in _COVER_CUT.finditer(body, 0, m.start())]
        start = cut[-1] if cut else 0
        stop = next((c.start() for c in _COVER_CUT.finditer(body, m.end())), len(body))
        left_out = _left_out(body, m, g, start, stop)
        if left_out is None:
            continue
        weeks = [w for w in weeks if w not in left_out]
        if not weeks:
            continue
        clause = body[start:m.start()]
        said = list(dict.fromkeys(_quiz_numbers(clause)))      # (one quiz named twice is one quiz)
        names = list(_A_ANY.finditer(clause))
        aside = bool(_TAUGHT.search(clause) or _OTHER_TIME.search(clause if g == 1 else body[start:stop]))
        if _FINAL_COVERS.search(clause):
            keep(("final", 0), weeks, (0, aside))
        elif len(said) > 1:                            # "Quiz 1-4 sırasıyla 2., 4., 6. ve 8. haftaların…"
            items = [int(x) for x in re.findall(r"\d{1,2}", text)]
            if len(items) == len(said) and _EACH.search(body, m.start() - 200 if m.start() > 200 else 0, m.end() + 40):
                for n, w in zip(said, items):
                    if 1 <= w <= 20:
                        keep(("quiz", n), [w], (0, aside))
        elif names:
            keep(_assessment(names[-1]), weeks, (0, aside))
        elif said:
            keep(("quiz", said[0]), weeks, (0, aside))
        elif len(named) == 1:                          # "About Quiz 3": "It covers weeks 8 and 9."
            keep(_assessment(named[0]), weeks, (1, aside))
        elif start and (not clause.strip() or _IT.search(clause)):    # "Quiz 3 is in week 10. It covers weeks 8-9."
            back = [c.end() for c in _COVER_CUT.finditer(body, 0, start - 1)]
            one = {_assessment(x) for x in _A_ANY.finditer(body, back[-1] if back else 0, start)}
            if len(one) == 1:
                keep(one.pop(), weeks, (1, aside))
    return [(key, weeks) for key, (_, weeks) in best.items()]


def named_assessments(text: str) -> list[tuple[str, int]]:
    """The assessments a title or a file's name names: "Quiz1 - Solutions.pdf" → [("quiz", 1)], "2. Ara Sınav
    Cevapları" → [("midterm", 2)]."""
    folded = _turkish_ordinals(_ordinals(_fold(re.sub(r"[_+]", " ", text or ""))))
    return list(dict.fromkeys(_assessment(m) for m in _A_ANY.finditer(folded)))


def assessment_plan(anns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{kind, no, name, week, los, sources, date, time, covers, covers_from}] from the announcements (newer ones win on
    the week; "date" and "time": the day, and the time, an announcement gave for it, "" when none did or a newer one
    moved its week; "covers": the weeks an announcement said it covers ("Quiz 3 will cover weeks 8 and 9"), [] when
    none did, and "covers_from" that announcement's id)."""
    return _announced(anns)[0]


def _announced(anns: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The assessment plan, and the assessments an announcement only said the coverage of ("The final will cover weeks
    9 and 10."): no assessments of the plan, but the syllabus's final covers those weeks (quizzes.assessments)."""
    plan: dict[tuple[str, int], dict[str, Any]] = {}

    def add(key: tuple[str, int], week: Optional[int], los: set[int], a: dict[str, Any], day: str = "",
            time: str = "", covers: Optional[list[int]] = None) -> None:
        e = plan.setdefault(key, {"week": None, "week_at": "", "los": set(), "sources": {}, "day": "", "time": "",
                                  "day_at": "", "day_from": "", "covers": [], "covers_at": "", "covers_src": None})
        date = a["posted_at"] or a["first_seen"] or ""
        if week:
            e["week"], e["week_at"] = week, date
        if day:
            e["day"], e["time"], e["day_at"], e["day_from"] = day, time, date, a["id"]
        if covers:                                     # (what it covers alone makes no assessment: it needs a week)
            e["covers"], e["covers_at"] = covers, date
            e["covers_src"] = {"id": a["id"], "title": a["title"], "date": date}
        e["los"] |= los
        if week or los or day:
            e["sources"][a["id"]] = {"id": a["id"], "title": a["title"], "date": date}

    for a in sorted(anns, key=lambda x: x["posted_at"] or x["first_seen"] or ""):
        body = _ordinals(_fold(_tidy(a["body"] or "")))
        lines = [ln.strip() for ln in body.split("\n") if ln.strip()]
        coverage = _coverage_column(lines)             # (a column for what each one covers)
        for i, ln in enumerate(lines):                 # table rows and short list items
            pairs = _pairs(ln) if len(ln) <= 200 else []
            for m, rest in pairs:                      # "Quiz 1: Week 3, Quiz 2: Week 5"
                add(_assessment(m), _week(rest), _los(rest), a)
            m = _A_NAME.match(ln)
            if pairs or not m or len(ln) > 60:
                continue
            cells = [ln[m.end():]]
            for nxt in lines[i + 1:i + 4]:
                if _A_NAME.match(nxt) or len(nxt) > 60:
                    break
                cells.append(nxt)
            text = " ".join(cells)
            day, time = ("", "") if _NOT_ON.search(text) else _held_on(text, (0, 0), a["posted_at"] or a["first_seen"])
            week = _week(text)
            add(_assessment(m), week, _los(text), a, day, time, covers=_row_covers(cells, week) if coverage else None)
        named = list(_A_ANY.finditer(_ordinals(_fold(a["title"]))))
        if len(named) == 1:                            # a note about one assessment
            add(_assessment(named[0]), None, _los(body), a)
        lists = [*_QUIZ_WEEKS.finditer(body), *_QUIZ_WEEKS_TR.finditer(body)]
        for m in lists:                                # "quizzes … in weeks 3, 5, 10 and 12", "… 3., 5. ve 10. haftalarda"
            weeks = [int(x) for x in re.findall(r"\d{1,2}", m.group(1))]
            before = m.group(0)[:m.start(1) - m.start(0)]
            if _COVERS.search(before):
                continue
            said = _quiz_numbers(before)               # "Quiz 3 and 4 … in weeks 10 and 12"
            if not said:
                nos: list[int] = list(range(1, len(weeks) + 1))
            elif len(said) >= len(weeks):
                nos = said[-len(weeks):]
            else:                                      # "Quiz 3 will cover weeks 8 and 9": what it covers
                continue
            for n, w in zip(nos, weeks):
                add(("quiz", n), w, set(), a)
        for sent in _SENTENCE.split(body):             # "Quiz 2 has been postponed to the 10th week."
            held = list(_HELD.finditer(sent))
            if not held or _NOT_WHEN.search(sent):
                continue
            said = {_assessment(m) for m in _A_ANY.finditer(sent)} or {_assessment(m) for m in named}
            week = int(next(g for g in held[-1].groups() if g))      # the last: "held in week 8, now moved to week 9"
            if len(said) == 1 and 1 <= week <= 20:
                add(said.pop(), week, set(), a)
        for sent in _SENTENCE.split(_turkish_ordinals(body)):   # "Our 2nd quiz will be held on Friday, November 6."
            if _HELD.search(sent) or _NOT_ON.search(sent):       # (a week it was moved to says more)
                continue
            names = list(_A_ANY.finditer(sent))
            if len({_assessment(m) for m in names}) != 1:
                continue
            day, time = _held_on(sent, names[0].span(), a["posted_at"] or a["first_seen"])
            if day:
                add(_assessment(names[0]), None, set(), a, day, time)
        for key, weeks in _covers(_turkish_ordinals(body), named):    # "Quiz 3 will cover weeks 8 and 9."
            add(key, None, set(), a, covers=weeks)
    if ("midterm", 0) in plan and {no for kind, no in plan if kind == "midterm"} == {0, 1}:
        one, other = plan[("midterm", 1)], plan.pop(("midterm", 0))     # "Midterm" and "Midterm 1": the same exam
        if other["week"] and other["week_at"] >= one["week_at"]:
            one["week"], one["week_at"] = other["week"], other["week_at"]
        if other["day"] and other["day_at"] >= one["day_at"]:
            one.update({k: other[k] for k in ("day", "time", "day_at", "day_from")})
        if other["covers"] and other["covers_at"] >= one["covers_at"]:
            one.update({k: other[k] for k in ("covers", "covers_at", "covers_src")})
        one["los"] |= other["los"]
        one["sources"].update(other["sources"])
    out: list[dict[str, Any]] = []
    covered: list[dict[str, Any]] = []
    for (kind, no), e in plan.items():
        to = out if e["sources"] else covered
        if e["covers_src"]:                            # the announcement that said what it covers is one of its sources
            e["sources"].setdefault(e["covers_src"]["id"], e["covers_src"])
        name = f"Quiz {no}" if kind == "quiz" else kind.title() + (f" {no}" if no else "")
        day = e["day"] if e["day"] and e["day_at"] >= e["week_at"] else ""       # a newer announcement moved its week
        to.append({"kind": kind, "no": no, "name": name, "week": e["week"], "los": sorted(e["los"]),
                   "sources": sorted(e["sources"].values(), key=lambda s: s["date"], reverse=True),
                   "date": day, "time": e["time"] if day else "", "date_from": e["day_from"] if day else "",
                   "covers": e["covers"], "covers_from": e["covers_src"]["id"] if e["covers_src"] else ""})
    out.sort(key=lambda e: (e["week"] or 99, e["kind"] != "quiz", e["no"]))
    return out, [e for e in covered if e["covers"]]
