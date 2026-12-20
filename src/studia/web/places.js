/* IEUStudia: Ctrl+K finds pages, features and settings by name, also by the names they had before 5.0 (Weekly
 * digest, Full sync, Exam room, Study plans, Notifications ...), in English and in Turkish. They show above the
 * search's results in the quick box (app.js: renderQuick); Enter or a click goes there. Plugs in through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, esc, I, A, go } = St;
  const MAX = 4;
  // lower case, Turkish letters folded (İ ı ş ğ ç ö ü), so "haftalik" finds "Haftalık özet"
  const fold = (s) => String(s || "").replace(/İ/g, "i").replace(/I/g, "ı").toLowerCase()
    .replace(/[ıi̇]/g, "i").replace(/ş/g, "s").replace(/ğ/g, "g").replace(/ç/g, "c").replace(/ö/g, "o").replace(/ü/g, "u")
    .normalize("NFD").replace(/[̀-ͯ]/g, "");
  const words = (s) => fold(s).split(/[^a-z0-9]+/).filter(Boolean);
  // every word typed starts a word of one of the names
  const matches = (q, names) => { const qs = words(q); return qs.length && names.some((n) => { const ws = words(n); return qs.every((x) => ws.some((w) => w.startsWith(x))); }); };
  const view = (name) => () => go({ name });
  const sec = (id, adv) => () => St.settingsGo(id, adv);

  // [icon, label, where (small), names it is found by, what it does]; labels and names in the language of the moment,
  // the English ones too
  function places() {
    const set = t("Settings");
    // the next quiz or exam: its page (the Exam room before 5.0)
    const next = St.soonExams ? St.soonExams()[0] : null;
    const cid = () => (S.view && S.view.courseId) || undefined;
    const list = [
      ["home", t("Home"), "", ["Home", t("Home")], view("home")],
      ["chat", t("Ask"), "", ["Ask", t("Ask"), "Chat", t("New chat"), "New chat"], view("chat")],
      // (the Study plans and Practice pages before 5.0)
      ["layers", t("My study"), "", ["My study", t("My study"), "Study plans", t("Study plans"), "Video plan", "Review sheet", t("Review sheet"),
        "Practice", t("Practice"), "Flashcards", "Quiz", t("Quiz")], view("study")],
      ...(next ? [["cap", next.e.name, next.c.code, ["Exam room", t("Exam room"), "Exam", t("Exam"), next.e.name],
        () => A["ready-open"]({ dataset: { cid: next.c.id, key: next.key, name: next.e.name } })]] : []),
      // the Make window (create.js), by the names the old dialogs had too
      ...(St.make ? St.make.features().map((f) => [f.icon, f.label, t("Make"), [f.label, "Make", t("Make"), ...f.words], () => f.run(cid())]) : []),
      ["calendar-days", t("Calendar"), "", ["Calendar", t("Calendar"), "Exam room", t("Exam room"), "Coming up"], view("calendar")],
      ["calendar", t("Weekly digest"), t("Home"), ["Weekly digest", t("Weekly digest"), "This week", t("This week")], view("digest")],
      ["wave", t("New recordings"), t("Home"), ["New recordings", t("New recordings")], view("new")],
      ["search", t("Search"), "", ["Search", t("Search")], view("library")],
      ["zap", t("Get lectures ready"), "", ["Get lectures ready", t("Get lectures ready"), "Full sync", t("Full sync"), "Sync everything"], () => A["full-sync"]()],
      ["refresh", t("Check for new"), "", ["Check for new", t("Check for new"), "Sync", t("Sync now")], () => A.sync()],
      ["archive", t("Export for AI chat"), "", ["Export for AI chat", t("Export for AI chat"), "zip"], () => A["cx-open"] && A["cx-open"]({ dataset: { id: "" } })],
      ["folder-open", t("Open IEUStudia folder"), "", ["Open IEUStudia folder", t("Open IEUStudia folder")], () => A["open-output"]()],
      // Settings: each section, and the names of before (Transcription, Notifications, Profiles ...)
      ["settings", set, "", ["Settings", set, "Options"], view("settings")],
      ["settings", t("General"), set, ["General", t("General"), "Background", "Start with Windows", t("Start with Windows"), "Ask before closing", t("Ask before closing")], sec("sec-general")],
      ["eye", t("Appearance"), set, ["Appearance", t("Appearance"), "Theme", t("Theme"), "Dark", "Language", t("Language"), "Reading text", t("Reading text")], sec("sec-look")],
      ["wave", t("Lectures"), set, ["Transcription", t("Transcription"), "Speech model", "Capture slides", t("Capture slides"), "Graphics card", t("Graphics card")], sec("sec-tx")],
      ["ai", t("AI"), set, ["AI", t("AI"), "ChatGPT", "Claude", "Reasoning", "Thinking", t("Thinking"), "Model"], sec("sec-ai")],
      ["target", t("Study"), set, ["Questions in a new quiz", t("Questions in a new quiz"), "New flashcards a day", t("New flashcards a day")], sec("sec-study")],
      ["youtube", t("YouTube videos"), set, ["YouTube", t("YouTube videos"), "Preferred channels", t("Preferred channels"), "Blocked channels", t("Blocked channels")], sec("set-yt", true)],
      ["clock", t("Reminders"), set, ["Reminders", t("Reminders"), "Notifications", t("Notifications")], sec("sec-notify")],
      ["folder-open", t("Files and storage"), set, ["Files", t("Files"), "Storage", t("Storage"), "Subtitles", "Folder"], sec("sec-files")],
      ["user", t("Account"), set, ["Account", t("Account"), "Profiles", t("Profiles"), "Sign out", t("Sign out"), "Add account", t("Add account")], sec("sec-account")],
      ["info", t("About"), set, ["About", t("About"), "Version", "Update", "Logs", "Report a problem", t("Report a problem"), "Run setup again", t("Run setup again")], sec("sec-about")],
      ["globe", t("Services"), set, ["Services", t("Services")], sec("set-services", true)],
    ];
    return list.filter((p) => p[3].some(Boolean)).map(([icon, label, where, names, run]) => ({ icon, label, where, names, run }));
  }
  let last = [];
  St.placesHTML = (q) => {
    last = (q || "").trim().length < 2 || S.mode !== "app" ? [] : places().filter((p) => matches(q, [p.label, ...p.names])).slice(0, MAX);
    if (!last.length) return "";
    return `<div class="qs-places">${last.map((p, i) => `<button class="sr-hit qs-place" data-act="qs-place" data-i="${i}">${I(p.icon, "sm")}<span class="grow"><b>${esc(p.label)}</b>${p.where ? ` <span class="dim">${esc(p.where)}</span>` : ""}</span></button>`).join("")}</div>`;
  };
  St.placeAt = (i) => last[i] || null;
  St.placesFor = (q) => places().filter((p) => matches(q, [p.label, ...p.names])).map((p) => p.label);     // (the tests)
})();
