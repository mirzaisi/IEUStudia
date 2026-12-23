/* IEUStudia: finals week (5.1). Python's side: finals.py (made by code, no AI).
 *  - Finals on Home, once the first final is two weeks away or nearer: each midterm and final still ahead with its
 *    countdown and its readiness as three counts (lectures transcribed, practised, made; never one percentage), and
 *    "Set the day" for one the app knows only by its week (the exam schedule on IEULearn has the day). Beside them,
 *    Today's plan: at most one of each, its lectures to transcribe, the flashcards for today, the missed questions to
 *    redo, one practice on the weakest week; each opens the tool that does it (the lectures are transcribed from it,
 *    5.3), and a done one is gone the next time.
 *  - The study streak, quietly in Home's top bar beside the date (only from its first day; no lives, no guilt):
 *    pressed, what counts, the freezes left, and Hide (also Settings → Study).
 *  - What do I need on the final? (the course page's Grading, and a final's page): the parts of the grade with their
 *    weights, the student types the grades they have, and each letter of IEU's standard scale says the final score it
 *    needs, the best one within reach first (while a part has no grade yet: only what to type). The grades stay on
 *    this PC (the library) and never go to the AI.
 * Plugs into home.js (St.finalsBlock, St.streakChip), examroom.js and course.js (St.finals.gradeBtn). */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, toast, renderView, A } = St;
  const F = S.finals = { data: null, streak: null, seq: 0, g: null, gcid: "", gseq: 0 };
  const $ = (s) => document.querySelector(s);
  const dmw = (iso) => (iso ? t.date(String(iso).slice(0, 10), "dmw") : "");
  const hue = (c) => (c && St.hue ? ` style="--h:${St.hue(c)}"` : "");

  // ------------------------------------------------------------------ data: asked on every visit to Home, and after study
  async function load() {
    const n = ++F.seq;
    const [f, s] = await Promise.all([call("finals"), call("study_streak")]);
    if (n !== F.seq) return;
    F.answered = true;
    if (f && f.ok) { F.data = f; remember(on()); }
    if (s && s.ok) F.streak = s;
    if (S.view.name === "home") { renderView(); if (St.renderTop) St.renderTop(); }
  }
  // (5.3) finals mode as the last answer had it, kept on this PC: Home's first drawing after a start keeps Today's
  // plan's place while it is asked, rather than three Carry on things that give way to it a moment later
  const WAS_ON = "studia-finals-on";
  function remember(v) { try { localStorage.setItem(WAS_ON, v ? "1" : "0"); } catch (e) { /* (not kept: no harm) */ } }
  const wasOn = () => { try { return localStorage.getItem(WAS_ON) === "1"; } catch (e) { return false; } };
  const waiting = () => !F.answered && wasOn();

  // ------------------------------------------------------------------ Home: Finals, with Today's plan
  function countHTML(x) {
    const w = x.when;
    if (x.needs_day) {
      return `<button class="fn-count set" data-act="fn-day" data-cid="${esc(x.course_id)}" data-key="${esc(x.key)}" data-name="${esc(x.name)}" data-from="${esc(w.date || "")}" data-to="${esc(w.end || "")}">
        ${I("calendar", "sm")}<small>${esc(t("Set the day"))}</small></button>`;
    }
    if (!w.days) return `<span class="fn-count"><b class="word">${esc(t("Today"))}</b></span>`;
    return `<span class="fn-count"><b>${w.days}</b><small>${esc(t.n(w.days, "day left", "days left"))}</small></span>`;
  }
  function numsHTML(k) {
    if (!k) return "";
    const done = k.practised.answers + k.practised.reviews;
    const tip = t("{answers} quiz answers, {reviews} flashcard reviews", { answers: k.practised.answers, reviews: k.practised.reviews });
    // (the breakdown in a tooltip, and said by a screen reader: the group's name)
    const one = (icon, name, val, title) => `<span class="fn-num"${title ? ` title="${esc(title)}" role="group" aria-label="${esc(`${name} ${val}: ${title}`)}"` : ""}>${I(icon, "xs")}<small>${esc(name)}</small><b>${esc(val)}</b></span>`;
    // (its weeks' items opened on IEULearn, as IEULearn's statistics count them: only when they name those weeks)
    const opened = k.opened && k.opened.of ? one("cap", "IEULearn", `${k.opened.done} / ${k.opened.of}`, t("Items of these weeks opened on IEULearn")) : "";
    return `<span class="fn-nums">${one("video", t.c("home", "Lectures"), k.lectures.of ? `${k.lectures.done} / ${k.lectures.of}` : "–")}${one("target", t("Practised"), String(done), tip)}${one("book", t("Made"), String(k.made.done))}${opened}</span>`;
  }
  function examHTML(x) {
    const c = St.findCourse(x.course_id), w = x.when;
    const day = x.needs_day ? t("Week of {day}", { day: dmw(w.date) }) : dmw(w.date) + (w.time ? `, ${w.time}` : "");
    // (5.3: the day and time stay whole on their line; the course code gives way first: "MATH 240 · Mon 28 ..." cut the day)
    return `<div class="fn-exam tone"${hue(c)}>${countHTML(x)}<span class="fn-text"><b>${esc(x.name)}</b><small class="fn-sub"><span class="fn-code">${esc(x.code)}</span><span class="fn-day"> · ${esc(day)}</span></small></span>
      ${numsHTML(x.counts)}<button class="btn ghost sm" data-act="ready-open" data-cid="${esc(x.course_id)}" data-key="${esc(x.key)}" data-name="${esc(x.name)}" aria-label="${esc(t("Open {name}", { name: `${x.name}, ${x.code}` }))}">${t("Open")}</button></div>`;
  }
  // a plan item: [icon, what to do, its course and exam, its button] (the button's name says the item: a screen
  // reader hears "Start: Study 18 flashcards", not "Start, Start, Start")
  function planItem(p) {
    const ex = `data-cid="${esc(p.course_id)}" data-key="${esc(p.key)}" data-name="${esc(p.name)}"`;
    const what = {
      transcribe: () => (p.more ? t.n(p.n, "Transcribe {n} more lecture", "Transcribe {n} more lectures") : t.n(p.n, "Transcribe {n} lecture", "Transcribe {n} lectures")), cards: () => t.n(p.n, "Study {n} flashcard", "Study {n} flashcards"),
      mistakes: () => t.n(p.n, "Redo {n} missed question", "Redo {n} missed questions"),
      weak: () => (p.why === "missed" ? t("Practise week {n}: the most missed", { n: p.week }) : t("Practise week {n}: not practised yet", { n: p.week })),
    }[p.kind];
    if (!what) return "";
    const text = what(), named = (label) => `aria-label="${esc(`${label}: ${text}, ${p.code}`)}"`;
    // (5.3) its lectures are transcribed from here (a known next step is a button, with its time on this PC; the
    // name starts with what the button shows, its time included, as a voice control user says it)
    const audio = p.kind === "transcribe" ? planAudio(p) : 0, span = audio ? St.txSpan(audio) : "";
    const [icon, btn] = {
      transcribe: () => ["video", `<button class="btn sm" data-act="fn-tx"${St.txTitle(audio)} ${named(span ? `${t("Transcribe")} ${span}` : t("Transcribe"))}>${t("Transcribe")} ${St.txTag(audio)}</button>`],
      cards: () => ["layers", `<button class="btn sm" data-act="fc-study" data-cid="${esc(p.course_id)}" ${named(t("Start"))}>${t("Start")}</button>`],
      mistakes: () => ["retry", `<button class="btn sm" data-act="er-practice" data-cid="${esc(p.course_id)}" ${named(t("Start"))}>${t("Start")}</button>`],
      weak: () => ["target", p.quiz ? `<button class="btn sm" data-act="qz-play" data-id="${esc(p.quiz)}" ${named(t("Start"))}>${t("Start")}</button>`
        : `<button class="btn sm" data-act="pg-make" data-kind="quiz" ${ex} data-weeks="${esc(p.week)}" ${named(t("Make a quiz"))}>${t("Make a quiz")}</button>`],
    }[p.kind]();
    return `<div class="fn-item" data-kind="${esc(p.kind)}"><span class="fn-ico">${I(icon, "sm")}</span><span class="fn-text"><b>${esc(text)}</b><small>${esc(p.code)} · ${esc(p.name)}</small></span>${btn}</div>`;
  }
  // one exam of the Finals list, or one that Home shows already on its own (hero: the next exam's cover, home.js)
  const same = (x, cid, key, name) => x.course_id === cid && ((key && x.key === key) || x.name === name);
  const listed = () => { const d = F.data; return d && d.on ? d.exams || [] : []; };
  // (Home's Coming up leaves out what the Finals list shows: each exam once)
  const inFinals = (cid, key, name) => listed().some((x) => same(x, cid, key, name));
  // Home's Finals: each exam but the one on the next exam's cover above it (the cover has its countdown, its parts
  // and its next step; one known only by its week stays, for its Set the day). Today's plan (5.3): at the top of the
  // right column beside the cover (St.finalsPlan; ``planAbove``), the first thing seen in the finals fortnight, when it
  // has something for today; with no cover, or nothing left for today, beside the exams as in 5.1
  const on = () => { const d = F.data; return !!d && d.on && !!(d.exams || []).length; };
  // the plan as it is now: its lectures to transcribe less those queued since it was read (from its Transcribe or
  // anywhere else: home.js), the item gone with none left. (5.3) Less those the next exam's cover beside it offers
  // with its own Transcribe (St.homeCovered): one lecture is offered once; with others left the item says "more"
  function planNow() {
    const q = St.homeQueued ? St.homeQueued() : new Set((S.queue || []).map((j) => j.day));
    const cover = St.homeCovered ? St.homeCovered() : new Set();
    return (F.data.plan || []).flatMap((p) => {
      if (p.kind !== "transcribe") return [p];
      const days = (p.days || []).filter((k) => !q.has(k)), rest = days.filter((k) => !cover.has(k));
      return rest.length ? [{ ...p, days: rest, n: rest.length, more: rest.length < days.length }] : [];
    });
  }
  // its lectures' length: each class day's from the course list, else as the plan read it
  const planAudio = (p) => (p.days || []).reduce((s, k) => s + (St.dayAudio(k) || (p.audio || {})[k] || 0), 0);
  const today = (body, busy) => `<section class="h-block fn-today"${busy ? ` aria-busy="true"` : ""}><div class="section-title h-head"><h2>${t("Today's plan")}</h2></div>
      <div class="card fn-plan">${body}</div></section>`;
  // {html, n (its items)} or null (nothing for today: Carry on keeps the top); while the first answer is asked after a
  // start, when finals mode was on the last time, its place
  St.finalsPlan = () => {
    if (!on()) return waiting() ? { n: 0, html: today([78, 64, 70].map((w) => `<div class="skel" style="height:18px;margin:14px 0;width:${w}%"></div>`).join(""), true) } : null;
    const items = planNow();
    return items.length ? { n: items.length, html: today(items.map(planItem).join("")) } : null;
  };
  St.finalsBlock = (hero, planAbove) => {
    if (!on()) return "";
    const d = F.data;
    const exams = d.exams.filter((x) => !(hero && !x.needs_day && same(x, hero.c.id, hero.key, hero.e.name)));
    if (planAbove) {
      return exams.length ? `<section class="h-block fn-block"><div class="section-title h-head"><h2>${t("Finals")}</h2></div>
        <div class="card fn-exams">${exams.map(examHTML).join("")}</div></section>` : "";
    }
    const plan = planNow().map(planItem).join("");
    if (!exams.length && !plan) return "";
    return `<section class="h-block fn-block"><div class="section-title h-head"><h2>${t("Finals")}</h2></div>
      <div class="fn-wrap${exams.length ? "" : " solo"}">${exams.length ? `<div class="card fn-exams">${exams.map(examHTML).join("")}</div>` : ""}
        <div class="card fn-plan"><h3>${I("list-checks", "sm")} ${t("Today's plan")}</h3>${plan || `<p class="dim">${esc(t("Nothing left for today."))}</p>`}</div></div></section>`;
  };

  // ------------------------------------------------------------------ the study streak (Home's top bar)
  const shown = () => { const s = F.streak; return !!s && s.show !== false && (S.settings || {}).show_streak !== false && s.days > 0; };
  St.streakChip = () => {
    if (!shown()) return "";
    const s = F.streak, label = t.n(s.days, "{n} day in a row", "{n} days in a row");
    return ` <button class="fn-streak" data-act="fn-streak" title="${esc(t("Study streak"))}" aria-label="${esc(t("Study streak") + ": " + label)}">${I("zap", "sm")}<b>${s.days}</b></button>`;
  };
  function streakDialog() {
    const s = F.streak; if (!s) return;
    const last = (s.frozen || []).slice(-1)[0];
    const dots = Array.from({ length: s.max || 2 }, (_, i) => `<i class="${i < s.freezes ? "on" : ""}"></i>`).join("");
    St.modal(`<h2>${I("zap")} ${esc(t.n(s.days, "{n} day in a row", "{n} days in a row"))}</h2>
      <p class="lead">${esc(t("A day counts when you review a flashcard or finish a quiz."))}</p>
      <div class="fn-freezes"><span class="fn-dots">${dots}</span><b>${esc(t("Freezes: {n} of {all}", { n: s.freezes, all: s.max || 2 }))}</b></div>
      <p class="dim sm">${esc(t("A freeze keeps your streak on a day you miss. Seven days in a row give one back."))}</p>
      ${last ? `<p class="dim sm">${esc(t("A freeze covered {day}.", { day: dmw(last) }))}</p>` : ""}
      <div class="actions"><button class="btn ghost" data-act="fn-streak-hide">${t("Hide the streak")}</button><span class="spacer"></span><button class="btn" data-act="modal-close">${t("Close")}</button></div>`);
  }

  // ------------------------------------------------------------------ What do I need on the final?
  // the button (the course page's Grading card, a final's page); the dialog reads and saves the parts through Python
  St.finals = {
    gradeBtn: (cid) => `<button class="btn sm fn-grade-btn" data-act="fn-grades" data-cid="${esc(cid)}">${I("cap", "sm")} ${t("What do I need on the final?")}</button>`,
    // the Grading card's line of IEULearn's own counts (its grades and statistics tabs, kept on this PC)
    lmsLine: (x) => {
      if (!x) return "";
      const parts = [x.items ? t.html("<b>{graded}</b> of {items} graded", { graded: x.graded, items: x.items }) : "",
        x.of ? t.html("<b>{done}</b> of {of} items opened", { done: x.done, of: x.of }) : ""].filter(Boolean);
      return parts.length ? `<p class="fn-lms" title="${esc(t("Your grades and progress on IEULearn"))}">${I("cap", "xs")}<span>IEULearn</span>${parts.map((s) => `<span>${s}</span>`).join("")}</p>` : "";
    },
    load, state: F, inFinals,
    // Today's plan's item of a kind while Finals shows (Home's Carry on leaves out what it repeats)
    planItem: (kind) => (listed().length ? (F.data.plan || []).find((p) => p.kind === kind) || null : null),
  };
  const num = (v) => (v == null || v === "" ? "" : String(v));
  const MAX_PARTS = 12;              // (finals.MAX_PARTS: one more would be cut)
  // a grade IEULearn filled in (coursegrades.prefill): the average of its graded work of that kind, until one is typed
  const autoTip = (p) => t.n(p.auto.n, "From IEULearn: {n} graded item ({names})", "From IEULearn: average of {n} graded items ({names})", { names: (p.auto.names || []).join(", ") });
  // (5.3) the weight's % where the language writes it, as the Grading card behind says it: 20% · %20 (t.pct)
  const pctFirst = () => /^\s*%/.test(t.pct(0));
  function partsHTML(parts) {
    const pc = "<span>%</span>", first = pctFirst();
    return parts.map((p, i) => `<div class="fn-part${p.final ? " final" : ""}" data-i="${i}">
        <input class="input sm fn-name" data-act="fn-in" value="${esc(p.name || "")}" aria-label="${esc(t("Part"))}" maxlength="80" autocomplete="off" spellcheck="false">
        <label class="fn-w">${first ? pc : ""}<input class="input sm" data-act="fn-in" data-f="weight" inputmode="decimal" value="${esc(num(p.weight))}" aria-label="${esc(t("Weight"))}" placeholder="0">${first ? "" : pc}</label>
        ${p.final ? `<span class="fn-q pill">${esc(t("Final"))}</span>`
          : `<input class="input sm fn-g${p.auto ? " auto" : ""}" data-act="fn-in" data-f="grade" inputmode="decimal" value="${esc(num(p.grade))}" aria-label="${esc(p.auto ? `${t("Your grade")}: ${autoTip(p)}` : t("Your grade"))}" placeholder="${esc(t("grade"))}"${p.auto ? ` title="${esc(autoTip(p))}"` : ""}>`}
        ${p.final ? "<span></span>" : `<button class="btn ghost icon sm" data-act="fn-del" data-i="${i}" title="${esc(t("Remove"))}" aria-label="${esc(t("Remove"))}">${I("x", "sm")}</button>`}</div>`).join("");
  }
  // (5.3) the letters only once every part besides the final has a grade, typed or IEULearn's: one left empty counts
  // as 0, so the letters read "out of reach" (a panic screen, also when IEULearn filled in the labs and nobody typed
  // the midterm) or the best one too low. Until then one line of what to type, the parts still without a grade by
  // name once one has a grade (a grade expected later, a project's, will do). Then the best letter within reach first
  // (also marked in the row, not by colour alone)
  function resultHTML(res) {
    if (!res) return "";
    if (!res.ok) return `<p class="dim">${esc(res.why === "no_final" ? t("No part is the final.") : t("Type the final's weight."))}</p>`;
    const missing = res.missing || [];
    const notes = [res.total !== 100 ? t("The weights add up to {n}%, not 100%.", { n: t.num(res.total, res.total % 1 ? 1 : 0) }) : ""].filter(Boolean)
      .map((x) => `<p class="fn-note sm">${I("info", "xs")} ${esc(x)}</p>`).join("");
    if (missing.length) {
      const ask = !res.graded ? t("Type your grades and I'll show what you need on the final for each letter.")
        : t.n(missing.length, "Type your {names} grade too (or the one you expect), and I'll show what you need on the final for each letter.",
          "Type your {names} grades too (or the ones you expect), and I'll show what you need on the final for each letter.", { names: t.list(missing) });
      return `<p class="fn-wait">${I("info", "sm")}<span>${esc(ask)}</span></p>${notes}`;
    }
    const best = res.best, last = (res.letters[res.letters.length - 1] || {}).letter || "DD";
    const top = !best ? esc(t("Even 100 on the final doesn't reach {letter}.", { letter: last }))
      : best.state === "any" ? t.html("Best within reach: <b>{letter}</b>, whatever you score on the final.", { letter: best.letter })
        : t.html("Best within reach: <b>{letter}</b>, with {n} on the final.", { letter: best.letter, n: best.need });
    const cell = (x) => `<div class="fn-letter ${x.state}${best && x.letter === best.letter ? " best" : ""}"><b>${esc(x.letter)}</b><span>${esc(x.state === "any" ? t("any score") : x.state === "out" ? t("out of reach") : String(x.need))}</span></div>`;
    return `<p class="fn-best">${top}</p><div class="fn-letters">${res.letters.map(cell).join("")}</div>${notes}`;
  }
  function gradesDialog() {
    const g = F.g; if (!g) return;
    const c = St.findCourse(F.gcid);
    St.modal(`<div class="fn-calc"><h2>${I("cap")} ${t("What do I need on the final?")}</h2>
      <p class="lead">${esc(c ? `${c.code}: ` : "")}${esc(t("Type your grades so far. They stay on this PC and never go to the AI."))}</p>
      ${(g.parts || []).some((p) => p.auto) ? `<p class="fn-note sm">${I("cap", "xs")} ${esc(t("Marked grades come from your graded work on IEULearn. Type over any of them."))}</p>` : ""}
      <div class="fn-parts" id="fn-parts">${partsHTML(g.parts || [])}</div>
      ${(g.parts || []).length < MAX_PARTS ? `<button class="link" data-act="fn-add">${I("plus", "xs")} ${t("Add a part")}</button>` : ""}
      <h3 class="fn-h">${esc(t("The final score you need"))}</h3><div id="fn-result" aria-live="polite">${resultHTML(g.result)}</div>
      <p class="dim sm fn-scale">${esc(t("IEU's standard letter scale: AA from 90, DD from 60. Some courses use a curve or a minimum final score: check your syllabus."))}</p>
      <div class="actions">${g.saved ? `<button class="btn ghost" data-act="fn-reset">${t("Back to the syllabus's parts")}</button><span class="spacer"></span>` : ""}
        <button class="btn" data-act="modal-close">${t("Close")}</button></div></div>`);
  }
  // the parts as typed now (the boxes), for Python to keep and work out
  function typed() {
    return [...document.querySelectorAll("#fn-parts .fn-part")].map((row) => {
      const p = (F.g.parts || [])[+row.dataset.i] || {}, v = (f) => { const el = row.querySelector(`[data-f="${f}"]`); return el ? el.value : null; };
      // (a grade IEULearn filled in and left as it was goes back empty: it stays IEULearn's, not saved as typed)
      const g = p.final ? null : v("grade"), kept = p.auto && g === num(p.grade);
      return { name: (row.querySelector(".fn-name") || {}).value || "", weight: v("weight"), grade: kept ? null : g, final: !!p.final };
    });
  }
  async function save(parts, redraw) {
    const n = ++F.gseq, r = await call("final_grades_set", F.gcid, parts);
    if (n !== F.gseq) return;
    if (!r.ok) { toast(r.error, "error"); return; }
    F.g = r;
    if (redraw) gradesDialog();
    else { const box = $("#fn-result"); if (box) box.innerHTML = resultHTML(r.result); }
  }
  let typing = 0;
  (St.inputs = St.inputs || {})["fn-in"] = () => { clearTimeout(typing); typing = setTimeout(() => save(typed(), false), 250); };

  // ------------------------------------------------------------------ wiring
  const goHome = St.onGo.home;
  St.onGo.home = (v) => { if (goHome) goHome(v); load(); };
  const onPracticed = St.onPracticed;
  St.onPracticed = (cid) => { if (onPracticed) onPracticed(cid); load(); };      // (a flashcard sitting or a quiz try: the streak, the plan)
  Object.assign(A, {
    "fn-day": (el) => {
      const d = el.dataset;
      St.modal(`<h2>${I("calendar")} ${t.html("When is {name}?", { name: d.name })}</h2>
        <p class="lead">${esc(t("IEULearn's exam schedule has midterm and final days."))}</p>
        <div class="field"><label for="fn-day-in">${t("Day")}</label><input class="input" type="date" id="fn-day-in" ${d.from ? `min="${esc(d.from)}"` : ""} ${d.to ? `max="${esc(d.to)}"` : ""} value=""></div>
        <div class="actions"><button class="btn" data-act="modal-close">${t("Cancel")}</button><button class="btn primary" data-act="fn-day-save" data-cid="${esc(d.cid)}" data-key="${esc(d.key)}">${t("Save")}</button></div>`);
    },
    "fn-day-save": async (el) => {
      const v = ($("#fn-day-in") || {}).value || "";
      if (!v) { toast(t("Pick a day first."), "info"); return; }
      const r = await call("exam_set_day", el.dataset.cid, el.dataset.key, v);
      if (!r.ok) { toast(r.error, "error"); return; }
      St.closeModal();
      if (St.reloadCourse) St.reloadCourse(el.dataset.cid);       // (Coming up and the course page: the new day)
      load();
    },
    // (5.3) Today's plan's lectures to transcribe, queued from it as Home's cover queues its own (home.js); then the
    // plan without them, and the keyboard goes on from its next item
    "fn-tx": async (el) => {
      const p = on() ? planNow().find((x) => x.kind === "transcribe") : null;
      if (!p || !St.txExam) return;
      const done = await St.txExam(p.days, St.findCourse(p.course_id) || {}, el, planAudio(p));
      if (!done) return;
      if (S.view.name === "home") {
        renderView();
        const next = done.focused && document.querySelector("#view .fn-plan .fn-item button");
        if (next) next.focus({ preventScroll: true });
      }
      load();
    },
    "fn-streak": streakDialog,
    "fn-streak-hide": async () => {
      const r = await call("update_settings", { show_streak: false });
      if (!r.ok) { toast(r.error, "error"); return; }
      S.settings = r.settings; St.closeModal();
      toast(t("Hidden. Settings → Study shows it again."), "info");
      renderView(); if (St.renderTop) St.renderTop();
    },
    "fn-grades": async (el) => {
      const cid = el.dataset.cid, r = await call("final_grades", cid);
      if (!r.ok) { toast(r.error, "error"); return; }
      F.gcid = cid; F.g = r; gradesDialog();
    },
    "fn-add": () => { const parts = typed(); if (parts.length >= MAX_PARTS) return; const at = parts.findIndex((p) => p.final); parts.splice(at < 0 ? parts.length : at, 0, { name: "", weight: "", grade: "", final: false }); save(parts, true); },
    "fn-del": (el) => { const parts = typed(); parts.splice(+el.dataset.i, 1); save(parts, true); },
    "fn-reset": () => save([], true),
  });

  // ------------------------------------------------------------------ browser preview (mock): the made-up term's finals are weeks away (off)
  St.mocks.finals = () => ({ ok: true, on: false, exams: [], plan: [] });
  St.mocks.study_streak = () => ({ ok: true, show: true, days: 0, freezes: 2, max: 2, today: false, frozen: [], best: 0 });
  let mockParts = null;
  const LETTERS = [["AA", 90], ["BA", 85], ["BB", 80], ["CB", 75], ["CC", 70], ["DC", 65], ["DD", 60]];
  function mockNeed(parts) {           // (finals.needed, for the preview only)
    const fin = parts.find((p) => p.final), total = parts.reduce((n, p) => n + (+p.weight || 0), 0);
    if (!fin) return { ok: false, why: "no_final", letters: [] };
    if (!(+fin.weight > 0)) return { ok: false, why: "no_weight", letters: [] };
    const others = parts.filter((p) => p !== fin && +p.weight > 0), pts = others.reduce((n, p) => n + (+p.weight * (+p.grade || 0)) / 100, 0);
    const missing = parts.map((p, i) => (others.includes(p) && (p.grade === "" || p.grade == null) ? String(p.name || "").trim() || t("Part {n}", { n: i + 1 }) : null)).filter((x) => x != null);
    const letters = LETTERS.map(([letter, low]) => { const need = Math.ceil(+(((low * total) / 100 - pts) / +fin.weight * 100).toFixed(6)); return { letter, from: low, need: Math.max(0, need), state: need <= 0 ? "any" : need > 100 ? "out" : "need" }; });
    return { ok: true, total, final_weight: +fin.weight, points: pts, parts: others.length, graded: others.length - missing.length, empty: missing.length, missing,
      best: letters.find((x) => x.state !== "out") || null, letters };
  }
  St.mocks.final_grades = (cid) => {
    const g = ((S.cd || {})[cid] || {}).grading || [];
    const parts = mockParts || [...g.map((x) => ({ name: x.activity, weight: x.weight, grade: null, final: /final/i.test(x.activity) && !/project/i.test(x.activity) }))];
    if (!parts.some((p) => p.final)) parts.push({ name: "Final exam", weight: null, grade: null, final: true });
    return { ok: true, parts, saved: !!mockParts, result: mockNeed(parts) };
  };
  St.mocks.final_grades_set = (cid, parts) => { mockParts = parts && parts.length ? parts : null; return St.mocks.final_grades(cid); };
})();
