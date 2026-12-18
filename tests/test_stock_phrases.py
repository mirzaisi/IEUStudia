"""Made-up stock phrases ("Thank you." over chatter, a quiz handed out, a break) leave the transcript, in the engine
(engine 2.2) and, once, in transcripts made before it (engine_fixes.clean_saved). The cases are made up; their shapes
are those measured on real lectures (Dec 2026): runs of up to 18 "Thank you." at 4-14 s each before class, one 12 s
"Thank you." between two sentences of the lecture, short real thank-yous, Turkish "Evet." runs."""

import numpy as np

from studia.domain import Segment
from studia.engine import transcriber as tr
from studia.engine.core import (SR, UNCLEAR, Decoded, Unit, compression_ratio, made_up_lines, stock_phrase,
                                without_made_up_lines)

from test_engine_pipeline import FakeDecoder


def seg(a, b, text, lang="en", conf=0.8):
    return Segment(a, b, text, lang, conf)


LECTURE = [seg(140.0, 146.0, "Okay, let's start with the second chapter."),
           seg(146.4, 152.0, "The Thevenin resistance is 4 ohms here.")]


def texts(segs):
    return [s.text for s in segs]


def test_a_run_of_thank_yous_before_class_goes():
    before = [seg(1.0 + 9 * k, 9.0 + 9 * k, "Thank you.", conf=0.65 + 0.02 * k) for k in range(13)]
    out, gone = without_made_up_lines(before + LECTURE, "en")
    assert texts(out) == texts(LECTURE) and len(gone) == 13


def test_one_inside_speech_says_unclear_and_one_between_pauses_goes():
    """A 12.1 s passage between two sentences: real words were said there. Alone between pauses (> 1 s of silence on
    both sides) it goes, as does a short one (under 4 s) inside speech."""
    mid = [seg(300.0, 305.0, "So we take the derivative of both sides."),
           seg(305.4, 317.5, "Thank you."),                             # inside speech, 12.1 s: [unclear]
           seg(317.9, 323.0, "And that gives us the second equation."),
           seg(330.0, 336.0, "Thank you."),                             # between pauses: goes
           seg(340.0, 345.0, "Now the third one."),
           seg(345.3, 348.6, "Thank you."),                             # 3.3 s inside speech: goes
           seg(349.0, 354.0, "We will see it next week.")]
    out, gone = without_made_up_lines(LECTURE + mid, "en")
    assert texts(out) == texts(LECTURE) + ["So we take the derivative of both sides.", UNCLEAR,
                                           "And that gives us the second equation.", "Now the third one.",
                                           "We will see it next week."]
    unclear = out[3]
    assert (unclear.start, unclear.end, unclear.conf, unclear.lang) == (305.4, 317.5, 0.0, "en") and len(gone) == 3


def test_a_real_short_thank_you_stays():
    """Said in a second or two, a thank-you is real (121 such lines on the owner's lectures stay)."""
    segs = LECTURE + [seg(160.0, 161.2, "Thank you."), seg(162.0, 168.0, "Any questions about the homework?"),
                      seg(170.0, 172.0, "Thank you very much.")]
    out, gone = without_made_up_lines(segs, "en")
    assert out == segs and gone == [] and made_up_lines(segs) == {}


def test_the_last_lines_of_a_lecture_go_even_next_to_speech():
    segs = LECTURE + [seg(152.4, 160.0, "Thank you."), seg(160.2, 172.0, "Thank you.")]
    out, _ = without_made_up_lines(segs, "en")
    assert texts(out) == texts(LECTURE)


def test_turkish_evet_runs_go_and_a_single_evet_stays():
    tr_lecture = [seg(10.0, 16.0, "Arkadaşlar, bugün integral alacağız.", "tr"),
                  seg(17.0, 18.0, "Evet.", "tr"),                                    # one short "Evet.": real
                  seg(19.0, 25.0, "Şimdi bu ifadeye bakalım.", "tr")]
    run = [seg(30.0 + 2 * k, 31.2 + 2 * k, "Evet.", "tr") for k in range(3)]          # three in a row: made up
    tail = [seg(40.0, 46.0, "Sonra sınır değerleri koyuyoruz.", "tr")]
    out, gone = without_made_up_lines(tr_lecture + run + tail, "tr")
    assert texts(out) == texts(tr_lecture + tail) and len(gone) == 3
    two = tr_lecture + run[:2] + tail                                                   # two in a row: kept
    assert without_made_up_lines(two, "tr")[0] == two


def test_numbers_said_are_never_a_stock_phrase():
    """"one two three (four)" is a mic check, so its words are filler words; said as an answer or in a read-out they
    are numbers, and stay as they were said, however long."""
    answer = [seg(0.0, 5.0, "How many solutions does it have?"), seg(5.5, 8.5, "Two."),       # 3 s: an answer
              seg(8.9, 14.0, "Right, two solutions.")]
    assert without_made_up_lines(answer, "en") == (answer, [])
    read_out = [seg(0.0, 5.0, "So the vector is 3, 4, 5, 6"), seg(5.9, 10.8, "One, two."),       # 4.9 s, inside
                seg(11.5, 16.0, "and then 7, 8 and 9.")]
    assert without_made_up_lines(read_out, "en") == (read_out, [])
    counted = [seg(0.0, 6.0, "One, two, three, four."), seg(6.5, 9.0, "One."), seg(10.0, 16.0, "Let's count again.")]
    assert made_up_lines(counted) == {}
    assert stock_phrase("One, two, three.") == stock_phrase("Okay, one.") == ""
    assert stock_phrase("Thank you.") == "thank you"                  # (a stock phrase still is one)


