/* IEUStudia — Practice: practice quizzes the AI writes from the course material (quizzes.py), the course's flashcards
 * with spaced repetition and their Anki export (cards.py, anki.py), and what the lecturer stressed in class
 * (stressed.py), on each course page's Study tab (St.practice.tab, course.js). The Make window (create.js) starts
 * quizzes and cards from files; they run in the background as plans: their events are handled here.
 * What a student knows is kept by Python in their own profile's library; nothing of it is kept in the page's
 * storage, which every profile on the PC shares. Plugs into app.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, modal, modalOpen, closeModal, go, renderView, renderSidebar, skeleton, A } = St;
  const $ = (s, el = document) => el.querySelector(s);
  const LETTERS = "ABCDEF";
  const dmw = (iso) => (iso ? t.date(String(iso).slice(0, 10), "dmw") : "");
  const md = (s) => St.mdToHtml(String(s || ""));
  const mdLine = (s) => md(s).replace(/^<p>([\s\S]*)<\/p>$/, "$1");       // one paragraph, inline (beside a label)
  const math = () => { const m = $("#overlay .modal"); if (m && St.renderMath) St.renderMath(m); };
  const score = (x) => t.num(x, x % 1 ? 1 : 0);
  // 5.0's study window (study5.css): the course's colour on the quiz and the cards (.tone with its hue), a key's quiet
  // hint inside its button (hidden from a screen reader: the button says the same)
  const tone = (cid) => {
    const c = St.findCourse && St.findCourse(cid), h = c && St.hue ? St.hue(c) : null;
    return h == null ? { cls: "", style: "" } : { cls: " tone", style: ` style="--h:${h}"` };
  };
  const kbd = (k) => `<kbd class="st-key" aria-hidden="true">${esc(k)}</kbd>`;
  // the window's moves: a new question or card comes in (st-in), an answer opens under it (st-open); drawn again
  // for anything else (a pick, a mark come back), it stays still. The bar grows from where it was (--from); a new
  // quiz or sitting starts it at 0
  const moved = { key: "", open: false, bar: 0 };
  const restart = () => { moved.key = ""; moved.open = false; moved.bar = 0; };
  function bar(key, pct) {
    const from = key !== moved.key && moved.bar !== pct ? moved.bar : null;
    return `<i style="width:${pct}%${from == null ? "" : `;--from:${from}%`}"></i>`;
  }
  function motion(key, open, pct) {
    const m = $("#overlay .modal"), cl = m && m.classList;
    const isNew = key !== moved.key, opened = !isNew && open && !moved.open;
    moved.key = key; moved.open = open; moved.bar = pct;
    if (cl && cl.toggle) { cl.add("study5"); cl.toggle("st-in", isNew); cl.toggle("st-open", opened); }
  }
  const P = S.practice = { summary: null, course: {}, failed: {}, busy: {}, week: {}, more: new Set(), stressing: null, run: null, runs: {}, study: null,
    picked: {}, fresh: {},         // picked: the stressed moments ticked for "Quiz me on these", by course; fresh: a quiz just started
    stressFail: {}, sumOpen: new Set() };    // why the last ranked list failed, by course; the ranked lists unfolded
  // a quiz in progress (answered, not finished): P.run is the one open last; another quiz opened meanwhile keeps it
  // in P.runs, so each one goes on where it was left
  const runOf = (id) => (P.run && P.run.id === id ? P.run : P.runs[id]) || null;
  const inProgress = (R) => !!R && !R.saved && R.pos >= 0;

  // ------------------------------------------------------------------ data
  let summaryAsked = null;
  async function loadSummary(full) {
    summaryAsked = !!full;
    const r = await call("practice_summary", !!full);
    if (!r.ok) return;
    P.summary = r;
    renderSidebar();
    if (S.view.name === "home" || S.view.name === "study") renderView();     // (Home's Next and My study say the cards due)
  }
  async function loadCourse(cid) {
    if (P.busy[cid]) return;
    P.busy[cid] = true;
    const r = await call("practice_course", cid);
    P.busy[cid] = false;
    if (!r.ok) { P.failed[cid] = r.error || t("Something went wrong"); if (shows(cid)) renderView(); return; }
    delete P.failed[cid];
    // a quiz just started that the list read now doesn't have yet: its row stays (for two minutes at most)
    const f = P.fresh[cid];
    if (f && (r.quizzes || []).some((x) => x.id === f.plan.id)) delete P.fresh[cid];
    else if (f && Date.now() - f.at < 120000) r.quizzes = [asRow(f.plan, cid), ...(r.quizzes || [])];
    P.course[cid] = r;
    if (shows(cid)) renderView();
  }
  const onTab = (cid) => S.view.name === "course" && S.view.courseId === cid && S.view.tab === "practice";
  // (5.0: what was stressed shows on From your lecturer, its tab's old keys too)
  const shows = (cid) => onTab(cid) || (S.view.name === "course" && S.view.courseId === cid && ["alerts", "announcements"].includes(S.view.tab));
  // a quiz or card set just started: its row (its bar has the plan's id) scrolled into view, if it is drawn
  const rowOf = (id) => {
    const bar = id && [...document.querySelectorAll(".pr-prog[data-id]")].find((b) => b.dataset.id === id);
    return bar && (bar.closest(".pr-quiz") || bar);
  };
  const inView = (id) => {
    const row = rowOf(id);
    if (!row || !row.scrollIntoView) return;
    row.style.scrollMarginBottom = "72px";             // (room for its wait line, which comes a moment later)
    row.scrollIntoView({ block: "nearest", behavior: "smooth" });
    light(id);
  };
  // shown for a moment (a quiz just started, Go over them's Mistakes card): the tab drawn again meanwhile (the course's
  // list came in) carries on the highlight where it was, not from the start and not cut off
  const LIT_MS = 1600;
  const litEl = (k) => (k === "mistakes" ? (document.querySelector('[data-act="mq-weak"]') || { closest: () => null }).closest(".mq-card")
    : k === "cards" ? document.querySelector("#view .pr-cards") : rowOf(k));
  function light(k) { P.lit = { k, at: Date.now() }; relight(); }
  function relight() {
    const l = P.lit, gone = l ? Date.now() - l.at : LIT_MS, el = l && gone < LIT_MS ? litEl(l.k) : null;
    if (!l || gone >= LIT_MS) { P.lit = null; return; }
    if (el && el.classList && !el.classList.contains("flash")) { el.style.animationDelay = `-${gone}ms`; el.classList.add("flash"); }
  }
  const refresh = (cid) => { loadCourse(cid); loadSummary(false); if (St.onPracticed) St.onPracticed(cid); };   // (the Exam room's counts)
  const canAI = () => { const ai = S.system.ai || {}; return !!ai.available && ai.can_plans !== false; };
  const weekSpan = (weeks) => (St.pack ? St.pack.weekSpan(weeks) : (weeks || []).join(", "));

  // ------------------------------------------------------------------ the course's Practice tab
  // (5.0: the course page's Study tab; what the lecturer stressed is on its From your lecturer tab: o.stressed false)
  function tab(c, d, o = {}) {
    const p = P.course[c.id];
    if (!p) {
      if (P.failed[c.id]) return `<div class="callout error">${I("alert-circle")}<div>${esc(P.failed[c.id])} <button class="link" data-act="pr-reload" data-cid="${esc(c.id)}">${t("Try again")}</button></div></div>`;
      loadCourse(c.id);
      return skeleton();
    }
    return `<div class="pr-tab">${quizzesHTML(c, p)}${St.mistakes ? St.mistakes.tabHTML(c, p) : ""}${cardsHTML(c, p)}${o.stressed === false ? "" : stressedHTML(c, p)}</div>`;   // (mistakes.js)
  }
  // what the lecturer stressed for From your lecturer (course.js: its rows there), with the ranked list's card and its
  // Sum up; null until the course's practice is read
  function lecturerPart(c) {
    const p = P.course[c.id];
    if (!p) { if (!P.failed[c.id]) loadCourse(c.id); return null; }
    const s = p.stressed || { weeks: [], not_needed: [], counts: {}, total: 0 };
    const items = [...s.weeks.flatMap((w) => w.items), ...(s.not_needed || [])];
    return { s, picked: P.picked[c.id] || new Set(), canAI: canAI(), busy: P.stressing === c.id, sumBtn: sumBtn(c, s), sumCard: sumCard(c, s, items) };
  }
  // Sum up, before there is a ranked list (and not while one is made or after one failed: its card says so)
  function sumBtn(c, s) {
    if (!s.total || s.summary || P.stressing === c.id || P.stressFail[c.id]) return "";
    const ai = St.isChatGPT() && St.effortInline && canAI() ? St.effortInline("st", "chat") : "";
    return `${ai}<button class="btn sm" data-act="st-sum" data-cid="${esc(c.id)}" ${St.aiBtn(canAI(), true) || (P.stressing ? St.whyOff(t("{ai} is still ranking another course's moments. Try again when it's done.", { ai: St.aiName() })) : "")} title="${esc(canAI() ? t("One short request to {ai}: a ranked list of what to know, each point with the moments it comes from", { ai: St.aiName() }) : St.aiHint())}">${I("ai", "sm")} ${t("Sum up")}</button>`;
  }
  // the ranked list as one card: being made, failed (with Try again), or made, folded to its title until opened
  function sumCard(c, s, items) {
    if (P.stressing === c.id) return `<div class="card lt-sum busy">${SPIN()}<span>${esc(t("{ai} is ranking what the lecturer stressed…", { ai: St.aiName() }))}</span></div>`;
    // (a failed new one leaves the list there was: its line above it)
    const err = P.stressFail[c.id] ? `<div class="card lt-sum err">${I("alert-circle", "sm")}<span class="grow">${esc(P.stressFail[c.id])}</span>
        <button class="btn sm" data-act="st-sum" data-cid="${esc(c.id)}" ${St.aiBtn(canAI(), true)}>${I("retry", "sm")} ${t("Try again")}</button></div>` : "";
    const sm = s.summary;
    if (!sm || !(sm.items || []).length) return err;
    const open = P.sumOpen.has(c.id), when = sm.at ? t.date(sm.at.slice(0, 10), "dm") : "";
    return `${err}<div class="card lt-sum ${open ? "open" : ""}"><button class="lt-sum-h" data-act="st-sum-fold" data-cid="${esc(c.id)}" aria-expanded="${open}">${I("cap", "sm")}
        <b>${t("Know this for the exam")}</b><span class="dim">${esc(t.n(sm.items.length, "{n} point", "{n} points"))}${when ? ` · ${esc(when)}` : ""}</span>${I("chevron-down", "sm")}</button>
      ${open ? `<div class="lt-sum-b"><ol>${sm.items.map((x) => `<li><div class="md">${md(x.point)}</div>${x.why ? `<div class="dim sm">${esc(x.why)}</div>` : ""}${(x.cites || []).length ? `<div class="st-cites">${x.cites.map((id) => citeChip(items, id)).join("")}</div>` : ""}</li>`).join("")}</ol>
        <div class="dim sm">${esc(t("Written by {model}", { model: St.modelLabel ? St.modelLabel(sm.model) : sm.model || "" }))} ${esc(when)}${sm.new ? ` · ${esc(t.n(sm.new, "{n} new moment since: sum it up again to add it.", "{n} new moments since: sum it up again to add them."))}` : ""}</div></div>` : ""}</div>`;
  }
  const tabCount = (cid) => (((P.course[cid] || {}).deck || {}).today) || ((((P.summary || {}).courses || []).find((r) => r.id === cid) || {}).deck || {}).today || 0;
  // a week's flashcards (a week card's menu: course.js), or null while the deck isn't read yet
  const weekCards = (cid, no) => {
    const d = (P.course[cid] || {}).deck, row = ((P.summary || {}).courses || []).find((r) => r.id === cid);
    if (d) return ((d.week_counts || {})[String(no)] || {}).total || 0;
    return row && row.deck && row.deck.total === 0 ? 0 : null;           // (no card in the whole course)
  };

  function quizScope(q) {
    const bits = [q.days && q.days.length === 1 && !(q.weeks || []).length ? t("one lecture") : weekSpan(q.weeks)];
    if (q.source === "chat") bits.unshift(t("From a chat"));           // "/quiz" in Ask AI (chatquiz.py)
    if (q.source === "import") bits.unshift(t("From ChatGPT or Claude"));   // pasted on this tab (kit.js)
    if (q.focus) bits.push(t("for {name}", { name: q.focus }));
    if (q.questions) bits.push(t.n(q.questions, "{n} question", "{n} questions"));
    return bits.join(" · ");
  }
  // a quiz or a card set being made: its bar and step (changed where they are while it runs: inPlace)
  const progHTML = (x, extra = "", title = "") => `<div class="pr-prog" data-id="${esc(x.id)}"${title ? ` title="${esc(title)}"` : ""}><span class="bar"><i style="width:${Math.round(100 * (x.progress || 0))}%"></i></span>
    <span class="dim sm">${SPIN()} <span class="pr-msg">${esc(x.message || t("Waiting…"))}</span></span>${extra}</div>`;
  function quizRow(q) {
    const busy = ["running", "queued"].includes(q.status);
    // (5.0 look: the quiz's picture in the course's colours)
    const pic = window.Covers ? window.Covers.kind("quiz", (St.findCourse && St.findCourse(q.course_id)) || null).replace('class="kind-pic', 'class="kind-pic mini') : "";
    if (busy) {
      return `<div class="pr-quiz busy">${pic}<div class="grow"><b>${esc(q.title || t("Writing your quiz…"))}</b><div class="dim sm">${esc(quizScope(q))}</div>
        ${progHTML(q, "", t("Runs in the background, so you can keep using the app."))}${St.planWait ? St.planWait(q) : ""}
        </div>
        <button class="btn ghost sm" data-act="plan-stop" data-id="${esc(q.id)}">${I("stop", "sm")} ${t("Stop")}</button></div>`;
    }
    if (q.status !== "done") {
      // (a stopped quiz's message was saved in the language of then: "Stopped: resume to continue" said in today's)
      const why = q.status === "error" ? `<span class="err-txt">${I("alert-circle", "xs")} ${esc(q.error || t("failed"))}</span>` : esc(q.message ? t(q.message) : t("Stopped"));
      return `<div class="pr-quiz">${pic}<div class="grow"><b>${esc(q.title || t("Practice quiz"))}</b><div class="dim sm">${esc(quizScope(q))}</div><div class="sm">${why}</div></div>
        <div class="pr-qacts"><button class="btn sm" data-act="plan-resume" data-id="${esc(q.id)}">${I("retry", "sm")} ${t("Resume")}</button>
        <button class="btn ghost icon sm" data-act="qz-delete" data-id="${esc(q.id)}" title="${esc(t("Delete this quiz"))}">${I("x", "sm")}</button></div></div>`;
    }
    const goingOn = inProgress(runOf(q.id));
    const best = q.best ? `<span class="pr-best ${q.best.score / Math.max(1, q.best.total) >= 0.8 ? "good" : ""}">${esc(t("Best: {score} of {total}", { score: score(q.best.score), total: q.best.total }))}</span>` : "";
    const bar = q.best && q.best.total ? `<span class="bar pr-bar"><i style="width:${Math.round(100 * q.best.score / q.best.total)}%"></i></span>` : "";
    return `<div class="pr-quiz">${pic}<div class="grow"><b>${esc(q.title || t("Practice quiz"))}</b><div class="dim sm">${esc(quizScope(q))} · ${esc(dmw(q.created_at))}</div>
        ${q.tries ? `<div class="pr-tries sm">${best}<span class="dim">${esc(t.n(q.tries, "{n} try", "{n} tries"))}${q.last ? ` · ${esc(t("last: {score} of {total}", { score: score(q.last.score), total: q.last.total }))}` : ""}</span></div>${bar}` : ""}</div>
      <div class="pr-qacts"><button class="btn sm" data-act="qz-play" data-id="${esc(q.id)}">${I("play", "sm")} ${goingOn ? t("Continue") : q.tries ? t("Practise again") : t("Practise")}</button>
        <button class="btn ghost icon sm" data-act="menu-qz" data-id="${esc(q.id)}" data-cid="${esc(q.course_id)}" title="${esc(t("More"))}">${I("more", "sm")}</button></div></div>`;
  }
  function quizzesHTML(c, p) {
    const list = p.quizzes.map(quizRow).join("");
    return `<div class="card pr-card"><div class="pr-h"><span class="pr-ki">${I("list-checks", "sm")}</span><b>${t("Quizzes")}</b><span class="spacer"></span>
      <button class="btn sm" data-act="qz-new" data-cid="${esc(c.id)}" ${St.aiBtn(canAI(), true)} title="${esc(canAI() ? t("Exam-style questions from your files and lectures, written by {ai}", { ai: St.aiName() }) : St.aiHint())}">${I("plus", "sm")} ${t("New quiz")}</button>${St.kit ? `<button class="btn ghost icon sm" data-act="menu-qz-more" data-cid="${esc(c.id)}" aria-haspopup="menu" title="${esc(t("More"))}" aria-label="${esc(t("More"))}">${I("more", "sm")}</button>` : ""}</div>
      ${list ? `<div class="pr-list">${list}</div>` : canAI() || !St.kit ? `<p class="pr-empty" title="${esc(t("No quizzes yet. Pick the weeks (or the next quiz or midterm) and {ai} writes exam-style questions from your files and lectures, each saying where it comes from. It takes a few minutes.", { ai: St.aiName() }))}">${esc(t("No quizzes yet."))}</p>`
        // (no AI here: the way that works without it, ChatGPT or Claude on the web)
        : `<p class="pr-empty" title="${esc(t("No quizzes yet. No AI on this PC? Export for AI chat gives you a zip with ready prompts for ChatGPT or Claude on the web. Paste their answer here and the quiz plays on this tab."))}">${esc(t("No quizzes yet. Without AI here, use ChatGPT or Claude on the web."))} <button class="link" data-act="cx-open" data-id="${esc(c.id)}">${t("Export for AI chat")}</button></p>`}</div>`;
  }
  // why a card set failed, in the language of now: cards.py keeps its own reasons as the English words t() looks up,
  // with {ai} to fill in (any other reason, such as the AI's own, stays as it was said)
  const setError = (x) => t("Cards from files: {error}", { error: x.error ? t(x.error, { ai: St.aiName() }) : t("failed") });
  function cardsHTML(c, p) {
    const d = p.deck || {};
    const sets = (p.card_sets || []).filter((x) => x.status !== "done");
    const making = sets.map((x) => ["running", "queued"].includes(x.status)
      ? progHTML(x, `<button class="btn ghost sm" data-act="plan-stop" data-id="${esc(x.id)}">${t("Stop")}</button>`) + (St.planWait ? St.planWait(x) : "")
      : `<div class="pr-prog"><span class="sm ${x.status === "error" ? "err-txt" : "dim"}">${esc(x.status === "error" ? setError(x) : t("Cards from files: stopped"))}</span>
          <button class="btn ghost sm" data-act="plan-resume" data-id="${esc(x.id)}">${t("Resume")}</button><button class="btn ghost icon sm" data-act="fc-set-delete" data-id="${esc(x.id)}" title="${esc(t("Delete"))}">${I("x", "sm")}</button></div>`).join("");
    const lectures = t.n(d.lecture_days || 0, "{n} lecture", "{n} lectures");
    // where the cards come from: lectures' flashcards, files, and (mistakes.js) the quiz questions you missed
    const from = !d.total ? "" : d.lecture_days && d.files ? t("From the flashcards of {lectures} and from files ({files} cards).", { lectures, files: d.files })
      : d.lecture_days ? t("From the flashcards of {lectures}.", { lectures })
        : d.files ? t("Made from files you picked.")
          : t("Questions you missed in your quizzes.");
    const missed = d.quiz && (d.lecture_days || d.files) ? ` ${t.n(d.quiz, "{n} card is a question you missed in a quiz.", "{n} cards are questions you missed in quizzes.")}` : "";
    const empty = `<p class="pr-empty" title="${esc(t("No flashcards yet. They come from each lecture's flashcards (open a lecture, then Study notes, then Flashcards) and from files you pick here."))}">${esc(t("No flashcards yet."))}</p>`;
    // (none yet: Make cards in its header, at the right, as Quizzes has New quiz; no Study button with nothing to study)
    const none = !d.total && !sets.length;
    const make = `<button class="btn sm" data-act="fc-make" data-cid="${esc(c.id)}" ${St.aiBtn(canAI(), true)} title="${esc(canAI() ? t("Cards from the files of the weeks you pick, written by {ai}", { ai: St.aiName() }) : St.aiHint())}">${I("plus", "sm")} ${t("Make cards")}</button>`;
    const more = (sm) => `<button class="btn ghost icon${sm ? " sm" : ""}" data-act="menu-fc" data-cid="${esc(c.id)}" aria-haspopup="menu" title="${esc(t("More"))}" aria-label="${esc(t("More"))}">${I("more", "sm")}</button>`;
    return `<div class="card pr-card pr-cards"><div class="pr-h"><span class="pr-ki">${I("layers", "sm")}</span><b>${t("Flashcards")}</b>${d.total ? `<span class="dim" title="${esc(from + missed)}">${esc(t.n(d.total, "{n} card", "{n} cards"))}${d.learnt ? ` · ${esc(t.n(d.learnt, "{n} learnt", "{n} learnt"))}` : ""}</span>` : ""}<span class="spacer"></span>
        ${d.today ? `<span class="pill due">${esc(t.n(d.today, "{n} to study today", "{n} to study today"))}</span>` : d.total ? `<span class="pill done">${I("check")}${t("Done for today")}</span>` : none ? make + more(true) : ""}</div>
      ${d.total ? "" : empty}
      ${making}${St.mistakes ? St.mistakes.asideLine(c, d) : ""}
      ${none ? "" : `<div class="pr-acts"><button class="btn" data-act="fc-study" data-cid="${esc(c.id)}" ${d.today ? "" : "disabled"}>${I("play", "sm")} ${d.today ? esc(t.n(d.today, "Study {n} card", "Study {n} cards")) : t("Nothing to study today")}</button>
        ${more(false)}</div>`}</div>`;
  }

  // ---- what the lecturer stressed
  const KIND = () => ({ exam: [t("Exam"), "cap"], stressed: [t("Stressed"), "star"], not_needed: [t("Not needed"), "minus"] });
  function markHL(text, hl) {
    if (!hl || !(hl[1] > hl[0])) return esc(text);
    return esc(text.slice(0, hl[0])) + `<mark>${esc(text.slice(hl[0], hl[1]))}</mark>` + esc(text.slice(hl[1]));
  }
  function stItem(it, cid) {          // cid: a moment that can be ticked for "Quiz me on these" (not one "not needed")
    const [label, icon] = KIND()[it.kind] || KIND().stressed;
    const said = it.n > 1 ? ` · ${esc(t("said {n} times", { n: it.n }))}` : "";
    const btn = `<button class="alert-item st-item" data-act="pr-moment" data-day="${esc(it.day_key)}" data-part="${it.part}" data-t="${it.t}" title="${esc(t("Read it in the transcript"))}">
      <span class="cat-chip st-${esc(it.kind)}">${I(icon, "xs")}${esc(label)}</span>
      <span class="alert-main"><span class="alert-text">“${markHL(it.text, it.hl)}”${it.lang === "tr" ? ` <span class="tag-tr">TR</span>` : ""}</span>
      <span class="alert-meta">${I("video", "xs")} ${esc(t("Lecture"))} · ${esc(dmw(it.day))} · ${esc(t("part {n}", { n: it.part }))} · ${esc(it.ts)}${said}</span></span>
      <span class="alert-go">${I("chevron-right", "sm")}</span></button>`;
    if (!cid) return btn;
    const on = !!P.picked[cid] && P.picked[cid].has(it.id);
    return `<div class="st-row ${on ? "on" : ""}"><label class="st-pick" title="${esc(t("Pick it for a quiz"))}"><input type="checkbox" class="check" data-act="st-pick" data-cid="${esc(cid)}" data-id="${esc(it.id)}" ${on ? "checked" : ""} aria-label="${esc(t("Pick it for a quiz"))}"></label>${btn}</div>`;
  }
  // "Quiz me on these": the moments ticked, else those that stand out in the weeks shown (the most important first)
  function quizMoments(cid) {
    const s = (P.course[cid] || {}).stressed || { weeks: [] }, f = P.week[cid] || "all";
    const all = s.weeks.flatMap((w) => w.items);
    const ticked = P.picked[cid] && P.picked[cid].size ? all.filter((it) => P.picked[cid].has(it.id)) : null;
    const shown = s.weeks.filter((w) => f === "all" || String(w.no == null ? "other" : w.no) === f)
      .flatMap((w) => w.items.filter((it) => it.top || w.items.every((x) => !("top" in x))));
    return (ticked || [...shown].sort((a, b) => (b.score || 1) - (a.score || 1)).slice(0, 12)).slice(0, 40);
  }
  function citeChip(items, id) {
    const it = items.find((x) => x.id === id);
    if (!it) return "";
    return `<button class="cite-chip" data-act="pr-moment" data-day="${esc(it.day_key)}" data-part="${it.part}" data-t="${it.t}" title="${esc(it.text)}">${I("video", "xs")} ${esc(dmw(it.day))} · ${esc(it.ts)}</button>`;
  }
  function summaryHTML(c, s, items) {
    if (P.stressing === c.id) return `<div class="st-sum busy">${SPIN()} ${esc(t("{ai} is ranking what the lecturer stressed…", { ai: St.aiName() }))}</div>`;
    const sm = s.summary;
    if (!sm || !(sm.items || []).length) return "";
    const when = sm.at ? t.date(sm.at.slice(0, 10), "dm") : "";
    return `<div class="st-sum"><div class="st-sum-h">${I("cap", "sm")}<b>${t("Know this for the exam")}</b></div>
      <ol>${sm.items.map((x) => `<li><div class="md">${md(x.point)}</div>${x.why ? `<div class="dim sm">${esc(x.why)}</div>` : ""}${(x.cites || []).length ? `<div class="st-cites">${x.cites.map((id) => citeChip(items, id)).join("")}</div>` : ""}</li>`).join("")}</ol>
      <div class="dim sm">${esc(t("Written by {model}", { model: St.modelLabel ? St.modelLabel(sm.model) : sm.model || "" }))} ${esc(when)}${sm.new ? ` · ${esc(t.n(sm.new, "{n} new moment since: sum it up again to add it.", "{n} new moments since: sum it up again to add them."))}` : ""}</div></div>`;
  }
  function stressedHTML(c, p) {
    const s = p.stressed || { weeks: [], not_needed: [], counts: {}, total: 0 };
    const items = [...s.weeks.flatMap((w) => w.items), ...s.not_needed];
    const f = P.week[c.id] || "all";
    const key = (w) => (w.no == null ? "other" : String(w.no));
    const shown = s.weeks.filter((w) => f === "all" || key(w) === f);
    const chips = s.weeks.length > 1 ? `<div class="fchips">${[["all", t("All weeks"), s.total], ...s.weeks.map((w) => [key(w), w.no == null ? t("Other") : t("Week {n}", { n: w.no }), w.items.length])]
      .map(([k, l, n]) => `<button class="fchip ${f === k ? "on" : ""}" data-act="st-week" data-cid="${esc(c.id)}" data-week="${esc(k)}">${esc(l)} <span>${n}</span></button>`).join("")}</div>` : "";
    const list = shown.map((w) => {         // the moments that stand out; the rest (said in passing) one click away
      const open = P.more.has(`${c.id}|${key(w)}`), items = w.items.filter((it) => open || it.top || w.items.every((x) => !("top" in x)));
      const more = w.items.length - items.length;
      return `<div class="st-week"><div class="st-week-h"><b>${w.no == null ? t("Other") : t("Week {n}", { n: w.no })}</b>${w.topic ? ` <span class="dim">· ${esc(w.topic)}</span>` : ""}</div>
        ${items.map((it) => stItem(it, c.id)).join("") || `<div class="dim sm st-quiet">${esc(t("Only said in passing this week."))}</div>`}
        ${more ? `<button class="link sm st-more" data-act="st-more" data-key="${esc(`${c.id}|${key(w)}`)}">${esc(t.n(more, "Show {n} more moment said in passing", "Show {n} more moments said in passing"))}</button>`
          : open && w.items.some((it) => !it.top) ? `<button class="link sm st-more" data-act="st-more" data-key="${esc(`${c.id}|${key(w)}`)}">${esc(t("Show only those that stand out"))}</button>` : ""}</div>`;
    }).join("");
    const nn = s.not_needed.filter((it) => f === "all" || String(it.week == null ? "other" : it.week) === f);
    const ai = St.isChatGPT() && St.effortInline && canAI() ? St.effortInline("st", "chat") : "";
    const sumBtn = s.total ? `${ai}<button class="btn sm" data-act="st-sum" data-cid="${esc(c.id)}" ${St.aiBtn(canAI(), true) || (P.stressing === c.id ? "disabled" : P.stressing ? St.whyOff(t("{ai} is still ranking another course's moments. Try again when it's done.", { ai: St.aiName() })) : "")} title="${esc(canAI() ? t("One short request to {ai}: a ranked list of what to know, each point with the moments it comes from", { ai: St.aiName() }) : St.aiHint())}">${I("ai", "sm")} ${s.summary ? t("Sum it up again") : t("Sum up")}</button>` : "";
    const left = s.untranscribed ? `<div class="note-sm">${I("info", "sm")}<span>${esc(t.n(s.untranscribed, "{n} lecture of yours isn't transcribed yet, so what was said there isn't here.", "{n} lectures of yours aren't transcribed yet, so what was said there isn't here."))}</span></div>` : "";
    const ticked = (P.picked[c.id] || new Set()).size;
    const quizBtn = s.total ? `<button class="btn sm ${ticked ? "primary" : ""}" data-act="st-quiz" data-cid="${esc(c.id)}" ${St.aiBtn(canAI(), true)} title="${esc(canAI() ? t("A practice quiz on these moments, written by {ai}. Tick some to pick them.", { ai: St.aiName() }) : St.aiHint())}">${I("list-checks", "sm")} ${ticked ? esc(t.n(ticked, "Quiz me on {n} moment", "Quiz me on {n} moments")) : t("Quiz me on these")}</button>` : "";
    return `<div class="card pr-card"><div class="pr-h">${I("star")}<b>${t("What the lecturer stressed")}</b>${s.total ? `<span class="dim">${esc(t.n(s.total, "{n} moment", "{n} moments"))}</span>` : ""}<span class="spacer"></span>${quizBtn}${sumBtn}</div>
      ${summaryHTML(c, s, items)}${chips}
      ${list || (s.total ? "" : `<p class="pr-empty">${esc(t("Nothing stressed in the transcribed lectures yet."))}</p>`)}
      ${nn.length ? `<div class="st-week st-not"><div class="st-week-h"><b>${t("The lecturer said these are not needed")}</b></div>${nn.map((it) => stItem(it)).join("")}</div>` : ""}
      ${left}</div>`;
  }

  // ------------------------------------------------------------------ opening a source
  async function openMoment(day, part, at) {
    if (P.run && !P.run.saved && P.run.pos >= 0) toast(t("Your quiz waits where you left it."), "info", { label: t("Back to the quiz"), act: "qz-resume", data: {} });
    closeModal();
    await St.openDay(day);
    setTimeout(() => St.jumpTo(part || null, at || 0), 60);
  }
  const V = { cid: "", id: "", page: 1, back: null };      // the page viewer
  async function showPage(cid, id, page, back) {
    Object.assign(V, { cid, id, page: +page || 1, back });
    modal(`<div class="pr-src"><div class="fc-top"><b>${I("file-text", "sm")} ${t("Source")}</b></div>${skeleton()}</div>`, { key: "source", fresh: true });
    $(".modal").classList.add("pr-src-modal");
    const still = modalOpen();
    const r = await call("practice_source", cid, id, V.page);
    if (!still()) return;                                  // closed meanwhile, or another page asked for
    if (!r.ok) { toast(r.error, "error"); if (back) back(); else closeModal(); return; }
    const body = r.picture ? `<img class="pr-src-img" src="${esc(r.picture)}" alt="${esc(t("Page {n}", { n: r.page }))}">`
      : `<div class="pr-src-text">${esc(r.text || t("This page has no text."))}</div>`;
    modal(`<div class="pr-src"><div class="fc-top"><b>${I("file-text", "sm")} ${esc(r.name)}</b><span class="dim sm">${esc(t("page {n} of {total}", { n: r.page, total: r.pages }))}</span></div>
      <div class="pr-src-body">${body}</div>
      <div class="actions"><button class="btn ghost" data-act="pr-page-go" data-d="-1" ${r.page > 1 ? "" : "disabled"}>${I("chevron-left", "sm")} ${t("Previous page")}</button>
        <button class="btn ghost" data-act="pr-page-go" data-d="1" ${r.page < r.pages ? "" : "disabled"}>${t("Next page")} ${I("chevron-right", "sm")}</button>
        <span class="spacer"></span><button class="btn" data-act="mat-open" data-id="${esc(id)}">${I("external", "sm")} ${t("Open the file")}</button>
        <button class="btn primary" data-act="pr-page-back" autofocus>${back ? t("Back") : t("Close")}</button></div></div>`, { key: "source" });
    $(".modal").classList.add("pr-src-modal");
  }
  // (``q``: its question, whose "found" says the source was found by its words: the app's and a chat's quizzes keep it
  // there, a pasted quiz on its source)
  function sourceHTML(src, cid, q) {
    if (!src) return "";
    const found = src.found || (q && q.found) ? ` <span class="dim">${esc(t("(found by its words)"))}</span>` : "";
    if (src.kind === "file") {
      return `<button class="qz-src" data-act="pr-page" data-cid="${esc(cid)}" data-id="${esc(src.id)}" data-page="${src.page}">${I("file-text", "xs")}<span>${esc(t("From {file}, page {page}", { file: src.name, page: src.page }))}${found}</span>${I("chevron-right", "xs")}</button>`;
    }
    const where = src.ts ? t("From the lecture of {day}, part {part}, {time}", { day: dmw(src.date), part: src.part, time: src.ts }) : t("From the lecture of {day}", { day: dmw(src.date) });
    return `<button class="qz-src" data-act="pr-moment" data-day="${esc(src.day_key)}" data-part="${src.part || 1}" data-t="${src.t || 0}">${I("video", "xs")}<span>${esc(where)}${found}</span>${I("chevron-right", "xs")}</button>`;
  }

  // ------------------------------------------------------------------ practising a quiz
  async function playQuiz(id, only) {
    const r = await call("quiz_get", id);
    if (!r.ok) { toast(r.error, "error"); return; }
    const quiz = r.quiz, all = ((quiz.result || {}).questions) || [], off = new Set((quiz.result || {}).removed || []);
    const qs = all.filter((q) => !off.has(q.n));                 // (not the ones removed: mistakes.js)
    if (!qs.length) { toast(t("This quiz has no questions."), "error"); return; }
    // (missed ones all removed since: nothing to ask, and no empty "0 of 0" try saved)
    if (only && only.length && !qs.some((q) => only.includes(q.n))) { toast(t("These questions were removed from the quiz."), "info"); return; }
    const kept = runOf(id), resume = kept && !kept.saved && !only;
    if (P.run && P.run.id !== id && inProgress(P.run)) P.runs[P.run.id] = P.run;     // the one left: kept for its Continue
    delete P.runs[id];
    if (resume) P.run = kept;
    else {
      const pick = only && only.length ? qs.filter((q) => only.includes(q.n)) : qs;
      P.run = { id, cid: quiz.course_id, order: pick.map((q) => all.indexOf(q)), pos: only && only.length ? 0 : -1, answers: {},
        picked: null, checked: false, text: "", only: only || [], started: new Date().toISOString(), saved: false };
    }
    P.run.quiz = quiz; P.run.attempts = r.attempts || [];
    restart();
    drawRun();
    St.onModalClose = () => { if (onTab(quiz.course_id)) renderView(); };     // closed: its row says Continue
  }
  const KINDS = () => ({ mc: t("Multiple choice"), short: t("Short answer"), problem: t("Worked problem") });
  function introHTML(R) {
    const res = R.quiz.result || {}, cov = res.coverage || {}, k = cov.kinds || {};
    const kinds = [k.mc ? t.n(k.mc, "{n} multiple choice", "{n} multiple choice") : "", k.short ? t.n(k.short, "{n} short answer", "{n} short answers") : "",
      k.problem ? t.n(k.problem, "{n} worked problem", "{n} worked problems") : ""].filter(Boolean).join(" · ");
    const covers = [], left = [];
    // a learning outcome by its own words (its "LO3" stays on the course's About tab)
    const loName = (x) => (x.text ? (x.text.length > 48 ? `${x.text.slice(0, 47).trimEnd()}…` : x.text) : t("outcome {n}", { n: x.no }));
    const topics = (cov.weeks || []).map((w) => w.topic).filter(Boolean).join("; ");
    const span = weekSpan((cov.weeks || []).map((w) => w.no));             // in the page's language ("7. hafta")
    covers.push(t("{weeks}: {topics}", { weeks: span.charAt(0).toUpperCase() + span.slice(1), topics: topics || "—" }));
    const from = [...(cov.files || []), ...(cov.lectures || []).map((d) => t("the lecture of {day}", { day: dmw(d) }))];
    if (from.length) covers.push(t("Questions from {list}", { list: t.list(from) }));
    if (cov.focus && cov.focus.name) {
      covers.push((cov.los || []).length ? t("For {name}: {los}", { name: cov.focus.name, los: cov.los.map((x) => `${loName(x)} (${t.n(x.n, "{n} question", "{n} questions")})`).join("; ") })
        : t("For {name}", { name: cov.focus.name }));
    }
    if (cov.stressed_total) covers.push(t("Tests {hit} of the {total} moments the lecturer stressed in these weeks", { hit: cov.stressed_hit || 0, total: cov.stressed_total }));
    if ((cov.materials_missing || []).length) left.push(t("Files not on this PC: {list}", { list: cov.materials_missing.join(", ") }));
    if ((cov.days_missing || []).length) left.push(t("Lectures not transcribed: {list}", { list: cov.days_missing.map(dmw).join(", ") }));
    if ((cov.materials_students || []).length) left.push(t("Lists of students, kept away from the AI: {list}", { list: cov.materials_students.join(", ") }));
    if ((cov.files_cut || []).length) left.push(t("Too long to read whole, so only their first pages: {list}", { list: cov.files_cut.join(", ") }));
    if ((cov.lectures_cut || []).length) left.push(t("Only parts of these lectures fitted: {list}", { list: cov.lectures_cut.map(dmw).join(", ") }));
    if ((cov.topics_missing || []).length) left.push(t("No question on: {list}", { list: cov.topics_missing.join(", ") }));
    const los0 = (cov.los || []).filter((x) => !x.n).map(loName);
    if (los0.length) left.push(t("No question tests {los}", { los: los0.join("; ") }));
    if (cov.no_source) left.push(t.n(cov.no_source, "{n} question has no source the app could find", "{n} questions have no source the app could find"));
    const tries = (R.attempts || []).slice(0, 4).map((a) => `<li>${esc(t("{score} of {total}", { score: score(a.score), total: a.total }))} <span class="dim">· ${esc(t.ago(a.finished_at))}${a.only.length ? ` · ${esc(t("only the missed ones"))}` : ""}</span></li>`).join("");
    // (5.0: its weeks in one line; what it covers and left out folded, each line kept; rs-lecture.css)
    const tn = tone(R.cid);
    return `<div class="qz qz-intro rl-intro${tn.cls}"${tn.style}><div class="rl-intro-h">${window.Covers ? Covers.kind("quiz", St.findCourse(R.cid)) : ""}<div class="grow"><h2>${esc(R.quiz.title || t("Practice quiz"))}</h2>
      <p class="lead">${esc(t.n(R.order.length, "{n} question", "{n} questions"))}${kinds ? ` · ${esc(kinds)}` : ""}</p></div></div>
      <p class="rl-assume">${I("calendar", "sm")}<span>${esc(covers[0])}</span></p>
      <details class="rl-fold"><summary>${t("What it covers")}${left.length ? ` · <span class="rl-left">${esc(t.n(left.length, "{n} left out", "{n} left out"))}</span>` : ""}</summary>
        <div class="qz-cover"><div class="qz-cover-h">${I("check", "sm")}<b>${t("What it covers")}</b></div><ul>${covers.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
        ${left.length ? `<div class="qz-cover left"><div class="qz-cover-h">${I("info", "sm")}<b>${t("What it left out")}</b></div><ul>${left.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}</details>
      ${tries ? `<div class="qz-tries rl-tries"><span class="dim sm">${t("Your tries")}</span><ul>${tries}</ul></div>` : ""}
      <div class="actions"><button class="btn" data-act="modal-close">${t("Close")}</button><button class="btn primary" data-act="qz-start" autofocus>${I("play", "sm")} ${t("Start")}</button></div></div>`;
  }
  function feedbackMC(q, picked) {
    const right = picked === q.answer;
    const mine = !right && picked != null && (q.wrong || [])[picked] ? `<div class="qz-why-wrong"><b>${esc(t("Why {letter} is wrong:", { letter: LETTERS[picked] }))}</b> ${mdLine(q.wrong[picked])}</div>` : "";
    const others = (q.wrong || []).map((w, i) => (w && i !== q.answer && i !== picked ? `<li><b>${LETTERS[i]}</b>: ${mdLine(w)}</li>` : "")).join("");
    return `<div class="qz-fb ${right ? "ok" : "no"}"><div class="qz-fb-h">${I(right ? "check-circle" : "x-circle", "sm")}<b>${right ? t("Right!") : picked == null ? esc(t("Skipped. The answer is {letter}.", { letter: LETTERS[q.answer] })) : esc(t("Not quite. The answer is {letter}.", { letter: LETTERS[q.answer] }))}</b></div>
      ${q.why ? `<div class="md">${md(q.why)}</div>` : ""}${mine}
      ${others ? `<details class="qz-others rd-more"><summary>${t("Why the other options are wrong")}</summary><ul>${others}</ul></details>` : ""}</div>`;
  }
  function modelHTML(q) {
    if (q.type === "problem") {
      return `<div class="qz-fb model"><div class="qz-fb-h">${I("check-circle", "sm")}<b>${t("Solution")}</b></div>
        ${(q.steps || []).length ? `<ol class="qz-steps">${q.steps.map((s) => `<li class="md">${md(s)}</li>`).join("")}</ol>` : ""}
        ${q.model ? `<div class="qz-final"><b>${t("Answer:")}</b> <span class="md">${mdLine(q.model)}</span></div>` : ""}</div>`;
    }
    return `<div class="qz-fb model"><div class="qz-fb-h">${I("check-circle", "sm")}<b>${t("A good answer")}</b></div>${q.model ? `<div class="md">${md(q.model)}</div>` : ""}
      ${(q.points || []).length ? `<div class="dim sm qz-points-h">${t("A full answer says:")}</div><ul class="qz-points">${q.points.map((x) => `<li class="md">${md(x)}</li>`).join("")}</ul>` : ""}
      ${q.why ? `<div class="md">${md(q.why)}</div>` : ""}</div>`;
  }
  function questionHTML(R, q) {
    const n = R.pos + 1, total = R.order.length, tn = tone(R.cid);
    const head = `<div class="fc-top"><b>${I("list-checks", "sm")} ${esc(R.quiz.title || t("Practice quiz"))}</b><span class="dim sm">${t("Question {n} of {total}", { n, total })}</span></div>
      <div class="fc-bar" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${R.pos}">${bar(runKey(R), Math.round((100 * R.pos) / total))}</div>`;
    const done = R.answers[q.n];
    let body = "", acts = "";
    if (q.type === "mc") {
      body = `<div class="qz-opts" role="radiogroup">${q.options.map((o, i) => {
        const st = !R.checked ? (R.picked === i ? "picked" : "") : i === q.answer ? "right" : R.picked === i ? "wrong" : "dim";
        const mark = R.checked && i === q.answer ? I("check", "sm") : R.checked && R.picked === i ? I("x", "sm") : "";
        return `<button type="button" class="qz-opt ${st}" data-act="qz-pick" data-i="${i}" ${R.checked ? "disabled" : ""} role="radio" aria-checked="${R.picked === i}"><span class="qz-l">${LETTERS[i]}</span><span class="md grow">${md(o)}</span>${mark}</button>`;
      }).join("")}</div>${R.checked ? feedbackMC(q, R.picked) : ""}`;
      acts = R.checked ? `<button class="btn primary" data-act="qz-next" autofocus>${R.pos + 1 >= total ? t("See my score") : t("Next question")}${kbd("Enter")}</button>`
        : `<button class="btn ghost" data-act="qz-skip">${t("Skip")}</button><button class="btn primary" data-act="qz-check" ${R.picked == null ? "disabled" : ""}>${t("Check my answer")}${kbd("Enter")}</button>`;
    } else {
      const ck = St.checks ? St.checks.parts(R, q) : null;        // (checks.js: the "Final answer" box the app checks)
      body = R.checked ? `${R.text ? `<div class="qz-your"><div class="dim sm">${t("Your answer")}</div><div class="qz-your-t">${esc(R.text)}</div></div>` : ""}${ck ? ck.verdict : ""}${modelHTML(q)}`
        : `<textarea class="input qz-input" id="qz-text" rows="${q.type === "problem" ? 5 : 3}" placeholder="${esc(q.type === "problem" ? t("Work it out on paper or here, then look at the solution.") : t("Write your answer (or think it through), then check."))}">${esc(R.text)}</textarea>${ck ? ck.box : ""}`;
      acts = !R.checked ? `<button class="btn ghost" data-act="qz-skip">${t("Skip")}</button><button class="btn primary" data-act="qz-check">${(ck && ck.label) || (q.type === "problem" ? t("Show the solution") : t("Check my answer"))}</button>`
        : done ? `<button class="btn primary" data-act="qz-next" autofocus>${R.pos + 1 >= total ? t("See my score") : t("Next question")}${kbd("Enter")}</button>`
          : (ck && ck.acts) || `<span class="dim sm qz-self-q">${t("How did you do?")}</span><button class="btn" data-act="qz-self" data-got="0">${t("I didn't know it")}</button><button class="btn" data-act="qz-self" data-got="0.5">${t("Partly")}</button><button class="btn primary" data-act="qz-self" data-got="1" autofocus>${t("I got it")}</button>`;
    }
    const level = { easy: t("easy"), medium: t("medium"), hard: t("hard") }[q.level] || "";
    return `<div class="qz qz-q${tn.cls}"${tn.style}>${head}<div class="st-q"><div class="qz-kind">${esc(KINDS()[q.type] || "")}${level ? ` · ${esc(level)}` : ""}</div>
      <div class="qz-text md">${md(q.q)}</div>${body}${R.checked ? sourceHTML(q.source, R.cid, q) : ""}</div>
      <div class="actions">${acts}</div></div>`;
  }
  function endHTML(R) {
    const qs = R.quiz.result.questions, ids = R.order.map((i) => qs[i].n), off = new Set(R.quiz.result.removed || []);
    // the score counts Partly as half, so it is said as a score; right, partly right and wrong are said apart under
    // it and add up to its total (a removed question is in none of them, nor in the total); the retry asks again the
    // partly and wrong ones, and says how many
    const g = (n) => (R.answers[n] || {}).got || 0, on = ids.filter((n) => !off.has(n));
    const got = on.reduce((s, n) => s + g(n), 0), missed = on.filter((n) => g(n) < 1);
    const share = on.length ? got / on.length : 0;
    const right = on.filter((n) => g(n) >= 1).length, partly = on.filter((n) => g(n) > 0 && g(n) < 1).length, wrong = on.length - right - partly;
    const tally = [[right, "check", "ok", t.n(right, "{n} right", "{n} right")], [partly, "minus", "half", t.n(partly, "{n} partly right", "{n} partly right")],
      [wrong, "x", "no", t.n(wrong, "{n} wrong", "{n} wrong")]].filter(([n]) => n).map(([, icon, cls, label]) => `<span class="qz-tally-n ${cls}">${I(icon, "sm")}${esc(label)}</span>`).join("");
    const retry = !partly ? t.n(wrong, "Try the {n} wrong one again", "Try the {n} wrong ones again")
      : !wrong ? t.n(partly, "Try the {n} partly right one again", "Try the {n} partly right ones again")
        : t("Try these {n} again", { n: missed.length });
    const say = share >= 0.9 ? t("Excellent: you know this well.") : share >= 0.6 ? t("Good. Go over the ones you missed, then try them again.")
      : t("Keep going: read the sources of the ones you missed, then try them again.");
    const rows = R.order.map((i) => {
      const q = qs[i], a = R.answers[q.n] || {}, g = a.got || 0;
      if (St.mistakes) return St.mistakes.endRow(R, q);       // (opens: your answer, the right one, where it was taught)
      const first = String(q.q).split("\n")[0], line = window.StudiaMath && StudiaMath.plain ? StudiaMath.plain(first) : first;   // (its first line as text: math.js)
      return `<li class="${g >= 1 ? "ok" : g > 0 ? "half" : "no"}">${I(g >= 1 ? "check" : g > 0 ? "minus" : "x", "sm")}<span class="qz-res-t" title="${esc(line)}">${esc(line)}</span></li>`;
    }).join("");
    // (5.0: the share in a ring beside the score, in the course's colour; study5.css)
    const tn = tone(R.cid), pct = Math.round(100 * share);
    return `<div class="qz qz-end${tn.cls}"${tn.style}><div class="qz-score"><div class="qz-ring" style="--st-p:${pct}"><b>${t.pct(share)}</b></div>
      <div class="grow"><h2>${esc(t("Score: {score} of {total}", { score: score(got), total: on.length }))}</h2><div class="qz-tally">${tally}</div></div></div>
      <p class="lead">${esc(say)}</p><ol class="qz-results"${St.mistakes ? ` title="${esc(t("Open a question to see your answer beside the right one, and where it was taught."))}"` : ""}>${rows}</ol>
      <div class="qz-after">${afterHTML(R)}</div>
      <div class="actions"><button class="btn" data-act="modal-close">${t("Close")}</button>
        ${missed.length ? `<button class="btn primary" data-act="qz-retry" data-id="${esc(R.id)}" data-only="${missed.join(",")}" autofocus>${I("retry", "sm")} ${esc(retry)}</button>` : ""}</div></div>`;
  }
  // what changes on the end screen once the try is saved: "Saving…" goes, the carded line and the marking bar come
  const afterHTML = (R) => `${R.saved ? "" : `<p class="dim sm">${SPIN()} ${t("Saving…")}</p>`}${St.mistakes ? St.mistakes.cardedLine(R) : ""}${St.checks ? St.checks.endBar(R) : ""}`;
  function drawRun() {
    const R = P.run;
    if (!R) return;
    const qs = R.quiz.result.questions;
    const end = R.pos >= R.order.length, key = runKey(R);       // (each question starts at the top)
    modal(R.pos < 0 ? introHTML(R) : end ? endHTML(R) : questionHTML(R, qs[R.order[R.pos]]), { key });
    if (end && !R.saving && !R.saved) saveRun(R);
    $(".modal").classList.add("qz-modal");
    motion(key, !!R.checked, end ? 100 : Math.max(0, Math.round((100 * R.pos) / R.order.length)));
    math();
  }
  const runKey = (R) => `quiz-${R.id}-${R.pos >= R.order.length ? "end" : R.pos}`;
  async function saveRun(R) {
    R.saving = true;
    // each answer with what was typed and who marked it (practice.MARKS: the app checks a choice; "I got it" is yours)
    const answers = R.order.map((i) => { const q = R.quiz.result.questions[i], a = R.answers[q.n] || {}; return { ...a, n: q.n, got: a.got || 0, chose: a.chose ?? null, skipped: !!a.skipped, text: a.text || "", mark: a.mark || (q.type === "mc" ? "app" : "self") }; });
    const r = await call("quiz_attempt", R.id, { answers, only: R.only, started_at: R.started });
    R.saving = false;
    if (!r.ok) { toast(r.error, "error"); return; }
    R.saved = true;
    if (St.mistakes) St.mistakes.saved(R, r);                   // (its missed questions joined the cards: Undo)
    // (only that part, in place: the whole screen drawn again would cut the ring's and the blocks' moves short; drawn
    // again only when that part can't be found)
    if (P.run === R && R.pos >= R.order.length && $("#overlay .qz-end")) {
      const after = $("#overlay .qz-end .qz-after");
      if (after) after.innerHTML = afterHTML(R); else drawRun();
    }
    refresh(R.cid);
  }
  function step(fn) { const R = P.run; if (!R) return; fn(R); drawRun(); }

  // ------------------------------------------------------------------ studying the flashcards
  function ivl(s) {             // when an answer brings the card back: "10 min", "1 day", "3 months"
    const days = Math.round(s / 86400), months = Math.round(s / 2592000);
    if (s < 3600) return t.dur(Math.max(60, s));
    if (s < 86400) return t("{h} h", { h: Math.round(s / 3600) });
    return s < 86400 * 45 ? t.n(days, "{n} day", "{n} days") : t.n(months, "{n} month", "{n} months");
  }
  // a sitting with the course's cards due today (their grades kept in its schedule); o.weeks: only those weeks' cards
  // (the Practice tab's "Study one week", a week card's menu), o.days: a lecture's cards (its page's "Practise N
  // cards": all of them always come, cards.session; those not due yet last, each "cram"). o.cram (the Exam room's
  // "Cram", or a week with nothing due today): every card of those weeks, due or not; the schedule is left as it was
  // (cards.py). A lecture whose cards are all learnt and not due yet comes as such a run too (r.cram)
  async function study(cid, o = {}) {
    // (o.set: the flashcards just pasted, all of them: kit.js's "Study now")
    const r = await call("cards_session", cid, o.weeks || [], o.days || [], ...(o.cram || o.set ? [!!o.cram] : []), ...(o.set ? [o.set] : []));
    if (!r.ok) { toast(r.error, "error"); return; }
    if (!r.cards.length) {
      const cram = o.weeks && !o.cram && r.total ? { label: t("Go through them all"), act: "fc-cram", data: { cid, weeks: o.weeks.join(",") } } : undefined;
      toast(o.set ? t("The pasted cards aren't in your deck any more.")
        : o.days ? (r.aside ? t("This lecture's cards are set aside. Bring them back on the Study tab.") : t("This lecture's cards aren't in your deck yet."))
        : o.weeks ? (r.total ? t("Nothing from {weeks} to study today.", { weeks: weekSpan(o.weeks) }) : t("No flashcards from {weeks} yet.", { weeks: weekSpan(o.weeks) }))
          : t("Nothing to study in this course today."), "info", cram);
      return;
    }
    P.study = { cid, queue: r.cards.slice(), pos: 0, shown: false, done: 0, seen: new Set(), again: 0, cram: !!o.cram || !!r.cram, days: o.days || null,
      total: new Set(r.cards.map((c) => c.id)).size };          // (the cards it started with: one answered Again comes back, it is no new card)
    if (o.days && r.cram && !o.cram) toast(t("None of this lecture's cards is due yet, so going through them now doesn't change when they come back."), "info");
    restart();
    drawStudy();
  }
  // a sitting ended (Stop, Close, Escape): the counts follow; a lecture's page counts its cards again ("Practise N cards")
  function studyEnded(X) {
    if (!X) return;
    if (X.done) refresh(X.cid);
    const d = S.day, notes = d && X.days && X.days.includes(d.day_key) && (d.notes || []).find((n) => n.kind === "flashcards");
    if (!notes) return;
    call("cards_session", X.cid, [], X.days).then((r) => {
      if (!r.ok || S.day !== d) return;
      notes.practise = r.cards.length;
      if (S.view.name === "day" && St.renderNotes) St.renderNotes();
    });
  }
  // the cards gone through in this sitting: each once, however often it was answered (one answered Again comes back a
  // few cards later and isn't done before that); X.done counts the answers
  const doneCards = (X) => {
    const later = new Set(X.queue.slice(X.pos).map((c) => c.id));
    return [...(X.seen || [])].filter((id) => !later.has(id)).length;
  };
  // how far a sitting is: the cards finished of the cards it started with ("4 of 20 done"), its bar the same share:
  // it never goes back (an answer of Again puts the card later in the queue, but it was never finished). Before,
  // the bar was the place in a queue that grew with every Again, and "7 left" counted the cards coming back too
  function studyProgress(X, key) {
    const total = X.total || new Set(X.queue.map((c) => c.id)).size, done = Math.min(total, doneCards(X));
    return { done, total, text: t("{n}/{total} done", { n: done, total }), pct: Math.round((100 * done) / Math.max(1, total)),
      bar: `<div class="fc-bar" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${done}">${bar(key || "", Math.round((100 * done) / Math.max(1, total)))}</div>` };
  }
  // the head of a card: the course and what kind of sitting, how far it is, the card's ⋯ (mistakes.js), the bar
  function studyHead(X, c, key) {
    const code = (St.findCourse(X.cid) || {}).code || "", pr = studyProgress(X, key);
    return { pr, html: `<div class="fc-top"><b>${I("layers", "sm")} ${esc(code)} · ${X.cram ? t("cram") : t("flashcards")}</b><span class="dim sm">${esc(pr.text)}</span>${St.mistakes ? St.mistakes.cardBtn(c) : ""}</div>
      ${pr.bar}` };
  }
  function drawStudy() {
    const X = P.study; if (!X) return;
    // Escape or a click beside it ends the session as Stop does: the counts of what is left today come again
    St.onModalClose = () => { const Y = P.study; P.study = null; studyEnded(Y); };
    const c = X.queue[X.pos], code = (St.findCourse(X.cid) || {}).code || "", tn = tone(X.cid);
    if (!c) {
      // (5.0: a calm end, the course's colour round its tick)
      modal(`<div class="fc fc-study fc-end${tn.cls}"${tn.style}><div class="st-done">${I("check", "lg")}</div>
        <h2>${X.cram ? (X.days ? t("Done with this lecture's cards") : t("Done with these weeks' cards")) : t("Done for today")}</h2>
        <p class="lead">${esc(t.n(doneCards(X), "You went through {n} card.", "You went through {n} cards."))}</p>
        <p class="dim sm"${X.cram ? "" : ` title="${esc(t("Each card comes back just before you would forget it, so a few minutes a day keeps it all fresh."))}"`}>${esc(X.cram ? t("Cramming doesn't change when your cards come back.") : t("A few minutes a day keeps it fresh."))}</p>
        <div class="actions"><button class="btn primary" data-act="fc-close" autofocus>${t("Close")}</button></div></div>`, { key: "card-end" });
      $(".modal").classList.add("fc-modal");
      motion("card-end", false, 100);
      return;
    }
    const key = `card-${X.pos}-${c.id}`;
    // a missed multiple-choice question: asked with its options, marked by the app (mistakes.js)
    if (St.mistakes && St.mistakes.isMC(c)) {
      modal(St.mistakes.studyHTML(X, c, code, key), { key }); $(".modal").classList.add("fc-modal");
      motion(key, X.picked != null, studyProgress(X).pct); math(); return;
    }
    // (a lecture's card not due yet, after its due and new ones: its answer leaves its schedule alone, as a cram's)
    const nx = c.next || {}, early = X.cram || !!c.cram, head = studyHead(X, c, key);
    const grade = (g, label, cls, no) => `<button class="btn fc-g ${cls}" data-act="fc-grade" data-g="${g}" ${g === "good" ? "autofocus" : ""}><b>${label}</b><span>${early ? "" : esc(ivl(nx[g] || 0))}</span>${kbd(no)}</button>`;
    const tags = `${c.stressed ? `<span class="pill due">${I("star")}${t("Stressed by the lecturer")}</span>` : ""}${!c.state ? `<span class="pill">${t.c("card", "New")}</span>` : ""}${c.cram && !X.cram ? `<span class="pill" title="${esc(t("Going over it now doesn't change when it comes back."))}">${t("Not due yet")}</span>` : ""}`;
    // (5.0: the card itself, its front and, once shown, its back under a line; what it comes from under the card)
    modal(`<div class="fc fc-study${tn.cls}"${tn.style}>${head.html}
      <div class="fc-card${X.shown ? " shown" : ""}">${tags ? `<div class="fc-tags">${tags}</div>` : ""}
        ${c.origin === "quiz" ? `<div class="qz-kind">${esc(t("A question you missed"))}${(c.quiz || {}).title ? ` · ${esc(c.quiz.title)}` : ""}</div>` : ""}
        <div class="fc-q md">${md(c.q)}</div>
        ${X.shown ? `<div class="fc-a"><div class="fc-a-t md">${md(c.a)}</div></div>` : ""}</div>
      <div class="fc-meta">${X.shown ? sourceHTML(c.source, X.cid) : ""}</div>
      <div class="actions${X.shown ? " fc-grades" : ""}" title="${esc(X.shown ? t("Keys: 1 Again, 2 Hard, 3 Good, 4 Easy") : t("Key: Space shows the answer"))}">${X.shown ? `${grade("again", t("Again"), "again", "1")}${grade("hard", t("Hard"), "hard", "2")}${grade("good", t("Good"), "good", "3")}${grade("easy", t("Easy"), "easy", "4")}`
        : `<button class="btn ghost" data-act="fc-close">${t.c("flashcards", "Stop")}</button><button class="btn primary fc-flip" data-act="fc-flip" autofocus>${t("Show the answer")}${kbd(t.c("key", "Space"))}</button>`}</div></div>`, { key });
    $(".modal").classList.add("fc-modal");
    motion(key, !!X.shown, head.pr.pct);
    math();
  }
  async function gradeCard(g) {
    const X = P.study; if (!X || X.grading) return;
    const c = X.queue[X.pos]; if (!c) return;
    X.grading = true;
    const r = await call("cards_grade", X.cid, c.id, g, ...(X.cram || c.cram ? [true] : []));
    X.grading = false;
    if (!r.ok) { toast(r.error, "error"); return; }
    X.done++; if (X.seen) X.seen.add(c.id);
    const back = (new Date(r.state.due).getTime() - Date.now()) / 1000;
    if (r.state.step !== -1 && back < 20 * 60) {   // again in this sitting: forgotten, a few cards later; a learning
      // step, at the end (a learnt card waits for its study day, even when that starts at 04:00 in a few minutes)
      X.queue.splice(back < 120 ? Math.min(X.queue.length, X.pos + 4) : X.queue.length, 0, { ...c, state: r.state, next: r.state.next });
    }
    X.pos++; X.shown = false;
    drawStudy();
  }

  // ------------------------------------------------------------------ Anki
  const X2 = { cid: "", weeks: new Set() };      // the Anki dialog
  function exportDialog(cid) {
    const p = P.course[cid] || {}, d = p.deck || {}, code = (St.findCourse(cid) || {}).code || "";
    if (X2.cid !== cid) { X2.cid = cid; X2.weeks = new Set(); }
    const weeks = d.weeks || [];
    modal(`<h2>${I("download")} ${t("Export to Anki")}</h2>
      <p class="lead">${esc(t.n(d.total || 0, "{code}: {n} card, with its source, tagged by course and week.", "{code}: {n} cards, each with its source, tagged by course and week.", { code }))}</p>
      ${weeks.length > 1 ? `<div class="field"><label class="cp-label">${t("Weeks")} <span class="dim sm">${X2.weeks.size ? t("{n} picked", { n: X2.weeks.size }) : t("all weeks")}</span></label>
        <div class="fchips">${weeks.map((w) => `<button class="fchip ${X2.weeks.has(w) ? "on" : ""}" data-act="ax-week" data-no="${w}">${esc(t("Week {n}", { n: w }))}</button>`).join("")}</div></div>` : ""}
      <p class="dim sm rl-note" title="${esc(t("Anki opens the .apkg file with a double click and puts the cards in the deck IEUStudia::{code}. Exporting again later updates them instead of adding them twice. No Anki yet? It is free at apps.ankiweb.net.", { code }))}">${esc(t("Exporting again updates the deck, with no doubles."))} ${esc(t("No Anki yet? It is free at apps.ankiweb.net."))}</p>
      <div class="actions"><button class="btn ghost" data-act="ax-go" data-how="txt" title="${esc(t("A text file Anki imports (File, then Import)"))}">${t("Text file…")}</button><span class="spacer"></span>
        <button class="btn" data-act="modal-close">${t("Cancel")}</button>
        <button class="btn" data-act="ax-go" data-how="open" title="${esc(t("Opens it in Anki right away (Anki must be installed)"))}">${t("Open in Anki")}</button>
        <button class="btn primary" data-act="ax-go" data-how="apkg" autofocus>${I("download", "sm")} ${t("Save for Anki…")}</button></div>`);
  }

  // ------------------------------------------------------------------ keys in the quiz and the cards
  document.addEventListener("keydown", (e) => {
    const m = $("#overlay .modal"); if (!m || e.ctrlKey || e.altKey || e.metaKey) return;
    const tgt = e.target || {}, typing = tgt.matches && tgt.matches("input, textarea, select");
    const onButton = tgt.tagName === "BUTTON";       // (Enter and Space on a button press it already)
    if (m.querySelector(".fc-study") && P.study && !typing) {
      const X = P.study;
      if (St.mistakes && St.mistakes.studyKey(e, X)) return;       // (a missed multiple-choice question's keys)
      if (!X.shown && (e.key === " " || e.key === "Enter") && !onButton) { e.preventDefault(); X.shown = true; drawStudy(); }
      else if (X.shown && ["1", "2", "3", "4"].includes(e.key)) { e.preventDefault(); gradeCard(["again", "hard", "good", "easy"][+e.key - 1]); }
      return;
    }
    const R = P.run;
    if (!m.querySelector(".qz") || !R || typing || R.pos < 0 || R.pos >= R.order.length) return;
    const k = e.key.length === 1 ? e.key.toLowerCase() : "", i = k ? ("1234".includes(k) ? "1234".indexOf(k) : "abcd".indexOf(k)) : -1;
    if (!R.checked && i >= 0 && m.querySelector(`.qz-opt[data-i="${i}"]`)) {
      e.preventDefault(); step((x) => { x.picked = i; });
      // (the focus goes to the choice picked, so Enter then checks it rather than picking the one clicked before)
      const o = $(`#overlay .qz-opt[data-i="${i}"]`); if (o) o.focus({ preventScroll: true });
    }
    // (Enter on the choice already picked checks it, as the Check button's Enter says; on another choice it picks that one)
    else if (e.key === "Enter" && (!onButton || (!R.checked && tgt.dataset && tgt.dataset.act === "qz-pick" && +tgt.dataset.i === R.picked))) {
      const btn = m.querySelector(R.checked ? "[data-act='qz-next']" : "[data-act='qz-check']:not(:disabled)");
      if (btn) { e.preventDefault(); btn.click(); }
    }
  });

  // a quiz just started (in the Make window, create.js): its row at once, the moments' ticks done with; shown
  // (show false: another window opened meanwhile) on the Practice tab
  const asRow = (plan, cid) => ({ ...plan, course_id: plan.course_id || cid, weeks: (plan.scope || {}).weeks || [], days: (plan.scope || {}).days || [], focus: (plan.scope || {}).focus || "", questions: (plan.scope || {}).questions || 0, tries: 0 });
  function quizStarted(cid, plan, stressed, show = true) {
    if (stressed) delete P.picked[cid];
    if (plan) P.fresh[cid] = { plan, at: Date.now() };          // (kept on the tab until the course's list has it)
    const p = P.course[cid];
    if (p && plan && !p.quizzes.some((x) => x.id === plan.id)) p.quizzes.unshift(asRow(plan, cid));
    // no toast: the quiz's own row says it is being written and that the app can be used meanwhile (at 1024×700 the
    // toast covered the row's Stop button); the row is brought into view instead
    // (from another page, an Exam room: once the course page is drawn with it, not before)
    if (onTab(cid)) { renderView(); inView(plan && plan.id); } else if (show) go({ name: "course", courseId: cid, tab: "practice", show: plan && plan.id });
    loadCourse(cid);
  }

  // ------------------------------------------------------------------ wiring
  // (study(cid, {weeks, days}): a lecture's page and a week card open it; quizDialog(cid, preset): the Make window's,
  // create.js adds it; refresh, gradeCard, drawStudy and showRun: mistakes.js)
  St.practice = { tab, lect: lecturerPart, tabCount, weekCards, load: loadCourse, refresh, quizStarted, study, gradeCard, drawStudy, doneCards, studyProgress, studyHead, tone, kbd,
    showRun: (R) => { P.run = R; drawRun(); St.onModalClose = () => { if (onTab(R.cid)) renderView(); }; } };
  const goHome = St.onGo.home;
  St.onGo.home = (v) => { if (goHome) goHome(v); loadSummary(false); };
  const goCourse = St.onGo.course;
  St.onGo.course = (v) => { if (goCourse) goCourse(v); if (v.tab === "practice" || shows(v.courseId)) loadCourse(v.courseId); };
  // opened from another page to show one thing (v.show: a quiz just started, by its id, or "mistakes" from an Exam
  // room's Go over them): scrolled to once the tab is drawn with the course's details (its heads-up box moves it)
  St.after = St.after || {};
  const afterCourse = St.after.course;
  St.after.course = (v) => {
    if (afterCourse) afterCourse(v);
    if (P.lit) relight();
    if (!v.show || v.tab !== "practice" || !(S.cd || {})[v.courseId] || !P.course[v.courseId]) return;
    // (what was made for the course comes above them a moment later, mystudy.js: scrolled to once it is there, or
    // they would be pushed out of view again)
    if (S.mystudy && !S.mystudy.data && !S.mystudy.failed && St.mystudy) return;
    const k = v.show, el = litEl(k);
    v.show = null;
    if (el && el.scrollIntoView) { el.style.scrollMarginBottom = "72px"; el.scrollIntoView({ block: "center", behavior: "instant" }); light(k); }
  };
  // a run going on: its bar, step and wait line change where they are (the whole tab drawn again on every event, up
  // to twice a second, took the focus away); false when the row isn't drawn that way yet
  function inPlace(x) {
    const mine = (sel, key) => [...document.querySelectorAll(sel)].filter((b) => b.dataset[key] === x.id);
    const progs = mine(".pr-prog[data-id]", "id"), waits = mine(".pl-wait[data-wait]", "wait");
    if (!progs.length || (x.wait && St.waitLine && !waits.length)) return false;
    progs.forEach((b) => {
      const bar = b.querySelector(".bar i"), msg = b.querySelector(".pr-msg");
      if (bar) bar.style.width = `${Math.round(100 * (x.progress || 0))}%`;
      if (msg) msg.textContent = x.message || t("Waiting…");
    });
    if (x.wait && St.waitLine) waits.forEach((b) => { b.innerHTML = St.waitLine(x.wait); });
    return true;
  }
  const onPlan = St.onEvents.plan;
  St.onEvents.plan = (e) => {
    if (!["quiz", "cards"].includes(e.kind)) { if (onPlan) onPlan(e); return; }
    if (St.nowJob) St.nowJob(e);           // (a chat's line that started it)
    const p = P.course[e.course_id];
    const row = p && [...(p.quizzes || []), ...(p.card_sets || [])].find((x) => x.id === e.id);
    const going = !!row && row.status === "running" && e.status === "running" && (e.title || row.title) === row.title;
    if (row) Object.assign(row, { status: e.status, stage: e.stage, progress: e.progress, message: e.message, error: e.error, title: e.title || row.title, wait: e.wait || null });
    if (going && (!onTab(e.course_id) || inPlace(row))) return;          // (the Practice page shows only that it runs)
    if (e.status === "done") {
      if (e.source !== "chat") {          // (a chat's "/quiz": its card under the answer says so)
        // (the course's code before a card set's name: two courses' "Weeks 5–6 cards" are told apart)
        const code = (St.findCourse && (St.findCourse(e.course_id) || {}).code) || "", named = code && e.title ? `${code} · ${e.title}` : e.title || "";
        toast(e.kind === "quiz" ? t("Quiz ready: {title}", { title: e.title || "" }) : t("Cards ready: {title}", { title: named }), "success",
          e.kind === "quiz" ? { label: t("Practise"), act: "qz-play", data: { id: e.id } } : null);
      }
      refresh(e.course_id);
    } else if (e.status === "error") {
      toast(e.kind === "quiz" ? t("Quiz: {error}", { error: e.error || t("failed") }) : setError(e), "error");
    }
    if (onTab(e.course_id)) {
      if (!row && e.status !== "done") loadCourse(e.course_id);
      renderView();
    }
  };
  St.onEvents.stressed = (e) => {
    delete P.stressFail[e.course_id];
    if (e.phase === "start") P.stressing = e.course_id;
    else {
      P.stressing = null;
      if (e.phase === "done") { toast(t("Your exam list is ready."), "success"); P.sumOpen.add(e.course_id); loadCourse(e.course_id); }
      else if (!e.cancelled) { P.stressFail[e.course_id] = e.message || t("The AI could not finish"); toast(P.stressFail[e.course_id], "error"); }
    }
    if (shows(e.course_id)) renderView();
  };
  St.inputActs = (St.inputActs || []).concat(["st-pick"]);    // checkboxes: app.js passes their clicks on

  Object.assign(A, {
    // (data-show: what to bring into view there, "cards" for the Flashcards card, a quiz's id for its row)
    "pr-open": (el) => go({ name: "course", courseId: el.dataset.cid, tab: "practice", ...(el.dataset.show ? { show: el.dataset.show } : {}) }),
    "pr-reload": (el) => { delete P.failed[el.dataset.cid]; loadCourse(el.dataset.cid); renderView(); },
    "pr-moment": (el) => openMoment(el.dataset.day, +el.dataset.part || 1, +el.dataset.t || 0),
    "pr-page": (el) => {
      const back = P.run && $("#overlay .qz") ? drawRun : P.study && $("#overlay .fc-study") ? drawStudy : null;
      showPage(el.dataset.cid, el.dataset.id, el.dataset.page, back);
    },
    "pr-page-go": (el) => showPage(V.cid, V.id, V.page + +el.dataset.d, V.back),
    "pr-page-back": () => { if (V.back) V.back(); else closeModal(); },
    // quizzes
    "qz-play": (el) => playQuiz(el.dataset.id),
    "qz-resume": () => { if (P.run) playQuiz(P.run.id); },
    "qz-start": () => step((R) => { R.pos = 0; R.picked = null; R.checked = false; R.text = ""; }),
    "qz-pick": (el) => step((R) => { if (!R.checked) R.picked = +el.dataset.i; }),
    "qz-check": () => step((R) => {
      const q = R.quiz.result.questions[R.order[R.pos]];
      const box = $("#qz-text"); if (box) R.text = box.value.trim();
      R.checked = true;
      if (q.type === "mc") R.answers[q.n] = { got: R.picked === q.answer ? 1 : 0, chose: R.picked };
    }),
    "qz-skip": () => step((R) => {
      const q = R.quiz.result.questions[R.order[R.pos]];
      R.answers[q.n] = { got: 0, skipped: true, chose: null };
      if (q.type === "mc") { R.checked = true; R.picked = null; return; }       // the answer, then on
      R.pos++; R.picked = null; R.checked = false; R.text = "";
    }),
    "qz-self": (el) => step((R) => {
      const q = R.quiz.result.questions[R.order[R.pos]];
      R.answers[q.n] = { ...R.answers[q.n], got: +el.dataset.got, text: R.text };     // (with a checked result's own)
      R.pos++; R.picked = null; R.checked = false; R.text = "";
    }),
    "qz-next": () => step((R) => { R.pos++; R.picked = null; R.checked = false; R.text = ""; }),
    "qz-retry": (el) => playQuiz(el.dataset.id, el.dataset.only.split(",").map(Number).filter(Boolean)),
    "qz-delete": async (el) => {
      if (!(await St.ask({ title: t("Delete this quiz?"), text: t("Its questions and your scores go with it."), ok: t("Delete"), danger: true }))) return;
      const r = await call("quiz_delete", el.dataset.id);
      if (!r.ok) { toast(r.error, "error"); return; }
      if (P.run && P.run.id === el.dataset.id) P.run = null;
      delete P.runs[el.dataset.id];
      Object.keys(P.fresh).forEach((cid) => { if (P.fresh[cid].plan.id === el.dataset.id) delete P.fresh[cid]; });
      // (its missed questions, "Where you lose points" and its mistake cards went with it: its course again)
      const cids = Object.keys(P.course).filter((cid) => (P.course[cid].quizzes || []).some((x) => x.id === el.dataset.id));
      Object.values(P.course).forEach((p) => { p.quizzes = (p.quizzes || []).filter((x) => x.id !== el.dataset.id); });
      renderView();
      if (cids.length) cids.forEach(refresh); else loadSummary(false);
    },
    "menu-qz": (el) => {
      const p = P.course[el.dataset.cid] || {}, q = (p.quizzes || []).find((x) => x.id === el.dataset.id) || {};
      const off = new Set(q.removed || []);                // (the ones removed since aren't asked again)
      const last = q.last && (q.last.answers || []).filter((a) => (a.got || 0) < 1 && !off.has(a.n)).map((a) => a.n);
      St.menu(el, [
        ...(last && last.length ? [{ id: "missed", icon: "retry", label: t.n(last.length, "Try {n} missed question", "Try {n} missed questions"), run: () => playQuiz(q.id, last) }] : []),
        { id: "pdf", icon: "file-text", label: t("Open as PDF"), desc: t("Questions first, answers at the end"), run: () => pdf(q.id, "open") },
        { id: "save", icon: "download", label: t("Save the PDF…"), run: () => pdf(q.id, "save") },
        "-",
        { id: "del", icon: "x", label: t("Delete"), run: () => A["qz-delete"]({ dataset: { id: q.id } }) }]);
    },
    // flashcards
    "fc-study": (el) => study(el.dataset.cid),
    "fc-cram": (el) => study(el.dataset.cid, { weeks: String(el.dataset.weeks || "").split(",").map(Number).filter(Boolean), cram: true }),
    // the cards' ⋯ (5.0: one button on the card): one week, cards from files, Anki
    "menu-fc": (el) => {
      const cid = el.dataset.cid, d = (P.course[cid] || {}).deck || {}, ds = { dataset: { cid } };
      St.menu(el, [
        ...((d.weeks || []).length > 1 ? [{ id: "week", icon: "calendar", label: t("Study one week"), desc: t("Only the cards of the week you pick"), run: () => A["menu-fc-week"](el) }] : []),
        { id: "make", icon: "ai", label: t("Make cards from files"), run: () => (canAI() ? A["fc-make"](ds) : St.aiOffAsk && St.aiOffAsk(true)) },
        ...(d.total ? [{ id: "anki", icon: "download", label: t("Export to Anki"), desc: t("Your cards as an Anki deck"), run: () => A["fc-export"](ds) }] : [])]);
    },
    "menu-qz-more": (el) => St.menu(el, [{ id: "paste", icon: "inbox", label: t("Paste from ChatGPT or Claude"), desc: t("Play a quiz or cards that ChatGPT or Claude wrote."), run: () => A["kit-paste"]({ dataset: { cid: el.dataset.cid } }) }]),
    "menu-fc-week": (el) => {             // "Study one week": each week with what it has to study today
      const cid = el.dataset.cid, d = (P.course[cid] || {}).deck || {}, each = d.week_counts || {};
      St.menu(el, (d.weeks || []).map((no) => {
        const n = each[String(no)] || {};
        return { id: `w${no}`, icon: "layers", label: t("Week {n}", { n: no }), run: () => study(cid, { weeks: [no] }),
          desc: n.today ? t.n(n.today, "{n} to study today", "{n} to study today") : t.n(n.total || 0, "{n} card, done for today", "{n} cards, done for today") };
      }));
    },
    "fc-flip": () => { if (P.study) { P.study.shown = true; drawStudy(); } },
    "fc-grade": (el) => gradeCard(el.dataset.g),
    "fc-close": () => { const X = P.study; P.study = null; closeModal(); studyEnded(X); },
    "fc-set-delete": async (el) => { const r = await call("cards_set_delete", el.dataset.id); if (!r.ok) toast(r.error, "error"); Object.keys(P.course).forEach(loadCourse); },
    "fc-export": (el) => exportDialog(el.dataset.cid),
    "ax-week": (el) => { const n = +el.dataset.no; if (X2.weeks.has(n)) X2.weeks.delete(n); else X2.weeks.add(n); exportDialog(X2.cid); },
    "ax-go": async (el) => {
      el.disabled = true;
      const r = await call("cards_export", X2.cid, el.dataset.how, [...X2.weeks]);
      el.disabled = false;
      if (!r.ok) { toast(r.error, "error"); return; }
      if (!r.saved) return;                         // the save dialog was closed
      closeModal();
      toast(el.dataset.how === "open" ? t.n(r.cards || 0, "{n} card sent to Anki.", "{n} cards sent to Anki.")
        : t("Saved: {file}", { file: r.saved }), "success");
    },
    // what the lecturer stressed
    "st-week": (el) => { P.week[el.dataset.cid] = el.dataset.week; renderView(); },
    "st-pick": (el) => {               // a checkbox, or (From your lecturer) a button that toggles
      const set = P.picked[el.dataset.cid] || (P.picked[el.dataset.cid] = new Set());
      if ("checked" in el ? el.checked : !set.has(el.dataset.id)) set.add(el.dataset.id); else set.delete(el.dataset.id);
      renderView();
    },
    "st-sum-fold": (el) => { const cid = el.dataset.cid; if (P.sumOpen.has(cid)) P.sumOpen.delete(cid); else P.sumOpen.add(cid); renderView(); },
    "st-quiz": (el) => {                  // a quiz on the moments ticked (or those that stand out in the weeks shown)
      const cid = el.dataset.cid, items = quizMoments(cid);
      if (!items.length) { toast(t("Tick the moments you want questions on."), "info"); return; }
      // (the Make window: create.js)
      if (St.practice.quizDialog) St.practice.quizDialog(cid, { mode: "stressed", ids: items.map((it) => it.id), days: [...new Set(items.map((it) => it.day_key))],
        items: items.map((it) => ({ id: it.id, text: it.text, day: it.day, ts: it.ts })),
        picked: !!(P.picked[cid] && P.picked[cid].size) });        // (none ticked: those that stand out, not "you picked")
    },
    "st-more": (el) => { const k = el.dataset.key; if (P.more.has(k)) P.more.delete(k); else P.more.add(k); renderView(); },
    "st-sum": async (el) => {
      const cid = el.dataset.cid;
      const r = await call("stressed_summarize", cid, St.effortPick && St.isChatGPT() ? St.effortPick("st") : "");
      if (!r.ok) { toast(r.error, "error"); return; }
      delete P.stressFail[cid];
      P.stressing = cid; if (shows(cid)) renderView();
    },
  });
  async function pdf(id, how) {
    toast(t("Making the PDF…"), "info");
    const r = await call("quiz_pdf", id, how);
    if (!r.ok) toast(r.error, "error");
    else if (r.saved) toast(t("Saved: {file}", { file: r.saved }), "success");
  }

  // ------------------------------------------------------------------ the browser preview's made-up practice
  const ago = (days) => new Date(Date.now() - days * 864e5).toISOString().slice(0, 19);
  const mocks = St.mocks || {};
  mocks.practice_summary = () => ({ ok: true, due: 7, courses: [
    { id: "17933", code: "MATH 240", deck: { total: 24, today: 5 }, quizzes: 2, material: true, stressed: 3,
      last_try: { score: 7, total: 10, finished_at: ago(2) } },
    { id: "19226", code: "EEE 215", deck: { total: 9, today: 2 }, quizzes: 1, material: true, stressed: 1, last_try: null },
    { id: "17653", code: "EEE 242", deck: { total: 0, today: 0 }, quizzes: 0, material: true, stressed: 0, last_try: null },
    { id: "16988", code: "MATH 250", deck: { total: 0, today: 0 }, quizzes: 0, material: false, last_try: null }] });
  // (what was stressed: in the course's transcribed lecture, in its week, so From your lecturer mixes it by date)
  const stressedMock = (cid) => {
    const lec = ((St.findCourse(cid) || {}).days || []).find((x) => x.any_done) || { date: ago(6).slice(0, 10), day_key: `${cid}|x|lecture` };
    const mon = new Date(); mon.setHours(0, 0, 0, 0); mon.setDate(mon.getDate() - ((mon.getDay() + 6) % 7));
    const no = 7 + Math.floor((Date.parse(lec.date + "T00:00:00") - mon) / (7 * 864e5)), at = { day: lec.date, day_key: lec.day_key };
    return { total: 3, counts: { exam: 1, stressed: 2, not_needed: 1 }, untranscribed: 1,
      weeks: [{ no, topic: "", items: [{ id: "s2", kind: "exam", text: "I will ask this in the midterm, so learn the variance formula", hl: [0, 30], ...at, part: 3, t: 1500, ts: "25:00", n: 2, top: true },
        { id: "s1", kind: "stressed", text: "Be careful with the denominator", hl: [0, 10], ...at, part: 2, t: 300, ts: "05:00", n: 1, top: true },
        { id: "s3", kind: "stressed", text: "Draw the tree first, then multiply along the branches", hl: [0, 19], ...at, part: 1, t: 1500, ts: "25:00", n: 1, top: true }] }],
      not_needed: [{ id: "s4", kind: "not_needed", text: "You are not responsible for the proof", hl: [0, 3], ...at, part: 1, t: 50, ts: "00:50", n: 1, week: no }] };
  };
  mocks.practice_course = (cid) => ({ ok: true,
    deck: { total: 24, due: 5, new: 3, today: 5, learnt: 11, lecture: 18, files: 6, lecture_days: 2, weeks: [5, 6] },
    quizzes: [{ id: "q1", course_id: cid, title: "Bayes' theorem", status: "done", weeks: [5, 6], days: [], focus: "Quiz 2", questions: 10,
      created_at: ago(5), tries: 2, best: { score: 8, total: 10 }, last: { score: 7, total: 10, answers: [] } },
    { id: "q2", course_id: cid, title: "Random variables", status: "done", weeks: [6], days: [], focus: "", questions: 8, created_at: ago(1), tries: 0 }],
    card_sets: [],
    stressed: stressedMock(cid),
    mistakes: [5, 8, 9].map((n) => ({ plan_id: "q1", n, title: "Bayes' theorem", at: ago(2), misses: 1, q: mockQs(cid)[n - 1], answer: { n, got: 0, ...(n === 5 ? { chose: 1, mark: "app" } : { text: "0.95", mark: "self" }) }, card_id: `x${n}`, due: "" })),
    weak: { attempts: 2, quizzes: 1, answers: 20, los: [
      { no: 3, text: "Use Bayes' theorem", tried: 8, right: 4, questions: 4, quizzes: 1, share: 0.5, status: "shaky", missed: [{ plan_id: "q1", n: 5 }, { plan_id: "q1", n: 8 }] },
      { no: 2, text: "Tell independent events", tried: 6, right: 5, questions: 3, quizzes: 1, share: 0.83, status: "solid", missed: [] }], topics: [] } });
  // one made-up quiz, card deck and replay, so every screen of a run can be seen in the preview
  const lect = (cid, part, sec, ts) => ({ kind: "lecture", day_key: `${cid}|2026-10-21|lecture`, date: "2026-10-21", part, t: sec, ts });
  const page = (no) => ({ kind: "file", id: "m5", name: "Week05_Student.pdf", page: no });
  const mockQs = (cid) => {
    const mc = (n, q, options, answer, why, wrong, source, level = "medium") => ({ n, type: "mc", q, options, answer, why, wrong, source, level, los: [3] });
    return [
      mc(1, "What does $P(A \\mid B)$ equal?", ["$P(A \\cap B) / P(B)$", "$P(A) P(B)$", "$P(B) / P(A)$", "$P(A \\cup B)$"], 0, "We look only at the part of $B$ that is also in $A$.", ["", "That is $P(A \\cap B)$ when they are independent.", "This leaves out $A \\cap B$.", "That is “A or B”."], page(12), "easy"),
      mc(2, "A test finds 95% of ill people and 1% are ill. Of 100 positives, most are…", ["ill", "healthy", "half and half", "impossible to say"], 1, "So few people are ill that the false positives outnumber them.", ["The 95% is about the ill, not about the positives.", "", "That needs equal numbers of both.", "Bayes' theorem says it."], lect(cid, 1, 845, "14:05")),
      mc(3, "$A$ and $B$ are independent. $P(A) = 0.4$ and $P(B) = 0.5$. What is $P(A \\cap B)$?", ["0.9", "0.2", "0.1", "0.45"], 1, "Multiply them: $0.4 \\cdot 0.5$.", ["That is their sum.", "", "", "That is their mean."], page(4), "easy"),
      mc(4, "Which one is always true?", ["$P(A) + P(B) = 1$", "$P(A \\cap B) = 0$", "$P(A) + P(A^c) = 1$", "$P(A \\mid B) = P(A)$"], 2, "An event and its complement fill the whole space.", ["Only for complements.", "Only for disjoint events.", "", "Only for independent events."], page(2), "easy"),
      mc(5, "Are disjoint events with positive probability independent?", ["No", "Yes", "Only if they are equal", "Only in a fair game"], 0, "If one happens, the other cannot.", ["", "Their product is positive, but $P(A \\cap B) = 0$.", "Equal events are not disjoint.", "The game changes nothing."], lect(cid, 2, 300, "05:00")),
      mc(6, "What is the denominator in Bayes' theorem?", ["The prior", "The posterior", "The total probability of the evidence", "The likelihood"], 2, "It adds the evidence over every case.", ["", "", "", ""], lect(cid, 2, 300, "05:00")),
      { n: 7, type: "short", q: "Why do we divide by $P(B)$ in $P(A \\mid B)$?", model: "So that the probabilities inside $B$ add up to 1 again.", points: ["$B$ is the new whole", "they must add up to 1"], source: lect(cid, 1, 845, "14:05"), level: "medium" },
      { n: 8, type: "short", q: "When can a very good test still give mostly false alarms?", model: "When the thing it looks for is very rare.", points: ["a small prior", "many healthy people tested"], source: lect(cid, 1, 845, "14:05"), level: "medium" },
      { n: 9, type: "problem", q: "1% of people are ill. The test finds 95% of them and is wrong for 5% of healthy people. Find $P(\\text{ill} \\mid +)$.", steps: ["$P(+) = 0.95 \\cdot 0.01 + 0.05 \\cdot 0.99 = 0.059$", "$P(\\text{ill} \\mid +) = 0.0095 / 0.059$"], model: "0.161", numeric: true, verified: true, source: page(14), level: "hard" },
      { n: 10, type: "problem", q: "Two machines make 60% and 40% of the parts. 2% and 5% of them are bad. Find the share of bad parts.", steps: ["$0.6 \\cdot 0.02 + 0.4 \\cdot 0.05$"], model: "0.032", numeric: true, verified: true, source: page(15), level: "medium" }];
  };
  mocks.quiz_get = (id) => ({ ok: true, quiz: { id, course_id: "17933", title: id === "q2" ? "Random variables" : "Bayes' theorem", status: "done", result: { removed: [], not_here: [], questions: mockQs("17933"),
    coverage: { weeks: [{ no: 5, topic: "Bayes' theorem" }, { no: 6, topic: "Random variables" }], kinds: { mc: 6, short: 2, problem: 2 }, files: ["Week05_Student.pdf"], lectures: ["2026-10-21"], focus: { name: "Quiz 2", week: 5 },
      los: [{ no: 3, text: "Use Bayes' theorem", n: 8 }], stressed_total: 3, stressed_hit: 2, materials_missing: ["Week06_Student.pdf"], days_missing: [], topics_missing: ["expected value"] } } },
    attempts: id === "q2" ? [] : [{ score: 7, total: 10, finished_at: ago(2), only: [] }, { score: 8, total: 10, finished_at: ago(4), only: [] }] });
  mocks.quiz_attempt = (id, a) => ({ ok: true, attempt: { id: "try", ...a }, attempts: [], carded: a.answers.filter((x) => x.got < 1).map((x) => `x${x.n}`) });
  mocks.quiz_check_number = (id, n, text) => ({ ok: true, verdict: !/^[\d.,\s%]+$/.test(text) ? "unknown" : text.includes(n === 9 ? "16" : "32") ? "right" : "wrong" });
  mocks.quiz_question = (id, n, what) => ({ ok: true, removed: what === "remove" ? [n] : [], not_here: what === "not_here" ? [n] : [] });
  mocks.quiz_mark_set = (id, attempt, n, got) => ({ ok: true, attempt: { id: attempt, answers: [{ n, got, mark: "self" }] } });
  mocks.quiz_mark = (id, attempt) => {
    const e = { plan_id: id, attempt_id: attempt, course_id: "17933" }, R = P.run;
    setTimeout(() => St.onEvents.quizmark({ ...e, phase: "done", marked: 2, answers: R.order.map((i) => R.quiz.result.questions[i]).filter((q) => q.type === "short")
      .map((q) => ({ n: q.n, got: 0.5, mark: "ai", ai_got: 0.5, ai_why: "You left out that it is rare.", ai_by: "Claude" })) }), 3000);
    return { ok: true, n: 2 };
  };
  mocks.practice_source = (cid, id, no) => ({ ok: true, name: "Week05_Student.pdf", page: no, pages: 18, text: "Conditional probability\n\nP(A | B) = P(A and B) / P(B), when P(B) > 0.\n\nExample: two dice are thrown. Their sum is 8. How likely is it that the first one shows a 5?" });
  const BOARD = "data:image/svg+xml," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 540"><rect width="960" height="540" fill="#fff"/><g font-family="Segoe UI" fill="#111"><text x="70" y="110" font-size="44" font-weight="700">Total probability</text><text x="70" y="230" font-size="36">P(B) = P(B | A) P(A) + P(B | not A) P(not A)</text></g><path d="M120 400h260M380 400l180-70M380 400l180 70" stroke="#0b6e43" stroke-width="8" fill="none"/></svg>');
  mocks.practice_moment = (cid, day, part, sec) => ({ ok: true, day_key: day, part, t: sec, ts: "14:05", date: "2026-10-21", slide: { n: 7, range: "13:20–15:50", title: "Total probability", image: BOARD },
    lines: [{ ts: "13:40", text: "Now look at the denominator." }, { ts: "14:05", text: "This is the total probability rule: add it over every case.", at: true }, { ts: "14:30", text: "If the illness is rare, the second term wins." }],
    clip: { from: 800, until: 950, range: "13:20–15:50" } });
  mocks.cards_session = (cid) => {
    const next = { again: 60, hard: 330, good: 600, easy: 345600 };
    return { ok: true, total: 24, cards: [
      { id: "k1", q: "What is $P(A \\mid B)$?", a: "$P(A \\cap B) / P(B)$, when $P(B) > 0$", source: lect(cid, 1, 845, "14:05"), stressed: true, state: null, next },
      { id: "k2", q: mockQs(cid)[4].q, a: "No", origin: "quiz", source: mockQs(cid)[4].source, state: { step: -1 }, next, quiz: { plan_id: "q1", n: 5, type: "mc", title: "Bayes' theorem", ...mockQs(cid)[4] } },
      { id: "k3", q: "When are $A$ and $B$ independent?", a: "When $P(A \\cap B) = P(A) P(B)$.", source: page(4), state: { step: -1 }, next: { again: 600, hard: 259200, good: 691200, easy: 5184000 } },
      { id: "k4", q: "What is a prior?", a: "What we believed before we saw the evidence.", source: page(11), state: { step: -1 }, next: { again: 600, hard: 259200, good: 691200, easy: 5184000 } },
      { id: "k5", q: "Variance of $X$, in one line?", a: "$E[X^2] - E[X]^2$", source: lect(cid, 2, 300, "05:00"), state: null, next }] };
  };
  mocks.cards_grade = (cid, id, g) => ({ ok: true, state: { step: g === "again" ? 0 : -1, due: new Date(Date.now() + (g === "again" ? 6e4 : 864e5)).toISOString().slice(0, 19), next: { again: 60, hard: 330, good: 600, easy: 345600 } } });
  ["cards_edit", "mistakes_uncard"].forEach((name) => { mocks[name] = () => ({ ok: true }); });
})();
