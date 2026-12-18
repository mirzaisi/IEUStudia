"""5.0.1's chat round after the audit (r3-chat2): Teach me this chats get the app's abilities and the student's memory,
short questions get short answers, the citation forms that stayed plain text become chips, the chat's own notices
and the toasts get a close, an unclear guess reads as a warning on the lecture page and in the player, and Home lays
out well with Ask open beside it. Fake Claude for the chats; the page (index.html with its made-up data) in Edge."""

import pytest
from edge_page import browser, run
from test_teach import DAY1, DAY2, env  # noqa: F401 - env is a fixture

from studia import ai, memory, teach
from studia import chat as chat_mod


# ------------------------------------------------------------------ 1. Teach me this has what a course chat has
def _teach_chat(env):  # noqa: F811
    big = env.svc.create("c", [DAY1, DAY2], model="sonnet")
    r = env.svc.teach_start({"text": "KVL [L2 P1 06:40] [Week01.pdf p.3]", "chat_id": big["id"]}, title="KVL")
    return env.lib.get_chat(r["chat"]["id"])


def test_a_teach_chat_is_told_what_the_app_does_its_lookups_and_its_memory(env):  # noqa: F811
    memory.add(env.lib, "Wants every symbol explained from zero", "preference")
    c = _teach_chat(env)
    kept = c["scope"]["teach"]["system"]
    system = env.svc._teach_ctx(c["scope"]["teach"], "sonnet", "c")["system"]
    for line in (chat_mod.TEACH_CAN_LINE, chat_mod.LOOKUP_LINE, chat_mod.ASK_LINE.format(course=""),
                 memory.REMEMBER_LINE):
        assert line in system
    assert "find_video" in system and "never say you can't" in system and '"action": "ask"' in system
    # the app's lines right after its rules, before its material (every Teach chat starts the same); the memory last
    rules = system.index(chat_mod.TEACH_RULES_END)
    assert rules < system.index(chat_mod.TEACH_CAN_LINE) < system.index("[Week01.pdf p.3]")
    assert system.rstrip().endswith("Wants every symbol explained from zero")
    assert system.replace("\n" + chat_mod.teach_lines(False), "").startswith(kept)      # what is kept stays as it was
    # its size, said before it starts, counts them too
    assert c["scope"]["teach"]["tokens"] >= ai.text_tokens(system, ai.chars_per_token())


def test_an_older_teach_chat_gets_them_too_and_the_offline_model_only_the_question_card():
    old = "You are a patient tutor.\n\nMATERIAL"
    s = chat_mod.teach_system(old, local=False, memo="=== STUDENT MEMORY ===")
    assert s.startswith(old) and chat_mod.TEACH_CAN_LINE in s and s.endswith("=== STUDENT MEMORY ===")
    local = chat_mod.teach_system(teach.SYSTEM.format(screens="", cite="[P1 00:10]") + "\n\nMATERIAL", local=True)
    assert "find_video" not in local and chat_mod.TEACH_CAN_LINE not in local
    assert chat_mod.ASK_LINE.format(course="") in local and local.endswith("MATERIAL")


def test_a_teach_chat_runs_the_lookups_it_asks_for(env, monkeypatch):  # noqa: F811
    """The lookups were already run for any chat's answer (ChatService._use_tools): a Teach chat's too."""
    c = _teach_chat(env)
    asked = []
    monkeypatch.setattr(env.svc, "_run_tool", lambda chat, b, stop: asked.append((chat["id"], b["action"]))
                        or ("find_video: none", {"action": b["action"], "videos": []}))

    class Session:
        def ask(self, content, on_text, stop):
            return {"text": "Here it is.", "usage": {}, "stopped": False}
    monkeypatch.setattr(env.svc, "_sent", lambda *a: None)
    res, used = env.svc._use_tools(c, Session(), {"text": 'One moment.\n```ieustudia\n{"action": "find_video", '
                                                  '"topic": "ohms law"}\n```', "usage": {}, "stopped": False},
                                   lambda s: None, __import__("threading").Event(), None)
    assert asked == [(c["id"], "find_video")] and res["text"].endswith("Here it is.") and used


