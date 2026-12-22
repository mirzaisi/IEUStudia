"""5.3's finals items on the page (in Edge with the preview's made-up data): What do I need on the final? asks for the
grades before it shows any letter, then says the best letter within reach and the parts still without a grade."""

import json

from edge_page import browser, run

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
CID = "17933"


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
