"""5.0 pages, third round (r3-pages): an idea chip on the exam page keeps what was typed; Delete from a card's ⋯ stays
on the page it was pressed on; Back on a made thing's page goes where Make was opened (Quiz 3), else My study; the
study guide and cheatsheet pages have the ⋯ with Delete as the videos page has, not a bare ×; Home says a quiz's best
score with its half point; a plan heard of only from its events still turns My study's spinner on; a failed My study
read says so on a course's Study tab, with Try again; the 5.0 words (Quizzes, Exercises); an answer that only started
something has no "Quiz me on this"; the Make window says what the outlined week is; Settings writes the speech
models' sizes as the set-up does."""

import re

from edge_page import browser, run as edge
from test_examroom_page import node, run
from test_rs_chat_page import SETUP as CHAT


@node
def test_an_idea_chip_keeps_what_was_typed_in_the_ask_bar(tmp_path):
    out = run(tmp_path, """
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  S.chat = S.chat || {};
  const sent = []; St.chatPicker = (cid) => { S.chat.draft = { course_id: cid }; return Promise.resolve(); };
  A["chat-suggest"] = (el) => { sent.push(el.dataset.text); };
  els["#xm-ask-in"] = { value: "Is the z table given" }; St.inputs["xm-ask"](els["#xm-ask-in"]);
  A["xm-idea"]({ dataset: { q: "What will be in it?" } }); await tick();
  out.kept = [els["#xm-ask-in"].value, St.examroom.state.ask];
  A["er-ask"]({ dataset: {} }); await tick();
  out.after = [els["#xm-ask-in"].value, St.examroom.state.ask]; out.sent = sent;
""")
    assert out["kept"] == ["Is the z table given", "Is the z table given"]
    assert out["after"] == ["", ""] and out["sent"] == ["What will be in it?", "Is the z table given"]


GUIDE = """
  const G = { id: "g2", course_id: "c", status: "done", title: "Quiz 3 guide", scope: { kind: "prep", weeks: [9, 10] }, result: { markdown: "Bayes" } };
  spy("plan_get", (id) => ({ ok: true, plan: { ...(S.planCache[id] || G), id } }));
  spy("plan_delete", { ok: true });
  St.ask = async () => true;
  const crumb = () => text(St.crumbs.plan(S.view));
"""


@node
def test_delete_from_a_card_stays_on_the_course_s_study_tab(tmp_path):
    out = run(tmp_path, GUIDE + """
  S.mystudy.data = { items: [{ id: "g1", course_id: "c", kind: "prep", status: "done", title: "Guide", created_at: "" }], courses: [] };
  S.view = { name: "course", courseId: "c", tab: "practice" };
  await A["plan-delete"]({ dataset: { id: "g1" } });
  out.stay = [S.view.name, S.view.tab, S.mystudy.data.items.length, called("plan_delete")];
""")
    assert out["stay"] == ["course", "practice", 0, [["g1"]]]


@node
def test_back_goes_where_make_was_opened_and_my_study_otherwise(tmp_path):
    out = run(tmp_path, GUIDE + """
  S.planCache.g2 = { ...G };
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  St.go({ name: "plan", planId: "g2" }); await tick();
  out.crumb = crumb();
  // (the lecture's player, opened from it, comes back to it: Back still goes to Quiz 3)
  St.go({ name: "player" }); St.go({ name: "plan", planId: "g2" }); await tick();
  out.again = crumb();
  A["plan-back"]({ dataset: { id: "g2" } }); await tick();
  out.back = [S.view.name, S.view.key];
  // deleted on its own page: back to Quiz 3 too
  St.go({ name: "plan", planId: "g2" }); await tick();
  await A["plan-delete"]({ dataset: { id: "g2" } }); await tick();
  out.deleted = S.view.name;
  // opened from My study: My study
  S.planCache.g3 = { ...G, id: "g3" };
  St.go({ name: "study" }); St.go({ name: "plan", planId: "g3" }); await tick();
  out.fromStudy = crumb();
  A["plan-back"]({ dataset: { id: "g3" } }); out.study = S.view.name;
  // opened from Quiz 3, then later from Settings (a toast's Open): My study, not the old Quiz 3
  S.planCache.g4 = { ...G, id: "g4" };
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  St.go({ name: "plan", planId: "g4" }); await tick(); out.g4 = crumb();
  St.go({ name: "settings" }); St.go({ name: "plan", planId: "g4" }); await tick();
  out.fromSettings = crumb();
""")
    assert out["crumb"].startswith("Quiz 3 ") and out["again"].startswith("Quiz 3 ")
    assert out["back"] == ["exam", "quiz:3"] and out["deleted"] == "exam"
    assert out["fromStudy"].startswith("My study ") and out["study"] == "study"
    assert out["g4"].startswith("Quiz 3 ") and out["fromSettings"].startswith("My study "), out


