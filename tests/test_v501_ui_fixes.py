"""5.0.1's review of the interface round (18 Dec 2026): a closed error in one chat answer no longer hides the next one,
the chat keeps its 820 px column with the page's container, a chat's "from my lectures" is not the student's default,
a queued message in the side panel shows its words, Settings → Chat memory follows what answers kept, Find skips the
unclear marks' own words, and Get lectures ready is back in the top bar. On the page itself (index.html with its
made-up data, in Edge)."""

from edge_page import browser, run


@browser
def test_boxes_in_a_chat_answer_or_with_their_own_action_or_close_get_no_x(tmp_path):
    out = run(tmp_path, """
    try { localStorage.removeItem("studia-closed-notes"); } catch (e) {}
    St.go({ name: "home" }); await tick(100);
    const host = document.createElement("div"); $("#view").prepend(host);
    host.innerHTML = `<div class="msg ai" data-seq="9"><div class="callout error">The answer failed.</div></div>`
      + `<div class="callout error" id="b-retry">The answer failed. <button class="btn sm" data-act="chat-retry" data-seq="9">Try again</button></div>`
      + `<div class="callout info" id="b-ok"><div class="grow">Claude now thinks a bit longer.</div><button class="btn ghost sm" data-act="eff-raised-ok">Got it</button></div>`
      + `<div class="callout warning" id="b-plain">3 files are not on this PC.</div>`;
    await tick(80);
    out.xs = $$("#view .note-x").map((b) => b.closest(".callout").id || "msg");
    // the same failed answer's words again (another chat, a later answer): still shown, with its Try again
    host.innerHTML = `<div class="msg ai" data-seq="11"><div class="callout error">The answer failed.</div></div>`; await tick(80);
    out.again = $$("#view .msg .callout").map((c) => c.classList.contains("x-hidden"));
""")
    assert out["xs"] == ["b-plain"]
    assert out["again"] == [False]


@browser
def test_a_chat_with_messages_keeps_its_820_column_at_1920_and_the_empty_one_widens(tmp_path):
    out = run(tmp_path, """
    const messages = [1, 2, 3].flatMap((i) => [{ seq: 2 * i - 1, role: "user", text: "Question " + i, status: "done", usage: {} },
      { seq: 2 * i, role: "assistant", text: "Answer " + i + ". " + "Plain words. ".repeat(60), status: "done", usage: {} }]);
    const c = { id: "w", course_id: "17933", course_code: "MATH 240", title: "Wide", days: [], focus: "full", slides: false, model: "sonnet",
      messages, updated_at: new Date().toISOString(), context_tokens: 10, read: {}, running: false };
    const was = M.chat_get; M.chat_get = (x) => (x === "w" ? { ok: true, chat: JSON.parse(JSON.stringify(c)) } : was(x));
    St.go({ name: "chat", chatId: "w" }); await until(() => S.chat.data && S.chat.data.id === "w" && $('.msg[data-seq="6"]')); await tick(150);
    const w = (s) => { const e = $(s); return e ? Math.round(e.getBoundingClientRect().width) : null; };
    out.full = [w("#chat-msgs-inner"), w(".chat-main .composer-inner")];
    St.go({ name: "home" }); await tick(50); S.chat.draft = null; S.chat.id = null; S.chat.data = null;
    St.go({ name: "chat" }); await until(() => $(".ca-empty"), 8000).catch(() => {}); await tick(150);
    out.empty = [!!$(".ca-empty"), w(".ca-empty")];
""", size="1920,1080")
    assert out["full"] == [820, 820], out["full"]
    if out["empty"][0]:
        assert out["empty"][1] > 900, out["empty"]              # (the empty chat's wide look: four starters in a row)


