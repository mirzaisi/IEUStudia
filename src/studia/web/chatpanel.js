/* IEUStudia: Ask beside a page (r7-panel). On any page but Ask itself, the chat opens as a panel at the window's
 * right, and the page stays usable on its left: the lecture's player or transcript, a video plan, an exam page.
 *   - opened by the top bar's Ask button or Ctrl+J; closed by its X, Ctrl+J again, or Escape inside it. Whether it is
 *     open, and its width, are settings (config.py: chat_panel, chat_panel_w): kept from page to page and after a restart;
 *   - it is the same chat as on the Ask page (S.chat): app.js draws the one chat shown, the Ask page's or this one
 *     (Studia.chatOn), so an answer goes on being written in it while the page on its left changes;
 *   - a new chat started in it reads what the page beside it is about (chatauto.js St.chatPageOf): a lecture first, a
 *     course, an exam or a plan's course. A new chat nothing was typed in yet follows the page as the student moves on;
 *   - about 400 px wide, dragged wider or narrower at its left edge (320 px to half the window); a window under about
 *     1100 px has it over the page instead of beside it (chatpanel.css).
 * app.js keeps the host (#chat-panel, renderPanel); this file draws its bar and edge and holds its keys. Plugs in
 * through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, A, toast } = St;
  const $ = (s, r) => (r || document).querySelector(s);
  const MIN = 320, WIDTH = 400, STEP = 16;        // px: the narrowest, the first width, a key press on its edge
  const RECENT = 8;                               // chats in the bar's list
  // inside: the student is in the panel (it may take the focus back after it is drawn again); followed: the page a
  // new chat was last moved to (never twice for the same one); w: its width as dragged
  const P = { inside: false, followed: "", w: 0, saveAt: 0 };

  // (dragged: up to half the window it has now; a narrower window later shows it at half of that one, chatpanel.css,
  // and the width comes back when the window is wide again)
  const widest = () => Math.max(MIN, Math.floor(window.innerWidth / 2));
  const clamp = (w) => Math.round(Math.max(MIN, Math.min(widest(), +w || WIDTH)));
  const setWidth = (w) => { P.w = Math.round(Math.max(MIN, +w || WIDTH)); document.body.style.setProperty("--cp-w", `${P.w}px`); };
  // (said to Settings; S.settings has it at once, an answer that is late changes nothing on the page)
  function keep(patch) {
    Object.assign(S.settings, patch);
    return call("update_settings", patch).then((r) => { if (r && r.ok === false && r.error) toast(r.error, "error"); });
  }

  // ---------------------------------------------------------------- what it draws
  const current = () => (S.chat.draft ? null : S.chat.data && S.chat.data.id === S.chat.id ? S.chat.data : null);
  function barHTML() {
    const d = S.chat.draft, c = current(), x = d || c;
    const title = !d && c && c.title ? c.title : t("New chat"), code = x && x.course_code;
    const open = t("Open in Ask"), shut = t("Close (Ctrl+J)");
    return `<button type="button" class="cp-pick" data-act="cp-pick" aria-haspopup="menu" title="${esc(t("Your chats"))}">${code ? `<span class="pill code">${esc(code)}</span>` : ""}<b>${esc(title)}</b>${I("chevron-down", "xs")}</button>
      <span class="spacer"></span>
      <button type="button" class="btn ghost icon sm" data-act="cp-new" title="${esc(t("New chat"))}" aria-label="${esc(t("New chat"))}">${I("plus", "sm")}</button>
      ${c ? `<button type="button" class="btn ghost icon sm" data-act="chat-menu" aria-haspopup="menu" title="${esc(t("More"))}" aria-label="${esc(t("More"))}">${I("more", "sm")}</button>` : ""}
      <button type="button" class="btn ghost icon sm" data-act="cp-full" title="${esc(open)}" aria-label="${esc(open)}">${I("expand", "sm")}</button>
      <button type="button" class="btn ghost icon sm" data-act="cp-close" title="${esc(shut)}" aria-label="${esc(shut)}">${I("x", "sm")}</button>`;
  }
  const shell = () => `<div class="cp-grip" data-cp-grip role="separator" aria-orientation="vertical" tabindex="0" aria-label="${esc(t("Panel width"))}" aria-valuemin="${MIN}" aria-valuemax="${widest()}" aria-valuenow="${P.w || clamp(S.settings.chat_panel_w)}"></div>
    <header class="cp-bar" id="cp-bar">${barHTML()}</header>`;
  function bar() {
    const el = $("#cp-bar"); if (!el) return;
    const h = barHTML();
    if (el._drawn !== h) { el.innerHTML = h; el._drawn = h; }
  }
  // the top bar's button (app.js renderTop: on every page but Ask)
  const topBtn = () => {
    const on = !!S.settings.chat_panel;
    return `<button class="btn ghost sm cp-btn ${on ? "on" : ""}" data-act="cp-toggle" aria-pressed="${on}" aria-controls="chat-panel" title="${esc(t("Ask beside this page (Ctrl+J)"))}">${I("chat", "sm")}<span class="tb-lbl"> ${esc(t("Ask"))}</span></button>`;
  };

  // drawn (app.js renderPanel, after every page is drawn): its width; a chat whose words aren't here yet is fetched;
  // a new chat with nothing in it yet moves to the page beside it
  function shown() {
    setWidth(P.w || S.settings.chat_panel_w);
    if (S.chat.id && !S.chat.draft && (!S.chat.data || S.chat.data.id !== S.chat.id) && P.opening !== S.chat.id) {
      P.opening = S.chat.id;
      Promise.resolve(St.openChat(S.chat.id)).finally(() => { P.opening = null; });
    }
    follow();
  }
  function follow() {
    const d = S.chat.draft;
    if (!d || !d.auto || !St.askNew || !St.chatPageOf || S.chat.sending) return;
    if ((S.chat.input || "").trim() || d.uploads || d.change || (St.chatUploading && St.chatUploading(null))) return;   // (begun)
    const here = St.chatPageOf();
    if (!here || !here[0]) return;                       // (Home, Calendar, My study: the chat stays as it is)
    const key = JSON.stringify([String(here[0]), here[1] || null]);
    if (key === JSON.stringify([String(d.course_id || ""), d.from || null]) || key === P.followed) return;
    P.followed = key;
    St.askNew(here[0], here[1] || null);
  }
  // the box takes the focus back after the chat is drawn again only while the student is in the panel (else the
  // page's keys would go to it)
  const mayFocus = () => {
    const a = document.activeElement, host = $("#chat-panel");
    return P.inside && !!host && (!a || a === document.body || host.contains(a));
  };

  // ---------------------------------------------------------------- open, close
  function open() {
    if (S.view.name === "chat") return;                  // (the Ask page is the whole chat)
    S.chat.scroll = null;                                // at its latest message
    keep({ chat_panel: true });
    P.inside = true;
    St.renderPanel(); St.renderTop();
    setTimeout(() => { const ta = $("#chat-panel #chat-input"); if (ta) ta.focus({ preventScroll: true }); }, 30);   // (asked for: at once)
  }
  function close(back) {
    if (!S.settings.chat_panel) return;
    const host = $("#chat-panel"), had = !!host && host.contains(document.activeElement);
    // words picked in its answer go with it: Teach me this / Ask about this must not stay floating over the page
    const sel = document.getSelection ? document.getSelection() : null;
    if (host && sel && sel.rangeCount && host.contains(sel.anchorNode) && sel.removeAllRanges) sel.removeAllRanges();
    if (St.teach && St.teach.hide) St.teach.hide();
    keep({ chat_panel: false });
    P.inside = false;
    St.renderPanel(); St.renderTop();
    if (had || back) { const b = $("[data-act='cp-toggle']") || $("#view"); if (b && b.focus) b.focus({ preventScroll: true }); }
  }
  const toggle = () => (S.settings.chat_panel && St.panelOn() ? close(true) : open());

  function pick(el) {
    const list = (S.chat.list || []).slice(0, RECENT), on = current();
    St.menu(el, [{ id: "new", icon: "plus", label: t("New chat"), run: () => A["cp-new"]() },
      ...(list.length ? ["-"] : []),
      ...list.map((c, i) => ({ id: `c${i}`, icon: on && on.id === c.id ? "check" : "chat", label: c.title || t("New chat"),
        desc: [c.course_code, St.rel(c.updated_at)].filter(Boolean).join(" · "), run: () => St.openChat(c.id) }))]);
  }
  Object.assign(A, {
    "cp-toggle": () => toggle(),
    "cp-close": () => close(true),
    "cp-pick": async (el) => { if (S.chat.list == null) await St.loadChats(); if (el.isConnected) pick(el); },
    // (a new chat about the page beside it, as Ask makes one from there: chatauto.js)
    "cp-new": () => { P.inside = true; P.followed = ""; if (St.askNew) St.askNew(); },
    // the whole Ask page with this chat (a new one stays new there)
    "cp-full": () => St.go(S.chat.id && !S.chat.draft ? { name: "chat", chatId: S.chat.id } : { name: "chat" }),
  });

  // ---------------------------------------------------------------- its keys, its edge
  // something of the chat's own that Escape closes first: a menu, the / list, a dialog, a file opened, the microphone
  const busy = () => !!($("#menu") || $(".cmd-menu") || $("#dd-list") || $("#cf-viewer") || $(".backdrop") || ($("#overlay") || {}).innerHTML
    || (St.mic && St.mic.state && St.mic.state !== "idle"));
  window.addEventListener("keydown", (e) => {            // (before the page's own keys)
    if (S.mode !== "app" || e.isComposing) return;
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key || "").toLowerCase() === "j") {
      e.preventDefault();                                // (the browser's Downloads)
      if (($("#overlay") || {}).innerHTML || $(".backdrop")) return;
      e.stopPropagation(); toggle(); return;
    }
    const host = $("#chat-panel");
    // (in the box a question is edited in, Escape cancels the edit only: chatedit.js)
    if (e.key === "Escape" && St.panelOn() && host && e.target && host.contains(e.target) && e.target.id !== "ce-input" && !busy()) {
      e.preventDefault(); e.stopPropagation(); close(true);
    }
  }, true);
  document.addEventListener("focusin", (e) => {
    const host = $("#chat-panel");
    if (host && e.target && e.target !== document.body) P.inside = host.contains(e.target);
  });
  document.addEventListener("keydown", (e) => {           // its edge with the keyboard: ← wider, → narrower
    if (!e.target || !e.target.matches || !e.target.matches("[data-cp-grip]") || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    setWidth(clamp(e.key === "Home" ? MIN : e.key === "End" ? widest() : Math.min(P.w, widest()) + (e.key === "ArrowLeft" ? STEP : -STEP)));
    e.target.setAttribute("aria-valuenow", String(P.w));
    clearTimeout(P.saveAt); P.saveAt = setTimeout(() => keep({ chat_panel_w: P.w }), 400);
  });
  document.addEventListener("pointerdown", (e) => {
    const g = e.target && e.target.closest ? e.target.closest("[data-cp-grip]") : null;
    if (!g || e.button !== 0) return;
    e.preventDefault();
    const host = $("#chat-panel"), x0 = e.clientX, w0 = host ? Math.round(host.getBoundingClientRect().width) : clamp(P.w);   // (as it is shown)
    try { g.setPointerCapture(e.pointerId); } catch (err) { /* a pointer that has gone */ }
    document.body.classList.add("cp-drag");
    const move = (ev) => { setWidth(clamp(w0 + (x0 - ev.clientX))); g.setAttribute("aria-valuenow", String(P.w)); };
    const up = () => {
      g.removeEventListener("pointermove", move); g.removeEventListener("pointerup", up); g.removeEventListener("pointercancel", up);
      document.body.classList.remove("cp-drag");
      if (P.w !== w0) keep({ chat_panel_w: P.w });
    };
    g.addEventListener("pointermove", move); g.addEventListener("pointerup", up); g.addEventListener("pointercancel", up);
  });
  // in the panel or not: a click on the page (on words, not only on a button) leaves the panel
  document.addEventListener("pointerdown", (e) => { const host = $("#chat-panel"); if (host && e.target && e.target.closest) P.inside = host.contains(e.target); }, true);

  St.chatPanel = { shell, bar, shown, topBtn, mayFocus, open, close, state: P };
})();
