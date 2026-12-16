"""5.0 round 4, the look and pages (in Edge with the preview's made-up data, edge_page.py): every dropdown opens the
app's own list (keys as in Windows, the <select> and its "change" kept), tooltips are the app's own bubble, a name that
starts with a small letter is shown with a big one, the Make window opened from My study lets the student pick the
course (the next exam's first), and a plan being made is drawn again in place."""

from edge_page import browser, run


@browser
def test_a_dropdown_opens_our_list_and_the_keys_work_as_in_windows(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "settings" }); act("set-sec", { id: "sec-tx" }); await tick(60);
    // (the box is found again each time: a pick saves the setting and Settings is drawn again)
    const box = () => $("select[data-act=set-sel][data-key=device]");
    const changed = []; document.addEventListener("change", (e) => { if (e.target.dataset.key === "device") changed.push(e.target.value); });
    const press = (k, o = {}) => box().dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...o }));
    const sel = box();
    const list = () => $("#dd-list");
    const at = () => (list() && list().querySelector(".dd-opt.at") || {}).textContent;
    sel.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    out.open = [!!list(), list() && list().getAttribute("role"), sel.getAttribute("aria-expanded"), document.activeElement === sel,
      list() && [...list().querySelectorAll("[role=option]")].map((o) => [o.textContent.trim(), o.getAttribute("aria-selected")])];
    out.inBody = !!list() && list().parentElement === document.body;          // (no container cuts it)
    press("ArrowDown"); out.down = [at(), sel.getAttribute("aria-activedescendant")];
    press("End"); out.end = at();
    press("Home"); out.home = at();
    press("Escape"); out.escape = [!!list(), box().value, changed.length, document.activeElement === box()];
    press("ArrowDown"); out.reopened = !!list();
    press("ArrowDown"); press("Enter"); await tick(60); out.enter = [!!list(), box().value, changed.slice()];
    press("p"); out.typed = at(); press("Enter"); await tick(60); out.typedValue = box().value;
    // the mouse: a click on an option picks it; a click outside closes the list
    box().dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    list().querySelectorAll(".dd-opt")[0].click(); await tick(60); out.clicked = [!!list(), box().value];
    box().dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    document.body.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    out.outside = !!list();
    // Escape in a dialog closes the list, not the dialog
    act("make", { cid: "17933", kind: "quiz" }); await until(() => $(".modal.mk") && St.make.state() && St.make.state().opts);
    act("mk-more"); await tick(60);
    const q = $("#mk-more select[data-mk=qtypes]"); q.focus();
    q.dispatchEvent(new KeyboardEvent("keydown", { key: " ", bubbles: true, cancelable: true }));
    out.inDialog = !!list();
    q.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    out.dialogKept = [!!list(), !!$(".modal.mk")];
    St.closeModal();
""")
    assert out["open"][:4] == [True, "listbox", "true", True]
    assert out["open"][4] == [["Automatic", "true"], ["Graphics card", "false"], ["Processor only", "false"]]
    assert out["inBody"]
    assert out["down"] == ["Graphics card", "dd-opt-1"] and out["end"] == "Processor only" and out["home"] == "Automatic"
    assert out["escape"] == [False, "auto", 0, True]                         # nothing picked, the focus back on the box
    assert out["reopened"] and out["enter"] == [False, "cuda", ["cuda"]]
    assert out["typed"] == "Processor only" and out["typedValue"] == "cpu"
    assert out["clicked"] == [False, "auto"] and out["outside"] is False
    assert out["inDialog"] and out["dialogKept"] == [False, True]


@browser
def test_a_tooltip_is_our_bubble_and_the_browsers_never_shows(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "course", courseId: "17933" }); await tick(100);
    $("#view").scrollTop = 0; await tick(2400);              // (the page goes to this week first: back to its top)
    $("#view").scrollTop = 0;
    const more = $(".crs-acts [data-act=menu-course]");
    out.before = [more.getAttribute("title"), more.getAttribute("aria-label")];
    more.dispatchEvent(new MouseEvent("mouseover", { bubbles: true, relatedTarget: document.body }));
    out.moved = [more.hasAttribute("title"), more.getAttribute("data-tt"), more.getAttribute("aria-label")];
    await tick(120); out.early = !!($("#tip5") && $("#tip5").classList.contains("on"));
    await tick(500);
    const tip = $("#tip5");
    out.shown = [tip.classList.contains("on"), tip.textContent, tip.getAttribute("role"), more.getAttribute("aria-describedby")];
    const r = tip.getBoundingClientRect(), b = more.getBoundingClientRect();
    out.inWindow = r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight;
    out.near = Math.abs((r.left + r.right) / 2 - (b.left + b.right) / 2) < 2 || r.left <= 6 || r.right >= innerWidth - 6;
    more.dispatchEvent(new MouseEvent("mouseout", { bubbles: true, relatedTarget: document.body }));
    out.gone = tip.classList.contains("on");
    // a title written again while the mouse is on it is moved again; a button with words keeps its title as a description
    const ask = $(".crs-acts [data-act=pg-make]");
    ask.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    out.described = [ask.hasAttribute("title"), ask.getAttribute("aria-description"), ask.hasAttribute("aria-label")];
    // a key's focus shows it too; Escape hides it
    more.focus(); St.tip.show(more); out.keyed = tip.classList.contains("on");
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); out.escaped = tip.classList.contains("on");
""")
    assert out["before"] == ["More", "More"]
    assert out["moved"] == [False, "More", "More"]
    assert out["early"] is False
    assert out["shown"] == [True, "More", "tooltip", "tip5"]
    assert [out["inWindow"], out["near"], out["gone"]] == [True, True, False], out
    assert out["described"] == [False, "Videos, a study guide, a cheatsheet, a quiz or cards", False]
    assert out["keyed"] and out["escaped"] is False


