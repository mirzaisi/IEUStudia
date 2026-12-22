"""5.0's Home, sidebar, top bar status, Settings in sections and Ctrl+K's places, on the page itself (index.html with
its made-up data, in Edge): what each shows, in English and in Turkish, how many words, and that nothing the old
Settings could change lost its place."""

import json

from edge_page import browser, run

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
# (the preview's made-up term is relative to today: from Thursday on, its Quiz 3, four days ahead, falls after the
# midterm's Monday and the midterm is the next exam. The tests that look at the next exam run on a Monday morning)
MONDAY = "2026-12-14T10:00:00"
WORDS = """
  const words = (el) => { const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let s = "";
    while (w.nextNode()) { const p = w.currentNode.parentElement; if (p && p.checkVisibility({ checkVisibilityCSS: true })) s += " " + w.currentNode.data; }
    return s.trim().split(/\\s+/).filter(Boolean).length; };
"""


@browser
def test_the_sidebar_has_home_ask_my_study_and_calendar_then_the_courses(tmp_path):
    out = run(tmp_path, """
    const top = () => $$("#nav > .nav-item[data-view]:not([data-view=course])").map((b) => [b.dataset.view, b.querySelector(".code").textContent, b.classList.contains("active")]);
    out.home = top();
    out.courses = $$("#nav .nav-item[data-view=course]").length;
    out.all = $("#nav").textContent;
    St.go({ name: "plans" }); out.plans = top();
    St.go({ name: "digest" }); out.digest = top();
    St.go({ name: "study" }); out.study = [top(), $("#top h1").textContent, $$("#view [data-act]").map((b) => b.dataset.act)];
    S.practice.summary = { due: 5, courses: [] }; S.plans = []; St.renderSidebar();
    out.due = $("#nav [data-view=study] .count").textContent;
    S.plans = [{ id: "p", status: "running" }]; St.renderSidebar();
    out.making = !!$("#nav [data-view=study] .count svg");
    t.load({ lang: "tr", table: %s }); St.renderSidebar(); out.tr = top().map((x) => x[1]);
""" % TR)
    assert [x[:2] for x in out["home"]] == [["home", "Home"], ["chat", "Ask"], ["study", "My study"], ["calendar", "Calendar"]]
    assert [x[2] for x in out["home"]] == [True, False, False, False]
    assert out["courses"] >= 5
    for gone in ("Weekly digest", "Study plans", "Practice", "Search"):
        assert gone not in out["all"]
    assert [x[0] for x in out["plans"] if x[2]] == ["study"] and [x[0] for x in out["digest"] if x[2]] == ["home"]
    # (its title once, in the top bar, as preview d has it)
    assert [x[0] for x in out["study"][0] if x[2]] == ["study"] and out["study"][1] == "My study"
    # v5-pages' My study (mystudy.js) in place of Home's stand-in: one list of everything made, and Make
    assert "pg-make" in out["study"][2]
    assert out["due"] == "5" and out["making"]                       # cards due, or something being made
    assert out["tr"] == ["Ana sayfa", "Sor", "Çalışmalarım", "Takvim"]


