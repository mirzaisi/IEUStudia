/* IEUStudia 5.0: the app's own day and time pickers (datetime5.css), in the look of ui5.js's dropdowns.
 *  - Every <input type="date"> and <input type="time"> (unless data-native) stays in the page as it was written: its
 *    value ("2026-12-15", "14:30"), its id and name, its "input" and "change", its required, min and max. It is only
 *    hidden under a box of ours drawn in its place, so the pages, their forms and their tests don't change. A value the
 *    page writes into it (el.value = …) shows in our box at once.
 *  - A day: the box says it in words ("Tue 15 Dec 2026", "15 Ara 2026 Sal") and opens a month: Monday first, today
 *    marked, the days before min or after max not pickable. Arrows move a day or a week, PageUp/PageDown a month (with
 *    Shift a year), Home/End to the week's ends, Enter or Space picks, Escape closes (not the dialog under it), Tab
 *    stays in it. The mouse picks a day; ‹ › go a month.
 *  - A time: hours and minutes, 24 h. Typed ("930" or "9:30" → 09:30) or moved with ↑ ↓ (the part the caret is in);
 *    the clock beside it (or Alt+↓, F4) opens the hours and minutes to click (an hour picked there is kept once a
 *    minute is, or the box is left; Escape takes it back).
 *  The month and the times sit on top of everything, under (or over) their box, inside the window. */
