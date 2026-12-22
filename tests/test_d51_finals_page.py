"""Finals week on the page (5.1, finals.js, in Edge with the preview's made-up data): Home's Finals with each exam's
countdown, "Set the day" and the readiness counts, Today's plan with one button each, the study streak beside the
date with its freezes and Hide, and What do I need on the final? on the course page and a final's page, in English
and Turkish and in few words. The preview's own term is weeks before its finals: none of it shows there."""

import json

from edge_page import browser, run

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
CID = "17933"
WORDS = """
  const words = (el) => { const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let s = "";
    while (w.nextNode()) { const p = w.currentNode.parentElement; if (p && p.checkVisibility({ checkVisibilityCSS: true })) s += " " + w.currentNode.data; }
    return s.trim().split(/\\s+/).filter(Boolean).length; };
"""
FINALS = """
  const calls = [];
  const spy = (name, fn) => { const was = St.mocks[name]; St.mocks[name] = (...a) => { calls.push([name, ...a]); return fn ? fn(...a) : was(...a); }; };
  const cid = "%(cid)s";
  const counts = { lectures: { done: 5, of: 12 }, files: { done: 3, of: 4 }, practised: { answers: 30, reviews: 12 }, made: { done: 1, of: 2 }, missed: 4, todo: 7 };
  spy("finals", () => ({ ok: true, on: true, plan: [
      { kind: "transcribe", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 7,
        days: [10, 11, 12, 13, 14, 15, 16].map((d) => `${cid}|2026-10-${d}|lecture`) },
      { kind: "cards", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 18 },
      { kind: "mistakes", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 4 },
      { kind: "weak", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", week: 9, why: "missed", n: 3, quiz: "" }],
    exams: [{ course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", kind: "final", needs_day: true,
              when: { date: "2026-12-28", from: "week", end: "2027-01-08", days: 8 }, counts },
            { course_id: cid, code: "MATH 240", key: "midterm:2", name: "Midterm 2", kind: "midterm", needs_day: false,
              when: { date: "2026-12-23", time: "10:00", from: "announced", days: 3 }, counts }] }));
  spy("study_streak", () => ({ ok: true, show: true, days: 4, freezes: 1, max: 2, today: true, frozen: ["2026-12-14"], best: 4 }));
  spy("exam_set_day", () => ({ ok: true, room: {} }));
"""


@browser
def test_home_shows_finals_with_countdowns_set_the_day_and_todays_plan(tmp_path):
    out = run(tmp_path, WORDS + FINALS % {"cid": CID} + """
    const parts = (el) => [...el.children].map((x) => x.textContent.trim()).filter(Boolean).join(" ");
    St.go({ name: "home" }); await until(() => $("#view .fn-block") && $("#top .fn-streak")); await tick(200);
    // (5.3: Today's plan is the top of the right column, beside the next exam's cover)
    const look = () => ({ head: $("#view .fn-block h2").textContent, plan: $("#view .fn-today h2").textContent.trim(),
      exams: $$("#view .fn-exam .fn-text b").map((b) => b.textContent), counts: $$("#view .fn-exam .fn-count").map(parts),
      items: $$("#view .fn-item").map((r) => [r.dataset.kind, r.querySelector(".fn-text b").textContent, r.querySelector("button").dataset.act]),
      nums: $$("#view .fn-exam")[0].querySelectorAll(".fn-num").length ? [...$$("#view .fn-exam")[0].querySelectorAll(".fn-num")].map(parts).join(" ") : "",
      day: $$("#view .fn-exam .fn-text small").map((s) => s.textContent), words: words($("#view .fn-block")) + words($("#view .fn-today")),
      chip: $("#top .fn-streak").textContent.trim(), pct: $("#view .fn-block").textContent.includes("%%") });
    out.en = look();
    t.load({ lang: "tr", table: %(tr)s }); St.renderView(); St.renderTop(); out.tr = look(); t.load({ lang: "en", table: {} }); St.renderView(); St.renderTop();
    // the day of one known only by its week: picked within its week, then saved and the list asked again
    const asked = calls.filter((c) => c[0] === "finals").length;
    $("#view .fn-count.set").click(); await tick(100);
    const box = $("#fn-day-in"); out.range = [box.min, box.max, $("#overlay .modal h2").textContent.trim()];
    box.value = "2027-01-05"; $("#overlay [data-act=fn-day-save]").click(); await until(() => calls.filter((c) => c[0] === "finals").length > asked);
    out.saved = calls.find((c) => c[0] === "exam_set_day"); out.closed = !$("#overlay .modal");
""" % {"tr": TR}, today="2026-12-20T10:00:00")
    en, tr = out["en"], out["tr"]
    assert en["head"] == "Finals" and en["plan"] == "Today's plan" and en["exams"] == ["Final Exam", "Midterm 2"]
    assert en["counts"] == ["Set the day", "3 days left"]
    assert en["day"][0] == "MATH 240 · Week of Mon 28 Dec" and en["day"][1].endswith(", 10:00")
    assert en["nums"] == "Lectures 5 / 12 Practised 42 Made 1" and not en["pct"]      # three counts, never one percentage
    assert en["items"] == [["transcribe", "Transcribe 7 lectures", "fn-tx"], ["cards", "Study 18 flashcards", "fc-study"],
                           ["mistakes", "Redo 4 missed questions", "er-practice"], ["weak", "Practise week 9: the most missed", "pg-make"]]
    assert en["chip"] == "4"
    # (two exams and four plan items, 88 words in English on 20 Dec: each its course, name, day and three counts)
    assert en["words"] <= 90 and tr["words"] <= 90, (en["words"], tr["words"])
    assert tr["head"] == "Finaller" and tr["plan"] == "Bugünün planı" and tr["counts"][0] == "Günü seç"
    assert out["range"][:2] == ["2026-12-28", "2027-01-08"] and "Final Exam" in out["range"][2]
    assert out["saved"] == ["exam_set_day", CID, "syllabus:Final Exam:16", "2027-01-05"] and out["closed"]


