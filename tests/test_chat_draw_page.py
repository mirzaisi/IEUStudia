"""Drawings in chat answers (chatdraw.js with app.js, in node): an AI answer's ```svg or ```html block is drawn in a
sandboxed frame once it is closed (a line while it is still being written, code when the answer stopped in it), with
Show code / Show drawing, Copy code and Open larger, only where the window keeps drawings off the network (S.boot.draw;
elsewhere a line says it can't be shown here), and a drawing too big to draw offers to ask for a simpler one (5.1.0);
the frame is sandboxed (allow-scripts only) and its document starts with a CSP that loads nothing from anywhere; the
AI's code is read inertly and can't end that early; the page takes only a number from that very frame for its height,
and not in a flood; an answer drawn again keeps its frame; copying gives the fenced code."""

import json
import re
import shutil
import subprocess
from html import unescape
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
SVG = ('<svg viewBox="0 0 100 40" xmlns="http://www.w3.org/2000/svg"><rect x="5" y="5" width="30" height="20"/>'
       '<text x="50" y="20">R1 &amp; "R2"</text></svg>')

HARNESS = r"""
const web = %(web)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
let frames = [];                                         // what document.querySelectorAll("iframe.cd-frame") finds
const els = {};                                          // the page's elements a test reads (by selector)
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat"
  : k === "querySelector" ? (s) => els[s] || stub()
  : k === "querySelectorAll" ? (s) => (s === "iframe.cd-frame" ? frames : [])
  : k === "addEventListener" ? () => {} : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;
for (const f of ["i18n.js", "icons.js", "app.js", "chatactions.js", "chatdraw.js"]) require(web + "/" + f);
globalThis.katex = require(web + "/vendor/katex/katex.min.js");
require(web + "/math.js");
const St = globalThis.Studia, D = St.draw, A = St.A;
St.S.boot = { draw: true };                              // the window's guards are in (app.py; get_bootstrap's "draw")
const SVG = %(svg)s;
const answer = (lang, code, closed = true, after = "") => "Here is the circuit:\n\n```" + lang + "\n" + code + (closed ? "\n```\n" : "") + after;
const out = {};
(async () => {
%(body)s
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run(tmp_path, body):
    script = tmp_path / "draw.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "svg": json.dumps(SVG), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def frame_of(html):
    """The drawing frame's attributes (in the HTML the page draws) and its document (srcdoc, unescaped)."""
    m = re.search(r'<iframe class="cd-frame"([^>]*)>', html)
    assert m, html
    attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
    return attrs, unescape(attrs.get("srcdoc", ""))


@node
def test_a_closed_svg_block_is_drawn_in_a_sandboxed_frame_and_its_code_is_kept(tmp_path):
    out = run(tmp_path, """
  out.html = St.mdToHtml(answer("svg", SVG), { cites: true, draw: true });
  out.user = St.mdToHtml(answer("svg", SVG), { cites: true, user: true });           // a question: never drawn
  out.notes = St.mdToHtml(answer("html", "<b>x</b>"), { cites: true });              // notes and the like: code
  out.other = St.mdToHtml(answer("python", "print(1)"), { draw: true });
""")
    html = out["html"]
    assert html.count("<iframe") == 1 and 'class="chat-draw"' in html and 'data-lang="svg"' in html
    attrs, doc = frame_of(html)
    assert attrs["sandbox"] == "allow-scripts"                 # nothing else: no same-origin, top navigation, popups…
    for bad in ("allow-same-origin", "allow-top-navigation", "allow-popups", "allow-forms", "allow-modals",
                "allow-downloads"):
        assert bad not in html
    assert attrs["referrerpolicy"] == "no-referrer" and "src" not in attrs
    assert SVG in doc                                          # the AI's code, as written, inside the template
    # the code under the drawing (Show code), escaped: the page never gets the AI's markup as its own
    assert "<svg viewBox=\"0 0 100" not in html.replace(attrs["srcdoc"], "") and "R1 &amp;amp; &quot;R2&quot;&lt;/text&gt;" in html
    assert '<pre class="cd-code"><code>&lt;svg viewBox=' in html
    for name in ("Show code", "Copy code", "Open larger", "Drawing"):
        assert name in html
    assert "<iframe" not in out["user"] and "<iframe" not in out["notes"] and "<iframe" not in out["other"]
    assert "<pre><code>&lt;svg" in out["user"] and "<pre><code>&lt;b&gt;" in out["notes"]


