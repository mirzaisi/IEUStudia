"""5.3's finals items on the page (in Edge with the preview's made-up data): What do I need on the final? asks for the
grades before it shows any letter, then says the best letter within reach and the parts still without a grade; in
the finals fortnight Today's plan is the top of Home's right column, each exam's day and time stay whole and its
countdown is readable."""

import json

from edge_page import browser, run

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
CID = "17933"
FINALS = """
  const cid = "%(cid)s";
  const counts = { lectures: { done: 5, of: 12 }, files: { done: 3, of: 4 }, practised: { answers: 30, reviews: 12 }, made: { done: 1, of: 2 }, missed: 4, todo: 7 };
  St.mocks.finals = () => ({ ok: true, on: true, plan: [
      { kind: "transcribe", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 7 },
      { kind: "cards", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 18 },
      { kind: "weak", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", week: 9, why: "missed", n: 3, quiz: "" }],
    exams: [{ course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", kind: "final", needs_day: false,
              when: { date: "2026-12-28", time: "09:00", from: "announced", days: 8 }, counts },
            { course_id: "19226", code: "EEE 215", key: "syllabus:Final Exam:16", name: "Final Exam", kind: "final", needs_day: true,
              when: { date: "2026-12-28", from: "week", end: "2027-01-08", days: 8 }, counts }] });
""" % {"cid": CID}


@browser
def test_the_grade_dialog_asks_for_the_grades_first_then_says_the_best_letter_and_whats_missing(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "course", courseId: "%(cid)s", tab: "overview" }); await until(() => $("#view .ov-card .fn-grade-btn"));
    $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    const look = () => ({ wait: ($("#overlay .fn-wait") || {}).textContent || "", letters: $$("#overlay .fn-letter").length,
      best: ($("#overlay .fn-best") || {}).textContent || "", marked: $$("#overlay .fn-letter.best b").map((b) => b.textContent),
      notes: $$("#overlay .fn-note").map((n) => n.textContent.trim()) });
    out.first = look();
    t.load({ lang: "tr", table: %(tr)s }); St.closeModal(); $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    out.tr = look(); t.load({ lang: "en", table: {} }); St.closeModal(); $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    const grade = async (i, v) => { const el = $$("#overlay .fn-part")[i].querySelector("[data-f=grade]"); el.value = v; el.dispatchEvent(new Event("input", { bubbles: true }));
      await until(() => !$("#overlay .fn-wait") || v === ""); await tick(400); };
    await grade(0, "80"); out.one = look();
    await grade(1, "60"); out.both = look();
    // a grade IEULearn filled in counts as a grade: the letters show (and it stays IEULearn's, dashed)
    St.closeModal();
    const was = St.mocks.final_grades;
    St.mocks.final_grades = (c) => { const r = was(c); r.parts = r.parts.map((p, i) => (i === 0 ? { ...p, grade: 90, auto: { n: 2, names: ["Quiz 1", "Quiz 2"] } } : { ...p, grade: null }));
      r.result = { ...r.result, ok: true, parts: 2, graded: 1, empty: 1, missing: ["Midterm"], best: { letter: "DD", from: 60, need: 84, state: "need" } }; return r; };
    $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc")); await tick(100);
    out.auto = { ...look(), dashed: !!$("#overlay .fn-g.auto") };
""" % {"cid": CID, "tr": TR})
    first, tr = out["first"], out["tr"]
    # before any grade: one line of what to do, no letter "out of reach"
    assert first["wait"] == "Type your grades and I'll show what you need on the final for each letter."
    assert first["letters"] == 0 and first["best"] == "" and first["notes"] == []
    assert tr["wait"] == "Notlarını yaz, her harf için finalde kaç gerektiğini göstereyim." and tr["letters"] == 0
    # 20 % at 80 = 16 of 100: DC needs (65 - 16) / 0.5 = 98, CC 108; the midterm is named, counted as 0
    one = out["one"]
    assert one["letters"] == 7 and one["best"] == "Best within reach: DC, with 98 on the final." and one["marked"] == ["DC"]
    assert one["notes"] == ["Midterm has no grade yet, so it counts as 0."]
    both = out["both"]                                      # + 30 % at 60: 34; BB needs 92, BA 102
    assert both["best"] == "Best within reach: BB, with 92 on the final." and both["marked"] == ["BB"] and both["notes"] == []
    auto = out["auto"]
    assert auto["wait"] == "" and auto["letters"] == 7 and auto["dashed"] and "DD" in auto["best"]


@browser
def test_finals_mode_puts_todays_plan_at_the_top_of_the_right_column(tmp_path):
    out = run(tmp_path, FINALS + """
    St.go({ name: "home" }); await until(() => $("#view .fn-block") && $("#view .h5-hero") && $("#view .fn-today")); await tick(300);
    const col = $("#view .h5-top .h5-col"), kids = col ? [...col.children].map((x) => x.className) : [];
    out.col = kids; out.planInBlock = !!$("#view .fn-block .fn-plan"); out.carry = $$("#view .h5-carry").length;
    out.planTop = Math.round($("#view .fn-today").getBoundingClientRect().top - $("#view .h5-hero").getBoundingClientRect().top);
    out.items = $$("#view .fn-today .fn-item").map((r) => r.dataset.kind);
    // each exam's day and time on one line, whole; the countdown's words 12 px at least
    out.days = $$("#view .fn-exam .fn-day").map((d) => { const r = d.getBoundingClientRect(), box = d.closest(".fn-sub").getBoundingClientRect();
      return [d.textContent, d.scrollWidth <= d.clientWidth + 1 && r.right <= box.right + 1, Math.round(r.height)]; });
    out.sizes = $$("#view .fn-count small").map((s) => parseFloat(getComputedStyle(s).fontSize));
    // with no exam on a cover there is no right column for it: the plan stays beside the exams
    const soon = St.soonExams; St.soonExams = () => []; St.renderView(); await tick(100);
    out.noHero = { inBlock: !!$("#view .fn-block .fn-plan"), top: !!$("#view .fn-today") };
    St.soonExams = soon;
""", today="2026-12-20T10:00:00")
    assert out["col"][0].startswith("h-block fn-today") and "h5-carry-list" in out["col"][1]
    assert out["planTop"] < 40 and not out["planInBlock"] and out["carry"] <= 1     # at the top, beside the cover
    assert out["items"] == ["transcribe", "cards", "weak"]
    assert out["days"][0][0] == " · Mon 28 Dec, 09:00" and out["days"][1][0] == " · Week of Mon 28 Dec"
    assert all(whole and height <= 20 for _, whole, height in out["days"]), out["days"]
    assert out["sizes"] and min(out["sizes"]) >= 12
    assert out["noHero"] == {"inBlock": True, "top": False}
