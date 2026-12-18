"""5.0.1's interface round (the owner, 18 Dec): a calmer top bar, pages that size by the main area (Ask beside them),
a close on every notice, the citation forms that stayed plain text, the chat's reading line in plain words, nicer
chat drawings, and a long chat that stays quick. On the page itself (index.html with its made-up data, in Edge)."""

import re
from pathlib import Path

from edge_page import browser, run

from studia import chatinputs

WEB = Path(chatinputs.__file__).parent / "web"


@browser
def test_the_top_bar_is_calm_and_its_status_opens_the_checks(tmp_path):
    out = run(tmp_path, """
    S.boot.app = { ...(S.boot.app || {}), onboarded: true, tray: false }; St.renderTop();
    out.buttons = $$("#top .tb-right > button, #top .tb-right > .btn").map((b) => b.dataset.act);
    out.dot = $("#top .tb-dot") && $("#top .tb-dot").getAttribute("aria-label");
    $("#top [data-act=status-menu]").click(); await tick(50);
    out.menu = $$("#menu [data-menu]").map((b) => b.dataset.menu);
    $("#menu [data-menu=bg]").click(); await tick(300);
    out.went = S.view.name;
    St.go({ name: "home" }); await tick(100);
    $("#top [data-act=menu-more]").click(); await tick(50);
    out.more = $$("#menu [data-menu]").map((b) => b.dataset.menu);
""")
    # (Get lectures ready back as an icon beside Check for new: the owner, 18 Dec)
    assert out["buttons"] == ["status-menu", "sync", "full-sync", "cp-toggle", "menu-more"]
    assert out["dot"] == "Background checks off"
    assert out["menu"] == ["sync", "ready", "bg"] and out["went"] == "settings"
    assert out["more"][0] == "ready"                     # every action of the old bar is still one press away


def test_the_wide_pages_answer_to_the_main_area_not_the_window():
    css = {p.name: p.read_text(encoding="utf-8") for p in WEB.glob("*.css")}
    assert ".main { container: main / inline-size; }" in css["styles.css"]
    for name in ("home5.css", "pv-exam.css", "pv-study.css", "calendar.css", "examroom.css"):
        assert "@container main" in css[name], name
        assert not re.search(r"@media \((?:min|max)-width", css[name]), name


@browser
def test_the_main_area_with_ask_beside_it_lays_home_out_for_its_own_width(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "home" }); await until(() => $("#view .h5-hero")); await tick(200);
    const cols = () => getComputedStyle($("#view .h5-top")).gridTemplateColumns.split(" ").length;
    out.wide = cols();
    document.body.classList.add("cp-on"); document.querySelector(".app").style.gridTemplateColumns = "260px minmax(0, 1fr) 620px"; await tick(100);
    out.narrow = [cols(), $(".main").clientWidth];
    const hero = $("#view .h5-hero").getBoundingClientRect(), main = $(".main").getBoundingClientRect();
    out.inside = hero.right <= main.right + 1;
""", size="1280,800")
    assert out["wide"] == 2
    assert out["narrow"][0] == 1 and out["narrow"][1] < 700      # (the hero over Carry on, as in a small window)
    assert out["inside"]


@browser
def test_every_notice_has_a_close_and_stays_closed_until_it_changes(tmp_path):
    out = run(tmp_path, """
    try { localStorage.removeItem("studia-closed-notes"); } catch (e) {}
    const box = (txt) => `<div class="callout warning">${St.I("alert")}<div>${txt}</div></div>`;
    St.go({ name: "home" }); await tick(100);
    const host = document.createElement("div"); $("#view").prepend(host);
    host.innerHTML = box("3 files are not on this PC.") + St.noticeHTML({ kind: "info", title: "A note" }) + `<div class="modal">${box("In a dialog")}</div>`;
    await tick(80);
    out.xs = $$("#view .note-x").length;
    host.querySelector(".callout .note-x").click(); await tick(30);
    out.hidden = host.querySelector(".callout").classList.contains("x-hidden");
    host.innerHTML = box("3 files are not on this PC.") + box("4 files are not on this PC."); await tick(80);
    out.again = $$("#view .callout").map((c) => c.classList.contains("x-hidden"));
""")
    assert out["xs"] == 2                                # (not the one in a dialog)
    assert out["hidden"] is True
    assert out["again"] == [True, False]                 # the same words stay closed; a changed count shows again


@browser
def test_the_citation_forms_the_prompts_ask_for_become_chips(tmp_path):
    out = run(tmp_path, """
    const chips = (s, o) => { const d = document.createElement("div"); d.innerHTML = St.mdToHtml(s, o || { cites: true, files: true });
      return [...d.querySelectorAll(".cite")].map((c) => (c.classList.contains("static") ? "S " : (c.dataset.act || "") + " ") + c.textContent.trim()); };
    out.r = {
      screen: chips("[Screen at P2 14:05]"),
      slide: chips("[slide 5] [L2 Part 1, slide 3]"),
      review: chips("[W1, pp.2–4] [Week 6 p.14, P2 14:05]"),
      tr: chips("[Hafta 6 s.3] then [s.14]"),
      noext: chips("[Week06_Student p.14]"),
      kit: chips("[L2 part 1 14:05]"),
      not: chips("[1] [see the note] [$x^2$ p.3] [p.5]"),
      notes: chips("[Week 6 p.14]", { cites: true }),
    };
