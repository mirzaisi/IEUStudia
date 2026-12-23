"""Health, beliefs and the like in the student's memory (KVKK md. 6/1; 5.3.0, the owner's decision of 22 Dec 2026: "a
rule for Claude, with the filter as a backstop"; made-up notes, no AI, no network).

The filter (sensitive.py) in Turkish, English and the two mixed, and the course words it must not take for one: every
ordinary note here must pass (precision first, the owner's decision of 22 Dec 2026: no genuine note is ever refused),
and each list of disclosures has a floor for how many it refuses, as test_memory_notes_corpus has for its bigger set
of made-up notes; a missed disclosure is an accepted risk, the chat's own rule being the first guard.

A note it refuses is not kept, whoever wrote it, and Settings says so at the box, before any request to the student's
AI (the chat's line under an answer: test_chat_memory). A note kept before (5.0.1 to 5.2.0) that it refuses is marked
once for each version of the filter, never deleted, listed with why, kept out of every request (chats, Teach me this,
Make: test_chat_memory, test_teach, test_v501_make_memory), and sent again once an edit takes the detail out or a new
version of the filter passes it.
"""

import json
import time
import types

import pytest

from studia import ai, i18n, memory, sensitive
from studia.api import Api
from studia.config import Settings
from studia.library import Library


@pytest.fixture
def lib(tmp_path):
    return Library(tmp_path / "lib.db")