@node
def test_without_the_window_s_guards_a_drawing_is_a_line_with_its_code_behind_show_code(tmp_path):
    """Linux, or a guard that could not be hooked in (S.boot.draw not true): a drawing would be able to navigate its
    frame to the web, so it is never drawn. 5.1.0 (D3): not a wall of its code either, but a line that says a drawing
    is here and can't be shown on this PC, its code only behind Show code (Hide code puts it away); one still being
    written shows the short line as anywhere."""
    out = run(tmp_path, """
  for (const boot of [null, {}, { draw: false }, { draw: "yes" }]) {
    St.S.boot = boot;
    (out.off = out.off || []).push(St.mdToHtml(answer("svg", SVG), { cites: true, draw: true }));
    (out.wait = out.wait || []).push(St.mdToHtml(answer("html", "<div>", false), { cites: true, streaming: true, draw: true }));
  }
  St.S.boot = {};
  const key = /data-key="([^"]+)"/.exec(out.off[0])[1];
  const classes = new Set(["chat-draw", "no-draw"]);
  const box = { classList: { contains: (c) => classes.has(c), toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)) } };
  const btn = { dataset: { key }, closest: () => box, innerHTML: "", attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
  A["draw-code"](btn);
  out.shown = { cls: classes.has("show-code"), label: btn.innerHTML, again: St.mdToHtml(answer("svg", SVG), { draw: true }) };
  A["draw-code"](btn);
  out.hidden = { cls: classes.has("show-code"), label: btn.innerHTML };
  St.S.boot = { draw: true };
  out.on = St.mdToHtml(answer("svg", SVG), { cites: true, draw: true });
""")
    for html in out["off"]:
        assert "<iframe" not in html and 'class="chat-draw no-draw"' in html
        assert "A drawing is here, but it can&#39;t be shown on this PC." in html or \
            "A drawing is here, but it can't be shown on this PC." in html
        assert 'data-act="draw-code"' in html and "Show code" in html
        # its code is in the page, hidden (Copy as Markdown of a selection gives it), never as a bare code block
        assert '<pre class="cd-code"><code>&lt;svg viewBox=' in html and "<pre><code>" not in html
    for html in out["wait"]:
        assert "chat-draw-wait" in html and "<pre><code>" not in html
    assert out["shown"]["cls"] is True and "Hide code" in out["shown"]["label"]
    assert 'class="chat-draw no-draw show-code"' in out["shown"]["again"]           # kept when drawn again
    assert out["hidden"]["cls"] is False and "Show code" in out["hidden"]["label"]
    assert "<iframe" in out["on"] and "no-draw" not in out["on"]


