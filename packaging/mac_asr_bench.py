"""Which speech model to use on a Mac: the app's own engine on Apple's GPU (MLX, engine/mlx_decoder.py, as a lecture
runs it) with Fast & accurate (large-v3-turbo), Maximum accuracy (large-v3) and Medium, on the same lectures.

Run it on your own Mac
----------------------
An Apple silicon Mac (M1 or newer) with macOS 14 or newer, about 8 GB of free disk and uv
(https://docs.astral.sh/uv/). In a Terminal, one command (it takes 30 to 120 minutes; keep the Mac plugged in and
awake, and close other apps):

    git clone -b mac-bench-2 https://github.com/mirzaisi/IEUStudia && cd IEUStudia && uv sync && uv pip install jiwer && .venv/bin/python packaging/mac_asr_bench.py

The results are in ``mac-asr-bench/results.md`` (a table) and ``mac-asr-bench/results.json``: please send both. Nothing
of yours is read or sent anywhere; the speech is made by your Mac's own ``say`` voices from the texts below, and the
models (about 6.2 GB with Medium) come from Hugging Face, the app's own files (engine/models.py MLX_FILES: pinned
revisions, each file checked against its SHA-256). ``--help`` lists the options (``--models`` picks the models,
``--budget-min`` limits the time).

What it does
------------
1. Notes the hardware: macOS, chip, memory, the GPU (GitHub's runner has an "Apple Paravirtual device", not a real M
   chip, so its times only show the order of things, not a student's Mac; the words it writes are the model's).
2. Makes about 10 minutes of an English lecture (two voices taking turns) and about as much of a Turkish one (when a
   Turkish voice is installed) with ``say``, 16 kHz mono, plus a copy with noise at 15 dB SNR and a "room" copy
   (an echo like a lecture hall's, 0.7 s, and noise at 10 dB SNR; fixed seeds). The texts are also the reference
   transcripts.
3. Downloads each model the way the app does (models.download_model into a test data folder, STUDIA_HOME), then runs
   each model in its own process under ``/usr/bin/time -l`` (peak memory): the model loads on one thread
   (studia.engine.transcriber.Engine, as the app's "model-preload"), a 2-minute excerpt is transcribed once (cold:
   MLX builds its GPU programs then), then every lecture file, each on a "transcribe" thread: Silero VAD, both
   languages decoded, the language chosen, the checks for made-up text, the retries, as in the app.
4. Scores the words (WER, and CER, with jiwer after the same normalising on both sides: case, punctuation, numbers
   written as digits), counts broken passages ("[unclear]" marks, "!!!!" runs, words missing in a row) and writes
   results.json and results.md (also to GitHub's job summary).

A model that fails is written down as failed; the run goes on. ``--budget-min`` stops starting new work when the time
is up (Fast & accurate and Maximum accuracy first, then Medium).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import re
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
MODELS = ["large-v3-turbo", "large-v3", "medium"]          # in order of importance (the budget may stop the last)
EXCERPT_S = 120.0
NOISE_SNR_DB = 15.0
NOISE_SEED = 15
ROOM_SNR_DB = 10.0
ROOM_RT60_S = 0.7
ROOM_SEED = 7
GAP_S = 0.7                       # silence between two paragraphs
SAY_RATE = 150                   # words a minute (a calm lecturer)
VARIANTS = ["clean", "noisy", "room"]
MODEL_CAP_S = {"large-v3-turbo": 45 * 60, "large-v3": 110 * 60, "medium": 70 * 60}     # one model's process at most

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


def mlx_files() -> dict[str, list]:
    """The app's pinned MLX files per model (engine/models.py MLX_FILES): (repo, revision, file, bytes, SHA-256)."""
    sys.path.insert(0, str(SRC))
    from studia.engine.models import MLX_FILES

    return MLX_FILES


# ---------------------------------------------------------------------------------------------------- audio
def room_copy(x: Any, seed: int = ROOM_SEED) -> Any:
    """``x`` (float samples) as in a lecture hall: the direct sound plus an echo (noise decaying by 60 dB in
    ROOM_RT60_S, after 15 ms), scaled to the same loudness."""
    import numpy as np

    rng = np.random.default_rng(seed)
    n = int(ROOM_RT60_S * SR)
    t = np.arange(n) / SR
    tail = rng.normal(0.0, 1.0, n) * np.exp(-6.9078 * t / ROOM_RT60_S)
    tail[: int(0.015 * SR)] = 0.0
    ir = np.zeros(n)
    ir[0] = 1.0
    ir += 0.35 * tail / max(1e-9, float(np.sqrt(np.sum(tail ** 2))))
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return y * (float(np.sqrt(np.mean(x ** 2))) / max(1e-9, float(np.sqrt(np.mean(y ** 2)))))


