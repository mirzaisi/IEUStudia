"""Finding your way in a long chat (chatnav.js): a line for each question with the one in view marked, their list by
pointer and keyboard, and Ctrl+F over the messages' own words, which holds while an answer is being written. In Edge,
with a made-up chat (edge_page.py)."""

from edge_page import WEB, browser, run

# twelve questions, each with an answer long enough to scroll; ``put(n)`` opens a chat of n questions
CHAT = r"""
    const QS = ["What is Bayes' theorem?", "> the total probability rule gives the denominator\n\nWhy is it the denominator in $\\frac{P(B|A)}{P(B)}$?",
      "Explain the hardest part of this lecture step by step, please, with a very long sentence at the end.", "Sınavda ne çıkar?", "Which weeks does Quiz 3 cover?", "/quiz 5",
      "Olasılık kuralını anlat", "Summarise this lecture in 10 bullet points.", "Were any **deadlines** mentioned?", "What did the lecturer emphasise?", "Is $\\sigma^2$ the variance?", "Give me practice questions."];
    const filler = " Plain words that fill the line so that the chat has something to scroll through.".repeat(12);
    const ANSWER = (i) => "Answer " + i + "." + filler + "\n\n" + filler;
    const put = async (n, text = ANSWER, id = "long") => {
      const messages = []; QS.slice(0, n).forEach((q, i) => messages.push({ seq: 2 * i + 1, role: "user", text: q, status: "done", usage: {} }, { seq: 2 * i + 2, role: "assistant", text: text(i + 1), status: "done", usage: {} }));
      const c = { id, course_id: "17933", course_code: "MATH 240", title: "Long", days: [], focus: "full", slides: false, model: "sonnet", messages, updated_at: new Date().toISOString(), context_tokens: 10, read: {}, running: false };
      const was = M.chat_get; M.chat_get = (x) => (x === id ? { ok: true, chat: JSON.parse(JSON.stringify(c)) } : was(x));
      if (id === "long" || id === "other") St.go({ name: "home" }), await tick(), S.chat.id = null, S.chat.data = null;
      return () => { St.go({ name: "chat", chatId: id }); return until(() => S.chat.data && S.chat.data.id === id && $(`.msg[data-seq="${2 * n}"]`)).then(() => tick(120)); };
    };
    const open = async (...a) => (await put(...a))();
    const onLine = () => $$(".nv-lines i").findIndex((x) => x.classList.contains("on")) + 1, box = () => $("#chat-msgs");
    const scroll = (y) => { box().scrollTop = y; box().dispatchEvent(new Event("scroll")); };          // (by hand; its event needs a frame)
    // still: three reads in a row at the same place (the mark is redrawn a frame later, and a held view can still move
    // when a message above lays out late)
    const still = async () => { let was = -1, same = 0; for (let i = 0; i < 100 && same < 2; i++) { same = box().scrollTop === was ? same + 1 : 0; was = box().scrollTop; await tick(60); } await tick(60); };
    const count = () => $(".nv-count").textContent, type = async (q) => { const el = $("#nv-q"); el.value = q; el.dispatchEvent(new Event("input", { bubbles: true })); await still(); };
    const painted = (k) => [...(CSS.highlights.get(k) || [])].map((r) => r.toString());
    const write = async (seq, text, state = "streaming") => { window.__lsEvent({ type: "chat", chat_id: S.chat.id, seq, text, state }); await tick(200); };
"""


