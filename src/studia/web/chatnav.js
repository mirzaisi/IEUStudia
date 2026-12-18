/* IEUStudia: finding your way in a long chat.
 *   - the jump lines: from the second question on, a thin line for each at the right edge of the messages, the one in
 *     view darker. Pointed at, the lines nearest the pointer grow and lean left (as a dock's icons do) and the one
 *     under it says its question's first words beside it; a click jumps there, the wheel scrolls the chat. Focused
 *     (the keyboard), they open a short list of the questions, and one picked is scrolled to;
 *   - Ctrl+F: a find bar over the messages. The words are matched as the search matches them (match.js: English and
 *     Turkish forms, numbers, typos) and marked with the CSS Custom Highlight API, so the messages' own elements
 *     (formulas, drawings, buttons) are never touched; without it the message found has an outline.
 * Both sit in .chat-layout, beside the messages: the chat draws those again as an answer comes. app.js calls
 * St.chatNav.sync() whenever it has drawn or scrolled them (draw() when it drew the whole page), and St.chatGo(top) is
 * how both move the view (the chat then stops following the answer being written). Plugs in through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, esc, I, A } = St;
  const $ = (s, r) => (r || document).querySelector(s);
  const FROM = 2;                    // questions, before the lines show (one has nowhere to jump to)
  const REACH = 46;                  // px: how far from the pointer the lines still grow
  const NARROW = 1000, MIN_BOX = 420;        // px: a window or a chat narrower than this has no room for them
  const LABEL = 60;                  // characters of a question in the list

  // the chat on screen with its messages, or null (none open, a new one, one still loading)
  function shown() {
    const c = S.chat.data, box = $("#chat-msgs"), layout = $(".chat-layout");
    return S.view.name === "chat" && !S.chat.draft && c && c.id === S.chat.id && box && layout ? { c, box, layout } : null;
  }
  const nodeOf = (box, seq) => box.querySelector(`.msg[data-seq="${seq}"]`);
  const overBox = (box, rect) => rect.top - box.getBoundingClientRect().top + box.scrollTop;      // a place, in the list's own pixels

  let due = 0;
  function sync() {                  // (asked with every word of an answer and every scroll: once a frame)
    if (due) return;
    due = 1;
    (window.requestAnimationFrame || ((f) => setTimeout(f, 16)))(() => { due = 0; draw(); });
  }
  function draw() {
    if (F.want && S.chat.id !== F.want.id) F.want = null;
    const at = shown();
    if (F.open && (!at || at.c.id !== F.id)) close();
    drawLines(at);
    if (!at) return;
    if (F.want) fromSearch(at);
    else if (F.open && !$("#chat-find")) { bar(at); run(true); }          // the page was drawn again
    placeBar(at);
  }
  function put(el, at, inset) {        // over the messages, left of their scrollbar
    const b = at.box.getBoundingClientRect(), l = at.layout.getBoundingClientRect();
    el.style.top = `${b.top - l.top + inset}px`;
    el.style.right = `${l.right - b.right + at.box.offsetWidth - at.box.clientWidth}px`;
  }

  // ------------------------------------------------------------------ the jump lines
  // on: the question in view; pin: the one just jumped to; eyeY: where the pointer is over the lines (null: not there)
  const N = { sig: "", on: null, pin: null, shut: 0, eyeY: null };
  // a formula in plain signs: $\frac{a}{b}$ is a/b, $\sigma^2$ σ²
  const SIGNS = { alpha: "α", beta: "β", gamma: "γ", Gamma: "Γ", delta: "δ", Delta: "Δ", epsilon: "ε", varepsilon: "ε", eta: "η", theta: "θ", Theta: "Θ", lambda: "λ", Lambda: "Λ",
    mu: "μ", nu: "ν", xi: "ξ", pi: "π", Pi: "Π", rho: "ρ", sigma: "σ", Sigma: "Σ", tau: "τ", phi: "φ", varphi: "φ", Phi: "Φ", chi: "χ", psi: "ψ", Psi: "Ψ", omega: "ω", Omega: "Ω",
    cdot: "·", times: "×", div: "÷", pm: "±", le: "≤", leq: "≤", ge: "≥", geq: "≥", ne: "≠", neq: "≠", approx: "≈", equiv: "≡", infty: "∞", sum: "∑", prod: "∏", int: "∫", partial: "∂",
    nabla: "∇", to: "→", rightarrow: "→", Rightarrow: "⇒", in: "∈", subset: "⊂", cup: "∪", cap: "∩", mid: "|", emptyset: "∅", ldots: "…", cdots: "…", dots: "…", quad: " ", qquad: " " };
  const UP = { 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹", n: "ⁿ" };
  function signs(tex) {
    let x = String(tex), was = "";
    const part = (p) => (/^[\w\\]+$/.test(p.trim()) || /^\w*\([^()]*\)$/.test(p.trim()) ? p.trim() : `(${p.trim()})`);
    while (x !== was) {            // from the inside out
      was = x;
      x = x.replace(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, (m, a, b) => `${part(a)}/${part(b)}`).replace(/\\sqrt\s*\{([^{}]*)\}/g, (m, a) => `√${part(a)}`)
        .replace(/\\(?:text|mathrm|mathbf|mathbb|mathit|operatorname|vec|bar|hat|overline)\s*\{([^{}]*)\}/g, "$1").replace(/([_^])\{(\w)\}/g, "$1$2");
    }
    return x.replace(/\\([A-Za-z]+) ?/g, (m, k) => SIGNS[k] || (k === "left" || k === "right" ? "" : k)).replace(/\^([0-9n])(?![0-9])/g, (m, d) => UP[d]).replace(/\\[,;:! ]/g, " ").replace(/[{}\\]/g, "");
  }
  // a question as one line of plain text: what it quotes left out (unless that is all of it), no Markdown, its formulas
  // in plain signs
  function label(m) {
    const lines = String(m.text || "").split("\n"), own = lines.filter((l) => !/^\s*>/.test(l)).join("\n");
    const text = own.trim() ? own : lines.map((l) => l.replace(/^\s*>\s?/, "")).join("\n");
    const M = window.StudiaMath;
    const words = (s) => s.replace(/```\w*/g, " ").replace(/!?\[([^\]\n]*)\]\([^)\n]*\)/g, "$1").replace(/^\s*(?:#{1,6}|[-*+])\s+/gm, "").replace(/\*\*|__|`/g, "");
    const line = (M ? M.split(text) : [text]).map((p) => (typeof p === "string" ? words(p) : signs(p.tex))).join("").replace(/\s+/g, " ").trim()
      || ((m.usage || {}).files || []).map((f) => f.name || "").filter(Boolean).join(", ") || "…";
    const chars = [...line];
    return chars.length <= LABEL ? line : chars.slice(0, LABEL - 1).join("").trimEnd() + "…";
  }
  const questions = (c) => c.messages.filter((m) => m.role === "user");
  function drawLines(at) {
    const qs = at ? questions(at.c) : [], rail = $("#chat-rail");
    if (!at || qs.length < FROM || window.innerWidth < NARROW || at.box.clientWidth < MIN_BOX) {
      if (rail) rail.remove();
      N.sig = ""; N.eyeY = null;
      return;
    }
    const sig = JSON.stringify([at.c.id, qs.map((m) => [m.seq, m.text])]);
    let el = rail;
    if (!el || sig !== N.sig) {
      const focus = el && el.contains(document.activeElement) ? document.activeElement.dataset.seq || "lines" : "", open = !!el && el.classList.contains("open");
      if (!el) { el = document.createElement("nav"); el.id = "chat-rail"; el.className = "nv-rail"; el.setAttribute("aria-label", t("Your questions")); at.layout.appendChild(el); }
      N.sig = sig; N.on = null;
      el.innerHTML = `<div class="nv-list" id="nv-list">${qs.map((m) => `<button type="button" class="nv-item" tabindex="-1" data-act="nv-go" data-seq="${m.seq}">${esc(label(m))}</button>`).join("")}</div>
        <button type="button" class="nv-lines" aria-controls="nv-list" aria-expanded="${open}" aria-label="${esc(t("Your questions"))}">${qs.map((m) => `<i data-act="nv-go" data-seq="${m.seq}"></i>`).join("")}</button>
        <span class="nv-tip" id="nv-tip" aria-hidden="true" hidden></span>`;
      if (focus) { const to = (focus !== "lines" && $(`.nv-item[data-seq="${focus}"]`, el)) || $(".nv-lines", el); to.focus({ preventScroll: true }); }
    }
    put(el, at, 0);
    el.style.height = `${at.box.clientHeight}px`;
    el.style.setProperty("--nv-room", `${at.box.clientWidth - 60}px`);
    const on = inView(at.box, qs);
    if (on === N.on) return;
    N.on = on;
    el.querySelectorAll("[data-seq]").forEach((x) => {
      const me = x.dataset.seq === String(on);
      x.classList.toggle("on", me);
      if (x.tagName === "BUTTON") { if (me) x.setAttribute("aria-current", "true"); else x.removeAttribute("aria-current"); }
    });
    const lines = $(".nv-lines", el), line = $("i.on", lines);
    if (line) lines.scrollTop = line.offsetTop - lines.clientHeight / 2;         // (more lines than fit: round the one in view)
    if (el.classList.contains("open") && !el.contains(document.activeElement)) showItem(el);
    if (N.eyeY != null) eye(N.eyeY);                      // (scrolled under the pointer: the lines near it now)
  }
  // the lines near the pointer grow and lean left, smoothly by their distance; the one under it says its question
  // (y: the pointer's place on the screen; null: it left)
  function eye(y) {
    const el = $("#chat-rail"); if (!el) return;
    const lines = [...el.querySelectorAll(".nv-lines i")], tip = $("#nv-tip", el);
    let best = null, near = Infinity;
    for (const x of lines) {
      const r = x.getBoundingClientRect(), d = y == null ? Infinity : Math.abs(y - (r.top + r.bottom) / 2);
      const s = d < REACH ? Math.cos((d / REACH) * Math.PI / 2) ** 2 : 0;            // (a bell: 1 under the pointer, 0 at REACH)
      x.style.setProperty("--s", s.toFixed(3));
      if (d < near) { near = d; best = x; }
    }
    const at = shown(), m = at && best && near <= 14 ? questions(at.c).find((q) => String(q.seq) === best.dataset.seq) : null;
    lines.forEach((x) => x.classList.toggle("near", !!m && x === best));
    N.eyeY = y;
    el.classList.toggle("eye", y != null);
    if (!tip) return;
    if (!m) { tip.hidden = true; return; }
    const b = best.getBoundingClientRect();
    tip.textContent = label(m); tip.hidden = false;
    tip.style.top = `${(b.top + b.bottom) / 2 - el.getBoundingClientRect().top}px`;
  }
  // the question whose answer is being read: the last one above the top of the view (a little below it), at the bottom
  // the last of all; the one just jumped to, until the student scrolls
  function inView(box, qs) {
    if (N.pin != null && St.chatHeld() && qs.some((m) => m.seq === N.pin)) return N.pin;
    N.pin = null;
    if (box.scrollHeight - box.scrollTop - box.clientHeight <= 8) return qs[qs.length - 1].seq;
    const edge = box.getBoundingClientRect().top + 80;
    let on = qs[0].seq;
    for (const m of qs) { const n = nodeOf(box, m.seq); if (!n) continue; if (n.getBoundingClientRect().top > edge) break; on = m.seq; }
    return on;
  }
  function showItem(el) { const list = $(".nv-list", el), it = $(".nv-item.on", list); if (it) list.scrollTop = it.offsetTop - (list.clientHeight - it.offsetHeight) / 2; }
  function openList(yes) {
    const el = $("#chat-rail"); if (!el) return;
    clearTimeout(N.shut);
    if (yes === el.classList.contains("open")) return;
    el.classList.toggle("open", yes);
    $(".nv-lines", el).setAttribute("aria-expanded", String(yes));
    if (yes) showItem(el);
  }
  function jump(seq) {
    const at = shown(), n = at && nodeOf(at.box, seq);
    if (!n) return;
    N.pin = seq;
    St.chatGo(overBox(at.box, n.getBoundingClientRect()) - 12);
    sync();
  }
  Object.assign(A, {
    "nv-go": (el, e) => { jump(+el.dataset.seq); if (e && e.detail) { openList(false); if (document.activeElement && document.activeElement.closest && document.activeElement.closest("#chat-rail")) document.activeElement.blur(); } },   // (the mouse: out of the way)
  });
  const onRail = (e) => (e.target && e.target.closest ? e.target.closest("#chat-rail .nv-lines, #chat-rail .nv-list") : null);
  const onLines = (e) => (e.target && e.target.closest ? e.target.closest("#chat-rail .nv-lines") : null);
  // the pointer over the lines: they grow near it and say the question under it (the list is the keyboard's); off
  // them, back as they were
  document.addEventListener("pointerover", (e) => {
    const el = $("#chat-rail"); if (!el) return;
    if (onRail(e)) return;
    if (N.eyeY != null) eye(null);
    if (el.classList.contains("open") && !el.contains(document.activeElement)) { clearTimeout(N.shut); N.shut = setTimeout(() => openList(false), 220); }
  });
  document.addEventListener("pointermove", (e) => { if (e.pointerType !== "touch" && onLines(e)) eye(e.clientY); });
  document.addEventListener("pointerleave", (e) => { if (e.target === document.documentElement && N.eyeY != null) eye(null); }, true);
  // the wheel over the lines scrolls the chat (the lines follow the question in view; the keyboard's list scrolls
  // itself)
  document.addEventListener("wheel", (e) => {
    const box = $("#chat-msgs"); if (!box || e.ctrlKey || !onLines(e)) return;
    e.preventDefault();
    if (e.deltaY < 0 && box.scrollTop > 0) S.chat.follow = false;          // (up: no longer following the answer)
    box.scrollTop += e.deltaMode === 1 ? e.deltaY * 18 : e.deltaMode === 2 ? e.deltaY * box.clientHeight : e.deltaY;
  }, { passive: false });
  document.addEventListener("focusin", (e) => { if ($("#chat-rail")) openList(!!onRail(e)); });
  function railKey(e) {                // in the lines or their list: the arrows, Enter, Escape (true: the key was theirs)
    const el = $("#chat-rail"), items = [...el.querySelectorAll(".nv-item")], k = items.indexOf(document.activeElement);
    const to = { ArrowDown: k + 1, ArrowUp: k - 1, Home: 0, End: items.length - 1 }[e.key];
    if (e.key === "Escape") { openList(false); const ta = $("#chat-input"); if (ta) ta.focus({ preventScroll: true }); else document.activeElement.blur(); return true; }
    if (k < 0 && (e.key === "Enter" || e.key === " " || e.key.startsWith("Arrow"))) { openList(true); ($(".nv-item.on", el) || items[0]).focus({ preventScroll: true }); showItem(el); return true; }
    if (to == null) return false;
    const it = items[Math.max(0, Math.min(items.length - 1, to))];
    it.focus({ preventScroll: true }); it.scrollIntoView({ block: "nearest" });
    return true;
  }

  // ------------------------------------------------------------------ Ctrl+F
  // open: the bar is there, for chat ``id``; hits: [{ seq, k (its place in that message), el, ranges }]; i: the one
  // shown; want: what a search result opens its chat with
  const F = { open: false, id: null, q: "", hits: [], i: -1, want: null, watch: null, timer: 0 };
  const paints = () => !!(window.CSS && CSS.highlights && typeof Highlight === "function");
  // what isn't the message's own words: buttons, cards, drawings, formulas (a formula parts the words around it)
  const NOT_TEXT = "button, select, input, textarea, script, style, svg, template, iframe, .math, .math-display, .math-block, .math-src, .katex, .act-cards, .chat-draw, [hidden], [aria-hidden='true']";
  const BLOCKS = /^(P|DIV|LI|UL|OL|H[1-6]|TD|TH|TR|TABLE|PRE|BLOCKQUOTE|DT|DD|SUMMARY|DETAILS|HR|SECTION)$/;
  const GAP = "\uFFFC";
  // a message's passages (paragraphs, list lines, table cells), each the text as it reads with where its pieces are
  function passages(root, seq) {
    const out = []; let cur = null;
    const next = () => { cur = { seq, el: null, text: "", parts: [] }; out.push(cur); };
    const read = (el) => {
      for (const n of el.childNodes) {
        if (n.nodeType === 3) {
          const raw = n.data, text = raw.normalize("NFC");               // (matched as match.js preps it)
          let map = null;
          if (text !== raw) { map = []; let i = 0; for (const c of raw.match(/[\s\S][\u0300-\u036f]*/g) || []) { const p = c.normalize("NFC"); for (let j = 0; j < p.length; j++) map.push(i + Math.min(j, c.length - 1)); i += c.length; } }
          cur.el = cur.el || el;
          cur.parts.push({ n, at: cur.text.length, len: map ? map.length : raw.length, map });
          cur.text += map ? (raw.match(/[\s\S][\u0300-\u036f]*/g) || []).map((c) => c.normalize("NFC")).join("") : raw;
        } else if (n.nodeType === 1) {
          if (n.matches(NOT_TEXT)) cur.text += GAP;
          else if (n.tagName === "BR") cur.text += "\n";
          else if (n.parentNode.tagName === "DETAILS" && !n.parentNode.open && n.tagName !== "SUMMARY") continue;
          else if (n.checkVisibility && !n.checkVisibility()) continue;
          else if (BLOCKS.test(n.tagName)) { next(); read(n); next(); }
          else read(n);
        }
      }
    };
    next(); read(root);
    return out.filter((p) => p.parts.length && p.text.trim());
  }
  function rangeOf(p, s, e) {
    const a = p.parts.find((x) => s < x.at + x.len), b = [...p.parts].reverse().find((x) => e > x.at);
    if (!a || !b) return null;
    const raw = (x, i) => (x.map ? (i < x.map.length ? x.map[i] : x.n.data.length) : i);
    const r = document.createRange();
    r.setStart(a.n, raw(a, Math.max(0, s - a.at))); r.setEnd(b.n, raw(b, Math.min(b.len, e - b.at)));
    return r;
  }
  // every place the words are: where a passage has them side by side ("total probability"), each such place; else the
  // passage with all of them, once; with no passage like that, those with some of them
  function find(at, q) {
    const all = [];
    for (const m of at.c.messages) {
      const n = m.text ? nodeOf(at.box, m.seq) : null;
      const root = n && (m.role === "user" ? $(".bubble", n) : $(".ai-body > .md", n));
      if (root) all.push(...passages(root, m.seq));
    }
    if (q.length < 2) return [];
    const m = window.Match.query(q, all.map((p) => p.text)), got = all.map((p) => m.match(p.text)), every = got.some((g) => g.every);
    const hits = [], count = {};
    all.forEach((p, i) => {
      if (every ? !got[i].every : !got[i].some) return;
      const joined = [];
      for (const [s, e] of got[i].marks) {
        const last = joined[joined.length - 1];
        if (last && s <= last[1] + 2 && /^[\s\-–#.]*$/.test(p.text.slice(last[1], s))) last[1] = Math.max(last[1], e); else joined.push([s, e]);
      }
      const has = joined.map(([s, e]) => ({ s, e, m: m.match(p.text.slice(s, e)) })).filter((x) => x.m.some);       // (not a lone "the")
      const whole = has.filter((x) => x.m.every);
      const places = whole.length ? whole.map((x) => [x]) : has.length ? [has] : [];
      for (const pl of places) {
        const ranges = pl.map((x) => rangeOf(p, x.s, x.e)).filter(Boolean);
        if (ranges.length) hits.push({ seq: p.seq, k: count[p.seq] = (count[p.seq] || 0) + 1, el: p.el, ranges });
      }
    });
    return hits;
  }
  function run(keep) {               // keep: the messages changed, not the words: the same place stays the one shown
    clearTimeout(F.timer); F.timer = 0;
    const at = shown(), was = F.hits[F.i];
    if (!at || !F.open) return;
    F.hits = find(at, F.q.trim());
    if (keep && was) {
      F.i = F.hits.findIndex((h) => h.seq === was.seq && h.k === was.k);
      if (F.i < 0) F.i = Math.max(0, F.hits.findIndex((h) => h.seq >= was.seq));
    } else F.i = F.hits.length ? 0 : -1;
    if (!F.hits.length) F.i = -1;
    paint();
  }
  function paint() {
    const now = F.hits[F.i];
    if (paints()) {
      if (!F.hits.length) ["chat-find", "chat-find-now"].forEach((k) => CSS.highlights.delete(k));
      else {
        CSS.highlights.set("chat-find", new Highlight(...F.hits.filter((h) => h !== now).flatMap((h) => h.ranges)));
        const on = new Highlight(...now.ranges); on.priority = 1;
        CSS.highlights.set("chat-find-now", on);
      }
    } else {
      document.querySelectorAll(".msg.nv-hit").forEach((x) => x.classList.remove("nv-hit"));
      const at = now && shown(), n = at && nodeOf(at.box, now.seq); if (n) n.classList.add("nv-hit");
    }
    const el = $("#chat-find .nv-count"), typed = F.q.trim().length > 1;
    if (el) el.textContent = now ? t("{n} of {total}", { n: t.num(F.i + 1), total: t.num(F.hits.length) }) : typed ? t("No match.") : "";
    document.querySelectorAll("#chat-find .nv-step").forEach((b) => { b.disabled = !now; });
  }
  function show() {                  // the place shown, in view: a third down, unless it is in view already
    const at = shown(), h = F.hits[F.i]; if (!at || !h) return;
    const b = at.box, r = h.ranges[0].getBoundingClientRect(), v = b.getBoundingClientRect();
    for (let x = h.el; x && x !== b; x = x.parentElement) {            // (a wide table or a line of code scrolls by itself)
      if (x.scrollWidth > x.clientWidth + 1) { const xr = x.getBoundingClientRect(); if (r.left < xr.left || r.right > xr.right) x.scrollLeft += r.left - xr.left - 40; }
    }
    N.pin = null;
    St.chatGo(r.top > v.top + 60 && r.bottom < v.bottom - 40 ? b.scrollTop : overBox(b, r) - b.clientHeight / 3);
  }
  function step(d) { if (!F.hits.length) return; F.i = (F.i + d + F.hits.length) % F.hits.length; paint(); show(); }
  function typed(q) {
    F.q = q; run(false);
    const at = shown(); if (!at || !F.hits.length) return;
    const top = at.box.getBoundingClientRect().top;          // from where the student is, as a browser's find
    const i = F.hits.findIndex((h) => h.ranges[0].getBoundingClientRect().top >= top);
    F.i = Math.max(0, i); paint(); show();
  }
  function bar(at) {
    const el = document.createElement("div"), btn = (act, icon, tip, cls = "") => `<button type="button" class="btn ghost icon sm ${cls}" data-act="${act}" title="${esc(tip)}" aria-label="${esc(tip)}">${I(icon, "sm")}</button>`;
    el.id = "chat-find"; el.className = "nv-find"; el.setAttribute("role", "search");
    el.innerHTML = `<input class="input sm" id="nv-q" data-act="nv-q" placeholder="${esc(t("Find in this chat"))}" aria-label="${esc(t("Find in this chat"))}" autocomplete="off" spellcheck="false" value="${esc(F.q)}">
      <span class="nv-count" role="status"></span>${btn("nv-prev", "chevron-up", t("Previous match (Shift+Enter)"), "nv-step")}${btn("nv-next", "chevron-down", t("Next match (Enter)"), "nv-step")}${btn("nv-close", "x", t("Close"))}`;
    at.layout.appendChild(el);
    if (F.watch) F.watch.disconnect();
    if (typeof MutationObserver === "function") {          // an answer comes, a list in it opens: looked through again
      F.watch = new MutationObserver(() => { if (!F.timer) F.timer = setTimeout(() => run(true), 120); });
      F.watch.observe($("#chat-main"), { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["open"] });
    }
    placeBar(at);
  }
  const placeBar = (at) => { const el = $("#chat-find"); if (el) put(el, at, 8); };
  function open() {
    const at = shown(); if (!at) return false;
    if (!F.open) { F.open = true; F.id = at.c.id; F.hits = []; F.i = -1; bar(at); if (F.q) typed(F.q); }
    const q = $("#nv-q"); if (q) { q.focus({ preventScroll: true }); q.select(); }
    return true;
  }
  function close() {
    const el = $("#chat-find"), inside = !!el && el.contains(document.activeElement);
    F.open = false; F.hits = []; F.i = -1; clearTimeout(F.timer); F.timer = 0;
    if (F.watch) { F.watch.disconnect(); F.watch = null; }
    paint();
    if (el) el.remove();
    if (inside) { const ta = $("#chat-input"); if (ta) ta.focus({ preventScroll: true }); }
  }
  function fromSearch(at) {          // the chat a search result opened: its words filled in, at the first of them
    F.q = F.want.q;
    if (F.open) close();
    F.open = true; F.id = at.c.id; bar(at); run(false);
    const found = F.hits.length > 0;
    F.want = null;
    if (!found) { F.q = ""; close(); const ta = $("#chat-input"); if (ta) ta.focus({ preventScroll: true }); return; }      // (only its name has them)
    show();
    const q = $("#nv-q"); q.focus({ preventScroll: true });
    setTimeout(() => { if (F.open && F.i === 0 && St.chatHeld()) show(); }, 400);          // (its pictures and fonts are in)
  }
  St.inputs["nv-q"] = (el) => typed(el.value);
  Object.assign(A, { "nv-prev": () => step(-1), "nv-next": () => step(1), "nv-close": () => close() });

  const inTheWay = () => { const o = $("#overlay"); return !!((o && o.innerHTML) || $("#ask") || $("#cf-viewer") || $("#copy-fail")); };       // a dialog, a file opened over the chat
  window.addEventListener("keydown", (e) => {          // (before the page's own keys)
    if (S.view.name !== "chat" || e.isComposing || inTheWay()) return;
    const on = e.target && e.target.closest ? e.target : null, mine = () => { e.preventDefault(); e.stopPropagation(); };
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "f") { if (open()) mine(); return; }
    if (e.key === "F3" && shown()) { mine(); if (F.open && F.hits.length) step(e.shiftKey ? -1 : 1); else open(); return; }
    if (on && on.closest("#chat-rail") && !e.ctrlKey && !e.altKey) { if (railKey(e)) mine(); return; }
    if (!F.open) return;
    if (e.key === "Enter" && on && on.id === "nv-q") { mine(); step(e.shiftKey ? -1 : 1); }
    else if (e.key === "Escape" && !$("#menu") && !$(".cmd-menu") && !S.qpOpen) { mine(); close(); }
  }, true);

  // drawn with the whole page: a find from Search waits for the next frame (go() puts the view where it was left first)
  const drawn = () => (F.want ? sync() : draw());
  // typing: the find field has the focus (or is about to), so the question box doesn't take it
  St.chatNav = { sync, draw: drawn, label, pending: () => !!F.want, findIn: (id, q) => { F.want = String(q || "").trim().length > 1 ? { id, q: String(q).trim() } : null; },
    typing: () => !!F.want || !!(document.activeElement && document.activeElement.id === "nv-q"), state: F };
})();