@node
def test_its_document_starts_with_a_csp_that_loads_nothing_and_cleans_the_code_before_it_runs(tmp_path):
    out = run(tmp_path, """
  const code = '<meta http-equiv="refresh" content="0;url=https://example.com/">\\n<base href="https://example.com/">' +
    '<link rel="stylesheet" href="https://example.com/x.css"><p>hi</p></template><script>alert(1)</script><TEMPLATE>';
  out.doc = D.doc("html", code);
  out.csp = D.CSP;
""")
    doc, csp = out["doc"], out["csp"]
    head = doc[:doc.index("</head>")]
    # the first element of the frame's document is its CSP
    assert re.match(r'<!DOCTYPE html><html(?: class="themable(?: dark)?")?><head><meta http-equiv="Content-Security-Policy" content="([^"]+)">', doc)
    assert f'content="{csp}"' in head
    rules = dict((r.split(" ", 1) + [""])[:2] for r in (x.strip() for x in csp.split(";")) if r)
    assert rules["default-src"] == "'none'" and rules["script-src"] == "'unsafe-inline'"
    assert rules["style-src"] == "'unsafe-inline'" and rules["img-src"] == "data: blob:" and rules["font-src"] == "data:"
    for d in ("connect-src", "frame-src", "child-src", "worker-src", "object-src", "form-action", "base-uri"):
        assert rules[d] == "'none'", d
    assert "http" not in csp and "*" not in csp and "self" not in csp
    # the AI's code sits in a template (read, not run) and can't close it early: its "</template" is text
    body = doc[doc.index('<template id="studia-drawing">'):]
    assert body.count("</template>") == 1 and "&lt;/template><script>alert(1)" in body and "&lt;TEMPLATE>" in body
    assert body.index("</template>") < body.index("<script>(function(){")
    # what the frame's own script does before the code is put in the page: WebRTC gone, then refresh, base, link and
    # speculation rules taken out; it posts its height as a bare number
    run_js = doc[doc.index("<script>(function(){"):]
    assert "RTCPeerConnection" in run_js and run_js.index("RTCPeerConnection") < run_js.index("appendChild(f)")
    assert "meta[http-equiv],base,link,script[type=\\\"speculationrules\\\" i]" in run_js or \
        'meta[http-equiv],base,link,script[type="speculationrules" i]' in run_js
    assert run_js.index("e.remove()") < run_js.index("appendChild(f)")
    assert "parent.postMessage(h,'*')" in run_js and "postMessage(" not in run_js.replace("parent.postMessage(h,'*')", "")


@node
def test_a_full_page_keeps_its_body_s_attributes_an_svg_scales_and_the_height_doesn_t_run_away(tmp_path):
    """What a real drawing needs (checked in WebView2, see app.py): a full page's <body onload> still runs (a template
    drops the body tag: it goes in as a div and its attributes move onto the frame's body); an <svg> with a width and a
    height but no viewBox gets one, so it scales to a narrow chat; a page made to fill its window (height:100%,
    min-height:100vh) is as tall as what is on it, and a height that keeps growing by a small step stops."""
    out = run(tmp_path, """
  const page = '<html><head><script>function init(){}</script></head><body onload="init()" class="dark" style="margin:0"><p>x</p></body></html>';
  out.doc = D.doc("html", page);
  out.inert = D.inert('<BODY\tonload="a()"><p>x</p></body><body id="second">');
  out.nobody = D.inert('<bodyguard>x</bodyguard><svg width="900" height="300"></svg>');
  out.big = D.doc("svg", SVG, true);
""")
    doc = out["doc"]
    tpl = doc[doc.index('<template id="studia-drawing">'):doc.index("</template>")]
    assert '<div data-studia-body onload="init()" class="dark" style="margin:0">' in tpl and "<body" not in tpl
    assert out["inert"] == '<div data-studia-body\tonload="a()"><p>x</p></body><body id="second">'   # the first only
    assert out["nobody"].startswith("<bodyguard>")
    run_js = doc[doc.index("<script>(function(){"):]
    assert "querySelector('[data-studia-body]')" in run_js and "bd.setAttribute(a.name,a.value)" in run_js
    assert run_js.index("data-studia-body") < run_js.index("bd.appendChild(f)")      # before the drawing's code runs
    assert "setAttribute('viewBox','0 0 '+parseFloat(w)+' '+parseFloat(h))" in run_js
    assert run_js.index("viewBox") < run_js.index("bd.appendChild(f)")
    assert "html,body{height:auto!important;min-height:0!important}" in doc
    assert "h-last<=40){if(++ups>4)return;}" in run_js and "innerHeight-d.clientHeight" in run_js
    assert "navigation" not in run_js                 # (no navigate event in a sandboxed frame: the window guards)
    assert '<body class="svg big">' in out["big"] and "body.big.svg>svg{width:100%}" in out["big"]