@browser
def test_home_shows_each_exam_once_in_the_finals_fortnight(tmp_path):
    # (the 5.1 review: the next exam was on its cover, again first in Finals, and every later one again in Coming up;
    # Today's plan's flashcards again in Carry on) the preview's own next exams made the finals ones
    out = run(tmp_path, """
    St.go({ name: "home" }); await until(() => S.home.data && S.finals.data && $("#view .h5-hero")); await tick(200);
    const soon = St.soonExams(), pair = (b) => [b.dataset.cid, b.dataset.name];
    const coming = () => $$("#view .h5-coming[data-act=ready-open]").map(pair);
    out.n = soon.length; out.comingBefore = coming();
    const row = (x, i) => ({ course_id: x.c.id, code: x.c.code, key: x.key, name: x.e.name, kind: "midterm", needs_day: false,
      when: { date: "2026-12-2" + (2 + i), from: "announced", days: 2 + i }, counts: null });
    const exams = soon.slice(0, 3).map(row), cid = soon[0].c.id;
    const plan = (c) => [{ kind: "cards", course_id: c, code: "X", key: "k", name: "Final Exam", n: 5 }];
    let mine = plan(cid);
    St.mocks.finals = () => ({ ok: true, on: true, exams, plan: mine });
    S.practice.summary = { ...(S.practice.summary || {}), due: 5, courses: [{ id: cid, code: "X", deck: { today: 5 } }] };
    await St.finals.load(); await until(() => $("#view .fn-block")); await tick(100);
    out.hero = pair($("#view .h5-hero .h5-go")); out.finals = $$("#view .fn-exam [data-act=ready-open]").map(pair);
    out.comingAfter = coming(); out.exams = exams.map((x) => [x.course_id, x.name]);
    out.carry = $$("#view .h5-carry").map((x) => x.textContent.replace(/\\s+/g, " ").trim());
    out.labels = [...$$("#view .fn-block button[aria-label]"), ...$$("#view .fn-today button[aria-label]")].map((b) => b.getAttribute("aria-label"));
    // the plan's cards of another course: Carry on's line stays (it says this course's)
    mine = plan("another"); await St.finals.load(); await tick(100);
    out.carryOther = $$("#view .h5-carry").map((x) => x.textContent.replace(/\\s+/g, " ").trim());
""", today="2026-12-20T10:00:00")
    assert out["n"] >= 2, out                                     # (the preview has more than one exam coming)
    fin, came, hero = out["finals"], out["comingAfter"], out["hero"]
    assert hero == out["exams"][0] and hero not in fin           # the cover's exam isn't listed again under it
    assert fin == out["exams"][1:]
    assert not [x for x in came if x in out["exams"]]            # Coming up: none of the Finals list's
    assert [x for x in out["comingBefore"] if x in out["exams"][1:]]     # (which it had before finals mode)
    assert not [x for x in out["carry"] if "flashcards due today" in x]
    assert [x for x in out["carryOther"] if "5 flashcards due today" in x]
    assert f"Open {fin[0][1]}, " in out["labels"][0] and "Start: Study 5 flashcards, X" in out["labels"]


