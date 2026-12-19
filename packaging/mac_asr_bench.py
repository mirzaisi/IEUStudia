"""How fast and how well large-v3-turbo transcribes on a Mac: the app's own engine on Apple's GPU (CTranslate2 Metal,
device "mps"), the same engine on the processor, and mlx-whisper (Apple's MLX).

Run it on your own Mac
----------------------
An Apple silicon Mac (M1 or newer) with macOS 14 or newer, about 10 GB of free disk and uv
(https://docs.astral.sh/uv/). In a Terminal, one command (it takes 30 to 120 minutes; keep the Mac plugged in and
awake, and close other apps):

    git clone https://github.com/mirzaisi/IEUStudia && cd IEUStudia && uv sync && uv pip install ctranslate2==4.9.4 jiwer && .venv/bin/python packaging/mac_asr_bench.py

(Until this script is on the main branch, write ``git clone -b mac-bench`` instead of ``git clone``.)
The results are in ``mac-asr-bench/results.md`` (a table) and ``mac-asr-bench/results.json``: please send both. Nothing
of yours is read or sent anywhere; the speech is made by your Mac's own ``say`` voices from the texts below, and the
models (about 3.3 GB) come from Hugging Face. ``--help`` lists the options (``--budget-min`` limits the time).

What it does
------------
1. Notes the hardware: macOS, chip, memory, the GPU (GitHub's runner has an "Apple Paravirtual device", not a real M
   chip, so its times only show the order of things, not a student's Mac).
2. Makes about 10 minutes of an English lecture (two voices taking turns) and about as much of a Turkish one (when a
   Turkish voice is installed) with ``say``, 16 kHz mono, plus a copy with noise at 15 dB SNR (fixed seed). The texts
   are also the reference transcripts.
3. Runs each candidate in its own process under ``/usr/bin/time -l`` (peak memory): the model loads, a 2-minute
   excerpt is transcribed (cold: the GPU's kernels are built then), often once more (warm), then the whole file.
   The candidates: a probe of CTranslate2's generate() on Metal with the app's arguments one at a time (if the app's
   own fails, the change that works is used for the app's later candidates and named in the table); the app's engine
   on Metal (also with batches of 8 and 16, English only, and CTranslate2 4.9.3); plain faster-whisper on Metal; the
   app's engine on the processor (the 2-minute excerpt only); mlx-whisper.
4. Scores the words (WER, and CER for Turkish, with jiwer after the same normalising on both sides: case,
   punctuation, numbers written as digits) and writes results.json and results.md (also to GitHub's job summary).

A candidate that fails is written down as failed; the run goes on. ``--budget-min`` stops starting new candidates
when the time is up (the most important ones run first).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time
import traceback
import unicodedata
import wave
from pathlib import Path
from typing import Any, Optional

SCRIPT = Path(__file__).resolve()
REPO = SCRIPT.parents[1]
SRC = REPO / "src"
SR = 16000
APP_MODEL = "large-v3-turbo"
# Hugging Face revisions, pinned so every run (and the GitHub cache) uses the same weights. The CT2 repo is read from
# the app (engine/models.py MODEL_PRESETS); a repo not pinned here is taken at "main".
PINS = {
    "mobiuslabsgmbh/faster-whisper-large-v3-turbo": "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
    "mlx-community/whisper-large-v3-turbo": "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb",
}
MLX_REPO = "mlx-community/whisper-large-v3-turbo"
MLX_WHISPER = "mlx-whisper==0.4.3"
EXCERPT_S = 120.0
NOISE_SNR_DB = 15.0
NOISE_SEED = 15
GAP_S = 0.7                       # silence between two paragraphs
SAY_RATE = 150                   # words a minute (a calm lecturer)
RUN_CAP_S = 45 * 60               # one candidate's process at most

# ---------------------------------------------------------------------------------------------------- the lectures
# Written for this benchmark (no recordings of anyone). Numbers are written as words, the way `say` reads them.
EN_PARAGRAPHS = [
    "Good morning everyone, and welcome back. Last week we finished our discussion of resistive circuits, and today "
    "we are going to start something new: circuits that contain energy storage elements. In particular, we will look "
    "at the capacitor and the inductor, and we will see how a circuit with one of these elements responds when we "
    "suddenly change its input. These are called first order circuits, because the equation that describes them is a "
    "first order differential equation. Before we begin, please make sure you have the handout from the course page, "
    "because I will refer to the figures on it several times. If you missed the previous lecture, the recording is "
    "available, and I strongly recommend that you watch it before the quiz next Thursday.",

    "Let us start with the capacitor. A capacitor is made of two conducting plates separated by an insulating "
    "material, which we call the dielectric. When we apply a voltage across the plates, positive charge collects on "
    "one plate and an equal amount of negative charge collects on the other. The amount of charge is proportional to "
    "the voltage, and the constant of proportionality is the capacitance, measured in farads. One farad is a very "
    "large capacitance, so in practice you will mostly see microfarads and nanofarads. The most important relation "
    "for us is the current through the capacitor. The current is equal to the capacitance multiplied by the rate of "
    "change of the voltage. This tells us something very useful: if the voltage does not change, no current flows.",

    "So what happens in direct current conditions? After a long time, when every voltage in the circuit has settled "
    "to a constant value, the derivative of the capacitor voltage is zero, and therefore the current through it is "
    "zero as well. In other words, at steady state a capacitor behaves like an open circuit. Keep this in mind, "
    "because it is the key to solving almost every problem in this chapter. The second important fact is that the "
    "voltage across a capacitor cannot change instantly. If it did, the derivative would be infinite, and we would "
    "need an infinite current, which is not physically possible. This is why we say that the capacitor voltage is "
    "continuous, and we use this property to find the initial conditions of a circuit right after a switch moves.",

    "Now let us build the simplest circuit we can. Take a voltage source of twelve volts, a switch, a resistor of four "
    "kilo ohms and a capacitor of fifty microfarads, all connected in series. At time zero the switch closes. Before "
    "that moment the capacitor is completely discharged, so its voltage is zero. Right after the switch closes, the "
    "capacitor voltage is still zero, because it cannot jump. That means the whole source voltage appears across the "
    "resistor, and the initial current is twelve volts divided by four kilo ohms, which is three milliamperes. As "
    "time goes on, the capacitor charges, its voltage rises, the voltage across the resistor falls, and the current "
    "slowly decreases toward zero.",

    "If we write Kirchhoff's voltage law around the loop, we get a first order differential equation for the "
    "capacitor voltage. The solution has a very characteristic shape. The voltage starts at zero and rises toward the "
    "final value of twelve volts, but it never quite reaches it. It approaches the final value exponentially. The "
    "speed of this approach is set by a single number, the time constant, which is the product of the resistance and "
    "the capacitance. In our example, four kilo ohms times fifty microfarads gives a time constant of two hundred "
    "milliseconds. After one time constant the voltage has covered about sixty three percent of the distance to its "
    "final value, and after five time constants we usually say the transient is over.",

    "Here is a general recipe that works for every first order circuit, and I want you to memorise it. First, find "
    "the initial value of the capacitor voltage or the inductor current, using the circuit just before the switch "
    "moves. Second, find the final value, using the circuit after a very long time, where capacitors are open "
    "circuits and inductors are short circuits. Third, find the time constant, by turning off all independent sources "
    "and computing the equivalent resistance seen by the storage element. Then the answer is simply the final value "
    "plus the difference between the initial and the final values, multiplied by a decaying exponential. With these "
    "three numbers you can write down the complete response without solving any differential equation.",

    "Let me now turn to the inductor, which is the dual of the capacitor. An inductor is usually a coil of wire, and "
    "it stores energy in its magnetic field. The voltage across an inductor is equal to the inductance multiplied by "
    "the rate of change of the current. Notice how the roles of voltage and current are exchanged compared to the "
    "capacitor. As a result, at steady state an inductor behaves like a short circuit, and the current through an "
    "inductor cannot change instantly. The time constant of a circuit with a resistor and an inductor is the "
    "inductance divided by the resistance. A common mistake on exams is to multiply them instead, so please be "
    "careful with this.",

    "Let us do a quick example with an inductor. Suppose a current of two amperes has been flowing through an "
    "inductor of half a henry for a long time. At time zero a switch opens, and the inductor is left connected only "
    "to a resistor of ten ohms. The current cannot change instantly, so right after the switch opens the current is "
    "still two amperes, and it now flows through the resistor. The voltage across the resistor jumps to twenty volts. "
    "The final current is zero, because there is no source left. The time constant is half a henry divided by ten "
    "ohms, which is fifty milliseconds. So the current decays from two amperes to zero, and after about a quarter of "
    "a second it is practically gone.",

    "Now I want to change topic for the second half of the lecture and talk about a mathematical tool we will need "
    "very soon, namely the Fourier series. The idea, which goes back to Joseph Fourier, is that any reasonable "
    "periodic signal can be written as a sum of sines and cosines. The frequencies of these sines and cosines are "
    "integer multiples of the fundamental frequency, which is one over the period. The first term is a constant, "
    "which is simply the average value of the signal over one period. Then come the harmonics. The first harmonic has "
    "the same frequency as the signal itself, the second harmonic has twice that frequency, and so on.",

    "How do we find the coefficients? We use a property called orthogonality. If you multiply two different "
    "harmonics and integrate the product over one full period, the result is zero. This means that when we multiply "
    "the whole series by one particular cosine and integrate, every term disappears except the one we are looking "
    "for. So each coefficient is just an integral of the signal multiplied by a sine or a cosine, divided by half the "
    "period. In practice you will rarely compute these integrals by hand for complicated signals, but you must be "
    "able to do it for simple shapes such as the square wave, the triangle wave and the sawtooth.",

    "Let us look at the square wave, which switches between plus one and minus one. Because it is an odd function, "
    "all the cosine coefficients are zero, and only the sine terms remain. If you work out the integrals, you will "
    "find that the even harmonics vanish as well, and the odd harmonics have amplitudes of four over pi, divided by "
    "the harmonic number. So the series contains the first, third, fifth and seventh harmonics, with amplitudes that "
    "decrease slowly. If you add only a few terms and plot the sum, you will see a shape that looks more and more "
    "like a square wave, but with small ripples near the jumps. Those ripples never disappear completely, and this is "
    "known as the Gibbs phenomenon.",

    "Why does this matter for circuits? Because we already know how to analyse a circuit when the input is a single "
    "sinusoid, using phasors. If the input is a square wave, we can split it into its harmonics, find the response to "
    "each harmonic separately, and then add the responses together, thanks to the principle of superposition. For "
    "example, if a square wave drives the low pass filter made of our resistor and capacitor, the higher harmonics "
    "are attenuated more strongly than the lower ones, and the output looks smoother and rounder. That is the main "
    "idea for today. For next week, please solve problems one to eight at the end of chapter seven, and read the "
    "first two sections of the chapter on sinusoidal steady state. Thank you, and see you on Monday.",
]

TR_PARAGRAPHS = [
    "Herkese günaydın arkadaşlar. Geçen hafta limit kavramını konuşmuştuk, bugün ise türev konusuna başlıyoruz. "
    "Türev, matematiğin belki de en önemli araçlarından biri, çünkü bir büyüklüğün ne kadar hızlı değiştiğini "
    "anlatıyor. Mühendislikte, fizikte ve ekonomide sürekli karşınıza çıkacak. Dersin sonunda size birkaç soru "
    "vereceğim, onları gelecek haftaya kadar çözmenizi istiyorum. Ders notları sistemde var, lütfen derse gelmeden "
    "önce bir göz atın. Bir de duyuru yapayım: ara sınav kasım ayının son haftasında olacak ve bugünkü konu da sınava "
    "dahil. Sorusu olan varsa dersin sonunda ya da ofis saatlerimde gelebilir. Şimdi tahtaya bakalım ve basit bir "
    "örnekle başlayalım.",

    "Bir araba düşünün. Araba bir şehirden başka bir şehre gidiyor ve iki saatte yüz altmış kilometre yol alıyor. "
    "Ortalama hızı nedir? Tabii ki yolu zamana böleriz, yani saatte seksen kilometre. Ama bu sadece ortalama hız. "
    "Araba yolculuk boyunca bazen hızlanmış, bazen yavaşlamış, belki bir yerde durmuştur. Peki tam olarak bir anda, "
    "mesela yolculuğun birinci saatinde arabanın hızı neydi? İşte bu soruyu cevaplamak için zaman aralığını "
    "küçültmemiz gerekiyor. Aralığı ne kadar küçültürsek, ortalama hız o kadar anlık hıza yaklaşır. Aralığın uzunluğu "
    "sıfıra giderken bu oranın limiti, bize anlık hızı verir. Türevin tanımı tam olarak budur.",

    "Şimdi bunu genel olarak yazalım. Elimizde bir f fonksiyonu olsun. Fonksiyonun x noktasındaki türevi, f'nin x "
    "artı h noktasındaki değeri eksi x noktasındaki değeri, bölü h ifadesinin, h sıfıra giderken limitidir. Bu limit "
    "varsa fonksiyon o noktada türevlenebilir diyoruz. Geometrik olarak bakarsak, bu oran eğri üzerindeki iki "
    "noktadan geçen kesen doğrunun eğimidir. İki nokta birbirine yaklaştıkça kesen doğru, eğriye o noktada teğet olan "
    "doğruya dönüşür. Dolayısıyla türev, teğet doğrusunun eğimidir. Bu yorum çok önemli, çünkü bir fonksiyonun nerede "
    "arttığını, nerede azaldığını ve nerede en büyük ya da en küçük değerini aldığını bu sayede anlayabiliyoruz.",

    "Basit bir örnek yapalım. Fonksiyonumuz x kare olsun. Tanımı kullanırsak, x artı h'nin karesi eksi x kare, bölü "
    "h ifadesini hesaplamamız gerekir. Parantezi açtığımızda x kare artı iki x h artı h kare elde ederiz. x kareler "
    "birbirini götürür, geriye iki x h artı h kare kalır. Bunu h'ye böldüğümüzde iki x artı h buluruz. Şimdi h sıfıra "
    "giderken limit alırsak sonuç iki x olur. Yani x karenin türevi iki x'tir. Mesela x eşittir üç noktasında eğrinin "
    "eğimi altıdır. Aynı yöntemle x küpün türevinin üç x kare olduğunu gösterebilirsiniz. Bunu ödev olarak size "
    "bırakıyorum, lütfen tanımı kullanarak çözün.",

    "Her seferinde limit hesaplamak tabii ki çok yorucu. Bu yüzden türev alma kurallarını öğreneceğiz. Birinci kural "
    "sabit sayının türevinin sıfır olmasıdır. İkinci kural kuvvet kuralı: x üzeri n'nin türevi n çarpı x üzeri n eksi "
    "birdir. Üçüncüsü toplam kuralı: iki fonksiyonun toplamının türevi, türevlerinin toplamına eşittir. Bir de çarpım "
    "kuralı ve bölüm kuralı var. Çarpım kuralına göre iki fonksiyonun çarpımının türevi, birincinin türevi çarpı "
    "ikinci, artı birinci çarpı ikincinin türevidir. Öğrencilerin en sık yaptığı hata, çarpımın türevini türevlerin "
    "çarpımı sanmaktır. Lütfen sınavda bu hatayı yapmayın, çünkü bu hata her yıl çok puan kaybettiriyor.",

    "Son olarak zincir kuralından bahsedelim, çünkü en çok kullanacağınız kural bu olacak. Bir fonksiyonun içinde "
    "başka bir fonksiyon varsa, yani bileşke fonksiyon söz konusuysa, önce dıştaki fonksiyonun türevini alırız, "
    "içerisini olduğu gibi bırakırız, sonra bunu içteki fonksiyonun türeviyle çarparız. Örneğin üç x artı bir "
    "ifadesinin beşinci kuvvetini düşünelim. Dış fonksiyonun türevi beş çarpı aynı ifadenin dördüncü kuvveti olur. İç "
    "fonksiyonun türevi ise üçtür. Sonuç olarak türev on beş çarpı üç x artı birin dördüncü kuvvetidir. Zincir "
    "kuralını iyi anlamadan integral konusuna geçmeniz çok zor olur, o yüzden bol bol alıştırma yapın.",

    "Türevin günlük hayatta nerede kullanıldığını merak edenler olabilir. Bir şirket düşünün, ürettiği ürün sayısına "
    "göre kârını hesaplayan bir fonksiyonu var. Kârın en büyük olduğu üretim miktarını bulmak için bu fonksiyonun "
    "türevini alır, türevi sıfıra eşitleriz. Çünkü eğrinin tepe noktasında teğet doğru yataydır, yani eğimi sıfırdır. "
    "Aynı fikir mühendislikte de geçerli. Bir köprünün en az malzemeyle en dayanıklı şekilde nasıl yapılacağı, bir "
    "kutunun en büyük hacmi için kenarlarının ne kadar olması gerektiği, hep bu tür sorulardır. Fizikte ise konumun "
    "zamana göre türevi hızı, hızın türevi de ivmeyi verir. Yani Newton'un hareket yasalarını yazabilmek için bile "
    "türev bilmemiz gerekiyor.",

    "Burada küçük bir uyarı yapmak istiyorum. Her fonksiyon her noktada türevlenebilir değildir. Örneğin mutlak değer "
    "fonksiyonunu düşünün. Sıfır noktasında grafiğin bir köşesi var. Soldan yaklaştığımızda eğim eksi bir, sağdan "
    "yaklaştığımızda ise artı bir oluyor. Sağdan ve soldan limitler birbirine eşit olmadığı için bu noktada türev "
    "yoktur. Bir başka önemli bilgi de şu: türevlenebilen her fonksiyon süreklidir, ama sürekli olan her fonksiyon "
    "türevlenebilir değildir. Mutlak değer fonksiyonu bunun en güzel örneğidir, çünkü sıfırda sürekli ama "
    "türevlenebilir değil. Sınavlarda bu ayrımı soran sorular sık sık çıkıyor, o yüzden lütfen iyi anlayın.",

    "Şimdi dersin ikinci kısmında biraz devre analizine geçelim, çünkü elektrik mühendisliği bölümündeki arkadaşlar "
    "bu konuları devre derslerinde de görecekler. Kirchhoff'un akım yasası der ki bir düğüme giren akımların toplamı, "
    "o düğümden çıkan akımların toplamına eşittir. Bu aslında yükün korunumundan başka bir şey değildir. Kirchhoff'un "
    "gerilim yasası ise kapalı bir çevre boyunca gerilimlerin toplamının sıfır olduğunu söyler. Bu da enerjinin "
    "korunumuyla ilgilidir. Bu iki yasa ve Ohm yasası ile, yani gerilimin akım çarpı dirence eşit olduğunu söyleyen "
    "yasa ile, direnç içeren her devreyi çözebilirsiniz.",

    "Bir örnek verelim. On iki voltluk bir kaynağa seri bağlı iki direnç düşünün. Birinci direnç dört ohm, ikinci "
    "direnç iki ohm olsun. Toplam direnç altı ohm olur. Ohm yasasına göre devreden geçen akım, on iki bölü altı, yani "
    "iki amperdir. Birinci direnç üzerindeki gerilim iki amper çarpı dört ohm, yani sekiz volttur. İkinci direnç "
    "üzerindeki gerilim ise dört volttur. Sekiz ile dördü topladığımızda on iki volt elde ediyoruz, bu da kaynağın "
    "gerilimine eşit. Gördüğünüz gibi Kirchhoff'un gerilim yasası sağlanıyor. Bu tür basit kontrolleri her zaman "
    "yapın, çünkü hesap hatalarını yakalamanın en kolay yolu budur.",

    "Peki türev bu devrelerle nasıl ilişkili? Kondansatör ve bobin gibi elemanlar devreye girdiğinde, akım ile "
    "gerilim arasındaki ilişki artık basit bir çarpım değil, bir türev oluyor. Kondansatörün akımı, kapasite çarpı "
    "gerilimin zamana göre türevidir. Yani bugün öğrendiğimiz türev kavramı, gelecek dönem devre derslerinde "
    "doğrudan karşınıza çıkacak. Bugünlük bu kadar. Gelecek hafta türevin uygulamalarına, yani maksimum ve minimum "
    "problemlerine geçeceğiz. Kitaptaki üçüncü bölümün sonundaki ilk on soruyu çözmenizi istiyorum. Herkese iyi "
    "çalışmalar, haftaya görüşmek üzere.",
]

# ---------------------------------------------------------------------------------------------------- scoring
EN_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
           "seventeen eighteen nineteen").split()
EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
TR_ONES = "sıfır bir iki üç dört beş altı yedi sekiz dokuz".split()
TR_TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]


def en_words(n: int) -> str:
    """An English number in words, without "and": 125 -> "one hundred twenty five"."""
    if n < 20:
        return EN_ONES[n]
    if n < 100:
        return EN_TENS[n // 10] + ("" if n % 10 == 0 else " " + EN_ONES[n % 10])
    if n < 1000:
        return EN_ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + en_words(n % 100))
    for div, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= div:
            return en_words(n // div) + " " + name + ("" if n % div == 0 else " " + en_words(n % div))
    raise AssertionError(n)


def tr_words(n: int) -> str:
    """A Turkish number in words: 1250 -> "bin iki yüz elli"."""
    if n == 0:
        return "sıfır"
    parts: list[str] = []
    for div, name in ((10 ** 9, "milyar"), (10 ** 6, "milyon"), (1000, "bin")):
        q, n = divmod(n, div)
        if q:
            parts.append(name if div == 1000 and q == 1 else tr_words(q) + " " + name)
    h, n = divmod(n, 100)
    if h:
        parts.append("yüz" if h == 1 else TR_ONES[h] + " yüz")
    tens, ones = divmod(n, 10)
    if tens:
        parts.append(TR_TENS[tens])
    if ones:
        parts.append(TR_ONES[ones])
    return " ".join(parts)


def _int_words(digits: str, lang: str) -> str:
    if len(digits) > 12:                  # a long digit string: read digit by digit
        return " ".join(_int_words(d, lang) for d in digits)
    return (tr_words if lang == "tr" else en_words)(int(digits))


_UNSURE = re.compile(r"\[unclear, may be wrong: ([^\]]*)\]")


def normalise(text: str, lang: str) -> str:
    """Text as it is scored: the app's "[unclear]" marks out (a guess keeps its words), lower case (Turkish dotted and
    dotless i kept apart), numbers in digits written as words, apostrophes, hyphens and punctuation out."""
    s = unicodedata.normalize("NFC", text or "")
    s = _UNSURE.sub(r" \1 ", s).replace("[unclear]", " ")
    if lang == "tr":
        s = s.replace("I", "ı").replace("İ", "i")
    s = s.lower().translate(str.maketrans("âîûʼ’‘`", "aiu''''"))
    if lang == "tr":
        s = re.sub(r"(?<=\d)\s*km\b|\bkm\b", " kilometre", s)
        s = re.sub(r"%\s*(\d)", r"yüzde \1", s)
        s = re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", s)                 # 1.000 -> 1000
        s = re.sub(r"(\d+),(\d+)", lambda m: f"{_int_words(m[1], lang)} virgül {_int_words(m[2], lang)}", s)
    else:
        s = re.sub(r"(\d)\s*%", r"\1 percent", s)
        s = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", s)                  # 1,000 -> 1000
        s = re.sub(r"(\d+)\.(\d+)", lambda m: f"{_int_words(m[1], lang)} point "
                                               + " ".join(EN_ONES[int(d)] for d in m[2]), s)
    s = re.sub(r"\d+", lambda m: f"{_int_words(m[0], lang)}", s)
    s = s.replace("'", "")
    s = re.sub(r"[^\w\s]|_", " ", s)
    return " ".join(s.split())


def _edits(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def score(reference: str, hypothesis: str, lang: str) -> dict[str, Any]:
    """WER (and CER) in percent after normalise(); jiwer when it is installed, else the same edit distance here."""
    ref, hyp = normalise(reference, lang), normalise(hypothesis, lang)
    if not ref:
        return {}
    try:
        import jiwer

        wer, cer = jiwer.wer(ref, hyp or "<empty>"), jiwer.cer(ref, hyp or "<empty>")
    except ImportError:
        wer = _edits(ref.split(), hyp.split()) / len(ref.split())
        cer = _edits(list(ref), list(hyp)) / len(ref)
    return {"wer": round(100 * wer, 2), "cer": round(100 * cer, 2), "ref_words": len(ref.split()),
            "hyp_words": len(hyp.split())}


def garbage(text: str) -> dict[str, int]:
    """Signs of a broken decode: the app's "[unclear]" marks (passages it found no sense in) and runs of "!!!!" (token
    0 over and over: what float16 overflowing on the GPU gives)."""
    return {"unclear": text.count("[unclear"), "bangs": len(re.findall(r"!{4,}", text))}


def parse_time_l(text: str) -> dict[str, Any]:
    """Peak memory from macOS's ``/usr/bin/time -l`` (bytes there), in MB."""
    out: dict[str, Any] = {}
    for key, pattern in (("peak_rss_mb", r"^\s*(\d+)\s+maximum resident set size"),
                         ("peak_footprint_mb", r"^\s*(\d+)\s+peak memory footprint")):
        m = re.search(pattern, text, re.M)
        if m:
            out[key] = round(int(m[1]) / 2 ** 20)
    m = re.search(r"^\s*([\d.]+)\s+real\s+([\d.]+)\s+user\s+([\d.]+)\s+sys", text, re.M)
    if m:
        out.update(wall_s=float(m[1]), user_s=float(m[2]), sys_s=float(m[3]))
    return out


