"""The study windows in the 5.0 look (practice.js, mistakes.js, study5.css), in Edge with the preview's made-up data:
a quiz question in the course's colour with its keys' hints, a pick, a wrong and a right answer, Enter on the picked
choice checking it (the focus follows a choice picked by its key), the window's moves only when a new question comes
or an answer opens, the score in its ring (the save swaps only its "Saving…" line, so the end's moves aren't cut);
a flashcard sitting as a card whose back opens under its front, the four grades in one row with their keys, a missed
multiple-choice question asked again, the calm end. At 1024 x 700 the buttons stay in view and nothing runs over."""

from edge_page import browser, run

BOX = """const box = (s) => { const e = $(s); if (!e) return null; const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; };
    const inView = (s) => { const r = box(s); return !!r && r[0] >= 0 && r[1] >= 0 && r[2] <= innerWidth && r[3] <= innerHeight; };
    const cls = () => $("#overlay .modal").className;
    const keyB = (k) => document.body.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }));   // (not on a button)"""


@browser
def test_a_quiz_in_the_study_window(tmp_path):
    out = run(tmp_path, BOX + """
    const C = St.findCourse("17933");
    act("qz-play", { id: "q1" }); await until(() => $(".qz-intro"));
    out.intro = [cls(), $(".qz-intro").classList.contains("tone"), $(".qz-intro").style.getPropertyValue("--h").trim(), String(St.hue(C))];
    act("qz-start"); await tick();
    out.q1 = { cls: cls(), check: $("[data-act=qz-check]").outerHTML, kind: getComputedStyle($(".qz-kind")).backgroundColor,
      rm: getComputedStyle($(".st-q")).animationName, bar: $(".fc-bar i").getAttribute("style") };
    keyB("2"); await tick();
    out.picked = [cls(), $(".qz-opt[data-i='1']").className, $(".qz-opt[data-i='1']").getAttribute("aria-checked")];
    // Enter on the picked choice checks it (on another one it would pick that one)
    $(".qz-opt[data-i='1']").focus(); key("Enter"); await tick();
    out.checked = [cls(), $(".qz-opt[data-i='0']").className, $(".qz-opt[data-i='1']").className, !!$(".qz-fb.no"), !!$("[data-act=qz-next] .st-key")];
    act("qz-next"); await tick();
    out.q2 = [cls(), $(".fc-bar i").getAttribute("style")];
    // A clicked with the mouse (the focus on it), then B by its key: the focus follows to B, so Enter checks B
    $(".qz-opt[data-i='0']").focus(); $(".qz-opt[data-i='0']").click(); await tick();
    key("b"); await tick();
    out.keyFocus = [document.activeElement.dataset.i, St.S.practice.run.picked];
    key("Enter"); await tick();
    out.right = [$(".qz-opt[data-i='1']").className, !!$(".qz-fb.ok")];
    // the save held back, to see the end screen before and after it
    const qa = St.mocks.quiz_attempt; let release = null;
    St.mocks.quiz_attempt = (...a) => new Promise((r) => { release = () => r(qa(...a)); });
    while (St.S.practice.run.pos < St.S.practice.run.order.length) {
      if ($("[data-act=qz-next]")) act("qz-next"); else if ($("[data-act=qz-skip]")) act("qz-skip"); else act("qz-self", { got: "1" });
      await tick();
    }
    await until(() => $(".qz-end") && release);
    const ring = $(".qz-ring"), lead = $(".qz-end > .lead");
    out.saving = [cls(), $(".qz-after").textContent.trim()];
    release(); await until(() => St.S.practice.run.saved); await tick();
    St.mocks.quiz_attempt = qa;
    out.end = [cls(), ring.style.getPropertyValue("--st-p").trim(), ring.textContent.trim(), $(".qz-score h2").textContent.trim(), !!$(".qz-end h2 .dim"),
      inView("[data-act=qz-retry]"), $(".qz-ring") === ring && $(".qz-end > .lead") === lead, $(".qz-after").textContent.trim(),
      getComputedStyle(ring).backgroundImage.includes("conic")];
""", size="1024,700")
    assert "study5" in out["intro"][0] and out["intro"][1] and out["intro"][2] == out["intro"][3]
    q1 = out["q1"]
    assert "study5" in q1["cls"] and "st-in" in q1["cls"] and "st-open" not in q1["cls"]
    assert 'aria-hidden="true">Enter</kbd>' in q1["check"] and q1["check"].startswith('<button class="btn primary" data-act="qz-check" disabled')
    assert q1["kind"] not in ("", "rgba(0, 0, 0, 0)")            # the kind on the course's tint
    assert q1["rm"] == "none"                                    # (reduced motion: no move)
    assert q1["bar"] == "width:0%"
    assert "st-in" not in out["picked"][0] and "picked" in out["picked"][1] and out["picked"][2] == "true"   # a pick: still
    assert "st-open" in out["checked"][0] and "st-in" not in out["checked"][0]
    assert "right" in out["checked"][1] and "wrong" in out["checked"][2] and out["checked"][3] and out["checked"][4]
    assert "st-in" in out["q2"][0] and out["q2"][1] == "width:10%;--from:0%"          # the bar grows from where it was
    assert out["keyFocus"] == ["1", 1]
    assert "right" in out["right"][0] and out["right"][1]
    # the end comes in (st-in: the ring fills, the blocks rise); once saved only "Saving…" is swapped, in place, so the
    # ring and the blocks are the same nodes and their moves go on (st-in stays)
    assert "st-in" in out["saving"][0] and out["saving"][1] == "Saving…"
    assert "study5" in out["end"][0] and "st-in" in out["end"][0] and out["end"][1] == "10" and out["end"][2] == "10%"
    assert out["end"][3] == "Score: 1 of 10" and not out["end"][4] and out["end"][5] and out["end"][6]
    assert "Saving" not in out["end"][7] and "flashcards" in out["end"][7] and out["end"][8]   # (the carded line came)