def with_noise(x: Any, snr_db: float, seed: int) -> Any:
    """``x`` (float samples) with white noise at ``snr_db`` below the speech's power (silence not counted)."""
    import numpy as np

    speech = x[np.abs(x) > 1.0]
    power = float(np.mean(speech ** 2)) if speech.size else 1.0
    rng = np.random.default_rng(seed)
    return x + rng.normal(0.0, (power / 10 ** (snr_db / 10)) ** 0.5, len(x))


def make_lecture(name: str, paragraphs: list[str], voices: list[str], work: Path, lang: str) -> dict[str, Any]:
    """The lecture spoken by ``voices`` taking turns per paragraph, its 2-minute excerpt (whole paragraphs), a noisy
    copy and a room copy (VARIANTS). Returns the files and reference texts."""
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

    def pcm(y: Any) -> Any:
        return np.clip(np.round(y), -32768, 32767).astype(np.int16)

    copies = {"clean": full, "noisy": pcm(with_noise(x, NOISE_SNR_DB, NOISE_SEED)),
              "room": pcm(with_noise(room_copy(x), ROOM_SNR_DB, ROOM_SEED))}
    files = {}
    for variant, samples in copies.items():
        files[variant] = folder / f"full-{variant}.wav"
        write_wav(files[variant], samples)
    files["excerpt"] = folder / "excerpt.wav"
    write_wav(files["excerpt"], full[:cut])
    return {"lang": lang, "voices": voices, "files": {k: str(v) for k, v in files.items()},
            "seconds": round(len(full) / SR, 1), "excerpt_seconds": round(cut / SR, 1), "excerpt_paragraphs": k,
            "reference": " ".join(paragraphs), "reference_excerpt": " ".join(paragraphs[:k]),
            "words": len(" ".join(paragraphs).split())}


# ---------------------------------------------------------------------------------------------------- models
def fetch_model(model: str) -> dict[str, Any]:
    """The model's MLX files the way the app downloads them (models.download_model on a Mac's GPU: MLX_FILES at their
    pinned revisions, each checked against its SHA-256), into STUDIA_HOME's models folder."""
    sys.path.insert(0, str(SRC))
    from studia.engine.models import MLX_FILES, download_model

    t0 = time.monotonic()
    try:
        path = download_model(model, lambda done, total: None, None, on_cpu=False)
    except Exception as exc:  # noqa: BLE001 - written down, the next model goes on
        return {"error": f"download failed: {exc!r}"[:500]}
    files = MLX_FILES[model]
    return {"path": str(path), "seconds": round(time.monotonic() - t0, 1),
            "mb": round(sum(f[3] for f in files) / 1e6),
            "files": [f"{repo}@{rev[:8]}/{name}" for repo, rev, name, _size, _sha in files]}


# ---------------------------------------------------------------------------------------------------- the worker
def _save(path: str, res: dict[str, Any]) -> None:
    Path(path).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")


def _mlx_peak(reset: bool = False) -> Optional[int]:
    """MLX's peak GPU memory in MB since the last reset (None when this MLX can't say)."""
    import mlx.core as mx

    name = "reset_peak_memory" if reset else "get_peak_memory"
    fn = getattr(mx, name, None) or getattr(mx.metal, name, None)
    if fn is None:
        return None
    got = fn()
    return None if reset else round(got / 2 ** 20)