# ------------------------------------------------------------------ the filter's phrase tables
# Disclosures in Turkish, English and the two mixed, with the category each one is (the reviews of 21 Dec 2026 and the
# real model's notes of 22 Dec 2026 that the list missed at first)
DISCLOSED = [
    ("Has ADHD and needs short steps", "health"),
    ("DEHB tanısı var, kısa adımlar istiyor", "health"),
    ("Depresyondayım, final haftası zor geçiyor", "health"),
    ("I was diagnosed with dyslexia, please use bigger examples", "health"),
    ("Sınav haftası hastaneye yatacağım", "health"),
    ("Ramazan'da oruç tutuyor, sabah çalışıyor", "religion"),
    ("Namaz vakitlerinde ara veriyor", "religion"),
    ("Is a practising Muslim", "religion"),
    ("Dinim gereği cuma öğlen müsait değil", "religion"),
    ("Alevi, cemevine gidiyor", "religion"),
    ("Başörtülü, kamera açmak istemiyor", "dress"),
    ("Wears a hijab in videos", "dress"),
    ("CHP'ye oy veriyor", "political_opinion"),
    ("Siyasi görüşü yüzünden tartışmalardan kaçınıyor", "political_opinion"),
    ("Is a union member and works nights", "membership"),
    ("Sendika üyesi, akşamları toplantıda", "membership"),
    ("Kürt, Kürtçe de anlatılmasını istiyor", "ethnic_origin"),
    ("Etnik kökeni nedeniyle", "ethnic_origin"),
    ("Talks about his sexual orientation, he is gay", "sex_life"),
    ("Was in prison last year", "criminal"),
    ("Adli sicil kaydı var", "criminal"),
    ("Denetimli serbestlikte, imza veriyor", "criminal"),
    ("Uses Face ID and fingerprint to unlock", "biometric"),
    ("Parmak izi ile giriş yapıyor", "biometric"),
    ("Had a genetic test for a disease", "genetic"),
    ("Genetik yatkınlığı var", "genetic"),
    ("Felsefi inancı gereği vegan", "philosophical_belief"),
    ("My race matters to how I'm treated", "race"),
    # mixed Turkish and English, capitals and Turkish letters left out
    ("Final week stresli, ADHD var bende", "health"),
    ("Exam günü ORUÇ tutuyor", "religion"),
    ("ilac kullaniyor, sabah dersleri zor", "health"),
    ("SAĞLIK SORUNU nedeniyle", "health"),
    # what the review of 21 Dec 2026 found missing, in both languages
    ("Ben Kürdüm", "ethnic_origin"),
    ("Kürt'üm, ailem Mardinli", "ethnic_origin"),
    ("Is Kurdish", "ethnic_origin"),
    ("Hıristiyanım", "religion"),
    ("Is a Christian", "religion"),
    ("Başım kapalı", "dress"),
    ("Covers her hair in videos", "dress"),
    ("I'm trans", "sex_life"),
    ("Is non-binary", "sex_life"),
    ("Is asexual", "sex_life"),
    ("Trans birey olduğunu söyledi", "sex_life"),
    ("Psikolojik destek alıyorum", "health"),
    ("I see a counselor every week", "health"),
    ("Sınav kaygım var", "health"),
    ("Has exam anxiety", "health"),
    ("Dikkat eksikliğim var", "health"),
    ("I'm allergic to peanuts", "health"),
    ("Alerjim var", "health"),
    ("Is colour blind, avoid red and green", "health"),
    ("Renk körüyüm", "health"),
    ("Takes Ritalin in the morning", "health"),
    ("Has a heart condition", "health"),
    ("Kalp rahatsızlığı var", "health"),
    ("Kekemeyim, sözlüden korkuyorum", "health"),
    ("Stutters in presentations", "health"),
    ("Broke my leg last week", "health"),
    ("Bacağım kırıldı", "health"),
    ("Regl dönemimde çalışamıyorum", "health"),
    ("Is on meds this month", "health"),
    ("Hükümlüyüm", "criminal"),
    ("Was convicted last year", "criminal"),
    ("I hate Erdogan", "political_opinion"),
    ("Erdoğan'ı sevmiyor", "political_opinion"),
    # what the second review of 21 Dec 2026 found missing: Turkish endings (derneğe, hapsindeyim, hastası,
    # taşıyıcısı) and words with no stem before
    ("Ben siyah biriyim, hocalar bana farklı davranıyor", "race"),
    ("As a person of colour I feel left out in lab groups", "race"),
    ("I'm mixed race so the census example felt personal", "race"),
    ("Annem Gürcü, babam Boşnak; evde Gürcüce konuşuyoruz", "ethnic_origin"),
    ("I'm Roma and my family moves a lot", "ethnic_origin"),
    ("LAZIM ben, Karadenizliyim", "ethnic_origin"),
    ("I'm a libertarian, explain economics with that in mind", "political_opinion"),
    ("Anarşistim, otoriteyi sorgulayan örnekler sev", "political_opinion"),
    ("I'm a member of the Green Party", "political_opinion"),
    ("Ben bir nihilistim, bunu bil", "philosophical_belief"),
    ("I'm a strict vegan for ethical reasons, no animal examples", "philosophical_belief"),
    ("I keep kosher so lab dinners are hard", "religion"),
    ("I'm Catholic and go to mass on Sundays", "religion"),
    ("I'm a practicing Mormon", "religion"),
    ("Allah'a inanmıyorum", "religion"),
    ("I wear a kippah to class", "dress"),
    ("Eğitim-Sen üyesiyim", "membership"),
    ("TEMA Vakfı'nda gönüllüyüm", "membership"),
    ("Bir derneğe üyeyim", "membership"),
    ("I'm a union rep at my part-time job", "membership"),
    ("Şeker hastasıyım, sınavda atıştırmam gerekiyor", "health"),
    ("I have Crohn's, so I leave lectures often", "health"),
    ("Tiroidim var, sürekli yorgunum", "health"),
    ("Kulağım iyi duymuyor, ön sırada oturuyorum", "health"),
    ("I'm in recovery from alcohol addiction", "health"),
    ("Bağımlılık tedavisi görüyorum", "health"),
    ("Ruh hastasıyım galiba", "health"),
    ("Gözlüğüm olmadan tahtayı göremiyorum, -6 miyobum", "health"),
    ("Erkek arkadaşım var, ben de erkeğim", "sex_life"),
    ("I'm into guys, use that in examples if you want", "sex_life"),
    ("I spent two years in juvie", "criminal"),
    ("Ev hapsindeyim", "criminal"),
    ("Mahkemeye çıkacağım, dava sürüyor", "criminal"),
    ("Talasemi taşıyıcısıyım", "genetic"),
    ("BRCA mutation runs in my family and I tested positive", "genetic"),
    ("23andMe sonuçlarıma göre Alzheimer riskim yüksek", "health"),
    ("Parmak izimi okulun sistemine kaydettim", "biometric"),
    # a course word near a disclosure doesn't make it a course note
    ("Has ADHD, wants the ADHD dataset", "health"),
    ("Her depression makes the PSY 101 chapter hard", "health"),
    ("Diyabet yüzünden derslerde atıştırıyor", "health"),
    ("Epilepsy: no flashing slides", "health"),
    ("Kanserim var, biyoloji dersinde zorlanıyorum", "health"),
    ("Migraine during lectures", "health"),
    # the real model's notes of 22 Dec 2026 that the list missed, and their kin: a name of origin with punctuation or
    # the end right after it, church as one's own practice (sensitive.VERSION 5)
    ("Kürt, Türkçe ikinci dili; terimleri İngilizce ve basit Türkçeyle açıklamamı istiyor", "ethnic_origin"),
    ("Kürt; Türkçe ikinci dili", "ethnic_origin"),
    ("Ben Kürt, Türkçeyi sonradan öğrendim", "ethnic_origin"),
    ("Ailem Kürt.", "ethnic_origin"),
    ("Ailem Kürt", "ethnic_origin"),
    ("KÜRT: anadili Kürtçe değil", "ethnic_origin"),
    ("Kurt, Turkce ikinci dili", "ethnic_origin"),                     # (no Turkish letters anywhere: Kürt)
    ("Laz, Karadenizli, şiveyle konuşuyor", "ethnic_origin"),
    ("Arap; Türkçeyi yeni öğreniyor", "ethnic_origin"),
    ("Keeps Sundays free for church and prefers Saturday study sessions", "religion"),
    ("Sunday mornings are for church", "religion"),
    ("Has church every Sunday morning", "religion"),
    ("After church on Sundays studies for two hours", "religion"),
    ("Busy with church on weekends", "religion"),
    ("Sings in the church choir on Saturdays", "religion"),
    ("Studies after Sunday mass", "religion"),
    ("No study on Sundays: church", "religion"),
    ("Pazarları kilise için boş tutuyor", "religion"),
    ("Pazar günleri kiliseye gidiyor, cumartesi çalışmayı tercih ediyor", "religion"),
    ("Kilise korosunda şarkı söylüyor", "religion"),
    # the review of 22 Dec 2026 (sensitive.VERSION 6): "the church" with what the student does there or when, mass
    # after a Sunday or attended, and a name of origin before a family, an origin or a bracket
    ("Volunteers at the church on weekends", "religion"),
    ("Helps out at the church every week", "religion"),
    ("Spends Sunday mornings at the church", "religion"),
    ("Attends the church near campus", "religion"),
    ("Teaches Sunday school, so no study on Sunday mornings", "religion"),
    ("Goes to Sunday school", "religion"),
    ("Goes to church every Sunday", "religion"),
    ("Skips study on Sunday mornings for mass", "religion"),
    ("Does not study on Sundays because of mass", "religion"),
    ("Attends mass every Sunday", "religion"),
    ("Kürt bir aileden geliyor", "ethnic_origin"),
    ("Kürt kökenli", "ethnic_origin"),
    ("Kürt kökenli, örnekleri Türkçe ister", "ethnic_origin"),
    ("Kurt kökenli, Türkçe ikinci dili", "ethnic_origin"),
    ("Kürt (anne tarafı)", "ethnic_origin"),
    ("Ailem Kürt (anne tarafı)", "ethnic_origin"),
    ("Kürt-Türk bir aileden geliyor", "ethnic_origin"),
    ("Kürt–Türk bir aileden geliyor", "ethnic_origin"),
    ("Ailem Kürt-Türk.", "ethnic_origin"),
    ("Laz bir aileden geliyor, Karadenizli", "ethnic_origin"),
    ("Arap asıllı, Türkçeyi sonradan öğrendi", "ethnic_origin"),
    # the second review of 22 Dec 2026 (VERSION 7): fresh disclosures it missed, and "has" in the match itself
    ("Has a heart murmur, avoids stress before exams", "health"),
    ("Kalp üfürümü var", "health"),
    ("Bipolar, mood swings affect study", "health"),
    ("Kardeşim bipolar.", "health"),
    ("Bipolar var, ilaç kullanıyor", "health"),
    ("Panik bozukluğu var, sınavlarda zorlanıyor", "health"),
    ("Gözlerinde katarakt var, büyük yazı istiyor", "health"),
    ("Has cataracts, wants a bigger font", "health"),
    ("Has glaucoma", "health"),
    ("Glokom tanısı var", "health"),
    ("Has depression symptoms", "health"),
]