@browser
def test_the_top_bar_has_one_status_and_two_buttons(tmp_path):
    out = run(tmp_path, """
    const st = () => { const s = $("#top-status"); return [s.textContent.trim(), s.className]; };
    // (5.0.1, the owner found the bar too dense: Check for new is an icon with its name in aria-label, Get lectures
    // ready too (the owner, 18 Dec: back in the bar), and in the status's menu and in More; the notes are a dot on the
    // status and in its menu)
    const btns = () => $$("#top .btn[data-act=sync], #top .btn[data-act=full-sync]").map((b) => b.getAttribute("aria-label") || b.textContent.trim());
    S.queue = []; S.batch = {}; St.renderTop(); out.calm = [st(), btns()];
    const job = (id) => ({ id, stage: "transcribing", title: "MATH 240", progress: 0.2 });
    window.__lsEvent({ type: "queue", jobs: [job("a"), job("b"), job("c"), job("d")], batch: { finished: 1, total: 5 } });
    out.busy = st();
    window.__lsEvent({ type: "queue", jobs: [], batch: {} }); out.after = st();
    S.sync = { running: false, error: "Panopto isn't answering.", partial: true }; St.renderTop();
    out.problem = [st(), $("#top-status").title];
    S.sync = { running: false, error: "" }; St.renderTop();
    S.system = { ...S.system, gpu: { name: "RTX", available: true, fits: true, libraries: true } }; St.renderTop();
    out.gpuFine = !!$("#top .tb-dot");
    S.system = { ...S.system, gpu: { name: "RTX", available: true, fits: true, libraries: false } }; St.renderTop();
    out.gpuProblem = $("#top .tb-dot") && $("#top .tb-dot").getAttribute("aria-label");
    out.status = [$("#top .tb-status").dataset.act, $("#top .tb-status").title];
""")
    assert out["calm"][0][0].startswith("Up to date · ") and out["calm"][1] == ["Check for new", "Get lectures ready"]
    assert out["status"][0] == "status-menu" and "Get lectures ready" in out["status"][1]
    assert out["busy"][0] == "Transcribing 2 of 5" and "busy" in out["busy"][1]
    assert out["after"][0].startswith("Up to date")      # (and when it looked: "· 2 min ago", as in 4.3)
    assert out["problem"][0][0] == "Synced with problems" and "Panopto isn't answering." in out["problem"][1]
    assert out["gpuFine"] is False and out["gpuProblem"] == "Graphics card not set up"


@browser
def test_home_has_the_previews_blocks_within_their_limits_and_few_words(tmp_path):
    # (5.0 as preview d has it, in place of Next and This week: the next exam on its cover, Carry on, Coming up, New
    # this week, the courses)
    out = run(tmp_path, WORDS + """
    St.go({ name: "home" }); await until(() => S.home.data && S.home.made && S.home.room); await tick(300);
    const look = () => ({ heads: $$("#view .h-head h2").map((h) => h.textContent), hero: $$("#view .h5-hero h2").map((h) => h.textContent),
      carry: $$("#view .h5-carry").length, coming: $$("#view .h5-coming").length, week: $$("#view .h-week .h-row").length,
      courses: $$("#view .h-course").length, words: words($("#view")), hello: $("#top .crumbs").textContent });
    out.en = look();
    t.load({ lang: "tr", table: %s }); St.renderView(); St.renderTop(); out.tr = look(); t.load({ lang: "en", table: {} }); St.renderView();
    // a busy week: one exam on top, four tiles of Coming up, eight things new this week at most, one main button
    const c = S.home.data.courses[0];
    St.soonExams = () => [1, 2, 3, 4, 5, 6].map((i) => ({ c: S.courses[0], e: { name: "Quiz " + i }, r: { now: i < 4, rel: "next week" }, key: "quiz:" + i,
      weeks: [i, i + 1], guessed: i === 2, when: "next week" }));
    c.lectures = [1, 2, 3, 4, 5].map((i) => ({ day_key: "x|" + i, label: "Monday " + i, kind: "Lecture", any_done: i > 2 }));
    c.new_files = [1, 2, 3, 4, 5].map((i) => ({ id: "f" + i, title: "Slides " + i, downloaded: i > 2 }));
    St.renderView(); await tick(300); out.busy = look();
    out.say = $$("#view .h-week .h-row").map((r) => r.querySelector(".h-acts button") && r.querySelector(".h-acts button").textContent.trim());
    out.facts = $("#view .h5-hero .h5-facts").textContent;
    out.tiles = $$("#view .h5-coming .h5-text b").map((b) => b.textContent);
    out.main = $$("#view .btn.primary").map((b) => b.dataset.act);
""" % TR, today=MONDAY)
    # (the week's classes beside the page on a wide window: "This week" or "Next week", from the Calendar's classes)
    assert [h for h in out["en"]["heads"] if h not in ("This week", "Next week")] == ["Carry on", "Coming up", "New this week", "Courses"]
    assert out["en"]["courses"] >= 5
    assert out["en"]["hero"] == ["Quiz 3"] and out["en"]["carry"] == 3 and out["en"]["hello"].startswith("Good ")
    # (281: scripts/wordcount.py's Home target, the made-up term reaching today since the look review, and the invented lecturer's longer name; +1 for a two-word greeting, as İyi geceler is before 05:00 and İyi günler or İyi akşamlar later)
    # (+5, 15 Dec: Carry on lists only what you can carry on with, so the finished short study guide takes the place of
    # the cheatsheet still being written)
    # (+5, 5.3, roadmap C2: the cover's next step to transcribe is a button of its own, "Transcribe 1 lecture", and its
    # line says how long that takes on this PC, "About 2–5 min on this PC", where "Next: transcribe 1 lecture" was)
    assert out["en"]["words"] <= 292 and out["tr"]["words"] <= 292, (out["en"]["words"], out["tr"]["words"])
    assert out["busy"]["coming"] == 4 and out["busy"]["week"] == 8 and out["busy"]["words"] <= 320   # (the most it shows; 280 before the term reached today)
    assert out["main"] == ["ready-open"]                                       # one main button: Get ready
    # the first exam on top with its weeks in the course page's words (St.coverText), the next ones as tiles, never twice
    assert "Weeks 1–2" in out["facts"] and "Quiz 2" in out["tiles"] and "Quiz 1" not in out["tiles"]
    assert {"Transcribe", "Read", "Open", "Download"} >= set(out["say"]) and "Transcribe" in out["say"]
    assert [h for h in out["tr"]["heads"] if h not in ("Bu hafta", "Sonraki hafta")] == ["Kaldığın yer", "Yaklaşanlar", "Bu hafta yeni", "Dersler"]
    assert not out["tr"]["hello"].startswith("Good")