(function () {
  "use strict";
  const St = window.Studia || (window.Studia = {});
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const icon = (n) => (window.LSIcons ? window.LSIcons.svg(n, "sm") : "");
  const VALUE = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
  const raw = (el) => VALUE.get.call(el);

  // ------------------------------------------------------------------ days
  const pad = (n) => String(n).padStart(2, "0");
  const isoOf = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const dayOf = (s) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || ""));
    if (!m) return null;
    const d = new Date(+m[1], +m[2] - 1, +m[3]);
    return d.getMonth() === +m[2] - 1 ? d : null;
  };
  const addDays = (iso, n) => { const d = dayOf(iso); d.setDate(d.getDate() + n); return isoOf(d); };
  const addMonths = (iso, n) => {
    const d = dayOf(iso), day = d.getDate();
    d.setDate(1); d.setMonth(d.getMonth() + n);
    d.setDate(Math.min(day, new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate()));      // 31 Jan → 28 Feb
    return isoOf(d);
  };
  const today = () => isoOf(new Date());
  const loc = () => (window.t && t.lang && t.lang() === "tr" ? "tr" : "en-GB");
  const fmts = {};
  const say = (iso, o) => {
    const k = loc() + JSON.stringify(o);
    const out = (fmts[k] || (fmts[k] = new Intl.DateTimeFormat(loc(), o))).format(dayOf(iso));
    return loc() === "tr" ? out : out.replace(/\bSept\b/, "Sep").replace(",", "");
  };
  const SHORT = { weekday: "short", day: "numeric", month: "short", year: "numeric" };
  const LONG = { weekday: "long", day: "numeric", month: "long", year: "numeric" };
  const MONDAY = "2024-01-01";

  // ------------------------------------------------------------------ the boxes drawn over the page's inputs
  const ON = new WeakMap();          // the page's input → { kind, wrap, face, txt }
  const HELD = new WeakMap();        // our box → the page's input
  const kindOf = (el) => (el && el.tagName === "INPUT" && !el.hasAttribute("data-native") ? ({ date: "date", time: "time" })[(el.getAttribute("type") || "").toLowerCase()] : "") || "";
  const nameOf = (el) => {
    const lab = el.labels && [...el.labels].find((l) => !l.contains(el));
    return el.getAttribute("aria-label") || (lab ? lab.textContent.trim() : "");
  };

  function upgrade(el) {
    const kind = kindOf(el);
    if (!kind || ON.has(el) || !el.parentNode) return;
    const wrap = document.createElement("span");
    wrap.className = `dt5 dt5-${kind}`;
    el.parentNode.insertBefore(wrap, el);
    wrap.appendChild(el);
    const cls = [...el.classList].filter((c) => c !== "dt5-held").join(" ");
    let face, txt = null;
    if (kind === "date") {
      face = document.createElement("button");
      face.type = "button";
      face.className = `${cls || "input"} dt5-face`;
      face.setAttribute("aria-haspopup", "dialog"); face.setAttribute("aria-expanded", "false");
      face.innerHTML = `<span class="dt5-txt"></span><span class="dt5-ico" aria-hidden="true">${icon("calendar")}</span>`;
      txt = face.firstChild;
    } else {
      face = document.createElement("input");
      face.type = "text"; face.className = `${cls || "input"} dt5-face dt5-tface`;
      face.inputMode = "numeric"; face.autocomplete = "off"; face.spellcheck = false; face.maxLength = 5; face.placeholder = "--:--";
      const clock = document.createElement("button");
      clock.type = "button"; clock.className = "dt5-clock"; clock.tabIndex = -1; clock.title = t("Pick a time");
      clock.innerHTML = icon("clock");
      wrap.appendChild(face); wrap.appendChild(clock);
      clock.addEventListener("mousedown", (e) => e.preventDefault());           // (the focus stays where it is)
      clock.addEventListener("click", () => { if (P.el === el) { close(true); settle(el); } else if (!face.disabled) openTime(el); });
    }
    if (kind === "date") wrap.appendChild(face);
    if (el.id) face.id = `${el.id}-dt5`;            // (a dialog drawn again finds the focus on it: app.js placeOf)
    el.classList.add("dt5-held"); el.tabIndex = -1; el.setAttribute("aria-hidden", "true");
    ON.set(el, { kind, wrap, face, txt }); HELD.set(face, el);
    // the page writes a value: our box says it
    Object.defineProperty(el, "value", { configurable: true, get() { return raw(this); }, set(v) { VALUE.set.call(this, v); paint(this); } });
    el.addEventListener("focus", () => face.focus({ preventScroll: true }));       // its label, a form's check of required
    if (kind === "date") face.addEventListener("click", () => { if (P.el === el) close(true); else openDate(el); });
    else {
      face.addEventListener("input", () => typed(el));
      face.addEventListener("blur", () => { if (P.el !== el) settle(el); });
    }
    paint(el);
  }
  // what our box shows: the day in words, the time as typed (unless the page wrote another), the input's state
  function paint(el) {
    const o = ON.get(el); if (!o) return;
    const v = raw(el), name = nameOf(el);
    o.face.disabled = el.disabled;
    o.wrap.classList.toggle("off", el.disabled);
    if (o.kind === "date") {
      const has = !!dayOf(v);
      o.txt.textContent = has ? say(v, SHORT) : t("Pick a day");
      o.face.classList.toggle("empty", !has);
      o.face.setAttribute("aria-label", name ? `${name}: ${o.txt.textContent}` : o.txt.textContent);
    } else {
      if (timeOf(o.face.value, true) !== v) o.face.value = v;
      if (name) o.face.setAttribute("aria-label", name);
      if (el.required) o.face.required = true;
    }
  }
  // a new value from us: as the browser's own picker does, "input" then "change" on the page's input
  function commit(el, v) {
    if (raw(el) === v) { paint(el); return; }
    VALUE.set.call(el, v);
    paint(el);
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // ------------------------------------------------------------------ the open month or times
  const P = { el: null, box: null, kind: "", at: "", watch: 0, col: "h" };
  St.picker = { isOpen: () => !!P.el, input: () => P.el, close: () => close(), upgrade, scan: (root) => scan(root) };

  function shell(el, kind) {
    close();
    if (St.dropdown) St.dropdown.close();
    if (St.tip) St.tip.hide();
    const box = document.createElement("div");
    box.className = `dt5-pop dt5-${kind}-pop`; box.id = "dt5-pop";
    box.setAttribute("role", "dialog");
    const name = nameOf(el);
    if (name) box.setAttribute("aria-label", name);
    box.addEventListener("mousedown", (e) => { if (!e.target.closest("button")) e.preventDefault(); });
    document.body.appendChild(box);
    P.el = el; P.box = box; P.kind = kind;
    const o = ON.get(el);
    o.face.setAttribute("aria-expanded", "true"); o.face.classList.add("dt5-open");
    // (the page drawn again under it, its box gone or turned off: it goes too)
    P.watch = setInterval(() => { if (!P.el || !P.el.isConnected || P.el.disabled || !ON.get(P.el).face.getClientRects().length) close(); }, 200);
    return box;
  }
  function close(focusBack) {
    const el = P.el;
    clearInterval(P.watch);
    if (P.box) P.box.remove();
    P.el = null; P.box = null; P.kind = ""; P.at = "";
    if (!el) return;
    const o = ON.get(el);
    o.face.setAttribute("aria-expanded", "false"); o.face.classList.remove("dt5-open");
    if (focusBack && o.face.isConnected) o.face.focus({ preventScroll: true });
    if (o.kind === "time" && !focusBack) settle(el);
  }
  // under its box, or over it when the window has more room there; kept in the window
  function place() {
    if (!P.el || !P.box) return;
    const r = ON.get(P.el).face.getBoundingClientRect(), b = P.box, W = window.innerWidth, H = window.innerHeight, gap = 6;
    const h = b.offsetHeight, w = b.offsetWidth;
    const below = H - r.bottom - gap - 8, above = r.top - gap - 8;
    const down = below >= h || below >= above;
    b.style.left = Math.round(Math.max(8, Math.min(W - w - 8, r.left))) + "px";
    b.style.top = Math.round(down ? Math.max(8, Math.min(r.bottom + gap, H - h - 8)) : Math.max(8, r.top - gap - h)) + "px";
    b.classList.toggle("up", !down);
  }

  // ------------------------------------------------------------------ a day
  const inRange = (el, iso) => !((el.min && iso < el.min) || (el.max && iso > el.max));
  const clamp = (el, iso) => (el.min && iso < el.min ? el.min : el.max && iso > el.max ? el.max : iso);
  function openDate(el) {
    if (el.disabled) return;
    shell(el, "date");
    const v = raw(el);
    P.at = clamp(el, dayOf(v) ? v : today());
    drawMonth(true);
    place();
  }
  function drawMonth(focusDay) {
    const el = P.el, at = P.at, chosen = raw(el), now = today();
    const first = at.slice(0, 8) + "01", lead = (dayOf(first).getDay() + 6) % 7, start = addDays(first, -lead);
    const month = at.slice(0, 7);
    const prevOk = !el.min || el.min.slice(0, 7) < month, nextOk = !el.max || el.max.slice(0, 7) > month;
    const heads = Array.from({ length: 7 }, (_, i) => { const d = addDays(MONDAY, i); return `<div role="columnheader" class="dt5-wd" aria-label="${esc(say(d, { weekday: "long" }))}">${esc(say(d, { weekday: "short" }))}</div>`; }).join("");
    let rows = "";
    for (let w = 0; w < 6; w++) {
      let cells = "";
      for (let i = 0; i < 7; i++) {
        const d = addDays(start, w * 7 + i), ok = inRange(el, d), on = d === chosen;
        const cls = ["dt5-day", d.slice(0, 7) !== month ? "out" : "", d === now ? "today" : "", on ? "on" : "", d === at ? "at" : "", ok ? "" : "off"].filter(Boolean).join(" ");
        cells += `<div role="gridcell" aria-selected="${on}"><button type="button" class="${cls}" data-d="${d}" tabindex="${d === at ? 0 : -1}" aria-label="${esc(say(d, LONG))}"${d === now ? ' aria-current="date"' : ""}${ok ? "" : ' aria-disabled="true"'}>${+d.slice(8)}</button></div>`;
      }
      rows += `<div role="row" class="dt5-row">${cells}</div>`;
    }
    const canToday = inRange(el, now);
    P.box.innerHTML = `<div class="dt5-head">
        <button type="button" class="dt5-nav" data-nav="-1" title="${esc(t("Previous month"))}"${prevOk ? "" : " disabled"}>${icon("chevron-left")}</button>
        <div class="dt5-title" id="dt5-title" aria-live="polite">${esc(say(first, { month: "long", year: "numeric" }))}</div>
        <button type="button" class="dt5-nav" data-nav="1" title="${esc(t("Next month"))}"${nextOk ? "" : " disabled"}>${icon("chevron-right")}</button></div>
      <div class="dt5-grid" role="grid" aria-labelledby="dt5-title"><div role="row" class="dt5-row dt5-heads">${heads}</div>${rows}</div>
      <div class="dt5-foot"><button type="button" class="btn ghost sm" data-pick="today"${canToday ? "" : " disabled"}>${esc(t("Today"))}</button>
        ${el.required ? "" : `<button type="button" class="btn ghost sm" data-pick="clear"${chosen ? "" : " disabled"}>${esc(t("Clear"))}</button>`}</div>`;
    if (focusDay) { const b = P.box.querySelector(".dt5-day.at"); if (b) b.focus({ preventScroll: true }); }
  }
  function moveDay(iso, focusDay = true) {
    P.at = clamp(P.el, iso);
    drawMonth(focusDay);
  }
  function pickDay(iso) {
    const el = P.el; if (!el) return;
    if (iso && !inRange(el, iso)) return;
    close(true);
    commit(el, iso);
  }
  function dateKey(e) {
    const k = e.key, onDay = e.target.classList && e.target.classList.contains("dt5-day");
    const handled = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (k === "Escape") { handled(); close(true); return; }
    if (k === "Tab") { handled(); cycle(e.shiftKey ? -1 : 1); return; }
    if (!onDay) return;
    const steps = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    if (k in steps) { handled(); moveDay(addDays(P.at, steps[k])); return; }
    if (k === "PageUp" || k === "PageDown") { handled(); moveDay(addMonths(P.at, (k === "PageUp" ? -1 : 1) * (e.shiftKey ? 12 : 1))); return; }
    const dow = (dayOf(P.at).getDay() + 6) % 7;
    if (k === "Home") { handled(); moveDay(addDays(P.at, -dow)); return; }
    if (k === "End") { handled(); moveDay(addDays(P.at, 6 - dow)); return; }
    if (k === "Enter" || k === " ") { handled(); pickDay(P.at); }
  }
  // Tab and Shift+Tab go round the open month or times (the dialog under it never gets the focus meanwhile)
  function cycle(dir) {
    const all = [...P.box.querySelectorAll("button:not(:disabled)")].filter((b) => b.tabIndex >= 0);
    if (!all.length) return;
    const i = all.indexOf(document.activeElement);
    all[(i < 0 ? 0 : i + dir + all.length) % all.length].focus({ preventScroll: true });
  }

  // ------------------------------------------------------------------ a time
  // "14:30" from what was typed: whole (live, as it is typed: "9:30", "0930") or, ``loose``, also "9", "930", "9:5"
  function timeOf(s, loose) {
    const v = String(s || "").trim();
    if (!v) return "";
    let m = /^(\d{1,2}):(\d{2})$/.exec(v) || /^(\d{2})(\d{2})$/.exec(v);
    if (!m && loose) m = /^(\d{1,2})(?::(\d{1,2}))?$/.exec(v) || /^(\d)(\d{2})$/.exec(v);
    if (!m) return null;
    const h = +m[1], mi = +(m[2] || 0);
    return h < 24 && mi < 60 ? `${pad(h)}:${pad(mi)}` : null;
  }
  function typed(el) {
    const f = ON.get(el).face;
    let v = f.value.replace(/[^\d:]/g, "");
    if (/^\d{4}$/.test(v) && +v.slice(0, 2) < 24) v = `${v.slice(0, 2)}:${v.slice(2)}`;      // 1430 → 14:30
    if (v !== f.value) { const c = f.selectionStart; f.value = v; try { f.setSelectionRange(c, c); } catch (e) { /* no caret */ } }
    const got = timeOf(v, false);
    if (got !== null) commit(el, got);
  }
  // when the box is left (or Enter): what was typed made whole ("9" → 09:00), or back to the last time if it can't be
  function settle(el) {
    const o = ON.get(el); if (!o) return;
    const got = timeOf(o.face.value, true);
    if (got === null) { o.face.value = raw(el); return; }
    o.face.value = got;
    commit(el, got);
  }
  function stepTime(el, part, n) {
    const f = ON.get(el).face;
    const now = timeOf(f.value, true) || raw(el) || `${pad(new Date().getHours())}:00`;
    let h = +now.slice(0, 2), m = +now.slice(3);
    if (part === "h") h = (h + n + 24) % 24; else m = (m + n + 60) % 60;
    f.value = `${pad(h)}:${pad(m)}`;
    try { f.setSelectionRange(part === "h" ? 0 : 3, part === "h" ? 2 : 5); } catch (e) { /* no caret */ }
    commit(el, f.value);
  }
  function faceKey(e, el) {
    const o = ON.get(el), k = e.key;
    const handled = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (o.kind === "date") {
      if (["Enter", " ", "ArrowDown", "ArrowUp", "F4"].includes(k)) { handled(); openDate(el); }
      return;
    }
    if ((k === "ArrowDown" && e.altKey) || k === "F4") { handled(); openTime(el); return; }
    if (k === "ArrowUp" || k === "ArrowDown") {
      handled();
      const v = o.face.value, at = o.face.selectionStart || 0;
      stepTime(el, !v.includes(":") || at <= v.indexOf(":") ? "h" : "m", k === "ArrowUp" ? 1 : -1);
      return;
    }
    if (k === "Enter") { settle(el); return; }                   // (the form's own Enter goes on with the time whole)
    if (k === "Escape" && o.face.value !== raw(el)) { handled(); o.face.value = raw(el); }
  }
  function openTime(el) {
    if (el.disabled) return;
    settle(el);
    const box = shell(el, "time");
    const v = raw(el), h = v ? v.slice(0, 2) : "", m = v ? v.slice(3) : "";
    const col = (part, items, on) => `<div class="dt5-col" role="group" data-part="${part}" aria-label="${esc(part === "h" ? t("Hours") : t("Minutes"))}">`
      + items.map((x) => `<button type="button" class="dt5-t${x === on ? " on" : ""}" data-${part}="${x}" aria-pressed="${x === on}" tabindex="-1">${x}</button>`).join("") + "</div>";
    box.innerHTML = col("h", Array.from({ length: 24 }, (_, i) => pad(i)), h) + col("m", Array.from({ length: 12 }, (_, i) => pad(i * 5)), m);
    place();
    P.col = "h";
    focusTime("h", true);
  }
  function focusTime(part, center) {
    const c = P.box.querySelector(`.dt5-col[data-part="${part}"]`); if (!c) return;
    const b = c.querySelector(".dt5-t.on") || (part === "h" && c.querySelector(`[data-h="${pad(new Date().getHours())}"]`)) || c.querySelector(".dt5-t");   // (none yet: this hour)
    c.querySelectorAll(".dt5-t").forEach((x) => { x.tabIndex = x === b ? 0 : -1; });
    P.col = part;
    if (center) c.scrollTop = Math.max(0, b.offsetTop - (c.clientHeight - b.offsetHeight) / 2);
    b.focus({ preventScroll: true });
  }
  // an hour picked is only shown in the box (Escape takes it back); a minute picked, or the box left, keeps it
  function pickTime(btn) {
    const el = P.el, face = ON.get(el).face, v = timeOf(face.value, true) || raw(el) || "";
    if (btn.dataset.h != null) {
      face.value = `${btn.dataset.h}:${v.slice(3) || "00"}`;
      P.box.querySelectorAll("[data-h]").forEach((x) => { const on = x === btn; x.classList.toggle("on", on); x.setAttribute("aria-pressed", String(on)); });
      focusTime("m", false);
      return;
    }
    const got = `${v.slice(0, 2) || pad(new Date().getHours())}:${btn.dataset.m}`;
    close(true);
    commit(el, got);
  }
  // Escape: the clock closes, and an hour picked in it is taken back
  function cancelTime() {
    const el = P.el;
    close(true);
    if (el) ON.get(el).face.value = raw(el);
  }
  function timeKey(e) {
    const k = e.key, b = e.target.closest && e.target.closest(".dt5-t");
    const handled = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (k === "Escape") { handled(); cancelTime(); return; }
    if (k === "Tab" || k === "ArrowLeft" || k === "ArrowRight") { handled(); focusTime(P.col === "h" ? "m" : "h", false); return; }
    if (!b) return;
    const list = [...b.parentElement.querySelectorAll(".dt5-t")], i = list.indexOf(b);
    const to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: list.length - 1, PageDown: i + 6, PageUp: i - 6 }[k];
    if (to != null) {
      handled();
      const n = list[Math.max(0, Math.min(list.length - 1, to))];
      list.forEach((x) => { x.tabIndex = x === n ? 0 : -1; });
      n.focus({ preventScroll: true }); n.scrollIntoView({ block: "nearest" });
      return;
    }
    if (k === "Enter" || k === " ") { handled(); pickTime(b); }
  }

  // ------------------------------------------------------------------ the mouse and the keys
  document.addEventListener("click", (e) => {
    if (!P.box || !P.box.contains(e.target)) return;
    const b = e.target.closest("button");
    if (!b || b.disabled) return;
    if (P.kind === "time") { if (b.classList.contains("dt5-t")) pickTime(b); return; }
    if (b.dataset.nav) { moveDay(addMonths(P.at, +b.dataset.nav), false); const again = P.box.querySelector(`[data-nav="${b.dataset.nav}"]`); if (again && !again.disabled) again.focus({ preventScroll: true }); else { const d = P.box.querySelector(".dt5-day.at"); if (d) d.focus({ preventScroll: true }); } return; }
    if (b.dataset.pick === "today") { pickDay(today()); return; }
    if (b.dataset.pick === "clear") { pickDay(""); return; }
    if (b.dataset.d && b.getAttribute("aria-disabled") !== "true") pickDay(b.dataset.d);
  });
  // a press outside closes it (one on its own box: that box's click opens or closes it)
  document.addEventListener("mousedown", (e) => {
    if (!P.box || P.box.contains(e.target)) return;
    const o = ON.get(P.el);
    if (o && o.wrap.contains(e.target)) return;
    close();
  }, true);
  // before every page's own: Escape closes the month, not the dialog under it
  window.addEventListener("keydown", (e) => {
    const tg = e.target;
    if (!tg || e.ctrlKey || e.metaKey) return;
    if (P.box && P.box.contains(tg)) { (P.kind === "date" ? dateKey : timeKey)(e); return; }
    const el = HELD.get(tg);
    if (el && !(P.el === el && P.kind === "time" && e.key === "Escape")) faceKey(e, el);
    else if (el && e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); cancelTime(); }
  }, true);
  // the focus going somewhere else (another box, the page): it closes
  document.addEventListener("focusin", (e) => {
    if (!P.box || P.box.contains(e.target)) return;
    const o = ON.get(P.el);
    if (o && o.wrap.contains(e.target)) return;
    close();
  });
  window.addEventListener("blur", () => close());
  window.addEventListener("resize", () => close());
  // a scroll the student makes outside it closes it; one the page makes moves it with its box (out of sight: closes)
  const outside = (e) => !!P.box && !P.box.contains(e.target);
  ["wheel", "touchmove"].forEach((ev) => document.addEventListener(ev, (e) => { if (outside(e)) close(); }, { capture: true, passive: true }));
  document.addEventListener("scroll", (e) => {
    if (!outside(e)) return;
    const r = ON.get(P.el).face.getBoundingClientRect();
    if (r.bottom <= 0 || r.top >= window.innerHeight) close(); else place();
  }, { capture: true, passive: true });
  // a form put back as it was: our boxes too
  document.addEventListener("reset", (e) => setTimeout(() => { if (e.target && e.target.querySelectorAll) e.target.querySelectorAll(".dt5-held").forEach(paint); }, 0), true);

  // ------------------------------------------------------------------ every input, now and when a page draws one
  const scan = (root) => {
    if (!root || root.nodeType !== 1) return;
    if (kindOf(root)) upgrade(root);
    else if (root.querySelectorAll) root.querySelectorAll("input[type=date], input[type=time]").forEach(upgrade);
  };
  const watchAttrs = (el) => { if (ON.has(el)) paint(el); };
  if (window.MutationObserver) {
    new MutationObserver((list) => {
      for (const m of list) {
        if (m.type === "childList") m.addedNodes.forEach(scan);
        else if (m.target.nodeType === 1) watchAttrs(m.target);
      }
    }).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled", "required", "min", "max", "aria-label"] });
  }
  if (document.body) scan(document.body);
  else document.addEventListener("DOMContentLoaded", () => scan(document.body));
})();
