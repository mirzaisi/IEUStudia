/* IEUStudia: Home (5.0, as the approved preview has it). The next quiz or exam on its course's cover, with the days
 * left, each part with its own count (never one number for all) and Get ready; beside it Carry on (what you started:
 * lectures waiting, cards due, what you made, your last chat); Coming up as date tiles in the courses' colours; New this
 * week (up to 8 new things, with "Sum up", the weekly digest's own summary); then the courses. A problem (no
 * connection, a sync that failed, a service that changed) shows above them. The week's things come from the weekly
 * digest (digest.py: built on this PC, no AI); the whole digest is still one click away (See the week). Wide windows
 * put New this week in a column on the right. Plugs into app.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, renderView, A } = St;
  const CARRY_MAX = 3, CARRY_FINALS = 1, COMING_MAX = 4, WEEK_MAX = 8;
  const H = S.home = { data: null, summary: null, sum: false, key: "", seq: 0, room: null, roomFor: "", made: null, chats: null };
  const pad2 = (n) => String(n).padStart(2, "0");
  const isoOf = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
  const todayISO = () => isoOf(new Date());
  const daysTo = (iso) => Math.round((new Date(String(iso).slice(0, 10) + "T00:00:00") - new Date(todayISO() + "T00:00:00")) / 864e5);
  const dmw = (iso) => (iso ? t.date(String(iso).slice(0, 10), "dmw") : "");
  const cap = (s) => (s ? s.charAt(0).toLocaleUpperCase(t.lang() === "tr" ? "tr" : "en") + s.slice(1) : "");
  const Cv = () => window.Covers;
  const tone = (c) => (Cv() && c ? Cv().tone(c) : c && St.hue ? ` style="--h:${St.hue(c)}"` : "");
  const twin = (c) => S.courses.filter((x) => x.code === c.code).length > 1;
  const codeOf = (c) => (c ? esc(c.code) + (twin(c) && c.section ? ` · ${esc(c.section)}` : "") : "");
  const byCode = (code) => S.courses.find((c) => c.code === code);
  const dots = (parts) => `<span class="h5-dots">${parts.filter(Boolean).map((p) => `<span>${p}</span>`).join("")}</span>`;      // ("·" between them: CSS)
  const head = (title, right = "") => `<div class="section-title h-head"><h2>${title}</h2><span class="spacer"></span>${right}</div>`;

  // ------------------------------------------------------------------ data: this week's digest (offset 0), what was made, the chats
  async function load(more = true) {
    const n = ++H.seq;
    if (more) loadMore();
    const r = await call("digest", 0);
    if (n !== H.seq) return;
    if (!r.ok) return;                         // (Home still shows the courses; the next visit asks again)
    H.data = r.digest;
    H.summary = r.summary && r.summary.text ? r.summary : H.summary;
    if (S.view.name === "home") renderView();
  }
  // Carry on's things (My study's list and the chats): asked again on every visit and when something was made
  async function loadMore() {
    const [m, c] = await Promise.all([call("study_list"), call("chat_list")]);
    if (m.ok) H.made = m.items || [];
    if (c.ok) H.chats = c.chats || [];
    if (S.view.name === "home") renderView();
  }
  // the hero exam's page data (examroom.py: its lectures, what was made, its quizzes): a heavy read, so kept for that
  // exam until something of it changes (H.roomFor = "": a plan made or stopped, a quiz try, a lecture of its course
  // transcribed, one of its files in)
  function loadRoom(x) {
    const k = `${x.c.id}|${x.key || x.e.name}`;
    if (H.roomFor === k) return;
    H.roomFor = k;
    call("exam_room", x.c.id, x.key || x.e.name).then((r) => {
      if (H.roomFor !== k) return;
      H.room = r.ok ? { k, ...r.room } : { k, failed: true };
      if (S.view.name === "home") renderView();
    });
  }
  // asked again when what the week holds may have changed: a lecture transcribed, new files or announcements
  const summaryKey = () => S.courses.map((c) => [c.id, (c.counts || {}).done || 0, (c.counts || {}).new || 0, ((c.content || {}).materials_new) || 0, ((c.content || {}).announcements_new) || 0].join(":")).join("|");
  let again = 0;
  // (what was made and the chats don't change with it; the exam's parts only when its own course changed)
  function newKey(k) {
    const cid = H.room && H.room.k ? H.room.k.split("|")[0] : "", of = (key) => String(key).split("|").find((s) => s.startsWith(`${cid}:`)) || "";
    if (cid && of(H.key) !== of(k)) H.roomFor = "";
    H.key = k;
  }
  function maybeReload() {
    const k = summaryKey();
    if (k === H.key) return;
    newKey(k); clearTimeout(again); again = setTimeout(() => { if (S.view.name === "home") load(false); }, 600);
  }

  // ------------------------------------------------------------------ the next quiz or exam, on its course's cover
  // the weeks an exam covers, in the course page's words (course.js): "week 3, weeks 9–10", "a guess" when nothing
  // said them (quizzes.assessments); without course.js "weeks 3, 9, 10"
  function weeksText(x) {
    if (!x.weeks.length) return "";
    if (St.coverText) return St.coverText({ weeks: x.weeks, weeks_from: x.guessed ? "guessed" : "" });
    const w = t.n(x.weeks.length, "week {list}", "weeks {list}", { list: x.weeks.join(", ") });
    return x.guessed ? t("{weeks}, our guess", { weeks: w }) : w;
  }
  const soon = () => (St.soonExams ? St.soonExams() : []);
  function countHTML(x) {
    const n = x.r.date ? daysTo(x.r.date) : null;
    if (n === 0) return `<span class="h5-count word"><b>${t("Today")}</b></span>`;
    if (n != null && n > 0) return `<span class="h5-count"><b>${n}</b><small>${esc(t.n(n, "day left", "days left"))}</small></span>`;
    return x.r.rel ? `<span class="h5-count word"><b>${esc(cap(x.r.rel))}</b></span>` : "";
  }
  // each part with its own count: [icon, name, value, 0..1 or null (no bar)]. vp: the exam's video plan with its
  // watched marks, where the page has it (examroom.js): then the videos say how many are watched
  const busy = (s) => ["running", "queued"].includes(s);
  const LECTURES = () => t.c("home", "Lectures");
  // the exam's weeks that what was made covers: a guide of weeks 5–6 is not a guide for a final of weeks 1–16. Each
  // made thing counts for its own weeks only (one made for the exam with no weeks of its own: all of them)
  // {got: the weeks covered, of: all its weeks, f: 0..1}
  const nums = (ws) => [...new Set((ws || []).map(Number).filter((n) => n > 0))].sort((a, b) => a - b);
  function covered(room, xs) {
    const of = nums(room.assessment.weeks), want = new Set(of), got = new Set();
    xs.forEach((p) => { const ws = nums(p.weeks); (ws.length ? ws : of).forEach((n) => { if (want.has(n)) got.add(n); }); });
    return { got: [...got].sort((a, b) => a - b), of, f: of.length ? got.size / of.length : xs.length ? 1 : 0 };
  }
  // the meter's value is short ("2 / 16", and "weeks" after it where the meter is wide enough: a long one squeezed
  // the meter's name away); its title says which ones, plainly ("weeks 5–6 of 1–16")
  const runs = (ws) => { const out = []; nums(ws).forEach((n) => { const r = out[out.length - 1]; if (r && n === r[1] + 1) r[1] = n; else out.push([n, n]); }); return out.map(([a, b]) => (a === b ? `${a}` : `${a}–${b}`)).join(", "); };
  const partOf = (c) => [`${c.got.length} / ${c.of.length}`,
    t("{weeks} of {all}", { weeks: St.pack ? St.pack.weekSpan(c.got) : runs(c.got), all: runs(c.of) }), t.c("meter", "weeks")];
  // one meter: [icon, name, value, bar 0..1 or null, title, the value's unit (shown when there is room: home5.css)]
  const meterHTML = ([icon, name, val, f, title, unit]) => `<div class="h5-meter"${title ? ` title="${esc(title)}"` : ""}>${I(icon, "sm")}<span>${esc(name)}</span><b>${esc(val)}${unit ? `<small class="u"> ${esc(unit)}</small>` : ""}</b><span class="bar${f == null ? " none" : ""}"><i style="width:${Math.round(100 * (f || 0))}%"></i></span></div>`;
  function parts(room, vp) {
    if (!room || room.failed) return [["video", LECTURES(), "", null], ["youtube", t("Videos"), "", null], ["book", t("Study guide"), "", null], ["list-checks", t("Quiz"), "", null]];
    const m = room.material, of = (kinds) => room.condensed.filter((p) => kinds.includes(p.kind || "videos"));
    const state = (p) => (!p ? t("not made") : p.status === "done" ? t.c("plan", "ready") : busy(p.status) ? t("being made") : t.c("plan", p.status === "error" ? "error" : "paused"));
    // a guide or the videos: ready only for the weeks they cover (the finished ones'); part of them says which, its
    // bar that part; none finished: the state of the newest
    const made = (kinds, share) => {
      const xs = of(kinds), done = xs.filter((p) => p.status === "done"), c = covered(room, done);
      if (!done.length) return [state(xs[0]), null];
      if (c.f >= 1) return [share ? share[0] : t.c("plan", "ready"), share ? share[1] : 1];
      const [val, full, unit] = partOf(c);
      return c.got.length ? [val, c.f * (share ? share[1] : 1), full, unit] : [t("not made"), null];
    };
    const q = room.practice.quizzes[0];
    const quiz = !q ? [t("not made"), null] : q.status !== "done" ? [busy(q.status) ? t("being made") : t.c("plan", "paused"), null]
      : q.best ? [`${t.num(q.best.score, q.best.score % 1 ? 1 : 0)} / ${q.best.total}`, q.best.score / (q.best.total || 1)] : [t("not taken"), 0];
    // (its score stays its score; a quiz of some of the exam's weeks says which in its title)
    const qc = q && q.status === "done" ? covered(room, [q]) : null;
    if (qc && qc.f < 1 && qc.got.length) quiz.push(partOf(qc)[1]);
    const seen = vp && vp.items.length ? vp.items.filter(vp.seen).length : -1;
    const vids = made(["videos"], seen >= 0 ? [`${seen} / ${vp.items.length}`, seen / vp.items.length] : null), guide = made(["prep", "pack"]);
    return [["video", LECTURES(), m.lectures ? `${m.transcribed} / ${m.lectures}` : "–", m.lectures ? m.transcribed / m.lectures : null],
      ["youtube", t("Videos"), ...vids], ["book", t("Study guide"), ...guide], ["list-checks", t("Quiz"), ...quiz]];
  }
  // the one next step, from what is still missing or not made: {k, n (lectures, files), left (minutes of videos), q}
  function stepOf(room, vp) {
    if (!room || room.failed) return null;
    // (made: for all of its weeks, being made or not; a guide of two weeks of a final's sixteen is not the guide)
    const m = room.material, made = (kinds) => covered(room, room.condensed.filter((p) => kinds.includes(p.kind || "videos"))).f >= 1;
    if (m.todo.length) return { k: "transcribe", n: m.todo.length };
    if (m.missing.length) return { k: "download", n: m.missing.length };
    if (!made(["videos"])) return { k: "videos" };
    const rest = vp ? vp.items.filter((it) => !vp.seen(it)) : [];
    if (rest.length) return { k: "finish", left: Math.round(rest.reduce((n, it) => n + (+it.minutes || 0), 0)), it: rest[0] };
    if (!made(["prep", "pack"])) return { k: "guide" };
    const q = room.practice.quizzes[0];
    if (!q) return { k: "quiz" };
    return q.status === "done" && !q.tries ? { k: "take", q } : null;
  }
  const mins = (m) => { const h = Math.floor(m / 60); return !h ? t("{m} min", { m }) : m % 60 ? t("{h} h {m} min", { h, m: m % 60 }) : t("{h} h", { h }); };
  function stepText(s) {
    if (!s) return "";
    return { transcribe: () => t.n(s.n, "transcribe {n} lecture", "transcribe {n} lectures"), download: () => t.n(s.n, "download {n} file", "download {n} files"),
      videos: () => t("make the videos"), finish: () => (s.left ? t("finish the videos, {time}", { time: mins(s.left) }) : t("finish the videos")),
      guide: () => t("make the study guide"), quiz: () => t("make a quiz"), take: () => t("take the quiz") }[s.k]();
  }
  St.examParts = { parts, stepOf, stepText, cap, meterHTML };       // (the exam's page draws the same parts: examroom.js)
  // (5.3) the lectures queued since what Home shows was read: in the queue, or just sent from one of its Transcribe
  // buttons (H.sent, until the queue's next word: it may come after the answer). Not to transcribe any more, so a
  // Transcribe doesn't come back, and then say they are transcribed, before its exam's room is read again
  const queuedNow = () => new Set([...(S.queue || []).map((j) => j.day), ...(H.sent || [])]);
  St.homeQueued = queuedNow;            // (finals.js: Today's plan)
  function fresh(room) {
    if (!room || room.failed) return room;
    const q = queuedNow(), todo = room.material.todo.filter((k) => !q.has(k));
    return todo.length === room.material.todo.length ? room : { ...room, material: { ...room.material, todo } };
  }
  // (5.3) the lectures the next exam's cover offers to transcribe now (its Transcribe; none while its room is read):
  // Today's plan leaves them out, so one lecture isn't offered twice side by side (finals.js planNow)
  const roomOf = (x) => fresh(H.room && H.room.k === `${x.c.id}|${x.key || x.e.name}` ? H.room : null);
  function coverTodo(x) {
    const room = x ? roomOf(x) : null, s = stepOf(room);
    return s && s.k === "transcribe" ? room.material.todo.slice() : [];
  }
  St.homeCovered = () => new Set(H.cover || []);      // (finals.js: Today's plan, as Home last drew it)
  function heroHTML(x) {
    const c = x.c, room = roomOf(x);
    loadRoom(x);
    const day = x.when.split(" · ").filter((s) => s && s !== x.r.rel).join(" · ");
    const facts = [day ? `<span>${I("calendar", "sm")}${esc(day)}</span>` : "", x.weeks.length ? `<span>${I("layers", "sm")}${esc(cap(weeksText(x)))}</span>` : ""].join("");
    // (5.3) the next step when it is to transcribe is a button of its own beside Open (still a click: nothing is
    // transcribed without one), with how long it takes on this PC where its words were
    const s = stepOf(room), tx = s && s.k === "transcribe", audio = tx && St.examTodoAudio ? St.examTodoAudio(room) : 0;
    // (the time whole on its line: "2–5" and "dk" never split when the line wraps)
    const line = tx ? St.txAboutHTML(audio) : s ? esc(t("Next: {step}", { step: stepText(s) })) : "";
    const txBtn = tx ? `<button class="btn h5-tx" data-act="h5-tx" data-cid="${esc(c.id)}"${St.txTitle(audio)}>${I("wave", "sm")} ${esc(t.n(s.n, "Transcribe {n} lecture", "Transcribe {n} lectures"))}</button>` : "";
    return `<article class="card h5-hero tone"${tone(c)}><div class="cover">${Cv() ? Cv().art(c) : ""}<div class="cover-text">
        <span class="code">${codeOf(c)}</span><h2>${esc(x.e.name)}</h2><p class="h5-facts">${facts}</p></div>${countHTML(x)}</div>
      <div class="h5-parts"><div class="h5-meters${room ? "" : " wait"}">${parts(room).map(meterHTML).join("")}</div>
        <div class="h5-step${tx ? " two" : ""}">${line ? `<small>${line}</small>` : ""}${txBtn}
          <button class="btn primary h5-go" data-act="ready-open" data-cid="${esc(c.id)}" data-key="${esc(x.key)}" data-name="${esc(x.e.name)}">${t.html("Open {exam}", { exam: x.e.name })}${I("arrow-right", "sm")}</button></div></div></article>`;
  }

  // ------------------------------------------------------------------ Carry on: what you started
  const KIND_PIC = { videos: "videos", prep: "prep", pack: "pack", sheet: "sheet", quiz: "quiz", cards: "cards" };
  const openOf = (x) => (x.kind === "quiz" && x.status === "done" ? `data-act="qz-play" data-id="${esc(x.id)}"`
    : x.kind === "quiz" || x.kind === "cards" ? `data-act="pr-open" data-cid="${esc(x.course_id)}" data-show="${x.kind === "cards" ? "cards" : esc(x.id)}"` : `data-act="plan-open" data-id="${esc(x.id)}"`);
  const coverPic = (c, icon) => `<span class="h5-thumb tone"${tone(c)}>${c && Cv() ? Cv().art(c, true) : ""}<span class="h5-play">${I(icon, "sm")}</span></span>`;
  function carryItems() {
    const out = [];
    if (S.resume && S.resume.count) {
      const n = S.resume.days || S.resume.count, codes = S.resume.courses || [];
      out.push({ at: "~", pic: coverPic(byCode(codes[0]), "wave"), a: [LECTURES()], b: t.n(n, "{n} lecture still waiting", "{n} lectures still waiting"), c: codes.join(", "),
        attrs: `data-act="resume-go" title="${t("Continue")}"`, extra: `<button class="btn ghost icon sm h5-x" data-act="resume-forget" title="${t("Forget them")}" aria-label="${t("Forget them")}">${I("x", "sm")}</button>` });
    }
    const sm = (S.practice || {}).summary, due = sm ? sm.due || 0 : 0;
    // (in the finals fortnight Today's plan says the same course's cards with its own Start: not said twice)
    const planned = St.finals && St.finals.planItem ? St.finals.planItem("cards") : null;
    const decks = sm ? sm.courses.filter((r) => (r.deck || {}).today) : [];
    if (due && !(planned && decks.length === 1 && decks[0].id === planned.course_id)) {
      out.push({ at: "~", pic: Cv() ? Cv().kind("cards", St.findCourse((decks[0] || {}).id)) : "", a: [t("Cards")], b: t.n(due, "{n} flashcard due today", "{n} flashcards due today"),
        c: decks.map((r) => r.code).join(", "), attrs: `data-act="${decks.length === 1 ? "fc-study" : "go"}" data-cid="${esc((decks[0] || {}).id || "")}" data-view="practice"` });
    }
    const kindName = (x) => (St.mystudy && St.mystudy.kindName ? St.mystudy.kindName(x) : x.kind);
    // (only what you can carry on with: a thing still waiting or being made is the top bar's and My study's until it is done)
    const recent = [...(H.made || []).filter((x) => x.kind !== "cards" && x.status !== "error" && !busy(x.status)).map((x) => {
      const c = St.findCourse(x.course_id), state = x.kind === "quiz" && x.best ? t("Best: {score} of {total}", { score: t.num(x.best.score, x.best.score % 1 ? 1 : 0), total: x.best.total }) : dmw(x.created_at);
      return { at: String(x.created_at || ""), pic: () => (Cv() ? Cv().kind(KIND_PIC[x.kind] || "videos", c) : ""), a: [kindName(x), c ? c.code : x.course_code],
        b: (St.cap && (x.title || x.focus) ? St.cap(x.title || x.focus, "ui") : x.title || x.focus) || kindName(x), c: state, attrs: openOf(x) };
    }), ...(H.chats || []).slice(0, 1).map((x) => ({ at: String(x.updated_at || ""), pic: () => coverPic(St.findCourse(x.course_id) || byCode(x.course_code), "chat"),
      a: [t("Chat"), x.course_code], b: x.title || t("New chat"), c: St.rel ? St.rel(x.updated_at) : "", attrs: `data-act="chat-open" data-id="${esc(x.id)}"` }))]
      .sort((p, q) => q.at.localeCompare(p.at));
    // (the pictures only for the ones shown)
    return [...out, ...recent].slice(0, CARRY_MAX).map((x) => (typeof x.pic === "function" ? { ...x, pic: x.pic() } : x));
  }
  const carryHTML = (x) => `<div class="card h5-carry">${x.extra || ""}<button class="h5-carry-btn" ${x.attrs}>${x.pic}<span class="h5-text"><small>${dots(x.a.map(esc))}</small><b>${esc(x.b)}</b>${x.c ? `<small>${esc(x.c)}</small>` : ""}</span></button></div>`;

  // ------------------------------------------------------------------ Coming up: date tiles in the courses' colours
  // the exams after the first, the assignments to send (the week's digest), your own entries, make-up and cancelled
  // classes (calendar.js; its assignments are the digest's), and each course's next quiz or exam after them
  // (in the finals fortnight the Finals block lists the midterms and finals with their countdowns: Coming up leaves
  // them out, so each exam shows once)
  function comingItems(hero) {
    const d = H.data, out = [], today = todayISO();
    const inFinals = St.finals && St.finals.inFinals ? St.finals.inFinals : () => false;
    const id = (x) => `${x.c.id}|${x.e.name}`, seen = new Set(hero ? [id(hero)] : []);
    for (const x of soon().filter((y) => !seen.has(id(y)) && !inFinals(y.c.id, y.key, y.e.name))) {
      seen.add(`${x.c.id}|${x.e.name}`);
      out.push({ date: x.r.date || ((x.r.w || {}).start > today ? x.r.w.start : ""), rel: x.r.rel, c: x.c, title: x.e.name, sub: codeOf(x.c),
        attrs: `data-act="ready-open" data-cid="${esc(x.c.id)}" data-key="${esc(x.key)}" data-name="${esc(x.e.name)}"` });
    }
    for (const it of d ? d.todo.filter((x) => x.kind === "assignment") : []) {
      const c = St.findCourse(it.course_id);
      out.push({ date: it.due || "", c, title: it.text, sub: c ? codeOf(c) : esc(it.course), attrs: it.url ? `data-act="url" data-url="${esc(it.url)}"` : "" });
    }
    const cal = ((S.cal || {}).data || {}).items || [];
    for (const x of St.calSoon ? St.calSoon().filter((y) => y.kind !== "assignment") : []) {
      const it = cal.find((y) => y.id === x.id) || {};
      out.push({ date: it.date || "", time: it.time || "", c: x.course, title: x.title, sub: esc(x.code || x.when.split(" · ")[0]), icon: x.icon, attrs: `data-act="cal-goto" data-id="${esc(x.id)}"` });
    }
    for (const c of S.courses.filter((y) => y.code)) {
      const cd = (S.cd || {})[c.id], a = cd && St.aheadOf ? St.aheadOf(cd).find((e) => !seen.has(`${c.id}|${e.name}`) && !inFinals(c.id, e.key, e.name)) : null;
      if (!a) continue;
      const w = (cd.weeks || []).find((y) => y.no === a.week), date = (a.on || {}).date || (w || {}).start || "";
      if (!date || date < today || daysTo(date) > 35) continue;
      seen.add(`${c.id}|${a.name}`);
      out.push({ date, c, title: a.name, sub: codeOf(c), attrs: `data-act="ready-open" data-cid="${esc(c.id)}" data-key="${esc(a.key || "")}" data-name="${esc(a.name)}"` });
    }
    // (a day already behind: Home left open past midnight on the data of the day before; an exam known by its week
    // says "this week" instead)
    return out.map((x) => (!x.date || daysTo(x.date) >= 0 ? x : x.rel ? { ...x, date: "" } : null)).filter(Boolean).sort((x, y) => String(x.date || "9").localeCompare(String(y.date || "9"))).slice(0, COMING_MAX);
  }
  function whenText(x) {
    if (!x.date) return esc(cap(x.rel || ""));
    const n = daysTo(x.date);
    return dots([esc(n === 0 ? cap(t("today")) : n === 1 ? cap(t("tomorrow")) : cap(t.n(n, "in {n} day", "in {n} days"))), esc(x.time || "")]);
  }
  function comingHTML(x) {
    const date = x.date ? `<span class="h5-date"><small>${esc(t.date(x.date, "weekday"))}</small><b>${new Date(x.date + "T00:00:00").getDate()}</b><small>${esc(t.date(x.date, "mon"))}</small></span>`
      : `<span class="h5-date">${I(x.icon || "calendar", "lg")}</span>`;
    const hot = x.date && daysTo(x.date) < 7;
    const tag = x.attrs ? "button" : "div";
    return `<${tag} class="card h5-coming${x.c ? " tone" : ""}"${x.c ? tone(x.c) : ""} ${x.attrs}>${date}<span class="h5-text"><b>${esc(x.title)}</b><small>${x.sub}</small><small class="${hot ? "hot" : ""}">${whenText(x)}</small></span></${tag}>`;
  }

  // ------------------------------------------------------------------ the week's classes, day by day (the Calendar's items)
  // Monday to Friday of this week, or of the next one at the weekend: each day's classes, quizzes and your own entries
  // as the Calendar has them (calendar.py: the timetable, make-up classes, what was announced), then when the day is
  // free. Beside the page on a wide window; a button beside Coming up opens it on a narrower one.
  const SLOT_SKIP = ["assignment", "holiday", "cancelled"];
  function daysWeek() {
    const data = (S.cal || {}).data;
    if (!data || !data.items) return null;
    const today = data.today || todayISO(), d0 = new Date(today + "T00:00:00"), wd = (d0.getDay() + 6) % 7, next = wd >= 5;
    const days = [0, 1, 2, 3, 4].map((i) => { const x = new Date(d0); x.setDate(d0.getDate() - wd + (next ? 7 : 0) + i); return isoOf(x); });
    const items = data.items.filter((it) => it.date && days.includes(it.date) && !SLOT_SKIP.includes(it.kind) && (!it.course_id || St.findCourse(it.course_id)));
    if (!items.some((it) => it.kind === "class")) return null;          // (no timetable known: nothing to show)
    const sel = days.includes(H.day) ? H.day : days.includes(today) ? today : days[0];
    return { next, days, items, today, sel };
  }
  function daysHTML(wk, dlg) {
    if (!wk) return "";
    const on = (d) => wk.items.filter((it) => it.date === d).sort((a, b) => String(a.time || "").localeCompare(String(b.time || "")));
    const tabs = wk.days.map((d) => `<button class="h5-day ${d === wk.sel ? "on" : ""} ${d < wk.today ? "past" : ""}" data-act="home-day" data-date="${d}" aria-pressed="${d === wk.sel}">
        <small>${esc(t.date(d, "weekday"))}</small><b>${+d.slice(8)}</b><span class="h5-day-dots">${on(d).slice(0, 4).map((it) => `<i class="tone"${tone(St.findCourse(it.course_id))}></i>`).join("")}</span></button>`).join("");
    const slot = (it) => {
      const c = St.findCourse(it.course_id), cls = it.kind === "class" || it.kind === "makeup";
      const name = cls ? (c ? c.display_name : it.code) : it.title || it.code;
      return `<button class="h5-slot ${cls ? "" : "event"} ${c ? "tone" : ""}"${c ? tone(c) : ""} data-act="${dlg ? "home-slot" : "cal-goto"}" data-id="${esc(it.id)}"><span class="h5-slot-t"><b>${esc(it.time || "")}</b>${it.end_time ? `<small>${esc(it.end_time)}</small>` : ""}</span>
        <span class="h5-text"><b>${esc(name)}</b><small>${c ? codeOf(c) : esc(it.code || "")}</small></span></button>`;
    };
    const list = on(wk.sel), ends = list.map((it) => it.end_time || "").filter(Boolean).sort();
    const free = list.length ? (ends.length ? `<div class="h5-free">${esc(t("Free after {time}", { time: ends[ends.length - 1] }))}</div>` : "") : `<div class="h5-free">${esc(t("No classes"))}</div>`;
    return `<div class="h5-day-tabs">${tabs}</div><div class="h5-slots">${list.map(slot).join("")}${free}</div>`;
  }
  const daysTitle = (wk) => (wk.next ? t("Next week") : t("This week"));
  function daysBlock(wk) {
    if (!wk) return "";
    return `<section class="h-block h5-days">${head(daysTitle(wk), `<button class="btn ghost icon sm" data-act="go" data-view="calendar" title="${esc(t("Calendar"))}" aria-label="${esc(t("Calendar"))}">${I("calendar", "sm")}</button>`)}${daysHTML(wk)}</section>`;
  }

  // ------------------------------------------------------------------ New this week: new lectures, what the lecturers said, announcements, files
  function weekRows() {
    const d = H.data, out = [];
    if (!d) return out;
    for (const c of d.courses) {
      const course = St.findCourse(c.id), code = codeOf(course) || esc(c.code);
      for (const s of c.said || []) {
        out.push({ rank: 1, icon: s.source === "announcement" ? "megaphone" : "alert", tone: course, code, title: esc(s.source === "announcement" && s.title ? s.title : `“${s.text}”`),
          sub: esc(dmw(s.date)), btn: `<button class="btn ghost sm" data-act="go" data-view="course" data-id="${esc(c.id)}" data-tab="alerts">${t("Open")}</button>` });
      }
      for (const l of c.lectures || []) {
        const act = l.any_done ? `<button class="btn ghost sm" data-act="open-day" data-day="${esc(l.day_key)}">${t("Read")}</button>`
          : l.no_sound ? "" : `<button class="btn sm" data-act="tx-day" data-day="${esc(l.day_key)}"${St.txTitle(St.dayAudio(l.day_key))}>${t("Transcribe")}${St.txTag(St.dayAudio(l.day_key))}</button>`;
        out.push({ rank: l.any_done ? 3 : 2, icon: "video", tone: course, code, title: dots([esc(l.kind), esc(l.label)]), sub: "", btn: act });
      }
      const said = new Set((c.said || []).filter((s) => s.source === "announcement").map((s) => s.title));
      for (const a of (c.announcements || []).filter((x) => !said.has(x.title))) {
        out.push({ rank: 4, icon: "megaphone", tone: course, code, title: esc(a.title), sub: esc(dmw(a.posted_at)),
          btn: `<button class="btn ghost sm" data-act="alert-open" data-cid="${esc(c.id)}" data-ann="${esc(a.id)}">${t("Open")}</button>` });
      }
      for (const f of c.new_files || []) {
        out.push({ rank: 5, icon: "file-text", tone: course, code, title: esc(f.title), sub: "",
          btn: f.downloaded ? `<button class="btn ghost sm" data-act="go" data-view="course" data-id="${esc(c.id)}" data-tab="materials">${t("Open")}</button>`
            : `<button class="btn ghost sm" data-act="dg-get" data-id="${esc(f.id)}">${t.c("button", "Download")}</button>` });
      }
    }
    return out.sort((a, b) => a.rank - b.rank);
  }
  const rowHTML = (r) => `<div class="h-row${r.tone ? " tone" : ""}"${r.tone ? tone(r.tone) : ""}><span class="h-ico">${I(r.icon, "sm")}</span><span class="h-text"><b>${r.title}</b>${r.sub ? `<small>${r.sub}</small>` : ""}</span>${r.code ? `<span class="h-code">${r.code}</span>` : ""}<span class="h-acts">${r.btn || ""}</span></div>`;
  function weekHTML() {
    const d = H.data, rows = weekRows(), ai = (S.system || {}).ai || {};
    const g = S.digest || {}, writing = g.running && g.busyOffset === 0;
    const sum = writing ? `<div class="h-sum dim">${SPIN()} ${g.wait && St.waitLine ? St.waitLine(g.wait) : t.html("{ai} is writing…", { ai: St.aiName() })}</div>`
      : H.sum && H.summary ? `<div class="h-sum md">${St.mdToHtml(H.summary.text)}</div>` : "";
    const sumBtn = H.summary && !writing ? `<button class="btn sm" data-act="home-sum-toggle" aria-expanded="${H.sum}">${I(H.sum ? "chevron-up" : "list-checks", "sm")} ${H.sum ? t("Hide") : t("Sum up")}</button>`
      : `<button class="btn sm" data-act="home-sum" ${St.aiBtn(ai.available) || (writing ? "disabled" : g.running ? St.whyOff(t("Another week's summary is being written. Try again when it's done.")) : "")}>${I("ai", "sm")} ${t("Sum up")}</button>`;
    const nNew = St.newToDoCount ? St.newToDoCount() : 0;
    const fresh = S.courses.some((c) => (c.counts || {}).new || (c.content || {}).materials_new || (c.content || {}).announcements_new);
    const more = `<div class="h-more">${fresh ? `<button class="link" data-act="home-seen">${t("Mark all as seen")}</button>` : ""}
      ${nNew ? `<button class="link" data-act="go" data-view="new">${esc(t.n(nNew, "{n} new recording", "{n} new recordings"))}</button>` : ""}
      <button class="link" data-act="go" data-view="digest">${t("See the week")}</button></div>`;
    const body = !d ? St.skeleton() : rows.length ? rows.slice(0, WEEK_MAX).map(rowHTML).join("") : `<div class="h-none">${t("Nothing new this week yet.")}</div>`;
    return `<section class="h-block h-week">${head(t("New this week"), sumBtn)}${sum}<div class="card h-rows">${body}</div>${more}</section>`;
  }

  // ------------------------------------------------------------------ Courses: one card each
  function courseCard(c) {
    const d = (S.cd || {})[c.id];
    const w = d && (d.weeks.find((x) => x.current) || d.weeks.find((x) => x.start && !x.past));
    const cn = c.content || {}, fresh = (c.counts.new || 0) + (cn.materials_new || 0) + (cn.announcements_new || 0);
    const k = St.lectureCounts ? St.lectureCounts(c) : { done: 0, total: 0 };
    const topic = w ? (w.topic_en || w.units.map((u) => u.title).join(" · ") || w.topic_tr || "") : "";
    const next = d && St.nextExam ? St.nextExam(d) : "";
    // (your section only where a course has several: one section is no news)
    const sec = (c.available_sections || []).length > 1 && !twin(c) ? c.my_section : "";
    const who = dots([c.instructor ? esc(c.instructor) : "", sec ? t.html("Section {tag}", { tag: sec }) : ""]);
    // (IEULearn's own progress, where the course page doesn't say it: the card's tooltip)
    const lms = c.lms_progress != null ? ` title="${esc(t("IEULearn progress {pct}", { pct: t.pct(c.lms_progress / 100) }))}"` : "";
    return `<button class="card h-course tone" data-act="go" data-view="course" data-id="${esc(c.id)}"${tone(c)}${lms}>
      <span class="h-cover${c.cover ? " photo" : ""}"${c.cover ? ` style="background-image:url('${esc(c.cover)}')"` : ""}>${c.cover || !Cv() ? "" : Cv().art(c, true)}<span class="h-code">${codeOf(c)}</span>${fresh ? `<span class="h-new">${t("{n} new", { n: fresh })}</span>` : ""}</span>
      <span class="h-body"><b class="h-name">${esc(c.display_name)}</b>${c.instructor || sec ? `<small>${who}</small>` : ""}
        ${w ? `<span class="h-topic"><small>${t("Week {n}", { n: w.no })}</small>${esc(St.cap ? St.cap(topic, "ui") : topic)}</span>` : ""}
        ${c.has_panopto && k.total ? `<span class="h-count"${k.silent && St.silentTip ? ` title="${esc(St.silentTip(k.silent))}"` : ""}><small>${t("Lectures transcribed")}</small><b>${k.done} / ${k.total}</b><span class="bar"><i style="width:${Math.round((100 * k.done) / k.total)}%"></i></span></span>` : ""}
        ${next ? `<span class="h-next">${I("cap", "sm")}<b>${dots(next.split(" · ").map(esc))}</b></span>` : ""}</span></button>`;
  }

  // ------------------------------------------------------------------ problems, said above the blocks
  function noticesHTML() {
    let h = "";
    const wait = S.sync.running ? S.sync : S.content || {};
    if (wait.offline) {
      const label = wait.why === "internet" ? t("IEULearn doesn't answer…") : t("Waiting for the internet…");
      h += `<div class="callout warning home-wait">${I("wifi-off")}<div><b>${esc(label)}</b> ${esc(wait.message || "")}
        <div style="margin-top:8px">${S.stopping ? `<button class="btn sm" disabled>${SPIN()} ${t("Stopping…")}</button>` : `<button class="btn sm" data-act="sync-stop">${I("stop", "sm")} ${t("Stop waiting")}</button>`}</div></div></div>`;
    }
    if (St.svcBanner) h += St.svcBanner();                   // a service that changed on its side, once (services.js)
    if (St.effortRaised) h += St.effortRaised();             // Claude's level moved by the update, once (effort.js)
    // a Mac's Small (5.0.1) moved to Fast & accurate on its graphics processor by the update, once (config.raise_mac_model)
    if ((S.settings || {}).mac_model_raised === "new") {
      h += `<div class="callout info mac-raised">${I("info")}<div class="grow">${esc(t("Fast & accurate now transcribes on your Mac's graphics processor; it downloads once, 1.6 GB."))}</div><button class="btn ghost sm" data-act="mac-raised-ok">${t("Got it")}</button></div>`;
    }
    // a Mac's Medium moved to Fast & accurate by 5.1.1 (Medium is no longer offered there), once (config.move_mac_hidden)
    if ((S.settings || {}).mac_medium_moved === "new") {
      h += `<div class="callout info mac-medium">${I("info")}<div class="grow">${esc(t("Medium is no longer offered on a Mac: Fast & accurate is quicker and more accurate there, so your lectures use it now."))}</div><button class="btn ghost sm" data-act="mac-raised-ok" data-key="mac_medium_moved">${t("Got it")}</button></div>`;
    }
    if (S.sync.error && !S.sync.running) {
      h += `<div class="callout warning">${I("alert")}<div><b>${S.sync.partial ? t("Not everything could be checked.") : t("IEUStudia couldn't check IEULearn.")}</b> ${esc(S.sync.error)}
        ${t("Your courses and transcripts on this PC still work.")} <button class="link" data-act="sync">${t("Try again")}</button></div></div>`;
    }
    if (St.howToHTML) h += St.howToHTML();                   // the first days: what to do, in three steps (course.js)
    return h;
  }

  function homeView() {
    const courses = S.courses.filter((c) => c.code);
    const hero = soon()[0] || null, coming = comingItems(hero);
    // (5.3, finals.js) in the finals fortnight Today's plan is the top of the right column, beside the next exam's
    // cover, when it has something for today; Carry on under it keeps fewer things (two beside a plan of one, else
    // CARRY_FINALS), so the column stays about the cover's height. {html, n} or null. (The lectures the cover offers
    // to transcribe are not offered again in the plan: H.cover)
    H.cover = coverTodo(hero);
    const plan = hero && St.finalsPlan ? St.finalsPlan() : null;
    const carry = carryItems().slice(0, !plan ? CARRY_MAX : plan.n === 1 ? 2 : CARRY_FINALS);
    const wk = daysWeek();
    const calBtn = `${wk ? `<button class="btn sm h5-days-btn" data-act="home-days" aria-haspopup="dialog">${I("clock", "sm")} ${daysTitle(wk)}</button>` : ""}
      <button class="btn sm" data-act="go" data-view="calendar">${I("calendar", "sm")} ${t("Calendar")}</button>`;
    const loading = !H.data && !hero && !carry.length;
    // the top: the next exam and Carry on beside it; with no exam coming, Carry on alone, its things in a row
    const carryBlock = carry.length ? `<section class="h-block h5-carry-list">${head(t("Carry on"))}<div class="h5-carries">${carry.map(carryHTML).join("")}</div></section>` : "";
    const top = loading ? `<div class="h5-top solo">${St.skeleton()}</div>`
      : hero || carry.length ? `<div class="h5-top${hero ? "" : " solo"}">${hero ? heroHTML(hero) : ""}
        ${plan ? `<div class="h5-col">${plan.html}${carryBlock}</div>` : carryBlock}</div>` : "";
    const comingBlock = `<section class="h-block h5-coming-list">${head(t("Coming up"), calBtn)}${coming.length ? `<div class="h5-comings">${coming.map(comingHTML).join("")}</div>`
      : `<div class="card h-none">${loading ? St.skeleton() : t("Nothing due soon.")}</div>`}</section>`;
    const grid = courses.length ? `<div class="h-grid">${courses.map(courseCard).join("")}</div>`
      : S.sync.running || (!S.lastSync && !S.sync.error) ? `<div class="h-grid">${St.skeleton()}</div>`
      : `${St.emptyHTML("book", t("No courses yet"), t("IEUStudia lists the courses on your IEULearn dashboard after a sync."))}
        <div style="text-align:center;margin:-8px 0 20px"><button class="btn sm" data-act="sync">${I("refresh", "sm")} ${t("Check for new")}</button></div>`;
    // (5.1, finals.js: in the finals fortnight, each exam's countdown, under the next exam, with Today's plan beside
    // them unless it is at the top already; the one on the next exam's cover is not listed again)
    const finals = St.finalsBlock ? St.finalsBlock(hero, !!plan) : "";
    return `<div class="view-inner home home5">${noticesHTML()}<div class="h5-grid">${top}${finals}${comingBlock}<div class="h5-side">${daysBlock(wk)}${weekHTML()}</div>
      <section class="h-block h-courses">${head(t("Courses"))}${grid}</section></div></div>`;
  }
  // the top bar says hello, with today's date (in place of "Home")
  function hello() {
    const hr = new Date().getHours(), first = ((S.profile || {}).name || "").split(" ")[0];
    const greet = hr < 5 ? t("Good night") : hr < 12 ? t("Good morning") : hr < 18 ? t("Good afternoon") : t("Good evening");
    return `<h1 class="h5-hello">${greet}${first ? `, ${esc(first)}` : ""}</h1> <span class="dim">${esc(t.date(new Date(), "long"))}</span>${St.streakChip ? St.streakChip() : ""}`;     // (Home's h1; the study streak: finals.js)
  }

  // a wide window's right column (This week, New this week) follows the page down past the courses (home5.css: sticky);
  // one taller than the window scrolls with the page until its end shows, then stays
  // (another page: the watch stops, at the old column's going, which it sees)
  let sideWatch = null;
  function stickSide() {
    const side = document.querySelector("#view .h5-side"), view = document.getElementById("view");
    if (side && view) side.style.setProperty("--side-top", `${Math.min(0, view.clientHeight - side.offsetHeight - 46)}px`);
    else if (sideWatch) sideWatch.disconnect();
  }
  function watchSide() {
    const side = document.querySelector("#view .h5-side"), view = document.getElementById("view");
    if (!side || !view || !window.ResizeObserver) return;
    sideWatch = sideWatch || new ResizeObserver(stickSide);
    sideWatch.disconnect(); sideWatch.observe(side); sideWatch.observe(view);
    stickSide();
  }

  // ------------------------------------------------------------------ wiring
  St.views.home = homeView;
  St.crumbs.home = hello;
  const afterHome = St.after.home;
  St.after.home = (v) => {
    if (afterHome) afterHome(v);
    watchSide();
    // (the cover's Transcribe pressed: it is gone once its lectures are queued, and the keyboard goes on from Open)
    const a = document.activeElement, go = H.focusGo && Date.now() < H.focusGo && document.querySelector("#view .h5-hero .h5-go");
    if (go && (!a || a === document.body || (a.dataset && a.dataset.act === "h5-tx"))) go.focus({ preventScroll: true });
  };
  (St.onLeave = St.onLeave || {}).home = () => { if (sideWatch) sideWatch.disconnect(); };   // (another page: it stops at once)
  const goHome = St.onGo.home;
  // (back from that exam's page: its room as the page last read it, a day or weeks changed there included)
  const fromPage = () => { const er = (St.examroom || {}).state; if (er && er.room && H.room && H.room.k === `${er.cid}|${er.key}`) H.room = { k: H.room.k, ...er.room }; };
  St.onGo.home = (v) => { if (goHome) goHome(v); fromPage(); newKey(summaryKey()); load(); };
  const onCourses = St.onEvents.courses;
  St.onEvents.courses = (e) => { if (onCourses) onCourses(e); if (S.view.name === "home") maybeReload(); };
  const onContent = St.onEvents.content;
  St.onEvents.content = (e) => { if (onContent) onContent(e); if (e.phase === "done" && S.view.name === "home") load(false); };
  // this week's summary being written from Home: the digest's own events (digest.js keeps the state)
  const onDigest = St.onEvents.digest;
  St.onEvents.digest = (e) => {
    if (onDigest) onDigest(e);
    if (e.phase === "done" && e.offset === 0) { H.summary = e; H.sum = true; }
    if (S.view.name === "home") renderView();
  };
  // a file downloading from New this week: its row says Open once it is in
  const onMaterial = St.onEvents.material;
  St.onEvents.material = (e) => {
    if (onMaterial) onMaterial(e);
    if (e.state !== "done") return;
    if (H.room && !H.room.failed && H.room.material.missing.includes(e.id)) H.roomFor = "";      // (one of the exam's files)
    if (S.view.name === "home") load(false);
  };
  // something made or being made: Carry on and the exam's parts follow (seen on the next visit when away)
  const onPlan = St.onEvents.plan;
  let made = 0;
  St.onEvents.plan = (e) => {
    if (onPlan) onPlan(e);
    if (!e || !["done", "error", "queued", "paused"].includes(e.status)) return;
    H.roomFor = "";
    if (S.view.name !== "home") return;
    clearTimeout(made); made = setTimeout(() => { if (S.view.name === "home") loadMore(); }, 500);
  };
  const onPracticed = St.onPracticed;
  St.onPracticed = (cid) => { if (onPracticed) onPracticed(cid); H.roomFor = ""; };          // a quiz try: its Quiz part
  // (5.3) the cover's lectures queued, from its Transcribe or anywhere else: its next step again (no Transcribe for
  // lectures already waiting)
  const onQueueHome = St.onEvents.queue;
  St.onEvents.queue = (e) => {
    if (onQueueHome) onQueueHome(e);
    H.sent = [];                          // (the queue says what is in it now)
    const r = H.room, inQ = new Set((S.queue || []).map((j) => j.day));
    const sig = r && !r.failed ? `${r.k}|${r.material.todo.filter((k) => inQ.has(k)).join(",")}` : "";
    if (!sig || sig.endsWith("|") || sig === H.queuedSig) return;      // (asked again once for those, not per event)
    H.queuedSig = sig; H.roomFor = "";
    if (S.view.name === "home") renderView();
  };
  // (5.3) an exam's lectures to transcribe, from Home (its cover; Today's plan, finals.js): queued as its page's
  // Transcribe missing lectures queues them (your section's), asked first when they are many, as it asks (how long on
  // this PC, and Windows' lid line: app.js longBatchText). {focused: the button had the keyboard}, or null (not asked
  // for, or it failed: said)
  const TX_ASK = 6;
  async function txExam(keys, c, el, audio) {
    if (keys.length > TX_ASK && !(await St.ask({ title: t.n(keys.length, "Transcribe {n} class day of {course} on this PC?", "Transcribe {n} class days of {course} on this PC?", { course: c.code || "" }),
      text: St.longBatchText(audio), keep: [St.txSpan(audio)], ok: t.n(keys.length, "Transcribe {n} class day", "Transcribe {n} class days") }))) return null;   // (as its title: a class day can have more than one part, and each is queued)
    const focused = document.activeElement === el;
    el.disabled = true;
    const r = await call("transcribe_days", keys);
    if (!r.ok) { el.disabled = false; toast(r.error, "error"); return null; }
    if (!r.queued && !(r.unknown || r.needs_section)) toast(t("Those lectures are already transcribed (or not recorded yet)."), "info");
    if (St.sectionLeftOut) St.sectionLeftOut(c.code || "", { unknown: r.unknown || 0, needs_section: !!r.needs_section });
    H.sent = [...(H.sent || []), ...keys];
    return { focused };
  }
  St.txExam = txExam;
  // the next exam's, from its cover: then its next step shows, and the keyboard goes on from Open
  async function txCover(el) {
    const room = fresh(H.room);
    if (!room || room.failed || !room.material.todo.length) return;
    const done = await txExam(room.material.todo.slice(), St.findCourse(el.dataset.cid) || {}, el, St.examTodoAudio ? St.examTodoAudio(room) : 0);
    if (!done) return;
    H.roomFor = "";
    if (S.view.name !== "home") return;
    H.focusGo = done.focused ? Date.now() + 5000 : 0;          // (St.after.home: also when the next drawing comes a moment later)
    renderView();
  }
  // (5.3) the first days' card: this week's lectures not transcribed yet, as New this week lists them (the week's
  // digest: your section's, with speech), less those already in the queue
  function weekToDo() {
    const d = H.data;
    if (!d) return null;
    const inQ = new Set((S.queue || []).map((j) => j.day));
    const keys = d.courses.flatMap((c) => (c.lectures || []).filter((l) => !l.any_done && !l.no_sound && !inQ.has(l.day_key)).map((l) => l.day_key));
    return { keys, audio: St.daysAudio ? St.daysAudio(keys) : 0 };
  }
  // queued course by course, so what is left out for your section's sake names its course (catchup.js)
  async function txWeek(el) {
    const w = weekToDo();
    if (!w || !w.keys.length) return;
    if (w.keys.length > TX_ASK && !(await St.ask({ title: t.n(w.keys.length, "Transcribe this week's {n} lecture on this PC?", "Transcribe this week's {n} lectures on this PC?"),
      text: St.longBatchText(w.audio), keep: [St.txSpan(w.audio)], ok: t("Transcribe") }))) return;
    el.disabled = true;
    const by = new Map();
    w.keys.forEach((k) => { const cid = k.split("|")[0]; by.set(cid, [...(by.get(cid) || []), k]); });
    let queued = 0, failed = "";
    for (const [cid, keys] of by) {
      const r = await call("transcribe_days", keys);
      if (!r.ok) { failed = r.error; continue; }
      queued += r.lectures || 0;
      if (St.sectionLeftOut) St.sectionLeftOut((St.findCourse(cid) || {}).code || "", { unknown: r.unknown || 0, needs_section: !!r.needs_section });
    }
    if (failed && !queued) { el.disabled = false; toast(failed, "error"); return; }
    if (queued) toast(t.n(queued, "{n} lecture queued", "{n} lectures queued"), "success");
    if (S.view.name === "home") renderView();
  }
  St.homeWeekToDo = weekToDo;           // (course.js: the first days' card)
  Object.assign(A, {
    "h5-tx": (el) => txCover(el),
    "howto-tx": (el) => txWeek(el),
    "home-sum": async () => {
      const r = await call("digest_summary", 0, St.effortPick && St.isChatGPT() ? St.effortPick("dg") : "");
      if (!r.ok) { toast(r.error, "error"); return; }
      Object.assign(S.digest, { running: true, busyOffset: 0, text: "" });
      renderView();
    },
    "home-sum-toggle": () => { H.sum = !H.sum; renderView(); },
    // the week's classes: a day picked (in the window too, on a narrower one)
    "home-day": (el) => {
      H.day = el.dataset.date; renderView();
      const box = document.querySelector("#overlay .h5-days-dlg"), wk = daysWeek();
      if (box && wk) box.innerHTML = daysHTML(wk, true);
    },
    "home-days": () => { const wk = daysWeek(); if (wk) St.modal(`<h2>${esc(daysTitle(wk))}</h2><div class="home5 h5-days-dlg">${daysHTML(wk, true)}</div><div class="actions"><button class="btn" data-act="modal-close">${t("Close")}</button></div>`); },
    "home-slot": (el) => { St.closeModal(); A["cal-goto"](el); },
    // every course's new files and announcements (course.js), and its new recordings; then the week again
    "home-seen": async () => {
      await A["course-seen"]({ dataset: { id: "", what: "all" } });
      const r = await call("mark_seen", null);
      if (r.ok) St.setCourses(r.courses);
      if (St.renderSidebar) St.renderSidebar();
      if (S.view.name === "home") { renderView(); load(); }
    },
  });
})();