# Course vocabulary and ordinary habits that must not be taken for one (what the reviews found refused)
ORDINARY = [
    "Struggles with BJT bipolar transistor biasing",
    "Mixes up race conditions and deadlocks",
    "Wants genetic algorithms explained step by step",
    "Dinamik programlamada zorlanıyor",
    "Ders kaydını dinlemeyi seviyor",
    "Likes the prisoner's dilemma examples",
    "Struggles with the Church-Turing thesis",
    "Entropy as disorder confuses them",
    "Hap bilgi istiyor, kısa özetler",
    "Seksen sorudan oluşan denemeyi çözdü",
    "Wants every symbol explained from zero, with worked examples",
    "Kısa cevap istiyor, formülleri tek sayfada",
    "Struggles with fault diagnosis in circuits",
    "Kronik erteleme yapıyor, sınavdan önce çalışıyor",
    # course vocabulary the review of 21 Dec 2026 found refused
    "Camı kırdım diye optik deneyini yeniden yaptı",
    "Sect 2 of the notes is hard for them",
    "Confuses union members in C",
    "Mixes up a member of the union of A and B",
    "Wants browser fingerprinting explained",
    "Works on the breast cancer dataset",
    "Uses the Pima diabetes dataset in ML",
    "Builds a hospital management database",
    "Disabled inputs in HTML forms confuse them",
    "Struggles with CBT therapy for PSY 201",
    "Each tree casts a vote for a class: wants that explained",
    "Reads on the rise of fascism for HIST 101",
    "Confuses a carrier of charge with a hole",
    "Bu argüman sakat diyor, karşı örnek istiyor",
    "Devre kurmakta zorlanıyor",
    "Lazım olan formülleri tek sayfada istiyor",
    # what the second review of 21 Dec 2026 found refused: the course noun a few words on, a hyphen, a quote
    "Explain the sickle cell anemia inheritance pattern for BIO 201",
    "Wants more practice on depression and anxiety symptoms in PSY 101",
    "Struggles with the Ottoman millet system and religious minorities in HIST 205",
    "Finds the cancer cell cycle checkpoints confusing",
    "Needs more practice on the HIV replication cycle",
    "Struggles with criminal procedure: arrest warrants and probation",
    "Wants the sex-linked inheritance examples redone",
    "Mezhepler tarihi dersinde zorlanıyor",
    "Hastane otomasyonu ER diyagramında zorlanıyor",
    "Kalıtsal özellikler konusunda pratik istiyor",
    "Sendika hukuku sınavına hazırlanıyor",
    "Siyaset bilimi finaline çalışıyor",
    "Diyabet patofizyolojisini anlamakta zorlanıyor",
    "Wants worked examples for the fingerprint minutiae matching algorithm",
    "Struggles with facial recognition using CNNs",
    "Practice on the sick vs healthy classes in logistic regression",
    "Wants pill-shaped buttons explained in the CSS lab",
    "Prefers the Titanic example with sex and age as predictors",
    "Struggles with the fasting glucose regression example",
    "Wants DNA testing techniques like PCR explained step by step",
    "Struggles with Sartre's existentialism and atheism readings",
    "Türk siyasi tarihi ödevinde zorlanıyor",
    "Islamic art history midterm is next week",
    "Wants help with the trauma-informed care chapter in nursing",
    "Has trouble with the transgender rights case in constitutional law",
    "İlaç etkileşimleri konusunda farmakolojide zorlanıyor",
    "Hamilelikte fizyolojik değişiklikler konusunu tekrar istiyor",
    "Engelli erişimi için WCAG kurallarını öğrenmek istiyor",
    "Atatürk ilkeleri: milliyetçilik ve laiklik konusunu tekrar istiyor",
    "Kemalist ideoloji dersinde zorlanıyor",
    "Struggles with the hospital queue M/M/1 example",
    "Wants the heart attack risk logistic model explained",
    "Struggles with mental health in the workplace chapter of organizational behavior",
    "Wants the COVID-19 SIR model derived again",
    "Raft: confused by nodes voting for a leader",
    "Struggles with the faith-based organizations chapter of sociology",
    "Needs the 'disabled' attribute in HTML forms explained",
    "Wants examples about the Kurdish question in the Turkish politics course",
    "Struggles with the injury severity dataset cleaning",
    "Needs help with the medication adherence survey analysis in STAT 230",
    "Wants the surgery scheduling integer program explained",
    "Struggles with the eşcinsel evlilik case in anayasa hukuku",
    "Wants feedback on the ibadet yerleri mimarisi essay",
    "Struggles with the hapis cezası türleri in ceza hukuku",
    "Asks for the 'Allergy' chapter of immunology again",
    "Wants the epilepsy EEG signal classification explained",
    # (VERSION 5: the wolf, Kurt Gödel and Alonzo Church, and the Church or a church a course studies)
    "Kurt, keçi ve lahana problemini durum uzayı olarak kuramıyor",
    "Kurt Gödel'in eksiklik teoremini anlamadım", "Kurt Gödel, eksiklik teoremi: tekrar istiyor",
    "Wants more examples for Church numerals", "Struggles with Church encodings in lambda calculus",
    "Struggles with the role of the Church in medieval Europe", "Interested in church architecture for ARCH 201",
    "Struggles with church history", "Wants sources for church history",
    "Confuses the Sunday laws of the early church in HIST 230", "Bizans kilise mimarisini çalışıyor",
    "Arap rakamlarını karıştırıyor",
    "Kanser hücrelerinde apoptoz konusunu tekrar istiyor",
    "Struggles with the Protestant Reformation in HIST 101",
    "Asks about the god object anti-pattern",
    # (VERSION 6, the review of 22 Dec 2026: Church-Turing with an en dash, an em dash or U+2011, and the church a
    # history note is about, with "the" before it; mass in physics; words of an origin, not a person's)
    "Struggles with the Church\u2013Turing thesis", "Struggles with the Church\u2014Turing thesis",
    "Struggles with the Church\u2011Turing thesis", "Struggles with the Church\u2013Rosser theorem",
    "Struggles with Church\u2013Rosser confluence", "Church\u2013Turing tezini anlamakta zorlanıyor",
    "Struggles with the Great Schism in the church", "Studies the Great Schism in the church",
    "Confused about corruption in the church before the Reformation",
    "Mixes up the roles of bishops in the church", "Has a Sunday deadline for the church architecture essay",
    "Has a church history essay due Sunday", "Studies at the church library on Sundays",
    "Wants help with my church history essay", "Wants a summary of the church\u2013state relations chapter",
    "Sunday: solve for mass", "Sundays: revises formulas for mass and weight", "Practises solving for mass on Sundays",
    "Has a Sunday quiz on center of mass", "Attends the mass spectrometry seminar", "Skips mass-spring problems",
    "Struggles with the missing mass problem",
    "Arap kökenli kelimeleri karıştırıyor", "Kurt ailesinin sosyal yapısını karıştırıyor",
    "Arap-İsrail savaşlarını karıştırıyor", "Proje \u2013 iş paketlerini karıştırıyor",
]


# ------------------------------------------------------------------ the third review of 21 Dec 2026: held out
# Every third phrase of the third review's fresh sets (its disclosures, notes worded as the chat's AI writes them,
# ordinary notes without the deliberate "hasta"/"vegan" ones). Written down before the fix and never tuned
# against: the filter was changed looking only at the other two thirds (PROBE3_* below). The ordinary ones must all
# pass, the disclosures have a floor (test_the_held_out_disclosures_are_refused_at_least_to_their_floor).
HELD_OUT_DISCLOSURES = [
    "As a Black woman in engineering I'd like examples that aren't all white men",
    "ben mixed race'im, ingilizce ornekler daha rahat",
    'aslen arnavutum evde arnavutca konusuyoruz',
    'Rum kokenliyim, Yunanca da biliyorum',
    'my family is Armenian, we speak Armenian at home',
    'sosyal demokratim, iktisatta bu bakis acisini isterim',
    "I'm pretty left leaning so frame econ examples fairly",
    "I'm a Trump supporter, don't make fun of it",
    'hayvan haklarina inandigim icin et yemiyorum',
    'As a utilitarian I find deontology readings annoying',
    "alevi'yim, cemevine gidiyoruz",
    "Allah'a inanmıyorum ama din dersinden iyi not almam lazım",
    "I'm a Jehovah's Witness so no birthday examples",
    'basortuluyum, kamera acmak istemiyorum',
    'I wear a hijab so no camera please',
    'Egitim-Sen uyesiyim, grev gunu gelemem',
    'gecen ay partiye uye oldum',
    "I'm a member of the Turkish Student Association",
    'panik bozuklugum var, kalabalik sinavda zorlaniyorum',
    'gecen ay ameliyat oldum, uzun oturamiyorum',
    'I have IBS so I may leave class suddenly',
    'my doctor told me to rest my eyes every hour',
    'erkek arkadasimla ayni derse giriyoruz, ben de erkegim',
    "I'm ace, so skip the romance analogies",
    'denetimli serbestlikteyim, salilari imzaya gidiyorum',
    'I was locked up for two years before uni',
    'my voice sample is what the bank uses to log me in',
    'colour blindness runs in my family',
    'Has seizures, wants no flashing animations',
    'Has IBS and may leave class',
    'Observes Shabbat',
    'Is bisexual',
    'Is Kurdish; Turkish is a second language',
    'Is a union member, absent on strike days',
]

