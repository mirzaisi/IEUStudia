"""The Make window (create.js, 5.0 step 6), in Edge with the preview's made-up data (edge_page.py): each way in opens
it on the right course, exam and weeks; it says little (60 words, 6 controls); a choice moves nothing on screen; Make
gets the missing files first and then starts the right kind with the right scope; every old option is under
Options; a plan's Update opens it with that plan's settings and makes a new version."""

import datetime as dt

from edge_page import browser, run

AHEAD, PAST = str(dt.date.today() + dt.timedelta(days=6)), str(dt.date.today() - dt.timedelta(days=2))

OPEN = """
    const open = async (fn) => { St.closeModal(); await fn(); await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go")); await tick(60); return St.make.state(); };
    const brief = (k) => ({ cid: k.cid, kind: k.kind, len: k.len, target: k.target, weeks: [...k.weeks].sort((a, b) => a - b) });
"""


@browser
def test_every_way_in_opens_it_on_the_right_course_exam_and_weeks(tmp_path):
    out = run(tmp_path, OPEN + """
    out.plan = brief(await open(() => act("plan-new", { id: "17933" })));
    out.prep = brief(await open(() => act("plan-new", { id: "17933", kind: "prep", focus: "Midterm", key: "midterm:0" })));
    out.sheet = brief(await open(() => act("pack-new", { id: "17933", kind: "sheet", weeks: "3,4" })));
    out.pack = brief(await open(() => act("pack-new", { id: "17933" })));
    out.quiz = brief(await open(() => act("qz-new", { cid: "17933" })));
    out.cards = brief(await open(() => act("fc-make", { cid: "17933" })));
    out.week = brief(await open(() => St.practice.quizDialog("17933", { mode: "weeks", weeks: [5] })));
    out.room = brief(await open(() => St.practice.quizDialog("17933", { mode: "next", key: "midterm:0" })));
    out.lecture = brief(await open(() => St.practice.quizDialog("17933", { mode: "lecture", day: "d4" })));
    out.lectureScope = St.make.scope();
    out.weak = brief(await open(() => St.practice.quizDialog("17933", { mode: "weak" })));
    out.weakScope = St.make.scope();
    out.menu = brief(await open(() => St.make.open({ cid: "17933", weeks: [6] })));
    // a typed exam the app doesn't know: kept as it was named, with its day
    out.typed = brief(await open(() => act("plan-new", { id: "17933", focus: "Lab quiz", weeks: "5", day: "@AHEAD@" })));
    out.typedScope = St.make.scope();
    await open(() => act("plan-new", { id: "17933", focus: "Lab quiz", weeks: "5", day: "@PAST@" }));
    out.typedPast = St.make.scope().deadline;
    // the exam page's shape (v5-pages: name, and the older kinds pack and quick)
    out.page = brief(await open(() => St.make.open({ cid: "17933", kind: "pack", key: "", name: "Midterm", weeks: [], day: "" })));
    out.pageQuick = brief(await open(() => St.make.open({ cid: "17933", kind: "quick", name: "Lab quiz", weeks: [5], day: "" })));
    // the chat: its card and /make
    S.chat.data = { course_id: "17933", messages: [] };
    out.card = brief(await open(() => St.runAction({ action: "make", kind: "sheet", focus: "Quiz 3", weeks: [3, 4] }, "17933")));
    out.cardText = St.actionCards('Here.\\n```ieustudia\\n{"action": "make", "kind": "sheet", "focus": "Quiz 2", "weeks": [3, 9, 10]}\\n```', 7, false, {}).html;
    out.command = brief(await open(() => St.slashCommand("/make cheatsheet quiz 3")));
    out.commandCards = brief(await open(() => St.slashCommand("/make cards weeks 3 4")));
    out.commandQuiz = brief(await open(() => St.slashCommand("/make quiz quiz 3")));
    out.commandPractice = brief(await open(() => St.slashCommand("/make practice quiz weeks 4 5")));
    out.commandExam = brief(await open(() => St.slashCommand("/make cards quiz 3")));
    St.closeModal();
""".replace("@AHEAD@", AHEAD).replace("@PAST@", PAST))
    # (MATH 240's next quiz as the course page and Home name it: Quiz 3, weeks 3 and 4)
    assert out["plan"] == {"cid": "17933", "kind": "videos", "len": "short", "target": "quiz:3", "weeks": [3, 4]}
    assert out["prep"] == {"cid": "17933", "kind": "guide", "len": "short", "target": "midterm:0", "weeks": [3, 4, 5, 6]}
    assert out["sheet"] == {"cid": "17933", "kind": "sheet", "len": "full", "target": "weeks", "weeks": [3, 4]}
    assert out["pack"]["kind"] == "guide" and out["pack"]["len"] == "full" and out["pack"]["target"] == "quiz:3"
    assert out["quiz"]["kind"] == "quiz" and out["quiz"]["target"] == "quiz:3"
    assert out["cards"]["kind"] == "cards"
    assert out["week"]["target"] == "weeks" and out["week"]["weeks"] == [5]
    assert out["room"]["target"] == "midterm:0" and out["room"]["weeks"] == [3, 4, 5, 6]
    assert out["lecture"]["target"] == "preset" and out["lectureScope"]["days"] == ["d4"] and out["lectureScope"]["weeks"] == [4]
    assert out["weak"]["target"] == "preset" and out["weakScope"]["weak"] is True
    assert out["menu"]["target"] == "weeks" and out["menu"]["weeks"] == [6]
    assert out["typed"]["target"] == "typed" and out["typed"]["weeks"] == [5]
    assert (out["typedScope"]["focus"], out["typedScope"]["deadline"]) == ("Lab quiz", AHEAD)
    assert out["typedPast"] == ""                                          # (a day gone by: none)
    assert out["page"] == {"cid": "17933", "kind": "guide", "len": "full", "target": "midterm:0", "weeks": [3, 4, 5, 6]}
    assert out["pageQuick"]["kind"] == "videos" and out["pageQuick"]["target"] == "typed" and out["pageQuick"]["weeks"] == [5]
    assert out["commandQuiz"]["kind"] == "quiz" and out["commandQuiz"]["target"] == "quiz:3"
    assert out["commandPractice"]["kind"] == "quiz" and out["commandPractice"]["weeks"] == [4, 5]
    assert out["commandExam"]["kind"] == "cards" and out["commandExam"]["target"] == "quiz:3"
    assert out["card"] == {"cid": "17933", "kind": "sheet", "len": out["card"]["len"], "target": "quiz:3", "weeks": [3, 4]}
    # (rs-chat: a suggestion is a quiet button, its weeks in its title)
    assert "Cheatsheet for Quiz 2" in out["cardText"] and 'title="Quiz 2 · weeks 3, 9, 10"' in out["cardText"] and "primary" not in out["cardText"]
    assert out["command"]["kind"] == "sheet" and out["command"]["target"] == "quiz:3"
    assert out["commandCards"]["kind"] == "cards" and out["commandCards"]["weeks"] == [3, 4]


