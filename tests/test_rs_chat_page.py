"""The chat makes what it is clearly asked for, on the page (rs-chat; Edge with the preview's made-up data,
edge_page.py): "Make a video plan for Quiz 3" starts the plan once, with a line that says what it used; a redraw, the
same answer heard again, an old chat and a stopped answer start nothing; Stop, done (Open), failed and Change (the
Make window with the same values, the new one on the line); no AI says what is needed; suggestions are quiet buttons;
the empty chat shows examples in the student's words."""

from edge_page import browser, run

SETUP = """
  const calls = [];
  const spy = (name, f) => { const own = St.Mock[name] ? St.Mock : St.mocks, was = own[name]; own[name] = (...a) => { calls.push([name, ...a]); return f ? f(...a) : was(...a); }; };
  const called = (name) => calls.filter((c) => c[0] === name).map((c) => c.slice(1));
  let made = 0;
  const job = (cid, sc) => ({ ok: true, plan: { id: "job" + (++made), course_id: cid, status: "queued", scope: sc } });
  spy("plan_create", job); spy("quiz_create", job); spy("plan_cancel", () => ({ ok: true })); spy("plan_delete", () => ({ ok: true }));
  spy("plan_resume", () => ({ ok: true })); spy("chat_act"); spy("exam_chat_weeks");
  const status = {};                       // the app's own status of a made-up job (plan_get), "queued" unless set
  spy("plan_get", (id) => (/^job\\d+$/.test(id) ? { ok: true, plan: { id, status: status[id] || "queued" } } : { ok: false, error: "gone" }));
  const text = (el) => (el ? el.textContent.replace(/\\s+/g, " ").trim() : "");
  const line = () => [...document.querySelectorAll(".act-now")].pop();      // (the last answer's)
  const last = () => S.chat.data.messages[S.chat.data.messages.length - 1];
  const open = async () => {
    St.go({ name: "chat" });
    await until(() => S.chat.draft && S.chat.draft.starters && $(".ca-starter"));
  };
  const send = async (q) => {
    A["chat-suggest"]({ dataset: { text: q } });
    await until(() => S.chat.data && S.chat.data.messages.length && last().role === "assistant" && last().status === "done");
  };
"""


@browser
def test_a_clear_request_starts_once_and_says_what_it_used(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    out.examples = [...document.querySelectorAll(".ca-starter .text b")].map(text);
    await send("Make a video plan for Quiz 3");
    await until(() => ((last().usage.started || {})[0] || {}).state === "started" && line() && !/Starting/.test(text(line())));
    out.made = called("plan_create").map(([cid, sc]) => [cid, sc.kind, sc.focus, sc.weeks, sc.minutes, sc.topics, sc.difficulties]);
    out.line = text(line());
    out.buttons = [...line().querySelectorAll("button")].map((b) => b.dataset.act);
    out.black = !!$(".act-now .btn.primary");
    out.saved = called("exam_chat_weeks").length;
    // a redraw, the same answer heard again (a reload's events), a second window: nothing more
    St.renderView(); await tick(80);
    const kept = last().usage;
    window.__lsEvent({ type: "chat", chat_id: S.chat.data.id, seq: last().seq, state: "done", text: last().text, usage: { acts: 2, all_weeks: true } });
    await tick(200);
    last().usage = kept; St.renderView(); await tick(80);
    out.again = called("plan_create").length;
    out.claims = called("chat_act").filter((c) => c[3] === null || c[3] === undefined).length;
    // Stop: the job is cancelled and deleted, the line says so (and keeps saying it)
    $(".act-now [data-act='now-stop']").click(); await until(() => /Stopped/.test(text(line())));
    St.renderView(); await tick(80);
    out.stopped = [called("plan_delete").map((c) => c[0]), called("plan_cancel").length, text(line()), last().usage.started[0].state,
      [...line().querySelectorAll("button")].map((b) => b.dataset.act)];
""")
    assert out["examples"][:2] == ["What's in Quiz 3?", "Make videos for Quiz 3"]
    assert out["made"] == [["17933", "videos", "Quiz 3", [3, 4], 60, "Bayes' theorem, Conditional probability", "Bayes denominators"]]
    assert out["line"].startswith("Videos · Quiz 3 · weeks 3, 4 · up to 60 min")
    assert out["buttons"] == ["now-change", "now-stop"] and not out["black"]
    assert out["saved"] == 0                                       # (typed, not pressed: the exam's weeks stay as they were)
    assert out["again"] == 1 and out["claims"] == 2              # (the second claim was refused)
    assert out["stopped"][:2] == [["job1"], 0] and "Stopped" in out["stopped"][2]
    assert out["stopped"][3:] == ["stopped", ["now-change"]]


@browser
def test_done_failed_and_change(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await send("Make a video plan for Quiz 3");
    await until(() => ((last().usage.started || {})[0] || {}).state === "started" && line() && !/Starting/.test(text(line())));
    window.__lsEvent({ type: "plan", id: "job1", status: "running", progress: 0.4, message: "Checking videos" }); await tick(60);
    out.running = text(line());
    window.__lsEvent({ type: "plan", id: "job1", status: "error", error: "x" }); await tick(60);
    out.failed = [text(line()), [...line().querySelectorAll("button")].map((b) => b.dataset.act)];
    window.__lsEvent({ type: "plan", id: "job1", status: "done", title: "Quiz 3 videos" }); await tick(60);
    out.done = [text(line()), [...line().querySelectorAll("button")].map((b) => b.dataset.act + ":" + (b.dataset.id || ""))];
    window.__lsEvent({ type: "plan", id: "job1", status: "running" }); await tick(60);
    // Change: the Make window with the same values; making it there puts the new one on the line
    $(".act-now [data-act='now-change']").click();
    await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go"));
    const k = St.make.state();
    out.window = { kind: k.kind, target: k.target, weeks: [...k.weeks].sort((a, b) => a - b), minutes: k.minutes, hard: k.hard, topics: k.topics };
    A["mk-go"](); await until(() => (last().usage.started[0] || {}).id === "job2");
    out.deleted = called("plan_delete").map((c) => c[0]);
    const r = last().usage.started[0];
    out.after = [r.state, r.values.focus, r.values.weeks, S.view.name];       // (the Make window opens what it made, as always)
""")
    assert "Checking videos · 40%" in out["running"]
    assert "It didn't finish." in out["failed"][0] and out["failed"][1] == ["now-change", "now-retry"]
    assert "Ready" in out["done"][0] and out["done"][1] == ["now-change:", "plan-open:job1"]
    assert out["window"] == {"kind": "videos", "target": "quiz:3", "weeks": [3, 4], "minutes": 60, "hard": "Bayes denominators",
                             "topics": "Bayes' theorem, Conditional probability"}
    assert out["deleted"] == ["job1"]                            # (still being made: replaced, not kept twice)
    assert out["after"] == ["started", "Quiz 3", [3, 4], "plan"]