# ---------------------------------------------------------------------------------------------------- helpers
def sh(cmd: list[str], timeout: float = 120) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        return f"(failed: {exc})"


def read_wav(path: Path) -> Any:
    import numpy as np

    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2, path
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def write_wav(path: Path, samples: Any) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(samples.astype("<i2").tobytes())


def say_voices() -> list[tuple[str, str]]:
    """(name, locale) of the voices `say` has."""
    out = []
    for line in sh(["say", "-v", "?"]).splitlines():
        m = re.match(r"^(.+?)\s+([a-z]{2,3}_[A-Za-z0-9]{2,4})\s+#", line)
        if m:
            out.append((m[1].strip(), m[2]))
    return out


def pick_voices(voices: list[tuple[str, str]]) -> tuple[list[str], Optional[str]]:
    names = {n for n, _ in voices}
    en = [v for v in ("Samantha", "Daniel") if v in names]
    for n, loc in voices:
        if len(en) >= 2:
            break
        if loc in ("en_US", "en_GB") and n not in en and "(" not in n:
            en.append(n)
    tr = "Yelda" if "Yelda" in names else next((n for n, loc in voices if loc == "tr_TR"), None)
    return en, tr


def model_repo() -> str:
    sys.path.insert(0, str(SRC))
    from studia.engine.models import MODEL_PRESETS

    return MODEL_PRESETS[APP_MODEL]["repo"]