""")
    r = out["r"]
    assert r["screen"] == ["cite Part 2 · 14:05"]
    assert r["slide"] == ["S slide 5", "S Lecture 2 · Part 1 · slide 3"]
    assert r["review"] == ["cite-file W1 · pp.2–4", "cite-file Week 6 · p.14", "cite Part 2 · 14:05"]
    assert r["tr"] == ["cite-file Hafta 6 · p.3", "cite-file Hafta 6 · p.14"]
    assert r["noext"] == ["cite-file Week06_Student · p.14"]
    assert r["kit"] == ["cite Lecture 2 · Part 1 · 14:05"]
    assert r["not"] == []
    assert r["notes"] == ["S Week 6 · p.14"]             # (notes beside a lecture have no file viewer)


@browser
def test_formulas_in_drawings_are_typeset_and_drawings_are_tidied(tmp_path):
    out = run(tmp_path, r"""
    const D = St.draw;
    const svg = String.raw`<svg viewBox="0 0 400 200"><rect x="0" y="0" width="400" height="200" fill="#fff"/><rect x="20" y="20" width="120" height="60" stroke="#2563eb"/>
      <rect x="200" y="20" width="120" height="60" rx="2" stroke="#2563eb"/><line x1="140" y1="50" x2="200" y2="50" stroke="#1f2937" marker-end="url(#arr)"/>
      <text x="80" y="55" text-anchor="middle">$V = IR$</text><text x="260" y="55" fill="#dc2626">plain</text>
      <text x="170" y="40" text-anchor="middle">one label</text><text x="172" y="42" text-anchor="middle">another one</text></svg>`;
    const typed = D.typeset(svg);
    out.math = [typed.includes("<foreignObject"), typed.includes("<math"), typed.includes("$V = IR$"), typed.includes("plain")];
    out.html = D.typeset("<p>Resonance at $\\omega_0$ and \\(x^2\\), not <code>$x$</code></p>");
    out.none = D.typeset("<svg><text>no formula, $5 and $6</text></svg>") === "<svg><text>no formula, $5 and $6</text></svg>";
    out.bad = D.typeset("<p>$\\frac{$</p>");
    const host = document.createElement("div"); host.innerHTML = svg; document.body.appendChild(host);
    D.tidy(host);
    const s = host.querySelector("svg"), rects = host.querySelectorAll("rect"), line = host.querySelector("line"), texts = host.querySelectorAll("text");
    out.tidy = [s.getAttribute("stroke-linecap"), rects[0].getAttribute("rx"), rects[1].getAttribute("rx"), rects[2].getAttribute("rx"),
      line.getAttribute("stroke-width"), !!host.querySelector("marker#arr path"), texts[0].getAttribute("stroke"), texts[1].getAttribute("paint-order")];
    const ys = () => [...texts].slice(2).map((x) => +x.getAttribute("y"));
    out.before = ys(); D.unclutter(host); out.after = ys();
""")
    assert out["math"] == [True, True, False, True]
    assert out["html"].count("<math") == 2 and "<code>$x$</code>" in out["html"]
    assert out["none"] is True                                   # (prices are not formulas: nothing is re-written)
    assert "<math" not in out["bad"]                              # a formula KaTeX can't read stays as written
    # the background keeps its square corners, a box gets rounded ones, one with its own rx keeps it
    assert out["tidy"] == ["round", None, "8", "2", "1.75", True, "#fff", "stroke"]
    assert out["before"] == [40, 42] and out["after"][1] > 42 + 10


def test_the_drawing_line_asks_for_the_apps_look_and_typeset_formulas():
    from studia import chat as chat_mod

    line = chat_mod.DRAW_LINE
    assert "#2563eb" in line and "rounded boxes" in line and "<marker>" in line and "never on top of them" in line
    assert "between $ signs" in line and "—" not in line


def test_a_long_chat_lays_out_only_what_is_in_sight_and_is_let_go_off_screen():
    # (measured in the preview, 220 messages with formulas: 0.4 s for every streamed word before, 0.03 s after; the
    # whole list stayed in memory behind other pages through followedTo and the size watch)
    css = (WEB / "styles.css").read_text(encoding="utf-8")
    assert ".chat-scroll .msg:not(:nth-last-child(-n+6)) { content-visibility: auto; contain-intrinsic-size: auto" in css
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert "else if (!panelOn()) letChatGo();" in app and "followedTo = null;\n    if (sizeWatch) sizeWatch.disconnect();" in app
    assert "cache.size >= 2400" in (WEB / "math.js").read_text(encoding="utf-8")


def test_a_file_cited_by_a_shorter_label_opens(monkeypatch):
    mats = [{"resource_id": "a", "file_name": "Week06_Student.pdf", "title": "Week 6"},
            {"resource_id": "b", "file_name": "Week01_Student.pdf", "title": "Week 1"},
            {"resource_id": "c", "file_name": "Week10_Student.pdf", "title": "Week 10"}]
    svc = type("Svc", (), {"lib": type("Lib", (), {"materials": staticmethod(lambda cid: mats)})()})()
    monkeypatch.setattr(chatinputs, "spec_of", lambda s, d: {"target": None, "course_id": "m"})
    monkeypatch.setattr(chatinputs.chatfiles, "listing", lambda target: [])
    assert chatinputs.cite_ref(svc, "c1", "W1") == "material:b"
    assert chatinputs.cite_ref(svc, "c1", "Hafta 6") == "material:a"
    assert chatinputs.cite_ref(svc, "c1", "Week06_Student") == "material:a"
    assert chatinputs.cite_ref(svc, "c1", "Week 10") == "material:c"
