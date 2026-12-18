"""The chat without a set-up on the page (chatauto.js run in node against the browser preview's stand-ins): Ask opens
an empty chat in the course you came from, the line above the box says what the first question reads, Change is one
checklist, and "Add week 7" under an answer adds the week and asks again."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

HARNESS = """
const web = %(web)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
const listeners = {}, els = {};
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat"
  : k === "querySelector" ? (s) => els[s] || stub()
  : k === "addEventListener" ? (n, f) => { (listeners[n] = listeners[n] || []).push(f); } : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
const later = setTimeout;
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;      // no boot, no polling
for (const f of ["i18n.js", "icons.js", "app.js", "effort.js", "notices.js", "chatfiles.js", "chatauto.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
St.aiName = () => "Claude";
S.system = { ai: { available: true, provider: "claude", can_plans: true } };
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const box = els["#chat-input"] = { value: "", style: {}, scrollHeight: 20, focus() {}, closest: () => null };
const calls = [];
const spy = (name) => { const f = St.Mock[name] || St.mocks[name]; const own = St.Mock[name] ? St.Mock : St.mocks; own[name] = (...a) => { calls.push([name, ...a]); return f(...a); }; };
["chat_start", "chat_add_weeks", "chat_set_sources", "chat_send"].forEach(spy);
const strip = (h) => h.replace(/<[^>]+>/g, " ").replace(/\\s+/g, " ").trim();
const out = {};
(async () => {
%(body)s
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run(tmp_path, body):
    script = tmp_path / "chatauto.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_ask_opens_an_empty_chat_in_the_course_you_came_from(tmp_path):
    out = run(tmp_path, """
  S.view = { name: "course", courseId: "17933" };
  await A["chat-new"](); await tick();
  const d = S.chat.draft;
  out.draft = { auto: d.auto, course: d.course_id, code: d.course_code };
  out.empty = strip(St.autoEmptyHTML());
  out.line = strip(St.readingLineHTML());
  out.head = strip(St.readingLineHTML ? "" : "");
""")
    assert out["draft"] == {"auto": True, "course": "17933", "code": "MATH 240"}
    assert "What&#39;s in Quiz 3?" in out["empty"] and "weeks 3, 4" in out["empty"] and "What do you need?" in out["empty"]
    assert "Make videos for Quiz 3 Starts right away" in out["empty"]          # (rs-chat: asked for in words)
    assert out["line"].startswith("Reading the whole course") and "2 lectures" in out["line"]
    # (walkthrough 7: said in words, with Change beside it; 5.0.1: what "read first" meant, said plainly)
    assert "15 long pages read before answering Change" in out["line"]


def test_ask_from_a_lecture_is_about_that_lecture(tmp_path):
    """Walkthrough 8: Ask from a lecture opened a general course chat (Quiz 3, this week; "Reading the whole course").
    Its first questions and its line are about that lecture; the course page's Ask stays the course's."""
    out = run(tmp_path, """
  const asked = []; const st = St.mocks.chat_starters; St.mocks.chat_starters = (...a) => { asked.push(a[1] || null); return st(...a); };
  S.day = { day_key: "17933|2026-10-14|lecture", course: { id: "17933", code: "MATH 240", name: "Probability" }, kind: "lecture", date_label: "Wed 14 Oct", marks: [] };
  A["ask-day"](); await tick(60);
  out.empty = strip(St.autoEmptyHTML()); out.line = strip(St.readingLineHTML());
  // a question on that lecture for an exam: the line says which lecture goes first
  box.value = "What from 14 Oct matters for Quiz 3?"; await St.autoPreview(S.chat.draft); out.exam = strip(St.readingLineHTML());
  box.value = "";
  // practice questions are sent as a quiz to play; as words to the offline model, which can't write one
  S.chat.draft.starters = [{ kind: "practice", text: "Give me 3 practice questions on 14 October", send: "/quiz 3 the lecture of 14 October" }];
  const sent = () => (St.autoEmptyHTML().match(/data-text="([^"]*)"/) || [])[1];
  out.sent = [sent()]; S.system.ai = { available: true, provider: "local", can_plans: false }; out.sent.push(sent());
  S.system.ai = { available: true, provider: "claude", can_plans: true };
  await St.askNew("17933"); await tick(60);
  out.course = strip(St.autoEmptyHTML()); out.courseLine = strip(St.readingLineHTML());
  out.asked = asked;
""")
    assert out["asked"] == [{"kind": "day", "day_key": "17933|2026-10-14|lecture"}, None]
    assert "Sum up the lecture of 14 Oct" in out["empty"] and "What did my lecturer stress on 14 Oct?" in out["empty"]
    assert "This lecture&#39;s topic" in out["empty"] and "What&#39;s in Quiz 3?" not in out["empty"]
    assert out["line"].startswith("Reading the lecture of Wed 14 Oct")
    assert out["exam"].startswith("Reading for Quiz 3: Wed 14 Oct first")
    assert out["sent"] == ["/quiz 3 the lecture of 14 October", "Give me 3 practice questions on 14 October"]
    assert "What&#39;s in Quiz 3?" in out["course"] and out["courseLine"].startswith("Reading the whole course")


def test_the_line_follows_the_question_and_the_chat_is_made_from_it(tmp_path):
    out = run(tmp_path, """
  await St.askNew("17933"); await tick();
  const d = S.chat.draft;
  box.value = "Get me ready for Quiz 3";
  await St.autoPreview(d); out.quiz = strip(St.readingLineHTML());
  box.value = "explain week 4"; await St.autoPreview(d); out.week = strip(St.readingLineHTML());
  box.value = "Get me ready for Quiz 3";
  A["chat-suggest"]({ dataset: { text: "Get me ready for Quiz 3" } }); await tick(60);
  out.started = calls.filter((c) => c[0] === "chat_start").map((c) => c.slice(1, 4));
  out.chat = { draft: !!S.chat.draft, reading: S.chat.data && S.chat.data.reading && S.chat.data.reading.exam.name };
  out.after = strip(St.readingLineHTML());
""")
    assert out["quiz"].startswith("Reading for Quiz 3: weeks 3, 4") and out["week"].startswith("Reading week 4")
    assert out["started"] == [["17933", "Get me ready for Quiz 3", None]]
    assert out["chat"] == {"draft": False, "reading": "Quiz 3"}
    assert out["after"] == out["quiz"]                       # the line of the new chat is the line it was made with


def test_change_is_one_checklist_for_a_new_chat_and_an_open_one(tmp_path):
    out = run(tmp_path, """
  await St.askNew("17933"); await tick();
  let html = ""; const modal = St.modal; St.modal = (h) => { html = h; };
  await St.openChange(); out.dialog = strip(html);
  window.__ca.day("17933|y|lecture", false); window.__ca.file("w5", false); window.__ca.opt("highlights", true);
  await window.__ca.use(); await tick();
  out.change = S.chat.draft.change; out.line = strip(St.readingLineHTML());
  A["chat-suggest"]({ dataset: { text: "What is Bayes?" } }); await tick(60);
  const started = calls.find((c) => c[0] === "chat_start");
  out.started = started[7];
  await St.openChange(); window.__ca.days(true); await window.__ca.use(); await tick();
  out.set = calls.filter((c) => c[0] === "chat_set_sources").length;
""")
    for part in ("Lectures", "Slides", "Your files", "Options", "Only what the lecturer stressed", "Read long files in parts",
                 "Slide pages as pictures", "Slides from the lecture video", "Wed 14 Oct", "Week05_Student"):
        assert part in out["dialog"], part
    assert out["change"]["days"] == ["17933|x|lecture"] and out["change"]["highlights"] is True
    assert out["change"]["files"] == ["w3", "w4"] and out["started"] == out["change"]
    assert "1 lecture, highlights only" in out["line"] and "matching passages of the rest" in out["line"]
    assert out["set"] == 1


def test_course_slides_change_opens_the_checklist_at_its_slides(tmp_path):
    """Sheet 1: "Slides for this chat" is gone; What this chat sees → Course slides → Change opens Change → Slides."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  els["#cf-side"] = { innerHTML: "", querySelector: () => null };
  els['.ca-change-dlg [data-s="slides"]'] = { scrollIntoView() { out.scrolled = true; }, focus() { out.focused = true; } };
  let html = ""; St.modal = (h) => { html = h; };
  S.view = { name: "chat" };
  const r = await St.call("chat_create", "17933", ["17933|x|lecture"], "course", false, "sonnet", "", null, "");
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  const panel = els["#cf-side"].innerHTML;
  out.button = (panel.match(/<button[^>]*data-to="slides"[^>]*>/) || [""])[0];
  out.old = typeof St.slidePickHTML;
  await A["ca-change"]({ dataset: { to: "slides" } }); await tick(60);
  out.dialog = strip(html);
""")
    assert 'data-act="ca-change"' in out["button"]
    assert out["old"] == "undefined"
    assert "What this chat reads" in out["dialog"] and "Week04_Student" in out["dialog"]
    assert out["scrolled"] and out["focused"]


def test_add_week_under_an_answer_adds_it_and_asks_again(tmp_path):
    out = run(tmp_path, """
  await St.askNew("17933"); await tick();
  A["chat-suggest"]({ dataset: { text: "explain week 4" } }); await tick(60);
  const c = S.chat.data;
  c.messages = [{ seq: 1, role: "user", text: "and week 7?", usage: { offer: { weeks: [7], days: ["d7"] } } },
                { seq: 2, role: "assistant", text: "…", status: "done", usage: {} }];
  c.running = false;                                       // (the preview's answer never ends here: no timers)
  const add = St.mocks.chat_add_weeks; St.mocks.chat_add_weeks = (...a) => { const r = add(...a); r.chat.running = false; return r; };
  St.confirmRead = async () => true;                        // (a big first reading asks once, as before: effort.js)
  out.offer = strip(St.chatOfferHTML(c.messages[1]));
  out.none = St.chatOfferHTML({ seq: 2, role: "assistant", status: "streaming" });
  await A["ca-add"]({ dataset: { seq: "1", weeks: "7" }, disabled: false }); await tick(60);
  out.added = calls.filter((x) => x[0] === "chat_add_weeks").map((x) => x[2]);
  out.asked = calls.filter((x) => x[0] === "chat_send").map((x) => x[2]);
  out.gone = St.chatOfferHTML(c.messages[1]);
""")
    assert out["offer"].startswith("Add week 7") and out["none"] == ""
    assert out["added"] == [[7]] and out["asked"][-1] == "and week 7?"
    assert out["gone"] == ""                                 # added: not offered again


def test_no_to_read_everything_goes_with_the_new_chat(tmp_path):
    out = run(tmp_path, """
  await St.askNew("17933"); await tick();
  const d = S.chat.draft;
  d.read = { on: true, pages: 12, total: 40 };
  St.confirmRead = async () => false;                       // "Answer without them" (a huge reading only: effort.js)
  A["chat-suggest"]({ dataset: { text: "What is Bayes?" } }); await tick(60);
  const started = calls.find((c) => c[0] === "chat_start");
  out.change = started && started[7];
""")
    assert out["change"] == {"read_all": False}


def test_a_teach_me_this_chat_opens_what_it_sees_at_1280(tmp_path):
    # (a Teach chat has no line with Change, so no Options → Details: its head has the panel's button; the window is
    # narrower than 1400 px here, so the panel is a drawer that starts closed)
    out = run(tmp_path, """
  const toggled = {};
  els[".chat-layout"] = { classList: { toggle: (k, on) => { toggled[k] = on; } } };
  els["#cf-side"] = { innerHTML: "", querySelector: () => null };
  els["#chat-head"] = { innerHTML: "" };
  S.view = { name: "chat" };
  S.chat.draft = null; S.chat.id = "tc";
  S.chat.data = { id: "tc", title: "Kirchhoff's voltage law", focus: "teach", course_id: "17933", course_code: "MATH 240",
    days: [], uploads: [], messages: [{ seq: 1, role: "user", text: "KVL", usage: {} }], running: false };
  St.renderChatHead();
  out.head = els["#chat-head"].innerHTML;
  out.line = St.readingLineHTML();
  A["cf-side"]();
  out.open = toggled["cf-on"];
  S.chat.data = { id: "tc", title: "Bayes", focus: "course", course_id: "17933", course_code: "MATH 240", days: [], uploads: [],
    messages: [], running: false };
  St.renderChatHead();
  out.course = els["#chat-head"].innerHTML;
""")
    assert out["line"] == ""                                           # no Change, so the head must have the way in
    assert 'data-act="cf-side"' in out["head"] and "What this chat sees" in out["head"] and "Teach me this" in out["head"]
    assert out["open"] is True                                         # the drawer opens: #cf-side is drawn
    assert '<span class="pill code">MATH 240</span>' in out["head"] and "pill new" not in out["head"]
    assert 'data-act="cf-side"' not in out["course"]                   # other 5.0 chats: Change → Options → Details


def test_one_quiet_menu_picks_the_model_and_the_reasoning_level(tmp_path):
    out = run(tmp_path, """
  await St.askNew("17933"); await tick();
  out.btn = strip(St.chatModelBtn());
  out.both = St.chatModelBtn().includes("ca-model both");
  let items = null; St.menu = (el, it) => { items = it; };
  const picked = []; St.chatModel = async (v) => { picked.push(v); S.chat.draft.model = v; };
  A["ca-model"]({ getBoundingClientRect: () => ({ top: 500, bottom: 530, left: 0 }) });
  out.items = items.map((x) => (x === "-" ? "-" : x.label));
  out.checked = items.filter((x) => x !== "-" && x.icon === "check").map((x) => x.id);
  await items.find((x) => x.id === "m-opus").run();
  await items.find((x) => x.id === "e-low").run();
  out.after = strip(St.chatModelBtn());
  out.picked = picked; out.effort = S.chat.draft.effort;
  St.openMake = () => {};                                    // (create.js: the five kinds under "Or make")
  out.make = (St.autoEmptyHTML().match(/data-act="ca-make" data-kind="[a-z]+"/g) || []).length;
""")
    assert out["btn"] == "Sonnet · Medium" and out["both"]
    # two settings stay two settings: the models, then the levels, in one menu
    assert out["items"][:3] == ["Haiku", "Sonnet", "Opus"] and out["items"][3] == "-"
    assert out["items"][4:] == ["Low", "Medium", "High", "Extra high", "Max"]
    assert out["checked"] == ["m-sonnet", "e-medium"]
    assert out["picked"] == ["opus"] and out["effort"] == "low" and out["after"] == "Opus · Low"
    assert out["make"] == 5


def test_a_late_preview_does_not_overwrite_a_newer_one(tmp_path):
    out = run(tmp_path, """
  await St.askNew("17933"); await tick();
  const d = S.chat.draft, auto = St.mocks.chat_auto;
  St.mocks.chat_auto = (cid, q, ...rest) => new Promise((res) => later(() => res(auto(cid, q, ...rest)), /quiz/i.test(q) ? 80 : 5));
  box.value = "Get me ready for Quiz 3"; const slow = St.autoPreview(d);
  box.value = "explain week 4"; await St.autoPreview(d); await slow;
  out.line = strip(St.readingLineHTML());
""")
    assert out["line"].startswith("Reading week 4")
