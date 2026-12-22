"""The desktop app's screens against WCAG 2.2 AA, with axe-core (Deque's checker, MPL-2.0; its own copy in
tests/vendor/axe-core with its licence, used by the tests only: the app's build takes src/studia alone).

index.html with the browser preview's made-up data (edge_page.run), in Edge or Chrome without a window, light and dark:
Home, a course, a lecture, Ask, a quiz, flashcards, an Exam room, Finals (with its streak and What do I need on the
final?), Settings and the Calendar, and the states between them (the quick search's list, a question, the sign-in
page with an error, a misspelt search with its "Did you mean"). No serious or critical problem on any of them; one accepted on purpose would be in ACCEPTED,
with its reason.

Then, with the keyboard: the quick search says the row the arrows are on, a week folds with its chevron button, a
calendar day is picked with its number's button, a lecture's highlight goes to its moment with its words' button
(its Play beside them, no button inside another), the arrow keys move between a quiz's choices, its progress bar and
choices have names, a dialog is named by its heading, and a sign-in error is an alert marked on its fields.
STUDIA_A11Y_DUMP=<file>: every problem axe found (of any impact) goes there as JSON."""

import json
import os
from pathlib import Path

import pytest
from edge_page import browser, run

AXE = Path(__file__).parent / "vendor" / "axe-core" / "axe.min.js"
# WCAG 2.0, 2.1 and 2.2, levels A and AA (axe's own tags for them)
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22a", "wcag22aa"]
# axe's rule ids accepted on purpose (serious or critical), each with why. None now.
ACCEPTED: dict[str, str] = {}
TODAY = "2026-12-16T10:00:00"        # (a fixed Wednesday: the made-up term's screens don't change with the day)
CID = "17933"

# axe, loaded into the page once it runs (a file of its own next to the tests), and a run of it on the whole page
AXE_RUN = """
  await new Promise((ok, no) => { const s = document.createElement("script"); s.src = %(axe)s; s.onload = ok; s.onerror = () => no(new Error("no axe")); document.head.appendChild(s); });
  const axeRun = async (label) => {
    document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) {} });
    await tick(50);
    const r = await axe.run(document, { runOnly: { type: "tag", values: %(tags)s }, resultTypes: ["violations"] });
    out.axe[label] = r.violations.map((v) => ({ id: v.id, impact: v.impact, help: v.help, n: v.nodes.length,
      nodes: v.nodes.slice(0, 6).map((n) => ({ t: n.target.join(" "), s: (n.failureSummary || "").slice(0, 300), h: n.html.slice(0, 160) })) }));
  };
  out.axe = {};
"""

# Finals on Home (the preview's own term is weeks before its finals: its data made up here, as test_d51_finals_page's)
FINALS = """
  const fcounts = { lectures: { done: 5, of: 12 }, files: { done: 3, of: 4 }, practised: { answers: 30, reviews: 12 }, made: { done: 1, of: 2 }, missed: 4, todo: 7 };
  St.mocks.finals = () => ({ ok: true, on: true, plan: [
      { kind: "transcribe", course_id: "%(cid)s", code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 1,
        days: ["%(cid)s|2026-11-16|lecture"], audio: { "%(cid)s|2026-11-16|lecture": 3000 } },
      { kind: "cards", course_id: "%(cid)s", code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 18 },
      { kind: "weak", course_id: "%(cid)s", code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", week: 9, why: "missed", n: 3, quiz: "" }],
    exams: [{ course_id: "%(cid)s", code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", kind: "final", needs_day: true,
              when: { date: "2026-12-28", from: "week", end: "2027-01-08", days: 12 }, counts: fcounts },
            { course_id: "%(cid)s", code: "MATH 240", key: "midterm:2", name: "Midterm 2", kind: "midterm", needs_day: false,
              when: { date: "2026-12-23", time: "10:00", from: "announced", days: 7 }, counts: fcounts }] });
  St.mocks.study_streak = () => ({ ok: true, show: true, days: 4, freezes: 1, max: 2, today: true, frozen: ["2026-12-14"], best: 4 });
""" % {"cid": CID}
# a misspelt search that finds nothing but has a spelling fix
NOTHING_FOUND = """
  const NOTHING = (q) => ({ ok: true, query: q, fixed: "bayes", total: 0, counts: {}, courses: [], groups: [], top: [], words: [] });
"""