# ------------------------------------------------------------------ 5. short questions, short answers
@pytest.mark.parametrize("material", ["lectures", "course", "plain"])
def test_a_one_line_question_is_answered_in_a_few_plain_sentences(material):
    text = chat_mod.system_prompt(3, "course", False, material=material)
    line = chat_mod.SIZE_LINE
    assert line in text
    assert "a one-line question" in line and "1 to 4 plain sentences" in line
    assert "no headings, no bold titles and no closing summary" in line
    assert "\"What does KVL say?\" gets two sentences" in line                 # an example of the short case
    assert "Use headings only in a long explanation the student asked for" in line
    assert "—" not in line and "  " not in line


def test_the_size_rule_stays_small():
    assert ai.text_tokens(chat_mod.SIZE_LINE, ai.chars_per_token()) < 260       # (~245: in the cached part)


# ------------------------------------------------------------------ 2. the forms that stayed plain text
@browser
def test_another_lectures_label_several_pages_and_a_part_without_a_time_become_chips(tmp_path):
    out = run(tmp_path, """
    const chips = (s, o) => { const d = document.createElement("div"); d.innerHTML = St.mdToHtml(s, o || { cites: true, files: true });
      return [...d.querySelectorAll(".cite")].map((c) => (c.classList.contains("static") ? "S " : (c.dataset.act || "") + " ") + c.textContent.trim()); };
    out.r = {
      rec: chips("[lecture Wed 23 Sep 08:42 recording, 07:40] and [lecture Mon 5 Oct 10:30 recording, 01:02:03, 04:05]"),
      pages: chips("[File.pdf p.37, p.50]"),
      many: chips("[File.pdf p.16, p.34, p.37–38, p.49–51]"),
      review: chips("[W1, pp.2–4] [Week 6 p.14, P2 14:05]"),
      part: chips("[L4 P1] and [P2] and [L2 P1 05:10; L3 P2]"),
      not: chips("(Part 2) [L4] [lecture notes] [recording, 07:40]"),
    };
    const d = document.createElement("div"); d.innerHTML = St.mdToHtml("[File.pdf p.37, p.50]", { cites: true, files: true });
    out.pages = [...d.querySelectorAll(".cite")].map((c) => c.dataset.page);
    d.innerHTML = St.mdToHtml("[L4 P1]", { cites: true, files: true });
    out.part = [d.querySelector(".cite").dataset.p, d.querySelector(".cite").dataset.t, d.querySelector(".cite").dataset.l];
    // a moment of another lecture plays in the app: the course's class day of that date
    const c = S.courses.find((x) => x.id === "17933"), day = c.days.find((x) => x.date);
    const label = new Date(day.date + "T12:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }).replace(",", "");
    S.chat.data = { id: "x", course_id: "17933", messages: [], days: [] };
    act("cite-rec", { day: label, start: "08:30", t: "460" });
    await until(() => S.view.name === "day" && S.day); await tick(150);
    out.opened = [S.view.dayKey === day.day_key, label];
""")
    r = out["r"]
    assert r["rec"] == ["cite-rec Lecture of Wed 23 Sep · 07:40", "cite-rec Lecture of Mon 5 Oct · 01:02:03",
                        "cite-rec Lecture of Mon 5 Oct · 04:05"]
    assert r["pages"] == ["cite-file File.pdf · p.37", "cite-file File.pdf · p.50"] and out["pages"] == ["37", "50"]
    assert r["many"] == ["cite-file File.pdf · p.16", "cite-file File.pdf · p.34", "cite-file File.pdf · pp.37–38",
                         "cite-file File.pdf · pp.49–51"]
    assert r["review"] == ["cite-file W1 · pp.2–4", "cite-file Week 6 · p.14", "cite Part 2 · 14:05"]   # (as before)
    assert r["part"] == ["cite Lecture 4 · Part 1", "cite Part 2", "cite Lecture 2 · Part 1 · 05:10", "cite Lecture 3 · Part 2"]
    assert out["part"] == ["1", "0", "4"]
    assert r["not"] == []
    assert out["opened"][0], out["opened"]


