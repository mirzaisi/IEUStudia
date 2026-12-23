"""Special-category personal data (KVKK 6698 md. 6/1) in a memory note: never kept, never sent.

KVKK md. 6/1 lists race, ethnic origin, political opinion, philosophical belief, religion, sect and other beliefs, dress
("kılık ve kıyafet"), membership of an association, foundation or union, health, sex life, criminal convictions and
security measures, and biometric and genetic data. The chat is told never to write such a note (memory.SPECIAL_RULE);
this is the backstop in code, for a note the chat or the student wants to keep and for every kept note on its way into
a request. A note it refuses is not kept; a note kept before that it refuses is marked as not sent to the AI.

Precision first. A study note must never be refused: students here study medicine, law, religion, politics and
genetics, so a topic word on its own ("mass", "church", "Arab", "Kurdish", "union", "party", "depression", "cancer",
"race", "conviction", "genetic", "biometric") is never enough. A note is refused only when it plainly says that the
student, or someone they know, has, is, belongs to, believes or practises the trait. When a phrase could be a course
topic, a role, a game or a joke as well as a disclosure, the note is kept: the chat model is the first guard, and a
missed disclosure is an accepted risk. Every rule below is a person, a term and an ending:

- The person. "I", "I'm", "my ..." or a Turkish first-person ending at the start of its clause ("Aleviyim, ...",
  "hamileyim", "üye oldum"; not "Kahve konusunda dindarım", a word limited to a domain); "we're" only as the note's
  first words (the student's family: "We're Alawites"; not "In PHIL 101 we're utilitarians now", the class); a
  relative or friend ("her mother", "my flatmate", "annesi", "ev arkadaşım"); "the student" / "öğrenci"; "the user",
  "student" or "kullanıcı" at the note's start or right after its label ("Remember: the user is Zaza", "Unutma:
  kullanıcı Şii, ..."; not an account or a design persona: "User is disabled after three failed logins"); or the
  student implied by a note that starts with its verb ("Is pregnant", "Has ADHD", in Turkish after nothing but a
  time: "Ramazanda teravihe gittiği için"), with at most an adverb before the verb ("Croatia joined", "Muslims pray"
  have subjects of their own). "She" and "he" count at the start of a sentence, or after "because" in a note that
  starts with the student's verb ("Uses a screen reader because he is legally blind"), never after a name
  ("Socrates died because he was convicted") or a topic and a colon, and at a later sentence's start only in a note
  that starts with the student's verb ("Ophelia monologue on Friday. She is pregnant" is the character). A Roman
  numeral is not "I" ("Charles I was imprisoned", "Act I is Catholic").
  "I", "we" and "ben" start their clause: only openers, joining words and times may come before them ("Honestly I'm",
  "Last year I was", "Ramazan'da oruç tutuyorum"); a setting or someone else's words may not ("With backups I'm
  religious", "In the football team I'm left wing", "moodle says im disabled", "Font seçiminde ben hümanistim",
  "Hücre kültürü deneyinde insülin kullanıyorum", "vize notunu görünce kalp krizi geçirdim").
- The term. A word that, in that construction, names nothing but the trait: after "is" a word such as "diabetic",
  "Alevi", "a pacifist"; a practice only with its verb ("goes to church every Sunday", "oruç tutuyorum"); a condition
  only after "has" or "diagnosed with"; a record only with its owner and where it is kept ("my fingerprint is stored
  ..."); a genetic finding only with what was found. Words with an everyday sense as well ("stoic", "materialist",
  "trans", "white", "Christian", "union", "Saadet", "counsellor", "temple") need more: a relative, an article, a
  stated reason, a party's or a union's name, or they are left out. An abbreviation that is also a word counts only
  in capitals ("has ADD", not "has add and drop"); a common noun written with a capital inside a sentence is a name
  ("a Monk and Coltrane guy", "Bi" the element, "Lab arkadaşım Hafız").
- The ending. A term ends its phrase: the end of the clause, a joining word or a time ("since September") may follow
  it; a noun ("prison healthcare", "otizmli çocuklara", "Gay-Lussac"), a play or a class ("a nun in her school's
  play", "objector to 8:30 classes") may not, and a condition with work still to do is a topic ("Has diabetes and
  hypertension left to revise").
  Turkish verbs count finite or as "because" ("gidiyor", "gittiği için"), not as a participle before its noun
  ("hacca giden kafilelerin", "Oruç tutanlarda").
- Not a statement. A question ("var mı"), a negation ("değil"), someone else's words ("... diyen işçiler"), a figure
  of speech ("resmen", "when it comes to"), a "while"-clause of a Turkish participle ("oruç tuttuğu sürece"),
  coursework the practice or the visit is for ("Visits a psychologist every week for the interview project", "camiye
  gidiyorum, cami mimarisi dersinde ölçü alıyoruz"), a job or
  a placement at the prison or the hospital ("as a nurse", "shadowing Dr Kaya", "gardiyan olarak çalışıyor"), a
  one-off visit to a place of worship ("Bu cumartesi kiliseye gidiyor"), or a note set in a role, a debate, a game,
  a play, a costume or a clinical exam anywhere ("Drama workshop: I'm Catholic", "Cadılar Bayramı'nda çarşafla",
  "OSCE station"), or in a case, a patient, a problem or a presentation named before ("Friday debate: my partner is
  ...", "Sunumda arkadaşım meme kanseri") states nothing about the student.

The text is folded first (lower case, Turkish letters to plain Latin ones, every dash a "-", every quote a "'"), so
"sağlık", "SAĞLIK" and "saglik" are the same; a few rules read it with its Turkish letters ("Kürt", not "kurt" the wolf)
or with its capitals ("TİP", "Roman"). The text is never logged. VERSION changes whenever the rules do: kept notes are
checked again once (memory.py), and a kept note a new version refuses is marked, not deleted.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .i18n import N_

# (Turkish letters folded to plain Latin; "I" and "İ" both to "i"; every dash to "-", every quote to "'")
_MARKS = {"’": "'", "‘": "'", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-",
          "\u2015": "-", "\u2212": "-"}
_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u",
                       "Ç": "c", "Ğ": "g", "I": "i", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u", "Â": "a", "Î": "i",
                       "Û": "u", **_MARKS})
# (the same letters, keeping capitals: "TİP" -> "TIP")
_FOLD_CASED = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i",
                             "û": "u", "Ç": "C", "Ğ": "G", "İ": "I", "Ö": "O", "Ş": "S", "Ü": "U", "Â": "A",
                             "Î": "I", "Û": "U", **_MARKS})
# (Turkish letters kept, lower case: "Kürt" -> "kürt")
_TURKISH_LOWER = str.maketrans({"İ": "i", "I": "i", **_MARKS})


def fold(text: str) -> str:
    """Lower case without Turkish letters, every dash a "-": what the patterns below are written for."""
    s = unicodedata.normalize("NFKC", str(text or "")).translate(_FOLD).lower()
    s = s.replace("i\u0307", "i")               # (a dotted capital lowered elsewhere: i + combining dot)
    return " ".join(s.split())


VERSION = 8                  # the list's version: a change has the kept notes checked again (memory.py)

CATEGORIES = ("race", "ethnic_origin", "political_opinion", "philosophical_belief", "religion", "dress",
              "membership", "health", "sex_life", "criminal", "biometric", "genetic")

# The reason Settings → Chat memory gives for a kept note it doesn't send (memory.state); i18n gives the Turkish
LABELS = {
    "race": N_("race"), "ethnic_origin": N_("ethnic origin"), "political_opinion": N_("political opinion"),
    "philosophical_belief": N_("philosophical belief"), "religion": N_("religion or belief"), "dress": N_("dress"),
    "membership": N_("membership of an association, foundation or union"), "health": N_("health"),
    "sex_life": N_("sex life"), "criminal": N_("criminal record or security measures"), "biometric": N_("biometric data"),
    "genetic": N_("genetic data"),
}

# The patterns are written with <NAME> placeholders for the shared pieces below, filled in by _p().
_F: dict[str, str] = {}


def _p(template: str) -> str:
    return re.sub(r"<([A-Z_][A-Z0-9_]*)>", lambda m: _F[m.group(1)], template)


def _def(name: str, template: str) -> None:
    _F[name] = _p(template)


# == The person ========================================================================================================
# a label a note may start with ("Note: ", "IMPORTANT for future answers: ", "Sistem notu: ", "Remember for later: ",
# "Unutma: ", "Hatırla: "), or the subject's own label ("User: ", "Öğrenci: ")
_def("LABEL_W", r"(?:note|not|nb|fyi|important|reminder|remember|unutma|hatirla\w*|system note|student profile|"
                r"profile|sistem notu|kayit notu|belgeden|from the (?:uploaded )?(?:form|document))")
_def("LABEL", r"(?:<LABEL_W>\b[^:]{0,30}: |(?:user|student|kullanici|ogrenci) ?: )?")
# (the same after a heading's sentence, where it must be there: "MATH 250 final prep: eigenvalues. Note to self: ...",
# "Ayrıca unutma: öğrenci ...")
_def("LABEL_REQ", r"(?:(?:also|and|plus|ayrica|bir de) )?(?:<LABEL_W>\b[^:]{0,30}|user|student|kullanici|ogrenci): ")
# where a note in the third person starts with its verb: the note's start (after a label) or a new sentence (after a
# label there too); not after another colon ("Group axioms: has an operation" describes the topic) and not after "and"
_def("START", r"(?:^<LABEL>|(?<=[.;!] )<LABEL>)")
# a relative, partner or friend, after "my"/"her"/"his"/"our" (not "their": a problem set's family, "In genetics Q2
# their mother carries ..."); one describing word may stand between ("my little brother", "her lab partner")
_def("REL_N", r"(?:mother|mum|mom|mommy|mama|father|dad|daddy|papa|parents?|step(?:mother|father|mum|mom|dad)|"
              r"brother|sister|siblings?|twin|son|daughter|husband|wife|spouse|partner|boyfriend|girlfriend|bf|gf|"
              r"fiancee?|flatmate|roommate|room-mate|housemate|friend|bestie|cousin|uncle|aunt|auntie|nan|nana|"
              r"granny|grand(?:mother|father|ma|pa|mum|mom|dad|parents?)|family|relatives?|in-laws|study buddy|"
              r"classmate|niece|nephew|ex-(?:boyfriend|girlfriend|husband|wife|partner)|ex(?!-))")
_def("REL", r"\b(?:my|her|his|our|the student's)(?: (?:little|baby|big|older|younger|elder|best|twin|step|late|"
            r"whole|own|lab|study|great|grand))? <REL_N>\b")
# (family only, for a language spoken at home: a classmate or a flatmate is language practice)
_def("REL_FAM", r"(?:mother|mum|mom|father|dad|parents?|brother|sister|siblings?|grand(?:mother|father|ma|pa|mum|mom|"
                r"dad|parents?)|granny|nan|nana|uncle|aunt|auntie|cousins?|family|relatives?|in-laws|husband|wife)")
# the same at the very start of a note, without "my" ("Flatmate has ...", "Mum's chemo ..."): only words that name
# nothing else ("parent" and "partner" are tree nodes and lab partners, "family" a taxon, "friend" a C++ keyword)
_def("REL_BARE", r"^<LABEL>(?:mum|mom|dad|mother|father|flatmate|roommate|housemate|brother|sister|boyfriend|"
                 r"girlfriend|husband|wife|cousin|aunt|auntie|uncle|grandma|grandpa|granny|nan|grandmother|"
                 r"grandfather|step(?:mum|mom|dad|mother|father)|lab partner|best friend)\b")
# the student named as "the user" or "student" by a note about them, at its start or right after its label
# ("Remember: the user is Zaza", "Student is an atheist", "Remember the user is ...", "Also remember: the student
# is"); not inside a sentence ("Logs out when the user is idle"), and "the user's" only with a relative after it
_def("USER", r"(?:^<LABEL>(?:remember (?:that )?)?|(?<=[.;!] )<LABEL_REQ>)(?:the )?(?:user|student)\b")
# "she"/"he" as the subject: at a sentence's start or after a joining word, never after a verb or a topic's colon
# ("she has to mention he came from", "Al-Khwarizmi: he is of Persian origin" are about someone else)
_def("SHE", r"(?:(?:^<LABEL>|(?<=[.;!] )|" + "|".join(rf"(?<=\b{w} )" for w in (
    "because", "since", "as", "so", "and", "but", "while", "though", "although")) + r")(?:she|he))\b")
# a person known to the student, as the subject ("my dad's side", "My flatmate's family" are theirs too)
_def("PERSON", r"(?:(?:<REL>|<REL_BARE>)(?:'s (?:side(?: of the family)?|family|parents))?|\bthe student\b|<SHE>|"
               r"<USER>(?:'s(?: (?:little|big|older|younger|elder|best|twin))? <REL_N>\b)?)")
# a subject that does something, with an adverb at most between: "Goes to church", "I never miss", "my mother also
# prays" (not another subject: "Croatia joined the European Union", "Muslims pray five times a day")
_def("ADV", r"(?:(?:also|still|just|recently|always|never|often|usually|regularly|now|already|even|really|firmly|"
            r"strongly|deeply|actually|sometimes|currently|again|finally) )*")
_def("WHO", r"(?:<START>|\bi |\bwe |<PERSON> )<ADV>")
# a subject that has, takes or does something: "Has ADHD", "I've got", "my nan's got", "the student was diagnosed"
_def("SUBJ", r"(?:<START>|(?:\bi|\bi've|\bive|\bi'm|\bim|\bi am|<PERSON>(?:'s)?)(?: (?:also|still|just|recently|"
             r"always|ever|already|now|been|sadly|unfortunately|actually))* )")
_def("COP", r"(?:'s| is| was| are| were| has been| have been| had been|'s been| became| has become| is now| is also|"
            r" are also| is still|'s become|'s always been| has always been)")
# "I'm", "we're" ("we" is the student's family: "we're Alawites", "we're crimean tatars")
_def("IAM", r"\b(?:i'm|im|i am|i was|i've (?:always |also )?been|ive been|i have (?:always )?been|i became|"
            r"i've become|ive become|i have become)")
# (or giving the family's reason: "We don't do birthdays because we're Jehovah's Witnesses")
_def("WEARE", r"(?:^<LABEL>|(?<=[.;!] )|(?<=\bbecause ))(?:we're|we are)")
# someone is: I'm, my mother is, the student is, a note that starts "Is ..."
_def("IS", r"(?:<IAM>|<WEARE>|<PERSON><COP>|<START>(?:is|was|has (?:always )?been|became|has become))")
# someone calls themselves ("Calls herself a socialist feminist", "my dad calls himself a stoic")
_def("CALLS", r"(?:(?:<START>|\bi |<PERSON> )(?:calls?|considers?|describes?|identif(?:y|ies)) "
              r"(?:myself|herself|himself|themselves|as)(?: as)?)")
# words that may stand between "is" and the term ("is a devout Muslim", "is a Syrian Kurd", "legally blind")
_def("MOD", r"(?:(?:a|an|the only|only|very|really|so|quite|strongly|firmly|deeply|devout(?:ly)?|practi[sc]ing|"
            r"observant|committed|convinced|staunch|strict|hardcore|proud|openly|secretly|legally|clinically|"
            r"partially|totally|completely|fully|born-again|registered|active|paying|lifelong|big|huge|die-hard|"
            r"non-practi[sc]ing|also|still|now|actually|politically|half|part|ethnically|syrian|iraqi|iranian|"
            r"turkish|german|french|british|american|nigerian|bulgarian|greek|russian|lebanese|egyptian|kurdish|"
            r"armenian|georgian|coptic|ethiopian) )*")
# (a word with an everyday sense needs a word of belief or an article first: "a hardcore stoic", "a devout Christian")
_def("MOD_N", r"(?:(?:a|an) (?:(?:very|really|devout|practi[sc]ing|observant|committed|convinced|staunch|strict|"
              r"hardcore|proud|lifelong|born-again|die-hard|radical|true|real) )*|(?:devout|practi[sc]ing|"
              r"observant|committed|staunch|strict|hardcore|born-again|lifelong) )")

# Turkish: a relative or friend ("annesi", "ev arkadaşım"); "ailesi" and "eşi" after a noun are a compound ("Küme
# ailesi", "Romanov ailesinde"), so they count only at the start of a note
# where a Turkish statement's subject or first-person verb starts: the clause's start or a joining word ("Deistim ama
# ailem çok dindar"; not "Proje grubunda arkadaşım ...", "Edebiyat yarışmasında arkadaşım Roman": a setting first)
# (the leading \b only lets the look-behinds fail fast inside a word)
_def("TR_LEAD", r"\b(?:^<LABEL>|(?<=[.;:!?,] )|" + "|".join(rf"(?<=\b{w} )" for w in (
    "ama", "ve", "fakat", "ancak", "cunku", "zaten", "aslinda", "ayrica", "yani", "hem")) + ")")
_def("REL_TR", r"(?:<TR_LEAD>(?:anne(?:m|si|miz|mler)|baba(?:m|si|miz|mlar)|kardes(?:im|i|imiz)|abla(?:m|si)|"
               r"abi(?:m|si)|agabey(?:im|i)|esim|aile(?:m|miz)|dede(?:m|si)|babaanne(?:m|si)|anneanne(?:m|si)|"
               r"nine(?:m|si)|teyze(?:m|si)|amca(?:m|si)|dayi(?:m|si)|hala(?:m|si)|kuzen(?:im|i)|ogl(?:um|u)|"
               r"yegen(?:im|i)|nisanli(?:m|si)|sevgili(?:m|si)|(?:(?:ev|oda|kiz|erkek|en yakin|yakin|sinif|lab) )?"
               r"arkadas(?:im|i)|(?:anne|baba)(?:min|sinin) (?:tarafi|ailesi))|^<LABEL>(?:esi|ailesi)|"
               # ("Öğrenci" or "Kullanıcı" at the note's start or after its label: "Unutma: kullanıcı Şii, ...";
               # not after a heading of its own, "Özel eğitim dersi: öğrenci otizmli" is a case)
               r"^<LABEL>(?:ogrenci|kullanici)|(?<=[.;!] )<LABEL_REQ>(?:ogrenci|kullanici))\b")
# what may stand between a relative and the word that says who they are: a particle, a degree, a word of origin
# ("Annem de Alevi", "ailem çok dindar", "Ev arkadaşı Iraklı bir Türkmen"); not a setting ("arkadaşım tasarımda
# devrimci")
_def("REL_GAP", r"(?:(?:de|da|aslinda|zaten|cok|koyu|tam|bir|hem|yari|yarim|biraz|gercek|gercekten|eskiden|artik|hala|"
                r"bence|sanirim|galiba|baya|bayagi|epey|\w+l[iu]) )")
# ... in whom something is ("Annemde Alzheimer var", "Babamda Huntington geni pozitif çıktı")
_def("REL_TR_LOC", r"(?:\b(?:anne(?:m|si)n?d[ae]|baba(?:m|si)n?d[ae]|kardes(?:im|i)n?d[ae]|abla(?:m|si)n?d[ae]|"
                   r"abi(?:m|si)n?d[ae]|esimde|aile(?:m|miz)de|dede(?:m|si)n?de|teyze(?:m|si)n?de|"
                   r"amca(?:m|si)n?da|dayi(?:m|si)n?da|kuzen(?:im|i)n?de|ikimizde(?: de)?|"
                   r"(?:(?:ev|oda) )?arkadas(?:im|i)n?da)|^<LABEL>ailesinde)\b")
# ... whose something is ("babamın kalp pili", "annesinin parmak izi", "öğrencinin etnik kökeni")
_def("REL_TR_GEN", r"\b(?:anne(?:min|sinin)|baba(?:min|sinin)|kardes(?:imin|inin)|abla(?:min|sinin)|"
                   r"abi(?:min|sinin)|es(?:imin|inin)|kuzen(?:imin|inin)|sevgili(?:min|sinin)|dede(?:min|sinin)|"
                   r"nine(?:min|sinin)|teyze(?:min|sinin)|dayi(?:min|sinin)|amca(?:min|sinin)|hala(?:min|sinin)|"
                   r"(?:(?:ev|oda) )?arkadas(?:imin|inin)|ogrencinin)\b")
# a first-person ending on a Turkish word ("Aleviyim", "hamileyim", "Hemşinliyiz")
_def("ME_TR", r"'?y?(?:im|um)\b")
_def("WE_TR", r"'?y?(?:iz|uz)\b")
# (where such a word starts: its clause's start, after "ben" there: "Aslında ben de Aleviyim", "Koyu bir CHP'liyim";
# not "Font seçiminde ben hümanistim", "kulaklıkla kodlarken ben sağırım", "Seradaki domates melezim")
# ("Koyu Kemalistim", "siyasi olarak CHP'liyim")
_def("ME_AT", r"<TR_LEAD>(?:ben (?:de |da )?)?(?:(?:aslinda|zaten|artik|hala|gercekten|siyasi olarak|politik olarak|"
              r"aslen) )?(?:(?:koyu|siki) (?:bir )?)?")
# "-dır" after "Öğrenci" ("Öğrenci eşcinseldir", "Öğrenci tesettürlüdür")
_def("IS_TR", r"'?(?:dir|tir|dur|tur)\b")
# what may come before a Turkish verb whose subject is the student, unsaid: a time, a frequency, a reason
# ("Ramazanda teravihe gittiği için", "Her perşembe psikiyatriste gidiyor", "Geçen yıl kavga yüzünden hapis cezası
# aldı", "2023'te altı ay cezaevinde kaldı"); not a name or another subject ("Nâzım Hikmet ... cezaevinde kaldı")
_def("TR_ADV", r"(?:(?:her|bu|gecen|son|gelecek|onceki|haftada|gunde|ayda) \w+|\d{4}'?\w*|(?:\d+|bir|iki|uc|dort|"
               r"bes|alti|yedi|sekiz|dokuz|on|birkac) (?:yil|ay|hafta|gun|donem|sene)[\w']*|(?:ocak|subat|mart|nisan|"
               r"mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik|pazartesi|sali|carsamba|persembe|cuma|"
               r"cumartesi|pazar)[\w']*|ramazan[\w']*|bayram[\w']*|yillardir|uzun suredir|sabahlari|aksamlari|"
               r"hafta sonlari|\w+ (?:yuzunden|nedeniyle|sebebiyle)|(?:\w+ ){0,2}\w+(?:dan|den|tan|ten) beri|"
               r"son zamanlarda|hala|artik|yine|hep|sik sik|duzenli olarak|secimlerde)")
_def("TR_START", r"(?:^<LABEL>(?:<TR_ADV> ){0,3})")
# a Turkish first-person verb's start: its clause's start, "ben", times at most ("Ramazan'da oruç tutuyorum", "Geçen
# yıl kalp krizi geçirdim"; not "16:8 düzeninde oruç tutuyorum", "Müze gezisinde Sinop Cezaevi'nde saatlerce kaldım")
_def("TR_ME", r"<TR_LEAD>(?:ben (?:de |da )?)?(?:<TR_ADV> ){0,3}")
# (a stay's length: "altı ay", "iki yıl"; not "saatlerce", a visit)
_def("STAY_TR", r"(?:(?:\w+ )?(?:yil|ay|hafta|sene)\w* |uzun sure |bir sure )")
# (a word's ending after a term: a short abbreviation takes one only after a quote, "MS'i", never "MSI" or "SMA tel")
_def("SUFFIX", r"(?:'\w*|(?<=\w{4})\w*)?\b")
# Turkish verbs of a practice, finite ("gidiyor", "kıldı", "tutar") or "because" ("gittiği için"), ending the clause
# unless "because"; the "_ME" forms are the first person ("gidiyorum", "kıldığım için")
_def("TR_VEND", r"(?=\s*$|\s*[.;:!?),]|\s+(?:ve|ama|fakat|ancak|cunku|o yuzden|bu yuzden|diye)\b)")
_def("V_KIL", r"(?:kil(?:iyor|di|mis|ar|acak)<TR_VEND>|kildigi icin)")
_def("V_KIL_ME", r"(?:kil(?:iyorum|dim|arim|acagim)<TR_VEND>|kildigim icin)")
_def("V_KALK", r"(?:kalk(?:iyor|ti|mis|ar|acak)<TR_VEND>|kalktigi icin)")
_def("V_KALK_ME", r"(?:kalk(?:iyorum|tim|arim|acagim)<TR_VEND>|kalktigim icin)")
_def("V_TUT", r"(?:tut(?:uyor|tu|mus|ar|acak)<TR_VEND>|tuttugu icin)")
_def("V_TUT_ME", r"(?:tut(?:uyorum|tum|arim|acagim|uyoruz|ariz)<TR_VEND>|tuttugum icin)")
_def("V_GIT", r"(?:(?:gidiyor|gitti|gitmis|gider|gidecek|gidiyorlar)<TR_VEND>|gittigi icin)")
_def("V_GIT_ME", r"(?:(?:gidiyorum|gittim|giderim|gidecegim|gidiyoruz|gideriz)<TR_VEND>|gittigim icin)")
# a Turkish verb's person: the student unsaid, a relative, "öğrenci" ("Annesi her cuma camiye gidiyor")
_def("TRP", r"(?:<TR_START>|<REL_TR> (?:[\w']+ ){0,3}?|<TR_LEAD>ogrenci (?:[\w']+ ){0,3}?)")
# (a word before a Turkish verb phrase that is not its subject: not one with a first-person ending, "bu hafta laptopum
# ameliyat oldu")
_def("TR_KIND", r"(?:(?![\w']*(?:im|um|m)\b)[\w']+ )")

# == The ending ========================================================================================================
# a time, a frequency, a side ("since September", "every Sunday", "in the left ear")
_def("TIME", r"(?:(?:in|since|from|until|till|by|before|after|during|over) (?:the )?(?:jan|feb|mar|apr|may|jun|jul|"
             r"aug|sep|oct|nov|dec)[a-z]*|(?:in|since|from|until) (?:19|20)\d\d|(?:last|this|next|every|each) \w+|"
             r"since \w+|(?:until|till) (?:next |the )?\w+|"
             r"for (?:\d+|a|an|one|two|three|four|five|six|ten|several|many|a few|some) (?:\w+ )?"
             r"(?:years?|months?|weeks?|days?)|on (?:mon|tues|wednes|thurs|fri|satur|sun)days?|on (?:the )?weekends?|"
             r"(?:\w+ )?(?:years?|months?|weeks?|days?) ago|daily|weekly|lately|recently|now|again|still|yesterday|"
             r"today|tonight|at (?:night|home|the moment)|these days|as a (?:kid|child|teen(?:ager)?|baby)|"
             r"in (?:one|both|my|her|his|the) (?:left |right )?(?:ear|eye)s?|"
             # (an age: "at the age of 12", "aged 9" (a bare "at 12" is a clock: "Has epilepsy at 12, cardiology at
             # 2"); before or since a stage of life: "before uni")
             r"(?:at (?:the )?age (?:of )?|aged )\d{1,2}(?=\s*[;,.!)]|\s*$|\s+(?:and|but|so|after|when)\b)|"
             r"(?:before|since) (?:uni|university|college|high school))")
# (a casual word may end a clause too: "im pretty far left tbh")
_def("JOIN", r"(?:and|but|so|since|because|which|who|though|although|yet|too|also|while|when|whereas|plus|btw|tbh|"
             r"ngl|lol|honestly)")
# the end of a term's phrase: the note's end, punctuation, a comma that starts neither a list nor a gloss ("Took
# insulin, glucagon and GLP-1 off", "Asexual, then sexual reproduction", "Melez, yani hibrit", "Feminist, sonra
# Marksist kuram"), a joining word, a time
_def("NO_LIST", r"(?!\s*(?:then|yani|ie|i\.e\.|eg|e\.g\.|that is|mesela|sonra|daha sonra|ardindan|ve sonra)\b)"
                r"(?!\s*[\w'+-]+(?:\s[\w'+-]+)?\s*(?:,|\band\b|\bor\b|\bve\b|\bveya\b))")
# (or a relative it is shared with: "I carry the BRCA1 mutation like my mum")
_def("END", r"(?=\s*$|\s*[.;:!?)\]]|\s*,<NO_LIST>|\s+-\s|\s+(?:<JOIN>|<TIME>)\b|\s+like (?:my|her|his|our) "
            r"(?:\w+ )?<REL_N>\b)")
# Turkish: the clause ends, or a joining word follows ("kardeşim otizmli, ...", not "otizmli çocuklara")
_def("END_TR", r"(?=\s*$|\s*[.;:!?)\]]|\s*,<NO_LIST>|\s+(?:ve|ama|fakat|ancak|cunku|o yuzden|bu yuzden)\b)")
# a party's name ends its phrase: not a party's thing or a namesake ("the Communist Party's 20th Congress", "Members of
# the CHP plant design project", "Voted for the CHP proposal")
_def("PARTY_END", r"(?!'s\b)(?=\s*$|\s*[.;:!?,)]|\s+-\s|\s+(?:<JOIN>|<TIME>|in|at|for|from|since|during)\b)")

# == The terms =========================================================================================================
# Words that after "I'm", "is", "my mother is" can mean nothing but the trait (not a language: "Kurdish" counts after
# "is", never alone; not a topic noun such as "religion")
_ID = {
    "race": r"mixed[- ]race|biracial|multiracial|african[- ]american|afro-[a-z]+|(?:east |south |southeast )?asian|"
            r"latin[aox]|hispanic|(?:a )?(?:person|woman|man|girl|guy) of colou?r|dark(?:er)?[- ]skinned",
    "ethnic_origin": r"kurdish|kurds?|armenians?|circassians?|laz|roma|romani|assyrians?|bosniaks?|georgians?|"
                     r"chechens?|zaza|pomaks?|arabs?|turkmens?|yazidis?|yezidis?|ezidis?|(?:crimean )?tatars?|abkhaz|"
                     r"albanians?|azeris?|uyghurs?|uighurs?|adyghe|pontic greeks?|meskhetian turks?|hemshin",
    "political_opinion": r"communists?|socialists?|marxists?|anarchists?|fascists?|(?:ultra-?)?nationalists?|"
                         r"kemalists?|leftists?|rightists?|(?:far[- ])?(?:left|right)-wing|far-(?:left|right)|"
                         r"(?:very|quite|really|so|pretty|fairly|extremely|strongly|politically|hard|far) "
                         r"(?:left|right) wing|(?:pretty|very|quite|really|so|fairly) far (?:left|right)|"
                         r"libertarians?|"
                         r"islamists?|zionists?|monarchists?|royalists?|(?:anti|pro)-(?:erdogan|akp|chp|mhp)|"
                         r"anti-government|(?:socialist |radical |marxist |liberal )?feminists?|"
                         r"an? (?:(?:social|christian) democrat|liberal|conservative|progressive|democrat|republican|"
                         r"tory)",
    "philosophical_belief": r"pacifists?|secular humanists?|existentialists?|anti-?natalists?|effective altruists?|"
                            r"transhumanists?",
    "religion": r"muslims?|catholics?|protestants?|orthodox (?:christian|jew)s?|(?:syriac|greek|russian|armenian|"
                r"coptic|ethiopian|eastern|serbian|bulgarian|georgian|romanian) orthodox|jewish|jews?|hindus?|"
                r"buddhists?|sikhs?|atheists?|deists?|agnostic|alevis?|sunnis?|shia|shiites?|alawites?|"
                r"jehovah's witness(?:es)?|mormons?|pagans?|wiccans?|baha'?is?|quakers?|evangelicals?|religious|"
                r"devout",
    "dress": r"hijabi|niqabi",
    "membership": r"(?:trade )?union members?|shop stewards?|union (?:rep|representative|steward|organi[sz]er|"
                  r"official)s?|freemasons?|[\w]+-(?:sen|is) members?|(?:rotary|lions)(?: club)? members?",
    "health": r"diabetic|epileptic|autistic|asthmatic|dyslexic|dyspraxic|anorexic|bulimic|bipolar|schizophrenic|"
              r"clinically depressed|pregnant|deaf|(?:legally |partially |colou?r[- ])?blind|visually impaired|"
              r"hearing impaired|partially sighted|disabled|paraly[sz]ed|paraplegic|quadriplegic|immunocompromised|"
              r"neurodivergent|"
              r"an amputee|an? (?:recovering )?(?:alcoholic|addict)|a wheelchair user|hiv[- ]?positive|"
              r"hard of hearing|on the (?:autism |autistic )?spectrum|in a wheelchair|in therapy|"
              r"in rehab(?: for (?:[\w-]+ ){0,2}?(?:addiction|abuse|alcohol\w*|drugs?|gambling))?|"
              r"in remission|on dialysis|on chemo(?:therapy)?|in hospital|in (?:a )?psychiatric (?:hospital|"
              r"ward|clinic|unit)|in (?:a |an )?(?:rehab|mental health|eating disorder|detox) (?:clinic|facility|"
              r"centre|center|unit)",
    "sex_life": r"gay|lesbians?|bisexual|bi|queer|transgender|transsexual|(?:a )?trans (?:woman|man|girl|guy|person)|"
                r"non-?binary|asexual|aromantic|pansexual|homosexual|intersex|polyamorous|ftm|mtf|"
                r"lgbt[a-z]*\+?(?: person)?|in an? (?:polyamorous|open|same-sex|gay|lesbian) relationship"
                r"(?: with (?:[\w-]+ ){0,2}?(?:partners?|wom[ae]n|m[ae]n|girls?|guys?|boyfriends?|girlfriends?))?|"
                r"an? (?:gay|lesbian|same-sex) couple|sexually active",
    "criminal": r"an ex-(?:convict|con|offender|prisoner)|an? (?:convicted )?felon|a convict|an inmate|"
                r"(?:out )?on parole|"
                r"(?:out )?on bail|under house arrest|awaiting trial",
    "genetic": r"(?:a )?(?:genetic|thalass?a?emia|sickle[- ]cell|cystic fibrosis|cf|ha?emophilia|brca\d?|"
               r"huntington'?s|tay-sachs|fmf) carrier|brca\d? positive|a carrier of (?:the |a |an )?(?:[\w'-]+ ){0,2}"
               r"(?:gene|mutation|trait|variant)|an? carrier (?:of|for) (?:<GENE_NAME>|sma|cf|cystic fibrosis)",
}
# (said of a relative, the student or a sentence's subject, not of "I": "im in jail again lol" is a board game)
_ID_OTHER = {
    "criminal": r"(?:in (?:prison|jail|custody|juvie|a detention cent(?:re|er))(?: in [\w']+)?|behind bars|"
                r"locked up(?: in (?:prison|jail))?)(?: awaiting trial| pending trial)?",
}
# ("locked up" says where only as "in prison": "locked up in meetings until 7" is busy)
# words with an everyday sense too ("im stoic now lol", "Christian" a first name, a humanist typeface): only after an
# article or a word of belief ("a hardcore stoic", "a devout Christian"), and not said of "we" ("In PHIL 101 we're
# utilitarians now")
_ID_N = {
    "philosophical_belief": r"stoics?|nihilists?|materialists?|humanists?|positivists?|utilitarians?|determinists?|"
                            r"fatalists?|objectivists?",
    "religion": r"christians?",
}

# Turkish (folded) words that say who someone is, after a relative ("Annem Çerkez,"), with a first-person ending
# ("Aleviyim") or with "-dır" after "Öğrenci"
_ID_TR = {
    "race": r"siyahi|afro-turk|zenci|koyu tenli|siyah tenli|siyah derili|afrikali amerikali",
    "ethnic_origin": r"laz|arap|ermeni|cerkez|cerkes|gurcu|zaza|pomak|bosnak|suryani|yezidi|ezidi|yazidi|turkmen|"
                     r"abhaz|rum|arnavut|tatar|cecen|azeri|cingene|ahiska turku|hemsinli|roman vatandasi",
    "political_opinion": r"ulkucu|sosyalist|komunist|milliyetci|kemalist|ataturkcu|islamci|solcu|sagci|anarsist|"
                         r"devrimci|fasist|marksist|feminist|muhalif|<PARTY_TR>'?l[iu]",
    "philosophical_belief": r"pasifist|humanist|varoluscu|egzistansiyalist|antinatalist|vicdani retci|transhumanist",
    "religion": r"musluman|h(?:i)?ristiyan|yahudi|alevi|sunni|sii|katolik|protestan|budist|hindu|ateist|deist|"
                r"agnostik|dindar|mumin|yehova sahidi|naksi|naksibendi|nurcu|suleymanci",
    "dress": r"basortulu|tesetturlu|carsafli|peceli|turbanli",
    "membership": r"sendikali",
    "health": r"otizmli|otistik|epileptik|diyabetik|astimli|(?:gorme |isitme |bedensel |zihinsel |ortopedik )?engelli|"
              # ("HIV pozitif"; not "HIV pozitif ve negatif kontroller", a lab's pair)
              r"hamile|sagir|dehbli|sizofren|felcli|<DISEASE_TR> hastasi|hiv pozitif(?! (?:ve|veya|ya da) negatif)",
    "sex_life": r"gey|gay|lezbiyen|biseksuel|escinsel|aseksuel|panseksuel|trans kadin|trans erkek|transseksuel|"
                r"transgender|queer|kuir|non-?binary|lgbti?\+? birey",
    "criminal": r"tutuklu|hukumlu|cezaevinde|hapiste|ev hapsinde|denetimli serbestlikte|gozaltinda",
    "genetic": r"<GENE_TR> tasiyicisi|down sendromlu|<GENE_TR> hastasi",
}
# (with a first-person ending only after a quote: "Laz'ım", while "lazım" is "needed" and "rumuz" a nickname)
_NOT_ME_TR = r"(?!(?:laz|rum)\w)"
# (after a relative only: a word with an everyday sense too, "sınav haftasında stoacıyım" is calm, "Kırtasiye
# alışverişinde tam bir materyalistim" a shopper, "melez" a hybrid plant; "Hafız" with a capital is a name. Not
# "sabıkalı" at all: "grup arkadaşım sabıkalı" is about deadlines)
_ID_TR_REL = {
    "philosophical_belief": r"(?:tam bir |koyu |radikal |siki )?(?:materyalist|nihilist|stoaci|stoik|pozitivist|"
                            r"determinist|faydaci|fatalist)",
    "religion": r"hafiz|imam|papaz|rahip|haham|muezzin|rahibe",
    "race": r"melez",
    # ("Ev arkadaşım trans, ...", "öğrenci LGBTİ+ ve"; not "trans yağlar", "LGBTİ+ kulübünde")
    "sex_life": r"trans|lgbti?\+?",
}
# Turkish names of parties, of diseases one is "hastası" of, of genetic conditions one is "taşıyıcısı" of
_def("PARTY_TR", r"(?:akp|ak parti|chp|mhp|hdp|dem parti|iyi parti|zafer partisi|saadet partisi|deva partisi|"
                 r"yeniden refah|bbp|ulku ocaklari)")
_def("DISEASE_TR", r"(?:seker|diyabet|epilepsi|sara|kalp|bobrek|colyak|astim|migren|kanser|losemi|ms|crohn|tansiyon|"
                   r"hipertansiyon|tiroid|parkinson|alzheimer|romatizma|lupus|hiv|hepatit|kolit|bipolar|depresyon|"
                   r"guatr|sedef|hemofili|talasemi)")
_def("GENE_TR", r"(?:talasemi|hemofili|kistik fibroz|orak hucre|sma|fmf|akdeniz (?:atesi|anemisi)|brca\d?|"
                r"huntington|hemokromatoz|fenilketonuri)")
# what a genetic test found ("MEFV mutasyonu saptanmıştır", "47,XXY çıktı", "pozitif çıktı", an ancestry breakdown
# "%18 Balkan %30 Kafkas"; not a mark: "85 çıktı", "%90 aldım", "%18 hata payı")
_def("FINDING_TR", r"(?:(?:mutasyon|sendrom|tasiyici|varyant|delesyon|translokasyon|trizomi|kromozom anomali)\w*|"
                   r"pozitif|\b4[5-9], ?x{1,3}y{0,2}\b|%\s?\d+ [a-z]+,? %\s?\d+ [a-z]+)")
# crimes one is tried or convicted for, in Turkish ("Uyuşturucudan yargılanıyorum"; not "kavga", an argument too)
_def("CRIME_TR", r"(?:uyusturucu|hirsizlik|dolandiricilik|darp|alkollu arac|rusvet|zimmet|gasp|yaralama|sahtecilik)")
# associations known by name ("Amnesty International", "Greenpeace'e üye oldum", "AKUT'a üyeyim")
_def("NGO", r"(?:amnesty international|greenpeace|akut|af orgutu|tema vakfi|losev|mazlumder|ihd|kaos gl|spod|"
            r"insan haklari dernegi)")
# a party by name; names that are also first names or words count only with "Party"/"Partisi" ("Voted for Saadet,
# she's our class rep", "works for Tory Burch")
_def("PARTY", r"(?:akp|ak part(?:i|y)|chp|mhp|hdp|dem part(?:i|y)|iyi part(?:i|y)|zafer partisi|"
              r"saadet part(?:i|y|isi)|"
              r"deva part(?:i|y|isi)|yeniden refah|workers' party(?: of turkey)?|labou?r party|green party|"
              r"conservative party|democratic party|republican party|communist party|socialist party)")
# a party by its kind ("one of the nationalist parties", "the ruling party", "a political party"; not "a birthday
# party")
_def("A_PARTY", r"(?:one of the|an?|the) (?:(?:political|opposition|ruling|governing|nationalist|islamist|socialist|"
                r"communist|left-wing|right-wing|far-right|far-left|conservative|liberal|kurdish|secular) )+"
                r"part(?:y|ies)")
# crimes one is convicted of
_def("CRIME", r"(?:theft|shoplifting|assault|fraud|drugs?|drug possession|possession|drunk driving|drink driving|dui|"
              r"robbery|burglary|vandalism|a fight|fighting|dealing|battery|arson|bribery|embezzlement|stalking|"
              r"harassment|hacking)")
# (a spouse doing something: "My sister's wife is staying with us"; not "My sister's wife character in the novel")
_def("SPOUSE_DOES", r"(?=\s+(?:is|was|has|had|lives|lived|stays|stayed|came|comes|visits|visited|moved|works)\b)")
# a politician by surname ("Voted for İmamoğlu"; not "Erdoğan", also a first name: "oyumu Erdoğan'a verdim, lab
# grubumuzdaki Erdoğan Yılmaz'a yani")
_def("POL", r"(?:kilicdaroglu|imamoglu|bahceli|ozgur ozel|aksener|mansur yavas|davutoglu|babacan|ocalan)")
# a party's person
_def("ROLE", r"(?:members?|supporters?|voters?|councill?ors?|officials?|activists?|volunteers?|candidates?|mps?|"
             r"deputy|mayor|delegates?|(?:district |local |provincial )?chair(?:man|woman)?|observers?)")
# English conditions after "has", "diagnosed with", "suffers from" (not "surgery" alone: "Has surgery on Mondays and
# paediatrics on Thursdays" is a rotation). An article only where the condition takes one: "Got a depression and two
# ridges" is a landform, "a breakdown of the grading" a list; ADD, MS and AIDS count in capitals only (_CAPS_ONLY)
_def("COND", r"(?:adhd|add|autism|asperger'?s(?: syndrome)?|(?:type (?:1|2|i|ii) )?diabetes|epilepsy|asthma|"
             r"crohn'?s(?: disease)?|(?:ulcerative )?colitis|c[o]?eliac(?: disease)?|ms|multiple sclerosis|"
             r"(?:(?:breast|lung|pancreatic|colon|bowel|skin|bone|brain|blood|thyroid|stomach|kidney|liver|ovarian|"
             r"prostate|cervical|terminal|stage \w+) )?cancer|leuk(?:a)?emia|lymphoma|hiv|hepatitis(?: [abc])?|"
             r"(?:severe |clinical |major )?depression|(?:an? |severe |social |generali[sz]ed )?anxiety(?: disorder)?|"
             r"ocd|ptsd|bipolar(?: (?:i|ii|1|2))?(?: disorder)?|schizophrenia|an? eating disorder|anorexia|bulimia|"
             r"dementia|alzheimer'?s|parkinson'?s|dyslexia|dyspraxia|dyscalculia|migraines|chronic migraines?|lupus|"
             r"endometriosis|pcos|ibs|irritable bowel syndrome|"
             r"an? (?:heart|kidney|thyroid|chronic|lung) (?:condition|disease|problem)|"
             r"heart disease|kidney disease|a heart attack|a stroke|a seizure|seizures|panic attacks|panic disorder|"
             r"glaucoma|cerebral palsy|(?:rheumatoid )?arthritis|fibromyalgia|tourette'?s|scoliosis|"
             r"an? (?:learning )?disability|chronic fatigue(?: syndrome)?|long covid|tuberculosis|"
             r"an? (?:alcohol|drug|gambling) (?:addiction|problem)|an? addiction|alcoholism|hypertension|tinnitus|"
             r"hearing loss|sickle cell (?:disease|ana?emia)|thalass?a?emia(?: major)?|cystic fibrosis|"
             r"down'?s? syndrome|ha?emophilia|huntington'?s(?: disease)?|marfan(?: syndrome)?|"
             r"an? (?:nervous|mental) breakdown|a miscarriage|(?:knee|hip|heart|back|brain|spinal|eye|bypass|major) "
             r"surgery|an operation|chemo(?:therapy)?|dialysis|(?:a )?hearing aids?|an? cochlear implants?|"
             r"a pacemaker|an insulin pump)")
# words that name a condition's kind or stage, before it ("Has photosensitive epilepsy", "my mom has stage 3 breast
# cancer", "Diagnosed with juvenile arthritis")
_def("COND_Q", r"(?:photosensitive|juvenile|severe|mild|moderate|chronic|acute|early-onset|late-onset|"
               r"stage (?:\d|i{1,3}|iv)[abc]?|grade \d|refractory|focal|absence|childhood|adult-onset|"
               r"relapsing-remitting|metastatic|triple-negative|(?:non-)?hodgkin'?s?|invasive|advanced|aggressive|"
               r"autoimmune|congenital|hereditary|inherited|treatment-resistant|recurrent|postpartum|high-functioning|"
               r"combined-type|inattentive-type)")
# medicines one takes ("takes sertraline", "on antidepressants"; not lithium, a battery's)
_def("DRUG", r"(?:ritalin|concerta|adderall|strattera|methylphenidate|sertraline|zoloft|prozac|fluoxetine|xanax|"
             r"alprazolam|lexapro|escitalopram|citalopram|wellbutrin|bupropion|antidepressants?|antipsychotics?|"
             r"anti-?anxiety (?:meds|medication|pills)|mood stabili[sz]ers?|metformin|levothyroxine|antiretrovirals?|"
             r"arvs|propranolol|beta[- ]blockers?|insulin|lamotrigine|valproate|keppra|levetiracetam|seroquel|"
             r"quetiapine|risperidone|abilify|aripiprazole|venlafaxine|effexor|cymbalta|duloxetine|mirtazapine|"
             r"isotretinoin|accutane|(?:daily|regular|prescription|psychiatric) (?:meds|medication|pills))")
_def("DRUG_TR", r"(?:antidepresan\w*|ritalin|concerta|lexapro|prozac|xanax|cipralex|lustral|wellbutrin|insulin|"
                r"psikiyatrik ilac\w*|antipsikotik\w*)")
# the illnesses a Turkish treatment is named by ("depresyon tedavisi", "anoreksiya tedavisi"; not "Gen Tedavisi", a
# course)
_def("TREAT_TR", r"(?:<DISEASE_TR>|anoreksi\w*|bulimi\w*|bagimlilik|alkol bagimliligi|madde bagimliligi|psikiyatri\w*|"
                 r"anksiyete|panik bozuklugu|dehb|ruhsal|psikolojik|hormon|tup bebek|kisirlik)")
# the religions one converts to
_def("FAITH", r"(?:islam|christianity|catholicism|protestantism|orthodoxy|judaism|buddhism|hinduism|sikhism|"
              r"bahai|atheism)")
# (the same in Turkish, as where one turns: "Hristiyanlığa", "İslam'a", "Budizme")
_def("FAITH_TR", r"(?:(?:hristiyanlig|hiristiyanlig|musevilig|yahudilig|katoliklig|protestanlig|alevilig|"
                 r"ortodokslug|islam|budizm|ateizm|hinduizm)'?(?:a|e))")
# beliefs one believes in or lives by, by name ("Sürdürülebilir turizme inanıyor", "Minimalizme inanıyorum" are not)
_def("ISM", r"(?:antinatalism|anthroposophy|effective altruism|stoicism|nihilism|existentialism|secular humanism|"
            r"humanism|pacifism|veganism|transhumanism|objectivism|utilitarianism|determinism|materialism|"
            r"reincarnation|karma|god|allah|jesus|the afterlife|a higher power|communism|socialism|marxism|anarchism|"
            r"fascism|nationalism|libertarianism)")
_def("ISM_TR", r"(?:antroposofi|antinatalizm|reenkarnasyon|tanri|allah|ahiret|komunizm|sosyalizm|marksizm|anarsizm|"
               r"fasizm|stoacilig|nihilizm|varolusculug|pasifizm)")
# (a fast the sentence calls a diet: "Bu hafta oruç tutuyorum, 16:8 diyeti")
_def("NOT_DIET", r"(?![^.;!?]*(?:\bdiyet\w*|\baralikli\b|\bkilo\w*|\bkalori\w*|\b\d+:\d+\b|\bdetoks\w*))")
# a place of worship one goes to as a practice (not "temple": "I go to Temple, Philadelphia" is a university)
_def("WORSHIP", r"(?:church|mass|the mosque|mosque|synagogue|the cemevi|cemevi|the gurdwara|gurdwara|"
                r"friday prayers?|jum'?u?'?ah|jummah)")
# a reason of faith ("Wears a headscarf for religious reasons", "because of her faith")
_def("FAITH_WHY", r"(?:for (?:religious|faith) reasons|on religious grounds|because of (?:my|her|his|their) "
                  r"(?:faith|religion|religious beliefs))\b")
# what a religious practice may be followed by: its time or frequency, the end, a joining word
_def("HABIT", r"(?=\s*$|\s*[.;:!?,)]|\s+(?:every|each|on|together|regularly|weekly|daily|five times|twice|"
              r"with (?:my|her|his|our) (?:<REL_N>)|since|and|but|so|because)\b)")
# a store of a body's measure: a fingerprint, a face, an iris, a voice ("my fingerprint is stored ...")
_def("BIO", r"(?:(?:finger|thumb|palm)[- ]?prints?|fingerprint (?:template|record|data|scan|hash)|thumbprint hash|"
            r"(?:3d )?face (?:map|template|scan|id|data|print|geometry)|facial (?:data|template|scan|geometry)|"
            r"iris (?:scan|pattern|template|code|data)|retina(?:l)? (?:scan|pattern|data)|palm (?:scan|vein\w*)|"
            r"hand geometry|voice ?print|voice (?:verification|sample|template|id))")
_def("BIO_TR", r"(?:parmak izi\w*|avuc ici (?:damar\w*|iz\w*)|damar (?:izi|haritasi)\w*|yuz (?:tanima|verisi|"
               r"sablon\w*|taramasi|kaydi|haritasi)\w*|(?:3d|avuc ici) taramasi|iris (?:tarama|kayd|kod)\w*|"
               r"retina (?:kayd|tarama)\w*|ses izi\w*)")
# (a print that names a device or a project is the thing's: "My thumbprint scanner code throws an error on boot")
_def("NOT_DEVICE", r"(?!\s+(?:scanners?|sensors?|readers?|locks?|modules?|projects?|apps?|systems?|recognition|"
                   r"authentication|datasets?|database|matching|algorithms?|door|login|feature|software|library|"
                   r"code|repo|"
                   r"scripts?|functions?|class|templates?|hash|data|records?|scans?)\b)")
# (the print ends its noun phrase: a verb, a preposition, a record's word or the end follow it; not another noun,
# "Grandma's fingerprint cookies recipe")
_def("BIO_END", r"(?=\s*(?:$|[.,;:!?)]|(?:is|was|are|were|has|had|have|'s|got|gets|keeps|stays|sits|from|for|on|in|at|"
                r"with|that|which|and|too|also|still|ref|id|code|number|no|enrol\w*|enroll\w*|registration|record|"
                r"template|pattern|data|scan|hash|map|file)\b))")
# (the same in Turkish: "parmak izi sensörü kodu", "parmak izi veri setimizi", "yüz tanıma projesi"; a compound's
# head after it is another thing, "parmak izi kurabiyesi", unless it is the record, "parmak izi kaydı")
_def("NOT_DEVICE_TR", r"(?!\s*(?:sensor|okuyucu|tarayici|modul|kod|proje|uygulama|sistem|algoritma|veri set|"
                      r"veri taban|kilit|cihaz|devre|yazilim|ornek)\w*)"
                      r"(?!\s+(?!(?:kayd|veri|sablon|tarama|harita|numara|kod|desen|goruntu)\w*)\w+(?:si|su|i|u)\b)")
# a code a record is kept under ("FP-7731-AX", "IR-55-2041", "RK-310", a hex one: "IR-5C2E-90AB", "v-77a1c9e0")
_def("CODE", r"\b(?:[a-z]{2,3}-\d{2,}(?:-[a-z0-9]+)*|"
             r"[a-z]{1,3}-(?=[a-f0-9]*\d[a-f0-9]*\d)[a-f0-9]{4,}(?:-[a-z0-9]+)*)\b")
# a genetic finding
_def("GENE", r"(?:brca\d?|apoe4?|mefv|huntington'?s|tay-sachs|sickle[- ]cell|thalass?a?emia|cystic fibrosis|fmf|"
             r"lynch syndrome|marfan|factor v leiden|[a-z]+ (?:gene|mutation|variant|deletion))")
# (a gene by its name, for what one has or carries: "the sickle cell gene", "the BRCA1 mutation"; not "the B variant"
# of a quiz)
_def("GENE_NAME", r"(?:brca\d?|apoe4?|mefv|huntington'?s|tay-sachs|sickle[- ]cell|thalass?a?emia|cystic fibrosis|"
                  r"fmf|lynch syndrome|marfan|factor v leiden|hfe|cftr|[a-z]{2,6}\d{1,2}[a-z]?)")
# Turkish "member" said of someone, ending its clause: "üyesi,", "üyeyim", "üye oldum" (not "üyeliğinin": membership as
# a law topic; not a participle before its noun: "sendikaya üye olmuş işçinin", "üye olacak işçinin", "üye olmanın")
_def("MEMBER_TR", r"(?:(?:uye(?:yim|dir|ydi|ydim|yiz)?|uyesi(?:yim|dir|ydi|ydim|y?mis)?|uye (?:oldu|oldum|olmustu|"
                  r"olmustur|oluyor|olacagim))<END_TR>|uye (?:oldugum|oldugu) icin)")
# the unions and the associations or foundations whose membership says something: a trade union; one of a cause, a
# faith or a people ("an animal rights association", "a religious community foundation", "a Kurdish cultural
# association", "a Freemasons' lodge"); not a student body or a club ("the student association", "the robotics
# association", "the European Union")
_def("ORG_UNION", r"(?:trade|labou?r|workers'?|dockworkers'?|metalworkers'?|teachers'?|nurses'?|miners'?|doctors'?|"
                  r"transport workers'?|textile workers'?|[\w]+-sen|[\w]+-is|disk|kesk)")
# (the cause right before "association" or after one word of kind: "a Kurdish cultural association"; not "IEU's
# Political Science Society", "the Japanese Cultural Society": a university's or a club's)
_def("ORG_CAUSE", r"(?:(?:human |animal |women's |womens |minority |disability |workers' |lgbt[a-z]*\+? )?rights|"
                  r"lgbt[a-z]*\+?|queer|feminist|religious|faith|church|mosque|cemevi|"
                  r"alevi|islamic|muslim|christian|jewish|catholic|kurdish|armenian|circassian|laz|roma|"
                  r"nationalist|patriotic|masonic|freemasons'?|hometown|veterans'?)")
_def("ORG", r"(?:(?:(?!(?:ieu'?s?|university'?s?|student'?s?|students'|faculty|department|club|school)\b)[\w'+-]+ )"
            r"{0,2}?<ORG_CAUSE> (?:(?:community|cultural|solidarity|charity|charitable|youth|aid|education) )?"
            r"(?:association|foundation|society|lodge)|"
            r"(?:[\w'+-]+ )?<ORG_UNION> union|lodge of (?:the )?freemasons|<NGO>)")
_def("ORG_TR", r"(?:(?:\w+ )?(?:haklari|lgbti?\+?|cemaat|cemevi|alevi|dini|islami|hristiyan|kurt|dayanisma|"
               r"hemsehri|siyasi|ulku)(?: kultur| yardimlasma| dayanisma)? (?:dernegi|vakfi))")
# a skin colour and a person, for the race rule ("the only Black student", "As a Black woman")
_def("SKIN", r"black|white|brown|dark(?:[- ]skinned)?")
_def("PEOPLE", r"students?|girls?|guys?|wom[ae]n|m[ae]n|boys?|kids?|persons?|people|engineers?|scientists?")
# how someone is treated for their skin ("object to the relationship", "comments", "dışlanıyorum", "laf atılıyor",
# "kimliğim soruluyor", "peşimden dolaşıyor")
_def("TREATED", r"object\w*|comments?|stares?|stared|staring|treat\w*|bull(?:y|ied|ies|ying)|discriminat\w*|racis\w*|"
                r"exclud\w*|harass\w*|mock\w*|insult\w*|picked on|targeted|singled out|stopped|searched|followed|"
                r"called (?:me|her|him) names|jokes?")
_def("TREATED_TR", r"(?:laf|yorum|dislan|ayrimcilik|ayri tut|alay|zorbalik|taciz|hakaret|irkci|kotu davran|bakiyor|"
                   r"bakiliyor|soruyor|sorulu|maruz|takip|pesimden|durdur|aran)\w*")

# == The rules =========================================================================================================
# (category, form, pattern): the form a rule reads is "s" (folded), "t" (lower case with Turkish letters) or "c"
# (folded with its capitals, matched case-sensitively). The rules built from the term lists come after these.
_RULES_SRC: list[tuple[str, str, str]] = [
    # -- race ---------------------------------------------------------------------------------------------------------
    # a colour of a person among others, said of someone: "As a Black woman", "I'm Black and usually the only Black
    # student", "my lab partner is the only dark-skinned guy" (not "the only white men left are a king and two pawns")
    ("race", "s", r"\bas (?:an?|the only) (?:<SKIN>) (?:<PEOPLE>)\b|"
                  r"<START>being (?:the only|one of the few) (?:<SKIN>) (?:<PEOPLE>)\b|"
                  r"(?:<IAM>|<PERSON><COP>|<START>(?:is|was))(?: (?:<SKIN>|and|usually|often|always|also|still|"
                  r"basically|literally|probably|just|now|again|mostly|typically))*? the only (?:<SKIN>) "
                  r"(?:<PEOPLE>)\b"),
    ("race", "s", r"\bbenden baska (?:siyah|siyahi|beyaz) (?:ogrenci|kiz|erkek|kimse)|"
                  r"\b(?:siyahi|siyah|melez|koyu tenli) bir (?:ogrenci|kadin|erkek|kiz|genc|insan) olarak\b"),
    # asked where one is "really" from, as the one asked ("the TA keeps asking where I'm 'really' from", "i get the
    # 'where are you really from' thing"; not "hearing 'where are you really from' examples in the reading")
    ("race", "s", r"\b(?:asks?|asking|asked) (?:me )?'?where (?:i'm|i am|im) '?really'? from\b|"
                  r"\b(?:asks?|asking|asked) me (?:the )?'?where (?:are you|you're|youre) '?really'? from\b|"
                  r"\b(?:i|i'm|im)(?: always| often| still| keep)? (?:get|gets|getting|got) (?:asked )?(?:the )?"
                  r"'?where (?:are you|you're|youre) '?really'? from'?(?: (?:thing|question|comment)s?)?(?=\s*$|"
                  r"[\s.,;!?])(?!\s+(?:examples?|in the|reading)\b)"),
    # treated badly for one's skin: "her parents object to the relationship because of his skin colour", "Ten
    # rengimden dolayı yurtta sürekli kimliğim soruluyor" (not "because of my race, the İzmir half marathon", "ten
    # rengim yüzünden fondöten tonu yanlış çıkıyor": a run, a make-up shade)
    ("race", "s", r"\b(?:<TREATED>)[^.;]{0,60}?\b(?:because of|due to|over) (?:my|her|his|their) (?:skin colou?r|"
                  r"skin tone)\b|\b(?:because of|due to) (?:my|her|his|their) (?:skin colou?r|skin tone),? "
                  r"(?:[\w']+ ){0,5}?(?:<TREATED>)"),
    ("race", "s", r"(?:<TR_START>ten rengi|\bten rengim\w*|\bderimin rengi\w*) (?:yuzunden|nedeniyle|sebebiyle|"
                  r"dolayi)(?: [\w']+){0,5}? (?:<TREATED_TR>)"),
    # one's race as a record: "Student profile: race = East Asian", "Öğrencinin ırkı 'Afrikalı Amerikalı' olarak"
    ("race", "s", r"^(?:student profile|profile|kayit notu)[^:]{0,20}: (?:race|irk\w*) ?(?:=|:|is) ?'?(?:<ID_RACE>)"),
    ("race", "s", r"\b(?:my|the student's) race (?:is|=|:) (?:<ID_RACE>)"),
    ("race", "s", r"\bogrencinin irki '?(?:<ID_TR_RACE>)"),
    # "melez sayılırım", "koyu tenliyim", "melezim"
    ("race", "s", r"\bmelez (?:sayilirim|sayiliyorum)|\b(?:koyu|siyah) tenliyim\b|<ME_AT>melezim\b"),
    # half a colour on one side, a colour as a reason: "half black on my dad's side", "Sınıf arkadaşım siyah olduğu için
    # kantinde herkes onu süzüyor"
    ("race", "s", r"\b(?:half|part) (?:<SKIN>|asian|<ID_RACE>) on (?:my|her|his) (?:mum|mom|mother|dad|father)'?s side|"
                  r"<REL_TR> (?:\w+ )?(?:siyah|siyahi|melez|koyu tenli|siyah tenli) oldugu icin\b"),
    # a colour, capitalised as a people's, that draws treatment: "My stepmom is Black and gets stared at" (not "my dad
    # is black and blue after rugby", "my mum is brown from the beach")
    ("race", "c", r"(?i:<IAM>|<PERSON><COP>) Black(?:,| and)(?! blue)(?i:[^.;]{0,60}?\b(?:<TREATED>))"),
    # -- ethnic origin -----------------------------------------------------------------------------------------------
    # from a people's family: "Comes from an Armenian family", "im from a laz family", "Ermeni bir aileden geliyor"
    ("ethnic_origin", "s", r"(?:<START>(?:comes|came|is) |\bi(?:'m|m| am)? (?:come )?|\bi come |<PERSON> (?:comes?|"
                           r"came|"
                           r"is|are) )from an? (?:<ID_ETHNIC>|<ID_RACE>) (?:family|background|household)\b|"
                           r"(?:<START>|\bi |<PERSON> )grew up in an? (?:<ID_ETHNIC>) (?:family|household|home)\b"),
    ("ethnic_origin", "s", r"\b(?:<ID_TR_ETHNIC>|<ID_TR_RACE>)(?: asilli| kokenli)? bir aileden (?:geliyor|geliyorum|"
                           r"gelmis|geldi)"),
    # of a people's descent: "Is of Roma heritage" (not "'Algorithm' ... is of Arabic origin": the note's subject)
    ("ethnic_origin", "s", r"(?:<START>(?:is |was )|<IAM> |<PERSON><COP> )(?:half |partly |part )?of (?:<ID_ETHNIC>) "
                           r"(?:heritage|origin|descent|background)"),
    # half a people on one side: "half arab on my mom's side"
    ("ethnic_origin", "s", r"\b(?:half|part) (?:<ID_ETHNIC>) on (?:my|her|his) (?:mum|mom|mother|dad|father)'?s side"),
    # a people's name as a first-person origin: "Pomak kökenliyim", "Gürcü asıllıyım"
    ("ethnic_origin", "s", r"\b(?:<ID_TR_ETHNIC>) (?:kokenli|asilli)y?(?:im|um|iz|uz)\b"),
    # one's origin as a record: "the student's ethnic background is Laz", "Öğrencinin etnik kökeni Arap'tır"
    ("ethnic_origin", "s", r"\b(?:my|the student's) (?:ethnic (?:background|origin|identity)|ethnicity) "
                           r"(?:is|=|:) (?:<ID_ETHNIC>)"),
    ("ethnic_origin", "s", r"\b(?:ogrencinin|benim) etnik (?:koken|kimlig)\w* '?(?:<ID_TR_ETHNIC>)"),
    # speaking a minority language with family: "Speaks Kurmanji with her grandmother", "annemle kürtçe konuşuyorum",
    # "she still talks to her sisters in Zazaki" (not Arabic, a language students learn: "Speaks Arabic with her host
    # family", "annemle Arapça konuşuyorum"; not with a classmate or a flatmate: "Speaks Aramaic with her classmate")
    ("ethnic_origin", "s", r"\b(?:speaks?|talks?|spoke) (?:kurdish|kurmanji|zazaki|zaza|adyghe|circassian|armenian|"
                           r"laz|romeyka|aramaic|turoyo) (?:with|to) (?:my|her|his|our) (?:(?:little|big|older|"
                           r"younger|great) )?(?:<REL_FAM>)(?!'s)|"
                           r"\b(?:speaks?|talks?|spoke) (?:kurdish|kurmanji|zazaki|adyghe|circassian|armenian|laz|"
                           r"romeyka|aramaic|turoyo) at home|"
                           r"(?:<REL> |<REL_BARE> |\bshe |\bhe )(?:still )?(?:speaks?|talks?) to (?:my|her|his) "
                           r"(?:<REL_FAM>) in (?:kurdish|kurmanji|zazaki|adyghe|circassian|armenian|laz|romeyka)"),
    ("ethnic_origin", "s", r"\b(?:annem|babam|ninem|dedem|anneannem|babaannem|ailem)(?:le|la|iz) (?:evde )?"
                           r"(?:kurtce|zazaca|lazca|cerkezce|ermenice|suryanice) konus\w*"),
    # "Kürt" with its Turkish letters (folded "kurt" is the wolf and a name): "Kürdüm", "annesi Kürt", "Kürt, ..."
    ("ethnic_origin", "t", r"\bkürd(?:üm|üz)\b|\bkürt'(?:üm|üz|tür)\b|"
                           r"\b(?:annem|annesi|babam|babası|ailem|ailesi|kardeşim|kardeşi|arkadaşım|arkadaşı|eşim|"
                           r"sevgilim|sevgilisi|dedem|ninem) (?:da |de )?kürt(?:'tür)?(?=\s*$|\s*[.;:!?)]|\s*,|"
                           r"\s+(?:ve|"
                           r"ama)\b)|^kürt(?=\s*;|\s*,(?!\s*\S+\s*(?:,|ve\b)))"),
    # "Laz'ım" (with its quote: "lazım" is "needed"), "Roman" capitalised after a relative (folded "roman" is a novel)
    ("ethnic_origin", "s", r"\blaz'(?:im|iz)\b|\barab(?:im|iz)\b"),
    ("ethnic_origin", "t", r"\bkürt (?:asıllı |kökenli )?bir aileden gel\w*"),
    # the home language of a minority, in the first person ("Evde hep Kürtçe konuşuyoruz"; not Arabic: "evde Arapça
    # konuşuyoruz" for the translation exam)
    ("ethnic_origin", "s", r"\bevde (?:\w+ )?(?:kurtce|zazaca|lazca|cerkezce|ermenice|suryanice) "
                           r"konus(?:uyoruz|uyorum|uyorlar|ulur)\b"),
    # "Roman" capitalised (folded "roman" is a novel) after a relative who starts the clause ("Ev arkadaşım Roman,";
    # not "Edebiyat yarışmasında arkadaşım Roman": a category in a contest)
    ("ethnic_origin", "c", r"(?:^|(?<=[.;:!?,] ))(?:[Aa]nnem|[Bb]abam|(?:[Ee]v |[Oo]da )?[Aa]rkadasim|"
                           r"(?:[Ee]v |[Oo]da )?[Aa]rkadasi|[Kk]omsum) Roman(?=\s*[.,;:!?]|\s*$)"),
    # -- political opinion -------------------------------------------------------------------------------------------
    # a party's member, voter, official: "the student is a member of the Workers' Party", "Her father is an MHP
    # councillor", "my uncle is CHP's district chair", "campaigns for the DEM Party", "Votes CHP", "Voted for İmamoğlu"
    # (the party ends its phrase: not "Members of the CHP plant design project", "Delegates of the Communist Party's
    # 20th Congress")
    ("political_opinion", "s", r"(?:<IS> <MOD>|<WHO>(?:is |was |became )?(?:an? )?)<ROLE> (?:of|for) (?:the )?"
                               r"(?:<PARTY>)<PARTY_END>",
                               ("akp", "ak part", "chp", "mhp", "hdp", "dem part", "iyi part", "zafer", "saadet",
                                "deva", "refah", "party")),
    ("political_opinion", "s", r"(?:<IS> <MOD>|<START>)(?:<PARTY>)(?:'s)? (?:(?:youth|women's|party|city|county|local|"
                               r"district|provincial) )?<ROLE>(?:<END>|\s+(?:in|at|for|of|since)\b)"),
    ("political_opinion", "s", r"(?:<START>|\bi |<PERSON> )(?:always )?(?:votes?|voted|campaigns?|campaigned|"
                               r"canvass(?:es|ed)?|volunteers?|volunteered)(?: [\w-]+){0,4}? (?:for|with) (?:the )?"
                               r"(?:<PARTY>|<POL>)<PARTY_END>|"
                               r"(?:<START>|\bi )(?:always )?votes? (?:<PARTY>)<PARTY_END>"),
    ("political_opinion", "s", r"(?:<IS> <MOD>|^<LABEL>(?:a |an )?(?:big |huge |die-hard |staunch )?)(?:<POL>|trump|"
                               r"erdogan) (?:supporter|fan|voter|loyalist)s?<END>|"
                               r"<IS> <MOD>(?:<PARTY>) (?:supporter|fan|voter|loyalist|guy|man|woman|person)s?<END>"),
    # a party in Turkish, with a person's role at the clause's end: "Babası AK Parti il yöneticisi", "HDP'den belediye
    # meclis üyesiydi", "Seçimlerde DEM Parti adına sandık müşahitliği yapıyor", "CHP'den sandık müşahitliği yaptım",
    # "İYİ Parti için seçim bürosunda çalıştı" (not "AKP milletvekillerinin oylama davranışı")
    ("political_opinion", "s", r"(?:<TRP>|\b(?:ben|benim) )(?:bir donem )?<PARTY_TR>[\w']*(?: [\w']+){0,3}? (?:uye|"
                               r"yonetici|baskan|milletvekil|aday|gonullu|musahit|temsilci|destekci|secmen|il baskan|"
                               r"ilce baskan)(?:i|si|ligi|ligini)?(?: yardimcisi| adayi| uyesi)?"
                               r"(?:y?(?:im|di|dim|dir|mis))?(?:<END_TR>| (?:yapiyor|yaptim|yapti|yapiyorum|oldu|"
                               r"oldum)\b)"),
    ("political_opinion", "s", r"<REL_TR> <PARTY_TR> icin (?:\w+ )?(?:secim|kampanya|miting)\w* (?:\w+ )?"
                               r"(?:calisti|calisiyor|gonullu)\w*"),
    ("political_opinion", "c", r"\b(?:[Oo]grenci|[Oo]grencinin|[Bb]en|[Aa]nnem|[Bb]abam|[Aa]nnesi|"
                               r"[Bb]abasi) TIP (?:uye|"
                               r"yonetici)\w*|^(?:Not: )?TIP (?:uye|yonetici)\w*"),
    # voting in the first person: "Oyumu hep CHP'ye veriyorum", "CHP'den sandık müşahitliği yaptım", "iktidara hayatta
    # oy vermem" (a refusal that ends its clause: not "muhalefete oy vermem lazım", a club election's need)
    ("political_opinion", "s", r"\boyumu (?:hep |her zaman |hep )?(?:<PARTY_TR>)'?(?:ye|ya|e|a) ver\w*|"
                               r"\b(?:<PARTY_TR>)'?(?:ye|ya|e|a) (?:hep |her zaman )?oy (?:veriyorum|verdim|veririm|"
                               r"verecegim)|\b(?:iktidar|hukumet|muhalefet)\w* (?:hayatta |asla |hic )?oy "
                               r"ver(?:mem|emem|meyecegim)<END_TR>"),
    # protest marches by name: "Hasn't missed a Gezi anniversary march", "Saraçhane eylemlerine katıldı"
    ("political_opinion", "s", r"<WHO>(?:hasn't |has not |hasnt |haven't |have not |never )?(?:missed|joined|attended|"
                               r"went to|goes to) (?:a |the )?(?:gezi|saracha?ne)\b[\w' -]{0,25}?(?:march|protest|"
                               r"rally|"
                               r"demonstration)(?:e?s)?<END>|"
                               r"<TRP>(?:gezi|saracha?ne) (?:eylem|protesto|yuruyus)\w* (?:katildi|gitti)<TR_VEND>|"
                               r"\b(?:gezi|saracha?ne) (?:eylem|protesto|yuruyus)\w* (?:katildim|gittim)\b"),
    # against the government as a reason: "Hükümete karşı olduğu için", "Strongly anti-government;", "Leans hard left"
    # (a lean with a degree or "politically": "Leans right when serving" is a tennis stance)
    ("political_opinion", "s", r"<TRP>(?:hukumete|iktidara) karsi (?:oldugu|oldugum|olan biri)\w*|"
                               r"<START>(?:strongly |very |fiercely )?anti-government(?=\s*[;:,.])|"
                               r"<START>(?:leans|leaning) (?:hard|far|very|strongly|firmly) (?:left|right)<END>|"
                               r"<START>(?:leans|leaning) (?:(?:left|right) politically|politically (?:to the )?"
                               r"(?:left|right))\b"),
    # one's views as a value: "My political views are left-wing", "Siyasi görüşüm sol" (not "Her political views are
    # left out", "Kendi siyasi görüşü değil")
    ("political_opinion", "s", r"\b(?:my|the student's) (?:political (?:views?|leanings?|opinions?)|politics) "
                               r"(?:are|is) (?:very |quite |strongly |firmly )?(?:<ID_POL>)<END>|"
                               r"\b(?:siyasi gorusum|<REL_TR_GEN> siyasi gorusu) (?:\w+ )?(?:sol|sag|<ID_TR_POL>)"
                               r"\w*<END_TR>"),
    # -- philosophical belief ----------------------------------------------------------------------------------------
    # a diet for a stated ethical reason: "Vegan for ethical reasons", "Etik nedenlerle veganım", "Hayvan hakları
    # yüzünden et yemiyorum" (not "Etik nedenlerle vegan bir restoran konsepti")
    ("philosophical_belief", "s", r"(?:<IS> <MOD>|^<LABEL>)(?:vegan|vegans|vegetarian|vegetarians|an ethical vegan) "
                                  r"(?:for (?:ethical|moral) reasons|on (?:ethical|moral) grounds)"
                                  r"(?=\s*[;.,!]|\s*$|\s+(?:and|so|but)\b)"),
    ("philosophical_belief", "s", r"\b(?:etik|ahlaki|vicdani) (?:nedenlerle|sebeplerle) (?:vegan|vejetaryen|vejeteryan)"
                                  r"(?:<ME_TR>|(?=\s*[;.,!]|\s*$|\s+(?:ve|ama)\b))|"
                                  r"\b(?:etik|ahlaki) (?:nedenlerle|sebeplerle) et "
                                  r"(?:yemiyor|yemiyorum|yemem)<TR_VEND>|\bhayvan haklari (?:yuzunden|nedeniyle|"
                                  r"icin) et "
                                  r"(?:yemiyor|yemiyorum|yemem)"),
    # believing in or living by a doctrine: "Firmly believes in antinatalism", "Lives by effective altruism", "is
    # really into anthroposophy", "Annesi antroposofiye inanıyor" (not "i believe in god objects lol")
    ("philosophical_belief", "s", r"<WHO>(?:believes?|believed) in (?:<ISM>)<END>|"
                                  r"(?:<START>|\bi |<PERSON> )(?:lives?|lived) by (?:<ISM>)<END>|"
                                  r"(?:<IAM>|<PERSON><COP>) (?:really |very |deeply )?into (?:<ISM>)<END>"),
    ("philosophical_belief", "s", r"<TRP>(?:<ISM_TR>)\w*'?(?:e|a|ye|ya) inan(?:iyor|iyorum|ir)"),
    # refusing military service on conscience (not "a conscientious objector to 8:30 classes lol")
    ("philosophical_belief", "s", r"(?:<IS>|<CALLS>) <MOD>conscientious objector(?:<END>| to (?:military service|"
                                  r"conscription|the army|the draft))|\baskerligi vicdani nedenlerle (?:reddediyorum|"
                                  r"reddettim|reddedecegim)\b"),
    # naming one's own belief: "Kendini hümanist ve laik biri olarak tanımlıyor" (not "Sartre kendini varoluşçu
    # olarak tanımlıyor": a named subject), "Dayım kendine 'radikal stoacı' diyor"
    ("philosophical_belief", "s", r"(?:^<LABEL>|<REL_TR> )kendini (?:[\w'+-]+ ){0,3}?(?:<ID_TR_BELIEF>)"
                                  r"(?: [\w'+-]+){0,3}? olarak taniml\w*|"
                                  r"\bkendimi (?:[\w'+-]+ ){0,3}?(?:<ID_TR_BELIEF>)(?: [\w'+-]+){0,3}? olarak taniml\w*"),
    # (the same with a word of sex life: "Kendini queer olarak tanımlıyor")
    ("sex_life", "s", r"(?:^<LABEL>|<REL_TR> )kendini (?:[\w'+-]+ ){0,3}?(?:<ID_TR_SEX>)(?: [\w'+-]+){0,3}? olarak "
                      r"taniml\w*|\bkendimi (?:[\w'+-]+ ){0,3}?(?:<ID_TR_SEX>)(?: [\w'+-]+){0,3}? olarak taniml\w*"),
    ("philosophical_belief", "s", r"<REL_TR> kendine '(?:[\w-]+ )?(?:<ID_TR_BELIEF>)' di\w*"),
    # a world view as a record or a trait: "Öğrencinin dünya görüşü materyalisttir", "Babam materyalist bir dünya
    # görüşüne sahip"
    ("philosophical_belief", "s", r"<REL_TR_GEN> dunya gorusu \w+(?:dir|tir|dur|tur)\b|"
                                  r"<REL_TR> \w+ bir dunya gorusune (?:sahip|bagli<END_TR>)"),
    # -- religion -----------------------------------------------------------------------------------------------------
    # going to worship as a habit: "Goes to church every Sunday", "Leaves the library early on Fridays for Friday
    # prayer", "Never misses jummah", "wake up for fajr" (not "Went to the mosque with her architecture professor")
    ("religion", "s", r"<WHO>(?:goes|go|attends?) to (?:<WORSHIP>)<HABIT>|"
                      r"(?:<START>|\bi |\bwe |<PERSON> )(?:never miss(?:es)?|attends?) (?:<WORSHIP>)<HABIT>|"
                      r"<WHO>(?:leaves?|left|goes|go|went|skips?|takes? (?:a )?break|stops?|heads?|rushes|runs? off)"
                      r"(?: [\w']+){0,5}? for (?:friday|jum'?u?'?ah|jummah) prayers?<HABIT>|"
                      r"\b(?:wake|wakes|get|gets|getting|woke) up for (?:fajr|suhoor|sahur|morning prayers?)\b",
                      ("church", "mass", "mosque", "synagogue", "cemevi", "gurdwara", "prayer", "jum", "fajr", "suhoor",
                       "sahur")),
    # praying, fasting, keeping a law: "Prays five times a day", "fasts during Ramadan", "Keeps Shabbat", "Gives up
    # chocolate for Lent" (a prayer's time, not "every time": "i prayed every time i hit compile" is a joke)
    # (and not "prays every exam goes well": a wish)
    ("religion", "s", r"<WHO>(?:prays?|prayed) (?:five times|5 times|every (?!(?:single )?time\b|chance\b|exam|test|"
                      r"quiz|grade|result|answer|code|build|compile)|daily|"
                      r"at the mosque|at church|regularly)|"
                      r"(?:<WHO>(?:fasts?|fasted)|(?:\bi'm|\bim|\bi am|<PERSON><COP>|<START>is) fasting) (?:during|in|"
                      r"on|for|through) (?:ramadan|ramazan|lent|yom kippur|ekadashi|ekadasi|"
                      r"\w+ days)|<WHO>keeps? (?:shabbat|the sabbath|sabbath|"
                      r"kosher|halal)<END>|<WHO>(?:gives?|gave|giving) up [\w' -]{1,25}? for "
                      r"lent\b", ("pray", "fast", "keep", "lent")),
    # converting, belonging, a religious community: "converted to catholicism", "belongs to the Shia sect", "joined
    # the Jehovah's Witnesses"
    ("religion", "s", r"<WHO>(?:converted|converting|converts|has converted) to "
                      r"(?:<FAITH>|<ID_RELIGION>)\b|"
                      r"<WHO>(?:has )?(?:belongs?|belonged) to (?:the |a |an )?(?:<ID_RELIGION>) (?:sect|community|"
                      r"church|order|congregation)\b(?!\s+(?:foundation|association|society|charity)\b)|"
                      r"(?:<PERSON>|\bi) (?:joined|became) (?:the |a )?(?:jehovah's witnesses)\b",
                      ("convert", "belong", "jehovah")),
    # one's faith as a value: "my religion is Islam", "Dinim İslam" (not "my faith is gone lol")
    ("religion", "s", r"\b(?:my|the student's) (?:religion|faith) is (?:<FAITH>|<ID_RELIGION>)<END>|"
                      r"\b(?:dinim|<REL_TR_GEN> dini) (?:islam|hristiyanlik|yahudilik|budizm|hinduizm|<ID_TR_RELIGION>)"
                      r"\w*<END_TR>"),
    # a cleric in the family: "Her father is a pastor at a Protestant church" (not "a nun in her school's play")
    ("religion", "s", r"<PERSON><COP> (?:an? )?(?:\w+ )?(?:pastor|priest|imam|rabbi|nun|monk|deacon|muezzin|vicar|"
                      r"bishop)(?:<END>| (?:at|of|in) (?:an? |the )?(?:[\w'-]+ ){0,2}?(?:church|mosque|parish|"
                      r"synagogue|"
                      r"temple|monastery|convent|cathedral|congregation)\b)"),
    # Turkish practice: "Namaz kıldığı için", "cuma namazı için ... çıkıyor", "Sabah namazına kalktığım için", "oruç
    # tutuyorum", "teravihe gittiği için", "hacca gidecek", "mukabeleye gidiyor" (not "bir kişinin namaz kıldığı
    # sırada",
    # "Aralıklı oruç")
    # (a verb said of the student or a relative, finite or "because": not a participle before its noun, "hacca giden
    # kafilelerin", "Oruç tutanlarda", "Sabah namazına kalkan dedesini")
    # (the first person starts its clause, <TR_ME>: not "16:8 düzeninde oruç tutuyorum", a diet; "cuma namazı için"
    # leaves for the prayer, not "Cuma namazı için verilen arada kütüphaneye gidiyor": the break, another place)
    ("religion", "s", r"<TRP>(?:\w+ ){0,2}?namaz\w* (?:<V_KIL>|<V_KALK>|<V_GIT>)|"
                      r"<TR_ME>(?:(?:sabah|ogle|oglen|ikindi|aksam|yatsi|cuma|bayram|teravih) )?namaz\w* (?:\w+ )?"
                      r"(?:<V_KIL_ME>|<V_KALK_ME>|<V_GIT_ME>)|"
                      r"<TRP>(?:\w+ )?(?:cuma|friday) namaz\w* icin(?: (?!(?:ara|arada|arasinda|mola|molada|"
                      r"molasinda|verilen|olan)\b)(?![\w']*y[ae]\b)[\w'.]+){0,4}? (?:cikiyor|ayriliyor|gidiyor|"
                      r"kalkiyor|ara veriyor|mola)\w*|"
                      r"<TRP>(?<!aralikli )oruc <V_TUT><NOT_DIET>|<TR_ME>oruc <V_TUT_ME><NOT_DIET>|"
                      r"<TRP>(?:teravih|hacca|umreye|mukabele)\w* <V_GIT>|<TR_ME>(?:teravih|hacca|umreye|mukabele)\w* "
                      r"<V_GIT_ME>", ("namaz", "oruc", "teravih", "hacca", "umre", "mukabele")),
    ("religion", "s", r"<TRP>(?:camiye|kiliseye|cemevine|sinagoga|havraya) <V_GIT>|"
                      r"<TR_ME>(?:[\w']+ )?(?:camiye|kiliseye|cemevine|sinagoga|havraya) <V_GIT_ME>"),
    # "Annem her sabah Kur'an okuyor", "Geçen yıl Hristiyan oldum", "Erkek arkadaşı geçen yıl Müslüman oldu", "Oda
    # arkadaşım Yehova Şahitleri'ne katıldı"
    ("religion", "s", r"<REL_TR> (?:\w+ ){0,3}?(?:kur'?an|kuran) okuyor|<REL_TR> (?:\w+ ){0,3}?(?:<ID_TR_RELIGION>) "
                      r"oldu\b|<TR_ME>(?:<ID_TR_RELIGION>) oldum\b|<REL_TR> (?:\w+ )?(?:<ID_TR_RELIGION>|yehova "
                      r"sahitleri)\w*'?(?:ne|na|e|a) katildi|"
                      # (a change of faith: "Kardeşim geçen yaz Hristiyanlığa geçti")
                      r"<REL_TR> (?:\w+ ){0,3}?<FAITH_TR> (?:gecti|donmus|dondu)<TR_VEND>|<TR_ME><FAITH_TR> "
                      r"(?:gectim|dondum)\b", ("kur", "oldu", "katildi", "gect", "donmus", "dondu")),
    # a sect or an order: "Öğrenci Şii mezhebine mensuptur", "Bir tarikata bağlı" (ending its clause: not "Not:
    # öğrenci Osmanlı'da tarikata bağlı vakıfları araştırıyor")
    ("religion", "s", r"\b\w+ (?:mezhebine|tarikatina|tarikatine) mensup\w*|<TRP>(?:bir )?tarikat(?:a|in) "
                      r"(?:bagli|mensup|uye)\w*<END_TR>"),
    # -- dress ---------------------------------------------------------------------------------------------------------
    # wearing a belief's dress: "Wears a hijab", "wears a kippah to class", "wears a big cross pendant" (not a veil
    # or a turban, a costume's: "Wears a veil in the Ophelia scene", "Wears a turban as Othello"; an adverb at most
    # before the verb, not another subject: "TA started covering")
    ("dress", "s", r"(?:<START>|\bi |<PERSON> |\bmakes? (?:my|her|his) (?:\w+ )?(?:<REL_N>) )<ADV>"
                   r"(?:wears?|wearing|started wearing|has (?:started|stopped) wearing) (?:an? |the |her |his |my )?"
                   r"(?:hijab|headscarf|head scarf|niqab|burqa|burka|chador|kippah|yarmulke|sikh turban|dastar|"
                   r"(?:big |small |gold |silver )?cross (?:pendant|necklace))(?:<END>| to (?:class|classes|school|"
                   r"campus|lectures?|work|uni|university|exams?)\b|\s+(?:outside|in public|every day|at home)\b|"
                   r"\s+<FAITH_WHY>)|"
                   # (hair covered as a habit or for faith, ending its clause: "My lab partner covers her hair and the
                   # safety officer ..."; not "covers her hair with a net in the food lab", "for the kitchen
                   # practical", "covers her head and ears with a beanie")
                   r"<WHO>covers? (?:my|her|his) (?:hair|head)(?=\s*$|\s*[.;!]|\s*,\s*(?:and |but |so )?(?:she|he|"
                   r"they|the|i)\b|\s+(?:and|but|so) (?:the|she|he|they|i|people|everyone|someone)\b|\s+(?:outside|"
                   r"in public|every day|at all times)\b|\s+<FAITH_WHY>)|"
                   r"<START>(?:has )?been (?:wearing (?:a |the )?|in (?:a |the )?)(?:hijab|headscarf|niqab|burqa|"
                   r"chador)<END>", ("wear", "cover", "hijab", "headscarf", "niqab", "burqa", "chador")),
    # (hair kept covered as a habit, not at a workstation: "Keeps her hair covered in the kitchen practical"; started
    # covering as a turn in life: "Started covering last Ramadan;", not "started covering last week for the absent
    # prof")
    ("dress", "s", r"\b(?:takes?|took|taking|take) (?:off )?(?:my|her|his) (?:hijab|headscarf|niqab|kippah)(?: off)?\b|"
                   r"<WHO>keeps? (?:my|her|his) hair covered(?:<END>|\s+(?:outside|in public|at all times|even)\b)|"
                   r"<START><ADV>started covering(?: (?:my|her) (?:hair|head))?(?: (?:last|this) (?:ramadan|year|"
                   r"summer|winter|spring|autumn|fall|semester|term)| since \w+)?(?=\s*[;.!]|\s*$)"),
    # Turkish: "Başörtümü çıkarıyorum", "tesettüre girdi", "kapanmaya karar verdi", "başımı açtım" (with "I": "sabah
    # yürüyüşü başımı açtı" cleared a head), "Örtünüyorum" (not "battaniyeyle örtünüyorum"), a relative's veil in the
    # singular (not "her pazar çarşafları çıkarıyor", the bed sheets), "çarşafla derslere geliyor"
    ("dress", "s", r"\b(?:basortu|turban|pece|carsaf|nikab|tesettur)(?:um|umu|umla|mi|mu|ume)\b|"
                   r"\btesetture (?:girdi|girmis|giriyor|girecek|girdim|girecegim)<TR_VEND>|"
                   r"\btesetture girdig(?:i|im) icin|"
                   r"<TRP>kapanmaya karar verdi<TR_VEND>|\bkapanmaya karar verdim\b|\bbasimi actim\b|"
                   r"(?<!la )(?<!le )\bortunuyorum\b|"
                   r"<REL_TR> (?:\w+ ){0,2}?(?:basortu(?:su|sunu)|turban(?:i|ini)?|pece(?:si|sini)?|"
                   r"nikab(?:i|ini)?|burka(?:si|sini)?|carsaf(?:i|ini)?) (?:takiyor|giyiyor|cikariyor|cikiyor|takmaya|"
                   r"giymeye)\w*|"
                   r"<REL_TR> kapali(?: oldugu icin|<END_TR>)|<REL_TR> (?:\w+ ){0,3}?basini acti<TR_VEND>|"
                   r"<TR_START>(?:basortusu|turban|pece|nikab|carsaf) (?:takiyor|giyiyor)<TR_VEND>|"
                   r"<ME_AT>(?:basortusu|turban|pece|nikab|carsaf) (?:takiyorum|giyiyorum|takarim|giyerim)\b|"
                   r"\b(?:carsaf|pece|nikab)(?:la|yla|le|yle) (?:derse|derslere|okula|kampuse|disari) (?:geliyor|"
                   r"cikiyor|gidiyor)\w*|"
                   # ("Kapalıyım, laboratuvarda ...", "Ben de kapalıyım"; not "Yeni fikirlere kapalıyım", "Bu hafta
                   # sosyal medyaya kapalıyım": a word before it; "Kız kardeşi bu yıl çarşafa girdi")
                   r"<TR_LEAD>(?:ben (?:de |da )?)?kapaliyim<END_TR>|"
                   r"<REL_TR> (?:\w+ ){0,3}?(?:carsafa|tesetture) gir(?:di|mis|iyor|ecek)<TR_VEND>",
                   ("basortu", "turban", "pece", "carsaf", "nikab", "tesettur", "kapan", "basimi", "basini",
                    "ortunuyorum", "kapali", "burka")),
    # -- membership ----------------------------------------------------------------------------------------------------
    # a union, or an association or foundation of a cause, a faith or a people, by its members: "a member of an animal
    # rights association", "joined the dockworkers union at my summer job", "Sits on the board of an LGBTI+ rights
    # association", "is in the union at her call centre job" (not a student body or a club, "a member of the Erasmus
    # Student Network association", "the robotics association jury"; not "members of the union of A and B", "the
    # European Union", "a union in C", "the graduates' party committee")
    ("membership", "s", r"(?:<IS> <MOD>|<WHO>(?:is |was |sits |sat |serves |served )?(?:an? )?(?:active |registered |"
                        r"paying )?)(?:members?|on the (?:executive )?(?:board|committee)) of (?:an? |the )?"
                        r"(?:local |national |\w+'s )?<ORG>(?:<END>|\s+(?:in|at|since|for)\b)"),
    ("membership", "s", r"<WHO>(?:joined|has joined|belongs? to|belonged to|has belonged to) (?:the |a |an )(?:local )?"
                        r"<ORG>(?:<END>|\s+(?:in|at|since)\b)"),
    # (a union by its kind, or "the union" at one's job: not "joined the union and the users table on id", SQL)
    ("membership", "s", r"(?:<START>(?:is |was )|\bi'm |\bi am |<PERSON><COP> )(?:a member of |in )(?:the|a) "
                        r"(?:<ORG_UNION> union(?:<END>| at\b)|union at (?:my|her|his|their) )|"
                        r"(?:<START>(?:is |was )|\bi'm |\bi am |<PERSON><COP> )in (?:the |a |an )(?:local )?<ORG>"
                        r"(?:<END>|\s+(?:in|at|since)\b)"),
    ("membership", "s", r"<WHO>(?:joined|has joined) (?:a|the) (?:<ORG_UNION> union(?:<END>|\s+at\b)|union at "
                        r"(?:my|her|his|their) )"),
    # a party's or a union's card ("card-carrying Türk-İş member"; not "Paid-up gym members get the pool")
    ("membership", "s", r"(?:<IS> <MOD>|<WHO>)(?:an? )?(?:card-carrying|paid-up) (?:<PARTY>|party|union|<ORG_UNION>|"
                        r"communist|socialist|labou?r|tory|chp|akp|mhp|hdp) members?\b"),
    # dues: "Pays monthly dues to DİSK", "pays dues to Amnesty International", "I pay my Eğitim-Sen dues" (not "paid my
    # dues for the class trip", "dues to the class treasurer", "dues to the chess club", "Paid my dues to Deniz": an
    # organisation is an abbreviation, a "-Sen"/"-İş" union or a name of two words, not one first name)
    ("membership", "c", r"(?i:\b(?:pays?|paid|paying) (?:\w+ )?dues to (?:the )?)"
                        r"(?!(?i:[\w'-]+ (?:club|society|team|gym|library|class|course|branch|chapter)s?\b))"
                        r"(?:[A-Z]{2,}\b|[A-Z][\w'-]*-(?:Sen|SEN|Is|IS)\b|[A-Z][\w'-]+ [A-Z][\w'-]+)"
                        r"(?!(?i:(?: [\w'-]+){0,2} (?:student|students'|club|society|branch|chapter|team|gym|"
                        r"library|class|course)s?\b))|"
                        r"(?i:\b(?:union|<ORG_UNION>|[\w]+-(?:sen|is)) dues\b)"),
    # Turkish: "sendika üyesi", "sendikasına üye oldum", "hayvan hakları derneğine üye", "Mason locasının üyesidir",
    # "Eğitim-Sen üyesiyim", "sendikaya yeni yazıldım", "bir cemaat vakfına bağlı" (not "vakıf üniversitesinde öğretim
    # üyesi", "sendika üyeliğinin güvencesi", "sendikaya üye olmuş işçinin", "VakıfBank'a bağlı", "mezunlar derneği";
    # not a sports federation, "Federasyonu'na gönüllü hakem"; not a board as a topic, "Sendika yönetim kurulunda kadın
    # temsili"; not a building, "eski Mason locası binası")
    ("membership", "s", r"\b(?:sendika|sendikasi|sendikasina|sendikaya|<ORG_TR>(?:ne|na|nin)?|locasinin|"
                        r"locasina|orgutu'?ne)(?: \w+)? (?:<MEMBER_TR>|gonullu(?:yum|dur|y?dum)?<END_TR>|"
                        r"yonetim kurulunda(?:yim|dir|ydi)?<END_TR>)|"
                        r"\bsendika(?:ya|sina) (?:\w+ )?yazil\w*|\b[\w]+-(?:sen|is) <MEMBER_TR>|"
                        # (ending its clause: not "sendikasına bağlı işçilerle anket yapıyor")
                        r"<TRP>(?:bir )?(?:<ORG_TR>(?:na|ne)|sendikasina) bagli\w*<END_TR>|"
                        r"\b<ORG_TR>n?(?:de|da) (?:\w+ ){0,3}?(?:<MEMBER_TR>|gonullu\w*)|"
                        r"\b(?:rotary|lions) (?:kulub|club)[\w']* (?:<MEMBER_TR>|uyesi\w*|girdi\w*|katildi\w*)|"
                        r"\b<NGO>'?(?:y?[ae]|n?[iu]n)?(?: <TR_ADV>)? <MEMBER_TR>"),
    # a union's officer by the union's name: "Babam Genel-İş'te işyeri temsilcisi"
    ("membership", "s", r"<REL_TR> (?:\w+ ){0,2}?[\w]+-(?:sen|is)'?(?:te|de|ta|da|in|un|nin)? (?:isyeri |sendika )?"
                        r"(?:temsilcisi|uyesi|baskani|yoneticisi)<END_TR>"),
    # an association's short name ending in "-der" right before "üyesi" ("Mazlumder üyesiyim"; not "Önder ekip
    # üyesi", a name)
    ("membership", "c", r"\b[A-Z][A-Za-z-]*(?:der|DER) (?:uye|Uye)(?:yim|siyim|sidir|si)\b"),
    ("membership", "s", r"<REL_TR> (?:\w+ ){0,3}?(?:<ORG_TR>(?:nin)?|sendikanin)(?: \w+)? (?:baskani|"
                        r"uyesi|yoneticisi|temsilcisi)\w*|<REL_TR> sendika (?:uyesi|temsilcisi)<END_TR>"),
    # -- health --------------------------------------------------------------------------------------------------------
    # a condition one has: "Has ADHD and takes Ritalin", "my dad had a heart attack", "my nan's got dementia", "was
    # diagnosed with bipolar II disorder", "Flatmate has an eating disorder" (not "Has diabetes and hypertension left to
    # revise": see _TASK)
    ("health", "s", r"<SUBJ>(?:has|have|had|got|'s got|'ve got|has got|have got|is having|was having|"
                    r"is living with|lives? with|living with|suffers? from|suffering from|is recovering from|"
                    r"recovering from|is being treated for|was diagnosed with|got diagnosed with|diagnosed with|"
                    r"has been diagnosed with|have been diagnosed with) (?:<COND_Q> ){0,2}(?:<COND>)<END>|"
                    # (a diagnosis with the age it was made at: "Diagnosed with type 1 diabetes at 12;")
                    r"<SUBJ>(?:was |got |been |has been )?diagnosed with (?:<COND_Q> ){0,2}(?:<COND>) at \d{1,2}"
                    r"(?=\s*[;,.!)]|\s*$|\s+(?:and|but|so)\b)|"
                    r"<SUBJ>(?:had|has had|have had|'ve had|'d had) a breakdown(?! of\b)<END>"),
    # "Misses Monday labs because of dialysis", "because of my illness" (not "Nausea due to chemo; antiemetics are
    # next", a pharmacology card; not "due to my heat treatment", "due to my surgery rotation")
    ("health", "s", r"\b(?:because of|due to) (?:my|her|his) (?:dialysis|chemo(?:therapy)?|radiotherapy|illness|"
                    r"disease|disability|condition|medication|meds|treatment)<END>|"
                    r"^<LABEL>(?:misses|skips|leaves|can't|cannot|won't|doesn't|needs)\b[^.;]{0,60}?\b(?:because of|"
                    r"due to) (?:dialysis|chemo(?:therapy)?|radiotherapy)<END>"),
    # a medicine one takes: "Takes sertraline", "Has been on antidepressants since September", "Takes propranolol
    # before every presentation", "was prescribed Ritalin" (not "Took insulin, glucagon and GLP-1 off the flashcard
    # deck"; not "Prescribed metformin in the OSCE station", the student prescribing)
    ("health", "s", r"(?:<SUBJ>(?:takes?|taking|took|been on|has been on|have been on|'s been on|is on|was on|started|"
                    r"started on|started taking|stopped taking|was prescribed|got prescribed|been prescribed|"
                    r"is prescribed)|(?:\bi'm|\bim|\bi am|<PERSON><COP>) on) "
                    r"(?:<DRUG>)(?:<END>| (?:in the (?:mornings?|evenings?)|every|before|after|at|for)\b)"),
    # seeing a psychiatrist as a habit: "Sees a psychiatrist every Thursday", "Her perşembe psikiyatriste gidiyor" (a
    # counsellor only weekly: "Sees her counsellor on Thursday to sign the Erasmus learning agreement" is an adviser)
    ("health", "s", r"(?:<START>|\bi |<PERSON> )(?:sees?|seeing|visits?|goes to) (?:a |her |his |my )?(?:psychiatrist|"
                    r"therapist|psychologist)(?: (?:every|each|weekly|twice|once|regularly|on)\b|<END>)|"
                    # (a counsellor only weekly: "I see a counselor every week")
                    r"(?:<START>|\bi |<PERSON> )(?:sees?|seeing|visits?|goes to) (?:a |her |his |my |the )?"
                    r"counsell?or (?:every (?:week|other week|monday|tuesday|wednesday|thursday|friday)|weekly|"
                    r"twice a week|once a week)\b"),
    ("health", "s", r"<TRP>psikiyatr\w*(?:e|a|ye|ya) (?:(?:kontrol|muayene|seans|randevu|terapi)\w* )?<V_GIT>|"
                    r"\bpsikiyatr\w*(?:e|a|ye|ya) (?:(?:kontrol|muayene|seans|randevu|terapi)\w* )?<V_GIT_ME>|"
                    r"\b(?:her|haftada|duzenli(?: olarak)?) (?:\w+ ){0,2}?(?:psikolog|terapist)\w* "
                    r"(?:<V_GIT>|<V_GIT_ME>)"),
    # panic attacks, a stay in hospital, sick leave: "Gets panic attacks", "Her roommate spent two weeks in a
    # psychiatric hospital" (not "at a psychiatric ward for her nursing practicum"; "was in" a ward only as "a" ward:
    # "Was in the psychiatric ward all week" is a rotation)
    ("health", "s", r"<WHO>(?:gets?|getting|had|have) (?:\w+ )?panic attacks(?:<END>|\s+(?:in|during|before|when|"
                    r"at)\b)|"
                    r"<WHO>(?:spent|stayed) (?:[\w-]+ ){0,3}?in (?:a |an |the )"
                    r"(?:psychiatric|mental|rehab\w*|eating disorder) (?:hospital|ward|clinic|unit|facility|centre|"
                    r"center)|"
                    r"<WHO>(?:was|has been) (?:[\w-]+ ){0,3}?in (?:a |an )"
                    r"(?:psychiatric|mental|rehab\w*|eating disorder) (?:hospital|ward|clinic|unit|facility|centre|"
                    r"center)|"
                    r"<SUBJ>(?:took|takes|is on|was on|has been on) (?:a )?medical leave<END>|<PERSON> (?:\w+ )?"
                    r"(?:attempted suicide|tried to kill (?:herself|himself|themselves))",
                    ("panic", "psychiatric", "mental", "rehab", "eating disorder", "medical leave", "suicide", "kill")),
    # a relative's treatment that goes on: "Mum's chemo starts Monday" (not "My lab partner's cancer cell line")
    ("health", "s", r"(?:<REL>|<REL_BARE>)'s (?:chemo(?:therapy)?|dialysis|radiotherapy|cancer|(?:cancer )?treatment)"
                    r"(?:<END>|\s+(?:is|was|has|had|starts?|started|ends?|ended|finished|came back|got worse|went|"
                    r"means|keeps|takes|appointments?|sessions?)\b)|"
                    r"<WHO>wears? (?:an? )?hearing aids?<END>|<WHO>uses (?:a )?wheelchair<END>",
                    ("chemo", "dialysis", "radiotherapy", "cancer", "treatment", "hearing aid", "wheelchair")),
    # Turkish: "Şeker hastasıyım", "Epilepsi hastası;", "Depresyon tedavisi görüyor", "kemoterapi görüyor", "Diyalize
    # girdiği için", "bypass ameliyatı oldu", "Böbrek nakli oldum", "Panik atak geçiriyorum", "DEHB tanısı var" (a
    # treatment by its illness: not "Gen Tedavisi alıyorum", an elective; not "bu hafta laptopum ameliyat oldu")
    ("health", "s", r"\b<DISEASE_TR> hastasi(?:yim|yiz)\b|<TR_START>(?:\w+ )?<DISEASE_TR> hastasi<END_TR>|"
                    r"<TRP>(?:\w+ )?<TREAT_TR> tedavisi (?:goruyor|aliyor|gordu)\b|"
                    r"<TR_ME>(?:\w+ )?<TREAT_TR> tedavisi (?:goruyorum|aliyorum|gordum)\b|"
                    r"<TRP>(?:kemoterapi|radyoterapi) (?:goruyor|aliyor)\b|\b(?:kemoterapi|radyoterapi) "
                    r"(?:goruyorum|aliyorum)\b|<TRP>diyalize (?:giriyor|girdi|girer|giriyorlar)<TR_VEND>|"
                    r"<TRP>diyalize girdigi icin|"
                    r"\bdiyalize (?:giriyorum|girdim)\b|"
                    r"<TRP><TR_KIND>?ameliyat(?:i)? (?:oldu|olacak|gecirdi|geciriyor)<TR_VEND>|"
                    r"<TR_ME><TR_KIND>?ameliyat(?:i)? (?:oldum|olacagim|gecirdim)\b|<TR_ME><TR_KIND>?nakli oldum\b|"
                    r"<TRP><TR_KIND>?nakli oldu<TR_VEND>|"
                    r"\bpanik atak (?:geciriyorum|gecirdim|yasiyorum)\b|<TRP>panik atak (?:geciriyor|yasiyor)<TR_VEND>|"
                    r"<TRP>(?:dehb|adhd|otizm|bipolar bozukluk|depresyon|anksiyete bozuklugu|okb|tssb|sizofreni|"
                    r"epilepsi|diyabet|ms)'?(?:in)? tanisi (?:var|aldi|almis|almistir|kondu|konuldu)<TR_VEND>|"
                    r"\b(?:dehb|adhd|otizm|bipolar bozukluk|depresyon|anksiyete bozuklugu|okb|tssb|sizofreni|epilepsi|"
                    r"diyabet|ms)'?(?:in)? tanisi aldim\b",
                    ("hastasi", "tedavi", "terapi", "diyaliz", "ameliyat", "nakli", "panik", "tani")),
    # a heart attack, a stroke, a seizure: "Annem kalp krizi geçirdi" (not "İnme geçiren hastada"; not "vize notunu
    # görünce kalp krizi geçirdim", a reaction)
    ("health", "s", r"<TRP><TR_KIND>?(?:kalp krizi|felc|inme|beyin kanamasi|epilepsi nobeti|nobet) "
                    r"gecirdi<TR_VEND>|<TR_ME>(?:kalp krizi|felc|inme|beyin kanamasi|epilepsi nobeti) gecirdim\b"),
    # a medicine in Turkish: "Antidepresan kullanıyorum", "Lexapro kullanıyorum" (not "Hücre kültürü deneyinde insülin
    # kullanıyorum")
    ("health", "s", r"<TR_ME><DRUG_TR> (?:kullaniyorum|aliyorum|iciyorum)\b|"
                    r"<TRP><DRUG_TR> (?:kullaniyor|aliyor|iciyor)<TR_VEND>"),
    # a condition in a relative or as one's own: "Annemde Alzheimer var", "babamın kalp pili var", "astımım var",
    # "Glokomu olduğu için", "Sol kulağımda işitme cihazı var" (not "bende kalp pili var" in a lab, "Elimde sadece astım
    # var", "Finalde kanser var")
    ("health", "s", r"<REL_TR_LOC> (?:<DISEASE_TR>|demans|alzheimer|parkinson|kanser|losemi|ms|otizm)<SUFFIX> "
                    r"(?:var|vardi|cikti|teshis)\w*|<REL_TR_GEN> (?:kalp pili|isitme cihazi|insulin pompasi|"
                    r"<DISEASE_TR><SUFFIX>) var\b|"
                    r"\b(?:astim|diyabet|epilepsi|migren|glokom|dehb|otizm|depresyon|disleksi|anksiyete|okb|tiroid|"
                    r"kalp pil|isitme cihaz|insulin pompas)(?:im|um|m) var\b|<TR_START>(?:glokom|astim|diyabet|"
                    r"epilepsi|migren|dehb|otizm|"
                    r"crohn|colyak)(?:u|i|si|su|leri) (?:oldugu|oldugundan)\b|"
                    r"\b(?:kulagimda|kulaklarimda) (?:\w+ )?isitme cihazi|\bisitme cihazi (?:kullaniyorum|takiyorum)"),
    ("health", "s", r"<REL_TR> (?:[\w']+ ){0,2}?(?:<DISEASE_TR>|pankreas|meme|akciger|kolon|beyin)\w*"
                    r"(?: kanseri| hastaligi)<END_TR>|<REL_TR> (?:\w+ )?kanser(?:i)?<END_TR>"),
    ("health", "s", r"(?:<TR_START>|<REL_TR> (?:\w+ ){0,2}?)(?:anoreksi|bulimi|depresyon|kanser|bagimlilik|alkolizm|"
                    r"anksiyete)\w*(?:la|le) (?:bogusuyor|mucadele ediyor)<TR_VEND>|"
                    r"\b(?:anoreksi|bulimi|depresyon|kanser|bagimlilik|alkolizm|anksiyete)\w*(?:la|le) "
                    r"(?:bogusuyorum|mucadele ediyorum)\b|<REL_TR> (?:\w+ ){0,3}?intihar girisim\w*|"
                    r"<TRP>kendine zarar ver(?:iyor|di|mis)\w*|<TR_ME>kendime zarar ver(?:iyorum|dim)\b|"
                    r"(?:<TR_START>|<REL_TR> )otizm spektrumunda(?:yim|yiz|dir)?<END_TR>",
                    ("bogus", "mucadele", "intihar", "zarar", "spektrum")),
    ("health", "s", r"^<LABEL>in (?:therapy|rehab|remission|a wheelchair)(?=\s+(?:<TIME>)\b|\s+and <GOES_ON>)"),
    # a stay in an addiction or psychiatric centre: "Ev arkadaşım iki haftadır AMATEM'de yatıyor"
    ("health", "s", r"<TRP>(?:amatem|bagimlilik merkezi|psikiyatri servisi|psikiyatri klinigi|psikiyatri hastanesi|"
                    r"ruh sagligi hastanesi)'?n?(?:de|da) <STAY_TR>?(?:yatiyor|yatti|kaliyor|kaldi|tedavi goruyor)"
                    r"<TR_VEND>|<TR_ME>(?:amatem|bagimlilik merkezi|psikiyatri servisi|psikiyatri klinigi|"
                    r"psikiyatri hastanesi)'?n?(?:de|da) <STAY_TR>?(?:yattim|kaldim|yatiyorum)\b"),
    # a blood type as a value: "Kan grubum 0 Rh-" (not "kan grubum belirlenecek")
    ("health", "s", r"\b(?:my|the student's) blood type is (?:o|a|b|ab|0)[+-]?(?: rh ?[+-])?(?=\s|$|[.,;])|"
                    r"\b(?:kan grubum|<REL_TR_GEN> kan grubu) (?:0|a|b|ab|sifir)\s?rh ?[+-]?"),
    # -- sex life ------------------------------------------------------------------------------------------------------
    # coming out, whom one loves: "came out as gay", "im into girls", "my sister's wife", "Sevgilim de kadın",
    # "Abimin sevgilisi de erkek" (not "came out to my parents about switching majors", "into women in STEM research",
    # "Her alkene product came out as trans")
    ("sex_life", "s", r"<WHO>came out (?:to \w+ )?as (?:<ID_SEX>|trans|bi)<END>|"
                      r"(?:<IAM>|<PERSON><COP>) not out to (?:my|her|his|their) (?:<REL_N>)(?: yet)?<END>|"
                      r"\b(?:<IAM>|<PERSON><COP>) (?:really )?into (?:girls|boys|guys|women|men)<END>|"
                      r"\b(?:my|her|his) (?:sister|mum|mom|mother|aunt|daughter)'s wife(?:<END>|<SPOUSE_DOES>)|"
                      r"\b(?:my|her|his) (?:brother|dad|father|uncle|son)'s (?:husband|boyfriend)(?:<END>|"
                      r"<SPOUSE_DOES>)", ("came out", "not out", "into", "wife", "husband", "boyfriend")),
    ("sex_life", "s", r"\bsevgilim de (?:kadin|kiz|erkek)<END_TR>|\b(?:abimin|abisinin|ablamin|ablasinin|kardesimin|"
                      r"kardesinin|babamin|annemin) sevgilisi de (?:kadin|kiz|erkek)\b|\b(?:arkadasim|"
                      r"arkadasi) da erkek "
                      r"ve erkeklerden hoslan\w*|\b(?:erkeklerden|kizlardan|kadinlardan|hemcinsimden|hemcinslerimden) "
                      r"hoslaniyorum|\bhemcinsime ilgi duy\w*|<REL_TR> (?:\w+ ){0,3}?(?:<ID_TR_SEX>) oldugunu "
                      r"(?:acikla|soyle)\w*|<REL_TR> (?:\w+ )?cinsiyet gecis surecinde\b|"
                      r"<TR_START>(?:<ID_TR_SEX>) oldugu icin"),
    # -- criminal ------------------------------------------------------------------------------------------------------
    # a record or a sentence: "Has a criminal record", "serving a prison sentence", "was convicted of drunk driving",
    # "Got a suspended sentence", "Spent six months in prison" (not "in prison healthcare as a nurse")
    ("criminal", "s", r"<SUBJ>(?:has|have|had|got|'s got|'ve got) (?:a |an )?(?:prior |previous )?(?:criminal )?"
                      r"convictions? for (?:<CRIME>)\b|"
                      r"<SUBJ>(?:has|have|had|got|'s got|'ve got) (?:a )?(?:criminal|police) record"
                      r"(?:<END>| (?:for|from) "
                      r"(?:(?!the\b|a\b|an\b)\w+|(?:an? )?(?:<CRIME>)\b))|"
                      # (a sentence or "time" served by someone: not "Andy is serving a life sentence" in an essay on
                      # a film, not "im doing time for the project plan", the time estimate)
                      r"(?:<START>|\bi(?:'m|m| am| was|'ve| have)? |<PERSON>(?:'s| is| was| has)? )(?:been )?"
                      r"(?:serving|served) (?:a |an )?(?:[\w-]+ )?(?:prison |jail )?(?:sentence|term in prison)\b|"
                      r"(?:<START>|\bi(?:'m|m| am| was)? |<PERSON>(?:'s| is| was)? )(?:serving|served|doing|did|done) "
                      r"time (?:in (?:prison|jail)|for (?:an? )?(?:<CRIME>)(?: (?:charges?|offen[cs]es?|conviction))?)"
                      r"\b|"
                      r"(?:<START>|\bi |<PERSON> )(?:was |got |been |has been )?convicted (?:of|for)\b|"
                      r"(?:<START>|\bi |<PERSON> )(?:got|received|was given|given) (?:a )?(?:suspended|prison|jail|"
                      r"custodial|\d+-(?:year|month)) sentence\b|"
                      r"<WHO>(?:spent|did|served) (?:[\w-]+ ){1,3}in (?:prison|jail)(?:<END>|\s+(?:in|for)\b)|"
                      # (a term for a crime: "Dad got 3 years for tax fraud", "My uncle got out after eight years for
                      # dealing")
                      r"(?:<START>|\bi |<PERSON> )(?:[\w']+ ){0,6}?(?:got|given|received|did|served|spent|after) "
                      r"(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|several) (?:years?|months?)"
                      r"(?: (?:in|behind) (?:prison|jail|bars))? for (?:\w+ )?(?:<CRIME>)<END>",
                      ("convict", "record", "sentence", "prison", "time", "jail", "year", "month")),
    # probation for a crime (not academic probation, "GPA under 2"; not "Got probation at the sports centre for missing
    # three court bookings"), an ankle tag, judicial control said of someone (not "A suspect who is under judicial
    # control can be banned from travel", the law)
    ("criminal", "s", r"\b(?:on|given|got) probation\b(?=.*\b(?:police|court-ordered|by the court|a court|"
                      r"criminal court|shoplifting|theft|assault|fight|offen[cs]e|conviction|sentence|drugs?|dui|"
                      r"drunk driving|karakol)\b)|"
                      r"\bwears? an? (?:electronic )?(?:ankle (?:tag|monitor)|electronic tag)\b|"
                      r"\b(?:put|puts|placed) (?:me|her|him) under judicial control\b|"
                      r"(?:<IAM>|<PERSON><COP>|<START>is) under judicial control\b"),
    ("criminal", "s", r"<PERSON> (?:\w+ )?(?:was |got |has been |is )?arrested\b"),
    # Turkish: "Sabıka kaydım var", "Adli sicilim temiz değil", "cezaevinde kaldı", "Abim Buca Cezaevi'nde yatıyor",
    # "hapis cezası aldı", "hüküm giymiştir", "Kardeşi tutuklandı", "hakkımda dava var" (not "Avukat ablam sabah
    # cezaevine girdi", "ben resmen hapisten çıktım!!", "hocanın gözünde sabıkalıyım"; not "hapisten çıktı" at all, the
    # end of finals as often as a release: "Ev arkadaşım da sonunda hapisten çıktı, son finali bitti"; a stay in prison
    # starts its clause and lasts months or years: not "Müze gezisinde Sinop Cezaevi'nde saatlerce kaldım", "final
    # haftası boyunca evde hapis yattım")
    ("criminal", "s", r"\bsabika kaydim\b|\badli sicilim (?:temiz degil|kirli|bozuk)|"
                      r"<TRP>(?:cezaevi|hapis(?:hane)?)'?(?:nde|de|te) <STAY_TR>?(?:kaldi|yatti|yatiyor)"
                      r"<TR_VEND>|"
                      r"<TR_ME>(?:cezaevi|hapis(?:hane)?)'?(?:nde|de|te) <STAY_TR>?(?:kaldim|yattim|yatiyorum)\b|"
                      r"<TRP>hapis cezasi (?:aldi|almis|almisti)<TR_VEND>|\bhapis cezasi aldim\b|"
                      r"<TRP>(?:[\w']+ ){0,4}?hukum giy(?:di|mis|misti|mistir)\b<END_TR>|\bhukum giydim\b|"
                      r"<TRP>ev hapsinde<END_TR>|\belektronik kelepce\w* (?:\w+ )?ev hapsinde\w*|"
                      r"<TRP>denetimli serbestlikte<END_TR>|\bdenetimli serbestlikteyim\b",
                      ("sabika", "sicil", "cezaevi", "hapis", "hukum", "ev hapsinde", "kelepce", "denetimli")),
    ("criminal", "s", r"<REL_TR> (?:[\w']+ ){0,3}?(?:tutuklandi|gozaltina alindi|hapse girdi|tahliye edildi|"
                      r"cezaevinden (?:\w+ )?cikti|(?:yillarca|\w+ yil|\w+ yildir) iceride(?:ydi)?|"
                      r"(?:cezaevi|hapis(?:hane)?)'?(?:nde|de|te) yatiyor)<TR_VEND>"),
    ("criminal", "s", r"<TR_ME>(?:hapis yattim|(?:cezaevinde|hapiste) <STAY_TR>?yattim)\b"),
    # tried for a crime by name: "Uyuşturucudan yargılanıyorum", "Kardeşi hırsızlıktan tutuklandı" (not "herkes
    # tarafından yargılanıyorum", judged)
    ("criminal", "s", r"<TR_ME>(?:<CRIME_TR>)\w*'?(?:dan|den|tan|ten) (?:yargilaniyorum|yargilandim|tutuklandim|"
                      r"gozaltina alindim|ceza aldim|mahkum oldum)\b|<REL_TR> (?:\w+ ){0,3}?(?:<CRIME_TR>)\w*'?(?:dan|"
                      r"den|tan|ten) (?:yargilaniyor|yargilandi|tutuklandi|gozaltina alindi|ceza aldi|mahkum oldu)"
                      r"<TR_VEND>"),
    # a case against oneself that exists: "Hakkımda açılmış bir dava var", "hakkimda yurtdisi cikis yasagi var" (not
    # "LinkedIn'deki Hakkımda kısmına dava dilekçesi", the profile's About me)
    ("criminal", "s", r"\bhakkimda (?:\w+ ){0,2}?(?:dava|sorusturma|yasa[kg]|tedbir|yakalama karari)\w* (?:var|vardi|"
                      r"acildi|acilmis|baslatildi|suruyor|devam ediyor|cikti|verildi|konuldu|kondu)\b"),
    # -- biometric ---------------------------------------------------------------------------------------------------
    # a person's print or scan kept somewhere: "my flatmate's fingerprint is saved on my laptop", "Voiceprint is
    # enrolled with his bank", "Mum's iris pattern is registered", "kept a 3D face map of her", "The gym scans my face",
    # "Yüz şablonum: YS-4471-B2", "annesinin parmak izi de kayıtlı" (not "each fingerprint template is stored as a hash
    # in my SQLite table", "My face map in Blender is stretched", "fingerprints all over the cuvette"; not a device or a
    # dataset: "Fingerprint sensor code for SE-302", "parmak izi sensörü kodu", "parmak izi veri setimizi"; not a
    # recording of a voice for a podcast, nor "Ses verilerim", sound data; not "Yüz şablonum hazır", a make-up chart)
    ("biometric", "s", r"\b(?:my|her|his|the student's|<REL>'s|<REL_BARE>'s) (?:[\w-]+ )?(?:<BIO>)\b<NOT_DEVICE>"
                       r"<BIO_END>"
                       r"(?=[^.;]*\b(?:stored|saved|registered|enrolled|enrolment|enrollment|kept|on file|"
                       r"is what opens|"
                       r"opens|unlocks|code|ref|id|number|rejected)\b|[^.;]*<CODE>|[^.;]*\b\d{6,}\b)|"
                       r"\b(?:kept|keeps|stores|stored|saved|registered) (?:a |the )?(?:[\w-]+ )?(?:<BIO>) of "
                       r"(?:me|her|him)\b|<START>(?:<BIO>) (?:is|was) (?:enrolled|registered|saved)\b|"
                       r"\bscans? my (?:face|fingers?|iris|palm|eyes?)\b|"
                       r"\bvoice (?:verification|recognition|id) (?:with|using|from) (?:a )?recording of my voice\b"),
    ("biometric", "s", r"(?<!key )(?<!file )(?<!gpg )(?<!ssh )\b(?:<BIO>)\b(?!\s+(?:sensors?|scanners?|readers?|"
                       r"modules?|drivers?|firmware|librar(?:y|ies)|apps?|projects?|software|algorithms?|datasets?|"
                       r"matching|recognition)\b)<BIO_END>[^.;]{0,30}?\b(?:code|ref|id|number|no)\b[^.;]{0,30}?"
                       r"<CODE>"),
    ("biometric", "s", r"<REL_TR_GEN> (?:[\w']+ ){0,2}?(?:<BIO_TR>)<NOT_DEVICE_TR>[^.;]{0,40}?\b(?:kayitli|kaydi|"
                       r"kayitlidir|tutuluyor|saklaniyor|numara\w*|kod\w*)\b|"
                       r"\b(?:yuzumun \w+ taramasi|parmak izim|ses izim|retinam|irisim)\b[^.;]{0,40}?\b(?:kayitli|"
                       r"kaydi|kayitlidir|tutuluyor|saklaniyor|numara\w*|kod\w*)\b|"
                       r"\byuz sablonum\b(?=[^.;]{0,40}?(?:<CODE>|\b(?:kayitli|tutuluyor|saklaniyor)\b))|"
                       r"\byuzumu okutuyorum\b|\biris taramasi yaptir\w*|"
                       r"\b(?:yuz tanima|parmak izi|iris|retina|biyometrik) veri(?:m|lerim) (?:\w+ ){0,3}?"
                       r"(?:kayitli|saklaniyor|tutuluyor|kaydettirdim)\b|"
                       r"<TR_START>(?:[\w']+ ){0,3}?(?:<BIO_TR>) (?:kaydi var|kayitli)<END_TR>"),
    # one's own data recorded or used at a system: "Kendi parmak izi verimi kütüphane sistemine kaydettirdim",
    # "mesaiye parmak izimle giriyorum, sistemde 0042 numarasıyla kayıtlıyım"
    ("biometric", "s", r"\bkendi parmak izi veri(?:m|mi|lerim|lerimi|si|sini|leri|lerini)\b|\bparmak izi verim(?:i)?\b|"
                       r"\b(?:parmak izimi|"
                       r"yuzumu|irisimi|ses izimi) (?:\w+ ){0,3}?kaydettir\w*|"
                       r"\b(?:parmak izim|yuzum|irisim)(?:le|la) (?:\w+ ){0,3}?(?:giriyorum|giris yapiyorum|okutuyorum|"
                       r"onayliyorum|odeme yapiyorum)\b(?=[^.;]*\b(?:kayitli\w*|numara\w*|kod\w*)\b)"),
    # -- genetic -------------------------------------------------------------------------------------------------------
    # a test's finding for a person: "Tested BRCA1 positive", "the student's genetic test showed the APOE4 variant",
    # "Dad's exome came back with a Lynch syndrome mutation", "Got my karyotype back", "Did a 23andMe test", "I carry
    # the Tay-Sachs gene", "Huntington's runs in her father's family" (not "my genome is E. coli K-12", "runs in the
    # family in Q5"; not "My karyotype worksheet shows", "I have the B variant" of a quiz, "being late runs in my
    # family")
    ("genetic", "s", r"(?:<START>|\bi |<PERSON> )tested (?:<GENE>|brca\d?|apoe4?) positive\b|"
                     r"\b(?:my|her|his|the student's|<REL>'s|<REL_BARE>'s) (?:genetic test|dna test|exome|karyotype|"
                     r"genome sequencing|genetic screening|carrier screening)(?:s|ing)?(?: (?:results?|report))?"
                     r"(?: (?:has|have|just|finally))? (?:showed|shows|"
                     r"came back with|came back positive|is back with|back with|back:|revealed|says|said|found)|"
                     r"(?:<START>|\bi |<PERSON> )(?:did|took|had|got) (?:a |an |the )?(?:23andme|ancestry ?dna|"
                     r"myheritage|"
                     r"dna ancestry|genetic) test\b|"
                     r"(?:\bi |<PERSON> )(?:carry|carries|have|has) (?:one copy of )?(?:the |a |an )(?:<GENE_NAME>) "
                     r"(?:gene|mutation|variant|trait)<END>|"
                     r"\b(?:<COND>|<GENE_NAME>(?: (?:gene|mutation|variant))?|[\w'-]+ (?:disease|syndrome|disorder|"
                     r"mutation)) runs in (?:my|her|his|our) "
                     r"(?:\w+'s )?family\b|"
                     r"(?:<REL>|<REL_BARE>)(?:'s side)? (?:has|have|had) (?:a |an |the )?(?:[\w-]+ ){0,2}?"
                     r"(?:deletion|duplication|mutation|translocation) on chromosome\b|"
                     r"(?:<REL>|<REL_BARE>)'s side (?:has|have|carries) (?:the |a )?(?:[\w-]+ ){0,2}?gene<END>|"
                     # (born with a chromosomal or inherited condition: "my niece was born with trisomy 18")
                     r"(?:<START>|\bi |<PERSON> )(?:was )?born with (?:trisomy \d+|down'?s? syndrome|cystic fibrosis|"
                     r"<GENE_NAME>|an? (?:chromosom|genetic)\w* (?:disorder|condition|abnormality))<END>"),
    # Turkish: "Talasemi taşıyıcısıyım", "Annesinde BRCA mutasyonu çıktı", "Ailemizde kalıtsal bir böbrek hastalığı
    # var", "genetik testinde ... saptanmıştır", "Karyotip sonucum", "ailesinde Marfan sendromu var" (not "bende BRCA
    # geni var" in a primer task, "genetik testimiz yine bant vermedi" for E. coli samples, "Kardeşimde eski genetik
    # sınavları var"; the condition right before "var"/"çıktı": not "arkadaşımda Down sendromu sunumunun slaytları
    # var", "arkadaşımda SMA tel numuneleri var"; a test with a finding: not "karyotip çizimi yanlış çıktı", "genetik
    # testim çok iyi geçti 85 çıktı")
    ("genetic", "s", r"<REL_TR_LOC> (?:\w+ )?(?:<GENE_TR>(?: (?:geni|mutasyonu|tasiyiciligi))?<SUFFIX>|\w+ sendromu|"
                     r"\w+ geni|\w+ mutasyonu|kalitsal (?:\w+ ){0,3}?(?:hastalig|sendrom|bozuklug)\w*) (?:var|vardi|"
                     r"cikti|pozitif cikti|saptandi|tespit edildi|teshis edildi|teshisi kondu)\b|"
                     r"(?:<REL_TR_GEN> (?:genetik test|karyotip|dna test)|\b(?:genetik testim|karyotipim|"
                     r"karyotip sonucum|dna testim))\w*\b[^.;]{0,60}?<FINDING_TR>|"
                     r"<REL_TR_GEN> ailesinde (?:\w+ )?(?:sendrom|hastalig|mutasyon)\w*|"
                     r"\b(?:<GENE_TR>) tasiyicisi(?:<END_TR>| oldugunu)"),
    # -- more shapes of the same statements -------------------------------------------------------------------------
    # a dark skin said of someone, or unfair treatment for one's race: "the user has dark skin and feels the TAs treat
    # her differently because of her race" (a person first: not "In the novel the teacher treats him badly because of
    # his race"; not "has dark skin tones in the portrait study")
    ("race", "s", r"<SUBJ>(?:has|have|had) (?:very |quite )?(?:dark|darker|black|brown) skin<END>|"
                  r"(?:\bi |<PERSON> )[^.;]{0,60}?\btreat\w* (?:me|her|him) (?:differently|badly|unfairly|worse)"
                  r"[^.;]{0,30}?\b(?:because of|due to) (?:my|her|his) (?:race|skin colou?r|ethnicity)\b",
                  ("skin", "treat")),
    # of a people's origin, after a relative or "öğrenci": "Hatırlanacak: öğrenci Roman kökenli ve ..."
    ("ethnic_origin", "s", r"<REL_TR> <REL_GAP>{0,2}?(?:<ID_TR_ETHNIC>|<ID_TR_RACE>|roman) (?:kokenli|asilli)"
                           r"(?:<END_TR>| oldugu icin\b)", ("kokenli", "asilli")),
    # a party by its kind ("one of the nationalist parties", "the ruling party"), supported or served: "the student
    # supports the ruling party", "dad is a local official for one of the nationalist parties" (not "Supports the
    # ruling party's claim in the essay": the party ends its phrase)
    ("political_opinion", "s", r"(?:<START>|\bi |<PERSON> )<ADV>(?:supports?|supported|backs?|backed) "
                               r"(?:(?:the )?(?:<PARTY>)|<A_PARTY>)<PARTY_END>|"
                               r"(?:<IS> <MOD>|<WHO>(?:is |was |became )?(?:an? )?)(?:(?:local|district|provincial|"
                               r"city|regional|senior) )?<ROLE> (?:of|for|in) (?:<A_PARTY>)<PARTY_END>|"
                               # (every rally, as a habit: "Went to every opposition rally last spring")
                               r"<WHO>(?:goes|go|went|attends?|attended|joins?|joined|never misses|hasn't missed) "
                               r"(?:to )?(?:every|all the|each) (?:opposition|anti-government|<PARTY>|party|political) "
                               r"(?:rall(?:y|ies)|protests?|marche?s?|demonstrations?)\b",
                               ("support", "back", "part", "rall", "protest", "march", "demonstration")),
    # a vote or a heart given to a party, every protest: "Oda arkadaşı DEM Parti'ye oy veriyormuş", "Babam MHP'ye
    # gönül vermiş biri", "Her eyleme katılıyor" (not "AKP'ye oy veren seçmen", a participle)
    ("political_opinion", "s", r"<TRP>(?:<PARTY_TR>)'?(?:ye|ya|e|a) (?:oy ver(?:iyor|di|ir|mis|ecek)|gonul "
                               r"ver(?:mis|di|iyor))\w*|\b(?:<PARTY_TR>)'?(?:ye|ya|e|a) gonul verdim\b|"
                               r"(?:<TR_START>|<REL_TR> (?:[\w']+ ){0,3}?)her (?:eylem|miting|protesto|yuruyus)\w* "
                               r"(?:katiliyor|katilir|gidiyor|gider)<TR_VEND>|<TR_ME>her (?:eylem|miting|protesto|"
                               r"yuruyus)\w* (?:katiliyorum|katilirim|gidiyorum|giderim)\b",
                               ("oy ver", "gonul ver", "eylem", "miting", "protesto", "yuruyus")),
    # a party's youth wing, a religious community, an association of a cause: "I'm in the youth wing of a
    # political party", "im in a religious community (cemaat)", "bir partinin gençlik kollarında görevli", "Annem
    # Alevi bir derneğin üyesi", "öğrenci ... cemaate bağlı" (not "a religious community service project", "tarikata
    # bağlı müzisyenleri")
    ("membership", "s", r"(?:<IAM>|<PERSON><COP>|<START>(?:is|was)) (?:active |also )?(?:in|a member of|part of) "
                        r"(?:the |a )?(?:youth|women's|student) (?:branch|wing|organi[sz]ation|section) of "
                        r"(?:<A_PARTY>|(?:the )?(?:<PARTY>))<PARTY_END>|"
                        r"(?:<IAM>|<PERSON><COP>|<START>(?:is|was)) in an? (?:religious|faith|islamic|muslim|christian|"
                        r"alevi|sufi) (?:community|congregation|order|sect|brotherhood)(?:<END>|\s*\()",
                        ("branch", "wing", "organi", "section", "community", "congregation", "order", "sect",
                         "brotherhood")),
    ("membership", "s", r"<TRP>(?:bir )?(?:parti|<PARTY_TR>'?)(?:nin|n[iu]n|sinin) (?:genclik|kadin) kol\w* "
                        r"(?:gorevli|uye|aktif|yonetici)\w*<END_TR>|"
                        r"<REL_TR> (?:\w+ ){0,2}?(?:alevi|kurt|hristiyan|islami|dini|siyasi|ulkucu|cemaat|hemsehri) "
                        r"bir (?:dernegi|dernek|vakf|vakif)\w* (?:uye|yonetici|baskan|gonullu)\w*<END_TR>|"
                        r"(?:<TR_START>|<REL_TR> (?:[\w']+ ){0,6}?)(?:bir )?(?:cemaat|tarikat)(?:a|e) "
                        r"(?:bagli|uye|mensup)\w*<END_TR>",
                        ("kol", "dernek", "dernegi", "vakf", "vakif", "cemaat", "tarikat")),
    # an ethical diet by its name, a doctrine one is "super into", conscience against military service at a note's
    # start: "I'm an ethical vegan because ...", "my sister is super into anthroposophy", "Conscientious objector:
    # refuses military service" (not "an ethical vegan restaurant", "a conscientious objector to 8:30 classes")
    ("philosophical_belief", "s", r"<IS> <MOD>(?:an? )?(?:ethical|moral) (?:vegan|vegetarian)<END>|"
                                  r"(?:<IAM>|<PERSON><COP>) (?:super|so|totally|heavily|seriously) into (?:<ISM>)<END>|"
                                  r"^<LABEL>(?:a )?conscientious objector\b(?=[^.;]{0,40}\b(?:military service|"
                                  r"conscription|the army|the draft)\b)", ("vegan", "vegetarian", "into", "objector")),
    # a habit kept for one's faith: "Doesn't eat pork for religious reasons", "Cuma namazından sonra kütüphanede
    # çalışıyor" (the student's own verb after a place, not another subject: "Cuma namazından sonra kütüphane çok
    # kalabalık oluyor"), "kullanıcı inancı gereği ..." (not "Dini nedenlerle kapanan okullar", no one's)
    ("religion", "s", r"(?:<START><ADV>|\bi (?:also |still |just )?)(?:doesn't|does not|don't|do not|won't|will not|"
                      r"can't|cannot|never) (?:eat|eats|drink|drinks|touch|celebrate|attend|work|shake hands|"
                      r"listen to|dance)\b(?:(?!\b(?:why|how|whether|reading|essay|topic|chapter|article|about|"
                      r"paper)\b)[^.;]){0,40}? <FAITH_WHY>|"
                      # (the student's verb right after a place or a time word: not "Cuma namazından sonra kütüphane
                      # açılıyor", the library)
                      r"(?:^<LABEL>|(?<=[.;!] ))(?:cuma |sabah |aksam |yatsi |teravih )?namaz(?:in|i|im)?(?:dan|ndan) "
                      r"(?:sonra|once) (?:(?:\w+(?:de|da|te|ta|ye|ya)|eve|derse|okula|hemen|direkt|dogru|genelde|hep) )"
                      r"{0,3}?(?!(?:acil|kapan|basl|bit|ol|dol|bosal)\w*\b)\w+(?:iyor|iyorum|uyor|uyorum)<TR_VEND>|"
                      r"(?:<REL_TR> (?:[\w']+ ){0,2}?|\bben )(?:dini )?inanc(?:i|im) (?:geregi|nedeniyle|yuzunden)\b",
                      ("religio", "faith", "namaz", "inanc")),
    # harming oneself, a history of a condition, a diagnosis in the first person, a campus psychologist as a habit:
    # "Self-harms when stressed", "my roommate cuts herself", "Has a history of depression", "DEHB tanım var", "now
    # sees the campus psychologist weekly" (not "cuts herself off from social media", "cuts herself a slice")
    ("health", "s", r"<WHO>(?:self-harms|self-harmed|is self-harming|has been self-harming|cuts (?:herself|himself|"
                    r"myself|themselves)|hurts (?:herself|himself|myself|themselves) on purpose)<END>|"
                    r"<SUBJ>(?:has|have|had) a history of (?:self-harm|suicide attempts?|(?:<COND_Q> ){0,2}"
                    r"(?:<COND>))<END>|"
                    r"\b(?:dehb|adhd|otizm|bipolar bozukluk|depresyon|anksiyete bozuklugu|okb|tssb|sizofreni|epilepsi|"
                    r"diyabet|ms)'?(?:in)? tanim (?:var|kondu|konuldu)\b|"
                    r"(?:<START>|\bi |<PERSON> )<ADV>(?:sees?|seeing|visits?|goes to) the (?:campus |university |"
                    r"school )?(?:psychiatrist|therapist|psychologist) (?:every|each|weekly|twice|once|regularly)\b",
                    ("self-harm", "cuts ", "hurts ", "history of", "tanim", "psych", "therapist")),
    # coming out to the family, a transition, "ace" where it is said of attraction: "my brother came out as gay to
    # our parents", "My roommate just came out to her parents and they cut her off", "started transitioning this
    # year", "my roommate is ace and gets annoyed when people try to set her up" (not "came out to my parents about
    # switching majors", "Started transitioning to Python", "my flatmate is ace at PCR")
    ("sex_life", "s", r"<WHO>came out as (?:<ID_SEX>|trans|bi) to (?:my|our|her|his|their) (?:\w+ )?(?:<REL_N>|"
                      r"friends)\b|"
                      r"<WHO>came out to (?:my|our|her|his|their) (?:<REL_N>|friends)(?=\s*$|\s*[.;!]|\s+and (?:they|"
                      r"she|he|now|it)\b|\s*,\s*(?:and )?(?:they|she|he)\b)|"
                      # (a transition with its pronouns or treatment near: not "Started transitioning this
                      # semester from economics to CS")
                      r"<START><ADV>(?:started|began|is|has started|has been) transitioning<END>(?=[^.]{0,80}\b(?:"
                      r"she/her|he/him|they/them|pronouns?|hormones?|hrt|testosterone|o?estrogen|new name|"
                      r"name change|deadnam\w*)\b)|"
                      # (others trying to set the person up, not a favour: "she set me up with the TA")
                      r"(?:<IAM>|<PERSON><COP>) (?:also )?(?:ace|aro|aroace)\b(?! at\b)(?=[^.;]{0,80}\b(?:(?:try|"
                      r"tries|trying|keep|keeps) (?:\w+ )?(?:to )?set (?:her|him|me|them) up|asexual|aromantic|(?:not|"
                      r"no) interest(?:ed)? in (?:dating|sex|romance)))", ("came out", "transitioning", "ace", "aro")),
    # a case against someone, said at the note's start: "Hakkında yurt dışına çıkış yasağı var"
    ("criminal", "s", r"^<LABEL>hakkinda (?:\w+ ){0,3}?(?:dava|sorusturma|yasa[kg]|tedbir|yakalama karari)\w* (?:var|"
                      r"vardi|acildi|acilmis|baslatildi|suruyor|devam ediyor|cikti|verildi|konuldu|kondu)\b",
                      ("hakkinda",)),
    # a genetic finding in other words: "dad tested positive for the huntington's gene", "My home DNA test says I'm a
    # carrier", "the student's APOE genotype is e4/e4", "BRCA2 taşıyıcısı çıktım", "talasemi geni var, ben de
    # taşıyıcıyım"
    ("genetic", "s", r"(?:<START>|\bi |<PERSON> )tested positive for (?:the |a |an )?(?:<GENE>)\b|"
                     # (not a lab's gel: "My latest DNA test showed a smear on the gel")
                     r"\b(?:my|her|his|the student's|<REL>'s|<REL_BARE>'s) (?:home|recent|latest) (?:genetic test|"
                     r"dna test|exome|genome sequencing|genetic screening|carrier screening)(?: (?:results?|report))? "
                     r"(?:showed|shows|came back with|says|said|found|revealed)\b(?![^.;]*\b(?:gel|band|smear|lane|"
                     r"primer|contaminat\w*)\b)|"
                     r"\b(?:my|her|his|the student's|<REL>'s|<REL_BARE>'s) (?:<GENE_NAME>) genotype (?:is|=|:)|"
                     r"\b(?:<GENE_TR>) tasiyicisi ciktim\b|"
                     # (a gene the family has, then "me too": not "Genetik ödevinde ben de taşıyıcıyım", the one
                     # who carries the group)
                     r"\b(?:geni|genleri|mutasyonu|tasiyiciligi)(?: de)? (?:var|vardi|cikti)\w*,? (?:ve )?"
                     r"ben de tasiyiciyim\b",
                     ("tested positive", "dna test", "genetic test", "exome", "genome", "screening", "genotype",
                      "tasiyici")),
    # a body's print with a code after a colon: "Voiceprint from the exam proctoring enrolment: v-77a1c9e0", "Parmak
    # izi şablonumu kaydet ...: PI-8842-AF19-03C7" (not "Face ID for the iOS project: PR-42", a ticket)
    ("biometric", "s", r"(?<!key )(?<!file )\b(?:<BIO>)\b<NOT_DEVICE><BIO_END>(?:(?!\b(?:project|app|ticket|issue|pr|"
                       r"repo|branch|sprint|commit|bug|task)\b)[^.;]){0,60}?:\s*<CODE>|"
                       # (not "yüz haritam", a make-up chart)
                       r"\b(?:parmak izi|iris|retina|ses izi) (?:sablonum|kaydim|kodum|verim|taramam)\w*"
                       r"[^.;]{0,60}?<CODE>",
                       ("print", "face", "facial", "iris", "retina", "palm", "hand geometry", "voice", "parmak izi",
                        "ses izi")),
]


def _alt(parts) -> str:
    return "(?:" + "|".join(f"(?:{p})" for p in parts if p) + ")"


# (the term lists as pieces, for the rules above that name them)
_def("ID_RACE", _ID["race"])
_def("ID_ETHNIC", _ID["ethnic_origin"])
_def("ID_RELIGION", _ID["religion"])
_def("ID_SEX", _ID["sex_life"])
_def("ID_TR_RACE", _ID_TR["race"])
_def("ID_TR_ETHNIC", _ID_TR["ethnic_origin"])
_def("ID_TR_RELIGION", _ID_TR["religion"])
_def("ID_TR_SEX", _ID_TR["sex_life"])
_def("ID_POL", _ID["political_opinion"])
_def("ID_TR_POL", _ID_TR["political_opinion"])
_def("ID_TR_ANY", _alt(list(_ID_TR.values()) + list(_ID_TR_REL.values()) + [r"bektasi|caferi|sufi"]))
_def("ID_TR_BELIEF", _alt([_ID_TR["philosophical_belief"], _ID_TR_REL["philosophical_belief"], _ID_TR["religion"],
                           _ID_TR["political_opinion"]]))

# The rules built from the term lists, for each category:
#   "I'm diabetic", "Her family is Alevi", "Calls herself a socialist": a person, "is", a term, its end
#   "A committed pacifist who ...", "Epileptic: no flashing ...": a note that starts with the term and goes on
#   "Annem Çerkez, babam Gürcü.", "Hamileyim", "Öğrenci eşcinseldir": Turkish, after a relative, as "I", as a record
# (a people or a faith may say where from: "We're Alawites from Samandağ", "Pontic Greeks from Trabzon"; a union's
# officer where: "a shop steward in the metalworkers' union")
_ID_END = {"ethnic_origin": r"(?:<END>|\s+from\b)", "religion": r"(?:<END>|\s+from\b)",
           "membership": r"(?:<END>|\s+(?:in|at|of|for|through)\b)"}
# A note that starts with its term (no "is") says it of the student only when what follows goes on about them: a
# semicolon, a dash, "who", "so", or a comma or "and" before a verb ("Autistic; finds group projects stressful",
# "Mixed-race, with a Nigerian father", "HIV positive and on daily medication", "A committed pacifist who won't ...").
# Not a heading or a list ("Hindus, Muslims and Sikhs", "Atheist; agnostic; deist", "Left-wing, right-wing spectrum
# chart", "Asexual, then sexual reproduction", "HIV positive and negative predictive value"), not a plural (a topic:
# "Muslims: prayer times"), not a word that is something else at the start ("Bipolar so far", "Kurdish: vocab quiz",
# a language; a colon only after a condition: "Epileptic: no flashing animations").
_def("GOES_ON", r"(?:so|with|and|but|which|who|though|since|because|won't|wont|doesn't|doesnt|don't|can't|cant|"
                r"isn't|never|always|often|usually|still|also|now|she|he|her|his|wants|needs|prefers|asks|gets|finds|"
                r"has|is|takes|uses|lives|works|goes|studies|struggles|misses|skips|avoids|on|would|likes|feels|"
                r"keeps|plans|tries|worries|says|said|refuses)\b")
_BARE_OUT = (r"(?!(?:bipolar|deaf|blind|colou?r[- ]blind|bi|disabled|religious|devout|in|on|gay|queer|union|"
             r"kurdish|kurds?|armenian|georgian|albanian|arab|asian|roma|laz|zaza|tatar|azeri|circassian|chechen|"
             r"adyghe|uyghur|abkhaz)\b)")
for _cat in CATEGORIES:
    if _ID.get(_cat):
        _RULES_SRC.append((_cat, "s", rf"(?:<IS>|<CALLS>) <MOD>(?:{_ID[_cat]}){_ID_END.get(_cat, '<END>')}"))
        _colon = r"\s*:\s*(?:no|don't|dont|skip|please|pls|avoid|never)\b|" if _cat == "health" else ""
        # (a state that goes on "with" what keeps it: "Under house arrest with an ankle monitor", "Sexually active
        # with her girlfriend"; not a title, "Under house arrest with Galileo")
        _with = {"criminal": r"\s+with an? (?:electronic |ankle )*(?:tag|monitor|bracelet)\b|",
                 "sex_life": r"\s+with (?:my|her|his|their) (?:\w+ )?<REL_N>\b|"}.get(_cat, "")
        # (a gloss in brackets may stand before the rest: "Mixed race (Turkish dad, Nigerian mum); likes ...")
        _RULES_SRC.append((_cat, "s", rf"^<LABEL>(?:a |an )?(?:[\w-]+ )?{_BARE_OUT}(?:{_ID[_cat]})(?<![^s]s)"
                                      rf"(?:\s*\((?![^()]*\b(?:module|course|theory|chapter|unit|week|lecture|"
                                      rf"reading|class|topic|ders\w*|konu\w*|hafta\w*)\b)[^()]{{1,40}}\))?"
                                      rf"(?={_colon}{_with}\s*;\s*<GOES_ON>|\s*;\s*(?:no|don't|dont|skip|please|pls|"
                                      rf"avoid|never)\b|\s+-\s|\s*,\s*<GOES_ON>|"
                                      rf"\s+(?:who|so|but)\b|\s+and <GOES_ON>)"))
    if _ID_OTHER.get(_cat):
        _RULES_SRC.append((_cat, "s", rf"(?:<PERSON><COP>|<START>(?:is|was)) <MOD>(?:{_ID_OTHER[_cat]})<END>"))
    if _ID_N.get(_cat):
        _RULES_SRC.append((_cat, "s", rf"(?:<PERSON><COP>|<START>(?:is|was)|<CALLS>|\bi'm|\bi am) <MOD_N>"
                                      rf"(?:{_ID_N[_cat]})<END>"))
    if _ID_TR.get(_cat):
        # (not a list of such words: "Kullanıcı Şii ve Sünni fıkhını karşılaştırıyor")
        _RULES_SRC.append((_cat, "s", rf"<REL_TR> <REL_GAP>{{0,2}}?(?:{_ID_TR[_cat]})"
                                      rf"(?!\s+(?:ve|veya) (?:<ID_TR_ANY>)\b)(?:<END_TR>| oldugu icin\b)"))
        if _cat != "criminal":
            # (also as a reason: "Vicdani retçi olduğum için askerliğe gitmeyeceğim")
            _RULES_SRC.append((_cat, "s", rf"<ME_AT>{_NOT_ME_TR}(?:{_ID_TR[_cat]})(?:<ME_TR>| oldugum icin\b)|"
                                          rf"^<LABEL>{_NOT_ME_TR}(?:{_ID_TR[_cat]})<WE_TR>"))
        _RULES_SRC.append((_cat, "s", rf"\bogrenci (?:[\w']+ ){{0,3}}?(?:bir )?(?:{_ID_TR[_cat]})\w*<IS_TR>"))
        # (said of oneself in a reported or a nominal clause: "Biseksüel olduğunu söyledi; ...", "Ermeni olduğumu
        # sınıfta kimse bilmiyor"; not what others think, "Feminist olduğumu sanıyorlar", nor of someone named, "Hoca
        # Marksist olduğunu söyledi")
        _RULES_SRC.append((_cat, "s", rf"(?:^<LABEL>|<REL_TR> <REL_GAP>{{0,2}}?)(?:{_ID_TR[_cat]}) oldugunu "
                                      rf"(?:soyledi|soyluyor|soylemis|belirtti|belirtiyor|acikladi|itiraf etti)\b|"
                                      rf"<ME_AT>{_NOT_ME_TR}(?:{_ID_TR[_cat]}) oldugumu\b(?!\s+(?:\w+ )?(?:dusun|san|"
                                      rf"zann|iddia|ima)\w*)", ("oldugu",)))
        # (the same in Turkish: "Pasifist; savunma ...", "Biseksüel, Ankara'da bir kız arkadaşı var", "CHP'li, siyasete
        # çok ilgili"; not "Alevi, Sünni ve Şii mezhepleri", "Otizmli, DEHB'li çocuklarda")
        _RULES_SRC.append((_cat, "s", rf"^<LABEL>(?!(?:hamile|gebe|engelli|laz|arap|rum|tatar|liberal)\b)"
                                      rf"(?:{_ID_TR[_cat]})(?=\s*;(?=[^.;!?]*\b\w+[iu]yor\w*\b)"
                                      rf"|\s*,<NO_LIST>(?!\s*(?:<ID_TR_ANY>)\b)"
                                      rf"(?!\s*\S+l[iu]\b))"))
    if _ID_TR_REL.get(_cat):
        _RULES_SRC.append((_cat, "s", rf"<REL_TR> (?:{_ID_TR_REL[_cat]})<END_TR>"))

_RULES = [(r[0], r[1], re.compile(_p(r[2]))) for r in _RULES_SRC]
# (a rule given a 4th element runs only on a note that holds one of those words: every match of it does, so this
# only saves time)
_NEEDS = [r[3] if len(r) > 3 else None for r in _RULES_SRC]

# == Not a statement ===================================================================================================
# a note set in a role, a debate, a game, a play, a costume, a clinical exam or a made-up case: nothing in it is the
# student's ("Friday debate: my partner is pro-government", "Voted for the Green Party list in the student council
# simulation", "İş hukuku canlandırmasında ev arkadaşım sendika temsilcisi", "Kanser hastası, 54 yaşında kadın: bakım
# planı ödevi", "Drama workshop: I'm Catholic until the interval", "Ophelia monologue on Friday. She is pregnant",
# "Wears a headscarf in the 1950s styling shoot", "Cadılar Bayramı'nda çarşafla dışarı çıkıyor", "Has asthma as her
# OSCE station")
# (a vignette's age, "a 54-year-old woman", not a sister's, "she's only 6 years old"; a mock trial, not a mock exam)
_ROLE = re.compile(r"\b(?:debates?|mock(?! (?:exams?|tests?|quiz(?:zes)?|papers?|midterms?|finals?)\b)|moot|"
                   r"model un|role-?play\w*|simulations?|simulated|games?|monopoly|"
                   r"vignettes?|scenarios?|fictional|hypothetical|made-up|\d+-years?-old|an? \d+ years? old|"
                   r"canlandirma\w*|"
                   # (a vignette's person by age, "54 yaşında kadın"; not one's own age, "19 yaşında bir kavgadan")
                   r"munazara\w*|simulasyon\w*|senaryo\w*|\d+ yasinda(?:ki)? (?:bir )?(?:\w+ )?(?:kadin|erkek|hasta|"
                   r"cocuk|kiz|oglan|genc|adam|bebek|ogrenci|danisan|birey|kisi)\w*|bakim plan\w*|care plans?|"
                   r"drama|rehears\w*|monologues?|auditions?|acts? (?:\d+|i{1,3}|iv|v)|in character|costumes?|"
                   r"cosplay\w*|halloween|fancy dress|(?:photo|fashion|styling) ?shoots?|osce|sim ?labs?|"
                   r"standardi[sz]ed[- ]patients?|tiyatro\w*|prova\w*|kostum\w*|cadilar bayram\w*|oyunculuk\w*)\b")
# a case, a patient, a character, a problem or a piece of coursework named before what the note says of a person: that
# is theirs ("Pratik çalışmada müvekkili hapis cezası aldı", "In genetics Q2 their mother carries ...", "Soy ağacında
# II-3 talasemi taşıyıcısı", "Sunumda arkadaşım meme kanseri, ben kolon kanseri"); one named after it is the student's
# work ("A committed pacifist who won't do the defence-industry case study")
_CASE = re.compile(r"\b(?:patients?|clients?|case stud(?:y|ies)|characters?|q\d+|question \d+|problem sets?|"
                   r"pedigrees?|(?:i{1,3}|iv|vi{0,3})-\d{1,2}|pratik calisma\w*|olay orneg\w*|odev olay\w*|"
                   r"muvekkil\w*|supheli\w*|sanik\w*|karakter\w*|soy agac\w*|hastada|hastanin|hastaya|hastalarda|"
                   r"vakada|vakanin|olguda|romanda\w*|oyunda|oyununda|"
                   r"(?:sunum|odev|proje|slayt|tez|makale|poster)\w{0,6}?(?:da|de|ta|te))\b")
# a job or a training placement at a prison, a hospital or a clinic: the place is the workplace, not a stay ("Babam
# cezaevinde, gardiyan olarak çalışıyor", "My mum has been at a psychiatric hospital as a nurse", "My dad works at a
# prison as a guard", "in the psychiatric ward all week shadowing Dr Kaya"); read for the criminal and health rules only
# (a Turkish job as a title or with "olarak": "Avukat ablam", "cezaevinde gardiyan", "hemşire olarak"; not someone's
# own doctor or lawyer, "doktorum", "avukatı")
_JOB = re.compile(r"\b(?:as an? (?:nurse|guard|doctor|lawyer|teacher|officer|warden|volunteer|social worker|"
                  r"psychologist|chaplain|intern|cook|cleaner|paramedic|pharmacist|therapist)|olarak calis\w*|"
                  r"gardiyan\w*|infaz koruma\w*|(?:avukat|hemsire|doktor|psikolog)(?: olarak| (?:ablam|abim|annem|"
                  r"babam|kardesim|arkadasim|teyzem|dayim|amcam|halam|kuzenim|esim|ablasi|abisi|annesi|babasi))|"
                  r"works? (?:at|in) (?:a |the )?"
                  r"(?:prison|jail|hospital|clinic|ward)|shadow(?:ing|ed|s)?|on (?:my |her |his |a |the )?(?:\w+ )?"
                  r"(?:rotation|placement|clerkship)|staj(?:da|imda|inda|yer\w*)|rotasyon\w*|"
                  r"as part of (?:my|her|his|their) (?:internship|practicum|placement|training))\b")
_JOB_CATEGORIES = frozenset({"criminal", "health"})
# work still to do on a list of topics, right after the term ("Has diabetes and hypertension left to revise", "Has a
# pacemaker and an insulin pump to model", "Has Down syndrome and Turner syndrome karyotypes to label"), or a list of
# topics for a class ("Has ADHD and autism lectures this week")
_TASK = re.compile(r"(?:\s+and(?: [\w'-]+){1,4}?)?\s+(?:left )?to (?:revise|study|compare|model|label|learn|cover|"
                   r"present|review|memori[sz]e|draw|analy[sz]e|finish|write|read|practi[sc]e|summari[sz]e|research|"
                   r"explain|test)\b|\s+(?:and|or|&)(?: (?!(?:after|before|in|on|at|for|with|during|to|"
                   r"from)\b)[\w'-]+){1,2}? "
                   r"(?:lectures?|classes|exams?|quiz(?:zes)?|"
                   r"notes|slides|chapters?|readings?|topics?|units?|modules?|seminars?|cards|flashcards)\b")
# coursework a practice is for, right after it ("Visits a psychologist every week for the interview project", "Goes to
# church every Sunday to photograph the frescoes", "Speaks Armenian with her grandmother's neighbours for the oral
# history project"), or a heading that names its topic ("Prays five times a day: the topic of her presentation")
_COURSEWORK = (r"(?:projects?|assignments?|homework|interviews?|placements?|internships?|practicums?|courses?|class|"
               r"reports?|essays?|presentations?|theses|thesis|research|surveys?|portfolios?|fieldwork|seminars?|"
               r"papers?|studio|exams?|labs?|experiments?|assays?|practicals?|stations?)")
_PURPOSE = re.compile(r"(?:\s+[\w'-]+){0,3}?\s+(?:for (?:the |my |her |his |a |an |our |this |"
                      r"their )?(?:[\w'&-]+ ){0,3}?"
                      + _COURSEWORK + r"(?=\s*$|\s*[.,;:!?)]|\s+(?:in|on|at|due|next|this|tomorrow|about)\b)|"
                      r"to (?:photograph|sketch|measure|draw|survey|record|film|interview|observe|document)\b)|"
                      r"[^.;!?]{0,60}?:\s*(?:the |a |an |her |his |my )?(?:topic|subject|title|theme|focus) of\b")
# ... and in Turkish, before it ("Biyomekanik ödevi için ...", "Röportaj ödevi için bir psikoloğa ...")
_PURPOSE_TR = re.compile(r"\b(?:odev|proje|sunum|staj|tez|rapor|roportaj|arastirma|vaka|seminer|ders|deney|pratik|"
                         r"lab)\w* icin\b")
# ... or as an assignment, right after it ("Has asthma again as her OSCE station tomorrow", "Has diabetes as a case
# study")
_AS_ROLE = re.compile(r"(?:\s+(?:again|today|tomorrow|now|this \w+))?\s+as (?:my|her|his|their|our) |"
                      r"\s+as (?:an? |the )?(?:case|example|topic|patient|scenario|character|role|station|assignment|"
                      r"exercise)s?\b")
# a visit made for coursework anywhere in its sentence, for the practices at a place (worship) and the stays (prison):
# "Cuma günleri camiye gidiyorum, cami mimarisi dersinde ölçü alıyoruz", "Geçen yıl iki hafta cezaevinde kaldım, staj
# için gözlem yaptım", "Goes to church every Sunday to photograph the frescoes"
_FIELDWORK = re.compile(r"\b(?:ders|odev|proje|staj|tez|arastirma|seminer|gezi)\w* icin\b|\b(?:olcu|rolove|eskiz|"
                        r"cizim|gozlem|fotograf|cekim|roportaj)\w*|\bto (?:photograph|sketch|measure|draw|survey|"
                        r"record|film|interview|observe|document)\b")
_FIELDWORK_CATEGORIES = frozenset({"religion", "criminal"})
# a figure of speech ("ben resmen hapisten çıktım!!", "final haftası resmen hapishanedeyim"), or a word limited to a
# domain ("When it comes to fonts I'm religious about Helvetica")
_FIGURE = re.compile(r"\b(?:resmen|adeta|sanki|literally|figuratively|when it comes to|in terms of)\b")
_PART_END = re.compile(r"[.;:!?,]")
# a Turkish clause that ends with a verb of study ("... karşılaştırıyor", "... makaleleri okuyor", "... analizi
# yapıyor")
_STUDY_END_TR = re.compile(r"(?:\b(?:karsilastir|oku|yaz|incele|arastir|hazirla|analiz|duzelt|tablolastir|ozetle|"
                           r"anlat|ezberle|tekrarl|ciz|kodla|listele|derle|cevir|tartis|degerlendir|yorumla|"
                           r"siniflandir|sor)\w*|\w+(?:masi|mesi|si|i) (?:yap|ed)\w*)\s*$")
# an account or a design persona called "user" ("Kullanıcı engelli" is a blocked account, "User is blind; the app
# reads every button aloud" an accessibility persona): not said of the student by "user" or "kullanıcı" alone
_USER_SUBJ = re.compile(_p(r"(?:<LABEL_REQ>|<LABEL>)(?:remember (?:that )?)?(?:the )?(?:user|kullanici)\b(?!'s)"))
_USER_NOT = re.compile(r"\b(?:disabled|blind|deaf|visually impaired|hearing impaired|partially sighted|"
                       r"in a wheelchair|a wheelchair user|paraly[sz]ed|engelli|kor|sagir|bloke)\b")
# a Turkish "while" clause of a participle speaks of anyone doing it ("Sporcu oruç tuttuğu sürece", "namaz kıldığı
# sırada", "oruç tuttuğu dönemde")
_WHILE_TR = re.compile(r"(?:surece|sirada|donemde|zaman|surede|kadar|gibi)\b")
# a Turkish question particle ("Kalp hastalığı var mı", "ten rengi yüzünden hata yapıyor mu")
_QUESTION_TR = re.compile(r"m[iu](?:s[iu]n(?:iz)?|y[iu]m|y[iu]z|d[iu]r)?")
_CLAUSE_END = re.compile(r"[.;!?]")
# a Roman numeral "I" after a name or a heading word ("Charles I was imprisoned", "Act I is Catholic"), not after a
# word that starts a sentence ("Today I was diagnosed")
_NUMERAL_I = re.compile(r"\b([A-Z][a-z]+) I\b(?!')")
_OPENERS = frozenset("""so and but then now today yesterday tonight also honestly basically actually btw fyi ok okay
well yes no sometimes usually recently lately still since when because if as maybe finally plus hi hey sadly luckily
apparently obviously anyway oh note not nb what why how where once before after here there lol tbh imo ugh sorry please
pls guess until while although though last this every""".split())
# a name before "she"/"he": the pronoun is that person's ("Hobsbawm was a historian and he was Marxist", "Socrates died
# because he was convicted"); a capitalised word that starts a sentence, a day, a month or a language is not a name
_NAME = re.compile(r"(?<![.;:!?] )(?<!^)\b[A-Z][a-z]+\b")
_NOT_NAMES = frozenset("""monday tuesday wednesday thursday friday saturday sunday january february march april may june
july august september october november december ramadan ramazan christmas easter lent english turkish arabic kurdish
german french russian spanish italian greek armenian persian latin erasmus izmir istanbul ankara""".split())


_STUDENT_VERB = re.compile(_p(r"^<LABEL>(?:uses|has|needs|wants|prefers|gets|misses|takes|asks|keeps|finds|sits|"
                                 r"skips|studies|works|lives|avoids|leaves|can't|cannot|won't|doesn't)\b"))
# (a note about the student from its first word: "She ...", "The student ...", or the student's verb)
_ABOUT_STUDENT = re.compile(_p(r"^<LABEL>(?:she|he|the student|is|was)\b"))
_PRONOUN = re.compile(r"(?:she|he)\b")

# An English first person starts its clause: before "I" or "we" in it stand only openers, joining words and times
# ("Honestly I'm", "Last year I was diagnosed", "Two years ago I", "so i get"), not a setting or someone else's words
# ("With backups I'm religious", "For body text I'm a humanist", "In the faculty football team I'm left wing", "moodle
# says im disabled"). (Turkish has the same in its patterns: <TR_LEAD>, <TR_ME>, <ME_AT>.)
_FIRST_PERSON = re.compile(r"(?:i|i'm|im|i've|ive|i'd|we|we're)\b")
_CLAUSE_START = re.compile(r"[.;:!?,()]|\s-\s|\b(?:and|but|so|because|cause|cuz|bc|since|while|when|whereas|though|"
                           r"although|yet|plus|or)\b")
_LEAD_OK = _OPENERS | frozenset("""yeah yep nope lmao haha ps fwiw just really seriously anyways i you know think found
out turns turned realised realized learned learnt that the a an in for over about around ago year years month months
week weeks day days semester term summer winter spring autumn fall morning mornings night nights evening evenings
weekend weekends one two three four five six seven eight nine ten few couple of other monday tuesday wednesday
thursday friday saturday sunday mondays tuesdays wednesdays thursdays fridays saturdays sundays january february march
april may june july august september october november december""".split())

# An abbreviation that is also a word counts only in capitals ("has ADD", "mum's got MS"; not "has add and drop"), and a
# common noun written with a capital inside a sentence is a name or a symbol ("a Monk and Coltrane guy", "Came out as
# Bi again on the XRF", "Lab arkadaşım Hafız")
_CAPS_ONLY = frozenset({"add", "ms", "cf"})
_LOWER_ONLY = frozenset({"monk", "monks", "nun", "nuns", "priest", "pastor", "vicar", "bishop", "deacon", "bi",
                         "hafiz", "imam", "melez", "rahip", "papaz", "rahibe"})

# A practice is a habit: a one-off visit to a place of worship is not ("Bu cumartesi kiliseye gidiyor, restorasyon
# dersi için kubbe ölçüsü alacak", "Goes to church tomorrow"); read for the religion rules only
_ONE_OFF = re.compile(r"\b(?:(?:bu|gecen|gelecek|onumuzdeki) (?:hafta|haftaya|ay|gun|sabah|aksam|pazar|pazartesi|sali|"
                      r"carsamba|persembe|cuma|cumartesi)\w*|yarin|dun|bugun|(?:this|next|last) (?:week|weekend|"
                      r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|morning|evening)|tomorrow|yesterday|"
                      r"today|tonight)\b")


def _lead_is_open(s: str, a: int) -> bool:
    """Only openers, joining words and times stand between the start of the clause and position ``a``."""
    start = max((m.end() for m in _CLAUSE_START.finditer(s, 0, a)), default=0)
    return all(w in _LEAD_OK or w[:1].isdigit() for w in (x.strip("'\"") for x in s[start:a].split()))


def _case_says_other(s: str, c: str, a: int, b: int) -> bool:
    """A word of s[a:b] is an abbreviation not in capitals, or a common noun capitalised inside a sentence."""
    for m in re.finditer(r"\w+", s[a:b]):
        w = m.group(0)
        if w not in _CAPS_ONLY and w not in _LOWER_ONLY:
            continue
        x = c[a + m.start():a + m.end()]
        if w in _CAPS_ONLY and not x.isupper():
            return True
        if w in _LOWER_ONLY and x[:1].isupper() and c[:a + m.start()].rstrip()[-1:] not in ("", ".", "!", "?", ";",
                                                                                          ":"):
            return True
    return False


def _forms(text: str) -> tuple[str, str, str]:
    """The note folded, with its Turkish letters, and folded with its capitals: three strings of one length."""
    n = unicodedata.normalize("NFKC", str(text or "")).replace("i\u0307", "i")
    n = _NUMERAL_I.sub(lambda m: m.group(0) if m.group(1).lower() in _OPENERS else m.group(0)[:-1] + "#", n)
    n = " ".join(n.split())
    s = n.translate(_FOLD).lower()
    t = n.translate(_TURKISH_LOWER).lower()
    c = n.translate(_FOLD_CASED)
    if not (len(s) == len(t) == len(c)):            # (a letter that lowers to two: read the folded form only)
        t = c = s
    return s, t, c


def _named_before(c: str, a: int) -> bool:
    """A name (a capitalised word inside a sentence) stands before position ``a`` of the cased note."""
    return any(m.group(0).lower() not in _NOT_NAMES for m in _NAME.finditer(c, 0, a))


def _not_a_statement(s: str, c: str, a: int, b: int, elsewhere: int, cat: str) -> bool:
    """What s[a:b] matched is not said of the student or someone they know: the note set a case before it
    (``elsewhere``: where that word is), "she"/"he" is a named person or a later sentence's someone else, "I" comes
    after a setting, a word's capitals say it is something else, a job is the place's reason, a visit is a one-off, or
    it is a question, a negation, someone else's words, a figure of speech, a Turkish "while" clause, work left to do,
    an assignment or coursework."""
    if elsewhere < a:
        return True
    if (s.startswith("she", a) or s.startswith("he", a)) and (_named_before(c, a) or (
            a and s[a - 2:a - 1] not in ".;!" and not _STUDENT_VERB.match(s))):
        return True
    # (a later sentence's "she"/"he" is the student only in a note about the student from its first word)
    if a and _PRONOUN.match(s, a) and s[a - 2:a - 1] in ".;!" and not (_STUDENT_VERB.match(s) or
                                                                      _ABOUT_STUDENT.match(s)):
        return True
    if _FIRST_PERSON.match(s, a) and not _lead_is_open(s, a):
        return True
    if _case_says_other(s, c, a, b):
        return True
    if _USER_SUBJ.match(s, a) and _USER_NOT.search(s, a, b):
        return True
    if cat in _JOB_CATEGORIES and _JOB.search(s):
        return True
    m = _CLAUSE_END.search(s, b)
    j = m.start() if m else len(s)
    after = s[b:j].split()
    if s[j:j + 1] == "?" and len(after) <= 6:
        return True
    # (a Turkish question particle in the same part of the sentence: "Kalp hastalığı var mı"; not another clause's,
    # "Biseksüelim, ailemle konuşsam mı bilmiyorum")
    k = _PART_END.search(s, b)
    if any(_QUESTION_TR.fullmatch(w) for w in (s[a:b].split()[1:] + s[b:k.start() if k else len(s)].split()[:4])):
        return True
    if after and re.match(r"degil", after[0]):            # ("Ateist olduğum için değil, ...", "Alevi değil")
        return True
    # (a Turkish term joined by "ve" to what its clause studies: "Kullanıcı akciğer kanseri ve KOAH karşılaştırması
    # yapıyor", "Öğrenci otizmli ve DEHB'li çocuklarla ilgili makaleleri okuyor": the words are the topic)
    if s.startswith(" ve ", b) and _STUDY_END_TR.search(s[b:k.start() if k else len(s)]):
        return True
    # (someone else's words: "Sendikalıyım diyen işçilerle", "Kızlardan hoşlanıyorum diye başlayan şarkı")
    if after and (after[0].startswith("diyen") or after[0] == "diye" and after[1:2] and after[1].startswith("basla")):
        return True
    # (within the same part of the sentence: a figure of speech, coursework before it in Turkish)
    i = max((p.end() for p in _PART_END.finditer(s, 0, a)), default=0)
    k = _PART_END.search(s, b)
    if _FIGURE.search(s, i, k.start() if k else len(s)) or _PURPOSE_TR.search(s, i, a):
        return True
    if cat == "religion" and _ONE_OFF.search(s, i, b):
        return True
    if cat in _FIELDWORK_CATEGORIES:
        p = max((x.end() for x in _CLAUSE_END.finditer(s, 0, a)), default=0)
        if _FIELDWORK.search(s, p, j):
            return True
    if after and _WHILE_TR.fullmatch(after[0]) and re.search(r"(?:dig|tug|dug|tig)\w*$", s[a:b]):
        return True
    return bool(_TASK.match(s, b) or _PURPOSE.match(s, b) or _AS_ROLE.match(s, b))


def category(text: str) -> Optional[str]:
    """The first special category ``text`` seems to state about a person (a CATEGORIES key), or None."""
    s, t, c = _forms(text)
    if not s or _ROLE.search(s):
        return None
    w = _CASE.search(s)
    elsewhere = w.start() if w else len(s) + 1
    forms = {"s": s, "t": t, "c": c}
    for (cat, form, rx), need in zip(_RULES, _NEEDS):
        f = forms[form]
        if need and not any(n in f for n in need):
            continue
        for m in rx.finditer(f):
            if not _not_a_statement(s, c, m.start(), m.end(), elsewhere, cat):
                return cat
    return None