@browser
def test_it_says_little_and_a_choice_moves_nothing(tmp_path):
    out = run(tmp_path, OPEN + """
    await open(() => act("pack-new", { id: "17933", kind: "sheet", weeks: "4,5" }));
    const m = $(".modal.mk");
    const words = () => { const more = $("#mk-more"); const all = m.innerText.split(/\\s+/).filter((w) => /\\p{L}/u.test(w)); const extra = more.hidden ? 0 : more.innerText.split(/\\s+/).filter((w) => /\\p{L}/u.test(w)).length; return all.length - extra; };
    out.words = {};
    for (const k of St.make.kinds) { act("mk-kind", { kind: k }); await tick(400); out.words[k] = words(); }
    // the controls: what to make, what for, the weeks, the missing line's button, the box, Options and Make
    const groups = [".kinds", ".fors", ".week-pick", "#mk-hard input", "[data-act='mk-more']", "#mk-go"].filter((s) => $(".modal.mk " + s));
    out.groups = groups.length;
    out.closeOnly = [...m.querySelectorAll("button, input, select")].filter((x) => !x.closest(".kinds, .fors, .week-pick, #mk-missing, #mk-more") && !x.closest("#mk-hard")).map((x) => x.dataset.act).sort();
    const where = () => ["#mk-gets", "#mk-fors", "#mk-weeks", "#mk-missing", "#mk-hard", ".mk-foot", "#mk-go", "[data-act='mk-more']"].map((s) => { const r = $(s).getBoundingClientRect(); return [s, Math.round(r.top), Math.round(r.height), Math.round(r.left), Math.round(r.width)].join(":"); }).join(" ");
    // (5.0 round 4: a cheatsheet and cards have no "Anything you find hard?" row, and no empty gap where it was: the
    // window is shorter for them. Within each of the two shapes nothing moves)
    const shape = () => (["sheet", "cards"].includes(St.make.state().kind) ? "short" : "long");
    const snap = () => { const b = m.getBoundingClientRect(); return { at: where(), size: [Math.round(b.top), Math.round(b.height), Math.round(b.width)].join(":") }; };
    const first = {}, moved = [];
    const same = (what) => { const now = snap(), was = first[shape()] || (first[shape()] = now); if (now.at !== was.at || now.size !== was.size) moved.push([what, now.at, now.size]); };
    same("start");
    for (const k of St.make.kinds) { act("mk-kind", { kind: k }); await tick(50); same("kind " + k); await tick(400); same("kind " + k + " later"); }
    for (const v of [...document.querySelectorAll(".modal.mk .for")].map((b) => b.dataset.v)) { $(`.modal.mk .for[data-v="${v}"]`).click(); await tick(400); same("for " + v); }
    for (const b of [...document.querySelectorAll(".modal.mk .week-pick button")]) { b.click(); await tick(30); same("week " + b.dataset.no); b.click(); await tick(400); same("week back " + b.dataset.no); }
    const w = $(".modal.mk [data-act='mk-wait']"); if (w) { w.click(); await tick(100); same("wait"); w.click(); await tick(100); }
    out.moved = moved;
    const tall = (s) => +s.size.split(":")[1];
    out.shorter = first.long && first.short ? tall(first.long) - tall(first.short) : null;
    out.backdrops = document.querySelectorAll(".backdrop").length;
    // (round 4 review) cards say their weeks' topics as the cheatsheet does: no blank row above the footer
    act("mk-kind", { kind: "cards" }); await tick(400); out.cardsRow = $("#mk-missing").innerText.trim();
    St.closeModal();
""")
    assert out["cardsRow"], "cards: an empty row above the footer"
    assert all(n <= 60 for n in out["words"].values()), out["words"]
    assert out["groups"] == 6
    assert out["closeOnly"] == ["mk-go", "mk-more", "modal-close"]
    assert out["moved"] == [], out["moved"][:3]
    assert out["shorter"] and out["shorter"] >= 40                  # (no empty gap where the row was)
    assert out["backdrops"] == 1


