"""5.3's Home in the finals fortnight and What do I need on the final?, as the screenshots of the preview showed them
(in Edge with the preview's made-up data): Today's plan doesn't offer again the lectures the next exam's cover offers
to transcribe (the rest it says as "more"), its Transcribe keeps what to do on one line and its course and exam whole,
a button's time is a quieter part of its own (no middle dot), the cover's time is never split from its unit, and the
grade dialog writes % where the language does and keeps each letter's words on one line."""

import json

import pytest
from edge_page import browser, run

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
CID = "17933"
# the preview's next exam on 16 Dec is MATH 240's Quiz 3, its cover offering 16 Nov's lecture (examroom.js mock); the
# plan's lectures for the final as each test sets them (``days``)
FINALS = """
  const cid = "%(cid)s", day = (d) => `${cid}|2026-11-${d}|lecture`;
  const counts = { lectures: { done: 5, of: 12 }, files: { done: 3, of: 4 }, practised: { answers: 30, reviews: 12 }, made: { done: 1, of: 2 }, missed: 4, todo: 7 };
  let days = [day(23)];
  St.mocks.finals = () => ({ ok: true, on: true, plan: [
      { kind: "transcribe", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: days.length,
        days: days.slice(), audio: Object.fromEntries(days.map((k) => [k, 3000])) },
      { kind: "cards", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 18 },
      { kind: "weak", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", week: 9, why: "missed", n: 3, quiz: "" }],
    exams: [{ course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", kind: "final", needs_day: false,
              when: { date: "2026-12-28", time: "09:00", from: "announced", days: 12 }, counts }] });
  const plan = async (d) => { days = d; await St.finals.load(); await tick(150); };
  const item = () => { const r = $("#view .fn-item[data-kind=transcribe]"); return r ? r.querySelector(".fn-text b").textContent : null; };
""" % {"cid": CID}
HOME = """
    St.go({ name: "home" }); await until(() => S.home.room && $("#view .h5-hero [data-act=h5-tx]") && $("#view .fn-today")); await tick(200);
"""


@browser
def test_todays_plan_leaves_out_the_lectures_the_cover_already_offers(tmp_path):
    out = run(tmp_path, FINALS + HOME + """
    out.cover = $("#view .h5-hero [data-act=h5-tx]").textContent.trim();
    // the final's lecture is the cover's own (16 Nov): offered once, by the cover
    await plan([day(16)]); out.same = { item: item(), cover: !!$("#view .h5-hero [data-act=h5-tx]") };
    // one of them the cover's: the plan offers the other, as more
    await plan([day(16), day(23)]); out.more = item();
    t.load({ lang: "tr", table: %(tr)s }); St.renderView(); out.moreTr = item(); t.load({ lang: "en", table: {} }); St.renderView();
    const calls = [], was = St.mocks.transcribe_days;
    St.mocks.transcribe_days = (keys) => { calls.push(keys); return was(keys); };
    $("#view [data-act=fn-tx]").click(); await until(() => calls.length); await tick(200);
    out.planCalls = calls.slice(); out.afterPlan = item();
    // none of them the cover's: as before
    await plan([day(25)]); out.other = item();
    // the cover pressed: its lecture is queued, the plan's other one is no longer "more"
    await plan([day(16), day(24)]); out.before = item();
    $("#view .h5-hero [data-act=h5-tx]").click(); await until(() => calls.length > 1); await tick(300);
    out.coverCalls = calls.slice(1); out.afterCover = item();
    // no Transcribe on the cover (its room has nothing to transcribe): the plan offers all of its own
    const er = St.mocks.exam_room;
    St.mocks.exam_room = (...a) => { const r = er(...a); r.room.material.todo = []; return r; };
    S.home.roomFor = ""; S.home.sent = []; S.home.room = null; St.renderView();
    await until(() => S.home.room && !$("#view .h5-hero [data-act=h5-tx]")); await plan([day(26), day(27)]); out.noCover = item();
    St.mocks.exam_room = er;
""" % {"tr": TR}, today="2026-12-16T10:00:00")
    assert out["cover"] == "Transcribe 1 lecture"
    assert out["same"]["item"] is None and out["same"]["cover"], out["same"]            # not twice side by side
    assert out["more"] == "Transcribe 1 more lecture" and out["moreTr"] == "1 dersi daha yazıya dök"
    assert out["planCalls"] == [[f"{CID}|2026-11-23|lecture"]] and out["afterPlan"] is None   # only its own one
    assert out["other"] == "Transcribe 1 lecture"
    assert out["before"] == "Transcribe 1 more lecture"
    assert out["coverCalls"] == [[f"{CID}|2026-11-16|lecture"]] and out["afterCover"] == "Transcribe 1 lecture"
    assert out["noCover"] == "Transcribe 2 lectures"


