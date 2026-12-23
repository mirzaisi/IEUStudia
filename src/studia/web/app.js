/* IEUStudia UI. Talks to Python through window.pywebview.api (real) or an in-file mock (browser). */
(function () {
  "use strict";

  // ------------------------------------------------------------------ helpers
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const I = (n, c = "") => (window.LSIcons ? LSIcons.svg(n, c) : "");
  const SPIN = () => (window.LSIcons ? LSIcons.spinner("spin") : "…");
  const fmtDur = t.dur;                                   // 1 h 5 min · 1 sa 5 dk
  const pct = (p) => `${Math.round((p || 0) * 100)}%`;    // a CSS width: not text (text uses t.pct)
  const scaleX = (p) => `scaleX(${Math.round((p || 0) * 100) / 100})`;   // the queue's bars: the same, as a transform
  const pctText = (p) => t.pct(Math.round((p || 0) * 100) / 100);   // 45% · %45, rounded like the width
  const leftText = t.left;
  const jobDetail = (j) => [j.detail, leftText(etaNow(j))].filter(Boolean).join(" · ");   // "Transcribing passage 40 of 600 · about 25 min left" (counting down)
  const rel = t.ago;
  // "in 1 request" · "in 3 requests" (Turkish "3 istekte"): a second count in a sentence whose plural follows another
  const inRequests = (n) => t.n(n, "in {n} request", "in {n} requests", { n: t.num(n) });
  const initials = (n) => t.upper((n || "?").split(/\s+/).map((w) => w[0]).slice(0, 2).join(""));   // in Turkish i → İ

  // ------------------------------------------------------------------ state
  const S = {
    mode: "loading", boot: null, profile: null, profiles: [], profileId: "main", settings: {}, courses: [], queue: [], lastSync: null,
    system: { gpu: null, presets: [], ai: { available: false }, engine: {} },
    view: { name: "new" }, selected: new Set(), expanded: new Set(),
    sync: { running: false, message: "", error: "" }, engine: null,
    day: null, dayFind: "", ai: { running: false, text: "", dayKey: null },
    lib: null, search: { q: "", res: null, course: "", kind: "", busy: false, items: [] }, signin: { busy: false, error: "" },
    chat: { list: null, id: null, data: null, draft: null, input: "", inputs: {}, sending: false, scroll: null, quotes: {}, follow: true }, limits: {},   // inputs: each chat's unsent question; quotes: its "Ask about this" words; follow: the view follows an answer being written
    update: {},      // a new version: updates.status(), plus state/done/total/error while it downloads
  };
  let REAL = false;
  // Extension points: views/events/actions from the other UI files (course.js, plans.js) plug in here.
  const Studia = window.Studia = { views: {}, onEvents: {}, mocks: {}, after: {}, onGo: {}, onLeave: {}, crumbs: {}, inputs: {} };

  // ------------------------------------------------------------------ API bridge
  function call(name, ...args) {
    if (REAL) {
      const fn = window.pywebview.api[name];
      if (typeof fn !== "function") return Promise.resolve({ ok: false, error: `no ${name}` });
      return fn(...args).catch((e) => ({ ok: false, error: String(e) }));
    }
    const fn = Mock[name] || Studia.mocks[name];
    return Promise.resolve(fn ? fn(...args) : { ok: false, error: "not in mock" });
  }
  window.__lsEvent = (e) => { try { onEvent(e); } catch (err) { console.error(err); reportError("event " + (e && e.type), err); } };
  // an open that didn't happen (a link, a folder, a file) says why, instead of a click that seems to do nothing; a link
  // copied instead (no browser) says so calmly. The open's answer is passed on.
  Studia.said = (p) => p.then((r) => { if (r && r.ok === false && r.error) toast(r.error, r.copied ? "info" : "error"); return r; });

  // script errors go to the app's log (they are otherwise invisible in the desktop window)
  let reported = 0;
  function reportError(kind, err) {
    if (!REAL || reported >= 20) return;
    reported++;
    const message = err && err.message ? err.message : String(err);
    call("log_client_error", { kind, message: message.slice(0, 500), stack: String((err && err.stack) || "").slice(0, 2000), view: S.view && S.view.name });
  }
  window.addEventListener("error", (e) => reportError("error", e.error || `${e.message} (${e.filename}:${e.lineno}:${e.colno})`));
  window.addEventListener("unhandledrejection", (e) => reportError("promise", e.reason));

  // ------------------------------------------------------------------ theme
  function applyTheme() {
    const theme = S.settings.theme || "system";
    try { localStorage.setItem("studia-theme", theme); } catch (e) { /* storage may be unavailable */ }
    const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    document.documentElement.style.setProperty("--read", String((+S.settings.text_size || 100) / 100));   // reading text
  }
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

  // ------------------------------------------------------------------ events from Python
  function onEvent(e) {
    switch (e.type) {
      case "courses":
        setCourses(e.courses); renderSidebar();
        if (Studia.onEvents.courses) Studia.onEvents.courses(e);
        else if (["course", "new"].includes(S.view.name)) renderView();
        break;
      case "job": onJob(e); break;
      case "queue": {
        const had = new Map((S.queue || []).map((j) => [j.id, j]));
        if (S.paused && !e.paused && S.pausedAt) had.forEach((j) => { if (j._etaAt) j._etaAt += performance.now() - S.pausedAt; });   // the time left stood still while paused
        S.queue = e.jobs || []; S.queue.forEach((j) => stamp(j, had.get(j.id)));
        if (!S.queue.length) S.engine = null;            // the speech model is downloaded or loaded only for a lecture
        S.batch = e.batch || {}; S.batch._at = performance.now(); S.battery = !!e.battery;
        if (!!e.paused !== !!S.paused) S.pausedAt = e.paused ? performance.now() : 0;
        S.paused = !!e.paused; S.pauseNote = e.pause_note || ""; renderQueue();
        if (Studia.onEvents.queue) Studia.onEvents.queue(e);       // (an exam page's "1 lecture queued": examroom.js)
        break;
      }
      case "engine":                                    // (a download's pace, for its time left: engDetail)
        if (e.phase !== "download") S.engDl = null;
        else {
          // a new baseline: the first event, one counted afresh (lower), or a jump right at the start: a download
          // that resumes reports the parts already on disk at once, which is no speed (it said "less than a minute
          // left" for minutes)
          const p = e.progress || 0, d = S.engDl, at = performance.now();
          if (!d || p < d.p0 || (p - d.p0 > 0.05 && at - d.t0 < 3000)) S.engDl = { t0: at, p0: p };
        }
        S.engine = e.phase === "ready" ? null : e; renderQueue(); break;
      case "sync": onSync(e); break;
      case "content": onContent(e); break;
      case "system":
        S.system = { ...S.system, ...e }; if (S.view.name === "settings") renderView(); renderTop();
        if (S.view.name === "day") renderDayActions();
        if (S.view.name === "chat" && !$("#chat-input")) renderView();   // Claude availability is now known
        else if (panelOn() && !$("#chat-input")) renderChatMain();         // (the same beside a page: chatpanel.js)
        break;
      case "settings":                                  // changed by Python
        S.settings = { ...S.settings, ...(e.patch || {}) };
        if (S.view.name === "settings") renderView();
        break;
      case "toast": toast(e.message, e.level, e.action); break;     // (a reminder's: Open)
      case "open": openTarget(e.target); break;
      case "update": onUpdate(e); break;
      case "ai": onAi(e); break;
      case "chat": onChat(e); break;
      default: if (Studia.onEvents[e.type]) Studia.onEvents[e.type](e);
    }
  }
  // after the recordings, each course's files and announcements: the top bar says how far (or what is slow)
  function onContent(e) {
    const was = waitKey();
    S.content = e.phase === "progress" ? { message: e.message || "", offline: !!e.offline, why: e.why || "" }
      : e.phase === "start" ? { message: "" } : null;
    if (!(S.content || {}).offline) S.stopping = false;
    renderTop();
    homeWaitChanged(was);
    if (Studia.onEvents.content) Studia.onEvents.content(e);
  }
  // while a sync (or its files and announcements after it) waits for the connection, Home says why and offers Stop
  // waiting: drawn again when the wait starts, its reason changes, or it ends (its reason used to be in a tooltip only)
  function waitKey() {
    const step = S.sync.running ? S.sync : S.content || {};
    return step.offline ? `${step.why}|${step.message}` : "";
  }
  function homeWaitChanged(was) {
    if (waitKey() !== was && S.mode === "app" && S.view.name === "home") renderView();
  }
  function onSync(e) {
    const was = waitKey();
    if (e.phase !== "progress") S.content = null;
    if (e.phase !== "progress" || !e.offline) S.stopping = false;
    if (e.phase === "start") { S.sync = { running: true, message: e.message, error: "" }; }
    else if (e.phase === "progress") { S.sync.message = e.message; S.sync.offline = !!e.offline; S.sync.why = e.why || ""; homeWaitChanged(was); }
    else if (e.phase === "done") {
      // what it couldn't check (Panopto down, a course's recordings): the top bar and Home keep saying so, calmly; a
      // service that changed on its side: the top bar (Home warns once: services.js)
      const errs = (e.errors || []).join(" "), changed = (Studia.svcLines ? Studia.svcLines(e.changed) : []).join(" ");
      S.sync = { running: false, message: e.message, error: errs, partial: !!(errs || changed), changed }; S.lastSync = e.last_sync || new Date().toISOString();
      if (e.profile) S.profile = e.profile;
      if (e.new_count) toast(t.n(e.new_count, "{n} new recording found", "{n} new recordings found"), "success");
      if (!e.quiet) (e.errors || []).forEach((m) => toast(m, "warning"));   // the app's own half-hourly sync: nothing pops up
      if (!e.quiet && Studia.svcToast) Studia.svcToast(e.changed);           // (a change: once in this window)
      renderSidebar();
      if (S.view.name === "home") renderView();          // its greeting line said "Syncing…"
    } else if (e.phase === "error") {
      S.sync = { running: false, message: "", error: e.message };
      if (S.view.name === "home" && S.mode === "app") renderView();
      if (e.quiet) { renderTop(); return; }          // the app's own half-hourly sync: the top bar shows it, nothing pops up
      if (e.need_login) { S.mode = "signin"; S.signin.error = e.message; S.signin.openSite = !!e.open_site; render(); return; }
      toast(e.message || t("Sync failed"), "error");
    }
    renderTop();
  }
  function findRec(id) {
    for (const c of [...S.courses, ...(S.earlier || [])]) for (const d of c.days) for (const r of d.recordings) if (r.id === id) return { c, d, r };
    return null;
  }
  function onJob(e) {
    const q = !e.final && (S.queue || []).find((j) => j.id === e.id);
    if (q) { const old = { eta_s: q.eta_s, _etaAt: q._etaAt }; Object.assign(q, e); stamp(q, old); updateQueueBar(q); if (S.qpOpen) qpUpdate(q); }
    if (e.final) qpFinished(e);
    const hit = findRec(e.id);
    if (hit) {
      const r = hit.r;
      if (e.final) {
        r.progress = null; r.detail = null;
        if (e.stage === "done") {
          r.status = "done"; r.is_new = false;
          const parts = hit.d.recordings.filter((x) => x.part && !x.hidden && ownRec(hit.c, x));   // its parts (your section's)
          if (!parts.some((x) => ["queued", "downloading", "transcribing"].includes(x.status))) {   // its last one
            const whole = parts.every((x) => x.status === "done") || !r.part;
            const v = { course: hit.c.code, date: shortDate(hit.d.date), part: r.part };
            toast(hit.d.kind === "lab"
              ? (whole ? t("{course} · {date}: the lab is ready to read", v) : t("{course} · {date}: part {part} of the lab is ready to read", v))
              : (whole ? t("{course} · {date}: the lecture is ready to read", v) : t("{course} · {date}: part {part} of the lecture is ready to read", v)),
              "success", { label: t("Read"), act: "open-day", data: { day: hit.d.day_key } });
          }
        }
        else if (e.stage === "failed" && e.status === "done") {
          r.status = "done";
          // a Mac's GPU couldn't transcribe it again (jobs.MacGpuStopped): its toast offers the processor once, as a failed one's row does
          toast(t("{title} could not be transcribed again: {error}. The earlier transcript is kept.", { title: e.title, error: (e.error || t("it failed")).replace(/[.\s]+$/, "") }), "warning",
            e.cpu_offer ? { label: t("Transcribe on the processor (slow)"), act: "tx-cpu", data: { id: e.id } } : undefined);
        }
        else if (e.stage === "failed") {
          r.status = "failed"; r.error = e.error; r.no_sound = !!e.no_sound; r.cpu_offer = !!e.cpu_offer;
          if (r.no_sound) r.warnings = [{ level: "error", message: e.error || "" }];    // its only note now (jobs._warn_no_sound): not the last try's
          // a Mac's GPU couldn't (jobs.MacGpuStopped): the processor once, only when asked
          toast(`${e.title}: ${e.error || t("failed")}`, "error", r.cpu_offer ? { label: t("Transcribe on the processor (slow)"), act: "tx-cpu", data: { id: e.id } } : undefined);
        }
        else if (e.stage === "processing") { r.status = "processing"; r.error = e.error; toast(e.error || t("Not ready on Panopto yet"), "warning"); }
        if (S.view.name === "day" && S.day && S.view.dayKey === hit.d.day_key) openDay(S.view.dayKey, true);
        refreshNewDay(hit, false);
      } else {
        const before = r.status;
        r.status = { queued: "queued", downloading: "downloading", transcribing: "transcribing", writing: "transcribing" }[e.stage] || r.status;
        r.progress = e.progress; r.detail = e.detail; r.eta_s = e.eta_s;
        const busy = (s) => ["queued", "downloading", "transcribing"].includes(s);
        refreshNewDay(hit, busy(r.status) === busy(before));
        if (busy(r.status) !== busy(before)) {   // day buttons depend on it: redraw the whole card once
          const card = document.querySelector(`.day[data-day="${CSS.escape(hit.d.day_key)}"]`);
          if (card) { card.outerHTML = dayCardHTML(hit.d, hit.c); syncChecks(); }
          return;
        }
      }
      updateRow(r);
    } else if (e.final && e.local) {
      toast(e.stage !== "done" ? `${e.title}: ${e.error || ({ failed: t("failed"), cancelled: t("cancelled") }[e.stage] || e.stage)}`
        : e.unwritten ? t("Transcribed {title}, but its file could not be written to your IEUStudia folder yet: IEUStudia tries again the next time it starts.", { title: e.title })
        : t("Transcribed {title} (see \"Local files\" in your IEUStudia folder)", { title: e.title }), e.stage !== "done" ? "error" : e.unwritten ? "warning" : "success",
        // an imported file a Mac's GPU couldn't transcribe (jobs.MacGpuStopped): the processor once, only when asked
        e.stage === "failed" && e.cpu_offer ? { label: t("Transcribe on the processor (slow)"), act: "tx-cpu", data: { id: e.id } } : undefined);
    }
  }
  function onAi(e) {   // study notes being written ("start" may be coalesced away); wait: what the AI does now (waits.js)
    if (e.phase === "start" || e.phase === "progress") S.ai = { running: true, text: e.text || "", dayKey: e.day_key, kind: e.kind || "notes", label: e.label || t("Study notes"), wait: e.wait || null };
    else if (e.phase === "done") {
      S.ai = { running: false, text: "", dayKey: e.day_key, kind: e.kind, label: e.label };
      toast(t("{label} saved next to the transcript.", { label: e.label || t("Study notes") }), "success");
      if (S.day && S.day.day_key === e.day_key) { S.day.notes = [{ kind: e.kind, label: e.label, md: e.text, cards: e.cards }, ...(S.day.notes || []).filter((n) => n.kind !== e.kind)]; S.notesKind = e.kind; }
    } else if (e.phase === "error") { S.ai.running = false; if (e.cancelled) toast(t("Stopped."), "info"); else toast(e.message || t("The AI could not finish"), "error"); }
    if (S.view.name === "day") renderNotes();
  }
  // what went with a question (its slides and files: chatfiles.js says it under the question). It is always kept by
  // its seq too (questionUsage): an event may come before the page has the question, or, after Try again, while the
  // page still shows the failed one of the same seq, which the reply then replaces
  function askedWith(c, seq, sent) {
    (c.asked = c.asked || {})[seq] = sent;
    const q = c.messages.find((x) => x.seq === seq && x.role === "user");
    // (the answer's last event says it again: the question isn't drawn again then, which would close its open list)
    if (!q || JSON.stringify((q.usage || {}).sent) === JSON.stringify(sent)) return;
    q.usage = { ...(q.usage || {}), sent };
    if (chatOn() && S.chat.data === c) renderChatMsg(q);
  }
  function questionUsage(c, r) {          // (the preview says what went at once: r.sent)
    const sent = r.sent || (c.asked && c.asked[r.user_seq]);
    return { ...(r.files && r.files.length ? { files: r.files } : {}), ...(sent ? { sent } : {}), ...(r.offer ? { offer: r.offer } : {}) };
  }
  // Try again and Edit (chatedit.js) replace messages: the reply says from which seq on (removed_from), and the new
  // question's and answer's. The answer's events may come before the reply (a request the app answers itself does at
  // once, so may a quick failure), onto the message the page still has at that seq: kept then, whatever its state,
  // without what the old answer had (its quiz card, the jobs it started) unless an event said it again; else a new
  // one waits for them. mark: chatMark() before the call
  let chatEvents = 0;                     // (every event counted: those that came while the call was out)
  function askedAgain(c, r, mark) {
    const ev = c.messages.find((x) => x.seq === r.seq && x.role === "assistant" && (x.at || 0) > mark);
    const kept = ev && { ...ev, usage: (ev.usageAt || 0) > mark ? ev.usage : ev.status === "error" && ev.usage && ev.usage.error ? { error: ev.usage.error } : {} };
    c.messages = c.messages.filter((x) => x.seq < r.removed_from);
    c.messages.push({ seq: r.user_seq, role: "user", text: r.question, status: "done", usage: questionUsage(c, r) },
      kept || { seq: r.seq, role: "assistant", text: "", status: "streaming", usage: {} });
    c.running = !kept || kept.status === "streaming";
  }
  Studia.chatMark = () => chatEvents;
  function onChat(e) {   // every event is a full snapshot of one answer
    if (e.limits && Object.keys(e.limits).length) S.limits = e.limits;
    const c = S.chat.data;
    const here = c && c.id === e.chat_id;
    if (here && e.asked) askedWith(c, e.asked.seq, e.asked.sent);      // what went with the question (under it)
    if (here) {
      let m = c.messages.find((x) => x.seq === e.seq);
      if (!m) { m = { seq: e.seq, role: "assistant", text: "", status: "streaming", usage: {} }; c.messages.push(m); c.messages.sort((a, b) => a.seq - b.seq); }
      m.text = e.text || ""; m.status = e.state;
      m.wait = e.state === "streaming" ? e.wait || m.wait || null : null;      // what the AI does now (waits.js)
      m.at = ++chatEvents;                                                     // (askedAgain)
      if (e.usage) { m.usage = e.usage; m.usageAt = m.at; }
      if (e.error) m.usage = { ...(m.usage || {}), error: e.error };
      c.running = e.state === "streaming";
      // a clear request ("make a video plan for this") starts with its finished answer, once (chatactions.js); first,
      // so the answer is drawn starting, not "Not started"
      if (e.state === "done" && Studia.chatAnswered) Studia.chatAnswered(e, c);
      if (chatOn()) {                    // (on Ask, or in the panel beside another page: it goes on being written there)
        if (!renderChatMsg(m)) renderChatMsgs();
        if (e.state !== "streaming") { renderComposerBtn(); renderChatHead(); }
      }
    }
    if (e.state !== "streaming") {
      if (e.state === "error" && !(here && chatOn())) toast(e.error || t("{ai} could not answer", { ai: aiName() }), "error");
      loadChats();
    }
    if (!here && e.state === "done" && Studia.chatAnswered) Studia.chatAnswered(e, null);     // (another chat's)
    if (e.state !== "streaming" && Studia.chatQueueNext) Studia.chatQueueNext(e);   // a message waiting for it (chatqueue.js)
  }

  // ------------------------------------------------------------------ start-up screen (markup lives in index.html)
  function setSplash(msg) { const el = $("#splash-status"); if (el) el.textContent = msg; }
  // "Report a problem" (5.1, in place of Open logs, a folder of log files that led nowhere): a short report with
  // nothing personal goes on the clipboard (api.problem_report), to paste into a message to whoever helps; the log
  // folder stays one click away. On the start-up screen it is said under its buttons; in Settings → About, in a
  // dialog that shows the report, so the student sees what they would send.
  async function reportProblem() {
    const r = await call("problem_report");
    const said = !r.ok ? r.error || t("Something went wrong")
      : r.copied ? t("Details copied. Paste them into your message when you ask for help.")
      : t("The report couldn't be copied. Copy it from the box yourself (Ctrl+A, then Ctrl+C).");
    const folder = `<button class="link" data-act="logs">${t("Open the log folder")}</button>`;
    const box = (rows) => (r.text ? `<textarea class="input report-text" rows="${rows}" readonly spellcheck="false" aria-label="${esc(t("Report a problem"))}">${esc(r.text)}</textarea>` : "");
    const acts = $("#splash .splash-actions");
    if (acts) {                                  // (the box only when it couldn't be copied: the card is small)
      const old = $("#splash .splash-said"); if (old) old.remove();
      // (and who to send it to: the sidebar and Settings → About, where the contact links are, don't show yet)
      acts.insertAdjacentHTML("afterend", `<div class="splash-said">${esc(said)} ${folder}${r.ok && !r.copied ? box(5) : ""}${Studia.contact ? Studia.contact.line() : ""}</div>`);
      return;
    }
    modal(`<h2>${I("alert-circle")} ${t("Report a problem")}</h2>
      <p class="lead">${esc(said)}</p>
      ${box(9)}${r.ok && Studia.contact ? Studia.contact.send() : ""}
      <div class="dim sm">${t("It says which version runs on this PC and its last errors. Your user name, email addresses and long numbers such as a student number are left out: read it before you send it.")}</div>
      <div class="actions"><button class="btn" data-act="logs">${I("folder-open", "sm")} ${t("Open the log folder")}</button><button class="btn primary" data-act="modal-close">${t("OK")}</button></div>`);
  }
  Studia.mocks.problem_report = () => ({ ok: true, copied: true, text: "IEUStudia (preview), Windows\nStart-up: fine" });   // (the browser preview)
  function dismissSplash() {   // keep it on top of the freshly rendered app while it fades out
    const sp = $("#splash");
    if (!sp || sp.classList.contains("out")) return;
    document.body.appendChild(sp);
    requestAnimationFrame(() => { sp.classList.add("out"); setTimeout(() => sp.remove(), 320); });
  }
  function startupError(msg, logs = true) {
    const sp = $("#splash .splash-card") || $("#splash");
    if (!sp) { $("#root").innerHTML = `<div class="signin"><div class="card signin-card"><h3>${t("Something went wrong")}</h3><p>${esc(msg)}</p></div></div>`; return; }
    sp.querySelector(".splash-bar").remove();
    setSplash("");
    sp.insertAdjacentHTML("beforeend", `<div class="splash-error">${esc(msg)}</div>
      <div class="splash-actions"><button class="btn primary" data-act="${logs ? "start-again" : "reload"}">${I("retry", "sm")} ${t("Try again")}</button>${logs ? `<button class="btn" data-act="problem-report">${I("alert-circle", "sm")} ${t("Report a problem")}</button>` : ""}</div>`);
    if (!logs) return;
    // Try again starts the app's library again (not only the page); another profile on this PC still opens
    A["start-again"] = () => call("start_again").then(() => location.reload());
    call("profiles").then((r) => {
      const others = r && r.ok ? (r.profiles || []).filter((x) => !x.active) : [];
      if (!others.length || !sp.isConnected) return;
      S.profiles = r.profiles;
      sp.insertAdjacentHTML("beforeend", `<div class="si-others" style="width:min(320px,calc(100% - 32px))"><div class="lbl">${t("Or open another profile on this PC")}</div>${others.map((x) => `<button type="button" class="si-prof" data-act="profile-switch" data-id="${esc(x.id)}">
        <span class="avatar">${esc(initials(x.name || x.username))}</span><span class="who"><b>${esc(x.name || x.username)}</b><span>${esc(x.student_number || x.username)}</span></span>${I("chevron-right", "sm")}</button>`).join("")}</div>`);
    });
  }

  // ------------------------------------------------------------------ shell
  function render() {
    applyTheme();
    panelClass(false);                              // (the panel beside the page: drawn again with it, renderPanel)
    const root = $("#root");
    if (S.mode === "loading") { if (!$("#splash")) root.innerHTML = `<div class="signin"><div class="empty">${SPIN()}</div></div>`; return; }
    dismissSplash();
    if (S.mode === "setup") { root.innerHTML = Studia.setupHTML ? Studia.setupHTML() : ""; return; }
    if (S.mode === "signin") { root.innerHTML = signinHTML(); setTimeout(() => $("#si-user") && $("#si-user").focus(), 30); return; }
    root.innerHTML = `
      <div class="app">
        <aside class="sidebar">
          <button class="brand" data-act="go" data-view="home" title="${t("Home")}"><img class="logo-img" src="../assets/logo.svg" alt="">IEUStudia</button>
          ${quickBoxHTML()}
          <nav class="nav" id="nav"></nav>
          <div class="sidebar-footer" id="sfoot"></div>
          ${Studia.contact ? Studia.contact.side() : ""}
        </aside>
        <div class="qs-pop hidden" id="qs-pop" role="listbox" aria-label="${t("Search results")}"></div>
        <main class="main">
          <header class="topbar" id="top"></header>
          <section class="view" id="view"></section>
          <footer class="queuebar hidden" id="queue"></footer>
        </main>
        <aside class="chat-panel" id="chat-panel" aria-label="${t("Ask")}" hidden></aside>
      </div>`;
    renderSidebar(); renderTop(); renderView(); renderQueue();
  }

  function courseSub(c) {   // two pages of one course (FENG 495 twice): tell them apart by section or lecturer
    const twins = S.courses.filter((x) => x.code === c.code).length > 1;
    return twins ? `${c.section ? t("Section {tag}", { tag: c.section }) : c.instructor || c.id} · ${c.display_name}` : c.display_name;
  }
  function newCount() { return S.courses.reduce((n, c) => n + (c.counts.new || 0), 0); }
  const courseNew = (c) => (c.counts.new || 0) + ((c.content || {}).materials_new || 0) + ((c.content || {}).announcements_new || 0);
  // the courses on your IEULearn dashboard; S.earlier: ones that left it but hold your transcripts, files, chats or plans
  function setCourses(list) { S.courses = (list || []).filter((c) => !c.inactive); S.earlier = (list || []).filter((c) => c.inactive); }
  const findCourse = (id) => S.courses.find((x) => x.id === id) || (S.earlier || []).find((x) => x.id === id);

  // the pages the sidebar's first group stands for: My study holds what was made and practised, Home the week's news
  const STUDY_VIEWS = ["study", "plan"], HOME_VIEWS = ["home", "new", "digest"];
  function renderSidebar() {
    const nav = $("#nav"); if (!nav) return;
    const v = S.view;
    const nn = S.courses.reduce((n, c) => n + courseNew(c), 0);
    const due = ((S.practice || {}).summary || {}).due || 0, making = (S.plans || []).some((p) => ["running", "queued"].includes(p.status));
    const top = (view, icon, label, on, extra = "") => `<button class="nav-item ${on ? "active" : ""}" data-act="go" data-view="${view}" ${on ? 'aria-current="page"' : ""}>${I(icon)}<span class="label"><span class="code">${label}</span></span>${extra}</button>`;
    let h = top("home", "home", t("Home"), HOME_VIEWS.includes(v.name), nn ? `<span class="count new" title="${t("New recordings, materials and announcements")}">${nn}</span>` : "")
      + top("chat", "chat", t("Ask"), v.name === "chat")
      + top("study", "layers", t("My study"), STUDY_VIEWS.includes(v.name), making ? `<span class="count">${SPIN()}</span>`
        : due ? `<span class="count new" title="${esc(t.n(due, "{n} flashcard due today", "{n} flashcards due today"))}">${due}</span>` : "")
      + top("calendar", "calendar-days", t("Calendar"), v.name === "calendar");
    h += `<div class="nav-section">${t("Courses")}</div>`;
    if (!S.courses.length) h += `<div class="nav-item" style="cursor:default"><span class="label"><span class="sub">${S.sync.running ? t("Loading your courses…") : t("No courses yet")}</span></span></div>`;
    const item = (c, dim) => {
      const active = (v.name === "course" || v.name === "exam") && v.courseId === c.id;     // (its Exam room: examroom.js)
      const n = dim ? 0 : courseNew(c);
      const badge = n ? `<span class="count new" title="${t("New recordings, materials and announcements")}">${n}</span>` : "";
      const sub = courseSub(c);
      const twin = S.courses.filter((x) => x.code === c.code).length > 1;      // (its second line tells them apart)
      const cv = window.Covers;
      return `<button class="nav-item tone ${active ? "active" : ""} ${dim ? "earlier" : ""} ${twin ? "twin" : ""}" data-act="go" data-view="course" data-id="${esc(c.id)}" title="${esc(c.code + " — " + sub)}"${cv ? cv.tone(c) : ""}>
        ${cv ? cv.pic(c) : ""}<span class="label"><span class="code">${esc(c.code)}</span><span class="sub">${esc(sub)}</span></span>${badge}</button>`;
    };
    h += S.courses.map((c) => item(c, false)).join("");
    if ((S.earlier || []).length) h += `<div class="nav-section" title="${t("No longer on your IEULearn dashboard. What you saved from them stays here.")}">${t("Earlier courses")}</div>` + S.earlier.map((c) => item(c, true)).join("");
    nav.innerHTML = h;
    const p = S.profile || {};
    const others = S.profiles.filter((x) => !x.active).length;
    $("#sfoot").innerHTML = `
      <button class="profile" data-act="menu-profile" title="${others ? t("Switch profile, add an account or sign out") : t("Add another account or sign out")}">
        <div class="avatar">${esc(initials(p.name))}</div>
        <div class="who"><div class="name">${esc(p.name || t("Signed in"))}</div><div class="num">${esc(p.student_number || "")}</div></div>
        ${I("chevrons-up-down", "sm")}</button>
      <button class="btn ghost icon ${v.name === "settings" ? "on" : ""}" data-act="go" data-view="settings" title="${t("Settings")}">${I("settings")}</button>`;
  }

  function revealCourse() {   // the course just opened is not left below the sidebar's fold (many courses)
    const nav = $("#nav"), on = nav && nav.querySelector && nav.querySelector(".nav-item.active[data-view=course]");
    if (on && on.scrollIntoView) on.scrollIntoView({ block: "nearest" });
  }

  function crumbs() {
    const v = S.view;
    if (v.name === "new") return `${I("sparkle")} ${t("New recordings")}`;
    if (v.name === "home" && !(Studia.crumbs && Studia.crumbs.home)) return `${I("home")} ${t("Home")}`;     // (home.js says hello)
    if (v.name === "library") return v.as === "transcripts" ? `${I("library")} ${t("All transcripts")}` : `${I("search")} ${t("Search")}`;   // (as My study's link says it)
    if (Studia.crumbs && Studia.crumbs[v.name]) return Studia.crumbs[v.name](v);
    if (v.name === "settings") return `${I("settings")} ${t("Settings")}`;
    if (v.name === "chat") return `${I("chat")} ${t("Ask")}`;
    if (v.name === "course") {         // (opened from My study's Go over them: Back to it)
      const c = findCourse(v.courseId), back = v.from ? `<button class="btn ghost sm" data-act="back">${I("arrow-left", "sm")} ${t("Back")}</button> ` : "";
      return c ? `${back}${esc(c.code)} <span class="dim">· ${esc(c.display_name)}</span>` : "";
    }
    if (v.name === "day" && S.day) return `<button class="btn ghost sm" data-act="back">${I("arrow-left", "sm")} ${t("Back")}</button>`;     // (its title is the page's heading)
    return "";
  }

  // the one status in the top bar: waiting for the connection, checking IEULearn, lectures being transcribed, a
  // problem, or up to date (its tooltip says when it last looked)
  function topStatus() {
    const step = S.sync.running ? S.sync : S.content || {};
    const problems = [S.sync.error, S.sync.changed].filter(Boolean).join(" ");
    const jobs = S.queue || [], b = S.batch || {};
    const checked = S.lastSync ? t("Checked {when}", { when: rel(S.lastSync) }) : "";
    if (step.offline) return { cls: "warn", html: `${I("wifi-off", "sm")} ${step.why === "internet" ? t("IEULearn doesn't answer…") : t("Waiting for the internet…")}`, title: step.message || "" };
    if (S.sync.running) return { cls: "busy", html: `${SPIN()} ${esc(S.sync.message || t("Syncing…"))}`, title: "" };
    if (S.content && S.content.message) return { cls: "busy", html: `${SPIN()} ${esc(S.content.message)}`, title: "" };
    if (jobs.length) {
      // (lectures, not their parts: the batch's count, else the lectures in the queue)
      const total = b.total > 1 ? b.total : new Set(jobs.map((j) => j.day || j.id)).size, n = b.total > 1 ? Math.min(total, (b.finished || 0) + 1) : 1;
      const label = S.paused ? t("Paused") : total > 1 ? t("Transcribing {n} of {total}", { n, total }) : t("Transcribing a lecture");
      return { cls: "busy", html: `${S.paused ? I("pause", "sm") : SPIN()} ${label}`, title: checked };
    }
    if (problems) return { cls: "warn", html: `${I("alert-circle", "sm")} ${S.sync.partial ? t("Synced with problems") : t("Couldn't check IEULearn")}`, title: problems };
    // (when it last looked, in sight as in 4.3: "Up to date · 5 min ago"; a narrow bar keeps the words only)
    return { cls: "", html: `${I("check", "sm")} ${S.lastSync ? `${t("Up to date")}<span class="dim"> · ${esc(rel(S.lastSync))}</span>` : t("Not checked yet")}`, title: checked };
  }
  const topStatusHTML = () => { const s = topStatus(); return `<span class="top-status ${s.cls}" id="top-status" role="status" title="${esc(s.title)}">${s.html}</span>`; };
  // what the status's menu adds to checking: notes that are not problems (background checks off, a graphics card that
  // could transcribe faster). They used to be chips of their own in the bar; now a small dot on the status says
  // there is something to read, and its menu says it in full
  function topNotes() {
    const g = S.system.gpu, app = (S.boot || {}).app || {}, notes = [];
    if (app.onboarded && app.tray === false && S.view.name !== "settings")
      notes.push({ id: "bg", icon: "info", label: t("Background checks off"), desc: t("You get no notifications about new lectures, announcements or coming quizzes. Click to turn them on again in Settings."), run: () => A["bg-settings"]() });
    if (g != null && !gpuUsed(g) && gpuFits(g) && !g.libraries && S.settings.device !== "cpu")
      // (5.1: a click starts that download, in the Downloads dialog with its progress and Cancel; it used to send
      // students to Settings → About → Run setup again)
      notes.push({ id: "gpu", icon: "cpu", label: t("Graphics card not set up"), desc: g.cuda_mb ? t("Your NVIDIA graphics card could transcribe much faster after a one-time download from NVIDIA ({size}). Click to download it now.", { size: g.cuda_mb >= 1024 ? `${t.num(g.cuda_mb / 1024, 1, false)} GB` : `${t.num(g.cuda_mb, 0, false)} MB` })
        : t("Your NVIDIA graphics card could transcribe much faster after a one-time download from NVIDIA. Click to download it now."), run: () => (A["gpu-download"] ? A["gpu-download"]() : go({ name: "settings" })) });
    return notes;
  }
  function renderTopStatus() {           // (the queue's events: only the status changes, the buttons stay)
    const el = $("#top-status"); if (!el) return;
    const s = topStatusHTML(); if (el.outerHTML !== s) el.outerHTML = s;
  }
  // The top bar, calm (5.0.1, the owner found it too dense): the page's title, then one quiet status (a dot on it when
  // there is a note to read; pressed, a menu with Check for new, Get lectures ready and the notes), Check for new and
  // Get lectures ready as icons (the owner, 18 Dec: back in the bar, also kept in the menu, More and Ctrl+K), Ask, and
  // More. Every action of the old bar is in the status's menu or in More.
  function renderTop() {
    const top = $("#top"); if (!top) return;
    // waiting for the connection (for the recordings, or the files and announcements after them): the status says it
    // (the reason is on Home and in the tooltip), with a way to stop waiting
    const step = S.sync.running ? S.sync : S.content || {};
    const waiting = !!step.offline;
    const problems = [S.sync.error, S.sync.changed].filter(Boolean).join(" ");
    const stopWaiting = !waiting ? "" : S.stopping ? `<button class="btn ghost sm" disabled>${SPIN()} ${t("Stopping…")}</button>`
      : `<button class="btn ghost sm" data-act="sync-stop" title="${esc(step.message || "")}">${I("stop", "sm")} ${t("Stop waiting")}</button>`;
    const up = S.update || {};
    const notes = topNotes();
    const tip = [t("Check for new, Get lectures ready"), ...notes.map((n) => n.label)].join(" · ");
    top.innerHTML = `<div class="crumbs">${crumbs()}</div>
      <div class="tb-right">
      ${Studia.downloadChip ? Studia.downloadChip() : ""}${Studia.waitChip ? Studia.waitChip() : ""}
      ${up.available ? `<button class="btn sm update-btn" data-act="update-open" title="${t.html("IEUStudia {version} is available: see what's new and update", { version: up.version })}">${I("download", "sm")} ${t.html("Update to {version}", { version: up.version })}</button>` : ""}
      <button class="tb-status ${notes.length ? "noted" : ""}" data-act="status-menu" aria-haspopup="menu" title="${esc(tip)}">${topStatusHTML()}${notes.length ? `<span class="tb-dot" aria-label="${esc(notes.map((n) => n.label).join(", "))}"></span>` : ""}${I("chevron-down", "sm")}</button>${stopWaiting}
      <button class="btn ghost icon sm ${problems && !S.sync.running ? "warn" : ""}" data-act="sync" ${S.sync.running || waiting ? "disabled" : ""} aria-label="${t("Check for new")}" title="${problems && !S.sync.running ? t.html("{error} Click to try again.", { error: problems }) : t("Check for new: lectures, files and announcements (F5)")}">${S.sync.running ? SPIN() : I("refresh", "sm")}</button>
      <button class="btn ghost icon sm" data-act="full-sync" id="tb-ready" aria-label="${t("Get lectures ready")}" title="${S.catchup && S.catchup.running ? t("Get lectures ready: running now") : t("Get lectures ready: transcribe every lecture not done yet and download the files (asks first)")}">${I("zap", "sm")}</button>
      ${Studia.chatPanel && S.view.name !== "chat" ? Studia.chatPanel.topBtn() : ""}
      <button class="btn ghost icon sm" data-act="menu-more" title="${t("More")}">${I("more")}</button>
      </div>`;
  }
  // the status's menu: checking, getting lectures ready, and the notes in full
  function statusMenu(el) {
    const running = !!S.sync.running, readying = !!(S.catchup && S.catchup.running);
    menu(el, [
      { id: "sync", icon: "refresh", label: running ? t("Checking IEULearn…") : t("Check for new"), desc: t("New lectures, files and announcements (F5)"), run: () => { if (!running) A.sync(); } },
      { id: "ready", icon: "zap", label: t("Get lectures ready"), desc: readying ? t("Running now") : t("Transcribe every lecture not done yet and download the files (asks first)"), run: () => A["full-sync"]() },
      ...(topNotes().length ? ["-", ...topNotes()] : []),
    ]);
    const m = $("#menu"); if (!m) return;
    m.classList.add("tb-menu");                                   // (narrow: its notes wrap; placed again at its width)
    const r = el.getBoundingClientRect();
    m.style.left = Math.max(8, Math.min(window.innerWidth - m.offsetWidth - 8, r.left)) + "px";
  }
  setInterval(() => { if (!S.sync.running) renderTop(); refreshAppConfig(); }, 30000);
  // Background checks turned off (or on) in the tray helper's menu while this window is open: when the window comes
  // back (and every 30 s while it is seen), the machine-wide settings are read again (a small file) and the top bar's
  // chip and Settings follow.
  let appCfgAt = 0;
  async function refreshAppConfig() {
    if (S.mode !== "app" || !S.boot || document.hidden || performance.now() - appCfgAt < 3000) return;
    appCfgAt = performance.now();
    const r = await call("app_config");
    if (!r.ok || !r.app || JSON.stringify(r.app) === JSON.stringify(S.boot.app || {})) return;
    S.boot.app = r.app; renderTop();
    if (S.view.name !== "settings") return;
    if (document.querySelector(":active")) document.addEventListener("pointerup", () => setTimeout(renderView, 0), { once: true });   // the click lands first
    else renderView();
  }
  window.addEventListener("focus", refreshAppConfig);
  document.addEventListener("visibilitychange", refreshAppConfig);

  // ------------------------------------------------------------------ views
  // a box being typed in when the page is drawn again in the background (a lecture's stage, a file that came in, a
  // plan's step, a service's state): it keeps the focus and the caret (the next keys went nowhere)
  const TYPING = "input[type=search],input[type=text],input:not([type]),textarea";
  // a button that had the focus keeps it too when the same page is drawn again (after a dialog, or an event): else
  // the keyboard starts again at the top of the window
  let drawn = "";
  const viewKey = (v) => [v.name, v.courseId || "", v.tab || "", v.chatId || "", v.planId || "", v.dayKey || ""].join("|");
  function renderView() {
    const el = $("#view"); if (!el) return;
    if (S.view.name === "chat") renderPanel();       // (the panel's chat put away first: one #chat-main at a time)
    else if (!panelOn()) letChatGo();
    const v = S.view, same = drawn === viewKey(v);
    let again = "", caret = null;
    try {
      const a = document.activeElement;
      if (a && el.contains(a) && a.matches(TYPING)) { again = focusKey(a); caret = [a.selectionStart, a.selectionEnd]; }
      else if (a && el.contains(a) && same) again = focusKey(a);    // a button: the same one after the page is drawn again
    } catch (e) { /* nothing focused that keeps a caret */ }
    const chatAt = v.name === "chat" && same && $("#chat-msgs") ? $("#chat-msgs").scrollTop : null;
    drawn = viewKey(v);
    if (Studia.views[v.name]) el.innerHTML = Studia.views[v.name](v);   // home, course pages, plans (course.js …)
    else if (v.name === "course") el.innerHTML = courseHTML(findCourse(v.courseId));
    else if (v.name === "new") el.innerHTML = newHTML();
    else if (v.name === "day") { el.innerHTML = dayHTML(); fitDayActions(); }
    else if (v.name === "library") { el.innerHTML = libraryHTML(); renderSearchResults(); }
    else if (v.name === "settings") el.innerHTML = settingsHTML();
    else if (v.name === "chat") {
      el.innerHTML = chatHTML(); watchChatSize();          // (its new list and box watched)
      const list = $("#chat-msgs"); if (list && chatAt != null && !S.chat.follow) list.scrollTop = chatAt;      // (where the student was)
      if (Studia.chatNav) Studia.chatNav.draw();           // (its find bar: before the focus is put back)
    }
    el.classList.toggle("chat-mode", v.name === "chat");
    el.classList.toggle("find-on", v.name === "day" && !!dayFinder());       // finding in a transcript: its text only
    syncChecks();
    const box = again ? el.querySelector(again) : null;      // (before the hooks: one that moves the focus on purpose wins)
    if (box && box !== document.activeElement) {
      box.focus({ preventScroll: true });
      if (caret) try { box.setSelectionRange(caret[0], caret[1]); } catch (e) { /* not every kind of box has a caret */ }
    }
    if (Studia.after[v.name]) Studia.after[v.name](v);
    if (Studia.views[v.name] && Studia.renderMath) Studia.renderMath(el);   // formulas in plans, review sheets, study packs, course pages
    renderPanel();                                    // Ask beside this page: drawn once, then left alone (chatpanel.js)
  }

  function go(view) {
    // a page another one took the place of (5.0: Study plans and Practice are My study): its old links open the new one
    if (Studia.redirect && Studia.redirect[view.name]) view = Studia.redirect[view.name](view) || view;
    if (S.qpOpen) closePane();     // a sidebar or toast button: the page is not drawn under the pane
    saveChatScroll();
    if (S.view.name === "day" && view.name !== "day") S.day = null;
    // (a page left: what it watches stops now, not only once its going is seen: Home's column watch)
    if (view.name !== S.view.name && Studia.onLeave && Studia.onLeave[S.view.name]) Studia.onLeave[S.view.name](S.view, view);
    // ticked recordings belong to the page they were ticked on (another course's "Transcribe 2 selected" queued these)
    if (view.name !== S.view.name || view.courseId !== S.view.courseId) S.selected.clear();
    if (view.name === "chat" && view.chatId) {
      if (view.chatId !== S.chat.id) { S.chat.scroll = null; S.chat.follow = true; }         // (as openChat: not where the last one was)
      switchInput(view.chatId); S.chat.id = view.chatId; S.chat.draft = null;
    }
    S.view = view;
    // (the anonymous counts, usage.py: that the page was opened this week, only its key)
    if (view.name === "calendar" || view.name === "exam") call("usage_used", view.name === "exam" ? "exam-page" : "calendar");
    $("#view").scrollTo({ top: 0, behavior: "instant" });   // before rendering (an after-hook may scroll elsewhere); not animated
    renderSidebar(); renderTop(); renderView();
    revealCourse();
    if (Studia.onGo[view.name]) Studia.onGo[view.name](view);
    if (view.name === "library") loadLibrary();
    if (view.name === "chat") {
      loadChats();
      // (the same chat again too when the AI changed in Settings meanwhile: its model, its levels are the new AI's)
      const cm = S.chat.data && S.chat.data.chat_models, aiNow = (S.system.ai || {}).provider;
      if (S.chat.id && !S.chat.draft && (!S.chat.data || S.chat.data.id !== S.chat.id || (cm && cm.provider && cm.provider !== aiNow))) openChat(S.chat.id);
      else { restoreChatScroll(); focusComposer(); }
    }
  }

  // ---- recording rows
  function statusHTML(r) {
    const prog = r.progress != null ? r.progress : null;
    const bar = (indet) => `<div class="bar ${indet ? "indet" : ""}"><i style="width:${pct(prog)}"></i></div>`;
    switch (r.status) {
      case "queued": return `<span class="pill">${I("clock")}${t("Queued")}</span><span class="detail">${esc(r.detail || "")}</span>`;
      case "downloading": return `<span class="pill active">${I("download")}${prog != null ? t("Downloading {pct}", { pct: pctText(prog) }) : t("Downloading")}</span>${bar(prog == null)}<span class="detail">${esc(jobDetail(r))}</span>`;
      case "transcribing": return `<span class="pill active">${I("wave")}${prog ? t("Transcribing {pct}", { pct: pctText(prog) }) : t("Transcribing")}</span>${bar(!prog)}<span class="detail">${esc(jobDetail(r))}</span>`;
      case "done": return `<span class="pill done">${I("check")}${t("Transcribed")}</span>`;
      case "failed":
        if (noiseOnly(r)) return `<span class="pill processing" title="${esc(r.error || "")}">${I("ban")}${t("No speech found")}</span><span class="detail" title="${esc(r.error || "")}">${t("only noise or music: check it on Panopto")}</span>`;
        if (r.no_sound || /no sound|no speech/i.test(r.error || "")) return `<span class="pill processing" title="${esc(r.error || "")}">${I("ban")}${t("No sound on Panopto")}</span><span class="detail" title="${esc(r.error || "")}">${t("microphone was off")}</span>`;
        return `<span class="pill failed" title="${esc(r.error || "")}">${I("alert")}${t("Failed")}</span><span class="detail" title="${esc(r.error || "")}">${esc(r.error || "")}</span>`;
      case "processing": return `<span class="pill processing" title="${t("Panopto is still preparing this recording. Try again later.")}">${I("hourglass")}${t("Not ready on Panopto yet")}</span>`;
      case "live": return `<span class="pill processing" title="${t("It can be transcribed once Panopto has finished it.")}">${I("video")}${t("Being recorded")}</span>`;
    }
    if (r.duplicate) return `<span class="pill">${t("Duplicate")}</span>`;
    if (r.too_short) return `<span class="pill">${t("Too short")}</span>`;
    if (r.is_new) return `<span class="pill new">${t("New")}</span>`;
    return `<span class="detail">${t("Not transcribed")}</span>`;
  }
  // sound, but no speech in it (only noise or music): not "the microphone was off" (its error, in either language)
  function noiseOnly(r) {
    const said = t("No speech was found in this recording (only noise or music). Check it on Panopto.");
    return [r.error, ...(r.warnings || []).map((w) => w.message)].some((m) => m && (m === said || /only noise or music/i.test(m)));
  }
  // a recording's quality note (quality.py) in the language of now: a quiet one by its code, so a lecture transcribed
  // before 5.1 loses its stored "very quiet (−38 dBFS); boosted ×3.2" too; any other as it was written
  const warnText = (w) => (w && w.code === "quiet" ? t("The recording was very quiet, so IEUStudia made it louder before transcribing.") : (w && w.message) || "");
  function selectable(r) { return !r.duplicate && !r.too_short && !["queued", "downloading", "transcribing", "live"].includes(r.status); }
  // what looks off about a recording (anomalies.py): a small mark, its texts shown on hover and focus
  function oddMark(texts) {
    const tip = esc((texts || []).join("\n"));
    return tip ? `<span class="odd-mark" tabindex="0" role="img" data-tip="${tip}" aria-label="${tip}">${I("alert-circle", "sm")}</span>` : "";
  }
  // how slow the processor is for the model in Settings: "about 3 times" was measured with Fast & accurate only (a
  // 65-minute lecture in 3 h 22 min on an M3), so the other models say no number
  const cpuTurbo = () => ((S.settings || {}).model || "large-v3-turbo") === "large-v3-turbo";
  function recHTML(r, d) {
    const dim = r.duplicate || r.too_short || r.hidden;
    const silent = r.status === "failed" && r.no_sound;     // its pill says so, and holds the whole note: no marks saying it again
    const warn = !silent && r.warn_level && r.warn_level !== "info"
      ? `<span class="warn-icon ${r.warn_level === "error" ? "error" : ""}" title="${esc(r.warnings.map(warnText).join("\n"))}">${I("alert", "sm")}</span>` : "";
    const odd = (r.anomalies || []).filter((a) => !(silent && a.kind === "no_sound")).map((a) => a.text);
    const busy = ["queued", "downloading", "transcribing"].includes(r.status);
    const acts = [
      busy ? `<button class="btn ghost icon sm" data-act="cancel" data-id="${r.id}" title="${t("Cancel")}">${I("x", "sm")}</button>` : "",
      r.status === "failed" ? `<button class="btn ghost icon sm" data-act="retry" data-id="${r.id}" title="${t("Try again")}">${I("retry", "sm")}</button>` : "",
      // a Mac's GPU couldn't transcribe it (jobs.MacGpuStopped): this lecture once on the processor, Settings unchanged
      r.status === "failed" && r.cpu_offer ? `<button class="btn sm" data-act="tx-cpu" data-id="${r.id}" title="${esc(cpuTurbo() ? t("On the processor it can take about 3 times the lecture's length.") : t("On the processor it takes much longer than on the graphics processor."))}">${I("cpu", "sm")} ${t("Transcribe on the processor (slow)")}</button>` : "",
      r.status === "done" ? `<button class="btn ghost icon sm" data-act="open-day" data-day="${esc(d.day_key)}" title="${t("Read the transcript")}">${I("file-text", "sm")}</button>` : "",
      `<button class="btn ghost icon sm" data-act="url" data-url="${esc(r.viewer_url)}" title="${t("Watch on Panopto")}">${I("external", "sm")}</button>`,
    ].join("");
    return `<div class="rec ${dim ? "dim" : ""}" data-rid="${r.id}">
      <input type="checkbox" class="check" data-act="sel" data-id="${r.id}" ${selectable(r) ? "" : "disabled"} aria-label="${t("Select")}">
      <span class="part">${r.part ? t("Part {n}", { n: r.part }) : "—"}</span>
      <span class="time">${esc(r.time)}–${esc(r.end_time)}</span>
      <span class="dur">${fmtDur(r.duration_s)}</span>
      <span class="state">${statusHTML(r)}${Studia.replacedTag ? Studia.replacedTag(r) : ""}${warn}${oddMark(odd)}</span>
      <span class="acts">${acts}</span></div>`;
  }
  function updateRow(r) {
    const row = document.querySelector(`.rec[data-rid="${r.id}"]`);
    if (!row) return;
    const st = row.querySelector(".state");
    const marks = Array.from(st.querySelectorAll(".warn-icon, .odd-mark"), (el) => el.outerHTML).join("");
    st.innerHTML = statusHTML(r) + marks;
    const cb = row.querySelector(".check");
    if (cb) { cb.disabled = !selectable(r); if (cb.disabled) { cb.checked = false; S.selected.delete(r.id); } }
    if (r.status === "done" || r.status === "failed") {
      const hit = findRec(r.id);
      if (hit && (S.view.name === "course" || S.view.name === "new")) { const card = row.closest(".day"); if (card) card.outerHTML = dayCardHTML(hit.d, hit.c); syncChecks(); }
    }
    updateSelectionUI();
  }

  // ---- day cards
  // a class day whose recordings have no speech on Panopto: settled, nothing to transcribe (views.py "no_sound")
  const silentTip = (n = 1) => t.n(n, "Panopto's recording of this lecture has no speech in it (the microphone was probably off), so there is nothing to transcribe.",
    "Panopto's recordings of these lectures have no speech in them (the microphone was probably off), so there is nothing to transcribe.");
  // its own quiet state (r5): not a warning, nor "not transcribed"; Try again is in the lecture tile's ⋯ (course.js)
  const silentPill = () => `<span class="lec-quiet" title="${esc(silentTip())}">${I("ban", "xs")}${t("No speech")}</span>`;
  function dayCardHTML(d, c) {
    const dt = new Date(d.date + "T00:00:00");
    const selIds = d.recordings.filter(selectable).map((r) => r.id);
    const todo = d.recordings.filter((r) => selectable(r) && !["done", "processing"].includes(r.status) && !r.hidden && !r.no_sound);
    const others = d.recordings.filter((r) => r.mine === false && c.show_mode === "mine");
    const status = d.transcribed ? `<span class="pill done">${I("check")}${t("Transcribed")}</span>`
      : d.no_sound ? silentPill()
      : d.is_new ? `<span class="pill new">${I("sparkle")}${t("New")}</span>` : d.any_done ? `<span class="pill">${t("Partly transcribed")}</span>` : "";
    // (only a day with a transcript: the notes are on its page; a part's own are on its row)
    const warn = d.any_done && d.warn_level && d.warn_level !== "info" ? `<span class="warn-icon ${d.warn_level === "error" ? "error" : ""}" title="${t("See the notes on the transcript page")}">${I("alert", "sm")}</span>` : "";
    return `<div class="card day" data-day="${esc(d.day_key)}">
      <div class="day-head">
        <input type="checkbox" class="check" data-act="sel-day" data-day="${esc(d.day_key)}" ${selIds.length ? "" : "disabled"} aria-label="${t("Select day")}">
        <div class="day-date"><div class="d">${dt.getDate()}</div><div class="m">${t.date(dt, "mon")}</div></div>
        <div class="day-title"><div class="t">${esc(d.label)} ${d.kind === "lab" ? `<span class="pill lab">${I("lab")}${t("Lab")}</span>` : ""} ${status} ${warn}</div>
          <div class="s">${t.n(d.parts, "{n} part", "{n} parts")} · ${fmtDur(d.duration_s)}${d.mine === false ? ` · ${t("other section")}` : ""}</div></div>
        <div class="day-actions">
          ${d.any_done ? `<button class="btn sm" data-act="open-day" data-day="${esc(d.day_key)}">${I("file-text", "sm")} ${t("Open transcript")}</button>` : ""}
          ${todo.length ? `<button class="btn sm" data-act="tx-day" data-day="${esc(d.day_key)}"${txTitle(dayAudio(d.day_key))}>${I("wave", "sm")} ${d.any_done ? t("Transcribe rest") : t("Transcribe day")}${txTag(dayAudio(d.day_key))}</button>` : ""}
        </div>
      </div>
      ${d.recordings.filter((r) => !others.includes(r)).map((r) => recHTML(r, d)).join("")}
      ${others.length ? others.map((r) => recHTML(r, d)).join("") : ""}
    </div>`;
  }

  function courseHTML(c, opts = {}) {   // opts.bare: only the recordings (inside the course page's Lectures tab)
    if (!c) return emptyHTML("book", t("Course not found"), "");
    const wrap = (inner) => (opts.bare ? inner : `<div class="view-inner">${heroHTML(c)}${inner}</div>`);
    if (!c.has_panopto) return wrap(emptyHTML("video", t("No Panopto recordings"), t("This course has no Panopto folder on IEULearn.")));
    const mineMode = c.show_mode === "mine" && c.available_sections.length;
    const days = c.days.filter((d) => !mineMode || d.mine !== false);
    const otherDays = mineMode ? c.days.filter((d) => d.mine === false) : [];
    const exp = S.expanded.has(c.id);
    const sections = c.available_sections.length > 1 && c.my_section;     // the header's chip picks your section
    let h = `
      <div class="toolbar">
        ${sections ? `<span class="dim sm">${mineMode ? t.html("Section {tag}'s lectures", { tag: c.my_section }) : t("Every section's lectures")}</span>
          <button class="btn ghost sm" data-act="show-mode" data-mode="${mineMode ? "all" : "mine"}" data-id="${c.id}">${mineMode ? t("Show all sections") : t("Only my section")}</button>` : ""}
        <span class="spacer"></span>
        ${c.counts.new ? `<button class="btn ghost sm" data-act="mark-seen" data-id="${c.id}">${t("Mark as seen")}</button>` : ""}
        <button class="btn sm" data-act="select-new" data-id="${c.id}" ${c.counts.new ? "" : "disabled"}>${I("list-checks", "sm")} ${t("Select new")}</button>
        <button class="btn ${opts.bare ? "" : "primary "}sm" data-act="tx-selected" id="tx-sel" disabled>${I("wave", "sm")} ${t("Transcribe selected")}</button>
      </div>`;
    if (!c.days.length) h += emptyHTML("inbox", S.sync.running ? t("Looking for recordings…") : t("No recordings yet"), t("New lectures appear here after Panopto has processed them."));
    h += days.map((d) => dayCardHTML(d, c)).join("");
    if (otherDays.length) {
      h += `<button class="group-toggle card" style="margin-top:6px" data-act="toggle-others" data-id="${c.id}">${I(exp ? "chevron-down" : "chevron-right", "sm")} ${t.n(otherDays.length, "Other sections · {n} class day (same material, different section)", "Other sections · {n} class days (same material, different section)")}</button>`;
      if (exp) h += otherDays.map((d) => dayCardHTML(d, c)).join("");
    }
    return wrap(h);
  }
  function heroHTML(c) {
    const code = esc(c.code).replace(" ", "<br>");
    const ai = S.system.ai || {};
    const ask = (c.counts.done_any ?? c.counts.done) ? `<button class="btn grad sm" data-act="ask-course" data-id="${c.id}" ${aiBtn(ai.available)} title="${ai.available ? t.html("Chat with {ai} about this course's lectures", { ai: aiName() }) : aiHint()}">${I("chat", "sm")} ${t("Ask")}</button>` : "";
    return `<div class="card hero"><div class="badge">${code}</div><div class="grow">
      <h1>${esc(c.display_name)}</h1>
      <div class="meta">${c.instructor ? `<span>${I("user", "sm")}${esc(c.instructor)}</span>` : ""}${c.term ? `<span>${I("calendar", "sm")}${esc(c.term)}</span>` : ""}${(c.my_section || c.section) ? `<span>${I("users", "sm")}${t.html("Section {tag}", { tag: c.available_sections.length && c.my_section ? c.my_section : c.section })}</span>` : ""}</div>
      <div class="stats"><div class="stat">${t.html("<b>{n}</b>recordings", { n: c.counts.total })}</div><div class="stat">${t.html("<b>{n}</b>transcribed", { n: c.counts.done })}</div>
        ${c.counts.new ? `<div class="stat">${t.html("<b>{n}</b>new", { n: c.counts.new })}</div>` : ""}${c.counts.processing ? `<div class="stat">${t.html("<b>{n}</b>processing", { n: c.counts.processing })}</div>` : ""}</div>
      </div><div class="hero-acts">${ask}<button class="btn sm" data-act="open-folder" data-id="${c.id}" title="${t("Open this course's transcript folder")}">${I("folder-open", "sm")} ${t("Folder")}</button></div></div>`;
  }
  const otherSection = (c, d) => c.show_mode === "mine" && d.mine === false;
  const ownRec = (c, r) => !(c.show_mode === "mine" && r.mine === false);   // not another section's (when you follow yours)
  const newOwn = (c, d) => d.recordings.filter((r) => r.is_new && !r.duplicate && !r.too_short && ownRec(c, r));
  function newRecs() {   // the class days with new recordings of your section (other sections' stay on the course page)
    return S.courses.map((c) => {
      const days = c.days.filter((d) => d.recordings.some((r) => r.is_new && !r.duplicate && !r.too_short));
      const own = days.filter((d) => !otherSection(c, d) && newOwn(c, d).length);
      return { c, days: own, others: days.length - own.length };
    }).filter((g) => g.days.length);
  }
  const newToDo = (g) => g.days.flatMap((d) => newOwn(g.c, d).filter((r) => selectable(r) && r.status !== "done" && !r.hidden).map((r) => r.id));
  function newDayStateHTML(d) {
    const busy = d.recordings.find((r) => ["queued", "downloading", "transcribing"].includes(r.status));
    return busy ? statusHTML(busy) : d.transcribed ? `<span class="pill done">${I("check")}${t("Transcribed")}</span>`
      : d.no_sound ? silentPill()
      : d.any_done ? `<span class="pill">${t("Partly transcribed")}</span>` : `<span class="pill new">${I("sparkle")}${t("New")}</span>`;
  }
  function newDayRowHTML(d, c) {   // Home: one row per class day
    const busy = d.recordings.some((r) => ["queued", "downloading", "transcribing"].includes(r.status));
    const todo = d.recordings.some((r) => ownRec(c, r) && selectable(r) && !["done", "processing"].includes(r.status) && !r.hidden && !r.no_sound);
    return `<div class="new-day" data-day="${esc(d.day_key)}"><span class="nd-date">${shortDate(d.date)}</span>
      <span class="nd-what">${d.kind === "lab" ? t("Lab") : t("Lecture")} · ${t.n(d.parts, "{n} part", "{n} parts")} · ${fmtDur(d.duration_s)}</span>
      <span class="nd-state">${newDayStateHTML(d)}</span><span class="nd-acts">
      ${d.any_done ? `<button class="btn ghost sm" data-act="open-day" data-day="${esc(d.day_key)}">${I("file-text", "sm")} ${t("Read")}</button>` : ""}
      ${todo && !busy ? `<button class="btn sm" data-act="tx-day" data-day="${esc(d.day_key)}"${txTitle(dayAudio(d.day_key))}>${I("wave", "sm")} ${t("Transcribe")}${txTag(dayAudio(d.day_key))}</button>` : ""}</span></div>`;
  }
  function refreshNewDay(hit, stateOnly) {    // stateOnly: progress, so the row's buttons stay where they are
    const row = document.querySelector(`.new-day[data-day="${CSS.escape(hit.d.day_key)}"]`);
    if (!row) return;
    if (stateOnly) row.querySelector(".nd-state").innerHTML = newDayStateHTML(hit.d);
    else row.outerHTML = newDayRowHTML(hit.d, hit.c);
  }
  function newHTML(opts = {}) {   // opts.embedded: only the toolbar and day rows (inside Home), "" if nothing is new
    const groups = newRecs();
    if (opts.embedded && !groups.length) return "";
    if (opts.embedded) {
      const ids = groups.flatMap(newToDo);
      const days = groups.reduce((n, g) => n + g.days.filter((d) => d.recordings.some((r) => ids.includes(r.id))).length, 0);
      return `<div class="toolbar" style="margin-top:4px"><span class="spacer"></span><button class="btn ghost sm" data-act="mark-seen">${t("Mark all as seen")}</button>
          ${ids.length ? `<button class="btn primary sm" data-act="tx-new"${txTitle(recsAudio(ids), t.n(ids.length, "{n} recording", "{n} recordings"))}>${I("wave", "sm")} ${days > 1 ? t("Transcribe all {n} class days", { n: days }) : t("Transcribe all")}${txTag(recsAudio(ids))}</button>` : ""}</div>
        <div class="card new-days">${groups.map((g) => `<div class="nd-course"><span class="pill code">${esc(g.c.code)}</span> ${esc(g.c.display_name)}
          ${g.others ? `<span class="dim sm">· ${t.n(g.others, "+{n} class day of other sections on the course page", "+{n} class days of other sections on the course page")}</span>` : ""}</div>
          ${g.days.map((d) => newDayRowHTML(d, g.c)).join("")}`).join("")}</div>`;
    }
    const tools = `<div class="toolbar"><span class="spacer"></span>
        ${groups.length ? `<button class="btn ghost sm" data-act="mark-seen">${t("Mark all as seen")}</button>
        <button class="btn sm" data-act="select-new">${I("list-checks", "sm")} ${t("Select all new")}</button>` : ""}
        <button class="btn primary sm" data-act="tx-selected" id="tx-sel" disabled>${I("wave", "sm")} ${t("Transcribe selected")}</button></div>`;
    // (the top bar says "New recordings": no second title here)
    let h = `<div class="view-inner">${tools}`;
    if (!groups.length) h += emptyHTML("check-circle", S.sync.running ? t("Checking for new recordings…") : t("You're all caught up"),
      t("Recordings that appear on Panopto after this sync show up here. Pick a course on the left to browse everything already there."));
    for (const g of groups) {
      h += `<div class="course-group-title"><span class="pill code">${esc(g.c.code)}</span> ${esc(g.c.display_name)}</div>`;
      h += g.days.map((d) => dayCardHTML(d, g.c)).join("");
    }
    return h + `</div>`;
  }
  function emptyHTML(icon, title, text) {
    return `<div class="empty"><div class="art">${I(icon)}</div><h3>${esc(title)}</h3><div>${esc(text)}</div></div>`;
  }

  // ---- selection
  function syncChecks() {
    $$(".rec .check").forEach((cb) => { cb.checked = S.selected.has(cb.dataset.id); });
    updateSelectionUI();
  }
  function updateSelectionUI() {
    $$(".day").forEach((card) => {
      const boxes = $$(".rec .check:not(:disabled)", card);
      const n = boxes.filter((b) => b.checked).length;
      const dc = $(".day-head .check", card);
      if (dc) { dc.checked = n > 0 && n === boxes.length; dc.indeterminate = n > 0 && n < boxes.length; }
      card.classList.toggle("has-sel", n > 0);
    });
    const btn = $("#tx-sel");
    if (btn) {
      const audio = S.selected.size ? recsAudio([...S.selected]) : 0;      // (5.3: what they take on this PC)
      btn.disabled = S.selected.size === 0; btn.innerHTML = `${I("wave", "sm")} ${S.selected.size ? t("Transcribe {n} selected", { n: S.selected.size }) : t("Transcribe selected")}${txTag(audio)}`;
      btn.title = txAbout(audio);
    }
  }

  // ---- day / transcript view
  // to: from a search, the words to find in it (as the search found them) and where to go (the moment: its time and
  // recording; or notes: the AI notes of a kind)
  async function openDay(dayKey, refresh = false, to = null) {
    if (!refresh) {
      if (S.qpOpen) closePane();
      saveChatScroll();
      S.view = { name: "day", dayKey, from: S.view.name === "day" ? S.view.from : { ...S.view, scroll: $("#view").scrollTop } }; S.day = null; S.dayFind = (to && to.find) || "";
      S.dayFindSome = !!(to && to.some);         // (a result with some of the words: the passages with some of them)
      if (S.dayFind) S.screensOnly = false;      // the words are shown in the passages, as finding does (refreshFind)
      renderTop(); renderSidebar(); $("#view").classList.remove("chat-mode"); $("#view").innerHTML = `<div class="view-inner">${skeleton()}</div>`;
    }
    const res = await call("get_day", dayKey);
    if (!res.ok) {
      toast(res.error, "error");
      if (!refresh && S.view.name === "day" && S.view.dayKey === dayKey) go(S.view.from || { name: "new" });   // no dead end
      return;
    }
    if (S.view.name !== "day" || S.view.dayKey !== dayKey) return;
    const keep = $("#view").scrollTop;
    S.day = res.day;
    if (!refresh) S.notesKind = (to && to.notes) || null;
    if (S.ai.dayKey !== dayKey && !S.ai.running) S.ai = { running: false, text: "", dayKey: null };
    renderTop(); renderView();
    $("#view").scrollTo({ top: refresh ? keep : 0, behavior: "instant" });
    if (to && to.t != null) setTimeout(() => jumpTo(null, +to.t, to.id), 60);
    else if (to && to.notes) { const n = $("#notes-slot"); if (n) n.scrollIntoView({ block: "start", behavior: "instant" }); }
  }
  function skeleton() {
    return `<div class="skel" style="height:34px;width:45%;margin-bottom:10px"></div><div class="skel" style="height:16px;width:30%;margin-bottom:24px"></div>` +
      [92, 74, 86, 63, 81, 70].map((w) => `<div class="skel" style="height:18px;margin:12px 0;width:${w}%"></div>`).join("");   // (the same each time: drawn again, nothing jumps)
  }
  function dayHTML() {
    const d = S.day; if (!d) return `<div class="view-inner">${skeleton()}</div>`;
    const en = d.languages.en || 0, tr = d.languages.tr || 0;
    const warns = d.parts.flatMap((p) => p.warnings.filter((w) => w.level !== "info").map((w) => ({ ...w, part: p.index })));
    // (5.0: the lecture's picture in its course's colours, as on the course page; rs-lecture.css)
    const pic = window.Covers && Covers.lecture ? `<span class="rl-pic">${Covers.lecture(findCourse(d.course.id) || d.course, 0)}</span>` : "";
    let h = `<div class="view-inner">
      <div class="tx-head rl-head">${pic}<div style="flex:1;min-width:0"><h1>${esc(d.title)} · ${esc(d.date_label)}</h1>
        <div class="sub">${esc(d.subtitle)}</div>
        <div class="langs" style="margin-top:8px">${[en || tr ? t("English {pct}", { pct: pctText(en) }) : "", tr ? t("Turkish {pct}", { pct: t.pct(Math.max(1, Math.round(tr * 100)) / 100) }) : "",
          t.n(d.parts.length, "{n} part", "{n} parts")].filter(Boolean).join(" · ")}</div>${taughtChipsHTML(d)}</div>
        <div class="find-box"><input class="input find" type="search" placeholder="${t("Find in transcript")}" title="Ctrl+F" aria-keyshortcuts="Control+F" data-act="find" value="${esc(S.dayFind)}" aria-label="${t("Find in transcript")}" autocomplete="off" spellcheck="false">
          <span class="find-count" id="find-count" aria-live="polite">${findCountHTML()}</span>${screensToggleHTML(d)}</div></div>
      <div class="toolbar" id="day-actions">${dayActionsHTML()}</div>`;
    const odd = new Map();          // each note once, with the parts it is about
    d.parts.forEach((p) => (p.anomalies || []).forEach((a) => { if (!odd.has(a.text)) odd.set(a.text, []); if (!odd.get(a.text).includes(p.index)) odd.get(a.text).push(p.index); }));
    const partsLabel = (ns) => ns.length === 1 ? t("Part {n}", { n: ns[0] })
      : ns.every((n, i) => !i || n === ns[i - 1] + 1) ? t("Parts {a}–{b}", { a: ns[0], b: ns[ns.length - 1] }) : t("Parts {list}", { list: t.list(ns) });
    // the transcript's quality warnings and the odd things about its recordings: one quiet box (5.0), each line kept
    const checks = [...warns.map((w) => `<li>${t("Part {n}", { n: w.part })}: ${esc(warnText(w))}</li>`),...[...odd].map(([text, ns]) => `<li>${partsLabel(ns)}: ${esc(text)}</li>`)];
    if (checks.length) h += `<div class="callout warning rl-check">${I("alert")}<div><b>${warns.some((w) => w.code === "not_written" || w.code === "mac_slow") ? t("Notes") : t("Worth checking")}</b><ul>${checks.join("")}</ul></div></div>`;
    h += `<div id="notes-slot">${notesHTML()}</div><div id="marks-slot">${marksHTML()}</div>`;
    h += `<div id="hl-slot">${highlightsHTML()}</div>`;
    for (const p of d.parts) {
      h += `<div class="part-h" id="part-${p.index}"><h2>${t("Part {n}", { n: p.index })}</h2><span class="rng">${esc(p.time_range)}${p.slides ? ` · ${t.n(p.slides, "{n} slide", "{n} slides")}` : ""}</span>${Studia.replacedTag ? Studia.replacedTag(p) : ""}
        <span style="flex:1"></span>${screensAgainHTML(d, p)}${d.parts.length > 1 && Studia.player && Studia.player.partBtn ? Studia.player.partBtn(p) : ""}<button class="btn ghost sm" data-act="url" data-url="${esc(p.viewer_url)}">${I(Studia.player && Studia.player.partBtn ? "external" : "play", "sm")} ${t("Watch")}</button></div>`;
      if (!p.paragraphs.length) { h += `<div class="empty" style="padding:20px">${p.status === "done" ? t("No speech was recognised in this part.") : p.status === "live" ? t("Being recorded. It can be transcribed once Panopto has finished it.") : t("Not transcribed yet.")}</div>`; continue; }
      if (screensOnly(d)) { h += screensOnlyHTML(p); continue; }
      let slide = null;
      for (const para of p.paragraphs) {
        if (para.slide_image && para.slide !== slide) {
          slide = para.slide;
          h += slideHTML(p, para);
        }
        h += paraHTML(para, p);
      }
    }
    return h + dayNavHTML() + `<div style="height:45vh"></div></div>`;   // room to centre the last paragraphs on a jump
  }
  // ---- the pages of the course files its screens landed on (taught.py, without AI): "Taught from Week06_Student
  // pp.1–15", opening the file at its first page
  function taughtChipsHTML(d) {
    const files = d.taught || [];
    if (!files.length) return "";
    const pages = (a, b) => (a === b ? t("p.{n}", { n: a }) : t("pp.{a}–{b}", { a, b }));
    return `<div class="tx-taught">${files.map((f) => {
      const tip = [t("Matched from this lecture's screens to the pages of the course file, without AI"),
        ...f.spans.map((s) => t("Part {n}, {from}–{to}: {pages}", { n: s.part, from: s.from, to: s.to, pages: pages(s.first, s.last) }))].join("\n");
      return `<button class="pill tx-taught-chip" data-act="pr-page" data-cid="${esc(d.course.id)}" data-id="${esc(f.id)}" data-page="${f.first}" title="${esc(tip)}">${I("file-text", "xs")}${esc(t("Taught from {file} {pages}", { file: f.name, pages: pages(f.first, f.last) }))}</button>`;
    }).join("")}</div>`;
  }
  // ---- the screens (screens.py's timeline): each picture with its caption, "Slide 12 · 34:10–36:40 · title"
  function slideHTML(p, para) {
    const size = para.slide_w ? ` width="${+para.slide_w}" height="${+para.slide_h}"` : "";   // space reserved before it loads
    const cap = [t("Slide {n}", { n: para.slide }), para.slide_range, para.slide_title].filter(Boolean).join(" · ");
    const at = para.slide_t0 != null ? para.slide_t0 : para.t;
    const play = Studia.player && Studia.player.open ? `<button class="btn ghost sm" data-act="scr-play" data-part="${p.index}" data-t="${at}">${I("play", "sm")} ${t("Play from here")}</button>` : "";
    return `<figure class="slide-fig"><div class="slide" data-act="zoom" data-src="${esc(para.slide_image)}" tabindex="0" role="button" title="${t("Show it larger")}"><img loading="lazy" src="${esc(para.slide_image)}"${size} alt="${esc(cap)}"></div>
      <figcaption class="slide-cap"><span class="ttl">${esc(cap)}</span>${play}<button class="btn ghost sm" data-act="ts" data-url="${esc(p.viewer_url)}" data-t="${at}" title="${t("Open in Panopto at this moment")}">${I("external", "sm")} ${t("Open in Panopto")}</button></figcaption></figure>`;
  }
  // the Screens filter: only the screens, each with what was said while it was on (a click reads it in the transcript)
  const screensOnly = (d) => !!S.screensOnly && d.parts.some((p) => p.slides);
  function screensOnlyHTML(p) {
    const groups = [];
    for (const para of p.paragraphs) {
      const cur = groups[groups.length - 1];
      if (para.slide_image && (!cur || para.slide !== cur.para.slide)) groups.push({ para, said: [para] });
      else if (cur) cur.said.push(para);
    }
    if (!groups.length) return `<div class="empty" style="padding:14px 20px">${t("No screens were captured for this part.")}</div>`;
    return groups.map((g) => slideHTML(p, g.para) + `<button class="scr-said" data-act="scr-read" data-part="${p.index}" data-t="${g.said[0].t}" title="${t("Read it in the transcript")}">
      <span class="ts">${esc(g.said[0].ts)}</span><span class="txt">${esc(g.said.map((x) => x.text).join(" "))}</span></button>`).join("");
  }
  function screensToggleHTML(d) {
    if (!d.parts.some((p) => p.slides)) return "";
    const on = screensOnly(d);
    return `<button class="btn ${on ? "primary" : "ghost"} sm scr-only" data-act="scr-only" aria-pressed="${on}" title="${t("Show only the screens, each with what was said while it was on")}">${I("monitor", "sm")} ${t("Screens")}</button>`;
  }
  // ---- capturing a lecture's screens again (screens.py's ScreenWorker, in the background): asked from its first part
  function screensAgainHTML(d, p) {
    if (p.index !== 1 || !d.parts.some((x) => x.status === "done" && !String(x.id).startsWith("local-"))) return "";
    const st = d.screens_again || {}, ids = d.parts.map((x) => x.id);
    if (ids.includes(st.current)) return `<span class="pill active">${SPIN()} ${t("Capturing the screens…")}</span>`;
    if ((st.waiting || []).some((x) => ids.includes(x))) return `<span class="pill">${I("clock", "sm")} ${t("Waiting to capture the screens")}</span>`;
    return `<button class="btn ghost sm" data-act="scr-again" title="${t("Capture this lecture's slides and board again from Panopto")}">${I("monitor", "sm")} ${t("Capture the screens again")}</button>`;
  }
  function screensAgainDialog() {
    const d = S.day; if (!d) return;
    const c = findCourse(d.course.id), n = c ? c.days.filter((x) => x.any_done).length : 0;
    modal(`<h2>${I("monitor")} ${t("Capture the screens again?")}</h2>
      <p class="lead">${t("Downloads the screen recording again (25 to 95 MB) and finds more slides.")}</p>
      <div class="callout info">${I("info")}<div>${t("A minute or two a lecture. Your notes and marks stay.")}</div></div>
      <div class="actions"><button class="btn" data-act="modal-close">${t("Cancel")}</button>
        ${n > 1 ? `<button class="btn" data-act="scr-again-go" data-all="1">${t.n(n, "All {n} lecture of {course}", "All {n} lectures of {course}", { course: d.course.code || d.course.name })}</button>` : ""}
        <button class="btn primary" data-act="scr-again-go" autofocus>${t("This lecture")}</button></div>`);
  }
  async function screensAgainGo(all) {
    const d = S.day; if (!d) return;
    closeModal();
    const r = await call("screens_again", d.day_key, !!all);
    if (!r.ok) { toast(r.error, "error"); return; }
    if (S.day && S.day.day_key === d.day_key) { S.day.screens_again = { current: r.current, waiting: r.waiting }; renderView(); }
    toast(r.added ? t.n(r.added, "Capturing the screens of {n} lecture again in the background.", "Capturing the screens of {n} lectures again in the background.")
      : t("Those screens are being captured already."), "info");
  }
  Studia.onEvents.screens = (e) => {      // {current, waiting} and, when one is done: updated / done / failed
    if (e.failed && e.error) toast(t("The screens couldn't be captured again: {error}", { error: e.error.replace(/[.\s]+$/, "") }), "warning");
    const d = S.day;
    if (S.view.name !== "day" || !d) return;
    const ids = d.parts.map((p) => p.id), mine = (st) => JSON.stringify([ids.includes(st.current), (st.waiting || []).some((x) => ids.includes(x))]);
    const was = mine(d.screens_again || {});
    d.screens_again = { current: e.current, waiting: e.waiting || [] };
    if (ids.includes(e.updated) || ids.includes(e.done)) openDay(S.view.dayKey, true);   // its new pictures
    else if (mine(d.screens_again) !== was) renderView();
  };
  // a transcript made before a fix of the speech engine got it in the background (engine_fixes.TextFixes: made-up
  // "Thank you." lines gone): the class day open shows it as it is now, quietly
  Studia.onEvents.transcript_fixed = (e) => {
    if (S.view.name === "day" && S.day && S.day.parts.some((p) => p.id === e.id)) openDay(S.view.dayKey, true);
  };
  // (18 Dec, the owner: a moment of the transcript or of Highlights plays in the app, not in Panopto in a browser)
  const playHere = () => !!(Studia.player && Studia.player.open);
  function whenHTML(x) {      // a highlight's or a mark's "Part 1 · 18:41": a button that plays that moment here
    const label = `${t("Part {n}", { n: x.part })} · ${esc(x.ts)}`;
    return playHere() ? `<button class="when hl-play" data-act="ts-play" data-part="${x.part}" data-t="${x.t}" title="${t("Play from this moment")}">${I("play", "xs")}${label}</button>`
      : `<span class="when">${label}</span>`;
  }
  function highlightsHTML() {   // what the lecturer stressed; while finding, only those with the words (marked)
    const d = S.day, m = dayFinder();
    const shown = (d.highlights || []).map((x) => [x, m && m.match(x.text)]).filter(([, hit]) => !m || findShows(hit));
    if (!shown.length) return "";
    return `<div class="card hl-card"><h3>${I("star")} ${t("Highlights")} <span class="count">${shown.length}</span></h3>` +
      shown.map(([x, hit]) => `<div class="hl-item" data-act="jump" data-part="${x.part}" data-t="${x.t}">${whenHTML(x)}
        <span class="tags">${esc(x.tags.join(", "))}</span>${jumpBtn(x, hit && hit.marks.length ? Match.html(x.text, hit.marks) : esc(x.text))}</div>`).join("") + `</div>`;
  }
  // a highlight's or a mark's row goes to its moment in the transcript with a click anywhere on it; for the keyboard
  // and a screen reader its words are the button (the row holds buttons of its own: one can't be inside another)
  function jumpBtn(x, inner) {
    return `<button type="button" class="para-text hl-jump" data-act="jump" data-part="${x.part}" data-t="${x.t}">${inner}</button>`;
  }
  function dayNavHTML() {   // the course's lectures before and after this one (your section's)
    const d = S.day, c = d && findCourse(d.course.id);
    if (!c) return "";
    const days = c.days.filter((x) => x.parts && !otherSection(c, x)).sort((a, b) => (a.date + a.kind).localeCompare(b.date + b.kind));
    const i = days.findIndex((x) => x.day_key === d.day_key);
    if (i < 0 || days.length < 2) return "";
    const what = (x) => (x.kind === "lab" ? t("{date} lab", { date: shortDate(x.date) }) : t("{date} lecture", { date: shortDate(x.date) }));
    const btn = (x, back) => !x ? "<span></span>" : x.any_done
      ? `<button class="btn ghost" data-act="open-day" data-day="${esc(x.day_key)}">${back ? I("arrow-left", "sm") : ""} ${what(x)} ${back ? "" : I("arrow-right", "sm")}</button>`
      : `<button class="btn ghost" data-act="tx-day" data-day="${esc(x.day_key)}"${txTitle(dayAudio(x.day_key), t("Not transcribed yet"))}>${I("wave", "sm")} ${x.kind === "lab" ? t("Transcribe the {date} lab", { date: shortDate(x.date) }) : t("Transcribe the {date} lecture", { date: shortDate(x.date) })}${txTag(dayAudio(x.day_key))}</button>`;
    return `<div class="day-nav">${btn(days[i - 1], true)}${btn(days[i + 1], false)}</div>`;
  }
  // Find in the transcript, matched as the search matches (match.js): whole words in their forms, numbers however
  // written, words of the same meaning, the last word as a prefix while typed. Paragraphs without every word hide;
  // when no paragraph has them all (or a search result with some of the words opened it), those with some show:
  // else every paragraph hid, and the moment opened from the search with them
  function dayFinder() {
    const q = S.dayFind.trim(), d = S.day;
    if (q.length < 2 || !d) return null;
    if (!S.finder || S.finder.q !== q || S.finder.day !== d || S.finder.asked !== !!S.dayFindSome) {
      const texts = d.parts.flatMap((p) => p.paragraphs.map((x) => findText(x.text))), m = Match.query(q, texts);
      S.finder = { q, day: d, m, asked: !!S.dayFindSome, some: !!S.dayFindSome || !texts.some((x) => m.match(x).every) };
    }
    return S.finder.m;
  }
  const findShows = (hit) => !!hit && (S.finder && S.finder.some ? hit.some : hit.every);
  function findCountHTML() {
    const m = dayFinder();
    if (!m) return "";
    const n = S.day.parts.reduce((k, p) => k + p.paragraphs.filter((x) => findShows(m.match(findText(x.text)))).length, 0);
    if (n && S.finder.some) return esc(t.n(n, "{n} passage with some of the words", "{n} passages with some of the words"));
    if (n) return esc(t.n(n, "{n} passage", "{n} passages"));
    return m.fixed ? `${esc(t("No match."))} <button class="link" data-act="find-fix" data-q="${esc(m.fixed)}">${t.html("Did you mean {q}?", { q: m.fixed })}</button>`
      : esc(t("No match."));
  }
  // (18 Dec, the owner: speech the transcription only partly understood is shown, plainly marked, never as if it were
  // surely said.) The stored text has "[unclear, may be wrong: …]" for a guess and "[unclear]" for nothing made out
  // (unsure.py): on the page, muted italic words in brackets after "unclear:", and "[unclear]" for the bare mark; the tooltip says
  // what it is. ``html``: the text already escaped (Find's marks: foundHTML, below)
  const UNSURE = /\[unclear, may be wrong: ([^\]]*)\]/g;
  // (5.0.1, "in brackets with a warning": the guess reads "[unclear: …]", the brackets and the word drawn by the CSS
  // from data-tag, so Find, copying and the words themselves stay as they were)
  const guessHTML = (g) => `<span class="unclear" data-tag="${esc(t("unclear"))}" title="${esc(t("Not clearly heard: a guess at what was said, it may be wrong. Play this moment to check."))}"><span class="unclear-g">${g}</span></span>`;
  const bareHTML = () => `<span class="unclear bare" title="${esc(t("Something was said here that could not be made out. Play this moment to listen."))}">${esc(t("unclear"))}</span>`;
  function unclearHTML(html) {
    if (!html || html.indexOf("[unclear") < 0) return html;
    return html.replace(UNSURE, (all, g) => guessHTML(g)).replace(/\[unclear\]/g, bareHTML);
  }
  Studia.unclearHTML = unclearHTML;
  // Find reads a paragraph as it is shown: the marks' own words ("unclear, may be wrong") are not in it (they were
  // found, counted and their <mark> broke the mark's look). Each mark is a private-use sign, no word: U+E000 … U+E001
  // around a guess, U+E002 for a bare one; a found phrase is cut where one stands, so its <mark>s nest in the span
  const findText = (s) => (!s || s.indexOf("[unclear") < 0 ? s : s.replace(UNSURE, "$1").replace(/\[unclear\]/g, ""));
  const SIGN = /[-]/;
  function foundHTML(text, hit) {
    const f = findText(text);
    if (!hit || !hit.marks.length) return unclearHTML(esc(text));
    const marks = hit.marks.flatMap(([s, e]) => {
      const out = []; let a = s;
      for (let i = s; i < e; i++) if (SIGN.test(f[i])) { if (i > a) out.push([a, i]); a = i + 1; }
      if (e > a) out.push([a, e]);
      return out;
    });
    const html = Match.html(f, marks);
    return f === text ? html : html.replace(/([^]*)/g, (all, g) => guessHTML(g)).replace(//g, bareHTML);
  }
  function paraHTML(para, p) {
    const m = dayFinder(), hit = m && m.match(findText(para.text));
    const text = foundHTML(para.text, hit);
    const hidden = !!m && !findShows(hit);
    const marks = [para.tag ? `<span class="pill tr">${esc(para.tag)}</span>` : "", para.star ? `<span class="pill processing" title="${esc((para.tags || []).join(", "))}">${I("star")}</span>` : "",
      para.uncertain ? `<span class="pill" title="${t("Unclear audio: check the recording")}">${I("alert")}${t("unclear")}</span>` : ""].join("");
    const mk = para.mark;
    return `<div class="para ${para.tag ? "tr" : ""} ${para.star ? "star" : ""} ${para.uncertain ? "uncertain" : ""} ${mk ? "marked" : ""}" data-part="${p.index}" data-t="${para.t}" data-e="${para.e ?? para.t}" ${hidden ? 'style="display:none"' : ""}>
      <span class="ts-col"><span class="ts" data-act="ts-play" data-part="${p.index}" data-url="${esc(p.viewer_url)}" data-t="${para.t}" tabindex="0" role="button" title="${playHere() ? t("Play from this moment") : t("Open in Panopto at this moment")}">${esc(para.ts)}</span>
        ${playHere() ? `<button class="ts-pano" data-act="ts" data-url="${esc(p.viewer_url)}" data-t="${para.t}" title="${t("Open in Panopto at this moment")}">${I("external", "xs")}</button>` : ""}
        <button class="ts-link" data-act="copy-moment" data-part="${p.index}" data-t="${para.t}" title="${t("Copy a link to this moment (for classmates: they open it with their own IEU login)")}">${I("link", "xs")}</button>
        <button class="ts-mark ${mk ? "on" : ""}" data-act="mark" data-part="${p.index}" data-t="${para.t}" title="${mk ? t("Remove your mark") : t("Mark this passage to come back to it")}">${I("bookmark", "xs")}</button></span>
      <div class="para-text">${marks ? `<span class="marks">${marks}</span>` : ""}${text}</div></div>`;
  }
  function dayActionsHTML() {
    const d = S.day; if (!d) return "";
    const ai = S.system.ai || {};
    const hasText = d.parts.some((p) => p.paragraphs.length);
    // (5.0: one black button, Ask; Copy for AI beside it, named (black itself with no AI in the app); Quiz me, Study
    // notes, Export and the lecture's files in its ⋯. 18 Dec, the owner: Play first, plain to see: the lecture plays
    // here, its transcript following)
    const play = playHere() && d.parts.length ? `<button class="btn sm rl-play" data-act="lp-play" title="${esc(t("Play the lecture here, with its slides and transcript following along"))}">${I("play", "sm")} ${t("Play")}</button>` : "";
    return `${play}<button class="btn${ai.available ? " primary" : ""} sm" data-act="ask-day" ${aiBtn(hasText && ai.available)} title="${ai.available ? t.html("Chat with {ai} about this lecture ({plan})", { ai: aiName(), plan: aiPlan() }) : aiHint()}">${I("chat", "sm")} ${t("Ask")}</button>
      <button class="btn${ai.available ? "" : " primary"} sm" data-act="menu-copy" aria-haspopup="menu" ${hasText ? "" : "disabled"} title="${esc(t("The transcript and a prompt, to paste into ChatGPT or Claude"))}">${I("copy", "sm")} ${t("Copy for AI")} ${I("chevron-down", "sm caret")}</button>
      <span class="spacer"></span>
      <button class="btn ghost icon sm" data-act="menu-day" data-place="day" data-id="${esc(d.day_key)}" aria-haspopup="menu" title="${t("More")}" aria-label="${t("More")}">${I("more", "sm")}</button>`;
  }
  // the lecture's ⋯: what is not its two buttons (a choice that can't be used now says why when picked)
  function dayMenu(el) {
    const d = S.day; if (!d) return;
    const ai = S.system.ai || {}, hasText = d.parts.some((p) => p.paragraphs.length);
    const quiz = !!(Studia.practice && Studia.practice.quizDialog) && ai.available && ai.can_plans !== false && hasText;
    const writing = S.ai.running && S.ai.dayKey === d.day_key;          // (its notes card says so, with Stop)
    const notes = () => (S.ai.running ? toast(t("{ai} is still writing for another lecture. Try again when it's done.", { ai: aiName() }), "info") : A.claude());
    const file = (what) => () => A.file({ dataset: { what } });
    const items = [
      ...(quiz ? [{ id: "quiz", icon: "list-checks", label: t("Quiz me"), run: () => A["day-quiz"]() }] : []),
      // (without an AI in the app it stays, and says how to connect one)
      ...(hasText && !writing ? [{ id: "notes", icon: "ai", label: t("Study notes"), run: ai.available ? notes : () => aiOffAsk(false) }] : []),
      ...(Studia.exportBtn && hasText ? [{ id: "export", icon: "download", label: t("Export"), run: () => A["menu-export"](el) }] : []),
      "-",
      ...(d.files.pdf ? [{ id: "pdf", icon: "file", label: "PDF", run: file("pdf") }] : []),
      ...(d.files.md ? [{ id: "md", icon: "file-text", label: t("Text file"), run: file("md") }] : []),
      { id: "folder", icon: "folder-open", label: t("Folder"), run: file("folder") }];
    (Studia.menu || menu)(el, items[0] === "-" ? items.slice(1) : items);
  }
  // the lecture's buttons stay on one line: when they would wrap (a narrow window), closer together
  function fitDayActions() {
    const el = $("#day-actions"); if (!el || !el.classList || !el.firstElementChild) return;
    el.classList.remove("tight");
    if (el.lastElementChild.offsetTop > el.firstElementChild.offsetTop) el.classList.add("tight");
  }
  if (typeof window.addEventListener === "function") window.addEventListener("resize", () => { if (S.view.name === "day") fitDayActions(); });
  function renderDayActions() { const el = $("#day-actions"); if (el) { el.innerHTML = dayActionsHTML(); fitDayActions(); } }
  function notesHTML() {   // the AI notes of this day: the kind being written, else the chosen (or newest) kind
    const d = S.day; if (!d) return "";
    const notes = d.notes || [];
    const writing = S.ai.running && S.ai.dayKey === d.day_key;
    const shown = writing ? { kind: S.ai.kind, label: S.ai.label, md: S.ai.text } : notes.find((n) => n.kind === S.notesKind) || notes[0];
    if (!shown) return "";
    const kinds = !writing && notes.length > 1 ? `<span class="seg sm">${notes.map((n) => `<button class="${n.kind === shown.kind ? "on" : ""}" data-act="notes-kind" data-val="${n.kind}">${esc(n.label)}</button>`).join("")}</span>` : "";
    // the cards "Practise N cards" opens: its session's (Python counts them: the lecture's cards in the deck and the quiz
    // questions missed on it), else the notes' own
    const cards = !writing && shown.kind === "flashcards" ? (shown.practise >= 0 ? shown.practise : (shown.cards || []).length) : 0;
    const step = writing && S.ai.wait && Studia.waitShort ? Studia.waitShort(S.ai.wait) : "";     // (waits.js)
    return `<div class="card notes-card"><h3>${I("ai")} ${esc(shown.label || t("Study notes"))} ${writing ? `<span class="pill active">${SPIN()} ${step ? esc(step) : t.html("{ai} is writing…", { ai: aiName() })}</span>
      <button class="btn ghost sm" data-act="ai-cancel">${t("Stop")}</button>` : `<span class="pill done">${I("check")}${t("Saved")}</span>${kinds}
      ${cards > 0 ? `<button class="btn sm" data-act="cards-practise" title="${t("One card at a time: think of the answer, then check it")}">${I("list-checks", "sm")} ${t.n(cards, "Practise {n} card", "Practise {n} cards")}</button>` : ""}
      <button class="btn ghost sm" data-act="file" data-what="notes:${esc(shown.kind)}">${I("file-text", "sm")} ${t("Open file")}</button>`}</h3>
      ${writing && shown.md && S.ai.wait && Studia.waitLine ? `<div class="aw-slot">${Studia.waitLine(S.ai.wait, { bare: true })}</div>` : ""}
      <div class="notes-body md">${shown.md ? mdToHtml(shown.md, { cites: true, streaming: writing, base: (d.files || {})["notes:" + shown.kind] }) : writing && S.ai.wait && Studia.waitHTML ? Studia.waitHTML(S.ai.wait) : `<div class="skel" style="height:14px;width:60%"></div>`}</div></div>`;
  }
  function renderNotes() { const el = $("#notes-slot"); if (el) el.innerHTML = notesHTML(); renderDayActions(); }
  function marksHTML() {   // the passages you marked, in the lecture's order
    const d = S.day, m = (d && d.marks) || [];
    if (!m.length) return "";
    const ai = S.system.ai || {};
    return `<div class="card hl-card marks-card"><h3>${I("bookmark")} ${t("Your marks")} <span class="count">${m.length}</span><span class="spacer"></span>
        ${ai.available ? `<button class="btn ghost sm" data-act="marks-ask" title="${t("Start a chat about this lecture that asks about these passages")}">${I("chat", "sm")} ${t.html("Ask {ai} about them", { ai: aiName() })}</button>` : ""}</h3>` +
      m.map((x) => `<div class="hl-item mk-item" data-act="jump" data-part="${x.part}" data-t="${x.t}">
        ${whenHTML(x)}${jumpBtn(x, `${unclearHTML(esc(x.text))}${x.note ? `<span class="mk-note">${I("pencil", "xs")} ${esc(x.note)}</span>` : ""}`)}
        <span class="mk-acts"><button class="btn ghost icon sm" data-act="mark-note" data-id="${esc(x.id)}" data-t="${x.t}" title="${x.note ? t("Change the note") : t("Add a note")}">${I("pencil", "sm")}</button>
        <button class="btn ghost icon sm" data-act="mark-del" data-id="${esc(x.id)}" data-t="${x.t}" title="${t("Remove the mark")}">${I("x", "sm")}</button></span></div>`).join("") + `</div>`;
  }
  function renderMarks(part, at) {   // the marks card, and the paragraph whose mark changed (at: its time in s)
    const el = $("#marks-slot"); if (el) el.innerHTML = marksHTML();
    const p = S.day && S.day.parts.find((x) => x.index === part);
    const para = p && p.paragraphs.find((x) => Math.abs(x.t - at) < 0.05);
    const node = para && document.querySelector(`.para[data-part="${part}"][data-t="${para.t}"]`);
    if (node) node.outerHTML = paraHTML(para, p);
  }
  async function setMark(part, at, on, note) {   // at: the passage's time in s; true once saved and shown
    const d = S.day, p = d && d.parts.find((x) => x.index === part);
    if (!p) return false;
    const para = p.paragraphs.find((x) => Math.abs(x.t - at) < 0.05);
    const r = on ? await call("mark_set", p.id, at, para ? para.text : "", note) : await call("mark_delete", p.id, at);
    if (!r.ok) { toast(r.error, "error"); return false; }
    if (S.day !== d) return false;
    const here = (x) => x.part === part && Math.abs(x.t - at) < 0.05;
    // the listed mark keeps its saved time and passage, also when no paragraph starts there any more (transcribed again)
    const prev = (d.marks || []).find(here);
    d.marks = (d.marks || []).filter((x) => !here(x));
    if (on) {
      const old = (para && para.mark) || prev || {};
      if (para) para.mark = { note: note != null ? note : old.note || "" };
      d.marks.push({ part, id: p.id, t: at, ts: prev ? prev.ts : para ? para.ts : "", text: prev ? prev.text : para ? para.text : "",
        note: note != null ? note : old.note || "" });
      d.marks.sort((a, b) => a.part - b.part || a.t - b.t);
    } else if (para) para.mark = null;
    renderMarks(part, at);
    return true;
  }

  // ---- formulas in answers and notes: KaTeX, through math.js (window.StudiaMath); without it they stay as written
  const MathR = () => window.StudiaMath;
  const texToHtml = (s, display) => MathR() ? MathR().tex(s, display) : esc(s);

  // ---- Markdown (Claude's answers and notes): escaped first, then our own tags only
  // Citations: "[P2 14:05]", "[L2 P1 05:10]", "[P1 00:18, 06:26; P2 03:00]", "[P1 37:31–37:55]", "(Part 2, 14:05)".
  // A bracket becomes buttons only if it holds nothing but lecture/part/time tokens ("[Screen at P2 14:05]" too: a
  // captured slide that shows no course page, as the chat's material names it).
  const TSP = "\\d{1,2}:\\d{2}(?::\\d{2})?";
  // (the kits and the ranked moments write "L2 part 1 14:05", a Turkish answer may say "Bölüm 2")
  const CITE_TOKEN = new RegExp(`L(\\d+)|(?:P(?:art)?|part|[Bb]ölüm|[Kk]ısım)\\s*(\\d+)|(${TSP})(?:\\s*[–-]\\s*(${TSP}))?`, "g");
  const CITE_FILLER = /^(?:[\s,;·–-]|and|at|on|[Ss]creen|[Ee]kran(?:da)?|ve|&amp;)*$/;
  // a chat's lecture by its number (L2: the chat's second class day, in date order): its date, for the chip. ``keys``:
  // the lectures as they were numbered for that answer (usage.days, chat.py): Add week may have numbered them anew
  // (a chat's message drawn beside another page counts too: drawingMsg, chatMsgHTML; a lecture's own notes there don't)
  let drawingMsg = 0;
  const citeDay = (l, keys) => {
    const c = (S.view.name === "chat" || drawingMsg > 0) && S.chat && S.chat.data; if (!c || !l) return null;
    const key = Array.isArray(keys) ? keys[+l - 1] : null;
    const d = key ? (c.days || []).find((x) => x.key === key) : Array.isArray(keys) ? null : (c.days || [])[+l - 1];
    return d && !d.gone ? d : null;
  };
  // (``ts`` "": a part without a time, "[L4 P1]": it opens that lecture's part at its start)
  function citeBtn(l, p, ts, ts2, keys) {
    const secs = ts ? ts.split(":").reduce((a, x) => a * 60 + +x, 0) : 0, day = citeDay(l, keys), at = ts ? `${ts}${ts2 ? `–${ts2}` : ""}` : "";
    // (what "L2 · Part 1" means, said: the lecture's date on the chip, its words in the tooltip)
    const lec = l ? (day ? day.label : t("Lecture {n}", { n: l })) : "";
    const lecture = l ? (day ? t("Lecture of {date}", { date: day.label }) : t("Lecture {n}", { n: l })) : "";
    const tip = !at ? (l ? t("{lecture}, recording part {p}. Opens its transcript.", { lecture, p }) : t("Recording part {p}. Opens its transcript.", { p }))
      : l ? t("{lecture}, recording part {p}, at {at}. Opens the transcript there.", { lecture, p, at })
        : t("Recording part {p}, at {at}. Opens the transcript there.", { p, at });
    const key = l && Array.isArray(keys) ? keys[+l - 1] || "" : "";
    return `<button class="cite" data-act="cite" data-l="${l || ""}"${key ? ` data-key="${esc(key)}"` : ""} data-p="${p}" data-t="${secs}" data-cite="${l ? `L${l} ` : ""}P${p}${at ? ` ${at}` : ""}" title="${esc(tip)}">${I("play", "xs")}${lec ? `${esc(lec)} · ` : ""}${t("Part {n}", { n: p })}${at ? ` · ${at}` : ""}</button>`;
  }
  // The app's own label for a passage of another lecture (knowledge.py retrieve, "cite the ones you use as given"):
  // "[lecture Wed 23 Sep 08:42 recording, 07:40]": that day, the recording that started at 08:42, at 07:40. A chip that
  // plays it in the app (openRecCite)
  const REC_CITE = new RegExp(`^lecture\\s+((?:\\p{L}{2,4}\\.?\\s+)?\\d{1,2}\\s+\\p{L}{3,9}\\.?)\\s+(\\d{1,2}:\\d{2})\\s+recording\\s*,\\s*(${TSP}(?:\\s*,\\s*${TSP})*)$`, "u");
  function recCite(content, hold) {
    const m = REC_CITE.exec(content); if (!m) return null;
    return m[3].split(/\s*,\s*/).map((at) => hold(`<button class="cite" data-act="cite-rec" data-day="${m[1]}" data-start="${m[2]}" data-t="${at.split(":").reduce((a, x) => a * 60 + +x, 0)}" title="${esc(t("Lecture of {date}, the recording that started at {start}, at {at}. Opens the transcript there.", { date: m[1], start: m[2], at }))}">${I("play", "xs")}${esc(t("Lecture of {date}", { date: m[1] }))} · ${at}</button>`)).join(" ");
  }
  // ``bare``: a square bracket, where a lecture's part without a time ("[L4 P1]", "[P2]") is a chip too
  function citeGroup(content, hold, keys, bare) {
    let l = "", p = "", last = 0, out = "", n = 0, located = false, m;
    let timed = false;
    const flush = () => { if (bare && p && !timed) out += (n++ ? " " : "") + hold(citeBtn(l, p, "", "", keys)); };
    CITE_TOKEN.lastIndex = 0;
    while ((m = CITE_TOKEN.exec(content))) {
      if (!CITE_FILLER.test(content.slice(last, m.index))) return null;
      last = CITE_TOKEN.lastIndex;
      if (m[1]) { flush(); l = m[1]; p = ""; located = true; }
      else if (m[2]) { flush(); p = m[2]; timed = false; located = true; }
      else { timed = true; out += (n++ ? " " : "") + hold(citeBtn(l, p || "1", m[3], m[4], keys)); }
    }
    flush();
    return n && located && CITE_FILLER.test(content.slice(last)) ? out : null;
  }
  // A file's page, as the chat's material labels it: "[Week11_Student.pdf p.2]", "[notes.pdf pp.3–4]", "[A.pdf p.2;
  // B.pptx p.5]", "[Week06_Student.pdf p.14 (on screen at P2 14:05)]". A chip that opens the file at that page (the
  // chat's file viewer, chatfiles.js); the moment in brackets stays a play chip. The text is escaped already.
  const FILE_CITE = /^(.{1,120}?\.(?:pdf|pptx?|docx?|txt|md))(?:\s*,?\s*(?:pp?\.|pages?|s\.|sayfa|slides?|slayt)\s*(\d{1,4})(?:\s*[–-]\s*(\d{1,4}))?)?(?:\s*\(([^()]{1,80})\))?$/i;
  const unescText = (s) => String(s).replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
  // The other forms the app's prompts and AIs use (chat.py, teach.py, kit.py, chatread.py, review sheets), which
  // stayed plain text before 5.0.1: a file by a shorter label and its page ("[Week 6 p.14]", "[W1, pp.2–4]", "[F3
  // p.12]", "[Hafta 6 s.3]", "[Week06_Student p.14]"), with a moment after it ("[Week 6 p.14, P2 14:05]"); a page of
  // the file named last ("[p.5]", "[s.14]", "[sayfa 3]"); a captured slide by its number ("[slide 5]", "[L2 Part 1,
  // slide 3]", "[slayt 5]"), which has no page or moment to open: a chip that only says it.
  const PAGE_AT = "(?:pp?\\.|pages?|s\\.|sayfa|slides?|slayt)\\s*(\\d{1,4})(?:\\s*[–-]\\s*(\\d{1,4}))?";
  const LABEL_CITE = new RegExp(`^([^\\d\\s,;()\\[\\]\\u0000][^,;()\\[\\]\\u0000]{0,58}?)\\s*,?\\s*${PAGE_AT}(?:\\s*\\(([^()]{1,80})\\)|\\s*,\\s*([^()]{1,80}))?$`, "i");
  const BARE_PAGE = new RegExp(`^${PAGE_AT}$`, "i");
  const SLIDE_CITE = /^(?:L(\d+)\s*,?\s*)?(?:(?:P(?:art)?|part|[Bb]ölüm)\s*(\d+)\s*,?\s*)?(?:slide|slayt)\s*(\d{1,4})$/i;
  function fileChip(name, from, to, opts) {
    const page = +(from || 1), pages = to ? `${from}–${to}` : from || "";
    const label = `${I("file-text", "xs")}${name}${pages ? ` · ${to ? "pp." : "p."}${pages}` : ""}`;
    // (a chat opens it in its file viewer; notes beside a lecture have no viewer: the chip only says it)
    if (!opts.files) return `<span class="cite file static" title="${esc(t("Page {page} of {name}", { name: unescText(name), page }))}">${label}</span>`;
    return `<button class="cite file" data-act="cite-file" data-name="${name}" data-page="${page}" title="${esc(t("Open {name} at page {page}", { name: unescText(name), page }))}">${label}</button>`;
  }
  // several pages of one file, "[File.pdf p.37, p.50]", "[File.pdf p.16, p.34, p.37–38]": a chip for each (the pages
  // after the first are pages of the file named before it)
  const PG = "(?:pp?\\.|pages?|s\\.|sayfa)\\s*\\d{1,4}(?:\\s*[–-]\\s*\\d{1,4})?";
  const PAGE_SPLIT = new RegExp(`(?<=${PG})\\s*,\\s*(?=${PG}(?:\\s*$|\\s*,))`, "i");
  function fileCites(content, hold, keys, opts = { files: true }) {
    const out = [];
    for (const raw of content.split(/\s*;\s*/).flatMap((x) => x.split(PAGE_SPLIT))) {
      const piece = raw.trim();
      let m = FILE_CITE.exec(piece), name, from, to, at = "";
      if (m) { name = m[1].trim(); from = m[2]; to = m[3]; at = m[4] || ""; }
      else if ((m = SLIDE_CITE.exec(piece))) {
        const what = [m[1] ? t("Lecture {n}", { n: m[1] }) : "", m[2] ? t("Part {n}", { n: m[2] }) : "", t("slide {n}", { n: m[3] })].filter(Boolean).join(" · ");
        out.push(hold(`<span class="cite static" title="${esc(t("A slide from the lecture video"))}">${I("presentation", "xs")}${what}</span>`)); continue;
      } else if ((m = BARE_PAGE.exec(piece))) {
        if (!opts._file) return null;                                 // (a page of no file named before: left as written)
        name = opts._file; from = m[1]; to = m[2];
      } else if ((m = LABEL_CITE.exec(piece)) && m[1].trim().split(/\s+/).length <= 4) {
        name = m[1].trim(); from = m[2]; to = m[3]; at = m[4] || m[5] || "";
      } else return null;
      const moment = at ? citeGroup(at, hold, keys) : null;           // "(on screen at P2 14:05)", ", P2 14:05": its moment too
      if (at && !moment) return null;
      opts._file = name;
      out.push(hold(fileChip(name, from, to, opts)));
      if (moment) out.push(moment);
    }
    return out.length ? out.join(" ") : null;
  }
  function mdInline(s, opts) {
    const keep = [];
    const hold = (html) => `\u0000${keep.push(html) - 1}\u0000`;
    // `code` first (formulas are never looked for in it), then the formulas ($…$, \(…\), $$…$$, \[…\]); the rest is escaped
    let out = String(s).split(/(`[^`\n]+`)/).map((x, k) => k % 2 ? hold(`<code>${esc(x.slice(1, -1))}</code>`)
      : MathR() ? MathR().split(x).map((p) => typeof p === "string" ? esc(p) : hold(MathR().html(p))).join("") : esc(x)).join("");
    // (a student's own question: no bold or italics from underscores, so "what does __init__ do" stays as typed; what
    // is copied from an answer uses ** and * for them)
    const under = (x, re, to) => (opts.user ? x : x.replace(re, to));
    const emph = (x) => under(under(x.replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>"), /__([^_\n]+)__/g, "<b>$1</b>")
      .replace(/(^|[^\w*])\*([^*\s](?:[^*\n]*?[^*\s])?)\*(?![\w*])/g, "$1<i>$2</i>"),
    /(^|[^\w])_([^_\s](?:[^_\n]*?[^_\s])?)_(?!\w)/g, "$1<i>$2</i>")
      .replace(/~~([^~\n]+)~~/g, "<s>$1</s>");
    out = out.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, txt, url) => hold(`<a class="ext" role="link" tabindex="0" data-act="url" data-url="${url}" title="${url}">${emph(txt)}</a>`));
    if (opts.cites) out = out.replace(/\[([^[\]\n]{1,240})\]|\(([^()\n]{1,160})\)/g, (m, a, b) => (a != null ? recCite(a, hold) : null)
      ?? citeGroup(a != null ? a : b, hold, opts.days, a != null) ?? (a != null ? fileCites(a, hold, opts.days, opts) : null) ?? m);
    out = emph(out);
    for (let k = 0; k < 4 && out.includes("\u0000"); k++) out = out.replace(/\u0000(\d+)\u0000/g, (_, n) => keep[+n]);   // held parts may hold others
    return out;
  }
  // a lecture slide in study notes (outputs/figures.py slide_ref): its file's page, its moment, or (before 4.3) its
  // capture's number; and a picture's caption with that source at its end, which shows grey
  const SLIDE_REF = /^(?:Part\s*\d+\s*,\s*slide\s*\d+|P(?:art)?\s*\d+\s*,?\s*\d{1,2}(?::\d{2}){1,2}|[^()\n]*?\S\s+p\.\s*\d+)$/i;
  const SLIDE_CAPTION = /^(.*?)\s*(\((?:Part\s*\d+\s*,\s*(?:slide\s*\d+|\d{1,2}(?::\d{2}){1,2})|[^()\n]*?\S\s+p\.\s*\d+)\))?$/i;
  function mdToHtml(md, opts = {}) {
    if (opts.streaming && MathR()) md = MathR().settled(md);           // a formula still being written shows once it is closed
    try { return mdRender(md, opts); } catch (e) { console.error(e); return `<p>${esc(md).replace(/\n/g, "<br>")}</p>`; }
  }
  // "> [!WARNING]" blocks (GitHub's alerts; the AI is asked to write them, notices.py): a coloured box with an icon and its name
  const MD_ALERT = /^\[!(note|tip|important|warning|caution)\][+-]?\s*(.*)$/i;
  const ALERT_KIND = () => ({ note: ["info", t("Note")], tip: ["sparkle", t("Tip")], important: ["star", t("Important")],
    warning: ["alert", t("Warning")], caution: ["alert-circle", t("Caution")] });
  function mdAlert(kind, title, body) {
    const [icon, name] = ALERT_KIND()[kind];
    return `<div class="md-alert md-alert-${kind}" role="note"><div class="md-alert-h">${I(icon, "sm")}<b>${title || name}</b></div>${body}</div>`;
  }
  function mdRender(md, opts) {
    const lines = String(md || "").replace(/\r\n?|[\u2028\u2029]/g, "\n").split("\n");
    const inline = (s) => mdInline(s, opts);
    const isItem = (l) => /^\s*([-*+]|\d+[.)])\s+/.test(l);
    let out = "", para = [], i = 0;
    const lists = [];    // open lists: {type, indent}
    const flushPara = () => { if (para.length) { out += `<p>${para.map(inline).join("<br>")}</p>`; para = []; } };
    const closeLists = (n = 0) => { while (lists.length > n) out += `</li></${lists.pop().type}>`; };
    const flushAll = () => { flushPara(); closeLists(); };
    while (i < lines.length) {
      const raw = lines[i], line = raw.replace(/\s+$/, "");
      let m;
      if ((m = line.match(/^\s*(```|~~~)\s*([\w+-]*)/))) {           // fenced code
        flushAll();
        const buf = [];
        for (i++; i < lines.length && !lines[i].trim().startsWith(m[1]); i++) buf.push(lines[i]);
        // (an AI answer's ```svg or ```html: drawn in a sandboxed frame once it is closed, chatdraw.js)
        const drawn = opts.draw && Studia.drawBlock ? Studia.drawBlock(m[2], buf.join("\n"), i < lines.length, !!opts.streaming) : null;
        out += drawn != null ? drawn : `<pre><code>${esc(buf.join("\n"))}</code></pre>`; i++; continue;
      }
      if ((m = line.match(/^\s*(\$\$|\\\[|\\begin\{((?:equation|align|alignat|gather|multline)\*?|aligned|gathered|cases|[pbBvV]?matrix)\})/))) {
        // display math: $$ … $$, \[ … \] or an environment, on one line or several (also inside a list item)
        const env = m[2], close = env ? `\\end{${env}}` : m[1] === "$$" ? "$$" : "\\]";
        const first = line.trim().slice(env ? 0 : 2), j = first.indexOf(close, env ? m[1].length : 0);
        const cut = (x, k) => x.slice(0, env ? k + close.length : k);       // an environment keeps its \begin … \end
        let body = null, after = "", k = i;
        if (j >= 0) { body = cut(first, j); after = first.slice(j + close.length).trim(); }
        else for (k = i + 1; k < lines.length; k++) {
          const q = lines[k].indexOf(close);
          if (q >= 0) { body = [first, ...lines.slice(i + 1, k), cut(lines[k], q)].join("\n"); after = lines[k].slice(q + close.length).trim(); break; }
        }
        const inList = lists.length && /^\s/.test(raw);
        if (body == null && opts.streaming) {                           // still being written: drawn once it is closed
          if (inList) flushPara(); else flushAll();
          out += `<div class="math-block pending"></div>`; i = lines.length; continue;
        }
        if (body != null && (j < 0 || !after || /^[.,;:!?]$/.test(after))) {   // (text after it on that line: an inline formula)
          if (inList) flushPara(); else flushAll();
          out += `<div class="math-block">${texToHtml(body, true)}</div>`;
          if (after && !/^[.,;:!?]$/.test(after)) para.push(after);
          i = k + 1; continue;
        }
      }
      if (!line.trim()) {                                             // blank: a list may continue after it
        flushPara();
        let j = i + 1; while (j < lines.length && !lines[j].trim()) j++;
        if (!lists.length || j >= lines.length || !(isItem(lines[j]) || /^\s{2,}\S/.test(lines[j]))) closeLists();
        // a student's question: each empty line after the first stays an empty line (the first is the paragraphs' gap)
        if (opts.user && !lists.length) { out += "<br>".repeat(Math.max(0, j - i - 1)); i = j; continue; }
        i++; continue;
      }
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))) { flushAll(); const n = Math.min(3, m[1].length); out += `<h${n}>${inline(m[2])}</h${n}>`; i++; continue; }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { flushAll(); out += "<hr>"; i++; continue; }
      if (line.includes("|") && i + 1 < lines.length && lines[i + 1].includes("-") && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(lines[i + 1])) {   // table
        flushAll();
        const cells = (l) => l.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
        let rows = "";
        const head = cells(line);
        for (i += 2; i < lines.length && lines[i].includes("|") && lines[i].trim(); i++) rows += `<tr>${cells(lines[i]).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`;
        out += `<div class="table-wrap"><table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>`;
        continue;
      }
      if ((m = line.match(/^\s*>\s?(.*)$/))) {                        // quote
        flushAll();
        const buf = [];
        for (; i < lines.length && (m = lines[i].replace(/\s+$/, "").match(/^\s*>\s?(.*)$/)); i++) buf.push(m[1]);
        const writing = opts.streaming && i >= lines.length, al = buf[0].trim().match(MD_ALERT);
        if (al) { out += mdAlert(al[1].toLowerCase(), al[2] ? inline(al[2]) : "", mdRender(buf.slice(1).join("\n"), { ...opts, streaming: writing })); continue; }
        if (writing && buf.length === 1 && /^\[(!\w*\]?)?$/.test(buf[0].trim())) continue;   // "> [!WARN" still being written
        // its own Markdown inside (a worked solution: lines, display formulas, lists)
        out += `<blockquote>${mdRender(buf.join("\n"), { ...opts, streaming: writing })}</blockquote>`; continue;
      }
      if ((m = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/))) {         // list item (nested by indentation)
        flushPara();
        const indent = m[1].replace(/\t/g, "    ").length, type = /\d/.test(m[2]) ? "ol" : "ul";
        while (lists.length && indent < lists[lists.length - 1].indent) out += `</li></${lists.pop().type}>`;
        const top = lists[lists.length - 1];
        const open = () => { const st = type === "ol" ? parseInt(m[2], 10) : 1; out += `<${type}${st > 1 ? ` start="${st}"` : ""}><li>`; lists.push({ type, indent }); };
        if (!top || indent > top.indent) open();
        else if (top.type !== type) { out += `</li></${lists.pop().type}>`; open(); }
        else out += "</li><li>";
        out += inline(m[3].replace(/^\[([ xX])\]\s+/, (s, x) => (x.trim() ? "☑ " : "☐ ")));
        i++; continue;
      }
      if (lists.length && /^\s{2,}\S/.test(raw)) { out += `<p class="li-p">${inline(line.trim())}</p>`; i++; continue; }
      if (lists.length) closeLists();
      if (opts.base && (m = line.match(/^\s*!\[([^\]\n]*)\]\(\s*<?([^)\n>]+?)>?\s*\)\s*$/))) {   // a lecture slide the notes show
        flushPara();                     // (outputs/figures.py): only a picture on this PC, linked from the notes' file
        let url = "";
        // still being written: its caption for now. A slide by its file's page ("Week06_Student.pdf p.14"), by its
        // moment ("P2 14:05") or, in notes from before 4.3, by its capture's number ("Part 2, slide 7")
        const slide = SLIDE_REF.test(m[2].trim()) ? m[2].trim() : "";
        try { if (!slide && /\.(jpe?g|png)$/i.test(m[2]) && !/^[a-z][\w+.-]*:|^[\\/]{2}|\s/i.test(m[2])) url = new URL(m[2], "file:///" + opts.base.replace(/\\/g, "/").replace(/[#?]/g, encodeURIComponent)).href; } catch (e) { url = ""; }
        const cap = m[1].match(SLIDE_CAPTION), src = slide ? `(${slide})` : cap[2];
        out += url || slide ? `<figure class="md-fig">${url ? `<img src="${esc(url)}" alt="" loading="lazy">` : ""}<figcaption>${inline(cap[1])}${src ? ` <span class="dim">${esc(src)}</span>` : ""}</figcaption></figure>` : "";
        i++; continue;
      }
      para.push(opts.user ? line : line.trim()); i++;      // (a question's lines keep their indentation: pre-wrap)
    }
    flushAll();
    return out;
  }

  // ---- library
  async function loadLibrary() {
    const res = await call("library");
    if (!res.ok) return;
    S.lib = res.courses;
    const b = S.view.name === "library" && $("#search-browse");      // (only the list: the search box keeps what is typed)
    if (b) b.innerHTML = browseHTML();
  }
  Studia.after.library = () => { const b = $("#search-q"); if (b && document.activeElement !== b) { b.focus(); b.setSelectionRange(b.value.length, b.value.length); } };
  // ---- search: the page (Search, in the sidebar) and the quick box at the top of the sidebar (Ctrl+K). Python finds
  // (search.py); a result opens where it is: the transcript at the moment (its words marked), the file, the
  // announcement, the week, the notes or the chat
  const KINDS = () => [["lecture", t("Lectures"), "wave"], ["screen", t("Screens"), "monitor"], ["file", t("Files"), "layers"], ["announcement", t("Announcements"), "megaphone"],
    ["week", t("Weekly plan"), "calendar"], ["note", t("AI notes"), "ai"], ["chat", t("Chats"), "chat"]];
  const kindOf = (k) => KINDS().find((x) => x[0] === k) || [k, k, "search"];
  const recentKey = () => `studia-recent-search:${S.profileId}`;
  function recentSearches() {
    try { const v = JSON.parse(localStorage.getItem(recentKey()) || "[]"); return Array.isArray(v) ? v.filter((x) => typeof x === "string").slice(0, 8) : []; } catch (e) { return []; }
  }
  function keepRecent(list) { try { localStorage.setItem(recentKey(), JSON.stringify(list)); } catch (e) { /* private mode */ } }
  function rememberSearch(q) {
    q = (q || "").trim();
    if (q.length >= 2) keepRecent([q, ...recentSearches().filter((x) => x.toLocaleLowerCase() !== q.toLocaleLowerCase())].slice(0, 8));
  }
  let searchTimer = null, searchSeq = 0;
  const PAGE = 40;                   // the items of one kind asked for at a time (Show more asks for the next ones)
  // the Search page's first result (never a row the quick box drew earlier: its list stays in the page, hidden, and
  // comes first, so Enter opened what was searched there before)
  const firstHit = () => $("#search-results .sr-hit");
  function runSearch(q, now) {
    const s = S.search;
    if (q !== s.q) s.limit = PAGE;                              // (a new query starts again at the first ones)
    s.q = q; clearTimeout(searchTimer);
    if (s.openFirst && s.openFirst !== q) s.openFirst = "";     // typed on after Enter: not opened
    if (q.trim().length < 2) { s.res = null; s.busy = false; renderSearchResults(); return; }
    s.busy = true; renderSearchStatus();
    searchTimer = setTimeout(async () => {
      const n = ++searchSeq;
      const res = await call("search", q, { course: s.course || "", kind: s.kind || "", limit: s.kind ? (s.limit || PAGE) : 6 });
      if (n !== searchSeq || s.q !== q) return;                 // a newer key press asked meanwhile
      s.busy = false;
      s.res = res.ok ? res : { error: res.error || t("The search failed. Try again.") };
      renderSearchResults();
      if (s.openFirst === q) { s.openFirst = ""; const first = firstHit(); if (first) first.click(); }   // (Enter)
    }, now ? 0 : 120);
  }
  // Enter in the search box: the first result of what is typed now. Results still of the letters before (the search
  // runs 120 ms after a key) are not opened: the search runs at once, and its first result opens when it comes
  const searchCurrent = (s, q) => !!s.res && !s.busy && !s.res.error && s.res.query === q;
  function searchEnter(q) {
    const s = S.search;
    if (searchCurrent(s, q)) { const first = firstHit(); if (first) first.click(); return true; }
    s.openFirst = q; runSearch(q, true);
    return false;
  }
  Studia.searchEnter = searchEnter;
  function renderSearchStatus() {
    const b = $("#search-busy"); if (b) b.innerHTML = S.search.busy ? SPIN() : "";
    const c = $(".search-clear"); if (c) c.classList.toggle("hidden", !S.search.q);
  }
  function libraryHTML() {
    const s = S.search, typed = s.q.trim().length >= 2;
    return `<div class="view-inner search-page">
      <div class="search-big" role="search">${I("search")}
        <input class="input" id="search-q" type="search" data-act="search" value="${esc(s.q)}" placeholder="${t("Search lectures, files, announcements, notes and chats…")}"
          aria-label="${t("Search")}" aria-controls="search-results" autocomplete="off" spellcheck="false">
        <span class="search-busy" id="search-busy" aria-hidden="true"></span>
        <button class="btn ghost icon sm search-clear ${s.q ? "" : "hidden"}" data-act="search-clear" title="${t("Clear (Esc)")}" aria-label="${t("Clear")}">${I("x", "sm")}</button></div>
      <div id="search-results" class="search-results" aria-live="polite"></div>
      <div id="search-browse" class="${typed ? "hidden" : ""}">${browseHTML()}</div></div>`;
  }
  function browseHTML() {          // before anything is typed: recent searches, what you can type, your lectures
    const recent = recentSearches();
    const chips = (list, recentOnes) => `<div class="sr-chips">${list.map((q) => `<span class="sr-chip"><button class="sr-chip-q" data-act="search-again" data-q="${esc(q)}">${recentOnes ? I("clock", "xs") : I("search", "xs")}${esc(q)}</button>${recentOnes
      ? `<button class="sr-chip-x" data-act="search-forget" data-q="${esc(q)}" title="${t("Remove")}" aria-label="${t.html("Remove {q}", { q })}">${I("x", "xs")}</button>` : ""}</span>`).join("")}</div>`;
    let h = recent.length ? `<div class="sr-box"><div class="sr-label">${t("Recent searches")}<span class="spacer"></span><button class="btn ghost sm" data-act="search-forget" data-q="">${t("Clear")}</button></div>${chips(recent, true)}</div>` : "";
    h += `<div class="sr-box"><div class="sr-label">${t("Try")}</div>${chips(["quiz 1", "ara sınav", "ödev 2", "\"final exam\""], false)}
      <p class="sr-help">${t("Put words in quotes to find them together.")}</p></div>`;
    h += `<div class="section-title">${I("library")} ${t("Your transcribed lectures")}</div>`;
    if (S.lib == null) h += skeleton();
    else if (!S.lib.length) h += emptyHTML("library", t("No transcripts yet"), t("Transcribed lectures appear here, grouped by course."));
    else for (const c of S.lib) {
      const ask = (S.system.ai || {}).available ? `<span class="spacer"></span><button class="btn ghost sm" data-act="ask-course" data-id="${esc(c.course_id)}">${I("chat", "sm")} ${t("Ask")}</button>` : "";
      h += `<div class="course-group-title"><span class="pill code">${esc(c.code)}</span> ${esc(c.name)}${ask}</div><div class="lib-grid">` +
        c.days.map((d) => `<div class="card lib-day" data-act="open-day" data-day="${esc(d.day_key)}" tabindex="0" role="button"><div class="t">${esc(d.label)}</div>
          <div class="s">${esc(d.kind_label)} · ${t.n(d.parts, "{n} part", "{n} parts")} · ${fmtDur(d.duration_s)} ${d.transcribed ? "" : `· ${t("partly")}`}</div></div>`).join("") + `</div>`;
    }
    return h;
  }
  function renderSearchResults() {
    const el = $("#search-results"); if (!el) return;
    const s = S.search, res = s.res, typed = s.q.trim().length >= 2;
    const browse = $("#search-browse"); if (browse) browse.classList.toggle("hidden", typed);
    renderSearchStatus();
    s.items = [];
    if (!typed) { el.innerHTML = ""; return; }
    if (!res) { el.innerHTML = s.busy ? `<div class="sr-wait">${SPIN()} ${t("Searching…")}</div>` : ""; return; }
    if (res.error) { el.innerHTML = `<div class="callout error">${I("alert-circle")}<div>${esc(res.error)}</div></div>`; return; }
    let h = res.total || s.kind || s.course ? filtersHTML(res) : "";
    if (res.fixed) h += `<div class="sr-fix">${I("sparkle", "sm")}<span>${t.html("Did you mean <b>{q}</b>?", { q: res.fixed })}</span><button class="btn sm" data-act="search-again" data-q="${esc(res.fixed)}">${t.html("Search for {q}", { q: res.fixed })}</button></div>`;
    h += res.total ? res.groups.map(groupHTML).join("") : noneHTML();
    el.innerHTML = h;
    if (Studia.renderMath) Studia.renderMath(el);                       // formulas in the files' text and the chats
  }
  function filtersHTML(res) {
    const s = S.search, counts = res.counts || {};
    const all = Object.values(counts).reduce((a, b) => a + b, 0);
    const chip = (k, label, icon, n) => `<button class="sr-kind ${(s.kind || "") === k ? "on" : ""}" data-act="search-kind" data-kind="${k}" aria-pressed="${(s.kind || "") === k}">${icon ? I(icon, "sm") : ""}<span>${label}</span><span class="n">${t.num(n)}</span></button>`;
    const kinds = KINDS().filter(([k]) => counts[k] || s.kind === k);
    const courses = (res.courses || []).slice();
    if (s.course && !courses.some((c) => c.id === s.course)) courses.push({ id: s.course, code: (findCourse(s.course) || {}).code || "", n: 0 });
    const sel = courses.length > 1 || s.course ? `<select class="input sm sr-course" data-act="search-course" aria-label="${t("Course")}"><option value="">${t("All courses")}</option>${courses.map((c) => `<option value="${esc(c.id)}" ${s.course === c.id ? "selected" : ""}>${esc(c.code)} (${t.num(c.n)})</option>`).join("")}</select>` : "";
    return `<div class="sr-filters" role="toolbar" aria-label="${t("Show")}">${chip("", t("All"), "", all)}${kinds.map(([k, label, icon]) => chip(k, label, icon, counts[k] || 0)).join("")}<span class="spacer"></span>${sel}</div>`;
  }
  function groupHTML(g) {
    const [k, label, icon] = kindOf(g.kind), more = !S.search.kind && g.count > g.items.length;
    const next = S.search.kind && g.count > g.items.length;       // one kind shown: the next ones, PAGE at a time
    return `<section class="sr-group sr-${esc(k)}"><div class="sr-head">${I(icon)}<h3>${label}</h3><span class="count">${t.num(g.count)}</span><span class="spacer"></span>
      ${more ? `<button class="btn ghost sm" data-act="search-kind" data-kind="${esc(k)}">${t.html("Show all {n}", { n: t.num(g.count) })} ${I("chevron-right", "sm")}</button>` : ""}</div>
      <div class="sr-list">${g.items.map((it) => itemHTML(it, S.search.items)).join("")}</div>
      ${next ? `<div class="sr-next"><button class="btn sm" data-act="search-more">${t("Show more ({shown} of {n})", { shown: t.num(g.items.length), n: t.num(g.count) })}</button></div>` : ""}</section>`;
  }
  const marked = (sn) => (sn ? Match.html(sn.text, sn.marks) : "");
  // one result: its first row says what and where (course, date, title), each row opens one hit (a moment, a page)
  function itemHTML(it, into, quick) {
    const i = into.push(it) - 1, c = findCourse(it.course_id);
    const code = it.course_code ? `<span class="sr-code" ${c && Studia.hue ? `style="--h:${Studia.hue(c)}"` : ""}>${esc(it.course_code)}</span>` : "";
    const some = it.every ? "" : `<span class="sr-some" title="${t("Has some of the words, not all")}">${t("some of the words")}</span>`;
    const day = (iso) => (iso ? t.date(iso.slice(0, 10), "dmw") : "");
    let title = "", meta = "", rows = [], more = "";
    if (it.kind === "lecture") {
      title = esc([day(it.date), it.kind_label, it.time].filter(Boolean).join(" · "));
      rows = it.moments.map((m) => [`<span class="sr-at">${esc(m.ts)}${it.parts > 1 ? `<small>${esc(t("part {n}", { n: m.part }))}</small>` : ""}</span>`, marked(m.snippet), t("Open the transcript at {ts}", { ts: m.ts })]);
      if (it.more) more = t.n(it.more, "+{n} more moment in this lecture", "+{n} more moments in this lecture");
    } else if (it.kind === "screen") {          // a lecture's screens (slides and board): "Slide 12 · 34:10"
      title = esc([day(it.date), it.kind_label, it.time].filter(Boolean).join(" · "));
      rows = it.moments.map((m) => [`<span class="sr-at">${esc([t("Slide {n}", { n: m.slide }), m.ts].join(" · "))}${it.parts > 1 ? `<small>${esc(t("part {n}", { n: m.part }))}</small>` : ""}</span>`, marked(m.snippet), t("Open the transcript at {ts}", { ts: m.ts })]);
      if (it.more) more = t.n(it.more, "+{n} more screen in this lecture", "+{n} more screens in this lecture");
    } else if (it.kind === "file") {
      title = marked(it.title);
      meta = `<span class="sr-ext ext-${esc(it.ext)}">${esc((it.ext || "").toUpperCase())}</span>${it.downloaded ? "" : `<span class="sr-tag">${t("not downloaded")}</span>`}`;
      rows = it.pages.length ? it.pages.map((p) => [`<span class="sr-at">${esc(t("p. {n}", { n: p.page }))}</span>`, marked(p.snippet), it.downloaded ? t("Open the file (page {n})", { n: p.page }) : t("Download the file")])
        : [["", "", it.downloaded ? t("Open the file") : t("Download the file")]];
      if (it.more) more = t.n(it.more, "+{n} more page", "+{n} more pages");
    } else if (it.kind === "announcement") {
      title = marked(it.title);
      meta = `<span class="sr-when">${esc([day(it.posted_at), it.author].filter(Boolean).join(" · "))}</span>`;
      rows = [["", marked(it.snippet), t("Open the announcement")]];
    } else if (it.kind === "week") {
      title = esc(t("Week {n}", { n: it.week }));
      meta = `<span class="sr-when">${esc(day(it.date))}</span>`;
      rows = [["", marked(it.snippet), t("Open this week of the course")]];
    } else if (it.kind === "note") {
      title = esc(it.label);
      meta = `<span class="sr-when">${esc(day(it.day_key.split("|")[1]))}</span>`;
      rows = [["", marked(it.snippet), t("Open the notes")]];
    } else {
      title = marked(it.title);
      meta = `<span class="sr-when">${esc(day(it.date))}</span>`;
      rows = [[it.role ? `<span class="sr-who">${esc(it.role === "user" ? t("You") : t("AI"))}</span>` : "", marked(it.snippet), t("Open the chat")]];
    }
    if (quick) rows = rows.slice(0, 1);
    const icon = quick ? `<span class="sr-ico">${I(kindOf(it.kind)[2], "sm")}</span>` : "";
    const head = `<span class="sr-top">${icon}${code}<span class="sr-title">${title}</span>${meta}${some}</span>`;
    const row = (b, k) => (it.kind === "lecture" && !quick && Studia.player && Studia.player.hitRow ? Studia.player.hitRow(b, i, k) : b);   // a moment: Play beside it
    return `<div class="sr-item">${rows.map(([lead, text, tip], k) => row(`<button class="sr-hit ${k ? "sub" : ""}" data-act="${quick ? "qs-open" : "sr-open"}" data-i="${i}" data-m="${k}" title="${esc(tip)}">${k ? "" : head}${text || lead ? `<span class="sr-line">${lead}<span class="snippet">${text}</span></span>` : ""}</button>`, k)).join("")}
      ${more && !quick ? `<div class="sr-more">${esc(more)}</div>` : ""}</div>`;
  }
  function noneHTML() {
    const s = S.search, picked = S.courses.length && (s.course || s.kind);     // (no course synced yet: nothing to search)
    return `<div class="sr-none">${I("search")}<h3>${t.html("Nothing found for “{q}”", { q: s.q.trim() })}</h3>
      <p>${!S.courses.length ? t("Nothing to search yet. Sync your courses first: their announcements, files and transcribed lectures are searched here.")
        : picked ? t("Nothing in what you picked. Look everywhere?") : t("Check the spelling, try fewer words, or try the word in the other language (sınav for exam).")}</p>
      ${picked ? `<button class="btn" data-act="search-widen">${I("search", "sm")} ${t("Search everything")}</button>` : ""}</div>`;
  }
  // a result opens where it is
  async function openHit(it, k, q) {
    if (!it) return;
    rememberSearch(q);
    if (it.kind === "lecture" && Studia.player && Studia.player.hit && Studia.player.hit(it, k)) return;        // the player is open: it plays there
    if (it.kind === "lecture") { const m = it.moments[k] || it.moments[0]; openDay(it.day_key, false, { find: q, some: !it.every, t: m.t, id: m.delivery_id }); }
    else if (it.kind === "screen") {          // at that screen: in the lecture player when it is open, else the transcript
      const m = it.moments[k] || it.moments[0];
      if (Studia.player && Studia.player.isOpen && Studia.player.isOpen()) Studia.player.open(it.day_key, m.part, m.t);
      else openDay(it.day_key, false, { t: m.t, id: m.delivery_id });
    }
    else if (it.kind === "note") openDay(it.day_key, false, { find: q, some: !it.every, notes: it.note_kind });
    else if (it.kind === "announcement") go({ name: "course", courseId: it.course_id, tab: "announcements", annFocus: it.id });
    else if (it.kind === "week") go({ name: "course", courseId: it.course_id, tab: "weeks", jumpWeek: it.week });
    else if (it.kind === "chat") { if (Studia.chatNav) Studia.chatNav.findIn(it.chat_id, q); go({ name: "chat", chatId: it.chat_id }); }   // (go opens it)
    else if (it.kind === "file") {
      if (it.downloaded) { Studia.said(call("material_open", it.resource_id)); return; }
      const r = await call("materials_download", [it.resource_id]);      // on its course's Files, where it shows coming in
      if (!r.ok) { toast(r.error, "error"); return; }
      S.matFilter = { ...(S.matFilter || {}), [it.course_id]: it.title.text };
      go({ name: "course", courseId: it.course_id, tab: "materials" });
      toast(t("Downloading {name}. Click it once it is in.", { name: it.title.text }), "info");
    }
  }
  // the results' rows with the arrow keys (the search box, then each row; Esc back to the box)
  function moveInResults(e, list, box) {
    const rows = $$(list), at = rows.indexOf(document.activeElement);
    if (e.key === "ArrowDown") { e.preventDefault(); (rows[at + 1] || rows[at] || box).focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); (at > 0 ? rows[at - 1] : box).focus(); }
    else if (e.key === "Escape" && at >= 0) { e.preventDefault(); e.stopPropagation(); box.focus(); }
    if (document.activeElement !== box && rows.includes(document.activeElement)) document.activeElement.scrollIntoView({ block: "nearest" });
  }

  // ---- the quick box: the best few results while you type, Enter for all of them on the Search page
  const QS = { q: "", res: null, sel: -1, items: [], seq: 0, timer: 0 };
  const quickBoxHTML = () => `<div class="qs" id="qs"><label class="qs-box">${I("search", "sm")}<input id="qs-input" type="search" role="combobox" data-act="qs" value="${esc(QS.q)}" placeholder="${t("Search")}" aria-label="${t("Search everything")}" aria-controls="qs-pop" aria-expanded="false" aria-autocomplete="list" autocomplete="off" spellcheck="false"><kbd>Ctrl K</kbd></label></div>`;
  function runQuick(q) {
    QS.q = q; clearTimeout(QS.timer);
    if (q.trim().length < 2) { QS.res = null; renderQuick(); return; }
    renderQuick();
    QS.timer = setTimeout(async () => {
      const n = ++QS.seq;
      const res = await call("search", q, { quick: true });
      if (n !== QS.seq || QS.q !== q) return;
      QS.res = res.ok ? res : { top: [], error: res.error }; QS.sel = -1; renderQuick();
    }, 110);
  }
  function renderQuick() {
    const pop = $("#qs-pop"), inp = $("#qs-input"); if (!pop || !inp) return;
    const open = document.activeElement === inp && QS.q.trim().length >= 2;
    pop.classList.toggle("hidden", !open); inp.setAttribute("aria-expanded", String(open));
    if (!open) return;
    const r = inp.closest(".qs-box").getBoundingClientRect();
    pop.style.left = `${Math.round(r.left)}px`; pop.style.top = `${Math.round(r.bottom + 6)}px`;
    const res = QS.res;
    QS.items = [];
    const rows = res ? (res.top || []).map((it) => itemHTML(it, QS.items, true)).join("") : "";
    const places = Studia.placesHTML ? Studia.placesHTML(QS.q) : "";      // pages, features and settings by name (places.js)
    pop.innerHTML = places + (!res ? `<div class="qs-wait">${SPIN()} ${t("Searching…")}</div>`
      : !rows && places ? ""
      : rows || `<div class="qs-none">${t.html("Nothing found for “{q}”", { q: QS.q.trim() })}${res.fixed ? ` <button class="link qs-fix" data-act="qs-fix" data-q="${esc(res.fixed)}">${t.html("Did you mean {q}?", { q: res.fixed })}</button>` : ""}</div>`)
      + `<button class="qs-all" data-act="qs-all">${I("search", "sm")}<span>${t.html("All results for “{q}”", { q: QS.q.trim() })}</span><span class="spacer"></span><kbd>Enter</kbd></button>`;
    quickMarks();
  }
  // the pop's rows as a list box's options (the box is its combo box): which one the arrows are on, said by a screen
  // reader as the focus stays in the box ("Did you mean" is a row too)
  const QS_ROWS = "#qs-pop .sr-hit, #qs-pop .qs-fix, #qs-pop .qs-all";
  function quickMarks() {
    const inp = $("#qs-input"), rows = $$(QS_ROWS);
    rows.forEach((b, k) => {
      b.classList.toggle("on", k === QS.sel);
      b.setAttribute("role", "option"); b.id = `qs-o${k}`; b.tabIndex = -1; b.setAttribute("aria-selected", String(k === QS.sel));
    });
    $$("#qs-pop > :not(.sr-hit):not(.qs-all)").forEach((x) => { if (!x.querySelector(".sr-hit, .qs-fix, .qs-all")) x.setAttribute("role", "none"); else x.setAttribute("role", "group"); });
    if (inp) { if (rows[QS.sel]) inp.setAttribute("aria-activedescendant", rows[QS.sel].id); else inp.removeAttribute("aria-activedescendant"); }
  }
  function quickAllClear() { QS.q = ""; QS.res = null; QS.sel = -1; const inp = $("#qs-input"); if (inp) { inp.value = ""; inp.blur(); } renderQuick(); }
  function quickAll(q) {        // the Search page with this query
    const v = (q || QS.q).trim();
    rememberSearch(v);
    quickAllClear();
    S.search = { ...S.search, q: v, course: "", kind: "" };
    if (S.view.name === "library") renderView(); else go({ name: "library" });
    runSearch(v, true);
    const box = $("#search-q"); if (box) { box.focus(); box.setSelectionRange(v.length, v.length); }
  }
  function quickKey(e) {
    const rows = $$(QS_ROWS);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!rows.length) return;
      QS.sel = e.key === "ArrowDown" ? Math.min(rows.length - 1, QS.sel + 1) : Math.max(-1, QS.sel - 1);
      quickMarks();
      if (rows[QS.sel]) rows[QS.sel].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (rows[QS.sel]) rows[QS.sel].click(); else if (QS.q.trim().length >= 2) quickAll();
    } else if (e.key === "Escape") {
      e.preventDefault(); e.stopPropagation();
      if (QS.q) { e.target.value = ""; runQuick(""); } else e.target.blur();
    }
  }

  // ---- settings
  // Settings' sections (settings.js draws them, one at a time; St.settingsGo finds a row's): every setting has a
  // place, the rarer ones under each section's Advanced
  function settingsSections() {
    const s = S.settings, sys = S.system, p = S.profile || {};
    // hours per lecture on a processor. Not on a Mac: it never points to Small there (its GPU transcribes; "Processor
    // only" says what it costs in the row below)
    const slowHere = (id) => sys.gpu && !sys.gpu.mac && !gpuUsed(sys.gpu) && id !== "small";
    const small = ((sys.presets || []).find((x) => x.id === "small") || { label: "Small" }).label;   // its name as its card shows it
    const fast = (sys.presets || []).find((x) => x.id === "large-v3-turbo");
    // Medium picked where a graphics card (or a Mac's GPU) transcribes: its text says plainly that Fast & accurate is
    // better here
    const better = (id) => id === "medium" && id === s.model && !!fast && !!sys.gpu && gpuUsed(sys.gpu);
    const presets = (sys.presets || []).map((x) => `<button class="preset ${x.id === s.model ? "on" : ""}" data-act="set" data-key="model" data-val="${x.id}" aria-pressed="${x.id === s.model}">
      <div class="n">${esc(x.label)} <span class="sz">${x.size_mb >= 1024 ? `${t.num(x.size_mb / 1024, 1, false)} GB` : `${t.num(x.size_mb, 0, false)} MB`}</span></div><div class="d">${better(x.id) ? t.html("On this PC {model} is quicker and better.", { model: fast.label }) : esc(x.description)}</div>
      ${x.downloaded ? `<div class="d ok-txt">${I("check", "xs")} ${t("on this PC")}</div>` : `<div class="d">${I("download", "xs")} ${t("Downloads on first use")}</div>`}
      ${slowHere(x.id) ? `<div class="d warn-txt">${I("alert", "xs")} ${t.html("Very slow on this PC (no NVIDIA graphics card in use): {model} is the one for it.", { model: small })}</div>` : ""}</button>`).join("");
    const g = sys.gpu;
    const row = (title, d, ctl) => `<div class="set-row"><div class="txt"><div class="t">${title}</div><div class="d">${d}</div></div>${ctl}</div>`;
    const sw = (key, label) => `<input type="checkbox" class="switch" data-act="set-bool" data-key="${key}" ${s[key] ? "checked" : ""} aria-label="${esc(label)}">`;
    const rb = (group) => (Studia.resetBtn ? Studia.resetBtn(group) : "");       // "Back to the defaults" (settings.js)
    const profs = S.profiles.length ? S.profiles : [{ id: "main", main: true, active: true, has_login: true, ...p }];
    const P = Studia.settingsParts || {}, part = (k) => (P[k] ? P[k]() : "");
    const profiles = `<div id="set-profiles">${profs.map((x) => `<div class="set-row prof-row"><div class="avatar">${esc(initials(x.name || x.username))}</div>
          <div class="txt"><div class="t">${esc(x.name || x.username || t("New profile"))} ${x.active ? `<span class="pill">${t("This profile")}</span>` : ""}</div>
            <div class="d">${esc([x.student_number, x.username].filter(Boolean).join(" · ") || t("Not signed in yet"))}${x.active ? ` · ${t("password stored encrypted on this PC")}` : x.has_login ? "" : ` · ${t("signed out")}`}</div></div>
          <div class="prof-acts">${x.active ? `<button class="btn danger sm" data-act="signout">${I("logout", "sm")} ${t("Sign out")}</button>`
            : `<button class="btn sm" data-act="profile-switch" data-id="${esc(x.id)}">${t("Switch")}</button>${x.main ? "" : `<button class="btn ghost icon sm" data-act="profile-remove" data-id="${esc(x.id)}" title="${t("Remove this profile from this PC")}">${I("x", "sm")}</button>`}`}</div></div>`).join("")}
        ${row(t("Add another account"), t("A second IEULearn account, with its own courses and notes."),
          `<button class="btn sm" data-act="profile-add">${I("plus", "sm")} ${t("Add account")}</button>`)}</div>`;
    // the theme: a small window drawn in each look (themecards.css), a course's cover in it; As Windows shows both
    const cv = (S.courses || [])[0] || { code: "MATH 240", display_name: "Probability" }, th = s.theme || "system";
    const win = (k) => `<span class="th-win ${k}"><i></i><span class="tone"${window.Covers ? window.Covers.tone(cv) : ""}>${window.Covers ? window.Covers.art(cv, true) : ""}</span><b></b><b></b><b></b></span>`;
    const themes = `<div class="th-cards" role="radiogroup" aria-label="${esc(t("Theme"))}">${[["light", t.c("theme", "Light")], ["dark", t.c("theme", "Dark")], ["system", window.LS_MAC || window.LS_LINUX ? t.c("theme", "As the system") : t.c("theme", "As Windows")]].map(([v, l]) => `<button class="th-card ${th === v ? "on" : ""}" data-act="set" data-key="theme" data-val="${v}" role="radio" aria-checked="${th === v}" tabindex="${th === v ? 0 : -1}">
          ${v === "system" ? `<span class="th-both">${win("light")}${win("dark")}</span>` : win(v)}<span class="th-name">${l}<span class="th-radio">${I("check", "sm")}</span></span></button>`).join("")}</div>`;
    const look = `<div id="set-look">${themes}${row(t.lang() === "en" ? "Language" : `${t("Language")} · Language`, "", langSeg())}
        ${row(t("Reading text"), t("Transcripts, notes and chat."), `<div class="seg">${TEXT_SIZES().map(([v, l]) => `<button class="${+(s.text_size || 100) === v ? "on" : ""}" data-act="set-size" data-val="${v}">${l}</button>`).join("")}</div>`)}</div>`;
    const tx = `<div id="set-tx"><div class="set-lead">${t("Speech model: faster or more accurate.")}</div>
        <div class="presets">${presets || `<div class="skel" style="height:70px"></div>`}</div>
        ${row(t("Transcribe with"), !g ? t("Checking…")
            // a Mac: its GPU, else said plainly (api._system_info: gpu.mac, gpu.metal_missing; never Small)
            : g.mac && s.device === "cpu" ? `<span class="warn-txt">${I("alert", "xs")} ${t("Processor only, as chosen here: your Mac's graphics processor is not used, so a lecture can take hours. Choose Automatic to use it.")}</span>`
            : g.mac && g.metal_missing ? `<span class="warn-txt">${I("alert", "xs")} ${t("IEUStudia can't reach your Mac's graphics processor (Metal), so lectures can't be transcribed quickly. Updating macOS or installing IEUStudia again usually fixes this.")}</span>`
            : s.device === "cpu" && g.available ? t.html("Processor only, as chosen here: your {name} is not used.", { name: g.name || t("NVIDIA graphics card") })
            : gpuUsed(g) && g.apple ? t("Your Mac's graphics processor (Apple silicon)")
            : gpuUsed(g) ? t.html("Your NVIDIA graphics card: {name} ({mb} MB)", { name: g.name, mb: g.vram_mb })
            : g.available && g.old ? t.html("Your {name} is too old a graphics card for the speech recognition (it needs a GeForce GTX 10 series or newer): the processor transcribes, slower.", { name: g.name || t("NVIDIA graphics card") })
            : g.available && g.failed ? t.html("Your {name} couldn't run the speech model when IEUStudia tried it, so the processor transcribes, slower. After an NVIDIA driver update the card is tried again; to try it now, choose Graphics card here.", { name: g.name || t("NVIDIA graphics card") })
            // (5.1: with its download button here, not "About → Run setup again", the whole setup for one download)
            : gpuFits(g) && !g.libraries ? `${t.html("Your {name} needs a one-time download from NVIDIA before it can transcribe. Until then the processor does it, more slowly.", { name: g.name || t("NVIDIA graphics card") })}${Studia.gpuDownloadButton ? `<div class="set-gpu-dl">${Studia.gpuDownloadButton()}</div>` : ""}`
            : g.available ? t.html("Your {name} can't transcribe (too little graphics memory or an old driver): the processor does it, slower.", { name: g.name || t("NVIDIA graphics card") })
            : t("No NVIDIA graphics card found: the processor transcribes (slower)."),
          `<select class="input" style="width:170px" data-act="set-sel" data-key="device">${["auto", "cuda", "cpu"].map((v) => `<option value="${v}" ${s.device === v ? "selected" : ""}>${{ auto: t("Automatic"), cuda: t("Graphics card"), cpu: t("Processor only") }[v]}</option>`).join("")}</select>`)}
        ${row(t("Capture slides"), t("Slides and board beside the transcript. About a minute more per lecture."), sw("capture_slides", t("Capture slides")))}</div>`;
    const txMore = `${row(t("Languages"), t("Each passage in the language spoken, Turkish ones marked [TR]."), `<span class="set-val">${t("English + Turkish")}</span>`)}
        ${row(t("Hide very short recordings"), t("Shorter recordings are greyed out."), `<select class="input" style="width:110px" data-act="set-sel" data-key="min_duration_s" aria-label="${esc(t("Hide very short recordings"))}">${[30, 60, 120, 300].map((v) => `<option value="${v}" ${+s.min_duration_s === v ? "selected" : ""}>${v < 60 ? t("{n} s", { n: v }) : t("{m} min", { m: v / 60 })}</option>`).join("")}</select>`)}`;
    const files = `<div id="set-files">${row(t("Save transcripts and notes in"), `<span class="path">${esc(s.output_dir)}</span>`, `<div style="display:flex;gap:6px"><button class="btn sm" data-act="pick-folder">${t("Change…")}</button><button class="btn ghost sm" data-act="open-output" title="${esc(t("Open IEUStudia folder"))}" aria-label="${esc(t("Open IEUStudia folder"))}">${I("folder-open", "sm")}</button></div>`)}</div>`;
    const filesMore = `${row(t("Subtitles (.srt)"), t("Also write a subtitle file per recording."), sw("write_srt", t("Subtitles (.srt)")))}
        ${row(t("Keep downloaded audio"), t("About 40 MB per hour of lecture."), sw("keep_audio", t("Keep downloaded audio")))}${part("removable")}`;
    const lv = (x) => (Studia.aiLevelsHTML ? Studia.aiLevelsHTML(sys, s, x) : "");
    return [
      { id: "sec-general", icon: "settings", label: t("General"), main: part("background") + row(t("Ask before closing"), t("When you close it during a transcription or an AI task."), sw("ask_before_closing", t("Ask before closing"))),
        adv: Studia.checkEveryRow ? Studia.checkEveryRow() : "", reset: rb("general") },
      { id: "sec-look", icon: "eye", label: t("Appearance"), main: look, reset: rb("appearance") },
      { id: "sec-tx", icon: "wave", label: t("Lectures"), main: tx, adv: txMore, reset: rb("transcription") },
      { id: "sec-ai", icon: "ai", label: t("AI"), main: `<div id="set-ai">${Studia.settingsAI ? Studia.settingsAI() : ""}${lv("main")}</div>`,
        adv: lv("adv") + (Studia.docLangRow ? Studia.docLangRow() : "") + aiUseHTML(row), reset: rb("ai") },
      ...(Studia.memorySection ? [Studia.memorySection()] : []),       // (the chat's memory of the student: memory.js)
      { id: "sec-study", icon: "target", label: t("Study"), main: Studia.practiceRows ? Studia.practiceRows() : "", adv: Studia.ytCard ? Studia.ytCard() : "", reset: rb("practice") },
      { id: "sec-notify", icon: "clock", label: t("Reminders"), main: part("notify"), reset: rb("notifications") },
      { id: "sec-files", icon: "folder-open", label: t("Files and storage"), main: files + part("storage"), adv: filesMore, reset: rb("files") },
      { id: "sec-account", icon: "user", label: t("Account"), main: profiles },
      { id: "sec-about", icon: "info", label: t("About"), main: part("about"), adv: part("aboutMore") + (Studia.svcCard ? Studia.svcCard() : "") },
    ].filter((x) => x.main || x.adv);
  }
  function settingsHTML() { return Studia.settingsFrame ? Studia.settingsFrame(settingsSections()) : ""; }
  // Settings → AI → Advanced: the AI's tokens on this PC, shown when asked (aiuse.py; nothing leaves the PC)
  function aiUseHTML(row = (title, d, ctl) => `<div class="set-row"><div class="txt"><div class="t">${title}</div><div class="d">${d}</div></div>${ctl}</div>`) {
    const u = S.aiUse, AIS = { claude: "Claude", chatgpt: "ChatGPT", codex: "Codex", local: t("Offline AI") };
    const cell = (x) => (x && (x.read || x.wrote) ? `<span title="${esc(tokLine(x))}">${t("{read} read · {wrote} written", { read: fmtK(x.read), wrote: fmtK(x.wrote) })}</span>` : `<span class="dim">–</span>`);
    const by = (x) => Object.entries((x && x.by) || {}).map(([k, v]) => `${esc(AIS[k] || k)}: ${t("{read} read · {wrote} written", { read: fmtK(v.read), wrote: fmtK(v.wrote) })}`).join(" · ");
    const box = !u ? "" : u.error ? `<div class="d warn-txt">${esc(u.error)}</div>`
      : `<div class="ai-use">${[[t("Today"), u.today], [t("Last 7 days"), u.week], [t("Last 30 days"), u.month],
          [u.since ? t("Since {date}", { date: shortDate(u.since) }) : t("All"), u.all]].map(([l, x]) => `<div class="ai-use-row" title="${esc(by(x))}"><span>${l}</span>${cell(x)}</div>`).join("")}
        <div class="ai-use-row" title="${esc(t("Every chat's answers and their reading, also from before this count began"))}"><span>${t("All your chats")}</span>${cell(u.chats)}</div>
        <div class="d">${t("Tokens are the small pieces of text AI plans count, a word or part of a word each. Text read again from earlier in a chat counts much less.")}</div></div>`;
    return `<div id="set-aiuse">${row(t("AI use on this PC"), t("How much the AI read and wrote, in tokens."),
      `<button class="btn sm" data-act="ai-use-show">${u ? t("Refresh") : t("Show")}</button>`)}${box}</div>`;
  }

  const TEXT_SIZES = () => [[90, t("Smaller")], [100, t("Normal")], [115, t("Larger")], [130, t("Largest")]];   // a function: labels in the current language
  // "" follows Windows; the names of the languages are in their own language
  const sysLang = (name) => (window.LS_MAC || window.LS_LINUX ? t("As the system ({name})", { name }) : t("As Windows ({name})", { name }));     // (Windows only says Windows)
  const langSeg = () => `<div class="seg">${[["", sysLang(t.windows() === "tr" ? "Türkçe" : "English")], ["en", "English"], ["tr", "Türkçe"]]
    .map(([v, l]) => `<button class="${t.setting() === v ? "on" : ""}" data-act="set-lang" data-val="${v}">${esc(l)}</button>`).join("")}</div>`;
  Studia.langSeg = langSeg;

  // ---- chat with Claude
  const MODELS = () => [["haiku", "Haiku", t("lightest")], ["sonnet", "Sonnet", t("recommended")], ["opus", "Opus", t("best, uses the most")]];
  const aiName = () => ((S.system.ai || {}).label || t("AI"));          // ChatGPT, Claude or Offline model
  // a noun phrase that sentences take as {plan} (the Turkish ones keep it in the nominative)
  const aiPlan = () => ({ chatgpt: t("your own ChatGPT plan"), claude: t("your own Claude plan"), codex: t("your own ChatGPT plan"), local: t("the offline model on this PC") }[(S.system.ai || {}).provider] || t("the AI you chose"));
  const aiHint = () => { const ai = S.system.ai || {};   // why an AI button is greyed out
    return ai.provider === "local" ? t("Download the offline model in Settings → AI to use this")
      : ai.label ? t("Connect {ai} in Settings → AI to use this", { ai: ai.label }) : t("Turn on AI in Settings → AI to use this"); };
  // An AI button while the AI it needs isn't set up looks greyed out, but a click says why and offers Settings → AI (a
  // disabled one said it only on hover). ``ok``: it can be used now; ``plans``: it needs ChatGPT or Claude (the offline
  // model is too small for it). Anything else that keeps it from working disables it, as before.
  function aiBtn(ok, plans) {
    if (ok) return "";
    const ai = S.system.ai || {};
    return !ai.available || (plans && ai.can_plans === false) ? `aria-disabled="true" data-ai-off="${plans ? "plans" : "any"}"` : "disabled";
  }
  // a button that can't be used now for another reason than the AI, which nothing on the page shows: greyed out the
  // same way, and a click says ``why`` (a disabled one said it only in its tooltip, or not at all)
  const whyOff = (why) => (why ? `aria-disabled="true" data-why="${esc(why)}"` : "");
  async function aiOffAsk(plans) {
    const ai = S.system.ai || {};
    const text = plans && ai.available ? t("This needs ChatGPT or Claude; the offline model is too small.")
      : ai.provider === "local" ? t("The offline model isn't downloaded yet.")
      : ai.label && ai.provider && ai.provider !== "none" ? t("{ai} isn't connected yet.", { ai: ai.label })
      : t("AI is off. Choose ChatGPT, Claude or the offline model.");
    if (!(await Studia.ask({ title: t("AI isn't set up yet"), text, ok: t("Set up AI"), cancel: t("Not now") }))) return;
    Studia.settingsGo("set-ai");
  }
  // ChatGPT ("Continue with ChatGPT" or the Codex CLI) has no model names to pick from, only how much it reasons (effort.js)
  const isChatGPT = (ai) => ["chatgpt", "codex"].includes((ai || S.system.ai || {}).provider);
  const gpuUsed = (g) => !!g && !!g.available && !!g.libraries && S.settings.device !== "cpu"     // does the graphics card transcribe?
    && (S.settings.device === "cuda" || !(g.old || g.failed));    // (too old, or it failed with this driver: Automatic skips it)
  const gpuFits = (g) => !!g && g.available && (g.fits != null ? g.fits : (g.vram_mb || 0) >= 3500);   // what the setup asks of a card
  // ---- how long transcribing takes on this PC (5.3): every Transcribe button says it before the click. The app's own
  // speeds (catchup.SPEED, sent as get_bootstrap's tx_speed; setup says them per lecture hour) for the speech model and
  // what transcribes (the NVIDIA card in use, else the processor), as a range: two thirds of that time to twice it
  // (Small on a processor: 20 minutes to an hour per lecture hour, as hardware.py says it). None on a Mac (setup gives
  // no time there until real Macs are measured: catchup.SPEED's Mac speeds are a guess), nor before the PC's facts are
  // in (api._system_info)
  function txTime(audio_s) {
    const sp = (S.boot || {}).tx_speed, g = S.system.gpu;
    if (!sp || !g || g.mac || !(audio_s > 0)) return null;
    const x = (sp[gpuUsed(g) ? "gpu" : "cpu"] || {})[S.settings.model];
    return x > 0 ? [(audio_s / x) * 2 / 3, (audio_s / x) * 2] : null;
  }
  // that range in words, rounded as an estimate is: "2–5 min", "20–60 min", "40 min–2 h", "1.5–4 h" ("" unknown)
  const txSpan = (audio_s) => workSpan(txTime(audio_s));
  // (Get lectures ready's own estimate, catchup.summary's work_s, said as the same range: catchup.js)
  const txWorkSpan = (work_s) => (work_s > 0 ? workSpan([work_s * 2 / 3, work_s * 2]) : "");
  function workSpan(r) {
    if (!r) return "";
    const m = (s) => (s < 600 ? Math.max(1, Math.round(s / 60)) : Math.round(s / 300) * 5), h = (s) => Math.max(0.5, Math.round(s / 1800) / 2);
    const hs = (x) => t.num(x, x % 1 ? 1 : 0), a = m(r[0]), b = m(r[1]);
    if (b < 60) return a === b ? t("{m} min", { m: a }) : t("{a}–{b} min", { a, b });
    if (a < 60) return t("{m} min–{h} h", { m: a, h: hs(h(r[1])) });
    return h(r[0]) === h(r[1]) ? t("{h} h", { h: hs(h(r[0])) }) : t("{a}–{b} h", { a: hs(h(r[0])), b: hs(h(r[1])) });
  }
  const txAbout = (audio_s) => { const s = txSpan(audio_s); return s ? t("About {time} on this PC", { time: s }) : ""; };
  // (5.3) the same line as markup for a narrow place: the time stays whole on its line ("2–5 dk" never split
  // from its unit when the line wraps: txvoice.css .tx-keep)
  const txAboutHTML = (audio_s) => { const s = txSpan(audio_s); return s ? keepWhole(txAbout(audio_s), [s]) : ""; };
  // a text as markup, each of ``keep`` (the first time it is in it) whole on its line: a time in a dialog's text too
  // (5.3.1: ask's ``keep``, the many class days' questions: St.txSpan)
  const keepWhole = (text, keep) => (keep || []).filter(Boolean)
    .reduce((h, k) => h.replace(esc(k), () => `<span class="tx-keep">${esc(k)}</span>`), esc(text));
  // inside a Transcribe button, after its words, as a quieter part of its own (txvoice.css), and its title (" title=…",
  // with what the button said there before)
  const txTag = (audio_s) => { const s = txSpan(audio_s); return s ? `<span class="tx-est">${esc(s)}</span>` : ""; };
  const txTitle = (audio_s, also = "") => { const s = [also, txAbout(audio_s)].filter(Boolean).join(" · "); return s ? ` title="${esc(s)}"` : ""; };
  // what "Transcribe N class days on this PC?" says under it: how long here, else that it can take hours
  const txHours = (audio_s) => { const s = txSpan(audio_s); return s ? t("About {time} on this PC, one lecture after another.", { time: s }) : t("Transcribed one after another on this PC; this can take hours."); };
  // the audio of a class day still to transcribe: its parts not done (your section's, where you follow yours; not
  // duplicates, hidden or too short ones, nor one with no speech), from the course list the page has (0: not known)
  function dayAudio(key) {
    const c = findCourse(String(key || "").split("|")[0]), d = c && (c.days || []).find((x) => x.day_key === key);
    if (!d) return 0;
    const mine = c.show_mode === "mine" && d.recordings.some((r) => r.mine === true);
    return d.recordings.filter((r) => !r.duplicate && !r.hidden && !r.too_short && !r.no_sound && r.status !== "done" && !(mine && r.mine === false))
      .reduce((n, r) => n + (r.duration_s || 0), 0);
  }
  const daysAudio = (keys) => (keys || []).reduce((n, k) => n + dayAudio(k), 0);
  const recsAudio = (ids) => { const want = new Set(ids); return S.courses.flatMap((c) => c.days || []).flatMap((d) => d.recordings).filter((r) => want.has(r.id)).reduce((n, r) => n + (r.duration_s || 0), 0); };
  const modelsFor = () => (isChatGPT() ? [] : MODELS());
  const dec = (x, digits) => t.num(+x.toFixed(digits), digits);    // rounded as toFixed rounds, written the language's way: 11.4 · 11,4
  const fmtK = (n) => (n >= 1000 ? t("{n}k", { n: dec(n / 1000, n >= 100000 ? 0 : 1) }) : t.num(Math.round(n || 0)));   // 31.2k · 31,2 bin
  // what the AI reads or writes, in pages (one: about 650 tokens): "1 page", "78 pages"
  const pagesOf = (n) => { const p = Math.max(1, Math.round((n || 0) / 650)); return t.n(p, "{n} page", "{n} pages", { n: t.num(p) }); };
  // the same size in pages with its exact tokens, for a hover text: "12 pages · ≈7,800 tokens"
  const pagesTok = (n) => `${pagesOf(n)} · ${t("≈{n} tokens", { n: t.num(Math.round(n || 0)) })}`;
  const shortDate = (iso) => t.date(iso, "short");      // Wed 14 Oct · 14 Eki Çar
  function resetAt(ts) {                                 // 14:05, or Wed 14:05 · Çar 14:05 on another day
    if (!ts) return "";
    const d = new Date(ts * 1000), hm = t.date(d, "time");
    return d.toDateString() === new Date().toDateString() ? hm : `${t.date(d, "weekday")} ${hm}`;
  }
  function limitsHTML() {
    if ((S.system.ai || {}).provider !== "claude") return "";       // only Claude Code reports them
    const L = S.limits || {};
    const one = (k, five) => {
      const w = L[k]; if (!w || w.used == null) return "";
      const p = Math.min(100, Math.round(w.used * 100)), pc = t.pct(p / 100);
      const tip = (five ? t("5-hour limit: {pct} used", { pct: pc }) : t("weekly limit: {pct} used", { pct: pc }))
        + (w.resets_at ? " · " + t("resets {when}", { when: resetAt(w.resets_at) }) : "");
      return `<span class="lim ${p >= 90 ? "hot" : p >= 70 ? "warm" : ""}" title="${esc(tip)}"><span class="lim-bar"><i style="width:${p}%"></i></span>${esc(five ? t("{pct} 5-hour", { pct: pc }) : t("{pct} weekly", { pct: pc }))}</span>`;
    };
    const parts = [one("five_hour", true), one("seven_day", false)].filter(Boolean);
    if (!parts.length) return "";
    const tip = L.at ? t("Your Claude subscription usage, as last reported by Claude Code, {when}", { when: rel(new Date(L.at * 1000).toISOString()) })
      : t("Your Claude subscription usage, as last reported by Claude Code");
    return `<span class="limits" title="${esc(tip)}">${I("zap", "sm")}${parts.join("")}</span>`;
  }
  // (5.1.0, the owner's yes to ux.md D6) how much an answer read and wrote shows under it only when it was heavy: it
  // read about 92 pages or more (a whole course, many lectures: the amount the new chat's dialog already calls "a lot
  // to read", effort.js BIG_CHAT) or wrote about 12 pages or more. Under every answer it was noise and a cost worry
  // each time; a chat's total stays in its ⋯ menu, all of them in Settings
  const HEAVY_READ = 60000, HEAVY_WROTE = 8000;          // tokens (a usual answer: a lecture or two read, a page written)
  const heavyAnswer = (u) => { const x = tokSplit(u || {}); return x.read >= HEAVY_READ || x.wrote >= HEAVY_WROTE; };
  function tokensText(u) {
    const read = (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0);
    if (!read && !u.output_tokens) return "";
    return t("≈{k} read · {out} written", { k: pagesOf(read), out: pagesOf(u.output_tokens || 0) });
  }
  // the exact tokens, for whoever wants them: an answer's (its hover text), a chat's (its ⋯ menu), all of them (Settings)
  const tokSplit = (u) => {
    const again = u.cache_read_input_tokens || 0;
    return { read: (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + again, again, wrote: u.output_tokens || 0 };
  };
  const tokLine = (x) => (x.again
    ? t("{read} tokens read ({again} of them again from earlier in the chat, which counts much less) · {wrote} tokens written", { read: t.num(x.read), again: t.num(x.again), wrote: t.num(x.wrote) })
    : t("{read} tokens read · {wrote} tokens written", { read: t.num(x.read), wrote: t.num(x.wrote) }));
  function chatTokens(c) {
    const tot = { read: 0, again: 0, wrote: 0 };
    for (const m of (c && c.messages) || []) {
      const u = m.usage || {};
      for (const x of [tokSplit(u), tokSplit((u.read && u.read.usage) || {})]) { tot.read += x.read; tot.again += x.again; tot.wrote += x.wrote; }
    }
    return tot;
  }

  const chatFilterHTML = () => ((S.chat.list || []).length >= 6 || S.chat.filter
    ? `<label class="list-filter">${I("search", "sm")}<input class="input sm" type="search" data-act="chat-filter" value="${esc(S.chat.filter || "")}" placeholder="${t("Find a chat")}" aria-label="${t("Find a chat")}" autocomplete="off" spellcheck="false"></label>` : "");
  function chatHTML() {
    return `<div class="chat-layout"><aside class="chat-list">
        <button class="btn sm block" data-act="chat-new" ${aiBtn((S.system.ai || {}).available)}>${I("plus", "sm")} ${t("New chat")}</button>
        <div id="chat-filter-slot">${chatFilterHTML()}</div>
        <div class="chat-items" id="chat-items">${chatItemsHTML()}</div></aside>
      <section class="chat-main" id="chat-main">${chatMainHTML()}</section>${Studia.chatSideHTML ? Studia.chatSideHTML() : ""}</div>`;
  }
  // the chats, or those whose title, course or first question has the words of the filter (as the search matches)
  function chatItemsHTML() {
    const all = S.chat.list, f = (S.chat.filter || "").trim();
    if (all == null) return `<div class="skel" style="height:46px;margin:8px 2px"></div><div class="skel" style="height:46px;margin:8px 2px"></div>`;
    if (!all.length) return `<div class="chat-none"></div>`;
    const about = (c) => [c.title, c.course_code, c.scope_label, c.first_question].filter(Boolean).join(" · ");
    const q = f.length >= 2 ? Match.query(f, all.map(about)) : null;
    const l = q ? all.filter((c) => q.match(about(c)).every) : all;
    if (!l.length) return `<div class="chat-none">${t.html("No chat has “{q}”.", { q: f })}</div>`;
    const title = (c) => { const m = q && q.match(c.title || ""); return m && m.marks.length ? Match.html(c.title, m.marks) : esc(c.title || t("New chat")); };
    // the whole title on hover, and cut with "…" in its own box (the row is a flex box: it was cut mid-letter)
    return l.map((c) => `<button class="chat-item ${S.chat.id === c.id && !S.chat.draft ? "on" : ""}" data-act="chat-open" data-id="${esc(c.id)}" title="${esc(c.title || t("New chat"))}">
      <span class="t">${c.running ? SPIN() : ""}<span class="tt">${title(c)}</span></span><span class="s">${c.course_code ? `<b>${esc(c.course_code)}</b> · ` : ""}${esc(c.scope_label)}</span>
      <span class="s">${esc(rel(c.updated_at))} · ${esc((S.system.ai || {}).provider === "local" ? aiName() : isChatGPT() && Studia.effortName ? Studia.effortName(c.effort) : levelLabel(c.model))}</span></button>`).join("");
  }
  function chatMainHTML() {
    const d = S.chat.draft, c = S.chat.data;
    // without the AI: what to do about it; a chat you had stays readable (only asking more needs the AI)
    const off = !(S.system.ai || {}).available, ai = S.system.ai || {};
    const [offTitle, offText, offBtn] = !off ? [] : ai.provider === "local" ? [t("The offline model isn't downloaded yet"), t("Download it to chat about your lectures on this PC. Everything else in IEUStudia works without it."), t("Download it")]
      : ai.label ? [t("{ai} isn't connected yet", { ai: ai.label }), t("Connect your {ai} plan to chat about your lectures. Everything else in IEUStudia works without it.", { ai: ai.label }), t("Connect {ai}", { ai: ai.label })]
      : [t("AI is off"), t("Pick ChatGPT (with your ChatGPT plan), Claude (your Claude Pro or Max plan) or the offline model to chat about your lectures. Everything else in IEUStudia works without it."), t("Turn on AI")];
    if (off && (d || !S.chat.id)) {
      return `<div class="chat-scroll">${emptyHTML("chat", offTitle, offText)}<div style="text-align:center"><button class="btn primary" data-act="setup-ai">${I("ai", "sm")} ${offBtn}</button></div></div>`;
    }
    // Ask: an empty chat at once (chatauto.js), with or without a course or a transcribed lecture (r4-chat: no dead end)
    if (!d && !S.chat.id && Studia.askNew) {
      setTimeout(() => { if (!S.chat.draft && !S.chat.id && chatOn()) Studia.askNew(); }, 0);
      return `<div class="chat-scroll"><div class="chat-msgs-inner">${skeleton()}</div></div>`;
    }
    // (a whole course's chat takes some seconds to open: its lectures and files are gathered again)
    if (!d && (!c || c.id !== S.chat.id)) return `<div class="chat-scroll"><div class="chat-msgs-inner"><div class="dim sm chat-opening">${SPIN()} ${t("Opening the chat…")}</div>${skeleton()}</div></div>`;
    if (off) {
      return `<header class="chat-head" id="chat-head">${chatHeadHTML()}</header>
        <div class="chat-scroll" id="chat-msgs"><div class="chat-msgs-inner" id="chat-msgs-inner">${chatMsgsHTML()}</div><div class="chat-jump" id="chat-jump"></div></div>
        <div class="composer composer-off">${I("info", "sm")}<span class="grow"><b>${esc(offTitle)}.</b> ${esc(t("You can read this chat; asking more needs the AI."))}</span>
          <button class="btn primary sm" data-act="setup-ai">${I("ai", "sm")} ${esc(offBtn)}</button></div>`;
    }
    return `<header class="chat-head" id="chat-head">${chatHeadHTML()}</header>
      <div class="chat-scroll" id="chat-msgs"><div class="chat-msgs-inner" id="chat-msgs-inner">${chatMsgsHTML()}</div><div class="chat-jump" id="chat-jump"></div></div>
      <form class="composer" data-form="chat">${Studia.readingLineHTML ? Studia.readingLineHTML() : ""}${Studia.chatFilesRowHTML ? Studia.chatFilesRowHTML() : ""}<div id="chat-quote">${chatQuoteHTML()}</div><div id="chat-queue">${Studia.chatQueueHTML ? Studia.chatQueueHTML() : ""}</div><div class="composer-inner">
        ${Studia.chatAttachBtn ? Studia.chatAttachBtn() : ""}<textarea id="chat-input" rows="1" placeholder="${esc(composerPlaceholder())}">${esc(S.chat.input)}</textarea>
        ${Studia.chatModelBtn ? Studia.chatModelBtn() : ""}${Studia.effortChip ? Studia.effortChip() : ""}
        ${Studia.micBtn ? Studia.micBtn() : ""}<span id="composer-btn">${composerBtnHTML()}</span></div>
        <div class="composer-note">${t.html("Uses {plan}", { plan: aiPlan() })}</div></form>`;
  }
  function chatHeadHTML() {
    const d = S.chat.draft, c = S.chat.data, x = d || c;
    // title, course and menu; what the chat reads is one line above the box, the model in the box (chatauto.js)
    const name = d || !c.title ? t("New chat") : c.title;
    // (a Teach me this chat has no line with Change above its box: "What this chat sees" opens its pages and minutes)
    const teach = x.focus === "teach" ? `<span class="pill processing" title="${esc(t("It reads only the pages and lecture minutes the words you picked point to"))}">${I("ai", "sm")}${t("Teach me this")}</span>${Studia.chatSideBtn ? Studia.chatSideBtn() : ""}` : "";
    // (a chat's own Make, filled from what it knows, and what was made in it: chatactions.js, r4-chat)
    return `<div class="ch-top"><div class="ch-title"><h2 title="${esc(name)}">${esc(name)}</h2>${d ? "" : `<button class="btn ghost icon sm" data-act="chat-rename" title="${esc(t("Rename"))}">${I("pencil", "sm")}</button>`}</div>
        ${x.course_code ? `<span class="pill code">${esc(x.course_code)}</span>` : ""}${teach}<span class="spacer"></span>${limitsHTML()}
        ${d ? "" : `${Studia.chatMakeBtn ? Studia.chatMakeBtn(c) : ""}${Studia.exportBtn ? Studia.exportBtn("chat", c.id, true, !c.messages.length) : ""}<button class="btn ghost icon sm" data-act="chat-menu" title="${esc(t("More"))}">${I("more")}</button>`}</div>
        ${d || !Studia.chatMadeStrip ? "" : Studia.chatMadeStrip(c)}`;
  }
  function chatMsgsHTML() {
    const c = S.chat.data, d = S.chat.draft;
    const msgs = d ? [] : c.messages;
    if (!msgs.length && d && d.auto && Studia.autoEmptyHTML) return Studia.autoEmptyHTML();   // the starters (chatauto.js)
    if (!msgs.length) return "";
    // (what was made in the Make window from this chat, under the message it came after: chatactions.js, r4-chat)
    return msgs.map((m) => chatMsgHTML(m) + (Studia.chatMadeAfter ? Studia.chatMadeAfter(c, m.seq) : "")).join("");
  }
  function chatMsgHTML(m) { drawingMsg++; try { return msgHTML(m); } finally { drawingMsg--; } }
  function msgHTML(m) {
    const c = S.chat.data, isLast = !!c && c.messages.length > 0 && c.messages[c.messages.length - 1].seq === m.seq;
    if (m.role === "user") {        // the files added with it above its text, what went with it under it (chatfiles.js)
      const sent = Studia.chatSentHTML ? Studia.chatSentHTML(m) : { top: "", foot: "" };
      // its text drawn as the answers are (Markdown and formulas, escaped): a question made of pieces copied from an
      // answer keeps their formatting, and an "Ask about this" quote shows above the question's words
      // (user: its indentation, its empty lines and words like __init__ as typed; the bubble keeps white-space: pre-wrap)
      // Edited (chatedit.js): a box with its words in its place; else its pencil beside it
      const box = Studia.chatEditBox ? Studia.chatEditBox(m) : "";
      if (box) return `<div class="msg user ce-on" data-seq="${m.seq}">${sent.top}${box}</div>`;
      const pen = Studia.chatEditBtn ? Studia.chatEditBtn(m) : "", bubble = `<div class="bubble md">${mdToHtml(m.text, { cites: true, files: true, user: true })}</div>`;
      return `<div class="msg user" data-seq="${m.seq}">${sent.top}${pen ? `<div class="ce-line">${pen}${bubble}</div>` : bubble}${sent.foot}</div>`;
    }
    const u = m.usage || {}, streaming = m.status === "streaming", tok = heavyAnswer(u) ? tokensText(u) : "";
    const acts = Studia.actionCards ? Studia.actionCards(m.text, m.seq, streaming, m) : { text: m.text, html: "" };   // buttons the AI suggested, a quiz
    const reading = Studia.chatReadingHTML ? Studia.chatReadingHTML(m) : { body: "", foot: "" };   // "Read everything" (chatfiles.js)
    // before its words come: the reading's progress, else what the AI does now (sending, thinking: waits.js)
    const waiting = streaming && !acts.text && !reading.body && m.wait && Studia.waitHTML ? Studia.waitHTML(m.wait) : "";
    const body = acts.text || acts.html ? (acts.text ? mdToHtml(acts.text, { cites: true, files: true, streaming, draw: true, days: u.days }) : "") + acts.html : reading.body || waiting || (streaming ? `<div class="typing"><i></i><i></i><i></i></div>` : "");
    const notes = Studia.chatNotices ? Studia.chatNotices(m, isLast) : {};    // the app's notices with this answer (notices.js)
    const line = streaming && m.text && m.wait && Studia.waitLine ? Studia.waitLine(m.wait) : "";
    const foot = streaming ? (waiting ? "" : line ? `<span class="dim">${SPIN()} ${line}</span>` : `<span class="dim">${SPIN()} ${(u.reading || {}).total && !m.text ? t.html("{ai} is reading your slides and files…", { ai: aiName() }) : t.html("{ai} is answering…", { ai: aiName() })}</span>`)
      : `${m.status === "stopped" ? stoppedHTML(m, isLast, acts, reading) : ""}${tok ? `<span class="tok" title="${esc(`${t("How much this answer read and wrote")}: ${tokLine(tokSplit(u))}`)}">${tok}</span>` : ""}${reading.foot}${m.text && !acts.noCopy ? `<button class="btn ghost sm" data-act="chat-copy" data-seq="${m.seq}">${I("copy", "sm")} ${t("Copy")}</button>` : ""}`;
    const retry = isLast && (S.system.ai || {}).available !== false ? `<div style="margin-top:8px"><button class="btn sm" data-act="chat-retry" data-seq="${m.seq}">${I("retry", "sm")} ${t("Try again")}</button></div>` : "";
    const err = m.status === "error" ? notes.error || `<div class="callout error">${I("alert-circle")}<div>${esc(u.error || t("{ai} could not answer.", { ai: aiName() }))}${retry}</div></div>` : "";
    return `<div class="msg ai" data-seq="${m.seq}"><div class="ai-av">${I("ai")}</div><div class="ai-body">${notes.before || ""}${body ? `<div class="md">${body}</div>` : ""}${err}<div class="msg-foot">${foot}</div>${Studia.chatOfferHTML ? Studia.chatOfferHTML(m) : ""}</div></div>`;
  }
  // an answer stopped with Stop (5.3): what it wrote stays above "Stopped". Under the chat's last one, Continue (it
  // goes on from where it stopped: the AI is told where that was, chat.py), or, when it had written nothing yet, Try
  // again (its question asked again in its place). A quiz has its own line and Try again (chatactions.js: never
  // "Nothing was written yet" under "Writing your quiz…", and no "Stopped" under its line, which says so already:
  // stopSaid); a reading stopped says so. Continue and Try again are the next step: a normal button, never faded
  // (.ch-next, styles.css), not the faint ghost of Copy.
  function stoppedHTML(m, isLast, acts, reading) {
    if (acts.stopSaid) return "";
    const empty = !(m.text || "").trim(), can = isLast && !acts.noCopy && (S.system.ai || {}).available !== false;
    const btn = !can ? "" : empty ? `<button class="btn sm ch-next" data-act="chat-retry" data-seq="${m.seq}">${I("retry", "sm")} ${t("Try again")}</button>`
      : `<button class="btn sm ch-next" data-act="chat-suggest" data-text="${esc(t("Go on from where you stopped."))}">${I("arrow-right", "sm")} ${t("Continue")}</button>`;
    return `<span class="pill">${t("Stopped")}</span>${empty && !reading.body && !acts.html ? `<span class="dim">${t("Nothing was written yet.")}</span>` : ""}${btn}`;
  }
  // the box's hint, and that "/" opens the commands (/quiz, /plan, /notes…: chatactions.js)
  function composerPlaceholder() {
    const c = S.chat.data, busy = !S.chat.draft && c && c.running && Studia.chatHold;     // (a queued message: chatqueue.js)
    return busy ? composerAsk() : t("{ask} (type / for more)", { ask: composerAsk() });
  }
  function composerAsk() {
    const d = S.chat.draft, c = S.chat.data;
    if (c && !d && c.running && Studia.chatHold) return t("Write your next message: it waits until this answer ends…");   // (chatqueue.js)
    if (c && !d && c.messages.length) return t("Ask a follow-up question…");
    // (it reads the whole course, asked from a lecture with that lecture first: chatauto.js; no course: anything)
    if (!(d || c || {}).course_id) return t("Ask anything…");
    return d && d.from && d.from.kind === "day" ? t("Ask anything about this lecture…") : t("Ask anything about this course…");
  }
  function composerBtnHTML() {
    const c = S.chat.data;
    if (!S.chat.draft && c && c.running) return `<button type="button" class="btn sm" data-act="chat-stop">${I("stop", "sm")} ${t("Stop")}</button>`;
    return `<button type="submit" class="btn grad sm" ${S.chat.sending ? "disabled" : ""}>${S.chat.sending ? SPIN() : I("arrow-right", "sm")} ${t("Send")}</button>`;
  }
  function renderComposerBtn() {
    const el = $("#composer-btn"); if (el) el.innerHTML = composerBtnHTML(); const ta = $("#chat-input"); if (ta) ta.placeholder = composerPlaceholder();
    if (Studia.chatQueueRender) Studia.chatQueueRender();      // (the waiting messages' Send or Steer follows it: chatqueue.js)
  }
  function renderChatHead() { const el = $("#chat-head"); if (el) el.innerHTML = chatHeadHTML(); if (Studia.readingRender) Studia.readingRender(); if (Studia.chatSideRender) Studia.chatSideRender(); renderPanelBar(); }
  // force: a question was just sent (or asked again): the view goes to the bottom and follows its answer
  function renderChatMsgs(force) { const el = $("#chat-msgs-inner"); if (el) { el.innerHTML = chatMsgsHTML(); measureChat(); if (force) { S.chat.follow = true; followedTo = null; } followChat(); } }
  function renderChatMsg(m) {
    const box = $("#chat-msgs"), node = box && box.querySelector(`.msg[data-seq="${m.seq}"]`);
    if (!node) return false;
    // (an answer with a drawing: changed in place around it, so its frame isn't loaded again with every word: chatdraw.js)
    const html = chatMsgHTML(m);
    if (!(Studia.drawKeep && Studia.drawKeep(node, html))) node.outerHTML = html;
    followChat();
    return true;
  }
  function renderChatMain() {
    const old = $("#chat-msgs"), keep = old ? old.scrollTop : null;
    const el = $("#chat-main"); if (el) el.innerHTML = chatMainHTML();
    if (Studia.chatSideRender) Studia.chatSideRender();       // "What this chat sees" (chatfiles.js)
    const it = $("#chat-items"); if (it) it.innerHTML = chatItemsHTML();
    const box = $("#chat-msgs");                               // (drawn again: where the student was, or the bottom)
    if (box && !S.chat.follow && keep != null) box.scrollTop = keep;
    followChat();
    watchChatSize();
    renderPanelBar();
  }

  // ---- Ask beside a page (r7-panel, chatpanel.js): the same chat (S.chat) in a panel at the window's right while
  // another page is open, so a lecture or a plan stays in sight. One chat is on screen at a time, the Ask page's or
  // the panel's: #chat-main and the ids in it exist once, and whatever draws the chat draws the one shown (chatOn).
  // The panel is outside #view, so going from page to page leaves it as it is: the box's words, where it is
  // scrolled, an answer being written. Its setting (open, its width) is kept with the others (config.py)
  function panelOn() { return S.mode === "app" && !!S.settings.chat_panel && S.view.name !== "chat" && !!$("#chat-panel"); }
  function chatOn() { return S.view.name === "chat" || panelOn(); }
  function renderPanel() {
    const host = $("#chat-panel"); if (!host) return;
    const on = panelOn(), P = Studia.chatPanel;
    panelClass(on);
    if (!on) {
      if (host.innerHTML) host.innerHTML = "";        // (where it was scrolled: kept by go, saveChatScroll)
      host.hidden = true;
      return;
    }
    host.hidden = false;
    if (!$("#chat-main", host)) {
      host.innerHTML = `${P ? P.shell() : ""}<section class="chat-main" id="chat-main">${chatMainHTML()}</section>`;
      watchChatSize(); restoreChatScroll();
    }
    if (P) P.shown();
  }
  // (the body's class says the panel is shown: chatpanel.css; a page test's stand-in body may have no classList)
  function panelClass(on) { const cl = document.body && document.body.classList; if (cl && typeof cl.toggle === "function") cl.toggle("cp-on", !!on); }
  function renderPanelBar() { if (Studia.chatPanel && panelOn()) Studia.chatPanel.bar(); }

  // ---- an answer being written, as in ChatGPT and Claude: the view follows the new words only while it is at the
  // bottom (or a few pixels from it); scrolled up, it stays exactly where the student put it, and follows again once
  // they are back at the bottom. Whenever the view isn't at the bottom a round button with an arrow takes it there
  // (and follows again); while an answer is being written that button says so. Sending a question, and opening a
  // chat, go to the bottom.
  const NEAR_BOTTOM = 8;            // px
  const atBottom = (box) => box.scrollHeight - box.scrollTop - box.clientHeight <= NEAR_BOTTOM;
  const calm = () => !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  let gliding = 0;                  // the timer while the view glides down after the button (its scroll events don't count)
  // where following last put the view, in which chat: moved up from there since (a wheel over a drawing goes to its
  // frame, not to the page, so stopFollowing never hears it and its scroll event may come after the next words), the
  // student is reading, and the next words leave the view where it is
  let followedTo = null;
  // where a jump to a question or a found word put the view (chatnav.js): kept there while the answer grows, even at
  // the bottom, until the student scrolls; going: while it glides there, until it arrives (a long
  // glide takes over 0.8 s in Edge; the timer is for one that never does: the list got shorter meanwhile)
  const GLIDE_MAX_MS = 1500;
  let heldAt = null, heldOn = null, going = 0;          // (heldOn: below)
  const arrived = () => { clearTimeout(going); going = 0; };
  const letGo = () => { arrived(); heldAt = null; heldOn = null; };
  // what the held view shows at its top: that message and how far it is from the box's top. A message above it out of
  // sight that is laid out at last (styles.css: content-visibility; its guessed size gives way to its real one) moves
  // scrollTop, and the browser keeps the view where it was (scroll anchoring): that scroll is not the student's, and
  // the view stays held (5.0.1: it let go, and the next words could pull the view to the answer's end)
  function topMsg(box) {
    const list = box.querySelectorAll ? box.querySelectorAll(".msg[data-seq]") : [];
    if (!list.length || !box.getBoundingClientRect) return null;
    const y0 = box.getBoundingClientRect().top;
    let lo = 0, hi = list.length - 1;                   // (in order down the list: the first one whose bottom is in view)
    while (lo < hi) { const mid = (lo + hi) >> 1; if (list[mid].getBoundingClientRect().bottom > y0) hi = mid; else lo = mid + 1; }
    return { seq: list[lo].dataset.seq, y: list[lo].getBoundingClientRect().top - y0 };
  }
  function samePlace(box) {
    if (!heldOn) return false;
    const el = box.querySelector(`.msg[data-seq="${heldOn.seq}"]`);
    return !!el && Math.abs(el.getBoundingClientRect().top - box.getBoundingClientRect().top - heldOn.y) < 2;
  }
  function chatGo(top) {
    const box = $("#chat-msgs");
    if (!box) return;
    clearTimeout(gliding); gliding = 0; letGo();
    S.chat.follow = false; followedTo = null;
    heldAt = Math.max(0, Math.min(Math.round(top), box.scrollHeight - box.clientHeight));
    if (calm() || !box.scrollTo || Math.abs(heldAt - box.scrollTop) > 3 * box.clientHeight) { box.scrollTop = heldAt; heldOn = topMsg(box); }
    else {
      going = setTimeout(arrived, GLIDE_MAX_MS) || 0;
      box.scrollTo({ top: heldAt, behavior: "smooth" });
    }
    renderJump();
  }
  function followChat() {
    const box = $("#chat-msgs");
    if (S.chat.follow) letGo();
    if (box && S.chat.follow && !gliding) {
      const was = followedTo;
      if (was && was.box === box && was.id === S.chat.id && box.scrollTop < was.top - 4
          && box.scrollHeight - box.clientHeight >= was.top) S.chat.follow = false;     // (not a list that got shorter)
      else { box.scrollTop = box.scrollHeight; followedTo = { box, id: S.chat.id, top: box.scrollTop }; }
    }
    renderJump();
  }
  function jumpHTML(writing) {
    // (while writing: the words the answer's own line uses, and a name that says what pressing it does as well)
    const tip = esc(t("Jump to the latest message")), says = t("{ai} is answering…", { ai: aiName() });
    return writing ? `<button type="button" class="chat-jump-btn writing" data-act="chat-jump" title="${tip}" aria-label="${esc(says)} ${tip}"><span class="chat-dots" aria-hidden="true"><i></i><i></i><i></i></span><span>${esc(says)}</span>${I("arrow-down", "sm")}</button>`
      : `<button type="button" class="chat-jump-btn" data-act="chat-jump" title="${tip}" aria-label="${tip}">${I("arrow-down", "sm")}</button>`;
  }
  function renderJump() {
    const box = $("#chat-msgs"), el = $("#chat-jump");
    if (Studia.chatNav) Studia.chatNav.sync();          // the jump lines and the find bar (chatnav.js)
    if (!box || !el) return;
    const c = S.chat.data, writing = !S.chat.draft && !!c && c.id === S.chat.id && !!c.running;
    if (box.classList) box.classList.toggle("answering", writing);       // (no pencil on the questions meanwhile: chatedit.js)
    const state = atBottom(box) ? "" : writing ? "writing" : "down";
    if (el.dataset.state === state) return;             // (not drawn again under the pointer with every word)
    const focused = !!state && !!document.activeElement && document.activeElement.closest && document.activeElement.closest("#chat-jump") === el;
    el.dataset.state = state;
    el.innerHTML = state ? jumpHTML(state === "writing") : "";
    if (focused) { const b = el.querySelector("button"); if (b) b.focus({ preventScroll: true }); }
  }
  function jumpDown(el) {
    const box = $("#chat-msgs");
    if (!box) return;
    const keyboard = !!el && document.activeElement === el;
    S.chat.follow = true; followedTo = null;
    clearTimeout(gliding); gliding = 0;
    if (calm() || !box.scrollTo) box.scrollTop = box.scrollHeight;
    else {
      gliding = setTimeout(() => { gliding = 0; followChat(); }, 700) || 0;
      box.scrollTo({ top: box.scrollHeight, behavior: "smooth" });
    }
    renderJump();
    if (keyboard) { const ta = $("#chat-input"); if (ta) ta.focus({ preventScroll: true }); }    // (the button goes)
  }
  function onChatScroll(e) {
    const box = e.target;
    if (!box || box.id !== "chat-msgs") return;
    if (gliding) { if (atBottom(box)) { clearTimeout(gliding); gliding = 0; } }
    else if (heldAt != null && Math.abs(box.scrollTop - heldAt) < 2) { arrived(); heldOn = topMsg(box); }   // where the jump put it
    else if (heldAt != null && going) { /* on its way there */ }
    else if (heldAt != null && samePlace(box)) heldAt = box.scrollTop;   // the browser kept the view as sizes above changed
    else { letGo(); S.chat.follow = atBottom(box); }
    renderJump();
  }
  // the student scrolls up (the wheel, a finger, the keys): no longer following, before the next words could pull the
  // view down again (the scroll event comes a frame later). While a jump glides, down counts too: it lets go at once
  function stopFollowing(e) {
    const box = $("#chat-msgs"), on = e.target && e.target.closest ? e.target.closest("#chat-msgs") : null;
    if (!box || on !== box) return;
    if (going && (e.type === "wheel" ? !e.ctrlKey && e.deltaY : e.type !== "keydown" || /^(PageUp|PageDown|ArrowUp|ArrowDown|Home|End| )$/.test(e.key))) letGo();
    if (box.scrollTop <= 0) return;
    if (e.type === "wheel" && (e.ctrlKey || !(e.deltaY < 0))) return;          // (Ctrl and the wheel: zoom, no scroll)
    if (e.type === "keydown" && !/^(PageUp|ArrowUp|Home)$/.test(e.key)) return;
    clearTimeout(gliding); gliding = 0; letGo();
    S.chat.follow = false;
  }
  if (document.addEventListener) {
    document.addEventListener("scroll", onChatScroll, true);
    document.addEventListener("wheel", stopFollowing, { capture: true, passive: true });
    document.addEventListener("touchmove", stopFollowing, { capture: true, passive: true });
    document.addEventListener("keydown", stopFollowing, true);
  }
  // the list or its box changes size without a scroll (a picture or a font comes, the box above the question grows,
  // the side panel opens): still at the bottom when following
  let sizeWatch = null;
  function watchChatSize() {
    if (typeof ResizeObserver !== "function") return;
    if (!sizeWatch) sizeWatch = new ResizeObserver(() => { if (chatOn()) followChat(); });
    sizeWatch.disconnect();
    [$("#chat-msgs"), $("#chat-msgs-inner")].forEach((x) => { if (x && x.nodeType === 1) sizeWatch.observe(x); });
    measureChat();
  }
  // a list drawn anew that will not be shown at its end (a scroll put back, a jump to a found word): every message
  // laid out once (for a few frames), so each keeps its real size while it is out of sight afterwards (styles.css:
  // content-visibility); else the place lands where guessed sizes said. At its end (the usual case) the last messages
  // are always laid out, and the rest only when scrolled to (a long chat opens in 0.4 s rather than 4)
  function measureChat() {
    const box = $("#chat-msgs"); if (!box || !box.classList) return;
    if (S.chat.follow && S.chat.scroll == null && !(Studia.chatNav && Studia.chatNav.pending && Studia.chatNav.pending())) return;
    box.classList.add("cv-off");
    const raf = window.requestAnimationFrame || ((f) => setTimeout(f, 16));
    clearTimeout(measureChat.t);                      // (a few frames, and a moment: the sizes are taken at a frame)
    raf(() => raf(() => { measureChat.t = setTimeout(() => box.classList.remove("cv-off"), 300); }));
  }
  // the chat is off the screen (another page, no panel): nothing here holds its old list any more (5.0.1, measured: a
  // long chat's whole list, 260 000 nodes, stayed in memory behind the page through these two)
  function letChatGo() {
    followedTo = null;
    if (sizeWatch) sizeWatch.disconnect();
  }
  // (the panel's list is narrower than the Ask page's: at its bottom it comes back at the bottom, not at a pixel)
  function saveChatScroll() {
    if (!chatOn()) return;
    const box = $("#chat-msgs");
    // (at its end, on either: it comes back at its end, which also spares laying out a long chat whole: measureChat)
    S.chat.scroll = box && !atBottom(box) ? box.scrollTop : null;
  }
  function restoreChatScroll() {
    const box = $("#chat-msgs");
    if (box) box.scrollTop = S.chat.scroll != null ? S.chat.scroll : box.scrollHeight;
    S.chat.scroll = null; S.chat.follow = !box || atBottom(box); followedTo = null; letGo();
    renderJump();
  }

  // ---- "Ask about this" (teach.js's button under words picked in an answer): the words wait above the box as a quote
  // (their Markdown: math.js), and go with the question as a Markdown quote ("> …") above its words, which is how the
  // AI reads them and how the sent question shows them
  // Up to QUOTES_MAX of them wait together (the owner: picking another one keeps the first), each with its own ×; one
  // more says so and is not added. They go as one Markdown quote each, in the order picked.
  const QUOTES_MAX = 5;
  const quotesOf = (id) => { const q = S.chat.quotes[id]; return Array.isArray(q) ? q : q ? [q] : []; };
  const quoteList = () => (S.chat.id && !S.chat.draft ? quotesOf(S.chat.id) : []);
  const asQuote = (md) => String(md).split("\n").map((l) => (l.trim() ? `> ${l}` : ">")).join("\n");
  const quoteOf = () => quoteList().map(asQuote).join("\n\n");          // (all of them, as the question starts)
  function chatQuoteHTML() {
    const qs = quoteList();
    if (!qs.length) return "";
    const x = esc(t("Remove the quote"));
    return qs.map((q, i) => `<div class="chat-quote" role="group" aria-label="${esc(t("Quoted from the answer"))}">${I("quote", "sm")}<div class="cq-text md">${mdToHtml(q, { cites: true, files: true })}</div>
      <button type="button" class="btn ghost icon sm" data-act="chat-quote-x" data-i="${i}" title="${x}" aria-label="${x}">${I("x", "sm")}</button></div>`).join("");
  }
  function renderQuote() { const el = $("#chat-quote"); if (el) el.innerHTML = chatQuoteHTML(); followChat(); }
  Studia.chatCanAsk = () => chatOn() && !!S.chat.id && !S.chat.draft && !!S.chat.data && !!$("#chat-input");
  Studia.chatQuote = (md) => {
    md = String(md || "").trim();
    if (!md || !Studia.chatCanAsk()) return false;
    const qs = quotesOf(S.chat.id);
    if (!qs.includes(md)) {                          // (the same words picked twice: once)
      if (qs.length >= QUOTES_MAX) {
        toast(t("Up to {n} quotes go with one question. Remove one to add another.", { n: QUOTES_MAX }), "warning");
        return false;
      }
      S.chat.quotes[S.chat.id] = [...qs, md];
    }
    renderQuote();
    // the box takes the typing at once, the caret at its end (again a moment later: the button just pressed and the
    // picked words going can take the focus back)
    const into = () => { const ta = $("#chat-input"); if (ta && ta.focus && document.activeElement !== ta) { ta.focus(); if (ta.setSelectionRange) ta.setSelectionRange(ta.value.length, ta.value.length); } };
    into(); setTimeout(into, 0);
    return true;
  };
  function autosize(ta) { ta.style.height = "auto"; ta.style.height = Math.min(200, ta.scrollHeight + 2) + "px"; followChat(); }
  // (beside a page: only while the student is in the panel, never taken from the page: chatpanel.js mayFocus)
  function focusComposer() {
    setTimeout(() => {
      const ta = $("#chat-input"); if (!ta) return;
      if (S.view.name === "chat") { autosize(ta); if (!(Studia.chatNav && Studia.chatNav.typing())) ta.focus(); }
      else if (panelOn()) { autosize(ta); if (Studia.chatPanel && Studia.chatPanel.mayFocus()) ta.focus({ preventScroll: true }); }
    }, 30);
  }

  async function loadChats() {
    const r = await call("chat_list");
    if (!r.ok) return;
    S.chat.list = r.chats || [];
    if (r.limits && Object.keys(r.limits).length) S.limits = r.limits;
    // the open chat's name as saved: a chat begun with "/quiz 5" is named after its quiz once it is written
    const c = S.chat.data, row = c && S.chat.list.find((x) => x.id === c.id);
    if (row && row.title && row.title !== c.title) {
      c.title = row.title;
      if (chatOn() && S.chat.id === c.id && !S.chat.draft) renderChatHead();
    }
    const el = $("#chat-items"); if (el) el.innerHTML = chatItemsHTML();
    const slot = $("#chat-filter-slot"); if (slot && !slot.querySelector("input")) slot.innerHTML = chatFilterHTML();   // (many chats now)
  }
  Studia.inputs["chat-filter"] = (el) => { S.chat.filter = el.value; const it = $("#chat-items"); if (it) it.innerHTML = chatItemsHTML(); };
  async function openChat(id) {
    if (S.qpOpen) closePane();     // a chat in the sidebar
    if (id !== S.chat.id) { S.chat.scroll = null; S.chat.follow = true; }     // (another chat: not where the last one was)
    switchInput(id); S.chat.id = id; S.chat.draft = null;
    // (Ask open beside a page: the chat opens there, the page stays; else the Ask page opens with it)
    const side = panelOn();
    if (!side && (S.view.name !== "chat" || S.view.chatId !== id)) { S.view = { name: "chat", chatId: id }; renderSidebar(); renderTop(); }
    if (!$("#chat-main")) { if (side) renderPanel(); else renderView(); } else renderChatMain();
    const r = await call("chat_get", id);
    if (S.chat.id !== id) return;
    if (!r.ok) {
      toast(r.error, "error"); S.chat.id = null; S.chat.data = null;
      if (S.view.name === "chat") { S.view = { name: "chat" }; renderChatMain(); } else if (panelOn()) renderChatMain();
      loadChats(); return;
    }
    S.chat.data = r.chat;
    if (r.chat.limits && Object.keys(r.chat.limits).length) S.limits = r.chat.limits;
    if (chatOn()) { renderChatMain(); restoreChatScroll(); focusComposer(); }
  }
  // a question typed and not sent stays with its chat: another chat, or a new one, starts with its own
  function switchInput(next) {
    if (S.chat.id) S.chat.inputs[S.chat.id] = S.chat.input;
    S.chat.input = (next && S.chat.inputs[next]) || "";
  }
  function startDraft(d) {
    if (S.qpOpen) closePane();
    const side = panelOn(), inChat = chatOn() && $("#chat-main");     // (beside a page: the new chat is made there)
    switchInput(null);
    S.chat.draft = { tokens: 0, slidesTotal: 0, ...d }; S.chat.id = null; S.chat.data = null; S.chat.scroll = null; S.chat.follow = true;
    if (!side) S.view = { name: "chat" };          // never keep an older chat's id: Back would reopen it instead of this draft
    renderSidebar(); renderTop();
    if (inChat) renderChatMain(); else if (side) { renderPanel(); loadChats(); } else { renderView(); loadChats(); }
    focusComposer(); estimateDraft();
  }
  // a model picked in the composer's menu: a new chat's (each model holds its own amount: estimated again), or this
  // chat's next answers (one too big for it is refused: the model kept)
  // ChatGPT's and the offline model's own model is the chat's ``pick`` ("" = Settings'), Claude's its ``model``
  async function chatModel(v) {
    const d = S.chat.draft, c = S.chat.data, claude = (S.system.ai || {}).provider === "claude";
    const key = claude ? "model" : "pick";
    const back = () => { const b = $("#ca-model"); if (b) b.focus({ preventScroll: true }); };   // (as the menu's Escape)
    // the one it runs with now (a chat following Settings: Settings' model, ticked) picked again: nothing changes, so
    // the chat keeps following Settings
    const x = d || c, now = x && (Studia.chatModelNow ? Studia.chatModelNow(x) : x[key] || (claude ? "sonnet" : ""));
    if (!x || v === now) { back(); return; }
    if (d) { d[key] = v; renderChatHead(); back(); estimateDraft(); return; }
    const r = await call("chat_update", c.id, { model: v });
    if (!r.ok) { toast(r.error, "error"); back(); return; }
    // (another model may take other levels: the level shown is the nearest it takes, as the next question's)
    Object.assign(c, { model: r.chat.model, pick: r.chat.pick || "", effort: r.chat.effort, chat_models: r.chat.chat_models || c.chat_models });
    renderChatHead(); back(); loadChats();
    const name = Studia.chatModelName ? Studia.chatModelName(v) : v;
    if (c.messages.length) toast(claude ? t("Next answers use {model}. {ai} reads the lectures again once.", { model: levelLabel(v), ai: aiName() })
      : t("Next answers use {model}.", { model: name }), "info");
  }
  Studia.chatModel = chatModel;              // (the composer's model and reasoning menu, chatauto.js)
  const modelArg = (d) => (Studia.chatModelArg ? Studia.chatModelArg(d) : d.model || "");   // (chatauto.js)
  async function estimateDraft() {
    const d = S.chat.draft; if (!d) return;
    if (d.auto) { if (Studia.autoPreview) Studia.autoPreview(d); return; }      // picked by the app (chatauto.js)
    const r = await call("chat_estimate", d.course_id, d.days, d.focus, d.slides, d.send, d.uploads || "", modelArg(d), d.read_all == null ? null : d.read_all);
    if (r.ok && S.chat.draft === d) { d.tokens = r.tokens; d.slidesTotal = r.slides_total; d.read = r.read; renderChatHead(); }
  }
  // "Send without reading": Read everything off for this chat (a new chat: when it is made)
  async function readOff(x) {
    if (x === S.chat.draft) {
      x.read_all = false; x.read = { ...(x.read || {}), on: false };
      if (x.auto) x.change = { ...(x.change || {}), read_all: false };      // (a picked chat is made from its change: chatauto.js)
      return true;
    }
    const r = await call("chat_update", x.id, { read_all: false });
    if (!r.ok) { toast(r.error, "error"); return false; }
    Object.assign(x, { read_all: r.chat.read_all, read: r.chat.read, context_tokens: r.chat.context_tokens });
    return true;
  }
  // ``opts.answer``: the question card's picks that ``textArg`` says (chatactions.js), kept with its answer only when
  // the question goes. Returns chat_send's result when it went, else nothing (so a card stays to answer)
  async function sendChat(textArg, opts) {
    const box = $("#chat-input");
    const typed = String(textArg != null ? textArg : box ? box.value : "").trim();
    if (!typed || S.chat.sending) return;
    if (Studia.slashCommand && Studia.slashCommand(typed)) {            // "/plan quiz 2", "/ready", … run here, not sent
      S.chat.input = ""; if (box) { box.value = ""; autosize(box); }
      return;
    }
    // the words picked with "Ask about this" go above the question, as a quote (what the box shows above it). Not with
    // a command ("/quiz 5"): it must start the question to be one (chatquiz.py, chatactions.js), and the quote waits
    const quote = textArg == null && !typed.startsWith("/") ? quoteOf() : "", text = quote ? `${quote}\n\n${typed}` : typed;
    const quoted = quote ? quoteList() : null;
    // while an answer is written: the message waits above the box until it ends, or Steer sends it now (chatqueue.js)
    if (!S.chat.draft && S.chat.data && S.chat.data.running && !(opts && opts.steer)) {
      const cid = S.chat.id;
      if (!(opts && opts.answer) && Studia.chatHold && Studia.chatHold(text, textArg == null, () => { if (quoted && S.chat.quotes[cid] === quoted) { delete S.chat.quotes[cid]; renderQuote(); } })) return;
      toast(t("{ai} is still answering. Wait for it, or press Stop.", { ai: aiName() }), "info"); return;
    }
    // files still being added: they go on this question once they are in (a new chat's, or this chat's: chatfiles.js)
    if (Studia.chatUploading && Studia.chatUploading(S.chat.draft ? null : S.chat.id)) { toast(t("Wait until your files are added, then send."), "info"); return; }
    // "Read everything" on by itself: decided quietly (the line above the box says it, Change turns it off); asked
    // once only before a huge reading (effort.js)
    const pending = S.chat.draft || (S.chat.data && S.chat.data.id === S.chat.id ? S.chat.data : null);
    // (a plain request to make something, "make a quiz on week 6", reads nothing: the app starts it, chat.make_answer)
    const makes = async () => { const d = S.chat.draft; const r = d ? await call("chat_is_make", d.course_id, text, d.focus || "", "", d.uploads || "") : await call("chat_is_make", "", text, "", pending.id || ""); return !!(r && r.ok && r.make); };
    if (pending && pending.read && pending.read.on && Studia.confirmRead) {
      S.chat.sending = true;                          // no second send while the question is open
      if (!((opts && opts.answer) || quote) && await makes()) S.chat.sending = false;
      else {
        const go = await Studia.confirmRead(pending.read, { send: true });
        S.chat.sending = false;
        if (go === null) return;                      // closed: nothing sent, the question stays in the box
        if (go === false && !(await readOff(pending))) return;
      }
    }
    S.chat.sending = true; renderComposerBtn();
    let id = S.chat.id;
    if (S.chat.draft) {
      const d = S.chat.draft;
      const r = d.auto ? await call("chat_start", d.course_id, typed, d.from || null, modelArg(d), d.effort || "", d.uploads || "", d.change || null)
        : await call("chat_create", d.course_id, d.days, d.focus, d.slides, modelArg(d), d.effort || "", d.send, d.uploads || "", d.read_all == null ? null : d.read_all);
      if (S.chat.draft !== d) { S.chat.sending = false; return; }          // navigated away meanwhile
      if (!r.ok) { S.chat.sending = false; renderComposerBtn(); toast(r.error, "error"); return; }
      S.chat.draft = null; S.chat.id = id = r.chat.id; S.chat.data = r.chat;
      if (S.view.name === "chat") S.view = { name: "chat", chatId: id };
    }
    const answer = opts && opts.answer;
    const r = answer ? await call("chat_send", id, text, answer) : opts && opts.steer ? await call("chat_steer", id, text) : await call("chat_send", id, text);
    S.chat.sending = false;
    if (!r.ok) { toast(r.error, "error"); if (chatOn() && S.chat.id === id) { renderChatHead(); renderComposerBtn(); } return; }
    // sent: but keep anything typed meanwhile (in another chat by now: its box, not this one's, is the one shown)
    if (S.chat.id === id && S.chat.input.trim() === typed) S.chat.input = "";
    else if ((S.chat.inputs[id] || "").trim() === typed) delete S.chat.inputs[id];
    const ta = $("#chat-input");
    if (ta && ta.value.trim() === typed) { ta.value = ""; autosize(ta); }
    if (quoted && S.chat.quotes[id] === quoted) { delete S.chat.quotes[id]; if (S.chat.id === id) renderQuote(); }
    if (S.chat.id === id && Studia.chatFilesSent) Studia.chatFilesSent(r.files);     // they are on the question now
    const c = S.chat.data;
    if (c && c.id === id) {
      const card = r.answered && c.messages.find((m) => m.seq === r.answered.seq);       // (its picks, kept as it went)
      if (card) card.usage = { ...(card.usage || {}), answered: r.answered.answered };
      if (!c.messages.some((m) => m.seq === r.user_seq)) c.messages.push({ seq: r.user_seq, role: "user", text, status: "done", usage: questionUsage(c, r) });
      if (!c.messages.some((m) => m.seq === r.seq)) c.messages.push({ seq: r.seq, role: "assistant", text: "", status: "streaming", usage: {} });
      c.messages.sort((a, b) => a.seq - b.seq);
      c.running = c.messages.some((m) => m.status === "streaming");
      if (!c.title) c.title = typed.length > 64 ? typed.slice(0, 61).trimEnd() + "…" : typed;
    }
    if (chatOn() && S.chat.id === id) { renderChatHead(); renderChatMsgs(true); renderComposerBtn(); focusComposer(); }
    loadChats();
    return r;
  }

  // ---- queue bar
  // A queue event while a button in the bar (or the pane) is pressed would swap it for a new one and the click would
  // be lost ("Hide" did nothing): the bar is drawn again once the button is let go.
  function whilePressed(box, redraw) {
    if (!box.querySelector(":active")) return false;
    if (!box.held) {
      box.held = true;
      const go = () => { if (!box.held) return; box.held = false; ["pointerup", "pointercancel", "keyup"].forEach((k) => document.removeEventListener(k, later)); redraw(); };
      const later = () => setTimeout(go, 0);                       // after the click
      ["pointerup", "pointercancel", "keyup"].forEach((k) => document.addEventListener(k, later));
    }
    return true;
  }
  function renderQueue() {
    const el = $("#queue"); if (!el) return;
    if (whilePressed(el, renderQueue)) return;
    requestAnimationFrame(() => document.body.style.setProperty("--queue-h", el.classList.contains("hidden") ? "0px" : `${el.offsetHeight}px`));
    renderPane(); renderTopStatus();
    qpClock();
    const jobs = S.queue || [];
    const eng = engNow();
    if (jobs.length < 2) S.qList = false;         // the list of lectures: shut with the last but one (the next batch starts small)
    if (!jobs.length && !eng) { el.classList.add("hidden"); el.classList.remove("open"); el.innerHTML = ""; return; }
    el.classList.remove("hidden");
    const again = el.contains(document.activeElement) ? focusKey(document.activeElement) : "";
    const cur = jobs.find((j) => j.stage === "transcribing") || jobs.find((j) => j.stage === "writing") || jobs.find((j) => j.stage === "downloading") || jobs[0];   // the one on the card, not one waiting for its slides
    S.queueShown = eng ? null : cur && cur.id;
    const label = (j) => ({ queued: t("Waiting"), downloading: t("Downloading"), transcribing: t("Transcribing"), writing: t("Finishing") }[j.stage] || j.stage);
    const open = !!S.qList;
    el.classList.toggle("open", open);
    const paused = !!S.paused;
    el.classList.toggle("paused", paused);
    let title = cur ? `${paused ? t("Paused") : label(cur)} · ${esc(cur.title)}` : t("Preparing");
    let detail = cur ? esc(jobDetail(cur)) : "";
    let p = cur ? cur.progress : 0;
    if (eng) { title = engTitle(eng); detail = esc(engDetail(eng, title)); p = eng.progress || 0; }
    const more = jobs.length > 1 ? `<button class="btn ghost sm" data-act="queue-toggle" aria-expanded="${open}">${open ? t("Hide") : t("+{n} more", { n: jobs.length - 1 })}</button>` : "";
    const b = S.batch || {};
    const batch = b.total > 1 ? `<span class="q-batch" title="${esc(t("Lectures finished in this batch"))}">${esc(qBatchText(b))}</span>` : "";
    // paused by IEUStudia itself (jobs.JobManager.pause's note: the graphics card's memory stayed full): why, and what
    // to do, on a line of its own under the bar, the bar's width, until Continue. Its toast goes after a few seconds,
    // and a student back after the waits saw only "Paused" and may have thought they paused it. (Beside the bar's
    // button it had 320 px at 1024 wide: three lines.)
    const why = paused && !eng && S.pauseNote ? `<div class="q-why">${I("alert", "xs")}<span>${esc(S.pauseNote)}</span></div>` : "";
    el.innerHTML = `<div class="q-main"><div class="q-icon">${paused ? I("pause") : SPIN()}</div><div class="q-text"><div class="q-title">${title}</div><div class="q-detail">${paused ? t("Your PC may sleep until you continue.") : `<span class="q-dtext">${detail}</span>`}</div>${qPowerHTML()}</div>
      ${batch}<div class="bar ${p || paused ? "" : "indet"}"><i class="glide" style="transform:${scaleX(p)}"></i></div>${more}
      <button class="btn ghost icon sm" data-act="queue-expand" aria-controls="qpane" aria-expanded="${!!S.qpOpen}" title="${esc(t("Show each lecture's steps and details"))}">${I("chevron-up", "sm")}</button>
      ${cur && !eng ? `<button class="btn ${paused ? "primary" : "ghost"} sm" data-act="queue-pause" title="${esc(paused ? t("Go on transcribing") : t("Pause: the lecture being transcribed stops after the passages it is on. Nothing is lost."))}">${I(paused ? "play" : "pause", "sm")}<span class="lbl"> ${paused ? t("Continue") : t("Pause")}</span></button>` : ""}
      ${cur ? `<button class="btn ghost sm" data-act="cancel-all" title="${esc(t("Cancel everything in the queue"))}">${I("stop", "sm")}<span class="lbl"> ${t("Cancel")}</span></button>` : ""}</div>${why}
      ${open ? `<div class="q-list">${jobs.map((j, i) => `<div class="q-item" data-id="${esc(j.id)}"><span class="n">${esc(j.title)}</span><span class="pill">${label(j)}</span>
        <div class="bar"><i class="glide" style="transform:${scaleX(j.progress)}"></i></div>
        ${j.stage === "queued" && !j.local && i > 1 ? `<button class="btn ghost sm" data-act="queue-first" data-id="${esc(j.id)}" title="${esc(t("Transcribe this one before the others still waiting"))}">${t("Do next")}</button>` : j.first ? `<span class="dim sm">${t("next")}</span>` : ""}
        <button class="btn ghost icon sm" data-act="cancel" data-id="${j.id}" title="${esc(t("Cancel this one"))}">${I("x", "sm")}</button></div>`).join("")}</div>` : ""}`;
    if (again) { const f = el.querySelector(again) || el.querySelector("[data-act='queue-expand']"); if (f) f.focus({ preventScroll: true }); }   // its button was drawn again
  }

  // (its last half minute says "less than a minute left", never "about 0 min left": t.left)
  const qBatchText = (b) => t("{done} of {total} done", { done: b.finished, total: b.total }) + (batchLeft(b) ? " · " + t.left(batchLeft(b)) : "");
  // A batch of lectures transcribed while the PC runs on its battery (jobs.JobManager._power_look; only Windows says
  // so): a few words in the pane and on a line of their own under the bar's second line, as long as it does. Not
  // beside the bar's text: there it took 130-160 px from the lecture's title (at 1280 px wide, a title of 50 px); and
  // not before what the lecture does on its second line: that was cut to "Transcribing p…" in Turkish. One lecture alone, a
  // paused queue, or a batch that ends within POWER_SHORT_S at its pace so far (left_s, known once a lecture is done:
  // two short lectures on a graphics card) says nothing.
  const POWER_SHORT_S = 20 * 60;
  const qPowerHTML = () => (S.battery && !S.paused && Math.max((S.batch || {}).total || 0, (S.queue || []).length) > 1
    && !((S.batch || {}).left_s != null && batchLeft(S.batch) < POWER_SHORT_S)
    ? `<span class="q-power" title="${esc(t("Your PC is on battery. It may run out before the lectures are done."))}">${I("zap", "xs")} ${esc(t("Plug in to keep going"))}</span>` : "");
  // Windows sleeps when a laptop's lid closes, whatever an app asks (Microsoft's notes on PowerSetRequest): said where a
  // batch that can run for hours starts. Get lectures ready says it from 2 hours of work (catchup.js); the course page's
  // and the exam page's Transcribe missing lectures and the chat's transcribing from 7 class days, after their question's
  // line on how long the lectures (``audio_s``) take on this PC, or that it can take hours (txHours: longBatchText),
  // from 2 hours of work as in Get lectures ready (txTime's range is 2/3 to 2 times the work), or when the time isn't
  // known: "About 20 min–1 h" on a graphics card says nothing about the night. A Mac or Linux says nothing (LS_LINUX is
  // a Mac too).
  const LID_WORK_S = 2 * 3600;
  const lidLine = () => (window.LS_LINUX ? "" : t("Leaving it overnight? Keep the lid open and plug in: Windows sleeps when the lid closes."));
  const longBatchText = (audio_s) => { const r = txTime(audio_s); return [txHours(audio_s), !r || r[1] / 2 >= LID_WORK_S ? lidLine() : ""].filter(Boolean).join(" "); };

  // A job's progress between stage changes: only the text and the bars change, the buttons stay where they are.
  function updateQueueBar(j) {
    const el = $("#queue"); if (!el) return;
    if (S.queueShown === j.id) {
      const d = el.querySelector(".q-main .q-dtext"), bar = el.querySelector(".q-main > .bar");     // (not the battery's words under it)
      if (d && !S.paused) d.textContent = jobDetail(j);
      if (bar) { bar.classList.toggle("indet", !j.progress); bar.firstElementChild.style.transform = scaleX(j.progress); }
    }
    const item = el.querySelector(`.q-item[data-id="${CSS.escape(j.id)}"] .bar i`);
    if (item) item.style.transform = scaleX(j.progress);
  }

  // ---- the jobs pane: the queue bar grown into a panel over the page, each lecture with its steps. A queue event
  // (a lecture starts, ends or moves) draws its lists again; a job's progress changes only that lecture's lines.
  // The steps in the order they happen. "offline" / "signin": not downloaded yet, waiting for the internet connection
  // or a new sign-in; "place": downloaded, waiting for room to decode its audio; "turn": decoded, waiting for the
  // speech model (the graphics card, or the processor on a PC without a usable one).
  const QORDER = ["wait", "offline", "signin", "download", "place", "decode", "speech", "turn", "model", "transcribe", "slides", "write"];
  function qStepLabel(s, j) {
    if (s === "turn") {
      // the device setting, also as Python last reported it (gpu.used follows a change made elsewhere)
      const g = S.system.gpu, dev = j.device || (S.settings.device === "cpu" || (g && g.used === false) ? "cpu" : g == null ? "" : gpuUsed(g) ? "cuda" : "cpu");
      return dev === "cuda" ? t("Waiting for the graphics card") : dev === "cpu" ? t("Waiting for the processor") : t("Waiting to be transcribed");
    }
    return { wait: t("Waiting"), offline: t("Waiting for the internet connection"), signin: t("Waiting for you to sign in"), download: t("Downloading"), place: t("Waiting to prepare the audio"), decode: t("Decoding"), speech: t("Finding speech"),
      model: t("Loading the speech model"), transcribe: t("Transcribing"), slides: t("Slides"), write: t("Writing files") }[s] || s;
  }
  const stepOf = (j) => j.step || { downloading: "download", transcribing: "transcribe", writing: "write" }[j.stage] || "wait";
  const mmss = (s) => { s = Math.max(0, Math.floor(s)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(s % 60).padStart(2, "0"); return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
  // Live times, from the snapshot and the page's clock (never a call to Python): an event's times are as old as the
  // event (_at, when it came; _etaAt, when the engine's time left last changed); a time left stands still while paused.
  const since = (at, still) => (at ? ((still && S.paused && S.pausedAt ? Math.max(at, S.pausedAt) : performance.now()) - at) / 1000 : 0);
  const ageNow = (j) => (j.age_s || 0) + since(j._at);
  const etaNow = (j) => (j.eta_s == null ? null : Math.max(0, j.eta_s - since(j._etaAt, true)));
  const batchLeft = (b) => (b && b.left_s ? Math.max(0, b.left_s - since(b._at, true)) : 0);
  function stamp(j, old) {       // a job's snapshot just came (old: what the page had of it)
    const now = performance.now();
    j._at = now; j._etaAt = old && old.eta_s === j.eta_s && old._etaAt ? old._etaAt : now;
  }
  function stepTimes(j, end) {   // seconds in each step (a step it came back to adds up), the steps in the order first seen
    const all = j.steps || [], spent = {}, seen = [];
    if (end == null) end = ageNow(j);
    all.forEach(([s, at], k) => { spent[s] = (spent[s] || 0) + Math.max(0, (k + 1 < all.length ? all[k + 1][1] : end) - at); if (!seen.includes(s)) seen.push(s); });
    return { spent, seen };
  }
  const mbText = (b) => t.num(b / 1e6, b < 1e7 ? 1 : 0, false);
  function jobWhat(j) {          // course, lecture and part, from the library's lists (a local file has only its name)
    const hit = findRec(j.id);
    if (!hit) return { course: j.course_code || "", name: "", lecture: j.course_code ? (j.title || "").replace(`${j.course_code} · `, "") : j.title, part: "" };
    const { c, d, r } = hit;
    return { course: c.code, name: c.display_name || "", lecture: [d.label, r.time && r.end_time ? `${r.time}–${r.end_time}` : r.time].filter(Boolean).join(" · "),
      part: r.part && d.parts > 1 ? t("Part {n}", { n: r.part }) : "" };
  }
  const jobName = (j) => { const w = jobWhat(j); return [w.course, w.lecture, w.part].filter(Boolean).join(" · ") || j.title; };
  // The steps it went through in the order it did them (with their times), the one it is on (its time live), then
  // those still to come. A wait it may skip (for a place, for the speech model, for the connection or a sign-in)
  // shows once it waits there.
  function qpStepsHTML(j, ended) {
    const now = ended ? "" : stepOf(j), { spent, seen } = stepTimes(j, ended ? j.age_s || 0 : null);
    const after = (s) => QORDER.indexOf(s) > QORDER.indexOf(now) && !(s in spent) && !["place", "turn", "offline", "signin"].includes(s)
      && (s !== "download" || !j.local) && (s !== "slides" || j.slides);
    const list = ended ? seen : [...seen.filter((s) => s !== now), now, ...QORDER.filter(after)];
    return list.map((s) => {
      const st = s === now ? "now" : s in spent ? "done" : "todo";
      const time = st === "now" ? ` <span class="t">${mmss(spent[s] || 0)}</span>` : spent[s] >= 1 ? ` <span class="t">${mmss(spent[s])}</span>` : "";
      return `<li class="qp-step ${st}"${st === "now" ? ' aria-current="step"' : ""}>${st === "done" ? I("check", "xs") : ""}${esc(qStepLabel(s, j))}${time}</li>`;
    }).join("");
  }
  function qpDetail(j) {
    const s = stepOf(j);
    if (s === "download" && j.dl) return [t("{done} of {total} MB", { done: mbText(j.dl[0]), total: mbText(j.dl[1]) }), j.dl[2] ? t("{speed} MB/s", { speed: t.num(j.dl[2] / 1e6, 1) }) : ""].filter(Boolean).join(" · ");
    if (s === "transcribe" && j.progress) return [t("{pct} done", { pct: pctText(j.progress) }), jobDetail(j)].filter(Boolean).join(" · ");
    return jobDetail(j);
  }
  const deviceText = (d) => (d === "mps" ? t("on the Mac's graphics processor") : d === "cuda" ? t("on the graphics card") : d === "cpu" ? t("on the processor") : "");
  const qpAge = (j) => t("{time} so far", { time: mmss(ageNow(j)) });
  // (the model by the name Settings gives it: "Fast & accurate", as the student picked it)
  const modelName = (id) => ((S.system.presets || []).find((x) => x.id === id) || { label: id }).label;
  // what it is transcribed with, where, and how fast so far (jobs.JobManager._pace: seconds of the lecture a second)
  const qpMeta = (j) => [j.model ? t("Speech model: {model}", { model: modelName(j.model) }) : "", deviceText(j.device),
    j.speed && stepOf(j) === "transcribe" ? t("{x}× real time", { x: t.num(j.speed, 1) }) : ""].filter(Boolean).join(" · ");
  const qpNotesHTML = (j) => (j.notes || []).map((n) => `<div class="qp-note">${I("info", "xs")}<span>${esc(n)}</span></div>`).join("")
    + (j.anomalies || []).map((a) => `<div class="qp-anom">${I("alert", "xs")}<span>${esc(a.text)}</span></div>`).join("");
  function qpJobHTML(j) {
    const jobs = S.queue || [], i = jobs.indexOf(j), s = stepOf(j), w = jobWhat(j);
    const ctl = `${j.stage === "queued" && !j.local && i > 1 ? `<button class="btn ghost sm" data-act="queue-first" data-id="${esc(j.id)}" title="${esc(t("Transcribe this one before the others still waiting"))}">${t("Do next")}</button>` : j.first ? `<span class="dim sm">${t("next")}</span>` : ""}
      <button class="btn ghost icon sm" data-act="cancel" data-id="${esc(j.id)}" title="${esc(t("Cancel this one"))}" aria-label="${esc(t("Cancel this one"))}">${I("x", "sm")}</button>`;
    const name = `<span class="qp-c">${esc(w.course)}</span>${w.name ? ` <span class="dim">· ${esc(w.name)}</span>` : ""}`;
    const lec = esc([w.lecture, w.part].filter(Boolean).join(" · "));
    if (s === "wait") return `<li class="qp-job wait" data-id="${esc(j.id)}" data-step="wait"><span class="qp-n">${name} <span class="dim">· ${lec}</span></span><span class="qp-wt">${esc(t("{time} waiting", { time: mmss(stepTimes(j).spent.wait || 0) }))}</span>${ctl}</li>`;
    const meta = qpMeta(j);
    return `<li class="qp-job" data-id="${esc(j.id)}" data-step="${s}">
      <div class="qp-jh"><div class="qp-n">${name}<div class="qp-lec">${lec}</div></div>${ctl}</div>
      <ol class="qp-steps">${qpStepsHTML(j)}</ol>
      <div class="qp-now"><div class="bar ${j.progress || s !== "download" && s !== "transcribe" ? "" : "indet"}"><i class="glide" style="transform:${scaleX(j.progress)}"></i></div><span class="qp-det">${esc(qpDetail(j))}</span></div>
      <div class="qp-meta"><span class="qp-age">${esc(qpAge(j))}</span><span class="qp-mm">${meta ? ` · ${esc(meta)}` : ""}</span></div><div class="qp-notes">${qpNotesHTML(j)}</div></li>`;
  }
  function qpUpdate(j) {         // one lecture's progress: its own lines only (a new step draws the lecture again)
    const card = $(`#qpane .qp-job[data-id="${CSS.escape(j.id)}"]`); if (!card) return;
    if (card.dataset.step !== stepOf(j)) {
      const again = card.contains(document.activeElement) ? focusKey(document.activeElement) : "";
      card.outerHTML = qpJobHTML(j);
      const f = again && $(`#qpane .qp-job[data-id="${CSS.escape(j.id)}"] ${again}`); if (f) f.focus({ preventScroll: true });
      return;
    }
    if (card.classList.contains("wait")) return;
    const bar = card.querySelector(".qp-now .bar");
    bar.classList.toggle("indet", !j.progress && ["download", "transcribe"].includes(stepOf(j))); bar.firstElementChild.style.transform = scaleX(j.progress);
    card.querySelector(".qp-det").textContent = qpDetail(j);
    card.querySelector(".qp-age").textContent = qpAge(j);
    const meta = qpMeta(j); card.querySelector(".qp-mm").textContent = meta ? ` · ${meta}` : "";
    const steps = qpStepsHTML(j), ol = card.querySelector(".qp-steps"); if (ol.innerHTML !== steps) ol.innerHTML = steps;
    const notes = qpNotesHTML(j), nb = card.querySelector(".qp-notes"); if (nb.innerHTML !== notes) nb.innerHTML = notes;
  }
  // The queue's clock: once a second while there is a queue (the bar or the pane) and the window is seen, only the
  // times that move change (each lecture's time so far and its step's time, the waiting rows, the times left);
  // nothing is drawn again.
  let qpTimer = 0;
  function qpClock() {
    const on = (!!S.qpOpen || !!(S.queue || []).length) && !document.hidden;
    if (on && !qpTimer) qpTimer = setInterval(qpTick, 1000);
    else if (!on && qpTimer) { clearInterval(qpTimer); qpTimer = 0; }
  }
  const setText = (el, s) => { if (el && el.textContent !== s) el.textContent = s; };
  function qpTick() {
    if (!(S.qpOpen || (S.queue || []).length) || document.hidden) { qpClock(); return; }
    const byId = new Map((S.queue || []).map((j) => [j.id, j])), p = S.qpOpen && $("#qpane");
    if (p) qpTickPane(p, byId);
    const q = $("#queue"), cur = S.queueShown && byId.get(S.queueShown);   // the bar (under the pane: right when it closes)
    if (q && cur && !S.paused) setText(q.querySelector(".q-main .q-dtext"), jobDetail(cur));
    if (q && (S.batch || {}).total > 1) setText(q.querySelector(".q-batch"), qBatchText(S.batch));
  }
  function qpTickPane(p, byId) {
    p.querySelectorAll(".qp-jobs > .qp-job").forEach((card) => {
      const j = byId.get(card.dataset.id); if (!j) return;
      if (card.classList.contains("wait")) { setText(card.querySelector(".qp-wt"), t("{time} waiting", { time: mmss(stepTimes(j).spent.wait || 0) })); return; }
      setText(card.querySelector(".qp-step.now .t"), mmss(stepTimes(j).spent[stepOf(j)] || 0));
      setText(card.querySelector(".qp-age"), qpAge(j));
      if (j.eta_s != null) setText(card.querySelector(".qp-det"), qpDetail(j));
    });
    setText(p.querySelector(".qp-sumt"), qpSumText());
  }
  document.addEventListener("visibilitychange", () => { qpClock(); if (!document.hidden) qpTick(); });

  function qpFinished(e) {       // the lectures finished in this session, newest first, with what they took
    if (!["done", "failed", "processing", "cancelled"].includes(e.stage)) return;
    const keep = ["id", "stage", "error", "day", "local", "cpu_offer", "age_s", "steps", "audio_s", "passages", "transcribe_s", "speed", "model", "device", "notes", "anomalies", "slides"];
    const x = Object.fromEntries(keep.map((k) => [k, e[k]]));
    S.qDone = [{ ...x, name: jobName(e), kept: e.status === "done", ended: new Date() }, ...(S.qDone || []).filter((y) => y.id !== e.id)].slice(0, 60);
  }
  function qpSumText() {
    const b = S.batch || {}, jobs = S.queue || [], left = batchLeft(b);
    const parts = b.total > 1 ? [t("{n} done", { n: b.done != null ? b.done : b.finished }), b.failed ? t("{n} failed", { n: b.failed }) : "", t("{n} left", { n: b.total - b.finished })]
      : [jobs.length ? t.n(jobs.length, "{n} lecture in the queue", "{n} lectures in the queue") : t("Nothing is waiting.")];
    if (left) parts.push(t("ends around {time} ({left})", { time: t.date(new Date(Date.now() + left * 1000), "time"), left: t.left(left) }));
    return parts.filter(Boolean).join(" · ");
  }
  // The speech model being downloaded or loaded, shown in the queue bar and the pane: only while lectures wait for it.
  // A download that was cancelled or failed with its lecture leaves nothing spinning (no lecture, no buttons).
  function engNow() {
    return (S.queue || []).length && S.engine && ["download", "load"].includes(S.engine.phase) ? S.engine : null;
  }
  function qpSummary() {
    const eng = engNow(), power = qPowerHTML();
    return `<span class="qp-sumt">${esc(qpSumText())}</span>` + (S.paused ? ` <span class="pill">${t("Paused")}</span>` : "") + (power ? ` ${power}` : "")
      + (eng ? `<div class="qp-eng">${SPIN()} ${engTitle(eng)}${engDetail(eng, engTitle(eng)) ? ` · ${esc(engDetail(eng, engTitle(eng)))}` : ""}</div>` : "");
  }
  // what the speech model's download or load says under its title, and, for a download, about how long it still takes
  // at its pace so far (once it has gone on for a few seconds)
  function engDetail(eng, title) {
    const said = eng.message && eng.message !== title ? eng.message : "";
    const d = S.engDl, p = eng.progress || 0;
    const secs = d && eng.phase === "download" ? (performance.now() - d.t0) / 1000 : 0, done = d ? p - d.p0 : 0;
    const left = secs >= 5 && done >= 0.02 && p < 1 ? Math.round(secs / done * (1 - p)) : 0;
    return [said, left ? t.left(left) : ""].filter(Boolean).join(" · ");
  }
  function engTitle(eng) {       // the engine's message can repeat it (then it is left out)
    return eng.phase === "download" ? t("Downloading the speech model (one time)") : t("Loading the speech model");
  }
  const qpSpeed = (x) => (x.stage === "done" && x.audio_s > 0 && x.transcribe_s >= 1 ? x.audio_s / x.transcribe_s : 0);
  const qpPace = (x) => (x.stage === "done" && !qpSpeed(x) && x.speed > 0 ? x.speed : 0);     // (the last run's own, e.g. after a switch to Small)
  function qpFinLine(x) {        // the short line: what came of it, how long it took, how fast
    const total = mmss(x.age_s || 0), speed = qpSpeed(x);
    if (x.stage === "cancelled") return t("Cancelled after {time}", { time: total });
    if (x.stage !== "done") return t("{time} in all", { time: total });
    return [t("{time} in all", { time: total }), x.audio_s ? t("{audio} of audio", { audio: fmtDur(x.audio_s) }) : "",
      speed ? t("{x}× real time", { x: t.num(speed, 1) }) : ""].filter(Boolean).join(" · ");
  }
  function qpFinDetailHTML(x) {  // everything it took, step by step
    const row = (k, v) => (v ? `<dt>${k}</dt><dd>${v}</dd>` : "");
    const speed = qpSpeed(x), dev = deviceText(x.device);
    const result = x.stage === "done" ? t("Done") : x.stage === "cancelled" ? t("Cancelled")
      : `${x.stage === "processing" ? t("Not ready on Panopto yet") : t("Failed")}${x.error ? `: ${esc(x.error)}` : ""}${x.kept ? ` ${t("The earlier transcript is kept.")}` : ""}`;
    return `<ol class="qp-steps">${qpStepsHTML(x, true)}</ol><dl class="qp-dl">
      ${row(t("Result"), result)}
      ${row(t("Total time"), esc(mmss(x.age_s || 0)))}
      ${row(t("Audio length"), x.audio_s ? esc(fmtDur(x.audio_s)) : "")}
      ${row(t("Speed"), speed ? esc(t("{x}× real time", { x: t.num(speed, 1) }) + " · " + t("transcribing took {time}", { time: mmss(x.transcribe_s) })) : qpPace(x) ? esc(t("{x}× real time", { x: t.num(qpPace(x), 1) })) : "")}
      ${row(t("Speech model"), x.model ? esc([modelName(x.model), dev].filter(Boolean).join(" · ")) : "")}
      ${row(t("Passages"), x.passages ? esc(t("{done} of {n}", { done: x.passages[0], n: x.passages[1] })) : "")}
      ${row(t("Finished"), esc(t.date(x.ended, "time")))}</dl>
      <div class="qp-notes">${qpNotesHTML(x)}</div>`;
  }
  function qpDoneHTML() {
    const list = S.qDone || [], open = S.qFinOpen || (S.qFinOpen = new Set());
    if (!list.length) return "";
    return `<h3>${t("Finished in this session")}</h3><ul class="qp-fins">${list.map((x, k) => {
      const icon = x.stage === "done" ? "check-circle" : x.stage === "cancelled" ? "x-circle" : "alert-circle";
      const why = x.stage === "done" ? (x.local ? "" : `<button class="btn ghost sm" data-act="qp-open" data-day="${esc(x.day)}">${I("file-text", "sm")} ${t("Open transcript")}</button>`)
        : x.stage === "cancelled" ? ""
        : `<span class="qp-why">${esc(x.error || t("failed"))}${x.kept ? ` ${t("The earlier transcript is kept.")}` : ""}</span>`
          // an imported file a Mac's GPU couldn't (it has no lecture card to offer the processor on)
          + (x.local && x.stage === "failed" && x.cpu_offer ? `<button class="btn ghost sm" data-act="tx-cpu" data-id="${esc(x.id)}">${I("cpu", "sm")} ${t("Transcribe on the processor (slow)")}</button>` : "");
      const on = open.has(x.id);
      return `<li class="qp-fin ${x.stage}${on ? " open" : ""}"><div class="qp-fh">${I(icon, "sm")}<span class="qp-n">${esc(x.name)}<span class="qp-fs">${esc(qpFinLine(x))}</span></span>${why}
        <button class="btn ghost icon sm qp-more" data-act="qp-fin" data-id="${esc(x.id)}" aria-expanded="${on}" aria-controls="qpf-${k}" title="${esc(t("Details"))}" aria-label="${esc(t("Details: {name}", { name: x.name }))}">${I("chevron-down", "sm")}</button></div>
        <div class="qp-fd" id="qpf-${k}"${on ? "" : " hidden"}>${on ? qpFinDetailHTML(x) : ""}</div></li>`;
    }).join("")}</ul>`;
  }
  function qpFinToggle(el) {     // a finished lecture's details: opened in place (the list isn't drawn again)
    const li = el.closest(".qp-fin"), box = li && li.querySelector(".qp-fd"), x = (S.qDone || []).find((y) => y.id === el.dataset.id);
    if (!box || !x) return;
    const on = !S.qFinOpen.has(x.id);
    if (on) { S.qFinOpen.add(x.id); box.innerHTML = qpFinDetailHTML(x); } else S.qFinOpen.delete(x.id);
    box.hidden = !on; li.classList.toggle("open", on); el.setAttribute("aria-expanded", String(on));
  }
  function renderPane() {
    const p = $("#qpane");
    if (!p) S.qpOpen = false;                     // the page was drawn again (e.g. another profile)
    if (!p || !S.qpOpen || whilePressed(p, renderPane)) return;
    const jobs = S.queue || [], paused = !!S.paused;
    const again = p.contains(document.activeElement) ? focusKey(document.activeElement) : "";
    // its buttons only when they change; the last one takes it back down to the bar (the bar's own button is under it)
    const ctl = `${jobs.length ? `<button class="btn ${paused ? "primary" : "ghost"} sm" data-act="queue-pause">${I(paused ? "play" : "pause", "sm")} ${paused ? t("Continue") : t("Pause")}</button>
      <button class="btn ghost sm" data-act="cancel-all">${I("stop", "sm")} ${t("Cancel")}</button>` : ""}
      <button class="btn ghost icon sm" data-act="qp-close" title="${esc(t("Minimize (Esc)"))}" aria-label="${esc(t("Minimize"))}" aria-controls="qpane" aria-expanded="true">${I("chevron-down", "sm")}</button>`;
    if (p.ctl !== ctl) { p.querySelector(".qp-ctl").innerHTML = ctl; p.ctl = ctl; }
    p.querySelector(".qp-sum").innerHTML = qpSummary();
    if (p.drawn !== S.queue || p.drawnDone !== S.qDone) {   // the lists only when they changed (not for the model's progress)
      p.querySelector(".qp-jobs").innerHTML = jobs.map(qpJobHTML).join("");
      p.querySelector(".qp-done").innerHTML = qpDoneHTML();
      p.drawn = S.queue; p.drawnDone = S.qDone;
    }
    const f = again && p.querySelector(again);
    if (again) (f || p.querySelector("[data-act='qp-close']")).focus({ preventScroll: true });   // its control may be gone
  }
  function openPane() {
    let p = $("#qpane");
    if (!p) {
      p = document.createElement("section");
      p.id = "qpane"; p.className = "qpane"; p.setAttribute("aria-label", t("Transcription queue")); p.tabIndex = -1;
      p.innerHTML = `<div class="qp-head"><h2>${I("list-checks")} ${t("Transcription queue")}</h2><div class="qp-ctl"></div></div>
        <div class="qp-body"><div class="qp-sum"></div><ol class="qp-jobs"></ol><div class="qp-done"></div></div>`;
      $(".main").appendChild(p);
      void p.offsetWidth;                         // drawn closed first, so opening it animates
    }
    S.qpOpen = true; S.qpFrom = document.activeElement;
    p.drawn = null;                               // its lectures moved on while it was closed
    renderPane();
    p.classList.add("open");
    qpClock();
    ["#top", "#view", "#queue"].forEach((s) => { const x = $(s); if (x) x.inert = true; });   // Tab stays in the pane (the sidebar and toasts stay live: going elsewhere closes it)
    p.querySelector("[data-act='qp-close']").focus({ preventScroll: true });
  }
  function closePane() {
    const p = $("#qpane");
    S.qpOpen = false;
    ["#top", "#view", "#queue"].forEach((s) => { const x = $(s); if (x) x.inert = false; });
    if (p) p.classList.remove("open");
    qpClock();
    renderQueue();
    const back = $("#queue:not(.hidden) [data-act='queue-expand']") || (S.qpFrom && S.qpFrom.isConnected ? S.qpFrom : null);
    if (back) back.focus({ preventScroll: true });
  }

  // ---- sign-in
  // the sign-in button while it waits: after a while it says IEULearn is slow (the request ends by itself, with a reason)
  const signinBusy = () => SPIN() + " " + (S.signin.slow ? t("Still signing in: IEULearn is slow to answer…") : t("Signing in…"));
  function signinHTML() {
    const s = S.signin;
    const others = (S.profiles || []).filter((x) => !x.active && x.has_login);
    const user = s.user != null ? s.user : (S.profile || {}).username || "";      // what you typed stays after an error
    // an error is read out at once (an alert) and marked on its fields: the empty one, or both when IEULearn refused
    const bad = (f) => (s.error && (!s.empty || s.empty === "both" || s.empty === f) ? ' aria-invalid="true" aria-describedby="si-err"' : "");
    return `<div class="signin"><div class="card signin-card">
      <div class="si-pic">${window.Covers && Covers.entry ? Covers.entry("signin") : ""}<div class="brand"><img class="logo-img" src="../assets/logo.svg" alt="">IEUStudia</div></div>
      <form data-form="signin" autocomplete="on">
      <h1>${t("Welcome")}</h1>
      <p class="lead">${t("Sign in with your IEULearn (EkoID) account.")}</p>
      <div class="field"><label for="si-user">${t("EkoID / username")}</label><input id="si-user" class="input" name="username" autocomplete="username" value="${esc(user)}"${bad("user")}></div>
      <div class="field"><label for="si-pass">${t("Password")}</label><div class="input-wrap"><input id="si-pass" class="input" type="password" name="password" autocomplete="current-password"${bad("pass")}>
        <button type="button" class="btn ghost icon sm" data-act="peek" title="${esc(t("Show password"))}">${I("eye", "sm")}</button></div>
        <div class="note-sm" id="si-caps" style="display:none">${I("keyboard", "sm")}<span>${t("Caps Lock is on.")}</span></div></div>
      ${s.error ? `<div class="err" id="si-err" role="alert">${I("alert-circle", "sm")}<span>${esc(s.error)}</span></div>` : ""}
      ${s.error && s.openSite ? `<button type="button" class="btn block" data-act="url" data-url="https://learn.ieu.edu.tr/login">${I("external", "sm")} ${t("Open learn.ieu.edu.tr in your browser")}</button>` : ""}
      <button class="btn primary block" type="submit" ${s.busy ? "disabled" : ""}>${s.busy ? signinBusy() : t("Sign in")}</button>
      <div class="si-notes"><div class="note">${I("lock", "sm")}<span>${window.LS_MAC ? t("Your password is sent only to learn.ieu.edu.tr. On this Mac it is stored encrypted with a key in your Keychain, so only your user account can read it. It never goes to any other server: IEUStudia has none.") : window.LS_LINUX ? t("Your password is sent only to learn.ieu.edu.tr. On this PC it is stored encrypted with a key in your desktop's keyring, so only your user account can read it. It never goes to any other server: IEUStudia has none.") : t("Your password is sent only to learn.ieu.edu.tr. On this PC it is stored encrypted with Windows' own protection, so only your Windows account can read it. It never goes to any other server: IEUStudia has none.")}</span></div>
      <div class="note">${I("info", "sm")}<span>${t("IEUStudia is an independent student project, not affiliated with İzmir University of Economics, IEULearn or Panopto. Use it at your own risk.")}</span></div></div>
      ${others.length ? `<div class="si-others"><div class="lbl">${t("Or open another profile on this PC")}</div>${others.map((x) => `<button type="button" class="si-prof" data-act="profile-switch" data-id="${esc(x.id)}">
        <span class="avatar">${esc(initials(x.name || x.username))}</span><span class="who"><b>${esc(x.name || x.username)}</b><span>${esc(x.student_number || x.username)}</span></span>${I("chevron-right", "sm")}</button>`).join("")}</div>` : ""}
    </form>${Studia.contact ? Studia.contact.line() : ""}</div></div>`;     // (how to reach the maker: outside the form, its buttons send nothing)
  }

  // ---- profiles: several IEULearn accounts on this PC (switching restarts the app with that account's data)
  function addAccountDialog(err = "", busy = false, user = "", openSite = false) {
    modal(`<form data-form="add-account" autocomplete="off">
      <h2>${t("Add another account")}</h2>
      <p class="lead">${t("Another IEULearn (EkoID) account, with its own courses and settings.")}</p>
      <div class="field"><label for="aa-user">${t("EkoID / username")}</label><input id="aa-user" class="input" name="username" autocomplete="off" value="${esc(user)}"></div>
      <div class="field"><label for="aa-pass">${t("Password")}</label><div class="input-wrap"><input id="aa-pass" class="input" type="password" name="password" autocomplete="new-password">
        <button type="button" class="btn ghost icon sm" data-act="peek" data-for="aa-pass" title="${esc(t("Show password"))}">${I("eye", "sm")}</button></div></div>
      ${err ? `<div class="err">${I("alert-circle", "sm")}<span>${esc(err)}</span></div>` : ""}
      ${err && openSite ? `<button type="button" class="btn block" data-act="url" data-url="https://learn.ieu.edu.tr/login">${I("external", "sm")} ${t("Open learn.ieu.edu.tr in your browser")}</button>` : ""}
      <div class="note">${I("lock", "sm")}<span>${window.LS_LINUX ? t("The password is only sent to learn.ieu.edu.tr. On this PC it is stored encrypted for each profile separately, so only your user account can read it.") : t("The password is only sent to learn.ieu.edu.tr. On this PC it is stored encrypted for each profile separately, so only this Windows account can read it.")}</span></div>
      <div class="actions"><button type="button" class="btn" data-act="modal-close">${t("Cancel")}</button>
        <button class="btn primary" type="submit" ${busy ? "disabled" : ""}>${busy ? SPIN() + " " + t("Signing in…") : t("Sign in and switch")}</button></div></form>`);
    setTimeout(() => { const f = $(user && !busy ? "#aa-pass" : "#aa-user"); if (f && !busy) f.focus(); }, 30);
  }
  async function switchProfile(x, force = false) {       // true: switching (this window goes)
    if (!x || x.active) return false;
    const r = await call("profile_switch", x.id, force);
    if (!r.ok) {
      if (r.busy) {          // a transcription (or the setup's download) still runs: switching stops it
        const yes = await Studia.ask({ title: t("Switch profiles anyway?"), danger: true, ok: t("Switch anyway"),
          text: r.ask || t("Switching stops the transcription. It can go on later.") });
        return yes ? switchProfile(x, true) : false;
      }
      toast(r.error || t("Could not switch profiles"), "error");
      return false;
    }
    if (r.same) return false;
    closeMenu(); closeModal();
    $("#overlay").innerHTML = `<div class="switching" role="status"><div class="splash-card"><img class="logo-img" src="../assets/logo.svg" alt="">
      <div class="t">${x.name || x.username ? t.html("Opening {name}…", { name: x.name || x.username }) : t("Opening the profile…")}</div><div class="d">${t("IEUStudia restarts with this account's courses and transcripts.")}</div>
      <div class="splash-bar"><i></i></div></div></div>`;
    if (!REAL) setTimeout(() => { location.hash = "profile=" + x.id; location.reload(); }, 900);   // browser preview
    return true;
  }

  // ------------------------------------------------------------------ overlays
  function toast(msg, level = "info", action) {   // action: {label, act, data}: a button (the toast then stays longer)
    const icon = { success: "check-circle", error: "x-circle", warning: "alert", info: "info" }[level] || "info";
    const box = document.createElement("div");
    const attrs = action ? Object.entries(action.data || {}).map(([k, v]) => `data-${k}="${esc(v)}"`).join(" ") : "";
    box.className = `toast ${level}`;
    // (a close too, 5.0.1: it goes at once instead of after its seconds)
    box.innerHTML = `${I(icon)}<div>${esc(msg)}</div>${action ? `<button class="btn sm" data-act="${esc(action.act)}" ${attrs}>${esc(action.label)}</button>` : ""}<button type="button" class="toast-x" title="${esc(t("Close"))}" aria-label="${esc(t("Close"))}">${I("x", "sm")}</button>`;
    for (const b of box.querySelectorAll ? box.querySelectorAll("button") : []) b.addEventListener("click", () => box.remove());
    $("#toasts").appendChild(box);
    setTimeout(() => { box.style.transition = "opacity .3s"; box.style.opacity = "0"; setTimeout(() => box.remove(), 320); }, action ? 12000 : level === "error" ? 7000 : 4200);
  }
  let modalFrom = null;            // what had the focus before a dialog opened: it gets it back
  const focusKey = (el) => el && el.dataset && el.dataset.act      // the same control after the dialog is drawn again
    ? Object.entries(el.dataset).map(([k, v]) => `[data-${k.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())}="${CSS.escape(v)}"]`).join("") : "";
  // the control a dialog or a menu was opened with gets the focus back; drawn again meanwhile (the page behind changed,
  // e.g. a calendar entry added): the new one that does the same
  function refocus(el) {
    const key = focusKey(el), to = el && el.isConnected ? el : key ? $(key) : null;
    if (to) to.focus({ preventScroll: true });
    return to;
  }
  // ---- dialogs. One that is drawn again (a week ticked, its options in) changes in place: the same backdrop and box,
  // scrolled to where it was, with the focus and the caret, and no opening animation. ``key`` says which dialog it is:
  // the same key is the same dialog; without one, the same heading is. Any other dialog takes the open one's place in
  // the same box and starts at the top, as does one opened anew (``fresh``: its first drawing, before its data is in).
  let dlg = { key: "", n: 0, want: null };       // the open one; n: which opening; want: the control that had the focus before
  // where an element is in a dialog, to find it again in its next drawing: by id, data attributes or class
  function placeOf(m, el) {
    const data = Object.entries(el.dataset || {}).filter(([k]) => k !== "label");
    const sel = el.id ? `#${CSS.escape(el.id)}` : data.length ? el.tagName + data.map(([k, v]) => `[data-${k.replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())}="${CSS.escape(v)}"]`).join("")
      : el.tagName + (el.classList && el.classList[0] ? `.${CSS.escape(el.classList[0])}` : "");
    const all = [...m.querySelectorAll(sel)];
    return { sel, i: all.indexOf(el), n: all.length };
  }
  function atPlace(m, p) {
    const all = p ? m.querySelectorAll(p.sel) : [];
    return (all.length === p.n ? all[p.i] : p.n === 1 ? all[0] : null) || null;
  }
  // what the student did to the dialog on screen: where they scrolled, what they opened, where they type
  function keepDialog(m, inside) {
    const at = document.activeElement, all = [...m.querySelectorAll("*")];
    const k = { top: m.scrollTop, areas: all.filter((x) => x.scrollTop || x.scrollLeft).map((x) => ({ at: placeOf(m, x), top: x.scrollTop, left: x.scrollLeft })),
      open: all.filter((x) => x.tagName === "DETAILS" && x.open).map((x) => placeOf(m, x)),
      focus: inside && at !== m ? placeOf(m, at) : dlg.want, caret: null };
    if (inside && at !== m) try { if (at.selectionStart != null) k.caret = [at.selectionStart, at.selectionEnd]; } catch (e) { /* no caret in it */ }
    return k;
  }
  function putBack(m, k) {
    k.open.forEach((p) => { const x = atPlace(m, p); if (x) x.open = true; });
    m.scrollTop = k.top;
    k.areas.forEach((a) => { const x = atPlace(m, a.at); if (x) { x.scrollTop = a.top; x.scrollLeft = a.left; } });
  }
  function modal(html, o = {}) {
    const over = $("#overlay"), old = $("#overlay .modal"), inside = !!old && old.contains(document.activeElement);
    const key = o.key || ((/<h2[^>]*>([\s\S]*?)<\/h2>/.exec(html) || [])[1] || "").trim();
    const same = !!old && !!key && key === dlg.key;
    const box = old && old.isConnected === true && old.parentElement && old.parentElement.parentElement === over ? old : null;
    const kept = same && box ? keepDialog(box, inside) : null;
    const again = !kept && inside ? focusKey(document.activeElement) : "";
    const loose = !old || inside || (!!box && document.activeElement === document.body);      // (not while a question over it is answered)
    if (!old) modalFrom = document.activeElement;
    if (!same || o.fresh) dlg.n++;
    dlg.key = key; dlg.want = null;
    if (box) { if (!same) box.className = "modal"; box.innerHTML = html; }
    else over.innerHTML = `<div class="backdrop" data-act="modal-bg"><div class="modal" role="dialog" aria-modal="true" tabindex="-1">${html}</div></div>`;
    const m = box || $("#overlay .modal");
    // its name for a screen reader: its heading, not one in a text it shows (a quiz or a card sitting, or a chat's
    // drawing, has none: what its top line says)
    const title = m.setAttribute && ([...m.querySelectorAll("h2")].find((h) => !h.closest(".md"))
      || m.querySelector(".fc-top b, .st-top b, .cd-big-head b"));
    if (title) { if (!title.id) title.id = "modal-title"; m.setAttribute("aria-labelledby", title.id); } else if (m.removeAttribute) m.removeAttribute("aria-labelledby");
    if (Studia.picker) Studia.picker.scan(m);      // its day and time boxes now (not a moment later): the focus finds them
    if (kept && !o.fresh) putBack(m, kept); else if (box) m.scrollTop = 0;
    const auto = m.querySelector("[autofocus]");
    if (kept) {                          // drawn again: the control they are on, else the one to go on with
      const was = kept.focus ? atPlace(m, kept.focus) : null, can = was && !was.disabled;
      if (kept.focus && !can) dlg.want = kept.focus;            // (away while it loads or works: back with the next drawing)
      if (!loose) return;
      const el = can ? was : auto;
      (el || m).focus({ preventScroll: true });
      if (can && kept.caret) try { was.setSelectionRange(kept.caret[0], kept.caret[1]); } catch (e) { /* not every kind of box has a caret */ }
      return;
    }
    const twin = again ? m.querySelectorAll(again) : [];
    const el = auto || (twin.length === 1 ? twin[0] : null);
    if (el) el.focus({ preventScroll: true });
    else if (loose) m.focus({ preventScroll: true });     // Tab goes on inside the dialog, not in the page behind
  }
  // a dialog that waits for its data: ``const still = modalOpen()`` before asking; still() is false once it was closed,
  // opened anew or another one took its place, and then the answer is left alone (it would open it again)
  function modalOpen() {
    const n = dlg.n;
    return () => dlg.n === n && !!$("#overlay .modal");
  }
  // ---- the line in a dialog that says what it would use of the AI plan, for every such dialog: asked a moment after
  // the last change; the last number stays, greyed, until the new one is in; an answer to an earlier choice, or to a
  // dialog closed meanwhile, is left alone; one that failed leaves the line empty (not "Estimating…" for ever).
  // ``st`` is the dialog's state: st.est holds the answer, st.estFailed that there is none. ``html`` says the line,
  // ``ask`` asks (none: nothing to ask about), ``done`` runs after an answer that counts
  function costLine(st, { id, html, ask, done, ms = 250 }) {
    const n = st.estN = (st.estN || 0) + 1, still = modalOpen();
    clearTimeout(st.estTimer);
    st.estFailed = false;
    const paint = (wait) => { const el = $(`#${id}`); if (el) { el.innerHTML = html(); el.classList.toggle("wait", wait); } };
    paint(!!ask && !!st.est);
    if (!ask) return;
    st.estTimer = setTimeout(async () => {
      const r = await Promise.resolve(ask()).catch(() => null);
      if (n !== st.estN || !still()) return;
      st.est = (r && r.ok && r.estimate) || null; st.estFailed = !st.est;
      paint(false);
      if (done) done(st.est);
    }, ms);
  }
  function closeModal() {
    const had = $("#overlay").innerHTML;
    $("#overlay").innerHTML = "";
    dlg.n++; dlg.key = ""; dlg.want = null;
    if (had) refocus(modalFrom);
    modalFrom = null;
    const hook = Studia.onModalClose; Studia.onModalClose = null;   // a dialog waiting for an answer: closed = "no"
    if (hook) hook();
  }
  // A question in IEUStudia's own dialog, instead of the window's confirm() and prompt() boxes ("file:// says…", in
  // the browser's style): a title, plain text, Cancel and a clear main button (red for what can't be undone). Enter
  // answers with the main button (what can't be undone: with Cancel, which has the focus, so only its own red button
  // does it), Escape or a click beside the dialog with Cancel, and the focus goes back where it was. A key held down
  // from what opened the question never answers it. It opens over a dialog that is already open and leaves that one
  // as it is. Resolves true or false; asked for a line of text (``value``: what the box starts with), what was
  // typed, or null.
  // {title, text, keep, ok, cancel, danger, value, placeholder}: ``keep``, words of the text that stay whole on their
  // line (a time: "4.5–13.5 h" never split from its unit, as txAboutHTML keeps it). Called as Studia.ask (the page
  // tests answer it)
  let asking = null;               // the question open now: {box, answer}
  function ask(o) {
    if (asking) asking.answer(false);            // one at a time: a new one answers the one left open with Cancel
    const typing = o.value != null;
    return new Promise((resolve) => {
      const from = document.activeElement;
      const box = document.createElement("div");
      box.className = "backdrop ask-back"; box.id = "ask";
      box.innerHTML = `<div class="modal ask" role="alertdialog" aria-modal="true" aria-labelledby="ask-title"${o.text ? ' aria-describedby="ask-text"' : ""} tabindex="-1">
        <h2 id="ask-title">${esc(o.title)}</h2>${o.text ? `<p class="lead" id="ask-text">${keepWhole(o.text, o.keep)}</p>` : ""}
        ${typing ? `<input class="input" id="ask-value" autocomplete="off" spellcheck="false" value="${esc(o.value)}"${o.placeholder ? ` placeholder="${esc(o.placeholder)}"` : ""}>` : ""}
        <div class="actions"><button class="btn" data-ask="no">${esc(o.cancel || t("Cancel"))}</button>
          <button class="btn primary${o.danger ? " danger" : ""}" data-ask="yes">${esc(o.ok || t("OK"))}</button></div></div>`;
      document.body.appendChild(box);
      const me = asking = {
        box, danger: !!o.danger && !typing,
        answer(yes) {
          if (asking !== me) return;                 // (answered already: Enter, then the click it makes)
          asking = null;
          const input = typing ? box.querySelector("#ask-value") : null, typed = input ? input.value : "";
          box.remove();
          const back = from && from.isConnected && from !== document.body ? from : $("#overlay .modal");   // or the dialog under it
          if (back && back.focus) back.focus({ preventScroll: true });
          resolve(typing ? (yes ? typed : null) : !!yes);
        },
      };
      box.addEventListener("click", (e) => {
        const b = e.target.closest("[data-ask]");
        if (b) me.answer(b.dataset.ask === "yes");
        else if (e.target === box) me.answer(false);
      });
      const first = box.querySelector(typing ? "#ask-value" : me.danger ? "[data-ask='no']" : "[data-ask='yes']");
      if (first) { first.focus({ preventScroll: true }); if (typing) first.select(); }
    });
  }
  // the keys while a question is open: Enter and Escape answer it, Tab stays in it (true: the key was its own)
  function askKey(e) {
    if (!asking) return false;
    if (e.key === "Escape") { e.preventDefault(); asking.answer(false); return true; }
    const onButton = !!(e.target && e.target.closest && e.target.closest("#ask button"));
    // Enter held down on the × that asked "Remove this profile?" pressed Remove with its next repeat
    if (e.repeat && (e.key === "Enter" || (e.key === " " && onButton))) { e.preventDefault(); return true; }
    // (Enter on one of its buttons presses that button, as usual)
    if (e.key === "Enter" && !e.isComposing && !onButton) {
      e.preventDefault(); asking.answer(!asking.danger); return true;
    }
    if (e.key === "Tab") { trapTab(e, asking.box.querySelector(".modal")); return true; }
    return false;
  }

  // ---- a new version (the top bar's button, Settings → About, or the tray helper's notification)
  function onUpdate(e) {
    const was = (S.update || {}).state;
    S.update = { ...S.update, ...e };
    if (e.state === "downloading" && Studia.pace) {       // its speed and time left (setup.js), counted afresh per try
      if (was !== "downloading") Object.assign(S.update, { marks: null, began: 0, moved: 0, top: 0 });
      Studia.pace(S.update, e.done || 0, e.total || 0);
    }
    if (e.state === "downloading" && was === "downloading") { updateProgress(); return; }   // only the bar moves
    if ($("#update-modal") || e.state === "installing" || (e.state === "downloading" && was !== "downloading")) updateModal();
    else if (e.state === "error") toast(e.error, "error");
    renderTop();
    if (S.view.name === "settings") renderView();
  }
  const updatePc = (u) => (u.total ? Math.round((u.done / u.total) * 100) : 0);
  const updateText = (u, pc) => {
    const how = Studia.paceText ? Studia.paceText(u, u.done || 0, u.total || 0) : "";     // speed · time left, a stall
    return (u.total ? t("Downloading the new version · {pct} of {mb} MB", { pct: t.pct(pc / 100), mb: t.num(Math.round(u.total / 1e6)) }) : t("Downloading the new version…")) + (how ? ` · ${how}` : "");
  };
  // while it connects (the checksum file, the server's first answer) no event comes: the line is written again each
  // second all the same, so "Still connecting" and a stall show up when they are true
  setInterval(() => { if ((S.update || {}).state === "downloading" && $("#update-modal")) updateProgress(); }, 1000);
  // the download goes on: its bar and line change in place (drawing the dialog again replays its opening animation)
  function updateProgress() {
    const m = $("#update-modal"), bar = m && m.querySelector(".up-bar"), txt = m && m.querySelector(".up-txt");
    if (!bar || !txt) return;
    const u = S.update, pc = updatePc(u);
    bar.classList.toggle("indet", !u.total); bar.firstElementChild.style.width = `${pc}%`;
    txt.textContent = updateText(u, pc);
  }
  function updateModal() {
    const u = S.update || {};
    const pc = updatePc(u);
    const body = u.state === "installing"
      ? `<div class="callout info">${I("info")}<div>${u.mac
          ? t("IEUStudia closes now and the new version opens in a Finder window. Drag IEUStudia onto Applications, choose Replace, then open it again.")
          : t("Installing. IEUStudia restarts by itself in about a minute.")}</div></div>`
      : u.state === "downloading"
        ? `<div class="bar up-bar ${u.total ? "" : "indet"}"><i style="width:${pc}%"></i></div>
           <div class="dim sm up-txt" style="margin-top:6px">${updateText(u, pc)}</div>`
        : `${u.state === "error" ? `<div class="callout error">${I("alert-circle")}<div>${esc(u.error)}</div></div>` : ""}
           ${u.notes ? `<div class="update-notes md">${mdToHtml(u.notes)}</div>` : ""}`;
    const busy = u.state === "downloading" || u.state === "installing";
    modal(`<div id="update-modal"><h2>${t.html("IEUStudia {version} is available", { version: u.version })}</h2>
      <p class="lead">${t.html("You have {version}. About a minute; everything stays.", { version: u.current || (S.boot || {}).version || "" })}</p>
      ${body}
      <div class="actions">${busy ? (u.state === "downloading" ? `<button class="btn" data-act="update-cancel">${t("Cancel")}</button>` : "")
        : `<button class="btn ghost" data-act="update-page">${I("external", "sm")} ${t("Release page")}</button><span class="spacer"></span>
           <button class="btn" data-act="modal-close">${t("Later")}</button>
           ${u.can_install ? `<button class="btn primary" data-act="update-go">${I("download", "sm")} ${u.state === "error" ? t("Try again") : t("Update now")}</button>` : ""}`}</div></div>`);
  }
  // a menu under its button; the focus goes to its first item (a ring only after a key: a click shows none), so the
  // keyboard can use it as the Export menu (menuKey)
  function menu(anchor, items) {
    closeMenu();
    const r = anchor.getBoundingClientRect();
    const m = document.createElement("div");
    m.className = "menu"; m.id = "menu"; m.tabIndex = -1; m.setAttribute("role", "menu"); m._opener = anchor;
    m.innerHTML = items.map((it) => it === "-" ? "<hr>" : `<button role="menuitem" data-menu="${it.id}">${it.icon ? I(it.icon) : ""}<span>${esc(it.label)}${it.desc ? `<span class="d">${esc(it.desc)}</span>` : ""}</span></button>`).join("");
    document.body.appendChild(m);
    const w = m.offsetWidth, hgt = m.offsetHeight;
    m.style.left = Math.min(window.innerWidth - w - 8, r.left) + "px";
    m.style.top = (r.bottom + hgt + 8 > window.innerHeight ? r.top - hgt - 6 : r.bottom + 6) + "px";
    m.onclick = (e) => { const b = e.target.closest("[data-menu]"); if (b) { closeMenu(); const it = items.find((x) => x.id === b.dataset.menu); it && it.run(); } };
    (m.querySelector("[data-menu]") || m).focus({ preventScroll: true });
  }
  function closeMenu() { const m = $("#menu"); if (m) m.remove(); }
  // keys in an open menu (the Export menu's too): arrows, Home and End move in it; Escape closes it and goes back to
  // its button, as Shift+Tab before its first item does; Tab after its last item closes it and goes on after the button
  function menuKey(e) {
    const m = $("#menu"), at = document.activeElement;
    if (!m || !at || !m.contains(at)) return false;
    const items = [...m.querySelectorAll("button:not(:disabled), input:not(:disabled)")].filter((b) => b.offsetParent !== null);
    const i = items.indexOf(at);
    const to = (k) => { e.preventDefault(); const b = items[(k + items.length) % items.length]; if (b) b.focus(); return true; };
    if (e.key === "ArrowDown") return to(i + 1);
    if (e.key === "ArrowUp") return to(i < 0 ? -1 : i - 1);
    if (e.key === "Home") return to(0);
    if (e.key === "End") return to(-1);
    if (!(e.key === "Escape" || (e.key === "Tab" && (e.shiftKey ? i <= 0 : i === items.length - 1)))) return false;
    closeMenu();
    const back = refocus(m._opener);                                       // (drawn again since: the new one)
    if (e.key !== "Tab" || e.shiftKey || !back) e.preventDefault();        // Tab: the browser goes on from the button
    return true;
  }

  const NOTE_KINDS = () => [["notes", t("Study notes")], ["exam", t("Exam focus")], ["flashcards", t("Flashcards")]];
  const levelLabel = (v) => { const row = modelsFor().find(([k]) => k === v); return row ? row[1] : v; };   // "Sonnet", "Standard"
  async function claudeDialog() {
    const d = S.day; if (!d) return;
    const ai = S.system.ai || {}, local = ai.provider === "local";
    const images = ai.can_images !== false && !local;          // the offline model reads text only
    let tpl = "notes", slides = false, asked = 0, still = null;
    const draw = async () => {
      const n = ++asked;
      const est = await call("ai_estimate", d.day_key, slides && images);
      if (n !== asked || (still && !still())) return;          // a later choice, or it was closed meanwhile
      const e = est.ok ? est.estimate : { input: 0, output: 0, images: 0 };
      const have = (d.notes || []).find((n) => n.kind === tpl);
      const how = local ? `<div><b>${t("Offline model")}</b><span>${t("runs on this PC")}</span></div>`
        : isChatGPT(ai) ? "" : `<div><b>${esc(levelLabel(S.settings.ai_model || "sonnet"))}</b><span>${t("model (Settings → AI)")}</span></div>`;
      modal(`<h2>${I("ai")} ${t.html("Study notes with {ai}", { ai: aiName() })}</h2>
        <p class="lead">${t.html("Uses {plan}. Nothing runs until you press Generate.", { plan: aiPlan() })}</p>
        <div class="field"><label>${t("What should it write?")}</label><div class="seg">
          ${NOTE_KINDS().map(([k, l]) => `<button class="${tpl === k ? "on" : ""}" data-act="cl-tpl" data-val="${k}">${l}</button>`).join("")}</div></div>
        ${Studia.effortField || images ? `<details class="rd-more"><summary>${t("Options")}</summary>
        ${Studia.effortField ? `<div class="cp-opts">${Studia.effortField("notes", "chat", "", { big: local ? "" : Studia.effortBig.notes(e.input) })}</div>` : ""}
        ${images ? `<div class="set-row" style="border:0;padding:6px 0"><div class="txt"><div class="t">${t("Include slide images")}</div><div class="d">${t("Better formulas; uses more of your plan.")}</div></div>
          <input type="checkbox" class="switch" data-act="cl-slides" ${slides ? "checked" : ""} ${d.parts.some((p) => p.slides) ? "" : "disabled"}></div>` : ""}</details>` : ""}
        <div class="est">${local || !est.ok ? "" : `<div><b>≈${pagesOf(e.input)}</b><span>${t("to read")}</span></div><div><b>≈${pagesOf(e.output)}</b><span>${t("to write")}</span></div>`}${how}</div>
        ${have || local ? `<div class="callout info">${I("info")}<div>${have ? t("Generating again replaces the saved ones.")
          : t("Runs on this PC: a few minutes a lecture with an NVIDIA card.")}</div></div>` : ""}
        <div class="actions"><button class="btn" data-act="modal-close">${t("Cancel")}</button>${have ? `<button class="btn" data-act="cl-open">${I("file-text", "sm")} ${t("Show them")}</button>` : ""}
          <button class="btn primary" data-act="cl-go">${I("ai", "sm")} ${have ? t("Generate again") : t("Generate")}</button></div>`, { key: "notes" });
      still = still || modalOpen();
    };
    window.__cl = { set tpl(v) { tpl = v; draw(); }, set slides(v) { slides = v; draw(); },
      open: () => { closeModal(); S.notesKind = tpl; renderNotes(); const el = $("#notes-slot"); if (el) el.scrollIntoView({ behavior: "smooth", block: "start" }); },
      go: () => { closeModal(); call("ai_notes", d.day_key, tpl, slides && images, Studia.effortPick ? Studia.effortPick("notes") : "").then((r) => { if (!r.ok) toast(r.error, "error"); }); } };
    await draw();
  }

  window.LSRender = { md: mdToHtml, tex: texToHtml };   // renderer hooks (used by the UI tests)

  // ------------------------------------------------------------------ actions
  const A = {
    "open-target": (el) => { S.navigated = true; openTarget(el.dataset.target); },     // what a reminder is about
    go: (el) => { S.navigated = true; go(el.dataset.view === "course" ? { name: "course", courseId: el.dataset.id, tab: el.dataset.tab || undefined } : { name: el.dataset.view }); },
    back: () => {               // where you came from, scrolled where you were
      const f = S.view.from || { name: "home" };
      go({ ...f, jumpWeek: false });
      if (f.scroll) $("#view").scrollTo({ top: f.scroll, behavior: "instant" });
    },
    // while one runs or waits, asking again only makes the rest of it yours (api.py): what the page shows of it stays
    // (F5, or a click on the waiting label, replaced it with "Syncing…", and Stop waiting was gone)
    sync: () => {
      if (S.sync.running || (S.content || {}).offline) { call("sync"); return; }
      S.sync = { running: true, message: "", error: "" }; renderTop(); if (S.view.name === "home") renderView(); call("sync");
    },
    "sync-stop": async () => {                  // said at once: the wait ends at its next look, a few seconds at most
      S.stopping = true; renderTop(); if (S.view.name === "home") renderView();
      const r = await call("sync_stop");
      if (!r.ok) { S.stopping = false; renderTop(); toast(r.error, "error"); }
    },
    sel: (el) => { el.checked ? S.selected.add(el.dataset.id) : S.selected.delete(el.dataset.id); updateSelectionUI(); },
    "sel-day": (el) => { const card = el.closest(".day"); $$(".rec .check:not(:disabled)", card).forEach((cb) => { cb.checked = el.checked; el.checked ? S.selected.add(cb.dataset.id) : S.selected.delete(cb.dataset.id); }); updateSelectionUI(); },
    "select-new": (el) => {
      const cs = el.dataset.id ? S.courses.filter((c) => c.id === el.dataset.id) : S.courses;
      cs.forEach((c) => c.days.forEach((d) => {
        if (c.show_mode === "mine" && d.mine === false) return;   // other sections: never auto-selected
        d.recordings.forEach((r) => { if (r.is_new && selectable(r) && r.status !== "done") S.selected.add(r.id); });
      }));
      syncChecks();
    },
    "tx-selected": async () => { const ids = [...S.selected]; if (!ids.length) return; S.selected.clear(); syncChecks(); const r = await call("transcribe", ids); if (!r.ok) toast(r.error, "error"); else toast(t.n(r.queued, "{n} recording added to the queue", "{n} recordings added to the queue"), "info"); },
    "tx-day": async (el) => { const r = await call("transcribe_day", el.dataset.day); if (!r.ok) toast(r.error, "error"); else if (!r.queued) toast(t("Nothing left to transcribe for this day."), "info"); },
    "tx-new": async () => {     // Home: every new recording of your sections
      const ids = newRecs().flatMap(newToDo);
      if (!ids.length) return;
      const r = await call("transcribe", ids);
      if (!r.ok) toast(r.error, "error"); else toast(t.n(r.queued, "{n} recording added to the queue", "{n} recordings added to the queue"), "info");
    },
    retry: (el) => call("transcribe", [el.dataset.id]),
    // a Mac's GPU couldn't: this lecture once on the processor with the same model (Settings stay as they are)
    "tx-cpu": async (el) => {
      const r = await call("transcribe", [el.dataset.id], true);
      if (!r.ok) toast(r.error, "error");
      else if (r.queued) toast(cpuTurbo() ? t("Transcribing on the processor: it can take about 3 times the lecture's length.") : t("Transcribing on the processor: it takes much longer than on the graphics processor."), "info");
    },
    // a Mac on Small since 5.0.1 (or on Medium before 5.1.1: data-key mac_medium_moved) moved to Fast & accurate, said
    // once on Home (config.raise_mac_model, config.move_mac_hidden)
    "mac-raised-ok": async (el) => {
      const key = (el && el.dataset && el.dataset.key) === "mac_medium_moved" ? "mac_medium_moved" : "mac_model_raised";
      const r = await call("update_settings", { [key]: "done" });
      if (!r.ok) { toast(r.error, "error"); return; }
      S.settings = r.settings; renderView();
    },
    cancel: (el) => call("cancel", el.dataset.id),
    "cancel-all": async () => {
      const n = new Set((S.queue || []).map((j) => j.day || j.id)).size;          // lectures, not their parts
      if (n > 1 && !(await Studia.ask({ title: t("Cancel all {n} lectures in the queue?", { n }), text: t("To stop for a while instead, use Pause."),
        ok: t("Cancel all"), cancel: t("Keep them"), danger: true }))) return;
      call("cancel", null);
    },
    "queue-pause": async () => { const r = await call("queue_pause", !S.paused); if (r.ok) { S.paused = r.paused; S.pauseNote = ""; renderQueue(); } },   // (the student's own pause has no note)
    "queue-first": async (el) => { const r = await call("queue_first", el.dataset.id); if (r.ok) toast(t("Moved to the front of the queue."), "info"); },
    "queue-toggle": () => { S.qList = !S.qList; renderQueue(); },
    "queue-expand": () => (S.qpOpen ? closePane() : openPane()),
    "qp-close": () => closePane(),
    "qp-open": (el) => { closePane(); openDay(el.dataset.day); },
    "qp-fin": (el) => qpFinToggle(el),
    "bg-settings": () => Studia.settingsGo("set-bg"),        // (Settings: General)
    "status-menu": (el) => statusMenu(el),
    "usage-settings": () => Studia.settingsGo("set-usage"),  // (Settings: About, the counts' switch)
    "open-day": (el) => openDay(el.dataset.day),
    "sr-open": (el) => openHit(S.search.items[+el.dataset.i], +el.dataset.m, S.search.q),
    "qs-open": (el) => { const q = QS.q; const it = QS.items[+el.dataset.i]; quickAllClear(); openHit(it, +el.dataset.m, q); },
    "qs-place": (el) => { const p = Studia.placeAt(+el.dataset.i); quickAllClear(); if (p) p.run(); },     // (places.js)
    "qs-all": () => quickAll(),
    "qs-fix": (el) => { const inp = $("#qs-input"); if (inp) { inp.value = el.dataset.q; inp.focus(); } runQuick(el.dataset.q); },
    "search-again": (el) => { const box = $("#search-q"); if (box) box.value = el.dataset.q; rememberSearch(el.dataset.q); runSearch(el.dataset.q, true); if (box) box.focus(); },
    "search-forget": (el) => {
      keepRecent(el.dataset.q ? recentSearches().filter((x) => x !== el.dataset.q) : []);
      const b = $("#search-browse"); if (b) b.innerHTML = browseHTML();
    },
    "search-kind": (el) => { S.search.kind = el.dataset.kind || ""; S.search.limit = PAGE; runSearch(S.search.q, true); $("#view").scrollTo({ top: 0, behavior: "instant" }); },
    "search-more": () => { S.search.limit = (S.search.limit || PAGE) + 2 * PAGE; runSearch(S.search.q, true); },
    "search-course": (el) => { S.search.course = el.value || ""; runSearch(S.search.q, true); },
    "search-widen": () => { S.search.kind = ""; S.search.course = ""; runSearch(S.search.q, true); },
    "search-clear": () => { const box = $("#search-q"); if (box) { box.value = ""; box.focus(); } runSearch(""); },
    "find-fix": (el) => { const f = $("[data-act='find']"); if (f) { f.value = el.dataset.q; f.focus(); } S.dayFind = el.dataset.q; S.dayFindSome = false; refreshFind(); },
    url: async (el) => {                       // no browser could be started: said, and the link is copied
      const r = await call("open_url", el.dataset.url);
      if (!r.ok && r.error) toast(r.error, r.copied ? "info" : "error");
    },
    "update-open": () => updateModal(),
    "update-page": () => Studia.said(call("open_url", (S.update || {}).page || "https://github.com/mirzaisi/IEUStudia/releases/latest")),
    "update-go": async () => {
      // its speed and time left counted afresh from this click (a Try again kept the last try's start: "Still
      // connecting" at once)
      S.update = { ...S.update, state: "downloading", done: 0, total: 0, error: "", marks: null, began: Date.now(), moved: 0, top: 0 };
      updateModal();
      const r = await call("update_install");
      if (!r.ok) { S.update = { ...S.update, state: "error", error: r.error }; updateModal(); }
    },
    "update-cancel": () => call("update_cancel"),
    "update-check": async (el) => {
      el.disabled = true;
      const r = await call("update_check");
      if (r.ok) {
        S.update = { ...S.update, ...r, state: "" };
        if (r.error) toast(t("Couldn't look for a new version: {error}", { error: r.error }), "error");
        else if (!r.available) toast(t("You have the newest version."), "success");
      }
      else toast(r.error, "error");
      renderTop(); if (S.view.name === "settings") renderView();
    },
    ts: (el) => Studia.said(call("open_url", `${el.dataset.url}&start=${Math.floor(+el.dataset.t)}`)),
    // a moment played here (player.js); without the player, on Panopto as before
    "ts-play": (el) => (playHere() && S.day ? Studia.player.open(S.day.day_key, +el.dataset.part, +el.dataset.t)
      : el.dataset.url ? A.ts(el) : jumpTo(+el.dataset.part, +el.dataset.t)),
    "copy-moment": async (el) => {     // for a study group: each classmate opens it on Panopto with their own login
      const d = S.day; if (!d) return;
      const p = d.parts.find((x) => x.index === +el.dataset.part) || {};
      const sec = Math.floor(+el.dataset.t), ts = `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;
      const iso = d.day_key.split("|")[1] || "";
      const text = `${d.course.code} · ${/^\d{4}-\d{2}-\d{2}$/.test(iso) ? shortDate(iso) : d.date_label}${d.parts.length > 1 ? ` · ${t("Part {n}", { n: p.index })}` : ""}, ${ts}: ${p.viewer_url}&start=${sec}`;
      copied(await call("copy_text", text), text, t("Link copied. Classmates open it on Panopto with their own IEU login."));
    },
    jump: (el) => jumpTo(+el.dataset.part, +el.dataset.t),
    zoom: (el) => { $("#overlay").innerHTML = `<div class="lightbox" data-act="modal-close"><img src="${esc(el.dataset.src)}"></div>`; },
    "scr-again": () => screensAgainDialog(),
    "scr-again-go": (el) => screensAgainGo(el.dataset.all === "1"),
    "scr-only": () => { S.screensOnly = !S.screensOnly; renderView(); const h = $("#part-1"); if (h && S.screensOnly) h.scrollIntoView({ block: "start", behavior: "instant" }); },
    "scr-read": (el) => { S.screensOnly = false; renderView(); setTimeout(() => jumpTo(+el.dataset.part, +el.dataset.t), 30); },
    "scr-play": (el) => { if (Studia.player && Studia.player.open && S.day) Studia.player.open(S.day.day_key, +el.dataset.part, +el.dataset.t); },
    "show-mode": async (el) => { const r = await call("set_course_prefs", el.dataset.id, { show_mode: el.dataset.mode }); if (r.ok) { setCourses(r.courses); renderView(); } },
    "mark-seen": async (el) => { const r = await call("mark_seen", el.dataset.id || null); if (r.ok) { setCourses(r.courses); renderSidebar(); renderView(); } },
    "toggle-others": (el) => { S.expanded.has(el.dataset.id) ? S.expanded.delete(el.dataset.id) : S.expanded.add(el.dataset.id); renderView(); },
    "open-folder": (el) => Studia.said(call("open_course_folder", el.dataset.id)),
    "open-output": async () => { const r = await call("open_output"); if (!r.ok) toast(r.error, "error"); },
    file: (el) => Studia.said(call("open_file", S.day.day_key, el.dataset.what)),
    claude: () => claudeDialog(),
    "ai-cancel": () => call("ai_cancel"),
    "cl-tpl": (el) => { window.__cl.tpl = el.dataset.val; },
    "cl-slides": (el) => { window.__cl.slides = el.checked; },
    "cl-go": () => window.__cl.go(),
    "cl-open": () => window.__cl.open(),
    "notes-kind": (el) => { S.notesKind = el.dataset.val; renderNotes(); },
    // the lecture's own flashcards in the course's deck (practice.js), so their grades keep their schedule
    "cards-practise": () => { if (S.day && Studia.practice) Studia.practice.study(S.day.course.id, { days: [S.day.day_key] }); },
    "day-quiz": () => { if (S.day && Studia.practice) Studia.practice.quizDialog(S.day.course.id, { mode: "lecture", day: S.day.day_key }); },
    mark: async (el) => {
      const on = !el.classList.contains("on"), first = !((S.day || {}).marks || []).length;
      const saved = await setMark(+el.dataset.part, +el.dataset.t, on);      // "Marked." only once it is saved
      if (saved && on && first) toast(t("Marked. Your marks are listed at the top of this page."), "success");
    },
    "mark-note": async (el) => {
      const m = ((S.day || {}).marks || []).find((x) => x.id === el.dataset.id && Math.abs(x.t - +el.dataset.t) < 0.05);
      if (!m) return;
      const note = await Studia.ask({ title: t("A note for this passage"), text: t("Only for you: it's shown with your mark."), value: m.note || "", ok: t("Save") });
      if (note != null) setMark(m.part, m.t, true, note.trim());
    },
    "mark-del": (el) => {
      const m = ((S.day || {}).marks || []).find((x) => x.id === el.dataset.id && Math.abs(x.t - +el.dataset.t) < 0.05);
      if (m) setMark(m.part, m.t, false);
    },
    "marks-ask": () => {      // a chat about this lecture that starts with the passages you marked
      const d = S.day; if (!d || !(d.marks || []).length) return;
      const quote = (m) => `"${m.text.slice(0, 140)}${m.text.length > 140 ? "…" : ""}"`;
      const lines = d.marks.map((m) => "- " + (m.note ? t("Part {part}, {time}: {quote} (my note: {note})", { part: m.part, time: m.ts, quote: quote(m), note: m.note })
        : t("Part {part}, {time}: {quote}", { part: m.part, time: m.ts, quote: quote(m) })));
      A["ask-day"]();
      S.chat.input = t("I marked these passages of the lecture. Explain each one clearly, with what I need to know about it:") + "\n" + lines.join("\n");
      const ta = $("#chat-input"); if (ta) { ta.value = S.chat.input; autosize(ta); }
    },
    "ask-day": () => {
      const d = S.day; if (!d) return;
      if (Studia.askDraft) { Studia.askDraft(d.course, { kind: "day", day_key: d.day_key }); return; }     // (chatauto.js)
      const iso = d.day_key.split("|")[1] || "";
      startDraft({ course_id: d.course.id, course_code: d.course.code, days: [d.day_key], focus: "full", slides: false,
        labels: [{ key: d.day_key, n: 1, label: /^\d{4}-\d{2}-\d{2}$/.test(iso) ? shortDate(iso) : d.date_label, kind: d.kind === "lab" ? t("Lab") : t("Lecture"), long: d.date_label }],
        model: S.settings.ai_model || "sonnet" });
    },
    "ask-course": (el) => Studia.askNew && Studia.askNew(el.dataset.id),
    "chat-new": () => Studia.askNew && Studia.askNew(),
    "chat-open": (el) => openChat(el.dataset.id),
    "chat-suggest": (el) => sendChat(el.dataset.text),
    "chat-stop": () => { if (S.chat.data) call("chat_stop", S.chat.data.id); },
    // (5.1.0, D4) the answer as clean plain text (chat_copy_answer: no "**", "##", "$$" or drawing code when it is
    // pasted in Word or WhatsApp); an answer the app can't read back (not saved yet, the preview) copies as written
    "chat-copy": async (el) => {
      const c = S.chat.data, m = c && c.messages.find((x) => x.seq === +el.dataset.seq); if (!m) return;
      const done = t("Answer copied."), r = await call("chat_copy_answer", c.id, m.seq);
      if (r && (r.ok || r.text)) { copied(r, r.text || "", done); return; }
      copied(await call("copy_text", m.text), m.text, done);
    },
    "chat-retry": async (el) => {      // replaces the failed answer instead of asking the question twice
      const c = S.chat.data; if (!c || c.running || S.chat.sending) return;
      c.asked = {};                    // the failed question's record: the one asked again says its own (askedWith)
      const mark = chatEvents;
      S.chat.sending = true; renderComposerBtn();      // (no question from the box meanwhile: chat.py holds the chat too)
      const r = await call("chat_retry", c.id, +el.dataset.seq);
      S.chat.sending = false;
      if (!r.ok) { toast(r.error, "error"); if (chatOn()) renderComposerBtn(); return; }
      if (S.chat.data !== c) { if (chatOn()) renderComposerBtn(); return; }
      askedAgain(c, r, mark);          // (an event of the new answer may have come first)
      if (chatOn()) { renderChatMsgs(true); renderComposerBtn(); }
    },
    "chat-jump": (el) => jumpDown(el),
    "chat-quote-x": (el) => {                        // (its own ×: that one goes, the others stay)
      if (S.chat.id) {
        const i = el && el.dataset && el.dataset.i != null ? +el.dataset.i : -1, rest = quotesOf(S.chat.id).filter((_, j) => i >= 0 && j !== i);
        if (rest.length) S.chat.quotes[S.chat.id] = rest; else delete S.chat.quotes[S.chat.id];
      }
      renderQuote();
      const ta = $("#chat-input"); if (ta) ta.focus();
    },
    "ai-use-show": async () => {
      const r = (await call("ai_usage")) || { ok: false };
      S.aiUse = r.ok ? r : { error: r.error || t("Could not read it.") };
      const el = $("#set-aiuse"); if (el) el.outerHTML = aiUseHTML();
    },
    "chat-rename": async () => {
      const c = S.chat.data; if (!c) return;
      const name = await Studia.ask({ title: t("Name this chat"), value: c.title || "", ok: t("Rename") }); if (name == null) return;
      const r = await call("chat_update", c.id, { title: name });
      if (!r.ok) { toast(r.error, "error"); return; }
      c.title = r.chat.title; renderChatHead(); loadChats();
    },
    "chat-menu": (el) => menu(el, [
      { id: "rename", icon: "pencil", label: t("Rename"), run: () => A["chat-rename"]() },
      ...((x) => (x.read || x.wrote ? [{ id: "tokens", icon: "zap", label: t("Tokens in this chat"),
        desc: t("{read} read · {wrote} written", { read: fmtK(x.read), wrote: fmtK(x.wrote) }),
        run: () => toast(`${t("This chat so far")}: ${tokLine(x)}`, "info") }] : []))(chatTokens(S.chat.data)),
      "-",
      { id: "delete", icon: "x", label: t("Delete chat"), run: async () => {
        if (!(await Studia.ask({ title: t("Delete this chat?"), text: t("This cannot be undone."), ok: t("Delete"), danger: true }))) return;
        const r = await call("chat_delete", S.chat.data.id);
        if (!r.ok) { toast(r.error, "error"); return; }
        delete S.chat.inputs[S.chat.id]; S.chat.input = "";
        S.chat.id = null; S.chat.data = null; if (S.view.name === "chat") S.view = { name: "chat" };
        renderChatMain(); loadChats();
      } },
    ]),
    // a file's page in an answer ("[Week11_Student.pdf p.2]"): the chat's file viewer, at that page (chatfiles.js)
    "cite-file": (el) => { if (Studia.chatOpenCite) Studia.chatOpenCite(el.dataset.name || "", +el.dataset.page || 1); },
    // another lecture's moment by the label its passage came with ("[lecture Wed 23 Sep 08:42 recording, 07:40]"): that
    // passage (an answer's usage.sources) has its day and recording; else the course's class day of that date and its
    // part that started then
    "cite-rec": async (el) => {
      const sec = +el.dataset.t || 0, m = /(\d{1,2})\s+(\p{L}+)/u.exec(el.dataset.day || ""), start = el.dataset.start || "";
      if (!m) return;
      const MON = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], mon = m[2].slice(0, 3).toLowerCase();
      const isoOf = (key) => String(key || "").split("|")[1] || "";
      const same = (iso) => { const d = /^\d{4}-(\d{2})-(\d{2})$/.exec(iso || ""); return !!d && +d[2] === +m[1] && (!MON.includes(mon) || MON[+d[1] - 1] === mon); };
      const c = S.chat.data || {};
      const src = (c.messages || []).flatMap((x) => (x.usage || {}).sources || []).filter((s) => s && s.kind === "lecture" && same(isoOf(s.day_key)));
      const hit = src.find((s) => Math.abs(+s.t - sec) < 2);
      if (hit) { await openDay(hit.day_key, false, { t: sec, id: hit.delivery_id }); return; }
      const day = (((S.courses || []).find((x) => x.id === c.course_id) || {}).days || []).find((x) => same(x.date || isoOf(x.day_key)));
      const key = (src[0] || {}).day_key || (day && day.day_key);
      if (!key) { toast(t("That class day is no longer in your library."), "warning"); return; }
      await openDay(key);
      const part = S.day && S.day.day_key === key ? (S.day.parts || []).find((x) => String(x.time_range || "").startsWith(start)) : null;
      setTimeout(() => jumpTo(part ? part.index : null, sec), 60);
    },
    cite: async (el) => {
      const sec = +el.dataset.t, part = +el.dataset.p || 1, L = +el.dataset.l || 1;
      const side = !!(el.closest && el.closest("#chat-panel"));        // an answer in the panel beside the page
      if (S.view.name === "day" && !side) { closeModal(); jumpTo(part, sec); return; }   // timestamps in study notes and flashcards
      const c = S.chat.data; if (!c) return;
      // (the lecture the answer meant, when it was saved with it: Add week may have numbered them anew since)
      const day = el.dataset.key ? c.days.find((x) => x.key === el.dataset.key) : c.days[L - 1] || c.days[0];
      if (!day || day.gone) { toast(t("That class day is no longer in your library."), "warning"); return; }
      // (that lecture is the page beside the panel: its transcript, or its player, goes there; the chat stays)
      if (side && S.view.name === "day" && S.day && S.day.day_key === day.key) { jumpTo(part, sec); return; }
      if (side && S.view.name === "player" && S.view.dayKey === day.key && Studia.player && Studia.player.open) { Studia.player.open(day.key, part, sec); return; }
      await openDay(day.key); setTimeout(() => jumpTo(part, sec), 60);
    },
    "menu-day": (el) => dayMenu(el),
    "menu-copy": (el) => menu(el, [
      { id: "notes", icon: "book", label: t("Study notes prompt + transcript"), desc: t("Paste into ChatGPT or Claude"), run: () => copyAI("notes") },
      { id: "exam", icon: "star", label: t("Exam focus prompt + transcript"), run: () => copyAI("exam") },
      { id: "flash", icon: "list-checks", label: t("Flashcards prompt + transcript"), run: () => copyAI("flashcards") },
      "-",
      { id: "plain", icon: "copy", label: t("Transcript only"), run: () => copyAI("plain") },
      { id: "course", icon: "library", label: t("Whole course (all lectures)"), desc: t("Study notes prompt + every transcribed day"), run: () => copyAI("notes", "course:" + S.day.course.id) },
    ]),
    "menu-more": (el) => menu(el, [
      { id: "ready", icon: "zap", label: t("Get lectures ready"), desc: t("Transcribe every lecture not done yet and download the files (asks first)"), run: () => A["full-sync"]() },
      { id: "file", icon: "file-audio", label: t("Transcribe a file from this PC…"), desc: t("Any audio/video file"), run: async () => { const r = await call("transcribe_local_file"); if (r.ok && r.queued) toast(t.n(r.queued, "{n} file added to the queue", "{n} files added to the queue")); } },
      { id: "out", icon: "folder-open", label: t("Open IEUStudia folder"), run: () => A["open-output"]() },
      ...(A["cx-open"] ? [{ id: "export", icon: "archive", label: t("Export for AI chat"), desc: t("All your courses, as a zip"), run: () => A["cx-open"]({ dataset: { id: "" } }) }] : []),
      { id: "set", icon: "settings", label: t("Settings"), run: () => go({ name: "settings" }) },
    ]),
    set: async (el) => saveSetting({ [el.dataset.key]: el.dataset.val }),
    "set-size": (el) => saveSetting({ text_size: +el.dataset.val }),
    // the language: Python switches at once; the page reloads to draw everything in it (where you were: Settings)
    "set-lang": async (el) => {
      const r = await call("set_language", el.dataset.val);
      if (!r.ok) { toast(r.error, "error"); return; }
      const was = t.lang();
      t.load(r);
      if (r.lang === was) { if (S.mode === "setup") render(); else renderView(); return; }    // only the choice moves (the setup has no #view)
      if (S.mode === "setup") { render(); Studia.relabelSetup(); return; }     // drawn in it at once; this PC's check re-read, the choices kept
      try { sessionStorage.setItem("studia-view", JSON.stringify(S.view)); } catch (e) { /* storage may be unavailable */ }
      location.reload();
    },
    "set-bool": async (el) => saveSetting({ [el.dataset.key]: el.checked }),
    "set-sel": async (el) => saveSetting({ [el.dataset.key]: el.dataset.key === "min_duration_s" ? +el.value : el.value }),
    "my-section": async (el) => { const r = await call("set_course_prefs", el.dataset.id, { my_section: el.value, show_mode: "mine" }); if (r.ok) { setCourses(r.courses); renderView(); } },
    "pick-folder": async () => { const r = await call("pick_folder"); if (r.ok && r.path) { await saveSetting({ output_dir: r.path }); if (S.mode === "setup") render(); } },
    signout: async () => {
      if (!(await Studia.ask({ title: t("Sign out?"), text: t("The stored password is removed from this PC. Your courses and transcripts stay here."),
        ok: t("Sign out"), danger: true }))) return;
      const r = await call("sign_out");
      if (r.profiles) S.profiles = r.profiles;
      S.mode = "signin"; S.signin = { busy: false, error: "" }; render();
    },
    "menu-profile": (el) => menu(el, [
      ...S.profiles.map((x) => ({ id: "p:" + x.id, icon: x.active ? "check" : "user", label: x.name || x.username || t("New profile"),
        desc: [x.student_number, x.active ? t("open now") : x.has_login ? "" : t("signed out")].filter(Boolean).join(" · "), run: () => switchProfile(x) })),
      ...(S.profiles.length ? ["-"] : []),
      { id: "add", icon: "plus", label: t("Add another account…"), desc: t("Its courses and transcripts stay separate"), run: () => addAccountDialog() },
      { id: "manage", icon: "users", label: t("Manage profiles"), run: () => Studia.settingsGo("set-profiles") },
      { id: "signout", icon: "logout", label: t("Sign out"), run: () => A.signout() },
    ]),
    "profile-add": () => addAccountDialog(),
    "profile-switch": (el) => switchProfile(S.profiles.find((x) => x.id === el.dataset.id)),
    "profile-remove": async (el) => {
      const x = S.profiles.find((p) => p.id === el.dataset.id); if (!x) return;
      const who = x.name || x.username;
      if (!(await Studia.ask({ title: who ? t("Remove the profile of {name} from this PC?", { name: who }) : t("Remove this profile from this PC?"),
        text: t("Its library, transcripts, chats and stored password on this PC are deleted. Files already saved in its IEUStudia folder stay."),
        ok: t("Remove"), danger: true }))) return;
      const r = await call("profile_remove", x.id);
      if (!r.ok) { toast(r.error, "error"); return; }
      S.profiles = r.profiles; toast(t("Profile removed"), "success");
      if (S.view.name === "settings") renderView();
      renderSidebar();
    },
    logs: () => Studia.said(call("open_logs")),
    "problem-report": () => reportProblem(),
    reload: () => location.reload(),
    peek: (el) => { const p = $("#" + (el.dataset.for || "si-pass")); if (p) p.type = p.type === "password" ? "text" : "password"; },
    "modal-close": () => closeModal(),
    "modal-bg": (el, e) => { if (e.target === el) closeModal(); },
  };
  // what the other UI files may use (their actions go into A, their views into Studia.views)
  Object.assign(Studia, { S, call, esc, I, SPIN, fmtDur, rel, pct, toast, modal, modalOpen, costLine, closeModal, chatGo, chatHeld: () => heldAt != null, ask, menu, go, render,
    renderView, renderSidebar, renderTop, renderNotes, openDay, jumpTo, emptyHTML, skeleton, mdToHtml, startDraft, dayCardHTML,
    newHTML, courseHTML, heroHTML, syncChecks, updateSelectionUI, A, shortDate, fmtK, pagesOf, pagesTok, limitsHTML, isReal: () => REAL,
    aiName, aiPlan, aiHint, isChatGPT, modelsFor, heavyAnswer, afterBoot, openTarget, runSearch, setCourses, findCourse, courseSub, copyAI,
    otherSection, oddMark, topNotes, warnText, lidLine, longBatchText, reportProblem, renderChatHead, renderChatMsg, renderChatMsgs, renderComposerBtn, questionUsage, askedAgain, sendChat, chatOn, panelOn, renderPanel, openChat, loadChats, trapTab, inRequests, silentTip, silentPill, applyTheme, aiBtn, whyOff, settingsSections, aiOffAsk,
    txTime, txSpan, txWorkSpan, txAbout, txAboutHTML, txTag, txTitle, txHours, dayAudio, daysAudio, recsAudio,
    newToDoCount: () => newRecs().reduce((n, g) => n + newToDo(g).length, 0) });
  async function saveSetting(patch) {
    const r = await call("update_settings", patch);
    if (!r.ok) { toast(r.error, "error"); return; }
    S.settings = r.settings; applyTheme();
    if (r.note) toast(r.note, "info");          // (a speech model chosen while a lecture runs with another: api._model_note)
    if (S.view.name === "settings") renderView();
  }
  async function copyAI(template, scope) {
    const r = await call("copy_for_ai", scope || S.day.day_key, template);   // (refused: its text comes back to copy by hand)
    copied(r, r.text || "", t("Copied {chars} characters. Paste it into ChatGPT or Claude.", { chars: t.num(r.chars || 0), k: dec((r.tokens || 0) / 1000, 1) }));
  }
  // a copy: said done, or, when the clipboard refused it, the Copy failed dialog with the text to copy by hand
  // (setup.js, as the connection steps have it); without the text, its error
  function copied(r, text, done) {
    if (Studia.copied) { Studia.copied(r, text, done); return; }
    toast(r.ok ? done : r.error || t("Copy failed"), r.ok ? "success" : "error");
  }
  function jumpTo(part, sec, deliveryId) {
    if (S.day && screensOnly(S.day)) { S.screensOnly = false; renderView(); }   // a moment is read in the transcript, as scr-read does
    let paras = $$(".para");
    if (deliveryId && S.day) { const p = S.day.parts.find((x) => x.id === deliveryId); if (p) part = p.index; }
    if (part) paras = paras.filter((p) => +p.dataset.part === part);
    let k = 0;                                   // the paragraph containing sec; in a gap, the nearer one
    paras.forEach((p, i) => { if (+p.dataset.t <= sec + 0.5) k = i; });
    const cur = paras[k], next = paras[k + 1];
    if (cur && next && sec > +cur.dataset.e && +next.dataset.t - sec < sec - +cur.dataset.e) k += 1;
    const best = paras[k];
    if (!best) return;
    // Jump at once (not smoothly) and re-align while slide images above it load; stop if the user scrolls.
    let cancelled = false;
    const cancel = () => { cancelled = true; };
    const events = ["wheel", "pointerdown", "keydown", "touchstart"];
    events.forEach((ev) => window.addEventListener(ev, cancel, { once: true, passive: true }));
    const align = () => { if (!cancelled && best.isConnected) best.scrollIntoView({ block: "center", behavior: "instant" }); };
    align();
    [100, 300, 700, 1300, 2200].forEach((ms) => setTimeout(align, ms));
    setTimeout(() => events.forEach((ev) => window.removeEventListener(ev, cancel)), 2300);
    best.classList.remove("flash"); void best.offsetWidth; best.classList.add("flash");
  }

  // ------------------------------------------------------------------ DOM wiring
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#menu") && !e.target.closest("[data-act^='menu-']")) closeMenu();
    const el = e.target.closest("[data-act]");
    if (!el) return;
    // dropdowns act on "change" only: handling their click re-rendered the page and closed the list
    if (el.tagName === "SELECT" || el.tagName === "OPTION") return;
    if (el.tagName === "INPUT" && el.type !== "button" && !["sel", "sel-day", "set-bool", "cl-slides", "draft-slides", "plan-mark", "cu-pick", "cu-mats", ...(Studia.inputActs || [])].includes(el.dataset.act)) return;
    if (el.dataset.aiOff) { aiOffAsk(el.dataset.aiOff === "plans"); return; }        // an AI button without its AI (aiBtn)
    if (el.dataset.why) { toast(el.dataset.why, "info"); return; }                   // greyed out for another reason (whyOff)
    const fn = A[el.dataset.act];
    if (fn && !el.disabled) fn(el, e);
  });
  document.addEventListener("change", (e) => {
    const el = e.target.closest("select[data-act]");
    if (el && A[el.dataset.act]) A[el.dataset.act](el, e);
  });
  document.addEventListener("input", (e) => {
    const el = e.target;
    if (el.dataset && el.dataset.act === "search") runSearch(el.value);
    if (el.dataset && el.dataset.act === "qs") runQuick(el.value);
    if (el.dataset && el.dataset.act === "find") { S.dayFind = el.value; S.dayFindSome = false; refreshFind(); }
    if (el.dataset && Studia.inputs[el.dataset.act]) Studia.inputs[el.dataset.act](el, e);   // (the other UI files' filters)
    if (el.id === "chat-input") { S.chat.input = el.value; autosize(el); }
  });
  // the quick box's results show while it has the focus (a click on one keeps it: mousedown doesn't take it away)
  document.addEventListener("focusin", (e) => { if (e.target && e.target.id === "qs-input") renderQuick(); });
  document.addEventListener("focusout", (e) => { if (e.target && e.target.id === "qs-input") setTimeout(renderQuick, 0); });
  document.addEventListener("mousedown", (e) => { if (e.target.closest && e.target.closest("#qs-pop")) e.preventDefault(); });
  window.addEventListener("resize", () => renderQuick());
  function findStep(back) {      // Enter in the transcript's find box: on to the next passage with the words
    const shown = $$(".para").filter((p) => p.style.display !== "none");
    if (!shown.length) return;
    const mid = $("#view").getBoundingClientRect().top + 120;
    const at = shown.findIndex((p) => p.getBoundingClientRect().top > mid + 4);
    const cur = shown.findIndex((p) => p.classList.contains("flash"));
    let k = back ? (cur > 0 ? cur - 1 : at > 0 ? at - 2 : shown.length - 1) : (cur >= 0 ? cur + 1 : at >= 0 ? at : 0);
    k = ((k % shown.length) + shown.length) % shown.length;
    shown.forEach((p) => p.classList.remove("flash"));
    const p = shown[k];
    p.scrollIntoView({ block: "center", behavior: "instant" }); void p.offsetWidth; p.classList.add("flash");
  }
  function refreshFind() {
    if (!S.day) return;
    if (S.screensOnly && dayFinder()) {          // finding shows the passages with the words: the Screens filter goes
      S.screensOnly = false; renderView();
      const f = $("[data-act='find']"); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); }
      return;
    }
    const c = $("#find-count"); if (c) c.innerHTML = findCountHTML();
    const hl = $("#hl-slot"); if (hl) hl.innerHTML = highlightsHTML();
    $("#view").classList.toggle("find-on", !!dayFinder());
    const parts = S.day.parts;
    $$(".para").forEach((node) => {
      const p = parts.find((x) => x.index === +node.dataset.part);
      const para = p && p.paragraphs.find((x) => Math.abs(x.t - +node.dataset.t) < 0.05);
      if (para) node.outerHTML = paraHTML(para, p);
    });
  }
  document.addEventListener("submit", async (e) => {
    const f = e.target;
    if (f.dataset.form === "chat") { e.preventDefault(); sendChat(); return; }
    if (f.dataset.form === "add-account") {
      e.preventDefault();
      const u = f.username.value.trim(), p = f.password.value;
      if (!u || !p) { addAccountDialog(!u && !p ? t("Enter the username and password.") : !u ? t("Enter the username.") : t("Enter the password."), false, u); return; }
      addAccountDialog("", true, u);
      const slow = setTimeout(() => {                // (it ends by itself, with a reason)
        const b = $("form[data-form='add-account'] button[type='submit']");
        if (b && b.disabled) b.innerHTML = SPIN() + " " + t("Still signing in: IEULearn is slow to answer…");
      }, 12000);
      const r = await call("profile_add", u, p);
      clearTimeout(slow);
      if (!r.ok) { addAccountDialog(r.error || t("Sign-in failed"), false, u, !!r.open_site); return; }
      // not switched now (No to "switch anyway?" while something runs): the dialog's "Signing in…" spun on for ever,
      // although the profile was made
      if (!(await switchProfile(r.profile))) {
        closeModal();
        toast(t("The account was added as a profile of its own. Open it any time from the profile menu."), "success");
      }
      return;
    }
    if (f.dataset.form !== "signin") return;
    e.preventDefault();
    const u = f.username.value.trim(), p = f.password.value;
    // (say what is missing: only the password, only the username, or both)
    if (!u || !p) { S.signin = { busy: false, error: !u && !p ? t("Enter your username and password.") : !u ? t("Enter your username.") : t("Enter your password."), empty: !u && !p ? "both" : !u ? "user" : "pass", user: u }; render(); return; }
    S.signin = { busy: true, error: "", user: u }; render();
    const slow = setTimeout(() => {                  // only the button: what is typed stays as it is
      S.signin.slow = true;
      const b = $("form[data-form='signin'] button[type='submit']"); if (b && S.signin.busy) b.innerHTML = signinBusy();
    }, 12000);
    const r = await call("sign_in", u, p);
    clearTimeout(slow);
    if (!r.ok) { S.signin = { busy: false, error: r.error || t("Sign-in failed"), openSite: !!r.open_site, user: u }; render(); return; }
    S.signin = { busy: false, error: "" };
    if (r.switch_to) { switchProfile(r.profile); return; }           // another person: their own profile
    S.profile = r.profile; S.mode = "app"; S.sync.running = true;
    S.view = { name: "home" }; render();
    if (Studia.onGo.home) Studia.onGo.home(S.view);
  });
  let textSizeTimer = null;
  function textSize(step) {        // Ctrl and +, − or 0: the reading text, a step at a time
    const sizes = TEXT_SIZES().map(([v]) => v), cur = +(S.settings.text_size || 100);
    const i = sizes.indexOf(cur) < 0 ? 1 : sizes.indexOf(cur);
    const next = step === 0 ? 100 : sizes[Math.max(0, Math.min(sizes.length - 1, i + step))];
    if (next === cur) return;
    S.settings.text_size = next; applyTheme();       // at once: the next press steps on from here
    clearTimeout(textSizeTimer);                     // saved once the presses stop (answers may come in any order)
    textSizeTimer = setTimeout(() => saveSetting({ text_size: S.settings.text_size }), 400);
    const size = TEXT_SIZES().find(([v]) => v === next)[1].toLocaleLowerCase(t.lang() === "tr" ? "tr" : "en");
    toast(t("Reading text: {size} (Settings → Appearance)", { size }), "info");
  }
  function trapTab(e, m) {         // Tab and Shift+Tab go round inside an open dialog
    // (not what Tab never stops at: tabindex -1, e.g. the day and time inputs held under datetime5.js's boxes)
    const items = $$("button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex='-1'])", m)
      .filter((x) => x.offsetParent !== null && x.tabIndex >= 0 && !x.classList.contains("dt5-held"));
    if (!items.length) { e.preventDefault(); m.focus(); return; }
    const first = items[0], last = items[items.length - 1], at = document.activeElement;
    if (!m.contains(at) || at === m) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
    else if (e.shiftKey && at === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
  }
  // the theme cards are one radio group: the arrow keys pick the next one (Settings is drawn again: focus follows)
  document.addEventListener("keydown", (e) => {
    const b = e.target && e.target.closest && e.target.closest(".th-cards .th-card");
    if (!b || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const all = [...b.parentElement.querySelectorAll(".th-card")], to = all[(all.indexOf(b) + (["ArrowRight", "ArrowDown"].includes(e.key) ? 1 : all.length - 1)) % all.length];
    const val = to.dataset.val;
    Promise.resolve(A.set(to)).then(() => { const now = $(`.th-cards .th-card[data-val="${val}"]`); if (now) now.focus(); });
  });
  // Caps Lock on while the password is typed: said under the field (a refused password is often only that)
  const capsLock = (e) => {
    const note = $("#si-caps");
    if (note && e.getModifierState) note.style.display = e.target && e.target.id === "si-pass" && e.getModifierState("CapsLock") ? "" : "none";
  };
  document.addEventListener("keyup", capsLock);
  document.addEventListener("keydown", (e) => {
    if (askKey(e)) { e.stopImmediatePropagation(); return; }     // a question is open: Enter, Escape and Tab are its own
    capsLock(e);
    if (menuKey(e)) return;                                      // in an open menu: its keys
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target && e.target.id === "chat-input") { e.preventDefault(); sendChat(); return; }
    if (e.key === "Enter" && e.target && ["si-user", "aa-user"].includes(e.target.id)) {    // on to the password first
      const pass = $(e.target.id === "si-user" ? "#si-pass" : "#aa-pass");
      if (pass && !pass.value) { e.preventDefault(); pass.focus(); return; }
    }
    if ((e.key === "Enter" || e.key === " ") && e.target && e.target.matches && (e.target.matches("[data-act][role=button]:not(button)")
        || (e.key === "Enter" && e.target.matches("a[data-act][role=link]")))) {   // (a link in an answer or notes: Enter, as links do)
      e.preventDefault(); e.target.click(); return;          // a result, a slide, a highlight… with the keyboard
    }
    if (e.key === "Tab") { const m = $("#overlay .modal"); if (m) trapTab(e, m); }
    if (e.ctrlKey && !e.altKey && S.mode === "app" && ["+", "=", "-", "0"].includes(e.key)) { e.preventDefault(); textSize(e.key === "0" ? 0 : e.key === "-" ? -1 : 1); return; }
    const tgt = e.target || {}, typingIn = tgt.matches && tgt.matches("input, textarea, select, [contenteditable]");
    if (S.mode === "app" && !$("#overlay").innerHTML && ((e.ctrlKey && !e.altKey && e.key.toLowerCase() === "k") || (e.key === "/" && !typingIn && !e.ctrlKey))) {
      const q = $("#qs-input"); if (q) { e.preventDefault(); q.focus(); q.select(); return; }          // the quick box, anywhere
    }
    if (tgt.id === "qs-input") { quickKey(e); return; }
    if (tgt.id === "search-q") {
      if (e.key === "ArrowDown") { const first = firstHit(); if (first) { e.preventDefault(); first.focus(); } return; }
      if (e.key === "Enter") { e.preventDefault(); rememberSearch(tgt.value); searchEnter(tgt.value); return; }
      if (e.key === "Escape" && tgt.value) { e.preventDefault(); e.stopPropagation(); tgt.value = ""; runSearch(""); return; }
    }
    if (tgt.classList && tgt.classList.contains("sr-hit") && tgt.closest("#search-results") && ["ArrowDown", "ArrowUp", "Escape"].includes(e.key)) {
      moveInResults(e, "#search-results .sr-hit", $("#search-q")); return;
    }
    if (tgt.dataset && tgt.dataset.act === "find") {
      if (e.key === "Enter") { e.preventDefault(); findStep(e.shiftKey); return; }
      if (e.key === "Escape" && tgt.value) { e.preventDefault(); e.stopPropagation(); tgt.value = ""; S.dayFind = ""; S.dayFindSome = false; refreshFind(); return; }
    }
    if (e.key === "Escape") {
      const menuOpen = !!$("#menu"); closeMenu();
      if ($("#overlay").innerHTML) closeModal(); else if (S.qpOpen && !menuOpen) closePane();   // the jobs pane, after a dialog
    }
    if (e.key === "F5" || (e.ctrlKey && e.key.toLowerCase() === "r")) { e.preventDefault(); if (S.mode === "app") A.sync(); }
    if (e.ctrlKey && e.key.toLowerCase() === "f" && S.view.name === "day") { e.preventDefault(); const f = $("[data-act='find']"); if (f) f.focus(); }
  });

  // ------------------------------------------------------------------ boot
  async function boot() {
    t.load(await call("i18n"));
    call("search_rules").then((r) => { if (r && r.ok) Match.load(r.rules); });    // finding on the page as the search does
    setSplash(t("Opening your library…"));
    const slow = setTimeout(() => setSplash(window.LS_LINUX ? t("Still starting… the first start after the PC boots can take a little longer.") : t("Still starting… the first start after Windows boots can take a little longer.")), 9000);
    const b = await call("get_bootstrap");
    clearTimeout(slow);
    if (!b.ok) { startupError(b.error || t("IEUStudia could not start.")); return; }
    S.boot = b; S.settings = b.settings || {}; S.profile = b.profile; setCourses(b.courses); S.queue = b.queue || []; S.queue.forEach((j) => stamp(j)); S.lastSync = b.last_sync;
    S.profiles = b.profiles || []; S.profileId = b.profile_id || "main";
    S.limits = b.limits || {}; S.update = b.update || {}; S.paused = !!b.paused; S.pauseNote = b.pause_note || ""; S.pausedAt = S.paused ? performance.now() : 0; S.resume = b.resume || null;
    if (b.downloading && Studia.setup) Studia.setup.running = true;            // the setup's download goes on
    if (b.system) S.system = { ...S.system, ...b.system };
    applyTheme();
    const needSetup = REAL ? !(b.app && b.app.onboarded) : location.hash.includes("setup");
    if (needSetup && Studia.startSetup) { Studia.startSetup(); return; }
    if (!b.signed_in) { S.mode = "signin"; render(); return; }
    afterBoot();
  }
  function afterBoot() {
    S.mode = "app";
    let back = null;                // the language was just switched in Settings: back there
    try { back = JSON.parse(sessionStorage.getItem("studia-view") || "null"); sessionStorage.removeItem("studia-view"); } catch (e) { /* none */ }
    S.view = back && back.name === "settings" ? back : { name: "home" };
    render();
    if (Studia.onGo[S.view.name]) Studia.onGo[S.view.name](S.view);
    const age = Date.now() - new Date(S.lastSync || "").getTime();   // the helper (or this window before a language switch)
    if (!(age >= 0 && age < 5 * 60000)) A.sync();                    // synced minutes ago: not again (F5 still syncs)
    if (S.boot && S.boot.open) openTarget(S.boot.open);
    else if (S.boot && S.boot.updated_from) whatsNew();
    else if ((S.update || {}).failed) updateModal();        // the last update's installer didn't finish: why, what now
    ((S.boot && S.boot.notes) || []).forEach((m) => toast(m, "error"));   // e.g. settings that couldn't be read
    // once, for a copy set up before the counts said it: which parts are used and the kind of PC (from before 5.0,
    // "parts"), or the kind of PC (5.0 to 5.2, "device"; api.py: _usage_note)
    if (S.boot && S.boot.usage_note) { const kind = S.boot.usage_note; S.boot.usage_note = ""; usageNote(kind); }
  }
  // It stays (What's New may be open at the same moment) until OK or Settings is pressed: only then is it noted as
  // said, and only from then on does what it says count. Not pressed: it comes back at the next start.
  function usageNote(kind) {
    const host = $("#toasts");
    if (!host) return;
    const parts = kind === "parts";
    const box = document.createElement("div");
    box.className = "toast info usage-note";
    // (the same facts in the same words as the setup's notice and Settings → About's switch: setup.js)
    box.innerHTML = `${I("info")}<div>${esc(parts ? t("IEUStudia now also counts parts used and, once a month, the kind of graphics (its maker, and whether it can transcribe), without any ID. Settings → About to turn it off.")
        : t("IEUStudia now also counts, once a month, the kind of graphics (its maker, and whether it can transcribe), without any ID. Settings → About to turn it off."))}
      <div class="xp-acts"><button class="btn sm" data-act="usage-settings">${esc(t("Settings"))}</button><button class="btn sm" data-usage-ok>${esc(t("OK"))}</button></div></div>`;
    box.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      box.remove();
      const told = parts ? { usage_notice: "told", device_told: true } : { device_told: true };
      call("app_config", told).then((r) => { if (r.ok) S.boot.app = r.app; });
    }));
    host.appendChild(box);
  }
  function whatsNew() {             // the first start after an update
    const u = S.update || {}, v = S.boot.version;
    if (!(u.notes && u.version === v)) { toast(t("IEUStudia was updated to {version}.", { version: v }), "success"); return; }
    modal(`<h2>${t.html("IEUStudia {version} is installed", { version: v })}</h2>
      <p class="lead">${t.html("Updated from {version}. Everything you had is still here.", { version: S.boot.updated_from })}</p>
      <div class="update-notes md">${mdToHtml(u.notes)}</div>
      <div class="actions"><button class="btn ghost" data-act="update-page">${I("external", "sm")} ${t("Release page")}</button><span class="spacer"></span>
        <button class="btn primary" data-act="modal-close">${t("OK")}</button></div>`);
  }
  // what a notification opens: "course:<id>[:<tab>]", "day:<class day>", "ready:<course id>:<assessment>" (its Exam
  // room: examroom.js), "week:<course id>:<week>", "update" or "home"
  function openTarget(target) {
    if (S.mode !== "app" || !target) return;
    const [kind, id, ...rest] = String(target).split(":");
    if (kind === "course" && findCourse(id)) {
      go({ name: "course", courseId: id, tab: rest[0] || "announcements" });
      const tabs = $(".tabs");
      if (tabs) tabs.scrollIntoView({ block: "start", behavior: "instant" });        // what it's about, in view
    } else if (kind === "day") openDay(String(target).slice(4));
    else if (kind === "week" && findCourse(id)) go({ name: "course", courseId: id, jumpWeek: +rest[0] || "now" });
    else if (kind === "ready" && findCourse(id) && Studia.openReady) Studia.openReady(id, rest.join(":"));
    else if (kind === "calendar") go({ name: "calendar", focus: [id, ...rest].filter(Boolean).join(":") });   // calendar.js
    else if (kind === "update") { go({ name: "home" }); updateModal(); }
    else go({ name: "home" });
  }
  function start() {
    if (window.pywebview && window.pywebview.api && Object.keys(window.pywebview.api).length) { REAL = true; boot(); return; }
    let started = false, late = false;
    window.addEventListener("pywebviewready", () => {
      if (started && !late) return;
      const st = late && $("#splash-status");
      if (st) {                                    // it came after all: back to the start-up screen, and on
        $$("#splash .splash-error, #splash .splash-actions").forEach((el) => el.remove());
        st.insertAdjacentHTML("beforebegin", `<div class="splash-bar"><i></i></div>`);
      }
      started = true; late = false; REAL = true; boot();
    });
    // In the app's window (WebView2) the API comes once the page has loaded, which can take seconds on a slow start:
    // wait for it there, never show the demo data. Only a browser preview has none and shows the demo.
    if (window.chrome && window.chrome.webview) {
      setTimeout(() => {
        if (started) return;
        started = late = true;
        if (document.documentElement.lang === "tr") {    // no table from Python yet: the start-up screen's Turkish
          t.load({ lang: "tr", table: { "IEUStudia's window could not connect to the app. Try again; if it keeps happening, close IEUStudia and open it again.": "IEUStudia'nın penceresi uygulamaya bağlanamadı. Tekrar dene; yine olursa IEUStudia'yı kapatıp yeniden aç.", "Try again": "Tekrar dene" } });
        }
        startupError(t("IEUStudia's window could not connect to the app. Try again; if it keeps happening, close IEUStudia and open it again."), false);   // (no app to open the logs)
      }, 25000);
      return;
    }
    setTimeout(() => { if (!started && !window.pywebview) { started = true; REAL = false; boot(); } }, 350);
  }
  render();
  start();

  // ------------------------------------------------------------------ mock (browser preview)
  // the made-up data's one plan, so every screen's mock says the same (Home, the course pages, the exam page, the
  // chat's starters, My study, the Calendar, the digest): MATH 240's Quiz 3 in four days at 13:00 on weeks 3–4,
  // EEE 242's Lab 3 in two days, the flashcards due today
  Studia.mockPlan = (() => {
    const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
    return { day, exam: { cid: "17933", code: "MATH 240", key: "quiz:3", name: "Quiz 3", date: day(4), time: "13:00", weeks: [3, 4] },
      lab: { cid: "17653", code: "EEE 242", title: "Lab 3", date: day(2), time: "15:40", url: "https://learn.ieu.edu.tr/student" },
      cards: [["17933", "MATH 240", 5], ["19226", "EEE 215", 2]] };
  })();
  // the models a chat can pick in the preview (ai.chat_models): made-up ChatGPT ones, the two offline ones
  const ALL5 = ["low", "medium", "high", "xhigh", "max"];
  const mockModels = (p) => ({ provider: p, ...(p === "chatgpt" ? { default: "gpt-6.1-sol", models: [{ id: "gpt-6.1-sol", label: "GPT-6.1 Sol", levels: ALL5 },
    { id: "gpt-6-luna", label: "GPT-6 Luna", levels: ["low", "medium", "high"] }, { id: "gpt-6-mini", label: "GPT-6 Mini", levels: ["low", "medium"] }] }
    : p === "codex" ? { default: "", models: [{ id: "", label: "", levels: ALL5 }, { id: "gpt-6.1-sol", label: "GPT-6.1 Sol", levels: ALL5 }, { id: "gpt-6-luna", label: "GPT-6 Luna", levels: ["low", "medium", "high"] }] }
    : p === "local" ? { default: "qwen3-1.7b", models: [{ id: "qwen3-1.7b", label: t("Basic"), levels: ["off", "on"] }, { id: "qwen3-4b", label: t("Better"), levels: ["off", "on"] }] }
    : { default: "", models: ["haiku", "sonnet", "opus"].map((id) => ({ id, label: id[0].toUpperCase() + id.slice(1), levels: id === "haiku" ? ["low", "medium", "high"] : ALL5 })) }) });
  Studia.mockModels = mockModels;
  const Mock = (() => {
    const today = new Date();
    const iso = (d) => d.toISOString().slice(0, 10);
    const addDays = (n) => { const d = new Date(today); d.setDate(d.getDate() + n); return d; };
    let seq = 0, syncing = false;            // (a sync asked for while one runs only answers "running", as api.py)
    const rec = (date, time, mins, o = {}) => {
      const [h, m] = time.split(":").map(Number); const end = new Date(2000, 0, 1, h, m + mins);
      return { id: `r${++seq}`, name: o.name || `Lecture ${seq}`, start: `${iso(date)}T${time}:00`, time, end_time: `${String(end.getHours()).padStart(2, "0")}:${String(end.getMinutes()).padStart(2, "0")}`,
        duration_s: mins * 60, part: null, parts: 0, kind: o.kind || "lecture", section_tag: o.sec || "", mine: o.mine ?? null, is_new: !!o.new, duplicate: !!o.dup,
        hidden: false, too_short: mins < 1, status: o.status || "available", progress: null, detail: null, error: o.error || null,
        viewer_url: "https://panopto.ieu.edu.tr/Panopto/Pages/Viewer.aspx?id=demo", warnings: o.warnings || [], warn_level: o.warnings && o.warnings.length ? o.warnings[0].level : null, has_slides: true };
    };
    const day = (cid, date, kind, recs) => {
      let n = 0; recs.forEach((r) => { if (!r.duplicate && !r.too_short) r.part = ++n; }); recs.forEach((r) => (r.parts = n));
      const countable = recs.filter((r) => !r.duplicate && !r.too_short);
      const mine = countable.some((r) => r.mine === true) ? true : countable.length && countable.every((r) => r.mine === false) ? false : null;
      return { day_key: `${cid}|${iso(date)}|${kind}`, date: iso(date), weekday: "", label: date.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric" }),
        kind, kind_label: kind === "lab" ? "Lab" : "Lecture", mine, transcribed: countable.length > 0 && countable.every((r) => r.status === "done"),
        any_done: countable.some((r) => r.status === "done"), duration_s: countable.reduce((s, r) => s + r.duration_s, 0), parts: n,
        is_new: countable.some((r) => r.is_new), warn_level: null, recordings: recs };
    };
    const course = (id, code, name, inst, days, o = {}) => {
      const all = days.flatMap((d) => d.recordings.filter((r) => !r.duplicate && !r.too_short));
      // (as views.py counts them: your section's class days, the unit Transcribe missing lectures counts too)
      const own = days.filter((d) => d.parts && !(o.sections && d.mine === false));
      return { id, code, name, display_name: name, instructor: inst, term: "2026-2027 Fall Undergrad", section: o.section || "1", has_panopto: o.has_panopto !== false, cover: "", lms_progress: o.progress ?? null,
        show_mode: o.sections ? "mine" : "all", my_section: o.sections ? "1" : null, available_sections: o.sections || [],
        counts: { total: all.length, new: all.filter((r) => r.is_new).length, done: all.filter((r) => r.status === "done").length, done_any: all.filter((r) => r.status === "done").length, processing: all.filter((r) => r.status === "processing").length,
          days: own.length, days_done: own.filter((d) => d.transcribed).length, days_no_sound: 0 }, days };
    };
    const quiet = [{ level: "warning", message: "There is a lot of background noise; the transcript may contain errors." }];
    const mockProfiles = [
      { id: "main", name: "Test Student", username: "test.student", student_number: "20230000000", main: true, has_login: true },
      { id: "p-1a2b3c4d", name: "Ayşe Demir", username: "ayse.demir", student_number: "20240000001", main: false, has_login: true },
    ];
    const courses = [
      course("19226", "EEE 215", "Circuits & Electronics for Computer Eng.", "Dr. Ayşe Demir", [
        day("19226", addDays(0), "lecture", [rec(addDays(0), "11:15", 41, { sec: "1", mine: true, status: "processing" })]),
        day("19226", addDays(-6), "lecture", [rec(addDays(-6), "11:17", 42, { sec: "2-3", mine: false, new: true }), rec(addDays(-6), "12:10", 0.6, { sec: "2-3", mine: false }), rec(addDays(-6), "13:06", 38, { sec: "2-3", mine: false, new: true })]),
        day("19226", addDays(-7), "lecture", [rec(addDays(-7), "11:19", 40, { sec: "1", mine: true, new: true }), rec(addDays(-7), "12:10", 42, { sec: "1", mine: true, new: true }), rec(addDays(-7), "13:05", 38, { mine: true, new: true, warnings: quiet })]),
        day("19226", addDays(-7), "lab", [rec(addDays(-7), "15:49", 104, { sec: "1", mine: true, kind: "lab" }), rec(addDays(-7), "15:49", 104, { sec: "1", mine: true, kind: "lab", dup: true })]),
        day("19226", addDays(-14), "lecture", [rec(addDays(-14), "11:15", 43, { mine: true, status: "done" }), rec(addDays(-14), "12:10", 43, { mine: true, status: "done" }), rec(addDays(-14), "13:04", 42, { mine: true, status: "done" })]),
      ], { sections: ["1", "2", "3"], progress: 83 }),
      course("17653", "EEE 242", "Digital Design", "Dr. Burak Kaya", [
        day("17653", addDays(-4), "lecture", [rec(addDays(-4), "14:06", 40, { new: true }), rec(addDays(-4), "14:46", 42, { new: true })]),
        day("17653", addDays(-11), "lecture", [rec(addDays(-11), "14:01", 44, { status: "failed", error: "Download failed: connection reset" }), rec(addDays(-11), "14:45", 45, { status: "done" })]),
      ], { progress: 45 }),
      course("17933", "MATH 240", "Probability for Engineers", "Dr. Cem Yıldız", [
        day("17933", addDays(-6), "lecture", [rec(addDays(-6), "08:28", 47, { status: "done" }), rec(addDays(-6), "09:33", 29, { status: "done" }), rec(addDays(-6), "10:25", 40, { status: "done" })]),
        day("17933", addDays(-13), "lecture", [rec(addDays(-13), "08:30", 46), rec(addDays(-13), "09:28", 40), rec(addDays(-13), "10:21", 37)]),
      ], { progress: 40 }),
      course("16988", "MATH 250", "Linear Algebra for Engineers", "Dr. Ece Kaya", [
        day("16988", addDays(-4), "lecture", [rec(addDays(-4), "10:17", 46, { new: true }), rec(addDays(-4), "11:18", 10, { new: true }), rec(addDays(-4), "12:00", 37, { new: true })]),
      ], { progress: 46 }),
      course("17855", "FENG 495", "Double Major Graduation Project I", "Dr. Can Demir", [], { section: "1", progress: 0 }),
      course("19456", "FENG 495", "Double Major Graduation Project I", "Dr. Selin Aydın", [], { section: "3", progress: 0 }),
    ];
    const slideSvg = (n) => "data:image/svg+xml;utf8," + encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='1600' height='900'><rect width='1600' height='900' fill='#fff'/><rect x='80' y='70' width='1440' height='120' rx='14' fill='#7c3aed'/><text x='120' y='150' font-size='56' font-family='Segoe UI' fill='#fff'>Bayes' theorem: slide ${n}</text><text x='120' y='330' font-size='44' font-family='Cambria Math' fill='#111'>P(A | B) = P(B | A) · P(A) / P(B)</text><path d='M200 520 C 400 420, 600 640, 900 500' stroke='#6d28d9' stroke-width='8' fill='none'/><text x='980' y='560' font-size='48' fill='#6d28d9' font-family='Segoe Print'>= 396 / 3384</text></svg>`);
    const P = (at, text, o = {}) => ({ t: at, ts: `${String(Math.floor(at / 60)).padStart(2, "0")}:${String(Math.floor(at % 60)).padStart(2, "0")}`, text, lang: o.tr ? "tr" : "en", tag: o.tr ? "TR" : "", star: !!o.star, tags: o.star ? ["exam"] : [], uncertain: !!o.unc, slide: o.slide || null, slide_image: o.slide ? slideSvg(o.slide) : null });
    const detail = {
      day_key: "17933|x|lecture", title: "MATH 240 · Lecture", date_label: "Wednesday, 14 October 2026", subtitle: "Probability for Engineers · Dr. Cem Yıldız",
      course: { id: "17933", code: "MATH 240", name: "Probability for Engineers", instructor: "Dr. Cem Yıldız" }, kind: "lecture", languages: { en: 0.93, tr: 0.07 },
      highlights: [{ part: 1, t: 1121, ts: "18:41", text: "…this is exactly the kind of question I will ask in the midterm, so please be careful with the denominator…", tags: ["Exam", "Important"] },
        { part: 2, t: 305, ts: "05:05", text: "Arkadaşlar, bu konu sınavda çıkacak, dikkat edin.", tags: ["Exam"] }],
      parts: [
        { index: 1, id: "a", title: "Part 1", time_range: "08:28–09:15", viewer_url: "https://panopto.ieu.edu.tr", status: "done", slides: 3, warnings: [], paragraphs: [
          P(0, "So good morning everyone. How are you? Today we continue with conditional probability and then Bayes' theorem.", { slide: 1 }),
          P(31, "Let me remind you the multiplication rule: the probability of A intersection B equals P of A given B times P of B. Right?"),
          P(452, "Siz ne dersiniz? Nereden buldunuz bu enerjiyi? Neyse, devam edelim.", { tr: true }),
          P(480, "Now look at this screening example. The condition affects 0.4 percent of the population and the test detects it in 99 percent of the cases.", { slide: 2 }),
          P(1121, "And this is exactly the kind of question I will ask in the midterm, so please be careful with the denominator: P of plus is 3384 over 100000.", { star: true, slide: 3 }),
          P(1190, "Minus four zero minus five.", { unc: true }),
          P(1236, "[unclear] So we multiply by P of B. [unclear, may be wrong: the denominator stays the same] Then compare.", { unc: true }),
        ] },
        { index: 2, id: "b", title: "Part 2", time_range: "09:33–10:02", viewer_url: "https://panopto.ieu.edu.tr", status: "done", slides: 0, warnings: quiet, paragraphs: [
          P(12, "Okay, welcome back. Let's solve the second problem on the board together."),
          P(305, "Arkadaşlar, bu konu sınavda çıkacak, dikkat edin. Formülü ezberlemeyin, mantığını anlayın.", { tr: true, star: true }),
          P(340, "So the posterior probability is 396 over 3384, which is about 11.7 percent. Surprising, isn't it?"),
        ] },
      ], files: { folder: "C:\\Users\\student\\Documents\\IEUStudia\\MATH 240", md: "x.md", pack: "pack.md", pdf: "", zip: "", notes: "" }, notes: [],
    };
    const emit = (e) => setTimeout(() => window.__lsEvent(e), 0);
    let paused = false;
    function simulate(ids) {
      ids.forEach((id, k) => {
        let p = 0, stage = "downloading";
        setTimeout(() => {
          const iv = setInterval(() => {
            if (paused) return;
            p += stage === "downloading" ? 0.2 : 0.08;
            if (p >= 1 && stage === "downloading") { stage = "transcribing"; p = 0; }
            if (p >= 1 && stage === "transcribing") { clearInterval(iv); emit({ type: "job", id, title: "MATH 250 · lecture", stage: "done", final: true, progress: 1 }); emit({ type: "queue", jobs: [] }); return; }
            emit({ type: "job", id, title: "Lecture", stage, progress: p, detail: stage === "downloading" ? `Downloading audio ${Math.round(p * 30)}/30 MB` : `Transcribing passage ${Math.round(p * 300)} of 300`, eta_s: stage === "transcribing" ? Math.round((1 - p) * 900) : null });
            emit({ type: "queue", paused, jobs: ids.map((x) => ({ id: x, title: `MATH 250 · Fri 16 Oct ${x}`, stage: x === id ? stage : "queued", progress: x === id ? p : 0, detail: x === id ? "Transcribing passages" : "Waiting" })) });
          }, 700);
        }, k * 9000);
      });
    }
    return {
      get_bootstrap: () => { setTimeout(() => emit({ type: "system", gpu: { available: true, name: "NVIDIA GeForce RTX 4070 Laptop GPU", vram_mb: 8188, libraries: true, used: true, fits: true }, ai: { available: true, version: "2.1.287", provider: (location.hash.match(/ai=(\w+)/) || [])[1] || "claude", label: { chatgpt: "ChatGPT", codex: "ChatGPT", local: "Offline model" }[(location.hash.match(/ai=(\w+)/) || [])[1]] || "Claude", can_plans: !location.hash.includes("ai=local"), can_images: !location.hash.includes("ai=local"), chat_models: mockModels((location.hash.match(/ai=(\w+)/) || [])[1] || "claude") },
        presets: [{ id: "large-v3-turbo", label: t("Fast & accurate"), description: t("Nearly the best quality, and fast with an NVIDIA graphics card."), size_mb: 1620, downloaded: true },
          { id: "large-v3", label: t("Maximum accuracy"), description: t("Best for hard audio and long Turkish passages; the slowest."), size_mb: 3090, downloaded: true },
          { id: "medium", label: t("Medium"), description: t("Very slow without an NVIDIA card; with one, pick Fast & accurate."), size_mb: 1530, downloaded: false },
          { id: "small", label: t("Small"), description: t("For PCs without an NVIDIA card: fast enough, a bit less accurate."), size_mb: 484, downloaded: false }] }), 300);
        const signed = !location.hash.includes("signin");
        const pid = (location.hash.match(/profile=([\w-]+)/) || [])[1] || "main";
        const profs = mockProfiles.map((x) => ({ ...x, active: x.id === pid }));
        const me = profs.find((x) => x.active) || profs[0];
        return { ok: true, version: "1.1.0", signed_in: signed, first_run: false, draw: true, profile: { name: me.name, student_number: me.student_number, username: me.username },
          profiles: profs, profile_id: me.id,
          settings: { output_dir: "C:\\Users\\student\\Documents\\IEUStudia", model: "large-v3-turbo", device: "auto", theme: location.hash.includes("dark") ? "dark" : "light", capture_slides: true, write_srt: true, keep_audio: false, ask_before_closing: true, min_duration_s: 60, ai_model: "sonnet", first_run_done: true },
          last_sync: new Date(Date.now() - 120000).toISOString(), courses: signed ? courses : [], queue: [],
          resume: location.hash.includes("resume") ? { count: 3, days: 2, audio_s: 7800, courses: ["EEE 215", "MATH 250"] } : null,
          // (catchup.SPEED, as get_bootstrap sends it: minutes of audio a minute of work)
          tx_speed: { gpu: { "large-v3-turbo": 22, "large-v3": 12, medium: 16, small: 25 }, cpu: { "large-v3-turbo": 1, "large-v3": 0.4, medium: 0.2, small: 2 },
            mps: { "large-v3-turbo": 4, "large-v3": 1.2, medium: 1.5, small: 6 } },
          update: Mock.update_check() };
      },
      i18n: () => ({ ok: true, ...(window.__I18N_PREVIEW || { lang: "en", table: {} }), setting: "", windows: "en" }),
      set_language: (code) => ({ ok: true, ...(code === "tr" && window.__I18N_PREVIEW ? window.__I18N_PREVIEW : { lang: "en", table: {} }), setting: code, windows: "en" }),
      sync: () => { if (syncing) return { ok: true, running: true }; syncing = true; emit({ type: "sync", phase: "start", message: "Checking IEULearn and Panopto…" }); setTimeout(() => { syncing = false; emit({ type: "sync", phase: "done", new_count: 0, message: "Up to date", last_sync: new Date().toISOString() }); }, 1400); return { ok: true }; },
      transcribe: (ids) => { simulate(ids); return { ok: true, queued: ids.length }; },
      transcribe_day: (k) => { const d = courses.flatMap((c) => c.days).find((x) => x.day_key === k); const ids = d.recordings.filter((r) => !r.duplicate && !r.too_short && r.status !== "done").map((r) => r.id); simulate(ids); return { ok: true, queued: ids.length }; },
      cancel: () => ({ ok: true }), get_day: () => ({ ok: true, day: JSON.parse(JSON.stringify(detail)) }),
      mark_set: () => ({ ok: true }), mark_delete: () => ({ ok: true }), course_marks: () => ({ ok: true, marks: [] }),
      library: () => ({ ok: true, courses: courses.map((c) => ({ course_id: c.id, code: c.code, name: c.display_name, days: c.days.filter((d) => d.any_done) })).filter((c) => c.days.length) }),
      search: (q, o = {}) => {        // (the preview: a few made-up results with the words marked as the page would)
        const mk = (text) => ({ text, marks: Match.query(q, [text], { typing: false }).match(text).marks });
        const base = { course_id: "17933", course_code: "MATH 240", every: true, score: 1 };
        const groups = [
          { kind: "announcement", count: 1, items: [{ ...base, kind: "announcement", key: "a1", id: "a1", title: mk(`About ${q}`), author: "Dr. Yılmaz", posted_at: "2026-10-09T09:00", date: "2026-10-09", snippet: mk(`Dear students, the ${q} is next week in class. It covers LO1 and LO2.`) }] },
          { kind: "lecture", count: 2, items: [{ ...base, kind: "lecture", key: "17933|2026-10-14|lecture", day_key: "17933|2026-10-14|lecture", date: "2026-10-14", time: "08:30", kind_label: t("Lecture"), parts: 2, more: 2,
            moments: [{ delivery_id: "a", t: 1121, ts: "18:41", part: 1, snippet: mk(`…the kind of question I will ask in the ${q}, so please be careful with the conditions…`) }] }] },
          { kind: "file", count: 1, items: [{ ...base, kind: "file", key: "m1793302", resource_id: "m1793302", title: { text: "Week03_Student", marks: [] }, ext: "pdf", downloaded: true, more: 1,
            pages: [{ page: 12, snippet: mk(`Bayes' rule [Eq. 2.9] and the ${q} with the total probability`) }] }] }];
        const shown = groups.filter((g) => !o.kind || g.kind === o.kind);
        return { ok: true, query: q, fixed: "", total: shown.length, counts: { announcement: 1, lecture: 2, file: 1 }, courses: [{ id: "17933", code: "MATH 240", n: 4 }],
          groups: shown, top: shown.map((g) => g.items[0]), words: Match.words(q), took_ms: 3 };
      },
      search_rules: () => ({ ok: false }),
      queue_pause: (on) => { paused = !!on; emit({ type: "queue", jobs: S.queue, batch: S.batch, paused }); return { ok: true, paused }; },
      queue_first: () => ({ ok: true }), queue_resume: () => ({ ok: true, queued: 3 }), queue_forget: () => ({ ok: true }),
      copy_text: () => ({ ok: true }),
      // (Save as picture on a drawing: the preview has no save dialog, it says where it would be)
      chat_save_picture: (id, png) => (/^data:image\/png;base64,/.test(png || "") ? { ok: true, path: "C:\\Users\\you\\Documents\\IEUStudia\\Drawing.png", name: "Drawing.png" } : { ok: false, error: t("This drawing couldn't be saved as a picture.") }),
      open_file: () => ({ ok: true }), open_output: () => ({ ok: true }), open_course_folder: () => ({ ok: true }),
      open_url: () => ({ ok: true }), open_logs: () => ({ ok: true }), usage_used: () => ({ ok: true }),
      update_check: () => ({ ok: true, current: "2.3.0", available: location.hash.includes("update"), version: "2.4.0", can_install: true,
        notes: "**Transcription**\n- Faster on laptops without a graphics card.\n- The time left is shown for the whole queue.", checked_at: Date.now() / 1000, error: "" }),
      update_install: () => { [0, 25, 60, 100].forEach((p, i) => setTimeout(() => emit({ type: "update", state: p < 100 ? "downloading" : "installing", done: p * 750000, total: 75000000 }), 500 * i)); return { ok: true }; },
      update_cancel: () => ({ ok: true }),
      copy_for_ai: () => ({ ok: true, chars: 41234, tokens: 11450 }),
      ai_estimate: (k, s) => ({ ok: true, estimate: { input: s ? 38400 : 11800, output: 3500, images: s ? 33 : 0 }, ai: { available: true }, model: "sonnet" }),
      ai_notes: (k, kind = "notes") => { const label = { notes: "Study notes", exam: "Exam focus", flashcards: "Flashcards" }[kind]; emit({ type: "ai", phase: "start", day_key: k, kind, label }); let i = 0; const txt = "# Overview\nThis lecture covered **conditional probability** and Bayes' theorem.\n\n## Topics\n1. Multiplication rule — $P(A\\cap B)=P(A\\mid B)P(B)$ (Part 1, 00:31)\n2. Screening example (Part 1, 08:00)\n\n## What the lecturer emphasised\n- The denominator in Bayes' theorem — *likely midterm question* (Part 1, 18:41)\n";
        const iv = setInterval(() => { i += 40; emit({ type: "ai", phase: i >= txt.length ? "done" : "progress", day_key: k, kind, label, text: txt.slice(0, i), path: "notes.md" }); if (i >= txt.length) clearInterval(iv); }, 120); return { ok: true }; },
      ai_cancel: () => ({ ok: true }),
      set_course_prefs: (id, patch) => { const c = courses.find((x) => x.id === id); Object.assign(c, patch.show_mode ? { show_mode: patch.show_mode } : {}, patch.my_section ? { my_section: patch.my_section } : {}); return { ok: true, courses }; },
      set_hidden: () => ({ ok: true, courses }), mark_seen: () => { courses.forEach((c) => { c.counts.new = 0; c.days.forEach((d) => { d.is_new = false; d.recordings.forEach((r) => (r.is_new = false)); }); }); return { ok: true, courses }; },
      update_settings: (p) => { const s = Object.assign(Mock._s || (Mock._s = Mock.get_bootstrap().settings), p); return { ok: true, settings: s }; },
      pick_folder: () => ({ ok: true, path: null }), sign_in: () => ({ ok: true, profile: { name: "Test Student", student_number: "20230000000", username: "test.student" } }),
      sign_out: () => ({ ok: true }), transcribe_local_file: () => ({ ok: true, queued: 0 }), finish_first_run: () => ({ ok: true }),
      profiles: () => ({ ok: true, profiles: Mock.get_bootstrap().profiles }),
      profile_add: (u, p) => (p === "wrong" ? { ok: false, error: "Wrong username or password.", need_login: true }
        : { ok: true, created: true, profile: { id: "p-9e8d7c6b", name: u.replace(/[._]/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()), username: u, student_number: "20250000123", active: false, main: false, has_login: true } }),
      profile_switch: (id) => ({ ok: true, profile: { id } }),
      profile_remove: (id) => { const i = mockProfiles.findIndex((x) => x.id === id); if (i > 0) mockProfiles.splice(i, 1); return { ok: true, profiles: Mock.get_bootstrap().profiles }; },
      ...mockChat(emit),
    };
  })();
  Studia.Mock = Mock;              // (the page tests answer as the app would in a case the preview doesn't show)

  function mockChat(emit) {   // browser preview of the chat
    const now = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19); };
    const limits = { five_hour: { used: 0.19, resets_at: Math.floor(Date.now() / 1000) + 7200 }, seven_day: { used: 0.64, resets_at: Math.floor(Date.now() / 1000) + 260000 }, status: "allowed", at: Math.floor(Date.now() / 1000) - 300 };
    const scope = { "17933": [
      { day_key: "17933|x|lecture", date: "2026-10-14", label: "Wed 14 Oct", kind: "lecture", kind_label: "Lecture", parts: 3, stars: 4, slides: 3, tokens: 23800, hl_tokens: 2100, start: "2026-10-14T08:28:00" },
      { day_key: "17933|y|lecture", date: "2026-10-07", label: "Wed 7 Oct", kind: "lecture", kind_label: "Lecture", parts: 3, stars: 2, slides: 0, tokens: 21400, hl_tokens: 1300, start: "2026-10-07T08:30:00" }] };
    const chats = {};
    const answer = "Based on the lecture, these are the most likely quiz topics:\n\n1. **Bayes' theorem** — the lecturer said *\"this is exactly the kind of question I will ask in the midterm\"* [P1 18:41].\n   - Watch the denominator: $P(+) = 3384/100000$ [Week04_Student.pdf p.3].\n2. **Conditional probability** and the multiplication rule $P(A\\cap B)=P(A\\mid B)\\,P(B)$ [P1 00:31].\n3. The screening example (posterior ≈ 11.7%) [P2 05:40, P2 06:10].\n\n| Topic | Emphasised | Where |\n|---|---|---|\n| Bayes' theorem | ⭐⭐ | [P1 18:41] |\n| Multiplication rule | ⭐ | [P1 00:31] |\n\n> **My prediction:** a two-step screening question like the one at [P2 05:05].\n\nIn Turkish he added *\"bu konu sınavda çıkacak\"* — “this topic will be on the exam” (Part 2, 05:05).\n\n$$P(D\\mid +) = \\frac{P(+\\mid D)\\,P(D)}{P(+)} = \\frac{0.99 \\cdot 0.004}{0.03384} \\approx 0.117$$\n\nAlso check: $A = \\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix}$, $\\det A = -2$, $x_{1}^2 + \\sqrt{x_2} \\le \\bar{X}$, $v \\in \\mathbb{R}^n$.";
    const label = (c) => { if (!c.course_id) return t("General chat"); const l = c.days.length === 1 ? `${c.days[0].label} · ${c.days[0].kind}` : t.n(c.days.length, "{n} class day", "{n} class days"); return c.focus === "highlights" ? t("{label} · highlights only", { label: l }) : l; };
    // (ChatGPT's and the offline model's own model, kept in ``model`` here: the app keeps it in the chat's scope)
    const mockPick = (m) => { const p = (S.system.ai || {}).provider; return p === "claude" ? m || "sonnet" : ["haiku", "sonnet", "opus"].includes(m) ? "" : m || ""; };
    const summary = (c) => ({ id: c.id, course_id: c.course_id, course_code: c.course_code, title: c.title || (c.messages[0] ? c.messages[0].text.slice(0, 64) : ""), scope_label: label(c), model: ["haiku", "sonnet", "opus"].includes(c.model) ? c.model : "sonnet", pick: mockPick(c.model), effort: c.effort || "", updated_at: c.updated_at, n_messages: c.messages.length, running: c.messages.some((m) => m.status === "streaming") });
    // "Read everything": 15 pages of the slides don't fit whole (chatfiles.js's preview says the same)
    const readOf = (c) => ({ on: c.read_all != null ? !!c.read_all : c.focus === "course", auto: c.read_all == null, pages: 15, total: 48, local: false,
      batches: c.readDone ? 0 : 2, tokens: c.readDone ? 0 : 61500, output: 3300, cached: c.readDone ? 15 : 0, pictures: 15 });
    const view = (c) => ({ ...summary(c), days: c.days, focus: c.focus, slides: c.slides, context_tokens: c.tokens, images: c.slides ? 3 : 0, course_name: "MATH 240 – Probability for Engineers", messages: JSON.parse(JSON.stringify(c.messages)), limits,
      read: readOf(c), read_all: c.read_all == null ? null : c.read_all, reading: ((Studia.mocks.__readings || {})[c.id]) || null, made: JSON.parse(JSON.stringify(c.made || [])),
      chat_models: (S.system.ai || {}).chat_models || mockModels((S.system.ai || {}).provider || "claude") });   // (as chat.py's view)
    Studia.mockReadOf = readOf;
    Studia.mockChats = chats;           // (chatactions.js keeps a started line with its answer here, as the app does)
    const timers = {};
    return {
      chat_courses: () => ({ ok: true, courses: [{ id: "17933", code: "MATH 240", name: "Probability for Engineers", days: 2 }], limits }),
      chat_estimate: (cid, days, focus, slides, send, uploads, model, readAll) => ({ ok: true, tokens: (focus === "highlights" ? 2100 : 23800) * days.length + 700 + (slides ? 2400 : 0), images: slides ? 3 : 0, slides_total: 3, days: days.length,
        read: readOf({ focus, read_all: readAll }) }),
      chat_list: () => ({ ok: true, chats: Object.values(chats).filter((c) => c.messages.length).sort((a, b) => b.updated_at.localeCompare(a.updated_at)).map(summary), limits }),
      chat_get: (id) => (chats[id] ? { ok: true, chat: view(chats[id]) } : { ok: false, error: "This chat no longer exists." }),
      chat_create: (cid, days, focus, slides, model, effort, send, uploads, readAll) => {
        const id = "m" + Math.random().toString(36).slice(2, 8);
        if (uploads && Studia.mocks.chat_adopt) Studia.mocks.chat_adopt(uploads, id);     // the new chat's files become its own
        const known = scope[cid] || [];
        const ds = days.map((k, i) => { const d = known.find((x) => x.day_key === k) || { label: "Wed 14 Oct", kind_label: "Lecture" }; const label = t.date(d.date || "2026-10-14", "short"); return { key: k, n: i + 1, label, kind: t("Lecture"), long: label, gone: false }; });
        chats[id] = { id, course_id: cid, course_code: cid ? "MATH 240" : "", title: "", days: cid ? ds : [], focus, slides, model: model || "sonnet", effort: effort || "", tokens: 23800 * days.length, messages: [], updated_at: now(),
          read_all: readAll == null ? null : !!readAll, made: [] };
        return { ok: true, chat: view(chats[id]) };
      },
      chat_send: (id, text, card) => {
        const c = chats[id];
        // a question card's picks (chat.py's _claim_answer): kept with its answer only as this question goes, once
        let answered = null;
        if (card) {
          const m = c.messages[c.messages.length - 1], a = { ...((m && m.usage || {}).answered || {}) };
          if (!m || m.seq !== card.seq || m.role !== "assistant" || m.status !== "done" || a[card.i]) return { ok: false, error: "This question was already answered." };
          a[card.i] = card.picks; m.usage = { ...(m.usage || {}), answered: a }; answered = { seq: m.seq, answered: a };
        }
        const seq = c.messages.length + 2;
        const sent = Studia.mockSent ? Studia.mockSent(id) : {};        // its files, and what went with it (chatfiles.js)
        c.messages.push({ seq: seq - 1, role: "user", text, status: "done", usage: sent }, { seq, role: "assistant", text: "", status: "streaming", usage: {} });
        c.updated_at = now();
        let i = 0; const m = c.messages[c.messages.length - 1];
        const rd = readOf(c), parts = rd.on && !c.readDone ? rd.batches : 0;      // "Read everything" first, part by part
        let part = 0, read = null;
        // (made up: a video plan asked for in words starts at once; a quiz's topics end with next steps: chatactions.js)
        const said = Studia.mockActAnswer ? Studia.mockActAnswer(text) : "", reply = said || answer;
        const stream = () => {
          timers[id] = setInterval(() => {
            i += 28; m.text = reply.slice(0, i);
            const done = i >= reply.length;
            if (done) { clearInterval(timers[id]); m.status = "done"; m.usage = { input_tokens: 9, cache_creation_input_tokens: seq > 2 ? 140 : 24100, cache_read_input_tokens: seq > 2 ? 24100 : 0, output_tokens: 412, ...(read ? { read } : {}), ...(said ? { all_weeks: true, acts: 2 } : {}), ...(Studia.mockUsage ? Studia.mockUsage(text) : {}) }; }
            emit({ type: "chat", chat_id: id, seq, state: m.status, text: m.text, usage: m.usage, limits });
          }, 70);
        };
        if (!parts) stream();
        else {
          const tick = () => {
            // two parts at once, each with its pages, its clock and the notes so far (chatread.py's news)
            const at = Date.now() / 1000, per = Math.ceil(rd.pages / Math.max(1, parts));
            const live = (k) => ({ n: k + 1, from: k * per + 1, to: Math.min(rd.pages, (k + 1) * per), size: per, try: 1, started: at - 12 - 9 * (k - part),
              files: [{ name: k % 2 ? "Bayes examples.pptx" : "Week04_Student.pdf", kind: "course", pages: Array.from({ length: per }, (_, j) => k * per + j + 1) }],
              noted: k === part ? Math.min(per, 4) : 0, words: k === part ? 380 : 0 });
            m.usage = { reading: { done: part, total: parts, pages: rd.pages, read: Math.round((rd.pages * part) / parts), cached: 0, kind: "study",
              eta: Math.max(0, (parts - part) * 45), at, parts: [part, part + 1].filter((k) => k < parts).map(live) } };
            emit({ type: "chat", chat_id: id, seq, state: "streaming", text: "", usage: m.usage, limits });
            if (part === parts) { clearInterval(timers[id]); c.readDone = true; read = { ...m.usage.reading, unread: [], relevant: 0 }; m.usage = {}; stream(); }
            part += 1;
          };
          tick(); timers[id] = setInterval(tick, Number(window.__readTick || 1400));
        }
        return { ok: true, user_seq: seq - 1, seq, files: sent.files || [], ...(sent.sent ? { sent: sent.sent } : {}), ...(answered ? { answered } : {}) };
      },
      chat_stop: (id) => {
        const c = chats[id]; const m = c && c.messages[c.messages.length - 1];
        if (m && m.status === "streaming") {
          clearInterval(timers[id]); m.status = "stopped";
          const rd = (m.usage || {}).reading;          // stopped while reading: what was read is kept
          m.usage = rd && !m.text ? { read: { ...rd, stopped: true } } : {};
          emit({ type: "chat", chat_id: id, seq: m.seq, state: "stopped", text: m.text, usage: m.usage });
        }
        return { ok: true };
      },
      chat_update: (id, patch) => { Object.assign(chats[id], patch.title != null ? { title: patch.title } : {}, typeof patch.model === "string" ? { model: patch.model } : {}, patch.effort ? { effort: patch.effort } : {}, "read_all" in patch ? { read_all: patch.read_all } : {}); return { ok: true, chat: view(chats[id]) }; },
      chat_delete: (id) => { delete chats[id]; return { ok: true }; },
      ai_usage: () => {
        const u = (read, again, wrote) => ({ read, again, wrote, by: { claude: { read, again, wrote } } });
        return { ok: true, since: "2026-12-16", today: u(48200, 31000, 3100), week: u(312400, 228000, 19800), month: u(312400, 228000, 19800),
          all: u(312400, 228000, 19800), chats: { read: 1284000, again: 902000, wrote: 61200 } };
      },
      chat_export: () => ({ ok: true, path: "chat.md" }),
      // what was made from a chat in the Make window (chat.py's note_made)
      chat_made: (id, rec) => { const c = chats[id]; if (!c) return { ok: false, error: "This chat no longer exists." }; c.made = [...(c.made || []).filter((x) => !rec.id || x.id !== rec.id), rec].slice(-30); return { ok: true, made: JSON.parse(JSON.stringify(c.made)) }; },
    };
  }
})();
