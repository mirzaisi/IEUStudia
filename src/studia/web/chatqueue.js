/* IEUStudia — messages written while an answer is being written (w-chat), on the Ask page and in the side panel.
 * Enter while the AI answers queues the message (as Claude Code does): it waits above the box, where it can be edited,
 * removed or sent at once with Steer, and goes by itself when the answer ends. Steer stops the answer (what it wrote
 * stays) and sends the message as a redirection of it (chat.py's steer). A queue is the page's own, per chat, until it
 * goes. Plugs into app.js through window.Studia (chatHold, chatQueueHTML, chatQueueNext). */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, A, I, esc, call } = St;
  const Q = {};                         // chat id -> [{ id, text }]
  let n = 0;
  const here = () => (!S.chat.draft && S.chat.id ? S.chat.id : "");
  const running = () => !!(S.chat.data && S.chat.data.id === here() && S.chat.data.running);
  const list = (id = here()) => (id && Q[id]) || [];

  St.chatQueueHTML = () => {
    const items = list();
    if (!items.length) return "";
    const busy = running();
    return `<div class="cq" role="list" aria-label="${esc(t("Waiting to be sent"))}">${items.map((x, i) => `<div class="cq-item" role="listitem">
      <span class="cq-ico" aria-hidden="true">${I("clock", "xs")}</span><span class="cq-t" title="${esc(x.text)}">${esc(x.text)}</span>
      <span class="cq-when">${esc(!busy ? t("Not sent") : i === 0 ? t("Sent when this answer ends") : t("Then this one"))}</span>
      ${busy ? `<button type="button" class="btn sm" data-act="cq-steer" data-id="${x.id}" title="${esc(t("Stop the answer now and redirect it with this message (what it wrote stays)"))}">${I("arrow-right", "sm")} ${esc(t("Steer"))}</button>`
        : `<button type="button" class="btn sm" data-act="cq-send" data-id="${x.id}">${I("arrow-right", "sm")} ${esc(t("Send"))}</button>`}
      <button type="button" class="btn ghost icon sm" data-act="cq-edit" data-id="${x.id}" title="${esc(t("Edit"))}" aria-label="${esc(t("Edit"))}">${I("pencil", "sm")}</button>
      <button type="button" class="btn ghost icon sm" data-act="cq-del" data-id="${x.id}" title="${esc(t("Remove"))}" aria-label="${esc(t("Remove"))}">${I("x-circle", "sm")}</button></div>`).join("")}</div>`;
  };
  const render = () => { const box = document.getElementById("chat-queue"); if (box) box.innerHTML = St.chatQueueHTML(); };
  St.chatQueueRender = render;

  // sendChat (app.js) while an answer is written: the message waits here. ``fromBox``: it came from the box (emptied);
  // ``done``: what sendChat does when a message goes (the quote above the box is used)
  let held = 0, lastHeld = "";          // (go: a message sendChat kept here is not put back a second time)
  St.chatHold = (text, fromBox, done) => {
    const id = here();
    if (!id || !String(text || "").trim()) return false;
    (Q[id] = Q[id] || []).push({ id: ++n, text: String(text).trim() });
    held++; lastHeld = String(text).trim();
    if (fromBox) {
      S.chat.input = "";
      const ta = document.getElementById("chat-input");
      if (ta) { ta.value = ""; ta.dispatchEvent(new Event("input", { bubbles: true })); }
    }
    if (done) done();
    render();
    return true;
  };

  const take = (id, qid) => { const items = list(id), i = items.findIndex((x) => x.id === +qid); return i < 0 ? null : items.splice(i, 1)[0]; };
  async function go(x, steer) {
    const id = here();
    if (!steer && running()) { (Q[id] = Q[id] || []).unshift(x); render(); return; }   // (an answer started: it waits, first)
    render();
    const before = held;
    const r = St.sendChat ? await St.sendChat(x.text, steer ? { steer: true } : undefined) : null;
    // not sent (an error was said): it waits again, unless sendChat's chatHold already kept it (no second copy)
    if (!r && !(held > before && lastHeld === x.text)) (Q[id] = Q[id] || []).unshift(x);
    render();
  }
  // an answer ended (app.js's onChat): this chat's first waiting message goes, a moment later (the app lets go of the
  // chat just after its last event). Only after a finished answer: one stopped by Stop keeps them waiting
  St.chatQueueNext = (e) => {
    render();
    if (!e || e.state !== "done" || e.chat_id !== here() || !list().length) return;
    setTimeout(() => {
      if (e.chat_id !== here() || running() || S.chat.sending || !list().length) return;
      go(list().shift(), false);
    }, 600);
  };

  Object.assign(A, {
    "cq-steer": (el) => { const x = take(here(), el.dataset.id); if (x) go(x, true); },
    "cq-send": (el) => { const x = take(here(), el.dataset.id); if (x) go(x, false); },
    "cq-del": (el) => { take(here(), el.dataset.id); render(); },
    "cq-edit": (el) => {                // back in the box (after what is typed there), to change and send again
      const x = take(here(), el.dataset.id); if (!x) return;
      const ta = document.getElementById("chat-input");
      const v = ta && ta.value.trim() ? `${ta.value.trim()}\n${x.text}` : x.text;
      S.chat.input = v;
      if (ta) { ta.value = v; ta.dispatchEvent(new Event("input", { bubbles: true })); ta.focus(); }
      render();
    },
  });

  // ---- the browser preview: Steer stops the made-up answer and asks again (app.js's mock chat)
  St.mocks.chat_steer = (id, text) => {
    if (St.Mock && St.Mock.chat_stop) St.Mock.chat_stop(id);
    const r = St.Mock && St.Mock.chat_send ? St.Mock.chat_send(id, text) : { ok: false, error: "" };
    const c = (St.mockChats || {})[id], q = c && c.messages.find((m) => m.seq === r.user_seq);
    if (q) q.usage = { ...(q.usage || {}), steer: true };
    return { ...r, steer: true };
  };
  St._chatQueue = Q;                    // (the page tests)
})();
