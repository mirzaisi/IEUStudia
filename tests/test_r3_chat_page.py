"""The chat's started lines, on the page (r3-chat; Edge with the preview's made-up data, edge_page.py): Change on a line
never started keeps the job it made (Make it can't start a second); a quiz started from the chat hears its own
events; Change while the first one is still starting leaves no second job running; the empty chat is made once, also
with no course to ask about (r4-chat: a chat with no course, no dead end)."""

from edge_page import browser, run
from test_rs_chat_page import SETUP

OLD = """
    const c = S.chat.data, seq = last().seq + 2;
    const now = (a) => "Starting.\\n```ieustudia\\n" + JSON.stringify({ now: true, focus: "Quiz 3", weeks: [3, 4], ...a }) + "\\n```";
    const push = (s, a) => { c.messages.push({ seq: s - 1, role: "user", text: "Make it", status: "done", usage: {} }, { seq: s, role: "assistant", text: now(a), status: "done", usage: { acts: 2 } }); St.renderView(); };
    const at = (s) => $(`.msg[data-seq="${s}"] .act-now`);
    const rec = (s) => ((c.messages.find((m) => m.seq === s).usage.started || {})[0] || {});
"""


@browser
def test_change_on_a_line_never_started_keeps_its_job(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await send("What's in Quiz 3?");
""" + OLD + """
    push(seq, { action: "make", kind: "sheet" }); await tick(100);
    out.before = [text(at(seq)), [...at(seq).querySelectorAll("button")].map((b) => b.dataset.act)];
    at(seq).querySelector("[data-act='now-change']").click();
    await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go"));
    A["mk-go"](); await until(() => rec(seq).id === "job1");
    out.kept = [rec(seq).state, called("plan_create").length];
    // after a reload the app has its record: "Make it" is refused, nothing more is made
    out.again = St.mocks.chat_act(c.id, seq, 0, null, true).claimed;
""")
    assert "Not started" in out["before"][0] and out["before"][1] == ["now-make", "now-change"]
    assert out["kept"] == ["started", 1]
    assert out["again"] is False


@browser
def test_a_quiz_started_from_the_chat_hears_its_events(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await send("What's in Quiz 3?");
""" + OLD + """
    push(seq, { action: "make", kind: "quiz", questions: 5 }); await tick(100);
    at(seq).querySelector("[data-act='now-make']").click();
    await until(() => rec(seq).state === "started" && at(seq) && !/Starting/.test(text(at(seq))));
    const id = rec(seq).id, cid = c.course_id;
    out.made = [called("quiz_create").length, id];
    window.__lsEvent({ type: "plan", kind: "quiz", id, course_id: cid, status: "running", progress: 0.5, message: "Writing questions" }); await tick(80);
    out.running = text(at(seq));
    window.__lsEvent({ type: "plan", kind: "quiz", id, course_id: cid, status: "done", title: "Quiz 3 practice" }); await tick(80);
    out.done = [text(at(seq)), [...at(seq).querySelectorAll("button")].map((b) => b.dataset.act)];
""")
    assert out["made"][0] == 1
    assert "Writing questions · 50%" in out["running"]
    assert "Ready" in out["done"][0] and out["done"][1] == ["now-change", "qz-play"]


@browser
def test_change_while_it_is_starting_leaves_no_second_job(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    // the first one's record is slow to be kept: Change is pressed and made meanwhile
    let release; const gate = new Promise((r) => { release = r; });
    const act = St.mocks.chat_act;
    spy("chat_act", (...a) => (a[3] && a[3].id === "job1" ? gate.then(() => act(...a)) : act(...a)));
    A["chat-suggest"]({ dataset: { text: "Make a video plan for Quiz 3" } });
    await until(() => called("plan_create").length === 1 && line() && line().querySelector("[data-act='now-change']"));
    await until(() => called("chat_act").some((c) => c[3] && c[3].id === "job1"));   // (its record is on its way)
    out.starting = text(line());
    line().querySelector("[data-act='now-change']").click();
    await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go"));
    A["mk-go"](); await until(() => called("plan_create").length === 2);
    await tick(100);
    release();
    await until(() => called("plan_delete").length && (last().usage.started[0] || {}).id === "job2");
    await tick(100);
    out.after = [called("plan_delete").map((c) => c[0]), last().usage.started[0].id, last().usage.started[0].state];
""")
    assert "Starting" in out["starting"]
    assert out["after"] == [["job1"], "job2", "started"]


@browser
def test_two_changes_while_it_is_starting_leave_only_the_last_job(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    let release; const gate = new Promise((r) => { release = r; });
    const act = St.mocks.chat_act;
    spy("chat_act", (...a) => (a[3] && a[3].id === "job1" ? gate.then(() => act(...a)) : act(...a)));
    spy("plan_get", (id) => ({ ok: true, plan: { id, status: "running" } }));
    A["chat-suggest"]({ dataset: { text: "Make a video plan for Quiz 3" } });
    await until(() => called("plan_create").length === 1 && line() && line().querySelector("[data-act='now-change']"));
    await until(() => called("chat_act").some((c) => c[3] && c[3].id === "job1"));
    for (const n of [2, 3]) {                 // Change, made; Change again, made again: all while the first starts
      if (S.view.name !== "chat") { St.go({ name: "chat" }); await until(() => line()); }   // (Make went to the plan)
      line().querySelector("[data-act='now-change']").click();
      await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go"));
      A["mk-go"](); await until(() => called("plan_create").length === n);
      await until(() => called("chat_act").some((c) => c[3] && c[3].id === "job" + n)); await tick(100);
    }
    release();
    await until(() => called("plan_delete").length >= 2 && (last().usage.started[0] || {}).id === "job3");
    await tick(150);
    out.after = [called("plan_delete").map((c) => c[0]).sort(), last().usage.started[0].id];
""")
    assert out["after"] == [["job1", "job2"], "job3"]


@browser
def test_the_empty_chat_is_made_once_and_nothing_transcribed_is_no_dead_end(tmp_path):
    out = run(tmp_path, SETUP + """
    const courses = St.Mock.chat_courses ? St.Mock : St.mocks, had = courses.chat_courses;
    courses.chat_courses = () => ({ ok: true, courses: [] });
    St.go({ name: "chat" });
    // (r4-chat: a chat with no course opens, never "Nothing to ask about yet")
    await until(() => S.chat.draft && $(".ca-empty"));
    St.go({ name: "home" }); await tick(100); St.go({ name: "chat" });               // (Ask opened again)
    await until(() => S.chat.draft && $(".ca-empty")); await tick(300);
    out.toasts = [...document.querySelectorAll("#toasts .toast")].length;
    out.button = /Nothing to ask about yet/.test(text($("#view"))) ? "dead end" : text($(".ca-course"));
    courses.chat_courses = had;
    spy("chat_courses");
    A["chat-new"]();
    await until(() => S.chat.draft && S.chat.draft.course_id);
    out.made = [!!S.chat.draft, S.chat.draft.course_id];
    // two redraws while the empty chat is being made: one chat_courses, one draft
    S.chat.draft = null; S.chat.id = null;
    const before = called("chat_courses").length;
    let drafts = 0; const start = St.startDraft; St.startDraft = (...a) => { drafts++; return start(...a); };
    St.askNew(); St.askNew(); St.renderView();
    await until(() => S.chat.draft); await tick(200);
    out.once = [called("chat_courses").length - before, drafts];
""")
    assert out["toasts"] == 0                       # (nothing to say: the chat is there, on any visit)
    assert out["button"] == "General chat"
    assert out["made"] == [True, "17933"]
    assert out["once"] == [1, 1]
