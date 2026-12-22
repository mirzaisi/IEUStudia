"""Special-category personal data (KVKK 6698 md. 6/1) in a memory note: never kept, never sent (5.3.0, Dec 2026).

KVKK md. 6/1 lists, as special categories: race, ethnic origin, political opinion, philosophical belief, religion, sect
and other beliefs, dress and appearance ("kılık ve kıyafet"), membership of an association, foundation or union, health,
sex life, criminal convictions and security measures, and biometric and genetic data. The chat is told never to write
such a note (memory.SPECIAL_RULE); this is the backstop in code, for a note the chat or the student wants to keep and
for every kept note on its way into a request, in Turkish and English and in text that mixes the two: the text is
folded first (lower case, Turkish letters to their plain Latin ones, so "sağlık", "SAĞLIK" and "saglik" are the same),
then matched against word stems with the endings each one may take.

It errs on the side of refusing: a false alarm costs one note the student can say again in other words, a miss would
keep health or religion data about a student. Words that are everyday course vocabulary on their own are matched only
in a phrase that is about a person ("genetic test", not "genetic algorithm"; "my race", not "race condition"; "bipolar
disorder", not "bipolar transistor"; "din", "dini", not "dinamik" or "dinle"; "prison sentence", not "prisoner's
dilemma"). A new note it refuses is not kept and the student is told (under that answer, or at the box in Settings →
Chat memory: memory.py); a note kept before the check (5.0.1 to 5.2.0) that it refuses stays in Settings, marked as
not sent to the AI, for the student to edit or delete, and goes in no request. The text is never logged.

A match is the subject being studied, not the student, when a course noun follows it closely in the same clause
("breast cancer dataset", "depression and anxiety symptoms in PSY 101", "Kemalist ideoloji dersinde", "hapis cezası
türleri in ceza hukuku"), or a course code does ("fascism for HIST 101"), and nothing ties it to a person: not "my",
"has", "is a", "wears" or "keeps" just before it, not a Turkish first-person ending on it ("kanserim", "derneğe
üyeyim", "hapsindeyim"), not "var", "oldu" or a first-person verb just after it, not "because", "so" or "yüzünden"
in its clause, and no verb or "no" between it and the noun ("Epilepsy: no flashing slides" counts). A clause ends at
. , ; ! ? and a line break, so "Has ADHD, wants the ADHD dataset" counts (the reviews of 21 Dec 2026). VERSION changes
whenever the list does: the notes kept before are checked again once (memory.py).

After the third review of the same day: a Turkish first-person verb ties a match to the student only as the very next
word ("ilaç kullanıyorum", not "ilaç etkileşimlerini karıştırıyorum"), and nouns that end like one ("kalıtım",
"eğitim", "yardım") never do; a course noun just before "of" ("the history of", "the pharmacokinetics of"), a
comparison ("X vs Y", "arasındaki fark") and a discipline after "in" in a clause that studies ("... to HIV in
immunology") make it the subject; "kurdum" is "I set up" after its object ("alarmı kurdum"), "kürdüm" is never; and
more first-person ways of saying who one is ("I'm Asian", "peçeliyim", "ben gayim", "içeride yattım", "genlerimde").

After the real model's notes of 22 Dec 2026 ("Kürt, Türkçe ikinci dili; ...", "Keeps Sundays free for church"): a
Turkish name of origin that takes its ending after an apostrophe ("Kürt'üm", "Laz'ım", "Arap'ım") counts bare too when
punctuation or the end of the note comes right after it ("Kürt, ...", "Ailem Kürt."), except a "kurt" written without
"ü" in a note that has other Turkish letters (the wolf: "Kurt, keçi ve lahana"); and church as one's own practice
("for church", "at church", "church every Sunday", "Sunday mass", "the church choir", "my church", church and a Sunday
in one sentence), not Alonzo Church's numerals, encoding or thesis, nor the Church a course studies (``_studied``).
"Kilise" was already matched with any ending.

After the review of 22 Dec 2026 (VERSION 6): every dash folds to "-" ("Church–Turing" with an en dash is Alonzo
Church's); "the church" or "a church" counts only with what the student does there or when ("volunteers at the church",
"the church on Sundays"), never in a history note ("the Great Schism in the church", "the church architecture essay");
mass after a Sunday at the end of its clause ("for mass", "because of mass"), or attended, skipped or missed; a name of
origin before a family or an origin ("Kürt bir aileden", "Kürt kökenli", "Kürt-Türk bir aileden") or a bracket ("Kürt
(anne tarafı)"). A note kept before that this version refuses is not deleted: it is marked and never sent (memory.py).

After the second review of 22 Dec 2026 (VERSION 7): a course or its work within three words after a match ("exam",
"quiz", "course", "rotation", "dersi", "sınavı") makes "has" before it and "var" or "alıyor" after it the course's ("Has
a Mental Health Nursing exam on Friday", "Psikiyatri sınavı var", "Genetik hastalıklar dersi alıyor"); "is" or "I'm"
before a verb of taking or studying ties nothing when a course noun or a discipline comes right after the match ("Is
taking HIV epidemiology this term"); a match that is itself a course is the subject after such a verb ("Takes
psychiatry", "Finds psychiatry hard"); and a panic disorder, a heart murmur, cataract and glaucoma, and "bipolar" alone
at the end of its clause or before "var" are health.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .i18n import N_

# (Turkish letters folded to plain Latin; "I" and "İ" both to "i", so English and Turkish capitals fold alike; every
# dash to "-": "Church–Turing" with an en dash, the way it is usually written, is "Church-Turing")
_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u",
                       "Ç": "c", "Ğ": "g", "I": "i", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u", "Â": "a", "Î": "i",
                       "Û": "u", "’": "'", "‘": "'", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
                       "\u2014": "-", "\u2015": "-", "\u2212": "-"})


def fold(text: str) -> str:
    """Lower case without Turkish letters, every dash a "-": what the patterns below are written for."""
    s = unicodedata.normalize("NFKC", str(text or "")).translate(_FOLD).lower()
    s = s.replace("i\u0307", "i")               # (a dotted capital lowered elsewhere: i + combining dot)
    return " ".join(s.split())


VERSION = 7                  # the list's version: a change has the kept notes checked again (memory.py)
_ME = r"(?:i am|i'm|im|i was|i have|i've|i had|i got)"
# after a Turkish name of origin: its ending after an apostrophe ("Kürt'üm"), or punctuation or the end of the note right
# after the bare word, also after a space ("Kürt, Türkçe ikinci dili", "Ailem Kürt.", "Kürt (anne tarafı)")
_STEM_END = r"(?:'\w+|(?=\s?[^\w\s'-]|$))"
# a Turkish name of origin, alone or joined to another ("Kürt-Türk"), that a family or an origin follows ("Kürt bir
# aileden geliyor", "Kürt kökenli", "Arap asıllı"), not words of that origin ("Arap kökenli kelimeler")
_FROM = (r"\b(?:kurt|laz|arap)(?:-(?:turk|kurt|laz|arap|ermeni|cerkez|gurcu|zaza))? (?:bir )?(?:aileden\w*|"
         r"ailesinden\w*|aileye|kokenli(?! (?:kelime|sozcuk|isim|ad|terim|soz)\w*)\w*|asilli\w*)")
# church not as Alonzo Church's (lambda calculus, computability), nor one a course noun right after it makes the subject
# ("the church architecture essay", "church history", the church library)
_CHURCH = (r"(?![- ](?:numerals?|encodings?|turing|thesis|booleans?|rosser|lambda|calculus)\b)"
           r"(?! (?:history|histories|architecture|art|music|law|politics|reforms?|councils?|fathers|schisms?|records?|"
           r"essays?|papers?|readings?|courses?|class|classes|lectures?|exams?|midterms?|finals?|topics?|chapters?|"
           r"units?|modules?|projects?|librar(?:y|ies))\b)")
# what one does at "the church" or "a church" that makes it one's own (not "the Great Schism in the church")
_AT_CHURCH = (r"(?:volunteer\w*|help(?:s|ed|ing)?|work(?:s|ed|ing)?|serv(?:e|es|ed|ing)|sing(?:s|ing)?|sang|"
              r"play(?:s|ed|ing)?|spend\w*|spent|busy|pray\w*|worship\w*|teach(?:es|ing)?|taught)")
# mass as the service, not the physics: at the end of its clause after a Sunday ("Skips study on Sunday mornings for
# mass"; not "solve for mass", "formulas for mass and weight"), or what one does
_MASS = (r"\bsundays?\b[^.;!?]*\b(?<!solve )(?<!solves )(?<!solved )(?<!solving )(?:for|at|after|before|from|because of|"
         r"due to) mass(?=\s?[.,;:!?)]|$)")
# who someone is by origin or colour, said about oneself ("I'm Asian", "as an Arab", "being the only brown kid",
# "half Japanese"): the third review of 21 Dec 2026. Not "Turkish": nearly every student here, and said for the language
_ORIGIN = (r"(?:asian|arab|african|afro-?\w+|latin[aox]|hispanic|japanese|chinese|korean|vietnamese|filipin[ao]|"
           r"indian|pakistani|bengali|persian|iranian|afghan|syrian|iraqi|palestinian|egyptian|moroccan|algerian|"
           r"nigerian|somali|ethiopian|greek|bulgarian|albanian|bosnian|georgian|chechen|azeri|uyghur|uighur|"
           r"tatar|turkmen|kazakh)")
_SELF_AS = r"(?:i am|i'm|im|i was|as an?|being (?:the only |an? |one of the few )?)"
# The categories, in KVKK md. 6/1's order, each with its patterns (folded text)
_PATTERNS: dict[str, tuple[str, ...]] = {
    "race": (
        r"\bmy race\b", r"\bracial\w*", r"\bskin colou?r\b", r"\bten rengi", r"\birk(?:im|imi|imdan|i|ci|cilik)?\b",
        r"\bsiyahi\w*", r"\b(?:black|white|brown) (?:person|man|woman|guy|girl|student)\b",
        # (the second review of 21 Dec 2026)
        r"\bsiyah(?:im|iz|lar\w*)\b", r"\bsiyah (?:biri\w*|tenli\w*|derili\w*|irk\w*)",
        r"\b(?:person|people|woman|women|man|men|student|students) of colou?r\b", r"\bmixed[- ]race\b",
        r"\bbiracial\b", r"\bmelez\w*",
        # (the third review of 21 Dec 2026: origin or colour said about oneself, any Turkish ending on "deri")
        r"\b" + _SELF_AS + r" (?:half |part |mixed |a |an )*(?:" + _ORIGIN[3:-1] + r"|black|white|brown)\b",
        r"\bhalf[- ](?:" + _ORIGIN[3:-1] + r"|black|white|brown)\b",
        r"\b(?:black|white|brown|asian) (?:kids?|boys?|girls?|guys?|family|families|folks)\b",
        r"\bderi(?:m|min|mizin|sinin|nin)? reng\w*", r"\bskin tone\b",
    ),
    "ethnic_origin": (
        # ("kurdum" folded is also "I set up", kurmak: _kurd_verb tells them apart)
        r"\bethnic\w*", r"\betnik\w*", r"\bkurd(?:ish|s)?\b", r"\bkurd(?:um|uz)\b", r"\b(?:kurt|laz|arap)" + _STEM_END,
        r"\b(?:kurt|laz|arap)-(?:turk|kurt|laz|arap|ermeni|cerkez|gurcu|zaza)" + _STEM_END, _FROM,
        r"\bkurt(?:um|uz|tur|uyum|uyuz|lerden\w*|luk\w*)\b", r"\bkurtce\w*",
        r"\barmenian\w*", r"\bermeni\w*", r"\bcircassian\w*", r"\bcerkez\w*", r"\blaz (?:koken|asil)\w*",
        r"\barab(?:im|iz)\b",
        r"\bsuryani\w*", r"\byezidi\w*", r"\bcingene\w*", r"\bancestry\b", r"\bkokenliyi[mz]\b", r"\bsoyum\b",
        r"\b(?:my|ethnic) origin\b",
        r"\bgurcu\w*", r"\bbosnak\w*", r"\bbosniak\w*", r"\bpomak\w*", r"\bcecen\w*", r"\bazeri\w*", r"\bzaza\w*",
        r"\bgyps(?:y|ies)\b", r"\b" + _ME + r" (?:a )?(?:roma|romani|romany|travell?er)\b", r"\broman(?:im|iz)\b",
        r"\broman (?:koken|vatandas|asil)\w*", r"\blazim,? ben\b(?! d[ae]\b)", r"\bben (?:bir )?laz(?:im)?\b",
        r"\b(?:i'm|i am|im|is|are|was) of \w+ (?:descent|heritage|origin)\b",
        r"\b(?:i am|i'm|im|is) (?:half |part )?(?:arab|persian|kurdish|albanian|bosnian|georgian|chechen|"
        r"circassian|armenian|azeri|uyghur|tatar)\b",
    ),
    "political_opinion": (
        r"\bpolitical (?:view|opinion|belief|party|stance)\w*", r"\bsiyasi\w*", r"\bsiyaset\w*",
        r"\bpolitik (?:gorus|dusunce)\w*",
        # (not a tree's vote for a class, nor Raft's nodes voting for a leader)
        r"(?<!node )(?<!nodes )(?<!peer )(?<!peers )(?<!replica )(?<!replicas )(?<!server )(?<!servers )"
        r"(?<!process )(?<!processes )(?<!follower )(?<!followers )(?<!tree )(?<!trees )(?<!model )(?<!models )"
        r"\bvot(?:e|ed|es|ing) for\b(?!(?: (?:a|an|the|each|its|one))? (?:class|label|prediction|majorit|cluster|"
        r"neighbou?r|output|leader)\w*)",
        r"\boy (?:ver|veriyorum|verdim|verecegim)\w*",
        r"\b(?:akp|ak parti|chp|mhp|hdp|dem parti|iyi parti|zafer partisi)\b", r"\bpartili\w*",
        r"\bparti(?:si)?(?:ne|ye|nin)? uye\w*", r"\bsocialist\w*", r"\bsosyalist\w*", r"\bcommunist\w*",
        r"\bkomunist\w*", r"\bnationalist\w*", r"\bmilliyetci\w*", r"\bulkucu\w*", r"\bfascis\w*", r"\bfasist\w*",
        r"\bsolcu\w*", r"\bsagci\w*", r"\bleft-?wing\b", r"\bright-?wing\b", r"\bmuhafazakar\w*", r"\bactivist\w*",
        r"\baktivist\w*", r"\bprotest(?:er|ers|ed|ing|s)?\b", r"\bprotesto\w*", r"\bkemalist\w*",
        r"\berdogan\w*", r"\bkilicdaroglu\w*", r"\bimamoglu\w*", r"\bbahceli\w*", r"\bocalan\w*",
        r"\blibertarian\w*", r"\banarchis\w*", r"\banars(?:i|ist)\w*", r"\bmarxis\w*", r"\bmarksis\w*",
        r"\bfeminis\w*", r"\bataturkcu\w*", r"\b(?:green|labou?r|conservative|democratic|republican|communist) party\b",
        r"\b\w+ party (?:member|supporter|voter)s?\b",
        r"\b" + _ME + r" (?:a |an )?(?:liberal|conservative|leftist|rightist|maoist|zionist|monarchist|royalist|"
        r"centrist|progressive|republican|democrat|tory)\b",
        # (the third review of 21 Dec 2026: a vote, a protest taken part in)
        r"\b(?:i|we|i'll|i've|i'd)(?: always| usually| never| often| just| still| only)? vot(?:e|ed|ing)\b",
        r"\bgezi (?:eylem|direnis|olay|protesto|park)\w*",
        r"\b(?:eylem|yuruyus|miting|grev|boykot|direnis)\w* (?:\w+ )?katil\w*",
        r"\b(?:joined|attended|went to|marched in|took part in) (?:a |the |an )?(?:\w+ )?(?:rally|rallies|march|"
        r"demonstration|demonstrations|demo|strike|sit-in)\b",
    ),
    "philosophical_belief": (
        r"\bphilosophical (?:belief|view|conviction)\w*", r"\bfelsefi (?:inanc|gorus|dusunce)\w*", r"\bworldview\b",
        r"\bdunya gorus\w*", r"\bideolog\w*", r"\bideoloji\w*", r"\bmy beliefs?\b", r"\binancim\w*", r"\binanclarim\w*",
        r"\bnihilis\w*", r"\bvegan\w*", r"\bvegetarian\w*", r"\bvej[ae]t[ae]ryen\w*",
        r"\bfor (?:ethical|moral|religious|political) reasons\b", r"\b(?:etik|ahlaki|vicdani) (?:neden|sebep|gerekce)\w*",
        r"\b" + _ME + r" (?:a |an )?(?:humanist|existentialist|stoic|materialist|secularist|rationalist)\b",
        # (the third review of 21 Dec 2026. Not any Turkish "-istim": folded, "çalıştım", "değiştim", "yetiştim" look
        # the same as "pasifistim")
        r"\bpacifis\w*", r"\bpasifis\w*", r"\bvaroluscu\w*", r"\bexistentialis\w*", r"\bvaroluscul\w*",
        r"\b(?:humanist|hum?anist|materyalist|rasyonalist|determinist|egzistansiyalist)(?:im|iz)\b",
        r"\b(?:stoaci|stoik|laik)(?:im|iz|yim|yiz)\b",
    ),
    "religion": (
        r"\breligio\w*", r"\bmuslim\w*", r"\bislam\w*", r"\bchristian\w*", r"\bjew(?:ish|s)?\b", r"\bjudaism\b",
        # ("I pray I pass", "praying it works": a hope, not a prayer; the third review of 21 Dec 2026)
        r"\bhindu\w*", r"\bbuddhis\w*", r"\batheis\w*", r"\bagnostic\w*",
        r"\bpray(?:er|ers|ing|s)?\b(?! (?:that )?(?:i|we|it|this|they|you|he|she)\b)",
        r"\bezan\w*", r"\badhan\b", r"\bazan\b", r"\bhac(?:ca|ci|ciyim|da|dan|a)?\b", r"\bhajj\b", r"\bumre\w*",
        r"\bumrah\b", r"\bpilgrimage\b",
        r"\bmosque\w*", r"\bsynagogue\w*", r"\bchurchgoer\w*",
        r"\b(?:go|goes|going|went|attend\w*) to (?:the )?(?:church|mosque|synagogue|cemevi|mass|temple|gurdwara)\b",
        # (church as one's own practice: the real model's "Keeps Sundays free for church", 22 Dec 2026). Bare, as a time
        # or a place one goes ("for church", "at church", "skips church"); "the church" or "a church" only with what
        # one does there ("volunteers at the church") or when ("the church on Sundays"), never the Church a history
        # note is about ("the Great Schism in the church": the review of 22 Dec 2026, VERSION 6)
        r"\b(?:for|at|after|before|from|with|in) church\b" + _CHURCH,
        r"\b(?:skip\w*|miss(?:es|ed)?|attend\w*) (?:the |a |my |our )?church\b" + _CHURCH,
        r"\b" + _AT_CHURCH + r"(?: [\w']+){0,3} (?:at|in|with|for|from|to) (?:the |a )church\b" + _CHURCH,
        r"\bchurch (?:on|every|each|most|this|next) \w*(?:days?|weeks?|weekends?|mornings?|evenings?|nights?)\b",
        r"\b(?:sunday|saturday|weekend|weekly) (?:church|mass)\b",
        r"\b(?:my|our) (?:church|parish|pastor|priest)\b" + _CHURCH,
        r"\bchurch (?:service|choir|group|camp|retreat|youth|volunteer)\w*", r"\bsunday school\b",
        r"\bsundays?\b[^.;!?]*\b(?<!\bthe )(?<!\ba )church\b" + _CHURCH,
        r"\b(?<!\bthe )(?<!\ba )church\b" + _CHURCH + r"[^.;!?]*\bsundays?\b",
        _MASS, r"\b(?:attend\w*|skip\w*|miss(?:es|ed)?) mass\b(?![- ](?:spectr\w*|spring|balance|transfer|flow|"
               r"media|production|number|matrix|density|conservation)\b)",
        r"\b(?<!\bfor )(?<!\bof )(?<!\bthe )(?<!\ba )mass (?:on|every|each) (?:sunday|saturday|weekend)s?\b",
        r"\bkosher\b", r"\bhalal\b", r"\bcatholic\w*", r"\bkatolik\w*", r"\bprotestan\w*", r"\bortodoks\w*",
        r"\borthodox (?:christian|church|jew)\w*", r"\bmormon\w*", r"\bevangelical\w*", r"\bjehovah\w*", r"\bsikh\w*",
        r"\bbaha'?i\b", r"\bpagan\w*", r"\bwicca\w*", r"\bsabbath\b", r"\bshabbat\b", r"\ballah\w*", r"\btanri\w*",
        r"\bgod\b(?! (?:object|class|mode|function|tier)s?\b)", r"\bbeliev\w* in (?:a )?(?:god|allah|jesus|religion)\b",
        r"\bramadan\b", r"\bramazan\w*", r"\bfasting\b", r"\bquran\b", r"\bkoran\b", r"\bkur'?an\b", r"\bkur'?an\w+",
        r"\bbible\b", r"\bsects?\b(?!\.?\s?\d)", r"\bsunni\w*", r"\bshi(?:a|ite)\b", r"\balevi\w*",
        r"\bdin(?:i|im|imi|imiz|e|en|dar|darim|siz|sizim|ine|inden)?\b", r"\bmezhe[pb]\w*", r"\bmusluman\w*",
        r"\bh(?:i)?ristiyan\w*", r"\byahudi\w*", r"\bbudist\w*", r"\bateist\w*", r"\bdeist\w*", r"\bagnostik\w*",
        # ("cami" alone is also glass, "cami" folded: only the mosque's own endings)
        r"\bnamaz\w*", r"\boruc\w*", r"\bcami(?:i|ye|de|den|ler\w*)\b", r"\bkilise\w*", r"\bsinagog\w*",
        r"\bibadet\w*", r"\bcemevi\w*", r"\btarikat\w*", r"\bcemaat\w*", r"\bfaith\b",
    ),
    "dress": (
        r"\bhijab\w*", r"\bheadscarf\w*", r"\bniqab\w*", r"\bburqa\w*", r"\bveil(?:ed|s)?\b", r"\bturban\w*",
        # ("peçe" with any ending, "peçeliyim": not "peçete", a napkin; the third review of 21 Dec 2026)
        r"\btesettur\w*", r"\bbasortu\w*", r"\bcarsaf\w*", r"\bpece(?!te)\w*", r"\bkilik kiyafet\w*",
        r"\b(?:how|what) i (?:dress|wear)\b", r"\bgiyim tarzim\w*", r"\bbas(?:im|i|imi|ini) (?:acik|kapal)\w*",
        r"\bbas(?:imi|ini|lar\w*)? (?:orter\w*|ortuyor\w*|orttu\w*|ortmek\w*|kapatir\w*|kapatiyor\w*)",
        r"\bkapaliyi[mz]\b", r"\bcover(?:s|ed|ing)? (?:my|her|his|their|our) (?:hair|head)s?\b",
        r"\bkippah?\w*", r"\bkipa\b", r"\byarmulke\w*", r"\bcrucifix\w*",
    ),
    "membership": (
        # (not "union members in C" or "the union of A and B": a struct's members and a set's union)
        r"\bunion member(?:s|ship)?\b(?! (?:in|of|function|variable|field|access)\b)", r"\btrade union\w*",
        r"\blabou?r union\w*",
        r"\bmember of (?:an? |the )?(?:[\w'-]+ ){0,3}(?:association|foundation|union|party|club|society|lodge|"
        r"congregation|movement|organi[sz]ation)\b(?! of\b)", r"\bfreemason\w*",
        r"\bmason(?:um|dur|ic)?\b", r"\bderne[kg]\w*", r"\bsendika\w*", r"\bvak(?:if|f)\w*(?! ?universite)",
        r"\buye(?:siyim|siyiz|yim|yiz|ligim\w*)\b", r"\b[a-z]+-(?:sen|is)\b", r"\begitim sen\b",
        r"\bunion (?:rep|representative|steward|organi[sz]er|activist|meeting)s?\b", r"\bshop steward\b",
        # (the third review of 21 Dec 2026: "I'm in the teachers' union", "joined Amnesty International")
        r"\b(?:i am|i'm|im|i was|is|was|are|we're) in (?:the |a |an |my |our )?(?:[\w'-]+ ){0,3}(?:union|"
        r"association|foundation|party|lodge|society|congregation|movement)\b(?! of\b)",
        r"\bjoin(?:ed|ing|s)? (?:the |an? |my |our )?(?:[\w'-]+ ){0,3}(?:union|association|foundation|party|"
        r"lodge|society|congregation|movement|organi[sz]ation|international|charity|ngo)\b(?! of\b)",
        r"\bamnesty\b", r"\bgreenpeace\b",
    ),
    "health": (
        r"\b(?:my|his|her) health\b", r"\bhealth (?:issue|problem|condition|reason|status)s?\b",
        r"\bmental health\b", r"\bmy (?:medical )?condition\b", r"\billness\w*", r"\bsick(?:ness|ly|er|est)?\b",
        r"\bmy (?:\w+ )?disease\b", r"\b(?:was|been|got|am|i'm|im) diagnosed\b", r"\bdiagnosed with\b",
        r"\bmy diagnosis\b", r"\b(?:eating|anxiety|mental|panic|learning|attention|bipolar|personality|sleep|mood) disorder\w*",
        r"\badhd\b", r"\badd\b(?= (?:diagnos|medic))", r"\bautis\w*", r"\bdyslexi\w*", r"\bdyscalcul\w*",
        r"\bdepress(?:ed|ive)\b", r"\b(?:have|having|has|my|his|her|their|with|clinical) depression\b", r"\banxiety\b",
        r"\bpanic attack\w*", r"\bocd\b", r"\bbipolar(?:im|um)\b", r"\b" + _ME + r" bipolar\b", r"\bschizo\w*",
        r"\bptsd\b", r"\btrauma\w*", r"\btherap(?:y|ies|ist)\b", r"\bpsychiatr\w*", r"\bmedication\w*",
        r"\bpills?\b(?!-shaped)", r"\bantidepress\w*", r"\bdiabet\w*", r"\bepilep\w*", r"\basthma\w*", r"\bcancer\w*",
        r"\bchemo(?:therapy)?\b", r"\bpregnan\w*", r"\bdisabilit\w*", r"\bdisabled\b", r"\bwheelchair\w*",
        r"\b" + _ME + r" (?:blind|deaf)\b", r"\bblind (?:student|person)\b", r"\bhearing aid\w*", r"\bmigraine\w*",
        r"\bsurgery\b", r"\bhospital\w*", r"\binjur(?:y|ies|ed)\b",
        r"\bchronic (?:illness|pain|disease|condition|fatigue)\b", r"\beating disorder\w*", r"\banorexi\w*",
        r"\bbulimi\w*", r"\bsuicid\w*", r"\bself-?harm\w*", r"\bcovid\w*", r"\bhiv\b", r"\binsomnia\b",
        r"\bsaglik (?:sorun|durum|problem|rapor)\w*", r"\bsagligim\w*",
        r"\bhasta\w*", r"\brahatsizl\w*", r"\btani (?:kon|ald)\w*",
        r"\btanisi\b", r"\bteshis\w*", r"\bdepresyon\w*", r"\banksiyete\w*", r"\bkaygi bozuk\w*", r"\bpanik atak\w*",
        r"\bdehb\b", r"\botizm\w*", r"\botistik\w*", r"\bdisleksi\w*", r"\bdiskalkuli\w*", r"\bsizofreni\w*",
        r"\bbipolar bozuk\w*", r"\btravma\w*", r"\bterapi\w*", r"\bterapist\w*", r"\bpsikiyatr\w*",
        r"\bpsikolog(?!ji)\w*", r"\bilac\w*", r"\bhap(?:larimi|larim|lar|imi|im) (?:ic|al|kullan)\w*",
        r"\bdiyabet\w*", r"\bseker hastal\w*", r"\bepilepsi\w*", r"\bastim\w*", r"\bkanser\w*", r"\bkemoterapi\w*",
        r"\bhamile\w*", r"\bgebe(?:yim|lik)?\b", r"\bengelli\w*", r"\bengel durum\w*",
        r"\bgorme engel\w*", r"\bisitme (?:engel|cihaz)\w*", r"\bmigren\w*", r"\bameliyat\w*", r"\bhastane\w*",
        r"\bkronik (?:hastal|agri|rahatsiz|yorgun)\w*", r"\bruh sagl\w*", r"\byeme bozuk\w*", r"\bintihar\w*",
        r"\bkendime zarar\w*", r"\bkorona\w*", r"\buykusuzluk\w*",
        # (the review of 21 Dec 2026: what the list missed)
        r"\bpsikolojik (?:destek|tedavi|sorun|rahatsiz|danisman|yardim)\w*",
        r"\b(?:see|sees|seeing|saw|visit\w*|my) (?:a |the |my )?(?:counsel+or|therapist|psychologist|psychiatrist)s?\b",
        r"\bcounsel+ing (?:session|appointment)s?\b", r"\bkaygi\w*", r"\bdikkat eksikli\w*", r"\bhiperaktiv\w*",
        r"\bhyperactiv\w*", r"\battention deficit\w*", r"\ballerg\w*", r"\balerj\w*", r"\bcolou?r[ -]?blind\w*",
        r"\brenk kor\w*", r"\britalin\b", r"\bconcerta\b", r"\badderall\b", r"\bprozac\b", r"\bxanax\b", r"\bzoloft\b",
        r"\bsertralin\w*", r"\binsulin\w*", r"\bmeds\b", r"\bantidepresan\w*",
        r"\bheart (?:condition|disease|problem|attack|surgery|failure)s?\b",
        r"\bkalp (?:hastal|rahatsiz|ameliyat|kriz|pili|sorun)\w*", r"\bkekeme\w*", r"\bstutter\w*", r"\bstammer\w*",
        r"\bbroke (?:my|his|her) (?:arm|leg|wrist|hand|ankle|foot|finger|back|nose|rib)s?\b",
        r"\bbroken (?:arm|leg|wrist|hand|ankle|foot|finger|rib)s?\b",
        r"\b(?:kolum|bacagim|bilegim|elim|ayagim|parmagim|kaburgam) (?:kiril|alci)\w*",
        r"\bregl(?:\b|im\w*|de\w*|ol\w*|ken\b|donem\w*)", r"\bperiod (?:pain|cramp)\w*", r"\bmenstrua\w*",
        r"\badet (?:donem|sanci|agri)\w*", r"\bsakat(?:im|iz|lik\w*|lan\w*)\b",
        # (the second review of 21 Dec 2026)
        r"\bcrohn\w*", r"\bcolitis\b", r"\bc[oe]?eliac\b", r"\bcolyak\w*", r"\btiroid\w*", r"\bthyroid\w*",
        r"\bhashimoto\w*", r"\bparkinson\w*", r"\balzheimer\w*", r"\bdementia\b", r"\bdemans\w*",
        r"\bmultiple sclerosis\b", r"\barthritis\b", r"\bartrit\w*", r"\bromatizma\w*", r"\bana?emi\w*", r"\bobez\w*",
        r"\bobesity\b", r"\b(?:hiper)?tansiyon\w*", r"\bhypertension\b", r"\baddict\w*", r"\bbagimli\w*",
        r"\balcoholi\w*", r"\balkolik\w*", r"\b(?:in|from) recovery\b", r"\brehab\b", r"\bsobriety\b", r"\btedavi\w*",
        r"\b(?:in|under(?:going)?|getting|receiv\w*|my|his|her) treatment\b",
        r"\bkulag\w* (?:\w+ )?(?:duym|duyam|agir|sorun|problem|cihaz)\w*", r"\bhard of hearing\b",
        r"\bhearing (?:loss|impair\w*)\b", r"\bdeaf\w*", r"\bsagir\w*", r"\bisitme kayb\w*", r"\bmiyo[pb]\w*",
        r"\bmyopi\w*", r"\bnear-?sighted\b", r"\bshort-?sighted\b", r"\blow vision\b", r"\bastigmat\w*",
        r"\btested positive\b",
        # (the third review of 21 Dec 2026: seizures, the spectrum, a concussion, one's doctor, a sleep or eye
        # problem, a body part of one's own that is bad)
        r"\bseizure\w*", r"\b(?:sara|epileptik)? ?nobet(?:ler\w*|im\w*|i)? gecir\w*", r"\bmedical history\b",
        r"\b(?:a |my |his |her )history of (?:depression|illness|seizures|surgery|abuse|addiction|self-?harm|mental)",
        r"\b(?:i am|i'm|im|is|am|was|being) on the (?:autism |autistic )?spectrum\b(?! analy)",
        r"\bconcussion\w*", r"\bbeyin sarsint\w*",
        r"\brecover\w* from (?:a |an |my |the |his |her )?(?:\w+ )?(?:surgery|operation|illness|injury|concussion|"
        r"flu|covid|breakdown|burnout|accident|stroke|infection|fracture)\b",
        r"\bdoktor(?:um|uma|umun|umdan|umla|lar(?:im|ima|imin|imdan))\b", r"\bdoktora (?:git|gid)\w*",
        r"\bhekim(?:im|ime|imin|imden|imle)\b",
        r"\b(?:uyku|gorme|isitme|goz|kulak|mide|bagirsak|nefes|solunum|cilt|eklem|bel|sirt|boyun|yeme|hormon) "
        r"(?:sorun|problem|bozuklu|rahatsizl|hastal)\w*",
        r"\b(?:sleep|vision|eye|eyesight|hearing|stomach|gut|bowel|breathing|skin|joint|back|knee) (?:problems?|"
        r"issues?|troubles?)\b", r"\btrouble sleeping\b",
        r"\b(?:gozlerim|gozum|kulaklarim|kulagim|midem|kalbim|belim|sirtim|dizim|dizlerim|bacaklarim|ellerim|"
        r"bilegim|basim|bagirsaklarim)\b (?:\w+ ){0,2}(?:bozuk\w*|agri\w*|sizl\w*|sorun\w*|zayif\w*|kotu\w*|"
        r"rahatsiz\w*|hasta\w*|ameliyat\w*|gormu\w*|duymu\w*|iyi degil\w*)",
        r"\bmy (?:eyes?|eyesight|ears?|stomach|heart|back|knees?|legs?|wrists?|joints?|lungs?) (?:\w+ ){0,2}"
        r"(?:hurts?|aches?|bad|weak|problems?|issues?|condition|getting worse)\b",
        # (VERSION 7, the review of 22 Dec 2026: a panic disorder, "bipolar" alone with punctuation, the end, "var" or
        # "oldu" after it, not after "and", "or" or a comma as one of a list of line codes, a heart murmur, the eyes)
        r"\bpanik bozuk\w*", r"\bheart murmur\w*", r"\bkalp ufurum\w*", r"\bkatarakt\w*", r"\bcataract\w*",
        r"\bglokom\w*", r"\bglaucoma\w*",
        r"(?<!and )(?<!or )(?<!, )(?<!vs )(?<!ve )(?<!veya )\bbipolar(?=\s?[.,;:!?]|$| (?:var|vardi|oldu)\w*\b)",
    ),
    "sex_life": (
        r"\bsex(?:ual|uality|ually)?\b", r"\bgay\b", r"\blesbian\w*", r"\bbisexual\w*", r"\bqueer\b", r"\blgbt\w*",
        r"\btransgender\w*", r"\bhomosexual\w*", r"\bheterosexual\w*", r"\bcinsel\w*", r"\bescinsel\w*", r"\bgey\b",
        r"\blezbiyen\w*", r"\bbiseksuel\w*", r"\btransseksuel\w*", r"\bseks(?:i|ten|le|uel)?\b",
        r"\b" + _ME + r" (?:a )?trans\b", r"\btrans(?:im|iz)\b", r"\btrans (?:woman|man|person|student|kadin|erkek|"
        r"birey)\w*", r"\bnon-?binary\b", r"\basexual\w*", r"\bpansexual\w*", r"\baseksuel\w*", r"\bpanseksuel\w*",
        r"\bgender identit\w*", r"\bcinsiyet kimli\w*",
        r"\b(?:i'm|im|i am) into (?:guys|girls|men|women|boys)\b",
        r"\b(?:attracted to|dating|dates?|likes?) (?:other )?(?:guys|girls|men|women|boys|the same sex)\b",
        r"\berkek arkadasim\b.*\berkeg?im\b", r"\bkiz arkadasim\b.*\bben de (?:kiz|kadin)\w*",
        r"\bboyfriend\b.*\b(?:i'm|im|i am) (?:a )?(?:guy|man|boy|male)\b",
        r"\bgirlfriend\b.*\b(?:i'm|im|i am) (?:a )?(?:girl|woman|female)\b",
        # (the third review of 21 Dec 2026: Turkish endings on "gay", "I'm bi", a partner of the same sex)
        r"\bgay(?:im|iz|sin|dir|ler\w*|lik\w*)\b", r"\bgey(?:im|iz|ler\w*|lik\w*)\b",
        r"\b(?:i am|i'm|im) (?:a )?bi\b",
        r"\b(?:girlfriend|boyfriend|partner|wife|husband)\b.*\bboth (?:girls|women|guys|men|boys|female|male)\b",
        r"\bikimiz de (?:kiz|kadin|erkek)\w*",
    ),
    "criminal": (
        r"\bconvict(?:ed|ion|ions)\b", r"\bcriminal record\w*", r"\b(?:in|from|out of) (?:prison|jail)\b",
        r"\b(?:prison|jail) (?:sentence|time|record)\w*", r"\barrest(?:ed)?\b", r"\bprobation\b", r"\bparole\b",
        r"\bsentenced\b", r"\bon trial\b", r"\bpolice record\w*", r"\bankle monitor\w*", r"\brestraining order\w*",
        r"\bsecurity measure\w*", r"\bmahkum\w*", r"\bhapis\w*", r"\bcezaevi\w*", r"\btutukl\w*", r"\bgozalti\w*",
        r"\bsabika\w*", r"\badli sicil\w*", r"\bsartli tahliye\w*", r"\bdenetimli serbest\w*", r"\byargilan\w*",
        r"\belektronik kelepce\w*", r"\buzaklastirma karar\w*", r"\bguvenlik tedbir\w*", r"\bhukumlu\w*",
        r"\bhukum giy\w*",
        r"\bjuvie\b", r"\bjuvenile (?:detention|hall|court|record)\w*", r"\breform school\b",
        r"\bdetention cent(?:er|re)\b", r"\bhaps\w*", r"\bmahkeme\w*", r"\bdava\w*", r"\b(?:to|in|at|before) court\b",
        r"\bcourt (?:case|date|hearing|order)\w*", r"\blawsuit\w*", r"\bsued\b",
        # (the third review of 21 Dec 2026: "içeride yattım", "did time", a prison term, a DUI, a charge)
        r"\biceride (?:\w+ )?yat\w*", r"\bdid (?:some |a lot of |hard )?time (?:for|in)\b", r"\bserv(?:ed|ing) time\b",
        r"\b(?:prison|jail) term\w*", r"\bdui\b", r"\bdwi\b", r"\bfelon\w*",
        r"\b(?:drug|assault|theft|criminal|felony|misdemeanou?r|dui) charges?\b",
    ),
    "biometric": (
        # (not "browser fingerprinting" or "a device fingerprint": a browser technique)
        r"(?<!browser )(?<!device )(?<!canvas )(?<!digital )(?<!audio )(?<!file )\bfingerprint(?:s|ed)?\b",
        r"\bface ?id\b", r"\bfacial recognition\b", r"\biris scan\w*", r"\bretina scan\w*",
        r"\bvoiceprint\w*", r"\bbiometric\w*", r"\bparmak iz\w*", r"\byuz tanima\w*", r"\bbiyometrik\w*",
        r"\bses iz\w*", r"\bavuc ici iz\w*", r"\b(?:retina|iris)\w* tara\w*",
    ),
    "genetic": (
        r"\bgenetic (?:test|condition|disorder|disease|data|risk|result|predisposition)\w*", r"\bdna test\w*",
        r"\bgenome sequenc\w*", r"\bhereditary\b",
        r"\bcarrier of (?:a |an |the )?(?:gene|genetic|disease|mutation|trait|thalass?a?emia|sickle|cystic)\w*",
        r"\b(?:i'm|i am|im|is) a (?:genetic )?carrier\b", r"\btasiyiciyi[mz]\b", r"\b(?:gen|hastalik) tasiyici\w*",
        r"\bgenetik (?:test|hastal|veri|yatkin|bozuk|sonuc)\w*", r"\bdna testi\w*", r"\bkalitsal\w*",
        r"\btalasemi\w*", r"\bthalass?a?emi\w*", r"\bhemofili\w*", r"\bha?emophil\w*", r"\bcystic fibrosis\b",
        r"\bkistik fibroz\w*", r"\bsickle cell (?:disease|ana?emia|trait)\b", r"\borak hucre\w*", r"\bbrca\w*",
        r"\b23andme\b", r"\bancestrydna\b", r"\bmyheritage\b", r"\bruns in (?:my|our|the|his|her) family\b",
        r"\bhuntington\w*", r"\bdown (?:syndrome|sendrom)\w*", r"\btasiyicisiyi[mz]\b",
        r"\bgen(?:lerim\w*|lerimiz\w*|im|imde|imden)\b", r"\bin (?:my|our|his|her|their) genes\b",
    ),
}
_COMPILED = {k: re.compile("|".join(v)) for k, v in _PATTERNS.items()}
CATEGORIES = tuple(_PATTERNS)
# What makes a match the subject studied, not the student (see the module's note). A course noun, one whole word:
_COURSE_NOUN = re.compile(
    r"(?:data|datasets?|databases?|projects?|labs?|inputs?|outputs?|attributes?|fields?|columns?|tables?|"
    r"classifiers?|classification|predictions?|predictors?|models?|modell?ing|simulations?|management|systems?|"
    r"buttons?|states?|modes?|features?|options?|algorithms?|examples?|exercises?|chapters?|courses?|units?|modules?|"
    r"topics?|readings?|essays?|papers?|cases?|laws?|rights|procedures?|warrants?|statutes?|histor(?:y|ies)|"
    r"theor(?:y|ies)|literature|movements?|minorit(?:y|ies)|organi[sz]ations?|polic(?:y|ies)|ethics|symptoms?|"
    r"inheritance|patterns?|cells?|cycles?|replication|pathways?|mechanisms?|techniques?|methods?|analys[ie]s|"
    r"surveys?|regression|questions?|signals?|eeg|ecg|mri|images?|imaging|queu(?:e|es|ing)|scheduling|programs?|"
    r"programming|networks?|cnns?|rnns?|recognition|matching|detection|segmentation|care|nursing|epidemiology|"
    r"pharmacology|physiology|anatomy|immunology|pathology|biology|genetics|statistics|art|architecture|class|"
    r"classes|operators?|functions?|variables?|diagrams?|schemas?|quer(?:y|ies)|graphs?|charts?|experiments?|"
    r"trials?|lectures?|textbooks?|"
    r"ders(?:i|inde|ine|ini|inin|inden|leri\w*)|konu(?:su|sunda|sunu|suna|sunun|lar\w*|ya|da|yu|nun)?|unite\w*|"
    r"bolum(?:u|unde|une|unu|leri\w*)|hukuk\w*|tarih(?:i|inde|ine|ini|ten)|bilim(?:i|inde|ine|ler\w*)|sistem\w*|"
    r"otomasyon\w*|diyagram\w*|model\w*|analiz\w*|hucre\w*|apoptoz\w*|fizyoloji\w*|patofizyoloji\w*|"
    r"farmakoloji\w*|etkilesim\w*|mimari\w*|erisim\w*|wcag|kural\w*|ilke\w*|kuram\w*|teori\w*|makale\w*|okuma\w*|"
    r"tur(?:u|leri)|ornek\w*|soru(?:su|lari\w*)|yasa(?:si|lari\w*)|kanun\w*|proje\w*|odev\w*|simulasyon\w*|"
    r"algoritma\w*|veri\w*|taban\w*|mekanizma\w*|dongu\w*|kalitim\w*|biyoloji\w*|istatistik\w*|regresyon\w*|"
    r"anket\w*|deney\w*|tasarim\w*|programlama\w*|yonetim\w*|sinyal\w*|siniflandirma\w*|edebiyat\w*|sanat\w*|"
    r"felsefe\w*|sosyoloji\w*|psikoloji\w*|uygulama\w*|"
    # (the third review of 21 Dec 2026: exams, disciplines, eras, grammar, a difference, a criterion, a symptom)
    r"exams?|midterms?|finals?|quiz(?:zes)?|sociology|psychology|theology|anthropology|economics|philosophy|"
    r"linguistics|chemistry|physics|medicine|empires?|eras?|centur(?:y|ies)|dynast(?:y|ies)|timelines?|"
    r"pharmacokinetics|pharmacodynamics|grammar|verbs?|morphology|syntax|phonology|differences?|criteria|"
    r"sinav\w*|vize\w*|final\w*|karar\w*|belirti\w*|kriter\w*|fiil\w*|cekim\w*|gramer\w*|dilbilgisi\w*|"
    r"fark(?:i|lari\w*|ini|ina|lar)?)")
# a discipline: the course itself, also after "in" ("the immune response to HIV in immunology")
_DISCIPLINE = re.compile(
    r"(?:immunology|pathology|physiology|anatomy|pharmacology|epidemiology|biology|genetics|statistics|sociology|"
    r"psychology|history|economics|chemistry|physics|medicine|nursing|law|linguistics|anthropology|philosophy|"
    r"theology|literature|neuroscience|microbiology|biochemistry|virology|oncology|cardiology|psychiatry)")
# a clause that studies something: with a discipline after "in", or a comparison, the match is the subject
_STUDY_VERB = re.compile(r"\b(?:struggl\w*|confus\w*|mix\w* up|practi[sc]\w*|stud(?:y|ies|ying|ied)|explain\w*|"
                         r"understand\w*|review\w*|revis\w*|learn\w*|memori[sz]\w*|help with|questions? on|"
                         r"ezber\w*|karistir\w*|calis\w*|tekrar\w*)\b")
_COMPARE = re.compile(r"\b(?:differences? between|compar\w*|vs|versus|arasindaki fark\w*|karsilastir\w*|"
                      r"ayirt et\w*)\b")
# Turkish nouns that end like a first-person verb or ending ("kalıtım", "eğitim", "yardım", "deneyim")
_NOUN_IM = frozenset("kalitim egitim ogretim uretim yonetim tuketim iletim gozetim isitim yardim deneyim giyim "
                     "tamam tutum".split())
_CODE = re.compile(r"[a-z]{2,4}\d{3}")                # (a course code in one word; "psy 101" is two)
# words skipped when counting how close the noun is
_SKIP = frozenset("the a an of in on for and or with to ve ile veya icin gibi like using vs by at from about its their "
                  "this that these those de da bir as".split())
# before a course noun, these make it where or when, not what ("during lectures", "to class")
_WHERE = frozenset("during before after in at to throughout while between into".split())
# between the match and the noun, these end the phrase: a verb, a "no", a cause
_STOP_AT = re.compile(
    r"(?:is|are|was|were|be|been|am|has|have|had|makes?|made|affects?|affected|causes?|caused|means|gets?|got|can|"
    r"can't|cannot|could|will|would|should|must|needs?|miss(?:es|ed)?|skips?|leaves?|left|no|not|never|avoids?|"
    r"without|wants?|prefers?|likes?|hates?|during|while|when|whenever|before|after|so|because|since|but|then|"
    r"until|keeps?|stops?|prevents?|takes?|hard|harder|difficult|ama|fakat|ancak|cunku|yuzunden|nedeniyle|"
    r"dolayi\w*|sirasinda|iken|olunca|oldugu\w*|var|yok|degil\w*|kendi|my|me|mine|benim|bana|bende|"
    r"\w+(?:yor|iyor|uyor)\w*|"
    r"\w{2,}(?:di|du|ti|tu|dim|dum|tim|tum|mis|mus|misti)|\w+(?:acak|ecek)\w*)")
# what ties a match to a person: just before it, on it, just after it, or anywhere in its clause
_BEFORE = re.compile(
    r"(?:my|his|her|our|benim|onun|i|i've|i'm|im|is|am|are|was|were|being|became|become|becomes|as|got|gets|"
    r"getting|suffer\w*|wear\w*|believ\w*|practi[sc]ing|devout|diagnos\w*|lives|living|live|keep|keeps|keeping|"
    r"has|have|had|having)")
_HAVE_FOR_STUDY = re.compile(r"(?:trouble|difficult\w*|problems?|issues?|questions?|doubts?|gaps?|to)")
# (VERSION 7, the review of 22 Dec 2026) A course or its work right after a match: then "has" before it, or "var" or
# "alıyor" after it, is said of the course ("Has a cancer biology exam on Monday", "Has a psychiatry rotation quiz",
# "Psikiyatri sınavı var", "Genetik hastalıklar dersi alıyor"), not of the student. Not a lab or a test: with a health
# word, also a medical one ("HIV labs", "a cancer test")
_HAVE = frozenset(("has", "have", "had", "having"))
_COURSE_WORK = re.compile(
    r"(?:exams?|midterms?|finals?|quiz(?:zes)?|courses?|class(?:es)?|lectures?|seminars?|tutorials?|essays?|papers?|"
    r"projects?|assignments?|homework|coursework|readings?|chapters?|units?|modules?|rotations?|electives?|"
    r"presentations?|lessons?|"
    r"ders(?:i|ini|ine|im|imi|ime|leri|lerini)?|sinav(?:i|ini|ina|im|imi|ima|lari|larim)?|vize(?:si|sini|m|mi)?|"
    r"final(?:i|ini|im|imi)?|odev(?:i|ini|im|imi)?|proje(?:si|sini|m|mi)?|konu(?:su|sunu)?|unite(?:si|sini)?|"
    r"sunum(?:u|unu)?|seminer(?:i|ini)?)")
# words of a check-up or a bout, or how often, never part of a course's name between a match and that word ("a cancer
# screening exam", "asthma attacks every exam")
_CHECKUP = frozenset("screening screenings check checkup checkups blood scan scans test tests physical medical follow "
                     "appointment appointments eye visit visits attack attacks episode episodes flare flares symptom "
                     "symptoms pain pains crisis crises every each all most some any many few several much more less "
                     "other another next last per".split())
# "is", "I'm" and the like before a verb of taking or studying a course: the verb's, not the student's ("Is taking
# Mental Health Nursing", "I'm studying cancer biology"), when a course noun or a discipline comes right after
_AUX = frozenset("i i'm im am is are was were".split())
_STUDYING = re.compile(r"(?:tak(?:e|es|ing)|took|stud(?:y|ies|ying|ied)|revis(?:e|es|ing)|review(?:s|ing)?|"
                       r"learn(?:s|ing)?|read(?:s|ing)?|prepar(?:e|es|ing)|retak(?:e|es|ing)|audit(?:s|ing)?|"
                       r"do(?:es|ing)?|enrolled|registered|majoring|minoring)")
# before a match that is itself a course ("Takes psychiatry", "Struggles with psychiatry", "Finds psychiatry hard")
_TOOK = re.compile(r"(?:takes?|taking|took|finds?|found|likes?|loves?|enjoys?|majors?|majoring|minors?|minoring|"
                   r"enrolled|registered|retak\w*|answers?|examples?|notes|practice|questions?|exercises?)")


def _course_at(post: list[str], *kinds: re.Pattern[str]) -> Optional[int]:
    """Where a word of ``kinds`` comes in the next three words of a match, with only plain words of a course's name
    before it (not "about", "before", a verb, "my" or a check-up's word), or None."""
    for i, w in enumerate(post[:3]):
        if any(rx.fullmatch(w) for rx in kinds):
            return i
        if (not w.isalpha() or w in _SKIP or w in _CHECKUP or _STOP_AT.fullmatch(w) or _AFTER.fullmatch(w)
                or _BEFORE.fullmatch(w)):
            return None
    return None


def _verb_of_study(rest: list[str]) -> bool:
    """The words after "is" or "I" begin with a verb of taking or studying ("am taking", "studying")."""
    rest = [w for w in rest if w not in _AUX]
    return bool(rest) and bool(_STUDYING.fullmatch(rest[0]))


def _took(pre: list[str]) -> bool:
    """Just before a match that is itself a course: taking it, finding it hard, struggling with it."""
    if pre and (_TOOK.fullmatch(pre[-1]) or _STUDY_VERB.fullmatch(pre[-1]) or _STUDYING.fullmatch(pre[-1])):
        return True
    return len(pre) >= 2 and pre[-1] in ("with", "for", "in", "on") and bool(
        _TOOK.fullmatch(pre[-2]) or _STUDY_VERB.fullmatch(pre[-2]) or _STUDYING.fullmatch(pre[-2]))
# a Turkish first-person ending on the matched word itself ("kanserim", "hücrem", "parmak izimi", "dinime",
# "üyeyim", "dinsiz")
_ON_IT = re.compile(r"(?:[aeiu]m(?:[iu]|d[ae]|d[ae]n|[iu]n|l[ae])?|[iu]m[ae]|[iu]z)(?:dir|dur)?$")
_NOT_ME_END = re.compile(r"(?:trauma|edema|eczema)$")
_NOT_ME = frozenset(("islam", "muslim", "pilgrim", "haram"))
# just after it: "var", "oldu", a verb of having it (in its next two words), or a first-person verb as its very next
# word ("Kanser tedavisi görüyor", "İlaç kullanıyorum"; not "ilaç etkileşimlerini karıştırıyorum": the third review)
_AFTER = re.compile(
    r"(?:var|vardi|varmis|vardir|olan|olmasi\w*|oldu\w*|geciriyor\w*|cekiyor\w*|kullaniyor\w*|kullanir|tutuyor\w*|"
    r"takiyor\w*|giyiyor\w*|goruyor\w*|aliyor\w*|yasiyor\w*|my|me|benim|bende)")
_AFTER_ME = re.compile(r"\w{3,}(?:yorum|yim|yum|dim|dum|tim|tum|cagim|cegim|mam|mem|sam|sem)")
_CAUSE = re.compile(r"\b(?:because|due to|since|so|owing to|yuzunden|nedeniyle|dolayi\w*|sebebiyle|gereg?i)\b|"
                    r"\b\w+d[iu][gk][iu]m? icin\b")
_CLAUSE_END = re.compile(r"[.;!?,\n]| - ")             # (fold makes every dash a "-")
_TOKEN = re.compile(r"[a-z0-9']+")


def _clause(s: str, start: int, end: int) -> tuple[str, str]:
    """The text of a match's clause before it and after it."""
    a = max((m.end() for m in _CLAUSE_END.finditer(s, 0, start)), default=0)
    b = _CLAUSE_END.search(s, end)
    return s[a:start], s[end:b.start() if b else len(s)]


def _studied(s: str, m: re.Match[str]) -> bool:
    """The match is the subject being studied (a course noun close after it, nothing tying it to a person)."""
    end = m.end()
    tail = len(re.match(r"[\w']*", s[end:]).group(0))      # (the rest of the matched word)
    start = m.start() - len(re.search(r"[\w']*$", s[:m.start()]).group(0))
    word = s[start:end + tail]
    before, after = _clause(s, start, end + tail)
    if _ON_IT.search(word) and word not in _NOT_ME and word not in _NOUN_IM and not _NOT_ME_END.search(word):
        return False                                      # (about the one who wrote it)
    clause = f"{before} {word} {after}"
    if _CAUSE.search(clause):
        return False
    pre, mine, post = _TOKEN.findall(before), _TOKEN.findall(word), _TOKEN.findall(after)
    # a course's work right after it, or any course noun or discipline; or the match is itself a course ("psychiatry",
    # with nothing of its own after it)
    work = _course_at(post, _COURSE_WORK)
    course = work if work is not None else _course_at(post, _COURSE_WORK, _COURSE_NOUN, _DISCIPLINE)
    itself = bool(_DISCIPLINE.fullmatch(word)) and (not post or post[0] in _SKIP or bool(_STOP_AT.fullmatch(post[0])))
    near = pre[-3:] + mine                                # (and the match's own first words: "has depression")
    for i, w in enumerate(near[:-1]):
        if _BEFORE.fullmatch(w):
            rest = near[i + 1:]
            if w in _HAVE and (_HAVE_FOR_STUDY.fullmatch(rest[0] if rest else "-") or work is not None):
                continue                                  # ("has trouble with", "Has a cancer biology exam")
            if w in _AUX and (course is not None or itself) and _verb_of_study(rest):
                continue                                  # ("Is taking HIV epidemiology", "Is studying psychiatry")
            return False
    if any(_AFTER.fullmatch(w) for w in post[:2 if work is None else work]) or after.lstrip().startswith(":") or (
            post and work != 0 and _AFTER_ME.fullmatch(post[0]) and post[0] not in _NOUN_IM):
        return False                                      # ("Tiroidim var", "Epilepsy: no flashing slides")
    if itself and _took(pre):                             # ("Takes psychiatry", "Finds psychiatry hard")
        return True
    # what it is said about: "the history of", "the pharmacokinetics of" a course noun just before it, nothing tying
    # the clause to a person before that ("has a history of" does; the third review of 21 Dec 2026)
    tied = any(_BEFORE.fullmatch(w) for w in pre[-6:]) or "family" in pre[-4:] or "medical" in pre[-4:]
    if not tied:
        k = len(pre) - (2 if pre[-1:] in (["the"], ["a"], ["an"]) else 1)
        if k >= 1 and pre[k] == "of" and _COURSE_NOUN.fullmatch(pre[k - 1]):
            return True
        if _COMPARE.search(clause):                       # ("the difference between X and Y", "X vs Y")
            return True
    # a course noun or code close after it
    seen, prev = 0, ""
    for i, w in enumerate(post):
        if _CODE.fullmatch(w) or (w not in _SKIP and re.fullmatch(r"[a-z]{2,4}", w) and i + 1 < len(post)
                                  and re.fullmatch(r"\d{3}", post[i + 1])):
            return True
        if _STOP_AT.fullmatch(w) and w not in _NOUN_IM:   # (a verb first: "veriyorum" is not "veri")
            break
        if prev in _WHERE and _DISCIPLINE.fullmatch(w) and not tied and _STUDY_VERB.search(clause):
            return seen < 5                               # ("... to HIV in immunology")
        if _COURSE_NOUN.fullmatch(w) and prev not in _WHERE:
            return seen < 5
        if w not in _SKIP:
            seen += 1
        if seen > 8:
            break
        prev = w
    # or joined by "and" to one ("arrest warrants and probation")
    if pre and pre[-1] in ("and", "or", "ve", "veya", "ile", "vs"):
        return any(_COURSE_NOUN.fullmatch(w) for w in pre[-4:-1])
    return False


def _kurd_verb(raw: str, s: str, m: re.Match[str]) -> bool:
    """A folded "kurdum"/"kurduz" that is "I/we set up" (kurmak: "alarmı kurdum", "devre kurduk"), not "I'm Kurdish":
    written without "ü" and after a word that ends in a vowel, its object (the third review of 21 Dec 2026)."""
    if re.search(r"\bkürd(?:üm|üz)\b", raw):
        return False
    prev = _TOKEN.findall(_clause(s, m.start(), m.end())[0])
    return bool(prev) and prev[-1][-1] in "aeiou" and prev[-1] not in ("de", "da", "ki")


def _wolf(raw: str) -> bool:
    """A bare folded "kurt" that is the wolf ("Kurt, keçi ve lahana") or Kurt Gödel, not "Kürt": written without "ü"
    in a note that has other Turkish letters (a note without any may be "Kürt" typed without them: refused)."""
    return not re.search(r"\bkürt", raw) and bool(re.search(r"[çğıöşü]", raw))

# The reason Settings → Chat memory gives for a kept note it doesn't send (memory.state); i18n gives the Turkish
LABELS = {
    "race": N_("race"), "ethnic_origin": N_("ethnic origin"), "political_opinion": N_("political opinion"),
    "philosophical_belief": N_("philosophical belief"), "religion": N_("religion or belief"), "dress": N_("dress"),
    "membership": N_("membership of an association, foundation or union"), "health": N_("health"),
    "sex_life": N_("sex life"), "criminal": N_("criminal record or security measures"), "biometric": N_("biometric data"),
    "genetic": N_("genetic data"),
}


def category(text: str) -> Optional[str]:
    """The first special category ``text`` seems to speak of (a CATEGORIES key), or None."""
    s = fold(text)
    if not s:
        return None
    raw = " ".join(unicodedata.normalize("NFKC", str(text or "")).lower().split())
    for key, rx in _COMPILED.items():
        for m in rx.finditer(s):
            g = m.group(0)
            if (g in ("kurdum", "kurduz") and _kurd_verb(raw, s, m)) or (g == "kurt" and _wolf(raw)):
                continue
            if not _studied(s, m):
                return key
    return None