@browser
def test_names_shown_start_with_a_big_letter_and_the_data_stays(tmp_path):
    out = run(tmp_path, """
    out.cap = ["vx8 atmos 3 hours", "iPhone tricks", "  “bayes rule”", "ilk ders ödevi", "https://x.y", "", "Already", "mRNA", "ölçme"].map((s) => St.cap(s));
    // a video plan's titles and lines (made by YouTube and the AI) shown with a big first letter
    const p = St.mocks.plan_get("pl1").plan;
    p.result.items[1].title = "intro to conditional probability"; p.result.items[1].why = "turn the words into P(A|B).";
    St.mocks.plan_get = M.plan_get = () => ({ ok: true, plan: p });
    St.go({ name: "plan", planId: "pl1" }); await until(() => $(".pl-item"));
    out.title = [...document.querySelectorAll(".pl-it-title .link")].map((b) => b.textContent.trim());
    out.why = [...document.querySelectorAll(".pl-why")].map((b) => b.textContent.trim());
    out.kept = p.result.items[1].title;
""")
    assert out["cap"] == ["Vx8 atmos 3 hours", "iPhone tricks", "  “Bayes rule”", "İlk ders ödevi", "https://x.y", "", "Already", "mRNA", "Ölçme"]
    assert "Intro to conditional probability" in out["title"]
    assert "Turn the words into P(A|B)." in out["why"]
    assert out["kept"] == "intro to conditional probability"


@browser
def test_make_from_my_study_starts_on_the_next_exams_course_and_the_course_can_be_changed(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "course", courseId: "17933" }); await tick(100);       // (its details: Quiz 3 on Saturday)
    St.go({ name: "study" }); await until(() => $(".my-head [data-act=pg-make]"));
    const next = St.soonExams()[0];
    $(".my-head [data-act=pg-make]").click();
    await until(() => $(".modal.mk") && St.make.state() && St.make.state().opts);
    const pick = () => $(".modal.mk .mk-course-pick");
    out.first = [St.make.state().cid, next && next.c.id, pick() && pick().value, $("#mk-title").textContent, !!$("#mk-more [data-act=mk-course]")];
    out.options = [...pick().options].map((o) => o.textContent);
    // picked with the keys: the window follows (its course, exams and weeks), the picker stays and keeps the focus
    pick().focus();
    const press = (k) => pick().dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));
    press("ArrowDown"); press("End"); press("Enter");
    await until(() => St.make.state().cid !== out.first[0] && St.make.state().opts);
    const last = [...pick().options].pop();
    out.after = [St.make.state().cid, last.value, pick().value, St.make.state().free, document.activeElement === pick()];
    St.closeModal();
    // opened from a course page: that course, no picker in the title, the course in Options as before
    St.go({ name: "course", courseId: "17933" }); await tick(60);
    act("pg-make", { cid: "17933" }); await until(() => $(".modal.mk") && St.make.state() && St.make.state().opts);
    out.course = [St.make.state().cid, !!pick(), $("#mk-title").textContent];
    St.closeModal();
