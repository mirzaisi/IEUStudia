/* IEUStudia: edit a sent question, as in ChatGPT. A pencil beside each of the student's questions (shown on hover and
 * on the keyboard's focus) turns it into a box with its words, Cancel and Send: Enter sends, Shift+Enter is a new
 * line, Escape cancels. Sending removes that question, its answer and everything after them (no branches; asked
 * first when later questions would go) and asks the new words again (chat.py's ChatService.edit). No pencil while the
 * chat answers (the class "answering" on the messages hides it: app.js renderJump), without the AI, or on the first
 * question of a Teach me this chat, which the app wrote from the words picked. The same on Ask and in the panel
 * beside a page (chatpanel.js: there Escape in the box cancels the edit, not the panel). Plugs in through
 * window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, esc, I, A } = St;
  const $ = (s, r) => (r || document).querySelector(s);
  // being edited: { id (the chat), seq, text (as typed so far), sel ([start, end] in the box), busy (sending) }
  S.chat.edit = null;

  // (on Ask, or in the panel beside another page: app.js chatOn)
  const chatOf = () => (St.chatOn() && !S.chat.draft && S.chat.data && S.chat.data.id === S.chat.id ? S.chat.data : null);
  const ON = () => (S.system.ai || {}).available !== false;
  function editable(c, m) {
    if (!c || !m || m.role !== "user" || !ON()) return false;
    const first = c.messages.find((x) => x.role === "user");
    return !(c.focus === "teach" && first === m);
  }
  const editing = (c, m) => !!(c && m && S.chat.edit && S.chat.edit.id === c.id && S.chat.edit.seq === m.seq);

  // app.js's question: the pencil beside its bubble ("" when it can't be edited)
  St.chatEditBtn = (m) => {
    const c = S.chat.data;
    if (!c || S.chat.draft || !editable(c, m)) return "";
    return `<button type="button" class="btn ghost icon sm ce-edit" data-act="ce-edit" data-seq="${m.seq}" title="${esc(t("Edit"))}" aria-label="${esc(t("Edit this question"))}">${I("pencil", "sm")}</button>`;
  };
  // and in its place while it is edited: the box ("" when it isn't)
  St.chatEditBox = (m) => {
    const c = S.chat.data, e = S.chat.edit;
    if (!editing(c, m)) return "";
    const busy = !!e.busy;
    return `<div class="ce-box" role="group" aria-label="${esc(t("Edit your question"))}"><textarea id="ce-input" class="ce-ta" rows="2" aria-label="${esc(t("Edit your question"))}" ${busy ? "disabled" : ""}>${esc(e.text)}</textarea>
      <div class="ce-btns"><button type="button" class="btn ghost sm" data-act="ce-cancel" ${busy ? "disabled" : ""}>${esc(t("Cancel"))}</button><button type="button" class="btn primary sm" data-act="ce-send" ${busy ? "disabled" : ""}>${busy ? St.SPIN() : I("arrow-right", "sm")} ${esc(t("Send"))}</button></div></div>`;
  };

  const msgOf = (c, seq) => c && c.messages.find((x) => x.seq === seq && x.role === "user");
  function grow(ta) { ta.style.height = "auto"; ta.style.height = Math.min(320, ta.scrollHeight + 2) + "px"; }
  // the question drawn again (only it: an answer's drawing isn't loaded again), with the focus where it belongs
  function redraw(seq, focus) {
    const c = S.chat.data, m = msgOf(c, seq);
    if (!m || !St.renderChatMsg || !St.renderChatMsg(m)) return;
    if (focus === "box") placeBox();
    else if (focus === "pencil") { const b = $(`.msg.user[data-seq="${seq}"] .ce-edit`); if (b) b.focus({ preventScroll: true }); }
  }
  function placeBox(stay) {          // stay: the view isn't moved to it
    const ta = $("#ce-input"), e = S.chat.edit; if (!ta || !e) return;
    grow(ta);
    ta.focus({ preventScroll: true });
    const [a, b] = e.sel || [ta.value.length, ta.value.length];
    ta.setSelectionRange(a, b);
    if (stay) return;
    const box = $("#chat-msgs"), r = ta.getBoundingClientRect(), v = box && box.getBoundingClientRect();
    if (v && (r.bottom > v.bottom - 12 || r.top < v.top)) St.chatGo(r.top - v.top + box.scrollTop - Math.max(40, (box.clientHeight - r.height) / 3));
  }

  function start(seq) {
    const c = chatOf(), m = msgOf(c, seq);
    if (!m || !editable(c, m)) return;
    if (c.running) { St.toast(t("{ai} is still answering. Wait for it, or press Stop.", { ai: St.aiName() }), "info"); return; }
    const was = S.chat.edit && S.chat.edit.id === c.id ? S.chat.edit.seq : null;
    S.chat.edit = { id: c.id, seq, text: m.text || "", sel: null, busy: false };
    if (was != null && was !== seq) redraw(was);           // (one question edited at a time)
    redraw(seq, "box");
  }
  function cancel(focus = true) {
    const e = S.chat.edit; if (!e || e.busy) return;
    S.chat.edit = null;
    if (S.chat.data && S.chat.data.id === e.id) redraw(e.seq, focus ? "pencil" : "");
  }
  async function send() {
    const c = chatOf(), e = S.chat.edit;
    if (!c || !e || e.id !== c.id || e.busy) return;
    const ta = $("#ce-input"), text = String(ta ? ta.value : e.text).trim();
    e.text = ta ? ta.value : e.text;
    if (!text) { St.toast(t("Type a question first."), "info"); return; }
    // (S.chat.sending: a question from the box on its way)
    if (c.running || S.chat.sending) { St.toast(t("{ai} is still answering. Wait for it, or press Stop.", { ai: St.aiName() }), "info"); return; }
    // (files still being added would go with it, shown on none: sendChat waits for them too)
    if (St.chatUploading && St.chatUploading(c.id)) { St.toast(t("Wait until your files are added, then send."), "info"); return; }
    const later = c.messages.filter((x) => x.role === "user" && x.seq > e.seq).length;
    if (later) {
      const yes = await St.ask({ title: t("Send the edited question?"), ok: t("Send"), danger: true,
        text: later === 1 ? t("The question after it and its answer will be removed.") : t("The {n} questions after it and their answers will be removed.", { n: later }) });
      if (!yes || S.chat.edit !== e) { if (S.chat.edit === e) placeBox(); return; }
    }
    e.busy = true; redraw(e.seq);
    c.asked = {};                    // (the record of what went with the old question: the new one says its own)
    const mark = St.chatMark();
    S.chat.sending = true; St.renderComposerBtn();       // (no question from the box meanwhile: chat.py holds the chat too)
    const r = await St.call("chat_edit", c.id, e.seq, text);
    S.chat.sending = false; e.busy = false;
    if (!r.ok) {
      St.toast(r.error, "error");
      if (St.chatOn()) St.renderComposerBtn();       // (another chat opened meanwhile: its Send was drawn off too)
      if (S.chat.edit === e && S.chat.data === c) redraw(e.seq, "box");
      return;
    }
    if (S.chat.edit === e) S.chat.edit = null;
    if (S.chat.data !== c) { if (St.chatOn()) St.renderComposerBtn(); if (St.loadChats) St.loadChats(); return; }
    // as Try again: an event of the new answer may have come first (its seq was that of an old answer)
    St.askedAgain(c, r, mark);
    if (Array.isArray(r.made)) c.made = r.made;          // (what was made from the answers removed: listed further up)
    if (S.chat.id === c.id && St.chatFilesSent) St.chatFilesSent(r.files);    // (files no question had yet: on it now)
    if (St.chatOn() && S.chat.id === c.id) {
      St.renderChatHead(); St.renderChatMsgs(true);
      if (St.renderComposerBtn) St.renderComposerBtn();
      const box = $("#chat-input"); if (box) box.focus({ preventScroll: true });
    }
    if (St.loadChats) St.loadChats();
  }
  Object.assign(A, { "ce-edit": (el) => start(+el.dataset.seq), "ce-cancel": () => cancel(), "ce-send": () => send() });
  St.chatEdit = { start, cancel, send };

  // the box: what is typed is kept (the page may draw the question again), Enter sends, Escape cancels
  const keep = (ta) => { const e = S.chat.edit; if (e && !e.busy) { e.text = ta.value; e.sel = [ta.selectionStart, ta.selectionEnd]; } };
  document.addEventListener("input", (ev) => { if (ev.target && ev.target.id === "ce-input") { keep(ev.target); grow(ev.target); } });
  ["keyup", "mouseup"].forEach((k) => document.addEventListener(k, (ev) => { if (ev.target && ev.target.id === "ce-input") keep(ev.target); }));
  document.addEventListener("keydown", (ev) => {
    if (!ev.target || ev.target.id !== "ce-input" || ev.isComposing) return;
    if (ev.key === "Enter" && !ev.shiftKey && !ev.ctrlKey && !ev.altKey) { ev.preventDefault(); ev.stopPropagation(); send(); }
    else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); cancel(); }
  }, true);
  // the whole list drawn again while the box had the focus: it gets it back, the words and the caret where they were
  // (left by the student, not taken away with the list: it stays where they put the focus)
  let had = false;
  document.addEventListener("focusin", (ev) => { had = !!(ev.target && ev.target.id === "ce-input"); });
  document.addEventListener("focusout", (ev) => { const el = ev.target; if (el && el.id === "ce-input") setTimeout(() => { if (el.isConnected) had = false; }, 0); });
  if (typeof MutationObserver === "function" && document.body) {
    new MutationObserver(() => {
      const ta = $("#ce-input");
      if (had && ta && document.activeElement !== ta && (!document.activeElement || document.activeElement === document.body)) placeBox(true);
    }).observe(document.body, { childList: true, subtree: true });
  }

  // ---- the browser preview (app.js's made-up chats): the question and all after it go, then asked as chat_send does
  if (St.mocks) {
    St.mocks.chat_edit = (id, seq, text) => {
      const c = (St.mockChats || {})[id];
      if (!c) return { ok: false, error: t("This chat no longer exists.") };
      if (c.messages.some((m) => m.status === "streaming")) return { ok: false, error: t("{ai} is still answering the previous question.", { ai: St.aiName() }) };
      const m = c.messages.find((x) => x.seq === seq && x.role === "user");
      if (!m) return { ok: false, error: t("This question can't be edited.") };
      const kept = c.messages.filter((x) => x.seq < seq), after = kept.length ? kept[kept.length - 1].seq : 0;
      c.made = (c.made || []).map((x) => ((x.after || 0) >= seq ? { ...x, after } : x));
      c.messages = kept;
      const r = St.Mock.chat_send(id, String(text).trim());
      return { ...r, removed_from: seq, question: String(text).trim(), made: JSON.parse(JSON.stringify(c.made)) };
    };
  }
})();