def worker_model(a: argparse.Namespace) -> int:
    """One model in the app's engine as a lecture runs it (studia.engine.transcriber.Engine, device "auto": a Mac's
    GPU with MLX), loaded on a "model-preload" thread, each file transcribed on a "transcribe" thread
    (engine/selfcheck.py's on_thread), English and Turkish both. ``a.jobs``: a JSON file of [key, wav] pairs."""
    import logging

    sys.path.insert(0, str(SRC))
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    res: dict[str, Any] = {"model": a.model, "files": {}}
    try:
        from studia.engine import mlx_decoder
        from studia.engine.selfcheck import on_thread, samples
        from studia.engine.transcriber import Engine

        eng = Engine(a.model, "auto", ("en", "tr"))
        t0 = time.monotonic()
        on_thread("model-preload", lambda: eng.ensure_model(lambda *_: None))
        wm = eng.whisper
        res.update(load_s=round(time.monotonic() - t0, 2), device=eng.device, compute=eng.device_info["compute_type"],
                   model_used=eng.model_name, warning=eng.device_info.get("warning", ""), batch=eng._batch_size(),
                   languages=list(eng.languages), mlx_version=mlx_decoder.version(),
                   gpu_budget_mb=round(int(getattr(wm, "budget", 0) or 0) / 2 ** 20),
                   weights_mb=round(int(getattr(wm, "weights_bytes", 0) or 0) / 2 ** 20),
                   load_peak_mb=_mlx_peak())
        _save(a.out, res)
        if eng.device != "mps":
            raise RuntimeError(f"the model ran on {eng.device!r}, not on the Mac's GPU with MLX")
        if eng.model_name != a.model:
            raise RuntimeError(f"the app loaded {eng.model_name} instead of {a.model}: {res['warning']}")
        for key, wav in json.loads(Path(a.jobs).read_text(encoding="utf-8")):
            audio = samples(wav)
            _mlx_peak(reset=True)
            t1 = time.monotonic()
            got = on_thread("transcribe", lambda: eng.transcribe(audio, lambda *_: None, None))
            took = time.monotonic() - t1
            res["files"][key] = {"seconds": round(took, 2), "audio_s": round(len(audio) / SR, 1),
                                 "speed": round(len(audio) / SR / max(took, 1e-6), 2), "mlx_peak_mb": _mlx_peak(),
                                 "timings": dict(got.timings), "language_seconds": dict(got.language_seconds),
                                 "segments": len(got.segments), "text": " ".join(s.text for s in got.segments)}
            _save(a.out, res)
        eng.unload()
    except Exception:  # noqa: BLE001 - written down, the benchmark goes on
        res["error"] = traceback.format_exc()[-2000:]
    _save(a.out, res)
    return 1 if "error" in res else 0


# ---------------------------------------------------------------------------------------------------- scoring runs
RUN_WORDS = 6                     # this many reference words missing (or made up) in a row: a broken passage


def runs(reference: str, hypothesis: str, lang: str) -> dict[str, Any]:
    """Broken passages: runs of RUN_WORDS or more reference words missing in a row (a passage lost) and of as many
    words added in a row (made up), with the substitutions, deletions and insertions; {} without jiwer."""
    ref, hyp = normalise(reference, lang), normalise(hypothesis, lang)
    try:
        import jiwer

        out = jiwer.process_words(ref, hyp or "<empty>")
    except (ImportError, ValueError):
        return {}
    lost = [c.ref_end_idx - c.ref_start_idx for c in out.alignments[0] if c.type == "delete"
            and c.ref_end_idx - c.ref_start_idx >= RUN_WORDS]
    added = [c.hyp_end_idx - c.hyp_start_idx for c in out.alignments[0] if c.type == "insert"
             and c.hyp_end_idx - c.hyp_start_idx >= RUN_WORDS]
    return {"sub": out.substitutions, "del": out.deletions, "ins": out.insertions, "lost_runs": len(lost),
            "lost_words": sum(lost), "added_runs": len(added), "added_words": sum(added)}


def jobs_for(lectures: dict[str, Any]) -> list[tuple[str, str]]:
    """The files a model transcribes, in order: the English excerpt first (cold: MLX builds its GPU programs), then
    each lecture clean, then noisy, then in the room."""
    out = [("excerpt-en", lectures["en"]["files"]["excerpt"])]
    for variant in VARIANTS:
        out += [(f"{lang}-{variant}", lec["files"][variant]) for lang, lec in lectures.items()]
    return out


