/* IEUStudia — an exam's page (5.0, in place of the Exam room): one page for each quiz or exam, a final known only from
 * the syllabus too, titled with its name ("Quiz 3"). Its day and weeks, editable, with where they come from; one line
 * for what is missing, with Get ready; the things to make or open for it (videos, a study guide, a cheatsheet, a quiz,
 * cards) and a chat; at most five lines of what the lecturer said; what was already made for it. What was taught, the
 * outcomes, how well it is known and the read ticks are folded. A past one says "Go over it". Every way in opens it
 * ("ready-open", St.openReady: Home, the course page, Calendar, the digest, a chat's action, a notification). It
 * prints (examroom.css). The class days read are kept in the library (course.js imports the page's old ticks once).
 * Python's side: examroom.py. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, go, renderView, skeleton, A } = St;
  const $ = (s, el = document) => el.querySelector(s);
  const dmw = (iso) => (iso ? t.date(String(iso).slice(0, 10), "dmw") : "");
  const pad2 = (n) => String(n).padStart(2, "0");
  const localToday = () => { const d = new Date(); return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`; };
  const daysTo = (iso) => Math.round((new Date(String(iso).slice(0, 10) + "T00:00:00") - new Date(localToday() + "T00:00:00")) / 864e5);
  const span = (weeks) => (St.pack ? St.pack.weekSpan(weeks) : (weeks || []).join(", "));
  const score = (x) => t.num(x, x % 1 ? 1 : 0);
  const pctOf = (w) => t("{n}%", { n: t.num(+w, (String(w).split(".")[1] || "").length > 1 ? 2 : (String(w).split(".")[1] || "").length) });
  const canAI = () => { const ai = S.system.ai || {}; return !!ai.available && ai.can_plans !== false; };
  const busyFile = (id) => !!(S.mat && S.mat[id] && ["queued", "downloading"].includes(S.mat[id].state));
  // open: the folded parts opened (and shut: those closed that open by themselves), kept while the page is drawn again
  const ER = S.examroom = { cid: "", key: "", room: null, error: "", gone: false, asked: 0, back: null, pick: null, open: new Set(), shut: new Set() };

  // ------------------------------------------------------------------ data
  async function load(cid, key, quiet) {
    const asked = ++ER.asked;
    if (!quiet) { ER.room = null; ER.error = ""; ER.gone = false; }
    if (St.readsReady) await St.readsReady();           // (the page's old read ticks, into the library once: course.js)
    const r = await call("exam_room", cid, key);
    if (asked !== ER.asked) return;
    if (!r.ok) { ER.error = r.error || t("Something went wrong"); ER.gone = !!r.gone; ER.room = null; }
    else {
      ER.room = r.room; ER.error = ""; ER.gone = false; ER.key = r.room.assessment.key;
      if (S.view.name === "exam" && S.view.courseId === cid) S.view.key = ER.key;      // (opened by its name)
      fetchPlan(r.room);                                  // (its videos, watched on their page meanwhile)
    }
    if (S.view.name === "exam" && S.view.courseId === cid) { renderView(); if (St.renderTop) St.renderTop(); }    // (the top bar names it)
  }
  let again = 0;
  function reloadSoon() {          // something of the room changed (a lecture, a file, a plan): read it again, once
    if (S.view.name !== "exam" || !ER.room) return;
    clearTimeout(again);
    again = setTimeout(() => load(ER.cid, ER.key, true), 700);
  }
  // what was folded or opened is that exam's: another one starts with its own defaults (the weeks hint opens itself)
  function foldsFor(cid, key) {
    const k = `${cid}|${key || ""}`;
    if (ER.foldsOf !== k) { ER.foldsOf = k; ER.open = new Set(); ER.shut = new Set(); }
  }
  // the room of a course's quiz or exam: by its key ("quiz:3", "syllabus:Final Exam:16") or its name ("Quiz 3")
  function open(cid, key) {
    if (!cid || !St.findCourse(cid)) { toast(t("This course is no longer in your list."), "error"); return; }
    if (S.view.name !== "exam") ER.back = { ...S.view };
    if ($("#overlay .modal")) St.closeModal();
    ER.cid = cid; ER.key = String(key || ""); ER.room = null; ER.error = ""; ER.pick = null; ER.allStressed = false;
    foldsFor(cid, ER.key);
    go({ name: "exam", courseId: cid, key: ER.key });
  }

  // ------------------------------------------------------------------ pieces
  // known only by its week (the exam schedule has the day): still to come until that week (or exam period) is over
  const thisWeek = (w) => !!(w && w.from === "week" && w.date && w.date < localToday() && w.end && localToday() <= w.end);
  function whenParts(w) {
    if (!w.date) return { day: t("Day not known yet"), rel: "" };
    const n = daysTo(w.date);
    const rel = thisWeek(w) ? t("this week") : n < 0 ? t.c("assessment", "done") : n === 0 ? t("today") : n === 1 ? t("tomorrow") : t.n(n, "in {n} day", "in {n} days");
    const others = (w.others || []).length ? ` ${t("or {days}", { days: t.list(w.others.map(dmw), "disjunction") })}` : "";
    return { day: dmw(w.date) + (w.time ? `, ${w.time}` : "") + others, rel };
  }
  // [7, 8] → "LO7–LO8", [1, 3] → "LO1, LO3"
  const loRuns = (los) => { const out = []; [...new Set(los.map(Number))].sort((a, b) => a - b).forEach((n) => { const r = out[out.length - 1]; if (r && n === r[1] + 1) r[1] = n; else out.push([n, n]); });
    return out.map(([a, b]) => (a === b ? `LO${a}` : `LO${a}–LO${b}`)).join(", "); };
  const FROM = () => ({ announced: t("the day announced"), yours: t("the day you set"), class: t("its week's class day: the day wasn't announced"),
    week: t("its week starts then: the exam schedule on IEULearn has the day") });
  function originHTML(c, a) {
    const o = a.origin || {};
    if (o.from === "yours") return esc(t("the weeks you set"));
    if (o.from === "chat") return esc(t("from your chat"));
    if (o.from === "announced") {
      return o.announcement ? `<button class="link" data-act="plan-ann" data-cid="${esc(c.id)}" data-ann="${esc(o.announcement.id)}">${esc(t("as announced in “{title}”", { title: o.announcement.title || t("an announcement") }))}</button>`
        : esc(t("as announced"));
    }
    // (its announced outcomes are taught from an earlier week: the guess starts there)
    if ((o.los || []).length) return esc(t("a guess from its outcomes ({los})", { los: loRuns(o.los) }));
    return esc(a.kind === "final" ? t("a guess: every week up to it") : o.since ? t("a guess: the weeks since {name}", { name: o.since }) : t("a guess: the weeks up to it"));
  }
  function shareHTML(sh) {
    if (!sh) return "";
    const tip = sh.number > 1 ? t("{activity}: {pct} in all, {n} of them", { activity: sh.activity, pct: pctOf(sh.weight), n: sh.number }) : sh.activity;
    return `<span class="er-share" title="${esc(tip)}">${esc(t("{pct} of your grade", { pct: pctOf(sh.each) }))}</span>`;
  }
  // its day (or its week) is behind it: the room says so and offers nothing to get ready with
  const isOver = (w) => w.days != null && w.days < 0 && !thisWeek(w);
  // its name, its day and its weeks (each with where it comes from and a way to change it), its part of the grade: on
  // the course's cover (covers.js) with the days left, then its weeks as cards in the course's colour (pv-exam.css)
  const Cv = () => window.Covers;
  function headHTML(c, r, vp) {
    const a = r.assessment, w = whenParts(r.when), from = FROM()[r.when.from] || "";
    const days = r.when.days, count = !isOver(r.when) && !!r.when.date && days > 0 && !thisWeek(r.when);   // (its own box says "in 4 days")
    const day = isOver(r.when) ? `<b>${esc(r.when.from === "week" ? t("It was in the week of {day}.", { day: dmw(r.when.date) }) : t("It was on {day}.", { day: w.day }))}</b>`
      : `<b>${esc(w.day)}</b>${w.rel && !count ? `<span class="er-rel">${esc(w.rel)}</span>` : ""}${from ? `<span class="xm-from" title="${esc(from)}">· ${esc(r.when.from === "class" ? t("a guess") : from)}</span>` : ""}
        ${r.when.from === "announced" ? "" : `<button class="link noprint" data-act="er-day">${r.when.from === "yours" ? t("Change the day") : t("Set the exact day")}</button>`}`;
    return `<div class="card er-head xm-head"><div class="cover xm-cover">${Cv() ? Cv().art(c) : ""}<div class="cover-text">
        <span class="code">${esc(c.code)}</span>
        <div class="er-title"><h1>${esc(a.name)}</h1>${shareHTML(r.share)}</div>
        <div class="er-line xm-day">${I("calendar", "sm")}${day}</div></div>
      ${count ? `<span class="xm-count"><b>${days}</b><small>${esc(t.n(days, "day left", "days left"))}</small></span>` : ""}</div>
      <div class="xm-topics"><div class="xm-topics-h"><h2>${esc(t("Covers {weeks}", { weeks: span(a.weeks) }))}</h2><span class="xm-origin">· ${originHTML(c, a)}</span><span class="spacer"></span>
        <button class="btn sm noprint" data-act="er-weeks">${I("pencil", "sm")} ${t("Change the weeks")}</button>
        <button class="btn ghost icon sm noprint" data-act="er-more-menu" aria-haspopup="menu" title="${esc(t("Export or print"))}" aria-label="${esc(t("Export or print"))}">${I("more", "sm")}</button></div>
      ${missingHTML(r)}${topicsHTML(r, vp)}${leftHTML(c, r, vp, false)}</div></div>`;
  }
  // each part with its own count (never one number for all) and the one next step, as Home's cover has them
  // (home.js: St.examParts): under the weeks, and on a wide window as the first card beside the page. A step that is
  // "transcribe" or "download" is the Still missing line's own button, just above it.
  const makeAttrs = (c, r, k) => { const a = r.assessment; return `data-act="pg-make" data-kind="${k}" data-cid="${esc(c.id)}" data-key="${esc(a.key)}" data-name="${esc(a.name)}" data-weeks="${a.weeks.join(",")}" data-day="${esc(r.when.date || "")}" data-old="${OLD[k]}"`; };
  function stepBtn(c, r, vp, s, main) {
    const [icon, attrs] = { transcribe: ["download", 'data-act="er-get"'], download: ["download", 'data-act="er-get"'], videos: ["plus", makeAttrs(c, r, "videos")],
      finish: ["play", vp && s.it ? opens(vp.p, s.it) : ""], guide: ["plus", makeAttrs(c, r, "guide")], quiz: ["plus", makeAttrs(c, r, "quiz")],
      take: ["play", s.q ? `data-act="qz-play" data-id="${esc(s.q.id)}"` : ""] }[s.k] || [];
    if (!attrs) return "";
    const P = St.examParts;
    return `<button class="btn ${main ? "primary" : ""} xm-step noprint" ${attrs}>${I(icon, "sm")}<span>${esc(P.cap(P.stepText(s)))}</span></button>`;
  }
  function leftHTML(c, r, vp, side) {
    const P = St.examParts;
    if (!P || isOver(r.when)) return "";
    const meters = `<div class="h5-meters xm-meters">${P.parts(r, vp).map(P.meterHTML).join("")}</div>`;
    // (transcribing and downloading are the Still missing line's own button: not a second one, here or beside the page;
    // any other step is the page's one black button, in the row or beside the page, whichever shows)
    const s = P.stepOf(r, vp), btn = s && !["transcribe", "download"].includes(s.k) ? stepBtn(c, r, vp, s, true) : "";
    return side ? `<div class="card xm-left"><div class="er-h"><b>${t("What's left")}</b></div>${btn}${meters}</div>` : `<div class="xm-left-row">${meters}${btn}</div>`;
  }
  // a run of parts, each filled as far as it got (a week's lectures transcribed, its videos watched): [weight, 0..1]
  const partsHTML = (xs) => `<span class="xm-parts">${xs.map(([n, f]) => `<i style="flex:${n}"><b style="width:${Math.round(f * 100)}%"></b></i>`).join("")}</span>`;
  // its weeks, each a card with its topic: the plan's videos of that week watched, or else its lectures transcribed;
  // a final's many weeks only by number and topic. A card opens the week on the course page.
  function topicsHTML(r, vp) {
    const nos = r.assessment.weeks || [], m = r.material, many = nos.length > 4;
    const of = new Map(r.weeks.map((w) => [w.no, w]));
    const card = (no) => {
      const topic = (of.get(no) || {}).topic || t("Week {n}", { n: no });
      let state = "", bar = "";
      const vids = vp && !many ? vp.items.filter((it) => (it.weeks || []).includes(no)) : [];
      if (vids.length) {
        const seen = vids.filter(vp.seen).length;
        state = `<span class="xm-st" title="${esc(t("{seen} of {n} watched", { seen, n: vids.length }))}">${I("youtube", "xs")}${seen}/${vids.length}</span>`
          + (vp.likely.has(no) ? `<span class="xm-likely">${I("target", "xs")}${esc(t("Likely"))}</span>` : "");
        bar = partsHTML(vids.map((it) => [+it.minutes || 1, vp.seen(it) ? 1 : 0]));
      } else if (!many) {
        const days = m.days.filter((x) => x.week === no), files = m.files.filter((f) => f.week === no);
        const done = days.filter((x) => x.transcribed).length;
        if (days.length) {
          state = `<span class="xm-st" title="${esc(t.n(days.length, "{done} of {n} lecture transcribed", "{done} of {n} lectures transcribed", { done }))}">${I("lecture", "xs")}${done}/${days.length}</span>`;
          bar = partsHTML(days.map((x) => [1, x.transcribed ? 1 : 0]));
        } else if (files.length) state = `<span class="xm-st">${I("file", "xs")}${esc(t.n(files.length, "{n} file", "{n} files"))}</span>`;
      }
      return `<button class="xm-topic" data-act="xm-week" data-no="${no}"><span class="xm-no">${no}</span><span class="xm-topic-t"><b>${esc(St.cap ? St.cap(topic, "ui") : topic)}</b>${state ? `<span class="xm-state">${state}</span>` : ""}${bar}</span></button>`;
    };
    return nos.length ? `<div class="xm-topic-grid ${many ? "many" : ""}">${nos.map(card).join("")}</div>` : "";
  }
  // a part shown folded: its title opens it (kept open while the page is drawn again); dflt: open until closed once
  function fold(k, title, body, dflt) {
    if (!body) return "";
    const open = ER.open.has(k) || (!!dflt && !ER.shut.has(k));
    return `<div class="card xm-fold ${open ? "open" : ""}" data-fold="${k}"><button class="xm-fold-h" data-act="xm-fold" data-k="${k}" data-dflt="${dflt ? 1 : ""}" aria-expanded="${open}">
      <b>${esc(title)}</b><span class="spacer"></span>${I(open ? "chevron-up" : "chevron-down", "sm")}</button><div class="xm-fold-b" ${open ? "" : "hidden"}>${body}</div></div>`;
  }
  // what was taught before it (taught.py, without AI): how far class got by the last class before it, the files of its
  // weeks no recorded lecture showed, the class days recorded only in part, and the scope the lecturer said in class,
  // each with one click to use those weeks. Never "not examinable": a page may have been taught on the board, in a part
  // that wasn't recorded or in another section.
  const withHTML = (text, key, html) => esc(text).split(`{${key}}`).join(html);   // (t() leaves {key} for markup)
  function taughtHTML(c, r) {
    const k = r.taught; if (!k) return "";
    const a = r.assessment, out = [];
    const page = (x) => `<button class="link" data-act="pr-page" data-cid="${esc(c.id)}" data-id="${esc(x.id)}" data-page="${x.page}">${esc(t("{file} p.{page}", { file: x.name, page: x.page }))}</button>`;
    const use = (weeks, label) => `<button class="btn sm noprint" data-act="er-use-weeks" data-weeks="${weeks.join(",")}" title="${esc(t("{name} then covers {weeks}: every tool here uses them. “Change the weeks” undoes it.", { name: a.name, weeks: span(weeks) }))}">${esc(label)}</button>`;
    const why = t("Matched from the lecture screens, without AI. Unseen pages may still be taught.");
    if (k.reached) {
      const x = k.reached, last = k.last || {};
      // (the furthest page is often an older class's: the last one went back over earlier weeks before the exam, or
      // showed a formula sheet or another file of the same week; only a last class with no page recognised is "none")
      const line = k.left ? withHTML(t.n(k.left, "So far class has reached {page} ({day}), with {n} more class before it.", "So far class has reached {page} ({day}), with {n} more classes before it.", { day: dmw(x.date) }), "page", page(x))
        : last.date && last.date !== x.date ? (last.mapped
          ? withHTML(t("Class got furthest on {day}: {page}. The last class ({last}) went over earlier pages or other files.", { day: dmw(x.date), last: dmw(last.date) }), "page", page(x))
          : withHTML(t("By {day} class had reached {page}. No page of the course files was recognised in the classes after it.", { day: dmw(x.date) }), "page", page(x)))
          : withHTML(t("The last class before it ({day}) reached {page}.", { day: dmw(x.date) }), "page", page(x));
      const later = k.not_shown.length ? `<span class="dim">· ${esc(t("{files}: not seen in the recorded part", { files: t.list(k.not_shown.map((f) => f.name).concat(k.more ? [t.n(k.more, "{n} more", "{n} more")] : [])) }))}</span>` : "";
      out.push(`<div class="er-line er-taught" title="${esc(why)}">${I("video", "sm")}<span>${line}</span>${later}${k.suggest ? use(k.suggest, t("Use {weeks}", { weeks: span(k.suggest) })) : ""}</div>`);
    }
    if (k.short.length) {
      const days = k.short.map((x) => t("{day} ({minutes} of the usual {usual} min)", { day: dmw(x.date), minutes: x.minutes, usual: x.usual }));
      out.push(`<div class="er-line er-taught-gap dim sm">${I("info", "xs")}<span>${esc(t("Recorded only in part: {days}", { days: t.list(days) }))}</span></div>`);
    }
    if (k.unmapped.length) {
      out.push(`<div class="er-line er-taught-gap dim sm">${I("info", "xs")}<span>${esc(t("No page of the course files recognised on {days}", { days: t.list(k.unmapped.map((x) => dmw(x.date))) }))}</span></div>`);
    }
    for (const s of k.spoken || []) {
      const by = s.reached ? ` ${esc(t("(class had reached {file} p.{page} by then)", { file: s.reached.name, page: s.reached.page }))}` : "";
      const other = s.other_section ? ` <span class="pill other-sec" title="${esc(t("Heard in another section's lecture: dates and details may differ for your section"))}">${esc(s.other_section)}</span>` : "";
      out.push(`<div class="er-said-scope"><button class="er-item" data-act="alert-open" data-day="${esc(s.day_key)}" data-part="${s.part}" data-t="${s.t}" title="${esc(t("Read it in the transcript"))}">
          <span class="er-text">“${markHL(s.text || "", s.hl)}”</span>
          <span class="er-meta">${I("megaphone", "xs")} ${esc(t("Said in class on {day}: that is {weeks}", { day: dmw(s.date), weeks: span(s.weeks) }))}${by}${other}</span></button>
        ${s.use ? use(s.weeks, t("Use these weeks")) : ""}</div>`);
    }
    return out.join("");
  }
  // its weeks' lectures in the transcription queue (app.js S.queue): those being transcribed and those waiting, as
  // class days (a lecture's parts are one); before the queue says it, the room's count is taken as waiting
  const jobsOf = (r) => { const keys = new Set(r.material.days.map((x) => x.day_key)); return (S.queue || []).filter((j) => keys.has(j.day)); };
  function queued(r) {
    const run = new Set(), wait = new Set();
    jobsOf(r).forEach((j) => (j.stage === "queued" ? wait : run).add(j.day));
    run.forEach((d) => wait.delete(d));
    return { run: run.size, wait: run.size + wait.size ? wait.size : r.material.busy || 0 };
  }
  // the audio of its class days still to transcribe: as the course list has them, else as its own days say (an
  // exam's page can show days the list hasn't drawn yet)
  const todoAudio = (r) => r.material.todo.reduce((n, k) => n + (St.dayAudio(k) || (r.material.days.find((x) => x.day_key === k) || {}).duration_s || 0), 0);
  St.examTodoAudio = todoAudio;            // (Home's cover: its Transcribe button)
  // one line for what is still missing, with Transcribe missing lectures (nothing when all of it is here); once
  // pressed, what is queued or being transcribed, with Cancel
  function missingHTML(r) {
    if (isOver(r.when)) return "";              // (an exam that is over: hours of transcribing for nothing)
    const m = r.material, files = m.missing.filter((id) => !busyFile(id)), fetching = m.missing.length - files.length, q = queued(r);
    const lines = [q.run ? t.n(q.run, "{n} lecture being transcribed", "{n} lectures being transcribed") : "", q.wait ? t.n(q.wait, "{n} lecture queued", "{n} lectures queued") : "",
      fetching ? t.n(fetching, "Downloading {n} file…", "Downloading {n} files…") : ""].filter(Boolean).join(" · ");
    // (only those still waiting: one being transcribed goes on, its work kept; the queue's Stop is for it)
    const cancel = q.wait ? `<button class="btn sm noprint" data-act="er-cancel" title="${esc(t("Takes the waiting ones off the queue"))}">${I("x", "sm")} ${t("Cancel")}</button>` : "";
    const busy = lines ? `<div class="er-queued sm">${SPIN()}<span>${esc(lines)}</span>${cancel}</div>` : "";
    // weeks already taught with no lecture here, after the course's last one (a class held since the last sync): no
    // "everything is here" (a week without lectures before a recorded one had no class: a holiday)
    const d = (S.cd || {})[r.course.id], nos = new Set(r.assessment.weeks);
    const last = Math.max(0, ...((d && d.weeks) || []).filter((w) => (w.days || []).length).map((w) => w.no));   // (0: not on Panopto)
    const unseen = last ? r.weeks.filter((w) => nos.has(w.no) && w.no > last && (w.past || w.current) && !w.exam
      && !m.days.some((x) => x.week === w.no)).map((w) => w.no) : [];
    if (m.todo.length || files.length) {
      // (what is done with them is the button's: "Transcribe missing lectures")
      const what = [m.todo.length ? t.n(m.todo.length, "{n} lecture", "{n} lectures") : "", files.length ? t.n(files.length, "{n} file", "{n} files") : ""].filter(Boolean).join(" · ");
      const notHere = unseen.length ? `<div class="dim sm">${esc(t("No lecture of {weeks} is in IEUStudia yet.", { weeks: span(unseen) }))}</div>` : "";
      const audio = todoAudio(r);              // (5.3: the time its lectures take on this PC, in the button)
      return `<div class="er-missing xm-warn"><span class="er-ico warn">${I("download")}</span><div class="grow"><b>${esc(t("Still missing: {what}", { what }))}</b>${notHere}${busy}</div>
        <button class="btn primary noprint" data-act="er-get"${m.todo.length ? St.txTitle(audio) : ""}>${I("download", "sm")} ${m.todo.length ? t("Transcribe missing lectures") : t("Download missing files")}${m.todo.length ? St.txTag(audio) : ""}</button></div>`;
    }
    if (busy) return `<div class="er-missing xm-warn xm-busy"><span class="er-ico">${I("wave")}</span><div class="grow">${busy}</div></div>`;
    if (!m.lectures && !m.files.length) return `<div class="er-missing xm-warn"><span class="er-ico">${I("info")}</span><div class="grow dim">${esc(t("No lectures or files are listed for these weeks yet."))}</div></div>`;
    if (unseen.length) {
      return `<div class="er-missing xm-warn"><span class="er-ico">${I("info")}</span><div class="grow"><b>${esc(t("No lecture of {weeks} is in IEUStudia yet.", { weeks: span(unseen) }))}</b></div>
        <button class="btn noprint" data-act="sync" ${S.sync && S.sync.running ? "disabled" : ""}>${I("refresh", "sm")} ${t("Sync now")}</button></div>`;
    }
    return "";
  }
  // what to make for it, or open once it is made: videos, a study guide, a cheatsheet, a quiz, cards; and a chat. Make
  // opens the Make window set to it (mystudy.js "pg-make"; before 5.0's window: the dialog each one had, data-old).
  const KINDS = () => [["videos", t("Videos"), "youtube"], ["guide", t("Study guide"), "book"], ["sheet", t("Cheatsheet"), "sigma"], ["quiz", t("Quiz"), "list-checks"], ["cards", t("Cards"), "layers"]];
  const OF_KIND = { videos: ["videos"], guide: ["prep", "pack"], sheet: ["sheet"] };
  const planState = (s) => ({ done: t.c("plan", "ready"), running: t.c("plan", "running"), queued: t.c("plan", "queued"), error: t.c("plan", "error"), paused: t.c("plan", "paused") })[s] || s;
  const busyQ = (q) => ["running", "queued"].includes(q.status);
  const OLD = { videos: "er-videos", guide: "er-prep", sheet: "er-sheet", quiz: "er-quiz", cards: "fc-make" };
  const againHTML = (c, r, k) => { const a = r.assessment; return `<button class="btn ghost icon sm noprint" data-act="pg-make" data-kind="${k}" data-cid="${esc(c.id)}" data-key="${esc(a.key)}" data-name="${esc(a.name)}" data-weeks="${a.weeks.join(",")}" data-day="${esc(r.when.date || "")}"
      data-old="${OLD[k]}" title="${esc(t("Make a new one"))}" aria-label="${esc(t("Make a new one"))}">${I("plus", "sm")}</button>`; };
  // each kind's picture (covers.js): a study guide made in full is the study pack's
  const picOf = (c, k, p) => (Cv() ? Cv().kind(k === "guide" ? (p && p.kind === "pack" ? "pack" : "prep") : k, c) : "");
  function kindCard(c, r, [k, name, icon], main) {
    const a = r.assessment, cards = r.practice.cards || {};
    const make = (old, extra = "") => `<button class="btn ${main ? "primary" : ""} sm noprint" data-act="pg-make" data-kind="${k}" data-cid="${esc(c.id)}" data-key="${esc(a.key)}" data-name="${esc(a.name)}"
      data-weeks="${a.weeks.join(",")}" data-day="${esc(r.when.date || "")}" data-old="${old}" ${extra} ${St.create || St.make ? "" : St.aiBtn(canAI(), true)}>${I("plus", "sm")} ${t("Make")}</button>`;     // (the Make window says itself what needs the AI)
    const again = againHTML(c, r, k);
    let st = "", act = "", bar = "", made = null;
    if (OF_KIND[k]) {
      const p = made = r.condensed.find((x) => OF_KIND[k].includes(x.kind || "videos"));
      if (p) {
        st = [k === "guide" ? (p.kind === "pack" ? t.c("guide", "full") : t.c("guide", "short")) : "", span(p.weeks), p.status === "done" ? "" : planState(p.status)].filter(Boolean).join(" · ");
        act = `<button class="btn ${main ? "primary" : ""} sm" data-act="plan-open" data-id="${esc(p.id)}">${t("Open")}</button>${again}`;
      } else act = make({ videos: "er-videos", guide: "er-prep", sheet: "er-sheet" }[k]);
    } else if (k === "quiz") {
      const q = made = r.practice.quizzes[0];
      if (!q) act = make("er-quiz");
      else {
        st = q.status === "done" ? (q.best ? t("Best: {score} of {total}", { score: score(q.best.score), total: q.best.total }) : t("not taken yet")) : busyQ(q) ? t("being written") : planState(q.status);
        if (q.status === "done" && q.best && q.best.total) bar = `<span class="bar"><i style="width:${Math.round(100 * q.best.score / q.best.total)}%"></i></span>`;
        act = (q.status === "done" ? `<button class="btn ${main ? "primary" : ""} sm" data-act="qz-play" data-id="${esc(q.id)}">${q.tries ? t("Practise again") : t("Practise")}</button>`
          : busyQ(q) ? SPIN() : `<button class="btn sm" data-act="plan-resume" data-id="${esc(q.id)}">${t("Resume")}</button>`) + again;
      }
    } else if (cards.total) {
      made = cards;
      st = [t.n(cards.total, "{n} card", "{n} cards"), cards.due ? t.n(cards.due, "{n} due today", "{n} due today") : ""].filter(Boolean).join(" · ");
      if (cards.learnt) bar = `<span class="bar"><i style="width:${Math.round(100 * cards.learnt / cards.total)}%"></i></span>`;
      act = `<button class="btn ${main ? "primary" : ""} sm" data-act="er-cram" title="${esc(t("Go through all these weeks' flashcards, due or not. Their schedule doesn't change."))}">${t("Start")}</button>${again}`;
    } else act = make("fc-make");
    return `<div class="card xm-kind ${k}" data-made="${made ? 1 : 0}">${picOf(c, k, made)}<div class="xm-kind-body"><div class="xm-kind-text"><b><span class="xm-ki">${I(icon, "sm")}</span>${esc(name)}</b>${st ? `<small>${esc(st)}</small>` : ""}${bar}</div>
      <div class="xm-kind-acts">${act}</div></div></div>`;
  }
  // the exam's video plan, once made (plans.js keeps it in S.planCache; load() reads it again): its videos without the
  // backups that hang under another, the blocked channels' left out as its page does; which are watched; the weeks
  // whose topics the lecturer said will be in it
  const isLec = (it) => it.kind === "lecture";
  const videoOf = (r) => r.condensed.find((x) => (x.kind || "videos") === "videos");
  function videoPlan(r) {
    const p = videoOf(r), full = p && p.status === "done" ? (S.planCache || {})[p.id] : null;
    if (!full || !full.result) return null;
    const marks = full.marks || {};
    // (in its page's order, plans.js resultHTML: the blocked channels' first, then the backups of a video still there;
    // a backup of a blocked video is one of its own. My study counts the same: practice.py _watched)
    let items = full.result.items || [];
    if (St.yt && St.yt.hidden && !St.yt.showHidden(full)) items = items.filter((it) => isLec(it) || !St.yt.hidden(it));
    const main = new Set(items.filter((it) => it.role !== "alternative").map((it) => it.n));
    items = items.filter((it) => !(it.role === "alternative" && main.has(it.alternative_to)));
    const told = new Set((full.result.likely || []).flatMap((x) => x.concepts || []));
    const likely = new Set(items.filter((it) => (it.concepts || []).some((k) => told.has(k))).flatMap((it) => it.weeks || []));
    return { p: full, items, likely, seen: (it) => !!marks["v:" + it.n] };
  }
  function fetchPlan(room) {
    const p = videoOf(room);
    if (!p || p.status !== "done") return;
    call("plan_get", p.id).then((x) => {
      if (!x.ok) return;
      (S.planCache = S.planCache || {})[p.id] = x.plan;
      if (S.view.name === "exam" && ER.room === room) renderView();
    });
  }
  // a video opens where its part begins (YouTube, or the player for the lecturer's own recording), as on its plan's page
  const opens = (p, it) => (isLec(it)
    ? `data-act="plan-lecture" data-id="${esc(p.id)}" data-day="${esc(it.day_key)}" data-part="${esc(it.part)}" data-from="${esc(it.start)}" data-until="${esc(it.end)}"`
    : `data-act="url" data-url="${esc(it.url || "")}"`);
  const mins = (m) => { const h = Math.floor(m / 60); return !h ? t("{m} min", { m }) : m % 60 ? t("{h} h {m} min", { h, m: m % 60 }) : t("{h} h", { h }); };
  // a video's picture: YouTube's own (as its plan's page shows it), over the kind's picture when it doesn't come; the
  // lecturer's recording on the course's cover
  function tileHTML(c, p, it) {
    const lec = isLec(it), title = lec ? t("Your lecture of {date}, part {n}", { date: dmw(it.date), n: it.part }) : it.title || "";
    const pic = lec ? (Cv() ? Cv().art(c, true) : "") : `${picOf(c, "videos")}${it.video ? `<img src="${it.thumb ? esc(it.thumb) : `https://i.ytimg.com/vi/${encodeURIComponent(it.video)}/mqdefault.jpg`}" alt="" loading="lazy">` : ""}`;
    return `<button class="xm-tile" ${opens(p, it)}><span class="xm-thumb ${lec ? "own" : ""}">${pic}<span class="xm-play">${I("play", "sm")}</span>
        ${it.minutes ? `<span class="xm-len">${esc(t("{m} min", { m: it.minutes }))}</span>` : ""}${lec ? `<span class="xm-own">${I("cap", "xs")}${esc(t("Your lecturer"))}</span>` : ""}</span>
      <b>${esc(title)}</b>${it.why ? `<small>${esc(it.why)}</small>` : ""}</button>`;
  }
  function videosHTML(c, r, vp, main) {
    const rest = vp.items.filter((it) => !vp.seen(it)), next = rest[0];
    const left = Math.round(rest.reduce((n, it) => n + (+it.minutes || 0), 0));
    const said = [t("{seen} of {n} watched", { seen: vp.items.length - rest.length, n: vp.items.length }), left ? t("{time} left", { time: mins(left) }) : ""].filter(Boolean).join(" · ");
    return `<div class="card xm-kind videos" data-made="1"><div class="xm-vids-h"><span class="xm-ki">${I("youtube")}</span><div class="xm-kind-text"><b>${esc(t("Videos"))}</b><small>${esc(said)}</small></div>
        <div class="xm-kind-acts"><button class="btn sm" data-act="plan-open" data-id="${esc(vp.p.id)}">${I("list-checks", "sm")} ${t("All videos")}</button>
        ${next ? `<button class="btn ${main ? "primary" : ""} sm" ${opens(vp.p, next)}>${I("play", "sm")} ${t("Continue")}</button>` : ""}${againHTML(c, r, "videos")}</div></div>
      <div class="xm-tiles">${(rest.length ? rest : vp.items).slice(0, 3).map((it) => tileHTML(c, vp.p, it)).join("")}</div></div>`;
  }
  function kindsHTML(c, r, vp) {
    const m = r.material, missing = !isOver(r.when) && (m.todo.length || m.missing.length), k = KINDS();
    // (the next step's button above is the black one when there is one: not a second here)
    const P = St.examParts, s = P && !isOver(r.when) ? P.stepOf(r, vp) : null, stepped = !!s && !!stepBtn(c, r, vp, s, true) && !["transcribe", "download"].includes(s.k);
    const main = !missing && !stepped;
    return `<div class="xm-kinds noprint">${isOver(r.when) ? `<h2>${t("Go over it")}</h2>` : ""}
      ${vp && vp.items.length ? videosHTML(c, r, vp, main) : kindCard(c, r, k[0], main)}
      <div class="xm-kind-grid">${k.slice(1).map((x) => kindCard(c, r, x, false)).join("")}</div></div>`;
  }
  // the ask bar at the page's foot: a question typed here starts a chat on this exam and is sent at once
  function askHTML(r) {
    const ai = S.system.ai || {}, read = r.material.days.filter((x) => x.any_done).length, name = r.assessment.name;
    const why = read ? "" : t("Transcribe a lecture of these weeks first: then you can ask {ai} about it.", { ai: St.aiName() });
    const off = !ai.available ? St.aiBtn(false) : St.whyOff(why);
    const ideas = [t("What will be in it?"), r.assessment.kind === "quiz" ? t("Give me one like the quiz") : t("Give me one like the exam")];
    return `<div class="xm-dock noprint"><div class="xm-ask-bar">${I("chat")}
      <input id="xm-ask-in" class="xm-ask-in" data-act="xm-ask" value="${esc(ER.ask || "")}" placeholder="${esc(t("Ask anything about {name}", { name }))}" aria-label="${esc(t("Ask about {name}", { name }))}" autocomplete="off" spellcheck="false">
      ${ideas.map((q) => `<button class="xm-idea" data-act="xm-idea" data-q="${esc(q)}" ${off}>${esc(q)}</button>`).join("")}
      <button class="xm-send" data-act="er-ask" ${off} title="${esc(!ai.available ? St.aiHint() : why)}" aria-label="${esc(t("Ask about {name}", { name }))}">${I("arrow-right")}</button></div></div>`;
  }
  function markHL(text, hl) {
    if (!hl || !(hl[1] > hl[0])) return esc(text);
    return esc(text.slice(0, hl[0])) + `<mark>${esc(text.slice(hl[0], hl[1]))}</mark>` + esc(text.slice(hl[1]));
  }
  // what the lecturer said about it, then what was stressed in its weeks: at most five lines, the rest one click away
  const SAID_SHOWN = 5;
  const GET_ASK = 6;                 // Get ready asks first above this many lectures (a quiz's two weeks: fewer)
  function saidHTML(c, r) {
    const said = (a) => {
      const lecture = a.source === "lecture";
      const target = lecture ? `data-day="${esc(a.day_key)}" data-part="${a.part}" data-t="${a.t}"` : `data-cid="${esc(c.id)}" data-ann="${esc(a.announcement_id)}"`;
      const meta = lecture ? `${I("video", "xs")} ${esc(t("Lecture"))} · ${esc(dmw(a.date))}${a.part ? ` · ${esc(t("part {n}", { n: a.part }))}` : ""} · ${esc(a.ts || "")}${a.other_section
        ? ` <span class="pill other-sec" title="${esc(t("Heard in another section's lecture: dates and details may differ for your section"))}">${esc(a.other_section)}</span>` : ""}`
        : `${I("megaphone", "xs")} ${esc(t("Announcement"))} · ${esc(dmw(a.date))}`;
      return `<button class="er-item" data-act="alert-open" ${target}><span class="er-text">${lecture ? "“" : `<b>${esc(a.title || "")}</b>: `}${markHL(a.text || "", a.hl)}${lecture ? "”" : ""}</span>
        <span class="er-meta">${meta}</span></button>`;
    };
    const stressed = (s) => `<button class="er-item" data-act="alert-open" data-day="${esc(s.day_key)}" data-part="${s.part}" data-t="${s.t}" title="${esc(t("Read it in the transcript"))}">
        <span class="er-text">${s.kind === "exam" ? `<span class="pill due">${I("cap")}${esc(t("About the exam"))}</span> ` : ""}“${markHL(s.text || "", s.hl)}”</span>
        <span class="er-meta">${I("video", "xs")} ${s.week ? `${esc(t("Week {n}", { n: s.week }))} · ` : ""}${esc(dmw(s.day))} · ${esc(t("part {n}", { n: s.part }))} · ${esc(s.ts || "")}${s.n > 1 ? ` · ${esc(t.n(s.n, "said {n} time", "said {n} times"))}` : ""}</span></button>`;
    const all = [...r.said.map(said), ...r.stressed.map(stressed)];
    if (!all.length) return "";
    const more = ER.allStressed ? 0 : Math.max(0, all.length - SAID_SHOWN);
    return `<div class="card er-card xm-said"><div class="er-h"><b>${t("Your lecturer said")}</b></div>${all.slice(0, all.length - more).join("")}
      ${more ? `<button class="link noprint er-more" data-act="er-more">${esc(t.n(more, "Show {n} more", "Show {n} more"))}</button>` : ""}</div>`;
  }
  function practiceHTML(c, r) {
    const p = r.practice, w = p.mastery || {}, cards = p.cards || {}, named = (r.assessment.los || []).length > 0;
    const tried = (w.los || []).filter((x) => x.status !== "untested"), untested = named ? (w.los || []).filter((x) => x.status === "untested") : [];
    const topics = (w.topics || []).filter((x) => x.status !== "solid" && x.right < x.tried).slice(0, 4);
    const skill = (key, label, text, x) => (St.mistakes && St.mistakes.skillRow ? St.mistakes.skillRow(c, { mistakes: p.mistakes }, key, label, text, x)
      : `<div class="mq-skill"><div class="mq-skill-h">${label ? `<span class="lo-no">${esc(label)}</span>` : ""}<span class="grow">${esc(text || "")}</span><span class="dim sm">${esc(t("{right} of {n} right", { right: score(x.right), n: x.tried }))}</span></div></div>`);
    const rows = [...tried.map((x) => skill(`er:lo:${x.no}`, `LO${x.no}`, x.text, x)), ...topics.map((x) => skill(`er:tp:${x.name}`, "", x.name, x))].join("");
    // (as the Practice tab shows them: one being written, one stopped or failed with Resume, one to play)
    const busyQ = (q) => ["running", "queued"].includes(q.status);
    const quizState = (q) => (q.status === "done" ? (q.best ? ` · ${esc(t("Best: {score} of {total}", { score: score(q.best.score), total: q.best.total }))}` : q.tries ? "" : ` · ${esc(t("not taken yet"))}`)
      : busyQ(q) ? ` · ${esc(t("being written"))}` : "");
    const quizWhy = (q) => (q.status === "done" || busyQ(q) ? "" : `<div class="sm">${q.status === "error" ? `<span class="err-txt">${I("alert-circle", "xs")} ${esc(q.error || t("failed"))}</span>` : esc(q.message ? t(q.message) : t("Stopped"))}</div>`);
    const quiz = (q) => `<div class="er-q ${q.status === "done" ? "" : "noprint"}"><div class="grow"><b>${esc(q.title || t("Practice quiz"))}</b><div class="dim sm">${esc(span(q.weeks))}${q.focus ? ` · ${esc(t("for {name}", { name: q.focus }))}` : ""}${quizState(q)}</div>${quizWhy(q)}</div>
      ${q.status === "done" ? `<button class="btn sm noprint" data-act="qz-play" data-id="${esc(q.id)}">${I("play", "sm")} ${q.tries ? t("Practise again") : t("Practise")}</button>`
        : busyQ(q) ? `<span class="dim sm">${SPIN()}</span>` : `<button class="btn sm noprint" data-act="plan-resume" data-id="${esc(q.id)}">${I("retry", "sm")} ${t("Resume")}</button>`}</div>`;
    const cardLine = cards.total ? [t.n(cards.total, "{n} flashcard from these weeks", "{n} flashcards from these weeks"), cards.due ? t.n(cards.due, "{n} due today", "{n} due today") : "",
      cards.learnt ? t.n(cards.learnt, "{n} learnt", "{n} learnt") : ""].filter(Boolean).join(" · ") : t("No flashcards from these weeks yet.");
    return `<div class="card er-card"><div class="er-h">${I("target", "sm")}<b>${t("How well you know it")}</b></div>
      ${rows ? `<p class="dim sm er-sub">${esc(t("From your answers in its quizzes: counts, with recent ones counting more."))}</p><div class="mq-skills">${rows}</div>`
        : `<p class="dim sm er-sub">${esc(p.quizzes.length ? t("Take one of its quizzes: then this shows, per learning outcome, where you lose points.") : t("No quiz on these weeks yet. Take one and this shows, per learning outcome, where you lose points."))}</p>`}
      ${untested.length ? `<div class="mq-sub">${t("Not tested yet")}</div><div class="mq-skills">${untested.map((x) => `<div class="mq-skill"><div class="mq-skill-h"><span class="grow" title="LO${x.no}">${esc(x.text || "")}</span>
          <button class="btn ghost sm noprint" data-act="mq-quiz-lo" data-cid="${esc(c.id)}" data-key="${esc(r.assessment.key)}" data-no="${x.no}" data-text="${esc(x.text || "")}" ${St.aiBtn(canAI(), true)}>${t("Quiz this LO")}</button></div></div>`).join("")}</div>` : ""}
      ${p.missed ? `<div class="er-note">${I("retry", "sm")}<span>${esc(t.n(p.missed, "{n} question you missed is still open.", "{n} questions you missed are still open."))}</span> <button class="link noprint" data-act="er-practice" data-cid="${esc(c.id)}">${t("Go over them")}</button></div>` : ""}
      ${p.quizzes.length ? `<div class="mq-sub ${p.quizzes.slice(0, 5).some((q) => q.status === "done") ? "" : "noprint"}">${t("Its quizzes")}</div>${p.quizzes.slice(0, 5).map(quiz).join("")}` : ""}
      <div class="er-note">${I("layers", "sm")}<span>${esc(cardLine)}</span></div></div>`;
  }
  // what was already made for it: its videos, guides and sheets, and its quizzes (plain rows, as My study has them)
  function madeHTML(c, r) {
    const items = [...r.condensed.map((p) => ({ ...p, course_id: c.id })), ...r.practice.quizzes.map((q) => ({ ...q, kind: "quiz", course_id: c.id }))]
      .sort((x, y) => String(y.created_at || "").localeCompare(String(x.created_at || "")));
    if (!items.length) return "";
    const row = St.madeRow || ((x) => `<button class="er-item row" data-act="${x.kind === "quiz" ? "qz-play" : "plan-open"}" data-id="${esc(x.id)}"><span class="er-text"><b>${esc(x.title || x.kind)}</b></span></button>`);
    return `<div class="card er-card xm-made"><div class="er-h"><b>${t("What you already made")}</b></div><div class="my-rows">${items.map((x) => row(x, false)).join("")}</div></div>`;
  }
  function weeksHTML(c, r) {
    const nos = new Set(r.assessment.weeks), m = r.material;
    const weeks = r.weeks.filter((w) => nos.has(w.no));
    if (!weeks.length) return "";
    const day = (x) => `<div class="er-day"><input type="checkbox" class="check noprint" data-act="er-read" data-day="${esc(x.day_key)}" ${x.read ? "checked" : ""} ${x.any_done ? "" : "disabled"} title="${esc(t.c("state", "Read"))}" aria-label="${esc(t.c("state", "Read"))}">
        <span class="er-print-tick">${x.read ? "☑" : "☐"}</span>
        ${x.any_done ? `<button class="link" data-act="open-day" data-day="${esc(x.day_key)}">${esc(x.kind_label || t("Lecture"))} · ${esc(dmw(x.date))}</button>` : `<span>${esc(x.kind_label || t("Lecture"))} · ${esc(dmw(x.date))}</span>`}
        <span class="dim sm">${esc(x.transcribed ? (x.read ? t.c("state", "Read") : t("Transcribed")) : x.busy ? t("being transcribed") : x.live ? t("Being recorded") : x.any_done ? t("partly transcribed") : t("not transcribed"))}</span></div>`;
    const file = (f) => `<div class="er-file"><span class="er-print-tick">${f.downloaded ? "☑" : "☐"}</span>${I("file-text", "xs")}<button class="link" data-act="mat-open" data-id="${esc(f.id)}">${esc(f.name || f.title)}</button>
        <span class="dim sm">${esc(f.downloaded ? "" : busyFile(f.id) ? t("downloading…") : t("not on this PC"))}${f.tied ? ` ${esc(t("· tied to it"))}` : ""}</span></div>`;
    const tied = m.files.filter((f) => f.week == null);
    const has = (w) => m.days.some((x) => x.week === w.no) || m.files.some((f) => f.week === w.no);
    // (a final's weeks still ahead: one line; an exam week has no class to wait for)
    const empty = weeks.filter((w) => !has(w) && !w.exam).map((w) => w.no);
    return `<div class="card er-card er-weeks"><div class="er-h">${I("calendar", "sm")}<b>${t("Its weeks")}</b>
        ${m.readable ? `<span class="dim sm">${esc(t("Lectures read: {done} of {n}", { done: m.read, n: m.readable }))}</span>` : ""}</div>
      ${weeks.filter(has).map((w) => `<div class="er-week">
        <div class="er-week-h"><b>${esc(t("Week {n}", { n: w.no }))}</b><span class="grow">${esc(St.cap ? St.cap(w.topic || "", "ui") : w.topic || "")}</span><span class="dim sm">${esc(dmw(w.start))}</span></div>
        ${m.days.filter((x) => x.week === w.no).map(day).join("")}${m.files.filter((f) => f.week === w.no).map(file).join("")}</div>`).join("")}
      ${empty.length ? `<div class="er-week dim sm er-none">${esc(t("Nothing yet for {weeks}.", { weeks: span(empty) }))}</div>` : ""}
      ${tied.length ? `<div class="er-week"><div class="er-week-h"><b>${esc(t("Other and announcement files"))}</b></div>${tied.map(file).join("")}</div>` : ""}</div>`;
  }
  // the evening before, with the background checks off: offer them once (a reminder comes when the app is closed)
  function trayHTML(r) {
    const app = (S.boot || {}).app || {};
    if (!app.onboarded || app.tray !== false || window.LS_LINUX || r.when.days == null || (r.when.days < 0 && !thisWeek(r.when)) || r.when.days > 1) return "";
    try { if (localStorage.getItem("studia-room-tray") === "1") return ""; } catch (e) { /* private mode */ }
    return `<div class="callout info noprint er-tray">${I("info")}<div class="grow">${esc(t("Background checks are off, so no reminder comes while IEUStudia is closed. Turn them on to hear about new lectures, announcements and your next quiz."))}
      <div class="er-tray-acts"><button class="btn sm" data-act="er-tray-on">${t("Turn them on")}</button><button class="btn ghost sm" data-act="er-tray-no">${t("Not now")}</button></div></div></div>`;
  }

  // ------------------------------------------------------------------ the page
  function view(v) {
    const c = St.findCourse(v.courseId);
    if (!c) return `<div class="view-inner">${St.emptyHTML("book", t("Course not found"), "")}</div>`;
    if (ER.error) {
      return `<div class="view-inner er-page">${St.emptyHTML("cap", ER.gone ? t("This assessment is no longer in the course's plan.") : ER.error, "")}
        <div class="er-center"><button class="btn" data-act="er-back">${I("arrow-left", "sm")} ${t("Back")}</button>${ER.gone ? "" : ` <button class="btn" data-act="er-reload">${t("Try again")}</button>`}</div></div>`;
    }
    const r = ER.room;
    if (!r || r.course.id !== v.courseId) return `<div class="view-inner er-page">${skeleton()}</div>`;
    const k = r.taught || {}, suggest = !!(k.suggest || (k.spoken || []).some((s) => s.use));      // (a better guess at its weeks: open)
    const los = (r.assessment.los || []).map((l) => `<div class="er-lo"><span title="LO${l.no}">${esc(l.en || l.tr || "")}</span></div>`).join("");
    // (a final's page: What do I need on the final?, finals.js; the grades typed there stay on this PC)
    const grade = r.assessment.kind === "final" && !isOver(r.when) && St.finals ? `<div class="card xm-grade noprint">${St.finals.gradeBtn(c.id)}</div>` : "";
    const vp = videoPlan(r), side = leftHTML(c, r, vp, true) + grade + saidHTML(c, r) + madeHTML(c, r);
    // (the page is in the course's tone: its cover, its week cards and bars take the course's colour; side: what the
    // lecturer said and what was made, beside the page on a wide window, under its kinds on a narrower one)
    return `<div class="view-inner er-page xm-page tone" style="--h:${St.hue ? St.hue(c) : 220}">
      <div class="xm-main">${headHTML(c, r, vp)}${trayHTML(r)}${kindsHTML(c, r, vp)}</div>
      ${side ? `<div class="xm-side">${side}</div>` : ""}
      <div class="xm-rest">${fold("taught", t("What was taught before it"), taughtHTML(c, r), suggest)}
      ${fold("know", t("How well you know it"), practiceHTML(c, r))}
      ${fold("weeks", t("Its weeks"), weeksHTML(c, r))}
      ${fold("los", t("Learning outcomes"), los ? `<div class="er-los">${los}</div>` : "")}
      ${St.sq ? St.sq.line(c) : ""}</div>${askHTML(r)}</div>`;
  }
  // a question typed into the ask bar, into the new chat's box (when the chat could not be started to send it)
  function typeIn(q) {
    if (!q || !S.chat) return;
    S.chat.input = q;
    const box = document.getElementById("chat-input");
    if (box && typeof box.value === "string") { box.value = q; box.dispatchEvent(new Event("input", { bubbles: true })); box.focus(); }
  }
  // ------------------------------------------------------------------ dialogs: the weeks, the day
  function weeksDialog() {
    const r = ER.room; if (!r) return;
    const a = r.assessment;
    ER.pick = new Set(ER.pick || a.weeks);
    const back = ["yours", "chat"].includes(a.weeks_from) ? (a.covers.length ? t("Back to the announced weeks ({weeks})", { weeks: span(a.covers) }) : t("Back to the guessed weeks ({weeks})", { weeks: span(a.guessed) })) : "";
    St.modal(`<h2>${I("layers")} ${t.html("Which weeks does {name} cover?", { name: a.name })}</h2>
      <p class="lead">${esc(t("Everything made for it uses these weeks."))}</p>
      <div class="pk-weeks er-pick">${r.weeks.map((w) => `<button type="button" class="pk-wk ${ER.pick.has(w.no) ? "on" : ""} ${w.current ? "now" : ""}" data-act="er-wk" data-no="${w.no}" title="${esc(w.topic || "")}"><b>${t("Week {n}", { n: w.no })}</b><span>${esc(w.topic || "—")}</span></button>`).join("")}</div>
      <div class="actions">${back ? `<button class="btn ghost" data-act="er-weeks-reset">${esc(back)}</button><span class="spacer"></span>` : ""}
        <button class="btn" data-act="modal-close">${t("Cancel")}</button><button class="btn primary" data-act="er-weeks-save" ${ER.pick.size ? "" : "disabled"}>${t("Save")}</button></div>`);
  }
  function dayDialog() {
    const r = ER.room; if (!r) return;
    const w = r.when;
    St.modal(`<h2>${I("calendar")} ${t.html("When is {name}?", { name: r.assessment.name })}</h2>
      ${["midterm", "final"].includes(r.assessment.kind) ? `<p class="lead">${esc(t("IEULearn's exam schedule has midterm and final days."))}</p>` : ""}
      <div class="field"><label for="er-day-in">${t("Day")}</label><input class="input" type="date" id="er-day-in" value="${esc(w.date || "")}"></div>
      <div class="actions">${w.from === "yours" ? `<button class="btn ghost" data-act="er-day-clear">${t("Forget the day I set")}</button><span class="spacer"></span>` : ""}
        <button class="btn" data-act="modal-close">${t("Cancel")}</button><button class="btn primary" data-act="er-day-save">${t("Save")}</button></div>`);
  }
  async function saved(r) {
    if (!r.ok) { toast(r.error, "error"); return; }
    St.closeModal();
    ER.room = r.room; ER.pick = null;
    renderView();
    if (St.reloadCourse) St.reloadCourse(ER.cid);       // (Home's Coming up and the course page's top: the new day)
    if (St.examWeeksChanged) St.examWeeksChanged();     // (a chat's weeks card beside it asks again: chatactions.js)
  }

  // ------------------------------------------------------------------ wiring
  St.views.exam = view;
  // the page's name first, the course's code after it (cut with "…" when the bar is full: Turkish at 1024 px cut the
  // name to "Sınav…"; the code is on the page itself too)
  St.crumbs.exam = (v) => {
    const c = St.findCourse(v.courseId), r = ER.room && ER.room.course.id === v.courseId ? ER.room : null;
    return `<button class="btn ghost sm" data-act="er-back">${I("arrow-left", "sm")} ${t("Back")}</button> ${r ? esc(r.assessment.name) : ""}${c ? ` <span class="dim">· ${esc(c.code)}</span>` : ""}`;
  };
  St.onGo.exam = (v) => {
    if (ER.cid !== v.courseId || ER.key !== (v.key || "")) ER.allStressed = false;
    ER.cid = v.courseId; ER.key = v.key || "";
    foldsFor(ER.cid, ER.key);
    if (!S.cd[v.courseId]) call("course_detail", v.courseId).then((r) => { if (r.ok && !S.cd[v.courseId]) S.cd[v.courseId] = r.course; });   // (its files open from here)
    load(v.courseId, v.key || "");
  };
  St.openReady = open;               // (Get ready's way in: notifications, a chat's action)
  St.examroom = { open, load, when: whenParts, state: ER };      // (when: the course page's next row)
  St.inputActs = (St.inputActs || []).concat(["er-read"]);      // its read ticks: app.js passes their clicks on
  // the ask bar: what is typed stays while the page is drawn again; Enter asks
  (St.inputs = St.inputs || {})["xm-ask"] = (el) => { ER.ask = el.value; };
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.isComposing || !e.target || e.target.id !== "xm-ask-in") return;
    e.preventDefault();
    const send = document.querySelector(".xm-send"); if (send) send.click();     // (as a click: a greyed-out one says why)
  });
  // a video's picture that doesn't come (offline): the kind's picture under it shows instead
  document.addEventListener("error", (e) => { const x = e.target; if (x && x.tagName === "IMG" && x.parentElement && x.parentElement.classList.contains("xm-thumb")) x.remove(); }, true);
  // what changes the room: a lecture transcribed or queued, a file in, a quiz or sheet made
  const onCourses = St.onEvents.courses;
  St.onEvents.courses = (e) => { if (onCourses) onCourses(e); reloadSoon(); };
  const onMaterial = St.onEvents.material;
  St.onEvents.material = (e) => {
    if (onMaterial) onMaterial(e);
    if (S.view.name === "exam" && ER.room && ER.room.material.files.some((f) => f.id === e.id)) { if (e.state === "done") reloadSoon(); else renderView(); }
  };
  St.onPracticed = (cid) => { if (cid === ER.cid) reloadSoon(); };        // a flashcard sitting or a quiz try ended (practice.js)
  const onPlan = St.onEvents.plan;
  St.onEvents.plan = (e) => { if (onPlan) onPlan(e); if (e && ["done", "error", "queued", "paused"].includes(e.status)) reloadSoon(); };
  // the transcription queue changed: its line ("1 lecture queued") drawn again when its weeks' part of it changed
  let queueWas = "";
  const onQueue = St.onEvents.queue;
  St.onEvents.queue = (e) => {
    if (onQueue) onQueue(e);
    if (S.view.name !== "exam" || !ER.room) return;
    const q = JSON.stringify(jobsOf(ER.room).map((j) => [j.id, j.stage === "queued"]));
    if (q !== queueWas) { queueWas = q; renderView(); reloadSoon(); }      // (one done or cancelled: its counts again)
  };
  // Transcribe missing lectures and Cancel take each other's place when the line is drawn again: the keyboard goes on
  // from the one that came, not from the top of the window (for a few seconds: the queue's line can come a moment
  // later; not when the student has moved on to something else meanwhile)
  const focusNext = (act, from) => { ER.focusTo = { act, from, until: Date.now() + 5000 }; };
  St.after = St.after || {};
  const afterExam = St.after.exam;
  St.after.exam = (v) => {
    if (afterExam) afterExam(v);
    const f = ER.focusTo, a = document.activeElement;
    if (!f) return;
    const ours = !a || a === document.body || (a.dataset && a.dataset.act === f.from);
    if (Date.now() > f.until || !ours) { ER.focusTo = null; return; }
    const b = document.querySelector(`#view [data-act="${f.act}"]`);
    if (b && !b.disabled) { b.focus({ preventScroll: true }); ER.focusTo = null; }
  };

  Object.assign(A, {
    "ready-open": (el) => open(el.dataset.cid, el.dataset.key || el.dataset.name),
    "er-back": () => { const b = ER.back; go(b && b.name && b.name !== "exam" ? b : { name: "course", courseId: ER.cid }); },
    "er-reload": () => load(ER.cid, ER.key),
    "er-print": () => window.print(),
    // its export and print, in one ⋯ menu beside Change the weeks
    "er-more-menu": (el) => St.menu && St.menu(el, [{ id: "export", icon: "archive", label: t("Export for AI chat"), run: () => A["er-export"]() },
      { id: "print", icon: "file", label: t("Print or save as PDF"), run: () => window.print() }]),
    // Transcribe missing lectures undone: its weeks' lectures leave the queue
    "er-cancel": async (el) => {
      if (el) el.disabled = true;
      const r = await call("exam_cancel", ER.cid, ER.key);
      if (!r.ok) { if (el) el.disabled = false; toast(r.error, "error"); return; }
      focusNext("er-get", "er-cancel");
      load(ER.cid, ER.key, true);
    },
    "er-more": () => { ER.allStressed = true; renderView(); },
    "er-get": async (el) => {
      // many lectures at once (a final's whole term): hours of transcribing, so asked first (with Windows' lid line:
      // a finals week's night run starts here)
      const todo = ER.room ? ER.room.material.todo.length : 0, audio = todo > GET_ASK ? todoAudio(ER.room) : 0;
      if (todo > GET_ASK && !(await St.ask({ title: t.n(todo, "Transcribe {n} class day of {course} on this PC?", "Transcribe {n} class days of {course} on this PC?", { course: (St.findCourse(ER.cid) || {}).code || "" }),
        text: St.longBatchText(audio), keep: [St.txSpan(audio)], ok: t("Transcribe missing lectures") }))) return;
      el.disabled = true;
      const r = await call("exam_get_everything", ER.cid, ER.key);
      if (!r.ok) { el.disabled = false; toast(r.error, "error"); return; }
      // (what was queued, the Still missing line says itself from now on: "1 lecture queued · Cancel")
      if (!r.lectures && !r.files && !(r.unknown || r.needs_section)) toast(t("Nothing new to get: the rest is on its way."), "info");
      if (St.sectionLeftOut) St.sectionLeftOut((St.findCourse(ER.cid) || {}).code || "", { unknown: r.unknown || 0, needs_section: !!r.needs_section });
      (ER.room ? ER.room.material.missing : []).forEach((id) => { S.mat[id] = { ...(S.mat[id] || {}), state: "queued" }; });
      if (r.lectures) focusNext("er-cancel", "er-get");
      load(ER.cid, ER.key, true);
    },
    // (a quiz known only by its day isn't among the dialogs' assessments: they open on its weeks, not the next one's)
    "er-quiz": () => St.practice && St.practice.quizDialog(ER.cid, ER.room && ER.room.assessment.listed === false
      ? { mode: "weeks", weeks: ER.room.assessment.weeks } : { mode: "next", key: ER.key }),
    "er-cram": () => St.practice && ER.room && St.practice.study(ER.cid, { weeks: ER.room.assessment.weeks, cram: true }),
    // its videos (the video plan's dialog for it, as its review sheet's: the Make window takes both over)
    "er-videos": () => ER.room && A["plan-new"]({ dataset: { id: ER.cid, kind: "videos", focus: ER.room.assessment.name, key: ER.room.assessment.key, day: ER.room.when.date || "",
      ...(ER.room.assessment.listed === false ? { weeks: ER.room.assessment.weeks.join(",") } : {}) } }),
    "xm-fold": (el) => {
      const k = el.dataset.k, open = el.getAttribute ? el.getAttribute("aria-expanded") === "true" : ER.open.has(k);
      if (open) { ER.open.delete(k); if (el.dataset.dflt) ER.shut.add(k); } else { ER.open.add(k); ER.shut.delete(k); }
      renderView();
    },
    "er-sheet": () => ER.room && A["pack-new"]({ dataset: { id: ER.cid, kind: "sheet", weeks: ER.room.assessment.weeks.join(",") } }),
    "er-prep": () => ER.room && A["plan-new"]({ dataset: { id: ER.cid, kind: "prep", focus: ER.room.assessment.name, key: ER.room.assessment.key, day: ER.room.when.date || "",
      ...(ER.room.assessment.listed === false ? { weeks: ER.room.assessment.weeks.join(",") } : {}) } }),
    "er-ask": (el) => {
      const r = ER.room; if (!r) return;
      const days = r.material.days.filter((x) => x.any_done).map((x) => x.day_key);
      const box = $("#xm-ask-in"), typed = box && typeof box.value === "string" ? box.value.trim() : "";
      const idea = el && el.dataset && el.dataset.q, q = idea || typed;
      // an idea chip sends its own words: what was typed in the box stays there
      if (!idea) { if (typed) box.value = ""; ER.ask = ""; }
      // the empty chat (chatauto.js) reads the exam's weeks first, else this page's lectures; a question typed here is
      // sent at once (the chat opens with its answer coming)
      const opened = St.askNew && ER.key ? St.askNew(ER.cid, { kind: "exam", key: ER.key, days })
        : St.chatPicker(ER.cid, { days, focus: "full", slides: false, model: (S.settings || {}).ai_model || "sonnet" });
      if (q) Promise.resolve(opened).then(() => (S.chat && S.chat.draft && A["chat-suggest"] ? A["chat-suggest"]({ dataset: { text: q } }) : typeIn(q)));
      return opened;
    },
    "xm-idea": (el) => A["er-ask"](el),
    "xm-week": (el) => go({ name: "course", courseId: ER.cid, tab: "weeks", jumpWeek: +el.dataset.no }),
    "er-export": () => ER.room && A["cx-open"]({ dataset: { id: ER.cid, key: ER.key, weeks: ER.room.assessment.weeks.join(",") } }),   // (export.js: "For" it)
    "er-read": async (el) => {
      const r = await call("reads_set", [el.dataset.day], !!el.checked);
      if (!r.ok) { toast(r.error, "error"); return; }
      load(ER.cid, ER.key, true);
    },
    "er-weeks": () => { ER.pick = null; weeksDialog(); },
    "er-wk": (el) => { const no = +el.dataset.no; if (ER.pick.has(no)) ER.pick.delete(no); else ER.pick.add(no); weeksDialog(); },
    "er-weeks-save": async () => saved(await call("exam_set_weeks", ER.cid, ER.key, [...ER.pick].sort((a, b) => a - b))),
    "er-weeks-reset": async () => saved(await call("exam_set_weeks", ER.cid, ER.key, [])),
    "er-use-weeks": async (el) => saved(await call("exam_set_weeks", ER.cid, ER.key, String(el.dataset.weeks || "").split(",").map(Number).filter(Boolean))),
    "er-day": dayDialog,
    "er-day-save": async () => { const v = ($("#er-day-in") || {}).value || ""; if (!v) { toast(t("Pick a day first."), "info"); return; } saved(await call("exam_set_day", ER.cid, ER.key, v)); },
    "er-day-clear": async () => saved(await call("exam_set_day", ER.cid, ER.key, "")),
    "er-tray-on": () => { try { localStorage.setItem("studia-room-tray", "1"); } catch (e) { /* private mode */ } if (A["bg-on"]) A["bg-on"](); renderView(); },
    "er-tray-no": () => { try { localStorage.setItem("studia-room-tray", "1"); } catch (e) { /* private mode */ } renderView(); },
    // (its Mistakes card: practice.js), with Back to where it was pressed (My study, an exam's page)
    "er-practice": (el) => go({ name: "course", courseId: el.dataset.cid, tab: "practice", show: "mistakes", from: S.view.name === "course" ? null : { ...S.view } }),
  });

  // ------------------------------------------------------------------ browser preview (mock)
  St.mocks.exam_room = (cid, key) => {
    const c = St.findCourse(cid) || { id: cid, code: "MATH 240" };
    const d = S.cd[cid] || {};
    const a = ((d.assessments || []).find((x) => x.key === key || x.name === key)) || { key: "quiz:3", kind: "quiz", no: 3, name: "Quiz 3", week: 10, weeks: [8, 9], weeks_from: "announced", guessed: [9, 10], covers: [8, 9], los: [5, 6], sources: [{ id: "a2", title: "Quiz Takvimi" }], files: [], ahead: true };
    const day = (n, k, done, read) => ({ day_key: `${cid}|2026-11-${n}|lecture`, date: `2026-11-${n}`, label: "", kind_label: "Lecture", week: k, transcribed: done, any_done: done, live: false, busy: false, read, duration_s: 3000 });
    const on = a.on && a.on.date ? a.on.date : "2026-11-30", now = new Date();
    const last = `${cid}|2026-11-16|lecture`, inQueue = (S.queue || []).some((j) => j.day === last);     // (queued by Transcribe missing lectures)
    const days = Math.round((new Date(`${on}T00:00:00`) - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / 864e5);   // (as Home counts them)
    return { ok: true, room: { course: { id: cid, code: c.code, name: c.display_name || "" },
      assessment: { ...a, los: (a.los || []).map((n) => ({ no: n, en: `Outcome ${n}`, tr: "" })), origin: { from: a.weeks_from, since: "Quiz 2", announcement: a.weeks_from === "announced" ? { id: "a2", title: "Quiz Takvimi" } : null } },
      when: { date: on, time: (a.on || {}).time || "", from: (a.on || {}).from || "class", others: [], days },      // (as the course says it: Home agrees) share: { activity: "Quizzes / Studio Critiques", weight: 20, number: 4, each: 5 },
      weeks: (d.weeks || []).map((w) => ({ no: w.no, start: w.start, end: w.end, topic: w.topic_en || "", current: !!w.current, past: !!w.past, exam: !!w.exam })),
      material: { days: [day(9, a.weeks[0], true, true), day(11, a.weeks[0], true, false), day(16, a.weeks[a.weeks.length - 1], false, false)], files: [{ id: "m1", title: "Week08", name: "Week08.pdf", ext: "pdf", downloaded: true, week: a.weeks[0], tied: false }, { id: "m2", title: "Week09", name: "Week09.pdf", ext: "pdf", downloaded: false, week: a.weeks[a.weeks.length - 1], tied: false }],
        lectures: 3, silent: 0, transcribed: 2, busy: inQueue ? 1 : 0, readable: 2, read: 1, downloaded: 1, todo: inQueue ? [] : [last], missing: mockFile ? [] : ["m2"] },
      said: [], stressed: [], practice: { quizzes: [], answers: 0, tried: 0, cards: { total: 12, due: 3, new: 9, learnt: 0, reviews: 0 }, mastery: { los: [], topics: [] }, mistakes: [], missed: 0 },
      condensed: [], counts: { material: { have: 3, of: 5 }, practised: { answers: 0, quizzes: 0, reviews: 0 }, condensed: { done: 0, of: 0 } }, others: [],
      taught: { reached: { id: "m1", name: "Week08", page: 12, pages: 20, week: a.weeks[0], date: "2026-11-11" }, last: { date: "2026-11-11", day_key: `${cid}|2026-11-11|lecture`, mapped: true }, left: 0,
        not_shown: [{ id: "m2", name: "Week09", week: a.weeks[a.weeks.length - 1] }], more: 0, short: [], unmapped: [], suggest: null, spoken: [] } } };
  };
  St.mocks.exam_set_weeks = (cid, key) => St.mocks.exam_room(cid, key);
  St.mocks.exam_set_day = (cid, key) => St.mocks.exam_room(cid, key);
  // (the preview: the lecture waits in the queue until Cancel; the file is "downloaded" at once)
  let mockFile = false;
  const mockQueue = (jobs) => setTimeout(() => window.__lsEvent && window.__lsEvent({ type: "queue", jobs, batch: {}, paused: false }), 0);
  St.mocks.exam_get_everything = (cid) => {
    mockFile = true;
    mockQueue([{ id: "xm-r1", day: `${cid}|2026-11-16|lecture`, course_id: cid, title: "Lecture · 16 Nov", stage: "queued", progress: 0, detail: "" }]);
    return { ok: true, lectures: 1, parts: 2, files: 1, unknown: 0, needs_section: false };
  };
  St.mocks.exam_cancel = () => { mockQueue([]); return { ok: true, cancelled: 1 }; };
  St.mocks.reads_set = () => ({ ok: true, changed: 1 });
  St.mocks.reads_import = (keys) => ({ ok: true, added: (keys || []).length });
})();