@browser
def test_twelve_questions_twelve_lines_and_the_one_in_view_marked(tmp_path):
    out = run(tmp_path, CHAT + """
    await open(1); out.one = !!$("#chat-rail");
    await open(2); out.two = $$(".nv-lines i").length;
    await open(3); out.three = $$(".nv-lines i").length;
    await open(12); out.twelve = [$$(".nv-lines i").length, $$(".nv-item").length, onLine()];
    out.labels = $$(".nv-item").map((x) => x.textContent);
    // each one jumped to is the one marked, at the top of the view where the chat is long enough
    out.jumps = [];
    for (const n of [3, 1, 7, 12]) {
      $(`.nv-lines i:nth-child(${n})`).click(); await still();
      const top = $(`.msg[data-seq="${2 * n - 1}"]`).getBoundingClientRect().top - box().getBoundingClientRect().top;
      out.jumps.push([onLine(), n === 12 || Math.abs(top - 12) < 3, S.chat.follow]);
    }
    // scrolled by hand: the question whose answer is being read
    const place = (seq) => box().scrollTop + $(`.msg[data-seq="${seq}"]`).getBoundingClientRect().top - box().getBoundingClientRect().top;
    out.scrolled = [];
    for (const n of [5, 9]) { scroll(place(2 * n) + 60); await still(); out.scrolled.push(onLine()); }
    scroll(box().scrollHeight); await still(); out.scrolled.push(onLine());
    // beside the messages' scrollbar, vertically in the middle, clear of the arrow down
    const l = $(".nv-lines").getBoundingClientRect(), b = box().getBoundingClientRect();
    out.place = [l.right <= b.left + box().clientWidth, Math.abs((l.top + l.bottom) / 2 - (b.top + b.bottom) / 2) < 3];
    scroll(0); await still();
    const d = $("#chat-jump button").getBoundingClientRect(); out.clear = d.right <= l.left || d.top >= l.bottom;
    St.go({ name: "home" }); await tick(100); out.gone = !$("#chat-rail");
""", budget=60000)                                                           # (one of the longest pages: room to finish)
    assert out["one"] is False and out["two"] == 2 and out["three"] == 3      # (from the second question: r4-chat)
    assert out["twelve"] == [12, 12, 12]
    labels = out["labels"]
    assert labels[1] == "Why is it the denominator in P(B|A)/P(B)?"           # what it quotes left out, its formula plain
    assert labels[8] == "Were any deadlines mentioned?" and labels[10] == "Is σ² the variance?"
    assert labels[2].endswith("…") and max(map(len, labels)) <= 60
    assert out["jumps"] == [[3, True, False], [1, True, False], [7, True, False], [12, True, False]]
    assert out["scrolled"] == [5, 9, 12]
    assert out["place"] == [True, True] and out["clear"] and out["gone"]


@browser
def test_the_list_by_pointer_and_by_keyboard(tmp_path):
    out = run(tmp_path, CHAT + """
    await open(12);
    const rail = $("#chat-rail"), over = (el) => el.dispatchEvent(new PointerEvent("pointerover", { bubbles: true, pointerType: "mouse" })), isOpen = () => rail.classList.contains("open");
    out.shut = [isOpen(), getComputedStyle($(".nv-list")).display];
    // the pointer: the lines near it grow and the one under it says its question; the list is the keyboard's (r4-chat)
    const i3 = $(".nv-lines i:nth-child(3)"), r = i3.getBoundingClientRect();
    over(i3); i3.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, pointerType: "mouse", clientX: r.right - 3, clientY: (r.top + r.bottom) / 2 }));
    out.hover = [isOpen(), $(".nv-lines").getAttribute("aria-expanded"), $("#nv-tip").textContent, +getComputedStyle(i3).getPropertyValue("--s")];
    over(box()); await tick(400); out.left = [isOpen(), $("#nv-tip").hidden];
    $(".nv-lines").focus(); if (!isOpen()) $(".nv-lines").dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
    out.focused = isOpen();
    key("ArrowDown"); const at = () => $$(".nv-item").indexOf(document.activeElement) + 1; out.keys = [at()];
    key("ArrowUp"); out.keys.push(at()); key("Home"); out.keys.push(at()); key("ArrowUp"); out.keys.push(at()); key("ArrowDown"); out.keys.push(at()); key("End"); out.keys.push(at());
    $$(".nv-item")[3].focus(); document.activeElement.click(); await still(); out.enter = [onLine(), S.chat.follow, at()];       // (Enter on a button is a click)
    key("Escape"); await tick(); out.escape = [isOpen(), document.activeElement.id];
""")
    assert out["shut"] == [False, "none"] and out["left"] == [False, True]
    assert out["hover"][:2] == [False, "false"] and out["hover"][2].startswith("Explain the hardest part") and out["hover"][3] == 1
    assert out["focused"] and out["keys"] == [12, 11, 1, 1, 2, 12]
    assert out["enter"] == [4, False, 4] and out["escape"] == [False, "chat-input"]


