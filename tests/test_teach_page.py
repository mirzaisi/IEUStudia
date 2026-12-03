"""4.3.0 in node: Teach me this (teach.js) and the cheatsheet's Stressed first (cheatsheet.js). An item's words go with
their formulas as TeX and their lecture moments as references, without the sheet's own bits; the dialog shows what it
reads and what that costs before anything is sent, and Teach me starts the chat with the reasoning level picked and
opens it; the stressed topics move first and keep their order."""

import json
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
const el = () => ({ innerHTML: "", style: {}, dataset: {}, classList: { toggle() {}, add() {}, remove() {}, contains: () => false }, scrollTo() {},
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, remove() {}, focus() {}, contains: () => false });
const els = { "#top": el(), "#view": el(), "#overlay": el(), "#toasts": { appendChild() {} } };
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat" : k === "hidden" ? false
  : k === "createElement" ? () => el() : k === "querySelector" ? (s) => (s in els ? els[s] : stub())
  : k === "getElementById" ? (id) => els["#" + id] || null : k === "querySelectorAll" ? () => []
  : k === "addEventListener" ? () => {} : stub() });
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
    assert "~2.4k tokens it reads" in d and "~2.5k tokens it writes" in d and "Nothing is sent until you press Teach me" in d
    assert out["before"] == ["preview"]                                # nothing started before Teach me
    assert out["calls"][1] == ["start", {"chat_id": "c1", "text": "Ohm's law $v=iR$ [L2 P1 06:40]"}, "", "Ohm's law"]
    assert out["opened"] == ["tc1"]
    assert "Nothing in your course material matched it" in out["nothing"]
    assert out["off"] == 2                                             # AI off: not even a preview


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
