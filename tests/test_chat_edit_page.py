"""Editing a sent question on the page (chatedit.js; Edge with the preview's made-up chats, edge_page.py): a pencil
beside each question, none while the chat answers; it opens a box with the words (Escape cancels, Enter sends); the
last question goes at once, an earlier one asks first that the later ones go; the page and the questions' jump lines
show the new question at once."""

from pathlib import Path

from edge_page import browser, run
from test_r7_panel_page import SETUP as R7
from test_rs_chat_page import SETUP as RS

# (send() waits for a finished last answer: a follow-up must wait for its own)
SETUP = RS + """
  const ask = async (q) => {
    const n = S.chat.data ? S.chat.data.messages.length : 0;
    A["chat-suggest"]({ dataset: { text: q } });
    await until(() => S.chat.data && S.chat.data.messages.length >= n + 2 && last().status === "done");
  };
"""

# the Ask panel beside a lecture (test_r7_panel_page.py's), and a follow-up that waits for its own answer
PANEL = R7 + """
  const ask = async (q) => {
    const n = S.chat.data ? S.chat.data.messages.length : 0;
    A["chat-suggest"]({ dataset: { text: q } });
    await until(() => S.chat.data && S.chat.data.messages.length >= n + 2 && last().status === "done", 20000);
  };
"""

WEB = Path(__file__).resolve().parents[1] / "src" / "studia" / "web"


@browser
def test_a_sent_question_is_edited_and_asked_again(tmp_path):
    out = run(tmp_path, SETUP + """
    spy("chat_edit");
    await open();
    await send("What is Bayes?");
    A["chat-suggest"]({ dataset: { text: "Zebra question" } });
    await until(() => S.chat.data.running && $("#chat-msgs").classList.contains("answering"));
    const pen = () => [...document.querySelectorAll(".msg.user .ce-edit")];
    out.answering = [pen().length, pen().map((b) => getComputedStyle(b).display)];
    await until(() => !S.chat.data.running);
    await ask("Third one");
    out.pencils = [pen().length, getComputedStyle(pen()[0]).opacity, !!$(".msg.user .ce-line .bubble")];
    // the keyboard: the pencil is a button in the page's order; shown once it has the focus
    pen()[2].focus(); await tick(250); out.focused = getComputedStyle(pen()[2]).opacity;
    // the last question: its words in a box; Escape puts it back, the focus on its pencil
    pen()[2].click(); await until(() => $("#ce-input"));
    out.box = [$("#ce-input").value, document.activeElement && document.activeElement.id, !!$(".msg.user.ce-on .bubble"), [...document.querySelectorAll(".ce-btns button")].map(text)];
    key("Escape"); await until(() => !$("#ce-input"));
    out.cancelled = [!!S.chat.edit, document.activeElement && document.activeElement.dataset.act, called("chat_edit").length];
    // sent with Enter, no question asked: replaced at once, then answered
    pen()[2].click(); await until(() => $("#ce-input"));
    $("#ce-input").value = "The third one, in other words"; $("#ce-input").dispatchEvent(new Event("input", { bubbles: true }));
    key("Enter", { shiftKey: true }); out.shift = [!!$("#ce-input"), called("chat_edit").length];
    key("Enter"); await until(() => called("chat_edit").length === 1);
    out.asked = !!$("#ask");
    await until(() => S.chat.data.messages.length === 6 && S.chat.data.messages[4].text === "The third one, in other words");
    out.now = S.chat.data.messages.filter((m) => m.role === "user").map((m) => m.text);
    out.drawn = [...document.querySelectorAll(".msg.user .bubble")].map(text);
    await until(() => !S.chat.data.running);
    await until(() => $("#chat-rail"));
    out.rail = [...document.querySelectorAll("#chat-rail .nv-item")].map(text);
    // an earlier one: asked first (No keeps it all and the box), then the later ones go
    pen()[0].click(); await until(() => $("#ce-input"));
    $("#ce-input").value = "What is total probability?"; $("#ce-input").dispatchEvent(new Event("input", { bubbles: true }));
    key("Enter"); await until(() => $("#ask"));
    out.dialog = [text($("#ask-title")), text($("#ask-text"))];
    $("#ask [data-ask='no']").click(); await until(() => !$("#ask"));
    out.no = [called("chat_edit").length, !!$("#ce-input") && $("#ce-input").value, S.chat.data.messages.length];
    A["ce-send"](); await until(() => $("#ask"));
    $("#ask [data-ask='yes']").click();
    await until(() => called("chat_edit").length === 2 && S.chat.data.messages.length === 2);
    out.sent = [called("chat_edit")[1].slice(1), S.chat.data.messages.map((m) => [m.seq, m.role, m.role === "user" ? m.text : m.status])];
    await until(() => !S.chat.data.running);
    out.after = [[...document.querySelectorAll(".msg.user .bubble")].map(text), !!$("#chat-rail"), document.activeElement && document.activeElement.id];
""", budget=120000)
    assert out["answering"] == [2, ["none", "none"]]                  # none while the second is answered
    assert out["pencils"] == [3, "0", True] and out["focused"] == "1"   # shown on hover or focus only
    assert out["box"] == ["Third one", "ce-input", False, ["Cancel", "Send"]]
    assert out["cancelled"] == [False, "ce-edit", 0]
    assert out["shift"] == [True, 0]                                    # Shift+Enter: a new line, not sent
    assert out["asked"] is False
    assert out["now"] == ["What is Bayes?", "Zebra question", "The third one, in other words"]
    assert out["drawn"] == out["now"]
    assert out["rail"] == out["now"]                                    # the jump lines say the new words
    assert out["dialog"] == ["Send the edited question?", "The 2 questions after it and their answers will be removed."]
    assert out["no"] == [1, "What is total probability?", 6]
    assert out["sent"][0] == [1, "What is total probability?"]
    assert out["sent"][1] == [[1, "user", "What is total probability?"], [2, "assistant", "streaming"]]
    assert out["after"] == [["What is total probability?"], False, "chat-input"]   # (one question: no jump lines)