def cache_key() -> str:
    ct2 = model_repo()
    return f"mac-asr-models-{PINS.get(ct2, 'main')[:12]}-{PINS.get(MLX_REPO, 'main')[:12]}"


# ---------------------------------------------------------------------------------------------------- audio
def make_lecture(name: str, paragraphs: list[str], voices: list[str], work: Path, lang: str) -> dict[str, Any]:
    """The lecture spoken by ``voices`` taking turns per paragraph, with its 2-minute excerpt (whole paragraphs) and
    the noisy copies. Returns the files and reference texts."""
    import numpy as np

    folder = work / "audio" / name
    folder.mkdir(parents=True, exist_ok=True)
    pieces, durations = [], []
    gap = np.zeros(int(GAP_S * SR), dtype=np.int16)
    for i, text in enumerate(paragraphs):
        voice = voices[i % len(voices)]
        txt, aiff, wav = folder / f"p{i:02d}.txt", folder / f"p{i:02d}.aiff", folder / f"p{i:02d}.wav"
        txt.write_text(text, encoding="utf-8")
        subprocess.run(["say", "-v", voice, "-r", str(SAY_RATE), "-f", str(txt), "-o", str(aiff)], check=True,
                       timeout=600)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(wav)], check=True,
                       timeout=600)
        x = read_wav(wav)
        pieces += [x, gap]
        durations.append(len(x) / SR + GAP_S)
    full = np.concatenate([gap] + pieces)
    k, total = 0, GAP_S
    while k < len(paragraphs) and total < EXCERPT_S:
        total += durations[k]
        k += 1
    cut = int(round(total * SR))
    x = full.astype(np.float64)
    speech = x[np.abs(x) > 0]
    power = float(np.mean(speech ** 2)) if speech.size else 1.0
    rng = np.random.default_rng(NOISE_SEED)
    noise = rng.normal(0.0, (power / 10 ** (NOISE_SNR_DB / 10)) ** 0.5, len(x))
    noisy = np.clip(np.round(x + noise), -32768, 32767).astype(np.int16)
    files = {"clean": folder / "full.wav", "clean_excerpt": folder / "excerpt.wav",
             "noisy": folder / "full-noisy.wav", "noisy_excerpt": folder / "excerpt-noisy.wav"}
    write_wav(files["clean"], full)
    write_wav(files["clean_excerpt"], full[:cut])
    write_wav(files["noisy"], noisy)
    write_wav(files["noisy_excerpt"], noisy[:cut])
    return {"lang": lang, "voices": voices, "files": {k: str(v) for k, v in files.items()},
            "seconds": round(len(full) / SR, 1), "excerpt_seconds": round(cut / SR, 1), "excerpt_paragraphs": k,
            "reference": " ".join(paragraphs), "reference_excerpt": " ".join(paragraphs[:k]),
            "words": len(" ".join(paragraphs).split())}