@browser
def test_make_gets_the_missing_files_then_starts_the_kind_with_its_scope(tmp_path):
    out = run(tmp_path, OPEN + """
    const asked = [];
    for (const n of ["plan_create", "quiz_create", "cards_make"]) { const was = St.mocks[n]; St.mocks[n] = (cid, sc) => { asked.push([n, cid, JSON.parse(JSON.stringify(sc))]); return was ? was(cid, sc) : { ok: true }; }; }
    const downloads = []; const dl = St.mocks.materials_download; St.mocks.materials_download = (ids) => { downloads.push(ids); return dl(ids); };
    // a cheatsheet of weeks 5 and 6: two files not on this PC (g5, f6), downloaded first
    await open(() => act("pack-new", { id: "17933", kind: "sheet", weeks: "5,6" }));
    out.missing = $("#mk-missing").innerText;
    $("#mk-go").click();
    await until(() => asked.length === 1, 15000);
    out.downloads = downloads;
    out.sheet = asked[0];
    out.view = S.view.name;
    // videos for Quiz 3: no deadline but the exam's day, minutes as a ceiling, extra practice off
    await open(() => act("plan-new", { id: "17933" }));
    $("#mk-go").click(); await until(() => asked.length === 2, 15000);
    out.videos = asked[1][2];
    out.quick = !!$("#overlay .qv");
    // a quiz of 5 questions from Options
    await open(() => act("qz-new", { cid: "17933" }));
    act("mk-more", {}); await tick(50);
    out.quizOptions = [...document.querySelectorAll("#mk-more .mk-opt > .t")].map((x) => x.textContent.trim());
    act("mk-count", { v: "5" }); await tick(50);
    $("#mk-go").click(); await until(() => asked.length === 3, 15000);
    out.quiz = asked[2]; await tick(60); out.quizView = [S.view.name, S.view.courseId, S.view.tab];
    // cards: files only
    await open(() => act("fc-make", { cid: "17933" }));
    act("mk-more", {}); await tick(50);
    out.cardsHasLectures = !!document.querySelector("#mk-more [data-act='mk-item'][data-kind='day']");
    $("#mk-go").click(); await until(() => asked.length >= 4, 15000);
    out.cards = asked[3]; await until(() => S.view.name === "course", 5000).catch(() => {});
    // (5.0, one rule: cards open where they are made, as a quiz does: the course's Study tab, its Flashcards in view)
    out.cardsView = [S.view.name, S.view.courseId, S.view.tab];
    // a study guide: Options has Short and Full; Full makes a study pack
    await open(() => St.make.open({ cid: "17933", kind: "guide", weeks: [3, 4] }));
    act("mk-more", {}); await tick(50);
    out.guideOptions = [...document.querySelectorAll("#mk-more .mk-opt > .t")].map((x) => x.textContent.trim());
    act("mk-len", { v: "full" }); await tick(50);
    out.fullGets = $("#mk-gets").innerText;
    $("#mk-go").click(); await until(() => asked.length >= 5, 15000);
    out.guide = asked[4];
    // the video options: the ceiling, the language, extra practice (off), the exam's other topics, topics, reasoning
    await open(() => act("plan-new", { id: "17933" }));
    act("mk-more", {}); await tick(50);
    out.videoOptions = [...document.querySelectorAll("#mk-more .mk-opt > .t")].map((x) => x.textContent.trim());
    out.practiceOff = !$("#mk-more [data-mk='practice']").checked;
    out.deadlineField = !!document.querySelector(".modal.mk input[type='date']");
    St.closeModal();
""")
    assert "2 files not on this PC" in out["missing"]
    assert sorted(out["downloads"][0]) == ["f6", "g5"]
    name, cid, sc = out["sheet"]
    assert (name, cid, sc["kind"], sc["weeks"], sc["picked"]) == ("plan_create", "17933", "sheet", [5, 6], True)
    assert "f6" in sc["files"] and "g5" in sc["files"]                  # (in once downloaded)
    assert out["view"] == "plan"
    v = out["videos"]
    assert (v["kind"], v["weeks"], v["focus"], v["focus_key"], v["minutes"], v["extra_practice"]) == ("videos", [3, 4], "Quiz 3", "quiz:3", 180, False)
    assert v["deadline"] == ""                     # a known exam: plans.exam_day finds its day (pinned on purpose)
    assert not out["quick"]               # (Quick videos don't open over the plan being made: the owner's choice, 14 Dec)
    assert out["quiz"][0] == "quiz_create" and out["quiz"][2]["questions"] == 5 and out["quiz"][2]["focus"] == "Quiz 3"
    assert {"Questions", "Kinds", "Questions from", "Model", "Material"} <= set(out["quizOptions"])
    assert not out["cardsHasLectures"]
    assert out["cards"][0] == "cards_make" and out["cards"][2]["kind"] == "cards" and out["cards"][2]["days"] == []
    assert out["quizView"] == ["course", "17933", "practice"] and out["cardsView"] == ["course", "17933", "practice"]
    assert "Length" in out["guideOptions"] and "Worked examples" in out["fullGets"]
    assert out["guide"][0] == "plan_create" and out["guide"][2]["kind"] == "pack"
    assert {"At most", "Language of the videos", "Extra topics to recap"} <= set(out["videoOptions"])
    assert out["practiceOff"] and not out["deadlineField"]