@node
def test_a_block_still_being_written_is_not_drawn_until_it_is_closed(tmp_path):
    out = run(tmp_path, """
  const partial = answer("html", "<div>\\n<input type=range", false);
  out.streaming = St.mdToHtml(partial, { cites: true, streaming: true, draw: true });
  out.stopped = St.mdToHtml(partial, { cites: true, draw: true });                 // stopped in it: its code
  out.closed1 = St.mdToHtml(answer("html", "<div>x</div>", true, "It shows"), { cites: true, streaming: true, draw: true });
  out.closed2 = St.mdToHtml(answer("html", "<div>x</div>", true, "It shows the gain as you move it."), { cites: true, streaming: true, draw: true });
  out.empty = St.mdToHtml(answer("svg", "   "), { draw: true });
""")
    assert "<iframe" not in out["streaming"] and "chat-draw-wait" in out["streaming"]
    assert "Drawing… it shows here once it is written." in out["streaming"] and "input" not in out["streaming"]
    assert "<iframe" not in out["stopped"] and "<pre><code>&lt;div&gt;\n&lt;input type=range</code></pre>" in out["stopped"]
    # once closed, the frame is the same however many words come after it (drawn again: not a new frame)
    f1, f2 = (re.search(r'<div class="chat-draw".*?</pre></div>', x, re.S).group(0) for x in (out["closed1"], out["closed2"]))
    assert f1 == f2 and "<iframe" in f1
    assert "<iframe" not in out["empty"]


@node
def test_a_drawing_too_big_offers_to_ask_for_a_simpler_one_in_the_same_chat(tmp_path):
    """5.1.0 (D2): a drawing too big to draw (over 200 KB) is no longer a wall of its code with a size in KB: a line
    says it is too large, and a button asks the same chat for a simpler one (sent as the student's next message)."""
    out = run(tmp_path, """
  out.max = D.MAX_CHARS;
  out.big = St.mdToHtml(answer("svg", "<svg>" + "x".repeat(D.MAX_CHARS) + "</svg>"), { draw: true });
  const sent = [];
  A["chat-suggest"] = (el) => sent.push(el.dataset.text);
  A["draw-simpler"]({ dataset: {} });
  out.sent = sent;
""")
    assert out["max"] == 200000
    big = out["big"]
    assert "<iframe" not in big and "This drawing is too large to show. Ask for a simpler one." in big
    assert "KB" not in big and 'data-act="draw-simpler"' in big and "Ask for a simpler drawing" in big
    assert '<div class="chat-draw too-big" data-key="' in big and 'data-lang="svg"' in big
    # its code stays in the page, hidden (chatdraw.css shows a .cd-code only with Show code): Copy as Markdown keeps it
    assert '<pre class="cd-code"><code>&lt;svg&gt;xxx' in big and "draw-code" not in big
    assert out["sent"] == ["Please draw that again more simply, with fewer parts, so it can be shown here."]
    css = (WEB / "chatdraw.css").read_text(encoding="utf-8")
    assert ".md .chat-draw .cd-code { display: none;" in css and ".too-big .cd-code" not in css


@node
def test_the_drawing_s_bar_says_only_drawing(tmp_path):
    """5.1.0 (D1's first step): "Drawing · SVG" and "Drawing · HTML" mean nothing to most students; the bar and Open
    larger say "Drawing"."""
    out = run(tmp_path, """
  out.svg = St.mdToHtml(answer("svg", SVG), { draw: true });
  out.html = St.mdToHtml(answer("html", "<b>x</b>"), { draw: true });
  const key = /data-key="([^"]+)"/.exec(out.svg)[1];
  let shown = "";
  const modal = St.modal; St.modal = (h) => { shown = h; };
  A["draw-big"]({ dataset: { key } });
  St.modal = modal;
  out.big = shown;
""")
    for html in (out["svg"], out["html"]):
        name = re.search(r'<span class="cd-name"[^>]*>(.*?)</span>', html).group(1)
        assert name.endswith(" Drawing") and "SVG" not in name and "HTML" not in name and "·" not in name
    assert "<b>Drawing</b>" in out["big"] and "SVG" not in out["big"].split("<iframe")[0]


