"""5.3.1's look over (Edge with the preview's made-up data, edge_page.py): the chat's reading line keeps Change with
the part before it, never alone on a line of its own (1280 wide, the counts filled the line and Change went under
them by itself), on the Ask page and in the panel beside a page; and a time in a question's text ("About 4.5–13.5 h on
this PC, one lecture after another.") and in Get lectures ready stays whole on its line, as on Home's cover."""

import json

import pytest
from edge_page import browser, run
from test_rs_chat_page import SETUP

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
CID = "17933"
TODAY = "2026-12-16T10:00:00"           # (a Wednesday: Quiz 3 ahead, as in the screenshots)

# the line, measured: what Change is kept with, and what is on Change's line before it (a chip, the words)
LINE = """
    const look = () => {
      const l = $("#ca-line"), ch = l.querySelector(".ca-change"), end = ch.parentElement, r = ch.getBoundingClientRect(), mid = (r.top + r.bottom) / 2;
      const before = [...l.querySelectorAll(".ca-head, .ca-bits > span, .ca-missing")].flatMap((e) => [...e.getClientRects()])
        .filter((x) => x.width > 0 && x.top <= mid && x.bottom >= mid && x.right <= r.left + 1);
      return { end: end.className, with: [...end.children].map((e) => [...e.classList].find((c) => c.startsWith("ca-"))), before: before.length,
               inside: r.right <= l.getBoundingClientRect().right + 1, text: text(l), w: [Math.round(l.getBoundingClientRect().width), innerWidth] };
    };
"""


@browser
@pytest.mark.parametrize("size", ["1024,640", "1280,800", "1440,900"])
@pytest.mark.parametrize("lang", ["en", "tr"])
def test_the_reading_lines_change_stays_with_what_is_before_it(tmp_path, lang, size):
    out = run(tmp_path, SETUP + LINE + """
    if ("%(lang)s" === "tr") t.load({ lang: "tr", table: %(tr)s });
    await open();
    await send("What's in Quiz 3?");
    await until(() => $("#ca-line .ca-change")); await tick(200);
    out.page = look();
    // the same chat in the panel beside a course page (1100 px wide and more: beside it, else over it)
    St.go({ name: "course", courseId: "%(cid)s" }); await tick(300);
    act("cp-toggle"); await until(() => $("#chat-panel #ca-line .ca-change")); await tick(300);
    out.panel = look();
""" % {"lang": lang, "tr": TR, "cid": CID}, size=size, budget=60000, today=TODAY)
    assert "error" not in out, out
    for where in ("page", "panel"):
        x = out[where]
        assert x["text"].startswith("Reading for Quiz 3" if lang == "en" else "Quiz 3 için okunuyor"), (where, x)
        assert x["end"] == "ca-end" and x["with"] == ["ca-bits", "ca-change"], (where, x)
        assert x["before"] >= 1 and x["inside"], (where, x)


@browser
def test_change_goes_with_the_words_or_the_missing_lectures_when_there_are_no_counts(tmp_path):
    out = run(tmp_path, SETUP + LINE + """
    St.askNew("%(cid)s"); await until(() => S.chat.draft && S.chat.draft.reading && $("#ca-line .ca-change")); await tick(100);
    const d = S.chat.draft;
    // nothing to count and nothing missing: the words
    d.reading = { ...d.reading, lectures: 0, all_lectures: 0, whole: 0, files: 0, uploads: 0, pages: 0, list: {}, missing: 0 };
    d.lectures = 0; St.renderView(); await until(() => $("#ca-line .ca-change")); await tick(60);
    out.words = look();
    // lectures still to transcribe: said last, Change with it
    d.reading = { ...d.reading, lectures: 2, whole: 2, missing: 3 }; d.lectures = 2;
    St.renderView(); await until(() => $("#ca-line .ca-missing")); await tick(60);
    out.missing = look();
""" % {"cid": CID}, size="1280,800", today=TODAY)
    assert "error" not in out, out
    assert out["words"]["with"] == ["ca-head", "ca-change"] and out["words"]["before"] == 1, out
    assert out["missing"]["with"] == ["ca-missing", "ca-change"] and out["missing"]["before"] >= 1, out
    assert "3 lectures not transcribed yet" in out["missing"]["text"], out


# the question for many class days (Home's for an exam: app.js longBatchText) and Get lectures ready, on the processor
TIMES = """
    if ("%(lang)s" === "tr") t.load({ lang: "tr", table: %(tr)s });
    S.settings = { ...S.settings, device: "cpu" };
    const keep = (k) => (k ? { text: k.textContent, ws: getComputedStyle(k).whiteSpace, rects: k.getClientRects().length } : null);
    const c = St.findCourse("%(cid)s"), keys = Array.from({ length: 8 }, (_, i) => `%(cid)s|2026-10-${10 + i}|lecture`), audio = 8 * 3000;
    St.go({ name: "course", courseId: "%(cid)s", tab: "weeks" }); await tick(300);
    St.txExam(keys, c, document.createElement("button"), audio); await until(() => $("#ask-text"));
    out.ask = { text: $("#ask-text").textContent, said: St.longBatchText(audio), time: St.txSpan(audio), keep: keep($("#ask-text .tx-keep")) };
    $("#ask [data-ask=no]").click(); await tick(60);
    const work = 5 * 3000 / 0.6;
    St.mocks.catch_up_estimate = () => ({ ok: true, courses: [{ course_id: "%(cid)s", code: "MATH 240", name: "Calculus", lectures: 6, days: 5,
      audio_s: 5 * 3000, materials: 0, other_sections: 0, needs_section: false, waiting: 0, waiting_days: 0, sections: [], my_section: null,
      unknown: 0, unknown_audio_s: 0, unknown_days: 0 }], lectures: 6, days: 5, audio_s: 5 * 3000, materials: 0, work_s: work, speed: 0.6,
      gpu: false, audio_mb: 217, needs_section: [], unknown: 0 });
    act("course-sync", { id: "%(cid)s" }); await until(() => $("#cu-body .rd-sum"));
    out.ready = { text: $("#cu-body .rd-sum").textContent, time: St.txWorkSpan(work), keep: keep($("#cu-body .rd-sum .tx-keep")) };
"""


@browser
@pytest.mark.parametrize("size", ["1280,800", "1024,640"])
@pytest.mark.parametrize("lang", ["en", "tr"])
def test_a_time_in_a_question_and_in_get_lectures_ready_stays_whole(tmp_path, lang, size):
    out = run(tmp_path, TIMES % {"lang": lang, "tr": TR, "cid": CID}, size=size, today=TODAY)
    assert "error" not in out, out
    a, r = out["ask"], out["ready"]
    assert a["time"] == ("4.5–13.5 h" if lang == "en" else "4,5–13,5 sa"), a
    assert a["text"] == a["said"] and a["time"] in a["said"], a                  # (the words as they were)
    assert a["keep"] == {"text": a["time"], "ws": "nowrap", "rects": 1}, a
    assert r["time"] and r["time"] in r["text"] and r["keep"] == {"text": r["time"], "ws": "nowrap", "rects": 1}, r
