"""5.0.2's fixes from the 5.0.1 review of the interface (Dec 2026): a queued chat message's button follows the answer
(Steer while one is written) and is never sent twice, the notices' × no longer keeps every element drawn while the
window is hidden, and Settings → Chat memory keeps what is typed in its Add box and the Undo under an answer. On the
page itself (index.html with its made-up data, in Edge)."""

from edge_page import browser, run


@browser
def test_a_queued_message_shows_steer_while_the_next_answer_is_written_and_is_never_sent_twice(tmp_path):
    out = run(tmp_path, """
    const id = M.chat_create("17933", [], "full", false, "sonnet", "", null, "", false).chat.id;
    St.go({ name: "chat", chatId: id }); await until(() => S.chat.data && S.chat.data.id === id && $("#chat-queue")); await tick(100);
    const Q = St._chatQueue, texts = () => (Q[id] || []).map((x) => x.text);
    await St.sendChat("First question"); await until(() => S.chat.data.running);
    await St.sendChat("Message one"); await St.sendChat("Message two");          // Enter while it answers: they wait
    out.queued = texts();
    // the answer ends: Message one goes by itself, and the next answer is written
    await until(() => S.chat.data.messages.some((m) => m.text === "Message one") && S.chat.data.running, 15000);
    await tick(50);
    out.left = texts();
    out.buttons = $$("#chat-queue .cq-item [data-act^='cq-s']").map((b) => b.dataset.act);
    out.when = $$("#chat-queue .cq-when").map((e) => e.textContent.trim());
    // a Send drawn before the answer started (pressed late): kept once, first, not sent again later
    act("cq-send", { id: String(Q[id][0].id) }); await tick(100);
    out.afterSend = texts();
    out.asked = S.chat.data.messages.filter((m) => m.role === "user").map((m) => m.text);
    St.Mock.chat_stop(id);
""")
    assert out["queued"] == ["Message one", "Message two"]
    assert out["left"] == ["Message two"]
    assert out["buttons"] == ["cq-steer"] and out["when"] == ["Sent when this answer ends"], out
    assert out["afterSend"] == ["Message two"], out
    assert out["asked"] == ["First question", "Message one"]


