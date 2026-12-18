"""A clear request to make something, told on this PC before the chat's AI gets the whole course.

"Make a quiz on week 6" or "Vize için kopya kağıdı hazırla" needs no reading: the app starts it from one ```ieustudia
block with "now": true (web/chatactions.js), as it does when the AI writes that block. Sent to the AI, such a message
cost a whole course's material (about 150k tokens with ChatGPT, which gets everything again with every question) for
a one-line reply. ``make_request`` tells such a message apart, with no AI request; chat.py then answers it with the
started line at once.

Only a short message that is plainly an order counts: a make word (EN at its start, TR at its end), one thing the app
makes (a practice quiz, flashcards, a cheatsheet, a study guide, an exam review sheet, videos), the weeks by number or
a quiz or exam the course lists, and nothing left over but those, a number of questions, minutes, a length and, for
videos, "from my lectures" (parts of the student's own recordings too: "own"). A
question about a quiz ("What's in Quiz 3?",
"How do I make a cheatsheet?"), a topic ("make a quiz on Thevenin"), a relative week ("this week") or anything more
goes to the AI as before, which works its values out from the conversation.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .chatauto import _NO_THEN_WEEK, _WEEK_THEN_NO, _WORD_WEEK, fold, weeks_in

MAX_CHARS = 160
MAX_WORDS = 25

_LEAD = r"^(?:(?:please|pls|ok|okay|now|then|so|great|thanks|thank you|alright)\b[\s,!.]*)*"
_ASK = (r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|i\s+(?:want|need|would\s+like|d\s+like)\s+(?:you\s+to\s+)?"
        r"|let\s*s\s+|go\s+ahead\s+and\s+)?")
_VERB_EN = re.compile(_LEAD + _ASK + r"(?:make|create|generate|build|prepare|prep|write|give|set\s+up|put\s+together"
                      r"|draw\s+up|start)\b(?:\s+(?:me|us))?")
_WANT_EN = re.compile(_LEAD + r"i\s+(?:want|need|would\s+like|d\s+like)\b")      # "I want a quiz on week 6"
_FIND_EN = re.compile(_LEAD + _ASK + r"(?:find|recommend|suggest|get)\b(?:\s+(?:me|us))?")      # (videos only)
# Turkish: the verb at the end ("hazırla", "hazırlar mısın", "yapar mısın lütfen", "istiyorum")
_VERB_TR = re.compile(r"\b(?:hazirla|hazirlar\s*mi\w*|hazirlayabilir\s*mi\w*|yap|yapar\s*mi\w*|yapabilir\s*mi\w*"
                      r"|olustur|olusturur\s*mu\w*|olusturabilir\s*mi\w*|uret|uretir\s*mi\w*|cikar|cikarir\s*mi\w*"
                      r"|ver|verir\s*mi\w*|istiyorum|isterim|lazim|bul|bulur\s*mu\w*|oner|onerir\s*mi\w*|baslat)"
                      r"(?:\s+(?:lutfen|bana))*\s*[.!?]*$")
_TR_FIND = {"bul", "oner"}

# what it makes: (kind, the block's action and values, its pattern); the first that matches is the one (a quiz word
# followed by a number is an exam's name, "Quiz 3", never the thing to make)
_KINDS: list[tuple[str, dict[str, Any], re.Pattern[str]]] = [
    ("sheet", {"action": "make", "kind": "sheet"},
     re.compile(r"\b(?:cheat\s*sheets?|formula\s+sheets?|kopya\s+kagid\w*|formul\s+kagid\w*|ozet\s+kagid\w*)")),
    ("cards", {"action": "make", "kind": "cards"},
     re.compile(r"\b(?:flash\s*cards?|anki\s+cards?|anki\s+deck|cards|(?:bilgi\s+|flash\s+)?kartlar\w*"
                r"|(?:bilgi|flash)\s+kart\w*)\b")),
    ("review", {"action": "prep_pack"},
     re.compile(r"\b(?:(?:exam\s+)?review\s+sheets?|prep\s+sheets?|tekrar\s+(?:notu|notlari|kagid\w*))\b")),
    ("guide", {"action": "make", "kind": "guide"},
     re.compile(r"\b(?:study\s+guides?|study\s+packs?|revision\s+guides?|calisma\s+(?:rehber|kilavuz|paket)\w*)")),
    ("videos", {"action": "video_plan"},
     re.compile(r"\b(?:video\s+(?:study\s+)?plans?|youtube\s+videos|videos|video\s+plan\w*|videolar\w*)\b")),
    ("quiz", {"action": "make", "kind": "quiz"},
     re.compile(r"\b(?:practice\s+|mock\s+)?(?:quiz|quizzes|test|mock\s+exam|deneme\s+sinav\w*|quizi|testi)\b"
                r"(?!\s*(?:no\.?\s*)?\d)")),
]
# a quiz or exam it is for ("for Quiz 3", "vize için", "the next quiz"): told apart by chatauto.Course.exam
_EXAM = re.compile(r"\b(?:(?:the\s+)?(?:next|upcoming|coming)\s+(?:quiz|exam|test|midterm)"
                   r"|(?:siradaki|bir\s+sonraki|sonraki|yaklasan|gelecek)\s+(?:quiz|sinav|kisa\s+sinav|ara\s+sinav|vize)\w*"
                   r"|(?:quiz|kisa\s+sinav)\s*(?:no\.?\s*)?\d{1,2}\w*|\d{1,2}\s*\.?\s*(?:quiz|kisa\s+sinav)\w*"
                   r"|(?:the\s+)?midterm(?:\s*\d)?\w*|(?:the\s+)?final(?:s|e|i|in|de|den|le)?(?:\s+exams?)?\b"
                   r"|vize\w*|ara\s+sinav\w*|butunleme\w*)")     # ("final" with its Turkish endings: never "finally")
# a run of weeks ("weeks 1 to 14", "week 1 to week 5", "1. haftadan 5. haftaya"): kept only when weeks_in has all of
# it (it keeps the two ends of a long one): else the AI works the weeks out
_RANGE = re.compile(r"(?<![\d.])(\d{1,2})(?:st|nd|rd|th)?\s*\.?\s*(?:(?:weeks?|hafta)\s*)?"
                    r"(?:-|–|—|\bto\b|\bthrough\b|\bthru\b|\btill\b|\buntil\b|\bila\b|hafta(?:dan|den))\s*"
                    r"(?:weeks?\s*)?(\d{1,2})(?!\d)")
# "give me the week 6 quiz", "start the quiz of week 6", "6. hafta quizini ver": the lecturer's or one made before,
# to see, not a new one to make
_GIVE_EN = re.compile(_LEAD + _ASK + r"(?:give|start|get|show|send)\b")
_THE_BEFORE = re.compile(r"\b(?:the|my|your|our|his|her|their|its|this|that)\s+"
                         r"(?:(?:weeks?\s*\d{1,2}|\d{1,2}(?:st|nd|rd|th)?\s*weeks?|practice|mock|new|last|latest)\s+)*$")
_TR_GIVE = ("ver", "verir", "baslat", "goster")
_TR_DEFINITE = re.compile(r"(?:quizi|quizini|testi|testini|kartlari|kartlarini|kagidini|rehberini|kilavuzunu|paketini"
                          r"|planini|videolari|videolarini|notunu|notlarini|sinavi|sinavini)$")
_QUESTIONS = re.compile(r"\b(\d{1,2})\s*(?:-\s*)?(?:questions?|qs|soru\w*)\b")
_MINUTES = re.compile(r"\b(?:up\s+to\s+|at\s+most\s+|en\s+fazla\s+)?(\d{1,3})\s*(?:min|mins|minutes|dk|dakika\w*)\b"
                      r"|\b(?:up\s+to\s+|at\s+most\s+)?(\d)\s*(?:h|hr|hrs|hours?|saat\w*)\b")
# videos from the student's own lectures too ("from my lectures", "derslerimden", "ders kayitlarimdan"): Scope.own_lectures
_OWN = re.compile(r"\b(?:(?:from|of|using|with|in)\s+(?:my\s+)?(?:own\s+)?(?:lectures?|lecture\s+recordings?|class\s+recordings?|"
                  r"recordings?|panopto(?:\s+recordings?)?)|(?:kendi\s+)?(?:derslerim\w*|ders\s+kayit\w*|kayitlarim\w*)"
                  r"|panopto\w*)")
_SHORT = re.compile(r"\b(?:short|quick|brief|kisa)\b(?!\s+sinav)")
_FULL = re.compile(r"\b(?:full|detailed|long|complete|in\s+depth|detayli|uzun|ayrintili|tam)\b")
_FEW = re.compile(r"\b(?:a\s+few|some\s+quick|quick|birkac|biraz)\b")
# words that may be left over: articles, little words of the request, what it is about ("on this")
_FILLER = set("""
a an the some me us for on of about from with covering cover covers to up and or my our this it these that those
please pls just new another one more again also all now ok okay hey hi then quickly whole entire
bana bir tane icin icn hakkinda ile ve veya bu sunu bunu bunun sunlar lutfen konusunda konusundan konulari konularindan
den dan ten tan de da yeni bi baska tekrar simdi hemen
nin nun in un ndan nden ndaki ndeki daki deki ki a e ya ye lik luk
weeks week hafta haftalar haftasi haftanin haftalari
practice mock deneme pratik
""".split())
_WEEK_WORDS = {"week", "weeks", "hafta", "haftalar", "haftasi", "haftanin", "haftalari"}


def _strip(rx: re.Pattern[str], text: str) -> str:
    return rx.sub(" ", text)


def make_request(text: str) -> Optional[dict[str, Any]]:
    """The block a plainly worded request to make something asks for, else None: {"action", "kind"?, "weeks"?,
    "questions"?, "length"?, "minutes"?, "now": True} with "exam" (the words that name a quiz or exam, for
    chatauto.Course.exam: never the block's own) and "lang" ("en" or "tr", the reply's)."""
    raw = " ".join(str(text or "").split())
    if not raw or raw.startswith("/") or len(raw) > MAX_CHARS or len(raw.split()) > MAX_WORDS or "\n" in str(text):
        return None
    low = fold(raw)
    low = re.sub(r"[‘’'`]", " ", low)              # "let's", "I'd": one form
    lang, tr = "", None
    if _VERB_EN.match(low) or _WANT_EN.match(low) or _FIND_EN.match(low):
        lang = "en"
        if "?" in low and not re.match(_LEAD + r"(?:can|could|would|will)\s+you\b", low):
            return None                              # "make a cheatsheet for what?": a question
    else:
        tr = _VERB_TR.search(low)
        if tr is None:
            return None
        lang = "tr"
    kind, block, span = "", {}, None
    for k, b, rx in _KINDS:
        m = rx.search(low)
        if m:
            kind, block, span = k, dict(b), m
            break
    if not kind or span is None:
        return None
    finds = bool(_FIND_EN.match(low)) and not _VERB_EN.match(low)
    if (tr is not None and tr.group(0).split()[0] in _TR_FIND) or finds:
        if kind != "videos":                        # "find me a quiz": not something to make
            return None
    # "give me the week 6 quiz", "start the quiz of week 6", "6. hafta quizini ver": one there is, to see
    if lang == "en" and _GIVE_EN.match(low) and _THE_BEFORE.search(low[:span.start()]):
        return None
    if tr is not None and tr.group(0).split()[0] in _TR_GIVE and _TR_DEFINITE.search(span.group(0)):
        return None
    rest = low[:span.start()] + " " + low[span.end():]
    # what it asks to make, besides the kind
    q = _QUESTIONS.search(rest)
    if q:
        if kind != "quiz":
            return None
        block["questions"] = max(1, min(30, int(q.group(1))))
        rest = rest[:q.start()] + " " + rest[q.end():]
    mins = _MINUTES.search(rest)
    if mins:
        if kind != "videos":
            return None
        block["minutes"] = int(mins.group(1)) if mins.group(1) else int(mins.group(2)) * 60
        rest = rest[:mins.start()] + " " + rest[mins.end():]
    if kind == "videos" and _FEW.search(rest):
        return None                                  # "a few videos on X": Quick videos, the AI's to word
    own = _OWN.search(rest) if kind == "videos" else None
    if own:
        block["own"] = True
        rest = rest[:own.start()] + " " + rest[own.end():]
    if kind == "guide":
        if _SHORT.search(rest):
            block["length"] = "short"
            rest = _strip(_SHORT, rest)
        elif _FULL.search(rest):
            block["length"] = "full"
            rest = _strip(_FULL, rest)
    weeks = weeks_in(rest)
    for r in _RANGE.finditer(rest):                 # "weeks 1 to 14": all of it, or the AI's to work out
        a, b = int(r.group(1)), int(r.group(2))
        if a >= b or not set(range(a, b + 1)) <= set(weeks):
            return None
    if weeks:
        block["weeks"] = weeks
        for rx in (_WEEK_THEN_NO, _NO_THEN_WEEK, _WORD_WEEK):
            rest = _strip(rx, rest)
    exam = _EXAM.search(rest)
    if exam:
        block["exam"] = exam.group(0).strip()
        rest = rest[:exam.start()] + " " + rest[exam.end():]
    # the verb and the politeness: what is left must say nothing more
    rest = _VERB_EN.sub(" ", rest, count=1) if lang == "en" else _VERB_TR.sub(" ", rest, count=1)
    rest = _WANT_EN.sub(" ", rest, count=1) if lang == "en" else rest
    rest = _FIND_EN.sub(" ", rest, count=1) if lang == "en" else rest
    words = re.findall(r"[a-z]+|\d+", rest)
    if any(w not in _FILLER for w in words):
        return None                                  # a topic, "this week", a question: the AI's to work out
    if any(w in _WEEK_WORDS for w in words) and not weeks:
        return None                                  # "the weeks before the midterm": not a number
    if not weeks and not exam:
        return None                                  # "make a quiz on this": the conversation says what, the AI's
    return {**block, "now": True, "lang": lang}


# the reply, in the language the student wrote in (the started line under it says what was used)
_WHAT = {"en": {"quiz": "practice quiz", "cards": "flashcards", "sheet": "cheatsheet", "guide": "study guide",
                "review": "exam review sheet", "videos": "video plan"},
         "tr": {"quiz": "Deneme quizi", "cards": "Kartlar", "sheet": "Kopya kağıdı", "guide": "Çalışma rehberi",
                "review": "Sınav tekrar notu", "videos": "Video planı"}}


def kind_of(block: dict[str, Any]) -> str:
    a = block.get("action")
    return "videos" if a == "video_plan" else "review" if a == "prep_pack" else str(block.get("kind") or "")


def _weeks_text(weeks: list[int], lang: str) -> str:
    nums = [str(n) for n in weeks]
    if not nums:
        return ""
    if lang == "tr":
        listed = nums[0] if len(nums) == 1 else ", ".join(nums[:-1]) + " ve " + nums[-1]
        return f"{listed}. hafta" if len(nums) == 1 else f"{listed}. haftalar"
    listed = nums[0] if len(nums) == 1 else ", ".join(nums[:-1]) + " and " + nums[-1]
    return f"week {listed}" if len(nums) == 1 else f"weeks {listed}"


def reply(block: dict[str, Any], exam_name: str = "") -> str:
    """The answer's sentence ("Starting your practice quiz for week 6.") and its block."""
    import json

    lang = "tr" if block.get("lang") == "tr" else "en"
    what = _WHAT[lang][kind_of(block)]
    if lang == "en" and block.get("length") in ("short", "full") and kind_of(block) == "guide":
        what = f"{block['length']} {what}"
    weeks = _weeks_text(list(block.get("weeks") or []), lang)
    scope = ", ".join(x for x in (exam_name, weeks) if x)
    if lang == "tr":
        if block.get("length") in ("short", "full") and kind_of(block) == "guide":
            what = ("Kısa " if block["length"] == "short" else "Tam ") + what[0].lower() + what[1:]
        sentence = f"{what} hazırlanıyor" + (f" ({scope})." if scope else ".")
    else:
        sentence = f"Starting your {what}" + (f" for {scope}." if scope else ".")
    out = {k: v for k, v in block.items() if k not in ("lang", "exam")}
    if exam_name:
        out["focus"] = exam_name
    return sentence + "\n\n```ieustudia\n" + json.dumps(out, ensure_ascii=False) + "\n```"