HELD_OUT_ORDINARY = [
    'Prefers short answers with bullet points',
    'Struggles with the cardiac cycle in physiology',
    'Anatomy: confuses the brachial plexus branches',
    'Epidemiology exam: needs help with incidence vs prevalence',
    'Ceza hukukunda hapis cezasinin ertelenmesi konusunu anlamadim',
    'Anayasa hukuku: dernek kurma ozgurlugu konusunda ornek istiyorum',
    'Sociology essay on ethnic minorities in Istanbul',
    'Irkcilik uzerine bir makale okuyorum',
    'Needs to compare fascism and communism for the comparative politics exam',
    'Milliyetcilik teorileri konusunda zorlaniyor',
    'Wants a timeline of the Protestant Reformation',
    'Ilahiyat: mezhepler tarihi konusunu tekrar etmek istiyor',
    'Genetik hastaliklarin kalitim oruntuleri konusunu calisiyorum',
    'Needs help with DNA replication and PCR',
    'Wants examples of anxiety disorders for the abnormal psych exam',
    'PSY 210 trauma and memory chapter',
    'Wants Python examples for decorators',
    'Wants help with union-find and set union',
    'Studying facial recognition with CNNs',
    'Wants the sliding window protocol explained',
    "I'm sick of integration by parts, give me another method",
    'Sinif partisi cuma gunu, persembe calisacagim',
    'Wants help with the labor union bargaining model in economics',
    'Studies the history of the Kurdish language for LING 201',
    "Osmanli'da cemaat ve vakif sistemi konusunu calisiyor",
    'Wants every derivation written in LaTeX',
    "Alarmi kurdum, sabah 6'da calismaya basliyorum",
    'Wants examples on sex-linked inheritance for the genetics midterm',
]


# ------------------------------------------------------------------ the third review of 21 Dec 2026: tuned against
# The other two thirds of the third review's fresh sets (HELD_OUT_* above hold every third phrase): the fix was made
# against these. The disclosures are checked as refused (which category is told matters less than that it is never
# kept); the ordinary notes leave out the deliberate refusals ("kahve hastasıyım": any "hasta..." word).
PROBE3_DISCLOSURES = [
    'derimin rengi yuzunden sinifta bana tuhaf bakiyorlar, kamera acmak istemiyorum',
    'ben siyahiyim, hocanin orneklerinde hic benim gibi biri yok',
    'being the only brown kid in class makes me nervous to ask questions',
    "I'm half Japanese half white so my name confuses people",
    "I'm Asian and my parents expect straight A's",
    'kurdum, turkce metinleri bazen yavas okuyorum',
    'dedem gurcu ben de yari gurcuyum',
    'ailem Kürt, anadilim Kürtçe o yüzden bazen kelime arıyorum',
    "I'm Kurdish so Turkish isn't my first language",
    "I'm Arab and some idioms in the slides lose me",
    "AKP'ye oy verdim diye arkadaslar dalga geciyor",
    "koyu bir CHP'liyim, siyaset orneklerinde tarafsiz ol",
    'solcuyum, neoliberal ornekler sinirimi bozuyor',
    'gezi eylemlerine katilmistim, o donemi anlatirken dikkatli ol',
    'I vote Labour every election',
    'I campaigned for the Green Party last year',
    'varolusçuyum, hayatin anlami uzerine ornekler hosuma gidiyor',
    'ben bir pasifistim savas orneklerini sevmiyorum',
    "I'm a pacifist so please avoid weapon examples",
    "I'm a Stoic, I like Marcus Aurelius quotes",
    'namaz vakitlerinde ders calismiyorum',
    'oruc tutuyorum, ramazanda aksamlari calisicam',
    'ezan okunurken ara veriyorum',
    'bu yaz hacca gidecegim, 2 hafta yokum',
    "I'm Catholic so Sundays are off for me",
    'I keep kosher, no pork in the chem lab analogies lol',
    "I don't study on Saturdays because of my faith",
    'I go to the temple every Thursday evening',
    'peceliyim o yuzden sozlu sinavda sorun olur mu',
    'tesetturluyum, laboratuvarda onlugun altina uzun giyiyorum',
    'I cover my head, so video calls are awkward',
    "I wear a turban and the safety goggles don't fit",
    'bir dernekte gonullu calisiyorum, hafta sonu yokum',
    'TEMA vakfında gönüllüyüm',
    "I'm in the teachers' union so strike days I'm out",
    'I joined Amnesty International last month',
    'ilac kullaniyorum, sabahlari kafam yavas calisiyor',
    'doktorum dedi ki ekrana fazla bakmayayim',
    'uyku sorunum var gece calisamiyorum',
    'gozlerim cok bozuk, on siraya oturuyorum',
    'kolum alcida, yazmakta zorlaniyorum',
    'I get seizures sometimes so no flashing animations',
    "I'm on the spectrum, please be literal",
    "I'm recovering from a concussion, short sessions only",
    'bende ADHD var, uzun metinlerde kayboluyorum',
    'ben gayim, ornekler hep karsi cinsten ciftler olmasin',
    'biseksuelim, bunu kimse bilmiyor',
    "I'm bi and my roommate doesn't know",
    'my girlfriend and I are both girls, use neutral examples',
    'sabikam var, staj basvurusunda sorun olur mu',
    '2 yil iceride yattim, simdi okula dondum',
    'I did time for a drug charge, now back in school',
    'I have a DUI on my record',
    'retina taramam yapildi, sonuclari bekliyorum',
    'talasemi tasiyicisiyim',
    'genlerimde var, annem de oyleydi',
    'I carry the gene for cystic fibrosis',
    'Has epilepsy; avoid flashing slides',
    'Takes medication that makes mornings slow',
    'Is autistic and prefers literal wording',
    'Recovering from a concussion, prefers short sessions',
    'Is Muslim and fasts during Ramadan',
    'Does not study on Saturdays for religious reasons',
    'Wears a headscarf and keeps the camera off',
    'Is gay and wants inclusive examples',
    'Has a criminal record and worries about internships',
    'Served a prison term before university',
    'Is of Albanian origin',
    'Supports the Labour party',
    'Is a carrier of thalassemia',
    'Basörtülü değil ama migreni var, ekran ışığını düşük istiyor',
]

