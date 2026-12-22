/* IEUStudia — the Make window (Hazırla): one window makes videos, a study guide (Short: a review sheet, Full: a study
 * pack), a cheatsheet, a quiz or cards, from every place that makes one: Home, a course, a week's menu, an exam page,
 * a chat's card, a command. It is drawn once and then changed in place: a choice toggles a class or rewrites one line,
 * so nothing on screen moves. One create_options call gives it everything (kept per course, so it opens at once and
 * is refreshed quietly). The page guesses the time at once; the app's estimate corrects it. Make gets the files not
 * on this PC first; lectures are transcribed first only when asked. A plan's Update opens it too, with that plan's
 * settings, and makes a new version of it. Plugs in through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, modal, modalOpen, closeModal, go, A } = St;
  const $ = (s, el = document) => el.querySelector(s);

  const KIDS = ["videos", "guide", "sheet", "quiz", "cards"];
  const ICONS = { videos: "youtube", guide: "book", sheet: "sigma", quiz: "list-checks", cards: "layers" };
  const NAMES = () => ({ videos: t("Videos"), guide: t("Study guide"), sheet: t("Cheatsheet"), quiz: t("Quiz"), cards: t("Cards") });
  const GETS = (k, len) => ({
    videos: [t("The best lesson for each topic"), t("No repeats"), t("Only what you need")],   // (one word less than before: the legend of this week's outline fits the 60 words)
    guide: len === "full" ? [t("Everything in these weeks"), t("Worked examples"), t("Figures from the slides")]
      : [t("Key ideas per topic"), t("The formulas"), t("Practice with solutions")],
    sheet: [t("Formulas and methods"), t("One or two pages"), t("Ready to print")],
    quiz: [t("Questions like your lecturer's"), t("Explains each answer"), t("Shows what to repeat")],
    cards: [t("Definitions and formulas"), t("Comes back when you forget"), t("A few minutes a day")],
  })[k];
  const MINUTES = [30, 60, 120, 180, 300, 480, 720];
  const COUNTS = [5, 10, 15, 20];
  const WAIT_MIN = 20;                        // about how long one lecture takes to transcribe where this PC's time isn't known
  const FILES_MS = 5 * 60000, LECTURES_MS = 4 * 3600000, POLL_MS = 15000;

  // ---- what the student chose last time, per course and kind (length, video time, questions, model): kept on this PC.
  // { kind: the last kind, last: {cid: kind}, at: {"cid|kind": {...}} } (one flat entry from before: every course's)
  const MEM = "studia-make";
  const MODELS = ["sonnet", "haiku", "opus"];
  const recall = () => { try { const m = JSON.parse(localStorage.getItem(MEM) || "{}") || {}; return { ...m, last: m.last || {}, at: m.at || {} }; } catch (e) { return { last: {}, at: {} }; } };
  const recalled = (m, cid, kind) => m.at[`${cid}|${kind}`] || (m.kind === kind ? m : {});
  function remember(k) {
    const m = recall();
    const was = m.at[`${k.cid}|${k.kind}`] || {};
    const mine = { ...was, model: k.modelPicked ? k.model : was.model || "" };
    if (k.kind === "guide") mine.len = k.len;
    // (own lectures: a chat's "from my lectures" is that request's, not the student's default, unless the switch was touched)
    if (k.kind === "videos") Object.assign(mine, { minutes: k.minutes, own: k.ownPicked || typeof k.from.own !== "boolean" ? !!k.own : !!was.own });
    if (k.kind === "quiz") Object.assign(mine, { count: k.count, qtypes: k.qtypes });
    try { localStorage.setItem(MEM, JSON.stringify({ kind: k.kind, last: { ...m.last, [k.cid]: k.kind }, at: { ...m.at, [`${k.cid}|${k.kind}`]: mine } })); } catch (e) { /* private mode: not kept */ }
  }
  // a kind's remembered choices put in (on opening, and when the kind changes)
  function recallKind(k) {
    const r = recalled(recall(), k.cid, k.kind);
    if (k.kind === "guide" && !k.from.len && ["short", "full"].includes(r.len)) k.len = r.len;
    if (k.kind === "videos" && +k.from.minutes > 0) k.minutes = Math.min(720, Math.max(15, Math.round(+k.from.minutes)));   // (the chat's: a ceiling)
    else if (k.kind === "videos" && MINUTES.includes(+r.minutes)) k.minutes = +r.minutes;
    // parts of the student's own lectures: off unless asked for (the chat's "from my lectures", else the last choice)
    if (k.kind === "videos") k.own = typeof k.from.own === "boolean" ? k.from.own : !!r.own;
    if (k.kind === "quiz") {
      if (!COUNTS.includes(+k.from.count) && COUNTS.includes(+r.count)) k.count = +r.count;
      if (r.qtypes) k.qtypes = r.qtypes;
    }
    const model = MODELS.includes(r.model) && !St.isChatGPT() ? r.model : "";
    if (k.opts) { k.model = model || k.opts.model || "sonnet"; k.modelPicked = !!model; }
  }

  const OPTS = {};                            // create_options by course: the window opens at once from it
  const fetchOpts = (cid) => call("create_options", cid).then((r) => { if (r && r.ok) OPTS[cid] = r; return r; });

  let K = null;                               // the open window's state (a new one each time it opens)
  let seq = 0;
  const isOpen = (k = K) => !!k && k === K && !!$("#overlay .modal.mk");

  // ---- small helpers on the options
  const nums = (w) => [...new Set((w || []).map(Number).filter((n) => n > 0))].sort((a, b) => a - b);
  function weeksText(list) {
    const w = nums(list), runs = [];
    if (w.length < 2) return w.length ? t("week {n}", { n: w[0] }) : "";
    w.forEach((n) => { const r = runs[runs.length - 1]; if (r && n === r[r.length - 1] + 1) r.push(n); else runs.push([n]); });
    return t("weeks {weeks}", { weeks: runs.map((r) => (r.length > 2 ? `${r[0]}–${r[r.length - 1]}` : r.join(", "))).join(", ") });
  }
  const usable = (f) => !!f.ready && !f.students;
  const weekOf = (k, no) => k.opts.weeks.find((w) => w.no === no);
  const picked = (k) => k.opts.weeks.filter((w) => k.weeks.has(w.no));
  const assessments = (k) => k.opts.assessments || [];
  const exam = (k) => (k.target === "typed" ? k.typed : assessments(k).find((a) => a.key === k.target)) || null;
  const tieKey = (k) => { const a = exam(k); return a ? a.key || "" : ""; };
  const generalIds = (k) => new Set((k.opts.general || []).map((f) => f.id));
  const realKind = (k) => (k.kind === "guide" ? (k.len === "full" ? "pack" : "prep") : k.kind);
  const pickMode = (k) => ({ videos: "plan", prep: "plan", pack: "pick", sheet: "pick", quiz: "pick", cards: "files" })[realKind(k)];
  const preset = (k) => (k.target === "preset" && k.kind === "quiz" ? k.preset : null);
  const aiOk = (k) => { const ai = (k.opts && k.opts.ai) || S.system.ai || {}; return !!ai.available && ai.can_plans !== false; };
  // a week that has nothing of its own (an exam week): a plan from it reads nothing
  const examOnly = (w) => !(w.files || []).length && !(w.days || []).some((d) => d.mine);
  function lectures(k) {      // the transcribed lectures (your section's, and the one it was opened from), newest first
    const from = (k.preset || {}).day;
    return k.opts.weeks.flatMap((w) => w.days.filter((d) => d.ready && (d.mine || d.day_key === from)).map((d) => ({ ...d, week: w.no })))
      .sort((a, b) => b.date.localeCompare(a.date));
  }
  // the week it starts on when no exam is ahead: this week, or the latest one so far, that has something to read
  function latestReady(k) {
    const ws = k.opts.weeks, ready = (w) => w.files.some(usable) || w.days.some((d) => d.ready && d.mine);
    const upTo = ws.filter((w) => w.past || w.current), pick = [...upTo].reverse().find(ready) || ws.find(ready);
    return pick || ws.find((w) => w.current) || upTo[upTo.length - 1] || ws[0];
  }
  // the exams to offer: the next two still ahead, and the one it is for; the rest are under "Other exams"
  function ahead(k) {
    const r = k.opts, past = (a) => !!r.weeks.find((w) => w.no === a.week && w.past);
    return assessments(k).filter((a) => a.ahead !== false && !past(a));
  }
  function offered(k) {
    const next = ahead(k).slice(0, 2), mine = exam(k);
    return mine && k.target !== "typed" && !next.includes(mine) ? [mine, ...next.slice(0, 1)] : next;
  }
  const others = (k) => { const shown = offered(k); return ahead(k).filter((a) => !shown.includes(a)); };
  // weeks the app guessed (no announcement, not the student's): said so while they are the ones picked
  const guessed = (k, a) => a && a.weeks_from === "guessed" && String(nums(a.weeks)) === String(nums([...k.weeks]));

  // ---- what the picked weeks hold: the files and lectures it reads, what is missing
  function setWeeks(k, list) {
    k.weeks = new Set(nums(list).filter((n) => weekOf(k, n)));
    k.files = new Set(); k.days = new Set();
    picked(k).forEach((w) => {
      w.files.forEach((f) => { if (usable(f)) k.files.add(f.id); });
      w.days.forEach((d) => { if (d.ready && d.mine) k.days.add(d.day_key); });
    });
    if (St.picks) St.picks.tied(k.opts, tieKey(k)).forEach((id) => k.files.add(id));     // its posted solutions
    // an Update, still for the plan's own exam: the course-wide files the plan read, as it had them
    const had = k.parent && k.target === k.parentTarget ? (k.parent.scope || {}).files : null;
    if (Array.isArray(had)) generalIds(k).forEach((id) => { if (had.includes(id)) k.files.add(id); else k.files.delete(id); });
  }
  function missingFiles(k) {
    if (preset(k)) return [];
    const ids = picked(k).flatMap((w) => w.missing || []).concat(St.picks ? St.picks.tiedMissing(k.opts, tieKey(k)) : []);
    return [...new Set(ids)].filter((id) => !k.fetching.has(id));
  }
  const todoDays = (k) => (preset(k) || k.kind === "cards" ? [] : [...new Set(picked(k).flatMap((w) => w.todo_days || []))]);
  const todoAudio = (k) => (St.daysAudio ? St.daysAudio(todoDays(k)) : 0);      // (their audio: the time on this PC, 5.3)
  // what the scope reads: the general files picked for a plan, else every file and lecture ticked
  function reads(k) {
    const gen = generalIds(k), mode = pickMode(k);
    if (mode === "plan") return { files: [...k.files].filter((id) => gen.has(id)), days: [] };
    return { files: [...k.files], days: mode === "files" ? [] : [...k.days] };
  }

  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const typedDay = (k) => { const d = k.target === "typed" && k.typed && k.typed.on ? k.typed.on.date || "" : ""; return d >= today() ? d : ""; };
  // ---- the scope each kind is made from (as the old dialogs sent it)
  function scope(k) {
    // (an Update whose Options stayed closed: the plan's own levels)
    const pick = (ctx, own) => (k.parent && !k.effortShown ? own || "" : St.effortPick ? St.effortPick(ctx) : "");
    const kind = realKind(k), a = exam(k), eff = pick("mk", k.effort);
    const base = { model: k.model, effort: eff };
    const weeks = nums([...k.weeks]), rd = reads(k);
    if (kind === "videos" || kind === "prep") {
      return { ...base, kind, weeks, focus: a ? a.name : "", focus_key: a ? a.key || "" : "", los: a ? a.los || [] : [],
        // no deadline field (the video rules): an exam the app knows, plans.exam_day finds its day (a later session
        // when it is today, its week's end); only a typed one sends the day it was given, while it is still ahead
        deadline: typedDay(k), files: rd.files, topics: k.topics, difficulties: k.hard,
        ...(kind === "videos" ? { minutes: k.minutes, video_lang: k.lang || (St.yt ? St.yt.lang() : "en"), extras: !!(a && k.extras),
          extra_practice: !!k.practice, own_lectures: !!k.own, verify_effort: pick("mkv", k.verify) } : {}) };
    }
    if (kind === "pack" || kind === "sheet") return { ...base, kind, weeks, files: rd.files, days: rd.days, picked: true, whole_weeks: true, difficulties: kind === "pack" ? k.hard : "" };
    if (kind === "cards") return { ...base, kind, weeks, files: rd.files, days: [], picked: true };
    const p = preset(k), q = { ...base, kind: "quiz", picked: true, questions: k.count, qtypes: k.qtypes, topics: k.hard };
    if (p && p.mode === "stressed") {         // "Quiz me on these": their lectures, the moments as the priorities
      const days = new Set(p.days || []);
      return { ...q, weeks: k.opts.weeks.filter((w) => w.days.some((d) => days.has(d.day_key))).map((w) => w.no), files: [], days: [...days], focus: "", los: [], stressed_ids: p.ids || [] };
    }
    if (p && p.mode === "weak") return { ...q, weeks: [], files: [], days: [], focus: "", focus_key: "", los: [], weak: true };
    if (p && p.mode === "lecture") {
      const day = lectures(k).find((d) => d.day_key === p.day);
      return { ...q, weeks: day ? [day.week] : [], files: [], days: day ? [day.day_key] : [], focus: "", focus_key: "", los: [] };
    }
    const los = k.los && k.los.length ? k.los : a ? a.los || [] : [];
    // (whole_weeks: its banner counts the weeks' lectures not transcribed as Make does, Scope.whole_weeks)
    return { ...q, weeks, files: rd.files, days: rd.days, whole_weeks: true, focus: a ? a.name : "", focus_key: a ? a.key || "" : "", los,
      topics: [k.loTopics, k.hard].filter(Boolean).join("; ") };
  }
  // something to make it from: picks on this PC, or files Make gets first
  function canMake(k) {
    if (!k.opts || k.starting) return false;
    if (!aiOk(k)) return !k.parent && k.kind === "videos" && !!St.qv && k.weeks.size > 0;          // (Quick videos, no AI)
    const p = preset(k);
    if (p) return p.mode === "weak" ? ((k.opts.weak || {}).missed || 0) > 0 : p.mode === "lecture" ? lectures(k).some((d) => d.day_key === p.day) : (p.days || []).length > 0;
    if (!k.weeks.size) return false;
    const rd = reads(k), more = missingFiles(k).length > 0 || (k.wait && todoDays(k).length > 0);
    if (pickMode(k) === "plan") return !picked(k).every(examOnly);
    return rd.files.length + rd.days.length > 0 || more;
  }

  // ---- the window
  // a kind's picture (covers.js) in its course's tint; the icon where the pictures are not loaded
  const PICS = { videos: "videos", guide: "prep", sheet: "sheet", quiz: "quiz", cards: "cards" };
  const kindPic = (k, c) => (window.Covers ? window.Covers.kind(PICS[k], c) : `<span class="kind-icon">${I(ICONS[k])}</span>`);
  // ``free``: opened with no course: the course in a dropdown beside the title (ui5.js draws its list)
  const coursePick = (cid) => `<select class="input mk-course-pick" data-act="mk-course" aria-label="${esc(t("Course"))}">${S.courses.filter((c) => c.code).map((c) =>
    `<option value="${esc(c.id)}" ${c.id === cid ? "selected" : ""}>${esc(c.code)} · ${esc(St.courseSub ? St.courseSub(c) : c.display_name || "")}</option>`).join("")}</select>`;
  function shellHTML(cid, free) {
    const names = NAMES(), c = cid ? St.findCourse(cid) : null;
    return `<header class="mk-head${free ? " free" : ""}"><h2 id="mk-title">${t("Make")}</h2>${free ? coursePick(cid) : ""}<button class="btn ghost icon sm" data-act="modal-close" aria-label="${esc(t("Close"))}">${I("x", "sm")}</button></header>
      <div class="kinds" role="radiogroup" aria-label="${esc(t("What to make"))}">${KIDS.map((k) => `<button type="button" class="kind" data-act="mk-kind" data-kind="${k}" role="radio" aria-checked="false" tabindex="-1"><span class="mk-tick" aria-hidden="true">${I("check")}</span>${kindPic(k, c)}<b>${esc(names[k])}</b></button>`).join("")}</div>
      <ul class="checks in-line" id="mk-gets"></ul>
      <div class="fors" id="mk-fors"></div>
      <div class="week-pick" id="mk-weeks"></div>
      <div class="mk-legend" id="mk-legend" aria-hidden="true"><span class="lg-now off"><i></i>${esc(t("This week"))}</span><span class="lg-wait"><i></i>${esc(t("Not transcribed"))}</span></div>
      <div class="missing" id="mk-missing"></div>
      <label class="field mk-hard" id="mk-hard">${I("pencil")}<input data-mk="hard" maxlength="300" placeholder="${esc(t("Anything you find hard? (optional)"))}" aria-label="${esc(t("Anything you find hard? (optional)"))}"></label>
      <footer class="mk-foot"><div class="text" id="mk-size"><b>&nbsp;</b><small>&nbsp;</small></div>
        <button type="button" class="btn" data-act="mk-more" aria-expanded="false" aria-controls="mk-more">${I("settings", "sm")} ${t("Options")}</button>
        <button type="button" class="btn primary" data-act="mk-go" id="mk-go" disabled>${I("plus", "sm")} ${t("Make")}</button></footer>
      <div class="mk-more" id="mk-more" hidden></div>`;
  }
  // a region rewritten only when its text changed; the control the student is on keeps the focus
  function patch(id, html) {
    const el = document.getElementById(id);
    if (!el || el.dataset.was === html) return;
    const at = document.activeElement, inside = at && el.contains(at) && at !== el;
    const sel = inside ? (at.dataset.mk ? `[data-mk="${at.dataset.mk}"]` : at.dataset.act ? `[data-act="${at.dataset.act}"]${at.dataset.id ? `[data-id="${CSS.escape(at.dataset.id)}"]` : ""}${at.dataset.v ? `[data-v="${CSS.escape(at.dataset.v)}"]` : ""}` : "") : "";
    el.innerHTML = html; el.dataset.was = html;
    if (sel) { const again = el.querySelector(sel); if (again) again.focus({ preventScroll: true }); }
  }
  function fill(k = K) {
    if (!isOpen(k) || !k.opts) return;
    const c = St.findCourse(k.cid) || k.opts.course || {};
    const named = k.parent ? (k.kind === "guide" ? t("Update the study guide") : t("Update the videos")) : c.code && !k.free ? t("Make for {code}", { code: c.code }) : t("Make");
    const title = $("#mk-title"); if (title && title.textContent !== named) title.textContent = named;
    document.querySelectorAll(".modal.mk .kind").forEach((b) => {
      const on = b.dataset.kind === k.kind;
      b.classList.toggle("on", on); b.setAttribute("aria-checked", String(on)); b.tabIndex = on ? 0 : -1;
      b.disabled = !!k.parent && !on;          // (an Update stays the plan's kind)
    });
    patch("mk-gets", GETS(k.kind, k.len).map((x) => `<li>${I("check", "sm")}<span>${esc(x)}</span></li>`).join(""));
    patch("mk-fors", forsHTML(k));
    drawWeeks(k);
    patch("mk-missing", missingHTML(k));
    const hard = $("#mk-hard"), used = !["sheet", "cards"].includes(k.kind);       // (a cheatsheet and cards don't use it)
    if (hard) { hard.classList.toggle("unused", !used); const box = hard.querySelector("input"); box.disabled = !used; if (box.value !== k.hard) box.value = k.hard; }
    paintFoot(k);
    if (!$("#mk-more").hidden) patch("mk-more", moreHTML(k));
  }
  function forsHTML(k) {
    const one = (on, act, data, pic, a, b, dis) => `<button type="button" class="for ${on ? "on" : ""}" data-act="${act}" ${data} aria-pressed="${on}" ${dis ? "disabled" : ""}>${pic}<span class="text"><b>${esc(a)}</b><small>${esc(b)}</small></span><span class="mk-tick" aria-hidden="true">${I("check")}</span></button>`;
    const p = k.preset, chosen = k.target, sel = weeksText([...k.weeks]);
    const guess = (a, text) => (text && a.weeks_from === "guessed" && (chosen !== a.key || guessed(k, a)) ? t("{weeks}, our guess", { weeks: text }) : text);
    // an exam with its day: the day as a small calendar leaf, in the course's colour
    const c = St.findCourse(k.cid) || k.opts.course || {};
    const leaf = (a) => {
      const day = a.on && a.on.date, d = day ? new Date(`${day}T00:00:00`) : null;
      if (!d || isNaN(d)) return `<span class="kind-icon">${I("cap")}</span>`;
      return `<span class="mk-date tone"${window.Covers ? window.Covers.tone(c) : ""}><b>${d.getDate()}</b><small>${esc(t.date(day, "mon"))}</small></span>`;
    };
    const exams = offered(k).map((a) => one(chosen === a.key, "mk-for", `data-v="${esc(a.key)}"${a.weeks_from === "guessed" ? ` title="${esc(t("Our guess: change the weeks below"))}"` : ""}`, leaf(a), a.name,
      guess(a, chosen === a.key ? sel : weeksText(a.weeks)) || (a.on && a.on.date ? t.date(a.on.date) : "")));
    const rest = others(k);
    if (rest.length) exams.push(`<button type="button" class="for more" data-act="mk-others" aria-haspopup="menu"><span class="text"><b>${esc(t("Other exams"))}</b><small>${esc(t.n(rest.length, "{n} more", "{n} more"))}</small></span>${I("chevron-down", "sm")}</button>`);
    if (k.typed) exams.push(one(chosen === "typed", "mk-for", 'data-v="typed"', leaf(k.typed), k.typed.name, chosen === "typed" ? sel : weeksText(k.typed.weeks)));
    const pre = p ? [one(chosen === "preset", "mk-for", 'data-v="preset"', `<span class="kind-icon">${I(p.mode === "weak" ? "target" : p.mode === "lecture" ? "video" : "star")}</span>`,
      p.mode === "weak" ? t("My weak spots") : p.mode === "lecture" ? t("One lecture") : p.mode === "stressed" ? (p.picked === false ? t("What the lecturer stressed") : t("The moments you picked")) : p.los ? (p.topics || "").split(":")[0] || t("One outcome") : "",
      p.mode === "lecture" ? (lectures(k).find((d) => d.day_key === p.day) || {}).label || "" : p.mode === "stressed" ? t.n((p.ids || []).length, "{n} moment", "{n} moments") : p.mode === "weak" ? t.n((k.opts.weak || {}).missed || 0, "{n} question you missed", "{n} questions you missed") : sel, k.kind !== "quiz")] : [];
    return [...exams, ...pre, one(chosen === "weeks", "mk-for", 'data-v="weeks"', `<span class="kind-icon">${I("calendar")}</span>`, t("Weeks I choose"), chosen === "weeks" ? sel : "")].join("");
  }
  function drawWeeks(k) {
    const box = $("#mk-weeks"); if (!box) return;
    const key = k.cid + "|" + k.opts.weeks.map((w) => w.no).join(",");
    if (box.dataset.was !== key) {           // (once per course: then only their classes change)
      box.innerHTML = k.opts.weeks.map((w) => `<button type="button" data-act="mk-week" data-no="${w.no}" title="${esc(w.topic || "")}" aria-pressed="false">${w.no}</button>`).join("")
        || `<span class="dim sm">${t("No weekly plan yet: sync first.")}</span>`;
      box.dataset.was = key;
    }
    const off = !!preset(k);
    box.classList.toggle("off", off);
    let waits = false, now = false;
    box.querySelectorAll("button").forEach((b) => {
      const w = weekOf(k, +b.dataset.no), on = k.weeks.has(+b.dataset.no) && !off, wait = (w.todo_days || []).length > 0 && k.kind !== "cards";
      b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on));
      b.classList.toggle("now", !!w.current);
      b.classList.toggle("waiting", wait);
      waits = waits || wait; now = now || (!!w.current && !on);
      // (what its marks mean, on the week itself: the outline is this week, the dot lectures not transcribed)
      const tip = [t("Week {n}", { n: b.dataset.no }), w.topic || "", w.current ? t("This week") : "", wait ? t("Not transcribed") : ""].filter(Boolean).join(" · ");
      if (b.title !== tip) b.title = tip;
    });
    // the legend of the outline (this week, when not picked: a picked one is filled) and of the orange dot, under the
    // weeks: kept in its place, each shown when a week has it
    const lg = $("#mk-legend");
    if (lg) {
      lg.querySelector(".lg-wait").classList.toggle("off", !waits);
      const n = lg.querySelector(".lg-now"), cur = k.opts.weeks.find((w) => w.current);
      if (n) { n.classList.toggle("off", !now); const i = n.querySelector("i"); if (i && cur && i.dataset.no !== String(cur.no)) i.dataset.no = cur.no; }       // (its number drawn by CSS: no word to read)
    }
  }
  function missingHTML(k) {
    const files = missingFiles(k).length, todo = todoDays(k).length, getting = k.fetching.size;
    // (each with its icon in one piece, and the lectures with their button, so a long line, as the Turkish is, wraps
    // between them)
    const bits = [], bit = (icon, text, btn = "") => `<span class="mk-miss">${icon}<span>${esc(text)}</span>${btn}</span>`;
    if (getting && k.starting) bits.push(bit(SPIN(), t.n(getting, "Getting {n} file…", "Getting {n} files…")));
    else if (files) bits.push(bit(I("download", "sm"), k.parent ? t.n(files, "{n} file not on this PC: downloaded first", "{n} files not on this PC: downloaded first")      // (its button is not "Make")
      : t.n(files, "{n} file not on this PC: Make gets it", "{n} files not on this PC: Make gets them")));
    if (todo) {
      bits.push(bit(I("clock", "sm"), t.n(todo, "{n} lecture not transcribed", "{n} lectures not transcribed"),
        k.wait ? `<button type="button" class="btn sm done" data-act="mk-wait" aria-pressed="true" title="${esc(t("Press to leave it out"))}">${I("check", "sm")} ${t("Transcribed first")}</button>`
          : `<button type="button" class="btn sm" data-act="mk-wait" aria-pressed="false"${St.txTitle ? St.txTitle(todoAudio(k)) : ""}>${I("plus", "sm")} ${esc(t("Transcribe first, {time}", { time: (St.txSpan && St.txSpan(todoAudio(k))) || t("{m} min", { m: todo * WAIT_MIN }) }))}</button>`));
    }
    // nothing missing: the picked weeks' topics, as the weeks' plan names them (cards too: what their files are about;
    // an empty row there left a blank gap above the footer, and the row keeps its place so that nothing moves)
    if (!bits.length && !preset(k)) {
      const topics = [...new Set(picked(k).map((w) => (w.topic || "").trim()).filter(Boolean))].map((x) => (St.cap ? St.cap(x, "ui") : x));
      if (topics.length) return `<span class="mk-topics" title="${esc(topics.join(" · "))}">${esc(topics.join(" · "))}</span>`;
    }
    return bits.join("");
  }
  // ---- the footer: what it makes and when it is ready, guessed at once, then the app's estimate
  const timeText = (m) => (m < 60 ? t("{n} min", { n: m }) : t("{h} h", { h: t.num(m / 60, Number.isInteger(m / 60) ? 0 : 1) }));
  function guess(k) {
    const rd = reads(k), n = rd.files.length + rd.days.length, kind = realKind(k);
    const [a, b] = kind === "videos" ? [10, 20] : kind === "prep" ? [1, 3] : kind === "pack" ? [3 + Math.round(n * 1.5), 6 + n * 3]
      : kind === "sheet" ? [2 + Math.ceil(n / 2), 4 + n] : kind === "cards" ? [1 + Math.ceil(n / 2), 3 + n] : [1, 3];
    if (!k.wait) return [a, b];
    // (5.3) its lectures transcribed first: their time on this PC (app.js txTime), else WAIT_MIN each
    const tx = St.txTime ? St.txTime(todoAudio(k)) : null, each = todoDays(k).length * WAIT_MIN;
    return tx ? [a + Math.round(tx[0] / 60), b + Math.round(tx[1] / 60)] : [a + each, b + each];
  }
  function sizeText(k) {
    const rd = reads(k), kind = realKind(k), p = preset(k);
    if (kind === "videos") return aiOk(k) ? t("At most {time} of videos", { time: timeText(k.minutes) }) : t("Quick videos, no AI");
    if (kind === "quiz") return t.n(k.count, "{n} question", "{n} questions");
    if (kind === "cards" && k.est && k.est.cards) return t("Up to about {n} cards", { n: k.est.cards });
    if (kind === "prep") return weeksText([...k.weeks]) || " ";
    if (p) return " ";
    return [t.n(rd.files.length, "{n} file", "{n} files"), kind === "cards" ? "" : t.n(rd.days.length, "{n} lecture", "{n} lectures")].filter(Boolean).join(" · ");
  }
  function paintFoot(k) {
    const box = $("#mk-size"); if (!box) return;
    let small;
    if (!aiOk(k) && k.kind !== "videos") small = (S.system.ai || {}).provider === "local" ? t("Needs ChatGPT or Claude") : t("Set up ChatGPT or Claude in Settings → AI first.");
    else if (!aiOk(k)) small = t("Ready in {time}", { time: t("about 20 seconds") });
    else if (k.est && k.est.minutes && !k.wait) small = t("Ready in {time}", { time: k.est.minutes });
    else { const [a, b] = guess(k); small = t("Ready in {time}", { time: t("about {a}–{b} minutes", { a, b }) }); }
    const b = box.querySelector("b"), s = box.querySelector("small"), size = sizeText(k);
    if (b.textContent !== size) b.textContent = size;
    if (s.textContent !== small) s.textContent = small;
    box.classList.toggle("wait", !!k.estBusy);
    box.title = k.est && k.est.main_input ? t("≈{k} from your {ai} plan", { k: (St.pagesTok || St.pagesOf)((k.est.main_input || 0) + (k.est.main_output || 0) + (k.est.verify_input || 0)), ai: St.aiName() }) : "";
    const btn = $("#mk-go");
    if (btn) {
      const ok = canMake(k);
      btn.disabled = !ok;
      const label = k.starting ? `${SPIN()} ${k.fetching.size ? t("Getting files…") : k.waitingFor ? t("Waiting for lectures…") : t("Starting…")}`
        : k.parent ? `${I("refresh", "sm")} ${k.kind === "guide" ? t("Write it again") : t("Update")}` : `${I("plus", "sm")} ${t("Make")}`;
      if (btn.dataset.was !== label) { btn.innerHTML = label; btn.dataset.was = label; }
    }
  }

  // ---- Options: the rarer choices, every one the old dialogs had
  function moreHTML(k) {
    const courses = S.courses.filter((c) => c.code), kind = realKind(k), a = exam(k);
    const row = (label, html) => `<div class="mk-opt"><span class="t">${label}</span>${html}</div>`;
    const seg = (act, list, now) => `<div class="segmented">${list.map(([v, l]) => `<button type="button" class="${String(now) === String(v) ? "on" : ""}" data-act="${act}" data-v="${esc(v)}" aria-pressed="${String(now) === String(v)}">${esc(l)}</button>`).join("")}</div>`;
    const select = (mk, list, now) => `<select class="input" data-mk="${mk}">${list.map(([v, l]) => `<option value="${esc(v)}" ${String(now) === String(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    const sw = (mk, on, label) => `<label class="mk-opt mk-switch"><span class="t">${label}</span><input type="checkbox" class="switch" data-mk="${mk}" ${on ? "checked" : ""}></label>`;
    const out = [];
    // (an Update stays on the plan's course and kind: a short study guide is not made full)
    if (courses.length > 1 && !k.parent && !k.free) out.push(`<div class="mk-opt"><span class="t">${t("Course")}</span><select class="input" data-act="mk-course">${courses.map((c) => `<option value="${esc(c.id)}" ${c.id === k.cid ? "selected" : ""}>${esc(c.code)} · ${esc(c.display_name || "")}</option>`).join("")}</select></div>`);
    if (k.kind === "guide" && !k.parent) out.push(row(t("Length"), seg("mk-len", [["short", t("Short")], ["full", t("Full")]], k.len)));
    if (kind === "videos") {
      const mins = MINUTES.includes(k.minutes) ? MINUTES : [...MINUTES, k.minutes].sort((x, y) => x - y);     // (an older plan's own)
      out.push(row(t("At most"), select("minutes", mins.map((m) => [m, timeText(m)]), k.minutes)));
      out.push(row(t("Language of the videos"), select("lang", (St.yt ? St.yt.langOptions() : [["en", "English"]]), k.lang || (St.yt ? St.yt.lang() : "en"))));
      out.push(sw("own", k.own, esc(t("Also parts of my own lectures (Panopto recordings)"))));
      out.push(sw("practice", k.practice, esc(t("Extra practice: more worked examples of a topic"))));
      if (a) out.push(sw("extras", k.extras, t.html("Also topics {focus} doesn't ask for", { focus: a.name })));
    }
    if (kind === "videos" || kind === "prep") out.push(row(t("Extra topics to recap"), `<input class="input" data-mk="topics" maxlength="500" value="${esc(k.topics)}" placeholder="${esc(t("e.g. counting, combinations"))}">`));
    if (kind === "quiz") {
      out.push(row(t("Questions"), seg("mk-count", COUNTS.map((n) => [n, String(n)]), k.count)));
      const kinds = [["mixed", t("Mixed")], ["mc", t("Multiple choice")], ["short", t("Short answers")], ...(k.opts.quant ? [["problems", t("Worked problems")]] : [])];
      out.push(row(t("Kinds"), select("qtypes", kinds, k.qtypes)));
      const p = preset(k), weak = (k.opts.weak || {}).missed || 0;
      const from = [["", t("The weeks above")], ...(weak ? [["weak", t("My weak spots")]] : []), ...lectures(k).map((d) => [`day:${d.day_key}`, `${t("Week {n}", { n: d.week })} · ${d.label} · ${d.kind}`])];
      const now = p && p.mode === "weak" ? "weak" : p && p.mode === "lecture" ? `day:${p.day}` : "";
      if (from.length > 1 && !(p && p.mode === "stressed")) out.push(row(t("Questions from"), select("from", from, now)));
    }
    if (!St.isChatGPT()) out.push(row(t("Model"), select("model", [["sonnet", t("Sonnet (recommended)")], ["haiku", t("Haiku (lightest)")], ["opus", t("Opus (best, uses the most)")]], k.model)));
    if (St.effortField) {
      out.push(St.effortField("mk", "plan", k.parent ? k.effort : "", { attrs: 'data-mk="effort"', why: kind === "quiz" ? "" : undefined }));
      if (kind === "videos") out.push(St.effortField("mkv", "verify", k.parent ? k.verify : "", { attrs: 'data-mk="verify_effort"' }));
      k.effortShown = true;                  // (from here effort.js keeps the levels)
    }
    out.push(materialHTML(k));
    out.push(`<div class="mk-cost" id="mk-cost">${costHTML(k)}</div>`);
    return `<div class="mk-opts">${out.join("")}</div>`;
  }
  // the files and lectures it reads, to tick off one by one (a plan: only the course-wide ones, it reads its weeks whole)
  function materialHTML(k) {
    if (preset(k)) return "";
    const pk = St.picks, mode = pickMode(k);
    const sub = (f) => { const s = f.ready ? t.n(f.pages, "{n} page", "{n} pages") : k.fetching.has(f.id) ? t("downloading…") : f.downloaded ? t("not read yet") : t("not on this PC"); return pk ? pk.fileSub(f, s) : esc(s); };
    const item = (kind, id, on, ready, label, s) => `<label class="pk-item ${ready ? "" : "off"}"><input type="checkbox" class="check" data-act="mk-item" data-kind="${kind}" data-id="${esc(id)}" ${on ? "checked" : ""} ${ready ? "" : "disabled"}>
      ${I(kind === "file" ? "file-text" : "video", "sm")}<span class="grow">${esc(label)}</span><span class="dim sm">${s}</span></label>`;
    const weeks = mode === "plan" ? "" : picked(k).map((w) => `<div class="pk-week"><div class="pk-week-h">${t("Week {n}", { n: w.no })} <span class="dim">${esc(St.cap ? St.cap(w.topic || "", "ui") : w.topic || "")}</span></div>
      ${w.files.map((f) => item("file", f.id, k.files.has(f.id), usable(f), f.name, sub(f))).join("")}
      ${mode === "files" ? "" : w.days.filter((d) => d.mine || k.days.has(d.day_key)).map((d) => item("day", d.day_key, k.days.has(d.day_key), d.ready, `${d.label} · ${d.kind}`, d.ready ? t("transcribed") : d.silent ? t("no speech") : t("not transcribed"))).join("")}</div>`).join("");
    const gen = pk ? pk.groupHTML(k.opts, k.files, "mk-item", k.fetching) : "";
    return weeks || gen ? `<div class="mk-opt mk-mat"><span class="t">${t("Material")}</span><div class="pk-material">${weeks}${gen}</div></div>` : "";
  }
  // why the same weeks cost a different number of pages for each kind (r5: guide ≈51, cheatsheet ≈157, quiz ≈62, cards
  // ≈16 in the owner's run). The kinds read the same sources in different ways, so the numbers differ for a reason,
  // said here: the study guide and the video plan read a shortened copy (plans.gather: PACK_CHARS, at most 12,000
  // characters a lecture), a quiz the whole material once and a full guide and a cheatsheet the whole material
  // (studypack.gather) and then again in parts (studypack.estimate, cheatsheet.estimate), cards only the files
  // (cards.gather). The study guide's split is in its own note (effort.js).
  function readsText(k, e) {
    const kind = realKind(k);
    const split = kind === "prep" ? "" : ` · ${t("≈{r} read, ≈{w} written", { r: St.pagesOf((e.main_input || 0) + (e.verify_input || 0)), w: St.pagesOf(e.main_output || 0) })}`;
    const how = kind === "prep" ? t("A study guide reads a shortened copy of the lectures and files, once.")
      : kind === "videos" ? t("It reads a shortened copy of the lectures and files, then the captions of the videos it checks.")
      : kind === "quiz" ? t("A quiz reads the whole material once.")
      : kind === "pack" ? t("A full guide reads the whole material for its outline, then each chapter's parts again.")
      : kind === "sheet" ? t("A cheatsheet reads the whole material for its topics, then most of it again, part by part.")
      : kind === "cards" ? t("Cards read only the files, not the lectures.") : "";
    return `${split}${how ? `. ${how}` : ""}`;
  }
  function costHTML(k) {
    const e = k.est;
    if (!e || !aiOk(k)) return "";
    const tokens = (e.main_input || 0) + (e.main_output || 0) + (e.verify_input || 0);
    const cut = (e.files_cut || []).length && St.pack ? `<div class="dim sm">${I("info", "xs")} ${St.pack.cutNote(e.files_cut)}</div>` : "";
    return `<div class="dim sm">${esc(t("≈{k} from your {ai} plan", { k: St.pagesOf(tokens), ai: St.aiName() }))}${esc(readsText(k, e))}</div>${St.effortCostNote ? St.effortCostNote(e, scope(k)) : ""}${cut}
      ${St.docLangLine ? St.docLangLine(e, { quiz: k.kind === "quiz", cards: k.kind === "cards" }) : ""}`;
  }

  // ---- the app's estimate: a moment after the last change that can alter it; a late answer is left alone
  function estimate(k = K) {
    if (!k || !k.opts) return;
    const n = k.estN = (k.estN || 0) + 1;
    clearTimeout(k.estTimer);
    k.est = null; k.estBusy = false;
    paintFoot(k);
    const sc = scope(k), kind = realKind(k), rd = reads(k);
    const can = aiOk(k) && (kind === "videos" || kind === "prep" ? k.weeks.size > 0 : sc.weak || rd.files.length + rd.days.length > 0 || (sc.days || []).length > 0);
    if (!can) { if (isOpen(k) && !$("#mk-more").hidden) patch("mk-cost", costHTML(k)); return; }
    k.estBusy = true;
    const ask = kind === "quiz" ? () => call("quiz_estimate", k.cid, sc) : kind === "cards" ? () => call("cards_estimate", k.cid, sc) : () => call("plan_estimate", k.cid, sc);
    k.estTimer = setTimeout(async () => {
      const r = await Promise.resolve(ask()).catch(() => null);
      if (n !== k.estN) return;
      k.est = (r && r.ok && r.estimate) || null; k.estBusy = false;
      if (!isOpen(k)) return;
      paintFoot(k);
      if (!$("#mk-more").hidden) patch("mk-cost", costHTML(k));
    }, 300);
  }

  // ---- opening it
  // o: { cid, kind, len ("short", "full"), key, focus (or name), weeks, day (an exam the app doesn't know), topics, count,
  //      preset (a quiz's: {mode: "lecture", day}, {mode: "weak"}, {mode: "stressed", ids, days, items, picked}, {los, topics, key}) }
  // A kind by an older name is taken too: pack (a full study guide), prep or review (a short one), quick (videos)...
  const ALIAS = { pack: ["guide", "full"], prep: ["guide", "short"], review: ["guide", "short"], cheatsheet: ["sheet"], flashcards: ["cards"],
    video: ["videos"], quick: ["videos"], plan: ["videos"] };
  // o.update: a finished plan (plans.js's Update): opened with its course, kind, exam, weeks and topics; the rest of
  // its settings come in begin(), and Make makes a new version of it
  function fromPlan(p) {
    const sc = p.scope || {}, prep = sc.kind === "prep";
    return { cid: p.course_id, kind: prep ? "guide" : "videos", len: "short", key: sc.focus_key || "", focus: sc.focus || "",
      los: sc.los || [], weeks: sc.weeks || [], topics: sc.topics || "", update: p };       // (an old plan's deadline isn't its exam's day: left out)
  }
  // a window's state for o (not drawn yet); o.kind by an older name too
  function stateFor(o) {
    const courses = S.courses.filter((c) => c.code);
    const cid = o.cid || (S.view && S.view.courseId) || (courses[0] || {}).id;
    if (!cid) return null;
    const al = ALIAS[o.kind];
    if (al) o = { ...o, kind: al[0], len: o.len || al[1] || "" };
    if (!o.focus && o.name) o = { ...o, focus: o.name };
    if (+o.count > 0 && !COUNTS.includes(+o.count)) o = { ...o, count: COUNTS.reduce((x, y) => (Math.abs(y - o.count) < Math.abs(x - o.count) ? y : x)) };
    const m = recall();
    const p = o.preset && (o.preset.mode || o.preset.los) ? o.preset : null;
    const kind = p ? "quiz" : KIDS.includes(o.kind) ? o.kind : KIDS.includes(m.last[cid]) ? m.last[cid] : KIDS.includes(m.kind) ? m.kind : "quiz";
    const k = { n: ++seq, cid, kind, len: o.len || "short", opts: null, target: "weeks", typed: null, preset: p, los: [], loTopics: "",
      weeks: new Set(), files: new Set(), days: new Set(), fetching: new Set(), hard: o.hard || "", topics: o.topics || "",
      minutes: 180, lang: "", practice: false, extras: false, own: false,
      count: COUNTS.includes(+o.count) ? +o.count : COUNTS.includes(+(S.settings || {}).quiz_questions) ? +S.settings.quiz_questions : 10,
      qtypes: "mixed", model: "", modelPicked: false, est: null, starting: false, wait: false, more: false, from: o,
      parent: o.update || null, effort: "", verify: "", free: !!o.free };
    recallKind(k);
    return k;
  }
  // opened with no course (My study, Home, the search): the course of the next quiz or exam to start with, and the
  // window shows which course it makes for, changeable (k.free). Else the first course
  function nextCourse() {
    const courses = S.courses.filter((c) => c.code), has = (id) => courses.some((c) => c.id === id);
    const soon = (St.soonExams ? St.soonExams() : []).find((x) => x.c && has(x.c.id));
    if (soon) return soon.c.id;
    let best = null;
    courses.forEach((c) => {
      const d = (S.cd || {})[c.id], a = d && St.aheadOf ? St.aheadOf(d)[0] : null, day = a && a.on && a.on.date;
      if (day && (!best || day < best.day)) best = { id: c.id, day };
    });
    return best ? best.id : (courses[0] || {}).id;
  }
  async function open(o = {}) {
    if (o.update) o = fromPlan(o.update);
    if (!o.cid && !(S.view && S.view.courseId) && S.courses.filter((c) => c.code).length > 1) o = { ...o, cid: nextCourse(), free: true };
    const k = stateFor(o);
    if (!k) { toast(t("Sync your courses first."), "error"); return; }
    K = k;
    const cid = k.cid;
    modal(shellHTML(cid, k.free), { key: "make", fresh: true });
    $(".modal").classList.add("mk");
    const still = modalOpen();
    const cached = OPTS[cid];
    if (cached) begin(k, cached);
    const r = await fetchOpts(cid);
    if (!still() || K !== k) return;                   // closed meanwhile, or opened anew
    if (!r.ok) { if (!cached) { closeModal(); toast(r.error, "error"); } return; }
    if (!cached) begin(k, r);
    else if (JSON.stringify(cached) !== JSON.stringify(k.opts)) { k.opts = r; setWeeks(k, [...k.weeks]); fill(k); estimate(k); }
  }
  function begin(k, r, quiet = false) {
    k.opts = r;
    recallKind(k);                            // (the model: remembered, else the app's)
    const o = k.from, all = assessments(k), p = k.preset;
    const found = (o.key && all.find((a) => a.key === o.key)) || (o.focus && (all.find((a) => a.name === o.focus && a.ahead !== false) || all.find((a) => a.name === o.focus)));
    const asked = nums(o.weeks).filter((n) => weekOf(k, n));
    if (p) {
      k.target = "preset";
      if (p.los) { k.los = p.los; k.loTopics = p.topics || ""; }
      const e = p.los ? (p.key && all.find((a) => a.key === p.key)) || all.filter((a) => (a.weeks || []).length && (a.los || []).some((n) => p.los.includes(n))).sort((a, b) => a.weeks.length - b.weeks.length)[0] : null;
      const days = new Set(p.mode === "stressed" ? p.days || [] : p.mode === "lecture" ? [p.day] : []);
      const ws = e ? e.weeks : k.opts.weeks.filter((w) => w.days.some((d) => days.has(d.day_key))).map((w) => w.no);
      setWeeks(k, ws.length ? ws : [(latestReady(k) || {}).no]);
      if (p.los) { k.target = e ? e.key : "weeks"; if (e) setWeeks(k, e.weeks); k.preset = null; }
    } else if (found) {
      k.target = found.key;
      setWeeks(k, asked.length ? asked : (found.weeks || []).length ? found.weeks : [(latestReady(k) || {}).no]);
    } else if (o.focus) {                     // an exam the app doesn't know: kept as it was typed, with its day
      k.typed = { name: o.focus, key: o.key || "", weeks: asked, los: o.los || [], on: { date: o.day || "" } };
      k.target = "typed";
      setWeeks(k, asked.length ? asked : [(latestReady(k) || {}).no]);
    } else if (asked.length || k.parent) {      // (an Update for no exam: its weeks, never the next exam)
      k.target = "weeks"; setWeeks(k, asked.length ? asked : [(latestReady(k) || {}).no]);
    } else {
      const past = (a) => !!k.opts.weeks.find((w) => w.no === a.week && w.past);
      const next = all.find((a) => a.ahead !== false && !past(a) && (a.weeks || []).length);
      if (next) { k.target = next.key; setWeeks(k, next.weeks); } else { k.target = "weeks"; setWeeks(k, [(latestReady(k) || {}).no]); }
    }
    if (k.parent) planSettings(k);
    if (quiet) return;                        // (started from the chat: no window to draw)
    if (St.qv) St.qv.weeks(k.cid);          // (which weeks have quick videos: known by the time Make is pressed)
    // picks.js: a class list let in is ticked; a file that came in is ticked
    if (St.picks) St.picks.live({ state: () => (isOpen(k) ? k : null), open: () => isOpen(k), refetch: () => fetchOpts(k.cid), tie: () => tieKey(k),
      redraw: () => { fill(k); estimate(k); } });
    fill(k);
    estimate(k);
  }
  // an Update: the rest of the plan's settings, as the old update dialog had them (its deadline is not asked for)
  function planSettings(k) {
    const sc = k.parent.scope || {};
    if (+sc.minutes > 0) k.minutes = +sc.minutes;
    k.lang = ["en", "tr", "both"].includes(sc.video_lang) ? sc.video_lang : sc.allow_tr ? "both" : k.lang;
    k.extras = !!sc.extras; k.practice = !!sc.extra_practice; k.own = !!sc.own_lectures;
    k.topics = sc.topics || ""; k.hard = sc.difficulties || "";
    if (MODELS.includes(sc.model)) k.model = sc.model;
    // a ChatGPT plan from before reasoning levels: its Quick / Standard / Thorough, as plans.levels() reads it
    const legacy = { haiku: "low", sonnet: "medium", opus: "high" }[sc.model];
    k.effort = sc.effort || (legacy && St.isChatGPT() ? legacy : ""); k.verify = sc.verify_effort || "";
    k.parentTarget = k.target;
    setWeeks(k, [...k.weeks]);                // (its course-wide files: setWeeks)
  }

  // ---- making it
  async function make(k = K) {
    if (!k || !canMake(k)) return;
    if (!aiOk(k) && k.kind === "videos") {            // no AI: Quick videos are the result
      closeModal();
      const a = exam(k);
      St.qv.open(k.cid, { weeks: nums([...k.weeks]), focus: a ? a.name : "", key: a ? a.key || "" : "", day: a && a.on ? a.on.date || "" : "" });
      return;
    }
    k.starting = true;
    // (an Update's settings are the plan's, not the next new one's; the chat's are that request's)
    if (!k.parent && !k.quiet) remember(k);
    const files = missingFiles(k), days = k.wait ? todoDays(k) : [];
    if (files.length) {
      const r = await call("materials_download", files);
      if (!r.ok) { k.starting = false; if (!k.quiet) toast(r.error || t("Download failed"), "error"); if (isOpen(k)) fill(k); return { ok: false, error: r.error || t("Download failed") }; }
      files.forEach((id) => k.fetching.add(id));
    }
    if (days.length && St.picks) { await St.picks.transcribe(days); k.waitingFor = new Set(days); }
    if (isOpen(k)) fill(k);
    if (files.length || days.length) await gather(k);
    if (halted(k)) { jobs.delete(k); k.starting = false; return { ok: false, stopped: true }; }
    return start(k);
  }
  const halted = (k) => !!(k.halt && k.halt());   // (the chat's line: Stop or Change pressed while it got ready)
  // what a state makes, as the chat's line says it: "Video plan · Quiz 3 · weeks 3, 9, 10 · up to 60 min"
  function values(k) {
    const a = exam(k), kind = realKind(k), weeks = nums([...k.weeks]);
    const guess = !!(a && a.weeks_from === "guessed" && guessed(k, a)) || (!a && !nums(k.from.weeks).length);
    return { cid: k.cid, kind: k.kind, len: k.kind === "guide" ? k.len : "", real: kind, focus: a ? a.name : "", key: a ? a.key || "" : "",
      day: a && a.on ? a.on.date || "" : "", weeks, guessed: guess, topics: k.topics || "", hard: k.hard || "",
      ...(kind === "videos" ? { minutes: k.minutes, own: !!k.own } : {}), ...(kind === "quiz" ? { count: k.count } : {}) };
  }
  // the chat's clear request (chatactions.js): made at once from o, as the window would make it with those values and
  // the student's saved choices, with no window. { ok, plan, values } or { ok: false, need: "ai" | "big", error }
  async function startNow(o = {}) {
    const k = stateFor({ ...o });
    if (!k) return { ok: false, error: t("Sync your courses first.") };
    k.quiet = true; k.halt = typeof o.halt === "function" ? o.halt : null;
    const r = await fetchOpts(k.cid);
    if (halted(k)) return { ok: false, stopped: true };
    if (!r || !r.ok) return { ok: false, error: (r && r.error) || t("Something went wrong") };
    begin(k, r, true);
    const ai = (k.opts && k.opts.ai) || S.system.ai || {};
    if (!ai.available) return { ok: false, need: "ai", values: values(k) };
    if (ai.can_plans === false) return { ok: false, need: "big", values: values(k) };
    if (!canMake(k)) return { ok: false, error: t("Nothing to make it from in these weeks yet."), values: values(k) };
    jobs.add(k);
    const v = values(k), res = (await make(k)) || { ok: false, error: t("Something went wrong") };
    return { ...res, values: v };
  }
  // wait for the files (their "material" events) and the lectures (asked again every so often), then read the
  // options again: what came in is ticked
  function gather(k) {
    return new Promise((resolve) => {
      const t0 = Date.now();
      const done = async () => {
        clearInterval(k.poll); k.gathered = null;
        const r = await fetchOpts(k.cid);
        if (r && r.ok) { k.opts = r; const keep = { files: new Set(k.files), days: new Set(k.days) }; setWeeks(k, [...k.weeks]); keep.files.forEach((id) => k.files.add(id)); keep.days.forEach((id) => k.days.add(id)); }
        k.fetching.clear(); k.waitingFor = null;
        resolve();
      };
      k.gathered = () => { if (!k.fetching.size && !(k.waitingFor && k.waitingFor.size)) done(); };
      k.poll = setInterval(async () => {
        if (halted(k) || Date.now() - t0 > (k.waitingFor ? LECTURES_MS : FILES_MS)) { done(); return; }   // (it starts with what is there)
        if (Date.now() - t0 > FILES_MS) k.fetching.clear();
        if (k.waitingFor && k.waitingFor.size) {
          const r = await fetchOpts(k.cid);
          const todo = new Set(r && r.ok ? r.weeks.flatMap((w) => w.todo_days || []) : [...k.waitingFor]);
          [...k.waitingFor].forEach((d) => { if (!todo.has(d)) k.waitingFor.delete(d); });
        }
        if (k.gathered) k.gathered();
      }, k.waitingFor ? POLL_MS : 2000);
      k.gathered();
    });
  }
  const onMaterial = St.onEvents.material;
  St.onEvents.material = (e) => {
    if (onMaterial) onMaterial(e);
    for (const k of jobs) {
      if (!k.fetching.has(e.id) || !["done", "error"].includes(e.state)) continue;
      k.fetching.delete(e.id);
      if (isOpen(k)) fill(k);
      if (k.gathered) k.gathered();
    }
  };
  const jobs = new Set();                    // windows whose Make is getting files or waiting for lectures
  async function start(k) {
    jobs.delete(k);
    const kind = realKind(k), sc = scope(k), here = isOpen(k);
    // an Update: a new version of the plan (api.plan_update, its parent_id), not a plan of its own
    const r = k.parent ? await call("plan_update", k.parent.id, sc)
      : await call(kind === "quiz" ? "quiz_create" : kind === "cards" ? "cards_make" : "plan_create", k.cid, sc);
    k.starting = false;
    if (!r.ok) { if (!k.quiet) toast(r.error, "error"); if (isOpen(k)) fill(k); return r; }
    // (opened from a chat's started line, Change: the line follows the new one)
    if (typeof k.from.after === "function") { try { k.from.after(r, values(k)); } catch (e) { /* the chat's line only */ } }
    if (k.quiet) {                            // (the chat's: its line shows it; nothing opens)
      if (r.plan && !["quiz", "cards"].includes(kind)) S.plans = [r.plan, ...(S.plans || []).filter((p) => p.id !== r.plan.id)];
      if (["quiz", "cards"].includes(kind) && St.practice && St.practice.load) St.practice.load(k.cid);
      return r;
    }
    const name = NAMES()[k.kind];
    if (isOpen(k)) closeModal();
    const shown = here && isOpen(k) === false && !$("#overlay .modal");          // (no other window opened meanwhile)
    // one rule for all (5.0): what was made opens where it is shown being made, and stays there once done: videos, a
    // guide and a cheatsheet their own page; a quiz and cards, which have none, the course's Study tab with their row
    // (the quiz's, the Flashcards card) in view. Another window opened meanwhile: a toast with Open instead
    if (kind === "cards") {
      if (St.practice && St.practice.load) St.practice.load(k.cid);
      if (shown) go({ name: "course", courseId: k.cid, tab: "practice", show: "cards" });
      else toast(t("{kind} started", { kind: name }), "success", { label: t("Open"), act: "pr-open", data: { cid: k.cid, show: "cards" } });
      return r;
    }
    if (kind === "quiz") {                    // its row at once; a quiz on the ticked moments clears their ticks
      if (St.practice && St.practice.quizStarted) St.practice.quizStarted(k.cid, r.plan, !!(sc.stressed_ids || []).length, shown);
      else if (shown) go({ name: "course", courseId: k.cid, tab: "practice", show: r.plan && r.plan.id });
      if (!shown) toast(t("{kind} started", { kind: name }), "success", { label: t("Open"), act: "go", data: { view: "course", id: k.cid, tab: "practice" } });
      return r;
    }
    S.plans = [r.plan, ...(S.plans || []).filter((p) => p.id !== r.plan.id)];
    S.planCache[r.plan.id] = { ...r.plan, stages_done: [], concepts: [], chapters: [] };
    if (!shown) { toast(t("{kind} started", { kind: name }), "success", { label: t("Open"), act: "plan-open", data: { id: r.plan.id } }); return r; }
    // its own page, saying it is being made (Quick videos don't open over it: the owner's choice, 14 Dec)
    S.planTab = "watch";
    go({ name: "plan", planId: r.plan.id });
    return r;
  }

  // ---- the window's controls
  function choose(k, fn, again = true) {
    if (!k || !k.opts || k.starting) return;
    fn();
    fill(k);
    if (again) estimate(k);
  }
  function setTarget(k, v) {
    if (v === "preset" && !k.preset) return;
    if (v === "preset" && k.kind !== "quiz") return;
    k.target = v;
    if (v === "preset") return;
    const a = exam(k);
    if (a) setWeeks(k, (a.weeks || []).length ? a.weeks : [...k.weeks]);
    else setWeeks(k, [...k.weeks].length ? [...k.weeks] : [(latestReady(k) || {}).no]);
  }
  Object.assign(A, {
    "make": (el) => { const d = (el && el.dataset) || {}; open({ cid: d.id || d.cid, kind: d.kind, len: d.len, key: d.key, focus: d.focus || d.name, day: d.day, topics: d.topics,
      weeks: d.weeks ? d.weeks.split(",").map(Number).filter(Boolean) : null, count: d.count }); },
    "mk-kind": (el) => choose(K, () => {
      if (K.parent) return;                   // (an Update stays the plan's kind)
      const was = K.kind;
      K.kind = el.dataset.kind;
      if (was !== K.kind) recallKind(K);
      if (K.target === "preset" && K.kind !== "quiz") K.target = "weeks";      // (a quiz's own start: the weeks it had)
      if (K.kind === "quiz" && K.preset && K.from.preset) K.target = "preset";
    }),
    "mk-for": (el) => choose(K, () => setTarget(K, el.dataset.v)),
    // the exams still ahead past the next two: a menu, so the row doesn't grow
    "mk-others": (el) => {
      const k = K; if (!k || !k.opts || k.starting || !St.menu) return;
      St.menu(el, others(k).map((a) => ({ id: a.key, icon: "cap", label: a.name, desc: weeksText(a.weeks) || (a.on && a.on.date ? t.date(a.on.date) : ""),
        run: () => { if (K === k && isOpen(k)) choose(k, () => setTarget(k, a.key)); } })));
    },
    "mk-week": (el) => choose(K, () => {
      if (preset(K)) return;
      const no = +el.dataset.no, w = new Set(K.weeks);
      if (w.has(no)) w.delete(no); else w.add(no);
      setWeeks(K, [...w]);
    }),
    "mk-wait": () => choose(K, () => { K.wait = !K.wait; }, false),
    "mk-len": (el) => choose(K, () => { if (!K.parent) K.len = el.dataset.v === "full" ? "full" : "short"; }),
    "mk-count": (el) => choose(K, () => { K.count = +el.dataset.v || 10; }),
    "mk-item": (el) => choose(K, () => {
      const set = el.dataset.kind === "day" ? K.days : K.files;
      if (el.checked) set.add(el.dataset.id); else set.delete(el.dataset.id);
    }),
    "mk-more": (el) => {
      const box = $("#mk-more"); if (!box || !K || !K.opts) return;
      box.hidden = !box.hidden;
      el.setAttribute("aria-expanded", String(!box.hidden));
      el.classList.toggle("on", !box.hidden);
      if (!box.hidden) { patch("mk-more", moreHTML(K)); box.scrollIntoView({ block: "nearest" }); }
    },
    "mk-course": (el) => { if (K && el.value !== K.cid) { const o = { ...K.from, cid: el.value, kind: K.kind, len: K.len, key: "", focus: "", weeks: null, preset: null, free: K.free }; open(o); } },
    "mk-go": () => { if (K && !K.starting) { jobs.add(K); make(K); } },
  });
  St.inputActs = (St.inputActs || []).concat(["mk-item"]);       // its ticks: app.js passes their clicks on
  const onInput = (e) => {
    const el = e.target, k = K;
    if (!k || !el.closest || !el.closest(".modal.mk") || !el.dataset || !el.dataset.mk) return;
    const f = el.dataset.mk;
    if (f === "hard" || f === "topics") { k[f] = el.value; return; }       // (typing: nothing to estimate again)
    if (e.type !== "change") return;
    if (f === "from") {
      const v = el.value;
      k.preset = v === "weak" ? { mode: "weak" } : v.startsWith("day:") ? { mode: "lecture", day: v.slice(4) } : k.from.preset && k.from.preset.mode === "stressed" ? k.from.preset : null;
      k.target = v ? "preset" : k.target === "preset" ? "weeks" : k.target;
    } else if (f === "minutes") k.minutes = +el.value || 180;
    else if (["practice", "extras", "own"].includes(f)) { k[f] = el.checked; if (f === "own") k.ownPicked = true; }
    else if (["effort", "verify_effort"].includes(f)) { /* effort.js keeps the pick (St.effortPick) */ }
    else { k[f] = el.value; if (f === "model") k.modelPicked = true; }
    fill(k);
    if (!["practice", "extras", "own", "lang", "minutes"].includes(f)) estimate(k);
  };
  document.addEventListener("input", onInput);
  document.addEventListener("change", onInput);
  // the kinds are one radio group: the arrow keys move along it
  document.addEventListener("keydown", (e) => {
    const b = e.target && e.target.closest && e.target.closest(".modal.mk .kind");
    if (!b || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    const i = KIDS.indexOf(b.dataset.kind), n = KIDS[(i + (e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : KIDS.length - 1)) % KIDS.length];
    A["mk-kind"]({ dataset: { kind: n } });
    const to = $(`.modal.mk .kind[data-kind="${n}"]`); if (to) to.focus();
  });

  // ---- every button that makes something opens it, a plan's Update too (plans.js)
  const listOf = (s) => (s ? String(s).split(",").map(Number).filter(Boolean) : null);
  Object.assign(A, {
    "plan-new": (el) => { const d = (el && el.dataset) || {}; return open({ cid: d.id, kind: d.kind === "prep" ? "guide" : "videos", len: d.kind === "prep" ? "short" : "", focus: d.focus, key: d.key, day: d.day, topics: d.topics, weeks: listOf(d.weeks) }); },
    "pack-new": (el) => { const d = (el && el.dataset) || {}; return open({ cid: d.id, kind: d.kind === "sheet" ? "sheet" : "guide", len: "full", weeks: listOf(d.weeks) }); },
    "qz-new": (el) => open({ cid: el && el.dataset.cid, kind: "quiz" }),
    "fc-make": (el) => open({ cid: el && el.dataset.cid, kind: "cards" }),
  });
  if (St.practice) {
    // a quiz's starts as the Practice tab, a week card, a lecture and the Exam room ask for them
    St.practice.quizDialog = (cid, p) => {
      const pre = p || {};
      if (pre.mode === "weeks") return open({ cid, kind: "quiz", weeks: pre.weeks || null });
      if (pre.mode === "next") return open({ cid, kind: "quiz", key: pre.key || "" });
      return open({ cid, kind: "quiz", preset: pre.mode || pre.los ? pre : null });
    };
  }
  // what the command box (Ctrl+K) can offer, with the names the old dialogs had
  const features = () => [
    { kind: "videos", label: t("Make videos"), words: ["video study plan", "study plan", "youtube", "video plan"] },
    { kind: "guide", len: "short", label: t("Make a study guide"), words: ["review sheet", "exam review sheet", "study guide"] },
    { kind: "guide", len: "full", label: t("Make a full study guide"), words: ["study pack"] },
    { kind: "sheet", label: t("Make a cheatsheet"), words: ["cheatsheet", "formula sheet"] },
    { kind: "quiz", label: t("Make a quiz"), words: ["practice quiz", "new quiz"] },
    { kind: "cards", label: t("Make cards"), words: ["flashcards", "cards from files"] },
  ].map((f) => ({ ...f, icon: ICONS[f.kind], run: (cid) => open({ cid, kind: f.kind, len: f.len }) }));
  St.make = { open, startNow, isOpen: () => isOpen(), state: () => K, scope: () => (K && K.opts ? scope(K) : null), features, kinds: KIDS, names: NAMES };
  // the empty chat's "Or make" row (chatauto.js) names its course as course_id
  St.openMake = (o = {}) => open({ ...o, cid: o.cid || o.course_id });

  // ------------------------------------------------------------------ browser preview (mock)
  // (the course's made-up details, once the page has them, give its weeks and exams: Make opens on the quiz and weeks
  // the course page and Home name)
  const fromDetail = (d) => d.weeks.filter((w) => !w.exam).map((w) => ({ no: w.no, start: w.start, current: w.current, past: w.past,
    topic: (t.lang && t.lang() === "tr" ? w.topic_tr : w.topic_en) || w.topic_en || "",
    files: (w.units || []).flatMap((u) => u.materials || []).filter((m) => !m.gone).map((m) => ({ id: m.id, name: m.file_name || m.title, pages: m.pages || 0, ext: m.ext, ready: !!m.downloaded && m.pages > 0, downloaded: !!m.downloaded })),
    days: (w.days || []).map((dd) => ({ day_key: dd.day_key, date: dd.date, label: dd.label, kind: dd.kind_label, ready: !!dd.any_done, mine: dd.mine !== false, silent: !!dd.no_sound && !dd.transcribed })) }));
  St.mocks.create_options = (cid) => {
    const base = St.mocks.pack_options ? St.mocks.pack_options(cid) : { ok: true, course: { id: cid }, weeks: [] };
    const detail = (S.cd || {})[cid];
    const got = (f) => (f.downloaded || ((S.mat || {})[f.id] || {}).state !== "done" ? f : { ...f, downloaded: true, ready: true, pages: f.pages || 12 });   // (one downloaded here)
    // (weeks 3-6 as the study pack's made-up options have them; the course's other weeks from its details)
    const have = new Set(base.weeks.map((w) => w.no));
    const all = detail && (detail.weeks || []).length ? [...base.weeks, ...fromDetail(detail).filter((w) => !have.has(w.no))].sort((a, b) => a.no - b.no) : base.weeks;
    const weeks = all.map((w) => ({ ...w, files: w.files.map(got) }))
      .map((w) => ({ ...w, missing: w.files.filter((f) => !f.downloaded).map((f) => f.id), todo_days: w.days.filter((d) => !d.ready && d.mine && !d.silent).map((d) => d.day_key) }));
    const soon = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
    // MATH 240's next quiz as the course page, Home and the chat have it (course.js, chatauto.js), then the midterm
    const known = (detail && detail.assessments) || [];
    const own = [{ key: "quiz:3", kind: "quiz", no: 3, name: "Quiz 3", week: 10, los: [5, 6], weeks: [3, 4], weeks_from: "announced", covers: [3, 4], ahead: true, on: { date: soon(4) } },
      { key: "midterm:0", kind: "midterm", no: 0, name: "Midterm", week: 8, los: [], weeks: [3, 4, 5, 6], ahead: true, on: { date: soon(18) } }];
    return { ...base, weeks, general: base.general || [], model: "sonnet", ai: { available: true }, quant: true, weak: { missed: 3, attempts: 2, quizzes: 1, los: [3], topics: ["Bayes"] },
      assessments: [...known, ...own.filter((a) => !known.some((k) => k.key === a.key))] };
  };
  if (!St.mocks.quiz_estimate) St.mocks.quiz_estimate = () => ({ ok: true, estimate: { main_input: 21000, main_output: 6000, minutes: t("about {a}–{b} minutes", { a: 1, b: 2 }) } });
  if (!St.mocks.cards_estimate) St.mocks.cards_estimate = () => ({ ok: true, estimate: { main_input: 18000, main_output: 5000, requests: 2, cards: 40, pages: 60, minutes: t("about {a}–{b} minutes", { a: 1, b: 3 }) } });
  if (!St.mocks.quiz_create) St.mocks.quiz_create = (cid, sc) => ({ ok: true, plan: { id: "qz-new", course_id: cid, status: "queued", scope: sc } });
  if (!St.mocks.cards_make) St.mocks.cards_make = () => ({ ok: true });
  // what Make starts: its own kind, course and weeks, being made (plans.js's made-up plan is a finished one)
  const started = {};
  const baseCreate = St.mocks.plan_create, baseGet = St.mocks.plan_get;
  St.mocks.plan_create = (cid, sc) => {
    if (!sc || !sc.kind) return baseCreate(cid, sc);
    const p = { id: `mk-${Object.keys(started).length + 1}`, course_id: cid, title: "", status: "running", stage: "gather", progress: 0.06, message: t("Working…"), error: "",
      parent_id: "", created_at: new Date().toISOString(), scope: sc, stages_done: [], concepts: [], chapters: [] };
    started[p.id] = p;
    return { ok: true, plan: p };
  };
  St.mocks.plan_get = (id) => (started[id] ? { ok: true, plan: started[id] } : baseGet(id));
})();