# ---------------------------------------------------------------------------------------------------- models
def fetch_models(work: Path, want_mlx: bool) -> dict[str, Any]:
    """The app's CT2 model (in a test STUDIA_HOME, linked to the Hugging Face cache, as the app finds its own
    download) and MLX's weights, at the pinned revisions."""
    from huggingface_hub import snapshot_download

    sys.path.insert(0, str(SRC))
    from studia.engine.models import MODEL_FILE_PATTERNS

    out: dict[str, Any] = {}
    repo = model_repo()
    t0 = time.monotonic()
    snap = Path(snapshot_download(repo, revision=PINS.get(repo, "main"), allow_patterns=MODEL_FILE_PATTERNS))
    own = work / "studia-home" / "models" / APP_MODEL
    own.mkdir(parents=True, exist_ok=True)
    for f in snap.iterdir():
        link = own / f.name
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(f.resolve())
    (own / ".complete").write_text(json.dumps({"repo": repo}), encoding="utf-8")
    out["ct2"] = {"repo": repo, "revision": snap.name, "seconds": round(time.monotonic() - t0, 1)}
    if want_mlx:
        t0 = time.monotonic()
        try:
            snap = Path(snapshot_download(MLX_REPO, revision=PINS.get(MLX_REPO, "main")))
            out["mlx"] = {"repo": MLX_REPO, "revision": snap.name, "path": str(snap),
                          "seconds": round(time.monotonic() - t0, 1)}
        except Exception as exc:  # noqa: BLE001
            out["mlx"] = {"repo": MLX_REPO, "error": repr(exc)[:500]}
    return out


def mlx_python(work: Path, log: Path) -> Path:
    """A separate environment for mlx-whisper (its torch and numba stay out of the app's)."""
    venv = work / "mlx-venv"
    py = venv / "bin" / "python"
    if py.exists():
        return py
    uv = shutil.which("uv")
    with open(log, "a", encoding="utf-8") as f:
        if uv:
            try:
                subprocess.run([uv, "venv", str(venv), "--python", sys.executable], check=True, stdout=f, stderr=f)
                subprocess.run([uv, "pip", "install", "--python", str(py), MLX_WHISPER], check=True, stdout=f,
                               stderr=f, timeout=1800)
                return py
            except (subprocess.SubprocessError, OSError) as exc:
                f.write(f"uv failed ({exc}); trying venv and pip\n")
                shutil.rmtree(venv, ignore_errors=True)
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, stdout=f, stderr=f)
        subprocess.run([str(py), "-m", "pip", "install", "-q", MLX_WHISPER], check=True, stdout=f, stderr=f,
                       timeout=1800)
    return py


def ct2_target(version: str, work: Path, log: Path) -> Path:
    """Another CTranslate2 in a folder of its own, put first on PYTHONPATH for a candidate (the rest of the app's
    environment stays as it is)."""
    target = work / f"ct2-{version}"
    if (target / "ctranslate2").is_dir():
        return target
    spec = f"ctranslate2=={version}"
    uv = shutil.which("uv")
    cmd = ([uv, "pip", "install", "--python", sys.executable, "--target", str(target), "--no-deps", spec] if uv else
           [sys.executable, "-m", "pip", "install", "--target", str(target), "--no-deps", spec])
    with open(log, "a", encoding="utf-8") as f:
        subprocess.run(cmd, check=True, stdout=f, stderr=f, timeout=900)
    return target


# ---------------------------------------------------------------------------------------------------- workers
# What the probe (worker_probe) tries on one 30-second window: CTranslate2's generate() with the app's arguments
# (engine/core.py UnitDecoder.generate), and with one thing at a time left out. A variant that works where the app's own
# fails names a change for the app's other candidates (FIXES), so that the app's pipeline is still measured on Metal.
FIXES = {"app_b4_no_no_speech_prob": "drop:return_no_speech_prob", "app_b4_no_suppress": "drop:suppress_tokens",
         "app_b4_no_scores": "drop:return_scores", "app_b4_plain_prompt": "noprev", "app_b4_beam1": "beam1",
         "app_b1": "batch1"}