@browser
def test_a_plans_update_opens_it_with_that_plans_settings_and_makes_a_new_version(tmp_path):
    """Pinned on purpose (owner, 14 Dec): Update opened the old plan dialog, with its deadline field; now the Make
    window, on the plan's course, kind, exam, weeks and every setting it has a place for, and Make sends plan_update."""
    out = run(tmp_path, OPEN + """
    const asked = [];
    for (const n of ["plan_create", "plan_update"]) { const was = St.mocks[n]; St.mocks[n] = (id, sc) => { asked.push([n, id, JSON.parse(JSON.stringify(sc))]); return was(id, sc); }; }
    const gen = ((St.mocks.create_options("17933").general || [])[0] || {}).id || "";
    const mock = St.mocks.plan_get("pl1").plan;
    S.planCache.pl1 = { ...mock, scope: { ...mock.scope, kind: "videos", focus: "Quiz 3", focus_key: "quiz:3", weeks: [4, 5], minutes: 120,
      video_lang: "tr", extras: true, extra_practice: true, topics: "counting", difficulties: "when to use Bayes", model: "haiku", files: [] } };
    const k = await open(() => act("plan-update", { id: "pl1" }));
    out.state = { parent: k.parent && k.parent.id, kind: k.kind, target: k.target, weeks: [...k.weeks].sort((a, b) => a - b), minutes: k.minutes,
      lang: k.lang, extras: k.extras, practice: k.practice, topics: k.topics, hard: k.hard, model: k.model, gen: gen ? k.files.has(gen) : null };
    out.title = $("#mk-title").textContent; out.go = $("#mk-go").innerText.trim();
    out.kinds = [...document.querySelectorAll(".modal.mk .kind")].map((b) => [b.dataset.kind, b.disabled]);
    out.hardBox = $("#mk-hard input").value;
    act("mk-kind", { kind: "quiz" }); await tick(50); out.still = St.make.state().kind;
    act("mk-more", {}); await tick(50);
    out.options = [...document.querySelectorAll("#mk-more .mk-opt > .t")].map((x) => x.textContent.trim());
    out.course = !!$("#mk-more [data-act='mk-course']");
    out.minutes = $("#mk-more [data-mk='minutes']").value; out.lang = $("#mk-more [data-mk='lang']").value;
    out.switches = [$("#mk-more [data-mk='practice']").checked, ($("#mk-more [data-mk='extras']") || {}).checked];
    out.date = !!document.querySelector(".modal.mk input[type='date']");
    $("#mk-go").click(); await until(() => asked.length === 1, 15000);
    out.sent = asked[0]; out.view = [S.view.name, S.view.planId];
    // an exam review sheet: a short study guide, it stays short; its extra topics have their place
    St.closeModal();
    S.planCache.pl1 = { ...mock, scope: { ...mock.scope, kind: "prep", focus: "", focus_key: "", weeks: [3], topics: "trees" } };
    const g = await open(() => act("plan-update", { id: "pl1" }));
    out.prep = { kind: g.kind, len: g.len, target: g.target, weeks: [...g.weeks], topics: g.topics, go: $("#mk-go").innerText.trim(), title: $("#mk-title").textContent };
    act("mk-more", {}); await tick(50);
    out.prepOptions = [...document.querySelectorAll("#mk-more .mk-opt > .t")].map((x) => x.textContent.trim());
    act("mk-len", { v: "full" }); await tick(30); out.prep.after = St.make.state().len;
    $("#mk-go").click(); await until(() => asked.length === 2, 15000);
    out.prepSent = asked[1];
    // an exam the app doesn't know, an older plan's own time, its levels with Options left closed; the old deadline is
    // neither shown as the exam's day nor sent
    St.closeModal();
    S.planCache.pl1 = { ...mock, scope: { ...mock.scope, kind: "videos", focus: "Lab quiz", focus_key: "", los: [3, 4], weeks: [4], minutes: 90, effort: "high", verify_effort: "medium" } };
    const y = await open(() => act("plan-update", { id: "pl1" }));
    out.typed = { target: y.target, leaf: !!$(".modal.mk .for.on .mk-date"), scope: St.make.scope() };
    act("mk-more", {}); await tick(50);
    out.typed.minutes = $("#mk-more [data-mk='minutes']").value;
    out.typed.after = St.make.scope();
    St.closeModal();
    // a new one afterwards is a new one
    const z = await open(() => act("plan-new", { id: "17933" }));
    out.fresh = [z.parent, $("#mk-go").innerText.trim(), [...document.querySelectorAll(".modal.mk .kind")].some((b) => b.disabled), z.minutes];
    St.closeModal();
""")
    s = out["state"]
    assert (s["parent"], s["kind"], s["target"], s["weeks"], s["minutes"], s["lang"]) == ("pl1", "videos", "quiz:3", [4, 5], 120, "tr")
    assert (s["extras"], s["practice"], s["topics"], s["hard"], s["model"]) == (True, True, "counting", "when to use Bayes", "haiku")
    assert s["gen"] in (None, False)                                       # (the plan read none of the course-wide files)
    assert out["title"] == "Update the videos" and out["go"] == "Update" and out["hardBox"] == "when to use Bayes"
    assert [d for _, d in out["kinds"]] == [False, True, True, True, True] and out["still"] == "videos"
    assert {"At most", "Language of the videos", "Extra topics to recap", "Model"} <= set(out["options"]) and "Course" not in out["options"]
    assert not out["course"] and out["minutes"] == "120" and out["lang"] == "tr" and out["switches"] == [True, True] and not out["date"]
    name, pid, sc = out["sent"]
    assert (name, pid) == ("plan_update", "pl1")
    assert (sc["kind"], sc["weeks"], sc["focus_key"], sc["minutes"], sc["video_lang"], sc["extras"], sc["extra_practice"]) == ("videos", [4, 5], "quiz:3", 120, "tr", True, True)
    assert (sc["topics"], sc["difficulties"], sc["model"], sc["deadline"]) == ("counting", "when to use Bayes", "haiku", "")
    assert out["view"][0] == "plan"
    p = out["prep"]
    assert (p["kind"], p["len"], p["target"], p["weeks"], p["topics"], p["after"]) == ("guide", "short", "weeks", [3], "trees", "short")
    assert p["go"] == "Write it again" and p["title"] == "Update the study guide"
    assert "Extra topics to recap" in out["prepOptions"] and "Length" not in out["prepOptions"]
    assert out["prepSent"][0] == "plan_update" and out["prepSent"][2]["kind"] == "prep" and out["prepSent"][2]["topics"] == "trees"
    y = out["typed"]
    assert y["target"] == "typed" and not y["leaf"] and y["minutes"] == "90"
    for sc in (y["scope"], y["after"]):
        assert (sc["focus"], sc["los"], sc["deadline"], sc["minutes"]) == ("Lab quiz", [3, 4], "", 90)
        assert (sc["effort"], sc["verify_effort"]) == ("high", "medium")
    assert out["fresh"] == [None, "Make", False, 180]