def test_a_long_evet_over_noise_goes():
    segs = [seg(10.0, 16.0, "Arkadaşlar, bugün integral alacağız.", "tr"), seg(25.0, 31.0, "Evet.", "tr"),
            seg(40.0, 46.0, "Sonra sınır değerleri koyuyoruz.", "tr")]
    assert texts(without_made_up_lines(segs, "tr")[0]) == [segs[0].text, segs[2].text]


def test_a_made_up_line_next_to_an_unclear_passage_joins_it():
    segs = [seg(100.0, 106.0, "First we write the matrix."), seg(106.3, 112.0, UNCLEAR, conf=0.0),
            seg(112.5, 124.0, "Thank you."), seg(124.4, 130.0, "So the determinant is zero.")]
    out, _ = without_made_up_lines(segs, "en")
    assert texts(out) == ["First we write the matrix.", UNCLEAR, "So the determinant is zero."]
    assert (out[1].start, out[1].end) == (106.3, 124.0)


def test_two_unclear_passages_join_only_where_a_line_went_between_them():
    """An [unclear] the engine kept apart stays apart; one with a made-up line gone between them joins, as the engine
    would have joined them."""
    apart = [seg(0.0, 6.0, "We start."), seg(10.0, 14.0, UNCLEAR, conf=0.0), seg(15.0, 18.0, UNCLEAR, conf=0.0),
             seg(20.0, 26.0, "And go on.")]
    assert without_made_up_lines(apart, "en")[0] == apart
    joined = [seg(0.0, 6.0, "We start."), seg(10.0, 14.0, UNCLEAR, conf=0.0), seg(14.3, 14.9, "Thank you."),
              seg(15.0, 15.6, "Thank you."), seg(15.8, 16.4, "Thank you."), seg(16.8, 20.0, UNCLEAR, conf=0.0),
              seg(30.0, 36.0, "And go on.")]
    out, gone = without_made_up_lines(joined, "en")
    assert texts(out) == ["We start.", UNCLEAR, "And go on."] and (out[1].start, out[1].end) == (10.0, 20.0)
    assert len(gone) == 3
    far = joined[:5] + [seg(17.5, 20.0, UNCLEAR, conf=0.0)] + joined[6:]      # 3.5 s apart: as the engine, two
    assert texts(without_made_up_lines(far, "en")[0]) == ["We start.", UNCLEAR, UNCLEAR, "And go on."]


# ---------------------------------------------------------------------------------------------- in the engine
def _engine_out(monkeypatch, passages):
    """Engine.transcribe on passages given as (start s, end s, English text), each decoded at confidence 0.74."""
    monkeypatch.setattr(tr, "detect_gpu", lambda *a, **k: {"vram_mb": 8000})
    units = [Unit(int(a * SR), int(b * SR)) for a, b, _ in passages]
    said = {u.start: text for u, (_, _, text) in zip(units, passages)}

    class Says(FakeDecoder):
        def generate(self, enc, batch, langs, opts):
            return [Decoded(lang, said[u.start], float(np.log(0.74)), 0.0, compression_ratio(said[u.start]), 6)
                    for u, lang in zip(batch, langs)]

    e = tr.Engine("large-v3", languages=("en",))
    e._device, e._decoder, e._wm = "cpu", Says(), object()
    speech = tr.Speech([(u.start, u.end) for u in units], units, [], {"speech_s": sum(u.dur for u in units)}, 1.0, 0.1)
    end = int(passages[-1][1] + 2) * SR
    return e.transcribe(np.full(end, 0.1, dtype=np.float32), lambda *a: None, None, {}, speech=speech)


def test_the_engine_leaves_out_the_made_up_lines_of_the_decodes_it_chose(monkeypatch):
    out = _engine_out(monkeypatch, [(1.0, 10.0, "Thank you."), (11.0, 20.0, "Thank you."), (22.0, 28.0, "Thank you."),
                                    (30.0, 36.0, "Okay, let's start with the second chapter."),
                                    (36.4, 48.5, "Thank you."),
                                    (48.9, 54.0, "And that gives us the second equation."),
                                    (60.0, 61.2, "Thank you.")])
    assert texts(out.segments) == ["Okay, let's start with the second chapter.", UNCLEAR,
                                   "And that gives us the second equation.", "Thank you."]
    assert out.engine_version == "2.3"                     # (2.3, 18 Dec: the second listen, engine.transcriber)
    assert out.language_seconds == {"en": round(6.0 + 5.1 + 1.2, 1)}        # the passages still shown as text