@browser
def test_the_chats_from_my_lectures_is_not_kept_as_the_default_unless_the_switch_was_touched(tmp_path):
    out = run(tmp_path, """
    try { localStorage.removeItem("studia-make"); } catch (e) {}
    const asked = []; const was = St.mocks.plan_create; St.mocks.plan_create = (cid, sc) => { asked.push(sc.own_lectures); return was(cid, sc); };
    const open = async (o) => { St.closeModal(); await St.make.open(o); await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go")); await tick(60); return St.make.state(); };
    const kept = () => (JSON.parse(localStorage.getItem("studia-make") || "{}").at || {})["17933|videos"] || {};
    // the chat asked for my lectures: on for that plan, not remembered
    out.chat = (await open({ cid: "17933", kind: "videos", own: true })).own;
    $("#mk-go").click(); await until(() => asked.length === 1, 15000);
    out.keptAfterChat = kept().own;
    out.next = (await open({ cid: "17933", kind: "videos" })).own;
    // the switch touched in a window the chat opened: the student's own choice, remembered
    await open({ cid: "17933", kind: "videos", own: false });
    act("mk-more", {}); await tick(50);
    const sw = $("#mk-more [data-mk='own']"); sw.checked = true; sw.dispatchEvent(new Event("change", { bubbles: true })); await tick(30);
    $("#mk-go").click(); await until(() => asked.length === 2, 15000);
    out.keptAfterSwitch = kept().own;
    out.sent = asked;
    St.closeModal();
""")
    assert out["chat"] is True and out["sent"] == [True, True]
    assert not out["keptAfterChat"] and out["next"] is False
    assert out["keptAfterSwitch"] is True


@browser
def test_a_queued_message_in_the_side_panel_shows_its_words(tmp_path):
    out = run(tmp_path, """
    const messages = [{ seq: 1, role: "user", text: "Question", status: "done", usage: {} }, { seq: 2, role: "assistant", text: "Writing", status: "streaming", usage: {} }];
    const c = { id: "q", course_id: "17933", course_code: "MATH 240", title: "Queue", days: [], focus: "full", slides: false, model: "sonnet", messages,
      updated_at: new Date().toISOString(), context_tokens: 10, read: {}, running: true };
    const was = M.chat_get; M.chat_get = (x) => (x === "q" ? { ok: true, chat: JSON.parse(JSON.stringify(c)) } : was(x));
    St.go({ name: "home" }); await tick(60);
    $("#top [data-act=cp-toggle]").click(); await tick(600);
    await St.openChat("q"); await until(() => $("#chat-panel #chat-queue")); await tick(100);
    S.chat.data.running = true; St.chatHold("Can you explain the denominator once more, slowly? And then the numerator, step by step.", false); await tick(60);
    const item = $("#chat-panel .cq-item"), r = (e) => e.getBoundingClientRect();
    out.when = getComputedStyle(item.querySelector(".cq-when")).display;
    out.words = Math.round(r(item.querySelector(".cq-t")).width);
    out.inside = r(item).right <= r($("#chat-panel")).right;
""", size="1280,800")
    assert out["when"] == "none"
    assert out["words"] > 150, out["words"]
    assert out["inside"]                                      # (a long message is cut short, the box no wider than the panel)