LOOK = """
    const r = (el) => el.getBoundingClientRect();
    const row = $("#view .fn-today .fn-item[data-kind=transcribe]"), b = row.querySelector(".fn-text b"), sub = row.querySelector(".fn-text small");
    const btn = row.querySelector("[data-act=fn-tx]"), est = btn.querySelector(".tx-est");
    // (what the title and its course and exam need, measured in the font the runner has: Linux's are wider)
    const ctx = document.createElement("canvas").getContext("2d");
    const need = (e) => { const cs = getComputedStyle(e); ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`; return Math.ceil(ctx.measureText(e.textContent).width); };
    // (the button's word is a bare text node: a range measures it)
    const bcs = getComputedStyle(btn), parts = [...btn.childNodes].filter((n) => n.nodeType === 1 || n.textContent.trim())
      .map((n) => { if (n.nodeType === 1) return r(n).width; const g = document.createRange(); g.selectNodeContents(n); return g.getBoundingClientRect().width; });
    out.plan = { title: b.textContent, titleH: Math.round(r(b).height), titleNeed: need(b), subNeed: need(sub), room: Math.floor(b.parentElement.clientWidth),
      lineH: parseFloat(getComputedStyle(b).lineHeight), subWhole: sub.scrollWidth <= sub.clientWidth + 1, sub: sub.textContent,
      inRow: r(btn).right <= r(row).right + 1, est: est ? est.textContent : "", btn: btn.innerText.replace(/\\s+/g, " ").trim(),
      btnW: r(btn).width, btnNeed: (bcs.flexDirection === "column" ? Math.max(...parts) : parts.reduce((a, w) => a + w, 0) + (parseFloat(bcs.columnGap) || 0) * (parts.length - 1))
        + parseFloat(bcs.paddingLeft) + parseFloat(bcs.paddingRight) + parseFloat(bcs.borderLeftWidth) + parseFloat(bcs.borderRightWidth) };
    // a button's time: a part of its own, set off by a thin rule, no middle dot
    const part = (e) => ({ dot: getComputedStyle(e, "::before").content, rule: getComputedStyle(e).borderLeftWidth, size: parseFloat(getComputedStyle(e).fontSize),
      under: getComputedStyle(e.parentElement).flexDirection === "column" });
    out.part = part(est);
    // the cover's "About 2–5 min on this PC": the time whole on one line
    const keep = $("#view .h5-step small .tx-keep");
    out.keep = keep ? { text: keep.textContent, rects: keep.getClientRects().length, line: $("#view .h5-step small").textContent } : null;
    St.go({ name: "course", courseId: "%(cid)s", tab: "weeks" }); await until(() => $("#view [data-act=crs-tx] .tx-est")); await tick(200);
    const crs = $("#view [data-act=crs-tx]");
    out.course = { ...part(crs.querySelector(".tx-est")), text: crs.innerText.replace(/\\s+/g, " ").trim() };
"""


@browser
@pytest.mark.parametrize("size", ["1280,800", "1024,640"])
@pytest.mark.parametrize("lang", ["en", "tr"])
def test_the_plans_transcribe_keeps_its_line_and_a_buttons_time_is_a_quiet_part(tmp_path, lang, size):
    out = run(tmp_path, ("if (\"%(lang)s\" === \"tr\") t.load({ lang: \"tr\", table: %(tr)s });" % {"lang": lang, "tr": TR})
              + FINALS + HOME + LOOK % {"cid": CID}, size=size, today="2026-12-16T10:00:00")
    assert "error" not in out, out
    p = out["plan"]
    assert p["title"] == ("Transcribe 1 lecture" if lang == "en" else "1 dersi yazıya dök")
    # what to do on one line, and its course and exam whole, wherever they fit the room the button leaves (a wider
    # font than Windows' may need two lines in the narrow plan beside the cover: what to do wraps, never cut, and its
    # course and exam are cut with an ellipsis at the end); the button no wider than its word and time need, so it never
    # takes the title's room (the time beside the word did, and pushed "Transcribe 1 lecture" over two lines)
    assert p["inRow"] and p["btnW"] <= p["btnNeed"] + 6, p
    assert p["titleH"] <= 2 * p["lineH"] + 1, p
    if p["titleNeed"] + 4 <= p["room"]:                                               # (4 px: canvas and layout round apart)
        assert p["titleH"] <= p["lineH"] + 1, p
    if p["subNeed"] + 4 <= p["room"]:
        assert p["subWhole"], p
    assert p["sub"] == "MATH 240 · Final Exam" and p["est"] and "·" not in p["btn"], p
    # (in the narrow plan beside the cover, 1280 wide, the time goes under the word, with no rule; else after it)
    assert out["part"]["under"] == (size == "1280,800") and not out["course"]["under"], out
    for part in (out["part"], out["course"]):
        assert part["dot"] in ("none", "normal") and part["rule"] == ("0px" if part["under"] else "1px") and part["size"] == 12, part
    assert "·" not in out["course"]["text"], out["course"]
    k = out["keep"]
    assert k and k["rects"] == 1 and k["line"].endswith(k["text"] + ("" if lang == "tr" else " on this PC")), k