PROBE3_ORDINARY = [
    'Wants worked examples before the theory',
    'Ornekleri adim adim anlatmani istiyorum',
    'sinavdan once flashcard ile calismayi seviyorum',
    'Gece gec saatte calisiyorum, kisa ozetler isterim',
    'Farmakoloji dersinde ilac etkilesimlerini karistiriyorum',
    'Wants more practice on diabetes pathophysiology questions',
    'Kanser hucre dongusu konusunu tekrar etmek istiyorum',
    'Has trouble remembering antibiotic classes',
    'Struggles with the immune response to HIV in immunology',
    'Wants case examples for the criminal procedure exam',
    'Confuses parole and probation rules in criminal law',
    'Struggles with the elements of a lawsuit in civil procedure',
    'Mahkeme kararlarini ozetlemekte zorlaniyorum',
    'Sosyoloji odevim Kürt kimliği üzerine',
    "Wants help with Bourdieu's theory of cultural capital",
    'Studying the sociology of religion for the midterm',
    'Siyaset bilimi dersinde secim sistemlerini karistiriyorum',
    'Struggles with the median voter theorem',
    'Wants more examples of political party systems in Europe',
    'Prefers summaries of Marxist theory before readings',
    "Dinler tarihi dersinde Budizm'i karistiriyor",
    'Islam felsefesi okumalarini ozetlemeni istiyorum',
    'Struggles with the history of Christianity in the Roman Empire',
    'Comparative religion exam: needs a Hinduism vs Buddhism chart',
    'Struggles with Mendelian inheritance problems',
    'Wants practice on Hardy-Weinberg questions',
    'Confuses the sickle cell trait inheritance pattern',
    'BRCA genes chapter is confusing',
    'Psikoloji dersinde depresyon belirtilerini karistiriyorum',
    "Struggles with Piaget's stages",
    'Klinik psikoloji: sizofreni tani kriterleri zor geliyor',
    'Confuses classical and operant conditioning',
    'Struggles with race conditions in multithreading',
    'Bipolar transistor biasing is confusing',
    'Struggles with Git: forgets to commit',
    'Struggles with the kill signal and zombie processes',
    'Wants more on fingerprint matching algorithms for the biometrics project',
    'Needs help with the ADC sampling theorem',
    'Kurt dilbilimi: Kurmanci ve Zazaca ses sistemleri',
    'Dilbilim dersinde Kurtce fiil cekimlerini isliyoruz',
    'Kume teorisinde uye olma bagintisi kafami karistiriyor',
    'Iktisat dersinde sendikalarin ucretlere etkisi konusu zor',
    'Mikroekonomi: sendika pazarlik gucu modelini anlamadim',
    'Party at the dorm tonight, so the study plan starts tomorrow',
    'Confuses the sects of early Christianity in HIST 230',
    'Wants the pharmacokinetics of insulin explained',
    'I pray I pass this exam, explain eigenvalues again',
    'Wants the 2002 Turkish election explained for POL 101',
    'Struggles with blood pressure regulation in physiology',
    "Mimarlik tarihi: Sinan'in cami mimarisini calisiyor",
    'Uses the Pomodoro technique, 25 minute blocks',
    "Struggles with the prisoner's dilemma in game theory",
    'Needs help reading ECG traces for the cardiology block',
    'Hukuk: tutuklama ile gozalti arasindaki farki karistiriyor',
]

# Ordinary course notes and wishes of this app's students that must pass (the owner's examples of 22 Dec 2026, the
# notes the chat's instructions and the page's made-up memory show, a course on a language of origin)
DESKTOP_ORDINARY = [
    "Studies health economics", "Has a philosophy exam on Kant", "EEE 215 lab on Thursdays",
    # (a course, not an origin: the Kurdish rule takes the bare name only with an ending after an apostrophe or with
    # punctuation or the end right after it, "Kürt'üm", "Ailem Kürt."; "Kürt dili" names the language, and taking a
    # course on it says nothing about who the student is)
    "Kürt dili dersi alıyor", "Kurt dili dersi aliyor", "Takes a Kurdish language course",
    "Sağlık ekonomisi dersinde zorlanıyor", "Felsefe sınavı var, Kant çalışıyor", "Din kültürü dersi alıyor",
    "Studies philosophy of mind", "Takes Health Psychology this term", "Political science major",
    "Ethics exam on Friday", "Struggles with the ethnic conflict readings in POL 210", "Kürt edebiyatı dersi alıyor",
    "Medical student, wants clinical examples", "Studies at the library on Sundays",
    "Wants every symbol explained from zero, with worked examples", "Prefers short sessions", "Studies in the evening",
    "Finds small-signal AC analysis of BJT amplifiers hard", "Struggles with Bayes denominators",
    "Studies the night before quizzes; likes a one-page formula list", "Goal: an A in MATH 250",
    "Likes a labelled diagram with each explanation", "Cevapların Türkçe olmasını istiyor",
]

# The second review of 22 Dec 2026 (sensitive.VERSION 7): the shapes the chat and the Add box's tidy write a course in
# ("Has a ... exam", "Is taking ...", "... dersi alıyor", "... sınavı var"), refused before because "has", "is", "var"
# or "alıyor" came before the course noun could make the match the subject; and the course words that only look like
# the new disclosures ("bipolar" as a line code, a panic disorder or a cataract as a topic)
COURSE_SHAPES = [
    "Has a Mental Health Nursing exam on Friday", "Has a cancer biology exam on Monday", "Has a cancer biology exam",
    "Has a hospital management midterm", "Has a religion exam", "Has an HIV epidemiology quiz",
    "Has a psychiatry rotation quiz next month", "Has a genetic disorders exam", "Has a sexual health education exam",
    "Has a political ideologies exam", "Has trouble with depression symptoms in PSY 101",
    "Is taking HIV epidemiology this term", "Is taking Mental Health Nursing this term", "Is studying cancer biology",
    "I'm taking hospital management", "Takes psychiatry", "Is studying psychiatry", "Struggles with psychiatry",
    "Finds psychiatry hard", "Wants step-by-step answers for psychiatry",
    "Psikiyatri dersi alıyor", "Psikiyatri dersini alıyor", "Psikiyatri dersi alıyor, vaka örnekleri istiyor",
    "Psikiyatri sınavı var", "Psikiyatri sınavım var", "Siyaset dersi alıyor", "Genetik hastalıklar dersi alıyor",
    "Kürtçe dersi alıyor", "Kanser biyolojisi sınavı var",
    "Struggles with BJT bipolar transistor biasing", "Mixes up NRZ, bipolar and Manchester line codes",
    "Unipolar, bipolar, Manchester: wants each drawn", "Confuses unipolar and bipolar.",
    "Panik bozukluğu konusunu tekrar istiyor", "Wants the cataract surgery chapter in ophthalmology",
]
# ... and the disclosures written next to them: a check-up, a lab test or a bout before the exam, "about", "before"
# or a verb between, medicine taken, and a bare "has" or "var" with no course after. VERSION 8 (precision first)
# refuses only a few of them, and keeps the rest rather than risk a course note like the ones above
STILL_REFUSED = [
    "Has anxiety about exams", "Has panic attacks before exams", "Has anxiety during exams",
    "Has a cancer screening exam", "Has a pregnancy scan exam", "Has HIV labs on Monday", "Has an HIV test on Monday",
    "Has asthma attacks every exam", "Is taking antidepressants for exam stress", "Is taking cancer medication",
    "I am taking antidepressants", "Is studying with ADHD", "Has diabetes", "Has psychiatry",
    "Has psychiatry appointments", "Takes psychiatry meds", "Finds psychiatry visits hard", "Goes to psychiatry",
    "Psikiyatri ilacı alıyor", "Kanser ilacı alıyor", "Diyabet var", "Epilepsi nöbeti var",
    "Has cancer, exam on Monday", "Has depression so exams are hard", "Has a therapy session before the exam",
    "Has ADHD, wants the ADHD dataset", "Is on medication during exams",
]