@browser
def test_old_chats_stopped_answers_and_no_ai_start_nothing(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await send("What's in Quiz 3?");
    await tick(200);
    // suggestions: quiet buttons in one row with "Quiz me on this", none black, nothing started
    out.row = [...document.querySelectorAll(".act-sugs button")].map((b) => [text(b), b.className.includes("primary")]);
    out.after = called("plan_create").length + called("chat_act").length;
    // an old chat: its answer asked to start one, but it was never started (the app was closed): its line says so,
    // and "Make it" starts it then
    const c = S.chat.data, seq = last().seq + 2;
    const now = "Starting.\\n```ieustudia\\n" + JSON.stringify({ action: "make", kind: "sheet", now: true, focus: "Quiz 3", weeks: [3, 4] }) + "\\n```";
    c.messages.push({ seq: seq - 1, role: "user", text: "Make a cheatsheet", status: "done", usage: {} }, { seq, role: "assistant", text: now, status: "done", usage: { acts: 2 } });
    St.renderView(); await tick(100);
    const at = (s) => $(`.msg[data-seq="${s}"] .act-now`);
    out.old = [text(at(seq)), [...at(seq).querySelectorAll("button")].map((b) => b.dataset.act), called("chat_act").length];
    at(seq).querySelector("[data-act='now-make']").click();
    await until(() => ((c.messages.find((m) => m.seq === seq).usage.started || {})[0] || {}).state === "started");
    out.pressed = [called("chat_act")[0].slice(1), called("plan_create").map(([, sc]) => sc.kind)];
    // a stopped answer: nothing
    const seq2 = seq + 2;
    c.messages.push({ seq: seq2 - 1, role: "user", text: "Make a cheatsheet", status: "done", usage: {} }, { seq: seq2, role: "assistant", text: now, status: "stopped", usage: { acts: 2 } });
    window.__lsEvent({ type: "chat", chat_id: c.id, seq: seq2, state: "stopped", text: now, usage: { acts: 2 } }); await tick(150);
    out.stopped = [called("chat_act").length, !!at(seq2)];
    // no AI: the line says what is needed, with the button to set it up; once it is set up, "Make it" makes it
    S.system.ai = { ...S.system.ai, available: false };
    window.__lsEvent({ type: "chat", chat_id: c.id, seq: seq2, state: "done", text: now, usage: { acts: 2 } });
    await until(() => at(seq2) && /Set up/.test(text(at(seq2))));
    out.noAi = [text(at(seq2)), [...at(seq2).querySelectorAll("button")].map((b) => b.dataset.act), called("plan_create").length];
    S.system.ai = { ...S.system.ai, available: true };
    St.renderView(); await tick(100);
    out.setUp = text(at(seq2));
    at(seq2).querySelector("[data-act='now-make']").click();
    await until(() => ((last().usage.started || {})[0] || {}).state === "started");
    out.made = called("plan_create").length;
""")
    assert [b[0] for b in out["row"]] == ["Videos for Quiz 3", "Cheatsheet for Quiz 3", "Quiz me on this"]
    assert not any(b[1] for b in out["row"]) and out["after"] == 0
    assert "Not started" in out["old"][0] and out["old"][1] == ["now-make", "now-change"] and out["old"][2] == 0
    assert out["pressed"][0][1:] == [0, None, True] and out["pressed"][1] == ["sheet"]   # (claimed as pressed)
    assert out["stopped"] == [2, False]                          # (only "Make it"'s claim and record; a stopped answer has no line)
    assert "Set up ChatGPT or Claude to make this." in out["noAi"][0] and out["noAi"][1] == ["setup-ai", "now-change"]
    assert out["noAi"][2] == 1
    assert "Not started" in out["setUp"] and out["made"] == 2


@browser
def test_stop_while_starting_change_keeps_a_finished_one_and_presses_keep_the_chat_s_values(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    // Stop while it is still getting ready (here: finding the exam): nothing is made
    let release; const gate = new Promise((r) => { release = r; });
    const match = St.mocks.exam_match;
    spy("exam_match", (...a) => gate.then(() => match(...a)));
    await send("Make a video plan for Quiz 3");
    await until(() => line() && line().querySelector("[data-act='now-stop']"));
    out.starting = [text(line()), [...line().querySelectorAll("button")].map((b) => b.dataset.act)];
    line().querySelector("[data-act='now-stop']").click(); await tick(60);
    out.halted = text(line());
    release();
    await until(() => ((last().usage.started || {})[0] || {}).state === "stopped");
    await tick(100);
    out.stopped = [called("plan_create").length, text(line()), [...line().querySelectorAll("button")].map((b) => b.dataset.act)];
    // Change on a job the page thinks is queued, but the app has finished: kept, not deleted
    await send("Make a video plan for Quiz 3");
    await until(() => ((last().usage.started || {})[0] || {}).id === "job1" && line() && !/Starting/.test(text(line())));
    status.job1 = "done";
    line().querySelector("[data-act='now-change']").click();
    await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go"));
    A["mk-go"]();
    await until(() => (last().usage.started[0] || {}).id === "job2");
    out.deleted = called("plan_delete").map((c) => c[0]);
    // a suggestion pressed: the Make window with the chat's most video time and what is hard
    St.go({ name: "chat" }); await tick(100);
    const c = S.chat.data, seq = last().seq + 2, B = (a) => "\\n```ieustudia\\n" + JSON.stringify(a) + "\\n```";
    const sug = "Quiz 3 is about Bayes." + B({ action: "video_plan", focus: "Quiz 3", weeks: [3, 4], hard: "tree diagrams", minutes: 45 })
      + B({ action: "make", kind: "sheet", focus: "Quiz 3" }) + B({ action: "make", kind: "quiz", focus: "Quiz 3" }) + B({ action: "get_ready", focus: "Quiz 3" });
    c.messages.push({ seq: seq - 1, role: "user", text: "What's in Quiz 3?", status: "done", usage: {} }, { seq, role: "assistant", text: sug, status: "done", usage: { acts: 2, all_weeks: true } });
    St.renderView(); await tick(100);
    const msg = $(`.msg[data-seq="${seq}"]`);
    out.next = [...msg.querySelectorAll(".act-sugs button, .act-card button")].map(text);
    msg.querySelector(".act-sugs [data-act='chat-action']").click();
    await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go"));
    const k = St.make.state();
    out.window = [k.kind, k.minutes, k.hard];
""")
    assert "Starting" in out["starting"][0] and out["starting"][1] == ["now-change", "now-stop"]
    assert "Stopped" in out["halted"]
    assert out["stopped"] == [0, out["stopped"][1], ["now-change"]] and "Stopped" in out["stopped"][1]
    assert out["deleted"] == []                                    # (finished: it stays in My study)
    assert len(out["next"]) == 3 and out["next"][-1] == "Quiz me on this"      # (2-3 next steps in all)
    assert out["window"] == ["videos", 45, "tree diagrams"]