@browser
def test_each_kind_has_its_picture_and_the_chosen_one_a_tick(tmp_path):
    out = run(tmp_path, OPEN + """
    await open(() => St.make.open({ cid: "17933", kind: "guide" }));
    const kinds = [...document.querySelectorAll(".modal.mk .kind")];
    out.pics = kinds.map((b) => !!b.querySelector(".kind-pic svg"));
    out.ticks = kinds.map((b) => b.querySelector(".mk-tick").checkVisibility({ visibilityProperty: true }));
    out.hue = getComputedStyle(kinds[0].querySelector(".kind-pic")).getPropertyValue("--h").trim();
    out.courseHue = String(Covers.hue(St.findCourse("17933")));
    // the tile stays grey when chosen (its ring and tick are black): the same fill as the others
    out.fills = [getComputedStyle(kinds[0]).backgroundColor, getComputedStyle(kinds[1]).backgroundColor];
    out.green = getComputedStyle($("#mk-gets .i")).color === getComputedStyle(document.documentElement).getPropertyValue("--green").trim()
      || getComputedStyle($("#mk-gets .i")).color;
    act("mk-kind", { kind: "quiz" }); await tick(60);
    out.after = kinds.map((b) => b.querySelector(".mk-tick").checkVisibility({ visibilityProperty: true }));
    St.closeModal();
""")
    assert out["pics"] == [True] * 5
    assert out["ticks"] == [False, True, False, False, False] and out["after"] == [False, False, False, True, False]
    assert out["hue"] == out["courseHue"]
    assert out["fills"][0] == out["fills"][1]
    assert out["green"] in (True, "rgb(11, 110, 67)"), out["green"]


