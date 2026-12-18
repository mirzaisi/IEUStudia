"""The chat on the page in 5.0's round 4 (r4-chat; Edge with the preview's made-up data, edge_page.py): Ask opens a
chat with no course and none transcribed (no dead end); the line's counts open the exact list; Make from the chat is
filled from what it talked about, and a request that names nothing takes it too (not the next exam); what was made
stays listed in the chat, also opened again; a question card asks one question at a time, sends the picks once in
words; the jump lines show from the second question, grow near the pointer and say the question; the sent line names
the lectures and a lone file."""

from edge_page import browser, run
from test_rs_chat_page import SETUP


@browser
def test_ask_opens_a_chat_with_no_course_and_nothing_transcribed(tmp_path):
    out = run(tmp_path, SETUP + """
    const own = St.Mock.chat_courses ? St.Mock : St.mocks, had = own.chat_courses;
    own.chat_courses = () => ({ ok: true, courses: [] });
    spy("chat_start"); spy("chat_starters");
    St.go({ name: "chat" });
    await until(() => S.chat.draft && $(".ca-empty"));
    await tick(300);
    out.page = [S.chat.draft.course_id, text($(".ca-course")), !!$(".ca-hint"), $$(".ca-starter").length, $$(".ca-mk").length, called("chat_starters").length];
    out.toasts = [...document.querySelectorAll("#toasts .toast")].length;
    out.dead = /Nothing to ask about yet/.test(text($("#view")));
    out.place = $("#chat-input").placeholder;
    // a file dropped on it goes with its first question, as in any chat
    spy("chat_upload_check");
    const dt = new DataTransfer(); dt.items.add(new File(["Laplace notes"], "notes.txt", { type: "text/plain" }));
    document.dispatchEvent(new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true }));
    await until(() => [...document.querySelectorAll(".cf-chip:not(.busy) .n")].some((n) => text(n) === "notes.txt") && !St.chatUploading(null));
    out.file = [called("chat_upload_check").length, called("chat_upload_check")[0][0].course_id];
    // (the made-up answer is long, longer with a file to read first: its start is enough here)
    A["chat-suggest"]({ dataset: { text: "What is a Laplace transform?" } });
    await until(() => S.chat.data && !S.chat.draft && S.chat.data.messages.length >= 2, 20000);
    out.made = [called("chat_start").map((c) => [c[0], !!c[5]]), S.chat.data.course_id, !!$("[data-act='cm-make']"), text($("#ca-line"))];
    await until(() => $(".chat-item"));
    out.item = text($(".chat-item .s"));
    // "/" in it: only what needs no course; "/plan" typed is said, never run on some course
    const ta = $("#chat-input"); ta.value = "/"; ta.dispatchEvent(new Event("input", { bubbles: true })); await tick(30);
    out.cmds = [...document.querySelectorAll(".cmd-menu .k")].map(text);
    ta.value = ""; ta.dispatchEvent(new Event("input", { bubbles: true }));
    spy("plan_options");
    out.slash = [St.slashCommand("/plan quiz 3"), St.slashCommand("/quiz 5")];
    await tick(200);
    out.slashed = [called("plan_options").length, !!$(".modal.mk"), text([...document.querySelectorAll("#toasts .toast")].pop())];
    // the course menu: a general chat first, then the courses
    own.chat_courses = had; St.askCourses = null;
    St.askNew(); await until(() => S.chat.draft && S.chat.draft.course_id === "17933" && S.chat.draft.reading);
    await tick(400);
    A["ca-course"]($(".ca-course")); await until(() => $("#menu"));
    out.menu = [...document.querySelectorAll("#menu button")].map(text);
    // picked: no line of the course's files left under it
    [...document.querySelectorAll("#menu button")][0].click();
    await until(() => S.chat.draft && S.chat.draft.course_id === "");
    await tick(400);
    out.stale = [...document.querySelectorAll(".cf-next")].map(text);
""")
    assert out["page"] == ["", "General chat", True, 0, 0, 0]
    assert out["toasts"] == 0 and out["dead"] is False and out["place"] == "Ask anything… (type / for more)"   # (the "/" hint: 4.3's, back since 16 Dec)
    assert out["file"] == [1, ""]
    assert out["made"] == [[["", True]], "", False, "General chat"]
    assert out["item"] == "General chat"
    assert out["cmds"] == ["/digest", "/calendar", "/search"]
    assert out["slash"] == [True, True]
    assert out["slashed"][:2] == [0, False] and "has no course" in out["slashed"][2]
    assert out["menu"][0] == "General chat" and out["menu"][1].startswith("MATH 240")
    assert out["stale"] == []