@browser
def test_the_next_exam_shows_each_part_with_its_own_count(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await until(() => S.home.room && $("#view .h5-meter b").textContent); await tick(100);
    const meters = () => $$("#view .h5-meter").map((m) => [m.querySelector("span").textContent, m.querySelector("b").textContent, m.querySelector(".bar i").style.width]);
    out.before = meters(); out.step = $("#view .h5-step small").textContent;
    out.count = $("#view .h5-hero .h5-count").textContent;
    // what was made for it, and a quiz taken: the parts follow (examroom.py's own data)
    const room = St.mocks.exam_room;
    St.mocks.exam_room = (cid, key) => { const r = room(cid, key);
      r.room.material = { ...r.room.material, transcribed: 3, todo: [], missing: [] };
      r.room.condensed = [{ id: "v", kind: "videos", status: "done" }, { id: "g", kind: "prep", status: "running" }];
      r.room.practice.quizzes = [{ id: "q", status: "done", tries: 1, best: { score: 7, total: 10 } }]; return r; };
    // (the room is kept for that exam: asked again once something was made, not on every visit)
    let asked = 0; const counted = St.mocks.exam_room; St.mocks.exam_room = (...a) => { asked++; return counted(...a); };
    St.go({ name: "calendar" }); St.go({ name: "home" }); await tick(400); out.again = asked;
    St.go({ name: "calendar" }); St.onEvents.plan({ id: "q", status: "done" });
    St.go({ name: "home" }); await until(() => S.home.room && $("#view .h5-meter b") && $$("#view .h5-meter b")[0].textContent === "3 / 3"); await tick(100);
    out.after = meters(); out.stepAfter = $("#view .h5-step small") ? $("#view .h5-step small").textContent : "";
    out.text = $("#view").textContent;
""", today=MONDAY)
    assert out["before"][0] == ["Lectures", "2 / 3", "67%"]
    assert [m[1] for m in out["before"][1:]] == ["not made", "not made", "not made"]
    # (5.3: the next step to transcribe is a button of its own; its line says how long it takes on this PC)
    assert out["step"] == "About 2–5 min on this PC" and out["count"].endswith("days left")
    assert out["after"] == [["Lectures", "3 / 3", "100%"], ["Videos", "ready", "100%"], ["Study guide", "being made", "0%"], ["Quiz", "7 / 10", "70%"]]
    assert out["stepAfter"] == ""
    assert out["again"] == 0
    assert "%" not in out["text"]                                         # (no overall number anywhere)


@browser
def test_carry_on_and_no_exam_coming(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await until(() => S.home.made && S.home.chats && $$("#view .h5-carry").length); await tick(100);
    const carry = () => $$("#view .h5-carry").map((c) => [c.querySelector("b").textContent, c.querySelector(".h5-carry-btn").dataset.act]);
    out.carry = carry();
    // lectures left waiting come first, with Continue and Forget them
    S.resume = { count: 2, days: 2, courses: [S.courses[0].code] }; St.renderView(); out.resume = carry()[0];
    out.forget = !!$("#view .h5-carry [data-act=resume-forget]");
    // no quiz or exam coming: no cover on top, Carry on alone in a row
    S.resume = null; St.soonExams = () => []; St.renderView();
    out.calm = { hero: !!$("#view .h5-hero"), solo: !!$("#view .h5-top.solo"), carry: $$("#view .h5-carry").length };
""")
    assert out["carry"][0][0] == "7 flashcards due today"                 # (cards due first, then the newest made)
    assert {"plan-open"} <= {a for _, a in out["carry"]}
    assert out["resume"] == ["2 lectures still waiting", "resume-go"] and out["forget"]
    assert out["calm"] == {"hero": False, "solo": True, "carry": 3}