def worker_probe(a: argparse.Namespace) -> int:
    import numpy as np

    sys.path.insert(0, str(SRC))
    res: dict[str, Any] = {"steps": {}, "probe": {}}
    try:
        import ctranslate2
        from faster_whisper import WhisperModel

        from studia.engine.core import UnitDecoder
        from studia.engine.models import local_model_path

        res["ct2_version"] = ctranslate2.__version__
        t0 = time.monotonic()
        wm = WhisperModel(str(local_model_path(APP_MODEL)), device=a.device, compute_type="float16", cpu_threads=1)
        res["load_s"] = round(time.monotonic() - t0, 2)
        res["device_used"] = f"{a.device}/float16"
        dec = UnitDecoder(wm)
        audio = read_wav(Path(a.excerpt)).astype(np.float32) / 32768.0
        win = 30 * SR
        feats = np.stack([dec._pad(wm.feature_extractor(audio[i * win:(i + 1) * win])[..., :-1])
                          for i in range(4)]).astype(np.float32)
        enc = {1: wm.encode(feats[:1]), 4: wm.encode(feats)}
        tok = dec.tokenizer("en")
        plain, prev = [tok.sot, tok.language, tok.transcribe, tok.no_timestamps], dec.prompt("en")
        app = dict(max_length=min(dec.max_length, len(prev) + 30 * 14 + 24), suppress_blank=True,
                   suppress_tokens=dec.suppress, return_scores=True, return_no_speech_prob=True,
                   repetition_penalty=1.0, no_repeat_ngram_size=0, length_penalty=1.0, beam_size=5, patience=1.0)

        def without(*keys: str, **change: Any) -> dict[str, Any]:
            return {**{k: v for k, v in app.items() if k not in keys}, **change}

        variants = [
            ("minimal", 1, plain, dict(max_length=150, beam_size=1)),
            ("beam5", 1, plain, dict(max_length=150, beam_size=5)),
            ("scores", 1, plain, dict(max_length=150, beam_size=1, return_scores=True)),
            ("no_speech_prob", 1, plain, dict(max_length=150, beam_size=1, return_no_speech_prob=True)),
            ("suppress", 1, plain, dict(max_length=150, beam_size=1, suppress_blank=True,
                                        suppress_tokens=dec.suppress)),
            ("previous_text_prompt", 1, prev, dict(max_length=len(prev) + 150, beam_size=1)),
            ("minimal_b4", 4, plain, dict(max_length=150, beam_size=1)),
            ("app_b1", 1, prev, app),
            ("app_b4", 4, prev, app),
            ("app_b4_no_no_speech_prob", 4, prev, without("return_no_speech_prob")),
            ("app_b4_no_suppress", 4, prev, without("suppress_tokens")),
            ("app_b4_no_scores", 4, prev, without("return_scores")),
            ("app_b4_plain_prompt", 4, plain, app),
            ("app_b4_beam1", 4, prev, without(beam_size=1)),
        ]
        for name, n, prompt, kw in variants:
            t0 = time.monotonic()
            try:
                out = wm.model.generate(enc[n], [prompt] * n, **kw)
                res["probe"][name] = {"ok": True, "seconds": round(time.monotonic() - t0, 2),
                                      "text": tok.decode(out[0].sequences_ids[0]).strip()[:100]}
            except Exception as exc:  # noqa: BLE001
                res["probe"][name] = {"ok": False, "seconds": round(time.monotonic() - t0, 2),
                                      "error": f"{type(exc).__name__}: {exc}"[:300]}
            _save(a.out, res)
        p = res["probe"]
        if not p["app_b4"]["ok"]:
            res["fix"] = next((FIXES[k] for k in FIXES if p.get(k, {}).get("ok")), "")
        res["note"] = ("generate() failed in: " + ", ".join(k for k, v in p.items() if not v["ok"])
                       if not all(v["ok"] for v in p.values()) else "every generate() variant worked")
    except Exception:  # noqa: BLE001
        res["error"] = traceback.format_exc()[-2000:]
    _save(a.out, res)
    return 1 if "error" in res else 0


def worker_fw(a: argparse.Namespace) -> int:
    """Plain faster-whisper (its own transcribe(): 30-second windows, no batches, no VAD) on the app's model files."""
    sys.path.insert(0, str(SRC))
    res: dict[str, Any] = {"steps": {}, "batch": 1, "beam": a.beam}
    try:
        import ctranslate2
        from faster_whisper import WhisperModel

        from studia.audio import decode_audio
        from studia.engine.models import local_model_path

        res["ct2_version"] = ctranslate2.__version__
        t0 = time.monotonic()
        compute = a.compute or ("float16" if a.device == "mps" else "int8")
        wm = WhisperModel(str(local_model_path(APP_MODEL)), device=a.device, compute_type=compute,
                          cpu_threads=1 if a.device == "mps" else 4)
        res["load_s"] = round(time.monotonic() - t0, 2)
        res["device_used"] = f"{a.device}/{compute}"
        _save(a.out, res)
        plan = [("cold", a.excerpt)] + ([("warm", a.excerpt)] if a.warm else []) + ([("full", a.audio)] if a.audio
                                                                                     else [])
        for step, path in plan:
            audio = decode_audio(path)
            t0 = time.monotonic()
            segs, _ = wm.transcribe(audio, language=a.lang, beam_size=a.beam)
            text = " ".join(s.text.strip() for s in segs)
            took = time.monotonic() - t0
            res["steps"][step] = {"seconds": round(took, 2), "audio_s": round(len(audio) / SR, 1),
                                  "speed": round(len(audio) / SR / max(took, 1e-6), 2), "text": text}
            _save(a.out, res)
    except Exception:  # noqa: BLE001
        res["error"] = traceback.format_exc()[-2000:]
    _save(a.out, res)
    return 1 if "error" in res else 0


def apply_fix(eng: Any, fix: str) -> None:
    """A change found by the probe (FIXES), so the app's pipeline runs on Metal: an argument of generate() left out,
    the "previous text" prompt off, beam 1, or batches of one."""
    import studia.engine.core as core

    if fix == "noprev":
        core.PROMPTS.clear()
        return
    if fix == "batch1":
        eng._batch_size = lambda: 1
        return
    drop = set(fix[5:].split(",")) if fix.startswith("drop:") else set()
    if "suppress_tokens" in drop:
        drop.add("suppress_blank")
    force = {"beam_size": 1} if fix == "beam1" else {}
    real = eng._decoder.ct2

    class Model:
        def __getattr__(self, name: str) -> Any:
            return getattr(real, name)

        def generate(self, *args: Any, **kw: Any) -> Any:
            return real.generate(*args, **{**{k: v for k, v in kw.items() if k not in drop}, **force})

    eng._decoder.ct2 = Model()
def _save(path: str, res: dict[str, Any]) -> None:
    Path(path).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")


def worker_app(a: argparse.Namespace) -> int:
    """The app's engine as the app runs it (studia.engine.transcriber.Engine): preference ``a.device``, the app's
    languages, batch size and beam, Silero VAD, its passes and clean-up. Two changes for measuring: the batch size
    can be set (``--batch``), and a Metal failure is an error here (the app would load Small on the processor)."""
    import logging

    sys.path.insert(0, str(SRC))
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    res: dict[str, Any] = {"steps": {}}
    try:
        import ctranslate2

        res["ct2_version"] = ctranslate2.__version__
        try:
            res["mps_compute_types"] = sorted(ctranslate2.get_supported_compute_types("mps"))
        except Exception as exc:  # noqa: BLE001
            res["mps_compute_types"] = f"error: {exc}"
        from studia.audio import decode_audio
        from studia.engine.models import GPU_DEVICES
        import studia.engine.transcriber as transcriber
        from studia.engine.transcriber import Engine, cpu_threads

        if a.compute and a.device != "cpu":          # another number format on Metal than the app's float16
            transcriber.resolve_device = lambda pref: ("mps", a.compute)
        eng = Engine(APP_MODEL, a.device, a.languages.split(","))

        def no_small(path: Any, fetch: Any) -> Any:
            raise RuntimeError(f"Metal could not run the model ({eng.gpu_error}); the app would transcribe with Small "
                               "on the processor instead")

        eng._mac_fallback = no_small                         # type: ignore[method-assign]
        if a.batch:
            eng._batch_size = lambda: a.batch                # type: ignore[method-assign]
        t0 = time.monotonic()
        eng.ensure_model(lambda *_: None)
        res["load_s"] = round(time.monotonic() - t0, 2)
        if a.fix:
            apply_fix(eng, a.fix)
            res["fix"] = a.fix
        info = eng.device_info
        res.update(device_used=f"{info['device']}/{info['compute_type']}", warning=info.get("warning", ""),
                   batch=eng._batch_size(), model=eng.model_name,
                   beam=1 if a.fix == "beam1" else 5 if eng.device in GPU_DEVICES else 2,
                   languages=list(eng.languages), cpu_threads=1 if eng.device == "cuda" else cpu_threads())
        _save(a.out, res)
        plan = [("cold", a.excerpt)] + ([("warm", a.excerpt)] if a.warm else [])
        if a.audio:
            if a.device != "cpu" and eng.device == "cpu":
                res["note"] = "Metal not available here: the processor was used, so the whole file was skipped"
            else:
                plan.append(("full", a.audio))
        for step, path in plan:
            audio = decode_audio(path)
            t0 = time.monotonic()
            tr = eng.transcribe(audio, lambda *_: None, None)
            took = time.monotonic() - t0
            res["steps"][step] = {"seconds": round(took, 2), "audio_s": round(len(audio) / SR, 1),
                                  "speed": round(len(audio) / SR / max(took, 1e-6), 2),
                                  "timings": dict(tr.timings), "text": " ".join(s.text for s in tr.segments)}
            _save(a.out, res)
    except Exception:  # noqa: BLE001 - written down, the benchmark goes on
        res["error"] = traceback.format_exc()[-2000:]
    _save(a.out, res)
    return 1 if "error" in res else 0


