"""Speech the transcription only partly understood (the owner, 18 Dec 2026): kept as "[unclear, may be wrong: …]" in
the stored text, so the page, the AI's text and the exports all say plainly that it may be wrong."""

from studia import unsure
from studia.domain import Segment
from studia.outputs.markdown import paragraph_text_md
from studia.outputs.paragraphs import build_paragraphs
from studia.outputs.prompts import TRANSCRIPT_NOTES


def test_a_guess_is_marked_and_can_be_told_apart():
    g = unsure.mark("we take the [derivative]  here")
    assert g == "[unclear, may be wrong: we take the (derivative) here]"
    text = f"So {g} and [unclear] then."
    assert unsure.guesses(text) == ["we take the (derivative) here"] and unsure.has_guess(text)
    assert unsure.without(text) == "So and then."
    assert unsure.split(text) == [("So ", False), ("we take the (derivative) here", True), (" and [unclear] then.", False)]


def test_the_ai_and_the_exports_get_the_mark_and_what_it_means():
    segs = [Segment(0, 4, "So the answer is six.", "en", 0.9),
            Segment(4.5, 8, unsure.mark("and this is on the exam"), "en", 0.3)]
    para = build_paragraphs(segs)[0]
    assert "[unclear, may be wrong: and this is on the exam]" in para.text
    assert not para.star                                   # a guess never makes the lecturer's stress
    assert "*[unclear, may be wrong: and this is on the exam]*" in paragraph_text_md(para)
    assert "may be wrong" in TRANSCRIPT_NOTES and "[unclear]" in TRANSCRIPT_NOTES