@browser
def test_sum_up_writes_this_weeks_summary_and_the_digest_is_one_click_away(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await until(() => S.home.data); S.home.summary = null; S.digest.running = false; St.renderView();
    const b = $("#view .h-week [data-act=home-sum]"); out.offered = !!b && !b.disabled;
    b.click(); await until(() => !S.digest.running && S.home.summary, 8000); await tick(50);
    out.shown = !!$("#view .h-sum.md");
    $("#view [data-act=home-sum-toggle]").click(); out.hidden = !$("#view .h-sum.md");
    $("#view .h-more [data-view=digest]").click(); out.view = S.view.name;
""")
    assert out["offered"] and out["shown"] and out["hidden"] and out["view"] == "digest"


# every setting the old Settings had: the keys (data-key) and actions (data-act) that change it
KEYS = ["theme", "model", "device", "capture_slides", "ask_before_closing", "min_duration_s", "write_srt", "keep_audio", "doc_language",
        "quiz_questions", "cards_per_day", "mistake_cards", "tray", "start_with_windows", "notify_recordings", "notify_announcements",
        "notify_materials", "notify_reminders", "sync_minutes", "exams", "due_days", "due_hours", "check_updates"]
# (5.1: the logs are reached through Report a problem, its dialog opens their folder)
ACTS = ["set-lang", "set-size", "pick-folder", "open-output", "ai-provider", "eff-set", "yt-lang", "yt-q", "problem-report", "setup-again",
        "update-check", "profile-add", "signout"]
IDS = ["set-bg", "set-look", "set-tx", "set-files", "set-ai", "set-doclang", "set-practice", "set-yt", "set-storage", "set-about",
       "set-services", "set-profiles"]


@browser
def test_every_setting_has_a_place_in_the_sections(tmp_path):
    out = run(tmp_path, WORDS + """
    S.system = { ...S.system, ai: { ...S.system.ai, provider: "claude", available: true } };
    St.go({ name: "settings" }); await tick(400);
    const ids = $$(".set5-nav button").map((b) => b.dataset.id), keys = new Set(), acts = new Set(), idsSeen = new Set(), count = {};
    const take = () => { $$("#view [data-key]").forEach((e) => keys.add(e.dataset.key)); $$("#view [data-act]").forEach((e) => acts.add(e.dataset.act));
      $$("#view [id]").forEach((e) => idsSeen.add(e.id)); };
    const all = async (lang) => {
      for (const id of ids) {
        S.set5.adv.clear(); $(`.set5-nav [data-id="${id}"]`).click(); await tick(60);
        (count[lang] = count[lang] || {})[id] = words($(".set-sec")); take();
        const adv = $(".set-sec [data-act=set-adv]"); if (adv) { adv.click(); await tick(60); take(); }
      }
    };
    await all("en"); t.load({ lang: "tr", table: %s }); St.renderView(); await all("tr");
    out.one = $$(".set-sec").length; out.keys = [...keys]; out.acts = [...acts]; out.ids = [...idsSeen]; out.count = count;
    out.uses = [...new Set($$("#view [data-act=eff-set]").map((e) => e.dataset.use))];
""" % TR)
    assert out["one"] == 1                                                    # one section at a time
    assert [k for k in KEYS if k not in out["keys"]] == []
    assert [a for a in ACTS if a not in out["acts"]] == []
    assert [i for i in IDS if i not in out["ids"]] == []
    for lang in ("en", "tr"):
        assert {k: v for k, v in out["count"][lang].items() if v > 200} == {}


@browser
def test_the_chat_level_is_in_ai_and_the_others_under_its_advanced(tmp_path):
    out = run(tmp_path, """
    S.system = { ...S.system, ai: { ...S.system.ai, provider: "claude", available: true } };
    S.set5.adv.clear(); St.settingsGo("set-ai"); await tick(60);
    const uses = () => $$("#view [data-act=eff-set]").map((e) => e.dataset.use);
    out.main = uses(); $(".set-sec [data-act=set-adv]").click(); await tick(60); out.adv = uses();
""")
    assert out["main"] == ["chat"] and set(out["adv"]) >= {"chat", "plan", "verify"}


@browser
def test_links_open_settings_at_their_row(tmp_path):
    out = run(tmp_path, """
    const at = (id) => { const e = document.getElementById(id); return [S.view.name, $(".set-sec").id, !!e && e.checkVisibility()]; };
    S.system = { ...S.system, ai: { ...S.system.ai, provider: "claude", available: true } };
    for (const [key, action, id] of [["bg", "bg-settings", "set-bg"], ["svc", "svc-settings", "set-services"], ["doc", "doclang-settings", "set-doclang"]]) {
      St.go({ name: "home" }); S.set5.adv.clear(); await act(action); await tick(60); out[key] = at(id);
    }
    St.go({ name: "home" }); St.settingsGo("set-ai"); out.ai = at("set-ai");
    // the profile menu's Manage profiles, with another section open last
    St.go({ name: "home" }); await act("menu-profile"); await tick(30);
    $$("#menu [data-menu]").find((b) => b.dataset.menu === "manage").click(); await tick(60); out.profiles = at("set-profiles");
""")
    assert out["bg"] == ["settings", "sec-general", True]
    assert out["svc"] == ["settings", "sec-about", True]
    assert out["doc"] == ["settings", "sec-ai", True]
    assert out["ai"] == ["settings", "sec-ai", True]
    assert out["profiles"] == ["settings", "sec-account", True]


@browser
def test_mark_all_as_seen_clears_new_recordings_too_and_this_week_follows(tmp_path):
    out = run(tmp_path, """
    const asked = [];
    for (const n of ["mark_seen", "course_mark_seen", "digest"]) {
      const own = !!M[n], f = M[n] || St.mocks[n], w = (...a) => { asked.push(n); return f(...a); };
      if (own) M[n] = w; else St.mocks[n] = w;
    }
    St.go({ name: "home" }); await until(() => S.home.data);
    S.courses.forEach((c) => { c.counts.new = 0; c.content = { ...(c.content || {}), materials_new: 0, announcements_new: 0 }; });
    S.courses[0].counts.new = 2; St.renderView();
    out.offered = !!$("#view [data-act=home-seen]");
    asked.length = 0; await act("home-seen"); await tick(200);
    out.asked = asked; out.left = S.courses.filter((c) => c.counts.new).length; out.still = !!$("#view [data-act=home-seen]");
""")
    assert out["offered"]
    assert {"mark_seen", "course_mark_seen", "digest"} <= set(out["asked"])
    assert out["left"] == 0 and not out["still"]


@browser
def test_coming_up_holds_your_entries_and_class_changes_and_carry_on_the_cards_due(tmp_path):
    out = run(tmp_path, """
    St.soonExams = () => [];
    St.go({ name: "home" }); await until(() => S.home.data && S.cal.data); await tick(100);
    S.home.data.todo = []; S.resume = null;
    const today = S.cal.data.today, d = new Date(today + "T12:00:00"); d.setDate(d.getDate() + 1);
    const tomorrow = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    S.cal.data.items.push({ id: "x1", kind: "cancelled", class_kind: "lecture", course_id: S.courses[0].id, code: S.courses[0].code, date: tomorrow, time: "08:30", sure: "announced" });
    St.renderView();
    const rows = () => $$("#view .h5-coming").map((r) => [r.querySelector(".h5-text b").textContent, r.dataset.act, r.dataset.id || ""]);
    out.rows = rows();
    // the cards due arrive after Home is drawn: Carry on says them at once
    St.mocks.practice_summary = () => ({ ok: true, due: 4, courses: [{ id: S.courses[0].id, code: S.courses[0].code, deck: { today: 4 } }] });
    S.practice.summary = null; St.renderView(); St.go({ name: "home" }); await until(() => (S.practice.summary || {}).due === 4); await tick(60);
    out.cards = $$("#view .h5-carry b").map((b) => b.textContent);
""")
    rows = out["rows"]
    assert rows[0] == ["No class", "cal-goto", "x1"]                       # tomorrow's change first
    assert ["Study group", "cal-goto", "own-1"] in rows                   # your own entry
    assert "Lab 3" not in [r[0] for r in rows]                            # (assignments: the digest's, not twice)
    assert "4 flashcards due today" in out["cards"]


@browser
def test_ctrl_k_finds_pages_and_settings_by_their_old_names(tmp_path):
    out = run(tmp_path, """
    const find = (q) => St.placesFor(q);
    out.en = ["weekly digest", "full sync", "study plans", "practice", "notifications", "transcription", "profiles", "storage", "reasoning",
      "youtube", "services", "export for ai", "calendar", "exam room"].map(find);
    t.load({ lang: "tr", table: %s });
    out.tr = ["haftalik ozet", "tumunu esitle", "calisma planlari", "alistirma", "bildirimler", "sor"].map(find);
    t.load({ lang: "en", table: {} });
    // typed in the box: the place shows above the results, and Enter on it goes there
    const box = $("#qs-input"); box.focus(); box.value = "weekly dig"; box.dispatchEvent(new Event("input", { bubbles: true }));
    await until(() => $("#qs-pop .qs-place")); out.shown = $("#qs-pop .qs-place").textContent.trim();
    key("ArrowDown"); key("Enter"); await tick(60); out.view = S.view.name;
    // merged with the Make window (create.js) and the exam pages: its kinds by the old dialogs' names, and the next
    // quiz as the course page has it (quizzes.assessments) on Home's Next and behind "Exam room"
    out.make = ["study pack", "flashcards", "formula sheet"].map(find);
    St.go({ name: "home" }); await until(() => S.cd["17933"]); St.renderView(); await tick(100);
    out.soon = St.soonExams().map((x) => `${x.c.code} ${x.e.name}`);
    out.next = $$("#view .h5-hero h2").map((b) => b.textContent);
    out.room = find("exam room");
""" % TR, today=MONDAY)
    # the pages before 5.0 are found by their names, and shown by the new one
    assert "My study" in out["en"][2] and "My study" in out["en"][3]
    assert "Çalışmalarım" in out["tr"][2] and "Çalışmalarım" in out["tr"][3]
    shown = {n for names in out["en"] + out["tr"] for n in names}
    assert not shown & {"Study plans", "Practice", "Çalışma planları", "Alıştırma"}
    assert "Make a full study guide" in out["make"][0] and "Make cards" in out["make"][1] and "Make a cheatsheet" in out["make"][2]
    # (the made-up term reaches today since the look review: MATH 240's midterm is next week)
    assert out["soon"][0] == "MATH 240 Quiz 3" and "Quiz 3" in out["next"] and out["room"][0] == "Quiz 3"
    for names in out["en"]:
        assert names
    assert out["en"][0][0] == "Weekly digest" and out["en"][1][0] == "Get lectures ready" and out["en"][4][0] == "Reminders"
    assert out["tr"][0][0] == "Haftalık özet" and out["tr"][1][0] == "Dersleri yazıya dök" and "Sor" in out["tr"][5]
    assert out["shown"].startswith("Weekly digest") and out["view"] == "digest"
