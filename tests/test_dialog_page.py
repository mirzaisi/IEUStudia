"""Dialogs that don't blink (app.js modal): one drawn again keeps its backdrop, its scroll, the focus and the caret; one
closed while its data loads stays closed; the line that says what a request would use keeps its last number, leaves
late answers alone and empties when the estimate fails. In Edge, with the preview's made-up data (edge_page.py)."""

from edge_page import WEB, browser, run


@browser
def test_twenty_changes_keep_the_dialog_its_scroll_and_the_focus(tmp_path):
    # (a dialog drawn again as each one is when a choice changes; the old plan dialog that did this went in 5.0)
    out = run(tmp_path, """
    const picked = new Set([4]); let topics = "";
    const draw = () => St.modal(`<div class="cp-scroll"><h2>Weeks</h2><div class="pd-weeks2">${Array.from({ length: 14 }, (_, i) => i + 1).map((n) =>
      `<label><input type="checkbox" data-act="x-week" data-no="${n}" ${picked.has(n) ? "checked" : ""}> Week ${n}</label>`).join("")}</div>
      <details class="pd-more"><summary>More</summary><input class="input" data-x="topics" value="${topics}"></details><div style="height:900px"></div></div>`, { key: "x" });
    draw();
    const back = $(".backdrop"), box = $(".modal");
    draw();
    out.sameAfterLoading = $(".backdrop") === back && $(".modal") === box;
    const list = () => $(".pd-weeks2"), body = () => $(".modal .cp-scroll");
    const css = document.createElement("style"); css.textContent = ".modal .cp-scroll{max-height:300px;overflow-y:auto}.pd-weeks2{display:grid;max-height:120px;overflow-y:auto}"; document.head.append(css);
    body().scrollTop = 90; list().scrollTop = 70;
    const at = [body().scrollTop, list().scrollTop];
    out.scrolls = at[0] > 0 && at[1] > 0;
    let kept = 0, focus = 0, scroll = 0;
    for (let i = 0; i < 20; i++) {
      const no = (i % 5) + 4, x = $(`[data-act="x-week"][data-no="${no}"]`);
      x.focus({ preventScroll: true }); if (picked.has(no)) picked.delete(no); else picked.add(no); draw(); await tick(i % 4 ? 5 : 320);
      const now = $(`[data-act="x-week"][data-no="${no}"]`);
      kept += $(".backdrop") === back && $(".modal") === box;
      focus += document.activeElement === now && now !== x;
      scroll += body().scrollTop === at[0] && list().scrollTop === at[1];
    }
    out.n = { kept, focus, scroll, empty: 0 };
    // typing: the caret stays where it is when the dialog is drawn again under it
    $(".pd-more").open = true;
    const inp = $('[data-x="topics"]'); inp.focus(); inp.value = "counting and combinations"; inp.setSelectionRange(3, 8);
    topics = inp.value; picked.clear(); draw();
    const again = $('[data-x="topics"]');
    out.caret = [again !== inp, document.activeElement === again, again.value, again.selectionStart, again.selectionEnd, $(".pd-more").open];
    // another dialog over it: the same backdrop, from the top, none of the first one's looks
    body().scrollTop = 90;
    St.modal('<h2>Another one</h2><div class="cp-scroll"><div style="height:2000px">x</div></div>');
    out.other = [$(".backdrop") === back, box.className, box.scrollTop, $(".modal .cp-scroll").scrollTop];
    out.ring = getComputedStyle(box).outlineStyle;
    St.closeModal(); out.closed = $("#overlay").innerHTML;
""")
    assert out["sameAfterLoading"] and out["scrolls"]
    assert out["n"] == {"kept": 20, "focus": 20, "scroll": 20, "empty": 0}
    assert out["caret"] == [True, True, "counting and combinations", 3, 8, True]
    assert out["other"] == [True, "modal", 0, 0]
    assert out["ring"] == "none" and out["closed"] == ""


@browser
def test_the_card_after_one_set_aside_starts_at_its_top(tmp_path):
    """It takes the place of the one before in the queue: drawn as the same dialog it kept that one's scroll."""
    out = run(tmp_path, """
    const card = (id) => ({ id, q: "Question " + id, a: Array(60).fill("A long answer " + id + ".").join("\\n\\n"), state: null, next: {}, origin: "lecture", src: {} });
    St.mocks.cards_session = M.cards_session = () => ({ ok: true, cards: [card("k1"), card("k2"), card("k3")] });
    St.mocks.cards_edit = M.cards_edit = () => ({ ok: true });
    const css = document.createElement("style"); css.textContent = "#overlay .modal{max-height:300px;overflow-y:auto}"; document.head.append(css);
    act("fc-study", { cid: "17933" }); await until(() => $(".fc-study"));
    const box = $(".modal"), flip = () => { act("fc-flip"); box.scrollTop = 200; return box.scrollTop; };
    out.at = flip(); act("fc-flip"); out.same = box.scrollTop;                 // (the same card drawn again keeps it)
    let items = null; St.menu = (a, list) => { items = list; };
    out.next = [];
    for (const id of ["aside", "del"]) {
      St.ask = async () => true; act("fc-card-menu"); await items.find((x) => x.id === id).run(); await tick();
      out.next.push([$(".fc-q").textContent.trim(), box.scrollTop, $(".modal") === box]); flip();
    }
""")
    assert out["at"] == out["same"] == 200
    assert out["next"] == [["Question k2", 0, True], ["Question k3", 0, True]]