# ------------------------------------------------------------------ 3. a close on the chat's notices and on toasts
@browser
def test_a_chat_notice_closes_in_its_answer_only_and_a_toast_closes_at_once(tmp_path):
    out = run(tmp_path, """
    try { localStorage.removeItem("studia-closed-notes"); } catch (e) {}
    St.go({ name: "home" }); await tick(100);
    S.chat.data = { id: "cA", messages: [] };
    const note = { code: "not_transcribed", n: 2, dates: [] };
    const ms = [{ seq: 2, status: "done", usage: { notices: [note] } }, { seq: 4, status: "done", usage: { notices: [note, { code: "files_cut" }] } },
      { seq: 6, status: "error", usage: { error: "network error", notices: [note] } }];
    const draw = () => ms.map((m, i) => { const n = St.chatNotices(m, i === 2); return `<div class="msg ai" data-seq="${m.seq}">${n.before || ""}${n.error || ""}</div>`; }).join("");
    const host = document.createElement("div"); $("#view").prepend(host);
    host.innerHTML = draw(); await tick(80);
    const state = () => [...host.querySelectorAll(".msg")].map((x) => [...x.querySelectorAll(".ntc")].map((b) => (b.classList.contains("x-hidden") ? "hidden" : b.querySelector(".note-x") ? "x" : "-")));
    out.first = state();
    host.querySelector('.msg[data-seq="2"] .note-x').click(); await tick(30);
    out.closed = state();
    host.innerHTML = draw(); await tick(80);                      // drawn again (a new answer, the chat opened again)
    out.again = state();
    out.list = host.querySelector('.msg[data-seq="2"] .ntc-list').classList.contains("x-hidden");
    const n0 = $$("#toasts .toast").length;
    St.toast("Saved to your study", "success"); await tick(30);
    const box = $$("#toasts .toast").pop();
    out.toast = [$$("#toasts .toast").length - n0, !!box.querySelector(".toast-x"), box.querySelector(".toast-x").getAttribute("aria-label")];
    box.querySelector(".toast-x").click(); await tick(30);
    out.gone = !box.isConnected;
""")
    assert out["first"] == [["x"], ["x", "x"], ["x", "-"]]       # (an error with its Try again keeps no close)
    assert out["closed"] == [["hidden"], ["x", "x"], ["x", "-"]]       # that answer's only, not the same words elsewhere
    assert out["again"] == out["closed"] and out["list"] is True
    assert out["toast"] == [1, True, "Close"] and out["gone"] is True


# ------------------------------------------------------------------ 4. an unclear guess reads as a warning
@browser
def test_an_unclear_guess_shows_in_brackets_with_its_word_on_the_page_and_in_the_player(tmp_path):
    out = run(tmp_path, """
    const key = S.courses.find((c) => c.id === "17933").days[0].day_key;
    act("open-day", { day: key });
    await until(() => S.day && $("#view .para")); await tick(100);
    const look = (u) => u && [getComputedStyle(u, "::before").content, getComputedStyle(u, "::after").content, u.textContent.trim(),
      getComputedStyle(u).fontStyle, !!u.title];
    const para = $$("#view .para").find((p) => p.dataset.t === "1236");
    out.page = look(para.querySelector(".unclear:not(.bare)"));
    out.bare = look(para.querySelector(".unclear.bare"));
    out.copied = para.querySelector(".para-text").textContent.includes("unclear");
    St.player.open(key, 1, 1236); await until(() => $(".lp-words .unclear"), 8000).catch(() => {}); await tick(100);
    out.player = look($(".lp-words .unclear:not(.bare)"));
""")
    assert out["page"] == ['"[unclear: "', '"]"', "the denominator stays the same", "italic", True], out["page"]
    assert out["bare"][:3] == ['"["', '"]"', "unclear"] and out["copied"] is True       # (the bare one's word is its text)
    assert out["player"] == out["page"]


# ------------------------------------------------------------------ 6. Home with Ask open beside it
@browser
def test_home_with_ask_open_at_1920_keeps_one_column_and_as_before_when_closed(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await until(() => $("#view .h5-hero")); await tick(200);
    const look = () => [getComputedStyle($("#view .h5-grid")).gridTemplateColumns.split(" ").length, Math.round($("#view .h5-hero").getBoundingClientRect().width)];
    out.closed = look();
    document.body.classList.add("cp-on"); document.querySelector(".app").style.gridTemplateColumns = "260px minmax(0, 1fr) 400px"; await tick(150);
    out.panel = look();
    document.querySelector(".app").style.gridTemplateColumns = "260px minmax(0, 1fr) 320px"; document.body.classList.remove("cp-on"); await tick(150);
    out.closedNarrow = look();      // (the same main area without Ask: the column on the right, as before)
""", size="1920,1000")
    assert out["closed"][0] == 2 and out["panel"][0] == 1
    assert out["panel"][1] > 700                   # (the exam was 478 px wide beside the column)
    assert out["closedNarrow"][0] == 2
