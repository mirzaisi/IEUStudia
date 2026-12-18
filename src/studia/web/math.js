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
 * reference button as the reference it was written as ([L1 P4 09:36]): pasted into a chat, it is read as meant. Copied
 * from a chat's message, it is Markdown as well (bold, lists, code, quotes, tables…), so it keeps its formatting. */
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
      if (cache.size >= 2400) cache.delete(cache.keys().next().value);     // (a long chat has thousands: 800 went round and round)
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

  // ---- a formula as plain text, for a one-line preview that is cut short with "…" (a drawn formula there left a
  // stray piece of itself past the cut: "carrying .₄"): $i_4 = 5\,\Omega$ → "i₄ = 5 Ω"
  const SYM = { alpha: "α", beta: "β", gamma: "γ", Gamma: "Γ", delta: "δ", Delta: "Δ", epsilon: "ε", varepsilon: "ε", zeta: "ζ", eta: "η",
    theta: "θ", Theta: "Θ", kappa: "κ", lambda: "λ", Lambda: "Λ", mu: "μ", nu: "ν", xi: "ξ", pi: "π", Pi: "Π", rho: "ρ", sigma: "σ",
    Sigma: "Σ", tau: "τ", phi: "φ", varphi: "φ", Phi: "Φ", chi: "χ", psi: "ψ", Psi: "Ψ", omega: "ω", Omega: "Ω", infty: "∞",
    cdot: "·", times: "×", div: "÷", pm: "±", mp: "∓", le: "≤", leq: "≤", ge: "≥", geq: "≥", ne: "≠", neq: "≠", approx: "≈",
    equiv: "≡", sim: "∼", propto: "∝", to: "→", rightarrow: "→", Rightarrow: "⇒", leftarrow: "←", Leftrightarrow: "⇔",
    leftrightarrow: "↔", sum: "∑", prod: "∏", int: "∫", oint: "∮", partial: "∂", nabla: "∇", angle: "∠", circ: "°", degree: "°",
    ldots: "…", cdots: "⋯", dots: "…", in: "∈", notin: "∉", subset: "⊂", subseteq: "⊆", cup: "∪", cap: "∩", emptyset: "∅",
    forall: "∀", exists: "∃", parallel: "∥", perp: "⊥", mid: "|", lvert: "|", rvert: "|", langle: "⟨", rangle: "⟩",
    ell: "ℓ", hbar: "ℏ", Re: "Re", Im: "Im", sin: "sin", cos: "cos", tan: "tan", log: "log", ln: "ln", exp: "exp", lim: "lim",
    max: "max", min: "min", det: "det", quad: " ", qquad: " ", " ": " " };
  const SUB = { 0: "₀", 1: "₁", 2: "₂", 3: "₃", 4: "₄", 5: "₅", 6: "₆", 7: "₇", 8: "₈", 9: "₉", "+": "₊", "-": "₋", "=": "₌", "(": "₍", ")": "₎",
    a: "ₐ", e: "ₑ", h: "ₕ", i: "ᵢ", j: "ⱼ", k: "ₖ", l: "ₗ", m: "ₘ", n: "ₙ", o: "ₒ", p: "ₚ", r: "ᵣ", s: "ₛ", t: "ₜ", u: "ᵤ", v: "ᵥ", x: "ₓ" };
  const SUP = { 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹", "+": "⁺", "-": "⁻", "−": "⁻", "=": "⁼", "(": "⁽", ")": "⁾",
    n: "ⁿ", i: "ⁱ", T: "ᵀ", t: "ᵗ", x: "ˣ", k: "ᵏ", s: "ˢ", "*": "*", "′": "′", "'": "′" };
  function script(mark, body) {
    const map = mark === "_" ? SUB : SUP, chars = [...body.replace(/\s+/g, "")];
    if (chars.length && chars.every((c) => map[c])) return chars.map((c) => map[c]).join("");
    return `${mark}${chars.length > 1 ? `(${body.trim()})` : body}`;
  }
  function plainTex(src) {
    // (an environment's marks go, and its column marks: a matrix reads "1 2; 3 4"; an invisible "\left." its dot)
    let s = String(src || "").replace(/\\begin\s*\{[A-Za-z*]+\}(?:\s*\{[^{}]*\})?|\\end\s*\{[A-Za-z*]+\}/g, " ")
      .replace(/(^|[^\\])&/g, "$1 ").replace(/\\(?:left|right|[bB]igg?[lr]?)\s*\./g, "");
    const root = (n) => ([...n.trim()].every((c) => SUP[c]) ? [...n.trim()].map((c) => SUP[c]).join("") : n.trim());
    for (let k = 0; k < 4; k++) {          // (from the inside out: a fraction in a root)
      s = s.replace(/\\(?:mathrm|mathbf|mathit|mathsf|mathcal|mathbb|text|textrm|textbf|textit|operatorname|boldsymbol|bm|vec|hat|bar|overline|underline|tilde|dot)\s*\{([^{}]*)\}/g, "$1")
        .replace(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, (m, a, b) => `${/^\w+$/.test(a) ? a : `(${a})`}/${/^\w+$/.test(b) ? b : `(${b})`}`)
        .replace(/\\sqrt\s*(?:\[([^\][]*)\])?\s*\{([^{}]*)\}/g, (m, n, a) => `${n ? root(n) : ""}√${/^\w+$/.test(a) ? a : `(${a})`}`);
    }
    s = s.replace(/\\(?:left|right|big|Big|bigg|Bigg)\b\s*\\?/g, "").replace(/\\[,;:!]/g, " ").replace(/\\\\/g, "; ")
      .replace(/\\([A-Za-z]+)/g, (m, n) => (SYM[n] != null ? SYM[n] : ""))
      .replace(/\\([{}%$&#_])/g, "$1")
      .replace(/([_^])\s*(?:\{([^{}]*)\}|(\S))/g, (m, mark, g, c) => script(mark, g != null ? g : c));
    return s.replace(/[{}]/g, "").replace(/\s+/g, " ").trim();
  }
  /** A line of Markdown with formulas as plain text, without its marks: a one-line preview (cut short with "…"). */
  const plain = (s) => split(String(s || "")).map((p) => (typeof p === "string" ? p.replace(/\*\*|__|`|(^|\s)[*_](?=\S)|(?<=\S)[*_](?=\s|$)/g, "$1") : plainTex(p.tex))).join("").replace(/\s+/g, " ").trim();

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
  // Copied from a chat's message (an AI answer, a question), the text is Markdown too: headings, bold and italics,
  // lists (nested), code, quotes, tables and links come out as the answer wrote them, so a piece pasted into the
  // question box keeps its formatting and the question shows it once sent. A drawing (chatdraw.js) copies as its fenced
  // ```svg or ```html code. Copied anywhere else, the text is as before.
  const BLOCK = new Set(["P", "DIV", "LI", "UL", "OL", "H1", "H2", "H3", "H4", "H5", "H6", "TR", "BLOCKQUOTE", "PRE",
    "SECTION", "ARTICLE", "HEADER", "FOOTER", "TABLE", "DETAILS", "SUMMARY", "DT", "DD", "FIGURE", "FIGCAPTION"]);
  const EMPH = { B: "**", STRONG: "**", I: "*", EM: "*", S: "~~", DEL: "~~", STRIKE: "~~" };
  const has = (n, c) => !!(n && n.classList && n.classList.contains(c));
  const nameOf = (n) => String((n && n.nodeName) || "").toUpperCase();
  const kidsOf = (n) => Array.from((n && n.childNodes) || []);
  // breaks next to each other: the biggest of them, none at either end. A code block's text (and, in Markdown, a
  // block already laid out: a list, a quote, a table) goes in as a mark the tidying of spaces and line ends doesn't
  // touch, and comes back as it was after it
  function tidy(out) {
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
  /** The text of a copied piece (a selection's fragment, an element): formulas as $TeX$, references as [ref]; a code
   * block's text (<pre>) exactly as it is, its indentation and spaces kept. With { markdown: true }, its formatting as
   * Markdown as well. */
  function copyText(node, opts) {
    const md = !!(opts && opts.markdown);
    const run = (nodes, display, pre) => {
      const out = [];
      const walk = (n, display, pre) => {
        if (n.nodeType === 3) { out.push(pre ? { pre: n.nodeValue } : n.nodeValue.replace(/\s+/g, " ")); return; }
        if (n.nodeType !== 1 && n.nodeType !== 11) return;
        const name = nameOf(n);
        if (n.nodeType === 1) {
          if (name === "BR") { out.push("\n"); return; }
          if (name === "SCRIPT" || name === "STYLE" || name === "SVG") return;
          const ref = n.getAttribute && n.getAttribute("data-cite");
          if (ref) { out.push(`[${ref}]`); return; }
          if (has(n, "chat-draw")) {          // a drawing in an answer (chatdraw.js): its code as the AI wrote it, not its buttons
            const pre = n.querySelector && n.querySelector(".cd-code"), code = pre ? String(pre.textContent || "").replace(/\n+$/, "") : "";
            const lang = String((n.getAttribute && n.getAttribute("data-lang")) || ""), fence = code.includes("```") ? "~~~" : "```";
            if (code) out.push(2, { pre: md ? `${fence}${lang}\n${code}\n${fence}` : code }, 2);
            return;
          }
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
          const x = md && !pre ? markdown(n, name, display) : null;
          if (x != null) {
            if (typeof x === "string") out.push(x);
            else out.push(2, { pre: x.text }, 2);
            return;
          }
        }
        // a block starts and ends a line (a paragraph or a heading: with an empty line, as the browser copies them)
        const gap = n.nodeType !== 1 || !BLOCK.has(name) ? 0 : /^(P|H\d)$/.test(name) ? 2 : 1;
        if (gap) out.push(gap);
        for (const c of kidsOf(n)) walk(c, display, pre || name === "PRE");
        if (name === "PRE" && !pre) {        // (a code block's own last line break: the block's break stands for it)
          for (let k = out.length - 1; k >= 0 && typeof out[k] === "object"; k--) {
            out[k].pre = out[k].pre.replace(/\n+$/, "");
            if (out[k].pre) break;
          }
        }
        if (gap) out.push(gap);
        else if (name === "TD" || name === "TH") out.push("\t");
      };
      for (const n of nodes) walk(n, display, pre);
      return tidy(out);
    };
    const inner = (n, display, pre) => run(kidsOf(n), display, !!pre);
    const block = (text) => (text ? { text } : "");
    const quoted = (s) => block(s && s.split("\n").map((l) => (l ? "> " + l : ">")).join("\n"));
    // one item of a list: its marker on its first line, the lines after it (a nested list) under its words
    const item = (li, marker, display) => {
      const s = inner(li, display).replace(/\n{2,}/g, "\n").replace(/^([☑☐]) /, (m, x) => (x === "☑" ? "[x] " : "[ ] "));
      const pad = " ".repeat(marker.length);
      return s ? s.split("\n").map((l, k) => (k ? (l ? pad + l : l) : marker + l)).join("\n") : "";
    };
    // an element as Markdown: a string (inline), {text} (a block on lines of its own) or null (its text, as usual)
    function markdown(n, name, display) {
      const mark = EMPH[name] || (name === "CODE" ? "`" : "");
      if (mark) {
        const raw = String(n.textContent || ""), s = inner(n, display);
        return s ? (/^\s/.test(raw) ? " " : "") + mark + s + mark + (/\s$/.test(raw) ? " " : "") : "";
      }
      if (name === "A") {
        const url = String((n.getAttribute && (n.getAttribute("data-url") || n.getAttribute("href"))) || ""), s = inner(n, display);
        return /^https?:\/\//i.test(url) && s ? (s === url ? url : `[${s}](${url})`) : null;
      }
      if (/^H[1-6]$/.test(name)) { const s = inner(n, display).replace(/\s*\n\s*/g, " "); return block(s && "#".repeat(+name[1]) + " " + s); }
      if (name === "HR") return block("---");
      if (name === "PRE") {
        const code = inner(n, display, true).replace(/\n+$/, ""), fence = code.includes("```") ? "~~~" : "```";
        return code ? block(`${fence}\n${code}\n${fence}`) : "";
      }
      if (name === "UL" || name === "OL") {
        let k = name === "OL" ? parseInt(n.getAttribute && n.getAttribute("start"), 10) || 1 : 0;
        return block(kidsOf(n).filter((c) => c.nodeType === 1).map((li) => item(li, name === "OL" ? `${k++}. ` : "- ", display)).filter(Boolean).join("\n"));
      }
      if (name === "LI") return block(item(n, "- ", display));        // an item copied without its list
      if (name === "BLOCKQUOTE") return quoted(inner(n, display));
      if (has(n, "md-alert")) {                                          // "> [!WARNING]" (app.js mdAlert)
        const kind = (/md-alert-(\w+)/.exec(String((n.getAttribute && n.getAttribute("class")) || "")) || [])[1] || "note";
        const head = kidsOf(n).find((c) => has(c, "md-alert-h")), body = run(kidsOf(n).filter((c) => c !== head), display, false);
        return quoted(`[!${kind.toUpperCase()}] ${head ? copyText(head) : ""}`.trim() + (body ? "\n" + body : ""));   // (its name as text)
      }
      if (name === "TABLE") {                                            // the first row is its head
        const rows = [];
        const find = (x) => kidsOf(x).forEach((c) => { const nm = nameOf(c); if (nm === "TR") rows.push(c); else if (c.nodeType === 1 && nm !== "TABLE") find(c); });
        find(n);
        const cells = rows.map((r) => kidsOf(r).filter((c) => /^T[DH]$/.test(nameOf(c))).map((c) => inner(c, display).replace(/\s*\n\s*/g, " ").replace(/\|/g, "\\|")));
        const w = Math.max(0, ...cells.map((r) => r.length));
        const line = (r) => `| ${Array.from({ length: w }, (_, k) => r[k] || "").join(" | ")} |`;
        return w ? block([line(cells[0]), line(Array(w).fill("---")), ...cells.slice(1).map(line)].join("\n")) : "";
      }
      return null;
    }
    return run([node], false, false);
  }
  const outer = (n, c) => { for (let e = n && (n.nodeType === 1 ? n : n.parentNode); e; e = e.parentNode) if (has(e, c)) return e; return null; };
  // what the selected words are part of, so that a piece of a bold phrase copies bold, list items in their list, table
  // rows in their table and lines of a code block as a code block (a piece of one paragraph or item is just its words)
  const AROUND = new Set(["B", "STRONG", "I", "EM", "S", "DEL", "STRIKE", "CODE", "A", "TR", "THEAD", "TBODY", "TFOOT"]);
  const OUTERMOST = new Set(["PRE", "UL", "OL", "TABLE"]);
  function inContext(range, frag) {
    let n = range.commonAncestorContainer, out = frag;
    for (n = n && (n.nodeType === 1 ? n : n.parentNode); n && n.cloneNode; n = n.parentNode) {
      const name = nameOf(n);
      if (!AROUND.has(name) && !OUTERMOST.has(name)) break;
      const c = n.cloneNode(false);
      if (name === "OL") {             // items 2 and 3 of a list copy as 2. and 3. (not as 1. and 2.)
        const k = itemsBefore(n, range);
        if (k && c.setAttribute) c.setAttribute("start", String((parseInt(n.getAttribute && n.getAttribute("start"), 10) || 1) + k));
      }
      c.appendChild(out);
      out = c;
      if (OUTERMOST.has(name)) break;
    }
    return out;
  }
  // how many of a list's items come before the one the selection starts in
  function itemsBefore(list, range) {
    let x = range.startContainer;
    if (x === list) x = kidsOf(list)[range.startOffset] || null;
    while (x && x.parentNode !== list) x = x.parentNode;
    let k = 0;
    for (const c of kidsOf(list)) { if (c === x) return k; if (nameOf(c) === "LI") k++; }
    return 0;
  }
  // a selection in a chat's message (.msg) copies as Markdown
  const inMessage = (range) => !!outer(range.commonAncestorContainer, "msg");
  /** The selection as copied (``copyText``): a formula it starts or ends in, whole. "" when nothing is selected. With
   * { markdown: true }, as Markdown (with the list, table or code block it is part of). */
  function selectionText(doc, opts) {
    const d = doc || root.document;
    const sel = d && (d.getSelection ? d.getSelection() : root.getSelection && root.getSelection());
    if (!sel || sel.isCollapsed || !sel.rangeCount) return "";
    const r = whole(sel.getRangeAt(0)), md = !!(opts && opts.markdown);
    return copyText(md ? inContext(r, r.cloneContents()) : r.cloneContents(), opts);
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
    const r = whole(sel.getRangeAt(0)), md = inMessage(r);
    let frag = r.cloneContents();
    if (md) frag = inContext(r, frag);
    else if (!frag.querySelector || !frag.querySelector(".katex, [data-cite]")) return;      // nothing to change: as usual
    const nodes = frag.nodeType === 11 ? kidsOf(frag) : [frag];
    const html = nodes.map((n) => (n.nodeType === 3 ? esc(n.nodeValue) : n.outerHTML || "")).join("");
    e.clipboardData.setData("text/html", html);
    e.clipboardData.setData("text/plain", copyText(frag, { markdown: md }));
    e.preventDefault();
  }
  if (root.document && typeof root.document.addEventListener === "function" && !root.__studiaCopy) {
    root.__studiaCopy = true;
    root.document.addEventListener("copy", onCopy);
  }

  const api = { renderMath, tex, html, text, plain, plainTex, split, settled, copyText, selectionText, onCopy };
  root.StudiaMath = api;
  if (root.Studia) root.Studia.renderMath = renderMath;
  if (typeof module === "object" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
