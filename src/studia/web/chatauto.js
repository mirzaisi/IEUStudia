/* IEUStudia — the chat without a set-up (chatauto.py).
 * Ask opens an empty chat at once, in the course the student came from, with up to four first questions from their
 * own data. One line above the box says what the chat reads ("Reading weeks 3, 9, 10 · 5 lectures, 3 slide files ·
 * Change"), counted from what the app builds for it, so the line is what is sent. Change opens one checklist:
 * Lectures, Slides, Your files, and the options under a fold. A later question about a week the chat doesn't have
 * whole offers "Add week 7" under its answer.
 * The box has one quiet "Sonnet · Medium" button: its menu picks the model and the reasoning level.
 * Plugs into app.js through window.Studia: askNew, autoPreview, autoEmptyHTML, readingLineHTML, readingRender,
 * chatModelBtn, chatOfferHTML; the actions ca-*. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, toast, A } = St;
  const $ = (s, el = document) => el.querySelector(s);
  const PREVIEW_MS = 600;                 // typing: the line is worked out again this long after the last key
  let timer = 0;

  // ---------------------------------------------------------------- words
  // [3, 9, 10] → "3, 9, 10"; [1 … 8] → "1–8"
  const runs = (nos) => {
    const out = [];
    [...new Set(nos)].sort((a, b) => a - b).forEach((n) => { const r = out[out.length - 1]; if (r && n === r[1] + 1) r[1] = n; else out.push([n, n]); });
    return out.map(([a, b]) => (a === b ? String(a) : b === a + 1 ? `${a}, ${b}` : `${a}–${b}`)).join(", ");
  };
  const weeksText = (nos) => (nos.length === 1 ? t("week {n}", { n: nos[0] }) : t("weeks {list}", { list: runs(nos) }));
  const dateText = (iso) => (iso && St.shortDate ? St.shortDate(iso) : iso || "");

  // the line's head: what the chat reads first, or the whole course
  function headText(r) {
    const guess = r.exam && r.exam.weeks_from === "guessed" ? ` ${t("(our guess)")}` : "";
    if (r.exam && r.exam.name && r.lecture) return t("Reading for {exam}: {date} first", { exam: r.exam.name, date: dateText(r.lecture) });
    if (r.exam && r.exam.name) return r.weeks.length ? t("Reading for {exam}: {weeks}", { exam: r.exam.name, weeks: weeksText(r.weeks) }) + guess : t("Reading for {exam}", { exam: r.exam.name });
    if (r.lecture) return t("Reading the lecture of {date}", { date: dateText(r.lecture) });       // (asked from a lecture)
    if (r.weeks.length) return t("Reading {weeks}", { weeks: weeksText(r.weeks) });
    return r.course ? t("Reading the whole course") : t("Reading");
  }
  // each part it reads with its icon: [icon, words]. The pages read before the first answer are counted here, with
  // Change beside them (its Options turn it off)
  // the slide files it reads; with some chosen ones not on this PC, of how many (the notice's number: chat.reading_of)
  const filesText = (r) => (r.files_missing ? t.n(r.files + r.files_missing, "{sent} of {n} slide file", "{sent} of {n} slide files", { sent: r.files })
    : t.n(r.files, "{n} slide file", "{n} slide files"));
  const readTip = (r) => t.n(r.pages,
    "{n} page doesn't fit in one request to {ai}, so {ai} reads it in batches before its first answer and keeps notes of it. The first answer takes longer and uses more of your plan, once: later questions reuse the notes. Change → Read long files in parts turns it off.",
    "{n} pages don't fit in one request to {ai}, so {ai} reads them in batches before its first answer and keeps notes of them. The first answer takes longer and uses more of your plan, once: later questions reuse the notes. Change → Read long files in parts turns it off.",
    { ai: St.aiName ? St.aiName() : "AI" });
  function bitsOf(r) {
    const bits = [];
    if (!r.lectures && !r.all_lectures) {          // (a course with no lecture transcribed yet: what it has, r4-chat)
      if ((r.list || {}).brief) bits.push(["info", t("course info")]);
      if (r.files) bits.push(["file-text", filesText(r)]);
      if (r.uploads) bits.push(["folder", t.n(r.uploads, "{n} of your files", "{n} of your files")]);
      return bits;
    }
    if (r.focus === "highlights") bits.push(["star", t.n(r.lectures, "{n} lecture, highlights only", "{n} lectures, highlights only")]);
    else if (r.whole < r.lectures) bits.push(["lecture", t.n(r.lectures, "{whole} of {n} lecture in full", "{whole} of {n} lectures in full", { whole: r.whole })]);
    else bits.push(["lecture", t.n(r.lectures, "{n} lecture", "{n} lectures")]);
    if (r.files) bits.push(["file-text", filesText(r)]);
    if (r.uploads) bits.push(["folder", t.n(r.uploads, "{n} of your files", "{n} of your files")]);
    // (w-chat) pages read once and kept say so ("pages_new": the ones not read yet; an older reply without it: as
    // before); (w-ui) what "109 pages read first" meant, said plainly (the owner, 18 Dec): pages too long for one
    // request, which the AI goes through in batches before its first answer; the tooltip says why and what it costs
    if (r.pages && r.pages_new === 0) bits.push(["layers", t.n(r.pages, "notes of {n} page", "notes of {n} pages"), readTip(r)]);
    else if (r.pages && r.pages_new && r.pages_new < r.pages) bits.push(["layers", t.n(r.pages_new, "{n} new page to read first", "{n} new pages to read first"), readTip(r)]);
    else if (r.pages) bits.push(["layers", t.n(r.pages, "{n} long page read before answering", "{n} long pages read before answering"), readTip(r)]);
    else if (r.in_parts) bits.push(["layers", t("the rest in parts")]);
    if (!r.course) bits.push(["search", t("matching passages of the rest")]);
    return bits;
  }

  // ---------------------------------------------------------------- the line above the box
  const current = () => S.chat.draft || (S.chat.data && S.chat.data.id === S.chat.id ? S.chat.data : null);
  // a chat's course, for its colour and pictures (covers.js)
  const courseOf = (x) => (x && (St.findCourse(x.course_id) || (x.course_code ? { code: x.course_code, name: x.course_name || "" } : null))) || null;
  const toneOf = (x) => { const c = courseOf(x); return c && window.Covers ? window.Covers.tone(c) : ""; };
  // the exact list behind the line's counts, opened from them (r4-chat): each lecture by its day and week, each file
  // by its name, the course's information
  function listHTML(r) {
    const L = r.list || {}, row = (title, items) => (items.length ? `<div class="ca-ls-row"><small>${esc(title)}</small><span class="ca-ls-items">${items.join("")}</span></div>` : "");
    const chip = (ic, label, sub) => `<span class="ca-ls-chip">${I(ic, "xs")}${esc(label)}${sub ? `<small>${esc(sub)}</small>` : ""}</span>`;
    const lectures = (L.lectures || []).map((d) => chip(d.as === "highlights" ? "star" : d.as === "notes" ? "layers" : "lecture", d.label,
      [d.week ? t("week {n}", { n: d.week }) : "", d.as === "notes" ? t("in parts") : d.as === "highlights" ? t("highlights only") : "", d.first ? t("first") : ""].filter(Boolean).join(" · ")));
    // (everything the counts say is in it: the lecture videos' slides and the pages read first too)
    return `<div class="ca-ls" id="ca-ls">${row(t("Lectures"), lectures)}${L.video ? row(t("Lecture videos"), [chip("monitor", t.n(L.video, "{n} slide", "{n} slides"))]) : ""}
      ${row(t("Slides"), (L.files || []).map((f) => chip("file-text", f.name, f.first ? t("first") : "")))}
      ${row(t("Your files"), (L.uploads || []).map((u) => chip("file", u.name)))}${r.pages ? row(t("Read before answering"), [chip("layers", t.n(r.pages, "{n} long page", "{n} long pages"), t("in batches, notes kept"))]) + `<div class="ca-ls-note">${esc(readTip(r))}</div>` : ""}
      ${L.brief ? row(t("Course info"), [chip("info", t("syllabus, plan, exams, announcements"))]) : ""}</div>`;
  }
  let listOpen = false, listOf = null;          // (open for one chat: another one opens with it shut)
  St.readingLineHTML = () => {
    const x = current();
    if (!x || x.focus === "teach") return "";
    const who = x.id || x;
    if (listOf !== who) { listOpen = false; listOf = who; }
    // no course: a general chat (a new one's banner says it, and picks one)
    if (!x.course_id) return S.chat.draft ? `<div id="ca-line" hidden></div>` : `<div class="ca-line" id="ca-line"><span class="ca-head">${esc(t("General chat"))}</span></div>`;
    const r = x.reading;
    if (!r) return `<div class="ca-line" id="ca-line"><span class="dim">${St.SPIN()} ${esc(t("Working out what to read…"))}</span></div>`;
    const tokens = x.tokens || x.context_tokens, none = !r.lectures && !r.all_lectures;
    // (no lecture yet: said once, by the empty chat's hint while it shows, then here)
    const hinted = x === S.chat.draft && x.lectures === 0;            // (autoEmptyHTML's hint says it)
    const missing = r.missing ? `<span class="ca-missing">${esc(t.n(r.missing, "{n} lecture not transcribed yet", "{n} lectures not transcribed yet"))}</span>`
      : none && !hinted ? `<span class="ca-missing" title="${esc(t("Transcribed lectures make the answers better."))}">${esc(t("No lecture transcribed yet"))}</span>` : "";
    const bits = bitsOf(r).map(([ic, b, tip]) => `<span${tip ? ` title="${esc(tip)}"` : ""}>${I(ic, "sm")}${esc(b)}</span>`).join(""), can = !!r.list && bits;
    // (the counts open their exact list: what goes, by name)
    const counts = can ? `<button type="button" class="ca-bits ca-open" data-act="ca-list" aria-expanded="${listOpen}"${listOpen ? ` aria-controls="ca-ls"` : ""} title="${esc(t("See exactly what it reads"))}">${bits}${I("chevron-down", "xs caret")}</button>`
      : bits ? `<span class="ca-bits">${bits}</span>` : "";
    // (5.3.1) Change goes with the last part before it (the counts, else the words) in one piece, so it is never alone
    // on a line of its own: 1280 wide, the counts filled the line and Change went under them by itself
    const parts = [`<span class="ca-head">${esc(headText(r))}</span>`, counts, missing].filter(Boolean), end = parts.pop();
    return `<div class="ca-line tone${listOpen && can ? " open" : ""}" id="ca-line"${toneOf(x)} ${tokens ? `title="${esc(t("~{k}", { k: St.pagesTok ? St.pagesTok(tokens) : St.pagesOf(tokens) }))}"` : ""}>${parts.join("")}
      <span class="ca-end">${end}<button type="button" class="link ca-change" data-act="ca-change">${esc(t("Change"))}</button></span>${listOpen && can ? listHTML(r) : ""}</div>`;
  };
  St.readingRender = () => {
    const el = $("#ca-line"); if (el) el.outerHTML = St.readingLineHTML();
    const m = $("#ca-model"); if (m) m.outerHTML = St.chatModelBtn();
  };

  // the model and the reasoning level, quietly in the box: one button ("Sonnet · Medium", "GPT-6.1 Sol · High"), one
  // menu with both. The models are the chosen AI's: Claude's three, the ChatGPT models the account lists, the offline
  // models on this PC (ai.chat_models); with only one there is nothing to pick: effort.js's chip stays on its own
  const effortOf = () => (St.effortChat ? St.effortChat() : null);
  const isClaude = () => (S.system.ai || {}).provider === "claude";
  // the levels' heading: the offline model's are "Thinking off / on" (not a "Reasoning" with no reasoning in it)
  const levelsHead = () => ((S.system.ai || {}).provider === "local" ? t("Thinking") : t("Reasoning"));
  // [[id, name, hint, levels]], the one this chat uses and Settings' (a chat's own: x.model for Claude, else x.pick)
  // (the open chat's list is the newest, but only while it is for the AI chosen now: Settings may have changed it)
  St.chatModelsListed = () => {
    const ai = S.system.ai || {}, own = S.chat.data && !S.chat.draft && S.chat.data.chat_models;
    return (own && own.provider === ai.provider ? own : ai.chat_models) || {};
  };
  function models(x) {
    const cm = St.chatModelsListed();
    if (isClaude()) {
      const now = (x && x.model) || S.settings.ai_model || "sonnet";
      const lv = Object.fromEntries((cm.models || []).map((m) => [m.id, m.levels]));   // (Haiku takes fewer)
      return { list: St.modelsFor().map(([v, l, h]) => [v, l, h, lv[v] || null]), now, def: S.settings.ai_model || "sonnet" };
    }
    const def = cm.default || "";
    const list = (cm.models || []).map((m) => [m.id, m.id ? m.label || m.id : t("Default"), !m.id ? t("ChatGPT picks it") : m.id === def ? t("Settings default") : "", m.levels || null]);
    const pick = x && x.pick ? x.pick : "";
    return { list, now: list.some(([v]) => v === pick) ? pick : def, def };
  }
  // the levels the chat's model takes (effort.js asks: they differ between ChatGPT models)
  St.chatModelLevels = () => {
    const x = current(); if (!x) return null;
    const m = models(x), row = m.list.find(([v]) => v === m.now);
    return row && row[3] && row[3].length ? row[3] : null;
  };
  // the model this chat runs with now (its own, else Settings'): picking it again changes nothing
  St.chatModelNow = (x) => models(x).now;
  St.chatModelName = (v) => { const row = models(current()).list.find(([id]) => id === v); return row ? row[1] : v; };
  // what the page sends as a chat's model: Claude's, or ChatGPT's / the offline model's own ("" = Settings')
  St.chatModelArg = (x) => (isClaude() ? (x && x.model) || "" : (x && x.pick) || "");
  St.chatModelBtn = () => {
    const x = current(), m = x ? models(x) : null;
    if (!x || m.list.length < 2) return `<span id="ca-model"></span>`;
    const [, name, hint] = m.list.find(([v]) => v === m.now) || ["", m.now || t("Default"), ""];
    const e = effortOf(), level = e ? e.name(e.level) : "";
    const tip = `${t("Model")}: ${name}${hint ? ` · ${hint}` : ""}${level ? `\n${levelsHead()}: ${level}` : ""}`;
    return `<button type="button" id="ca-model" class="btn ghost sm ca-model ${level ? "both" : ""} ${e && ["high", "xhigh", "max"].includes(e.level) ? "hot" : ""}" data-act="ca-model" aria-haspopup="menu" title="${esc(tip)}">${I(St.isChatGPT() || isClaude() ? "settings" : "cpu", "sm")}<span>${esc(name)}${level ? ` · ${esc(level)}` : ""}</span>${I("chevron-down", "xs")}</button>`;
  };
  function modelMenu(el) {
    const x = current(); if (!x) return;
    const { list, now } = models(x), e = effortOf();
    const redraw = () => {
      const b = $("#ca-model"); if (b) b.outerHTML = St.chatModelBtn();
      const c = $("#eff-chip"); if (c && St.effortChip) c.outerHTML = St.effortChip();     // (another model's levels)
    };
    const items = list.map(([v, l, h]) => ({ id: `m-${v || "default"}`, icon: v === now ? "check" : "ai", label: l, desc: h,
      run: async () => { if (St.chatModel) await St.chatModel(v); redraw(); } }));
    if (e && e.levels.length) {
      // (a heavy level says what it costs when it is picked: effort.js asks once)
      items.push("-", ...e.levels.map((v) => ({ id: `e-${v}`, icon: v === e.level ? "check" : "zap", label: e.name(v),
        run: async () => { if (A["eff-chip"]) await A["eff-chip"]({ value: v }); redraw(); } })));
    }
    St.menu(el, items);
    // the two groups named; the menu kept above (or below) its button now that it is taller
    const m = $("#menu"); if (!m) return;
    m.classList.add("ca-menu");
    const r = el.getBoundingClientRect(), above = m.getBoundingClientRect().top < r.top;
    m.insertAdjacentHTML("afterbegin", `<div class="ca-menu-h" aria-hidden="true">${esc(t("Model"))}</div>`);
    const hr = m.querySelector("hr"); if (hr) hr.insertAdjacentHTML("afterend", `<div class="ca-menu-h" aria-hidden="true">${esc(levelsHead())}</div>`);
    if (e) e.levels.forEach((v) => { const b = m.querySelector(`[data-menu="e-${v}"]`); if (b) b.title = e.about(v); });
    if (above) m.style.top = Math.max(8, r.top - m.offsetHeight - 6) + "px";
  }

  // ---------------------------------------------------------------- a new chat
  // where the student came from: the page's course, and what on it the chat is about
  // (a lecture's player and a plan count too: Ask beside them, chatpanel.js, starts with that lecture or that course)
  function pageOf(v) {
    if (v.name === "day" && S.day && S.day.course) return [S.day.course.id, { kind: "day", day_key: S.day.day_key }];
    if (v.name === "player" && v.dayKey && v.dayKey.includes("|")) return [v.dayKey.split("|")[0], { kind: "day", day_key: v.dayKey }];
    if (v.name === "exam" && v.courseId) return [v.courseId, v.key ? { kind: "exam", key: v.key } : null];
    if (v.name === "course" && v.courseId) return [v.courseId, v.jumpWeek ? { kind: "week", week: v.jumpWeek } : null];
    const plan = v.name === "plan" && v.planId && (S.planCache || {})[v.planId];
    if (plan && plan.course_id) return [plan.course_id, null];
    return null;
  }
  function fromView() {
    const here = pageOf(S.view || {});
    if (here) return here;
    const d = S.chat.draft, c = S.chat.data;
    return [(d && d.course_id) || (c && c.course_id) || null, null];
  }
  St.chatPageOf = () => pageOf(S.view || {});      // (null: a page about no course or lecture)
  // the empty chat being made: a redraw meanwhile doesn't make a second, a course named meanwhile wins. A new chat
  // always opens (r4-chat): in the course asked for or the page's, else the first with a transcribed lecture, else in
  // no course (a general chat); a course with no lecture transcribed yet reads its information and files. NONE: no
  // course, asked for
  const NONE = "-";
  let asking = null, asked = 0;
  function askNew(courseId, from) {
    if (asking && !courseId) return asking;
    const p = asking = makeNew(courseId, from, ++asked);
    p.finally(() => { if (asking === p) asking = null; });
    return p;
  }
  async function makeNew(courseId, from, n) {
    const cr = await call("chat_courses");
    if (n !== asked) return;
    if (!cr.ok) { toast(cr.error, "error"); return; }
    if (cr.limits && Object.keys(cr.limits).length) S.limits = cr.limits;
    const list = cr.courses || [];
    St.askCourses = list;
    if (courseId === NONE) { askDraft(null, null); return; }
    const [here, there] = courseId ? [courseId, from || null] : fromView();
    const known = here && St.findCourse(here);
    const c = list.find((x) => x.id === here) || (known ? { id: known.id, code: known.code, name: known.name || "" } : null)
      || list.find((x) => x.days > 0) || null;
    askDraft(c, c && c.id === here ? there : null);
  }
  // the empty chat itself (at once: a lecture's "Ask about this" types its question into it right after)
  function askDraft(course, from) {
    St.startDraft({ auto: true, course_id: course ? course.id : "", course_code: course ? course.code : "", course_name: course ? course.name || "" : "", from: from || null,
      model: S.settings.ai_model || "sonnet", pick: "", labels: [], days: [], focus: "course", slides: false, send: null, change: null, reading: null, starters: course ? null : [] });
    const d = S.chat.draft;
    if (!course) { drawEmpty(); return; }
    // (from a lecture: questions about that lecture)
    call("chat_starters", course.id, from || null).then((r) => { if (S.chat.draft === d) { d.starters = r.ok ? r.starters : []; d.lectures = r.ok ? r.lectures : null; drawEmpty(); } });
  }
  St.askNew = askNew;
  St.askDraft = askDraft;
  // the old "new chat" dialog's callers (course page, Exam room): the same empty chat, their lectures first
  St.chatPicker = (courseId, preset) => askNew(courseId, preset && preset.days && preset.days.length ? { kind: "days", days: preset.days } : null);

  // what the first question would read: worked out again as the student types (and after Change)
  async function preview(d) {
    if (!d || !d.auto) return;
    const ta = $("#chat-input"), q = ta ? ta.value : S.chat.input || "";
    const seq = d.previewSeq = (d.previewSeq || 0) + 1;      // a slower earlier answer doesn't overwrite a newer one
    const r = await call("chat_auto", d.course_id, q, d.from, St.chatModelArg(d), d.uploads || "", d.change);
    if (S.chat.draft !== d || d.previewSeq !== seq || !r.ok) return;
    const sc = r.scope;
    Object.assign(d, { reading: r.reading, tokens: r.tokens, read: r.read, slidesTotal: r.slides_total, days: sc.days, focus: sc.focus,
      slides: !!sc.slides, send: sc.send, read_all: sc.read_all == null ? null : sc.read_all });
    St.readingRender();
    if (St.chatSideRender) St.chatSideRender();
  }
  St.autoPreview = preview;
  document.addEventListener("input", (e) => {
    if (!e.target || e.target.id !== "chat-input" || !(S.chat.draft && S.chat.draft.auto)) return;
    clearTimeout(timer); const d = S.chat.draft;
    timer = setTimeout(() => preview(d), PREVIEW_MS);
  });

  // an empty chat: the course, the starters, and the things to make
  function starterSub(s) {
    if (s.kind === "exam") return [dateText(s.date), s.weeks && s.weeks.length ? weeksText(s.weeks) + (s.guessed ? ` ${t("(our guess)")}` : "") : ""].filter(Boolean).join(" · ");
    if (s.kind === "stressed") return t.n(s.lectures, "From {n} lecture", "From {n} lectures");
    if (s.kind === "week") return s.missing ? t.n(s.missing, "{n} lecture not transcribed yet", "{n} lectures not transcribed yet") : t("This week's lectures");
    if (s.kind === "last") return s.label || "";
    if (s.kind === "topic") return s.lecture ? t("This lecture's topic") : t("This week's topic");
    if (s.kind === "make") return t("Starts right away");
    return "";
  }
  const ICON = { exam: "cap", stressed: "star", week: "calendar", last: "file-text", topic: "ai", make: "youtube", practice: "list-checks" };
  // a starter's picture: the exam's day as a calendar leaf, a lecture for what was said, the course's cover for its topic
  function starterPic(s, c) {
    const C = window.Covers;
    if (s.kind === "exam" && s.date) {
      const d = new Date(`${s.date}T00:00:00`);
      if (!isNaN(d)) return `<span class="ca-date"><small>${esc(t.date(s.date, "weekday"))}</small><b>${d.getDate()}</b><small>${esc(t.date(s.date, "mon"))}</small></span>`;
    }
    if (C && c && s.kind === "stressed") return C.lecture(c, 0);
    if (C && c && s.kind === "week") return C.lecture(c, 1);
    if (C && c && s.kind === "last") return C.lecture(c, 3);
    if (C && c && s.kind === "topic") return `<span class="ca-cover">${C.art(c, true)}</span>`;
    if (C && s.kind === "make") return `<span class="ca-cover ca-kind-pic">${C.kind(s.make || "videos", c)}</span>`;
    return `<span class="ca-icon">${I(ICON[s.kind] || "chat")}</span>`;
  }
  // the night banner's shapes: grey circles and one orange one, cut off at its edges
  const NIGHT = `<svg class="art" viewBox="0 0 800 200" preserveAspectRatio="xMaxYMid slice" aria-hidden="true" focusable="false"><rect width="800" height="200" fill="var(--ca-night)"/><circle cx="742" cy="10" r="128" fill="var(--ca-night-2)"/><circle cx="742" cy="10" r="72" fill="var(--ca-night-3)"/><circle cx="560" cy="214" r="70" fill="var(--orange, #f47a20)"/><circle cx="640" cy="150" r="7" fill="var(--ca-night-3)"/><circle cx="486" cy="52" r="9" fill="var(--ca-night-2)"/><circle cx="-140" cy="190" r="120" fill="var(--ca-night-2)" opacity=".55"/></svg>`;
  const KINDS = [["videos", "videos", "youtube", () => t("Videos")], ["guide", "prep", "book", () => t("Study guide")], ["cheatsheet", "sheet", "sigma", () => t("Cheatsheet")],
    ["quiz", "quiz", "list-checks", () => t("Quiz")], ["cards", "cards", "layers", () => t("Cards")]];
  St.autoEmptyHTML = () => {
    const d = S.chat.draft; if (!d) return "";
    // (a video plan asked for in words needs ChatGPT or Claude: not offered without them; nor does a starter's "send",
    // a "/quiz" to play, go to the offline model: that gets its words)
    const plans = (S.system.ai || {}).available !== false && (S.system.ai || {}).can_plans !== false;
    const st = d.starters && d.starters.filter((s) => s.kind !== "make" || plans), c = courseOf(d), C = window.Covers, tone = toneOf(d);
    const cards = st == null ? `<div class="skel ca-skel"></div><div class="skel ca-skel"></div>`
      : st.map((s) => `<button type="button" class="ca-starter tone"${tone} data-act="chat-suggest" data-text="${esc((plans && s.send) || s.text)}">${starterPic(s, c)}<span class="text"><b>${esc(s.text)}</b>${starterSub(s) ? `<small>${esc(starterSub(s))}</small>` : ""}</span></button>`).join("");
    // (no course: a general chat, nothing to make from; a course with no lecture transcribed yet: a quiet word that
    // transcribing makes the answers better, r4-chat)
    const make = !d.course_id ? [] : St.openMake ? KINDS.map(([k, pic, ic, label]) => [k, ic, label(), C ? ` style="--h:${C.kindHue(pic)}"` : ""])
      : (S.system.ai || {}).can_plans !== false ? [["plan", "youtube", t("Videos"), ""], ["prep", "cap", t("Study guide"), ""]] : [];
    const hint = !d.course_id ? t("Ask anything, or pick a course to ask about its lectures and files.")
      : d.lectures === 0 ? t("For now it reads the course's files and plan. Transcribed lectures make the answers better.") : "";
    return `<div class="ca-empty"><div class="ca-banner">${NIGHT}<h3>${esc(t("What do you need?"))}</h3>
      <button type="button" class="ca-course" data-act="ca-course" aria-haspopup="menu" title="${esc(t("Course"))}">${c && C ? C.pic(c) : ""}<b>${esc(d.course_code || t("General chat"))}</b><span>${esc(d.course_name || "")}</span>${I("chevron-down", "sm")}</button></div>
      ${st && st.length || st == null ? `<div class="ca-starters">${cards}</div>` : ""}${hint ? `<p class="ca-hint">${I("info", "sm")}<span>${esc(hint)}</span></p>` : ""}
      ${make.length ? `<div class="ca-make"><small>${esc(t("Or make"))}</small>${make.map(([k, ic, label, h]) => `<button type="button" class="ca-mk" data-act="ca-make" data-kind="${k}"><span class="ca-kind tone"${h}>${I(ic, "sm")}</span>${esc(label)}</button>`).join("")}</div>` : ""}</div>`;
  };
  function drawEmpty() {
    const d = S.chat.draft, el = $("#chat-msgs-inner");
    if (d && d.auto && el) el.innerHTML = St.autoEmptyHTML();
  }

  // ---------------------------------------------------------------- Change: one checklist
  // ``to``: the part to show ("slides": What this chat sees → Course slides → Change)
  async function openChange(to) {
    const d = S.chat.draft, c = !d && S.chat.data;
    const spec = d ? { course_id: d.course_id, question: ($("#chat-input") || {}).value || "", came_from: d.from, change: d.change, uploads: d.uploads || "" }
      : c ? { chat_id: c.id } : null;
    if (!spec) return;
    const r = await call("chat_sources", spec);
    if (!r.ok) { toast(r.error, "error"); return; }
    const st = { days: new Set(r.days.filter((x) => x.on).map((x) => x.key)), files: new Set(r.files.filter((x) => x.on).map((x) => x.id)), opt: { ...r.options } };
    const open = r.files.filter((x) => !x.private);      // (the files a chat reads on its own)
    const readOn = () => (st.opt.read_all != null ? st.opt.read_all : !st.opt.highlights);
    const box = (on, act, key, label, sub, first) => `<label class="ca-item ${on ? "on" : ""}"><input type="checkbox" class="check" data-act="${act}" data-key="${esc(key)}" ${on ? "checked" : ""}><span>${esc(label)}${sub ? ` <small>${esc(sub)}</small>` : ""}</span>${first ? `<span class="tag">${esc(t("first"))}</span>` : ""}</label>`;
    const head = (title, n, total, act) => `<header><h3>${esc(title)}</h3><small>${esc(t("{n} of {total}", { n, total }))}</small><span class="grow"></span>
      <button type="button" class="btn ghost sm" data-act="${act}" data-on="1">${esc(t("All"))}</button><button type="button" class="btn ghost sm" data-act="${act}" data-on="0">${esc(t("None"))}</button></header>`;
    const option = (k, label, on) => `<label class="ca-opt"><span>${esc(label)}</span><input type="checkbox" class="switch sm" data-act="ca-opt" data-key="${k}" ${on ? "checked" : ""}></label>`;
    const draw = (fresh) => {
      St.modal(`<div class="ca-change-dlg"><h2>${esc(t("What this chat reads"))}</h2>
        <section>${head(t("Lectures"), st.days.size, r.days.length, "ca-days")}${r.days.length ? `<div class="ca-grid">${r.days.map((x) => box(st.days.has(x.key), "ca-day", x.key, x.label, x.week ? t("week {n}", { n: x.week }) : "", x.first)).join("")}</div>` : `<div class="dim sm">${esc(t("No lecture transcribed yet"))}</div>`}</section>
        <section data-s="slides" tabindex="-1">${head(t("Slides"), st.files.size, open.length + r.files.filter((x) => x.private && st.files.has(x.id)).length, "ca-files")}<div class="ca-list">${r.files.length ? r.files.map((f) => box(st.files.has(f.id), "ca-file", f.id, f.label, f.private ? t("grades or a class list: sent only if you include it") : f.downloaded ? (f.weeks.length ? weeksText(f.weeks) : "") : t("not downloaded yet"))).join("") : `<div class="dim sm">${esc(t("No slide files in this course."))}</div>`}</div></section>
        <section><header><h3>${esc(t("Your files"))}</h3></header>${r.uploads.length ? `<div class="ca-list">${r.uploads.map((u) => `<div class="ca-item on">${I("file-text", "sm")}<span>${esc(u.name)}</span></div>`).join("")}</div>` : `<div class="dim sm">${esc(t("None yet. Add one with the paperclip."))}</div>`}</section>
        <details class="ca-more rd-more"><summary>${esc(t("Options"))}</summary>
          ${option("highlights", t("Only what the lecturer stressed"), st.opt.highlights)}${option("video", t("Slides from the lecture video"), st.opt.video)}
          ${option("images", t("Slide pages as pictures"), st.opt.images)}${option("read_all", t("Read long files in parts"), readOn())}
          ${St.chatSideBtn ? `<button type="button" class="link" data-act="ca-details">${esc(t("Details"))}</button>` : ""}</details>
        <div class="ca-foot"><button class="btn" data-act="modal-close">${esc(t("Cancel"))}</button><button class="btn primary" data-act="ca-use" ${st.days.size || !r.days.length ? "" : "disabled"}>${esc(t("Use these"))}</button></div></div>`, { key: "ca-change", fresh });
    };
    window.__ca = {
      day: (k, on) => { if (on) st.days.add(k); else st.days.delete(k); draw(); },
      file: (k, on) => { if (on) st.files.add(k); else st.files.delete(k); draw(); },
      days: (on) => { st.days = new Set(on ? r.days.map((x) => x.key) : []); draw(); },
      // (All: never a file whose name says grades or a class list; ticked one by one only)
      files: (on) => { st.files = new Set(on ? open.map((x) => x.id) : []); draw(); },
      opt: (k, on) => { st.opt[k] = on; draw(); },
      use: async () => {
        const all = st.days.size === r.days.length && st.files.size === open.length && open.every((x) => st.files.has(x.id)) && !st.opt.highlights && !st.opt.video && st.opt.images !== false && st.opt.read_all == null;
        const change = all ? null : { days: [...st.days], files: [...st.files], highlights: !!st.opt.highlights, video: !!st.opt.video, images: st.opt.images !== false,
          ...(st.opt.read_all != null ? { read_all: !!st.opt.read_all } : {}) };
        if (d) { St.closeModal(); d.change = change; d.reading = null; St.readingRender(); preview(d); return; }
        const res = await call("chat_set_sources", c.id, change || {});
        if (!res.ok) { toast(res.error, "error"); return; }
        St.closeModal();
        if (S.chat.data && S.chat.data.id === c.id) { Object.assign(S.chat.data, { ...res.chat, messages: S.chat.data.messages }); St.renderChatHead(); }
        if (c.messages.length) toast(t("Your next question reads it again once."), "info");
      },
    };
    draw(true);
    const part = to && $(`.ca-change-dlg [data-s="${to}"]`);
    if (part && part.scrollIntoView) { part.scrollIntoView({ block: "start" }); if (part.focus) part.focus({ preventScroll: true }); }
  }
  St.openChange = openChange;

  // ---------------------------------------------------------------- "Add week 7" under an answer
  St.chatOfferHTML = (m) => {
    const c = S.chat.data;
    if (!c || m.role !== "assistant" || m.status === "streaming") return "";
    const q = c.messages.find((x) => x.seq === m.seq - 1 && x.role === "user");
    const offer = q && (q.usage || {}).offer;
    if (!offer || !(offer.weeks || []).length) return "";
    const have = new Set(((c.reading || {}).added) || []);
    const weeks = offer.weeks.filter((n) => !have.has(n));
    if (!weeks.length) return "";
    const label = weeks.length === 1 ? t("Add week {n}", { n: weeks[0] }) : t("Add weeks {list}", { list: runs(weeks) });
    return `<div class="ca-offer"><button type="button" class="btn sm" data-act="ca-add" data-seq="${q.seq}" data-weeks="${weeks.join(",")}">${I("plus", "sm")} ${esc(label)}</button>
      <small class="dim">${esc(t("Reads it in full and answers again"))}</small></div>`;
  };

  Object.assign(A, {
    "ca-change": (el) => openChange(el && el.dataset ? el.dataset.to : ""),
    "ca-model": (el) => modelMenu(el),
    "ca-day": (el) => window.__ca && window.__ca.day(el.dataset.key, el.checked),
    "ca-file": (el) => window.__ca && window.__ca.file(el.dataset.key, el.checked),
    "ca-days": (el) => window.__ca && window.__ca.days(el.dataset.on === "1"),
    "ca-files": (el) => window.__ca && window.__ca.files(el.dataset.on === "1"),
    "ca-opt": (el) => window.__ca && window.__ca.opt(el.dataset.key, el.checked),
    "ca-use": () => window.__ca && window.__ca.use(),
    "ca-details": () => { St.closeModal(); if (A["cf-side"]) A["cf-side"](); },
    "ca-course": async (el) => {
      const d = S.chat.draft; if (!d) return;
      if (!St.askCourses) { const cr = await call("chat_courses"); St.askCourses = cr.ok ? cr.courses : []; }
      // (no course first: a general chat, r4-chat)
      St.menu(el, [{ id: "none", icon: d.course_id ? "chat" : "check", label: t("General chat"), run: () => askNew(NONE) }, "-",
        ...(St.askCourses || []).map((c) => ({ id: c.id, icon: c.id === d.course_id ? "check" : "book", label: `${c.code} · ${c.name}`, run: () => askNew(c.id) }))]);
    },
    "ca-list": () => { listOpen = !listOpen; St.readingRender(); },
    "ca-make": (el) => {
      const d = S.chat.draft, k = el.dataset.kind;
      // (what the chat knows already goes in: the exam its page or question names, its week: r4-chat)
      const r = (d && d.reading) || {}, e = r.exam && r.exam.name ? r.exam : null, f = (d && d.from) || {};
      const pre = e ? { focus: e.name, key: e.key || "", weeks: e.weeks || [] } : f.kind === "exam" && f.key ? { key: f.key } : f.kind === "week" && f.week ? { weeks: [+f.week] }
        : (r.weeks || []).length ? { weeks: r.weeks } : {};
      if (St.openMake) { St.openMake({ course_id: d && d.course_id, kind: k, ...pre }); return; }
      if (A["chat-cmd"]) A["chat-cmd"]({ dataset: { cmd: k } });
    },
    "ca-add": async (el) => {
      const c = S.chat.data; if (!c || c.running) return;
      const weeks = el.dataset.weeks.split(",").map(Number), q = c.messages.find((x) => x.seq === +el.dataset.seq);
      el.disabled = true;
      const r = await call("chat_add_weeks", c.id, weeks);
      if (!r.ok) { el.disabled = false; toast(r.error, "error"); return; }
      if (S.chat.data !== c) return;
      Object.assign(c, { ...r.chat, messages: c.messages });
      St.renderChatHead();
      if (q && A["chat-suggest"]) A["chat-suggest"]({ dataset: { text: q.text } });     // the same question, with the week in full
    },
  });

  // ---------------------------------------------------------------- browser preview (mock)
  // (how "Read everything" stands, as app.js's preview chat has it: 15 pages read first unless Change said no)
  const mockRead = (change) => { const x = change || {}; return St.mockReadOf({ focus: x.highlights ? "highlights" : "course", read_all: x.read_all }); };
  const mockReading = (q, change, from) => {
    const w = (String(q || "").match(/(?:week|hafta)\s*(\d{1,2})/i) || [])[1];
    const quiz = /quiz\s*3/i.test(q || "");
    const days = change && change.days ? change.days.length : 2;
    const iso = from && from.kind === "day" ? (from.day_key || "").split("|")[1] || "" : "";
    const day = !w && from && from.kind === "day" ? (/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso : "2026-10-14") : "";      // (asked from a lecture)
    const rd = mockRead(change);
    // (the exact list the counts open: the made-up course's two lectures and three slide files)
    const lectures = [{ key: "17933|y|lecture", label: t.date("2026-10-07", "short"), week: 3, as: "full", first: quiz || +w === 3 },
      { key: "17933|x|lecture", label: t.date("2026-10-14", "short"), week: 4, as: "full", first: quiz || +w === 4 || !!day }].slice(0, days);
    const files = ["Week03_Student", "Week04_Student", "Week05_Student"].map((name, i) => ({ id: `w${i + 3}`, name }))
      .filter((f) => !(change && change.files) || change.files.includes(f.id));
    return { auto: true, plain: false, list: { lectures, files, uploads: [], brief: true },
      how: quiz ? "exam" : w ? "weeks" : day ? "page" : "course", weeks: quiz ? [3, 4] : w ? [+w] : day ? [4] : [], lecture: day,
      exam: quiz ? { key: "quiz:3", name: "Quiz 3", weeks: [3, 4], weeks_from: "announced" } : null,
      missing: 0, added: [], changed: !!change, lectures: days, whole: days, highlights: 0, in_parts: 0, files: change && change.files ? change.files.length : 3, uploads: 0, pages: rd.on ? rd.pages : 0,
      focus: change && change.highlights ? "highlights" : "course", all_lectures: 2, course: !change };
  };
  const mockDays = ["17933|y|lecture", "17933|x|lecture"];
  Object.assign(St.mocks, {
    chat_auto: (cid, q, from, model, uploads, change) => ({ ok: true, scope: { days: change && change.days ? change.days : mockDays, focus: "course", slides: false, send: { mode: "all", files: [], images: true } },
      reading: mockReading(q, change, from), tokens: 46200, read: mockRead(change), max_tokens: 150000, slides_total: 3 }),
    chat_start: (cid, q, from, model, effort, uploads, change) => {
      const r = St.Mock.chat_create(cid, change && change.days ? change.days : mockDays, "course", false, model, effort, { mode: "all" }, uploads, change && change.read_all != null ? change.read_all : null);
      if (r.ok) { r.chat.reading = mockReading(q, change, from); St.mocks.__readings[r.chat.id] = r.chat.reading; }
      return r;
    },
    __readings: {},
    chat_starters: (cid, from) => (from && from.kind === "day" ? { ok: true, course: { id: cid, code: "MATH 240", name: "Probability for Engineers" }, lectures: 2, starters: [      // (asked from a lecture)
      { kind: "last", text: t("Sum up the lecture of {date}", { date: t.date("2026-10-14", "dm") }), date: "2026-10-14", label: t.date("2026-10-14", "short") },
      { kind: "stressed", text: t("What did my lecturer stress on {date}?", { date: t.date("2026-10-14", "dm") }), lectures: 1 },
      { kind: "topic", text: t("Explain {topic} simply", { topic: "Bayes' theorem" }), week: 4, lecture: true },
      { kind: "exam", text: t("What from {date} matters for {exam}?", { date: t.date("2026-10-14", "dm"), exam: "Quiz 3" }), date: St.mockPlan ? St.mockPlan.exam.date : "2026-10-28", weeks: [3, 4], guessed: false }] }
      : { ok: true, course: { id: cid, code: "MATH 240", name: "Probability for Engineers" }, lectures: 2, starters: [
      { kind: "exam", text: t("What's in {exam}?", { exam: "Quiz 3" }), date: St.mockPlan ? St.mockPlan.exam.date : "2026-10-28", weeks: [3, 4], guessed: false },      // (app.js's one plan)
      { kind: "make", make: "videos", text: t("Make videos for {exam}", { exam: "Quiz 3" }) },
      { kind: "topic", text: t("Explain {topic} simply", { topic: "Bayes' theorem" }) },
      { kind: "stressed", text: t("What did my lecturer stress?"), lectures: 2 }] }),
    chat_sources: (spec) => ({ ok: true, course_id: "17933", uploads: [],
      days: [{ key: "17933|y|lecture", label: t.date("2026-10-07", "short"), kind: t("Lecture"), week: 3, on: true, first: false }, { key: "17933|x|lecture", label: t.date("2026-10-14", "short"), kind: t("Lecture"), week: 4, on: true, first: !!(spec && spec.chat_id) }],
      files: [{ id: "w3", label: "Week03_Student", weeks: [3], downloaded: true, on: true }, { id: "w4", label: "Week04_Student", weeks: [4], downloaded: true, on: true }, { id: "w5", label: "Week05_Student", weeks: [5], downloaded: false, on: true },
        { id: "g4", label: "Lab Grades 21.10.26", weeks: [4], downloaded: false, on: false, private: true }],      // (made up: never on by itself)
      options: { highlights: false, video: false, images: true, read_all: null } }),
    chat_set_sources: (id, change) => { const g = St.Mock.chat_get(id); if (g.ok) g.chat.reading = St.mocks.__readings[id] = mockReading("", change); return g; },
    chat_add_weeks: (id, weeks) => {
      const g = St.Mock.chat_get(id); if (!g.ok) return g;
      const r = St.mocks.__readings[id] || mockReading("", null);
      g.chat.reading = St.mocks.__readings[id] = { ...r, added: [...new Set([...(r.added || []), ...weeks])] };
      return g;
    },
  });
})();