# each screen: how to open it (a dialog left open is closed after its run)
SCREENS = {
    "home": """St.go({ name: "home" }); await tick(600);""",
    "course": """St.go({ name: "course", courseId: "%s" }); await tick(800);""" % CID,
    "course-overview": """St.go({ name: "course", courseId: "%s", tab: "overview" }); await tick(700);""" % CID,
    "lecture": """await St.openDay("17933|x|lecture"); await tick(800);""",
    "ask": """St.go({ name: "chat" }); await tick(800);""",
    "quiz": """A["qz-play"]({ dataset: { id: "q1" } }); await tick(400); A["qz-start"](); await tick(500);""",
    "cards": """A["fc-study"]({ dataset: { cid: "%s" } }); await tick(600);""" % CID,
    "exam-room": """St.openReady("%s", "quiz:3"); await tick(1000);""" % CID,
    "finals": """St.go({ name: "home" }); await until(() => $("#view .fn-block")); await tick(300);""",
    "finals-grades": """St.go({ name: "course", courseId: "%s", tab: "overview" }); await until(() => $("#view .fn-grade-btn"));
      $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc")); await tick(200);""" % CID,
    "finals-streak": """St.go({ name: "home" }); await until(() => $("#top .fn-streak")); $("#top .fn-streak").click(); await tick(300);""",
    "finals-day": """St.go({ name: "home" }); await until(() => $("#view .fn-count.set")); $("#view .fn-count.set").click(); await tick(300);""",
    "settings": """St.go({ name: "settings" }); await tick(800);""",
    "calendar": """St.go({ name: "calendar" }); await tick(800);""",
    "search": """St.go({ name: "home" }); await tick(300); const q = $("#qs-input"); q.focus(); q.value = "bayes";
      q.dispatchEvent(new Event("input", { bubbles: true })); await tick(800);""",
    "search-fix": """St.go({ name: "home" }); await tick(300); const was = St.Mock.search; St.Mock.search = NOTHING;
      const q = $("#qs-input"); q.focus(); q.value = "baeys"; q.dispatchEvent(new Event("input", { bubbles: true })); await tick(800);""",
    "question": """St.go({ name: "home" }); await tick(300); St.ask({ title: "Delete this?", text: "It can't be undone.", ok: "Delete", danger: true }); await tick(300);""",
    "signin": """S.mode = "signin"; S.signin = { busy: false, error: "Wrong username or password." }; St.render(); await tick(400);""",
}
LEAVE = {
    "search": """$("#qs-input").blur(); await tick(100);""",
    "search-fix": """$("#qs-input").blur(); St.Mock.search = was; await tick(100);""",
    "question": """$("#ask [data-ask=no]").click(); await tick(100);""",
    "signin": """S.mode = "app"; S.signin = { busy: false, error: "" }; St.render(); await tick(500);""",
}


def _dump(name, found):
    f = os.environ.get("STUDIA_A11Y_DUMP")
    if not f:
        return
    p = Path(f)
    old = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    old[name] = found
    p.write_text(json.dumps(old, indent=1, ensure_ascii=False), encoding="utf-8")


def serious(found):
    """What is serious or critical (and not accepted), by screen: the rule, how many, where."""
    bad = {label: [f"{v['id']} ({v['impact']}, {v['n']}): " + "; ".join(n["t"] for n in v["nodes"])
                   for v in vs if v["impact"] in ("serious", "critical") and v["id"] not in ACCEPTED]
           for label, vs in found.items()}
    return {k: v for k, v in bad.items() if v}


def _body(dark):
    theme = "dark" if dark else "light"
    parts = [f'S.settings.theme = "{theme}"; document.documentElement.dataset.theme = "{theme}";',
             AXE_RUN % {"axe": json.dumps(AXE.as_uri()), "tags": json.dumps(TAGS)}, FINALS, NOTHING_FOUND]
    for name, how in SCREENS.items():
        parts.append(f"""
  {{ {how}
    if (document.documentElement.dataset.theme !== "{theme}") throw new Error("the theme changed on {name}");
    await axeRun({json.dumps(name)});
    {LEAVE.get(name, "")}
    if ($("#overlay .modal")) {{ St.closeModal(); await tick(150); }} }}""")
    return "\n".join(parts)


@browser
@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
def test_no_desktop_screen_has_a_serious_accessibility_problem(tmp_path, dark):
    out = run(tmp_path, _body(dark), budget=200000, today=TODAY)
    _dump("dark" if dark else "light", out["axe"])
    assert set(out["axe"]) == set(SCREENS)
    assert serious(out["axe"]) == {}, json.dumps(serious(out["axe"]), indent=1)


