/* IEUStudia — the student's memory (w-chat; memory.py): Settings → Memory lists the short notes the chat keeps about
 * them (their preferences, goals, what they find hard, exam habits), each editable and deletable, with an Add box
 * (their words, written into a short note by their AI) and a switch that turns it off; an answer that kept a note says
 * so under it, with Undo. Notes stay on this PC and go only inside the student's own AI requests. Plugs into app.js
 * and chatactions.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, A, I, esc, call, toast } = St;
  // at: when the notes last came; asked: when the call that brought them went; seen: the notes answers said they kept,
  // and when each was first drawn (a new one: asked again); draft: what is typed in the Add box (kept over redraws and
  // a failed Add); undone: the notes Undo took back under an answer
  const M = S.memory5 = { data: null, loading: false, editing: "", adding: false, at: 0, asked: 0, seen: new Map(), draft: "", undone: new Set() };
  // (5.1.0, item 12) a "preference" note is shown as Preferences, no longer "How you learn": the memory keeps what the
  // student wants (a diagram with each explanation, short answers), never a learning-style label (memory.py). The
  // kind kept is the same, so older notes read as they were.
  const KIND = () => ({ preference: t("Preferences"), goal: t("Goal"), struggle: t("Finds hard"), habit: t("Exam habit") });
  const FRESH_MS = 3000;

  // asked again in the background each time the section is drawn (at most every few seconds: its answer draws it once
  // more), and redrawn only when the notes changed and nothing is being typed in it
  function load() {
    if (M.loading || (M.data && Date.now() - M.at < FRESH_MS)) return;
    M.loading = true;
    const t0 = Date.now();
    call("memory_get").then((r) => {
      M.loading = false; M.at = Date.now();
      if (!r || !r.ok) return;
      const same = M.data && JSON.stringify(M.data) === JSON.stringify(r);
      M.data = r; M.asked = Math.max(M.asked, t0);
      if (!same && !M.editing && !M.adding) redraw();
      prune();
    });
  }
  // the Add box being typed in keeps the focus and the caret (renderView puts back only a box it can find again by its
  // data-act, and this one has none)
  const redraw = () => {
    if (S.view.name !== "settings") return;
    const a = document.activeElement, typing = a && a.id === "mem-new" ? [a.selectionStart, a.selectionEnd, a.selectionDirection] : null;
    St.renderView();
    const box = typing && document.getElementById("mem-new");
    if (box && box !== document.activeElement && !box.disabled) {
      box.focus({ preventScroll: true });
      try { box.setSelectionRange(typing[0], typing[1], typing[2] || "none"); } catch (e) { /* no caret to put back */ }
    }
  };
  // ``t0``: when the call that answered went (the notes it lists are those kept by then)
  const take = (r, t0) => {
    if (!r.ok) { toast(r.error, "error"); return false; }
    M.data = r; M.at = Date.now(); if (t0) M.asked = Math.max(M.asked, t0);
    redraw(); prune(); return true;
  };
  // an answer's note no longer in the memory (deleted in Settings, or Undo before the app was closed): its line goes.
  // Only one the memory was asked for after the line was first drawn (a note just kept may not be in older notes)
  const gone = (id) => {
    if (!M.data || M.undone.has(id) || !((M.seen.get(id) || Infinity) < M.asked)) return false;
    return !((M.data.items || []).some((x) => x.id === id));
  };
  // a note the student changed in Settings is theirs now (memory.update): Undo under the answer no longer takes it back
  const mine = (id) => !!M.data && (M.data.items || []).some((x) => x.id === id && x.source === "student");
  function prune() {
    for (const el of document.querySelectorAll(".mem-line[data-mem]")) {
      if (gone(el.dataset.mem)) { el.remove(); continue; }
      const b = mine(el.dataset.mem) && el.querySelector("[data-act=mem-undo]");
      if (!b) continue;
      const dot = b.nextSibling;
      if (dot && dot.nodeType === 3 && dot.textContent.includes("·")) dot.remove();
      b.remove();
    }
  }

  function itemHTML(x) {
    if (M.editing === x.id) {
      return `<div class="mem-item"><input class="input sm grow" id="mem-edit" value="${esc(x.text)}" maxlength="220" aria-label="${esc(t("Edit"))}">
        <button class="btn sm primary" data-act="mem-save" data-id="${esc(x.id)}">${esc(t("Save"))}</button>
        <button class="btn sm ghost" data-act="mem-cancel">${esc(t("Cancel"))}</button></div>`;
    }
    return `<div class="mem-item"><span class="grow">${esc(x.text)}</span><span class="mem-kind">${esc(KIND()[x.kind] || "")}</span>
      <button class="btn ghost icon sm" data-act="mem-edit" data-id="${esc(x.id)}" title="${esc(t("Edit"))}" aria-label="${esc(t("Edit"))}">${I("pencil", "sm")}</button>
      <button class="btn ghost icon sm" data-act="mem-del" data-id="${esc(x.id)}" title="${esc(t("Delete"))}" aria-label="${esc(t("Delete"))}">${I("x-circle", "sm")}</button></div>`;
  }
  // Settings → Memory (app.js's settingsSections)
  St.memorySection = () => {
    load();
    const d = M.data, on = !d || d.on !== false, items = (d && d.items) || [];
    const row = (title, sub, ctl) => `<div class="set-row"><div class="txt"><div class="t">${title}</div><div class="d">${sub}</div></div>${ctl}</div>`;
    const sw = `<input type="checkbox" class="switch" data-act="mem-on" ${on ? "checked" : ""} aria-label="${esc(t("Remember things about me"))}">`;
    const list = !d ? `<div class="dim sm">${St.SPIN ? St.SPIN() : ""}</div>`
      : items.length ? `<div class="mem-list">${items.map(itemHTML).join("")}</div>`
      : `<div class="dim sm">${esc(t("Nothing yet. The chat adds a note when you tell it how you like your answers, a goal, or what you find hard, or when you say “remember…”."))}</div>`;
    const add = `<div class="mem-add"><input class="input" id="mem-new" maxlength="400" value="${esc(M.draft)}" placeholder="${esc(t("Tell the chat something to remember, in your own words…"))}" aria-label="${esc(t("Add a note"))}" ${on ? "" : "disabled"}>
      <button class="btn sm" data-act="mem-add" ${on && !M.adding ? "" : "disabled"}>${M.adding ? (St.SPIN ? St.SPIN() : "") : I("plus", "sm")} ${esc(t("Add"))}</button></div>`;
    return { id: "sec-memory", icon: "bookmark", label: t("Chat memory"),
      main: `<div id="set-memory">${row(esc(t("Remember things about me")), esc(t("Short notes about your preferences, your goals and what you find hard, used by chats and Make. They stay on this PC and go only inside your own AI requests.")), sw)}
        ${on ? list + add : ""}</div>` };
  };

  // under an answer that kept a note (chat.py's _remember): what it kept, Undo, and where they all are
  St.memoryLineHTML = (m, streaming) => {
    const got = (((m && m.usage) || {}).remembered || []).filter((x) => x && x.text);
    if (streaming || !got.length) return "";
    // a note not seen before: the list is asked for again (Settings, open beside the chat panel, follows it; a line
    // whose note is no longer kept goes)
    const fresh = got.filter((x) => x.id && !M.seen.has(x.id));
    if (fresh.length) {
      const now = Date.now();
      fresh.forEach((x) => M.seen.set(x.id, now));
      M.at = 0;
      setTimeout(load, 0);
    }
    return got.filter((x) => !gone(x.id)).map((x) => M.undone.has(x.id) ? undoneHTML(x.id)
      : `<div class="mem-line" data-mem="${esc(x.id)}">${I("bookmark", "xs")}<span>${esc(t("Saved to memory:"))} <b>${esc(x.text)}</b></span>
      ${mine(x.id) ? "" : `<button class="link" data-act="mem-undo" data-id="${esc(x.id)}">${esc(t("Undo"))}</button> · `}<button class="link" data-act="mem-settings">${esc(t("Chat memory"))}</button></div>`).join("");
  };
  const undoneInner = () => `${I("check", "xs")}<span>${esc(t("Not kept."))}</span>`;
  const undoneHTML = (id) => `<div class="mem-line" data-mem="${esc(id)}">${undoneInner()}</div>`;

  Object.assign(A, {
    "mem-on": async (el) => { const t0 = Date.now(); take(await call("memory_on", !!el.checked), t0); },
    "mem-add": async () => {
      const box = document.getElementById("mem-new"), text = box ? box.value.trim() : "";
      if (!text || M.adding) return;
      M.draft = box.value; M.adding = true; redraw();       // (the box keeps the words while it is written, and after a failure)
      const t0 = Date.now(), r = await call("memory_add", text);
      M.adding = false;
      if (r.ok && M.draft.trim() === text) M.draft = "";    // (not what was typed after it went)
      if (take(r, t0)) toast(t("Saved to memory."), "success"); else redraw();
    },
    "mem-edit": (el) => { M.editing = el.dataset.id; redraw(); const i = document.getElementById("mem-edit"); if (i) i.focus(); },
    "mem-cancel": () => { M.editing = ""; redraw(); },
    "mem-save": async (el) => {
      const i = document.getElementById("mem-edit");
      const t0 = Date.now(), r = await call("memory_update", el.dataset.id, i ? i.value : "");
      if (r.ok) M.editing = "";
      take(r, t0);
    },
    "mem-del": async (el) => { const t0 = Date.now(); take(await call("memory_delete", el.dataset.id), t0); },
    // Undo under the answer: the note goes and the notes it replaced come back (memory.py); its line says so from now on
    "mem-undo": async (el) => {
      const id = el.dataset.id;
      M.undone.add(id);
      const t0 = Date.now(), r = await call("memory_delete", id, true);
      // changed in Settings since it was kept: theirs, it stays (memory.py), and its line loses Undo (prune)
      if (r && r.ok && r.kept) {
        M.undone.delete(id); take(r, t0);
        toast(t("You changed this note in Chat memory, so it stays. You can delete it there."), "info");
        return;
      }
      if (!take(r, t0)) { M.undone.delete(id); return; }
      for (const line of document.querySelectorAll(`.mem-line[data-mem="${CSS.escape(id)}"]`)) line.innerHTML = undoneInner();
    },
    "mem-settings": () => { if (St.settingsGo) St.settingsGo("sec-memory"); },
  });
  document.addEventListener("input", (e) => { if (e.target && e.target.id === "mem-new") M.draft = e.target.value; }, true);
  document.addEventListener("keydown", (e) => {        // Enter in the boxes: Add, or Save; Escape in an edit: Cancel
    if (e.key === "Escape" && e.target && e.target.id === "mem-edit") {
      e.preventDefault(); e.stopPropagation();
      A["mem-cancel"]();
      return;
    }
    if (e.key !== "Enter" || e.isComposing || !e.target) return;
    const b = e.target.id === "mem-new" ? document.querySelector("[data-act='mem-add']") : e.target.id === "mem-edit" ? document.querySelector("[data-act='mem-save']") : null;
    if (b) { e.preventDefault(); b.click(); }
  }, true);

  // ---- the browser preview: made-up notes, kept while the page is open (the app keeps them in its library)
  const mock = { on: true, items: [
    { id: "a1", text: "Wants every symbol explained from zero, with worked examples", kind: "preference", source: "chat", at: 3 },
    { id: "a2", text: "Finds small-signal AC analysis of BJT amplifiers hard", kind: "struggle", source: "chat", at: 2 },
    { id: "a3", text: "Studies the night before quizzes; likes a one-page formula list", kind: "habit", source: "student", at: 1 }] };
  const now = () => ({ ok: true, on: mock.on, items: mock.items.slice().sort((a, b) => b.at - a.at) });
  Object.assign(St.mocks, {
    memory_get: now,
    memory_on: (on) => { mock.on = !!on; return now(); },
    memory_add: (text) => { mock.items.push({ id: "m" + Date.now(), text: String(text).trim().replace(/^./, (c) => c.toUpperCase()), kind: "preference", source: "student", at: Date.now() }); return now(); },
    memory_update: (id, text) => { const x = mock.items.find((i) => i.id === id); if (x) { x.text = String(text).trim(); x.source = "student"; } return now(); },
    memory_delete: (id, undo) => {
      if (undo && mock.items.some((i) => i.id === id && i.source === "student")) return { ...now(), kept: true };
      mock.items = mock.items.filter((i) => i.id !== id); return now();
    },
  });
})();