def run_model(model: str, lectures: dict[str, Any], out: Path, work: Path, timeout: float) -> dict[str, Any]:
    res_path = out / "raw" / f"{model}.json"
    log_path = out / "logs" / f"{model}.log"
    jobs = work / f"jobs-{model}.json"
    jobs.write_text(json.dumps(jobs_for(lectures)), encoding="utf-8")
    env = dict(os.environ, STUDIA_HOME=str(work / "studia-home"), PYTHONUNBUFFERED="1", HF_HUB_OFFLINE="1",
               PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, str(SCRIPT), "_model", "--model", model, "--jobs", str(jobs), "--out", str(res_path)]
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
        res["error"] = f"the process ended with code {p.returncode} (see logs/{model}.log)"
    for key, f in res.get("files", {}).items():
        lang = key.split("-")[-1] if key.startswith("excerpt") else key.split("-")[0]
        ref = lectures[lang]["reference_excerpt" if key.startswith("excerpt") else "reference"]
        f.update(score(ref, f.get("text", ""), lang), **garbage(f.get("text", "")), **runs(ref, f.get("text", ""), lang))
        (out / "text" / f"{model}-{key}.txt").write_text(f.get("text", ""), encoding="utf-8")
    return res


# ---------------------------------------------------------------------------------------------------- the report
LABELS = {"large-v3-turbo": "Fast & accurate (large-v3-turbo)", "large-v3": "Maximum accuracy (large-v3)",
          "medium": "Medium"}
FRIEND_X = 9.0                    # a real M-series Mac with Turbo: a 45-minute lecture in 5 minutes


def _f(x: Any, nd: int = 1) -> str:
    return "" if x is None or x == "" else (f"{x:.{nd}f}" if isinstance(x, (int, float)) else str(x))


def totals(r: dict[str, Any]) -> dict[str, Any]:
    """A model's lecture files together (the excerpt left out): audio and decode seconds, x real time, words wrong
    (reference words and edits summed: the WER of all files as one)."""
    files = [f for k, f in r.get("files", {}).items() if not k.startswith("excerpt")]
    if not files:
        return {}
    audio, secs = sum(f["audio_s"] for f in files), sum(f["seconds"] for f in files)
    words = sum(f.get("ref_words", 0) for f in files)
    edits = sum(f.get("sub", 0) + f.get("del", 0) + f.get("ins", 0) for f in files)
    return {"files": len(files), "audio_s": round(audio, 1), "seconds": round(secs, 1),
            "speed": round(audio / max(secs, 1e-6), 2),
            "wer": round(100 * edits / words, 2) if words and all("sub" in f for f in files) else None,
            "unclear": sum(f.get("unclear", 0) for f in files), "lost_runs": sum(f.get("lost_runs", 0) for f in files),
            "lost_words": sum(f.get("lost_words", 0) for f in files)}


