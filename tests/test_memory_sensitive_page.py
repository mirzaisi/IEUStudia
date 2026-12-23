"""5.3.0: Settings → Chat memory and the chat with notes that hold health, beliefs and the like (memory.py, KVKK md.
6/1). A note kept before that the filter refuses is listed with why it is not sent to the AI, and can be edited or
deleted; words the filter refuses are not saved, said at the box they were typed in, and stay there to be changed; an
answer whose note was refused says so in one line under it. On the page itself (index.html with its made-up data, in
Edge)."""

import json

from edge_page import browser, run

from studia import i18n

NOT_SAVED = "Not saved: notes can't hold health, religion, origin or similar details."
WHY = "Not sent to the AI: it seems to mention health. Edit it to leave that out, or delete it."
TR = json.dumps(i18n.table("tr"), ensure_ascii=False)


@browser
def test_a_held_note_is_listed_with_why_and_an_edit_that_passes_sends_it_again(tmp_path):
    out = run(tmp_path, """
    const n = St.mocks.memory_add("Diyabetim var, yavaş anlat").items.find((i) => /Diyabetim/.test(i.text));
    Object.assign(n, { source: "chat", held: "health", held_why: %(why)s });      // (as memory.state lists one)
    St.settingsGo("sec-memory"); await until(() => $$(".mem-item.held").length); await tick(60);
    const held = () => $(".mem-item.held");
    out.list = [held().querySelector(".grow > span").textContent, held().querySelector(".mem-held").textContent.trim(),
                held().querySelector(".mem-kind").textContent];
    out.buttons = [!!held().querySelector("[data-act=mem-edit]"), !!held().querySelector("[data-act=mem-del]")];
    out.others = [$$(".mem-item").length, $$(".mem-held").length];
    const cs = getComputedStyle(held().querySelector(".mem-held"));
    out.wrap = cs.textWrapStyle || cs.textWrap || "";                // (its second line never one word alone)
    // an edit with the same detail: not saved, said at the box, the words stay there to change
    held().querySelector("[data-act=mem-edit]").click(); await tick(60);
    const was = St.mocks.memory_update;
    St.mocks.memory_update = () => ({ ok: false, refused: true, error: %(not_saved)s });
    const type = (v) => { const b = $("#mem-edit"); b.value = v; b.dispatchEvent(new Event("input", { bubbles: true })); };
    type("Diyabetim var");
    $("[data-act=mem-save]").click(); await until(() => $("#mem-edit-err")); await tick(30);
    const box = $("#mem-edit");
    out.err = [$("#mem-edit-err").textContent.trim(), box.value, box.getAttribute("aria-invalid"),
               box.getAttribute("aria-describedby"), document.activeElement === box];
    out.saidOnce = document.body.innerText.split(%(not_saved)s).length - 1;
    // typing again takes the message away
    type("Wants slow explanations before exams");
    out.cleared = [!$("#mem-edit-err"), $("#mem-edit").getAttribute("aria-invalid")];
    St.mocks.memory_update = was;
    $("[data-act=mem-save]").click(); await until(() => !$("#mem-edit")); await tick(60);
    out.after = $$(".mem-item").filter((e) => /slow explanations/.test(e.textContent)).map((e) => e.classList.contains("held"));
    out.heldLeft = $$(".mem-item.held").length;
""" % {"why": json.dumps(WHY), "not_saved": json.dumps(NOT_SAVED)})
    assert "error" not in out, out
    assert out["list"] == ["Diyabetim var, yavaş anlat", WHY, "Preferences"], out
    assert out["buttons"] == [True, True] and out["others"][1] == 1          # (the other notes: no mark)
    assert "pretty" in out["wrap"], out
    assert out["err"] == [NOT_SAVED, "Diyabetim var", "true", "mem-edit-err", True], out
    assert out["saidOnce"] == 1                                                # (at the box, not in a toast too)
    assert out["cleared"] == [True, None]
    assert out["after"] == [False] and out["heldLeft"] == 0


@browser
def test_a_held_note_can_be_deleted(tmp_path):
    out = run(tmp_path, """
    const n = St.mocks.memory_add("Takes Ritalin in the morning").items.find((i) => /Ritalin/.test(i.text));
    Object.assign(n, { held: "health", held_why: %(why)s });
    St.settingsGo("sec-memory"); await until(() => $$(".mem-item.held").length); await tick(60);
    out.before = $$(".mem-item").length;
    $(".mem-item.held [data-act=mem-del]").click(); await until(() => !$(".mem-item.held")); await tick(60);
    out.after = $$(".mem-item").length;
""" % {"why": json.dumps(WHY)})
    assert "error" not in out, out
    assert out["after"] == out["before"] - 1