""")
    assert out["first"][0] == out["first"][1] == out["first"][2]
    assert out["first"][3] == "Make" and out["first"][4] is False
    assert out["options"][2] == "MATH 240 · Probability for Engineers"
    assert out["options"][4].startswith("FENG 495 · Section") and out["options"][4] != out["options"][5]     # twins told apart
    assert out["after"][0] == out["after"][1] == out["after"][2] and out["after"][3] is True and out["after"][4]
    assert out["course"] == ["17933", False, "Make for MATH 240"]


@browser
def test_a_tooltip_follows_a_title_the_page_writes_empties_or_takes_away(tmp_path):
    out = run(tmp_path, """
    const box = document.createElement("button"); box.textContent = "Estimate"; box.title = "≈42 pages";
    document.body.appendChild(box);
    const said = () => { St.tip.show(box); const t = $("#tip5"); const on = !!t && t.classList.contains("on") && St.tip.shown() === box; St.tip.hide(); return on ? t.textContent : null; };
    box.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    box.dispatchEvent(new MouseEvent("mouseout", { bubbles: true, relatedTarget: document.body }));
    out.moved = [box.hasAttribute("title"), box.getAttribute("data-tt"), box.getAttribute("aria-description"), said()];
    // a new estimate being worked out: the old words are gone (the bubble and a screen reader)
    box.title = ""; await tick(0);
    out.emptied = [box.getAttribute("data-tt"), box.getAttribute("aria-description"), said()];
    // written again while nobody hovers: a key's focus says the new words
    box.title = "≈7 pages"; await tick(0);
    out.again = [box.getAttribute("title"), box.getAttribute("data-tt"), said()];
    box.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    box.dispatchEvent(new MouseEvent("mouseout", { bubbles: true, relatedTarget: document.body }));
    box.title = "≈9 pages"; await tick(0);
    out.described = [box.getAttribute("aria-description"), said()];
    // taken away by the page's code (not by the bubble's own move): nothing is said any more
    box.dispatchEvent(new MouseEvent("mouseover", { bubbles: true })); box.title = "x"; box.removeAttribute("title"); await tick(0);
    out.removed = [box.getAttribute("data-tt"), said()];
    // Teach me's round button says its short label, even after its long sentence was hovered under a selection
    const pop = document.createElement("button"); pop.className = "teach-pop"; pop.dataset.tip = "Teach me this";
    pop.innerHTML = "<span>Teach me this</span>"; pop.title = "A small chat teaches this from zero"; document.body.appendChild(pop);
    pop.dispatchEvent(new MouseEvent("mouseover", { bubbles: true })); await tick(0);
    St.tip.show(pop); out.pill = $("#tip5").textContent; St.tip.hide(); await tick(0);
    pop.classList.add("dot"); pop.title = "A small chat teaches this from zero"; pop.setAttribute("aria-description", pop.title); pop.removeAttribute("title"); await tick(0);
    St.tip.show(pop); out.dot = [$("#tip5").textContent, pop.getAttribute("aria-description")]; St.tip.hide();
    // a key's focus on a <select> inside a chip's <label title> shows the chip's words; a card around many buttons doesn't
    const chip = document.createElement("label"); chip.title = "Reasoning: how long it thinks"; chip.innerHTML = "<select><option>Low</option><option>High</option></select>";
    const card = document.createElement("div"); card.title = "A card"; card.innerHTML = "<button>One</button><button>Two</button>";
    document.body.append(chip, card);
    const tab = (el) => el.focus();
    St.tip.hide(); document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
    tab(chip.querySelector("select")); await tick(250);
    out.chip = [St.tip.shown() === chip, $("#tip5").textContent];
    St.tip.hide(); tab(card.querySelector("button")); await tick(250);
    out.card = St.tip.shown() === card;
""")
    assert out["moved"] == [False, "≈42 pages", "≈42 pages", "≈42 pages"]
    assert out["emptied"] == [None, None, None]
    assert out["again"] == ["≈7 pages", None, "≈7 pages"]
    assert out["described"] == ["≈9 pages", "≈9 pages"]
    assert out["removed"] == [None, None]
    assert out["pill"] == "A small chat teaches this from zero"
    assert out["dot"] == ["Teach me this", "A small chat teaches this from zero"]
    assert out["chip"] == [True, "Reasoning: how long it thinks"] and out["card"] is False


@browser
def test_a_course_covers_tooltip_goes_under_its_buttons(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "course", courseId: "17933" }); await tick(100);
    $("#view").scrollTop = 0; await tick(2400); $("#view").scrollTop = 0; await tick(60);
    const mk = $(".cover .hero-acts [data-act=pg-make]"), h1 = $(".cover h1");
    St.tip.show(mk);
    const r = $("#tip5").getBoundingClientRect(), b = mk.getBoundingClientRect(), h = h1.getBoundingClientRect();
    out.below = [r.top >= b.bottom, r.bottom <= innerHeight, $("#tip5").classList.contains("below")];
    out.clear = r.bottom <= h.top || r.top >= h.bottom || r.right <= h.left || r.left >= h.right;
    St.tip.hide();
""")
    assert out["below"] == [True, True, True] and out["clear"]