@browser
def test_the_counts_open_the_exact_list(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await until(() => $(".ca-open"));
    out.shut = [!!$("#ca-ls"), $(".ca-open").getAttribute("aria-expanded"), $(".ca-open").getAttribute("aria-controls")];
    out.counts = text($(".ca-open"));
    $(".ca-open").click(); await tick(60);
    out.open = [$(".ca-open").getAttribute("aria-expanded"), [...document.querySelectorAll("#ca-ls .ca-ls-row")].map((r) => text(r.querySelector("small"))),
      [...document.querySelectorAll("#ca-ls .ca-ls-chip")].map(text), $(".ca-open").getAttribute("aria-controls")];
    // another chat opens with it shut
    St.askNew("17933"); await until(() => S.chat.draft && $(".ca-open") && S.chat.draft.reading); await tick(60);
    out.other = !!$("#ca-ls");
    // a course with no lecture transcribed yet: said once (the empty chat's hint), not twice
    const d = S.chat.draft; d.lectures = 0; d.reading = { ...d.reading, lectures: 0, all_lectures: 0, whole: 0 };
    St.renderView(); await until(() => $(".ca-hint")); await tick(60);
    out.once = [!!$(".ca-hint"), $$(".ca-missing").length];
""")
    assert out["shut"] == [False, "false", None]                 # (it points at the list only while it is there)
    assert out["open"][0] == "true" and out["open"][3] == "ca-ls"
    # everything the counts say is in the list: the pages read first too
    # (5.0.1, the owner: "109 pages read first" was unclear; said plainly, why and what it costs in its note)
    assert "15 long pages read before answering" in out["counts"]
    assert out["open"][1] == ["Lectures", "Slides", "Read before answering", "Course info"]
    chips = out["open"][2]
    assert chips[0].startswith("Wed 7 Oct") and "week 3" in chips[0] and "Week03_Student" in chips and any(c.startswith("15 long pages") for c in chips)
    assert out["other"] is False
    assert out["once"] == [True, 0]


@browser
def test_make_from_the_chat_takes_what_it_talked_about_and_stays_listed(tmp_path):
    out = run(tmp_path, SETUP + """
    spy("chat_made");
    await open();
    await send("What's in the Midterm?");
    const cid = S.chat.data.course_id;
    S.cd[cid].assessments = [...(S.cd[cid].assessments || []), { key: "midterm:0", kind: "midterm", no: 0, name: "Midterm", weeks: [3, 4, 5, 6], weeks_from: "announced", ahead: true }];
    // the header's Make: the Make window on the Midterm (its next exam would be Quiz 3)
    $("[data-act='cm-make']").click();
    await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go"));
    out.make = [St.make.state().target, St.make.state().from.focus];
    A["mk-go"](); await until(() => called("plan_create").length === 1 || called("quiz_create").length === 1);
    await until(() => (S.chat.data.made || []).length === 1);
    out.kept = called("chat_made").map((c) => [c[1].id, c[1].values.focus, c[1].after]);
    // a request that names nothing: the chat's exam, not Make's next one
    if (S.view.name !== "chat") { St.go({ name: "chat", chatId: S.chat.data.id }); await until(() => $("#chat-msgs")); }
    await send("Make me a cheatsheet");
    await until(() => ((last().usage.started || {})[0] || {}).state === "started");
    const sheet = called("plan_create").map((c) => c[1]).find((sc) => sc.kind === "sheet");
    out.sheet = [last().usage.started[0].values.focus, sheet.weeks];
    await until(() => $$("#cm-strip .cm-chip").length === 2);
    out.strip = $$("#cm-strip .cm-chip").map(text);
    out.card = !!$(".cm-after");
    // opened again: still listed
    const id = S.chat.data.id;
    St.go({ name: "home" }); await tick(100); S.chat.data = null;
    St.go({ name: "chat", chatId: id }); await until(() => S.chat.data && S.chat.data.id === id && $("#cm-strip"));
    await tick(400);
    out.again = [$$("#cm-strip .cm-chip").length, !!$(".cm-after")];
""", budget=60000)
    assert out["make"] == ["midterm:0", "Midterm"]
    assert len(out["kept"]) == 1 and out["kept"][0][1] == "Midterm" and out["kept"][0][2] > 0
    assert out["sheet"] == ["Midterm", [3, 4, 5, 6]]
    assert any("Cheatsheet" in s and "Midterm" in s for s in out["strip"]) and out["card"] is True
    assert out["again"] == [2, True]


@browser
def test_a_request_takes_its_own_chats_context_and_a_topic_stays_a_topic(tmp_path):
    out = run(tmp_path, SETUP + """
    const B = (a) => "Starting." + "\\n```ieustudia\\n" + JSON.stringify(a) + "\\n```";
    const sheets = () => called("plan_create").map((c) => c[1]).filter((sc) => sc.kind === "sheet");
    await open();
    await send("Explain week 5");
    const A1 = S.chat.data.id, seqA = last().seq;
    St.askNew("17933"); await until(() => S.chat.draft && S.chat.draft.starters && $(".ca-starter"));
    await send("What's in Quiz 3?");
    const B1 = S.chat.data.id;
    // chat A's answer arrives while chat B (Quiz 3) is open: A's week, not B's quiz
    await St.chatAnswered({ chat_id: A1, seq: seqA, text: B({ action: "make", now: true, kind: "sheet" }), usage: {} });
    await until(() => sheets().length === 1);
    out.other = [sheets()[0].focus || "", sheets()[0].weeks];
    // in B: a request on one topic stays on it (not forced onto Quiz 3's weeks)
    await St.chatAnswered({ chat_id: B1, seq: last().seq, text: B({ action: "make", now: true, kind: "sheet", topics: ["Eigenvalues"] }), usage: {} }, S.chat.data);
    await until(() => sheets().length === 2);
    out.topic = [sheets()[1].focus || "", sheets()[1].weeks || []];
    // the newest question names the syllabus's "Midterm Exam" by "the midterm": Make starts there, not on Quiz 3
    const cid = S.chat.data.course_id;
    spy("exam_match_many");
    // (with Read everything on, the question first goes past chat_is_make (r5-chat): the answer before it is no sign
    // that it went, so wait for the question itself and its answer; and the sheets made above reload the course's
    // details a moment later, so the syllabus's midterm goes in once they are in)
    await send("Vizede ne var?");
    await until(() => { const ms = S.chat.data.messages, q = ms.findIndex((m) => m.role === "user" && m.text === "Vizede ne var?");
      return q >= 0 && ms.length > q + 1 && last().role === "assistant" && last().status === "done"; });
    await tick(600);
    S.cd[cid].assessments = [...(S.cd[cid].assessments || []).filter((e) => e.kind !== "midterm"),
      { key: "syllabus:Midterm Exam:8", kind: "midterm", no: 0, name: "Midterm Exam", weeks: [5, 6, 7], weeks_from: "guessed", ahead: true }];
    out.mid = await St.chatContext(S.chat.data);
    out.asked = called("exam_match_many").length;
    await St.chatContext(S.chat.data);
    out.again = called("exam_match_many").length;                      // (each question asked once)
""", budget=60000)
    assert out["other"] == ["", [5]]
    assert out["topic"][0] != "Quiz 3" and out["topic"][1] != [3, 4]
    assert out["mid"]["focus"] == "Midterm Exam" and out["mid"]["weeks"] == [5, 6, 7]
    assert out["asked"] == 1 and out["again"] == 1


@browser
def test_a_question_card_asks_one_at_a_time_and_sends_the_picks_once(tmp_path):
    out = run(tmp_path, SETUP + """
    // chat_send fails while ``fail`` is set (no AI, a quota): the picks must not be lost
    const own = St.Mock.chat_send ? St.Mock : St.mocks, real = own.chat_send;
    let fail = false;
    own.chat_send = (...a) => { calls.push(["chat_send", ...a]); return fail ? { ok: false, error: "No AI right now." } : real(...a); };
    await open();
    await send("What's in Quiz 3?");
    await send("Help me study");
    await until(() => $(".qa-card [data-act='qa-next']"));
    out.first = [text($(".qa-card .qa-q")), text($(".qa-step")), $$(".qa-opt").map(text), !!$("[data-act='qa-back']"), $("[data-act='qa-next']").disabled,
      $$(".qa-opt").map((b) => b.getAttribute("role")), $(".qa-opts").getAttribute("role")];
    out.quiz = !!$(".msg:last-child [data-act='chat-quiz']");
    // the keyboard: an option pressed keeps it; the next question's first option has it after the move
    const where = () => { const a = document.activeElement; return a && a.classList.contains("qa-opt") ? [text(a), a.getAttribute("aria-checked")] : a ? a.tagName + "." + a.className : null; };
    $$(".qa-opt")[0].focus(); $$(".qa-opt")[0].click(); await tick(10);
    out.kept = where();
    await until(() => /How much time/.test(text($(".qa-card .qa-q")))); await tick(20);
    out.moved = where();
    out.second = [text($(".qa-step")), !!$("[data-act='qa-back']"), $("[data-act='qa-send']").disabled];
    A["qa-back"]($("[data-act='qa-back']")); await tick(60);
    out.back = [text($(".qa-card .qa-q")), $$(".qa-opt.on").map(text)];
    A["qa-next"]($("[data-act='qa-next']")); await tick(60);
    $$(".qa-opt")[3].click(); await tick(60);                       // Other: its words
    const box = $(".qa-other"); box.value = "Two evenings"; box.dispatchEvent(new Event("input", { bubbles: true }));
    out.ready = $("[data-act='qa-send']").disabled;
    const seq = last().seq;
    fail = true;
    $("[data-act='qa-send']").click();
    await until(() => called("chat_send").length === 3); await tick(100);
    out.failed = [S.chat.data.messages.length, !!$(`.msg[data-seq="${seq}"] .qa-card.done`), $("[data-act='qa-send']") ? $("[data-act='qa-send']").disabled : null,
      ((S.chat.data.messages.find((m) => m.seq === seq) || {}).usage || {}).answered || null];
    fail = false;
    $("[data-act='qa-send']").click();
    await until(() => last().seq > seq + 1 && last().status === "done");
    const asked = S.chat.data.messages.find((m) => m.seq === seq + 1);
    out.sent = [called("chat_send").slice(-1).map((c) => c[2]), asked.role, asked.text];
    const done = $(`.msg[data-seq="${seq}"] .qa-card`);
    out.done = [done.classList.contains("done"), $$(`.msg[data-seq="${seq}"] .qa-row b`).map(text), !!done.querySelector("button")];
    St.renderView(); await tick(100);
    out.after = $(`.msg[data-seq="${seq}"] .qa-card`).classList.contains("done");
    out.again = real(S.chat.data.id, "x", { seq, i: 0, picks: [["x"]] }).ok;
""", budget=60000)
    assert out["first"][:5] == ["Which exam is it for?", "1 of 2", ["Quiz 3", "Midterm", "Other"], False, True]
    assert out["first"][5] == ["radio"] * 3 and out["first"][6] == "radiogroup"
    assert out["quiz"] is False                       # (no "Quiz me on this" while a question waits)
    assert out["kept"] == ["Quiz 3", "true"] and out["moved"] == ["One evening", "false"]
    assert out["second"] == ["2 of 2", True, True]
    assert out["back"] == ["Which exam is it for?", ["Quiz 3"]]
    assert out["ready"] is False
    count, done_after_fail, send_disabled, kept = out["failed"]
    assert done_after_fail is False and send_disabled is False and kept is None and count == 4
    picks, role, said = out["sent"]
    assert picks == [{"seq": 4, "i": 0, "picks": [["Quiz 3"], ["Two evenings"]]}]
    assert role == "user" and said == "Which exam is it for? Quiz 3\nHow much time do you have? Two evenings"
    assert out["done"] == [True, ["Quiz 3", "Two evenings"], False] and out["after"] is True
    assert out["again"] is False


@browser
def test_the_jump_lines_from_the_second_question_grow_near_the_pointer(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await send("What's in Quiz 3?");
    out.one = !!$("#chat-rail");
    await send("Which weeks does it cover?");
    await until(() => $("#chat-rail .nv-lines i"));
    out.two = $$(".nv-lines i").length;
    // at rest the lines take a narrow strip (the messages beside them stay clickable)
    out.rest = Math.round($(".nv-lines").getBoundingClientRect().width);
    const lines = $$(".nv-lines i"), r = lines[1].getBoundingClientRect(), y = (r.top + r.bottom) / 2;
    lines[1].dispatchEvent(new PointerEvent("pointermove", { bubbles: true, pointerType: "mouse", clientX: r.right - 4, clientY: y }));
    await tick(60);
    const s = (x) => +getComputedStyle(x).getPropertyValue("--s");
    out.eye = [s(lines[1]), s(lines[0]) < s(lines[1]), $("#nv-tip").hidden, text($("#nv-tip")), $("#chat-rail").classList.contains("open")];
    out.wide = Math.round($(".nv-lines").getBoundingClientRect().width);
    // it leans left: the line under the pointer reaches further than the other
    const w = (x) => x.getBoundingClientRect(), after = (x) => getComputedStyle(x, "::after");
    out.lean = parseFloat(after(lines[1]).right) > parseFloat(after(lines[0]).right);
    // the wheel over the lines scrolls the chat
    const box = $("#chat-msgs"); box.scrollTop = box.scrollHeight; const top = box.scrollTop;
    lines[1].dispatchEvent(new WheelEvent("wheel", { bubbles: true, cancelable: true, deltaY: -200 }));
    out.wheel = [top > 0, top - box.scrollTop === Math.min(200, top)];
    document.body.dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" })); await tick(60);
    out.left = [$("#nv-tip").hidden, s(lines[1]), Math.round($(".nv-lines").getBoundingClientRect().width)];
    // the keyboard's list scrolls itself under the wheel
    $(".nv-lines").focus(); await tick(60);
    const wl = new WheelEvent("wheel", { bubbles: true, cancelable: true, deltaY: 100 });
    $(".nv-item").dispatchEvent(wl);
    out.list = [$("#chat-rail").classList.contains("open"), wl.defaultPrevented];
""", budget=60000)
    assert out["one"] is False and out["two"] == 2
    assert out["rest"] == 15 and out["wide"] == 38
    assert out["list"] == [True, False]
    assert out["eye"][0] == 1 and out["eye"][1] and out["eye"][2] is False
    assert out["eye"][3] == "Which weeks does it cover?" and out["eye"][4] is False
    assert out["lean"] is True and out["wheel"] == [True, True]
    assert out["left"] == [True, 0, 15]