GRADES = """
    const open = async (parts) => { St.closeModal(); St.mocks.final_grades_set("%(cid)s", parts); $("#view .fn-grade-btn").click();
      await until(() => $("#overlay .fn-calc") && $$("#overlay .fn-letter").length); await tick(150); };
    const look = () => ({
      order: $$("#overlay .fn-w").map((w) => [...w.children].map((x) => (x.tagName === "INPUT" ? "box" : x.textContent)).join(" ")),
      cells: $$("#overlay .fn-letter span").map((s) => [s.textContent, s.getBoundingClientRect().height < 2 * parseFloat(getComputedStyle(s).fontSize), s.scrollWidth <= s.clientWidth + 1]),
      // (each cell inside the dialog's row of letters, none over another: with a wider font they go on to a next row)
      boxes: $$("#overlay .fn-letter").map((c) => { const b = c.getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; }),
      row: (({ left, right }) => [left, right])($("#overlay .fn-letters").getBoundingClientRect()),
      across: $("#overlay .modal").scrollWidth <= $("#overlay .modal").clientWidth + 1 });
    if ("%(lang)s" === "tr") t.load({ lang: "tr", table: %(tr)s });
    St.go({ name: "course", courseId: "%(cid)s", tab: "overview" }); await until(() => $("#view .ov-card .fn-grade-btn")); await tick(200);
    out.card = $("#view .fn-grade-btn").closest(".ov-card").textContent;
    // every letter within reach, the lower ones whatever the final; then the higher ones out of reach
    await open([{ name: "Labs", weight: 70, grade: "87" }, { name: "Final", weight: 30, final: true }]); out.any = look();
    await open([{ name: "Labs", weight: 40, grade: "20" }, { name: "Final", weight: 60, final: true }]); out.out = look();
"""


@browser
@pytest.mark.parametrize("size", ["1280,800", "1024,640"])
@pytest.mark.parametrize("lang", ["en", "tr"])
def test_the_grade_dialog_writes_percent_as_the_language_does_and_each_letter_on_one_line(tmp_path, lang, size):
    out = run(tmp_path, GRADES % {"cid": CID, "tr": TR, "lang": lang}, size=size, today="2026-12-16T10:00:00")
    assert "error" not in out, out
    want = "% box" if lang == "tr" else "box %"
    assert out["any"]["order"] == [want, want] and out["out"]["order"] == [want, want], out
    # (as the Grading card behind it: %20 in Turkish)
    assert ("%20" in out["card"]) == (lang == "tr"), out["card"]
    words = {"en": ("any score", "out of reach"), "tr": ("her not yeter", "ulaşılamaz")}[lang]
    texts = [c[0] for c in out["any"]["cells"] + out["out"]["cells"]]
    assert words[0] in texts and words[1] in texts, texts
    for text, one, whole in out["any"]["cells"] + out["out"]["cells"]:
        assert one and whole, (text, one, whole)                                      # one line each, not cut
    for seen in (out["any"], out["out"]):
        assert seen["across"], seen
        boxes = seen["boxes"]
        assert all(seen["row"][0] - 1 <= b[0] and b[2] <= seen["row"][1] + 1 for b in boxes), seen
        assert not any(a[0] < b[2] - 1 and b[0] < a[2] - 1 and a[1] < b[3] - 1 and b[1] < a[3] - 1
                       for i, a in enumerate(boxes) for b in boxes[i + 1:]), seen       # none over another