@browser
def test_every_exam_ahead_can_be_chosen_and_guessed_weeks_say_so(tmp_path):
    out = run(tmp_path, OPEN + """
    // four exams ahead, Quiz 4's and the Final's weeks guessed: the next two show, the rest are under "Other exams"
    const was = St.mocks.create_options;
    St.mocks.create_options = (cid) => { const r = was(cid), day = (r.assessments[1].on || {}).date;
      return { ...r, assessments: [...r.assessments.map((a) => ({ ...a, weeks_from: "announced" })),
        { key: "quiz:4", kind: "quiz", no: 4, name: "Quiz 4", week: 11, los: [], weeks: [5, 6], weeks_from: "guessed", ahead: true, on: { date: day } },
        { key: "final:0", kind: "final", no: 0, name: "Final", week: 14, los: [], weeks: [3, 4, 5, 6], weeks_from: "guessed", ahead: true, on: { date: day } }] }; };
    await open(() => act("plan-new", { id: "17933" }));
    // (each card's words; an exam's day is a calendar leaf beside them, checked below)
    const row = () => [...document.querySelectorAll(".modal.mk .for")].map((b) => (b.querySelector(".text") || b).innerText.replace(/\\s+/g, " ").trim());
    out.row = row();
    out.leaves = [...document.querySelectorAll(".modal.mk .for .mk-date")].map((b) => b.innerText.replace(/\\s+/g, " ").trim());
    out.ticks = [...document.querySelectorAll(".modal.mk .for .mk-tick")].map((b) => b.checkVisibility());
    $(".modal.mk [data-act='mk-others']").click(); await tick(80);
    out.menu = [...document.querySelectorAll("#menu [data-menu]")].map((b) => b.dataset.menu);
    $("#menu [data-menu='final:0']").click(); await tick(150);
    out.open = !!$(".modal.mk");
    out.final = { target: St.make.state().target, weeks: [...St.make.state().weeks].sort((a, b) => a - b), scope: St.make.scope().focus_key };
    out.rowFinal = row();
    // its weeks changed by hand: no longer "our guess"
    act("mk-week", { no: "6" }); await tick(60);
    out.rowChanged = row().find((x) => x.startsWith("Final"));
    // opened for Quiz 4 (guessed)
    await open(() => St.make.open({ cid: "17933", kind: "sheet", key: "quiz:4" }));
    out.q3 = row().find((x) => x.startsWith("Quiz 4"));
    St.closeModal();
""")
    assert out["row"][:2] == ["Quiz 3 weeks 3, 4", "Midterm weeks 3–6"] and out["row"][2].startswith("Other exams 2 more"), out["row"]
    # the two exams with a day show it as a leaf (day and month); only the chosen card has its tick
    assert len(out["leaves"]) == 2 and all(x.split(" ")[0].isdigit() and len(x.split(" ")) == 2 for x in out["leaves"]), out["leaves"]
    assert out["ticks"] == [True, False, False], out["ticks"]
    assert out["menu"] == ["quiz:4", "final:0"] and out["open"]
    assert out["final"] == {"target": "final:0", "weeks": [3, 4, 5, 6], "scope": "final:0"}
    assert out["rowFinal"][0] == "Final weeks 3–6, our guess", out["rowFinal"]
    assert out["rowFinal"][1].startswith("Quiz 3") and out["rowFinal"][2].startswith("Other exams 2 more")
    assert out["rowChanged"] == "Final weeks 3–5"
    assert out["q3"] == "Quiz 4 weeks 5, 6, our guess"