@browser
def test_a_dropdowns_list_stays_through_the_pages_own_scroll_and_a_wheel_closes_it(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "settings" }); act("set-sec", { id: "sec-tx" }); await tick(60);
    const sel = $("select[data-act=set-sel][data-key=device]"), view = $("#view");
    const pad = document.createElement("div"); pad.style.height = "1600px"; view.firstElementChild.appendChild(pad);
    sel.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    const list = () => $("#dd-list");
    const gap = () => list().getBoundingClientRect().top - sel.getBoundingClientRect().bottom;
    const before = gap();
    // (the page scrolls by itself; "instant": a smooth scroll never ends in this mode)
    const to = (y) => { view.scrollTo({ top: y, behavior: "instant" }); view.dispatchEvent(new Event("scroll")); };
    const top0 = sel.getBoundingClientRect().top;
    to(40); await tick(30);
    out.kept = [!!list(), Math.abs(gap() - before) < 2, Math.round(top0 - sel.getBoundingClientRect().top)];
    to(4000); await tick(30);
    out.outOfSight = !!list();                                                   // its box scrolled away: closed
    to(0); await tick(30);
    $("select[data-act=set-sel][data-key=device]").dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    out.reopened = !!list();
    view.dispatchEvent(new WheelEvent("wheel", { bubbles: true, deltaY: 120 }));
    out.wheel = !!list();
    pad.remove();
""")
    assert out["kept"] == [True, True, 40]
    assert out["outOfSight"] is False and out["reopened"] and out["wheel"] is False


@browser
def test_a_topic_in_the_turkish_app_gets_turkish_capitals_and_a_plans_title_a_big_letter(tmp_path):
    out = run(tmp_path, """
    document.documentElement.lang = "tr";
    out.ui = ["integral alma", "inverse laplace transform", "introduction to sets", "ilk hafta"].map((s) => St.cap(s, "ui"));
    out.plain = ["integral alma", "iphone review"].map((s) => St.cap(s));      // (a YouTube title: only its own letters say)
    out.forced = [St.cap("integral", "tr"), St.cap("ışık", "en")];
    document.documentElement.lang = "en";
    out.en = St.cap("integral alma", "ui");
    // a plan's title as the AI wrote it: its page and My study show it with a big first letter
    const p = St.mocks.plan_get("pl1").plan; p.title = "bayes for quiz 2";
    St.mocks.plan_get = M.plan_get = () => ({ ok: true, plan: p });
    (S.plans || []).forEach((x) => { if (x.id === "pl1") x.title = "bayes for quiz 2"; });
    St.go({ name: "plan", planId: "pl1" }); await until(() => $(".pl-item"));
    out.h1 = $(".plan-page h1").textContent.trim();
    out.row = St.mystudy.rowHTML({ id: "x", kind: "videos", status: "done", title: "bayes for quiz 2", course_id: "17933", created_at: "2026-10-01" });
    out.kept = p.title;
""")
    assert out["ui"] == ["İntegral alma", "Inverse laplace transform", "Introduction to sets", "İlk hafta"]
    assert out["plain"] == ["Integral alma", "Iphone review"]
    assert out["forced"] == ["İntegral", "Işık"]
    assert out["en"] == "Integral alma"
    assert out["h1"] == "Bayes for quiz 2" and "<b>Bayes for quiz 2</b>" in out["row"] and out["kept"] == "bayes for quiz 2"


@browser
def test_a_plan_being_made_is_drawn_again_in_place(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "plan", planId: "pl2" }); await until(() => $(".pl-progress .pl-step.now"));
    const spin = $(".pl-step.now .dot"), card = $(".pl-progress"), view = $(".plan-page");
    const e = { type: "plan", id: "pl2", kind: "videos", status: "running", stage: "inspect", progress: 0.5, message: "Looking into: Inverse of a matrix (6/9)", error: "", title: "" };
    St.onEvents.plan(e); St.onEvents.plan({ ...e, progress: 0.55, message: "Looking into: Elementary matrices (7/9)" });
    out.kept = [$(".pl-step.now .dot") === spin, $(".pl-progress") === card, $(".plan-page") === view,
      $(".pl-msg").textContent, $(".pl-progress .bar i").style.width, !!$(".pl-wait[data-wait=pl2]")];
    St.onEvents.plan({ ...e, stage: "listen", progress: 0.6, message: "Listening" });
    out.stage = [$(".pl-step.now").textContent.trim(), $(".pl-progress") === card];
    St.onEvents.plan({ ...e, status: "error", error: "Stopped" }); await tick(60);
    out.whole = $(".pl-progress") !== card;                                  // another state: drawn whole
    // a new plan: grey chips where its topics come, the same widths every time
    out.skel = [St.skeleton() === St.skeleton()];
""")
    assert out["kept"] == [True, True, True, "Looking into: Elementary matrices (7/9)", "55%", True]
    assert out["stage"] == ["Listening", True]
    assert out["whole"] and out["skel"] == [True]