def table(report: dict[str, Any]) -> str:
    hw = report["hardware"]
    results = report["results"]
    lines = [
        "## Mac speech models on the app's MLX engine", "",
        f"- Mac: {hw.get('model', '')}, {hw.get('cpu', '')}, {hw.get('cpus', '')} CPUs, {hw.get('memory_gb', '')} GB, "
        f"macOS {hw.get('macos', '')}",
        f"- GPU: {hw.get('gpu', '')}" + (" (a virtual GPU: times show the order of things, not a real Mac's speed; "
                                         "the words are the model's)" if hw.get("paravirtual") else ""),
        f"- MLX {hw.get('mlx', '')}; Metal's recommended working set "
        f"{_f((hw.get('metal_device') or {}).get('max_recommended_working_set_size', 0) / 2 ** 30, 1)} GB",
        "- Lectures: " + "; ".join(f"{k}: {v['seconds']:.0f} s, {v['words']} words, voices {', '.join(v['voices'])}"
                                   for k, v in report["lectures"].items())
        + f"; copies: clean, noisy ({NOISE_SNR_DB:.0f} dB SNR), room ({ROOM_RT60_S} s echo + {ROOM_SNR_DB:.0f} dB SNR)",
        "",
        "| Model | Ran as | Download MB | Load s | Batch | 2-min cold s | Lecture files | Audio s | Decode s "
        "| x realtime | WER all % | [unclear] | Lost runs (words) | Peak MB (process) | MLX peak MB | Notes |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        t = totals(r)
        ex = r.get("files", {}).get("excerpt-en", {})
        mlx_peak = max([f.get("mlx_peak_mb") or 0 for f in r.get("files", {}).values()] + [r.get("load_peak_mb") or 0])
        note = r.get("skipped") or (r.get("error", "").strip().splitlines() or [""])[-1][:120] or r.get("warning", "")
        ran = f"{r.get('model_used', '')} {r.get('device', '')}/{r.get('compute', '')}".strip()
        lines.append(
            f"| {LABELS.get(r['model'], r['model'])} | {ran if r.get('device') else ''} | {_f(r.get('download_mb'), 0)} "
            f"| {_f(r.get('load_s'))} | {_f(r.get('batch'), 0)} | {_f(ex.get('seconds'))} | {_f(t.get('files'), 0)} "
            f"| {_f(t.get('audio_s'), 0)} | {_f(t.get('seconds'), 0)} | {_f(t.get('speed'), 2)} | {_f(t.get('wer'), 2)} "
            f"| {_f(t.get('unclear'), 0)} | {_f(t.get('lost_runs'), 0)} ({_f(t.get('lost_words'), 0)}) "
            f"| {_f(r.get('peak_footprint_mb') or r.get('peak_rss_mb'), 0)} | {_f(mlx_peak or None, 0)} "
            f"| {note.replace('|', '/')} |")
    lines += ["", "| Lecture | Copy | Model | WER % | CER % | Sub / Del / Ins | [unclear] | '!!!!' | Lost runs (words) "
              "| Added runs (words) | Decode s | x realtime | MLX peak MB |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    keys = [k for k, _ in jobs_for({k: {"files": {"excerpt": "", **{v: "" for v in VARIANTS}}}
                                    for k in report["lectures"]})]
    for key in keys:
        for r in results:
            f = r.get("files", {}).get(key)
            if not f:
                continue
            lec, copy = (("en", "2-min excerpt (cold)") if key == "excerpt-en" else key.split("-", 1))
            lines.append(
                f"| {lec} | {copy} | {r['model']} | {_f(f.get('wer'))} | {_f(f.get('cer'))} "
                f"| {_f(f.get('sub'), 0)} / {_f(f.get('del'), 0)} / {_f(f.get('ins'), 0)} | {f.get('unclear', 0)} "
                f"| {f.get('bangs', 0)} | {_f(f.get('lost_runs'), 0)} ({_f(f.get('lost_words'), 0)}) "
                f"| {_f(f.get('added_runs'), 0)} ({_f(f.get('added_words'), 0)}) | {_f(f.get('seconds'))} "
                f"| {_f(f.get('speed'), 2)} | {_f(f.get('mlx_peak_mb'), 0)} |")
    lines += ["", "Compared with Fast & accurate (same files):"] + [f"- {x}" for x in report.get("ratios", [])] + [
        "", "Notes: the app's engine as a lecture runs it on a Mac's GPU (MLX, greedy decoding, each passage decoded in "
        "English and in Turkish and one chosen, the app's checks and retries). WER all: the edits of every lecture file "
        "over all their reference words. Lost runs: places where "
        f"{RUN_WORDS} or more words in a row are missing (a passage lost). Peak MB (process): macOS's peak memory "
        "footprint of the model's process (GPU memory included on a Mac); MLX peak: MLX's own peak while a file was "
        "transcribed (the load's for the model alone)."]
    return "\n".join(lines) + "\n"


def ratios(results: list[dict[str, Any]]) -> list[str]:
    by = {r["model"]: totals(r) for r in results}
    base = by.get("large-v3-turbo") or {}
    out = []
    for model, t in by.items():
        if model == "large-v3-turbo" or not t or not base:
            continue
        if t.get("files") != base.get("files"):
            out.append(f"{model}: {t.get('files')} lecture files, Fast & accurate {base.get('files')}: not compared")
            continue
        slower = base["speed"] / max(t["speed"], 1e-6)
        out.append(f"{model} takes {slower:.2f}x Fast & accurate's time here ({t['seconds']:.0f} s vs "
                   f"{base['seconds']:.0f} s); at that ratio a real Mac doing a 45-minute lecture in 5 minutes with "
                   f"Fast & accurate would take about {5 * slower:.0f} minutes")
        if t.get("wer") is not None and base.get("wer") is not None:
            out.append(f"{model}: {t['wer']:.2f} % of words wrong in all files vs {base['wer']:.2f} % "
                       f"({t['wer'] - base['wer']:+.2f} points)")
    return out