@browser
def test_a_quiz_on_stressed_moments_and_choices_kept_per_course_and_kind(tmp_path):
    out = run(tmp_path, OPEN + """
    // nothing ticked: the moments that stand out, said so; Make clears the ticks and adds its row at once
    const started = []; const qs = St.practice.quizStarted;
    St.practice.quizStarted = (...a) => { started.push([a[0], !!a[1], a[2]]); return qs(...a); };
    await open(() => St.practice.quizDialog("17933", { mode: "stressed", ids: ["s1"], days: ["d4"], items: [], picked: false }));
    out.stood = $(".modal.mk .for.on").innerText.replace(/\\s+/g, " ").trim();
    await open(() => St.practice.quizDialog("17933", { mode: "stressed", ids: ["s1", "s2"], days: ["d4"], items: [] }));
    out.picked = $(".modal.mk .for.on").innerText.replace(/\\s+/g, " ").trim();
    $("#mk-go").click(); await until(() => started.length === 1, 15000);
    out.started = started[0];
    // a quiz of 5 on MATH 240 with Haiku: kept for MATH 240's quizzes, not EEE 242's, nor MATH 240's cards
    await open(() => act("qz-new", { cid: "17933" }));
    act("mk-more", {}); await tick(50);
    act("mk-count", { v: "5" }); await tick(30);
    const m = $("#mk-more [data-mk='model']"); m.value = "haiku"; m.dispatchEvent(new Event("change", { bubbles: true })); await tick(30);
    $("#mk-go").click(); await until(() => started.length === 2, 15000);
    const k1 = await open(() => act("qz-new", { cid: "17933" })); out.same = [k1.count, k1.model];
    const k2 = await open(() => act("qz-new", { cid: "17653" })); out.other = [k2.count, k2.model];
    const k3 = await open(() => act("fc-make", { cid: "17933" })); out.cards = k3.model;
    const k4 = await open(() => St.make.open({ cid: "17933" })); out.lastKind = k4.kind;
    St.closeModal();
""")
    assert out["stood"].startswith("What the lecturer stressed"), out["stood"]
    assert out["picked"].startswith("The moments you picked"), out["picked"]
    assert out["started"] == ["17933", True, True]
    assert out["same"] == [5, "haiku"]
    assert out["other"][0] != 5 and out["other"][1] != "haiku"
    assert out["cards"] != "haiku" and out["lastKind"] == "quiz"


