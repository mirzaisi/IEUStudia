"""Ask beside a page (r7-panel; Edge with the preview's made-up data, edge_page.py): the top bar's Ask, Ctrl+J, its X
and Escape in it open and close the chat as a panel at the window's right; the page on its left stays usable and can
change while the panel keeps its box's words, where it is scrolled and an answer being written; a new chat in it
reads the lecture beside it (and an untouched one follows the page); the Ask page itself never shows it, and Open in
Ask goes there with the same chat; whether it is open and its width are settings, kept after a restart."""

from edge_page import browser, run

from studia.config import CHAT_PANEL_MAX, CHAT_PANEL_MIN, Settings, apply_patch

SETUP = """
  const calls = [];
  const spy = (name, f) => { const own = St.Mock[name] ? St.Mock : St.mocks, was = own[name]; own[name] = (...a) => { calls.push([name, ...a]); return f ? f(...a) : was(...a); }; };
  const called = (name) => calls.filter((c) => c[0] === name).map((c) => c.slice(1));
  const text = (el) => (el ? el.textContent.replace(/\\s+/g, " ").trim() : "");
  const last = () => S.chat.data.messages[S.chat.data.messages.length - 1];
  const panel = () => $("#chat-panel");
  const shown = () => !panel().hidden && document.body.classList.contains("cp-on");
  // a lecture with a transcript (the preview's one: MATH 240's), and another course
  const DAY = "17933|x|lecture", course = { id: "17933" };
  const OTHER = S.courses.find((c) => c.id !== course.id).id;
  const lecture = async () => { await St.openDay(DAY); await until(() => S.view.name === "day" && S.day && S.day.day_key === DAY && $("[data-act='back']")); await tick(100); };
  const openPanel = async () => { $("[data-act='cp-toggle']").click(); await until(() => $("#chat-panel #chat-input") && S.chat.draft && S.chat.draft.starters); };
  const send = async (q) => {
    A["chat-suggest"]({ dataset: { text: q } });
    await until(() => S.chat.data && S.chat.data.messages.length && last().role === "assistant" && last().status === "done", 20000);
  };
"""


@browser
def test_the_top_bar_ctrl_j_its_x_and_escape_open_and_close_it(tmp_path):
    out = run(tmp_path, SETUP + """
    spy("update_settings");
    await lecture();
    const btn = () => $("[data-act='cp-toggle']");
    out.before = [!!btn(), btn().getAttribute("aria-pressed"), shown(), panel().innerHTML];
    await openPanel();
    await until(() => document.activeElement && document.activeElement.id === "chat-input");
    out.open = [shown(), btn().getAttribute("aria-pressed"), S.settings.chat_panel, panel().contains(document.activeElement), S.view.name];
    // the page beside it narrower, not under it
    const pr = panel().getBoundingClientRect(), mr = $(".main").getBoundingClientRect();
    out.beside = [Math.round(pr.width), mr.right <= pr.left, getComputedStyle(panel()).position];
    // Escape with the / list open: the list goes, the panel stays
    const ta = $("#chat-input"); ta.value = "/"; ta.dispatchEvent(new Event("input", { bubbles: true })); await tick(40);
    out.cmd = !!$(".cmd-menu");
    key("Escape"); await tick(60);
    out.cmdEsc = [!$(".cmd-menu"), shown()];
    ta.value = ""; ta.dispatchEvent(new Event("input", { bubbles: true }));
    // Escape with the focus on the page: the panel stays; in it: it closes and the top bar's button has the focus
    $("[data-act='back']").focus(); key("Escape"); await tick(60);
    out.pageEsc = shown();
    $("#chat-input").focus(); key("Escape"); await tick(60);
    out.esc = [shown(), panel().innerHTML, S.settings.chat_panel, document.activeElement === btn()];
    // Ctrl+J opens it, Ctrl+J again closes it; its X closes it
    key("j", { ctrlKey: true }); await until(() => $("#chat-panel #chat-input"));
    out.ctrlJ = shown();
    key("j", { ctrlKey: true }); await tick(60);
    out.ctrlJAgain = shown();
    key("j", { ctrlKey: true }); await until(() => $("#chat-panel #chat-input"));
    $("[data-act='cp-close']").click(); await tick(60);
    out.x = [shown(), S.settings.chat_panel];
    out.saved = called("update_settings").map((c) => c[0].chat_panel);
""")
    assert out["before"] == [True, "false", False, ""]
    assert out["open"] == [True, "true", True, True, "day"]
    assert out["beside"][0] == 400 and out["beside"][1] is True and out["beside"][2] == "relative"
    assert out["cmd"] is True and out["cmdEsc"] == [True, True]
    assert out["pageEsc"] is True
    assert out["esc"] == [False, "", False, True]
    assert out["ctrlJ"] is True and out["ctrlJAgain"] is False
    assert out["x"] == [False, False]
    assert out["saved"] == [True, False, True, False, True, False]


