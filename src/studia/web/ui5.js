/* IEUStudia 5.0: the controls every page shares, in the app's own look (ui5.css).
 *  - Dropdowns: every <select> opens the app's own list instead of Windows' one. The <select> stays in the page as it
 *    was written (its value, its "change", its data-act and id), so the pages and their tests don't change: only its
 *    list is ours. Mouse, arrows, Home/End, PageUp/PageDown, Enter, Space, Escape, Tab and typing a name's first
 *    letters work as in a list of Windows; the list sits on top of everything, under (or over) its box, in the window.
 *  - Tooltips: a title (and a data-tip) shows as the app's small bubble after a short wait, and on a key's focus too;
 *    the title is kept as data-tt once the mouse is on it, so the browser's own yellow box never shows. A title the
 *    page writes again, empties or takes away later is followed (the bubble never says an old one).
 *  - St.cap: a name shown with its first letter big (a YouTube title, a topic) when it starts with a small one. */
(function () {
  "use strict";
  const St = window.Studia || (window.Studia = {});
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  // ------------------------------------------------------------------ the first letter
  // only a first word written all in small letters: "iPhone", "eBay", "mRNA" or "pH" are written so on purpose; a link
  // stays as it is. Turkish rules (i → İ) when the text has Turkish letters. lang: "tr" or "en" when known; "ui" for a
  // course's or the AI's own words (a week's topic, a topic's name): Turkish rules in the Turkish app unless the text
  // looks English ("integral alma" → "İntegral alma", "inverse laplace transform" stays English). A YouTube title gets
  // none: a Turkish app shows English titles too ("iphone review" → "Iphone review", never "İphone")
  const TR_LETTERS = /[çğıöşüÇĞİÖŞÜ]/;
  const EN_LOOK = /[qwx]|th|sh|ph|ck|tion|sion|ing\b|ce\b|\b(?:the|of|and|to|in|on|at|by|for|with|from|an?|is|or|vs)\b/i;
  const uiTr = () => /^tr/i.test(document.documentElement.lang || "");
  St.cap = (s, lang) => {
    const text = String(s == null ? "" : s);
    const m = /^([\s"'“‘«(\[¿¡#*-]*)(\p{Ll})([^\s]*)/u.exec(text);
    if (!m || /\p{Lu}/u.test(m[3]) || /^(?:https?:|www\.)/i.test(text.trim())) return text;
    const tr = lang === "tr" || (lang !== "en" && (TR_LETTERS.test(text) || (lang === "ui" && uiTr() && !EN_LOOK.test(text))));
    const big = m[2].toLocaleUpperCase(tr ? "tr" : "en");
    return m[1] + big + text.slice(m[1].length + m[2].length);
  };

  // ------------------------------------------------------------------ dropdowns
  const DD = { sel: null, box: null, items: [], at: -1, typed: "", typedAt: 0, watch: 0 };
  const own = (sel) => sel && sel.tagName === "SELECT" && !sel.multiple && !(sel.size > 1) && !sel.hasAttribute("data-native");
  const usable = (o) => o && !o.disabled && !(o.parentElement && o.parentElement.tagName === "OPTGROUP" && o.parentElement.disabled);
  St.dropdown = { isOpen: () => !!DD.sel, select: () => DD.sel, close: () => close() };

  function open(sel) {
    if (!own(sel) || sel.disabled) return;
    if (DD.sel) close();
    hideTip();
    const opts = [...sel.options];
    if (!opts.length) return;
    const box = document.createElement("div");
    box.className = "dd-list"; box.id = "dd-list"; box.setAttribute("role", "listbox"); box.tabIndex = -1;
    const lab = sel.labels && [...sel.labels].find((l) => !l.contains(sel));        // (a label around it has the options' words too)
    const name = sel.getAttribute("aria-label") || (lab ? lab.textContent.trim() : "");
    if (name) box.setAttribute("aria-label", name);
    let html = "", group = null;
    opts.forEach((o, i) => {
      const g = o.parentElement && o.parentElement.tagName === "OPTGROUP" ? o.parentElement : null;
      if (g !== group) { group = g; if (g) html += `<div class="dd-group" role="presentation">${esc(g.label)}</div>`; }
      if (o.hidden) return;
      const on = i === sel.selectedIndex;
      html += `<div class="dd-opt${on ? " on" : ""}${usable(o) ? "" : " off"}" role="option" id="dd-opt-${i}" data-i="${i}" aria-selected="${on}"${usable(o) ? "" : ' aria-disabled="true"'}>`
        + `<span class="dd-t">${esc(o.label || o.textContent)}</span>${on ? `<span class="dd-ok" aria-hidden="true">${St.I ? St.I("check", "sm") : "✓"}</span>` : ""}</div>`;
    });
    box.innerHTML = html;
    if (sel.closest(".eff-chip, .sm") || sel.classList.contains("sm")) box.classList.add("small");
    box.addEventListener("pointerdown", (e) => e.preventDefault());          // the focus stays on the box it belongs to
    box.addEventListener("click", (e) => { const o = e.target.closest(".dd-opt"); if (o && !o.classList.contains("off")) choose(+o.dataset.i); });
    box.addEventListener("pointermove", (e) => { const o = e.target.closest(".dd-opt"); if (o && !o.classList.contains("off") && +o.dataset.i !== DD.at) mark(+o.dataset.i, false); });
    document.body.appendChild(box);
    DD.sel = sel; DD.box = box; DD.items = [...box.querySelectorAll(".dd-opt")];
    sel.setAttribute("aria-expanded", "true"); sel.setAttribute("aria-controls", "dd-list");
    sel.classList.add("dd-open");
    place();
    mark(sel.selectedIndex >= 0 ? sel.selectedIndex : first(1), true);
    if (document.activeElement !== sel) sel.focus({ preventScroll: true });
    // (the page drawn again under it, the box gone or turned off: the list goes too)
    DD.watch = setInterval(() => { if (!DD.sel || !DD.sel.isConnected || DD.sel.disabled || !DD.sel.getClientRects().length) close(); }, 200);
  }
  function close(focusBack) {
    const sel = DD.sel;
    clearInterval(DD.watch);
    if (DD.box) DD.box.remove();
    DD.sel = null; DD.box = null; DD.items = []; DD.at = -1; DD.typed = "";      // (a name typed ends with its list)
    if (!sel) return;
    sel.setAttribute("aria-expanded", "false"); sel.removeAttribute("aria-activedescendant"); sel.removeAttribute("aria-controls");
    sel.classList.remove("dd-open");
    if (focusBack && sel.isConnected) sel.focus({ preventScroll: true });
  }
  // under its box, or over it when the window has more room there; as wide as the box at least, kept in the window
  function place() {
    const sel = DD.sel, box = DD.box; if (!sel || !box) return;
    const r = sel.getBoundingClientRect(), W = window.innerWidth, H = window.innerHeight, gap = 6;
    box.style.minWidth = Math.max(150, Math.round(r.width)) + "px";
    box.style.maxHeight = "";
    const below = H - r.bottom - gap - 8, above = r.top - gap - 8;
    const want = Math.min(box.scrollHeight, 340);
    const down = below >= want || below >= above;
    box.style.maxHeight = Math.max(120, Math.min(340, down ? below : above)) + "px";
    const h = box.offsetHeight, w = box.offsetWidth;
    box.style.left = Math.round(Math.max(8, Math.min(W - w - 8, r.left))) + "px";
    box.style.top = Math.round(down ? Math.min(r.bottom + gap, H - h - 8) : Math.max(8, r.top - gap - h)) + "px";
    box.classList.toggle("up", !down);
  }
  const optAt = (i) => DD.items.find((x) => +x.dataset.i === i);
  function mark(i, center) {
    if (!DD.sel || i < 0) return;
    const el = optAt(i); if (!el) return;
    DD.items.forEach((x) => x.classList.toggle("at", x === el));
    DD.at = i;
    DD.sel.setAttribute("aria-activedescendant", el.id);
    const b = DD.box, top = el.offsetTop, bottom = top + el.offsetHeight;
    if (center) b.scrollTop = Math.max(0, top - (b.clientHeight - el.offsetHeight) / 2);
    else if (top < b.scrollTop) b.scrollTop = top - 4;
    else if (bottom > b.scrollTop + b.clientHeight) b.scrollTop = bottom - b.clientHeight + 4;
  }
  // the usable options in order (their index in the <select>)
  const order = () => DD.items.filter((x) => !x.classList.contains("off")).map((x) => +x.dataset.i);
  function first(dir) { const o = order(); return dir > 0 ? (o[0] ?? -1) : (o[o.length - 1] ?? -1); }
  function step(n) {
    const o = order(); if (!o.length) return;
    const k = o.indexOf(DD.at);
    mark(o[Math.max(0, Math.min(o.length - 1, (k < 0 ? (n > 0 ? -1 : o.length) : k) + n))], false);
  }
  function choose(i) {
    const sel = DD.sel; if (!sel) return;
    const o = sel.options[i];
    close(true);
    if (!usable(o) || i === sel.selectedIndex) return;
    sel.selectedIndex = i;
    sel.dispatchEvent(new Event("input", { bubbles: true }));
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  }
  // typing a name's first letters goes to it (the same letter again: the next one with it)
  function typeAhead(sel, ch) {
    const now = Date.now();
    DD.typed = now - DD.typedAt > 700 ? ch : DD.typed + ch; DD.typedAt = now;
    const lang = /^tr/i.test(document.documentElement.lang || "") ? "tr" : "en";
    const low = (s) => String(s).trim().toLocaleLowerCase(lang);
    const want = low(DD.typed), same = [...want].every((c) => c === want[0]);
    const opts = [...sel.options], from = DD.sel ? DD.at : sel.selectedIndex;
    const ok = (o) => usable(o) && !o.hidden;
    const n = opts.length;
    const hit = (needle, start) => { for (let k = 0; k < n; k++) { const i = (start + k) % n; if (ok(opts[i]) && low(opts[i].label || opts[i].textContent).startsWith(needle)) return i; } return -1; };
    let i = hit(want, Math.max(0, from));
    if (same) i = hit(want[0], Math.max(0, from) + 1);         // f, f, f: the next f each time
    if (i < 0) return;
    if (!DD.sel) open(sel);
    mark(i, false);
  }
  // mouse: the box opens our list, not Windows' one (a second press closes it)
  document.addEventListener("mousedown", (e) => {
    const sel = e.target && e.target.closest && e.target.closest("select");
    if (DD.sel && DD.box && !DD.box.contains(e.target) && sel !== DD.sel) close();
    if (!own(sel) || e.button !== 0) return;
    e.preventDefault();
    if (DD.sel === sel) { close(true); return; }
    sel.focus({ preventScroll: true });
    open(sel);
  }, true);
  // the keys: before every page's own (Escape closes the list, not the dialog under it)
  window.addEventListener("keydown", (e) => {
    const sel = e.target && e.target.tagName === "SELECT" ? e.target : null;
    if (!own(sel) || e.ctrlKey || e.metaKey) return;
    const k = e.key, isOpen = DD.sel === sel;
    const handled = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (!isOpen) {
      if (["ArrowDown", "ArrowUp", "Enter", " ", "F4", "Home", "End", "PageDown", "PageUp"].includes(k) && !(k === " " && Date.now() - DD.typedAt < 700 && DD.typed)) {
        handled(); open(sel);
        if (k === "Home") mark(first(1), true); else if (k === "End") mark(first(-1), true);
        return;
      }
      if (k.length === 1 && !e.altKey && /\S/.test(k)) { handled(); typeAhead(sel, k); }
      return;
    }
    if (k === "Escape") { handled(); close(true); return; }
    if (k === "Tab") { const i = DD.at; e.stopImmediatePropagation(); choose(i); return; }      // (the browser moves on)
    if (k === "Enter" || (k === " " && !(Date.now() - DD.typedAt < 700 && DD.typed))) { handled(); choose(DD.at); return; }
    if (k === "ArrowDown") { handled(); if (e.altKey) choose(DD.at); else step(1); return; }
    if (k === "ArrowUp") { handled(); if (e.altKey) choose(DD.at); else step(-1); return; }
    if (k === "PageDown") { handled(); step(8); return; }
    if (k === "PageUp") { handled(); step(-8); return; }
    if (k === "Home") { handled(); mark(first(1), false); return; }
    if (k === "End") { handled(); mark(first(-1), false); return; }
    if (k.length === 1 && !e.altKey) { handled(); typeAhead(sel, k); return; }
    if (k === "ArrowLeft" || k === "ArrowRight") handled();
  }, true);
  document.addEventListener("focusout", (e) => { if (DD.sel && e.target === DD.sel) setTimeout(() => { if (DD.sel && document.activeElement !== DD.sel) close(); }, 0); });
  window.addEventListener("blur", () => close());
  window.addEventListener("resize", () => close());
  // a scroll the student makes (the wheel or a finger outside the list; a press outside closes it anyway) closes it.
  // One the page makes by itself (the course page's jump to this week, a chat answer coming in, a smooth scrollIntoView)
  // moves the list with its box; only a box scrolled out of sight closes it
  const outside = (e) => !!DD.sel && !(DD.box && DD.box.contains(e.target));
  ["wheel", "touchmove"].forEach((ev) => document.addEventListener(ev, (e) => { if (outside(e)) close(); }, { capture: true, passive: true }));
  function inSight(el) {
    const r = el.getBoundingClientRect();
    if (r.bottom <= 0 || r.top >= window.innerHeight) return false;
    for (let p = el.parentElement; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
      if (getComputedStyle(p).overflowY === "visible") continue;
      const q = p.getBoundingClientRect();
      if (r.bottom <= q.top || r.top >= q.bottom) return false;
    }
    return true;
  }
  document.addEventListener("scroll", (e) => { if (outside(e)) { if (inSight(DD.sel)) place(); else close(); } }, { capture: true, passive: true });

  // ------------------------------------------------------------------ tooltips
  const TIP = { el: null, on: null, at: null, timer: 0, watch: 0, mouse: null };
  const WAIT = 450, WAIT_KEY = 120;
  // what it says: its title as it is now, else the one moved away (data-tt), else data-tip. Teach me's round button says
  // its short label (data-tip): its long sentence is for a screen reader
  const tipOf = (el) => {
    const tip = (el.getAttribute("data-tip") || "").trim();
    if (tip && el.matches(".teach-pop.dot")) return tip;
    return ((el.getAttribute("title") || "").trim() || (el.getAttribute("data-tt") || "").trim() || tip);
  };
  const holder = (el) => (el && el.closest ? el.closest("[title], [data-tt], [data-tip]") : null);
  // the title (of the element and those around it) moves to data-tt: the browser shows none, ours shows it. A button
  // named only by its title keeps the name for a screen reader (aria-label); another keeps it as its description.
  // data-tt-aria remembers which of the two is ours, so it follows the title (written again, emptied or taken away)
  const ours = new WeakSet();          // a title adopt() took away itself (not the page's code)
  const ourAria = new WeakMap();       // how many aria changes of an element are ours, not yet seen by the observer
  const setAria = (x, k, v) => {
    if (v == null && !x.hasAttribute(k)) return;                       // (no change, no record to count)
    ourAria.set(x, (ourAria.get(x) || 0) + 1);
    if (v == null) x.removeAttribute(k); else x.setAttribute(k, v);
  };
  function sayAria(x, said) {
    let k = x.getAttribute("data-tt-aria");
    if (k) { setAria(x, k, said); return; }
    if (!x.hasAttribute("aria-label") && !x.hasAttribute("aria-labelledby") && !x.textContent.trim()) k = "aria-label";
    else if (!x.hasAttribute("aria-description") && !(x.getAttribute("aria-describedby") || "").replace("tip5", "").trim()) k = "aria-description";
    if (k) { setAria(x, k, said); x.setAttribute("data-tt-aria", k); }
  }
  function adoptOne(x) {
    const said = x.getAttribute("title");
    if (said == null || !said.trim()) return;
    x.setAttribute("data-tt", said);
    sayAria(x, said);
    ours.add(x);
    x.removeAttribute("title");
  }
  function adopt(el) { for (let x = el; x && x.nodeType === 1; x = x.parentElement) adoptOne(x); }
  // the page took its title away: nothing is said any more (its aria too, unless the page wrote that itself)
  function drop(x, keepAria) {
    x.removeAttribute("data-tt");
    const k = x.getAttribute("data-tt-aria");
    if (k) { if (!keepAria) setAria(x, k, null); x.removeAttribute("data-tt-aria"); }
  }
  function tipBox() {
    if (TIP.el && TIP.el.isConnected) return TIP.el;
    const b = document.createElement("div");
    b.className = "tip5"; b.id = "tip5"; b.setAttribute("role", "tooltip");
    document.body.appendChild(b);
    return (TIP.el = b);
  }
  function showTip(el) {
    const text = tipOf(el);
    if (!text || DD.sel || !el.isConnected) { hideTip(); return; }
    const b = tipBox();
    if (b.textContent !== text) b.textContent = text;
    b.classList.remove("on", "below");
    b.style.left = "0px"; b.style.top = "0px";
    const r = el.getBoundingClientRect(), W = window.innerWidth, H = window.innerHeight;
    const w = b.offsetWidth, h = b.offsetHeight, gap = 8;
    // over it; under it when there is no room, or for a course cover's buttons (over them it would hide the course's name)
    const under = !!el.closest(".cover .hero-acts, [data-tip-below]") && r.bottom + gap + h <= H - 6;
    let top = r.top - h - gap, below = false;
    if (top < 6 || under) { top = Math.max(6, Math.min(H - h - 6, r.bottom + gap)); below = true; }
    const left = Math.max(6, Math.min(W - w - 6, r.left + r.width / 2 - w / 2));
    b.style.left = Math.round(left) + "px"; b.style.top = Math.round(top) + "px";
    b.classList.toggle("below", below);
    b.classList.add("on");
    TIP.on = el; TIP.at = [Math.round(r.left), Math.round(r.top)];
    el.setAttribute("aria-describedby", "tip5");
    clearInterval(TIP.watch);
    TIP.watch = setInterval(() => { if (!TIP.on || !TIP.on.isConnected) hideTip(); }, 250);
  }
  function hideTip() {
    clearTimeout(TIP.timer); clearInterval(TIP.watch);
    if (TIP.on && TIP.on.getAttribute("aria-describedby") === "tip5") TIP.on.removeAttribute("aria-describedby");
    TIP.on = null; TIP.at = null;
    if (TIP.el) TIP.el.classList.remove("on");
  }
  function later(el, ms) {
    clearTimeout(TIP.timer);
    if (TIP.on && TIP.on !== el) hideTip();
    TIP.timer = setTimeout(() => showTip(el), TIP.el && TIP.el.classList.contains("on") ? 60 : ms);
  }
  document.addEventListener("mouseover", (e) => {
    adopt(e.target);
    const el = holder(e.target);
    TIP.mouse = el;
    if (!el || !tipOf(el)) { if (!TIP.on || !TIP.on.contains(e.target)) hideTip(); return; }
    if (el !== TIP.on) later(el, WAIT);
  }, true);
  document.addEventListener("mouseout", (e) => {
    const to = e.relatedTarget;
    if (TIP.mouse && (!to || !TIP.mouse.contains(to))) { if (TIP.on === TIP.mouse) hideTip(); else clearTimeout(TIP.timer); TIP.mouse = null; }
  }, true);
  // a key's focus shows it too (a click's focus doesn't: the mouse has its own): its own, or that of what is around only
  // it (a chip's <label title> around its <select>), not a card's around many buttons
  const FOCUSABLE = "a[href], button, input, select, textarea, [tabindex]:not([tabindex='-1'])";
  document.addEventListener("focusin", (e) => {
    const el = holder(e.target);
    let keyed = false;
    try { keyed = e.target.matches(":focus-visible"); } catch (x) { /* an old engine */ }
    const wraps = !!el && el !== e.target && el.querySelectorAll(FOCUSABLE).length === 1;
    if (el && keyed && tipOf(el) && (el === e.target || wraps)) later(el, WAIT_KEY);
  });
  document.addEventListener("focusout", (e) => { if (TIP.on && TIP.on === holder(e.target) && TIP.mouse !== TIP.on) hideTip(); });
  ["pointerdown", "wheel"].forEach((ev) => document.addEventListener(ev, hideTip, { capture: true, passive: true }));
  // (a scroll that moves it: a part of the page scrolling by itself beside it, a chat's answer coming in, or a late
  // scroll event from focusing the element before the bubble appeared, leaves it)
  document.addEventListener("scroll", (e) => {
    if (!TIP.on || (e.target !== document && !(e.target.contains && e.target.contains(TIP.on)))) return;
    const r = TIP.on.getBoundingClientRect();
    if (!TIP.at || Math.round(r.left) !== TIP.at[0] || Math.round(r.top) !== TIP.at[1]) hideTip();
  }, { capture: true, passive: true });
  document.addEventListener("keydown", (e) => { if (TIP.on && (e.key === "Escape" || e.key === "Tab")) hideTip(); }, true);
  window.addEventListener("blur", hideTip);
  // a title the page writes, empties or takes away (an estimate being worked out, a level's words): what the bubble and a
  // screen reader say follows it, hovered or not. Moved away at once only under the mouse (the browser's own box would
  // show); elsewhere it stays a title until then, read first
  if (window.MutationObserver) {
    new MutationObserver((list) => {
      const titled = new Map(), aria = new Set();          // (the title each had before its last change; the aria the page wrote)
      for (const m of list) {
        const x = m.target;
        if (x.nodeType !== 1) continue;
        if (m.attributeName === "title") { titled.set(x, m.oldValue); continue; }
        const n = ourAria.get(x) || 0;
        if (n > 0) ourAria.set(x, n - 1); else aria.add(x);
      }
      for (const [x, was] of titled) {
        const mine = ours.has(x) && was === x.getAttribute("data-tt");     // (its last change was adopt's own move)
        ours.delete(x);
        const said = x.getAttribute("title");
        if (said != null && said.trim()) {
          let hovered = false;
          try { hovered = x.matches(":hover"); } catch (err) { /* not in the page */ }
          if (hovered || TIP.on === x) adoptOne(x);
          else { x.removeAttribute("data-tt"); if (x.hasAttribute("data-tt-aria")) sayAria(x, said); }
        } else if (said != null || !mine) drop(x, aria.has(x));
        if (TIP.on === x) { if (tipOf(x)) showTip(x); else hideTip(); }
      }
    }).observe(document.documentElement, { attributes: true, attributeOldValue: true, attributeFilter: ["title", "aria-label", "aria-description"], subtree: true });
  }
  St.tip = { show: showTip, hide: hideTip, adopt, shown: () => TIP.on };
})();