@browser
def test_no_pencil_on_a_teach_me_this_chat_s_first_question_or_without_the_ai(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await send("What is Bayes?");
    await ask("And the denominator?");
    const pens = () => document.querySelectorAll(".msg.user .ce-edit").length;
    S.chat.data.focus = "teach"; St.renderChatMsgs(); out.teach = pens();
    S.chat.data.focus = "course"; S.system.ai.available = false; St.renderChatMsgs(); out.off = pens();
    S.system.ai.available = true; St.renderChatMsgs(); out.on = pens();
""", budget=60000)
    assert out == {"teach": 1, "off": 0, "on": 2}


@browser
def test_a_question_is_edited_in_the_panel_beside_a_page(tmp_path):
    """(merge review) The pencil and Send work in the Ask panel beside a lecture as on Ask; Escape in the box
    cancels the edit and leaves the panel open; the box's Send is off while the edit is sent."""
    out = run(tmp_path, PANEL + """
    const editMock = St.mocks.chat_edit;
    let during = null;
    spy("chat_edit", (...a) => { during = [S.chat.sending, !!$("#composer-btn button[type='submit'][disabled]")]; return editMock(...a); });
    await lecture();
    await openPanel();
    await ask("What is Bayes?");
    await ask("Second one");
    const pen = () => [...document.querySelectorAll("#chat-panel .msg.user .ce-edit")];
    out.pens = pen().length;
    pen()[1].click(); await until(() => $("#chat-panel #ce-input"));
    out.box = [$("#ce-input").value, document.activeElement && document.activeElement.id];
    key("Escape"); await tick(80);
    out.esc = [!!$("#ce-input"), !!S.chat.edit, shown(), document.activeElement && document.activeElement.dataset.act];
    pen()[1].click(); await until(() => $("#chat-panel #ce-input"));
    $("#ce-input").value = "The second one, in other words"; $("#ce-input").dispatchEvent(new Event("input", { bubbles: true }));
    out.escCalls = called("chat_edit").length;
    key("Enter"); await until(() => called("chat_edit").length === 1);
    await until(() => S.chat.data.messages.filter((m) => m.role === "user").length === 2 && last().role === "assistant");
    out.during = during;
    out.now = S.chat.data.messages.filter((m) => m.role === "user").map((m) => m.text);
    out.drawn = [...document.querySelectorAll("#chat-panel .msg.user .bubble")].map(text);
    out.page = [S.view.name, shown(), S.chat.sending];
    await until(() => !S.chat.data.running, 20000);
""", budget=90000)
    assert out["pens"] == 2
    assert out["box"] == ["Second one", "ce-input"]
    assert out["esc"] == [False, False, True, "ce-edit"]          # the edit cancelled, the panel still open
    assert out["escCalls"] == 0
    assert out["during"] == [True, True]
    assert out["now"] == ["What is Bayes?", "The second one, in other words"] and out["drawn"] == out["now"]
    assert out["page"] == ["day", True, False]


@browser
def test_an_answer_that_comes_before_the_edit_s_reply_is_kept(tmp_path):
    """(merge review) A request the app answers itself ("make a quiz") is answered before chat_edit's reply: that
    answer is kept as it came (no endless spinner), without the old answer's quiz card."""
    out = run(tmp_path, SETUP + """
    await open();
    await send("What is Bayes?");
    await ask("Second one");
    const c = S.chat.data, old = last();
    old.usage = { ...(old.usage || {}), quiz: { id: "quiz-old", title: "Old quiz" } };
    spy("chat_edit", (id, seq, q) => new Promise((done) => {
      window.__lsEvent({ type: "chat", chat_id: id, seq: seq + 1, state: "done", text: "Starting your practice quiz.", usage: { by_app: true } });
      setTimeout(() => done({ ok: true, user_seq: seq, seq: seq + 1, files: [], by_app: true, removed_from: seq, question: q, made: [] }), 120);
    }));
    const pens = [...document.querySelectorAll(".msg.user .ce-edit")];
    pens[1].click(); await until(() => $("#ce-input"));
    $("#ce-input").value = "Make a quiz on week 1"; $("#ce-input").dispatchEvent(new Event("input", { bubbles: true }));
    key("Enter"); await until(() => called("chat_edit").length === 1);
    await until(() => !S.chat.edit && S.chat.data.messages.length === 4); await tick(150);
    const a = last();
    out.answer = [a.seq, a.status, a.text, !!(a.usage || {}).quiz, !!(a.usage || {}).by_app, c.running];
    out.page = [!!$(".msg.ai .typing"), !!$("[data-act='chat-stop']"), !!$("#chat-input")];
""", budget=60000)
    assert out["answer"] == [4, "done", "Starting your practice quiz.", False, True, False]
    assert out["page"] == [False, False, True]


@browser
def test_today_s_chat_additions_work_in_the_panel(tmp_path):
    """(merge review) In the panel beside a lecture: Ask about this quotes, a file's page chip opening the viewer,
    and the chat's menu with its tokens (its bar's ⋯: the Ask page's head isn't shown there)."""
    out = run(tmp_path, PANEL + """
    await lecture();
    await openPanel();
    await ask("What is Bayes?");
    out.canAsk = St.chatCanAsk();
    out.quote = [St.chatQuote("Bayes' rule"), St.chatQuote("the prior"), $$("#chat-panel .chat-quote").length, document.activeElement && document.activeElement.id];
    // a file's page in an answer: a chip that opens the viewer
    const m = last(); m.text = "See [Week11_Student.pdf p.2] for it."; St.renderChatMsg(m);
    const chip = $("#chat-panel .msg.ai [data-act='cite-file']");
    out.chip = !!chip;
    if (chip) { chip.click(); await until(() => $("#cf-viewer")); out.viewer = !!$("#cf-viewer"); key("Escape"); await tick(80); out.after = [!!$("#cf-viewer"), shown()]; }
    // its ⋯: the chat's menu, with its tokens
    m.usage = { ...(m.usage || {}), input_tokens: 1200, output_tokens: 300 };
    St.renderChatHead();
    $("#cp-bar [data-act='chat-menu']").click(); await until(() => $("#menu"));
    out.menu = $$("#menu [data-menu]").map(text);
""", budget=60000)
    assert out["canAsk"] is True
    assert out["quote"] == [True, True, 2, "chat-input"]
    assert out["chip"] is True and out["viewer"] is True and out["after"] == [False, True]
    assert out["menu"][0] == "Rename" and any(x.startswith("Tokens in this chat") for x in out["menu"])
    assert any(x == "Delete chat" for x in out["menu"])


def test_the_edit_files_are_on_the_page():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert '<script src="chatedit.js"></script>' in page and '<link rel="stylesheet" href="chatedit.css">' in page