@node
def test_a_cheatsheet_known_only_from_its_events_opens_as_a_cheatsheet(tmp_path):
    out = run(tmp_path, """
  require(web + "/studypack.js"); require(web + "/cheatsheet.js");
  spy("plan_get", { ok: false, error: "Not found" });
  S.plans = null;
  St.onEvents.plan({ type: "plan", id: "s9", course_id: "c", status: "running", kind: "sheet", progress: 0.3, message: "Writing" });
  out.scope = S.plans[0].scope;
  St.go({ name: "plan", planId: "s9" }); await tick();
  out.page = text(view());
""")
    assert out["scope"] == {"kind": "sheet"}
    assert "Finding your videos" not in out["page"] and "Cheatsheet" in out["page"], out["page"][:300]


@node
def test_the_guide_and_cheatsheet_pages_have_the_more_menu_with_delete(tmp_path):
    out = run(tmp_path, GUIDE + """
  require(web + "/cheatsheet.js");
  let items = null; St.menu = (el, list) => { items = list.map((x) => x.id || x); };
  const page = async (id, kind, status) => { S.planCache[id] = { ...G, id, status, scope: { kind, weeks: [9] }, result: {} };
    St.go({ name: "plan", planId: id }); await tick(); const h = view(); A["menu-plan"]({ dataset: { id } }); return [h.includes(`data-act="menu-plan" data-id="${id}"`), h.includes('data-act="plan-delete"'), items]; };
  out.sheet = await page("s1", "sheet", "done"); out.pack = await page("k1", "pack", "done"); out.videos = await page("v1", "videos", "done");
""")
    # (5.0 round 4: a guide's, a full guide's and a cheatsheet's menu have Save PDF… and Show in folder too)
    assert out["sheet"] == [True, False, ["save", "folder", "-", "del"]] and out["pack"] == out["sheet"]
    assert out["videos"] == [True, False, ["md", "-", "del"]]


@node
def test_the_videos_page_calls_its_practice_problems_exercises(tmp_path):
    out = run(tmp_path, """
  const P = { id: "v1", course_id: "c", status: "done", scope: { kind: "videos", weeks: [9] }, result: { items: [], practice: [{ question: "P(A|B)?", answer: "0.2" }] } };
  spy("plan_get", { ok: true, plan: P }); S.planCache.v1 = { ...P };
  St.go({ name: "plan", planId: "v1" }); await tick();
  out.tabs = [...view().matchAll(/data-act="plan-tab" data-tab="(\\w+)">(.*?)<\\/button>/g)].map((m) => [m[1], text(m[2])]);
""")
    assert out["tabs"] == [["watch", "Watch"], ["practice", "Exercises 1"]]


@node
def test_home_says_a_half_point_best_score(tmp_path):
    out = run(tmp_path, """
  require(web + "/home.js");
  spy("study_list", { ok: true, items: [{ id: "q1", course_id: "c", kind: "quiz", status: "done", title: "Bayes", created_at: new Date().toISOString(), best: { score: 7.5, total: 10 } }], courses: [] });
  spy("chat_list", { ok: true, chats: [] }); spy("digest", { ok: false });
  St.go({ name: "home" }); await tick(); await tick();
  out.home = text(view());
""")
    assert "Best: 7.5 of 10" in out["home"]


@node
def test_a_plan_heard_of_only_from_its_events_turns_my_study_s_spinner_on(tmp_path):
    out = run(tmp_path, """
  els["#nav"] = el(); S.plans = null;
  St.onEvents.plan({ type: "plan", id: "p9", course_id: "c", status: "running", kind: "videos", progress: 0.2, message: "Checking videos" });
  out.on = [S.plans.map((p) => p.id), els["#nav"].innerHTML.split('data-view="study"')[1].split("</button>")[0].includes('class="count"')];
  St.onEvents.plan({ type: "plan", id: "p9", course_id: "c", status: "done", kind: "videos", title: "Quiz 3 videos" });
  out.off = els["#nav"].innerHTML.split('data-view="study"')[1].split("</button>")[0].includes("spin");
""")
    assert out["on"] == [["p9"], True] and out["off"] is False