@browser
def test_closed_while_it_loads_a_dialog_stays_closed(tmp_path):
    out = run(tmp_path, """
    out.reopened = [];
    const slow = (name) => { const f = M[name] || St.mocks[name] || (() => ({ ok: true, weeks: [], ai: { available: true } })); let go;
      M[name] = (...a) => new Promise((r) => { go = () => r(f(...a)); }); return () => { M[name] = f; go(); }; };
    for (const [name, a, data] of [
        // every button that makes something opens the Make window (create.js), which asks one create_options
        ["create_options", "plan-new", { id: "17933" }], ["create_options", "pack-new", { id: "16988" }], ["create_options", "sheet-new", { id: "17933" }],
        ["create_options", "qz-new", { cid: "17933" }], ["create_options", "fc-make", { cid: "17933" }],
        ["quick_videos_plan", "qv-open", { cid: "17933", weeks: "5" }], ["catch_up_estimate", "full-sync", {}]]) {
      if (!A[a]) { out.reopened.push("no " + a); continue; }
      const answer = slow(name); act(a, data); await tick();
      if (!$("#overlay .modal")) { out.reopened.push("never opened: " + a); answer(); continue; }
      St.closeModal(); answer(); await tick(400);
      if ($("#overlay").innerHTML) { out.reopened.push(a); St.closeModal(); }
    }
    // closed, and another dialog open by the time the answer comes: that one is left alone
    const answer = slow("create_options"); act("plan-new", { id: "17933" }); await tick(); St.closeModal();
    St.modal("<h2>Reminders</h2>"); answer(); await tick(400);
    out.left = $(".modal").textContent;
""")
    assert out["reopened"] == []
    assert out["left"] == "Reminders"


@browser
def test_the_cost_line_keeps_its_number_ignores_late_answers_and_empties_on_failure(tmp_path):
    out = run(tmp_path, """
    const st = {}, asks = [], line = () => [$("#x-cost").textContent, $("#x-cost").classList.contains("wait"), $("#x-cost").offsetHeight];
    St.modal('<h2>T</h2><div class="cp-foot"><div class="cp-cost cost-line" id="x-cost"></div></div>');
    const ask = () => St.costLine(st, { id: "x-cost", ms: 10, html: () => (st.estFailed ? "" : st.est ? "about " + st.est.n : "Estimating…"),
      ask: () => new Promise((r) => asks.push(r)) });
    ask(); out.first = line(); await tick(); asks[0]({ ok: true, estimate: { n: 1 } }); await tick(); out.one = line();
    ask(); out.waiting = line(); await tick(); ask(); await tick();
    asks[2]({ ok: true, estimate: { n: 3 } }); await tick(); asks[1]({ ok: true, estimate: { n: 2 } }); await tick(); out.late = line();
    ask(); await tick(); asks[3]({ ok: false, error: "no" }); await tick(); out.failed = line();
    ask(); await tick(); asks[4](Promise.reject(new Error("x"))); await tick(); out.threw = line();
    ask(); await tick(); St.closeModal(); St.modal('<h2>U</h2><div id="x-cost">mine</div>'); asks[5]({ ok: true, estimate: { n: 6 } }); await tick();
    out.other = $("#x-cost").textContent; out.est = st.est;
""")
    h = out["first"][2]
    assert out["first"] == ["Estimating…", False, h] and out["one"] == ["about 1", False, h]
    assert out["waiting"] == ["about 1", True, h]                        # the last number stays, greyed
    assert out["late"] == ["about 3", False, h]
    assert out["failed"] == ["", False, h] and out["threw"] == ["", False, h]
    assert out["other"] == "mine" and out["est"] is None


def test_the_dialogs_use_the_shared_line_and_token():
    for name in ("create.js", "quickvideos.js", "catchup.js", "app.js"):
        js = (WEB / name).read_text(encoding="utf-8")
        assert "modalOpen()" in js, name
        assert "estTimer = null" not in js, name
    assert "function costLine(" in (WEB / "app.js").read_text(encoding="utf-8")