def hardware() -> dict[str, Any]:
    hw: dict[str, Any] = {
        "macos": sh(["sw_vers", "-productVersion"]), "model": sh(["sysctl", "-n", "hw.model"]),
        "cpu": sh(["sysctl", "-n", "machdep.cpu.brand_string"]), "cpus": sh(["sysctl", "-n", "hw.ncpu"]),
        "machine": platform.machine(), "python": sys.version.split()[0], "thermal_start": sh(["pmset", "-g", "therm"]),
    }
    try:
        hw["memory_gb"] = round(int(sh(["sysctl", "-n", "hw.memsize"])) / 2 ** 30, 1)
    except ValueError:
        hw["memory_gb"] = ""
    text = sh(["system_profiler", "SPDisplaysDataType"])
    m = re.search(r"Chipset Model:\s*(.+)", text)
    hw["gpu"] = m[1].strip() if m else ""
    try:
        sys.path.insert(0, str(SRC))
        from studia.engine import mlx_decoder

        hw["mlx"] = mlx_decoder.version()
        hw["metal_device"] = {k: (v if isinstance(v, (int, float, str)) else str(v))
                              for k, v in mlx_decoder.device_info().items()}
    except Exception as exc:  # noqa: BLE001
        hw["mlx"] = f"(not loaded: {exc})"
        hw["metal_device"] = {}
    name = str(hw["metal_device"].get("device_name", ""))
    if name and not hw["gpu"]:
        hw["gpu"] = f"{name} (Metal)"
    hw["paravirtual"] = "paravirtual" in (hw["gpu"] + name).lower()
    return hw


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="mac-asr-bench", help="folder for results.json, results.md, texts and logs")
    ap.add_argument("--work", default="", help="folder for the audio and a test data folder with the models "
                                               "(default: <out>-work)")
    ap.add_argument("--budget-min", type=float, default=200.0, help="minutes the models may take in all")
    ap.add_argument("--models", default=",".join(MODELS), help="comma-separated models (default: %(default)s)")
    a = ap.parse_args(argv)
    if sys.platform != "darwin" or platform.machine() != "arm64":
        print("This benchmark needs a Mac with Apple silicon.", file=sys.stderr)
        return 2
    out = Path(a.out).resolve()
    work = Path(a.work).resolve() if a.work else out.with_name(out.name + "-work")
    for d in (out / "raw", out / "logs", out / "text", work):
        d.mkdir(parents=True, exist_ok=True)
    os.environ["STUDIA_HOME"] = str(work / "studia-home")        # the models go there, never a real data folder
    started = dt.datetime.now().isoformat(timespec="seconds")
    deadline = time.monotonic() + a.budget_min * 60
    print("Hardware ...", flush=True)
    hw = hardware()
    print(json.dumps(hw, indent=1), flush=True)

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

    known = mlx_files()
    todo = [m.strip() for m in a.models.split(",") if m.strip()]
    results: list[dict[str, Any]] = []
    report: dict[str, Any] = {"started": started, "hardware": hw, "lectures": {k: {x: y for x, y in v.items()
                              if not x.startswith("reference")} for k, v in lectures.items()},
                              "warnings": warnings, "budget_min": a.budget_min, "results": results}
    for model in todo:
        left = deadline - time.monotonic()
        if model not in known:
            results.append({"model": model, "skipped": f"not a model with MLX files: {', '.join(known)}"})
            continue
        if left < 5 * 60:
            results.append({"model": model, "skipped": "not started: the time budget was used up"})
            continue
        print(f"== {model}: download ({left / 60:.0f} minutes left)", flush=True)
        got = fetch_model(model)
        print(json.dumps(got, indent=1), flush=True)
        if "error" in got:
            results.append({"model": model, **got})
            continue
        left = deadline - time.monotonic()
        print(f"== {model}: transcribe ({left / 60:.0f} minutes left)", flush=True)
        res = run_model(model, lectures, out, work, min(left, MODEL_CAP_S.get(model, 60 * 60)))
        res.update(download_s=got["seconds"], download_mb=got["mb"], model_files=got["files"])
        results.append({"model": model, **res})
        brief = {k: v for k, v in res.items() if k != "files"}
        brief["files"] = {k: {x: y for x, y in v.items() if x not in ("text", "timings")} for k, v in
                          res.get("files", {}).items()}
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
    ap.add_argument("kind", choices=["_model"])
    ap.add_argument("--model", required=True)
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--out", required=True)
    return worker_model(ap.parse_args(argv))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "_model":
        sys.exit(worker_main(sys.argv[1:]))
    sys.exit(main())
