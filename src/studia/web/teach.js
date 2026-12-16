/* IEUStudia — Teach me this (teach.py): select words in a chat answer, a cheatsheet or a review sheet, or point at
 * one of their items, and press Teach me this. A dialog says what it reads (only the pages and lecture minutes the
 * words point to) and what that costs; nothing is sent until the student presses Teach me. Then a new small chat,
 * named after the item, teaches it from zero. Plugs in through window.Studia.
 * Words selected in a chat's answer also get "Ask about this" beside it: they go above that chat's question box as a
 * quote (app.js Studia.chatQuote), with their formatting, and the student asks about them there. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, toast, modal, modalOpen, closeModal, A } = St;
  const M = () => window.StudiaMath;

  // where it is offered: a chat's answers, a cheatsheet's page, a review sheet's page; the items a button goes on
  const PLACES = ".msg.ai .md, #cs-doc, .pl-prep";
  const ITEMS = ".msg.ai .md li, .pl-prep li, #cs-doc .cs-e, #cs-doc .cs-topic h2";
  const QUOTE_SHOWN = 600;

  // what the words are read against: the chat (its lectures), or the plan (a cheatsheet's topic)
  function whereOf(el) {
    if (!el || !el.closest || !el.closest(PLACES)) return null;
    if (el.closest(".msg.ai")) return St.chatOn() && S.chat.id && !S.chat.draft ? { chat_id: S.chat.id } : null;
    if (S.view.name !== "plan" || !S.view.planId) return null;
    const sec = el.closest("section.cs-topic");
    return { plan_id: S.view.planId, ...(sec && sec.id ? { topic: sec.id } : {}) };
  }
  // an item's words with its formulas as TeX and its lecture moments as references (math.js), without the app's own
  // bits (a topic's number and star, its Taught in line, buttons that aren't references)
  function textOf(el) {
    const c = el.cloneNode(true);
    if (c.querySelectorAll) {
      [...c.querySelectorAll(".cs-src, .cs-star, .cs-k, .n")].forEach((x) => x.remove());
      [...c.querySelectorAll("button")].filter((b) => b.getAttribute("data-cite") == null).forEach((x) => x.remove());
    }
    const s = M() && M().copyText ? M().copyText(c) : c.textContent || "";
    return String(s).replace(/\s*\n\s*/g, "\n").trim();
  }
  const short = (s) => { s = String(s || "").replace(/\s+/g, " ").trim(); return s.length > 80 ? s.slice(0, 77).trimEnd() + "…" : s; };
  function fromItem(el) {
    const base = whereOf(el);
    if (!base) return null;
    const text = textOf(el);
    if (!text) return null;
    const name = el.matches && el.matches(".cs-e") ? el.querySelector(".cs-n") : null;
    return { spec: { ...base, text }, title: short(name ? name.textContent : text) };
  }
  function fromSelection() {
    const sel = document.getSelection ? document.getSelection() : null;
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const range = sel.getRangeAt(0), node = range.commonAncestorContainer;
    const el = node && (node.nodeType === 1 ? node : node.parentElement);
    const base = whereOf(el);
    if (!base) return null;
    const text = String(M() && M().selectionText ? M().selectionText(document) : sel.toString()).trim();
    if (text.replace(/\W/g, "").length < 3) return null;
    // in a chat's answer, with its question box there: "Ask about this" too, with the words as Markdown (math.js)
    const ask = base.chat_id && St.chatCanAsk && St.chatCanAsk()
      ? String(M() && M().selectionText ? M().selectionText(document, { markdown: true }) : text).trim() || text : "";
    return { spec: { ...base, text }, title: short(text), rect: range.getBoundingClientRect(), ask };
  }

  // ---- the button: under the selection (with its words), or, once the pointer rests on an item, a small round one
  // beside the item's first line, outside it (over the margin or the column gap, never over the item's words)
  const DOT = 22, WAIT = 400, LEAVE = 350;     // px; ms the pointer rests on an item first; ms to reach the button
  let pop = null, popFor = null, popSel = false, askPop = null, tabbedFrom = null;
  let overItem = null, overTimer = 0, leaveTimer = 0;
  const dialogOpen = () => !!document.querySelector(".backdrop");   // (the button never shows over a dialog)
  function button() {
    if (!pop) {
      pop = document.createElement("button");
      pop.type = "button"; pop.className = "teach-pop"; pop.dataset.act = "teach-pop"; pop.hidden = true;
      pop.addEventListener("mousedown", (e) => e.preventDefault());      // the selection stays while it is pressed
      document.body.appendChild(pop);
    }
    pop.innerHTML = `${I("ai", "xs")}<span>${esc(t("Teach me this"))}</span>`;
    pop.title = t("A small chat teaches this from zero, from only the pages and lecture minutes it points to");
    pop.dataset.tip = t("Teach me this");
    return pop;
  }
  // "Ask about this": right after Teach me this (on the page and for Tab), only under words picked in a chat's answer
  function askButton() {
    if (!askPop) {
      askPop = document.createElement("button");
      askPop.type = "button"; askPop.className = "teach-pop ask-pop"; askPop.dataset.act = "chat-ask"; askPop.hidden = true;
      askPop.addEventListener("mousedown", (e) => e.preventDefault());
      if (pop && pop.after) pop.after(askPop); else document.body.appendChild(askPop);
    }
    askPop.innerHTML = `${I("chat", "xs")}<span>${esc(t("Ask about this"))}</span>`;
    askPop.title = t("Quote this above the question box and ask about it in this chat");
    return askPop;
  }
  const onPop = (x) => !!x && ((pop && pop.contains(x)) || (askPop && askPop.contains(x)));
  function show(x, left, top, sel) {
    const b = button();
    popFor = x; popSel = !!sel; b.hidden = false;
    b.classList.toggle("dot", !sel);
    // the round one shows its short label on hover (data-tip) and no native tooltip on top of it: its long sentence
    // is for a screen reader only (as .odd-mark does); under a selection the long sentence is the button's tooltip
    if (!sel) { b.setAttribute("aria-description", b.title); b.removeAttribute("title"); }
    else b.removeAttribute("aria-description");
    const w = b.offsetWidth || (sel ? 130 : DOT);
    const a = sel && x.ask ? askButton() : null, gap = 6;
    if (a) a.hidden = false; else if (askPop) askPop.hidden = true;
    const both = w + (a ? gap + (a.offsetWidth || 120) : 0);           // (the two side by side stay in the window)
    const at = Math.max(8, Math.min(window.innerWidth - both - 8, left));
    b.style.left = at + "px";
    b.style.top = Math.max(8, top) + "px";
    if (a) { a.style.left = at + w + gap + "px"; a.style.top = b.style.top; }
  }
  function hide() { if (pop) pop.hidden = true; if (askPop) askPop.hidden = true; popFor = null; popSel = false; }
  function stopPointing() {
    clearTimeout(overTimer); clearTimeout(leaveTimer);
    overTimer = leaveTimer = 0; overItem = null;
  }
  function onSelect(e) {
    if (dialogOpen()) { stopPointing(); hide(); return; }
    if (e && onPop(e.target)) return;                                  // (pressing a button itself)
    const x = fromSelection();
    if (x) { stopPointing(); show(x, x.rect.left, x.rect.bottom + 6, true); }
    else if (popSel) hide();
  }
  // a scroll: the button for an item goes (it would stay where the item was). The buttons under selected words move
  // with the words while those are still selected and in view: the chat scrolls by itself as an answer is written
  // (app.js followChat), and they would go before they could be pressed
  function onScroll(e) {
    stopPointing();
    if (!popSel || !popFor) { hide(); return; }
    const sel = document.getSelection ? document.getSelection() : null;
    const range = sel && !sel.isCollapsed && sel.rangeCount ? sel.getRangeAt(0) : null, r = range && range.getBoundingClientRect();
    // in view: inside what scrolled, when the words are in it (the chat's list), else inside the window
    const box = e && e.target, inBox = !!box && !!box.getBoundingClientRect && !!box.contains && box.contains(range && range.commonAncestorContainer);
    const view = inBox ? box.getBoundingClientRect() : { top: 0, bottom: window.innerHeight };
    if (!r || !(r.bottom > r.top || r.right > r.left) || r.bottom < view.top || r.top > view.bottom) { hide(); return; }
    popFor.rect = r;
    show(popFor, r.left, r.bottom + 6, true);
  }
  function point(item) {
    if (popSel || dialogOpen() || (item.isConnected === false)) return;
    const x = fromItem(item);
    if (!x) return;
    x.el = item;
    const r = item.getBoundingClientRect();
    if (r.right + 2 + DOT <= window.innerWidth - 8) show(x, r.right + 2, r.top + 1, false);
    else show(x, r.right - DOT, r.top - DOT - 2, false);              // no room beside it: just above its right end
  }
  function onOver(e) {
    if (dialogOpen()) { stopPointing(); if (popFor) hide(); return; }
    if (popSel || !e.target || !e.target.closest) return;
    if (onPop(e.target)) { stopPointing(); return; }                   // reached it: it stays where it is
    const item = e.target.closest(ITEMS);
    if (popFor && popFor.el && popFor.el === item) {                  // still (or back) on the item it is for
      clearTimeout(leaveTimer); clearTimeout(overTimer); leaveTimer = overTimer = 0; overItem = null; return;
    }
    if (item && item === overItem) return;                            // resting on it: the timer runs
    clearTimeout(overTimer); overTimer = 0; overItem = null;
    if (popFor && !leaveTimer) leaveTimer = setTimeout(() => { leaveTimer = 0; if (!popSel) hide(); }, LEAVE);
    if (!item) return;
    overItem = item;
    overTimer = setTimeout(() => { overTimer = 0; overItem = null; point(item); }, WAIT);
  }
  if (document.addEventListener) {
    document.addEventListener("mouseup", (e) => setTimeout(() => onSelect(e), 0));
    document.addEventListener("keyup", (e) => { if (e.shiftKey || e.key === "Shift") onSelect(e); });
    document.addEventListener("mouseover", onOver);
    document.addEventListener("scroll", onScroll, true);
    // the keyboard: with the buttons under selected words, Tab goes to them (Teach me this, then Ask about this) and
    // Escape puts them away
    document.addEventListener("keydown", (e) => {
      if (!popSel || !pop || pop.hidden) return;
      const at = document.activeElement, typing = !!(at && at.closest && at.closest("input, textarea, select, [contenteditable]"));
      if (e.key === "Tab" && !e.shiftKey && !typing && !onPop(at)) { e.preventDefault(); tabbedFrom = at; pop.focus(); }
      else if (e.key === "Escape" && onPop(at)) {          // (focus back where it was before Tab, not lost on the page)
        e.preventDefault(); hide();
        const back = tabbedFrom; tabbedFrom = null;
        if (back && back.focus && back.isConnected !== false && back !== document.body) back.focus({ preventScroll: true });
        else if (at && at.blur) at.blur();
      }
    });
  }
  // "Ask about this": the words go above this chat's question box as a quote (app.js), and the box gets the focus
  function ask(x) {
    stopPointing(); hide();
    if (!x || !x.ask || !St.chatQuote || !St.chatCanAsk || !St.chatCanAsk()) return;
    // the picked words go first: cleared after the box had the focus, the selection took the caret out of it, so the
    // student had to click into the box before typing (the owner, 16 Dec)
    const sel = document.getSelection ? document.getSelection() : null;
    if (sel && sel.removeAllRanges) sel.removeAllRanges();
    St.chatQuote(x.ask);
  }

  // ---- the dialog: what it reads and what that costs, before anything is sent
  let going = false;
  async function open(x) {
    stopPointing(); hide();
    if (!x || !x.spec) return;
    const ai = S.system.ai || {};
    if (!ai.available) { toast(t("Set up ChatGPT or Claude in Settings → AI first."), "info"); return; }
    const head = `<h2>${I("ai")} ${t("Teach me this")}</h2>
      <div class="teach-quote md">${St.mdToHtml(x.spec.text.length > QUOTE_SHOWN ? x.spec.text.slice(0, QUOTE_SHOWN).trimEnd() + " …" : x.spec.text)}</div>`;
    modal(`${head}<div class="teach-wait">${St.SPIN()} ${t("Finding what it points to…")}</div>`, { key: "teach", fresh: true });
    const still = modalOpen();
    const r = await call("teach_preview", x.spec);
    if (!still()) return;                                  // closed meanwhile
    if (!r.ok) { closeModal(); toast(r.error, "error"); return; }
    const local = ai.provider === "local";
    const src = (r.sources || []).map((s) => `<li>${I(s.kind === "page" ? "file-text" : "video", "sm")}<span>${esc(s.label)}${s.picture ? ` <span class="dim">· ${esc(t("with its picture"))}</span>` : ""}</span></li>`).join("");
    // (5.0: short lines; how the sources were found is the list's tooltip; the reasoning level under Options)
    const how = r.how === "search" ? t("It cites nothing, so the app picked the pages and lecture minutes that match its words best.") : "";
    const none = !r.how ? `<div class="callout warning rl-quiet">${I("alert")}<div>${esc(t("Not in your course material: taught from general knowledge."))}</div></div>` : "";
    modal(`${head}
      <p class="lead">${t.html("A new chat teaches it step by step, using little of {plan}.", { plan: St.aiPlan() })}</p>
      ${src ? `<div class="field"><label>${t("What it reads")}</label><ul class="teach-src"${how ? ` title="${esc(how)}"` : ""}>${src}</ul></div>` : ""}${none}
      <div class="est">${local ? `<div><b>${t("Offline model")}</b><span>${t("runs on this PC")}</span></div>`
        : `<div><b>≈${St.pagesOf(r.tokens || 0)}</b><span>${t("to read")}</span></div><div><b>≈${St.pagesOf(r.output || 0)}</b><span>${t("to write")}</span></div>`}</div>
      ${St.effortField ? `<details class="rl-fold"><summary>${t("Options")}</summary><div class="cp-opts">${St.effortField("teach", "chat", "")}</div></details>` : ""}
      <p class="dim sm rl-note">${t("Nothing is sent until you press Teach me.")}</p>
      <div class="actions"><button class="btn" data-act="modal-close">${t("Cancel")}</button>
        <button class="btn primary" data-act="teach-go">${I("ai", "sm")} ${t("Teach me")}</button></div>`, { key: "teach" });
    St.teachPending = x;
  }
  async function go(el) {
    const x = St.teachPending;
    if (!x || going) return;
    going = true; if (el) el.disabled = true;
    const r = await call("teach_start", x.spec, "", St.effortPick ? St.effortPick("teach") : "", x.title || "");
    going = false;
    if (!r.ok) { if (el) el.disabled = false; toast(r.error, "error"); return; }
    St.teachPending = null; closeModal();
    A["chat-open"]({ dataset: { id: r.chat.id } });
  }
  Object.assign(A, { "teach-pop": () => open(popFor), "teach-go": (el) => go(el), "chat-ask": () => ask(popFor) });
  St.teach = { open, ask, fromItem, fromSelection, textOf, hide };
})();
