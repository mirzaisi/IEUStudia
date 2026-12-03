/* IEUStudia — Teach me this (teach.py): select words in a chat answer, a cheatsheet or a review sheet, or point at
 * one of their items, and press Teach me this. A dialog says what it reads (only the pages and lecture minutes the
 * words point to) and what that costs; nothing is sent until the student presses Teach me. Then a new small chat,
 * named after the item, teaches it from zero. Plugs in through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, toast, modal, closeModal, A } = St;
  const M = () => window.StudiaMath;

  // where it is offered: a chat's answers, a cheatsheet's page, a review sheet's page; the items a button goes on
  const PLACES = ".msg.ai .md, #cs-doc, .pl-prep";
  const ITEMS = ".msg.ai .md li, .pl-prep li, #cs-doc .cs-e, #cs-doc .cs-topic h2";
  const QUOTE_SHOWN = 600;

  // what the words are read against: the chat (its lectures), or the plan (a cheatsheet's topic)
  function whereOf(el) {
    if (!el || !el.closest || !el.closest(PLACES)) return null;
    if (el.closest(".msg.ai")) return S.view.name === "chat" && S.chat.id && !S.chat.draft ? { chat_id: S.chat.id } : null;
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
    return { spec: { ...base, text }, title: short(text), rect: range.getBoundingClientRect() };
  }

  // ---- the button: under the selection (with its words), or, once the pointer rests on an item, a small round one
  // beside the item's first line, outside it (over the margin or the column gap, never over the item's words)
  const DOT = 22, WAIT = 400, LEAVE = 350;     // px; ms the pointer rests on an item first; ms to reach the button
  let pop = null, popFor = null, popSel = false;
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
  function show(x, left, top, sel) {
    const b = button();
    popFor = x; popSel = !!sel; b.hidden = false;
    b.classList.toggle("dot", !sel);
    // the round one shows its short label on hover (data-tip) and no native tooltip on top of it: its long sentence
    // is for a screen reader only (as .odd-mark does); under a selection the long sentence is the button's tooltip
    if (!sel) { b.setAttribute("aria-description", b.title); b.removeAttribute("title"); }
    else b.removeAttribute("aria-description");
    const w = b.offsetWidth || (sel ? 130 : DOT);
    b.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, left)) + "px";
    b.style.top = Math.max(8, top) + "px";
  }
  function hide() { if (pop) pop.hidden = true; popFor = null; popSel = false; }
  function stopPointing() {
    clearTimeout(overTimer); clearTimeout(leaveTimer);
    overTimer = leaveTimer = 0; overItem = null;
  }
  function onSelect(e) {
    if (dialogOpen()) { stopPointing(); hide(); return; }
    if (pop && e && e.target && pop.contains(e.target)) return;      // (pressing the button itself)
    const x = fromSelection();
    if (x) { stopPointing(); show(x, x.rect.left, x.rect.bottom + 6, true); }
    else if (popSel) hide();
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
    if (pop && pop.contains(e.target)) { stopPointing(); return; }   // reached it: it stays where it is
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
    document.addEventListener("scroll", () => { stopPointing(); hide(); }, true);    // (it would stay where the words were)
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
    modal(`${head}<div class="teach-wait">${St.SPIN()} ${t("Finding what it points to…")}</div>`);
    const r = await call("teach_preview", x.spec);
    if (!r.ok) { closeModal(); toast(r.error, "error"); return; }
    const local = ai.provider === "local";
    const src = (r.sources || []).map((s) => `<li>${I(s.kind === "page" ? "file-text" : "video", "sm")}<span>${esc(s.label)}${s.picture ? ` <span class="dim">· ${esc(t("with its picture"))}</span>` : ""}</span></li>`).join("");
    const how = r.how === "search" ? `<p class="dim sm">${esc(t("It cites nothing, so the app picked the pages and lecture minutes that match its words best."))}</p>`
      : !r.how ? `<div class="callout warning">${I("alert")}<div>${esc(t("Nothing in your course material matched it, so the AI teaches it from general knowledge and says so."))}</div></div>` : "";
    modal(`${head}
      <p class="lead">${t.html("A new chat teaches it from zero, step by step, with the lecture's own example. It reads only what is listed here, so it uses little of {plan}. Nothing is sent until you press Teach me.", { plan: St.aiPlan() })}</p>
      ${src ? `<div class="field"><label>${t("What it reads")}</label><ul class="teach-src">${src}</ul></div>` : ""}${how}
      ${St.effortField ? `<div class="cp-opts">${St.effortField("teach", "chat", "")}</div>` : ""}
      <div class="est">${local ? `<div><b>${t("Offline model")}</b><span>${t("runs on this PC")}</span></div>`
        : `<div><b>~${St.fmtK(r.tokens || 0)}</b><span>${t("tokens it reads")}</span></div><div><b>~${St.fmtK(r.output || 0)}</b><span>${t("tokens it writes")}</span></div>`}</div>
      <div class="actions"><button class="btn" data-act="modal-close">${t("Cancel")}</button>
        <button class="btn grad" data-act="teach-go">${I("ai", "sm")} ${t("Teach me")}</button></div>`);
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
  Object.assign(A, { "teach-pop": () => open(popFor), "teach-go": (el) => go(el) });
  St.teach = { open, fromItem, fromSelection, textOf, hide };
})();
