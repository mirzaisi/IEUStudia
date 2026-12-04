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
  e.setAttribute = (k, v) => { attrs[k] = String(v); };
  e.cloneNode = (deep) => (deep ? dup(e) : elem(tag, { ...attrs }));     // (what math.js puts around a selection)
  e.appendChild = (c) => { if (c.nodeType === 11) { [...c.childNodes].forEach((x) => e.append(x)); return c; } return e.append(c); };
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
// a copy of a node and what is in it (a selection's cloneContents)
function dup(n) {
  if (n.nodeType === 3) return text(n.nodeValue);
  const c = n.nodeType === 11 ? base(11, "#document-fragment") : elem(n.tag, { ...n.attrs });
  n.childNodes.forEach((x) => c.append(dup(x)));
  return c;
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
// a selection inside ``common`` (its commonAncestorContainer) whose copy is ``nodes``, copied (from ``start``)
function copyIn(common, nodes, start) {
  const frag = base(11, "#document-fragment");
  nodes.forEach((n) => frag.append(dup(n)));
  globalThis.__sel = { isCollapsed: false, rangeCount: 1, getRangeAt: () => ({ commonAncestorContainer: common, startContainer: start || common,
    startOffset: 0, endContainer: common, cloneContents: () => frag }) };
  const data = {}; let prevented = false;
  listeners.copy({ clipboardData: { setData: (k, v) => { data[k] = v; } }, preventDefault: () => { prevented = true; } });
  return { data, prevented };
}
// an answer in a chat (its message, .msg)
const answer = (md) => parse(`<div class="msg ai"><div class="ai-body"><div class="md">${LSRender.md(md, { cites: true })}</div></div></div>`);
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


ANSWER = r"""## Bayes' rule

The **posterior** is *proportional* to the prior, see `bayes()`, ~~never~~ and [the notes](https://example.com/notes) [L1 P4 09:36].

1. First step
   - a nested point with $x^2$
   - another
2. Second step

> A quote with **bold** and $y$

```python
def f(x):
    return x  # kept   as is
```

| Term | Meaning |
|---|---|
| $P(A)$ | the prior |
| a \| b | either |

$$P(D\mid +) = \frac{a}{b}$$

---

- [x] done
- [ ] to do

> [!WARNING]
> Watch the denominator."""


@node
def test_an_answer_copies_as_markdown_that_draws_the_same(tmp_path):
    """The owner: text copied from an AI answer is formatted when pasted into the question box. Copied from a chat's
    message, the text is Markdown (headings, bold, italics, lists with their nesting, code, quotes, tables, links,
    formulas in dollars, lecture moments as references) that draws back into the same answer; the HTML is kept."""
    out = run(tmp_path, "const md = " + json.dumps(ANSWER) + r""";
const page = answer(md), box = all(page, ".md")[0];
out.copied = copyIn(box, box.childNodes);
out.same = LSRender.md(out.copied.data["text/plain"], { cites: true }) === LSRender.md(md, { cites: true });
""")
    c = out["copied"]
    assert c["prevented"] is True
    plain = c["data"]["text/plain"]
    assert plain.startswith("## Bayes' rule\n\nThe **posterior** is *proportional* to the prior, see `bayes()`, ~~never~~ and "
                            "[the notes](https://example.com/notes) [L1 P4 09:36].\n\n")
    assert "1. First step\n   - a nested point with $x^2$\n   - another\n2. Second step" in plain
    assert "> A quote with **bold** and $y$" in plain
    assert "```\ndef f(x):\n    return x  # kept   as is\n```" in plain               # code blocks untouched
    assert "| Term | Meaning |\n| --- | --- |\n| $P(A)$ | the prior |\n| a \\| b | either |" in plain
    assert "$$P(D\\mid +) = \\frac{a}{b}$$" in plain and "\n---\n" in plain
    assert "- [x] done\n- [ ] to do" in plain and plain.endswith("> [!WARNING] Warning\n> Watch the denominator.")
    assert out["same"] is True                                       # pasted and sent, it reads as the answer did
    assert "<ol>" in c["data"]["text/html"] and "<b>posterior</b>" in c["data"]["text/html"]


@node
def test_a_piece_of_an_answer_copies_with_what_it_is_part_of(tmp_path):
    """A few list items copy as a list, a piece of a bold phrase as bold, lines of a code block as a code block, a
    piece of a paragraph as its words; the same words outside a chat (a cheatsheet) copy as before."""
    out = run(tmp_path, r"""
const page = answer("- alpha\n- beta $b$\n- gamma\n\nThe **posterior odds** grow with the evidence.\n\n```\nx = 1\n    return x\n```");
const ul = all(page, "ul")[0], [a, b, g] = all(page, "li");
out.items = copyIn(ul, [b, g]);
const bold = all(page, "b")[0];
out.bold = copyIn(bold.childNodes[0], [text("posterior")]).data["text/plain"];
const code = all(page, "code")[0];
out.code = copyIn(code.childNodes[0], [text("    return x\n")]).data["text/plain"];
const para = all(page, "p")[0];
out.words = copyIn(para, [text("grow with")]).data["text/plain"];
const sheet = parse('<div class="cs-doc"><ul><li>one ' + StudiaMath.html({ tex: "a", display: false }) + '</li><li><b>two</b></li></ul></div>');
out.sheet = copyIn(all(sheet, "ul")[0], all(sheet, "li")).data["text/plain"];
const plainSheet = parse('<div class="cs-doc"><p>Only <b>words</b></p></div>');
out.plainSheet = copyIn(all(plainSheet, "p")[0], all(plainSheet, "p")[0].childNodes).prevented;
""")
    assert out["items"]["data"]["text/plain"] == "- beta $b$\n- gamma"
    assert out["items"]["data"]["text/html"].startswith("<ul>")
    assert out["bold"] == "**posterior**"
    assert out["code"] == "```\n    return x\n```"
    assert out["words"] == "grow with"
    assert out["sheet"] == "one $a$\ntwo"                                  # elsewhere: as before
    assert out["plainSheet"] is False


@node
def test_items_from_the_middle_of_a_numbered_list_keep_their_numbers(tmp_path):
    """Review: items 2 and 3 of a list copied as "1." and "2.", and a list starting at 3 lost its place: asked about
    with "Ask about this", the AI read the wrong step. They keep their numbers, in the text and in the HTML."""
    out = run(tmp_path, r"""
const one = answer("1. alpha\n2. beta\n3. gamma"), ol = all(one, "ol")[0], [a, b, g] = all(one, "li");
out.middle = copyIn(ol, [b, g], b.childNodes[0]).data;
out.first = copyIn(ol, [a, b], a.childNodes[0]).data["text/plain"];
const three = answer("3. three\n4. four\n5. five"), ol3 = all(three, "ol")[0], li3 = all(three, "li");
out.later = copyIn(ol3, [li3[1], li3[2]], li3[1].childNodes[0]).data["text/plain"];
out.same = LSRender.md(out.later, { cites: true });
""")
    assert out["middle"]["text/plain"] == "2. beta\n3. gamma"
    assert out["middle"]["text/html"].startswith('<ol start="2">')
    assert out["first"] == "1. alpha\n2. beta"
    assert out["later"] == "4. four\n5. five"
    assert out["same"].startswith('<ol start="4"><li>four')
