/* IEUStudia — formulas in AI answers, notes, study plans and course material, drawn by KaTeX (vendor/katex, MIT, bundled:
 * nothing is loaded from the internet). Written as $…$ or \(…\) in a line, $$…$$ or \[…\] (also with the dollars on
 * lines of their own) or a bare \begin{align}…\end{align} on their own. Money such as "$5 and $10" stays text: inside
 * single dollars there is no space next to them and no digit right after the closing one. A command KaTeX doesn't know
 * is shown as written (\foo) and the rest is still drawn; a formula it can't read at all is shown as its source.
 *
 * StudiaMath.renderMath(el) (also Studia.renderMath in the app) draws the formulas in an element's text, not inside
 * code, pre, inputs or formulas already drawn. A page of its own, such as a document to print, loads
 * vendor/katex/katex.min.css, vendor/katex/katex.min.js (and contrib/mhchem.min.js for \ce) and this file, then calls
 * StudiaMath.renderMath(document.body).
 *
 * Copying text with formulas in it (here and in such a page) gives each formula as its TeX in dollars and each
 * reference button as the reference it was written as ([L1 P4 09:36]): pasted into a chat, it is read as meant. */
(function (root) {
  "use strict";
  // common commands of LaTeX packages KaTeX doesn't have (amssymb's \C, siunitx's units, \eqref): close enough
  const MACROS = {
    "\\C": "\\mathbb{C}", "\\Q": "\\mathbb{Q}", "\\ohm": "\\Omega", "\\micro": "\\mu", "\\celsius": "{}^{\\circ}\\mathrm{C}",
    "\\textdegree": "{}^{\\circ}", "\\SI": "#1\\,\\mathrm{#2}", "\\qty": "#1\\,\\mathrm{#2}", "\\si": "\\mathrm{#1}", "\\unit": "\\mathrm{#1}",
    "\\num": "#1", "\\ang": "#1^{\\circ}", "\\eqref": "(\\text{#1})", "\\label": "", "\\per": "/", "\\squared": "^2", "\\cubed": "^3",
    "\\kilo": "k", "\\mega": "M", "\\giga": "G", "\\milli": "m", "\\nano": "n", "\\pico": "p", "\\volt": "V", "\\ampere": "A",
    "\\watt": "W", "\\farad": "F", "\\henry": "H", "\\hertz": "Hz", "\\second": "s", "\\joule": "J", "\\coulomb": "C",
    "\\metre": "m", "\\meter": "m", "\\newton": "N", "\\kilogram": "kg", "\\gram": "g", "\\percent": "\\%",
  };
  // environments that are a displayed formula on their own, without $$ around them
  const ENV = /^\\begin\{(equation\*?|align\*?|aligned|alignat\*?|alignedat|gather\*?|gathered|split|cases|dcases|rcases|[pbBvV]?matrix|smallmatrix|array|CD)\}/;
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  const source = (src) => `<span class="math-src">${esc(src)}</span>`;

  const cache = new Map();          // answers are drawn again with every streamed word: the same formula costs nothing
  function draw(src, display) {
    const K = root.katex;
    if (!K) return source(src);
    const macros = Object.assign({}, MACROS);
    for (let n = 0; n < 12; n++) {
      try {
        return K.renderToString(src, { displayMode: !!display, throwOnError: true, strict: "ignore", trust: false,
          maxExpand: 500, maxSize: 30, macros, output: "htmlAndMathml" });
      } catch (e) {
        const m = /Undefined control sequence: (\\[A-Za-z@]+)/.exec((e && e.message) || "");
        if (!m || macros[m[1]] != null) break;
        macros[m[1]] = `\\text{\\textbackslash{}${m[1].slice(1)}}`;      // unknown: shown as written, the rest drawn
      }
    }
    return source(src);
  }
  /** The HTML of one formula (KaTeX's, or its source when it can't be read). */
  function tex(src, display) {
    // backslashes that went through JSON once too often or not at all: \\frac, a form feed + "rac", a tab + "imes" or
    // a lone "o" (\to), a new line + "eq" or "abla" (as ai.py's parse_json; a new line + "e" stays a line of a display)
    src = String(src).replace(/(?<!\\)\\\\(?=[A-Za-z]{2})/g, "\\").replace(/\f/g, "\\f").replace(/\x08/g, "\\b")
      .replace(/\t(?=[a-z]{2}|o(?![A-Za-z]))/g, "\\t")
      .replace(/\n(?=(?:eq|eg|otin|abla|mid|leq|geq|exists|ewline|olimits|onumber|parallel|subseteq|supseteq)(?![A-Za-z]))/g, "\\n").replace(/\r(?=[a-z])/g, "\\r").trim();
    const key = (display ? "D" : "I") + src;
    let html = cache.get(key);
    if (html == null) {
      html = draw(src, display);
      if (cache.size >= 800) cache.delete(cache.keys().next().value);
      cache.set(key, html);
    }
    return html;
  }
  /** One formula as it sits in text: inline, or displayed on a line of its own. */
  const html = (part) => part.display ? `<span class="math-display">${tex(part.tex, true)}</span>` : `<span class="math">${tex(part.tex, false)}</span>`;

  // A "$" opens a formula when no letter or digit is right before it and no space right after it; the first "$" after
  // that closes it, if no space is right before it, no digit right after it and no empty line is between (pandoc's rule).
  function inlineEnd(s, i) {
    if (/[\p{L}\p{N}]/u.test(s[i - 1] || "") || !s[i + 1] || /\s/.test(s[i + 1])) return -1;
    let j = i + 1;
    while ((j = s.indexOf("$", j)) >= 0 && s[j - 1] === "\\") j++;
    if (j < 0 || /\s/.test(s[j - 1]) || /[0-9$]/.test(s[j + 1] || "") || s.slice(i, j).includes("\n\n")) return -1;
    return j;
  }
  /** Text and the formulas in it: ["text", {tex, display, raw}, "text", …]. "\$" is a dollar sign. */
  function split(s) {
    s = String(s == null ? "" : s);
    const out = [];
    let text = "", i = 0;
    const put = (body, display, end) => {
      const raw = s.slice(i, end);
      if (!body.trim()) text += raw;
      else { if (text) out.push(text); text = ""; out.push({ tex: body, display, raw }); }
      i = end;
    };
    while (i < s.length) {
      const c = s[i], d = s[i + 1];
      if (c === "\\") {
        if (d === "\\") { text += "\\\\"; i += 2; continue; }
        if (d === "$") { text += "$"; i += 2; continue; }
        if (d === "(" || d === "[") {
          const j = s.indexOf(d === "(" ? "\\)" : "\\]", i + 2);
          if (j > 0) { put(s.slice(i + 2, j), d === "[", j + 2); continue; }
        }
        const m = d === "b" && ENV.exec(s.slice(i, i + 40));
        if (m) {
          const end = `\\end{${m[1]}}`, j = s.indexOf(end, i);
          if (j > 0) { put(s.slice(i, j + end.length), true, j + end.length); continue; }
        }
      } else if (c === "$" && d === "$") {
        const j = s.indexOf("$$", i + 2);
        if (j > 0) { put(s.slice(i + 2, j), true, j + 2); continue; }
        text += "$$"; i += 2; continue;
      } else if (c === "$") {
        const j = inlineEnd(s, i);
        if (j > 0) { put(s.slice(i + 1, j), false, j + 1); continue; }
      }
      text += c; i++;
    }
    if (text) out.push(text);
    return out;
  }
  /** Plain text with its formulas drawn: the rest is escaped (a question, a checklist line…). */
  const text = (s) => split(s).map((p) => typeof p === "string" ? esc(p) : html(p)).join("");

  /** While an answer streams in: its last line without a formula that hasn't been closed yet (shown once it is). */
  function settled(s) {
    s = String(s || "");
    const nl = s.lastIndexOf("\n") + 1, parts = split(s.slice(nl));
    const last = parts[parts.length - 1];
    if (typeof last !== "string") return s;
    let cut = -1;
    for (let k = 0; k < last.length && cut < 0; k++) {
      if (last[k] === "\\" && (last[k + 1] === "(" || last[k + 1] === "[")) cut = k;
      else if (last[k] === "\\") k++;
      else if (last[k] === "$" && (last[k + 1] === "$" || (last[k + 1] && !/\s/.test(last[k + 1]) && !/[\p{L}\p{N}]/u.test(last[k - 1] || "")))) cut = k;
    }
    return cut < 0 ? s : s.slice(0, s.length - last.length + cut);
  }

  const SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "INPUT", "SELECT", "OPTION", "PRE", "CODE", "KBD", "SAMP", "svg", "SVG", "MATH"]);
  /** Draw the formulas in an element's text (each formula within one text node). Returns how many were drawn. */
  function renderMath(el) {
    if (!el || !root.document) return 0;
    const doc = el.ownerDocument || root.document, nodes = [];
    const walker = doc.createTreeWalker(el, 4 /* text */, {
      acceptNode(n) {
        if (!/[$\\]/.test(n.nodeValue)) return 2;                        // reject: nothing to look at
        for (let p = n.parentNode; p && p !== el.parentNode; p = p.parentNode) {
          if (p.nodeType !== 1) continue;
          if (SKIP.has(p.nodeName) || p.isContentEditable || (p.classList && (p.classList.contains("katex") || p.classList.contains("math-src") || p.classList.contains("no-math")))) return 2;
        }
        return 1;
      },
    });
    for (let n; (n = walker.nextNode());) nodes.push(n);
    let count = 0;
    for (const n of nodes) {
      const parts = split(n.nodeValue);
      if (!parts.some((p) => typeof p !== "string")) continue;
      const box = doc.createElement("span");            // one element where the text was (also as one item of a flex row)
      box.className = "math-text";
      box.innerHTML = parts.map((p) => typeof p === "string" ? esc(p) : html(p)).join("");
      count += parts.length - parts.filter((p) => typeof p === "string").length;
      n.replaceWith(box);
    }
    return count;
  }

  // ---- copying: each formula as its TeX ($…$, $$…$$ for a displayed one) from KaTeX's annotation, a reference button
  // (a lecture moment, a page) as the reference it was written as ("[L1 P4 09:36]", its data-cite), the rest as text
  // with its lines; the HTML is kept. (The idea of KaTeX's copy-tex, MIT; it copied a formula's MathML and HTML text
  // both, so "b=n+l-1" came out as "b\nb, nodes \nn\nn: b=n+l−1".)
  const BLOCK = new Set(["P", "DIV", "LI", "UL", "OL", "H1", "H2", "H3", "H4", "H5", "H6", "TR", "BLOCKQUOTE", "PRE",
    "SECTION", "ARTICLE", "HEADER", "FOOTER", "TABLE", "DETAILS", "SUMMARY", "DT", "DD", "FIGURE", "FIGCAPTION"]);
  const has = (n, c) => !!(n && n.classList && n.classList.contains(c));
  /** The text of a copied piece (a selection's fragment, an element): formulas as $TeX$, references as [ref]; a code
   * block's text (<pre>) exactly as it is, its indentation and spaces kept. */
  function copyText(node) {
    const out = [];
    const walk = (n, display, pre) => {
      if (n.nodeType === 3) { out.push(pre ? { pre: n.nodeValue } : n.nodeValue.replace(/\s+/g, " ")); return; }
      if (n.nodeType !== 1 && n.nodeType !== 11) return;
      const name = String(n.nodeName || "").toUpperCase();
      if (n.nodeType === 1) {
        if (name === "BR") { out.push("\n"); return; }
        if (name === "SCRIPT" || name === "STYLE" || name === "SVG") return;
        const ref = n.getAttribute && n.getAttribute("data-cite");
        if (ref) { out.push(`[${ref}]`); return; }
        if (has(n, "katex")) {
          const a = n.querySelector && n.querySelector("annotation");
          if (a) {
            const src = String(a.textContent || "").trim(), m = n.querySelector("math");
            const shown = display || has(n.parentNode, "katex-display") || !!(m && m.getAttribute && m.getAttribute("display") === "block");
            out.push(shown ? `$$${src}$$` : `$${src}$`);
            return;
          }
        }
        if (has(n, "katex-display")) display = true;
      }
      // a block starts and ends a line (a paragraph or a heading: with an empty line, as the browser copies them)
      const gap = n.nodeType !== 1 || !BLOCK.has(name) ? 0 : /^(P|H\d)$/.test(name) ? 2 : 1;
      if (gap) out.push(gap);
      for (const c of Array.from(n.childNodes || [])) walk(c, display, pre || name === "PRE");
      if (name === "PRE" && !pre) {        // (a code block's own last line break: the block's break stands for it)
        for (let k = out.length - 1; k >= 0 && typeof out[k] === "object"; k--) {
          out[k].pre = out[k].pre.replace(/\n+$/, "");
          if (out[k].pre) break;
        }
      }
      if (gap) out.push(gap);
      else if (name === "TD" || name === "TH") out.push("\t");
    };
    walk(node, false, false);
    // breaks next to each other: the biggest of them, none at either end. A code block's text goes in as a mark the
    // tidying of spaces and line ends doesn't touch, and comes back as it was after it
    let s = "", gap = 0;
    const kept = [];
    for (const x of out) {
      if (typeof x === "number") { gap = Math.max(gap, x); continue; }
      const code = typeof x === "object";
      if (code ? !x.pre : gap && !x.trim()) continue;       // (the spaces between two blocks)
      if (gap && s) s += "\n".repeat(gap);
      gap = 0;
      if (code) { s += `${kept.length}`; kept.push(x.pre); } else s += x;
    }
    return s.replace(/[ \t]*\n[ \t]*/g, "\n").replace(/ {2,}/g, " ").trim().replace(/(\d+)/g, (m, i) => kept[+i]);
  }
  const outer = (n, c) => { for (let e = n && (n.nodeType === 1 ? n : n.parentNode); e; e = e.parentNode) if (has(e, c)) return e; return null; };
  /** The selection as copied (``copyText``): a formula it starts or ends in, whole. "" when nothing is selected. */
  function selectionText(doc) {
    const d = doc || root.document;
    const sel = d && (d.getSelection ? d.getSelection() : root.getSelection && root.getSelection());
    if (!sel || sel.isCollapsed || !sel.rangeCount) return "";
    return copyText(whole(sel.getRangeAt(0)).cloneContents());
  }
  function whole(range) {
    const r = range.cloneRange ? range.cloneRange() : range;
    const a = outer(r.startContainer, "katex"), b = outer(r.endContainer, "katex");
    if (a && r.setStartBefore) r.setStartBefore(a);
    if (b && r.setEndAfter) r.setEndAfter(b);
    return r;
  }
  function onCopy(e) {
    const d = (e && e.target && e.target.ownerDocument) || root.document;
    const sel = d.getSelection ? d.getSelection() : root.getSelection && root.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount || !e.clipboardData) return;
    const frag = whole(sel.getRangeAt(0)).cloneContents();
    if (!frag.querySelector || !frag.querySelector(".katex, [data-cite]")) return;      // nothing to change: as usual
    const html = Array.from(frag.childNodes || []).map((n) => (n.nodeType === 3 ? esc(n.nodeValue) : n.outerHTML || "")).join("");
    e.clipboardData.setData("text/html", html);
    e.clipboardData.setData("text/plain", copyText(frag));
    e.preventDefault();
  }
  if (root.document && typeof root.document.addEventListener === "function" && !root.__studiaCopy) {
    root.__studiaCopy = true;
    root.document.addEventListener("copy", onCopy);
  }

  const api = { renderMath, tex, html, text, split, settled, copyText, selectionText, onCopy };
  root.StudiaMath = api;
  if (root.Studia) root.Studia.renderMath = renderMath;
  if (typeof module === "object" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