HEAD = """
    await open();
    await send("What's in Quiz 3?");
    await until(() => $(".ch-top [data-act='cm-make']"));
    S.limits = { five_hour: { used: 0.19 }, seven_day: { used: 0.64 } }; St.renderChatHead(); await tick(60);
    const w = (el) => Math.round(el.getBoundingClientRect().width);
    const top = $(".ch-top");
    out.head = [w($(".ch-title h2")), getComputedStyle($(".cm-make .lbl")).display, top.scrollWidth <= top.clientWidth + 1, $(".cm-make").getAttribute("aria-label")];
"""


@browser
def test_the_headers_make_never_squeezes_the_title_away(tmp_path):
    narrow = run(tmp_path, SETUP + HEAD, size="1024,700", budget=60000)
    assert narrow["head"][0] >= 80 and narrow["head"][1] == "none" and narrow["head"][2] is True
    assert narrow["head"][3] == "Make"
    wide = run(tmp_path, SETUP + HEAD, size="1400,800", budget=60000)
    assert wide["head"][0] >= 80 and wide["head"][1] != "none" and wide["head"][2] is True


@browser
def test_the_sent_line_names_a_lone_file_and_lists_the_lectures(tmp_path):
    out = run(tmp_path, SETUP + """
    await open();
    await send("What's in Quiz 3?");
    const q = S.chat.data.messages.find((m) => m.role === "user");
    q.usage = { sent: { how: "sent", ai: "claude", video: [], files: [], slides: [{ id: "w4", name: "Week04_Student.pdf" }],
      lectures: [{ key: "17933|y|lecture", label: "Wed 7 Oct", as: "full" }, { key: "17933|x|lecture", label: "Wed 14 Oct", as: "notes" }] } };
    St.renderView(); await until(() => $(".msg-sent"));
    $(".msg-sent summary").click(); await tick(60);
    out.line = [text($(".msg-sent summary")), $$(".msg-sent li").map(text)];
""")
    assert out["line"][0] == "Sent with it: Week04_Student.pdf"
    items = out["line"][1]
    assert items[0] == "2 lectures: Wed 7 Oct, Wed 14 Oct (in parts)" and "Week04_Student.pdf" in items[1]