@node
def test_a_failed_read_says_so_on_the_course_s_study_tab_with_try_again(tmp_path):
    out = run(tmp_path, """
  spy("study_list", { ok: false, error: "Could not read your library." });
  S.view = { name: "course", courseId: "c", tab: "practice" };
  St.mystudy.courseHTML({ id: "c" }); await tick();
  out.failed = St.mystudy.courseHTML({ id: "c" });
  spy("study_list", { ok: true, items: [{ id: "v1", course_id: "c", kind: "videos", status: "done", title: "Quiz 3 videos", created_at: "" }], courses: [] });
  A["my-reload"](); await tick();
  out.again = text(St.mystudy.courseHTML({ id: "c" }));
""")
    assert "Could not read your library." in out["failed"] and 'data-act="my-reload"' in out["failed"]
    assert "Quiz 3 videos" in out["again"] and "Could not" not in out["again"]


@browser
def test_an_answer_that_only_started_videos_offers_no_quiz(tmp_path):
    out = edge(tmp_path, CHAT + """
    await open();
    await send("Make a video plan for Quiz 3");
    await until(() => ((last().usage.started || {})[0] || {}).state === "started" && line() && !/Starting/.test(text(line())));
    const msg = () => $(`.msg[data-seq="${last().seq}"]`);
    out.started = !!msg().querySelector("[data-act='chat-quiz']");
    // (the same block after an explanation: the quiz button stays)
    const m = last(), long = "Bayes' rule turns P(B|A) into P(A|B): multiply by P(A) and divide by P(B). ".repeat(4);
    out.explained = St.actionCards(long + "\\n\\n" + m.text, m.seq, false, m).html.includes("chat-quiz");
    const n = S.chat.data.messages.length;
    A["chat-suggest"]({ dataset: { text: "What's in Quiz 3?" } });
    await until(() => S.chat.data.messages.length >= n + 2 && last().status === "done"); await tick(200);
    out.taught = !!msg().querySelector("[data-act='chat-quiz']");
""")
    assert out.get("error") is None, out.get("error")
    assert out["started"] is False and out["taught"] is True and out["explained"] is True


@browser
def test_the_make_window_says_what_the_outlined_week_is(tmp_path):
    out = edge(tmp_path, """
    const cid = S.courses[0].id;
    act("pg-make", { cid });
    await until(() => $(".modal.mk #mk-go") && $(".modal.mk .week-pick button"));
    await tick(100);
    const lg = () => [!!$(".modal.mk .week-pick button.now:not(.on)"), !$(".mk-legend .lg-now").classList.contains("off"), $(".mk-legend .lg-now").lastChild.textContent.trim(), $(".mk-legend .lg-now i").dataset.no];
    out.first = lg();
    // (the made-up weeks have two outlined: each picked, the legend goes)
    for (let i = 0; i < 4 && $(".modal.mk .week-pick button.now:not(.on)"); i++) { $(".modal.mk .week-pick button.now:not(.on)").click(); await tick(100); }
    out.picked = lg();
""")
    assert out.get("error") is None, out.get("error")
    assert out["first"][:3] == [True, True, "This week"] and out["picked"][:2] == [False, False]
    assert out["first"][3].isdigit()              # (5.0 round 4: its mark is a small week tile with its number, not a box)


@browser
def test_settings_writes_the_speech_models_sizes_as_the_set_up_does(tmp_path):
    out = edge(tmp_path, """
    St.go({ name: "settings" }); await tick(200);
    out.sizes = [...JSON.stringify(St.settingsSections()).matchAll(/class=\\\\"sz\\\\">([^<]*)</g)].map((m) => m[1]);
    out.mb = S.system.presets.map((x) => x.size_mb);
""")
    assert out.get("error") is None, out.get("error")
    want = [f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb} MB" for mb in out["mb"]]
    assert out["sizes"] == want and "484 MB" in want and "3.0 GB" in want
    assert not any(re.search(r"0\.\d GB", s) for s in out["sizes"])