@browser
def test_the_keyboard_and_a_screen_reader_get_names_and_moves(tmp_path):
    out = run(tmp_path, FINALS + NOTHING_FOUND + """
    const lab = (el) => { const id = el && el.getAttribute("aria-labelledby"); return id ? ($("#" + id) || {}).textContent || "" : ""; };
    // the quick search: a combo box whose active row is said while the focus stays in the box
    St.go({ name: "home" }); await tick(300);
    const q = $("#qs-input"); q.focus(); q.value = "bayes"; q.dispatchEvent(new Event("input", { bubbles: true })); await tick(800);
    key("ArrowDown"); await tick(50);
    const act = q.getAttribute("aria-activedescendant"), row = act && document.getElementById(act);
    out.search = { role: q.getAttribute("role"), active: !!row, option: row ? row.getAttribute("role") : "", selected: row ? row.getAttribute("aria-selected") : "",
      focus: document.activeElement === q };
    q.blur(); await tick(100);
    // nothing found, but "Did you mean" is a row of the list the arrows reach, and Enter takes it
    const searchWas = St.Mock.search; St.Mock.search = NOTHING;
    q.focus(); q.value = "baeys"; q.dispatchEvent(new Event("input", { bubbles: true })); await tick(800);
    key("ArrowDown"); await tick(50);
    const fix = document.getElementById(q.getAttribute("aria-activedescendant") || "-");
    out.fix = { row: fix ? fix.dataset.act : "", option: fix ? fix.getAttribute("role") : "", group: (fix && fix.parentElement.getAttribute("role")) || "" };
    key("Enter"); await tick(400); out.fix.took = q.value;
    St.Mock.search = searchWas; q.blur(); await tick(100);
    // a week folds with its chevron, a real button that says whether it is open and keeps the focus
    St.go({ name: "course", courseId: "%(cid)s" }); await tick(800);
    const fold = $("#view .week-fold"), no = fold.dataset.no, was = fold.getAttribute("aria-expanded");
    out.foldTag = fold.tagName; out.foldName = !!fold.getAttribute("aria-label");
    out.nested = $$("#view .week-head[role=button], #view .week-head[tabindex]").length;
    fold.focus(); fold.click(); await tick(200);
    const now = $(`#week-${no} .week-fold`);
    out.fold = { changed: now.getAttribute("aria-expanded") !== was, focus: document.activeElement === now };
    // the calendar: a day's number is its button; the day is picked and the focus stays on it
    St.go({ name: "calendar" }); await tick(800);
    const day = $$("#view .cal-dn-b")[10], date = day.closest(".cal-cell").dataset.date;
    out.cellRole = $$("#view .cal-cell[role=button]").length;
    day.focus(); day.click(); await tick(200);
    const after = document.activeElement;
    out.day = { picked: S.cal.sel === date, focus: !!after.closest && after.classList.contains("cal-dn-b") && after.closest(".cal-cell").dataset.date === date,
      pressed: after.getAttribute("aria-pressed") };
    // a quiz: its bar and choices named, the arrow keys move the pick and the focus, the dialog named by its top line
    A["qz-play"]({ dataset: { id: "q1" } }); await tick(400);
    out.startName = lab($("#overlay .modal"));
    A["qz-start"](); await tick(500);
    for (let g = 0; g < 12 && !$("#overlay .qz-opt:not(:disabled)"); g++) { A["qz-skip"] && A["qz-skip"](); await tick(200); }
    const bar = $("#overlay .fc-bar[role=progressbar]"), group = $("#overlay .qz-opts[role=radiogroup]");
    out.quiz = { bar: bar ? bar.getAttribute("aria-label") : "", group: lab(group).trim().length > 0, dialog: lab($("#overlay .modal")).trim().length > 0 };
    const first = $("#overlay .qz-opt"); first.focus(); key("ArrowDown"); await tick(100);
    const on = document.activeElement;
    out.arrow = { i: on.dataset.i, checked: on.getAttribute("aria-checked") };
    key("ArrowUp"); await tick(100); out.arrowBack = document.activeElement.dataset.i;
    key("ArrowUp"); await tick(100); out.arrowWrap = document.activeElement.dataset.i === String($$("#overlay .qz-opt").length - 1);
    St.closeModal(); await tick(150);
    // flashcards: the bar has a name
    A["fc-study"]({ dataset: { cid: "%(cid)s" } }); await tick(600);
    out.cardsBar = ($("#overlay .fc-bar[role=progressbar]") || { getAttribute: () => "" }).getAttribute("aria-label");
    St.closeModal(); await tick(150);
    // Finals' dialogs are named by their headings
    St.go({ name: "home" }); await until(() => $("#top .fn-streak")); $("#top .fn-streak").click(); await tick(200);
    out.streakName = lab($("#overlay .modal")).trim(); St.closeModal(); await tick(150);
    St.go({ name: "course", courseId: "%(cid)s", tab: "overview" }); await until(() => $("#view .fn-grade-btn"));
    $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    out.gradesName = lab($("#overlay .modal")).trim(); St.closeModal(); await tick(150);
    // a heading in a card's own text doesn't name its dialog (its top line does), and a chat's drawing is named too
    St.modal(`<div class="fc-top"><b>The card</b><span class="dim sm">1 of 3</span></div><div class="fc-q md"><h2>Inside the card</h2></div>`, { fresh: true }); await tick(100);
    out.cardName = lab($("#overlay .modal")).trim(); St.closeModal(); await tick(150);
    St.modal(`<div class="cd-big"><div class="cd-big-head"><b>Drawing</b></div></div>`, { fresh: true }); await tick(100);
    out.drawingName = lab($("#overlay .modal")).trim(); St.closeModal(); await tick(150);
    // a lecture's Highlights: a row's words are its button (its Play is a button of its own beside them)
    await St.openDay("17933|x|lecture"); await tick(800);
    out.hl = { rows: $$("#view .hl-item").length, nested: $$("#view .hl-item[role=button], #view .hl-item[tabindex]").length,
      words: $$("#view .hl-item > button.hl-jump[data-act=jump]").length };
    const hs = getComputedStyle($("#view .hl-jump"));
    out.hl.lines = Math.round(parseFloat(hs.lineHeight) / parseFloat(hs.fontSize) * 100) / 100;      // (a lecture's own text's)
    // the sign-in page: an error is an alert, marked on the fields it is about
    S.mode = "signin"; S.signin = { busy: false, error: "Wrong username or password." }; St.render(); await tick(200);
    const fields = () => ["#si-user", "#si-pass"].map((s) => [$(s).getAttribute("aria-invalid"), $(s).getAttribute("aria-describedby")]);
    out.signin = { role: $("#root .err").getAttribute("role"), id: $("#root .err").id, fields: fields() };
    S.signin = { busy: false, error: "Enter your password.", empty: "pass" }; St.render(); await tick(100);
    out.signinEmpty = fields();
    S.signin = { busy: false, error: "" }; St.render(); await tick(100);
    out.signinNone = fields();
""" % {"cid": CID}, budget=90000, today=TODAY)
    _dump("keys", out)
    assert out["search"] == {"role": "combobox", "active": True, "option": "option", "selected": "true", "focus": True}
    assert out["fix"] == {"row": "qs-fix", "option": "option", "group": "group", "took": "bayes"}
    assert out["cardName"] == "The card" and out["drawingName"] == "Drawing"
    assert out["hl"]["lines"] == 1.65
    assert out["foldTag"] == "BUTTON" and out["foldName"] and out["nested"] == 0
    assert out["fold"] == {"changed": True, "focus": True}
    assert out["cellRole"] == 0 and out["day"] == {"picked": True, "focus": True, "pressed": "true"}
    assert out["startName"]
    assert out["quiz"]["bar"].startswith("Question ") and out["quiz"]["group"] and out["quiz"]["dialog"]
    assert out["arrow"] == {"i": "1", "checked": "true"} and out["arrowBack"] == "0" and out["arrowWrap"]
    assert out["cardsBar"].endswith(" done")
    assert "days in a row" in out["streakName"] and out["gradesName"] == "What do I need on the final?"
    assert out["hl"]["rows"] >= 1 and out["hl"]["nested"] == 0 and out["hl"]["words"] == out["hl"]["rows"]
    assert out["signin"] == {"role": "alert", "id": "si-err", "fields": [["true", "si-err"], ["true", "si-err"]]}
    assert out["signinEmpty"] == [[None, None], ["true", "si-err"]]
    assert out["signinNone"] == [[None, None], [None, None]]
