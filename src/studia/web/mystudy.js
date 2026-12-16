/* IEUStudia 5.0: My study (Çalışmalarım): everything made, as plain rows (videos, study guides, cheatsheets, quizzes,
 * cards), with the cards for today and the quiz questions still missed. It takes the place of the Study plans and
 * Practice pages: their old links open it (app.js: Studia.redirect). A course page's Study tab shows the same rows for
 * that course (course.js). Also the way into the Make window ("pg-make"): create.js's when it is there, else the
 * dialogs it replaces. Python's side: practice.study_list. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, go, renderView, skeleton, A } = St;
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const dmw = (iso) => (iso ? t.date(String(iso).slice(0, 10), "dmw") : "");
  const span = (weeks) => (St.pack ? St.pack.weekSpan(weeks) : (weeks || []).join(", "));
  const score = (x) => t.num(x, x % 1 ? 1 : 0);
  const M = S.mystudy = { data: null, kind: "all", q: "", asked: 0, failed: "" };

  // ------------------------------------------------------------------ the kinds, as the student calls them
  // (a review sheet is the short study guide, a study pack the full one; a plan made before 5.0 has no kind: videos)
  const KINDS = () => [["videos", t("Videos"), "youtube"], ["guide", t("Study guide"), "book"], ["sheet", t("Cheatsheet"), "sigma"],
    ["quiz", t("Quiz"), "list-checks"], ["cards", t("Cards"), "layers"]];
  const groupOf = (k) => (k === "prep" || k === "pack" ? "guide" : ["sheet", "quiz", "cards"].includes(k) ? k : "videos");
  const kindOf = (x) => KINDS().find((k) => k[0] === groupOf(x.kind));
  const kindName = (x) => (x.kind === "prep" ? `${t("Study guide")}, ${t.c("guide", "short")}` : x.kind === "pack" ? `${t("Study guide")}, ${t.c("guide", "full")}` : kindOf(x)[1]);
  const busy = (x) => ["running", "queued"].includes(x.status);

  // ------------------------------------------------------------------ data
  async function load() {
    const asked = ++M.asked;
    const r = await call("study_list");
    if (asked !== M.asked) return;
    if (!r.ok) { M.failed = r.error || t("Something went wrong"); if (!M.data) draw(); return; }
    M.data = r; M.failed = "";
    draw();
  }
  let again = 0;
  const loadSoon = () => { clearTimeout(again); again = setTimeout(load, 400); };
  const shown = () => S.view.name === "study" || (S.view.name === "course" && S.view.tab === "practice");
  function draw() { if (shown()) renderView(); }

  // ------------------------------------------------------------------ one row
  function stateText(x) {
    if (busy(x)) return x.message || t("Being made");
    if (x.status === "error") return t("Failed");
    if (x.status === "paused") return t("Stopped");
    if (x.kind === "quiz") return x.best ? t("Best: {score} of {total}", { score: score(x.best.score), total: x.best.total }) : x.questions ? t.n(x.questions, "{n} question", "{n} questions") : "";
    return "";
  }
  // what a click opens: a plan, guide or sheet its page; a finished quiz plays; cards and a quiz being written the
  // course's Study tab, where they are, brought into view (its Flashcards; the quiz's row)
  function openAttrs(x) {
    if (x.kind === "quiz" && x.status === "done") return `data-act="qz-play" data-id="${esc(x.id)}"`;
    if (x.kind === "quiz" || x.kind === "cards") return `data-act="pr-open" data-cid="${esc(x.course_id)}" data-show="${x.kind === "cards" ? "cards" : esc(x.id)}"`;
    return `data-act="plan-open" data-id="${esc(x.id)}"`;
  }
  // its picture (covers.js): a plan made before 5.0 has no kind, and is a video plan
  const PICS = ["videos", "prep", "pack", "sheet", "quiz", "cards"];
  const courseOf = (x) => St.findCourse(x.course_id) || { code: x.course_code };
  const pic = (x, cls = "") => (window.Covers ? Covers.kind(PICS.includes(x.kind) ? x.kind : "videos", courseOf(x)).replace('class="kind-pic', `class="kind-pic ${cls}`) : "");
  // its name as shown: its title (or focus) with a big first letter (ui5.js), else its kind
  const nameOf = (x) => { const s = x.title || x.focus || ""; return s ? (St.cap ? St.cap(s, "ui") : s) : kindName(x); };
  function rowHTML(x, withCourse = true) {
    const c = St.findCourse(x.course_id) || {}, k = kindOf(x);
    const name = nameOf(x);
    const sub = [kindName(x), x.parent_id ? t.c("noun", "Update") : "", withCourse ? c.code || x.course_code : "", (x.weeks || []).length ? span(x.weeks) : "", stateText(x)].filter(Boolean);
    return `<button class="my-row ${x.status}" ${openAttrs(x)} data-mid="${esc(x.id)}">
      ${busy(x) || !window.Covers ? `<span class="my-ico">${busy(x) ? SPIN() : I(k[2], "sm")}</span>` : pic(x, "mini")}
      <span class="my-text"><b>${esc(name)}</b><small>${esc(sub.join(" · "))}</small></span>
      <span class="my-date">${esc(dmw(x.created_at))}</span></button>`;
  }
  St.madeRow = rowHTML;

  // one card (5.0 look): its picture, kind and day, its name, how far it is (only what is known: a quiz's best try, the
  // videos ticked, the making), its course; its ⋯ has Stop, Resume and Delete
  const watched = (x) => (x.watched && x.watched[1] ? x.watched : null);
  function cardState(x) {
    const w = watched(x);
    if (!busy(x) && w && !["error", "paused"].includes(x.status)) return t("{n} of {total} watched", { n: w[0], total: w[1] });
    return stateText(x);
  }
  function cardBar(x) {
    const w = watched(x), pc = (p) => `${Math.round(Math.max(0, Math.min(1, p)) * 100)}%`;
    if (busy(x)) return `<span class="bar my-job"><i style="width:${pc(x.progress || 0)}"></i></span>`;
    if (x.kind === "quiz" && x.best && x.best.total) return `<span class="bar"><i style="width:${pc(x.best.score / x.best.total)}"></i></span>`;
    if (w && x.status === "done") return `<span class="bar"><i style="width:${pc(w[0] / w[1])}"></i></span>`;
    return `<span class="bar my-nobar"></span>`;
  }
  function cardHTML(x, withCourse = true) {
    const c = courseOf(x), name = nameOf(x);
    const top = [kindName(x), x.parent_id ? t.c("noun", "Update") : "", (x.weeks || []).length ? span(x.weeks) : ""].filter(Boolean).join(" · ");
    const tone = window.Covers ? ` tone"${Covers.tone(c)}` : `"`;
    return `<div class="card my-card ${x.status}${tone} data-mid="${esc(x.id)}">
      <button class="my-card-open" ${openAttrs(x)} title="${esc(name)}">${pic(x)}
        <span class="my-card-text"><span class="my-card-kind"><small title="${esc(top)}">${esc(top)}</small><small>${esc(t.date(String(x.created_at || "").slice(0, 10), "dm"))}</small></span>
        <b>${esc(name)}</b>${cardBar(x)}
        <span class="my-card-foot"><small>${busy(x) ? SPIN() : ""}<span class="my-state" title="${esc(cardState(x))}">${esc(cardState(x))}</span></small>${withCourse ? `<span class="my-code">${esc(c.code || x.course_code || "")}</span>` : ""}</span></span></button>
      <button class="icon-btn my-card-more" data-act="my-menu" data-id="${esc(x.id)}" aria-haspopup="menu" title="${t("More")}" aria-label="${t("More")}">${I("more", "sm")}</button></div>`;
  }
  const makeTile = (cid) => `<button class="my-make-tile" data-act="pg-make" data-cid="${esc(cid || "")}"><span>${I("plus")}</span><b>${t("Make something")}</b></button>`;

  // ------------------------------------------------------------------ the page
  const MON = () => { const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return d; };
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  function ages() {
    const mon = MON(), last = new Date(mon); last.setDate(last.getDate() - 7);
    const a = iso(mon), b = iso(last);
    return [[t("This week"), (d) => d >= a], [t("Last week"), (d) => d >= b && d < a], [t("Earlier"), (d) => d < b]];
  }
  function matches(x) {
    const q = M.q.trim();
    if (q.length < 2) return true;
    const c = St.findCourse(x.course_id) || {};
    const about = [x.title, x.focus, kindName(x), c.code || x.course_code].filter(Boolean).join(" · ");
    return window.Match ? Match.query(q, [about]).match(about).every : about.toLowerCase().includes(q.toLowerCase());
  }
  function listHTML(items) {
    const list = items.filter((x) => (M.kind === "all" || groupOf(x.kind) === M.kind) && matches(x));
    if (!list.length) return `<p class="dim my-none">${esc(M.q.trim().length >= 2 ? t("Nothing made has these words.") : t("Nothing made yet"))}</p>`;
    let first = true;
    return ages().map(([label, f]) => {
      const xs = list.filter((x) => f(String(x.created_at || "").slice(0, 10)));
      if (!xs.length) return "";
      const tile = first && M.q.trim().length < 2 ? makeTile("") : ""; first = false;       // (Make, at the end of the newest group)
      return `<section class="my-group"><h2>${esc(label)}<span class="dim">${xs.length}</span></h2><div class="my-grid">${xs.map((x) => cardHTML(x)).join("")}${tile}</div></section>`;
    }).join("");
  }
  // the cards for today and the missed questions, on one dark banner: the cards' Start (the course with the most, each
  // course's own when there are more), the missed questions' Go over them
  const NIGHT = '<svg class="art" viewBox="0 0 800 200" preserveAspectRatio="xMaxYMid slice" aria-hidden="true" focusable="false"><rect width="800" height="200" fill="var(--my-night)"/><circle cx="742" cy="10" r="128" fill="var(--my-night-2)"/><circle cx="742" cy="10" r="72" fill="var(--my-night-3)"/><circle cx="560" cy="214" r="70" fill="var(--orange)"/><circle cx="640" cy="150" r="7" fill="var(--my-night-3)"/><circle cx="486" cy="52" r="9" fill="var(--my-night-2)"/><circle cx="-140" cy="190" r="120" fill="var(--my-night-2)" opacity=".55"/></svg>';
  function todayHTML(r) {
    const due = r.courses.filter((c) => (c.deck || {}).today).sort((a, b) => b.deck.today - a.deck.today), missed = r.courses.filter((c) => c.missed);
    const decks = r.courses.some((c) => (c.deck || {}).total);
    if (!due.length && !missed.length && !decks) return "";
    const open = missed.reduce((n, c) => n + c.missed, 0);
    const title = due.length ? t.n(r.due, "{n} card for today", "{n} cards for today") : missed.length && !decks ? t.n(open, "{n} missed question still open", "{n} missed questions still open") : t("No cards for today");
    const chip = (act, c, icon, label) => `<button class="my-fact" data-act="${act}" data-cid="${esc(c.id)}">${I(icon, "sm")}${esc(label)}</button>`;
    const cards = due.length > 1 ? due.map((c) => chip("fc-study", c, "layers", t("{code}: {n}", { code: c.code, n: c.deck.today }))).join("") : "";
    const miss = missed.length && (due.length || decks) ? `<span class="my-fact-text">${I("retry", "sm")}${esc(t.n(open, "{n} missed question still open", "{n} missed questions still open"))}</span>` : "";
    const go = missed.map((c) => chip("er-practice", c, missed.length === 1 ? "arrow-right" : "retry", missed.length === 1 ? t("Go over them") : c.code)).join("");
    return `<div class="my-banner">${NIGHT}<span class="my-fan" aria-hidden="true"><i></i><i></i><b>?</b></span>
      <div class="my-banner-text"><h2>${esc(title)}</h2>${cards || miss || go ? `<div class="my-facts">${cards}${miss}${go}</div>` : ""}</div>
      ${due.length ? `<button class="btn my-start" data-act="fc-study" data-cid="${esc(due[0].id)}">${I("play", "sm")} ${t("Start")}</button>` : ""}</div>`;
  }
  const failedHTML = () => `<div class="callout error">${I("alert-circle")}<div>${esc(M.failed)} <button class="link" data-act="my-reload">${t("Try again")}</button></div></div>`;
  function view() {
    const r = M.data;
    // (the list's own Make tile is the main one: this is a plain button; with nothing made yet, the only one, black)
    const make = (main) => `<button class="btn${main ? " primary" : ""}" data-act="pg-make" data-cid="">${I("plus", "sm")} ${t("Make")}</button>`;
    // (its title is the top bar's; every transcript, as the Search page lists them, one click away)
    const head = `<div class="my-head"><span class="spacer"></span><button class="btn ghost" data-act="my-transcripts">${I("library", "sm")} ${t("All transcripts")}</button>${make(false)}</div>`;
    if (!r) return `<div class="view-inner my-page">${head}${M.failed ? failedHTML() : skeleton()}</div>`;
    const items = r.items || [], n = (k) => items.filter((x) => k === "all" || groupOf(x.kind) === k).length;
    const kinds = [["all", t("All"), ""], ...KINDS()].filter(([k]) => k === "all" || n(k));
    const filter = items.length >= 6 || M.q ? `<label class="list-filter my-filter">${I("search", "sm")}<input class="input sm" type="search" data-act="my-filter" value="${esc(M.q)}" placeholder="${t("Find")}" aria-label="${t("Find in what you made")}" autocomplete="off" spellcheck="false"></label>` : "";
    return `<div class="view-inner my-page">${head}${todayHTML(r)}
      ${items.length ? `<div class="my-bar"><div class="tabs my-kinds" role="group" aria-label="${t("Kind")}">${kinds.map(([k, l, icon]) => `<button class="tab ${M.kind === k ? "on" : ""}" data-act="my-kind" data-kind="${k}" aria-pressed="${M.kind === k}">${icon ? I(icon, "sm") : ""}${esc(l)}<span class="my-n">${n(k)}</span></button>`).join("")}</div>${filter}</div>
        <div id="my-list">${listHTML(items)}</div>`
        : `<div class="my-empty"><p>${t("Nothing made yet")}</p>${make(true)}</div>`}</div>`;
  }
  // a course's Study tab: what was made for it, as cards (its quizzes and cards come after, from practice.js)
  function courseHTML(c) {
    // (it could not be read: said so with Try again, as My study does, not left blank)
    if (!M.data && M.failed) return `<div class="my-course">${failedHTML()}</div>`;
    if (!M.data) { if (!M.asked) load(); return ""; }
    const xs = (M.data.items || []).filter((x) => x.course_id === c.id && !["quiz", "cards"].includes(x.kind));
    // (its quizzes and cards are listed under this: with some of them, "Nothing made yet" above them was wrong)
    const p = ((S.practice || {}).course || {})[c.id], others = (M.data.items || []).some((x) => x.course_id === c.id && ["quiz", "cards"].includes(x.kind))
      || !!(p && ((p.quizzes || []).length || (p.deck || {}).total || (p.card_sets || []).length));
    return `<div class="my-course"><div class="my-course-h"><h2>${t("Made for this course")}</h2><span class="spacer"></span>
      <button class="btn sm" data-act="pg-make" data-cid="${esc(c.id)}">${I("plus", "sm")} ${t("Make")}</button></div>
      ${xs.length ? `<div class="my-grid">${xs.map((x) => cardHTML(x, false)).join("")}</div>` : `<p class="dim my-none">${others ? t("No videos, guides or cheatsheets yet") : t("Nothing made yet")}</p>`}</div>`;
  }

  // ------------------------------------------------------------------ Make: the Make window, or the dialogs it replaces
  // o: {cid, kind ("videos", "guide", "sheet", "quiz", "cards" or "" for a choice), key, name, weeks, day}
  const weeksOf = (s) => String(s || "").split(",").map(Number).filter(Boolean);
  function oldDialog(o) {
    const ds = { id: o.cid, focus: o.name || "", key: o.key || "", day: o.day || "", weeks: (o.weeks || []).join(",") };
    return {
      videos: () => A["plan-new"]({ dataset: { ...ds, kind: "videos" } }),
      guide: () => A["plan-new"]({ dataset: { ...ds, kind: "prep" } }),
      pack: () => A["pack-new"]({ dataset: { id: o.cid, kind: "pack", weeks: ds.weeks } }),
      sheet: () => A["pack-new"]({ dataset: { id: o.cid, kind: "sheet", weeks: ds.weeks } }),
      quiz: () => St.practice && St.practice.quizDialog(o.cid, o.key ? { mode: "next", key: o.key } : o.weeks && o.weeks.length ? { mode: "weeks", weeks: o.weeks } : undefined),
      cards: () => A["fc-make"]({ dataset: { cid: o.cid } }),
      quick: () => A["qv-pick"]({ dataset: { id: o.cid } }),
    };
  }
  function makeOpen(o, el) {
    const open = (St.create && St.create.open) || (St.make && St.make.open);     // (create.js, 5.0's Make window)
    if (open) return open({ ...o, focus: o.focus || o.name });       // (create.js finds the exam by key or by focus)
    if (el && el.dataset && el.dataset.old && A[el.dataset.old]) return A[el.dataset.old](el);    // (the exam page's own)
    const d = oldDialog(o);
    if (o.kind && d[o.kind]) return d[o.kind]();
    const quick = o.cid && St.qv && el && el.dataset && el.dataset.qv;            // (a week with topics to search: course.js)
    const items = [["videos", "youtube", t("Videos")], ...(quick ? [["quick", "youtube", t("Quick videos")]] : []), ["guide", "book", `${t("Study guide")}, ${t.c("guide", "short")}`],
      ["pack", "book", `${t("Study guide")}, ${t.c("guide", "full")}`], ["sheet", "sigma", t("Cheatsheet")], ["quiz", "list-checks", t("Quiz")], ...(o.cid ? [["cards", "layers", t("Cards")]] : [])];
    if (el && el.getBoundingClientRect && St.menu) St.menu(el, items.map(([id, icon, label]) => ({ id, icon, label, run: d[id] })));
    else d.videos();
  }
  St.makeOpen = makeOpen;

  // ------------------------------------------------------------------ wiring
  St.views.study = view;
  St.crumbs.study = () => `${I("book")} <h1>${t("My study")}</h1>`;      // (the page's title, once)
  St.onGo.study = () => load();
  St.mystudy = { load, courseHTML, rowHTML, kindName };
  // the pages it takes the place of: their links (a toast's, a plan's Back, a notification's) open it
  St.redirect = Object.assign(St.redirect || {}, { plans: () => ({ name: "study" }), practice: () => ({ name: "study" }) });
  const goCourse = St.onGo.course;
  St.onGo.course = (v) => { if (goCourse) goCourse(v); if (v.tab === "practice") load(); };
  // a plan, sheet, quiz or card set that changed: its row where it is (a running one's step), the list once it ends
  const onPlan = St.onEvents.plan;
  St.onEvents.plan = (e) => {
    if (onPlan) onPlan(e);
    const x = M.data && (M.data.items || []).find((i) => i.id === e.id);
    if (!x) { if (M.data) loadSoon(); return; }
    const ended = x.status !== e.status && !busy(e);
    Object.assign(x, { status: e.status, message: e.message || "", progress: e.progress || 0, error: e.error || "", title: e.title || x.title });
    if (ended) { loadSoon(); return; }
    $$(`.my-row[data-mid="${CSS.escape(e.id)}"]`).forEach((b) => { b.outerHTML = rowHTML(x, !b.closest || !b.closest(".my-course, .xm-made")); });
    $$(`.my-card[data-mid="${CSS.escape(e.id)}"]`).forEach((b) => { b.outerHTML = cardHTML(x, !b.closest || !b.closest(".my-course")); });
  };
  const onPracticed = St.onPracticed;
  St.onPracticed = (cid) => { if (onPracticed) onPracticed(cid); if (M.data) loadSoon(); };     // a sitting or a try ended

  // (the list drawn again once typing pauses: each card has its picture)
  let typing = 0;
  (St.inputs = St.inputs || {})["my-filter"] = (el) => {
    M.q = el.value;
    clearTimeout(typing);
    typing = setTimeout(() => { const box = document.getElementById("my-list"); if (box && M.data) box.innerHTML = listHTML(M.data.items || []); }, 150);
  };
  Object.assign(A, {
    "my-kind": (el) => { M.kind = el.dataset.kind || "all"; renderView(); },
    "my-reload": () => { M.failed = ""; renderView(); load(); },
    // every transcript: the Search page's list, its top bar saying "All transcripts" as this link does
    "my-transcripts": () => { S.navigated = true; St.go({ name: "library", as: "transcripts" }); },
    // a card's ⋯: what its page had (plans.js, practice.js), here too; the list is read again after a delete
    "my-menu": (el) => {
      const x = ((M.data || {}).items || []).find((i) => i.id === el.dataset.id);
      if (!x || !St.menu) return;
      const ds = { dataset: { id: x.id, cid: x.course_id } };
      const del = x.kind === "quiz" ? "qz-delete" : x.kind === "cards" ? "fc-set-delete" : "plan-delete";
      // (a card set's cards are in the deck: deleting it takes them out, so asked first, as a quiz is; qz-delete and
      // plan-delete ask themselves)
      const sure = () => x.kind !== "cards" || St.ask({ title: t("Delete this card set?"), text: t("Its cards go with it."), ok: t("Delete"), danger: true });
      St.menu(el, [
        ...(busy(x) && A["plan-stop"] ? [{ id: "stop", icon: "stop", label: t("Stop"), run: () => A["plan-stop"](ds) }] : []),
        ...(["error", "paused"].includes(x.status) && A["plan-resume"] ? [{ id: "resume", icon: "retry", label: t("Resume"), run: () => A["plan-resume"](ds) }] : []),
        ...(A[del] ? [{ id: "del", icon: "x", label: t("Delete"), run: async () => { if (!(await sure())) return; await A[del](ds); loadSoon(); } }] : [])]);
    },
    "pg-make": (el) => {
      const d = el.dataset || {};
      makeOpen({ cid: d.cid || (S.view.name === "course" ? S.view.courseId : ""), kind: d.kind || "", key: d.key || "", name: d.name || "", weeks: weeksOf(d.weeks), day: d.day || "" }, el);
    },
  });

  // ------------------------------------------------------------------ browser preview (mock)
  St.mocks.study_list = () => {
    const c = S.courses.filter((x) => x.code), ago = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString(); };
    const a = (c[0] || {}).id || "c1", b = (c[1] || c[0] || {}).id || "c1";
    // (each with its course's code, as practice.study_list gives it: Home's Carry on says it before the courses are in)
    const ca = (c[0] || {}).code || "MATH 240", cb = (c[1] || c[0] || {}).code || "EEE 242";
    // (the cards due today as Home has them: app.js's one made-up plan)
    const decks = St.mockPlan ? St.mockPlan.cards : [[a, (c[0] || {}).code || "MATH 240", 8], [b, (c[1] || {}).code || "EEE 242", 3]];
    return { ok: true, due: decks.reduce((n, d) => n + d[2], 0), items: [
      { id: "pl1", course_id: a, course_code: ca, kind: "videos", title: "Videos for Quiz 3", status: "done", created_at: ago(1), weeks: [8, 9, 10], focus: "Quiz 3", watched: [2, 7] },
      { id: "pk1", course_id: a, course_code: ca, kind: "prep", title: "Quiz 3 study guide", status: "done", created_at: ago(2), weeks: [8, 9, 10], focus: "Quiz 3" },
      { id: "cs2", course_id: b, course_code: cb, kind: "sheet", title: "", status: "running", message: t("Writing the formulas"), progress: 0.4, created_at: ago(0), weeks: [5, 6], focus: "Midterm" },
      { id: "q1", course_id: a, course_code: ca, kind: "quiz", title: "Bayes' rule", status: "done", created_at: ago(9), weeks: [5], focus: "", questions: 10, tries: 2, best: { score: 7, total: 10 } },
      { id: "fc1", course_id: b, course_code: cb, kind: "cards", title: "Cards from Week05", status: "done", created_at: ago(20), weeks: [5], focus: "" }],
      courses: decks.map(([id, code, today], i) => ({ id, code, deck: { total: today * 4, today }, missed: i ? 0 : 3 })) };
  };
})();