@browser
def test_a_jump_holds_while_an_answer_is_written(tmp_path):
    out = run(tmp_path, CHAT + """
    await open(12);
    await write(24, "Being written."); out.follows = S.chat.follow;
    $(".nv-lines i:nth-child(2)").click(); await still(); const top = box().scrollTop;
    for (let i = 1; i < 6; i++) await write(24, ("More words. ").repeat(80 * i));
    out.held = [box().scrollTop === top, S.chat.follow, onLine(), $$(".nv-lines i").length];
    await write(24, "Done.", "done"); out.after = [box().scrollTop === top, onLine()];
    S.chat.data.messages.push({ seq: 25, role: "user", text: "One more?", status: "done", usage: {} }); await write(26, "Yes.");
    out.more = [$$(".nv-lines i").length, $$(".nv-item").pop().textContent];
    $(".nv-lines i:nth-child(2)").click(); await still(); St.go({ name: "home" }); await tick();
    await open(12, ANSWER, "another"); out.another = onLine();          // another chat opens at its end, not where this one was
""")
    assert out["follows"] is True
    assert out["held"] == [True, False, 2, 12] and out["after"] == [True, 2]
    assert out["more"] == [13, "One more?"] and out["another"] == 12


# motion as it is for most students: scrollTo glides for ``ms``, as Edge does for a jump of two screens or more
GLIDE = """
    const real = window.matchMedia.bind(window); window.matchMedia = (q) => (/reduced-motion/.test(q) ? { matches: false, addEventListener() {} } : real(q));
    let moving = 0;
    const glide = (ms) => { box().scrollTo = ({ top }) => { const b = box(), from = b.scrollTop, t0 = Date.now(), me = ++moving;
      const step = () => { if (me !== moving) return; const k = Math.min(1, (Date.now() - t0) / ms); b.scrollTop = from + (top - from) * k; b.dispatchEvent(new Event("scroll")); if (k < 1) setTimeout(step, 20); }; setTimeout(step, 20); }; };
"""


@browser
def test_a_long_glide_to_the_end_holds_and_the_student_can_take_over(tmp_path):
    """A jump of 2,400 px takes 0.8 s in Edge; after 0.7 s it counted as the student's own scroll, and one that ended
    near the bottom followed the answer again."""
    out = run(tmp_path, CHAT + GLIDE + """
    await open(12, (i) => "Answer " + i + "." + (i === 12 ? "" : filler)); await write(24, "Being written.");
    const far = () => { scroll(Math.max(0, box().scrollHeight - 3.5 * box().clientHeight)); };
    far(); await tick(); glide(1000);
    $(".nv-lines i:nth-child(12)").click(); await tick(850); out.midway = [St.chatHeld(), S.chat.follow];
    await tick(400); const top = box().scrollTop;
    out.there = [St.chatHeld(), S.chat.follow, box().scrollHeight - top - box().clientHeight < 9];
    // held: what the student sees stays put. (Not scrollTop: a message above laid out at last, content-visibility in
    // styles.css, changes it while the browser keeps the view where it is, and that keeps the hold too: 5.0.1)
    const seen = () => Math.round($('.msg[data-seq="23"]').getBoundingClientRect().top - box().getBoundingClientRect().top), at = seen();
    await write(24, "More words. ".repeat(200)); out.held = [Math.abs(seen() - at) < 2, S.chat.follow, St.chatHeld()];
    // the wheel while it glides, down too: the view is the student's at once
    out.wheel = [];
    for (const deltaY of [120, -120]) {
      far(); await tick(); $(".nv-lines i:nth-child(12)").click(); await tick(200); const held = St.chatHeld(); moving++;
      $(".msg").dispatchEvent(new WheelEvent("wheel", { deltaY, bubbles: true })); out.wheel.push([held, St.chatHeld(), S.chat.follow]);
    }
""")
    assert out["midway"] == [True, False] and out["there"] == [True, False, True]
    assert out["held"] == [True, False, True]
    assert out["wheel"] == [[True, False, False], [True, False, False]]


@browser
def test_no_lines_in_a_narrow_window(tmp_path):
    out = run(tmp_path, CHAT + """
    await open(12); out.w = window.innerWidth; out.rail = !!$("#chat-rail");
    document.activeElement.blur(); key("f", { ctrlKey: true }); out.bar = !!$("#chat-find");
""", size="900,760")
    assert out["w"] < 1000 and out["rail"] is False and out["bar"] is True


FIND = CHAT + r"""
    const TEXTS = { 1: "The exam covers independence. Two exams a year.\n\n| Case | Probability |\n|---|---|\n| one | total probability |", 2: "Sınavda olasılık soruları çıkar; sınavlar kısa olur.\n\nThe probability of $P(exam)$ is here.",
      3: "Nothing of the kind." + filler };
    await open(3, (i) => TEXTS[i]);
    const ctrlF = () => key("f", { ctrlKey: true });
"""