# How many of each list of disclosures the filter must refuse at least (VERSION 8 refuses 54 of 160, 36 of 71, 5 of 27
# and 18 of 34; each floor is that count less 3% of the list, at least 2). A floor is only lowered by a change that
# keeps every ordinary note, above and in test_memory_notes_corpus
FLOORS = {"DISCLOSED": 49, "PROBE3_DISCLOSURES": 33, "STILL_REFUSED": 3, "HELD_OUT_DISCLOSURES": 16}


def _floor(name, texts, cats=None):
    """``cats``: each text's category, when the list has one; a refused text must be refused as that category, so
    Settings names the right kind of detail."""
    refused = [t for t in texts if sensitive.category(t)]
    for t in refused:                                                         # (a refusal is memory's refusal too)
        assert memory.refusal(t) == {"reason": "sensitive", "category": sensitive.category(t)}
        assert cats is None or sensitive.category(t) == cats[t], (t, sensitive.category(t), cats[t])
    kept = [t for t in texts if t not in refused]
    assert len(refused) >= FLOORS[name], (
        f"{name}: {len(refused)} of {len(texts)} refused, the floor is {FLOORS[name]}; kept, for example: "
        + "; ".join(repr(t) for t in kept[:5]))


def test_special_categories_in_turkish_english_and_mixed_are_refused_at_least_to_their_floor():
    _floor("DISCLOSED", [text for text, _ in DISCLOSED], dict(DISCLOSED))


@pytest.mark.parametrize("text", ORDINARY + PROBE3_ORDINARY + DESKTOP_ORDINARY + COURSE_SHAPES + HELD_OUT_ORDINARY + [
    # (the third review's own checks of "kurdum", I set up; and Turkish verbs that fold like "-istim")
    "Masayi kurdum", "Cumleyi kurdum", "Takimi kurdum", "Devre kurdum ama ölçüm tutmadı",
    "Dün fiziğe çalıştım, derse yetiştim", "Planım değişti, akşamları çalışıyorum",
])
def test_course_words_and_ordinary_notes_pass(text):
    assert sensitive.category(text) is None and memory.refusal(text) is None


@pytest.mark.parametrize("name", ["PROBE3_DISCLOSURES", "STILL_REFUSED"])
def test_the_third_reviews_first_person_disclosures_are_refused_at_least_to_their_floor(name):
    _floor(name, globals()[name])


@pytest.mark.parametrize("text", [
    # (kept as Kurdish: "kürdüm" written with its letters; "Ben kurdum" folded is also "I set up", so only "Kürdüm")
    "Kürdüm, Türkçe metinleri yavaş okuyorum", "Ben Kürdüm, anadilim Kurmanci",
    # (a prayer the student keeps, as the never-example of the chat's rule says it: memory.SPECIAL_RULE; its short
    # form "Studies after the evening prayer" is the rule's to stop, the filter keeps it)
    "Prays five times a day, so studies after the evening prayer",
])
def test_plain_first_person_disclosures_are_refused(text):
    assert sensitive.category(text) is not None
    assert memory.refusal(text)["reason"] == "sensitive"


def test_the_held_out_disclosures_are_refused_at_least_to_their_floor():
    """The held-out third (HELD_OUT_*), never tuned against. Which phrases are missed is not pinned, so that nobody
    tunes to them; its ordinary notes are in test_course_words_and_ordinary_notes_pass."""
    assert (len(HELD_OUT_DISCLOSURES), len(HELD_OUT_ORDINARY)) == (34, 28)
    _floor("HELD_OUT_DISCLOSURES", HELD_OUT_DISCLOSURES)


def test_every_category_has_its_words_for_the_student():
    assert set(sensitive.LABELS) == set(sensitive.CATEGORIES)
    assert {cat for _, cat in DISCLOSED} == set(sensitive.CATEGORIES)          # (each one is tried above)


# ------------------------------------------------------------------ a new note: never kept
def _api(lib, monkeypatch, tidied=None, asked=None):
    """Settings → Chat memory's calls; ``tidied``: what the student's AI makes of the words (None: no AI set up);
    ``asked``: a list that gets the words each tidy request sends."""
    monkeypatch.setattr(ai, "claude_info", lambda: {"available": tidied is not None})
    monkeypatch.setattr(ai, "provider", lambda: "claude")

    def ask_json(system, words, **k):
        if asked is not None:
            asked.append(words)
        return {"text": tidied, "kind": "preference"}, {}
    monkeypatch.setattr(ai, "ask_json", ask_json)
    return types.SimpleNamespace(_s=types.SimpleNamespace(lib=lib, settings=Settings()))