@browser
def test_it_survives_the_page_changing_with_its_words_scroll_and_answer(tmp_path):
    out = run(tmp_path, SETUP + """
    await lecture();
    await openPanel();
    A["chat-suggest"]({ dataset: { text: "What did the lecturer stress?" } });
    await until(() => S.chat.data && last().role === "assistant" && last().status === "streaming" && last().text.length > 60);
    const ta = $("#chat-input"), box = $("#chat-msgs"), seq = last().seq;
    ta.value = "and the next one"; ta.dispatchEvent(new Event("input", { bubbles: true }));
    // the page changes while the answer is written
    St.go({ name: "home" }); await tick(120);
    out.home = [$("#chat-input") === ta, ta.value, $("#chat-msgs") === box, shown(), last().status, S.view.name];
    St.go({ name: "calendar" }); await tick(120);
    St.go({ name: "course", courseId: OTHER }); await tick(120);
    await until(() => last().status === "done", 20000); await tick(200);
    const msg = $(`#chat-panel .msg[data-seq="${seq}"]`);
    out.done = [$("#chat-msgs") === box, !!msg, text(msg).length > 300, !msg.querySelector(".typing"), $$("#chat-input").length, ta.value];
    // where it is scrolled stays too
    box.scrollTop = 60; box.dispatchEvent(new Event("scroll")); await tick(60);
    St.go({ name: "study" }); await tick(150);
    out.scroll = [$("#chat-msgs") === box, box.scrollTop];
    // an answer's lecture moment, with that lecture beside it: the transcript goes there, the chat stays
    await lecture();
    const cite = $("#chat-panel .msg.ai .cite");
    out.cite = !!cite;
    if (cite) { cite.click(); await tick(200); out.cited = [S.view.name, S.view.dayKey === DAY || S.view.name === "day", $("#chat-msgs") === box, shown()]; }
""", budget=60000)
    assert out["home"] == [True, "and the next one", True, True, "streaming", "home"]
    assert out["done"] == [True, True, True, True, 1, "and the next one"]
    assert out["scroll"] == [True, 60]
    assert out["cite"] is True and out["cited"] == ["day", True, True, True]


@browser
def test_a_new_chat_in_it_reads_the_lecture_beside_it(tmp_path):
    out = run(tmp_path, SETUP + """
    spy("chat_starters"); spy("chat_start");
    await lecture();
    await openPanel();
    const d = S.chat.draft;
    out.ctx = [d.course_id === course.id, d.from, called("chat_starters").slice(-1)[0][1], S.view.name, $("#chat-input").placeholder];
    out.bar = text($("#cp-bar .cp-pick"));
    await send("What was this lecture about?");
    out.started = [called("chat_start").length, called("chat_start")[0][2], S.view.name];
    await until(() => text($("#cp-bar .cp-pick")).includes("What was this lecture"));
    out.named = text($("#cp-bar .cp-pick"));
    // a new chat from its bar: the lecture again
    A["cp-new"](); await until(() => S.chat.draft && S.chat.draft.starters);
    out.again = [S.chat.draft.from && S.chat.draft.from.day_key, S.view.name];
    // nothing typed in it yet: it follows the page (a course: that course); typed: it stays
    St.go({ name: "course", courseId: OTHER }); await until(() => S.chat.draft && S.chat.draft.course_id === OTHER && S.chat.draft.starters);
    out.follow = [S.chat.draft.course_id === OTHER, S.chat.draft.from];
    const ta = $("#chat-input"); ta.value = "keep me"; ta.dispatchEvent(new Event("input", { bubbles: true }));
    await lecture(); await tick(300);
    out.kept = [S.chat.draft.course_id === OTHER, $("#chat-input").value];
    // the chat's list in its bar: the chat started above, opened in the panel, the page stays
    A["cp-pick"]($("[data-act='cp-pick']")); await until(() => $("#menu"));
    out.menu = $$("#menu [data-menu]").map(text).slice(0, 2);
    $$("#menu [data-menu]")[1].click();
    await until(() => S.chat.data && !S.chat.draft && $("#chat-panel .msg.ai"));
    out.opened = [S.view.name, text($("#cp-bar .cp-pick")).includes("What was this lecture")];
""", budget=60000)
    assert out["ctx"][0] is True and out["ctx"][1] == {"kind": "day", "day_key": out["ctx"][2]["day_key"]}
    assert out["ctx"][2]["kind"] == "day" and out["ctx"][3] == "day"
    assert out["ctx"][4] == "Ask anything about this lecture… (type / for more)"
    assert out["bar"].endswith("New chat")
    assert out["started"][0] == 1 and out["started"][1]["kind"] == "day" and out["started"][2] == "day"
    assert "What was this lecture" in out["named"]
    assert out["again"][0] == out["ctx"][1]["day_key"] and out["again"][1] == "day"
    assert out["follow"] == [True, None]
    assert out["kept"] == [True, "keep me"]
    assert out["menu"][0] == "New chat" and "What was this lecture" in out["menu"][1]
    assert out["opened"] == ["day", True]


