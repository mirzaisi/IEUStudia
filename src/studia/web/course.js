/* IEUStudia — Home dashboard and course pages (Weeks, with All lectures and All files · From your lecturer · Study · About).
 * Plugs into app.js through window.Studia (views, events, actions). */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, go, renderView, renderSidebar, emptyHTML, skeleton, openDay, jumpTo, A } = St;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  // dates in the page's language (i18n.js): "14 Oct" · "Wed 14 Oct" · "Wed 14 Oct, 09:05" (Turkish "14 Eki Çar")
  const day = (iso) => (iso ? new Date(iso.slice(0, 10) + "T00:00:00") : null);
  const dm = (iso) => (iso ? t.date(iso.slice(0, 10), "dm") : "");
  const dmw = (iso) => (iso ? t.date(iso.slice(0, 10), "dmw") : "");
  const range = (a, b) => (a ? (b && b !== a ? `${dm(a)} – ${dm(b)}` : dm(a)) : "");
  const daysAgo = (iso) => (iso ? (Date.now() - new Date(iso).getTime()) / 864e5 : Infinity);
  const fmtSize = (n) => (n >= 1048576 ? `${t.num(n / 1048576, 1, false)} MB` : n ? `${Math.max(1, Math.round(n / 1024))} KB` : "");   // 1234.6 MB, not 1,234.6
  const when = (iso) => { const d = iso ? new Date(iso) : null; return d && !isNaN(d) ? `${t.date(d, "dmw")}, ${t.date(d, "time")}` : ""; };
  const pctOf = (w) => t("{n}%", { n: t.num(+w, (String(w).split(".")[1] || "").length) });   // as the syllabus gives it: 7.5% · %7,5
  const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* private mode */ } return null; };

  S.cd = {};                 // course details by id (from course_detail)
  const loadedAt = {};       // when each course's details arrived
  const loadedFor = {};      // the course's summary (S.courses) they were asked for
  S.mat = {};                // download state by material id: {state, done, total, error, open}
  S.loLang = "en";
  S.ann = new Set();         // expanded announcements
  S.alertCat = "key";        // From your lecturer: "key" (weak matches hidden), "all", or a category (an older link's)
  S.weeksOpen = {};          // past weeks the user expanded, by course: {cid: Set(week numbers)}

  // ------------------------------------------------------------------ data
  const loading = {};
  async function loadCourse(cid, quiet) {
    if (loading[cid]) return loading[cid];
    loading[cid] = (async () => {
      const asked = summaryKey(cid);
      const r = await call("course_detail", cid);
      delete loading[cid];
      if (!r.ok) { if (!quiet) toast(r.error, "error"); return; }
      S.cd[cid] = r.course;
      loadedAt[cid] = Date.now();
      loadedFor[cid] = asked;
      if (summaryKey(cid) !== asked) reloadSoon(cid);          // the course changed while it loaded
      const v = S.view;
      if (v.name === "course" && v.courseId === cid) renderView();
      else if (v.name === "home") redrawHome();
    })();
    return loading[cid];
  }
  const reloadTimers = {};
  function reloadSoon(cid) { clearTimeout(reloadTimers[cid]); reloadTimers[cid] = setTimeout(() => loadCourse(cid, true), 250); }
  // A course's summary without a running job's progress: when it is the same, so are its details (announcements and
  // materials come with the "content" event, which reloads them anyway)
  function summaryKey(cid) {
    const c = S.courses.find((x) => x.id === cid);
    return c ? JSON.stringify(c, (k, v) => (k === "progress" || k === "detail" ? undefined : v)) : "";
  }
  const STALE_MS = 10 * 60000;
  let homeFrame = 0;
  function redrawHome() {       // Home shows every course's details: one redraw per frame, however many arrive
    if (homeFrame) return;
    homeFrame = requestAnimationFrame(() => { homeFrame = 0; if (S.view.name === "home") renderView(); });
  }
  // each file once (a unit for two weeks, "Hafta 6 ve 7", is listed in both)
  const eachOnce = (ms) => [...new Map(ms.map((m) => [m.id, m])).values()];
  function allMaterials(d) { return d ? eachOnce([...d.general.flatMap((u) => u.materials), ...d.weeks.flatMap((w) => w.units.flatMap((u) => u.materials))]) : []; }  function findMaterial(id) {
    for (const cid in S.cd) { const m = allMaterials(S.cd[cid]).find((x) => x.id === id); if (m) return { cid, m }; }
    return null;
  }

  // ------------------------------------------------------------------ pieces
  const EXT_ICON = { pdf: "file", pptx: "presentation", ppt: "presentation", docx: "file-text", doc: "file-text" };
  function matRowHTML(m, marks) {          // marks: the words of the files filter in its title
    const st = S.mat[m.id] || {};
    const busy = st.state === "queued" || st.state === "downloading";
    let status = "";
    const mb = (b) => t.num(b / 1e6, b < 1e7 ? 1 : 0, false);           // (how far, in MB, next to its bar)
    if (busy) status = st.total ? `<span class="bar"><i style="width:${Math.round((100 * st.done) / st.total)}%"></i></span> <span class="dim mat-mb">${t("{done} of {total} MB", { done: mb(st.done), total: mb(st.total) })}</span>` : `${SPIN()} ${st.state === "queued" ? (st.offline ? t("Waiting for the internet connection") : t("Waiting")) : t("Downloading")}`;
    else if (st.state === "error") status = `<span class="err-txt" title="${esc(st.error)}">${I("alert-circle", "sm")} ${t("Failed")}</span>`;
    else if (m.downloaded) status = m.outdated ? `<span class="pill processing">${t("Updated on IEULearn")}</span>`
      : `<span class="dim">${m.pages ? (m.ext === "pptx" ? t.n(m.pages, "{n} slide", "{n} slides") : t.n(m.pages, "{n} page", "{n} pages")) : ""} ${fmtSize(m.size)}</span>`;
    else if (m.is_new) status = `<span class="pill new">${t("New")}</span>`;
    const acts = busy ? "" : m.downloaded
      ? `${m.outdated ? `<button class="btn ghost sm" data-act="mat-get" data-id="${m.id}" title="${t("Download the new version")}">${I("download", "sm")}</button>` : ""}
         <button class="btn ghost icon sm" data-act="mat-reveal" data-id="${m.id}" title="${t("Show in folder")}">${I("folder-open", "sm")}</button>`
      : `<button class="btn ghost sm" data-act="mat-get" data-id="${m.id}">${I("download", "sm")} ${t.c("button", "Download")}</button>`;
    const name = m.file_name || m.title;
    return `<div class="mat ${m.downloaded ? "have" : ""} ${m.gone ? "gone" : ""}" data-mid="${esc(m.id)}">
      <span class="mat-ico ext-${esc(m.ext)}">${I(EXT_ICON[m.ext] || "file", "sm")}</span>
      <button class="mat-name" data-act="mat-open" data-id="${esc(m.id)}" title="${m.downloaded ? t.html("{name}: open", { name }) : t.html("{name}: download and open", { name })}">${marks && marks.length ? Match.html(m.title, marks) : esc(m.title)}</button>
      <span class="mat-ext">${esc((m.ext || "").toUpperCase())}</span><span class="mat-st">${status}</span><span class="mat-acts">${acts}</span></div>`;
  }
  function updateMatRow(id) {
    const hit = findMaterial(id);
    if (!hit) return;
    $$(`.mat[data-mid="${CSS.escape(id)}"]`).forEach((el) => { el.outerHTML = matRowHTML(hit.m); });
  }
  // a week's lecture as a picture (5.0 look, pv-study.css): the course's cover with its length, a click opens what was
  // said; its state and its Read and Transcribe as before (the "All lectures" list keeps its rows)
  function lectureTileHTML(c, dd, i = 0) {
    const silent = dd.no_sound && !dd.transcribed;      // nothing to transcribe: its Transcribe queued nothing
    // no speech on Panopto: its own quiet state (not "not transcribed"), with Try again in its ⋯ (r5)
    const quiet = silent ? `${St.silentPill()}
      <button class="btn ghost icon sm lec-more" data-act="menu-silent" data-cid="${esc(c.id)}" data-day="${esc(dd.day_key)}" aria-haspopup="menu" title="${esc(t("More"))}" aria-label="${esc(t("More"))}">${I("more", "sm")}</button>` : "";
    const state = dd.live && !dd.transcribed ? `<span class="pill processing" title="${t("It can be transcribed once Panopto has finished it.")}">${I("video")}${t("Being recorded")}</span>` : dd.transcribed ? `<span class="pill done">${I("check")}${t("Transcribed")}</span>`
      : silent ? quiet : dd.any_done ? `<span class="pill">${t("Partly")}</span>` : dd.is_new ? `<span class="pill new">${t("New")}</span>` : "";
    const name = `${esc(dd.kind_label)}, ${esc(dmw(dd.date))}${dd.parts > 1 ? ` · ${t.n(dd.parts, "{n} part", "{n} parts")}` : ""}`;
    // (a class scene in the course's colours: the board, the screen, the hall, the page, by its place in the week)
    const art = !window.Covers ? "" : Covers.lecture ? Covers.lecture(c, i % 4) : Covers.art(c), len = dd.duration_s ? `<span class="length">${esc(t.dur(dd.duration_s))}</span>` : "";
    // (no speech: a ban, not the clock of one still to transcribe, and not dimmed as waiting)
    const thumb = `<span class="thumb tone"${window.Covers ? Covers.tone(c) : ""}>${art}<span class="play">${I(dd.any_done ? "play" : silent ? "ban" : "clock", "sm")}</span>${len}</span>`;
    return `<div class="lec lec-tile ${dd.transcribed ? "done" : ""} ${dd.any_done ? "" : silent ? "silent" : "waiting"}">
      ${dd.any_done ? `<button class="lec-pic" data-act="open-day" data-day="${esc(dd.day_key)}" tabindex="-1" aria-label="${t("Read")}: ${name}">${thumb}</button>` : `<span class="lec-pic">${thumb}</span>`}
      <span class="lec-name">${name}</span><span class="lec-state">${St.oddMark(dd.anomalies)}${state}</span>
      <span class="lec-acts">${dd.any_done ? `<button class="btn ghost sm" data-act="open-day" data-day="${esc(dd.day_key)}">${I("file-text", "sm")} ${t("Read")}</button>` : ""}
      ${(dd.live ? !dd.ready : dd.transcribed || silent) ? "" : `<button class="btn ghost sm" data-act="tx-day" data-day="${esc(dd.day_key)}"${St.txTitle(St.dayAudio(dd.day_key))}>${I("wave", "sm")} ${t("Transcribe")}${St.txTag(St.dayAudio(dd.day_key))}</button>`}</span></div>`;
  }
  // a folded week's lectures and files as small chips beside its title (a lecture's opens what was said, a file opens)
  function weekChipsHTML(w, mats, summary) {
    const lec = w.days.slice(0, 3).map((dd) => (dd.any_done
      ? `<button class="week-chip" data-act="open-day" data-day="${esc(dd.day_key)}" title="${esc(dd.kind_label)}, ${esc(dmw(dd.date))}">${I("play", "sm")}<span>${esc(t.date(dd.date, "dm"))}</span>${dd.duration_s ? `<small>${esc(t.dur(dd.duration_s))}</small>` : ""}</button>`
      : dd.no_sound && !dd.transcribed ? `<span class="week-chip silent" title="${esc(dd.kind_label)}, ${esc(dmw(dd.date))} · ${esc(t("No speech"))}">${I("ban", "sm")}<span>${esc(t.date(dd.date, "dm"))}</span></span>`
      : `<span class="week-chip waiting" title="${esc(dd.kind_label)}, ${esc(dmw(dd.date))}">${I("clock", "sm")}<span>${esc(t.date(dd.date, "dm"))}</span></span>`));
    const files = mats.slice(0, Math.max(0, 3 - lec.length)).map((m) => `<button class="week-chip doc" data-act="mat-open" data-id="${esc(m.id)}" title="${esc(m.file_name || m.title)}">${I(EXT_ICON[m.ext] || "file", "sm")}<span>${esc(m.title)}</span></button>`);
    const more = w.days.length + mats.length - lec.length - files.length;
    return lec.length + files.length ? `<span class="week-chips" title="${esc(summary)}">${[...lec, ...files].join("")}${more > 0 ? `<span class="week-chip more">+${more}</span>` : ""}</span>` : "";
  }

  // ------------------------------------------------------------------ heads-up: what the lecturer said
  // category → [label, icon]; a function, so the labels are looked up when drawn (in the language loaded by then)
  const CATS = () => ({ final: [t("Final"), "cap"], midterm: [t("Midterm"), "cap"], quiz: [t("Quiz"), "target"], exam: [t("Exam"), "cap"], project: [t("Project"), "layers"],
    homework: [t("Homework"), "file-text"], schedule: [t("Schedule"), "calendar"], important: [t("Stressed"), "alert"], not_needed: [t("Not needed"), "minus"] });
  function markHL(text, hl) {
    if (!hl || !(hl[1] > hl[0])) return esc(text);
    return esc(text.slice(0, hl[0])) + `<mark>${esc(text.slice(hl[0], hl[1]))}</mark>` + esc(text.slice(hl[1]));
  }
  function catChip(k, n, act) {
    const [label, icon] = CATS()[k] || [k, "alert"];
    const attrs = act ? `data-act="alert-cat" data-cat="${k}"` : "";
    return `<${act ? "button" : "span"} class="cat-chip cat-${k}" ${attrs}>${I(icon, "xs")}${esc(label)}${n != null ? ` <b>${n}</b>` : ""}</${act ? "button" : "span"}>`;
  }
  // the assessment plan the lecturer announced: which week, which learning outcomes
  const pad2 = (n) => String(n).padStart(2, "0");
  const localToday = () => { const now = new Date(); return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`; };
  const monday = (iso) => { const d = day(iso); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d; };
  // A quiz announced for a week is held in one of the course's classes that week (the backend lists them from the
  // lecture days): it is done once they are all over. Midterms and finals follow the exam schedule, so for them only
  // the week counts. Before that, how far away it is counts calendar weeks.
  // code is what the code compares ("" no week, "done", "today", "this-week", "next-week", "later"); rel is the words shown.
  function weekRel(d, no, kind = "quiz") {
    const w = no && d.weeks.find((x) => x.no === no);
    if (!w || !w.start) return { w, code: "", rel: "", past: false };
    const now = new Date(), today = localToday(), hm = `${pad2(now.getHours())}:${pad2(now.getMinutes())}`;
    const classes = kind === "quiz" ? w.classes || [] : [], left = classes.filter((c) => c.date > today || (c.date === today && c.end > hm));
    if (w.past || (classes.length && !left.length)) return { w, code: "done", rel: t.c("assessment", "done"), past: true };
    const next = left.length ? left[0].date : w.start > today ? w.start : today;
    const n = Math.round((monday(next) - monday(today)) / 6048e5);
    const code = next === today && left.length ? "today" : n <= 0 ? "this-week" : n === 1 ? "next-week" : "later";
    const rel = code === "today" ? t("today") : code === "this-week" ? t("this week") : code === "next-week" ? t("next week") : t("in {n} weeks", { n });
    return { w, code, rel, past: false, now: n <= 0, days: left.map((c) => c.date) };
  }
  // the day the student set in its Exam room ("Set the exact day": quizzes.assessments' "on"), "" for none
  const ownDay = (d, key) => { const a = ((d && d.assessments) || []).find((x) => x.key === key); return a && a.on && a.on.from === "yours" ? a.on.date : ""; };
  // an assessment of the plan: the day (and time) an announcement gave for it, as the calendar shows it ("Quiz 2 is
  // on Friday, 6 November"), else the day the student set, else its week. Done once that day is over.
  function planRel(d, e) {
    const date = e.date || ownDay(d, e.key || `${e.kind}:${e.no}`);
    if (!date) return weekRel(d, e.week, e.kind);
    const today = localToday();
    const w = d.weeks.find((x) => x.start && date >= x.start && date <= (x.end || x.start)) || (e.week ? d.weeks.find((x) => x.no === e.week) : undefined);
    const at = { w, date, time: e.date ? e.time || "" : "" };
    if (date < today) return { ...at, code: "done", rel: t.c("assessment", "done"), past: true };
    const n = Math.round((monday(date) - monday(today)) / 6048e5);
    const code = date === today ? "today" : n <= 0 ? "this-week" : n === 1 ? "next-week" : "later";
    const rel = code === "today" ? t("today") : code === "this-week" ? t("this week") : code === "next-week" ? t("next week") : t("in {n} weeks", { n });
    return { ...at, code, rel, past: false, now: n <= 0, days: [date] };
  }
  St.planRel = planRel;              // (the tests)
  const dayAt = (r) => (r.date ? dmw(r.date) + (r.time ? `, ${r.time}` : "") : "");     // Fri 6 Nov, 10:00
  function loLabel(los) {
    const runs = [];
    for (const n of los) { const r = runs[runs.length - 1]; if (r && n === r[1] + 1) r[1] = n; else runs.push([n, n]); }
    return runs.map(([a, b]) => (a === b ? `LO${a}` : `LO${a}–LO${b}`)).join(", ");
  }
  function loTitle(d, los) {
    return los.map((n) => [`LO${n}: ${d.outcomes_en[n - 1] || "?"}`, d.outcomes_tr[n - 1] && d.outcomes_tr[n - 1] !== d.outcomes_en[n - 1] ? `   IEULearn LO${n}: ${d.outcomes_tr[n - 1]}` : ""].filter(Boolean).join("\n")).join("\n");
  }
  function upcoming(d) {
    return ((d && d.alerts && d.alerts.plan) || []).filter((e) => !planRel(d, e).past);
  }
  // the syllabus' exam weeks this week and next that no announcement covers (a course whose lecturer posted no
  // assessment plan): Coming up lists them too, as the Calendar and the reminders do, as the Exam room has them
  // (quizzes.assessments: a two-week exam period is one, one a week from an announced exam is that exam), on the day
  // set in its Exam room if one was; a click opens its room
  function examWeeks(d) {
    return ((d && d.assessments) || []).filter((e) => e.syllabus).map((e) => {
      const first = e.first_week || e.week, own = ownDay(d, e.key);
      let r = own ? planRel(d, { ...e, date: own }) : weekRel(d, first, "exam");
      if (!own && r.past && first !== e.week) r = weekRel(d, e.week, "exam");          // (a period's second week)
      return { w: r.w || d.weeks.find((x) => x.no === first), name: e.name, key: e.key, r };
    }).filter((x) => x.w && (x.r.now || x.r.code === "next-week"));
  }
  St.examWeeks = examWeeks;          // (the tests)
  // when it is: the day (and time) an announcement gave, the class day(s) still ahead if the course's schedule is
  // known, else the week's dates
  const relWhen = (r) => (r.date ? dayAt(r) : r.days && r.days.length && r.days.length <= 2 ? t.list(r.days.map(dmw), "disjunction") : r.w ? range(r.w.start, r.w.end) : "");
  // Home's Next (home.js): every course's quizzes and exams this week and next, this week's first
  // the course page's next row (quizzes.assessments: a day the chat or the student set, the syllabus's) in the next
  // two weeks, for the ones the announcements left out: the same exam on both pages
  function assessSoon(c, d, have) {
    const today = localToday(), soon = new Date(); soon.setDate(soon.getDate() + 13);
    const until = `${soon.getFullYear()}-${String(soon.getMonth() + 1).padStart(2, "0")}-${String(soon.getDate()).padStart(2, "0")}`;
    const cur = d.weeks.find((w) => w.current), seen = (a) => have.some((x) => (a.key && x.e.key === a.key) || x.e.name === a.name);
    return aheadOf(d).filter((a) => !seen(a)).map((a) => {
      const on = a.on || {}, now = cur ? a.week === cur.no || (!!on.date && on.date >= (cur.start || "") && on.date <= (cur.end || "")) : false;
      const w = St.examroom ? St.examroom.when(on) : { day: on.date ? dmw(on.date) : "", rel: "" };
      return { c, d, e: { name: a.name, key: a.key, los: a.los || [] }, r: { now, date: on.date || "", rel: w.rel, assess: [w.rel, w.day].filter(Boolean).join(" · ") },
        soon: now || (on.date ? on.date <= until : cur && a.week === cur.no + 1) };
    }).filter((x) => x.soon && (!x.r.date || x.r.date >= today));
  }
  St.soonExams = () => S.courses.filter((c) => c.code).flatMap((c) => {
    const d = S.cd[c.id];
    if (!d) return [];
    const plan = [...upcoming(d).map((e) => ({ c, d, e, r: planRel(d, e) })).filter((x) => x.r.now || x.r.code === "next-week"),
      ...examWeeks(d).map((x) => ({ c, d, e: { name: x.name, key: x.key, los: [] }, r: x.r }))];
    return [...plan, ...assessSoon(c, d, plan)];
  }).map((x) => {
    const a = (x.d.assessments || []).find((y) => (x.e.key && y.key === x.e.key) || y.name === x.e.name);       // (its weeks: quizzes.assessments)
    return { ...x, key: x.e.key || (a || {}).key || "", weeks: (a || {}).weeks || [], guessed: (a || {}).weeks_from === "guessed",
      when: x.r.assess != null ? x.r.assess : x.r.code === "today" ? [x.r.rel, x.r.time].filter(Boolean).join(" · ") : [x.r.rel, relWhen(x.r)].filter(Boolean).join(" · ") };
  }).sort((x, y) => (y.r.now ? 1 : 0) - (x.r.now ? 1 : 0) || String(x.r.date || (x.r.w || {}).start || "").localeCompare(String(y.r.date || (y.r.w || {}).start || "")));
  // a course's next quiz or exam (its card on Home): its name and " · Fri 13 Nov" (or its week)
  St.nextExam = (d) => {
    const e = upcoming(d)[0];
    if (!e) { const s = syllabusExam(d); return s ? `${s.name} · ${s.when}` : ""; }
    const r = planRel(d, e), when = r.date ? (r.code === "today" ? r.rel : dmw(r.date)) : e.week ? r.rel || t("week {n}", { n: e.week }) : "";
    return [e.name, when].filter(Boolean).join(" · ");
  };
  // a quiz or an exam opens its Exam room (examroom.js: "ready-open", by its key or name), a syllabus's exam week on
  // a week card too (by its label and week: examroom.find gives the exam it is part of)
  const examKey = (w) => `syllabus:${w.exam_label || t("Exam")}:${w.no}`;
  const readyTip = (d, e) => t("Open its page: what it covers and what is missing") + (e.los.length ? "\n" + loTitle(d, e.los) : "");
  function planHTML(c, d) {
    const plan = (d.alerts && d.alerts.plan) || [];
    if (!plan.length) return "";
    return `<div class="card plan"><div class="mg-head"><b>${I("cap", "sm")} ${t("Assessment plan")}</b><span class="dim">${t("as announced on IEULearn")}</span></div>
      ${plan.map((e) => {
        const r = planRel(d, e);
        return `<div class="plan-row ${r.past ? "past" : ""} ${r.now ? "now" : ""}">
          <span class="plan-name kind-${e.kind}">${esc(e.name)}</span>
          <span class="plan-when">${e.week || r.date ? `${e.week ? t("Week {n}", { n: e.week }) : ""}${r.date ? `${e.week ? " · " : ""}${esc(dayAt(r))}` : r.w && r.w.start ? ` · ${esc(range(r.w.start, r.w.end))}` : ""}` : `<span class="dim">${t("week not announced")}</span>`}${r.rel ? ` <span class="plan-rel">${esc(r.rel)}</span>` : ""}</span>
          <span class="plan-los">${e.los.length ? e.los.map((n) => `<span class="lo-chip" title="${esc(loTitle(d, [n]))}">LO${n}</span>`).join("") : `<span class="dim">${t("no outcomes listed")}</span>`}</span>
          <span class="plan-acts">${e.week && !r.past ? `<button class="btn sm" data-act="ready-open" data-cid="${esc(c.id)}" data-name="${esc(e.name)}">${t("Open")}</button>` : ""}
          <button class="btn ghost sm plan-src" data-act="plan-ann" data-cid="${esc(c.id)}" data-ann="${esc(e.sources[0].id)}" title="${esc(e.sources.map((s) => s.title).join("\n"))}">${I("megaphone", "xs")}<span>${esc(e.sources[0].title)}</span></button></span></div>`;
      }).join("")}</div>`;
  }
  // ------------------------------------------------------------------ From your lecturer (5.0): one list, newest first
  // Each announcement, what the lecturer said in class about quizzes, exams, homework and the schedule, and the moments
  // stressed (practice.js reads them): one row each, by date, that opens in place. A weak match (a word said in passing:
  // "the other tools are homework for you", "be careful") and a moment said in passing hide behind "Show n more", never
  // dropped. Week chips and a subject (the ⋯ menu, or an older link's "alert-cat") narrow it; the AI's ranked list of
  // what was stressed is one card above it, its Sum up beside the chips.
  const DUE_WORDS = /\b(?:due|deadline|submit\w*|upload\w*|hand (?:it |them )?in|turn (?:it |them )?in)\b|teslim|son gün|son tarih|yükle/i;
  const weakAlert = (a) => a.source === "lecture" && (a.category === "important" || (a.category === "homework" && !DUE_WORDS.test(a.text || "")));
  St.weakAlert = weakAlert;          // (the tests)
  S.lectOpen = new Set();            // rows opened, by key (an announcement's by its id in S.ann, as links open it)
  const MOMENT_CAT = { exam: "exam", stressed: "important", not_needed: "not_needed" };
  const weekKey = (r) => (r.week == null ? "other" : String(r.week));
  const clip = (s, n) => { const x = String(s || "").replace(/\s+/g, " ").trim(); return x.length > n ? `${x.slice(0, n - 1).trimEnd()}…` : x; };
  function lectRows(d, st) {
    const items = (d.alerts || {}).items || [], tags = {};       // an announcement's subject, as the matching found it
    items.filter((a) => a.source === "announcement" && a.announcement_id).forEach((a) => { if (!tags[a.announcement_id]) tags[a.announcement_id] = a.category; });
    const rows = (d.announcements || []).map((a) => ({ key: "a:" + a.id, kind: "ann", at: a.posted_at || "", cat: tags[a.id] || "", a }));
    const moments = st ? [...st.weeks.flatMap((w) => w.items.map((it) => ({ it, week: w.no, cat: MOMENT_CAT[it.kind] || "important", weak: !(it.top || w.items.every((x) => !("top" in x))) }))),
      ...(st.not_needed || []).map((it) => ({ it, week: it.week == null ? null : it.week, cat: "not_needed", weak: false }))] : [];
    // a sentence both matched and stressed shows once, as the moment (it can be picked for a quiz), with the match's
    // subject ("Next week we have a quiz" stays a quiz) and hidden only if both were weak
    const same = (q, it) => q.day_key === it.day_key && +q.part === +it.part && Math.abs((+q.t || 0) - (+it.t || 0)) < 20;
    items.filter((q) => q.source === "lecture").forEach((q) => {
      const m = moments.find((x) => same(q, x.it));
      if (!m) return rows.push({ key: `q:${q.day_key}|${q.part}|${q.t}`, kind: "said", at: q.date || "", cat: q.category, weak: weakAlert(q), q });
      if (!m.q) { m.q = q; if (m.cat !== "not_needed" && q.category) m.cat = q.category; }
      m.weak = m.weak && weakAlert(q);
    });
    // (a moment's date has its time in the lecture; an older one only its day)
    moments.forEach(({ it, week, cat, weak }) => rows.push({ key: "s:" + it.id, kind: "moment", at: it.date || it.day || "", cat, weak, week, it }));
    const weekOf = (iso) => { const x = String(iso || "").slice(0, 10), w = x && d.weeks.find((k) => k.start && k.start <= x && x <= (k.end || k.start)); return w ? w.no : null; };
    rows.forEach((r) => { if (r.week === undefined) r.week = weekOf(r.at); });
    // newest first: by day, then by the time it was posted or said (the same lecture's by part and place in it)
    const day = (r) => String(r.at).slice(0, 10), hm = (r) => String(r.at).slice(11, 16);
    const inLect = (r) => (r.kind === "ann" ? null : r.q || r.it);
    return rows.sort((x, y) => {
      const a = inLect(x), b = inLect(y);
      if (day(x) !== day(y)) return day(y).localeCompare(day(x));
      if (a && b && a.day_key === b.day_key) return (+b.part || 1) - (+a.part || 1) || (+b.t || 0) - (+a.t || 0);
      return hm(y).localeCompare(hm(x));
    });
  }
  St.lectRows = lectRows;            // (the tests)
  function lectRowHTML(c, r, picked) {
    const open = r.kind === "ann" ? S.ann.has(r.a.id) : S.lectOpen.has(r.key);
    const chip = r.cat ? catChip(r.cat) : `<span class="cat-chip">${t("Announcement")}</span>`;
    let line, body;
    if (r.kind === "ann") {
      const a = r.a, flash = S.flashAnn && S.flashAnn.id === a.id && Date.now() < S.flashAnn.until;
      line = `<b>${esc(a.title)}</b>${a.is_new ? ` <span class="pill new">${t("New")}</span>` : ""}${open ? "" : ` <span class="lt-snip">${esc(clip(a.body, 140))}</span>`}`;
      body = `<div class="lt-meta">${esc(a.author || "")}${a.posted_at ? ` · ${esc(when(a.posted_at))}` : ""}</div><div class="lt-full">${linkText(a.body, c.id)}</div>`;
      return `<div class="lt-row k-ann ${open ? "open" : ""} ${flash ? "flash" : ""}" data-ann-id="${esc(a.id)}">${lineHTML(r, "megaphone", t("Announcement"), chip, line, open)}${open ? `<div class="lt-body">${body}</div>` : ""}</div>`;
    }
    const x = r.kind === "said" ? r.q : r.it, on = r.kind === "moment" && picked.has(x.id);
    line = `“${open ? markHL(x.text || "", x.hl) : esc(x.text || "")}”${x.lang === "tr" ? ` <span class="tag-tr">TR</span>` : ""}${on ? `<span class="lt-picked" title="${esc(t("Picked for a quiz"))}">${I("check", "xs")}<span class="vh">${esc(t("Picked for a quiz"))}</span></span>` : ""}`;
    const others = (x.categories || []).filter((k) => k !== x.category && k !== "important" && CATS()[k]).slice(0, 3);
    const meta = [`${I("video", "xs")} ${esc(t("Lecture"))} · ${esc(dmw(x.date || x.day))}`, x.part ? esc(t("part {n}", { n: x.part })) : "", esc(x.ts || ""),
      x.n > 1 ? esc(t("said {n} times", { n: x.n })) : "",
      x.other_section ? `<span class="pill other-sec" title="${esc(t("Heard in another section's lecture: dates and details may differ for your section"))}">${esc(x.other_section)}</span>` : "",
      ...others.map((k) => `<span class="cat-mini cat-${k}">${esc(CATS()[k][0])}</span>`)].filter(Boolean).join(" · ");
    const go = `data-day="${esc(x.day_key)}" data-part="${x.part || 1}" data-t="${x.t || 0}"`;
    const acts = `<button class="btn sm" data-act="${r.kind === "said" ? "alert-open" : "pr-moment"}" ${go}>${I("play", "sm")} ${t("Read it in the transcript")}</button>
      ${r.kind === "moment" && x.kind !== "not_needed" ? `<button class="btn sm ${on ? "on" : ""}" data-act="st-pick" data-cid="${esc(c.id)}" data-id="${esc(x.id)}" aria-pressed="${on}">${I(on ? "check" : "plus", "sm")} ${t("Pick it for a quiz")}</button>` : ""}`;
    body = `<div class="lt-meta">${meta}</div><div class="lt-acts">${acts}</div>`;
    return `<div class="lt-row k-${r.kind} ${open ? "open" : ""}">${lineHTML(r, "video", t("Said in class"), chip, line, open)}${open ? `<div class="lt-body">${body}</div>` : ""}</div>`;
  }
  // a row's one line: what it is (where it comes from, its subject), the line itself, its day
  const lineHTML = (r, icon, what, chip, line, open) => `<button class="lt-line" data-act="lt-row" data-key="${esc(r.key)}" aria-expanded="${open}">
      <span class="lt-ico k-${r.kind} ${r.cat === "not_needed" ? "quiet" : ""}" title="${esc(what)}">${I(icon, "sm")}<span class="vh">${esc(what)}</span></span>${chip}<span class="lt-text">${line}</span>
      <span class="lt-date">${esc(dm(r.at))}</span>${I("chevron-down", "sm")}</button>`;
  function lecturerHTML(c, d) {
    const pr = St.practice && St.practice.lect ? St.practice.lect(c) : null;     // what was stressed, once read
    const st = pr && pr.s, P = S.practice || { week: {}, picked: {} };
    const rows = lectRows(d, st), f = S.alertCat || "key", cat = f !== "key" && f !== "all" ? f : "";
    const sum = pr ? pr.sumCard : "";
    if (!rows.length && !sum) {
      return `<div class="card lt-empty" title="${esc(c.counts.done ? "" : t("What your lecturer says in class shows here once a lecture is transcribed."))}">${I("megaphone")}<span>${t("Nothing from your lecturer yet")}</span></div>`;
    }
    const shown = rows.filter((r) => (cat ? r.cat === cat : f === "all" || !r.weak));
    const weeks = [...new Set(shown.map(weekKey))];
    const wf = weeks.includes(P.week[c.id]) ? P.week[c.id] : "all";
    const list = shown.filter((r) => wf === "all" || weekKey(r) === wf);
    const hidden = cat || f === "all" ? 0 : rows.filter((r) => r.weak && (wf === "all" || weekKey(r) === wf)).length;
    const wname = (k) => (k === "other" ? t("Other") : t("Week {n}", { n: k }));
    const chips = weeks.length > 1 ? `<div class="fchips">${[["all", t("All weeks"), shown.length], ...weeks.map((k) => [k, wname(k), shown.filter((r) => weekKey(r) === k).length])]
      .map(([k, l, n]) => `<button class="fchip ${wf === k ? "on" : ""}" data-act="st-week" data-cid="${esc(c.id)}" data-week="${esc(k)}" aria-pressed="${wf === k}">${esc(l)} <span>${n}</span></button>`).join("")}</div>` : "";
    const subject = cat ? `<button class="cat-chip cat-${esc(cat)} lt-subject" data-act="alert-cat" data-cat="key" title="${esc(t("Clear"))}">${esc((CATS()[cat] || [cat])[0])}${I("x", "xs")}</button>` : "";
    const picked = (pr && pr.picked) || new Set();
    // once moments are picked: a quiz on them (not black: the next row's Get ready is the page's one)
    const quiz = picked.size ? `<button class="btn sm lt-quiz" data-act="st-quiz" data-cid="${esc(c.id)}" ${St.aiBtn(pr.canAI, true)}>${I("list-checks", "sm")} ${esc(t.n(picked.size, "Quiz me on {n} moment", "Quiz me on {n} moments"))}</button>
      <button class="btn ghost icon sm" data-act="lt-unpick" data-cid="${esc(c.id)}" title="${esc(t("Clear"))}" aria-label="${esc(t("Clear"))}">${I("x", "sm")}</button>` : "";
    const menu = (st && st.total) || rows.some((r) => r.cat) || (d.announcements || []).some((a) => a.is_new);
    const bar = `<div class="lt-bar">${subject}${chips}<span class="spacer"></span>${quiz}${pr ? pr.sumBtn : ""}
      ${menu ? `<button class="btn icon sm" data-act="lt-menu" data-cid="${esc(c.id)}" aria-haspopup="menu" title="${esc(t("More"))}" aria-label="${esc(t("More"))}">${I("more", "sm")}</button>` : ""}</div>`;
    // the rows, a week's title where the week changes
    const out = [];
    let last = null;
    for (const r of list) {
      const k = weekKey(r);
      if (k !== last) {
        const w = d.weeks.find((x) => String(x.no) === k), topic = w ? w.topic_en || w.topic_tr || "" : "";
        out.push(`<div class="lt-wk">${esc(wname(k))}${topic ? ` <span>· ${esc(St.cap ? St.cap(topic, "ui") : topic)}</span>` : ""}</div>`);
        last = k;
      }
      out.push(lectRowHTML(c, r, picked));
    }
    const more = hidden ? `<button class="btn sm" data-act="alert-cat" data-cat="all">${esc(t.n(hidden, "Show {n} more", "Show {n} more"))}</button>`
      : f === "all" ? `<button class="btn sm" data-act="alert-cat" data-cat="key">${t("Show fewer")}</button>` : "";
    const left = st && st.untranscribed ? `<span class="lt-note">${I("info", "sm")}${esc(t.n(st.untranscribed, "{n} lecture of yours isn't transcribed yet, so what was said there isn't here.", "{n} lectures of yours aren't transcribed yet, so what was said there isn't here."))}</span>` : "";
    return `${bar}${sum}
      ${out.length ? `<div class="card lt-list">${out.join("")}</div>` : `<div class="card lt-empty">${I("megaphone")}<span>${t("Nothing from your lecturer yet")}</span></div>`}
      ${more || left ? `<div class="lt-foot">${left}<span class="spacer"></span>${more}</div>` : ""}`;
  }
  // the ⋯ beside the chips: what is done less often (a quiz on what was stressed, the ranked list again, a subject, seen)
  function lectMenu(el) {
    const c = St.findCourse(el.dataset.cid), d = c && S.cd[c.id];
    if (!d) return;
    const pr = St.practice && St.practice.lect ? St.practice.lect(c) : null, st = pr && pr.s;
    const ai = (run) => () => (pr && pr.canAI ? run() : St.aiOffAsk(true));
    const n = {};
    lectRows(d, st).forEach((r) => { if (r.cat) n[r.cat] = (n[r.cat] || 0) + 1; });
    const topics = [...Object.keys(CATS()).filter((k) => n[k]).map((k) => ({ id: "cat-" + k, icon: CATS()[k][1], label: CATS()[k][0], run: () => A["alert-cat"]({ dataset: { cat: k } }) })),
      ...(S.alertCat && S.alertCat !== "key" && S.alertCat !== "all" ? ["-", { id: "cat-key", icon: "x", label: t("Clear"), run: () => A["alert-cat"]({ dataset: { cat: "key" } }) }] : [])];
    St.menu(el, [
      ...(st && st.total ? [{ id: "quiz", icon: "list-checks", label: t("Quiz me on these"), run: ai(() => A["st-quiz"]({ dataset: { cid: c.id } })) }] : []),
      ...(st && st.summary && !pr.busy ? [{ id: "sum", icon: "ai", label: t("Sum it up again"), run: ai(() => A["st-sum"]({ dataset: { cid: c.id } })) }] : []),
      ...(topics.length ? [{ id: "topic", icon: "layers", label: t("By topic"), run: () => St.menu(el, topics) }] : []),
      ...((d.announcements || []).some((a) => a.is_new) ? [{ id: "seen", icon: "check", label: t("Mark as seen"), run: () => A["course-seen"]({ dataset: { id: c.id, what: "announcements" } }) }] : []),
    ]);
  }

  // ------------------------------------------------------------------ sections (some lecturers publish every section's lectures)
  const manySections = (c) => (c.available_sections || []).length > 1;
  const mineOnly = (c) => manySections(c) && c.show_mode === "mine" && !!c.my_section;
  const sectionOf = (c) => c.my_section || (manySections(c) ? "" : c.section);
  function sectionChip(c) {
    if (manySections(c)) {
      return `<button class="chip-btn ${c.my_section ? "" : "ask"}" data-act="section-menu" data-id="${esc(c.id)}" title="${t("Lectures of several sections are published for this course: choose yours")}">
        ${I("users", "sm")}${c.my_section ? t.html("Section {tag}", { tag: c.my_section }) : t("Your section?")}${I("chevron-down", "xs")}</button>`;
    }
    return sectionOf(c) ? `<span>${I("users", "sm")}${t.html("Section {tag}", { tag: sectionOf(c) })}</span>` : "";
  }
  function sectionAsk(c) {
    if (!manySections(c) || c.my_section) return "";
    return `<div class="card section-ask">${I("users")}<div class="grow"><b>${t("Which section are you in?")}</b>
      <div class="dim">${t.html("This course publishes the lectures of sections {list}. IEUStudia shows and suggests your section's lectures first; the others stay one click away.", { list: c.available_sections.join(", ") })}</div></div>
      <div class="sa-btns">${c.available_sections.map((x) => `<button class="btn sm" data-act="set-section" data-id="${esc(c.id)}" data-sec="${esc(x)}">${t.html("Section {tag}", { tag: x })}</button>`).join("")}</div></div>`;
  }
  async function setSection(cid, patch) {
    const r = await call("set_course_prefs", cid, patch);
    if (!r.ok) { toast(r.error, "error"); return false; }
    St.setCourses(r.courses); renderSidebar(); renderView();
    reloadSoon(cid);                                   // the weeks' lectures depend on it
    if (S.view.name === "course" && S.view.courseId === cid) loadRedo(cid);     // (and the lectures offered again)
    return true;
  }
  St.setSection = (cid, sec) => setSection(cid, { my_section: sec, show_mode: "mine" });     // also the sync dialog's

  // lectures transcribed before a fix of the speech engine that only transcribing again gives (engine_fixes.offer):
  // asked when the course page opens, said once at its top until done or hidden
  S.redo = {};               // by course: the offer, or null (none, or hidden for this course)
  async function loadRedo(cid) {
    const r = await call("redo_offer", cid);
    if (!r.ok) return;                                 // (only an offer: nothing to say)
    S.redo[cid] = r.dismissed || !r.lectures.length ? null : r;
    const v = S.view;
    if (v.name === "course" && v.courseId === cid) renderView();
  }
  function redoAsk(c) {
    const r = S.redo[c.id];
    if (!r) return "";
    return `<div class="card section-ask redo-ask">${I("refresh")}<div class="grow"><b>${t.n(r.days, "{n} lecture was transcribed before a fix for read-out numbers.", "{n} lectures were transcribed before a fix for read-out numbers.")}</b>
      <div class="dim">${t("Numbers read out in a row, like “0, 0, 0, 1”, could lose their repeats. Your marks, notes and chats stay, and if a new try fails, the old transcript is kept.")}</div></div>
      <div class="sa-btns"><button class="btn sm" data-act="redo-start" data-id="${esc(c.id)}">${I("refresh", "sm")} ${t.n(r.days, "Transcribe it again (about {time})", "Transcribe them again (about {time})", { time: t.dur(r.work_s) })}</button>
        <button class="btn sm ghost" data-act="redo-dismiss" data-id="${esc(c.id)}" title="${t("Don't offer this again for this course")}">${t("Hide")}</button></div></div>`;
  }

  // ------------------------------------------------------------------ course page
  // what Home and the course page count as lectures: your section's class days (a 3-hour class is recorded in 3
  // parts: "26 lectures" was 7, views.py); one with no speech on Panopto can't be transcribed, so it is said apart
  // and not counted as still to do
  function lectureCounts(c) {
    const n = c.counts || {};
    if (n.days == null) return { done: n.done || 0, total: n.total || 0, silent: 0 };
    // (views.lecture_counts: the same numbers as From your lecturer, Make, the guide and the exam page)
    return { done: n.days_done || 0, total: n.lectures ?? Math.max(0, n.days - (n.days_no_sound || 0)), silent: n.days_no_sound || 0, todo: n.lectures_todo };
  }
  St.lectureCounts = lectureCounts;
  // a transcribed recording Panopto replaced with a new copy (views.py "replaced"): its transcript is still shown (in
  // the Lectures list, and on the class day until the new copy is transcribed), so it says why the lecture is there
  // twice. app.js puts it on a recording's row and a part's heading.
  St.replacedTag = (x) => (x && x.replaced ? `<span class="pill replaced" title="${esc(t("Panopto put a new copy of this recording in its place. This transcript is of the old copy; once the new copy is transcribed, the lecture's page shows that one."))}">${I("refresh", "xs")}${t("Replaced on Panopto")}</span>` : "");
  // ------------------------------------------------------------------ the course page (5.0)
  // A name, one line of facts, Ask and Make (and ⋯ for the rest), the next quiz or exam in one row, four tabs. The old
  // tabs live inside the new ones under their old keys, so old links, notifications and search results open them:
  // Lectures and Materials are the Weeks tab's "All lectures" and "All files", Announcements is From your lecturer.
  const TAB_OF = { lectures: "weeks", materials: "weeks", announcements: "alerts" };
  St.courseTab = (tab) => TAB_OF[tab] || tab || "weeks";
  function headHTML(c, d) {
    const cur = d && d.weeks.find((w) => w.current), k = lectureCounts(c), ai = S.system.ai || {};
    // (its counts in a row under the cover, as preview d has them: lectures transcribed, files, IEULearn's own progress)
    const lect = k.total || k.silent ? `<span ${k.silent ? `title="${esc(St.silentTip(k.silent))}"` : ""}>${I("video", "sm")}${t("Lectures transcribed")} <b>${k.done} / ${k.total}</b></span>`
      : `<span>${I("video", "sm")}${t("No lectures recorded yet")}</span>`;
    const stats = [lect, d ? `<span>${I("file-text", "sm")}${t("Files")} <b>${t.num(d.materials.total)}</b></span>` : "",
      c.lms_progress != null ? `<span title="${esc(t("IEULearn progress {pct}", { pct: t.pct(c.lms_progress / 100) }))}">${I("cap", "sm")}IEULearn <b>${esc(t.pct(c.lms_progress / 100))}</b></span>` : ""].filter(Boolean);
    const facts = [c.instructor ? `<span>${esc(c.instructor)}</span>` : "", sectionChip(c),
      cur ? `<button class="link" data-act="goto-week" data-no="${cur.no}">${esc(t("Week {n}", { n: cur.no }))}</button>` : ""].filter(Boolean);
    // (Ask works before a lecture is transcribed: the chat reads the course's information and files, r4-chat)
    const why = "";
    const qv = St.qv && St.qv.heroBtn(c) ? 'data-qv="1"' : "";       // (quickvideos.js: a week with topics to search; read once)
    // on the course's cover (covers.js), as the 5.0 look has it: code, name, facts, then Ask, Make and ⋯
    const cv = window.Covers;
    return `<div class="card crs-head course-hero tone" style="--h:${hue(c)}"><div class="cover">${cv ? cv.art(c) : ""}<div class="cover-text">
        <span class="code">${esc(c.code)}</span><h1>${esc(c.display_name)}</h1>
        <div class="crs-facts">${facts.map((f) => `<span class="crs-fact">${f}</span>`).join("")}</div>
      <div class="hero-acts"><div class="crs-acts"><button class="btn grad" data-act="ask-course" data-id="${esc(c.id)}" ${St.aiBtn(ai.available) || St.whyOff(why)} title="${esc(ai.available ? why : St.aiHint())}">${I("chat", "sm")} ${t("Ask")}</button>
        <button class="btn mk" data-act="pg-make" data-cid="${esc(c.id)}" ${qv} aria-haspopup="dialog" title="${esc(t("Videos, a study guide, a cheatsheet, a quiz or cards"))}">${I("plus", "sm")} ${t("Make")}</button>
        <button class="btn icon" data-act="menu-course" data-place="course" data-id="${esc(c.id)}" aria-haspopup="menu" title="${t("More")}" aria-label="${t("More")}">${I("more", "sm")}</button></div></div></div></div>
      <div class="crs-stats">${stats.join("")}${c.has_panopto === false ? "" : crsTxHTML(c)}</div></div>`;
  }
  // the quizzes and exams still ahead, the nearest first (quizzes.assessments: their weeks and the day they are on)
  function aheadOf(d) {
    const today = localToday();
    return ((d && d.assessments) || []).filter((e) => e.ahead && (!e.on || !e.on.date || e.on.date >= today || (e.on.end && e.on.end >= today)))
      .sort((a, b) => String((a.on || {}).date || "9").localeCompare(String((b.on || {}).date || "9")) || a.week - b.week);
  }
  St.aheadOf = aheadOf;              // (the tests)
  // "week 3, weeks 9–10", and "a guess" when nothing said which weeks it covers (Home's Next uses it too)
  const coverText = (e) => ((e.weeks || []).length ? (e.weeks_from === "guessed" ? t("{weeks}, a guess", { weeks: St.pack ? St.pack.weekSpan(e.weeks) : e.weeks.join(", ") }) : St.pack ? St.pack.weekSpan(e.weeks) : e.weeks.join(", ")) : "");
  St.coverText = coverText;
  // one row: "Quiz 3 · Fri 11 Dec · in 3 days · weeks 3, 9, 10", which opens its page; the next ones after it as
  // small links, the assignments due soon after them (calendar.js)
  function nextRow(c, d) {
    if (!d) return "";
    const ahead = aheadOf(d), asg = St.calPills ? St.calPills(c, d) : "";
    if (!ahead.length) return asg ? `<div class="crs-next quiet">${asg}</div>` : "";
    const on = ahead[0].on || {}, e = ahead[0], w = St.examroom ? St.examroom.when(on) : { day: on.date ? dayAt(on) : "", rel: "" };
    const open = (x) => `data-act="ready-open" data-cid="${esc(c.id)}" data-key="${esc(x.key || "")}" data-name="${esc(x.name)}"`;
    // (as Home's Coming up: its day on a tile in the course's colour, the time and weeks, how soon in orange, Get ready)
    const dated = on.date && on.from !== "week";
    const tile = dated ? `<span class="h5-date"><small>${esc(t.date(on.date, "weekday"))}</small><b>${+on.date.slice(8, 10)}</b><small>${esc(t.date(on.date, "mon"))}</small></span>`
      : `<span class="h5-date">${I("cap", "lg")}</span>`;
    const sub = [dated ? on.time || "" : e.week ? t("week {n}", { n: e.week }) : "", coverText(e)].filter(Boolean).join(" · ");
    const soon = w.rel ? w.rel.charAt(0).toLocaleUpperCase(t.lang() === "tr" ? "tr" : "en") + w.rel.slice(1) : "";
    const later = ahead.slice(1, 3).map((x) => `<button class="link" ${open(x)}>${esc(x.name)}</button>`).join("");
    return `<div class="card crs-next"><button class="crs-next-main" ${open(e)} tabindex="-1">${tile}<span class="crs-next-text"><b>${esc(e.name)}</b>${sub ? `<small>${esc(sub)}</small>` : ""}${soon ? `<small class="hot">${esc(soon)}</small>` : ""}</span></button>
      ${later ? `<span class="crs-later">${later}</span>` : ""}${asg ? `<span class="crs-asg">${asg}</span>` : ""}
      <button class="btn primary crs-ready" ${open(e)}>${t.html("Open {exam}", { exam: e.name })}${I("arrow-right", "sm")}</button></div>`;
  }
  function tabsHTML(c, on) {
    const cn = c.content || {};
    const tabs = [["weeks", t("Weeks"), (c.counts.new || 0) + (cn.materials_new || 0)], ["alerts", t("From your lecturer"), cn.announcements_new || 0],
      ["practice", t("Study"), St.practice ? St.practice.tabCount(c.id) : 0], ["overview", t.c("course", "About"), 0]];
    return `<div class="tabs crs-tabs" role="tablist">${tabs.map(([k, l, n]) => `<button role="tab" aria-selected="${on === k}" class="tab ${on === k ? "on" : ""}" data-act="course-tab" data-tab="${k}">${esc(l)}${n ? `<span class="count new">${n}</span>` : ""}</button>`).join("")}</div>`;
  }
  // the Weeks tab's switch: by week, or every lecture, or every file
  const weeksSwitch = (tab) => `<div class="seg sm crs-switch" role="group">${[["weeks", t("By week")], ["lectures", t("All lectures")], ["materials", t("All files")]]
    .map(([k, l]) => `<button class="${tab === k ? "on" : ""}" data-act="course-tab" data-tab="${k}" aria-pressed="${tab === k}">${esc(l)}</button>`).join("")}</div>`;
  function aboutHTML(c, d) {
    return `${overviewHTML(c, d)}${planHTML(c, d)}`;
  }
  function studyHTML(c, d) {
    return `${St.mystudy ? St.mystudy.courseHTML(c) : ""}${St.practice ? St.practice.tab(c, d, { stressed: false }) : ""}`;
  }
  function coursePage(v) {
    const c = St.findCourse(v.courseId);
    if (!c) return `<div class="view-inner">${emptyHTML("book", t("Course not found"), "")}</div>`;
    const d = S.cd[c.id];
    const tab = v.tab || "weeks", on = St.courseTab(tab);
    let body;
    if (tab === "lectures") body = weeksSwitch(tab) + St.courseHTML(c, { bare: true });
    else if (tab === "practice") body = studyHTML(c, d);           // made for it, quizzes, mistakes, flashcards
    else if (!d) body = skeleton();
    else if (on === "alerts") body = lecturerHTML(c, d);
    else if (tab === "overview") body = aboutHTML(c, d);
    else if (tab === "materials") body = weeksSwitch(tab) + materialsHTML(c, d);
    const card = d && (on === "weeks" || tab === "overview") ? St.sq.card(c) : "";      // Solvequill, the maker's other app
    let sq = card;
    // (on the weeks: under this week's card, where the page opens, not under fifteen weeks; quiet as it was)
    if (on === "weeks" && !["lectures", "materials"].includes(tab) && d && card) { const now = d.weeks.findIndex((w) => w.current); if (now >= 0 && now < d.weeks.length - 1) sq = ""; }
    if (body === undefined) body = weeksSwitch("weeks") + weeksHTML(c, d, sq ? "" : card);
    const gone = c.inactive ? `<div class="callout info">${I("info")}<div>${c.past ? t("This course is from an earlier term: IEULearn lists it under Past courses. Its transcripts, files, chats and what you made stay here.") : t("This course is no longer on your IEULearn dashboard (dropped, or from an earlier term). Its transcripts, files, chats and what you made stay here.")}</div></div>` : "";
    const changed = St.svcNote ? St.svcNote(tab, c.id) : "";      // its part on IEULearn or Panopto changed (services.js)
    // the whole page in the course's tone: its week tiles, bars and selections take its colour, not a blue
    return `<div class="view-inner crs-page tone" style="--h:${hue(c)}">${headHTML(c, d)}${gone}${sectionAsk(c)}${redoAsk(c)}${nextRow(c, d)}${tabsHTML(c, on)}<div class="tab-body">${changed}${body}</div>${sq}</div>`;
  }

  // the files attached to the course's announcements (views.course_detail: a unit of their own in "general")
  const ANN_UNIT = "announcements";
  const annFiles = (d) => d.general.filter((u) => u.id === ANN_UNIT).flatMap((u) => u.materials);
  const courseWide = (d) => d.general.filter((u) => u.id !== ANN_UNIT);
  function weeksHTML(c, d, after = "") {      // ``after``: under the current week's card
    if (!d.weeks.length && !d.general.length) {
      return emptyHTML("calendar", d.content_at ? t("No weekly plan on IEULearn") : t("Loading the weekly plan…"),
        d.content_at ? t("This course has no unit plan on IEULearn yet.") : t("It appears after the next sync."));
    }
    let h = "";
    const gen = courseWide(d), ann = annFiles(d);
    if (gen.length) {
      h += `<div class="card week general"><div class="week-head"><div class="week-no gen">${I("layers")}</div><div class="week-title"><div class="t">${t("Other files")}</div>
        <div class="s">${esc(gen.map((u) => u.title).join(" · "))}</div></div></div>
        <div class="week-body one">${gen.flatMap((u) => u.materials).map(matRowHTML).join("") || `<div class="dim">${t("No files")}</div>`}</div></div>`;
    }
    if (ann.length) {
      h += `<div class="card week general ann-files"><div class="week-head"><div class="week-no gen">${I("megaphone")}</div><div class="week-title"><div class="t">${t("From announcements")}</div>
        <div class="s">${t("Files your lecturer attached to an announcement")}</div></div></div>
        <div class="week-body one">${ann.map(matRowHTML).join("")}</div></div>`;
    }
    for (const w of d.weeks) h += weekCard(c, d, w) + (w.current ? after : "");
    return h;
  }
  // a week card's menu: a quiz on the week, its flashcards (practice.js: only when it has some, or before the deck is
  // read), a chat about its lectures, quick videos for its topics (quickvideos.js: no AI), and getting what it still
  // misses (its files, its lectures transcribed)
  function weekItems(c, w) {
    const ai = S.system.ai || {}, P = St.practice, no = w.no;
    const done = w.days.filter((x) => x.any_done && (x.mine !== false || !mineOnly(c))).map((x) => x.day_key);
    const todo = w.days.filter(txCan).length;          // (views.to_transcribe's rule, as the header and Transcribe week)
    const all = w.units.flatMap((u) => u.materials);
    const mats = all.filter((m) => !m.downloaded && !m.gone && !(S.mat[m.id] && ["queued", "downloading"].includes(S.mat[m.id].state)));
    const readable = done.length || all.some((m) => m.downloaded && m.text === "done");     // (something to quiz on)
    const cards = P && P.weekCards ? P.weekCards(c.id, no) : null;                          // (null: not known yet)
    const videos = St.qv ? St.qv.weekItem(c.id, no) : null;                                 // quickvideos.js (no AI)
    return [
      ...(P && ai.available && ai.can_plans !== false && readable ? [{ id: "quiz", icon: "list-checks", label: t("Quiz me on this week"), desc: t("Practice questions from its files and lectures"),
        run: () => P.quizDialog(c.id, { mode: "weeks", weeks: [no] }) }] : []),
      ...(St.make ? [{ id: "make", icon: "plus", label: t("Make for this week"), run: () => St.make.open({ cid: c.id, weeks: [no] }) }] : []),     // create.js
      ...(P && cards !== 0 ? [{ id: "cards", icon: "layers", label: t("Study this week's cards"), run: () => P.study(c.id, { weeks: [no] }) }] : []),
      ...(ai.available && done.length ? [{ id: "ask", icon: "chat", label: t("Ask about this week"), desc: t.n(done.length, "{n} transcribed lecture", "{n} transcribed lectures"),
        run: () => St.chatPicker(c.id, { days: done, focus: "full", slides: false, model: (S.settings || {}).ai_model || "sonnet" }) }] : []),
      ...(videos ? [videos] : []),
      ...(mats.length || todo ? ["-"] : []),
      ...(mats.length ? [{ id: "dl", icon: "download", label: t.n(mats.length, "Download {n} file", "Download {n} files"), run: () => download(mats.map((m) => m.id), false) }] : []),
      ...(todo ? [{ id: "tx", icon: "wave", label: t.n(todo, "Transcribe {n} lecture", "Transcribe {n} lectures"), run: () => A["wk-tx"]({ dataset: { cid: c.id, no } }) }] : []),
    ].filter((x, i, a) => x !== "-" || (i > 0 && i < a.length - 1));
  }

  // ------------------------------------------------------------------ transcribing from the course page (5.0)
  // Owner, from-scratch run: a week with lectures not transcribed has its own visible Transcribe week, and the course
  // its Transcribe missing lectures beside the lecture count, both without opening ⋯ (as the exam page's). Once
  // pressed, each says what is being transcribed or waits (the queue, app.js S.queue), with Cancel for the course.
  // Nothing shows when nothing is missing. Only your section's lectures (as the exam page queues them).
  const TX_ASK = 6;                  // Transcribe missing lectures asks first above this many class days (the exam page's)
  const txAsked = {};                // day keys just asked for, by course: "queued" until the queue says so ({keys, until})
  // (views.todo_days in JS: your section's, not transcribed in full, with speech, not still recorded with nothing
  // finished; the week menu's "Transcribe N lectures" and Transcribe week both use it)
  const txCan = (x) => x.mine !== false && !!x.parts && !x.transcribed && !x.no_sound && (!x.live || !!x.ready);
  // the class days in the queue among these: being transcribed (or downloaded) and waiting, as class days
  function txQueue(keys) {
    const set = new Set(keys), run = new Map(), wait = new Set();
    (S.queue || []).forEach((j) => { if (!set.has(j.day)) return; if (j.stage === "queued") wait.add(j.day); else if (!run.has(j.day)) run.set(j.day, j); });
    run.forEach((j, d) => wait.delete(d));
    const asked = txAsked[String(keys[0] || "").split("|")[0]];
    if (asked && Date.now() < asked.until) keys.forEach((k) => { if (asked.keys.has(k) && !run.has(k)) wait.add(k); });
    return { run: [...run.values()], wait: wait.size };
  }
  // those still to transcribe: not transcribed, and neither in the queue nor just asked for
  const txTodo = (days) => { const inQ = new Set((S.queue || []).map((j) => j.day)); return days.filter((x) => txCan(x) && !inQ.has(x.day_key) && !txAskedNow(x.day_key)); };
  function txAskedNow(key) { const a = txAsked[String(key).split("|")[0]]; return !!a && Date.now() < a.until && a.keys.has(key); }
  const pctOfJob = (j) => (j && j.stage === "transcribing" && j.progress > 0 ? ` ${t.pct(Math.min(0.99, j.progress))}` : "");
  // a week's head: Transcribe week (how many) or what it is doing now; an empty holder otherwise (drawn again in place)
  function weekTxHTML(c, w) {
    const days = w.days.filter((x) => x.mine !== false), q = txQueue(days.map((x) => x.day_key));
    if (q.run.length || q.wait) {
      // what it does now, as the queue says it: Paused, Downloading, Transcribing… 42% (+1: more of the week waiting).
      // Only the words are read out, once: the percent changes every second (txTick)
      const j = q.run[0], more = j ? q.wait + q.run.length - 1 : 0;
      const queued = esc(t.n(j ? more : q.wait, "{n} lecture queued", "{n} lectures queued"));
      const what = S.paused ? t("Paused") : !j ? queued : j.stage === "downloading" ? t("Downloading") : t("Transcribing…");
      const pct = j && !S.paused ? `<span class="wk-tx-p" data-job="${esc(j.id)}" aria-hidden="true">${pctOfJob(j)}</span>` : "";
      const plus = more ? `<span class="count" title="${queued}" aria-hidden="true">+${more}</span>` : "";
      return `<span class="wk-tx busy" data-no="${w.no}">${S.paused ? I("pause", "sm") : SPIN()}<span role="status">${what}${more ? `<span class="tx-sr">, ${queued}</span>` : ""}</span>${pct}${plus}</span>`;
    }
    const keys = txTodo(days).map((x) => x.day_key), todo = keys.length, audio = St.daysAudio(keys);
    if (!todo) return `<span class="wk-tx" data-no="${w.no}"></span>`;
    // (5.3) its time on this PC in its title only: inside, beside the week's chips, it pushed the week's quiz onto a
    // second line (the 5.0 "less crowded"); the lectures' own Transcribe in the week, and the course's, say it
    return `<button class="btn sm wk-tx" data-act="wk-tx" data-cid="${esc(c.id)}" data-no="${w.no}"${St.txTitle(audio, t.n(todo, "{n} lecture not transcribed yet", "{n} lectures not transcribed yet"))}>${I("wave", "sm")} ${t("Transcribe week")}${todo > 1 ? `<span class="count">${todo}</span>` : ""}</button>`;
  }
  // the course's: beside "Lectures transcribed 3 / 10" (Cancel takes the waiting ones off the queue)
  function crsTxHTML(c) {
    const days = (c.days || []).filter((x) => x.mine !== false), q = txQueue(days.map((x) => x.day_key));
    if (q.run.length || q.wait) {
      const lines = [q.run.length ? t.n(q.run.length, "{n} lecture being transcribed", "{n} lectures being transcribed") : "", q.wait ? t.n(q.wait, "{n} lecture queued", "{n} lectures queued") : ""].filter(Boolean).join(" · ");
      // (Cancel: every waiting lecture of this course, as the line counts them, also one queued elsewhere)
      const cancel = q.wait ? `<button class="btn ghost sm" data-act="crs-tx-cancel" data-id="${esc(c.id)}" title="${esc(t("Takes this course's waiting lectures off the queue"))}">${I("x", "sm")} ${t("Cancel")}</button>` : "";
      return `<span id="crs-tx" class="crs-tx busy">${S.paused ? I("pause", "sm") : SPIN()}<span role="status">${esc(lines)}</span>${cancel}</span>`;
    }
    const keys = txTodo(days).map((x) => x.day_key), todo = keys.length, audio = St.daysAudio(keys);
    if (!todo) return `<span id="crs-tx" class="crs-tx"></span>`;
    return `<span id="crs-tx" class="crs-tx"><button class="btn sm" data-act="crs-tx" data-id="${esc(c.id)}"${St.txTitle(audio, t.n(todo, "{n} lecture not transcribed yet", "{n} lectures not transcribed yet"))}>${I("wave", "sm")} ${t("Transcribe missing lectures")}<span class="count">${todo}</span>${St.txTag(audio)}</button></span>`;
  }
  St.courseTx = { weekTxHTML, crsTxHTML };              // (the tests)
  // the queue changed: only these pieces are drawn again (not the page), and only when this course's part changed
  let txWas = "", txTimer = 0;
  function redrawTx() {
    const v = S.view, c = v.name === "course" && St.findCourse(v.courseId);
    if (!c) return;
    const top = $("#crs-tx"); if (top) top.outerHTML = crsTxHTML(c);
    const d = S.cd[c.id];
    if (d) d.weeks.forEach((w) => { const el = $(`#week-${w.no} .wk-tx`); if (el) el.outerHTML = weekTxHTML(c, w); });
    txTick();
  }
  // a running lecture's percent beside its week's "Transcribing…": once a second, its text only, while one shows
  function txTick() {
    const on = !!$(".wk-tx-p[data-job]");
    if (on && !txTimer) txTimer = setInterval(txTick, 1000);
    else if (!on && txTimer) { clearInterval(txTimer); txTimer = 0; }
    $$(".wk-tx-p[data-job]").forEach((el) => { const j = (S.queue || []).find((x) => x.id === el.dataset.job); const p = pctOfJob(j); if (el.textContent !== p) el.textContent = p; });
  }
  const onQueueTx = St.onEvents.queue;
  St.onEvents.queue = (e) => {
    if (onQueueTx) onQueueTx(e);
    const v = S.view;
    if (v.name !== "course") { txWas = ""; return; }
    const sig = v.courseId + !!S.paused + JSON.stringify((S.queue || []).filter((j) => String(j.day || "").startsWith(`${v.courseId}|`)).map((j) => [j.day, j.stage === "downloading" ? "d" : j.stage === "queued" ? "q" : "t"]));
    if (sig === txWas) return;
    txWas = sig;
    Object.keys(txAsked).forEach((k) => { if (k === v.courseId) delete txAsked[k]; });      // (the queue says it now)
    redrawTx();
  };
  // queue these class days (Transcribe week, Transcribe missing lectures): said when nothing new was queued, and
  // what was left out for your section's sake (catchup.js)
  async function txDays(c, keys, el) {
    if (!keys.length) return;
    if (el) el.disabled = true;
    const r = await call("transcribe_days", keys);
    if (!r.ok) { if (el) el.disabled = false; toast(r.error, "error"); return; }
    if (r.queued) txAsked[c.id] = { keys: new Set(keys), until: Date.now() + 5000 };
    else if (!(r.unknown || r.needs_section)) toast(t("Those lectures are already transcribed (or not recorded yet)."), "info");
    if (St.sectionLeftOut) St.sectionLeftOut(c.code || "", { unknown: r.unknown || 0, needs_section: !!r.needs_section });
    const was = document.activeElement === el;
    redrawTx();
    // (the keyboard stays where it was: the course's Cancel takes the place of its button, a week's head is next)
    const next = !was ? null : el.dataset.act === "crs-tx" ? $("#crs-tx [data-act]") : $(`#week-${el.dataset.no} .week-menu`);
    if (next) next.focus({ preventScroll: true });
  }
  function weekCard(c, d, w) {
    const mats = w.units.flatMap((u) => u.materials);
    w = { ...w, days: mineOnly(c) ? w.days.filter((x) => x.mine !== false) : w.days };
    const unitTitle = w.units.map((u) => u.title).join(" · ");
    const title = w.topic_en || unitTitle || w.topic_tr || t("Week {n}", { n: w.no });
    // (5.0: its name on IEULearn, or in Turkish, when pointed at: the first screen of the course page stays short)
    const sub = range(w.start, w.end), also = unitTitle && unitTitle !== title ? `IEULearn: ${unitTitle}` : (w.topic_tr && w.topic_tr !== title ? w.topic_tr : "");
    const due = ((d.alerts && d.alerts.plan) || []).filter((e) => e.week === w.no);
    // an assessment's pill opens its Exam room ("ready-open": examroom.js)
    const duePills = due.map((e) => `<button class="pill due kind-${e.kind} pill-btn" data-act="ready-open" data-cid="${esc(c.id)}" data-name="${esc(e.name)}" title="${esc(e.los.length ? loTitle(d, e.los) : t("From “{title}”", { title: (e.sources[0] || {}).title || "" }))}">${I("cap")}${esc(e.name)}${e.date || ownDay(d, `${e.kind}:${e.no}`) ? ` · ${esc(dayAt({ date: e.date || ownDay(d, `${e.kind}:${e.no}`), time: e.date ? e.time : "" }))}` : ""}</button>`).join("");
    const asgPills = St.calWeekPills ? St.calWeekPills(d, w) : "";          // the week's assignments (calendar.js)
    const quiet = !w.current && !mats.length && !w.days.length && !due.length;
    const foldable = w.past && !w.current && !quiet;
    const shut = foldable && !(S.weeksOpen[c.id] && S.weeksOpen[c.id].has(w.no));
    const nm = mats.length, nd = w.days.length;
    const saved = mats.filter((m) => m.downloaded).length, tx = w.days.filter((x) => x.transcribed).length;
    const summary = [!nm ? "" : saved ? t.n(nm, "{n} file ({saved} saved)", "{n} files ({saved} saved)", { saved }) : t.n(nm, "{n} file", "{n} files"),
      !nd ? "" : tx ? t.n(nd, "{n} lecture ({done} transcribed)", "{n} lectures ({done} transcribed)", { done: tx }) : t.n(nd, "{n} lecture", "{n} lectures")].filter(Boolean).join(" · ");
    const chips = shut ? weekChipsHTML(w, mats, summary) : "";
    // the head folds the week with a click anywhere on it; for the keyboard and a screen reader its chevron is the
    // button (the head holds buttons of its own: one can't be inside another)
    const foldTip = esc(shut ? t("Show this week's files and lectures") : t("Hide this week's files and lectures"));
    return `<div class="card week ${w.current ? "current" : ""} ${w.past ? "past" : ""} ${w.exam ? "exam" : ""} ${quiet ? "quiet" : ""} ${shut ? "shut" : ""}" id="week-${w.no}">
      <div class="week-head" ${foldable ? `data-act="week-toggle" data-no="${w.no}" title="${foldTip}"` : ""}>
        <div class="week-no">${t.html("<b>{n}</b><span>week</span>", { n: w.no })}</div>
        <div class="week-title"><div class="t">${esc(St.cap ? St.cap(title, "ui") : title)} ${w.current ? `<span class="pill now">${I("sparkle")}${t("This week")}</span>` : ""} ${duePills || (w.exam ? `<button class="pill processing pill-btn" data-act="ready-open" data-cid="${esc(c.id)}" data-key="${esc(examKey(w))}" data-name="${esc(w.exam_label || t("Exam"))}" title="${esc(t("Open its page: what it covers and what is missing"))}">${I("cap")}${t("Exam")}</button>` : "")}${asgPills}</div>
          <div class="s" ${also ? `title="${esc(also)}"` : ""}>${esc(sub)}${shut && summary ? `<span class="week-sum${chips ? " by-chips" : ""}"> · ${esc(summary)}</span>` : ""}</div></div>
        ${chips}
        ${quiet ? "" : weekTxHTML(c, w)}
        ${quiet || !weekItems(c, w).length ? "" : `<button class="btn ghost icon sm week-menu" data-act="menu-week" data-cid="${esc(c.id)}" data-no="${w.no}" aria-haspopup="menu" title="${esc(t("Quiz me, cards and more for this week"))}" aria-label="${esc(t("Quiz me, cards and more for this week"))}">${I("more", "sm")}</button>`}
        ${foldable ? `<button type="button" class="week-fold" data-act="week-toggle" data-no="${w.no}" aria-expanded="${!shut}" aria-label="${foldTip}">${I(shut ? "chevron-down" : "chevron-up", "sm")}</button>` : ""}
      </div>
      ${w.readings && !quiet && !shut ? `<div class="week-read">${I("book", "sm")}<span>${esc(w.readings)}</span></div>` : ""}
      ${quiet || shut ? "" : `<div class="week-body pv-week n${Math.min(nd, 3)}">
        ${w.days.map((dd, i) => lectureTileHTML(c, dd, i)).join("") || `<div class="pv-nolect dim">${I("video", "sm")} ${w.past || w.current ? t("No recordings") : t("Not yet")}</div>`}
        <div class="week-col pv-files">${mats.map(matRowHTML).join("") || `<div class="dim none">${t("No files for this week")}</div>`}</div>
      </div>`}</div>`;
  }

  function overviewHTML(c, d) {
    const los = S.loLang === "tr" ? d.outcomes_tr : d.outcomes_en;
    const total = d.grading.reduce((n, g) => n + (+g.weight || 0), 0) || 100;
    const info = [[t("Term"), c.term], [t("Lecturers"), d.syllabus.lecturers], [t("Coordinator"), d.syllabus.coordinator], [t("Assistants"), d.syllabus.assistants],
      [t("Prerequisites"), d.syllabus.prerequisites], [t("Language"), d.syllabus.language], [t("Semester"), d.syllabus.semester],
      [t("ECTS"), d.syllabus.ects], [t("Textbook"), d.syllabus.textbooks], [t("Suggested readings"), d.syllabus.readings]].filter(([, v]) => v && v.trim());
    const colors = [1, 2, 3, 4, 5, 6].map((n) => `var(--gc${n})`);   // grading parts: tones from styles.css
    return `<div class="ov-grid">
      <div class="card ov-card">
        <h3>${I("target")} ${t("Learning outcomes")} <span class="count">${los.length}</span>
          ${d.outcomes_tr.length && d.outcomes_en.length ? `<span class="spacer"></span><div class="seg sm"><button class="${S.loLang === "en" ? "on" : ""}" data-act="lo-lang" data-val="en">English</button><button class="${S.loLang === "tr" ? "on" : ""}" data-act="lo-lang" data-val="tr">Türkçe</button></div>` : ""}</h3>
        ${los.length ? `<ol class="lo-list">${los.map((text, i) => `<li><span class="lo-no">LO${i + 1}</span><span>${esc(text)}</span></li>`).join("")}</ol>
          ${d.outcomes_tr.length && d.outcomes_en.length ? `<div class="note-sm">${I("info", "sm")} ${t("The English syllabus and IEULearn number some outcomes differently; when a lecturer says “LO5”, check which list they mean.")}</div>` : ""}`
        : `<div class="dim">${t("No learning outcomes found for this course.")}</div>`}
      </div>
      <div class="ov-side">
        ${d.grading.length ? `<div class="card ov-card"><h3>${I("cap")} ${t("Grading")}</h3>
          <div class="grade-bar">${d.grading.map((g, i) => `<i style="width:${(100 * g.weight) / total}%;background:${colors[i % colors.length]}" title="${esc(g.activity)} ${pctOf(g.weight)}"></i>`).join("")}</div>
          <div class="grade-list">${d.grading.map((g, i) => `<div><span class="dot" style="background:${colors[i % colors.length]}"></span><span class="g-name">${esc(g.activity)}${g.number > 1 ? ` <span class="dim">× ${g.number}</span>` : ""}</span><b>${pctOf(g.weight)}</b></div>`).join("")}</div>
          ${St.finals ? St.finals.lmsLine(d.ieulearn) + St.finals.gradeBtn(c.id) : ""}</div>` : ""}
        ${d.description || d.objectives ? `<div class="card ov-card"><h3>${I("book")} ${t("About")}</h3>${d.objectives ? `<p>${esc(d.objectives)}</p>` : ""}${d.description && d.description !== d.objectives ? `<p class="dim">${esc(d.description)}</p>` : ""}</div>` : ""}
        ${info.length ? `<div class="card ov-card ov-details"><h3>${I("info")} ${t("Course details")}</h3><dl class="info-list">${info.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
          ${d.syllabus.url ? `<button class="btn ghost sm" data-act="url" data-url="${esc(d.syllabus.url)}">${I("external", "sm")} ${t("Full syllabus")}</button>` : ""}</div>` : ""}
      </div></div>`;
  }
  // the course details: in the right column, or under both columns when grading and about alone come nearer the
  // outcomes' end, so neither column is a long empty strip (measured: how many outcomes, and how long, is the course's).
  // Alone in the right column, they stay there
  function placeDetails() {
    const grid = $("#view .ov-grid"), det = grid && grid.querySelector(".ov-details");
    if (!det) return;
    const side = grid.querySelector(".ov-side"), los = grid.firstElementChild;
    if (det.parentNode !== side) { det.classList.remove("ov-wide"); side.appendChild(det); }
    if (side.children.length < 2 || getComputedStyle(grid).gridTemplateColumns.split(" ").length < 2) return;   // (one column: in order anyway)
    const left = los.offsetHeight, withIt = side.offsetHeight, without = withIt - det.offsetHeight - (parseFloat(getComputedStyle(side).rowGap) || 0);
    if (Math.abs(left - without) < Math.abs(left - withIt)) { det.classList.add("ov-wide"); grid.appendChild(det); }
  }
  window.addEventListener("resize", () => { if (S.view.name === "course" && S.view.tab === "overview") placeDetails(); });

  function matGroups(d) {
    const gen = courseWide(d), ann = annFiles(d);
    return [...(gen.length ? [{ label: t("Other files"), mats: gen.flatMap((u) => u.materials) }] : []),
      ...d.weeks.filter((w) => w.units.some((u) => u.materials.length)).map((w) => ({ label: `${t("Week {n}", { n: w.no })} · ${w.topic_en || w.units.map((u) => u.title).join(" · ")}`, sub: range(w.start, w.end), mats: w.units.flatMap((u) => u.materials) })),
      ...(ann.length ? [{ label: t("From announcements"), sub: t("Files your lecturer attached to an announcement"), mats: ann }] : [])];
  }
  St.matGroups = matGroups; St.weeksHTML = weeksHTML;       // (the tests)
  function materialsHTML(c, d) {
    const groups = matGroups(d);
    const all = eachOnce(groups.flatMap((g) => g.mats));
    const missing = all.filter((m) => !m.downloaded && !(S.mat[m.id] && ["queued", "downloading"].includes(S.mat[m.id].state)));
    const f = (S.matFilter || {})[c.id] || "";
    let h = `<div class="toolbar"><span class="dim" id="mat-count">${t.n(all.length, "{n} file on IEULearn · {local} on this PC", "{n} files on IEULearn · {local} on this PC", { local: all.filter((m) => m.downloaded).length })}</span><span class="spacer"></span>
      ${all.length > 3 ? `<label class="mat-filter">${I("search", "sm")}<input class="input sm" type="search" data-act="mat-filter" data-id="${esc(c.id)}" value="${esc(f)}" placeholder="${t("Filter files")}" aria-label="${t("Filter files by name")}" autocomplete="off" spellcheck="false"></label>` : ""}
      ${d.materials.new ? `<button class="btn ghost sm" data-act="course-seen" data-id="${c.id}" data-what="materials">${t("Mark as seen")}</button>` : ""}
      <button class="btn sm" data-act="mat-all" data-id="${c.id}" ${missing.length ? "" : "disabled"}>${I("download", "sm")} ${missing.length ? t("Download all {n}", { n: missing.length }) : t("Download all")}</button></div>`;
    if (!all.length) return h + emptyHTML("layers", t("No materials yet"), t("Slides and documents your lecturer posts on IEULearn appear here."));
    return h + `<div id="mat-list">${matListHTML(c, d)}</div>`;
  }
  // the files, or those whose name has the words typed in the filter (matched as the search does: match.js)
  function matListHTML(c, d) {
    const groups = matGroups(d), f = ((S.matFilter || {})[c.id] || "").trim();
    const name = (m) => [m.title, m.file_name].filter(Boolean).join(" · ");
    const q = f.length >= 2 ? Match.query(f, eachOnce(groups.flatMap((g) => g.mats)).map(name)) : null;
    let h = "", shown = 0;
    for (const g of groups) {
      const rows = g.mats.map((m) => [m, q ? q.match(m.title) : null, q ? q.match(name(m)) : null]).filter(([, a, b]) => !q || (a && a.every) || (b && b.every));
      if (!rows.length) continue;
      shown += rows.length;
      h += `<div class="card mat-group"><div class="mg-head"><b>${esc(g.label)}</b>${g.sub ? `<span class="dim">${esc(g.sub)}</span>` : ""}</div>${rows.map(([m, a]) => matRowHTML(m, a && a.marks)).join("")}</div>`;
    }
    if (q && !shown) {
      return `<div class="card mat-none">${I("search", "sm")} ${t.html("No file's name has “{q}”.", { q: f })}
        <button class="btn ghost sm" data-act="mat-search" data-id="${esc(c.id)}" data-q="${esc(f)}">${t("Search inside the files")} ${I("chevron-right", "sm")}</button></div>`;
    }
    return h + (q ? `<div class="mat-more"><button class="btn ghost sm" data-act="mat-search" data-id="${esc(c.id)}" data-q="${esc(f)}">${I("search", "sm")} ${t.html("Find “{q}” inside this course's files", { q: f })}</button></div>` : "");
  }
  (St.inputs = St.inputs || {})["mat-filter"] = (el) => {
    S.matFilter = { ...(S.matFilter || {}), [el.dataset.id]: el.value };
    const c = St.findCourse(el.dataset.id), d = S.cd[el.dataset.id], box = $("#mat-list");
    if (c && d && box) box.innerHTML = matListHTML(c, d);
  };

  // an announcement's text with its web addresses as links: the app keeps a link's address after its text, and an
  // attached file's ("Quiz1 - Solutions.pdf 142 KB (https://learn.ieu.edu.tr/…/file/0)"), so a Teams link opens
  function linkText(s, cid) {
    return String(s || "").split(/(https?:\/\/[^\s<>"]+)/).map((p, i) => {
      if (!(i % 2)) return esc(p);
      const url = p.replace(/[).,;:!?'"\]]+$/, "");
      const label = url.length > 60 ? url.replace(/^https?:\/\//, "").slice(0, 45) + "…" : url;
      // a file attached to the announcement: opened through IEUStudia (its IEULearn session), as the course's files
      const file = cid && url.match(/^https:\/\/learn\.ieu\.edu\.tr\/student\/announcements\/(\d+)\/file\/(\d+)\b/);
      const act = file ? `data-act="ann-file" data-id="${esc(`ann-${cid}-${file[1]}-${file[2]}`)}"` : `data-act="url"`;
      return `<a class="ext" role="link" tabindex="0" ${act} data-url="${esc(url)}" title="${esc(url)}">${esc(label)}</a>${esc(p.slice(url.length))}`;
    }).join("");
  }
  St.linkText = linkText;            // (the tests)

  // ------------------------------------------------------------------ home
  // a course's colour (Home cover, course page stripe and badge): clear, well-separated hues (no muddy yellows),
  // handed out in course-id order so this term's courses all differ
  const HUES = [217, 330, 158, 262, 20, 188, 290, 142];
  function hue(c) {
    if (window.Covers) return window.Covers.hue(c);           // from its code (covers.js): the same on every page
    const ids = S.courses.map((x) => x.id).sort();
    return HUES[Math.max(0, ids.indexOf(c.id)) % HUES.length];
  }
  // the course card's chip when no announced assessment is ahead: the syllabus's next exam week, on the day set in its
  // Exam room if one was ("Final Exam · Mon 11 Jan", "· today"; one whose day is over is done), else "· week 16"
  function syllabusExam(d) {
    for (const w of d ? d.weeks.filter((x) => x.exam && !x.past) : []) {
      const e = (d.assessments || []).find((x) => x.syllabus && (x.first_week || x.week) <= w.no && w.no <= x.week);
      const own = e ? ownDay(d, e.key) : "", r = own ? planRel(d, { ...e, date: own }) : null;
      if (r && r.past) continue;
      return { name: w.exam_label || w.topic_en || w.topic_tr || t("Exam"), when: r ? (r.code === "today" ? r.rel : dmw(own)) : t("week {n}", { n: w.no }) };
    }
    return null;
  }
  St.syllabusExam = syllabusExam;    // (the tests)
  // the first days: what to do, in three steps (until the first lecture is transcribed, or "Got it")
  function howToHTML() {
    const search = (S.system.ai || {}).available
      ? t.html("Each paragraph jumps to its moment in the recording. Search all your lectures at once, or ask {name} about them.", { name: St.aiName() })
      : t("Each paragraph jumps to its moment in the recording. Search all your lectures at once.");
    const step = (n, title, text) => `<div class="howto-step"><span class="howto-n">${n}</span><div><b>${title}</b><span>${text}</span></div></div>`;
    // (5.3) step 2 is the button itself when this week has lectures to transcribe (Home's New this week lists them;
    // still a click), with how long they take on this PC
    const week = St.homeWeekToDo ? St.homeWeekToDo() : null, n = week ? week.keys.length : 0, about = n ? St.txAboutHTML(week.audio) : "";
    const two = n ? `<div class="howto-step"><span class="howto-n">2</span><div><button class="btn sm howto-tx" data-act="howto-tx"${St.txTitle(week.audio)}>${I("wave", "sm")} ${t("Transcribe this week ({n})", { n })}</button>${about ? `<span>${about}</span>` : ""}</div></div>`
      : step(2, t("You pick what to transcribe"), t("Open a course and click Transcribe on a lecture."));
    return `<div class="card howto"><div class="howto-head"><b>${t("How IEUStudia works")}</b>
        <button class="btn ghost sm" data-act="howto-done">${t("Got it")}</button></div>
      <div class="howto-steps">
        ${step(1, t("It finds your lectures"), t("Every sync checks IEULearn and Panopto for your courses, recordings, files and announcements."))}
        ${two}
        ${step(3, t("Then read, search and study"), search)}
      </div></div>`;
  }
  // Home's first-days card (home.js): until a lecture is transcribed, or "Got it"
  St.howToHTML = () => {
    const courses = S.courses.filter((c) => c.code);
    return courses.length && !courses.some((c) => (c.counts || {}).done_any) && store("studia-howto") !== "seen" ? howToHTML() : "";
  };

  // ------------------------------------------------------------------ the class days you read
  // kept in this profile's library (the Exam room counts them: examroom.js). Before 4.2 the page's own storage kept
  // them, which every profile on the PC shares, under a key per profile (the first one's "studia-read"): read into
  // the library once per profile, as the profile is known only once the app has started
  const readKey = () => (S.profileId === "main" ? "studia-read" : `studia-read:${S.profileId}`);
  const moved = {}, opened = new Set();
  function readsReady() {
    const p = S.profileId || "main", done = `${readKey()}:moved`;
    if (moved[p]) return moved[p];
    if (store(done) === "1") return (moved[p] = Promise.resolve());
    let keys = [];
    try { const v = JSON.parse(store(readKey()) || "[]"); keys = Array.isArray(v) ? v.filter((k) => typeof k === "string" && k) : []; } catch (e) { keys = []; }
    moved[p] = (keys.length ? call("reads_import", keys) : Promise.resolve({ ok: true })).then((r) => {
      if (r && r.ok) store(done, "1"); else delete moved[p];             // (tried again next time)
    });
    return moved[p];
  }
  St.readsReady = readsReady;
  St.after.day = (v) => {                                            // opened = read
    if (!S.day || !v.dayKey || opened.has(v.dayKey)) return;
    opened.add(v.dayKey);
    readsReady().then(() => call("reads_set", [v.dayKey], true));
  };

  // ------------------------------------------------------------------ wiring
  St.views.course = coursePage;
  St.hue = hue;                      // (the search's results: a course's colour on its code)
  St.reloadCourse = (cid) => loadCourse(cid, true);    // (the Exam room: a day or weeks set there show on Home at once)
  // a filter is the course's it was picked in; an announcement opened from elsewhere shows among all of them (before
  // go draws the page: app.js's Studia.redirect)
  St.redirect = Object.assign(St.redirect || {}, { course: (v) => {
    if (v.annFocus || S.alertCatFor !== v.courseId) { S.alertCat = "key"; S.alertCatFor = v.courseId; }
    if (v.annFocus && S.practice) S.practice.week[v.courseId] = "all";        // (its week may not be the one picked)
    if (v.annFocus) S.ann.add(v.annFocus);                                      // (open, its text showing)
    return v;
  } });
  St.onGo.course = (v) => {
    if (!v.tab && v.jumpWeek === undefined) { v.jumpWeek = "now"; St.after.course(v); }   // this week, not week 1
    if (!S.cd[v.courseId] || Date.now() - (loadedAt[v.courseId] || 0) > 20000) loadCourse(v.courseId);
    loadRedo(v.courseId);
  };
  St.onGo.home = () => S.courses.forEach((c) => { if (!S.cd[c.id]) loadCourse(c.id, true); });
  St.after.course = (v) => {
    if (v.tab === "overview") placeDetails();
    if (v.annFocus) {          // opened from a heads-up item: scroll to that announcement once it is on screen
      const el = $(`[data-ann-id="${CSS.escape(v.annFocus)}"]`);
      if (el) { v.annFocus = null; el.scrollIntoView({ block: "center", behavior: "instant" }); }
      return;
    }
    if (v.jumpWeek === "now") {                   // the week the course is in (or the next one), once it's loaded
      const d = S.cd[v.courseId];
      if (!d) return;
      const w = d.weeks.find((x) => x.current) || d.weeks.find((x) => x.start && !x.past);
      v.jumpWeek = w && !(w.no === 1 && !d.general.length) ? w.no : null;   // week 1 is at the top anyway
    }
    if (v.jumpWeek && (v.tab || "weeks") === "weeks") {
      const el = $(`#week-${v.jumpWeek}`);
      if (el) { v.jumpWeek = null; el.scrollIntoView({ block: "start", behavior: "instant" }); }
    }
  };
  // only a course that changed (or whose details are old): every lecture of a full sync that ends sends the courses
  const outdated = (cid) => !S.cd[cid] || summaryKey(cid) !== loadedFor[cid] || Date.now() - (loadedAt[cid] || 0) > STALE_MS;
  St.onEvents.courses = () => {
    const v = S.view;
    if (v.name === "course") { if (outdated(v.courseId)) reloadSoon(v.courseId); }
    else if (v.name === "home") {
      S.courses.forEach((c) => { if (outdated(c.id)) reloadSoon(c.id); });
      redrawHome();
    }
    else if (v.name === "new") renderView();
  };
  St.onEvents.content = (e) => {
    if (e.phase !== "done") return;
    const nm = e.new_materials, na = e.new_announcements;
    if (nm && na) {
      toast(t("{materials} and {announcements} on IEULearn", { materials: t.n(nm, "{n} new material", "{n} new materials"),
        announcements: t.n(na, "{n} new announcement", "{n} new announcements") }), "success");
    } else if (nm) toast(t.n(nm, "{n} new material on IEULearn", "{n} new materials on IEULearn"), "success");
    else if (na) toast(t.n(na, "{n} new announcement on IEULearn", "{n} new announcements on IEULearn"), "success");
    if ((e.errors || []).length) {       // a course page IEULearn didn't give: said in the top bar and on Home (aloud if you asked)
      const msg = `${t("Some courses' files and announcements couldn't be checked. They're checked again at the next sync.")} ${e.errors.join(" ")}`;
      if (!e.quiet) toast(msg, "warning");
      if (!S.sync.running) {
        S.sync = { ...S.sync, error: [S.sync.error, msg].filter(Boolean).join(" "), partial: true };
        St.renderTop(); redrawHome();
      }
    }
    S.courses.forEach((c) => { if (S.cd[c.id] || S.view.name === "home") reloadSoon(c.id); });
  };
  St.onEvents.material = (e) => {
    if (!e.id) return;
    const prev = S.mat[e.id] || {};
    S.mat[e.id] = { ...prev, ...e };
    const hit = findMaterial(e.id);
    if (e.state === "done" && hit) {
      hit.m.downloaded = true; hit.m.outdated = false; hit.m.is_new = false; hit.m.pages = e.pages || hit.m.pages;
      if (prev.open) openMaterial(e.id);                  // a failure (moved meanwhile, blocked) is said there
      delete S.mat[e.id];
      // its row shows it already; the course's details once its last file is in (a full sync downloads dozens)
      const ids = new Set(allMaterials(S.cd[hit.cid]).map((m) => m.id));
      if (!Object.keys(S.mat).some((id) => ids.has(id) && ["queued", "downloading"].includes(S.mat[id].state))) reloadSoon(hit.cid);
    } else if (e.state === "error" && !e.quiet) {        // quiet: the rest of a batch that stopped for the same reason
      toast(`${hit ? hit.m.title : t.c("noun", "Download")}: ${e.error || t.c("download", "failed")}`, "error");
    }
    updateMatRow(e.id);
  };

  // open a downloaded file (or show it in its folder); one deleted or moved meanwhile is said so and can be
  // downloaded again (its row gets the Download button back; the course's details are read again)
  function openMaterial(id, reveal) {
    return call("material_open", id, reveal).then((r) => {
      if (r.ok) return;
      toast(r.error, "error");
      const hit = r.missing && findMaterial(id);
      if (!hit) return;
      hit.m.downloaded = false; hit.m.outdated = false;
      updateMatRow(id); reloadSoon(hit.cid);
    });
  }
  function download(ids, open) {
    ids.forEach((id) => { S.mat[id] = { ...(S.mat[id] || {}), state: "queued", open: open || (S.mat[id] || {}).open }; updateMatRow(id); });
    return call("materials_download", ids).then((r) => { if (!r.ok) toast(r.error, "error"); });
  }
  Object.assign(A, {
    "howto-done": () => { store("studia-howto", "seen"); St.renderView(); },
    "resume-go": async () => {
      const n = (S.resume || {}).days || 0;
      const r = await call("queue_resume");
      S.resume = null; renderView();
      if (!r.ok) toast(r.error, "error");
      else if (r.queued) {
        toast(n > 1 ? t.n(n, "{n} lecture back in the queue", "{n} lectures back in the queue") : n ? t("The lecture back in the queue")
          : t.n(r.queued, "{n} recording back in the queue", "{n} recordings back in the queue"), "success");
      }
    },
    "resume-forget": async () => { await call("queue_forget"); S.resume = null; renderView(); },
    "mat-search": (el) => {          // the files filter found no name: the words inside the course's files instead
      S.search = { ...S.search, q: el.dataset.q, course: el.dataset.id, kind: "file" };
      go({ name: "library" });
      St.runSearch(el.dataset.q, true);
    },
    "course-tab": (el) => {
      const v = S.view, scrolled = $("#view").scrollTop > 0;
      go({ name: "course", courseId: v.courseId, tab: el.dataset.tab, ...(v.from ? { from: v.from } : {}) });     // (its Back stays)
      // the tab's content starts below the course header: on a small screen, or when you had scrolled down to the
      // tabs, show the tabs at the top so the click visibly does something
      const tabs = $(".tabs");
      if (tabs && (scrolled || tabs.getBoundingClientRect().bottom > window.innerHeight - 160)) tabs.scrollIntoView({ block: "start", behavior: "instant" });
    },
    "goto-week": (el) => {
      const v = S.view;
      if ((v.tab || "weeks") === "weeks") { v.jumpWeek = +el.dataset.no; renderView(); }
      else go({ name: "course", courseId: v.courseId, tab: "weeks", jumpWeek: +el.dataset.no, ...(v.from ? { from: v.from } : {}) });
    },
    "week-toggle": (el) => {
      const cid = S.view.courseId, no = +el.dataset.no, kb = document.activeElement === el;
      const open = S.weeksOpen[cid] || (S.weeksOpen[cid] = new Set());
      if (open.has(no)) open.delete(no); else open.add(no);
      renderView();
      const head = kb && $(`#week-${no} .week-fold`);                   // the keyboard stays where it was
      if (head) head.focus({ preventScroll: true });
    },
    // a week card's menu: a quiz on the week, its flashcards (practice.js), a chat about its lectures, and getting what
    // it still misses (its files, its lectures transcribed)
    "menu-week": (el) => {
      const c = St.findCourse(el.dataset.cid), d = S.cd[el.dataset.cid], no = +el.dataset.no;
      const w = d && d.weeks.find((x) => x.no === no);
      if (!c || !w) return;
      St.menu(el, weekItems(c, w));
    },
    // a lecture with no speech on Panopto (the microphone was off): Try again downloads and checks it once more (the
    // lecturer may have fixed the recording), Watch on Panopto to hear it; Transcribe week and the like leave it out
    "menu-silent": (el) => {
      const c = St.findCourse(el.dataset.cid), dd = c && (c.days || []).find((x) => x.day_key === el.dataset.day);
      if (!dd) return;
      const quiet = (dd.recordings || []).filter((r) => r.no_sound && !r.duplicate && !r.hidden && r.status === "failed");
      const url = ((quiet[0] || dd.recordings[0]) || {}).viewer_url;
      St.menu(el, [
        ...(quiet.length ? [{ id: "retry", icon: "retry", label: t("Try again"), run: async () => {
          const r = await call("transcribe", quiet.map((x) => x.id));
          if (!r.ok) toast(r.error, "error");
        } }] : []),
        ...(url ? [{ id: "panopto", icon: "external", label: t("Watch on Panopto"), run: () => A.url({ dataset: { url } }) }] : []),
      ]);
    },
    // Transcribe week: its lectures not transcribed yet, at once (a week has a few); Transcribe missing lectures: the
    // course's, asked first when they are many (hours on this PC); Cancel: those still waiting leave the queue
    "wk-tx": (el) => {
      const c = St.findCourse(el.dataset.cid), d = S.cd[el.dataset.cid], w = d && d.weeks.find((x) => x.no === +el.dataset.no);
      if (c && w) return txDays(c, txTodo(w.days.filter((x) => x.mine !== false)).map((x) => x.day_key), el);
      return undefined;
    },
    "crs-tx": async (el) => {
      const c = St.findCourse(el.dataset.id); if (!c) return;
      const keys = txTodo((c.days || []).filter((x) => x.mine !== false)).map((x) => x.day_key), audio = St.daysAudio(keys);
      if (keys.length > TX_ASK && !(await St.ask({ title: t.n(keys.length, "Transcribe {n} class day of {course} on this PC?", "Transcribe {n} class days of {course} on this PC?", { course: c.code || "" }),
        text: St.longBatchText(audio), keep: [St.txSpan(audio)], ok: t("Transcribe missing lectures") }))) return;     // (how long, with Windows' lid line; the time whole)
      await txDays(c, keys, el);
    },
    "crs-tx-cancel": async (el) => {
      const cid = el.dataset.id;
      el.disabled = true;
      const r = await call("transcribe_cancel_days", [...new Set((S.queue || []).map((j) => j.day).filter((k) => String(k || "").startsWith(`${cid}|`)))]);
      if (!r.ok) { el.disabled = false; toast(r.error, "error"); return; }
      delete txAsked[cid];
    },
    "lo-lang": (el) => { S.loLang = el.dataset.val; renderView(); },
    "mat-get": (el) => download([el.dataset.id], false),
    "mat-open": (el) => {
      const hit = findMaterial(el.dataset.id); if (!hit) return;
      if (hit.m.downloaded) openMaterial(el.dataset.id, false);
      else download([el.dataset.id], true);
    },
    "mat-reveal": (el) => openMaterial(el.dataset.id, true),
    // an announcement's attached file: downloaded (with IEUStudia's IEULearn session) and opened as a course file;
    // one the app doesn't know yet (until the next sync) opens in the browser, as before
    "ann-file": (el) => (findMaterial(el.dataset.id) ? A["mat-open"](el) : A.url(el)),
    "mat-all": (el) => {
      const d = S.cd[el.dataset.id]; if (!d) return;
      const ids = allMaterials(d).filter((m) => !m.downloaded && !(S.mat[m.id] && ["queued", "downloading"].includes(S.mat[m.id].state))).map((m) => m.id);
      if (ids.length) download(ids, false);
      renderView();
    },
    "course-seen": async (el) => {
      const r = await call("course_mark_seen", el.dataset.id || "", el.dataset.what || "all");
      if (r.ok) { St.setCourses(r.courses); renderSidebar(); }
      (el.dataset.id ? [el.dataset.id] : Object.keys(S.cd)).forEach((cid) => reloadSoon(cid));
    },
    // From your lecturer: a row opened or closed in place, its ⋯, the moments picked for a quiz let go
    "lt-row": (el) => {
      const k = el.dataset.key, set = k.startsWith("a:") ? S.ann : S.lectOpen, id = k.startsWith("a:") ? k.slice(2) : k;
      if (set.has(id)) set.delete(id); else set.add(id);
      renderView();
    },
    "lt-menu": (el) => lectMenu(el),
    "lt-unpick": (el) => { if (S.practice) delete S.practice.picked[el.dataset.cid]; renderView(); },
    "alert-cat": (el) => {
      const v = S.view;
      S.alertCat = el.dataset.cat;
      S.alertCatFor = v.courseId;
      if (v.name === "course" && St.courseTab(v.tab) === "alerts") renderView();
      else go({ name: "course", courseId: v.courseId, tab: "alerts" });
    },
    "alert-open": async (el) => {
      if (el.dataset.day) {
        const part = +el.dataset.part || null, at = +el.dataset.t || 0;
        await openDay(el.dataset.day);
        setTimeout(() => jumpTo(part, at), 60);
        return;
      }
      S.ann.add(el.dataset.ann);
      S.flashAnn = { id: el.dataset.ann, until: Date.now() + 1500 };
      go({ name: "course", courseId: el.dataset.cid, tab: "announcements", annFocus: el.dataset.ann });
    },
    "plan-ann": (el) => A["alert-open"](el),            // an assessment's announcement ("plan-open" opens a study plan)
    "set-section": (el) => setSection(el.dataset.id, { my_section: el.dataset.sec, show_mode: "mine" }),
    "redo-start": async (el) => {
      const cid = el.dataset.id;
      const r = await call("redo_start", cid);
      if (!r.ok) { toast(r.error, "error"); return; }
      S.redo[cid] = null; renderView();
      toast(r.queued ? t.n(r.queued, "{n} recording added to the queue", "{n} recordings added to the queue") : t("These lectures are in the queue already."), "info");
    },
    "redo-dismiss": async (el) => {
      const cid = el.dataset.id;
      S.redo[cid] = null; renderView();
      const r = await call("redo_dismiss", cid);
      if (!r.ok) toast(r.error, "error");
    },
    "export-calendar": async () => {
      const r = await call("export_calendar");
      if (!r.ok) { toast(r.error, "info"); return; }
      toast(t.n(r.count, "Saved {n} date to a calendar file. Double-click it to add it to Outlook or Windows Calendar, or import it in Google Calendar (Settings → Import).",
        "Saved {n} dates to a calendar file. Double-click it to add them to Outlook or Windows Calendar, or import it in Google Calendar (Settings → Import)."), "success");
    },
    "section-menu": (el) => {
      const c = St.findCourse(el.dataset.id); if (!c) return;
      St.menu(el, sectionItems(c));
    },
    // the course page's ⋯: what is not one of its two buttons (Get lectures ready, Export, the folder, the section)
    "menu-course": (el) => {
      const c = St.findCourse(el.dataset.id); if (!c) return;
      St.menu(el, [{ id: "ready", icon: "zap", label: t("Get lectures ready"), run: () => A["course-sync"]({ dataset: { id: c.id } }) },
        // (the Make window offers Quick videos only with no AI: here they stay one click away)
        ...((St.make || St.create) && St.qv && St.qv.heroBtn(c) ? [{ id: "quick", icon: "youtube", label: t("Quick videos"), run: () => A["qv-pick"]({ dataset: { id: c.id } }) }] : []),
        ...(St.exportBtn ? [{ id: "export", icon: "download", label: t("Export"), run: () => A["menu-export"](el) }] : []),        // (exportmenu.js: under this button)
        { id: "folder", icon: "folder-open", label: t("Folder"), run: () => A["open-folder"]({ dataset: { id: c.id } }) },
        ...(manySections(c) ? [{ id: "section", icon: "users", label: c.my_section ? t("Section {tag}", { tag: c.my_section }) : t("Your section?"), run: () => St.menu(el, sectionItems(c)) }] : [])]);
    },
  });
  function sectionItems(c) {
    return [...c.available_sections.map((x) => ({ id: "s" + x, icon: x === c.my_section ? "check" : "users", label: t("Section {tag}", { tag: x }),
      desc: x === c.my_section ? t("your section") : "", run: () => setSection(c.id, { my_section: x, show_mode: "mine" }) })), "-",
      { id: "all", icon: "layers", label: c.show_mode === "all" ? t("Showing all sections") : t("Show all sections' lectures"),
        run: () => setSection(c.id, { show_mode: c.show_mode === "all" ? "mine" : "all" }) }];
  }

  // ------------------------------------------------------------------ browser preview (mock)
  // (the term reaches today: week 7 is this week, as the Calendar's made-up Quiz 2 has it, the midterm next week; so
  // the courses' made-up lectures of the last weeks are in their weeks, as pictures)
  const mon0 = (() => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d; })();
  const weekStart = (i) => { const d = new Date(mon0); d.setDate(d.getDate() + (i - 6) * 7); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const mockWeeks = [["Sample Spaces, Events & Counting", "Örnek uzay ve olaylar"], ["Combinations & the First Probability Rules", "Olaylar ve sayma metotları"],
    ["Independence, Reliability & Bayes", "Sayma metotları, bir olayın olasılığı"], ["Random Variables, PMF & CDF", "Ekleme kuralları, koşullu olasılık"],
    ["Mean, Variance & the Named Distributions", "Bayes’ kuralı"], ["Poisson & the Continuous Half", "Rassal değişken konsepti"],
    ["The Normal", "Kesikli rassal değişkenler"], ["Midterm", "Ara Sınav"]].map(([en, tr], i) => [en, tr, weekStart(i)]);
  const today = new Date().toISOString().slice(0, 10);
  const hlOf = (text, cue) => { const i = text.indexOf(cue); return i < 0 ? [0, 0] : [i, i + cue.length]; };
  function mockAlerts(c) {
    const lect = (c.days || []).filter((dd) => dd.any_done);
    const ago = (n, hm) => { const d = new Date(); d.setDate(d.getDate() - n); return `${d.toISOString().slice(0, 10)}T${hm}`; };
    const items = [
      { category: "schedule", categories: ["schedule"], source: "announcement", title: "Class Rescheduling Announcement", text: "Our class originally scheduled for October 28 has been rescheduled to Saturday, October 24, at 12:00 in classroom M01.", cue: "rescheduled", lang: "en", announcement_id: "a1", date: ago(2, "15:53"), is_new: true },
      ...(lect.length ? [
        { category: "quiz", categories: ["quiz"], source: "lecture", text: "I think time is up. So please continue to study. Next week, we have a quiz.", cue: "quiz", lang: "en", day_key: lect[0].day_key, part: 3, t: 2609, ts: "43:29", date: `${lect[0].date}T10:58` },
        { category: "homework", categories: ["homework"], source: "lecture", text: "So, let's take a break and the other tools are homework for you.", cue: "homework", lang: "en", day_key: lect[0].day_key, part: 2, t: 1717, ts: "28:37", date: `${lect[0].date}T09:58` },
        { category: "final", categories: ["final", "midterm", "quiz"], source: "lecture", text: "…And the midterm or quizzes doesn't matter in final exam. If you see your result, accept this.", cue: "final exam", lang: "en", day_key: lect[0].day_key, part: 2, t: 931, ts: "15:31", date: `${lect[0].date}T09:44` },
        { category: "important", categories: ["important"], source: "lecture", text: "This is very important: the events must be mutually exclusive before you add the probabilities.", cue: "important", lang: "en", day_key: lect[0].day_key, part: 1, t: 610, ts: "10:10", date: `${lect[0].date}T08:38` }] : []),
      { category: "homework", categories: ["homework"], source: "announcement", title: "Homework 2", text: "Homework 2 is due next Friday at 23:59. Upload your solutions to IEULearn as one PDF.", cue: "Homework 2", lang: "en", announcement_id: "a3", date: ago(9, "17:20"), is_new: false },
      { category: "quiz", categories: ["quiz", "midterm", "exam"], source: "announcement", title: "Quiz Takvimi ve Uygulama Kuralları", text: "Quiz ve ara sınav takvimi aşağıdaki gibidir. Quizlerin kapsadığı öğrenme çıktıları (LO) tabloda belirtilmiştir.", cue: "Quiz", lang: "tr", announcement_id: "a2", date: ago(16, "10:05"), is_new: false },
    ].map((a) => ({ ...a, hl: hlOf(a.text, a.cue) })).sort((x, y) => y.date.localeCompare(x.date));
    const counts = {};
    items.forEach((a) => { counts[a.category] = (counts[a.category] || 0) + 1; });
    const src = [{ id: "a2", title: "Quiz Takvimi ve Uygulama Kuralları", date: ago(16, "10:05") }];
    // (the made-up plan's exam course only, its Quiz 3 in the week of its day: app.js Studia.mockPlan)
    const x = (St.mockPlan || {}).exam, q3 = x ? 7 + Math.floor((Date.parse(x.date + "T00:00:00") - mon0) / (7 * 864e5)) : 10;
    const plan = x && c.id !== x.cid ? [] : [{ kind: "quiz", no: 1, name: "Quiz 1", week: 3, los: [1, 2], sources: src }, { kind: "quiz", no: 2, name: "Quiz 2", week: 5, los: [3], sources: src },
      { kind: "quiz", no: 3, name: "Quiz 3", week: q3, los: [5, 6, 7], sources: src, ...(x ? { date: x.date, time: x.time } : {}) }, { kind: "midterm", no: 0, name: "Midterm", week: 8, los: [], sources: src }].sort((a, b) => a.week - b.week);
    return { items, counts, total: items.length, plan };
  }
  const annAgo = (n, hm) => { const d = new Date(); d.setDate(d.getDate() - n); return `${d.toISOString().slice(0, 10)}T${hm}`; };
  St.mocks.course_detail = (cid) => {
    const c = St.findCourse(cid) || {}, alerts = mockAlerts(c);
    const wds = new Set((c.days || []).map((dd) => day(dd.date).getDay()));        // the weekdays it meets on
    const weeks = mockWeeks.map(([en, tr, start], i) => {
      const end = new Date(Date.parse(start + "T00:00:00Z") + 6 * 864e5).toISOString().slice(0, 10);
      const classes = [0, 1, 2, 3, 4, 5, 6].map((k) => new Date(Date.parse(start + "T00:00:00Z") + k * 864e5).toISOString().slice(0, 10))
        .filter((x) => wds.has(day(x).getDay())).map((x) => ({ date: x, end: "11:20" }));
      const mats = i === 7 ? [] : [{ id: `m${cid}${i}`, title: `Week${String(i + 1).padStart(2, "0")}_Student`, file_name: `Week${i + 1}.pdf`, ext: "pdf", kind: "pdf", size: 460000, downloaded: i < 2, outdated: false, is_new: i === 4, pages: i < 2 ? 15 : 0, text: "", gone: false }];
      if (i === 2) mats.push({ id: `p${cid}${i}`, title: "Bayes worked examples", file_name: "bayes.pptx", ext: "pptx", kind: "presentation", size: 2300000, downloaded: false, outdated: false, is_new: false, pages: 0, text: "", gone: false });
      return { no: i + 1, start, end, topic_en: en, topic_tr: tr, readings: i === 7 ? "" : `Montgomery & Runger, Sections 2.${i + 1}`, exam: i === 7,
        units: [{ id: `u${i}`, title: tr, readings: "", materials: mats }], current: start <= today && today <= end, past: end < today, classes,
        days: (c.days || []).filter((dd) => dd.date >= start && dd.date <= end).map((dd) => ({ day_key: dd.day_key, date: dd.date, label: dd.label, kind_label: dd.kind_label, parts: dd.parts, transcribed: dd.transcribed, any_done: dd.any_done, is_new: dd.is_new, mine: dd.mine, duration_s: dd.duration_s })) };
    });
    return { ok: true, course: { id: cid, code: c.code, name: c.name, display_name: c.display_name, instructor: c.instructor, term: c.term, section: c.section, has_panopto: c.has_panopto, counts: c.counts, my_section: c.my_section, cover: c.cover || "", lms_progress: c.lms_progress,
      description: "In this course some important theorems about probability are investigated.", objectives: "This course aims to introduce students the theory of probability and its applications to engineering problems.",
      outcomes_en: ["use fundamental concepts such as sample space, events and counting techniques.", "explain concepts of probability.", "use conditional probability, the total probability rule and Bayes' theorem.", "compute discrete and continuous random variables.", "investigate the advantages of joint probability distributions.", "apply discrete and continuous distributions.", "examine the relationship between two random variables.", "find mean and variance of random variables."],
      outcomes_tr: ["örnek uzay, olay ve sayma teknikleri gibi olasılığın temel kavramlarını kullanabilecektir.", "olasılık konseptini inceleyebilecektir.", "koşullu olasılık, toplam olasılık formülü ve Bayes teoremini kullanabilecektir."],
      grading: [{ activity: "Quizzes", number: 4, weight: 20 }, { activity: "Midterm", number: 1, weight: 30 }, { activity: "Final Exam", number: 1, weight: 50 }],
      ieulearn: { graded: 2, items: 4, overall: 40, done: 6, of: 15 },        // (IEULearn's grades and statistics tabs, made up)
      syllabus: { url: "https://ce.ieu.edu.tr/en/syllabus/type/read/id/MATH+240", ects: "6", semester: "Fall", prerequisites: "MATH 154 (at least FD)", language: "English", coordinator: c.instructor, lecturers: c.instructor, assistants: "", textbooks: "Montgomery & Runger, Applied Statistics and Probability for Engineers, 7th ed.", readings: "" },
      weeks, general: [{ id: "g", title: "Formula Sheet", readings: "", materials: [{ id: `f${cid}`, title: "Formula Sheet 2026-27", file_name: "formula.pdf", ext: "pdf", kind: "pdf", size: 120000, downloaded: true, outdated: false, is_new: false, pages: 2, text: "done", gone: false }] }],
      // (dated as the made-up alerts are: two days ago, nine, sixteen, so the lecturer's list mixes them with the class)
      announcements: [{ id: "a1", title: "Class Rescheduling Announcement", author: c.instructor, posted_at: annAgo(2, "15:53"), body: "Dear Students,\n\nOur class originally scheduled for October 28 has been rescheduled to Saturday, October 24, at 12:00 in classroom M01.\n\nBest regards", is_new: true },
        { id: "a3", title: "Homework 2", author: c.instructor, posted_at: annAgo(9, "17:20"), body: "Dear Students,\n\nHomework 2 is due next Friday at 23:59. Upload your solutions to IEULearn as one PDF.\n\nBest regards", is_new: false },
        { id: "a2", title: "Quiz Takvimi ve Uygulama Kuralları", author: c.instructor, posted_at: annAgo(16, "10:05"), body: "Sevgili Öğrenciler,\n\nQuiz ve ara sınav takvimi aşağıdaki gibidir.\n\nQuiz 1 — 3. hafta — LO1, LO2\nQuiz 2 — 5. hafta — LO3\nAra sınav — 8. hafta — LO1–LO4\nQuiz 3 — kapsam: 3.–4. hafta — LO5, LO6", is_new: false }],
      materials: { total: 9, downloaded: 3, new: 1 }, content_at: "2026-10-21T08:00:00", alerts,
      // (quizzes.assessments: the course page's next row, Home's Next and an exam's page; MATH 240's quiz in four days,
      // its weeks announced, weeks this course has: the chat's line, the Make window and the pages agree)
      assessments: c.id !== "17933" ? [] : [{ key: "quiz:3", kind: "quiz", no: 3, name: "Quiz 3", week: (alerts.plan.find((e) => e.no === 3) || {}).week || 10, weeks: [3, 4], weeks_from: "announced", guessed: [6, 7], covers: [3, 4], los: [5, 6],
        sources: [{ id: "a2", title: "Quiz Takvimi ve Uygulama Kuralları" }], files: [], ahead: true,
        on: { date: St.mockPlan ? St.mockPlan.exam.date : new Date(Date.now() + 4 * 864e5).toISOString().slice(0, 10), time: "13:00", from: "announced", others: [] } }] } };
  };
  St.mocks.export_calendar = () => ({ ok: true, count: 7, path: "C:\\Users\\student\\Documents\\IEUStudia\\IEUStudia - calendar.ics" });
  St.mocks.materials_download = (ids) => {
    ids.forEach((id, k) => {
      let done = 0;
      const total = 460000;
      setTimeout(() => {
        const iv = setInterval(() => {
          done += 92000;
          if (done >= total) { clearInterval(iv); window.__lsEvent({ type: "material", id, state: "done", pages: 15, path: "x.pdf" }); return; }
          window.__lsEvent({ type: "material", id, state: "downloading", done, total });
        }, 150);
      }, k * 900);
    });
    return { ok: true, queued: ids.length };
  };
  St.mocks.material_open = () => ({ ok: true });
  St.mocks.course_mark_seen = () => ({ ok: true, courses: S.courses });
  // (the preview: Transcribe week or Transcribe missing lectures puts their class days in the queue, the first one
  // being transcribed; Cancel takes the waiting ones out)
  const mockTx = { jobs: [] };
  const mockQueueTx = () => setTimeout(() => window.__lsEvent && window.__lsEvent({ type: "queue", jobs: mockTx.jobs.map((j) => ({ ...j })), batch: {}, paused: false }), 0);
  St.mocks.transcribe_days = (keys) => {
    keys.forEach((k) => { if (!mockTx.jobs.some((j) => j.day === k)) mockTx.jobs.push({ id: `tx-${k}`, day: k, title: k.split("|")[1], stage: "queued", progress: 0, detail: "" }); });
    if (mockTx.jobs[0]) Object.assign(mockTx.jobs[0], { stage: "transcribing", progress: 0.42 });
    mockQueueTx();
    return { ok: true, lectures: keys.length, queued: keys.length, unknown: 0, needs_section: false };
  };
  St.mocks.transcribe_cancel_days = (keys) => {
    const n = mockTx.jobs.filter((j) => keys.includes(j.day) && j.stage === "queued").length;
    mockTx.jobs = mockTx.jobs.filter((j) => !(keys.includes(j.day) && j.stage === "queued"));
    mockQueueTx();
    return { ok: true, cancelled: n };
  };
})();
