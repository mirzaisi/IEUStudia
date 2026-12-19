/* IEUStudia: a close (×) on every notice and warning box on a page or in a chat (notices.js's .ntc, the pages'
 * .callout boxes, Home's warnings). A closed box stays closed until what it says changes: it is remembered by its
 * words (a count, a date or a file name that changes makes it a new box, shown again), as Home's service warnings
 * already were by their change. Boxes in dialogs are left alone (they close with the dialog), and so is a box that
 * has its own Hide or says data-keep. Plugs into app.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { A, I } = St;
  const STORE = "studia-closed-notes", MAX = 400;
  const SEL = ".callout, .ntc";
  const ROOTS = "#view, #chat-panel";

  const load = () => { try { return JSON.parse(localStorage.getItem(STORE) || "[]"); } catch (e) { return []; } };
  let closed = new Set(load());
  const save = () => {
    const all = [...closed].slice(-MAX); closed = new Set(all);
    try { localStorage.setItem(STORE, JSON.stringify(all)); } catch (e) { /* storage may be unavailable */ }
  };
  // a box's key: its kind and its words (without the close button's own), as a short hash
  function keyOf(el) {
    if (el.dataset.noteKey) return el.dataset.noteKey;
    const kind = [...el.classList].filter((c) => c !== "x-on" && c !== "x-hidden").sort().join(".");
    const words = (kind + "|" + (el.textContent || "")).replace(/\s+/g, " ").trim();
    let h = 5381;
    for (let i = 0; i < words.length; i++) h = ((h << 5) + h + words.charCodeAt(i)) | 0;
    return (h >>> 0).toString(36) + words.length.toString(36);
  }
  // left without a ×: boxes in dialogs, boxes inside a chat message (a failed answer's error is about that one answer:
  // closing it by its words would hide every later one with the same words, and its Try again with it), boxes with an
  // action of their own (Try again) and boxes that already close themselves (Hide, Got it). The chat's own notices
  // with an answer have a key of their own (notices.js: its chat, answer and code), so they close in that answer only
  const OWN = "[data-act=svc-hide], [data-act=eff-raised-ok], [data-act=chat-retry]";
  const skip = (el) => el.closest(".modal, .menu, #overlay, .backdrop") || (el.closest(".msg") && !el.hasAttribute("data-note-key")) || el.hasAttribute("data-keep")
    || el.querySelector(OWN) || el.closest(".ntc, .callout") !== el;

  // each box drawn since the last look: hidden when closed before, else given its × (only in what was added since:
  // a long chat's answer being written adds a little at a time to a very long list)
  let added = [];
  function look() {
    pending = false;
    const nodes = added; added = [];
    const boxes = new Set(), lists = new Set();
    const take = (n) => {
      if (n.matches(SEL)) boxes.add(n);
      for (const el of n.querySelectorAll(SEL)) boxes.add(el);
      const list = n.closest(".ntc-list"); if (list) lists.add(list);
      for (const l of n.querySelectorAll(".ntc-list")) lists.add(l);
    };
    for (const n of nodes) {
      if (!n.isConnected || !n.closest) continue;
      if (n.closest(ROOTS)) take(n);
      else for (const root of n.querySelectorAll(ROOTS)) take(root);       // (the whole app drawn: its page and panel)
    }
    for (const el of boxes) {
      if (el.dataset.x) continue;
      if (skip(el)) { el.dataset.x = "0"; continue; }
      const key = keyOf(el);
      el.dataset.x = key;
      if (closed.has(key)) { el.classList.add("x-hidden"); continue; }
      el.classList.add("x-on");
      el.insertAdjacentHTML("beforeend", `<button type="button" class="btn ghost icon sm note-x" data-act="note-close" title="${t("Close")}" aria-label="${t("Close")}">${I("x", "sm")}</button>`);
    }
    // a list whose boxes are all closed takes no room
    for (const list of lists) list.classList.toggle("x-hidden", !list.querySelector(".ntc:not(.x-hidden)"));
  }
  let pending = false;
  const soon = () => { if (!pending) { pending = true; requestAnimationFrame(look); } };
  // a hidden window (minimized, in the tray) runs no animation frame, so nothing would be looked at until it is shown
  // while the page goes on being drawn: only a mark to look at everything then, not every element added meanwhile
  const watch = new MutationObserver((recs) => {
    if (document.hidden) { added = [document.body]; return; }
    for (const r of recs) for (const n of r.addedNodes) if (n.nodeType === 1) added.push(n);
    if (added.length) soon();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden || !added.length || !document.body) return;
    added = [document.body]; pending = false; soon();         // (a frame asked for while hidden may never come)
  });
  const start = () => { watch.observe(document.body, { childList: true, subtree: true }); added.push(document.body); soon(); };
  if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);

  Object.assign(A, {
    "note-close": (btn) => {
      const el = btn.closest(SEL); if (!el) return;
      const key = el.dataset.x && el.dataset.x !== "0" ? el.dataset.x : keyOf(el);
      closed.delete(key); closed.add(key); save();
      el.classList.add("x-hidden");
      const list = el.closest(".ntc-list"); if (list && !list.querySelector(".ntc:not(.x-hidden)")) list.classList.add("x-hidden");
    },
  });
  // (Settings → About could offer this; the tests use it)
  St.notesClosed = { keyOf, reset: () => { closed = new Set(); save(); }, waiting: () => added.length };
})();
