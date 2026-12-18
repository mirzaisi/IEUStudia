/* IEUStudia — clear notices where the student must know something: in a chat (material that is missing or cut, kept
 * with the answer it belongs to: usage.notices from chat.py; an AI error with what to do) and in plans, review sheets,
 * study packs and cheatsheets (a failed or stopped run: what Resume keeps; a finished one's own warnings at the top).
 * Amber: a warning, red: an error, blue: a note, green: a tip (notices.css). Plugs into app.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, toast, go, A } = St;
  const ICON = { warning: "alert", error: "alert-circle", info: "info", tip: "sparkle" };
  const acts = {};                      // a notice's button -> what it does (kept by a stable key: pages are redrawn)

  // ---------------------------------------------------------------- one notice
  // n: { kind, title, text, detail, actions: [{ label, icon, primary, act, data } | { label, icon, key, run }] }
  function noticeHTML(n) {
    const kind = ICON[n.kind] ? n.kind : "warning";
    const btn = (a) => {
      if (a.run) acts[a.key] = a.run;
      const data = a.run ? { act: "ntc-act", key: a.key } : { act: a.act, ...(a.data || {}) };
      const attrs = Object.entries(data).map(([k, v]) => `data-${k}="${esc(String(v))}"`).join(" ");
      return `<button type="button" class="btn ${a.primary ? "primary" : ""} sm" ${attrs}>${a.icon ? I(a.icon, "sm") + " " : ""}${esc(a.label)}</button>`;
    };
    const buttons = (n.actions || []).filter(Boolean);
    // (``key``: what its close remembers it by, dismiss.js: a chat's notice, by its chat, answer and code)
    return `<div class="ntc ntc-${kind}${n.cls ? " " + n.cls : ""}"${n.key ? ` data-note-key="${esc(n.key)}"` : ""} role="${kind === "error" ? "alert" : "note"}">${I(ICON[kind])}<div class="ntc-body">
      ${n.title ? `<div class="ntc-title">${n.title}</div>` : ""}${n.text ? `<div class="ntc-text">${n.text}</div>` : ""}
      ${n.detail ? `<div class="ntc-detail">${esc(n.detail)}</div>` : ""}
      ${buttons.length ? `<div class="ntc-acts">${buttons.map(btn).join("")}</div>` : ""}</div></div>`;
  }
  const listHTML = (items) => (items.length ? `<div class="ntc-list">${items.map(noticeHTML).join("")}</div>` : "");
  St.noticeHTML = noticeHTML;           // other pages' warnings in the same style ("What this chat sees": chatfiles.js)

  // ---------------------------------------------------------------- an AI error: what it means and what to do
  // in this order: "The offline AI model is not downloaded yet" is set-up, not the network; "Claude took too long to
  // answer" reached Claude (only the app's own network texts say to check the internet connection)
  const RX = [
    ["limit", /usage limit|rate limit|\b429\b|too many requests|kullanım sınır/i],
    ["server", /HTTP 5\d\d|\b50[0234]\b|server error|overloaded|internal error|bad gateway|service unavailable/i],
    ["setup", /not installed|turned off|not downloaded|kurulu değil|kapalı|indirilmedi/i],
    ["signin", /sign[- ]?in|signed in|log ?in|continue with ChatGPT|oturum|giriş|ile devam et|\b40[13]\b|unauthori[sz]ed|forbidden/i],
    ["offline", /internet|network|connection|connect|can't reach|timed? ?out|bağlant|ulaşılam/i],
  ];
  const SETTINGS = /Settings → AI|Ayarlar → Yapay zeka/;   // the message itself sends the student to Settings → AI
  // aierrors.py's own plain words for a failure on the service's side (also its 429 "slow down", not the usage limit)
  const PLAIN_SERVICE = /had a problem on its side|asked IEUStudia to slow down|kendi tarafında bir sorun|yavaşlamasını istedi/i;
  const reason = (msg) => (PLAIN_SERVICE.test(msg || "") ? "server" : (RX.find(([, rx]) => rx.test(msg || "")) || ["other"])[0]);
  const signIn = () => ({ label: t("Open Settings → AI"), icon: "settings", key: "signin", run: () => {
    if (St.settingsGo) St.settingsGo("set-ai"); else go({ name: "settings" });
  } });
  // { title, text, actions } for an error message; ``again``: the button that tries again (chat), or none (a plan:
  // its Resume is in the page's header); ``answered``: the AI that failed when the message doesn't name it
  function explain(msg, again, answered) {
    const ai = ((String(msg || "").match(/\b(ChatGPT|Claude|Codex)\b/) || [])[1] || answered || St.aiName()), r = reason(msg);   // the one that failed (t.html escapes it)
    const n = {
      limit: { title: t.html("You've reached {ai}'s usage limit", { ai }), actions: [again] },
      server: { title: t.html("{ai}'s servers had a problem", { ai }), text: t.html("This is on {ai}'s side. Wait a minute, then try again.", { ai }), actions: [again] },
      offline: { title: t.html("IEUStudia couldn't reach {ai}", { ai }), actions: [again] },
      signin: { title: t.html("{ai} needs you to sign in again", { ai }), actions: [signIn(), again] },
      setup: { title: t.html("{ai} isn't set up on this PC", { ai }), actions: [signIn()] },
      other: { title: t.html("{ai} couldn't finish", { ai }), actions: SETTINGS.test(msg || "") ? [signIn(), again] : [again] },
    }[r];
    // the message itself usually says what to do (the app's plain explanation replaces the generic one); a bare server
    // error ("HTTP 500") goes under the explanation, small
    if (r === "server" && PLAIN_SERVICE.test(msg || "")) return { kind: "error", ...n, text: esc(msg) };
    return { kind: "error", ...n, ...(r === "server" ? { detail: msg || "" } : { text: esc(msg || "") }) };
  }
  St.explainError = explain;

  async function download(ids) {
    const r = await call("materials_download", ids);
    toast(r.ok ? t.n(ids.length, "Downloading {n} file", "Downloading {n} files") : r.error, r.ok ? "success" : "error");
  }

  // ---------------------------------------------------------------- chats
  // the AI that answered (chat.py keeps it with the notices: usage.notices_ai); older answers: the one chosen now
  const answeredBy = (u) => ({ chatgpt: "ChatGPT", codex: "ChatGPT", claude: "Claude", local: t("Offline model") })[u.notices_ai] || "";
  const chatCourse = () => ((S.chat && S.chat.data) || {}).course_id || "";
  // files named in a notice: "Week06.pdf, Week07.pdf and 2 more" (escaped; "" with none)
  function namesOf(names, total) {
    const shown = (names || []).filter(Boolean).map((x) => esc(String(x)));
    if (!shown.length) return "";
    const more = Math.max(0, (+total || 0) - shown.length);
    return more ? t("{list} and {n} more", { list: shown.join(", "), n: t.num(more) }) : t.list(shown);
  }
  St.namesOf = namesOf;
  function chatNotice(n, seq, i, answered) {
    const ai = esc(answered || St.aiName()), key = `c${seq}:${i}`;
    switch (n.code) {
      case "days_gone": return { kind: "warning", title: t.n(n.n, "{n} class day of this chat is gone, so {ai} couldn't read it.", "{n} class days of this chat are gone, so {ai} couldn't read them.", { ai }) };
      case "not_transcribed": {
        const dates = (n.dates || []).map((d) => esc(St.shortDate(d)));
        return { kind: "warning", title: t.n(n.n, "{n} recording isn't transcribed yet, so {ai} didn't get it.", "{n} recordings aren't transcribed yet, so {ai} didn't get them.", { ai }),
          text: `${dates.length ? t.list(dates) + ". " : ""}${t.n(n.n, "Once it's transcribed, a new chat about these lectures includes it.", "Once they're transcribed, a new chat about these lectures includes them.")}`,
          actions: [{ label: t("Transcribe…"), icon: "wave", key, run: () => St.runAction && St.runAction(dates.length === 1 ? { action: "transcribe", date: n.dates[0] } : { action: "sync_course" }, chatCourse()) }] };
      }
      // (named before the Download button gets them: the first few, "and 6 more")
      case "files_missing": return { kind: "warning", title: t.n(n.n, "{n} chosen slide file isn't on this PC, so {ai} didn't get it.", "{n} chosen slide files aren't on this PC, so {ai} didn't get them.", { ai }),
        text: (namesOf(n.names, n.n) ? `<span class="ntc-names">${namesOf(n.names, n.n)}</span><br>` : "") + t.n(n.n, "Download it, then start a new chat about these lectures to include it.", "Download them, then start a new chat about these lectures to include them."),
        actions: (n.ids || []).length ? [{ label: t.n(n.ids.length, "Download {n} file", "Download {n} files"), icon: "download", key, run: () => download(n.ids) }] : [] };
      case "files_cut": return { kind: "warning", title: t.html("The chosen slide files were too long, so {ai} got only their first part.", { ai }), text: t("To send them whole, choose fewer files under Slides.") };
      case "slides_trimmed": return { kind: "info", title: n.files   // the chosen slide files' pictures went first
        ? t.html("{ai} got {sent} of the {total} video slides; your files used the rest.", { ai, sent: n.sent, total: n.total, files: n.files, max: n.max || 60 })
        : t.html("{ai} got {sent} of the {total} video slides: one chat's limit.", { ai, sent: n.sent, total: n.total }) };
      case "no_pictures": return { kind: "info", title: t.html("{ai} can't read pictures, so the slides went as text only.", { ai }) };
      case "pages_unreadable": return { kind: "warning", title: t.n(n.n, "{n} slide page couldn't become a picture; {ai} got its text.", "{n} slide pages couldn't become pictures; {ai} got their text.", { ai }) };
      case "uploads_unreadable": return { kind: "warning", title: t.n(n.n, "{ai} couldn't see {n} page or photo of yours.", "{ai} couldn't see {n} pages or photos of yours.", { ai }) };
      // "Read everything" (chatread.py): off, so pages went as text only; on, and some pages still couldn't be read
      case "pictures_left": return { kind: "info", title: t.n(n.n, "{ai} saw {n} of {total} pages only as text, or cut.", "{ai} saw {n} of {total} pages only as text, or cut.", { ai, total: t.num(n.total || n.n) }),
        text: t("Read everything reads every page first."),
        actions: [{ label: t("Read everything"), icon: "list-checks", key, run: () => St.setReadAll && St.setReadAll(true) }] };
      // the whole course: lectures that don't fit whole, with Read everything off, went as their highlights
      case "lectures_highlights": return { kind: "info", title: t.n(n.n, "{n} lecture didn't fit, so {ai} got only its highlights.", "{n} lectures didn't fit, so {ai} got only their highlights.", { ai }),
        text: t("Read everything reads them whole first."),
        actions: [{ label: t("Read everything"), icon: "list-checks", key, run: () => St.setReadAll && St.setReadAll(true) }] };
      case "pages_not_read": return { kind: "warning", title: t.n(n.n, "{n} page couldn't be read even on a second try, so {ai} didn't get it.", "{n} pages couldn't be read even on a second try, so {ai} didn't get them.", { ai }),
        text: (n.labels || []).length ? esc((n.labels || []).join(", ") + (n.n > n.labels.length ? ", …" : "")) : "" };
      // one request's weight (chatlimits): the first message's pictures, and the ones added with later questions
      case "request_full": return { kind: "info", title: t.n(n.n, "{n} page went as text only: one request to {ai} can't carry more pictures.", "{n} pages went as text only: one request to {ai} can't carry more pictures.", { ai }),
        text: n.read ? t("Read everything reads them first, so their notes come with your question.")
          : t("Choose fewer slide files, or turn on Read everything.") };
      case "pictures_full": return { kind: "info", title: t.html("This chat holds all the pictures {ai} can take; the rest went as notes.", { ai }),
        text: t("A new chat starts afresh.") };
      case "codex_model": return { kind: "info", title: t.html("Codex doesn't offer {model} on your account; it used its default.", { model: esc(n.model || "") }),
        text: t("Settings → AI no longer offers that model.") };
      default: return null;
    }
  }
  // { before: the material notices, error: the error notice } of an answer
  St.chatNotices = (m, isLast) => {
    const u = m.usage || {}, answered = answeredBy(u);
    // (each with a close that hides it in this answer only: never another answer's, never an error with its Try again)
    const chat = ((S.chat && S.chat.data) || {}).id || "";
    const before = listHTML((u.notices || []).map((n, i) => { const x = chatNotice(n, m.seq, i, answered); return x && { ...x, key: `chat:${chat}:${m.seq}:${n.code || i}` }; }).filter(Boolean));
    if (m.status !== "error") return { before };
    // (with the AI off it can't work, and pressing it replaced the answer's own reason with "AI isn't set up")
    const again = isLast && ((S.system || {}).ai || {}).available !== false ? { label: t("Try again"), icon: "retry", primary: true, act: "chat-retry", data: { seq: m.seq } } : null;
    return { before, error: noticeHTML(explain(u.error || "", again, answered)) };
  };

  // ---------------------------------------------------------------- plans, review sheets, study packs, cheatsheets
  // a failed or stopped run: what happened and that Resume keeps the finished steps (the Resume button itself is in
  // the page's header, and a stopped run's own message under its steps)
  // A video plan's: videos for its weeks meanwhile, found with no AI (quickvideos.js)
  St.planStateNotice = (p) => {
    const kept = t("Resume goes on from where it stopped: what's done is kept.");
    const quick = St.qv ? St.qv.planAction(p) : null;
    if (p.status === "error") {
      const n = explain(p.error || "", null);
      return listHTML([{ ...n, text: [n.text, kept].filter(Boolean).join(" "), actions: [...(n.actions || []), quick] }]);
    }
    if (p.status === "paused") return listHTML([{ kind: "info", title: kept, actions: [quick] }]);
    return "";
  };
  // a finished video plan's or review sheet's one warning, only when the student can do something about it: a lecture
  // not transcribed, a file not on this PC, something to read in the slides, YouTube that stopped answering
  St.planWarnings = (p) => {
    const r = p.result || {}, sc = p.scope || {}, cid = p.course_id, lines = [], more = [], actions = [];
    const run = (a) => () => St.runAction && St.runAction(a, cid);
    const days = Array.isArray(r.days_missing) ? r.days_missing.length : r.days_missing || 0, files = r.materials_missing || [];
    if (days) {
      const week = days === 1 && Array.isArray(r.days_missing) ? r.days_missing[0].week : 0;
      lines.push(week ? t("Week {n}'s lecture is not transcribed.", { n: week }) : t.n(days, "{n} lecture is not transcribed.", "{n} lectures are not transcribed."));
      actions.push({ label: t("Transcribe…"), icon: "wave", key: `p${p.id}:tx`, run: run({ action: "transcribe", weeks: sc.weeks || [] }) });
    }
    if (files.length) {
      const ids = files.map((f) => (f && f.id) || f).filter((x) => typeof x === "string");
      lines.push(t.n(files.length, "{n} file is not on this PC.", "{n} files are not on this PC."));
      actions.push({ label: t("Download…"), icon: "download", key: `p${p.id}:dl`, run: ids.length ? () => download(ids) : run({ action: "download_files", weeks: sc.weeks || [] }) });
    }
    if (lines.length) more.push(t("Then press Update."));
    const unseen = (r.completeness || {}).missing_list || [];
    if (unseen.length) (lines.length ? more : lines).push(t.html("Read these in your slides: {list}.", { list: unseen.join("; ") }));
    if (r.refused) (lines.length ? more : lines).push(t("YouTube stopped answering. Update later for more videos."));
    return lines.length ? listHTML([{ kind: "warning", title: lines.join(" "), text: more.join(" "), actions }]) : "";
  };

  // a study pack's or cheatsheet's notes (already worded by studypack.js / cheatsheet.js, in this order): files not on
  // this PC, lectures not transcribed, what the AI left out, the files it planned from only the first pages of, the PDF
  // not made yet
  St.packNotices = (r, notes) => {
    const files = (r.materials_missing || []).map((f) => f.id).filter(Boolean), days = (r.days_missing || []).map((d) => d.day_key).filter(Boolean);
    const out = [];
    let i = 0;
    if ((r.materials_missing || []).length) {
      out.push({ kind: "warning", title: notes[i++], actions: files.length ? [{ label: t.n(files.length, "Download {n} file", "Download {n} files"), icon: "download", key: `k${r.title || ""}:dl`, run: () => download(files) }] : [] });
    }
    if ((r.days_missing || []).length) {
      out.push({ kind: "warning", title: notes[i++], actions: days.length ? [{ label: t("Transcribe"), icon: "wave", key: `k${r.title || ""}:tx`, run: async () => {
        let n = 0;
        for (const k of days) { const res = await call("transcribe_day", k, false); if (res.ok) n += res.queued || 0; }
        toast(n ? t.n(n, "{n} recording queued", "{n} recordings queued") : t("Those lectures are already transcribed (or not recorded yet)."), n ? "success" : "info");
      } }] : [] });
    }
    if ((r.uncovered || []).length) out.push({ kind: "warning", title: notes[i++] });
    if ((r.files_cut || []).length) out.push({ kind: "info", title: notes[i++] });      // (studypack.js cutNote)
    if (!r.pdf) out.push({ kind: "info", title: notes[i++] });
    return listHTML(out);
  };

  Object.assign(A, {
    "ntc-act": (el) => { const f = acts[el.dataset.key]; if (f) f(); },
  });
})();
