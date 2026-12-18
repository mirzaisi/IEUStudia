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
  const skip = (el) => el.closest(".modal, .menu, #overlay, .backdrop") || el.hasAttribute("data-keep")
    || el.querySelector("[data-act=svc-hide]") || el.closest(".ntc, .callout") !== el;

  // each box drawn since the last look: hidden when closed before, else given its ×
  function look() {
    pending = false;
    for (const root of document.querySelectorAll(ROOTS)) {
      for (const el of root.querySelectorAll(`:is(${SEL}):not([data-x])`)) {
        if (skip(el)) { el.dataset.x = "0"; continue; }
        const key = keyOf(el);
        el.dataset.x = key;
        if (closed.has(key)) { el.classList.add("x-hidden"); continue; }
        el.classList.add("x-on");
        el.insertAdjacentHTML("beforeend", `<button type="button" class="btn ghost icon sm note-x" data-act="note-close" title="${t("Close")}" aria-label="${t("Close")}">${I("x", "sm")}</button>`);
      }
      // a list whose boxes are all closed takes no room
      for (const list of root.querySelectorAll(".ntc-list")) list.classList.toggle("x-hidden", !list.querySelector(".ntc:not(.x-hidden)"));
    }
  }
  let pending = false;
  const soon = () => { if (!pending) { pending = true; requestAnimationFrame(look); } };
  const watch = new MutationObserver((recs) => { if (recs.some((r) => r.addedNodes.length)) soon(); });
  const start = () => { watch.observe(document.body, { childList: true, subtree: true }); soon(); };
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
  St.notesClosed = { keyOf, reset: () => { closed = new Set(); save(); } };
})();