@browser
def test_the_ask_page_never_shows_it_and_open_in_ask_takes_the_chat(tmp_path):
    out = run(tmp_path, SETUP + """
    await lecture();
    await openPanel();
    await send("What did the lecturer stress?");
    const id = S.chat.data.id;
    const ta = $("#chat-input"); ta.value = "half a question"; ta.dispatchEvent(new Event("input", { bubbles: true }));
    A["cp-full"](); await until(() => S.view.name === "chat" && $("#view #chat-input") && S.chat.data && S.chat.data.id === id);
    out.ask = [shown(), panel().innerHTML, $$("#chat-input").length, S.view.chatId === id, !!$("[data-act='cp-toggle']"), $("#chat-input").value, S.settings.chat_panel];
    key("j", { ctrlKey: true }); await tick(80);
    out.askJ = [shown(), S.view.name];
    // the sidebar's Ask with the panel open elsewhere: the Ask page, the panel put away
    St.go({ name: "home" }); await until(() => $("#chat-panel #chat-input"));
    out.back = [shown(), S.chat.id === id, $$("#chat-input").length, $("#chat-input").value, !!$("#chat-panel .msg.ai")];
    $("#nav [data-view='chat']").click(); await until(() => S.view.name === "chat" && $("#view #chat-input"));
    out.nav = [shown(), $$("#chat-input").length];
""", budget=60000)
    assert out["ask"] == [False, "", 1, True, False, "half a question", True]
    assert out["askJ"] == [False, "chat"]
    assert out["back"] == [True, True, 1, "half a question", True]
    assert out["nav"] == [False, 1]


@browser
def test_its_width_is_dragged_kept_and_it_opens_again_after_a_restart(tmp_path):
    out = run(tmp_path, SETUP + """
    spy("update_settings");
    // a restart with it open, 480 px wide: drawn with the window
    S.settings.chat_panel = true; S.settings.chat_panel_w = 480;
    St.render(); await until(() => $("#chat-panel #chat-input"));
    const w = () => Math.round(panel().getBoundingClientRect().width);
    out.restart = [shown(), w(), S.view.name];
    const drag = async (dx) => {
      const g = $("[data-cp-grip]"), r = g.getBoundingClientRect(), y = r.top + 200, x = r.left + 3;
      const ev = (type, cx) => new PointerEvent(type, { bubbles: true, cancelable: true, button: 0, pointerId: 1, pointerType: "mouse", clientX: cx, clientY: y });
      g.dispatchEvent(ev("pointerdown", x)); g.dispatchEvent(ev("pointermove", x + dx / 2)); g.dispatchEvent(ev("pointermove", x + dx)); g.dispatchEvent(ev("pointerup", x + dx));
      await tick(80);
    };
    await drag(-100);
    out.wider = [w(), S.settings.chat_panel_w];
    await drag(-2000);
    out.widest = [w(), Math.floor(innerWidth / 2)];
    await drag(3000);
    out.narrowest = w();
    // the keyboard on its edge: ← wider
    $("[data-cp-grip]").focus(); key("ArrowLeft"); await tick(500);
    out.keys = [w(), S.settings.chat_panel_w];
    out.saved = called("update_settings").map((c) => c[0].chat_panel_w).filter((x) => x != null);
""")
    assert out["restart"] == [True, 480, "home"]
    assert out["wider"] == [580, 580]
    assert out["widest"][0] == out["widest"][1]
    assert out["narrowest"] == 320
    assert out["keys"] == [336, 336]
    assert out["saved"] == [580, out["widest"][1], 320, 336]


@browser
def test_a_narrow_window_has_it_over_the_page(tmp_path):
    out = run(tmp_path, SETUP + """
    await lecture();
    const before = Math.round($(".main").getBoundingClientRect().width);
    await openPanel();
    const pr = panel().getBoundingClientRect();
    out.over = [getComputedStyle(panel()).position, Math.round($(".main").getBoundingClientRect().width) === before, Math.round(pr.right) <= innerWidth, pr.width >= 320];
    // the toasts stay left of it
    St.toast("Hello", "info"); await tick(60);
    const t = $("#toasts .toast").getBoundingClientRect();
    out.toast = t.right <= pr.left;
""", size="1024,720")
    assert out["over"] == ["fixed", True, True, True]
    assert out["toast"] is True


def test_the_panel_settings_are_kept_and_its_width_held_in_bounds():
    s = apply_patch(Settings(), {"chat_panel": True, "chat_panel_w": 520})
    assert s.chat_panel is True and s.chat_panel_w == 520
    assert apply_patch(s, {"chat_panel_w": 10}).chat_panel_w == CHAT_PANEL_MIN
    assert apply_patch(s, {"chat_panel_w": 99999}).chat_panel_w == CHAT_PANEL_MAX
    assert Settings().chat_panel is False and Settings().chat_panel_w == 400