@browser
def test_a_flashcard_sitting_in_the_study_window(tmp_path):
    out = run(tmp_path, BOX + """
    act("fc-study", { cid: "17933" }); await until(() => $(".fc-card"));
    const card = $(".fc-card");
    out.front = { cls: cls(), tone: $(".fc-study").classList.contains("tone"), back: !!$(".fc-a"), meta: !!$(".fc-meta") && getComputedStyle($(".fc-meta")).display, sure: !!$(".fc-meta .qz-sure [data-act=fc-sure]"), src0: !!$(".fc-meta .qz-src"),
      tags: !!$(".fc-card > .fc-tags .pill.due"), flip: $("[data-act=fc-flip]").textContent, bg: getComputedStyle(card).backgroundColor,
      inView: inView("[data-act=fc-flip]") && inView("[data-act=fc-close]") };
    // the card neutral (not the course's tint: a red course's card would sit over the red Again)
    const probe = document.createElement("i"); probe.style.background = "var(--soft)"; card.appendChild(probe);
    out.front.soft = getComputedStyle(probe).backgroundColor; probe.remove();
    keyB(" "); await tick();
    const g = $$(".fc-grades .fc-g");
    out.back = { cls: cls(), inCard: !!$(".fc-card > .fc-a"), keys: g.map((b) => b.querySelector(".st-key").textContent),
      row: new Set(g.map((b) => Math.round(b.getBoundingClientRect().top))).size, inView: g.every((b) => { const r = b.getBoundingClientRect(); return r.bottom <= innerHeight && r.right <= innerWidth; }),
      src: !!$(".fc-meta .qz-src"), align: [getComputedStyle($(".fc-a")).textAlign, getComputedStyle($(".fc-a-t")).textAlign] };
    keyB("3"); await until(() => $(".fc-mc"));
    out.mc = [cls(), $(".fc-mc").classList.contains("tone"), !!$(".fc-mc .st-q .qz-opts")];
    keyB("2"); await tick();
    out.mcAnswered = [cls(), !!$("[data-act=fc-mc-next] .st-key")];
    keyB("Enter"); await tick(60);
    for (let i = 0; i < 12 && !$(".fc-end"); i++) {
      if ($("[data-act=fc-pick]:not([disabled])")) { keyB("1"); await tick(); keyB("Enter"); }
      else { keyB(" "); await tick(); keyB("3"); }
      await tick(80);
    }
    out.end = [!!$(".fc-end .st-done"), $(".fc-end h2").textContent.trim(), !$(".fc-bar"), inView("[data-act=fc-close]")];
""", size="1024,700")
    f = out["front"]
    assert "study5" in f["cls"] and "fc-modal" in f["cls"] and f["tone"] and not f["back"] and f["tags"]
    # (5.1) the front asks How sure are you? where the source shows after the flip; the source waits for the back
    assert f["meta"] != "none" and f["sure"] and not f["src0"]
    assert f["flip"] == "Show the answerSpace" and f["bg"] not in ("", "rgba(0, 0, 0, 0)") and f["bg"] == f["soft"] and f["inView"]
    b = out["back"]
    assert "st-open" in b["cls"] and b["inCard"] and b["keys"] == ["1", "2", "3", "4"] and b["row"] == 1 and b["inView"] and b["src"]
    assert b["align"] == ["center", "start"]          # (a short answer in the middle, a long one from the start of its lines)
    assert "st-in" in out["mc"][0] and out["mc"][1] and out["mc"][2]
    assert "st-open" in out["mcAnswered"][0] and out["mcAnswered"][1]
    assert out["end"] == [True, "Done for today", True, True]