@browser
def test_chat_memory_follows_what_answers_kept_and_escape_cancels_an_edit(tmp_path):
    out = run(tmp_path, """
    St.settingsGo("sec-memory"); await until(() => $$(".mem-item").length); await tick(60);
    out.before = $$(".mem-item").length;
    out.grow = getComputedStyle($(".mem-item .grow")).flexGrow;
    // an answer kept a note (chat.py's _remember): the list is asked again, at once with Settings open
    const r = St.mocks.memory_add("likes a drawing for each rule"); const x = r.items.find((i) => /drawing/.test(i.text));
    St.memoryLineHTML({ usage: { remembered: [{ id: x.id, text: x.text }] } }, false);
    await until(() => $$(".mem-item").length === out.before + 1, 4000).catch(() => {});
    out.afterNote = $$(".mem-item").length;
    // changed elsewhere (another window, the chat): drawn again when the section is opened later
    St.mocks.memory_delete(x.id);
    St.go({ name: "home" }); await tick(3200);
    St.settingsGo("sec-memory"); await until(() => $$(".mem-item").length === out.before, 4000).catch(() => {});
    out.later = $$(".mem-item").length;
    // Escape in an edit: cancelled, Settings stays
    $(".mem-item [data-act=mem-edit]").click(); await tick(60);
    out.editing = !!$("#mem-edit");
    out.editGrow = getComputedStyle($("#mem-edit")).flexGrow;
    $("#mem-edit").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true })); await tick(60);
    out.cancelled = [!$("#mem-edit"), S.view.name];
""")
    assert out["grow"] == "1" and out["editGrow"] == "1"
    assert out["afterNote"] == out["before"] + 1
    assert out["later"] == out["before"]
    assert out["editing"] and out["cancelled"] == [True, "settings"]


@browser
def test_find_in_a_transcript_skips_the_unclear_marks_own_words(tmp_path):
    out = run(tmp_path, """
    act("open-day", { day: S.courses.find((c) => c.id === "17933").days[0].day_key });
    await until(() => S.day && $("#view .para")); await tick(100);
    const find = async (q) => { S.dayFind = q; S.finder = null; St.renderView(); await tick(60); };
    const para = () => $$("#view .para").find((p) => p.dataset.t === "1236");
    await find("denominator");
    const u = para().querySelector(".unclear:not(.bare)");
    out.shown = para().style.display !== "none";
    out.unclear = u ? [u.textContent.replace(/\\s+/g, " ").trim(), !!u.querySelector("mark"), u.querySelector("mark") && u.querySelector("mark").textContent] : null;
    out.raw = para().textContent.includes("[unclear");
    out.bare = !!para().querySelector(".unclear.bare");
    await find("wrong");
    out.wrong = [$("#find-count") ? $("#find-count").textContent.trim() : "", para().style.display];
    await find("");
""")
    assert out["shown"] and out["unclear"] == ["the denominator stays the same?", True, "denominator"]
    assert out["raw"] is False and out["bare"] is True
    assert out["wrong"][0].startswith("No match") and out["wrong"][1] == "none", out["wrong"]


@browser
def test_get_lectures_ready_is_an_icon_beside_check_for_new_and_the_bar_stays_on_one_line(tmp_path):
    for size in ("1920,1080", "1280,800", "1024,768"):
        out = run(tmp_path, """
        St.go({ name: "home" }); await tick(100); St.renderTop();
        // on one line: every button beside every other (no one under another), none past the bar's right edge
        const line = () => { const bs = $$("#top .tb-right > *").filter((b) => b.getClientRects().length).map((b) => b.getBoundingClientRect());
          const r = $("#top").getBoundingClientRect();
          return [Math.max(...bs.map((x) => x.top)) < Math.min(...bs.map((x) => x.bottom)) ? 1 : 2, bs.every((x) => x.right <= r.right + 1)]; };
        const b = $("#top [data-act=full-sync]");
        out.btn = [b.getAttribute("aria-label"), b.title, b.previousElementSibling.dataset.act];
        out.bare = line();
        document.body.classList.add("cp-on"); document.querySelector(".app").style.gridTemplateColumns = "260px minmax(0, 1fr) 420px"; St.renderTop(); await tick(60);
        out.panel = line();
        $("#top [data-act=full-sync]").click(); await tick(100);
        out.opened = !!$(".modal") && $(".modal").textContent.includes("Get lectures ready");
""", size=size)
        assert out["btn"][0] == "Get lectures ready" and out["btn"][1].startswith("Get lectures ready: ") and out["btn"][2] == "sync", (size, out)
        assert out["bare"] == [1, True] and out["panel"] == [1, True], (size, out)
        assert out["opened"], size