@node
def test_show_code_and_show_drawing_switch_in_place_and_are_kept_when_drawn_again(tmp_path):
    out = run(tmp_path, """
  const html = () => St.mdToHtml(answer("svg", SVG), { draw: true });
  const key = /data-key="([^"]+)"/.exec(html())[1];
  const classes = new Set(["chat-draw"]);
  const box = { classList: { contains: (c) => classes.has(c), toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)) } };
  const btn = { dataset: { key }, closest: () => box, innerHTML: "", attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
  A["draw-code"](btn);
  out.on = { cls: classes.has("show-code"), label: btn.innerHTML, pressed: btn.attrs["aria-pressed"], again: html() };
  A["draw-code"](btn);
  out.off = { cls: classes.has("show-code"), label: btn.innerHTML, pressed: btn.attrs["aria-pressed"], again: html() };
  let copied = null;
  const call = St.call; St.call = (name, s) => { copied = [name, s]; return Promise.resolve({ ok: true }); };
  await A["draw-copy"](btn);
  St.call = call;
  out.copied = copied;
  let shown = "";
  const modal = St.modal; St.modal = (h) => { shown = h; };
  A["draw-big"](btn);
  St.modal = modal;
  out.big = shown;
""")
    assert out["on"]["cls"] is True and "Show drawing" in out["on"]["label"] and out["on"]["pressed"] == "true"
    assert 'class="chat-draw show-code"' in out["on"]["again"] and 'aria-pressed="true"' in out["on"]["again"]
    assert out["off"]["cls"] is False and "Show code" in out["off"]["label"] and out["off"]["pressed"] == "false"
    assert 'class="chat-draw"' in out["off"]["again"]
    assert out["copied"] == ["copy_text", SVG]
    big = out["big"]                                         # Open larger: the same drawing, in the same sandbox
    m = re.search(r'<iframe class="cd-big-frame"([^>]*)>', big)
    assert m and 'sandbox="allow-scripts"' in m.group(1) and "Content-Security-Policy" in unescape(m.group(1))
    assert "Close" in big


@node
def test_the_page_takes_only_a_number_from_that_very_frame_for_its_height(tmp_path):
    out = run(tmp_path, """
  const mk = (key) => { const classes = new Set(["chat-draw"]); const box = { getAttribute: (k) => (k === "data-key" ? key : null),
    classList: { contains: (c) => classes.has(c), toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)) }, classes };
    return { contentWindow: { name: key }, style: {}, closest: () => box, box }; };
  const a = mk("dA"), b = mk("dB");
  frames = [a, b];
  const send = (source, data) => D.onMessage({ source, data });
  out.r = [
    send(b.contentWindow, 240.2),                          // b: its own height
    send(a.contentWindow, 5000),                           // a: too tall, the most the chat shows
    send(a.contentWindow, "300"), send(a.contentWindow, { height: 300 }), send(a.contentWindow, NaN),
    send({ name: "elsewhere" }, 120), send(null, 120),     // not one of the drawings' frames
  ];
  out.a = a.style.height; out.b = b.style.height;
  out.heights = Object.fromEntries(D.heights);
  send(a.contentWindow, 10);
  out.small = a.style.height;
  // a drawing posting in a loop: the rest of that second is ignored (a has posted 6 this second, 5 of them numbers)
  const c = mk("dC"); frames = [a, b, c];
  const flood = []; for (let i = 0; i < 30; i++) flood.push(send(c.contentWindow, 100 + i));
  out.flood = { taken: flood.filter(Boolean).length, h: c.style.height };
  out.other = send(b.contentWindow, 300);                  // another frame: not held back by it
""")
    assert out["r"] == [True, True, False, False, False, False, False]
    assert out["b"] == "241px" and out["a"] == "560px"
    assert out["heights"] == {"dB": 241, "dA": 560}
    assert out["small"] == "40px"
    assert out["flood"] == {"taken": 20, "h": "119px"} and out["other"] is True


