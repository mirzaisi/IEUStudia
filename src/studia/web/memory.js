/* IEUStudia — the student's memory (w-chat; memory.py): Settings → Memory lists the short notes the chat keeps about
 * them (their preferences, goals, what they find hard, exam habits), each editable and deletable, with an Add box
 * (their words, written into a short note by their AI) and a switch that turns it off; an answer that kept a note says
 * so under it, with Undo. Notes stay on this PC and go only inside the student's own AI requests. (5.3.0) A note with
 * health, beliefs or the like is not saved (said under the answer, or at the box), and one kept before that holds them
 * is listed with why it is not sent to the AI (memory.py), and the answer that kept it says it is kept but not sent.
 * Plugs into app.js and chatactions.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, A, I, esc, call, toast } = St;
  // at: when the notes last came; asked: when the call that brought them went; seen: the notes answers said they kept,
  // and when each was first drawn (a new one: asked again); draft: what is typed in the Add box (kept over redraws and
  // a failed Add); undone: the notes Undo took back under an answer; addError, editError: why the words in the Add box
  // or in an edit were not saved (5.3.0: health, beliefs and the like, memory.py), said at that box; editDraft: the
  // words of that edit, kept so they can be changed
  const M = S.memory5 = { data: null, loading: false, editing: "", adding: false, at: 0, asked: 0, seen: new Map(), draft: "", undone: new Set(), addError: "", editError: "", editDraft: null };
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
  // (5.3.0) a note an answer kept before that is now held (memory.py: it holds health, beliefs and the like): its line
  // no longer says it was saved and offers no Undo; it says the note is kept but not sent, and leads to Chat memory
  const heldNote = (id) => (M.data && (M.data.items || []).find((x) => x.id === id && x.held)) || null;
  // (its words, then " · " before what can be done, as the line of a note saved: "… · Undo · Chat memory")
  const heldInner = (text) => `${I("eye-off", "xs")}<span>${esc(t("Kept, but not sent to the AI:"))} <b>${esc(text)}</b></span> · <button class="link" data-act="mem-settings">${esc(t("Chat memory"))}</button>`;
  function prune() {
    for (const el of document.querySelectorAll(".mem-line[data-mem]")) {
      if (gone(el.dataset.mem)) { el.remove(); continue; }
      const h = !M.undone.has(el.dataset.mem) && heldNote(el.dataset.mem);
      if (h) {
        if (!el.classList.contains("held")) { el.classList.add("held"); el.innerHTML = heldInner(h.text); }
        continue;
      }
      const b = mine(el.dataset.mem) && el.querySelector("[data-act=mem-undo]");
      if (!b) continue;
      const dot = b.nextSibling;
      if (dot && dot.nodeType === 3 && dot.textContent.includes("·")) dot.remove();
      b.remove();
    }
  }

  // what was not saved, at the box it was typed in
  const errHTML = (id, msg) => msg ? `<div class="err mem-err" id="${id}" role="alert">${I("alert-circle", "sm")}<span>${esc(msg)}</span></div>` : "";
  function itemHTML(x) {
    if (M.editing === x.id) {
      const words = M.editDraft == null ? x.text : M.editDraft;
      return `<div class="mem-item"><input class="input sm grow" id="mem-edit" value="${esc(words)}" maxlength="220" aria-label="${esc(t("Edit"))}"${M.editError ? ' aria-invalid="true" aria-describedby="mem-edit-err"' : ""}>
        <button class="btn sm primary" data-act="mem-save" data-id="${esc(x.id)}">${esc(t("Save"))}</button>
        <button class="btn sm ghost" data-act="mem-cancel">${esc(t("Cancel"))}</button></div>${errHTML("mem-edit-err", M.editError)}`;
    }
    // a note kept before 5.3.0 that holds health, beliefs and the like (memory.py's held): listed with why it is not
    // sent, for the student to edit or delete; never deleted for them
    const text = x.held ? `<div class="grow"><span>${esc(x.text)}</span><div class="mem-held">${I("eye-off", "xs")}<span>${esc(x.held_why || "")}</span></div></div>`
      : `<span class="grow">${esc(x.text)}</span>`;
    return `<div class="mem-item${x.held ? " held" : ""}"${x.held ? ` data-held="${esc(x.held)}"` : ""}>${text}<span class="mem-kind">${esc(KIND()[x.kind] || "")}</span>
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
    const add = `<div class="mem-add"><input class="input" id="mem-new" maxlength="400" value="${esc(M.draft)}" placeholder="${esc(t("Tell the chat something to remember, in your own words…"))}" aria-label="${esc(t("Add a note"))}" ${on ? "" : "disabled"}${M.addError ? ' aria-invalid="true" aria-describedby="mem-new-err"' : ""}>
      <button class="btn sm" data-act="mem-add" ${on && !M.adding ? "" : "disabled"}>${M.adding ? (St.SPIN ? St.SPIN() : "") : I("plus", "sm")} ${esc(t("Add"))}</button></div>${errHTML("mem-new-err", M.addError)}`;
    return { id: "sec-memory", icon: "bookmark", label: t("Chat memory"),
      main: `<div id="set-memory">${row(esc(t("Remember things about me")), esc(t("Short notes about your preferences, your goals and what you find hard, used by chats and Make. They stay on this PC and go only inside your own AI requests.")), sw)}
        ${on ? list + add : ""}</div>` };
  };

  // under an answer that kept a note (chat.py's _remember): what it kept, Undo, and where they all are
  St.memoryLineHTML = (m, streaming) => {
    const usage = (m && m.usage) || {};
    const got = (usage.remembered || []).filter((x) => x && x.text);
    // a note the answer asked to keep that held health, beliefs and the like (memory.py): not kept, said in one line
    const refused = (usage.not_kept || []).length ? `<div class="mem-line mem-refused">${I("shield", "xs")}<span>${esc(t("Not saved: notes can't hold health, religion, origin or similar details."))}</span></div>` : "";
    if (streaming) return "";
    if (!got.length) return refused;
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
      : heldNote(x.id) ? `<div class="mem-line held" data-mem="${esc(x.id)}">${heldInner(heldNote(x.id).text)}</div>`
      : `<div class="mem-line" data-mem="${esc(x.id)}">${I("bookmark", "xs")}<span>${esc(t("Saved to memory:"))} <b>${esc(x.text)}</b></span> · ${mine(x.id) ? "" :`<button class="link" data-act="mem-undo" data-id="${esc(x.id)}">${esc(t("Undo"))}</button> · `}<button class="link" data-act="mem-settings">${esc(t("Chat memory"))}</button></div>`).join("") + refused;
  };
  const undoneInner = () => `${I("check", "xs")}<span>${esc(t("Not kept."))}</span>`;
  const undoneHTML = (id) => `<div class="mem-line" data-mem="${esc(id)}">${undoneInner()}</div>`;

  Object.assign(A, {
    "mem-on": async (el) => { const t0 = Date.now(); take(await call("memory_on", !!el.checked), t0); },
    "mem-add": async () => {
      const box = document.getElementById("mem-new"), text = box ? box.value.trim() : "";
      if (!text || M.adding) return;
      M.draft = box.value; M.adding = true; M.addError = ""; redraw();   // (the box keeps the words while it is written, and after a failure)
      const t0 = Date.now(), r = await call("memory_add", text);
      M.adding = false;
      if (r.ok && M.draft.trim() === text) M.draft = "";    // (not what was typed after it went)
      if (r && !r.ok && r.refused) { M.addError = r.error; redraw(); return; }     // (said at the box, the words stay)
      if (take(r, t0)) toast(t("Saved to memory."), "success"); else redraw();
    },
    "mem-edit": (el) => { M.editing = el.dataset.id; M.editError = ""; M.editDraft = null; redraw(); const i = document.getElementById("mem-edit"); if (i) i.focus(); },
    "mem-cancel": () => { M.editing = ""; M.editError = ""; M.editDraft = null; redraw(); },
    "mem-save": async (el) => {
      const i = document.getElementById("mem-edit"), words = i ? i.value : "";
      const t0 = Date.now(), r = await call("memory_update", el.dataset.id, words);
      if (r && !r.ok && r.refused) {                        // not saved: said at the box, with the words kept to change
        M.editError = r.error; M.editDraft = words; redraw();
        const again = document.getElementById("mem-edit"); if (again) again.focus();
        return;
      }
      if (r.ok) { M.editing = ""; M.editError = ""; M.editDraft = null; }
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
  // what is typed is kept over redraws; typing again takes away what the box said about the words before
  const unsaid = (box, id) => {
    const said = document.getElementById(id);
    if (said) said.remove();
    box.removeAttribute("aria-invalid"); box.removeAttribute("aria-describedby");
  };
  document.addEventListener("input", (e) => {
    const box = e.target;
    if (!box) return;
    if (box.id === "mem-new") { M.draft = box.value; if (M.addError) { M.addError = ""; unsaid(box, "mem-new-err"); } }
    if (box.id === "mem-edit") { M.editDraft = box.value; if (M.editError) { M.editError = ""; unsaid(box, "mem-edit-err"); } }
  }, true);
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
    memory_update: (id, text) => { const x = mock.items.find((i) => i.id === id); if (x) { x.text = String(text).trim(); x.source = "student"; delete x.held; delete x.held_why; } return now(); },
    memory_delete: (id, undo) => {
      if (undo && mock.items.some((i) => i.id === id && i.source === "student")) return { ...now(), kept: true };
      mock.items = mock.items.filter((i) => i.id !== id); return now();
    },
  });
})();
