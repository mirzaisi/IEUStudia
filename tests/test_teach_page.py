"""4.3.0 in node: Teach me this (teach.js) and the cheatsheet's Stressed first (cheatsheet.js). An item's words go with
their formulas as TeX and their lecture moments as references, without the sheet's own bits; the dialog shows what it
reads and what that costs before anything is sent, and Teach me starts the chat with the reasoning level picked and
opens it; the stressed topics move first and keep their order."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

HARNESS = r"""
const web = %(web)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
const el = () => { const cls = new Set(), attrs = {}; return { innerHTML: "", style: {}, dataset: {}, hidden: false, offsetWidth: 0,
  classList: { toggle(c, on) { (on === undefined ? !cls.has(c) : on) ? cls.add(c) : cls.delete(c); }, add(c) { cls.add(c); }, remove(c) { cls.delete(c); }, contains: () => false, has: (c) => cls.has(c) },
  // (attributes; "title" is the property, as in a real element)
  setAttribute(k, v) { if (k === "title") this.title = String(v); else attrs[k] = String(v); },
  removeAttribute(k) { if (k === "title") delete this.title; else delete attrs[k]; },
  getAttribute(k) { return k === "title" ? (this.title === undefined ? null : this.title) : (k in attrs ? attrs[k] : null); },
  scrollTo() {}, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, remove() {}, focus() {}, contains(x) { return x === this; },
  closest: () => null }; };
const els = { "#top": el(), "#view": el(), "#overlay": el(), "#toasts": { appendChild() {} } };
// the document's listeners (teach.js: mouseup, mouseover…), the elements made (its button), the selection
const listeners = {}, created = [];
let selection = null;
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat" : k === "hidden" ? false
  : k === "createElement" ? () => { const e = el(); created.push(e); return e; }
  : k === "querySelector" ? (s) => (s === ".backdrop" ? (els["#overlay"].innerHTML ? {} : null) : s in els ? els[s] : stub())
  : k === "getElementById" ? (id) => els["#" + id] || null : k === "querySelectorAll" ? () => []
  : k === "addEventListener" ? (type, f) => { (listeners[type] = listeners[type] || []).push(f); }
  : k === "getSelection" ? () => selection : k === "activeElement" ? globalThis.__active || null : stub() });
globalThis.innerWidth = 1200;
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.location = { search: "", hash: "", href: "" };
globalThis.CSS = { escape: (s) => s };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.requestAnimationFrame = (f) => f();
const later = setTimeout;
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;
for (const f of ["i18n.js", "match.js", "icons.js", "app.js", "effort.js", "course.js", "plans.js", "studypack.js", "cheatsheet.js"]) require(web + "/" + f);
globalThis.katex = require(web + "/vendor/katex/katex.min.js");
require(web + "/math.js");
require(web + "/teach.js");
const St = globalThis.Studia, S = St.S, A = St.A;
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const plain = (h) => String(h).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();