@browser
def test_words_the_filter_refuses_in_the_add_box_are_not_saved_and_said_there(tmp_path):
    out = run(tmp_path, """
    St.settingsGo("sec-memory"); await until(() => $("#mem-new") && $$(".mem-item").length); await tick(60);
    const before = $$(".mem-item").length;
    const was = St.mocks.memory_add; St.mocks.memory_add = () => ({ ok: false, refused: true, error: %(not_saved)s });
    const type = (v) => { const b = $("#mem-new"); b.value = v; b.dispatchEvent(new Event("input", { bubbles: true })); };
    $("#mem-new").focus(); type("I have ADHD, keep the steps short");
    $("[data-act=mem-add]").click(); await until(() => $("#mem-new-err")); await tick(30);
    const box = $("#mem-new");
    out.err = [$("#mem-new-err").textContent.trim(), box.value, box.getAttribute("aria-describedby"),
               $$(".mem-item").length === before, document.activeElement === box];
    out.saidOnce = document.body.innerText.split(%(not_saved)s).length - 1;
    type("Keep the steps short");
    out.cleared = !$("#mem-new-err");
    St.mocks.memory_add = was;
    $("[data-act=mem-add]").click(); await until(() => $$(".mem-item").some((e) => /Keep the steps short/.test(e.textContent))); await tick(60);
    out.saved = [$("#mem-new").value, !$("#mem-new-err")];
""" % {"not_saved": json.dumps(NOT_SAVED)})
    assert "error" not in out, out
    assert out["err"] == [NOT_SAVED, "I have ADHD, keep the steps short", "mem-new-err", True, True], out
    assert out["saidOnce"] == 1 and out["cleared"] is True
    assert out["saved"] == ["", True]


@browser
def test_an_answer_whose_note_was_refused_says_so_in_one_line(tmp_path):
    out = run(tmp_path, """
    const m = { usage: { not_kept: [{ reason: "sensitive" }] } };
    const host = document.createElement("div"); $("#view").prepend(host);
    host.innerHTML = St.memoryLineHTML(m, false);
    out.line = [host.querySelectorAll(".mem-line").length, host.textContent.replace(/\\s+/g, " ").trim(),
                host.textContent.includes("Sınav")];
    out.streaming = St.memoryLineHTML(m, true);
    out.none = St.memoryLineHTML({ usage: {} }, false);
    t.load({ lang: "tr", table: %(tr)s });
    out.tr = St.memoryLineHTML(m, false).replace(/<[^>]+>/g, "").trim();
    t.load({ lang: "en", table: {} });
""" % {"tr": TR})
    assert "error" not in out, out
    assert out["line"] == [1, NOT_SAVED, False]
    assert out["streaming"] == "" and out["none"] == ""
    assert out["tr"] == "Kaydedilmedi: notlarda sağlık, din, köken ya da benzeri bilgiler tutulamaz."


@browser
def test_an_old_answer_whose_note_is_now_held_no_longer_says_saved(tmp_path):
    """(The review of 22 Dec 2026) An answer from 5.0.1 to 5.2.0 that kept a note now held: its line says the note is
    kept but not sent, with no Undo, both when the notes are already known and when they come after it is drawn."""
    out = run(tmp_path, """
    const n = St.mocks.memory_add("Takes Ritalin in the morning").items.find((i) => /Ritalin/.test(i.text));
    // (ids of their own: the made-up ones go by the clock, and two added in one millisecond would share one)
    Object.assign(n, { id: "held1", source: "chat", held: "health", held_why: %(why)s });
    const kept = St.mocks.memory_add("Wants short steps").items.find((i) => /short steps/.test(i.text));
    Object.assign(kept, { id: "kept1", source: "chat" });
    const m = { usage: { remembered: [{ id: n.id, text: n.text, kind: "habit" }, { id: kept.id, text: kept.text, kind: "preference" }] } };
    const host = document.createElement("div"); $("#view").prepend(host);
    // drawn before the notes came: the held one is put right when they do
    host.innerHTML = St.memoryLineHTML(m, false);
    out.first = [...host.querySelectorAll(".mem-line")].map((e) => e.textContent.replace(/\\s+/g, " ").trim());
    await until(() => host.querySelector(".mem-line.held")); await tick(30);
    const lines = () => [...host.querySelectorAll(".mem-line")].map((e) => [e.classList.contains("held"),
      e.textContent.replace(/\\s+/g, " ").trim(), !!e.querySelector("[data-act=mem-undo]"), !!e.querySelector("[data-act=mem-settings]")]);
    out.pruned = lines();
    // drawn again, the notes known
    host.innerHTML = St.memoryLineHTML(m, false);
    out.drawn = lines();
    // (5.3 screens) a narrow chat: the note's words wrap, Undo and Chat memory stay on one line each
    host.style.width = "300px"; await tick(30);
    out.narrow = [...host.querySelectorAll(".mem-line > .link")].map((b) => {
      const r = b.getBoundingClientRect(), fs = parseFloat(getComputedStyle(b).fontSize);
      return r.height < fs * 1.8;
    });
    out.wrapped = host.querySelector(".mem-line.held > span").getBoundingClientRect().height > 30;
""" % {"why": json.dumps(WHY)})
    assert "error" not in out, out
    assert out["first"][0].startswith("Saved to memory: Takes Ritalin")                    # (nothing known yet)
    # (5.3 screens: both lines put " · " between the note and what can be done, the held one too)
    want = [[True, "Kept, but not sent to the AI: Takes Ritalin in the morning · Chat memory", False, True],
            [False, "Saved to memory: Wants short steps · Undo · Chat memory", True, True]]
    assert out["pruned"] == want and out["drawn"] == want, out
    assert out["narrow"] == [True, True, True] and out["wrapped"] is True, out