@browser
def test_the_course_wide_files_come_unticked_but_the_exams_own_and_a_class_list_is_ticked_once_let_in(tmp_path):
    """Moved here with the old quiz and cards dialogs (5.0; picks.js): the course-wide and announcement files are
    offered unticked, the exam's posted solutions ticked for it, and a class list is left out with "Include anyway",
    asked first and ticked once let in."""
    out = run(tmp_path, OPEN + """
    const was = St.mocks.create_options, asked = [], let_in = [];
    St.mocks.create_options = (cid) => {
      const r = was(cid);
      const weeks = r.weeks.map((w) => (w.no === 3 ? { ...w, files: [...w.files, { id: "grades", name: "Lab Grades.pdf", pages: 2, ext: "pdf", ready: true, downloaded: true, students: true }] } : w));
      const general = [
        { id: "ann1", title: "Quiz3 - Solutions", name: "Quiz3 - Solutions.pdf", pages: 2, ext: "pdf", ready: true, downloaded: true, group: "announcement", unit: "From announcements", week: 3, for: ["quiz:3"], students: false },
        { id: "syl", title: "Syllabus", name: "Syllabus.pdf", pages: 3, ext: "pdf", ready: true, downloaded: true, group: "course", unit: "Course Documents", week: null, for: [], students: false }];
      return { ...r, weeks, general };
    };
    St.ask = async (o) => { asked.push(o.title); return true; };
    St.mocks.students_include = (id) => { let_in.push(id); return { ok: true }; };
    const box = (id) => { const b = $(`#mk-more [data-act=mk-item][data-id="${id}"]`); return b ? [b.checked, b.disabled] : null; };
    const k = await open(() => act("qz-new", { cid: "17933" }));
    act("mk-more", {}); await tick(50);
    out.target = k.target;
    out.before = { ann: box("ann1"), syl: box("syl"), grades: box("grades") };
    out.text = $("#mk-more .mk-mat").innerText.replace(/\\s+/g, " ");
    $('#mk-more [data-act="students-ok"][data-id="grades"]').click(); await tick(200);
    if (!$("#mk-more .mk-mat")) { act("mk-more", {}); await tick(50); }
    out.after = box("grades"); out.asked = asked; out.letIn = let_in;
    out.scope = St.make.scope().files;
    St.closeModal();
""")
    assert out["target"] == "quiz:3"
    assert out["before"]["ann"] == [True, False] and out["before"]["syl"] == [False, False]   # Quiz 3's solutions, not the rest
    assert out["before"]["grades"] == [False, True]
    assert "Other and announcement files" in out["text"] and "Syllabus.pdf · Course Documents" in out["text"]
    assert "Left out: it lists students Include anyway" in out["text"]
    assert out["asked"] == ["Include this file?"] and out["letIn"] == ["grades"]
    assert out["after"] == [True, False]                                                       # let in: ticked
    assert "grades" in out["scope"] and "ann1" in out["scope"] and "syl" not in out["scope"]

@browser
def test_quiz_this_lo_opens_on_the_exam_that_names_it(tmp_path):
    """Moved here with the old quiz dialog (5.0): an outcome's quiz is for the exam that names it, the one asked for,
    or else the weeks; the outcome goes with it."""
    out = run(tmp_path, OPEN + """
    const lo = async (no, key) => { const k = await open(() => St.practice.quizDialog("17933", { los: [no], topics: "LO" + no + ": x", ...(key ? { key } : {}) }));
      return [k.target, [...k.weeks].sort((a, b) => a - b), St.make.scope().los]; };
    out.five = await lo(5); out.nine = await lo(9); out.mid = await lo(9, "midterm:0");
    St.closeModal();
""")
    assert out["five"] == ["quiz:3", [3, 4], [5]]                   # (MATH 240's Quiz 3 names LO5)
    assert out["nine"][0] == "weeks" and out["nine"][2] == [9]
    assert out["mid"] == ["midterm:0", [3, 4, 5, 6], [9]]