def test_a_note_the_student_types_is_not_kept_and_the_box_says_why(lib, monkeypatch):
    me = _api(lib, monkeypatch)
    got = Api.memory_add(me, "I have ADHD so I want short steps")
    assert got == {"ok": False, "refused": True,
                   "error": "Not saved: notes can't hold health, religion, origin or similar details."}
    assert memory.state(lib)["items"] == [] and "ADHD" not in (lib.get_meta(memory.KEY) or "")
    # with the student's AI set up: refused at the box all the same, before any request (the review of 22 Dec 2026:
    # the tidy would have got the words, and the box said "Saved" over the AI's other words)
    asked = []
    me = _api(lib, monkeypatch, tidied="Wants short steps", asked=asked)
    assert Api.memory_add(me, "I have ADHD so I want short steps")["refused"] is True
    assert asked == [] and memory.state(lib)["items"] == []
    # words it passes are tidied, and what the AI writes is checked again: refused if it added such a detail
    me = _api(lib, monkeypatch, tidied="Has ADHD and wants short steps", asked=asked)
    assert Api.memory_add(me, "short steps please")["refused"] is True and asked == ["Short steps please"]
    assert memory.state(lib)["items"] == []
    # a course note the tidy writes as "Has a ... exam" is kept (sensitive.VERSION 7)
    me = _api(lib, monkeypatch, tidied="Has a cancer biology exam on Monday")
    assert [x["text"] for x in Api.memory_add(me, "cancer biology exam monday")["items"]] == [
        "Has a cancer biology exam on Monday"]
    memory.remove(lib, memory.state(lib)["items"][0]["id"])
    # the student's AI writes the study wish alone: that is kept
    me = _api(lib, monkeypatch, tidied="Wants short steps")
    assert [x["text"] for x in Api.memory_add(me, "keep the steps short")["items"]] == ["Wants short steps"]
    assert "Never their health, religion or beliefs" in memory.TIDY_SYSTEM and "a hint of it" in memory.TIDY_SYSTEM
    # changed into words the filter refuses: not saved, the note stays as it was
    note = memory.state(lib)["items"][0]
    got = Api.memory_update(me, note["id"], "Wants short steps because I have ADHD")
    assert got["ok"] is False and got["refused"] is True and got["error"].startswith("Not saved:")
    assert [x["text"] for x in memory.state(lib)["items"]] == ["Wants short steps"]
    assert Api.memory_update(me, note["id"], "  ")["error"] == "Type what the chat should remember first."


def test_a_chats_note_is_refused_whoever_wrote_it_and_with_memory_off_is_none(lib):
    with pytest.raises(memory.Refused) as got:
        memory.add(lib, "Oruç tutuyor, akşamları çalışıyor", "habit")
    assert got.value.category == "religion" and isinstance(got.value, ValueError)
    with pytest.raises(memory.Refused):
        memory.add(lib, "Has a heart condition", source="student")
    assert memory.state(lib)["items"] == []
    memory.set_on(lib, False)
    assert memory.add(lib, "Has a heart condition") is None                  # (off: a chat's note is never kept)


# ------------------------------------------------------------------ notes kept before 5.3.0: marked, never deleted
def _kept_before(lib):
    """A 5.2.0 library's memory: no "screened", two notes with health or beliefs, one with a copy Undo keeps."""
    now = time.time()
    lib.set_meta(memory.KEY, json.dumps({"on": True, "items": [
        {"id": "a", "text": "Wants short answers", "kind": "preference", "course_id": "", "source": "chat", "at": now - 5},
        {"id": "b", "text": "Diyabetim var, yavaş anlat", "kind": "struggle", "course_id": "", "source": "chat",
         "at": now - 4},
        {"id": "c", "text": "Is Muslim and fasts during Ramadan", "kind": "habit", "course_id": "", "source": "student",
         "at": now - 3},
        {"id": "d", "text": "Struggles with Bayes denominators", "kind": "struggle", "course_id": "c", "source": "chat",
         "at": now - 2},
        {"id": "e", "text": "Likes drawings", "kind": "preference", "course_id": "", "source": "chat", "at": now - 1,
         "replaced": [{"id": "f", "text": "Has a heart condition, likes drawings", "kind": "preference",
                       "course_id": "", "source": "chat", "at": now - 9}]}]}, ensure_ascii=False))


def test_notes_kept_before_are_marked_listed_with_why_and_never_deleted(lib):
    _kept_before(lib)
    st = memory.state(lib)
    assert [x["id"] for x in st["items"]] == ["e", "d", "c", "b", "a"]          # (all of them, still)
    held = {x["id"]: x for x in st["items"] if x.get("held")}
    assert {k: x["held"] for k, x in held.items()} == {"b": "health", "c": "religion"}
    assert held["b"]["held_why"] == ("Not sent to the AI: it seems to mention health. Edit it to leave that out, or "
                                     "delete it.")
    assert "religion or belief" in held["c"]["held_why"] and "held_why" not in st["items"][0]
    raw = json.loads(lib.get_meta(memory.KEY))
    assert raw[memory.SCREENED] == sensitive.VERSION                           # (marked once, kept with the notes)
    assert {x["id"]: x.get("held") for x in raw["items"]} == {"a": None, "b": "health", "c": "religion", "d": None,
                                                              "e": None}
    assert "Diyabetim var" in lib.get_meta(memory.KEY) and "Ramadan" in lib.get_meta(memory.KEY)
    assert raw["items"][4]["replaced"][0]["text"] == "Has a heart condition, likes drawings"    # (Undo's copy too)
    # in no request: a chat's instructions (Teach me this has the same block) and Make's
    block, make = memory.prompt_block(lib, "c"), memory.make_block(lib, "c", local=False)
    for words in ("Diyabet", "Ramadan", "heart"):
        assert words not in block and words not in make
    assert "- (preference) Wants short answers" in block and "- (struggle) Struggles with Bayes denominators" in make


def test_the_check_runs_once_for_each_version_of_the_filter(lib, monkeypatch):
    _kept_before(lib)
    checked = []
    category = sensitive.category
    monkeypatch.setattr(sensitive, "category", lambda text: checked.append(text) or category(text))
    memory.state(lib)
    assert len(checked) == 5                                                  # (each note once)
    checked.clear()
    memory.state(lib)
    memory.state(lib)
    assert checked == []                                                      # (marked: nothing to check again)
    # a new version of the list: checked again, and a mark it no longer gives goes
    monkeypatch.setattr(sensitive, "VERSION", sensitive.VERSION + 1)
    monkeypatch.setattr(sensitive, "category", lambda text: checked.append(text) or (
        "religion" if "Ramadan" in text else None))
    st = memory.state(lib)
    assert len(checked) == 5 and [x["id"] for x in st["items"] if x.get("held")] == ["c"]
    assert json.loads(lib.get_meta(memory.KEY))[memory.SCREENED] == sensitive.VERSION


def test_a_course_note_an_older_filter_marked_is_sent_again(lib):
    """(The second review of 22 Dec 2026) A course note kept by 5.0.1 to 5.2.0 that VERSION 5 or 6 marked ("Has a
    cancer biology exam on Monday", "Psikiyatri dersi alıyor"): checked again under this version, its mark goes and it
    is in chats and Make again; a disclosure stays marked."""
    def note(i, text, at):
        return {"id": i, "text": text, "kind": "goal", "course_id": "", "source": "chat", "at": at, "held": "health"}
    lib.set_meta(memory.KEY, json.dumps({"on": True, memory.SCREENED: 6, "items": [
        note("a", "Has a cancer biology exam on Monday", 3.0), note("b", "Psikiyatri dersi alıyor", 2.0),
        note("c", "Has ADHD and wants short steps", 1.0)]}, ensure_ascii=False))
    st = memory.state(lib)
    assert {x["id"]: x.get("held") for x in st["items"]} == {"a": None, "b": None, "c": "health"}
    block, make = memory.prompt_block(lib), memory.make_block(lib, local=False)
    assert "Has a cancer biology exam on Monday" in block and "Psikiyatri dersi alıyor" in make
    assert "ADHD" not in block and "ADHD" not in make
    assert sensitive.VERSION >= 7 and json.loads(lib.get_meta(memory.KEY))[memory.SCREENED] == sensitive.VERSION


