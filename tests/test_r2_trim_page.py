"""5.0 round 2, removals and menus (in Edge with the preview's made-up data, edge_page.py, and in node): the lecture
page has one black button, Copy for AI by its name and a ⋯ with the rest; its languages are a label, its title shown
once; a plan's page keeps Open as Markdown and Delete in a ⋯; Settings → About shows the contact card in its main part;
Medium picked where the graphics card transcribes says Fast & accurate is better; the setup's "isn't connected yet"
question goes when the sign-in finishes behind it; the old creation dialogs are gone and nothing opens them."""

import json
import re
import shutil
import subprocess

import pytest
from edge_page import WEB, browser, run

node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")


@browser
def test_the_lecture_page_has_one_black_button_and_a_menu_with_the_rest(tmp_path):
    out = run(tmp_path, """
    const d = S.courses.flatMap((c) => c.days || []).find((x) => x.any_done);
    act("open-day", { day: d.day_key }); await until(() => S.day && $("#day-actions [data-act=menu-day]"));
    const row = $("#day-actions");
    out.row = $$("#day-actions [data-act]").map((b) => [b.dataset.act, b.className, b.textContent.trim()]);
    out.copyTitle = $("#day-actions [data-act=menu-copy]").title;
    out.langs = $(".tx-head .langs").textContent.replace(/\\s+/g, " ").trim();
    out.bar = !!$(".langbar");
    out.top = $("#top .crumbs") ? $("#top .crumbs").textContent.replace(/\\s+/g, " ").trim() : $("#top").textContent.slice(0, 80);
    out.h1 = $(".tx-head h1").textContent;
    $("#day-actions [data-act=menu-day]").click(); await tick(60);
    out.menu = $$("#menu [data-menu]").map((b) => b.dataset.menu);
    // Export from the ⋯: the Export menu opens under it
    $('#menu [data-menu="export"]').click(); await tick(120);
    out.export = !!$("#menu.xp-menu");
    key("Escape"); await tick(30);
""")
    # (18 Dec, the owner: Play first in the head, plain to see; it left the menu. Still one black button)
    assert [r[0] for r in out["row"]] == ["lp-play", "ask-day", "menu-copy", "menu-day"]
    blacks = [r[0] for r in out["row"] if " primary" in " " + r[1]]
    assert blacks == ["ask-day"]
    assert out["row"][2][2] == "Copy for AI" and "ChatGPT or Claude" in out["copyTitle"]
    assert out["menu"][:3] == ["quiz", "notes", "export"] and out["menu"][-1] == "folder" and "md" in out["menu"]
    assert out["export"]
    assert not out["bar"] and re.fullmatch(r"English \d+% · Turkish \d+% · \d+ parts", out["langs"]), out["langs"]
    assert out["h1"] not in out["top"] and "Back" in out["top"]


@browser
def test_without_an_ai_the_lectures_menu_keeps_study_notes_and_says_how_to_connect(tmp_path):
    out = run(tmp_path, """
    S.system.ai = { available: false };
    const d = S.courses.flatMap((c) => c.days || []).find((x) => x.any_done);
    act("open-day", { day: d.day_key }); await until(() => S.day && $("#day-actions [data-act=menu-day]"));
    $("#day-actions [data-act=menu-day]").click(); await tick(60);
    out.menu = $$("#menu [data-menu]").map((b) => b.dataset.menu);
    $('#menu [data-menu="notes"]').click(); await tick(120);
    out.modal = $("#ask") ? $("#ask").textContent.replace(/\\s+/g, " ") : "";
    key("Escape"); await tick(30);
""")
    assert "notes" in out["menu"] and "quiz" not in out["menu"]
    assert "AI isn't set up yet" in out["modal"] and "Set up AI" in out["modal"], out["modal"][:300]


@browser
def test_a_plans_page_keeps_markdown_and_delete_in_its_menu(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "plan", planId: "pl1" }); await until(() => $("[data-act=menu-plan]"));
    out.buttons = $$(".pl-top .pl-acts [data-act]").map((b) => b.dataset.act);
    $("[data-act=menu-plan]").click(); await tick(60);
    out.menu = $$("#menu [data-menu]").map((b) => b.textContent.trim());
    key("Escape");
    // (still being made: no file yet)
    St.mocks.plan_get = M.plan_get = (id) => ({ ok: true, plan: { ...S.planCache.pl1, id, status: "running", stage: "search", result: null } });
    St.go({ name: "plan", planId: "px" }); await until(() => S.view.planId === "px" && $("[data-act=plan-stop]"));
    $("[data-act=menu-plan]").click(); await tick(60);
    out.running = $$("#menu [data-menu]").map((b) => b.textContent.trim());