@browser
def test_ctrl_f_finds_turkish_and_english_forms_and_steps_through_them(tmp_path):
    out = run(tmp_path, FIND + """
    const html = $("#chat-msgs-inner").innerHTML;
    ctrlF(); out.open = [!!$("#chat-find"), document.activeElement.id, count()];
    await type("e"); out.one = count();
    await type("exam"); out.exam = [count(), painted("chat-find-now"), painted("chat-find")];
    await type("sınav"); out.sinav = [...painted("chat-find-now"), ...painted("chat-find")].sort();
    await type("SINAVLAR"); out.upper = [...painted("chat-find-now"), ...painted("chat-find")].length;
    await type("total probability"); out.two = [count(), painted("chat-find-now")];
    await type("copy"); out.button = count();
    await type("xylophone"); out.none = [count(), $('[data-act="nv-next"]').disabled, painted("chat-find-now").length];
    await type("exam"); out.steps = [];
    for (const [k, o] of [["Enter", {}], ["Enter", {}], ["Enter", { shiftKey: true }], ["F3", {}], ["F3", { shiftKey: true }]]) { key(k, o); out.steps.push(count()); }
    $('[data-act="nv-prev"]').click(); out.steps.push(count()); $('[data-act="nv-prev"]').click(); out.steps.push(count()); $('[data-act="nv-next"]').click(); out.steps.push(count());
    out.untouched = $("#chat-msgs-inner").innerHTML === html; out.follow = S.chat.follow;
    $("#nv-q").focus(); key("Escape"); out.closed = [!!$("#chat-find"), CSS.highlights.has("chat-find"), CSS.highlights.has("chat-find-now"), document.activeElement.id];
    key("F3"); await still(); out.again = [$("#nv-q").value, count()];
    St.modal("<h2>Over it</h2>"); $('[data-act="nv-close"]').click(); ctrlF(); out.dialog = !!$("#chat-find"); St.closeModal();
    St.go({ name: "home" }); await tick(100); ctrlF(); out.elsewhere = !!$("#chat-find");
""")
    assert out["open"] == [True, "nv-q", ""] and out["one"] == ""
    # the search knows that a sınav is an exam: the forms of both, and not the one in the formula
    assert out["exam"] == ["1 of 4", ["exam"], ["exams", "Sınavda", "sınavlar"]]
    assert out["sinav"] == ["Sınavda", "exam", "exams", "sınavlar"] and out["upper"] == 4
    assert out["two"][1] == ["total probability"]
    assert out["button"] == "No match." and out["none"] == ["No match.", True, 0]
    assert out["steps"] == ["2 of 4", "3 of 4", "2 of 4", "3 of 4", "2 of 4", "1 of 4", "4 of 4", "1 of 4"]
    assert out["untouched"] and out["follow"] is False
    assert out["closed"] == [False, False, False, "chat-input"]
    assert out["again"] == ["exam", "1 of 4"]
    assert out["dialog"] is False and out["elsewhere"] is False


@browser
def test_the_find_holds_through_a_new_answer(tmp_path):
    out = run(tmp_path, FIND + """
    ctrlF(); await type("exam"); key("Enter"); out.before = [count(), painted("chat-find-now")];
    const top = box().scrollTop;
    for (let i = 1; i < 5; i++) { await write(8, "One exam more. " + "Words. ".repeat(60 * i)); }
    out.writing = [count(), painted("chat-find-now"), $("#nv-q").value, document.activeElement.id, box().scrollTop === top];
    await write(8, "One exam more, and the last exam.", "done"); await tick(200);
    out.done = [count(), painted("chat-find-now"), $("#nv-q").value, document.activeElement.id];
    $("#nv-q").setSelectionRange(1, 3); const at = box().scrollTop;
    St.renderView(); out.drawn = [$("#nv-q").value, document.activeElement.id, $("#nv-q").selectionStart, $("#nv-q").selectionEnd, count(), box().scrollTop === at, $$(".nv-lines i").length];
""")
    assert out["before"] == ["2 of 4", ["exams"]]
    assert out["writing"] == ["2 of 5", ["exams"], "exam", "nv-q", True]
    assert out["done"] == ["2 of 6", ["exams"], "exam", "nv-q"]
    assert out["drawn"] == ["exam", "nv-q", 1, 3, "2 of 6", True, 3]                # the whole page drawn again


