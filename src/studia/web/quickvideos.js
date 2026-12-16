/* IEUStudia — Quick videos (quickvideos.py): YouTube videos for a week or a few, found in about 20 seconds with no AI,
 * for the topics of the course's cheatsheets, of the chat's video button or of the syllabus. Ways in: a week's ⋯ menu,
 * "Quick videos" at the top of a course (pick the weeks), a failed or stopped video plan, and the chat's video button
 * when the chat named topics. Each topic gets two videos that open where their captions start talking about it, with
 * the line that matched; the full video plan (checked by AI) is one click away. Plugs into app.js through
 * window.Studia; course.js, notices.js and chatactions.js ask St.qv. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, A, I, call, esc, toast, renderView } = St;
  const cap = (s, lang) => (St.cap ? St.cap(s, lang) : String(s == null ? "" : s));      // a title or topic shown with its first letter big (ui5.js; "ui": a topic's name)
  const FRESH_MS = 60000;                       // the weeks with topics, asked again after this long (a new cheatsheet)
  const Q = { weeks: {}, at: {}, loading: {}, cur: null, pick: null, seq: 0 };

  // ------------------------------------------------------------------ which weeks have topics
  function load(cid) {
    if (Q.loading[cid]) return Q.loading[cid];
    Q.at[cid] = Date.now();
    return (Q.loading[cid] = call("quick_videos_weeks", cid).then((r) => {
      delete Q.loading[cid];
      const had = JSON.stringify(Q.weeks[cid] || null);
      Q.weeks[cid] = r && r.ok ? r.weeks || {} : {};
      // drawn again where it shows: the course page, or a failed video plan of the course (its notice's action)
      const v = S.view || {}, plan = v.name === "plan" && (S.planCache || {})[v.planId];
      if (JSON.stringify(Q.weeks[cid]) !== had && (v.name === "course" ? v.courseId === cid : !!plan && plan.course_id === cid)) renderView();
      return Q.weeks[cid];
    }));
  }
  const weeksOf = (cid) => {
    if (cid && (!Q.weeks[cid] || Date.now() - (Q.at[cid] || 0) > FRESH_MS)) load(cid);
    return Q.weeks[cid] || null;
  };
  const has = (cid, no) => !!(weeksOf(cid) || {})[String(no)];

  const span = (w) => (!w || !w.length ? "" : w.length === 1 ? t("Week {n}", { n: w[0] })
    : w.every((n, i) => !i || n === w[i - 1] + 1) ? t("Weeks {a}–{b}", { a: w[0], b: w[w.length - 1] }) : t("Weeks {list}", { list: w.join(", ") }));
  const clock = (s) => { s = Math.max(0, Math.round(+s || 0)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60; return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`; };
  const SOURCE = () => ({ sheet: t("from your cheatsheet"), chat: t("from the chat"), syllabus: t("from the syllabus") });

  // ------------------------------------------------------------------ the dialog
  // o: { weeks: [n], chat: ["topic"], only: ["title"], focus: "Quiz 2" (an assessment's name, for the full plan),
  //      key: its key (two of one name are two), day: "2026-12-15" (one the app doesn't know), making: the checked
  //      plan being made for them (the Make window's first picks, create.js) }
  async function open(cid, o = {}) {
    if (!cid) return;
    const me = ++Q.seq;
    Q.cur = { cid, weeks: (o.weeks || []).map(Number).filter(Boolean), chat: o.chat && o.chat.length ? o.chat.map(String) : null,
      only: o.only || null, focus: o.focus || "", key: o.key || "", day: o.day || "", making: o.making || "", plan: null, result: null, error: "", busy: true, step: null, token: "qv" + me };
    draw(true);
    const still = St.modalOpen();
    const args = [cid, Q.cur.weeks, Q.cur.chat, Q.cur.only];
    const p = await call("quick_videos_plan", ...args);
    if (me !== Q.seq || !still()) return;              // (another click since, or the dialog was closed)
    if (!p.ok) { Object.assign(Q.cur, { busy: false, error: p.error || t("Something went wrong") }); draw(); return; }
    // (none of the chat's topics could be searched: the weeks' own topics, and the dialog says so)
    Object.assign(Q.cur, { plan: p.quick, weeks: p.quick.weeks, chat: p.quick.chat ? Q.cur.chat : null, result: p.quick.result, busy: !p.quick.result && p.quick.topics.length > 0 });
    draw();
    if (!Q.cur.busy) return;
    const r = await call("quick_videos", ...args, Q.cur.token);
    if (me !== Q.seq || !still()) return;              // (another click since, or the dialog was closed)
    Object.assign(Q.cur, r.ok ? { result: r.quick.result, plan: { ...Q.cur.plan, ...r.quick, result: null }, busy: false } : { error: r.error || t("YouTube search failed. Try again later."), busy: false });
    draw();
  }
  const isOpen = () => !!(Q.cur && document.querySelector("#overlay .qv"));
  function draw(fresh) {
    const q = Q.cur; if (!q) return;
    const p = q.plan, c = St.findCourse(q.cid) || {};
    const head = [c.code || (p && p.course.code) || "", q.chat ? t("topics from the chat") : span(q.weeks)].filter(Boolean).join(" · ");
    let body;
    if (q.error) body = `<div class="note-sm qv-err">${I("alert-circle", "sm")}<span>${esc(q.error)}</span></div>`;
    else if (!p) body = `<div class="dim">${St.SPIN()} ${t("Getting the topics…")}</div>`;
    else if (!p.topics.length) body = `<div class="note-sm">${I("info", "sm")}<span>${t("These weeks have no topics to search for.")}</span></div>`;
    else if (q.busy) body = busyHTML(q);
    else body = resultHTML(q);
    // Play all: the cards shown (a channel blocked from a card's menu just now is left out, as in a plan's list)
    const hidden = St.yt ? St.yt.hidden : () => false;
    const ids = q.result ? [...new Set((q.result.topics || []).flatMap((x) => (x.cards || []).filter((it) => !hidden(it)).map((it) => it.video)))] : [];
    // (5.0 look: in the course's colours, the kind's tinted icon, each topic a soft card)
    const tone = c.code && St.hue ? ` tone" style="--h:${St.hue(c)}` : "";
    St.modal(`<div class="qv${tone}"><h2><span class="qv-ki">${I("youtube", "sm")}</span>${t("Quick videos")}<span class="qv-for">${esc(head)}</span></h2>
      ${body}
      <div class="actions">${planBtn(q)}<span class="spacer"></span>
        ${ids.length > 1 ? `<button class="btn" data-act="url" data-url="${esc("https://www.youtube.com/watch_videos?video_ids=" + ids.slice(0, 50).join(","))}" title="${esc(t("One YouTube playlist, in this order"))}">${I("play", "sm")} ${t("Play all on YouTube")}</button>` : ""}
        <button class="btn primary" data-act="modal-close">${t("Close")}</button></div></div>`, { key: "quick-videos", fresh });
  }
  function busyHTML(q) {
    const s = q.step, what = !s ? t("Searching YouTube…")
      : s.stage === "search" ? t("Searching YouTube: {done} of {total}", { done: s.done, total: s.total }) : t("Reading the videos' captions: {done} of {total}", { done: s.done, total: s.total });
    return `<p class="lead">${t("Looking for videos on:")}</p>
      <ul class="qv-todo">${q.plan.topics.map((x) => `<li>${I("youtube", "xs")}<b>${esc(cap(x.title, "ui"))}</b> <span class="dim sm">${esc(SOURCE()[x.source] || "")}</span></li>`).join("")}</ul>
      <div class="qv-busy dim" role="status">${St.SPIN()} <span id="qv-step">${esc(what)}</span> · ${t("about 20 seconds")}</div>`;
  }
  function cardHTML(it) {
    const at = it.start > 0 ? t("from {time}", { time: clock(Math.max(0, it.start - 3)) }) : clock(it.duration_s);
    const stats = St.yt ? St.yt.stats(it) : "";
    return `<div class="qv-card">
      <button class="pl-thumb" data-act="url" data-url="${esc(it.url)}" title="${esc(it.start > 0 ? t("Open on YouTube at {time}", { time: clock(Math.max(0, it.start - 3)) }) : t("Open on YouTube"))}"><img src="${it.thumb ? esc(it.thumb) : `https://i.ytimg.com/vi/${encodeURIComponent(it.video)}/mqdefault.jpg`}" alt="" loading="lazy" referrerpolicy="no-referrer"><span class="len">${esc(at)}</span></button>
      <div class="qv-info"><div class="qv-title"><button class="link" data-act="url" data-url="${esc(it.url)}">${esc(cap(it.title))}</button>${St.yt ? St.yt.menu(it) : ""}</div>
        <div class="pl-it-meta">${St.yt ? St.yt.channel(it) : esc(it.channel)}${stats ? ` <span class="yt-stats">${stats}</span>` : ""}</div>
        ${it.chapter ? `<div class="qv-line">${I("play", "xs")}<button class="pl-seg" data-act="url" data-url="${esc(it.line_url || it.url)}" title="${esc(t("Open on YouTube at this chapter"))}">${clock(it.line_at)}</button><span>${t.html("Its chapter “{title}”", { title: cap(it.chapter) })}</span></div>`
          : it.line ? `<div class="qv-line">${I("play", "xs")}<button class="pl-seg" data-act="url" data-url="${esc(it.line_url || it.url)}" title="${esc(t("Open on YouTube at this line"))}">${clock(it.line_at)}</button><span>“${esc(cap(it.line))}”</span></div>`
          : `<div class="qv-line dim">${I("info", "xs")}<span>${t("Its captions don't name the topic: it opens at the start.")}</span></div>`}</div></div>`;
  }
  function resultHTML(q) {
    const r = q.result || { topics: [] }, p = q.plan, hidden = St.yt ? St.yt.hidden : () => false;
    const topics = r.topics.map((x) => {
      const cards = x.cards.filter((it) => !hidden(it));
      return `<section class="qv-topic"><div class="qv-t"><b>${esc(cap(x.title, "ui"))}</b><span class="dim sm">${esc(SOURCE()[x.source] || "")}${!q.chat && x.weeks && x.weeks.length && q.weeks.length > 1 ? ` · ${esc(span(x.weeks))}` : ""}</span></div>
        ${cards.length ? cards.map(cardHTML).join("") : `<div class="note-sm">${I("info", "sm")}<span>${esc(x.error || t("No good video found for this topic."))}
          <button class="link" data-act="url" data-url="${esc(x.search_url)}">${t("Search on YouTube")}</button></span></div>`}</section>`;
    }).join("");
    const more = (p.more || []).length ? `<div class="qv-more"><span class="dim sm">${t("Other topics of these weeks:")}</span>
      ${p.more.map((x) => `<button class="chip qv-chip" data-act="qv-more" data-title="${esc(x.title)}">${I("search", "xs")} ${esc(cap(x.title, "ui"))}</button>`).join("")}</div>` : "";
    const when = r.made_at ? St.rel ? St.rel(r.made_at) : r.made_at.slice(0, 10) : "";
    return `${r.blocked ? `<div class="note-sm qv-err">${I("alert", "sm")}<span>${esc(r.blocked)}</span></div>` : ""}
      <div class="qv-list">${topics}</div>${more}
      <div class="note-sm qv-how">${I("info", "sm")}<span>${when ? esc(t("Found {when} · not checked by AI", { when })) : t("Not checked by AI")}</span></div>`;
  }
  // the full plan (AI): these weeks, the assessment the chat named, and its topics as the ones to recap
  function planBtn(q) {
    const ai = S.system.ai || {};
    if (q.making) return `<button class="btn" data-act="plan-open" data-id="${esc(q.making)}">${I("youtube", "sm")} ${t("Checked videos")}</button>`;
    return `<button class="btn" data-act="qv-plan" ${St.aiBtn ? St.aiBtn(ai.available && ai.can_plans !== false, true) : ""} title="${esc(t("AI checks each video. Takes 10 to 20 minutes."))}">${I("youtube", "sm")} ${t("Checked videos…")}</button>`;
  }

  // ------------------------------------------------------------------ "Quick videos" at the top of a course: which weeks
  function pickDialog(cid) {
    const d = S.cd[cid], have = weeksOf(cid) || {};
    const weeks = ((d && d.weeks) || []).filter((w) => have[String(w.no)]);
    if (!weeks.length) { toast(t("This course has no topics to search for yet."), "info"); return; }
    if (!Q.pick || Q.pick.cid !== cid) {
      const cur = weeks.find((w) => w.current) || [...weeks].reverse().find((w) => w.past) || weeks[0];
      Q.pick = { cid, sel: new Set([cur.no]) };
    }
    const sel = Q.pick.sel;
    const c = St.findCourse(cid) || {}, tone = c.code && St.hue ? ` tone" style="--h:${St.hue(c)}` : "";
    St.modal(`<div class="qv-pick${tone}"><h2><span class="qv-ki">${I("youtube", "sm")}</span>${t("Quick videos")}<span class="qv-for">${esc(c.code || "")}</span></h2>
      <p class="lead">${esc(t("Pick weeks. Two videos per topic, in about 20 seconds."))}</p>
      <div class="pk-weeks">${weeks.map((w) => `<button type="button" class="pk-wk ${sel.has(w.no) ? "on" : ""} ${w.current ? "now" : ""}" data-act="qv-wk" data-no="${w.no}" aria-pressed="${sel.has(w.no)}" title="${esc(w.topic_en || w.topic_tr || "")}"><b>${t("Week {n}", { n: w.no })}</b><span>${esc(w.topic_en || w.topic_tr || "—")}</span></button>`).join("")}</div>
      <div class="actions"><button class="btn" data-act="modal-close">${t("Cancel")}</button>
        <button class="btn primary" data-act="qv-go" ${sel.size ? "" : "disabled"}>${I("search", "sm")} ${t("Find videos")}</button></div></div>`, { key: "quick-videos-weeks" });
  }

  // ------------------------------------------------------------------ St.qv and the buttons
  St.qv = {
    open, has, weeks: weeksOf,
    // the course page's top: shown once the course is known to have weeks with topics
    heroBtn: (c) => (Object.keys(weeksOf(c.id) || {}).length ? `<button class="btn sm" data-act="qv-pick" data-id="${esc(c.id)}" title="${esc(t("Two videos per topic of a week, in about 20 seconds"))}">${I("youtube", "sm")} ${t("Quick videos")}</button>` : ""),
    // a week's ⋯ menu (course.js)
    weekItem: (cid, no) => (has(cid, no) ? { id: "qv", icon: "youtube", label: t("Quick videos for this week"), desc: t("YouTube, no AI · about 20 seconds"), run: () => open(cid, { weeks: [no] }) } : null),
    // a failed or stopped video plan's notice (notices.js)
    planAction: (p) => {
      const sc = p.scope || {};
      if (sc.kind && sc.kind !== "videos") return null;
      // none of its weeks has a topic to search (exam or meeting weeks); no weeks: Quick videos takes this one
      const have = weeksOf(p.course_id), ws = sc.weeks || [];
      if (have && ws.length && !ws.some((n) => have[String(n)])) return null;
      return { label: t("Quick videos for these weeks"), icon: "youtube", act: "qv-open", data: { cid: p.course_id, weeks: ws.join(","), focus: sc.focus || "", key: sc.focus_key || "" } };
    },
  };
  St.onEvents["quick-videos"] = (e) => {
    const q = Q.cur;
    if (!q || e.token !== q.token || !q.busy) return;
    q.step = { stage: e.stage, done: e.done, total: e.total };
    const el = document.getElementById("qv-step");
    if (el && isOpen()) el.textContent = e.stage === "search" ? t("Searching YouTube: {done} of {total}", { done: e.done, total: e.total }) : t("Reading the videos' captions: {done} of {total}", { done: e.done, total: e.total });
  };
  const ytChannel = A["yt-ch"];         // youtube.js: a channel preferred or blocked from a card's ⋯ menu shows at once
  Object.assign(A, {
    "yt-ch": async (el) => { await (ytChannel && ytChannel(el)); if (isOpen() && !Q.cur.busy) draw(); },
    "qv-open": (el) => open(el.dataset.cid || el.dataset.id, { weeks: (el.dataset.weeks || "").split(",").map(Number).filter(Boolean), focus: el.dataset.focus || "", key: el.dataset.key || "" }),
    "qv-pick": (el) => { Q.pick = null; const cid = el.dataset.id; if (weeksOf(cid)) pickDialog(cid); else load(cid).then(() => pickDialog(cid)); },
    "qv-wk": (el) => { if (!Q.pick) return; const no = +el.dataset.no; Q.pick.sel.has(no) ? Q.pick.sel.delete(no) : Q.pick.sel.add(no); pickDialog(Q.pick.cid); },
    "qv-go": () => { if (Q.pick && Q.pick.sel.size) open(Q.pick.cid, { weeks: [...Q.pick.sel].sort((a, b) => a - b) }); },
    "qv-more": (el) => { const q = Q.cur; if (q) open(q.cid, { weeks: q.weeks, only: [el.dataset.title], focus: q.focus, key: q.key, day: q.day }); },
    "qv-plan": () => {
      const q = Q.cur; if (!q) return;
      St.closeModal();
      A["plan-new"]({ dataset: { id: q.cid, kind: "videos", focus: q.focus || "", key: q.key || "", day: q.day || "", weeks: (q.weeks || []).join(","), topics: (q.chat || []).join(", ") } });
    },
  });

  // ------------------------------------------------------------------ browser preview (mock)
  const MOCK_CARD = (id, title, channel, start, line) => ({ video: id, title, channel, channel_id: "", duration_s: 754, view_count: 412000, like_count: 8100,
    start, end: start + 300, url: `https://www.youtube.com/watch?v=${id}&t=${Math.max(0, start - 3)}s`, line, line_at: start + 8, line_url: `https://www.youtube.com/watch?v=${id}&t=${start + 7}s`, score: 9, long: false });
  St.mocks.quick_videos_weeks = () => ({ ok: true, weeks: { 3: 3, 4: 2, 5: 2 }, lang: "en" });
  const plan = (cid, weeks, chat) => ({ course: { id: cid, code: "MATH 240", name: "Probability" }, weeks: weeks && weeks.length ? weeks : [5], lang: "en", key: "k", chat: !!chat,
    topics: (chat || ["Independence", "Reliability", "Bayes"]).map((x) => ({ title: x, source: chat ? "chat" : "syllabus", weeks: weeks || [5] })), more: [], result: null });
  St.mocks.quick_videos_plan = (cid, weeks, chat) => ({ ok: true, quick: plan(cid, weeks, chat) });
  St.mocks.quick_videos = (cid, weeks, chat) => {
    const p = plan(cid, weeks, chat);
    p.result = { topics: p.topics.map((x, i) => ({ ...x, query: x.title, search_url: "https://www.youtube.com/results?search_query=" + encodeURIComponent(x.title),
      cards: [{ ...MOCK_CARD("ibINrxJLvlM", `Intro to ${x.title}`, "Probability Lab", 60 * (i + 1), `so ${x.title.toLowerCase()} means the one doesn't change the other`),
        thumb: St.mockThumb ? St.mockThumb(x.title, ["#2563eb", "#16a34a", "#7c3aed", "#ea580c"][i % 4], "Probability Lab") : "" }], error: "" })),
      playlist: "https://www.youtube.com/watch_videos?video_ids=ibINrxJLvlM", made_at: new Date().toISOString(), blocked: "" };
    return { ok: true, quick: p };
  };
})();