@node
def test_an_answer_drawn_again_keeps_its_drawing_s_frame_and_changes_the_rest(tmp_path):
    """While an answer streams it is drawn again with every word: the parts with a drawing are changed in place, so the
    frame is the same element (not loaded again); the rest is replaced as before."""
    out = run(tmp_path, r"""
  // a small DOM: enough for morph (elements, text, attributes, replaceWith, appendChild, remove)
  let made = 0;
  function el(name, attrs = {}, kids = []) {
    const e = { nodeType: 1, nodeName: name.toUpperCase(), id: ++made, attrs: { ...attrs }, childNodes: [], parentNode: null,
      get attributes() { return Object.entries(this.attrs).map(([name, value]) => ({ name, value })); },
      getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }, hasAttribute(k) { return k in this.attrs; },
      setAttribute(k, v) { this.attrs[k] = String(v); }, removeAttribute(k) { delete this.attrs[k]; },
      get classList() { const c = (this.attrs.class || "").split(/\s+/); return { contains: (x) => c.includes(x) }; },
      querySelector(sel) { const c = sel.slice(1); const find = (n) => n.childNodes.find((k) => k.nodeType === 1 && (k.classList.contains(c) || find(k))); return find(this) || null; },
      appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.childNodes.push(c); return c; },
      remove() { const p = this.parentNode; if (p) { p.childNodes.splice(p.childNodes.indexOf(this), 1); this.parentNode = null; } },
      replaceWith(n) { const p = this.parentNode; if (n.parentNode) n.remove(); p.childNodes.splice(p.childNodes.indexOf(this), 1, n); n.parentNode = p; this.parentNode = null; } };
    kids.forEach((k) => e.appendChild(k));
    return e;
  }
  const txt = (s) => ({ nodeType: 3, nodeName: "#text", nodeValue: s, parentNode: null,
    remove() { const p = this.parentNode; p.childNodes.splice(p.childNodes.indexOf(this), 1); this.parentNode = null; },
    replaceWith(n) { const p = this.parentNode; if (n.parentNode) n.remove(); p.childNodes.splice(p.childNodes.indexOf(this), 1, n); n.parentNode = p; } });
  const msg = (key, after, foot) => el("div", { class: "msg ai" }, [el("div", { class: "ai-body" }, [
    el("div", { class: "md" }, [el("p", {}, [txt("Here it is:")]), el("div", { class: "chat-draw", "data-key": key }, [el("iframe", { class: "cd-frame" })]),
      ...after.map((s) => el("p", {}, [txt(s)]))]), el("div", { class: "msg-foot" }, [txt(foot)])])]);
  const root = el("div", {}, [msg("dK", ["It shows"], "answering")]);
  const old = root.childNodes[0], frame = old.childNodes[0].childNodes[0].childNodes[1].childNodes[0];
  D.morph(old, msg("dK", ["It shows the gain.", "Move the slider."], "done"));
  const md = root.childNodes[0].childNodes[0].childNodes[0];
  out.same = { msg: root.childNodes[0] === old, frame: md.childNodes[1].childNodes[0] === frame };
  out.text = md.childNodes.slice(2).map((p) => p.childNodes[0].nodeValue);
  out.foot = root.childNodes[0].childNodes[0].childNodes[1].childNodes[0].nodeValue;
  D.morph(root.childNodes[0], msg("dOther", [], "done"));               // a different drawing: a new frame
  out.replaced = root.childNodes[0].childNodes[0].childNodes[0].childNodes[1].childNodes[0] !== frame;
""")
    assert out["same"] == {"msg": True, "frame": True}
    assert out["text"] == ["It shows the gain.", "Move the slider."] and out["foot"] == "done"
    assert out["replaced"] is True