@browser
def test_the_streak_says_its_freezes_and_hides(tmp_path):
    out = run(tmp_path, FINALS % {"cid": CID} + """
    St.go({ name: "home" }); await until(() => $("#top .fn-streak"));
    $("#top .fn-streak").click(); await tick(100);
    out.dialog = $("#overlay .modal").textContent.replace(/\\s+/g, " ").trim();
    out.dots = $$("#overlay .fn-dots i").map((i) => i.classList.contains("on"));
    $("#overlay [data-act=fn-streak-hide]").click(); await until(() => !$("#overlay .modal")); await tick(100);
    out.after = !!$("#top .fn-streak"); out.setting = S.settings.show_streak;
    St.go({ name: "settings" }); await tick(100); St.settingsGo("set-streak"); await tick(100);
    out.row = !!document.getElementById("set-streak") && !$("#set-streak input").checked;
""", today="2026-12-20T10:00:00")
    d = out["dialog"]
    assert d.startswith("4 days in a row") and "Freezes: 1 of 2" in d and "A freeze covered Mon 14 Dec." in d
    assert "review a flashcard or finish a quiz" in d             # (a try is saved when a quiz ends)
    for guilt in ("lost", "broke", "fail", "lives"):
        assert guilt not in d.lower()
    assert out["dots"] == [True, False]
    assert out["after"] is False and out["setting"] is False and out["row"]


@browser
def test_no_finals_and_no_streak_on_the_previews_term(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await until(() => S.home.data && S.finals.data && S.finals.streak); await tick(200);
    out.block = !!$("#view .fn-block"); out.chip = !!$("#top .fn-streak");
""")
    assert out["block"] is False and out["chip"] is False          # (finals weeks away; no study day yet)


@browser
def test_what_do_i_need_on_the_final_from_the_course_page_and_a_finals_page(tmp_path):
    out = run(tmp_path, """
    const calls = []; const was = St.mocks.final_grades_set;
    St.mocks.final_grades_set = (...a) => { calls.push(a); return was(...a); };
    St.go({ name: "course", courseId: "%(cid)s", tab: "overview" }); await until(() => $("#view .ov-card .fn-grade-btn"));
    $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    const rows = () => $$("#overlay .fn-part").map((r) => [r.querySelector(".fn-name").value, r.querySelector("[data-f=weight]").value, !!r.querySelector(".fn-q")]);
    out.parts = rows();
    const grade = (i, v) => { const el = $$("#overlay .fn-part")[i].querySelector("[data-f=grade]"); el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); };
    grade(0, "80"); grade(1, "60"); await until(() => calls.length); await tick(100);
    out.letters = $$("#overlay .fn-letter").map((x) => [x.querySelector("b").textContent, x.querySelector("span").textContent]);
    out.sent = calls[calls.length - 1];
    out.text = $("#overlay .fn-calc").textContent.replace(/\\s+/g, " ");
    $("#overlay [data-act=fn-add]").click(); await until(() => $$("#overlay .fn-part").length === out.parts.length + 1);
    out.added = rows().map((r) => r[2]);
    // a final's page has the same button beside it
    St.closeModal();
    const room = St.mocks.exam_room;
    St.mocks.exam_room = (cid, key) => { const r = room(cid, key); r.room.assessment = { ...r.room.assessment, kind: "final", name: "Final Exam" };
      r.room.when = { date: "2027-01-04", time: "", from: "week", others: [], end: "2027-01-08", days: 15 }; return r; };
    act("ready-open", { cid: "%(cid)s", name: "Final Exam" }); await until(() => S.examroom.room && $("#view .xm-page")); await tick(100);
    out.room = !!$("#view .xm-grade [data-act=fn-grades]");
""" % {"cid": CID})
    assert out["parts"] == [["Quizzes", "20", False], ["Midterm", "30", False], ["Final Exam", "50", True]]
    # 16 + 18 = 34 so far: AA needs (90 - 34) / 0.5 = 112, DD (60 - 34) / 0.5 = 52
    assert out["letters"][0] == ["AA", "out of reach"] and out["letters"][-1] == ["DD", "52"] and len(out["letters"]) == 7
    assert out["sent"][0] == CID and [p["grade"] for p in out["sent"][1]] == ["80", "60", None]
    assert "never go to the AI" in out["text"] and "IEU's standard letter scale" in out["text"]
    assert out["added"] == [False, False, False, True]             # a new part goes before the final
    assert out["room"]