@browser
def test_the_notices_close_button_keeps_no_list_while_the_window_is_hidden(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await tick(100);
    let hidden = false; Object.defineProperty(document, "hidden", { get: () => hidden, configurable: true });
    const raf = window.requestAnimationFrame; window.requestAnimationFrame = () => 0;     // a hidden window runs no frame
    hidden = true;
    const host = document.createElement("div"); $("#view").prepend(host);
    for (let i = 0; i < 300; i++) { host.innerHTML = `<div class="callout warning">Changed ${i % 3} times</div><span>x</span>`; await tick(0); }
    host.innerHTML = `<div class="callout warning" id="late">3 files are not on this PC.</div>`; await tick(0);
    out.waiting = St.notesClosed.waiting();
    // shown again: everything is looked at once
    window.requestAnimationFrame = raf; hidden = false; document.dispatchEvent(new Event("visibilitychange")); await tick(120);
    out.x = !!$("#late .note-x");
    out.after = St.notesClosed.waiting();
""")
    assert out["waiting"] <= 1, out
    assert out["x"] is True and out["after"] == 0


@browser
def test_the_memory_add_box_keeps_what_is_typed_over_redraws_and_a_failed_add(tmp_path):
    out = run(tmp_path, """
    St.settingsGo("sec-memory"); await until(() => $("#mem-new") && $$(".mem-item").length); await tick(60);
    const type = (v) => { const b = $("#mem-new"); b.value = v; b.dispatchEvent(new Event("input", { bubbles: true })); };
    type("I like one drawing for each rule"); St.renderView(); await tick(30);
    out.redrawn = $("#mem-new").value;
    const was = St.mocks.memory_add; St.mocks.memory_add = () => ({ ok: false, error: "The AI could not be reached." });
    $("[data-act=mem-add]").click(); await tick(150);
    out.failed = $("#mem-new").value;
    St.mocks.memory_add = was;
    $("[data-act=mem-add]").click(); await until(() => $$(".mem-item").some((e) => /one drawing/.test(e.textContent))); await tick(60);
    out.saved = $("#mem-new").value;
""")
    assert out["redrawn"] == "I like one drawing for each rule"
    assert out["failed"] == "I like one drawing for each rule"
    assert out["saved"] == ""


@browser
def test_the_memory_add_box_keeps_the_focus_and_caret_when_new_notes_come_and_what_is_typed_meanwhile(tmp_path):
    out = run(tmp_path, """
    St.settingsGo("sec-memory"); await until(() => $("#mem-new") && $$(".mem-item").length); await tick(60);
    const type = (v) => { const b = $("#mem-new"); b.value = v; b.dispatchEvent(new Event("input", { bubbles: true })); };
    const box = $("#mem-new"); box.focus(); type("I like one drawing"); box.setSelectionRange(2, 6);
    // a note an answer kept comes in while the student types: the list is asked for again and drawn
    St.mocks.memory_add("Wants short answers before quizzes");
    St.memoryLineHTML({ usage: { remembered: [{ id: "zz1", text: "x" }] } }, false);
    await until(() => $$(".mem-item").some((e) => /short answers/.test(e.textContent))); await tick(30);
    const b = $("#mem-new");
    out.redrawn = b !== box; out.focused = document.activeElement === b; out.caret = [b.selectionStart, b.selectionEnd];
    out.value = b.value;
    // typed more while Add was being written: the new words stay in the box
    const was = St.mocks.memory_add;
    St.mocks.memory_add = (text) => { type("And another thing"); return was(text); };
    $("[data-act=mem-add]").click(); await until(() => $$(".mem-item").some((e) => /one drawing/.test(e.textContent))); await tick(60);
    St.mocks.memory_add = was;
    out.after = $("#mem-new").value; out.draft = S.memory5.draft;
""")
    assert out["redrawn"] is True and out["focused"] is True and out["caret"] == [2, 6], out
    assert out["value"] == "I like one drawing"
    assert out["after"] == "And another thing" and out["draft"] == "And another thing"


@browser
def test_a_chat_note_the_student_changed_has_no_undo_and_undo_pressed_late_leaves_it(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await tick(60);
    const keep = async (text) => { await tick(5); return St.mocks.memory_add(text).items[0]; };
    const x = await keep("likes a drawing for each rule"), y = await keep("wants short answers before quizzes");
    St.mocks.memory_get().items.forEach((i) => { i.source = "chat"; });      // (kept by answers; the mock's add is the student's)
    St.mocks.memory_update(x.id, "Likes a drawing for each rule, in colour");          // x changed in Settings
    const msg = (n) => ({ usage: { remembered: [{ id: n.id, text: n.text, kind: "preference" }] } });
    const host = document.createElement("div"); $("#view").prepend(host);
    S.memory5.at = 0; S.memory5.data = null;
    St.memoryLineHTML(msg(x), false); await until(() => S.memory5.data); await tick(30);
    out.xLine = St.memoryLineHTML(msg(x), false);
    // y is the chat's when its line is drawn, then changed in Settings before Undo is pressed
    host.innerHTML = St.memoryLineHTML(msg(y), false); await tick(30);
    out.yUndo = !!host.querySelector("[data-act=mem-undo]");
    St.mocks.memory_update(y.id, "Wants short answers the night before quizzes");
    host.querySelector("[data-act=mem-undo]").click(); await tick(150);
    out.kept = St.mocks.memory_get().items.some((i) => i.id === y.id);
    out.yLine = host.querySelector(`[data-mem="${y.id}"]`).textContent.replace(/\\s+/g, " ").trim();
    out.yUndoAfter = !!host.querySelector("[data-act=mem-undo]");
    out.toast = document.body.textContent.includes("so it stays");
""")
    assert "mem-undo" not in out["xLine"] and "mem-settings" in out["xLine"], out
    assert out["yUndo"] is True
    assert out["kept"] is True and out["yUndoAfter"] is False and "Not kept." not in out["yLine"], out
    assert out["toast"] is True


@browser
def test_undo_under_an_answer_stays_undone_and_a_note_no_longer_kept_loses_its_line(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await tick(60);
    const asked = []; const del = St.mocks.memory_delete; St.mocks.memory_delete = (...a) => { asked.push(a); return del(...a); };
    // (the newest first; kept by an answer: the chat's, not the student's like the mock's add)
    const keep = async (text) => { await tick(5); const n = St.mocks.memory_add(text).items[0]; n.source = "chat"; return n; };
    const x = await keep("likes a drawing for each rule"), y = await keep("wants short answers before quizzes");
    const msg = (n) => ({ usage: { remembered: [{ id: n.id, text: n.text, kind: "preference" }] } });
    const host = document.createElement("div"); $("#view").prepend(host);
    host.innerHTML = St.memoryLineHTML(msg(x), false) + St.memoryLineHTML(msg(y), false); await tick(120);
    host.querySelector(`[data-act=mem-undo][data-id="${x.id}"]`).click(); await tick(120);
    out.asked = asked.map((a) => [a[0] === x.id, !!a[1]]);
    out.line = host.querySelector(`[data-mem="${x.id}"]`).textContent.trim();
    // drawn again (another chat and back): still "Not kept.", no Undo
    out.again = St.memoryLineHTML(msg(x), false);
    // after the app is opened again (Undo not remembered): the note is not in the memory, so no line
    S.memory5.undone.clear();
    out.restart = St.memoryLineHTML(msg(x), false);
    // a note deleted in Settings: its line under the answer goes, and is not drawn again
    act("mem-del", { id: y.id }); await tick(120);
    out.yLine = !!host.querySelector(`[data-mem="${y.id}"]`);
    out.yAgain = St.memoryLineHTML(msg(y), false);
""")
    assert out["asked"] == [[True, True]]                  # (Undo: the notes it replaced come back, memory.py)
    assert out["line"] == "Not kept."
    assert "Not kept." in out["again"] and "mem-undo" not in out["again"]
    assert out["restart"] == ""
    assert out["yLine"] is False and out["yAgain"] == ""