def worker_mlx(a: argparse.Namespace) -> int:
    """mlx-whisper's own transcribe() (greedy with its temperature fallback; it has no beam search), fp16, the
    language given, on its default device."""
    res: dict[str, Any] = {"steps": {}, "batch": 1, "beam": 1}
    try:
        from importlib.metadata import version

        import mlx.core as mx
        import mlx_whisper
        from mlx_whisper.transcribe import ModelHolder

        res["mlx_version"] = getattr(mx, "__version__", "")
        res["mlx_whisper_version"] = version("mlx-whisper")
        res["device_used"] = f"mlx {mx.default_device()}/float16"
        try:
            res["metal"] = bool(mx.metal.is_available())
        except Exception as exc:  # noqa: BLE001
            res["metal"] = f"error: {exc}"
        t0 = time.monotonic()
        model = ModelHolder.get_model(a.model_dir, mx.float16)
        mx.eval(model.parameters())
        res["load_s"] = round(time.monotonic() - t0, 2)
        _save(a.out, res)
        plan = [("cold", a.excerpt)] + ([("warm", a.excerpt)] if a.warm else []) + ([("full", a.audio)] if a.audio
                                                                                     else [])
        for step, path in plan:
            audio = read_wav(Path(path)).astype("float32") / 32768.0
            t0 = time.monotonic()
            out = mlx_whisper.transcribe(audio, path_or_hf_repo=a.model_dir, language=a.lang, fp16=True)
            took = time.monotonic() - t0
            res["steps"][step] = {"seconds": round(took, 2), "audio_s": round(len(audio) / SR, 1),
                                  "speed": round(len(audio) / SR / max(took, 1e-6), 2), "text": out.get("text", "")}
            _save(a.out, res)
        for name in ("get_peak_memory",):
            fn = getattr(mx, name, None) or getattr(mx.metal, name, None)
            if fn:
                res["mlx_peak_mb"] = round(fn() / 2 ** 20)
    except Exception:  # noqa: BLE001
        res["error"] = traceback.format_exc()[-2000:]
    _save(a.out, res)
    return 1 if "error" in res else 0


# ---------------------------------------------------------------------------------------------------- orchestration
def candidates(has_tr: bool) -> list[dict[str, Any]]:
    """In order of importance (the time budget may stop the last ones). ``excerpt_only``: the processor's baseline
    (a whole file would take too long there). ``fix``: "auto" takes the probe's change (FIXES) when the app's own
    generate() fails on Metal. ``ct2``: another CTranslate2 version for this candidate."""
    en = dict(lecture="en", variant="clean")
    c: list[dict[str, Any]] = [
        dict(name="ct2-probe", kind="probe", device="mps", **en),
        dict(name="app-mps-en", kind="app", device="auto", warm=True, **en),
        dict(name="app-mps-en-fixed", kind="app", device="auto", warm=True, fix="auto", only_if_fixed=True, **en),
        # float16 overflowed in some windows on the runner's GPU ("!!!!" output, passages lost as [unclear]):
        # bfloat16 has float32's range, float32 is the slow safe choice
        dict(name="app-mps-en-bf16", kind="app", device="auto", compute="bfloat16", warm=True, fix="auto", **en),
        dict(name="app-mps-en-fp32", kind="app", device="auto", compute="float32", fix="auto", **en),
        dict(name="fw-mps-en-beam1-bf16", kind="fw", device="mps", beam=1, compute="bfloat16", **en),
        dict(name="mlx-en", kind="mlx", warm=True, **en),
        dict(name="app-cpu-en", kind="app", device="cpu", excerpt_only=True, **en),
        dict(name="fw-mps-en-beam5", kind="fw", device="mps", beam=5, **en),
        dict(name="ct2-probe-4.9.3", kind="probe", device="mps", ct2="4.9.3", **en),
        dict(name="app-mps-en-ct2-4.9.3", kind="app", device="auto", ct2="4.9.3", **en),
        dict(name="app-mps-en-noisy", kind="app", device="auto", fix="auto", lecture="en", variant="noisy"),
        dict(name="mlx-en-noisy", kind="mlx", lecture="en", variant="noisy"),
    ]
    if has_tr:
        c += [dict(name="app-mps-tr", kind="app", device="auto", fix="auto", lecture="tr", variant="clean"),
              dict(name="mlx-tr", kind="mlx", lecture="tr", variant="clean"),
              dict(name="app-mps-tr-bf16", kind="app", device="auto", compute="bfloat16", fix="auto", lecture="tr",
                   variant="clean")]
    c += [dict(name="app-mps-en-b8", kind="app", device="auto", batch=8, fix="auto", **en),
          dict(name="app-mps-en-b16", kind="app", device="auto", batch=16, fix="auto", **en),
          # one decoding pass, as mlx-whisper makes (the app decodes every passage in English and in Turkish)
          dict(name="app-mps-en-only", kind="app", device="auto", languages="en", fix="auto", **en),
          dict(name="fw-mps-en-beam1", kind="fw", device="mps", beam=1, **en)]
    if has_tr:
        c += [dict(name="app-cpu-tr", kind="app", device="cpu", excerpt_only=True, lecture="tr", variant="clean"),
              dict(name="app-mps-tr-noisy", kind="app", device="auto", fix="auto", lecture="tr", variant="noisy"),
              dict(name="mlx-tr-noisy", kind="mlx", lecture="tr", variant="noisy")]
    return c


