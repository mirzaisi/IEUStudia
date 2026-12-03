"""Copying maths (4.3.0, N5; math.js in node): a selection with formulas drawn by KaTeX copies each formula once, as
its TeX in dollars ($$…$$ for a displayed one), a lecture-moment button as the reference it was written as
("[L1 P4 09:36]"), the lines of a list stay lines, the HTML is kept, and a selection with nothing of the kind is
left to the browser. The page is KaTeX's real output (app.js's Markdown), read into a small DOM."""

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
const listeners = {};
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat"
  : k === "addEventListener" ? (type, f) => { listeners[type] = f; } : k === "getSelection" ? () => globalThis.__sel : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;
for (const f of ["i18n.js", "icons.js", "app.js"]) require(web + "/" + f);
globalThis.katex = require(web + "/vendor/katex/katex.min.js");
require(web + "/math.js");
const M = globalThis.StudiaMath;

// a small DOM: elements, text, fragments; enough of querySelector for ".class", "tag", "[attr]" and lists of them
const VOID = new Set(["br", "img", "hr", "input", "meta", "link", "col", "area", "wbr"]);
const decode = (s) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&#x27;/g, "'").replace(/&amp;/g, "&");
const escT = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
function base(type, name) {
  return { nodeType: type, nodeName: name, childNodes: [], parentNode: null,
    append(c) { c.parentNode = this; this.childNodes.push(c); return c; },
    get textContent() { return this.nodeType === 3 ? this.nodeValue : this.childNodes.map((c) => c.textContent).join(""); },
    querySelector(sel) { return find(this, sel); } };
}
const text = (s) => Object.assign(base(3, "#text"), { nodeValue: s });
function elem(tag, attrs) {
  const e = base(1, /^(math|semantics|mrow|mi|mo|mn|msub|msup|annotation|mfrac|mspace|mtext)$/.test(tag) ? tag : tag.toUpperCase());
  e.attrs = attrs; e.tag = tag;
  e.getAttribute = (k) => (k in attrs ? attrs[k] : null);
  e.classList = { contains: (c) => (attrs.class || "").split(/\s+/).includes(c) };
  Object.defineProperty(e, "outerHTML", { get() { return `<${tag}${Object.entries(attrs).map(([k, v]) => ` ${k}="${v}"`).join("")}>${this.childNodes.map((c) => c.nodeType === 3 ? escT(c.nodeValue) : c.outerHTML).join("")}${VOID.has(tag) ? "" : `</${tag}>`}`; } });
  return e;
}
function matches(n, sel) {
  return sel.split(",").map((s) => s.trim()).some((s) => n.nodeType === 1 && (s[0] === "." ? n.classList.contains(s.slice(1))
    : s[0] === "[" ? n.getAttribute(s.slice(1, -1)) != null : n.tag === s));
}
function find(n, sel) { for (const c of n.childNodes) { if (matches(c, sel)) return c; const f = find(c, sel); if (f) return f; } return null; }
function parse(html) {
  const root = base(11, "#document-fragment");
  let cur = root;
  for (const m of html.matchAll(/<(\/?)([a-zA-Z][\w:-]*)((?:\s+[\w:-]+(?:=(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|([^<]+)/g)) {
    if (m[5] != null) { cur.append(text(decode(m[5]))); continue; }
    if (m[1]) { cur = cur.parentNode || root; continue; }
    const attrs = {};
    for (const a of m[3].matchAll(/([\w:-]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g)) attrs[a[1]] = decode(a[2] ?? a[3] ?? a[4] ?? "");
    const e = cur.append(elem(m[2], attrs));
    if (!m[4] && !VOID.has(m[2].toLowerCase())) cur = e;
  }
  return root;
}
const all = (n, sel, out = []) => { for (const c of n.childNodes) { if (matches(c, sel)) out.push(c); all(c, sel, out); } return out; };
// a copy of what is selected: ``frag`` (cloneContents), from ``start`` to ``end``; the range is grown as the page asks
function copy(frag, start, end) {
  const grown = [];
  globalThis.__sel = { isCollapsed: false, rangeCount: 1, getRangeAt: () => ({ startContainer: start || frag, endContainer: end || frag,
    setStartBefore: (n) => grown.push(["start", n.attrs.class]), setEndAfter: (n) => grown.push(["end", n.attrs.class]), cloneContents: () => frag }) };
  const data = {}; let prevented = false;
  listeners.copy({ clipboardData: { setData: (k, v) => { data[k] = v; } }, preventDefault: () => { prevented = true; } });
  return { data, prevented, grown };
}
const out = {};
%(body)s
console.log(JSON.stringify(out));
"""


def run(tmp_path, body):
    script = tmp_path / "copy.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@node
def test_a_formula_with_text_around_it_copies_once_in_dollars(tmp_path):
    out = run(tmp_path, r"""
const page = parse(LSRender.md("For a connected circuit, $b=n+l-1$ holds: b branches, n nodes.", {}));
out.copied = copy(page);
out.katex = all(page, ".katex").length;
""")
    c = out["copied"]
    assert out["katex"] == 1                               # (KaTeX drew it: its MathML and its HTML)
    assert c["prevented"] is True
    plain = c["data"]["text/plain"]
    assert plain == "For a connected circuit, $b=n+l-1$ holds: b branches, n nodes."
    assert plain.count("b=n+l-1") == 1 and plain.count("$") == 2
    assert "katex" in c["data"]["text/html"]               # the HTML is kept for a page that takes it


@node
def test_a_displayed_formula_a_moment_and_a_list_keep_their_shape(tmp_path):
    out = run(tmp_path, r"""
const md = "Two source rules [p.33]:\n\n1. Kirchhoff's current law [L1 P4 09:36]\n2. The divider\n\n$$v_2=\\frac{R_2}{R_1+R_2}v_s$$";
out.copied = copy(parse(LSRender.md(md, { cites: true })));
""")
    plain = out["copied"]["data"]["text/plain"]
    assert "[L1 P4 09:36]" in plain and "L1 · " not in plain          # the button, as the reference it was
    assert "[p.33]" in plain                                          # a page reference is text already
    assert "$$v_2=\\frac{R_2}{R_1+R_2}v_s$$" in plain
    lines = plain.split("\n")
    assert any(x.startswith("Kirchhoff's current law") for x in lines)
    assert any(x.startswith("The divider") for x in lines)            # one line each, not run together
    assert plain.count("R_1+R_2") == 1


@node
def test_a_selection_that_starts_inside_a_formula_takes_it_whole_and_plain_text_is_left_alone(tmp_path):
    out = run(tmp_path, r"""
const page = parse(LSRender.md("so $x^2$ and $y$", {}));
const inside = all(page, ".katex-html")[0].childNodes[0];
out.grown = copy(page, inside, inside).grown;
const plain = parse("<p>Nothing but words here.</p>");
out.plain = copy(plain);
out.text = M.copyText(parse("<ul><li>one $a$</li><li>two</li></ul>"));
""")
    assert out["grown"] == [["start", "katex"], ["end", "katex"]]
    assert out["plain"]["prevented"] is False and out["plain"]["data"] == {}
    assert out["text"] == "one $a$\ntwo"


@node
def test_a_code_block_copied_with_a_formula_keeps_its_indentation_and_spaces(tmp_path):
    """Review teach-3: the copy handler takes over for a selection with a formula; a code block in it is copied as it
    is (its lines' indentation, runs of spaces), the text around it tidied as before."""
    out = run(tmp_path, r"""
const md = "Use $v=iR$   here:\n\n```python\ndef power(v, i):\n    if v > 0:\n        return v * i  # both\n    return 0\n```\n\nThen   **more** text.";
out.copied = copy(parse(LSRender.md(md, {})));
out.start = M.copyText(parse("<pre><code>        return v * i\n    return 0\n</code></pre>"));
out.empty = M.copyText(parse("<p>a</p><pre><code></code></pre><p>b</p>"));
""")
    assert out["copied"]["prevented"] is True
    assert out["copied"]["data"]["text/plain"] == ("Use $v=iR$ here:\n\ndef power(v, i):\n    if v > 0:\n"
                                                   "        return v * i  # both\n    return 0\n\nThen more text.")
    assert out["start"] == "        return v * i\n    return 0"        # a selection that starts in the code
    assert out["empty"] == "a\n\nb"