""")
    assert "plan-file" not in out["buttons"] and "plan-delete" not in out["buttons"] and out["buttons"][-1] == "menu-plan"
    assert out["menu"] == ["Open as Markdown", "Delete"] and out["running"] == ["Delete"]


@browser
def test_about_shows_the_contact_and_the_makers_note_in_its_main_part(tmp_path):
    """(15 Dec: the maker's note was folded under Advanced, out of sight; the owner wants it seen)"""
    out = run(tmp_path, """
    out.main = St.settingsParts.about(); out.adv = St.settingsParts.aboutMore();
""")
    assert 'class="contact-card"' in out["main"] and 'class="contact-card"' not in out["adv"]
    assert 'class="sq sq-about"' in out["main"] and "sq-about" not in out["adv"]
    assert 'data-key="check_updates"' in out["adv"]


@browser
def test_medium_on_a_pc_whose_graphics_card_transcribes_says_fast_and_accurate_is_better(tmp_path):
    out = run(tmp_path, """
    const card = () => { St.go({ name: "settings" }); act("set-sec", { id: "sec-tx" }); const b = $('[data-act=set][data-key=model][data-val="medium"]'); return b ? b.textContent.replace(/\\s+/g, " ") : ""; };
    S.system.gpu = { available: true, name: "RTX 3060", vram_mb: 12288, libraries: true };
    S.settings.model = "medium"; out.gpu = card();
    S.settings.model = "small"; out.other = card();
    S.system.gpu = { available: false }; S.settings.model = "medium"; out.cpu = card();
""")
    # (in place of its own text, which says the same thing for any PC; a tip, not a warning)
    assert "On this PC Fast & accurate is quicker and better." in out["gpu"] and "pick Fast & accurate" not in out["gpu"]
    assert "quicker and better" not in out["other"] and "quicker and better" not in out["cpu"]
    assert "pick Fast & accurate" in out["cpu"]


NOT_YET = """
globalThis.window = globalThis;
globalThis.location = { hash: "" };
let shown = "";
globalThis.document = { documentElement: {}, querySelector: () => null, querySelectorAll: () => [], addEventListener() {},
  getElementById: (id) => { const m = id === "su-notyet" && shown.match(/id="su-notyet" data-id="(\\w+)"/); return m ? { dataset: { id: m[1] } } : null; } };
require(%(i18n)s);
const answers = { ai_status: { ok: true, chatgpt: { signed_in: false, plan_allowed: false, sign_in: {}, test: {} } } };
const S = { mode: "setup", view: { name: "home" }, boot: { app: {} } };
window.Studia = { S, A: {}, I: (n) => `[${n}]`, SPIN: () => "(spin)", esc: (s) => String(s), onEvents: {}, mocks: {},
  toast() {}, renderView() {}, render() {}, modal: (h) => { shown = h; }, closeModal: () => { shown = ""; },
  call: (name) => Promise.resolve(answers[name] || { ok: true }) };
require(%(setup)s);
const St = window.Studia, A = St.A, U = St.setup;
St.render = () => {};
const out = {};
(async () => {
  U.step = 3; U.ch.ai = "chatgpt";                                  // the AI step, ChatGPT picked, not connected
  U.ai = { chatgpt: { signed_in: false, plan_allowed: false, sign_in: {}, test: {} } };
  await A["su-next"]({ dataset: {} });
  out.asked = shown.includes("isn't connected yet");
  await St.loadAi();                                                // still waiting: the question stays
  out.waiting = shown.includes("isn't connected yet");
  answers.ai_status = { ok: true, chatgpt: { signed_in: true, plan_allowed: true, sign_in: {}, test: {} } };
  await St.loadAi();                                                // signed in, in the browser behind it
  out.after = shown;
  console.log(JSON.stringify(out));
  process.stdout.write("", () => process.exit(0));
})();
"""


@node
def test_the_not_connected_question_goes_once_the_sign_in_finishes_behind_it(tmp_path):
    script = tmp_path / "notyet.js"
    script.write_text(NOT_YET % {"i18n": json.dumps(str(WEB / "i18n.js")), "setup": json.dumps(str(WEB / "setup.js"))}, encoding="utf-8")
    out = json.loads(subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", check=True, timeout=60).stdout)
    assert out == {"asked": True, "waiting": True, "after": ""}


def test_the_old_creation_dialogs_are_gone_and_nothing_opens_them():
    js = {p.name: p.read_text(encoding="utf-8") for p in WEB.glob("*.js")}
    for gone in ("plan-dialog", "pack-dialog", "qz-dialog", "fc-dialog", "quizDialogOld", "newPlanDialog", "packDialog",
                 "makeDialog(", '"pd-go"', '"pk-go"', '"qz-go"', '"fm-go"', "settingsMore", "homeNote", "St.views.plans", "St.views.practice"):
        assert not [n for n, s in js.items() if gone in s], gone
    # every way in is the Make window's (create.js), and Ctrl+K finds the old names there
    create = js["create.js"]
    for act in ('"plan-new"', '"pack-new"', '"qz-new"', '"fc-make"'):
        assert act in create, act
    assert '"study plan"' in create and '"cards from files"' in create


def test_the_documents_headings_follow_the_theme_on_screen_and_the_pdf_keeps_its_colours():
    """(the owner, 14 Dec: change the screen only; the PDF prints on white)"""
    screen = (WEB / "rs-plan.css").read_text(encoding="utf-8")
    assert re.search(r"\.cs-paper \.cs-topic h2 \{[^}]*color: var\(--text\)", screen)
    pack = (WEB / "studypack.css").read_text(encoding="utf-8")
    assert ":root[data-theme=\"dark\"] .sp-doc {" in pack and re.search(r"\.sp-doc h1, \.sp-doc h2[^{]*\{[^}]*color: var\(--sp-ink\)", pack)
    sheet = (WEB / "cheatsheet.css").read_text(encoding="utf-8")
    assert re.search(r"\.cs-topic h2 \{[^}]*color: var\(--cs-accent\)", sheet)          # the file and its PDF: as before