def run_candidate(c: dict[str, Any], lec: dict[str, Any], models: dict[str, Any], out: Path, work: Path,
                  timeout: float, mlx_py: Optional[Path], fix: str = "",
                  ct2_dirs: Optional[dict[str, str]] = None) -> dict[str, Any]:
    files = lec["files"]
    res_path = out / "raw" / f"{c['name']}.json"
    log_path = out / "logs" / f"{c['name']}.log"
    excerpt = files[f"{c['variant']}_excerpt"]
    audio = "" if c.get("excerpt_only") or c["kind"] == "probe" else files[c["variant"]]
    env = dict(os.environ, STUDIA_HOME=str(work / "studia-home"), PYTHONUNBUFFERED="1", HF_HUB_OFFLINE="1",
               PYTHONIOENCODING="utf-8")
    if c.get("ct2"):
        if c["ct2"] not in (ct2_dirs or {}):
            return {"error": f"ctranslate2 {c['ct2']} could not be installed (see logs/setup.log)"}
        env["PYTHONPATH"] = os.pathsep.join(x for x in ((ct2_dirs or {})[c["ct2"]], env.get("PYTHONPATH", "")) if x)
    if c["kind"] == "app":
        cmd = [sys.executable, str(SCRIPT), "_app", "--device", c["device"], "--languages", c.get("languages", "en,tr"),
               "--batch", str(c.get("batch", 0)), "--fix", fix, "--compute", c.get("compute", "")]
    elif c["kind"] == "probe":
        cmd = [sys.executable, str(SCRIPT), "_probe", "--device", c["device"]]
    elif c["kind"] == "fw":
        cmd = [sys.executable, str(SCRIPT), "_fw", "--device", c["device"], "--beam", str(c["beam"]),
               "--lang", lec["lang"], "--compute", c.get("compute", "")]
    else:
        if mlx_py is None or "path" not in models.get("mlx", {}):
            return {"error": "mlx-whisper or its model could not be installed (see logs/setup.log)"}
        cmd = [str(mlx_py), str(SCRIPT), "_mlx", "--model-dir", models["mlx"]["path"], "--lang", lec["lang"]]
    cmd += ["--excerpt", excerpt, "--audio", audio, "--out", str(res_path)] + (["--warm"] if c.get("warm") else [])
    res_path.unlink(missing_ok=True)
    t0 = time.monotonic()
    timed_out = False
    with open(log_path, "w", encoding="utf-8") as log:
        log.write(" ".join(cmd) + "\n")
        log.flush()
        p = subprocess.Popen(["/usr/bin/time", "-l"] + cmd, stdout=log, stderr=subprocess.STDOUT, env=env,
                             start_new_session=True)
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
    res: dict[str, Any] = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {}
    res["process_s"] = round(time.monotonic() - t0, 1)
    res["exit_code"] = p.returncode
    res.update(parse_time_l(log_path.read_text(encoding="utf-8", errors="replace")))
    if timed_out:
        res["error"] = (res.get("error", "") + f"\nstopped after {timeout / 60:.0f} minutes (time budget)").strip()
    elif p.returncode and "error" not in res:
        res["error"] = f"the process ended with code {p.returncode} (see logs/{c['name']}.log)"
    for step, ref in (("cold", "reference_excerpt"), ("warm", "reference_excerpt"), ("full", "reference")):
        s = res.get("steps", {}).get(step)
        if s:
            s.update(score(lec[ref], s.get("text", ""), lec["lang"]), **garbage(s.get("text", "")))
            (out / "text" / f"{c['name']}-{step}.txt").write_text(s.get("text", ""), encoding="utf-8")
    return res


def _f(x: Any, nd: int = 1) -> str:
    return "" if x is None or x == "" else (f"{x:.{nd}f}" if isinstance(x, (int, float)) else str(x))