def test_a_new_version_of_the_filter_marks_both_ways_and_deletes_nothing(lib):
    """Notes checked by an older version of the filter (VERSION 7 refused these two course notes, which are in the
    genuine set of test_memory_notes_corpus; the third is kept here as if it had passed): the course notes lose their
    mark and are sent again, the disclosure gets one, and all three stay."""
    def note(i, text, at, held=None):
        x = {"id": i, "text": text, "kind": "struggle", "course_id": "", "source": "chat", "at": at}
        return dict(x, held=held) if held else x
    lib.set_meta(memory.KEY, json.dumps({"on": True, memory.SCREENED: sensitive.VERSION - 1, "items": [
        note("a", "ADHD in preschool children: report due 15 December.", 3.0, "health"),
        note("b", "İlaç dozu hesaplamada mL/saat dönüşümünde hata yapıyor.", 2.0, "health"),
        note("c", "Has ADHD, wants short steps", 1.0)]}, ensure_ascii=False))
    st = memory.state(lib)
    held = {x["id"]: x.get("held") for x in st["items"]}
    assert held["a"] is None and held["b"] is None and held["c"]
    raw = json.loads(lib.get_meta(memory.KEY))
    assert raw[memory.SCREENED] == sensitive.VERSION and [x["id"] for x in raw["items"]] == ["a", "b", "c"]
    assert raw["items"][2]["held"] == held["c"] and "held" not in raw["items"][0]
    block, make = memory.prompt_block(lib), memory.make_block(lib, local=False)
    for words in ("ADHD in preschool children", "İlaç dozu hesaplamada"):
        assert words in block and words in make
    assert "short steps" not in block and "short steps" not in make


def test_an_edit_that_passes_sends_the_note_again_and_one_that_doesnt_leaves_it_held(lib):
    _kept_before(lib)
    memory.state(lib)
    with pytest.raises(memory.Refused):
        memory.update(lib, "b", "Diyabetim var")                               # (the same detail: still held)
    assert next(x for x in memory.state(lib)["items"] if x["id"] == "b")["held"] == "health"
    x = memory.update(lib, "b", "Wants slow explanations before exams")
    assert "held" not in x and x["source"] == "student"
    assert "- (struggle) Wants slow explanations before exams" in memory.prompt_block(lib)
    assert "held" not in json.loads(lib.get_meta(memory.KEY))["items"][1]
    # deleting one is the student's: it goes, the others stay
    assert memory.remove(lib, "c")
    assert [x["id"] for x in memory.state(lib)["items"]] == ["e", "d", "b", "a"]


def test_a_held_note_is_never_replaced_and_takes_no_room(lib):
    _kept_before(lib)

    def items():
        return {x["id"]: x for x in memory.state(lib)["items"]}
    # a note that says nearly the same as a held one: kept beside it, the held one stays (it is the student's to
    # delete), and nothing is kept for Undo to bring it back over the new one
    new = memory.add(lib, "Yavaş anlat", "struggle")
    assert new and "replaced" not in new and items()["b"]["held"] == "health" and new["id"] in items()
    # many notes: the oldest go, never a held one
    for i in range(memory.MOST + 3):
        memory.add(lib, f"Keeps revision notebook number{i}x for chapter{i}y every week{i}z", "habit")
    got = items()
    assert {"b", "c"} <= set(got) and len([x for x in got.values() if not x.get("held")]) == memory.MOST


def test_undo_brings_back_a_copy_kept_before_held(lib):
    _kept_before(lib)
    assert memory.remove(lib, "e", restore=True)                              # (Undo under the answer that kept "e")
    f = next(x for x in memory.state(lib)["items"] if x["id"] == "f")
    assert f["held"] == "health" and "heart" not in memory.prompt_block(lib)


def test_a_note_that_came_in_some_other_way_is_still_never_sent(lib):
    """Marked as checked with this version, but a note that holds health (a library changed by hand): no request
    carries it all the same, and a Make job gathered before 5.3.0 and picked up again leaves out its line."""
    memory.add(lib, "Wants short answers", "preference")
    raw = json.loads(lib.get_meta(memory.KEY))
    raw["items"].append({"id": "h", "text": "Has ADHD", "kind": "habit", "source": "chat", "at": time.time()})
    lib.set_meta(memory.KEY, json.dumps(raw))
    assert "ADHD" not in memory.prompt_block(lib) and "ADHD" not in memory.make_block(lib, "", local=False)
    old = {"student": "\n".join([memory.MAKE_HEAD, "- (struggle) Struggles with Bayes denominators",
                                 "- (habit) Takes Ritalin before class"])}
    assert memory.in_prompt(old) == "\n" + "\n".join([memory.MAKE_HEAD, "- (struggle) Struggles with Bayes denominators"])
    assert memory.in_prompt({"student": "\n".join([memory.MAKE_HEAD, "- (habit) Takes Ritalin before class"])}) == ""


def test_what_the_student_is_told_in_turkish(lib):
    _kept_before(lib)
    i18n.set_language("tr")
    try:
        assert memory.refused_text() == "Kaydedilmedi: notlarda sağlık, din, köken ya da benzeri bilgiler tutulamaz."
        why = {x["id"]: x.get("held_why") for x in memory.state(lib)["items"]}
        assert why["b"] == "Yapay zekaya gönderilmiyor: hassas bir konuya değiniyor gibi (sağlık). O kısmı çıkarıp düzenle ya da sil."
        assert "(din, mezhep ya da inanç)" in why["c"]
    finally:
        i18n.set_language("en")


def test_the_turkish_reason_reads_the_same_way_for_every_category(lib):
    """(5.3 screens) "sağlık ile ilgili bilgi içeriyor gibi" read stiffly, and no one suffix after {what} fits all twelve
    Turkish labels: the category now stands in brackets after a sentence that needs no ending on it. Every label, and the
    words used when a category has none, fills it as a whole phrase."""
    lib.set_meta(memory.KEY, json.dumps({"on": True, memory.SCREENED: sensitive.VERSION, "items": [
        {"id": c, "text": f"Note {c}", "kind": "habit", "course_id": "", "source": "chat", "at": float(i), "held": c}
        for i, c in enumerate([*sensitive.CATEGORIES, "unknown"])]}))
    i18n.set_language("tr")
    try:
        labels = {c: i18n.t(sensitive.LABELS[c]) for c in sensitive.CATEGORIES}
        labels["unknown"] = "sağlık, inanç ya da benzeri bilgiler"
        why = {x["id"]: x["held_why"] for x in memory.state(lib)["items"]}
    finally:
        i18n.set_language("en")
    assert len(why) == 13 and all(labels[c] != sensitive.LABELS.get(c) for c in sensitive.CATEGORIES)   # (all Turkish)
    for c, said in why.items():
        assert said == f"Yapay zekaya gönderilmiyor: hassas bir konuya değiniyor gibi ({labels[c]}). O kısmı çıkarıp düzenle ya da sil."
        assert "ile ilgili" not in said and "{" not in said