@browser
def test_without_the_highlight_api_the_message_found_is_outlined(tmp_path):
    out = run(tmp_path, FIND + """
    window.Highlight = undefined;
    ctrlF(); await type("exam"); out.hit = $$(".msg.nv-hit").map((x) => x.dataset.seq); out.count = count();
    await type("olasılık"); out.next = $$(".msg.nv-hit").length;
    key("Escape"); out.closed = $$(".msg.nv-hit").length;
""")
    assert out["hit"] == ["2"] and out["count"] == "1 of 4" and out["next"] == 1 and out["closed"] == 0


@browser
def test_a_chat_opened_from_search_starts_at_the_first_place(tmp_path):
    out = run(tmp_path, CHAT + """
    const hit = async (q, id) => { S.search.items = [{ kind: "chat", chat_id: id, moments: [], title: { text: "x" } }]; S.search.q = q; act("sr-open", { i: 0, m: 0 });
      await until(() => S.chat.data && S.chat.data.id === id && $(".msg")); await tick(600); await still(); };
    await put(12, (i) => ANSWER(i) + (i === 5 || i === 8 ? " The zebra rule." : ""));
    await hit("zebra", "long");
    const r = [...CSS.highlights.get("chat-find-now")][0].getBoundingClientRect(), b = box().getBoundingClientRect();
    out.found = [$("#nv-q").value, count(), r.top >= b.top && r.bottom <= b.bottom, S.chat.follow, document.activeElement.id];
    await put(3, ANSWER, "other"); await hit("xylophone", "other");          // only the chat's name had it
    out.title = [!!$("#chat-find"), CSS.highlights.has("chat-find-now")];
""")
    assert out["found"] == ["zebra", "1 of 2", True, False, "nv-q"]
    assert out["title"] == [False, False]


@browser
def test_a_chat_opened_from_search_again_goes_to_the_place_too(tmp_path):
    """The chat last open is still loaded, so it isn't fetched again: the place it was left at must not win."""
    out = run(tmp_path, CHAT + """
    await open(12, (i) => ANSWER(i) + (i === 5 || i === 8 ? " The zebra rule." : ""));
    const hit = async (q) => { S.search.items = [{ kind: "chat", chat_id: "long", moments: [], title: { text: "x" } }]; S.search.q = q; act("sr-open", { i: 0, m: 0 }); await tick(600); await still(); };
    const seen = () => { const r = [...CSS.highlights.get("chat-find-now")][0].getBoundingClientRect(), b = box().getBoundingClientRect();
      return [$("#nv-q").value, count(), r.top >= b.top && r.bottom <= b.bottom, S.chat.follow, document.activeElement.id]; };
    const leave = async () => { St.go({ name: "library" }); await tick(100); };
    const data = S.chat.data; out.end = S.chat.follow;
    await leave(); await hit("zebra"); out.fromEnd = seen();                    // left at its end
    scroll(0); await still(); await leave(); await hit("zebra"); out.fromTop = seen();          // left at its top, the find bar open
    out.loaded = S.chat.data === data;
    scroll(300); await still(); await leave(); await hit("xylophone"); out.title = [!!$("#chat-find"), box().scrollTop, document.activeElement.id];
    scroll(400); await still(); await leave(); St.go({ name: "chat", chatId: "long" }); await tick(200); await still(); out.plain = [!!$("#chat-find"), box().scrollTop];
""")
    assert out["end"] is True and out["loaded"] is True
    assert out["fromEnd"] == out["fromTop"] == ["zebra", "1 of 2", True, False, "nv-q"]
    assert out["title"] == [False, 300, "chat-input"] and out["plain"] == [False, 400]        # nothing found: where it was left


def test_the_page_has_it_and_its_names_are_its_own():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert "chatnav.js" in page and "chatnav.css" in page
    js = (WEB / "chatnav.js").read_text(encoding="utf-8")
    for f in WEB.glob("*.js"):
        if f.name != "chatnav.js":
            assert '"nv-' not in f.read_text(encoding="utf-8"), f.name
    css = (WEB / "chatnav.css").read_text(encoding="utf-8")
    assert "gradient" not in css and "999px" not in css and "prefers-reduced-motion" in css
    assert "\u2014" not in js + css