def table(report: dict[str, Any]) -> str:
    hw = report["hardware"]
    models = ", ".join(m["repo"] + "@" + m.get("revision", "")[:8] for m in report["models"].values())
    lines = [
        "## Mac speech benchmark (large-v3-turbo)", "",
        f"- Mac: {hw.get('model', '')}, {hw.get('cpu', '')}, {hw.get('cpus', '')} CPUs, {hw.get('memory_gb', '')} GB, "
        f"macOS {hw.get('macos', '')}",
        f"- GPU: {hw.get('gpu', '')}" + (" (a virtual GPU: times show the order of things, not a real Mac's speed)"
                                         if hw.get("paravirtual") else ""),
        f"- CTranslate2 {hw.get('ctranslate2', '')} (mps compute types: {hw.get('mps_compute_types', '')}), "
        f"models: {models}",
        "- Lectures: " + "; ".join(f"{k}: {v['seconds']:.0f} s, {v['words']} words, voices {', '.join(v['voices'])}, "
                                   f"excerpt {v['excerpt_seconds']:.0f} s" for k, v in report["lectures"].items()),
        "",
        "| Candidate | Device used | Batch / beam | Load s | 2-min cold s | 2-min warm s | Full s | x realtime | "
        "WER 2-min % | WER full % | CER full % | Peak MB | Notes |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in report["results"]:
        st = r.get("steps", {})
        cold, warm, full = st.get("cold", {}), st.get("warm", {}), st.get("full", {})
        speed = full.get("speed") or warm.get("speed") or cold.get("speed")
        which = ("" if full.get("speed") or not speed else
                 " (2-min warm)" if warm.get("speed") else " (2-min cold)")
        wer2 = warm.get("wer", cold.get("wer"))
        peak = r.get("peak_footprint_mb") or r.get("peak_rss_mb")
        note = r.get("skipped") or (r.get("error", "").strip().splitlines() or [""])[-1][:120] or r.get("note", "")
        bad = full or warm or cold
        if not note and (bad.get("unclear") or bad.get("bangs")):
            note = f"{bad.get('unclear', 0)} [unclear], {bad.get('bangs', 0)} '!!!!' runs"
        device = r.get("device_used", "")
        if r.get("fix") and r.get("kind") == "app":
            device += f" (fix: {r['fix']})"
        if r.get("ct2_version") and r["ct2_version"] != hw.get("ctranslate2"):
            device += f" (CT2 {r['ct2_version']})"
        lines.append(f"| {r['name']} | {device} | {_f(r.get('batch'), 0)} / {_f(r.get('beam'), 0)} "
                     f"| {_f(r.get('load_s'))} | {_f(cold.get('seconds'))} | {_f(warm.get('seconds'))} "
                     f"| {_f(full.get('seconds'))} | {_f(speed, 2)}{which} | {_f(wer2)} | {_f(full.get('wer'))} "
                     f"| {_f(full.get('cer')) if r.get('lecture') == 'tr' else ''} | {_f(peak, 0)} "
                     f"| {note.replace('|', '/')} |")
    for r in report["results"]:
        if r.get("probe"):
            lines += ["", f"generate() on Metal, one thing at a time ({r['name']}, CT2 {r.get('ct2_version', '')}):"]
            lines += [f"- {k}: " + (f"ok, {v['seconds']} s" if v["ok"] else f"FAILED ({v.get('error', '')})")
                      for k, v in r["probe"].items()]
    lines += ["", "Ratios (same audio):"] + [f"- {x}" for x in report.get("ratios", [])] + [
        "", "Notes: the app engine decodes each passage in English and in Turkish (two passes) and picks one, beam 5 "
        "on the GPU and 2 on the processor (1 with the fix beam1), batches of the size shown; mlx-whisper makes one "
        "greedy pass in the language "
        "given, 30-second windows one after another. Cold: the first 2-minute run after loading (GPU kernels are built "
        "then); warm: the same again. Peak MB: the process's peak memory footprint (GPU memory included on a Mac)."]
    return "\n".join(lines) + "\n"


def ratios(results: list[dict[str, Any]]) -> list[str]:
    by = {r["name"]: r for r in results}

    def secs(name: str, step: str) -> Optional[float]:
        return by.get(name, {}).get("steps", {}).get(step, {}).get("seconds")

    out = []
    cpu = secs("app-cpu-en", "cold")
    mlx_w = secs("mlx-en", "warm")
    for mps in ("app-mps-en", "app-mps-en-fixed", "app-mps-en-bf16", "fw-mps-en-beam5"):
        mps_w, mps_c = secs(mps, "warm"), secs(mps, "cold")
        if cpu and (mps_w or mps_c):
            out.append(f"2-minute English excerpt: app engine on the processor {cpu:.0f} s, {mps} {mps_w or mps_c:.0f} "
                       f"s ({'warm' if mps_w else 'cold'}): {mps} is {cpu / (mps_w or mps_c):.2f}x the processor's "
                       "speed")
        if mlx_w and mps_w:
            out.append(f"2-minute English excerpt, warm: MLX {mlx_w:.0f} s vs {mps} {mps_w:.0f} s: MLX is "
                       f"{mps_w / mlx_w:.2f}x {mps}'s speed")
    if mlx_w and cpu:
        out.append(f"MLX is {cpu / mlx_w:.2f}x the app engine's processor speed on the excerpt")
    for a, b in (("app-mps-en", "mlx-en"), ("app-mps-en-fixed", "mlx-en"), ("app-mps-en-bf16", "mlx-en"),
                 ("app-mps-en-fp32", "mlx-en"), ("fw-mps-en-beam5", "mlx-en"), ("app-mps-en-only", "mlx-en"),
                 ("app-mps-en-noisy", "mlx-en-noisy"), ("app-mps-tr", "mlx-tr"), ("app-mps-tr-bf16", "mlx-tr")):
        fa, fb = secs(a, "full"), secs(b, "full")
        if fa and fb:
            out.append(f"whole file: {a} {fa:.0f} s vs {b} {fb:.0f} s ({fa / fb:.2f}x)")
    return out


def hardware() -> dict[str, Any]:
    hw: dict[str, Any] = {
        "macos": sh(["sw_vers", "-productVersion"]), "sw_vers": sh(["sw_vers"]),
        "model": sh(["sysctl", "-n", "hw.model"]), "cpu": sh(["sysctl", "-n", "machdep.cpu.brand_string"]),
        "cpus": sh(["sysctl", "-n", "hw.ncpu"]), "perf_cores": sh(["sysctl", "-n", "hw.perflevel0.physicalcpu"]),
        "efficiency_cores": sh(["sysctl", "-n", "hw.perflevel1.physicalcpu"]),
        "machine": platform.machine(), "python": sys.version.split()[0], "thermal_start": sh(["pmset", "-g", "therm"]),
    }
    try:
        hw["memory_gb"] = round(int(sh(["sysctl", "-n", "hw.memsize"])) / 2 ** 30, 1)
    except ValueError:
        hw["memory_gb"] = ""
    try:
        disp = json.loads(sh(["system_profiler", "-json", "SPDisplaysDataType"]) or "{}").get("SPDisplaysDataType", [])
        hw["displays"] = disp
        g = disp[0] if disp else {}
        hw["gpu"] = " ".join(str(x) for x in (g.get("sppci_model") or g.get("_name", ""),
                                              f"{g['sppci_cores']} cores" if g.get("sppci_cores") else "",
                                              g.get("spdisplays_mtlgpufamilysupport", "")) if x)
    except Exception as exc:  # noqa: BLE001
        hw["gpu"] = f"(unknown: {exc})"
    if not hw.get("gpu"):                 # (a runner without a screen lists no display: its JSON is empty)
        hw["displays_text"] = sh(["system_profiler", "SPDisplaysDataType"])
        m = re.search(r"Chipset Model:\s*(.+)", hw["displays_text"])
        hw["gpu"] = m[1].strip() if m else ""
    hw["paravirtual"] = ("paravirtual" in json.dumps(hw.get("displays", "")).lower()
                         or "paravirtual" in hw["gpu"].lower())
    try:
        import ctranslate2

        hw["ctranslate2"] = ctranslate2.__version__
        hw["mps_compute_types"] = ", ".join(sorted(ctranslate2.get_supported_compute_types("mps")))
    except Exception as exc:  # noqa: BLE001
        hw.setdefault("ctranslate2", "")
        hw["mps_compute_types"] = f"(none: {exc})"
    return hw


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="mac-asr-bench", help="folder for results.json, results.md, texts and logs")
    ap.add_argument("--work", default="", help="folder for the audio, the MLX environment and a test data folder "
                                               "(default: <out>-work)")
    ap.add_argument("--budget-min", type=float, default=120.0, help="minutes the candidates may take in all")
    ap.add_argument("--only", default="", help="comma-separated candidate names (default: all)")
    ap.add_argument("--skip-mlx", action="store_true", help="leave out mlx-whisper")
    ap.add_argument("--print-cache-key", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.print_cache_key:
        print(cache_key())
        return 0
    if sys.platform != "darwin" or platform.machine() != "arm64":
        print("This benchmark needs a Mac with Apple silicon.", file=sys.stderr)
        return 2
    out = Path(a.out).resolve()
    work = Path(a.work).resolve() if a.work else out.with_name(out.name + "-work")
    for d in (out / "raw", out / "logs", out / "text", work):
        d.mkdir(parents=True, exist_ok=True)
    started = dt.datetime.now().isoformat(timespec="seconds")
    print("Hardware ...", flush=True)
    hw = hardware()
    print(json.dumps({k: v for k, v in hw.items() if k != "displays"}, indent=1), flush=True)

    print("Speech with say ...", flush=True)
    en_voices, tr_voice = pick_voices(say_voices())
    if not en_voices:
        print("No English voice for `say`.", file=sys.stderr)
        return 2
    lectures = {"en": make_lecture("en", EN_PARAGRAPHS, en_voices, work, "en")}
    warnings: list[str] = []
    if tr_voice:
        lectures["tr"] = make_lecture("tr", TR_PARAGRAPHS, [tr_voice], work, "tr")
    else:
        warnings.append("No Turkish (tr_TR) voice for `say` on this Mac: the Turkish lecture was skipped.")
        print("::warning::" + warnings[-1], flush=True)
    for k, v in lectures.items():
        (out / "text" / f"reference-{k}.txt").write_text(v["reference"], encoding="utf-8")
        print(f"{k}: {v['seconds']} s ({v['words']} words), excerpt {v['excerpt_seconds']} s", flush=True)

    only = {x.strip() for x in a.only.split(",") if x.strip()}
    todo = [c for c in candidates("tr" in lectures) if (not only or c["name"] in only)
            and not (a.skip_mlx and c["kind"] == "mlx")]
    want_mlx = any(c["kind"] == "mlx" for c in todo)
    print("Models ...", flush=True)
    models = fetch_models(work, want_mlx)
    print(json.dumps(models, indent=1), flush=True)
    mlx_py: Optional[Path] = None
    if want_mlx:
        print(f"{MLX_WHISPER} in its own environment ...", flush=True)
        try:
            mlx_py = mlx_python(work, out / "logs" / "setup.log")
            # Metal's own name for the GPU (a runner lists no display, so system_profiler may not say)
            info = sh([str(mlx_py), "-c", "import json, mlx.core as mx; f = getattr(mx, 'device_info', None) or "
                       "mx.metal.device_info; print(json.dumps(f(), default=str))"])
            hw["metal_device"] = json.loads(info) if info.startswith("{") else info
            name = hw["metal_device"].get("device_name", "") if isinstance(hw["metal_device"], dict) else ""
            if name and not hw.get("gpu"):
                hw["gpu"] = f"{name} (Metal)"
            hw["paravirtual"] = hw["paravirtual"] or "paravirtual" in name.lower()
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"mlx-whisper could not be installed: {exc!r}"[:400])
            print("::warning::" + warnings[-1], flush=True)
    ct2_dirs: dict[str, str] = {}
    for v in sorted({c["ct2"] for c in todo if c.get("ct2")}):
        try:
            ct2_dirs[v] = str(ct2_target(v, work, out / "logs" / "setup.log"))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"ctranslate2 {v} could not be installed: {exc!r}"[:400])
            print("::warning::" + warnings[-1], flush=True)

    deadline = time.monotonic() + a.budget_min * 60
    results: list[dict[str, Any]] = []
    probe_fix = ""
    report: dict[str, Any] = {"started": started, "hardware": hw, "lectures": {k: {x: y for x, y in v.items()
                              if not x.startswith("reference")} for k, v in lectures.items()},
                              "models": {k: v for k, v in models.items() if "repo" in v}, "warnings": warnings,
                              "budget_min": a.budget_min, "results": results}
    for c in todo:
        left = deadline - time.monotonic()
        base = {"name": c["name"], "kind": c["kind"], "lecture": c["lecture"], "variant": c["variant"]}
        if left < 4 * 60:
            results.append({**base, "skipped": "not started: the time budget was used up"})
            continue
        fix = probe_fix if c.get("fix") == "auto" else ""
        if c.get("only_if_fixed") and not fix:
            results.append({**base, "skipped": "not needed (the probe found no generate() failure with a fix)"})
            continue
        print(f"== {c['name']} ({left / 60:.0f} minutes left)" + (f", with {fix}" if fix else ""), flush=True)
        res = run_candidate(c, lectures[c["lecture"]], models, out, work, min(left, RUN_CAP_S), mlx_py, fix,
                            ct2_dirs)
        if c["name"] == "ct2-probe":
            probe_fix = res.get("fix", "")
        results.append({**base, **res})
        brief = {k: v for k, v in res.items() if k != "steps"}
        brief["steps"] = {k: {x: y for x, y in v.items() if x not in ("text", "timings")} for k, v in
                          res.get("steps", {}).items()}
        print(json.dumps(brief, indent=1, ensure_ascii=False), flush=True)
        report["ratios"] = ratios(results)
        (out / "results.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    hw["thermal_end"] = sh(["pmset", "-g", "therm"])
    report["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    report["ratios"] = ratios(results)
    (out / "results.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    md = table(report)
    (out / "results.md").write_text(md, encoding="utf-8")
    print(md, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md)
    return 0


def worker_main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=list(WORKERS))
    ap.add_argument("--device", default="auto")
    ap.add_argument("--languages", default="en,tr")
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--beam", type=int, default=5)
    ap.add_argument("--fix", default="")
    ap.add_argument("--compute", default="")
    ap.add_argument("--model-dir", default="")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--excerpt", required=True)
    ap.add_argument("--audio", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--warm", action="store_true")
    a = ap.parse_args(argv)
    return WORKERS[a.kind](a)


WORKERS = {"_app": worker_app, "_mlx": worker_mlx, "_probe": worker_probe, "_fw": worker_fw}

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in WORKERS:
        sys.exit(worker_main(sys.argv[1:]))
    sys.exit(main())