@node
def test_a_drawing_copies_as_its_fenced_code(tmp_path):
    """Copy as Markdown (math.js) of an answer with a drawing gives the ```svg block back, not the buttons' words."""
    out = run(tmp_path, r"""
  function el(tag, attrs = {}, kids = []) {
    const e = { nodeType: 1, nodeName: tag.toUpperCase(), attrs, childNodes: [], parentNode: null,
      getAttribute: (k) => (k in attrs ? attrs[k] : null), classList: { contains: (c) => (attrs.class || "").split(/\s+/).includes(c) },
      get textContent() { return this.childNodes.map((c) => c.textContent).join(""); },
      querySelector(sel) { const c = sel.slice(1); const find = (n) => { for (const k of n.childNodes) { if (k.nodeType === 1 && (k.classList.contains(c))) return k; const f = k.nodeType === 1 && find(k); if (f) return f; } return null; }; return find(this); } };
    kids.forEach((k) => { k.parentNode = e; e.childNodes.push(k); });
    return e;
  }
  const txt = (s) => ({ nodeType: 3, nodeName: "#text", nodeValue: s, textContent: s });
  const code = SVG;
  const draw = el("div", { class: "chat-draw", "data-lang": "svg", "data-key": "s1" }, [
    el("div", { class: "cd-bar" }, [el("span", { class: "cd-name" }, [txt("Drawing")]), el("button", {}, [txt("Show code")]), el("button", {}, [txt("Copy code")])]),
    el("iframe", { class: "cd-frame" }),
    el("pre", { class: "cd-code" }, [el("code", {}, [txt(code + "\n")])])]);
  const md = el("div", { class: "md" }, [el("p", {}, [txt("Here is the circuit:")]), draw, el("p", {}, [txt("Done.")])]);
  out.md = StudiaMath.copyText(md, { markdown: true });
  out.plain = StudiaMath.copyText(md);
""")
    svg = SVG
    assert out["md"] == f"Here is the circuit:\n\n```svg\n{svg}\n```\n\nDone."
    assert out["plain"] == f"Here is the circuit:\n\n{svg}\n\nDone."
    assert "Show code" not in out["md"] and "Copy code" not in out["md"]


@node
def test_a_drawing_too_big_to_draw_copies_as_its_fenced_code_too(tmp_path):
    out = run(tmp_path, r"""
  const html = St.mdToHtml(answer("html", "<p>" + "x".repeat(D.MAX_CHARS) + "</p>", true, "Done."), { draw: true });
  out.lang = /class="chat-draw too-big"[^>]*data-lang="([a-z]+)"/.exec(html)[1];
  function el(tag, attrs = {}, kids = []) {
    const e = { nodeType: 1, nodeName: tag.toUpperCase(), attrs, childNodes: [], parentNode: null,
      getAttribute: (k) => (k in attrs ? attrs[k] : null), classList: { contains: (c) => (attrs.class || "").split(/\s+/).includes(c) },
      get textContent() { return this.childNodes.map((c) => c.textContent).join(""); },
      querySelector(sel) { const c = sel.slice(1); const find = (n) => { for (const k of n.childNodes) { if (k.nodeType === 1 && (k.classList.contains(c))) return k; const f = k.nodeType === 1 && find(k); if (f) return f; } return null; }; return find(this); } };
    kids.forEach((k) => { k.parentNode = e; e.childNodes.push(k); });
    return e;
  }
  const txt = (s) => ({ nodeType: 3, nodeName: "#text", nodeValue: s, textContent: s });
  const draw = el("div", { class: "chat-draw too-big", "data-lang": out.lang, "data-key": "h1" }, [
    el("div", { class: "note-sm chat-draw-big" }, [el("span", {}, [txt("This drawing is too large to show. Ask for a simpler one.")]), el("button", {}, [txt("Ask for a simpler drawing")])]),
    el("pre", { class: "cd-code" }, [el("code", {}, [txt("<p>xx</p>")])])]);
  out.md = StudiaMath.copyText(el("div", { class: "md" }, [draw]), { markdown: true });
""")
    assert out["lang"] == "html" and out["md"] == "```html\n<p>xx</p>\n```"