// a small DOM (elements and text) with what teach.js asks of an item: a copy, its parts by class or tag, removing one
const VOID = new Set(["br", "img", "hr", "input"]);
const decode = (s) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
function node(type, name, extra) {
  const n = { nodeType: type, nodeName: name, childNodes: [], parentNode: null, ...extra,
    append(c) { c.parentNode = this; this.childNodes.push(c); return c; },
    remove() { const s = this.parentNode.childNodes; s.splice(s.indexOf(this), 1); this.parentNode = null; },
    get textContent() { return this.nodeType === 3 ? this.nodeValue : this.childNodes.map((c) => c.textContent).join(""); },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll(sel) { const out = []; const walk = (x) => x.childNodes.forEach((c) => { if (is(c, sel)) out.push(c); walk(c); }); walk(this); return out; },
    matches(sel) { return is(this, sel); },
    cloneNode() { const c = node(this.nodeType, this.nodeName, { nodeValue: this.nodeValue, attrs: this.attrs, tag: this.tag,
      getAttribute: this.getAttribute, classList: this.classList }); this.childNodes.forEach((x) => c.append(x.cloneNode())); return c; } };
  return n;
}
function elem(tag, attrs) {
  return node(1, /^(math|semantics|mrow|mi|mo|mn|msub|msup|annotation|mfrac|mtext)$/.test(tag) ? tag : tag.toUpperCase(),
    { attrs, tag, getAttribute: (k) => (k in attrs ? attrs[k] : null), classList: { contains: (c) => (attrs.class || "").split(/\s+/).includes(c) } });
}
const is = (n, sel) => n.nodeType === 1 && sel.split(",").map((s) => s.trim()).some((s) => (s[0] === "." ? n.classList.contains(s.slice(1)) : n.tag === s));
function parse(html) {
  const root = node(11, "#document-fragment");
  let cur = root;
  for (const m of html.matchAll(/<(\/?)([a-zA-Z][\w:-]*)((?:\s+[\w:-]+(?:=(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|([^<]+)/g)) {
    if (m[5] != null) { cur.append(node(3, "#text", { nodeValue: decode(m[5]) })); continue; }
    if (m[1]) { cur = cur.parentNode || root; continue; }
    const attrs = {};
    for (const a of m[3].matchAll(/([\w:-]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g)) attrs[a[1]] = decode(a[2] ?? a[3] ?? a[4] ?? "");
    const e = cur.append(elem(m[2], attrs));
    if (!m[4] && !VOID.has(m[2].toLowerCase())) cur = e;
  }
  return root;
}
const out = {};
(async () => {
  S.mode = "app"; S.view = { name: "home" }; S.boot = {}; S.courses = []; S.system.ai = { available: true, provider: "claude" };
  S.settings = { ...(S.settings || {}), ai_model: "sonnet" };
%(body)s
  process.stdout.write(JSON.stringify(out), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run(tmp_path, body):
    script = tmp_path / "teach.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@node
def test_an_items_words_keep_their_formulas_and_moments_but_not_the_sheets_own_bits(tmp_path):
    out = run(tmp_path, r"""
  const answer = parse(LSRender.md("- Ohm's law $v=iR$ links them [L2 P1 06:40]", { cites: true }));
  out.li = St.teach.textOf(answer.querySelector("li"));
  const sheet = parse('<section class="cs-topic cs-stressed" id="t3"><div class="cs-keep"><h2><span class="n">3</span>Basic laws<span class="cs-star">★</span></h2>'
    + '<div class="cs-src"><span class="cs-src-k">Taught in</span> <button class="cs-ref" data-act="pr-page" data-cite="Week01.pdf p.3">Week01 p.3</button></div>'
    + '<div class="cs-e cs-rule"><div class="cs-h"><i class="cs-k">Rule</i><b class="cs-n">KVL</b></div><div class="cs-tex">' + StudiaMath.html({ tex: "\\sum v_m = 0", display: true }) + '</div></div></div></section>');
  out.h2 = St.teach.textOf(sheet.querySelector("h2"));
  out.entry = St.teach.textOf(sheet.querySelector(".cs-e"));
""")
    assert out["li"] == "Ohm's law $v=iR$ links them [L2 P1 06:40]"
    assert out["h2"] == "Basic laws"                                   # no number, no star
    assert out["entry"].replace("\n", " ") == "KVL $$\\sum v_m = 0$$"          # (its kind's label left out)


@node
def test_the_dialog_says_what_it_reads_and_costs_and_sends_nothing_until_teach_me(tmp_path):
    out = run(tmp_path, r"""
  const calls = [];
  St.mocks.teach_preview = (spec) => { calls.push(["preview", spec]); return { ok: true, how: "refs", tokens: 2400, output: 2500, pictures: 1, days: 1,
    sources: [{ kind: "page", label: "Week01.pdf, pages 2–4", picture: true }, { kind: "lecture", label: "Lecture of Tue 20 Oct, part 1, 04:40–08:40" }] }; };
  St.mocks.teach_start = (spec, model, level, title) => { calls.push(["start", spec, level, title]); return { ok: true, chat: { id: "tc1" }, seq: 2, user_seq: 1 }; };
  const opened = []; A["chat-open"] = (b) => opened.push(b.dataset.id);
  const spec = { chat_id: "c1", text: "Ohm's law $v=iR$ [L2 P1 06:40]" };
  await St.teach.open({ spec, title: "Ohm's law" }); await tick();
  out.dialog = plain(els["#overlay"].innerHTML);
  out.before = calls.map((c) => c[0]);
  await A["teach-go"](null); await tick();
  out.calls = calls; out.opened = opened;
  St.mocks.teach_preview = () => ({ ok: true, how: "", tokens: 900, output: 2500, pictures: 0, days: 0, sources: [] });
  await St.teach.open({ spec: { plan_id: "p1", text: "zzzz" }, title: "zzzz" }); await tick();
  out.nothing = plain(els["#overlay"].innerHTML);
  S.system.ai = { available: false };
  await St.teach.open({ spec, title: "x" }); await tick();
  out.off = calls.length;
""")
    d = out["dialog"]
    assert "Teach me this" in d and "Ohm's law" in d and "What it reads" in d
    assert "Week01.pdf, pages 2–4 · with its picture" in d and "Lecture of Tue 20 Oct, part 1, 04:40–08:40" in d
    assert "≈4 pages to read ≈4 pages to write" in d and "token" not in d and "Nothing is sent until you press Teach me" in d
    assert out["before"] == ["preview"]                                # nothing started before Teach me
    assert out["calls"][1] == ["start", {"chat_id": "c1", "text": "Ohm's law $v=iR$ [L2 P1 06:40]"}, "", "Ohm's law"]
    assert out["opened"] == ["tc1"]
    assert "Not in your course material: taught from general knowledge." in out["nothing"]   # (5.0: shorter)
    assert out["off"] == 2                                             # AI off: not even a preview


LONG_TIP = "A small chat teaches this from zero, from only the pages and lecture minutes it points to"
EVENTS = r"""
  // timers run when the test says (the mouseup's onSelect after the click, the pointer's rest on an item)
  const timers = []; let seq = 0;
  globalThis.setTimeout = (f, ms) => { const id = ++seq; timers.push({ id, f }); return id; };
  globalThis.clearTimeout = (id) => { const i = timers.findIndex((x) => x.id === id); if (i >= 0) timers.splice(i, 1); };
  const runTimers = () => { while (timers.length) timers.shift().f(); };
  const fire = (type, e) => (listeners[type] || []).forEach((f) => f(e));
  const popNow = () => created.find((e) => e.className === "teach-pop");
  const box = (b) => ({ left: parseFloat(b.style.left), top: parseFloat(b.style.top), right: parseFloat(b.style.left) + (b.classList.has("dot") ? 22 : 130),
    bottom: parseFloat(b.style.top) + (b.classList.has("dot") ? 22 : 26) });
  S.view = { name: "chat" }; S.chat.id = "c1"; S.chat.draft = null;
"""


@node
def test_the_button_does_not_come_back_over_the_dialog_it_opened(tmp_path):
    """Review teach-2: pressing the button under a selection opens the dialog; the mouseup's late onSelect (with the
    words still selected) must not show the button again over it, nor any later mouseup or pointer while it is open."""
    out = run(tmp_path, EVENTS + r"""
  St.mocks.teach_preview = () => ({ ok: true, how: "refs", tokens: 2400, output: 2500, pictures: 0, days: 1, sources: [] });
  const holder = { nodeType: 1, closest: (s) => (s.includes(".msg.ai") ? {} : null), parentNode: null };
  const txt = { nodeType: 3, nodeValue: "Ohm's law links voltage and current", parentNode: holder, parentElement: holder };
  const frag = { nodeType: 11, nodeName: "#document-fragment", childNodes: [txt] };
  selection = { isCollapsed: false, rangeCount: 1, toString: () => txt.nodeValue,
    getRangeAt: () => ({ commonAncestorContainer: txt, startContainer: txt, endContainer: txt, cloneContents: () => frag,
      getBoundingClientRect: () => ({ left: 100, bottom: 200 }) }) };
  fire("mouseup", { target: holder }); runTimers();
  const pop = popNow();
  out.shown = !!pop && !pop.hidden; out.pill = !pop.classList.has("dot"); out.at = [pop.style.left, pop.style.top];
  out.tips = [pop.getAttribute("title"), pop.getAttribute("aria-description")];
  fire("mouseup", { target: pop });                          // pressing it: its mouseup, then the click…
  const opening = A["teach-pop"]();
  runTimers();                                                // …then the mouseup's onSelect, the words still selected
  await opening; await tick(); runTimers();
  out.dialog = /Teach me/.test(els["#overlay"].innerHTML);
  out.hidden = pop.hidden;
  fire("mouseup", { target: holder }); runTimers();           // a click in the dialog
  fire("keyup", { target: holder, shiftKey: true, key: "ArrowRight" });
  fire("mouseover", { target: holder }); runTimers();
  out.still = pop.hidden;
  els["#overlay"].innerHTML = "";                              // closed: the words still selected show it again
  fire("mouseup", { target: holder }); runTimers();
  out.after = !pop.hidden;
""")
    assert out["shown"] and out["pill"] and out["at"] == ["100px", "206px"]   # under the selection, with its words
    assert out["tips"] == [LONG_TIP, None]                                  # its tooltip: the long sentence
    assert out["dialog"] and out["hidden"] and out["still"]
    assert out["after"]


def test_the_button_is_drawn_under_a_dialogs_backdrop():
    """Review teach-2: even if it showed, a dialog's backdrop (and the dialog) would be over it."""
    z = lambda css, sel: int(re.search(re.escape(sel) + r"\s*\{[^}]*?z-index:\s*(\d+)", css).group(1))  # noqa: E731
    assert z((WEB / "teach.css").read_text(encoding="utf-8"), ".teach-pop") < z((WEB / "styles.css").read_text(encoding="utf-8"), ".backdrop")


@node
def test_the_pointing_button_waits_and_sits_beside_the_item_not_over_its_words(tmp_path):
    """Review teach-6: the button for the item the pointer is on shows only once the pointer rests there, small and
    outside the item (beside its first line; above its right end when the window has no room beside it), stays while
    the pointer goes to it, goes when the pointer leaves, and never shows while a dialog is open."""
    out = run(tmp_path, EVENTS + r"""
  const answer = parse(LSRender.md("- Ohm's law $v=iR$ links them [L2 P1 06:40]\n- KVL: the voltages round a loop add up to zero", { cites: true }));
  const [li1, li2] = answer.querySelectorAll("li");
  const item = (li, rect) => { li.closest = (s) => (s.includes(".msg.ai .md li") ? li : s.includes(".msg.ai") ? {} : null); li.getBoundingClientRect = () => rect; return li; };
  out.r1 = { left: 300, right: 820, top: 300, bottom: 340 }; out.r2 = { left: 300, right: 1185, top: 400, bottom: 440 };
  item(li1, out.r1); item(li2, out.r2);
  const away = { closest: () => null };
  fire("mouseover", { target: li1 });
  out.atOnce = !!popNow() && !popNow().hidden;                  // not while the pointer passes over it
  runTimers();
  const pop = popNow();
  out.dot = pop.classList.has("dot"); out.b1 = box(pop); out.label = pop.dataset.tip;
  out.tips = [pop.getAttribute("title"), pop.getAttribute("aria-description")];
  fire("mouseover", { target: away });                         // on its way to the button…
  out.waits = !pop.hidden;
  fire("mouseover", { target: pop }); runTimers();             // …reached: it stays
  out.stays = !pop.hidden;
  fire("mouseover", { target: li2 }); runTimers();             // an item at the window's right edge
  out.b2 = box(pop); out.moved = !pop.hidden;
  fire("mouseover", { target: away }); runTimers();
  out.gone = pop.hidden;
  els["#overlay"].innerHTML = '<div class="backdrop"></div>';  // a dialog is open
  fire("mouseover", { target: li1 }); runTimers();
  out.underDialog = pop.hidden;
""")
    assert out["atOnce"] is False and out["dot"] and out["label"] == "Teach me this"
    # review frontend-1: only its own label on hover, no native tooltip with another text; the long sentence is read out
    assert out["tips"] == [None, LONG_TIP]
    overlaps = lambda a, b: a["left"] < b["right"] and b["left"] < a["right"] and a["top"] < b["bottom"] and b["top"] < a["bottom"]  # noqa: E731
    assert not overlaps(out["b1"], out["r1"]) and out["b1"]["left"] > out["r1"]["right"] and out["b1"]["top"] >= out["r1"]["top"]
    assert out["waits"] and out["stays"]
    assert out["moved"] and not overlaps(out["b2"], out["r2"]) and out["b2"]["bottom"] <= out["r2"]["top"]
    assert out["b2"]["right"] <= 1200 - 8
    assert out["gone"] and out["underDialog"]


@node
def test_stressed_first_moves_the_starred_topics_up_and_keeps_their_order(tmp_path):
    out = run(tmp_path, r"""
  const sec = (id, star) => `<section class="cs-topic${star ? " cs-stressed" : ""}" id="${id}"><h2>${id}</h2></section>`;
  const doc = '<header class="cs-head"></header><div class="cs-cols">' + sec("t1") + sec("t2", 1) + sec("t3") + sec("t4", 1) + "</div>";
  out.order = [...St.sheetStressedFirst(doc).matchAll(/id="(t\d)"/g)].map((m) => m[1]);
  out.same = St.sheetStressedFirst("<p>no columns</p>");
""")
    assert out["order"] == ["t2", "t4", "t1", "t3"]
    assert out["same"] == "<p>no columns</p>"


@node
def test_ask_about_this_sits_beside_teach_me_this_and_quotes_the_words_in_this_chat(tmp_path):
    """The owner: words picked in an answer get "Ask about this" next to Teach me this. It puts them above this
    chat's question box as a quote, with their formatting (Markdown, math.js), and the box gets the focus. Tab reaches
    the two buttons, Escape puts them away. Not where there is no question box (a cheatsheet, a chat without AI)."""
    out = run(tmp_path, EVENTS + r"""
  const quoted = []; let canAsk = true;
  St.chatCanAsk = () => canAsk; St.chatQuote = (md) => { quoted.push(md); return true; };
  const holder = { nodeType: 1, closest: (s) => (s.includes(".msg.ai") ? {} : null), parentNode: null };
  const frag = parse("Ohm's <b>law</b> links voltage and current");
  let cleared = 0;
  const select = () => { selection = { isCollapsed: false, rangeCount: 1, toString: () => "Ohm's law links voltage and current",
    removeAllRanges() { cleared++; },
    getRangeAt: () => ({ commonAncestorContainer: holder, startContainer: holder, endContainer: holder, cloneContents: () => frag,
      getBoundingClientRect: () => ({ left: 100, bottom: 200 }) }) }; };
  select();
  fire("mouseup", { target: holder }); runTimers();
  const pop = popNow(), askB = created.find((e) => e.className === "teach-pop ask-pop");
  out.shown = [!pop.hidden, !!askB && !askB.hidden];
  out.ask = askB && { label: askB.innerHTML.replace(/<[^>]*>/g, ""), title: askB.title, act: askB.dataset.act, left: askB.style.left, top: askB.style.top };
  out.teach = [pop.style.left, pop.style.top];
  // the keyboard: Tab goes to Teach me this (the page's order: Ask about this after it); Escape puts both away
  let focused = null; pop.focus = () => { focused = "teach"; globalThis.__active = pop; };
  let stopped = false;
  fire("keydown", { key: "Tab", shiftKey: false, target: holder, preventDefault() { stopped = true; } });
  out.tab = [focused, stopped];
  fire("keydown", { key: "Escape", target: pop, preventDefault() {} });
  out.escape = [pop.hidden, askB.hidden];
  globalThis.__active = null;
  select(); fire("mouseup", { target: holder }); runTimers();
  A["chat-ask"]();
  out.quoted = quoted; out.cleared = cleared; out.after = [pop.hidden, askB.hidden];
  canAsk = false;                                                  // no question box: Teach me this only
  select(); fire("mouseup", { target: holder }); runTimers();
  out.noBox = [!pop.hidden, askB.hidden];
  canAsk = true; S.view = { name: "plan", planId: "p1" };          // a cheatsheet: no chat to ask in
  const sheet = { nodeType: 1, closest: (s) => (s.includes("#cs-doc") ? {} : null), parentNode: null };
  holder.closest = sheet.closest;
  select(); fire("mouseup", { target: holder }); runTimers();
  out.sheet = [!pop.hidden, askB.hidden];
""")
    assert out["shown"] == [True, True]
    a = out["ask"]
    assert a["label"] == "Ask about this" and a["act"] == "chat-ask"
    assert a["title"] == "Quote this above the question box and ask about it in this chat"
    assert out["teach"] == ["100px", "206px"] and a["top"] == "206px" and a["left"] == "236px"     # right after it
    assert out["tab"] == ["teach", True] and out["escape"] == [True, True]
    assert out["quoted"] == ["Ohm's **law** links voltage and current"]          # its formatting kept
    assert out["cleared"] == 1 and out["after"] == [True, True]
    assert out["noBox"] == [True, True] and out["sheet"] == [True, True]


@node
def test_the_buttons_under_selected_words_move_with_them_when_the_chat_scrolls(tmp_path):
    """Review: every scroll put the buttons away, and a chat following an answer being written scrolls with each new
    piece: words picked above it lost Teach me this and Ask about this before they could be pressed. Now the buttons
    move with the words while they are selected and in view, and go once the words leave the list's view or are no
    longer selected; an item's own button still goes. Escape gives the focus back to where Tab took it from."""
    out = run(tmp_path, EVENTS + r"""
  St.chatCanAsk = () => true; St.chatQuote = () => true;
  const holder = { nodeType: 1, closest: (s) => (s.includes(".msg.ai") ? {} : null), parentNode: null };
  const frag = parse("Ohm's law links voltage and current");
  let rect = { left: 100, right: 300, top: 180, bottom: 200 };
  selection = { isCollapsed: false, rangeCount: 1, toString: () => "Ohm's law links voltage and current", removeAllRanges() {},
    getRangeAt: () => ({ commonAncestorContainer: holder, startContainer: holder, endContainer: holder, cloneContents: () => frag,
      getBoundingClientRect: () => rect }) };
  const list = { getBoundingClientRect: () => ({ top: 60, bottom: 700 }), contains: (x) => x === holder };
  fire("mouseup", { target: holder }); runTimers();
  const pop = popNow(), askB = created.find((e) => e.className === "teach-pop ask-pop");
  rect = { left: 100, right: 300, top: 120, bottom: 140 };            // the list scrolled 60 px (an answer being written)
  fire("scroll", { target: list });
  out.moved = [!pop.hidden, !askB.hidden, pop.style.top, askB.style.top];
  rect = { left: 100, right: 300, top: 20, bottom: 40 };              // above the list's view
  fire("scroll", { target: list });
  out.gone = [pop.hidden, askB.hidden];
  rect = { left: 100, right: 300, top: 180, bottom: 200 };
  fire("mouseup", { target: holder }); runTimers();
  selection.isCollapsed = true;                                       // the words are no longer selected
  fire("scroll", { target: list });
  out.unselected = pop.hidden;
  // Escape: the focus goes back to where Tab took it from
  selection.isCollapsed = false;
  fire("mouseup", { target: holder }); runTimers();
  const before = { focus() { out.back = true; globalThis.__active = before; } };
  globalThis.__active = before; pop.focus = () => { globalThis.__active = pop; };
  fire("keydown", { key: "Tab", shiftKey: false, target: holder, preventDefault() {} });
  fire("keydown", { key: "Escape", target: pop, preventDefault() {} });
  out.escape = [pop.hidden, globalThis.__active === before];
  // an item's round button still goes with a scroll
  selection = null;
  const answer = parse(LSRender.md("- Ohm's law $v=iR$ links them", { cites: true }));
  const li = answer.querySelector("li");
  li.closest = (s) => (s.includes(".msg.ai .md li") ? li : s.includes(".msg.ai") ? {} : null);
  li.getBoundingClientRect = () => ({ left: 300, right: 820, top: 300, bottom: 340 });
  fire("mouseover", { target: li }); runTimers();
  out.dot = !pop.hidden && pop.classList.has("dot");
  fire("scroll", { target: list });
  out.dotGone = pop.hidden;
""")
    assert out["moved"] == [True, True, "146px", "146px"]
    assert out["gone"] == [True, True]
    assert out["unselected"] is True
    assert out["escape"] == [True, True] and out.get("back") is True
    assert out["dot"] is True and out["dotGone"] is True