@node
def test_an_old_answer_with_a_drawing_is_drawn_too(tmp_path):
    """A chat opened again: its answers' drawings are drawn (chatMsgHTML, as the page draws an answer)."""
    out = run(tmp_path, """
  St.S.chat.data = { id: "c1", messages: [{ seq: 1, role: "user", text: "Draw it", status: "done", usage: {} },
    { seq: 2, role: "assistant", text: answer("svg", SVG, true, "Done."), status: "done", usage: {} }] };
  St.S.view = { name: "chat" };
  const node = { outerHTML: "" };
  els["#chat-msgs"] = { querySelector: () => node, scrollHeight: 0, scrollTop: 0, clientHeight: 0 };
  out.drawn = St.renderChatMsg(St.S.chat.data.messages[1]);
  out.html = node.outerHTML;
""")
    assert out["drawn"] is True and '<div class="msg ai" data-seq="2">' in out["html"]
    assert "<iframe" in out["html"] and 'sandbox="allow-scripts"' in out["html"] and "Done." in out["html"]


@node
def test_a_line_with_no_fill_is_not_drawn_as_a_black_shape(tmp_path):
    """30_chat_q1_5: two dashed guides drawn as one <path> with a stroke and no fill came out as a black triangle (SVG
    fills a path black by default). A path, polyline or line with no fill of its own, or from a group around it, gets
    fill="none" (and the text's colour as stroke when it has none); an explicit fill stays, so do an arrowhead in a
    <marker> and a closed shape with neither (meant filled). The frame runs it before the drawing is shown."""
    out = run(tmp_path, """
  // a tiny SVG tree: the attributes paintDefaults reads and sets
  const el = (name, attrs = {}, kids = []) => {
    const e = { nodeType: 1, nodeName: name, attrs: { ...attrs }, kids, parentNode: null,
      hasAttribute: (k) => k in e.attrs, getAttribute: (k) => (k in e.attrs ? e.attrs[k] : null),
      setAttribute: (k, v) => { e.attrs[k] = String(v); } };
    kids.forEach((k) => { k.parentNode = e; });
    return e;
  };
  const guide = el("path", { d: "M10 50 L60 50 L60 90", stroke: "#e67e22", "stroke-dasharray": "4 3" });
  const curve = el("polyline", { points: "0,0 10,5 20,7" });
  const axis = el("line", { x1: 0, y1: 0, x2: 100, y2: 0 });
  const area = el("path", { d: "M0 0 L10 0 L10 10", fill: "#cde" });
  const styled = el("path", { d: "M0 0 L5 5", style: "fill: red; stroke: blue" });
  const inGroup = el("path", { d: "M0 0 L5 5" });
  const group = el("g", { fill: "#888" }, [inGroup]);
  const head = el("path", { d: "M0 0 L10 5 L0 10 z" });
  const marker = el("marker", { id: "arrow" }, [head]);
  const shape = el("path", { d: "M0 0 L10 0 L5 8 Z" });
  const svg = el("svg", { viewBox: "0 0 100 100" }, [guide, curve, axis, area, styled, group, marker, shape]);
  const all = [guide, curve, axis, area, styled, inGroup, head, shape];
  D.paintDefaults({ querySelectorAll: () => all });
  out.attrs = Object.fromEntries([["guide", guide], ["curve", curve], ["axis", axis], ["area", area], ["styled", styled],
    ["inGroup", inGroup], ["head", head], ["shape", shape]].map(([k, e]) => [k, { fill: e.attrs.fill || null, stroke: e.attrs.stroke || null }]));
  out.doc = D.doc("svg", SVG);
""")
    a = out["attrs"]
    assert a["guide"] == {"fill": "none", "stroke": "#e67e22"}                 # the black triangle: now two lines
    assert a["curve"] == {"fill": "none", "stroke": "currentColor"} and a["axis"] == {"fill": "none", "stroke": "currentColor"}
    assert a["area"] == {"fill": "#cde", "stroke": None} and a["styled"] == {"fill": None, "stroke": None}
    assert a["inGroup"] == {"fill": None, "stroke": None}                      # the group's fill stays its
    assert a["head"] == {"fill": None, "stroke": None} and a["shape"] == {"fill": None, "stroke": None}
    assert "function paintDefaults(root)" in out["doc"] and ")(f);}catch(e){}bd.appendChild(f);" in out["doc"]
