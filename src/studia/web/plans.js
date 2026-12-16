/* IEUStudia — video study plans: what to watch, in order (the lecturer's own explanations, then the fewest good videos,
 * each with its part and one line), a short note where no video teaches something, a checklist and practice.
 * Plugs into app.js through window.Studia (views, events, actions). */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, go, renderView, renderSidebar, skeleton, A } = St;
  const dmw = (iso) => t.date(String(iso || "").slice(0, 10), "dmw");    // Wed 14 Oct · 14 Eki Çar (the day written, not moved by the time zone)
  const ts = (s) => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60; return h ? `${h}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`; };
  const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  // labels are made when drawn: the Turkish table arrives after this file has loaded
  const STAGES = () => [["gather", t("Course material")], ["concepts", t("What to learn")], ["search", t("YouTube search")], ["inspect", t("Videos")],
    ["listen", t("Listening")], ["verify", t("Comparing")], ["more", t("More videos")], ["assemble", t("Your videos")]];
  // lectures of these weeks that the material sent to the AI had no room for (a long scope with many files)
  const leftOut = (n) => t.n(n, "{n} lecture did not fit in what the AI read: topics only there may be missing.",
    "{n} lectures did not fit in what the AI read: topics only there may be missing.");
  const filesOut = (n) => t.n(n, "{n} file did not fit in what the AI read: topics only there may be missing.",
    "{n} files did not fit in what the AI read: topics only there may be missing.");
  const filesCut = (n) => t.n(n, "{n} file was read only in part.", "{n} files were read only in part.");
  const ytAt = (vid, sec) => `https://www.youtube.com/watch?v=${encodeURIComponent(vid)}${sec > 0 ? `&t=${Math.floor(sec)}s` : ""}`;
  const hours = (h) => t.num(h, Number.isInteger(h) ? 0 : 1);           // h already rounded to tenths: 2 · 1.5 (1,5)
  const cap = (s, lang) => (St.cap ? St.cap(s, lang) : String(s == null ? "" : s));      // a title or topic shown with its first letter big (ui5.js)
  const weekSpan = (weeks) => {
    if (!weeks || !weeks.length) return t("all weeks so far");
    const runs = [];
    weeks.forEach((w) => { const r = runs[runs.length - 1]; if (r && w === r[1] + 1) r[1] = w; else runs.push([w, w]); });
    return runs.map(([a, b]) => (a === b ? t("week {n}", { n: a }) : t("weeks {a}–{b}", { a, b }))).join(", ");
  };

  S.plans = null;           // list (briefs)
  S.planCache = {};         // full plans by id
  S.planTab = "watch";

  // ------------------------------------------------------------------ data
  async function loadPlan(id, quiet) {
    const r = await call("plan_get", id);
    if (!r.ok) { if (!quiet) toast(r.error, "error"); return; }
    S.planCache[id] = r.plan;
    if (S.view.name === "plan" && S.view.planId === id) { if (!paintProgress(r.plan)) renderView(); St.renderTop(); }    // (the top bar names it too)
  }
  const courseOf = (id) => St.findCourse(id) || {};
  // a review sheet made before the rename (2.6.x "prep packs"): its saved title read with the new name (not saved)
  const planTitle = (p) => {
    const x = p.title || "", m = (p.scope || {}).kind === "prep" && x.match(/^(.+?) (?:prep pack|için hazırlık paketi)$/);
    return cap(m ? t("{what} study guide", { what: m[1] }) : x, "ui");      // (its first letter big, as the AI may not write it)
  };
  St.planTitle = planTitle;

  // what the plan's AI does now, under its step (waits.js): sending, thinking, writing, a retry, the time left
  const waitLine = (p) => (p.status === "running" && p.wait && St.waitLine ? `<div class="pl-wait" data-wait="${esc(p.id)}">${St.waitLine(p.wait)}</div>` : "");
  St.planWait = waitLine;
  // a video plan's time: once made, the real total of what it gives ("34 min"); before that (or saved before totals)
  // the time picked, which is a ceiling ("at most 2 h"), never shown as the viewing time
  const timeText = (p) => {
    const r = p.result || {}, total = p.status === "done" ? +r.total_minutes : NaN;
    if (total > 0) {
      const m = Math.round(total), h = Math.floor(m / 60);
      return !h ? t("{m} min", { m }) : m % 60 ? t("{h} h {m} min", { h, m: m % 60 }) : t("{h} h", { h });
    }
    return t("at most {h} h", { h: hours(Math.round(((p.scope || {}).minutes || 0) / 60 * 10) / 10) });
  };
  // the 5.0 names, as My study says them: a review sheet is the short study guide, a study pack the full one
  const kindName = (p) => ({ prep: `${t("Study guide")}, ${t.c("guide", "short")}`, pack: `${t("Study guide")}, ${t.c("guide", "full")}`, sheet: t("Cheatsheet") })[(p.scope || {}).kind] || t("Videos");
  St.planKindName = kindName;
  // the kind's picture in the course's colours, at the left of a plan's, guide's or cheatsheet's header
  St.docPic = (kind, c) => (window.Covers ? window.Covers.kind(kind, c && c.code ? c : null) : "");
  // the plans by course, or those whose title, kind, course or focus has the words of the filter (as the search matches)

  // ------------------------------------------------------------------ plan view
  function planView(v) {
    const p = S.planCache[v.planId] || (S.plans || []).find((x) => x.id === v.planId);
    if (!p) return `<div class="view-inner">${skeleton()}</div>`;
    const c = courseOf(p.course_id);
    const sc = p.scope || {};
    const chips = [weekSpan(sc.weeks), sc.focus ? t("for {focus}", { focus: sc.focus }) : "",
      sc.kind === "prep" ? "" : timeText(p), sc.deadline ? t("by {date}", { date: dmw(sc.deadline) }) : ""].filter(Boolean);
    const busy = p.status === "running" || p.status === "queued";
    let h = `<div class="view-inner plan-page${c.code && St.hue ? ` tone" style="--h:${St.hue(c)}` : ""}">
      <div class="pl-top">${St.docPic(sc.kind || "videos", c)}<div class="grow"><div class="dim">${esc(c.code || "")} · ${kindName(p)}</div>
        <h1>${esc(planTitle(p) || (busy ? (sc.kind === "prep" ? t("Writing your study guide…") : sc.kind === "sheet" ? t("Making your cheatsheet…") : t("Finding your videos…")) : kindName(p)))}</h1>
        <div class="pl-chips">${chips.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div></div>
        <div class="pl-acts">
          ${p.status === "done" ? (sc.kind === "prep" && St.pack ? St.pack.pdfActs(p)       // (the cheatsheet's and the full guide's buttons)
            : `<button class="btn sm" data-act="plan-update" data-id="${esc(p.id)}">${I("refresh", "sm")} ${t("Update")}</button>`) : ""}
          ${busy ? `<button class="btn sm" data-act="plan-stop" data-id="${esc(p.id)}">${I("stop", "sm")} ${t("Stop")}</button>` : ""}
          ${["error", "paused"].includes(p.status) ? `<button class="btn primary sm" data-act="plan-resume" data-id="${esc(p.id)}">${I("retry", "sm")} ${t("Resume")}</button>` : ""}
          <button class="btn ghost icon sm" data-act="menu-plan" data-id="${esc(p.id)}" aria-haspopup="menu" title="${t("More")}" aria-label="${t("More")}">${I("more", "sm")}</button></div></div>`;
    if (p.status === "done" && St.planWarnings) h += St.planWarnings(p);       // what it couldn't use or cover (notices.js)
    if (p.status !== "done") h += progressHTML(p);
    else if (sc.kind === "prep") h += prepHTML(p);
    else h += resultHTML(p);
    return h + `</div>`;
  }
  function prepHTML(p) {
    const r = p.result || {};
    return `${r.days_left_out ? `<div class="note-sm">${I("info", "sm")}<span>${leftOut(r.days_left_out)}</span></div>` : ""}
      ${r.materials_left_out ? `<div class="note-sm">${I("info", "sm")}<span>${filesOut(r.materials_left_out)}</span></div>` : ""}
      ${r.materials_cut ? `<div class="note-sm">${I("info", "sm")}<span>${filesCut(r.materials_cut)}</span></div>` : ""}
      <div class="note-sm">${I("youtube", "sm")}<span>${t("Want videos for these weeks?")}</span>
        <button class="btn sm" data-act="plan-new" data-id="${esc(p.course_id)}" data-kind="videos" data-focus="${esc((p.scope || {}).focus || "")}" data-key="${esc((p.scope || {}).focus_key || "")}" data-weeks="${esc(((p.scope || {}).weeks || []).join(","))}">${I("youtube", "sm")} ${t("Make videos")}</button></div>
      <div class="card pl-prep md">${guideBody(p)}</div>`;
  }
  // ---- a study guide's text: each practice question's worked solution folded under "Show solution" (its PDF shows
  // them open), and its references in brackets ("[28 October 2026]", "[Week 5.pdf, pp. 24–26]") as small chips that
  // open that lecture or that page of the file (the material it was written from: plan_get's refs), quiet when the
  // app doesn't know what they name
  const guideBody = (p) => refChips(foldSolutions(St.mdToHtml((p.result || {}).markdown || "")), p.refs || {}, p.course_id);
  const SOLUTION = /^\s*<p>\s*<b>\s*(?:Solution|Çözüm)\b/i;
  function foldSolutions(html) {
    const OPEN = "<blockquote>", CLOSE = "</blockquote>";
    let out = "", i = 0;
    for (;;) {
      const at = html.indexOf(OPEN, i);
      if (at < 0) return out + html.slice(i);
      let depth = 1, j = at + OPEN.length;          // (its own end: a quote inside it has one too)
      while (depth) {
        const o = html.indexOf(OPEN, j), c = html.indexOf(CLOSE, j);
        if (c < 0) { j = html.length; break; }
        if (o >= 0 && o < c) { depth++; j = o + OPEN.length; } else { depth--; j = c + CLOSE.length; }
      }
      const inner = html.slice(at + OPEN.length, Math.max(at + OPEN.length, j - CLOSE.length));
      out += html.slice(i, at) + (SOLUTION.test(inner)
        ? `<details class="pl-sol"><summary>${I("chevron-right", "xs")}<span>${t("Show solution")}</span></summary><div class="pl-sol-b">${inner}</div></details>` : html.slice(at, j));
      i = j;
    }
  }
  const MONTHS = { jan: 1, january: 1, ocak: 1, feb: 2, february: 2, şubat: 2, subat: 2, mar: 3, march: 3, mart: 3, apr: 4, april: 4, nisan: 4,
    may: 5, mayıs: 5, mayis: 5, jun: 6, june: 6, haziran: 6, jul: 7, july: 7, temmuz: 7, aug: 8, august: 8, ağustos: 8, agustos: 8,
    sep: 9, sept: 9, september: 9, eylül: 9, eylul: 9, oct: 10, october: 10, ekim: 10, nov: 11, november: 11, kasım: 11, kasim: 11,
    dec: 12, december: 12, aralık: 12, aralik: 12, eki: 10, kas: 11, ara: 12, eyl: 9, haz: 6, tem: 7, ağu: 8, şub: 2, nis: 4, oca: 1 };
  const unesc = (s) => String(s).replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
  const fold = (s) => String(s || "").toLocaleLowerCase("tr").replace(/ı/g, "i").replace(/\.(?:pdf|pptx?|docx?|txt|md)$/, "").replace(/[_\s]+/g, " ").trim();
  // a lecture's day: "28 October 2026", "28 Oct", "2026-10-28", "Lecture 28 October 2026", "28 Ekim 2026 dersi" → [month, day, year]
  function dateOf(s) {
    const x = s.replace(/^(?:lecture|class|ders)\s+(?:of\s+|on\s+)?/i, "").replace(/\s+(?:lecture|dersi?)$/i, "").trim();
    let m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(x);
    if (m) return [+m[2], +m[3], +m[1]];
    m = /^(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\.?,?(?:\s+(\d{4}))?$/.exec(x) || /^([A-Za-z]+)\.?\s+(\d{1,2}),?(?:\s+(\d{4}))?$/.exec(x);
    if (!m) return null;
    const [day, mon] = /^\d/.test(m[1]) ? [+m[1], m[2]] : [+m[2], m[1]];
    const no = MONTHS[mon.toLocaleLowerCase("tr")];
    return no && day >= 1 && day <= 31 ? [no, day, m[3] ? +m[3] : 0] : null;
  }
  // a file's page: "EEE 215 Week 5 v3.pdf, pp. 24–26", "Week05.pdf p.12", "W1, pp.2–4" → [its name, first page]
  function pageOf(s) {
    const m = /^(.*?\S)[,\s]*\b(?:pp?\.|pages?|sayfa|s\.|slides?|slayt|slaytlar)\s*(\d{1,4})(?:\s*[–-]\s*\d{1,4})?(?:\s*,\s*\d{1,4})*$/i.exec(s);
    if (m) return [m[1], +m[2]];
    return /\.(?:pdf|pptx?|docx?)$/i.test(s) ? [s, 1] : null;
  }
  // the file a label names: its own name, else the one whose name has the label's words in order ("Week 5" in
  // "EEE215_Week 5 v3.pdf"), the shortest such
  function fileOf(label, files) {
    const want = fold(label), words = (s) => fold(s).split(/[^\p{L}\p{N}]+/u).filter(Boolean);
    const same = files.find((f) => [f.name, f.title].some((n) => n && fold(n) === want));
    if (same) return same;
    const w = words(label), fits = files.filter((f) => [f.name, f.title].some((n) => {
      const h = words(n || "");
      return w.length && h.some((_, i) => w.every((x, j) => h[i + j] && (/^\d+$/.test(x) ? +h[i + j] === +x : h[i + j].startsWith(x))));
    }));
    return fits.sort((a, b) => (a.name || "").length - (b.name || "").length)[0] || null;
  }
  const QUIET = (label) => `<span class="ref-chip quiet">${label}</span>`;
  // what reads as a reference even when the app can't open it: a file, a page or slide, a day, a lecture's mark ("L1")
  const CITE = /\.(?:pdf|pptx?|docx?)\b|\b(?:pp?|s)\.\s*\d|\b(?:pages?|sayfa|slides?|slayt)\s*\d|^L\d{1,2}\b/i;
  const looksCite = (s) => CITE.test(s) || !!dateOf(s);
  const dayButton = (day, label) => `<button class="ref-chip" data-act="open-day" data-day="${esc(day.day_key)}" data-cite="${label}" title="${esc(t("Open the lecture of {day}", { day: t.date(String(day.date || "").slice(0, 10), "dmw") }))}">${I("video", "xs")}${label}</button>`;
  function refChip(raw, refs, cid) {
    const s = unesc(raw).trim(), label = esc(s);
    // a lecture by the mark the guide was given for it ("L1 P2 14:05": the first lecture it read)
    const mark = /^(L\d{1,2})\b/.exec(s);
    if (mark) {
      const day = (refs.days || []).find((x) => x.ref === mark[1]);
      return day ? dayButton(day, label) : QUIET(label);
    }
    const d = dateOf(s);
    if (d) {
      const day = (refs.days || []).find((x) => { const [y, mo, da] = String(x.date || "").slice(0, 10).split("-").map(Number); return mo === d[0] && da === d[1] && (!d[2] || y === d[2]); });
      return day ? dayButton(day, label) : QUIET(label);
    }
    const pg = pageOf(s);
    if (!pg) return looksCite(s) ? QUIET(label) : null;
    const f = fileOf(pg[0], refs.files || []);
    return f ? `<button class="ref-chip" data-act="pr-page" data-cid="${esc(cid)}" data-id="${esc(f.id)}" data-page="${pg[1]}" data-cite="${label}" title="${esc(t("Open {name} at page {page}", { name: f.name || f.title, page: pg[1] }))}">${I("file-text", "xs")}${label}</button>`
      : QUIET(label);
  }
  // a bracket's references: split at ";" and at commas ("28 October 2026, 21 October 2026"), a page kept with its
  // file ("X.pdf, pp. 24–26"), a leading "Lecture," left out ("[Lecture, 28 October 2026]")
  function refPieces(inner) {
    const s = unesc(inner).replace(/^\s*(?:lecture|class|transcript|ders|ders kaydı)\s*,\s*/i, "");
    return s.split(/\s*;\s*/).flatMap((part) => part.split(/\s*,\s*/).reduce((out, x) => {
      if (out.length && (/^(?:pp?\.|pages?|sayfa|s\.|slides?|slayt)\s*\d|^\d{1,4}(?:\s*[–-]\s*\d{1,4})?$|^\d{4}$/i.test(x) || (/^\d{1,2}\s+\S+$/.test(out[out.length - 1]) && /^\d{4}$/.test(x))))
        out[out.length - 1] += `, ${x}`;
      else out.push(x);
      return out;
    }, [])).filter(Boolean).map(esc);
  }
  // only in the text: not inside a tag, a formula's source, code or a link (no button inside a link)
  function refChips(html, refs, cid) {
    let code = 0, link = 0;
    return html.split(/(<annotation[\s\S]*?<\/annotation>|<[^>]+>)/).map((part, i) => {
      if (i % 2) {
        if (/^<code\b/i.test(part)) code++; else if (/^<\/code>/i.test(part)) code = Math.max(0, code - 1);
        else if (/^<a\b/i.test(part)) link++; else if (/^<\/a>/i.test(part)) link = Math.max(0, link - 1);
        return part;
      }
      if (code || link) return part;
      return part.replace(/\[([^[\]]{3,160})\]/g, (whole, inner) => {
        const one = [refChip(inner, refs, cid)];          // (the whole first: a comma inside one reference)
        if (one[0] && one[0].startsWith("<button")) return one[0];
        const chips = refPieces(inner).map((x) => refChip(x, refs, cid));
        if (chips.length && chips.every(Boolean)) return chips.join(" ");
        return looksCite(unesc(inner)) ? QUIET(esc(unesc(inner).trim())) : whole;
      });
    }).join("");
  }
  St.guideBody = { foldSolutions, refChips, dateOf, pageOf, fileOf };
  function progressHTML(p) {
    const prep = (p.scope || {}).kind === "prep";        // a review sheet: written, no videos
    const stages = prep ? [["gather", t("Course material")], ["write", t("Writing the study guide")]] : STAGES();
    const cur = stages.findIndex(([k]) => k === p.stage);
    const done = new Set(p.stages_done || []);
    const steps = stages.map(([k, l], i) => {
      const st = done.has(k) || (cur > i) ? "done" : i === cur && ["running", "queued"].includes(p.status) ? "now" : i === cur ? "stopped" : "";
      return `<div class="pl-step ${st}"><span class="dot">${st === "done" ? I("check", "xs") : st === "now" ? SPIN() : i + 1}</span>${l}</div>`;
    }).join("");
    const chip = (c) => `<span class="chip ${c.focus ? "on" : ""} ${c.in_scope === false ? "extra" : ""}" title="${esc([c.summary, ...(c.skills || []).map((s) => "• " + s)].filter(Boolean).join("\n"))}">${esc(cap(c.name, "ui"))}</span>`;
    const cs = p.concepts || [], extras = cs.filter((c) => c.in_scope === false);
    const concepts = cs.filter((c) => c.in_scope !== false).map(chip).join("");
    const notice = St.planStateNotice ? St.planStateNotice(p) : "";      // failed or stopped: what to do (notices.js; Resume is in the header)
    const busy = ["running", "queued"].includes(p.status), head = (p.scope || {}).focus ? t.html("Topics for {focus}", { focus: p.scope.focus }) : t("Topics");
    // (5.0: every part keeps its place while it is made: the steps in even rows, the line of what it does now and of
    // its AI always there, the topics as grey chips until they are known; paintProgress changes only what changed)
    const topics = concepts ? `<div class="pl-concepts"><div class="dim sm">${head}</div>${concepts}</div>`
      : busy && !prep && !cs.length ? `<div class="pl-concepts pl-ghost" aria-hidden="true"><div class="dim sm">${t("Topics")}</div>${[132, 96, 158, 112].map((w) => `<span class="skel" style="width:${w}px"></span>`).join("")}</div>` : "";
    const msg = p.status === "error" ? (notice ? "" : `<span class="err-txt">${I("alert-circle", "sm")} ${esc(p.error)}</span>`) : esc(p.message || "");
    return `${notice}<div class="card pl-progress" data-pp="${esc(p.id)}" data-status="${esc(p.status)}"><div class="pl-steps n${stages.length}" data-part="steps">${steps}</div>
      <div class="pl-msg" data-part="msg">${msg}</div>
      ${busy ? `<div class="bar wide" data-part="bar"><i style="width:${Math.round(100 * (p.progress || 0))}%"></i></div><div data-part="wait">${waitLine(p) || `<div class="pl-wait" data-wait="${esc(p.id)}"></div>`}</div>` : waitLine(p)}
      <div data-part="topics">${topics}</div>
      <div data-part="extras">${extras.length ? `<div class="pl-concepts"><div class="dim sm">${(p.scope || {}).extras ? t.html("Also in these weeks, not on {focus}: optional videos", { focus: (p.scope || {}).focus || t("the focus") })
        : t.html("Also in these weeks, not on {focus}: listed, no videos", { focus: (p.scope || {}).focus || t("the focus") })}</div>${extras.map(chip).join("")}</div>` : ""}</div>
      <div class="note-sm">${I("info", "sm")}<span>${t("You can keep using the app meanwhile.")}</span></div></div>`;
  }
  // a plan being made, drawn again on its page: only its card's parts that changed (the spinner of its step, its bar
  // and its topics stay as they are: an event every second no longer makes the page flicker). False when the page
  // shows no such card in that state (drawn whole then)
  function paintProgress(p) {
    try {
      const card = p && document.querySelector(`.pl-progress[data-pp="${CSS.escape(p.id)}"]`);
      if (!card || card.dataset.status !== p.status || !["running", "queued"].includes(p.status)) return false;
      const tpl = document.createElement("template");
      tpl.innerHTML = progressHTML(p);
      const fresh = tpl.content.querySelector(".pl-progress");
      if (!fresh || (St.planStateNotice && St.planStateNotice(p))) return false;
      for (const n of fresh.querySelectorAll("[data-part]")) {
        const old = card.querySelector(`[data-part="${n.dataset.part}"]`);
        if (!old) return false;
        if (n.dataset.part === "bar") { const i = old.querySelector("i"), j = n.querySelector("i"); if (i && j && i.style.width !== j.style.width) i.style.width = j.style.width; continue; }
        if (old.innerHTML !== n.innerHTML) old.innerHTML = n.innerHTML;
      }
      return true;
    } catch (e) { return false; }
  }
  // The words of a plan: planpicks.py makes new ones short and plain, so they are shown as they are. One saved before 5.0
  // (no "likely") is cut to size here: nothing about captions and how it was made, an item's line of at most LINE words.
  const LINE = 15, SUMMARY = 30;
  const INSIDE = /\b(?:captions?|subtitles?|transcripts?|excerpts?|supplements?|skills?|checked)\b|altyazı|alıntı|transkript|beceri|ek açıklama|kontrol edil/i;
  // a mistake of the text that was read, not of the presenter (planpicks.py OF_CAPTIONS; its bare words are course words too)
  const OF_CAPTIONS = /\b(?:captions?|subtitles?)\b|altyazı|\b(?:video|lecture|recording)(?:['’]s)? (?:transcript|excerpt)s?\b|\b(?:transcript|excerpt)s? (?:(?:of|from) the (?:video|lecture|recording)\b|(?:(?:does|do|did)(?:n['’]t| not)|never|only) (?:show|say|mention|cover)|(?:was|is|were|are|gets?) (?:cut|truncated)\b|(?:ends?|stops?) (?:before|here|early)\b)|\b(?:shown|said|seen|heard|mentioned|covered|visible|checked) (?:in|through|by) the (?:transcript|excerpt)s?\b/i;
  const before5 = (r) => !Array.isArray((r || {}).likely);
  const mistakes = (p, it) => (it.errors || []).filter((e) => !before5(p.result) || !OF_CAPTIONS.test(e.text || ""));
  const sentences = (text) => String(text || "").split(/(?<=[.!?])\s+/).filter((s) => s && !INSIDE.test(s));
  const words = (text) => String(text || "").split(/\s+/).filter(Boolean);
  function cut(text, max) {
    let out = "";
    for (const s of sentences(text)) { if (words(out + " " + s).length > max) break; out = `${out} ${s}`.trim(); }
    if (out) return out;
    const all = words(sentences(text).join(" "));
    return all.length > max ? all.slice(0, max).join(" ").replace(/[\s,;:.]+$/, "") + "…" : all.join(" ");
  }
  function lineOf(p, it, names) {
    const said = before5(p.result) ? cut(it.why, LINE) : it.why;
    if (said) return said;
    let out = "";
    const got = (it.teaches || []).flatMap((x) => x.skills || []);
    for (const s of got.length ? got : (it.concepts || []).map((c) => names[c] || c)) {
      if (out && words(`${out}, ${s}`).length > LINE) break;
      out = out ? `${out}, ${s}` : s;
    }
    return words(out).slice(0, LINE).join(" ");
  }
  const lecTitle = (it) => t("Your lecture of {date}, part {n}", { date: dmw(it.date), n: it.part });
  const isLec = (it) => it.kind === "lecture";
  // opens an item where its part begins: YouTube, or the app's player for the student's own lecture
  const opens = (p, it, s) => (isLec(it)
    ? `data-act="plan-lecture" data-id="${esc(p.id)}" data-day="${esc(it.day_key)}" data-part="${esc(it.part)}" data-from="${esc(s ? s.start : it.start)}" data-until="${esc(s ? s.end : it.end)}"`
    : `data-act="url" data-url="${esc(s ? s.url || ytAt(it.video, s.start) : it.url)}"`);
  const segsOf = (it) => ((it.segments || []).length ? it.segments : [{ start: it.start, end: it.end, url: it.url }]);
  const partsHTML = (p, it) => (it.whole ? "" : segsOf(it).map((s) => `<button class="pl-seg" ${opens(p, it, s)}>${I("play", "xs")}${ts(s.start)}–${ts(s.end)}</button>`).join(" "));
  const momentBtn = (p, it, x) => `<button class="pl-ts" ${isLec(it) ? opens(p, it, { start: x.t, end: it.end }) : `data-act="url" data-url="${esc(x.url || ytAt(it.video, x.t))}"`}>${ts(x.t)}</button>`;
  const metaHTML = (p, it) => `<div class="pl-it-meta">${[isLec(it) ? "" : St.yt ? St.yt.channel(it) : esc(it.channel), t("{m} min", { m: it.minutes }), partsHTML(p, it),
    it.role === "optional" ? `<span class="role">${t("Optional")}</span>` : it.practice ? `<span class="role">${t("Extra practice")}</span>` : ""].filter(Boolean).join(" · ")}</div>`;
  function itemHTML(p, it, no, backups, names, likely) {
    const marks = p.marks || {}, done = marks["v:" + it.n], lec = isLec(it);
    const told = likely.find((x) => (x.concepts || []).some((c) => (it.concepts || []).includes(c)));      // what the lecturer announced
    const line = lineOf(p, it, names), bad = mistakes(p, it)[0];
    const picture = lec ? `<button class="pl-thumb lec" ${opens(p, it)} title="${t("Play")}" aria-label="${t("Play")}">${I("play")}</button>`
      : `<button class="pl-thumb" ${opens(p, it, it.whole ? null : segsOf(it)[0])} title="${t("Open on YouTube")}"><img src="${it.thumb ? esc(it.thumb) : `https://i.ytimg.com/vi/${encodeURIComponent(it.video)}/mqdefault.jpg`}" alt="" loading="lazy"></button>`;
    return `<div class="pl-item ${done ? "watched" : ""} role-${it.role}">
      <label class="pl-check" title="${t("Watched")}"><input type="checkbox" data-act="plan-mark" data-id="${esc(p.id)}" data-key="v:${it.n}" ${done ? "checked" : ""}></label>
      ${picture}
      <div class="pl-info"><div class="pl-it-title"><span class="n">${no}</span><button class="link" ${opens(p, it)}>${esc(lec ? lecTitle(it) : cap(it.title))}</button>${told ? `<span class="pill likely" title="${esc([told.type, told.quote ? `“${told.quote}”` : "", told.where].filter(Boolean).join("\n"))}">${t("Likely in the exam")}</span>` : ""}${!lec && St.yt ? St.yt.menu(it) : ""}</div>
        ${metaHTML(p, it)}
        ${line ? `<div class="pl-why">${esc(cap(line))}</div>` : ""}
        ${!lec && it.state !== "verified" ? `<div class="pl-why dim">${t("Chosen by its title only.")}</div>` : ""}
        ${bad ? `<div class="pl-err">${I("alert", "xs")}<span>${t("Mistake at {time}:", { time: momentBtn(p, it, bad) })} ${esc(bad.text)}</span></div>` : ""}
        ${backups.map((b) => `<div class="pl-backup"><span class="dim">${t("Didn't get it? Try this:")}</span> <button class="link" ${opens(p, b)}>${esc(cap(b.title))}</button>${metaHTML(p, b)}</div>`).join("")}</div></div>`;
  }
  // the notes of a plan (what no video teaches) and where each belongs: after the last item about its topic, else after
  // the items of the topics studied before it (0: before the first). plans.py notes_after does the same for its file
  function notesAfter(r, main) {
    const last = {}, order = (r.checklist || []).map((x) => x.concept), out = {};
    main.forEach((it) => (it.concepts || []).forEach((c) => { last[c] = it.n; }));
    (r.supplements || []).forEach((s) => {
      const before = order.slice(0, Math.max(0, order.indexOf(s.concept)));
      const at = last[s.concept] || Math.max(0, ...before.map((c) => last[c] || 0));
      (out[at] = out[at] || []).push(s);
    });
    return out;
  }
  const noteHTML = (s, names) => `<details class="pl-note"><summary>${I("book", "xs")} ${t.html("Read: {name}", { name: cap(s.name || names[s.concept] || s.concept, "ui") })}</summary><div class="md">${St.mdToHtml(s.text || "")}</div></details>`;
  // behind one link, closed: the moments the choice rests on, further mistakes, and what is not in the plan
  function checkedHTML(p, r, no) {
    const rows = (r.items || []).map((it) => {
      const said = (it.quotes || []).slice(0, 4).map((q) => `<div class="pl-quote">${momentBtn(p, it, q)}<q>${esc(q.text)}</q></div>`);
      const wrong = mistakes(p, it).slice(1).map((e) => `<div class="pl-quote">${t("Mistake at {time}:", { time: momentBtn(p, it, e) })} ${esc(e.text)}</div>`);
      return said.length || wrong.length ? `<div class="pl-ck"><b>${no[it.n] ? `${no[it.n]}. ` : ""}${esc(isLec(it) ? lecTitle(it) : cap(it.title))}</b>${said.join("")}${wrong.join("")}</div>` : "";
    }).join("");
    const cp = r.completeness || {}, ext = cp.extras || [];
    const more = [ext.length ? t.html("Also in these weeks, not on {goal}: {list}.", { goal: cp.goal || t("the focus"), list: ext.map((x) => x.name).join(", ") }) : "",
      r.gaps ? t.html("Not in your material: {gaps}", { gaps: r.gaps }) : "", r.days_left_out ? leftOut(r.days_left_out) : "", r.materials_left_out ? filesOut(r.materials_left_out) : "",
      r.materials_cut ? filesCut(r.materials_cut) : ""]
      .filter(Boolean).map((x) => `<div class="dim sm">${x}</div>`).join("");
    if (!rows && !more) return "";
    return `<details class="pl-how"><summary>${t("How was this checked?")}</summary>
      <div class="dim sm">${t("What the videos say at these moments.")}</div>${rows}${more}</details>`;
  }
  // one honest line, counted in code (plans.completeness): how much of what the plan is for it covers; what it misses is
  // named by the plan's warning above ("Read these in your slides")
  function coveredHTML(cp) {
    if (!cp || !cp.skills) return "";
    const n = cp.skills, k = n - (cp.missing || 0), goal = cp.goal || t("the focus");
    const how = [cp.video + (cp.optional || 0) ? t("{n} on video", { n: cp.video + (cp.optional || 0) }) : "", cp.note ? t("{n} in written notes", { n: cp.note }) : "",
      cp.lecture ? t("{n} in your lectures", { n: cp.lecture }) : ""].filter(Boolean).join(" · ");
    // ("points": a topic's skills, each counted; the page itself keeps the words of 5.0, no "skill" or "coverage")
    const line = !cp.complete ? t("Covers {k} of the {n} points {goal} needs.", { k, n, goal })
      : n === 1 ? t("Covers the one point {goal} needs.", { goal }) : t("Covers all {n} points {goal} needs.", { n, goal });
    return `<p class="pl-covered ${cp.complete ? "ok" : "part"}" title="${esc(how)}">${I(cp.complete ? "check" : "alert-circle", "sm")} ${esc(line)}</p>`;
  }
  function resultHTML(p) {
    const r = p.result || {};
    const names = {}; (r.concepts || []).forEach((c) => { names[c.id] = c.name; });
    const marks = p.marks || {}, all = r.items || [];
    const hidden = St.yt ? all.filter((it) => !isLec(it) && St.yt.hidden(it)) : [];       // blocked channels (youtube.js)
    const items = St.yt && !St.yt.showHidden(p) ? all.filter((it) => !hidden.includes(it)) : all;
    // a second explanation hangs under the video it stands in for (under none of them any more: a video of its own)
    const numbers = new Set(items.filter((it) => it.role !== "alternative").map((it) => it.n));
    const isBackup = (it) => it.role === "alternative" && numbers.has(it.alternative_to);
    const main = items.filter((it) => !isBackup(it)), no = {};
    main.forEach((it, i) => { no[it.n] = i + 1; });
    const tabs = [["watch", t("Watch"), "youtube", main.length], ["checklist", t("Checklist"), "list-checks", (r.checklist || []).length],
      ["practice", t("Exercises"), "pencil", (r.practice || []).length]].filter(([k, , , n]) => k === "watch" || n);
    const tab = tabs.some(([k]) => k === S.planTab) ? S.planTab : "watch";       // (Coverage and Supplements are gone)
    const summary = before5(r) ? cut(r.summary, SUMMARY) : r.summary;
    let h = `${summary ? `<p class="pl-sum">${esc(summary)}</p>` : ""}${coveredHTML(r.completeness)}${changesHTML(r.changes, no)}
      <div class="tabs" role="tablist">${tabs.map(([k, l, ic, n]) => `<button class="tab ${tab === k ? "on" : ""}" data-act="plan-tab" data-tab="${k}">${I(ic, "sm")}${l}${n ? `<span class="count">${n}</span>` : ""}</button>`).join("")}</div>`;
    if (tab === "checklist") {
      h += `<div class="card pl-checklist">${(r.checklist || []).map((x) => `<label class="pl-cl ${marks["c:" + x.concept] ? "done" : ""}">
        <input type="checkbox" data-act="plan-mark" data-id="${esc(p.id)}" data-key="c:${esc(x.concept)}" ${marks["c:" + x.concept] ? "checked" : ""}>
        <div><b>${esc(cap(x.name || names[x.concept] || x.concept, "ui"))}</b><div>${esc(cap(x.explain, "ui"))}</div>
        ${(x.recognize || []).length ? `<ul class="pl-cues">${x.recognize.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>` : ""}</div></label>`).join("")}</div>`;
    } else if (tab === "practice") {
      h += (r.practice || []).map((q, i) => `<div class="card pl-q"><div class="q"><span class="n">${i + 1}</span>${esc(q.question)}</div>
        ${q.source ? `<div class="dim sm">${t.html("From {source}", { source: q.source })}${names[q.concept] ? ` · ${esc(names[q.concept])}` : ""}</div>` : ""}
        <details><summary>${t("Show the answer")}</summary><div class="md">${St.mdToHtml(q.answer || "")}</div></details></div>`).join("");
    } else {
      const days = (r.schedule || []).map((s) => ({ ...s, shown: (s.items || []).map((n) => no[n]).filter(Boolean) })).filter((s) => s.shown.length);
      if (days.length > 1) {
        h += `<div class="pl-schedule">${days.map((s) => `<div class="pl-day"><b>${esc(s.date ? dmw(s.date) : s.day)}</b><span title="${t("{m} min", { m: s.minutes })}">${s.shown.map((n) => `#${n}`).join(" ")}</span></div>`).join("")}</div>`;
      }
      const notes = notesAfter(r, main), after = (n) => (notes[n] || []).map((s) => noteHTML(s, names)).join("");
      h += `${St.yt ? St.yt.head(p, items, hidden) : ""}<div class="pl-items">${after(0)}${main.map((it) =>
        itemHTML(p, it, no[it.n], items.filter((b) => isBackup(b) && b.alternative_to === it.n), names, r.likely || []) + after(it.n)).join("")}</div>${checkedHTML(p, r, no)}`;
    }
    return h;
  }
  function changesHTML(ch, no) {
    const added = ((ch || {}).added || []).map((n) => no[n]).filter(Boolean);      // (a backup, or a hidden video, has no number)
    if (!ch || !(added.length || (ch.replaced || []).length || (ch.removed || []).length)) return "";
    const old = (x) => esc(typeof x === "object" && x ? x.old || "" : typeof x === "number" ? `#${x}` : x);
    return `<details class="pl-changes"><summary>${t("What changed")}</summary><ul>
      ${added.length ? `<li>${t("Added: {items}", { items: added.map((n) => `#${n}`).join(", ") })}</li>` : ""}
      ${[...(ch.replaced || []), ...(ch.removed || [])].map((x) => `<li>${t("No longer needed: {item}", { item: old(x) })}</li>`).join("")}</ul></details>`;
  }

  // ------------------------------------------------------------------ wiring
  St.views.plan = planView;
  St.crumbs = St.crumbs || {};
  // Back: to the page it was opened from (Make on the Quiz 3 page: Quiz 3), else My study, which took the Study plans
  // page's place (mystudy.js). Kept per plan: the player and a lecture's page, opened from here, come back to it
  const BACK = {}, FROM = ["home", "course", "exam", "chat", "calendar", "plan"];
  let backing = false;
  function backLabel(v) {
    const c = v.courseId ? St.findCourse(v.courseId) : null, er = St.examroom && St.examroom.state;
    if (v.name === "exam") return er && er.room && er.key === (v.key || "") ? er.room.assessment.name : t("Back");
    if (v.name === "course") return c ? c.code : t("Back");
    if (v.name === "plan") return kindName(S.planCache[v.planId] || {});
    return { home: t("Home"), chat: t("Ask"), calendar: t("Calendar") }[v.name] || t("Back");
  }
  St.redirect = Object.assign(St.redirect || {}, { plan: (v) => {
    const from = S.view || {}, same = from.name === "plan" && from.planId === v.planId;
    // (from anywhere else, Settings or a toast's Open included, Back is My study again; the player and a lecture's
    // page, opened from this plan, keep it)
    if (!backing && !same && FROM.includes(from.name)) BACK[v.planId] = { view: { ...from }, label: backLabel(from) };
    else if (!backing && !same && !["player", "day"].includes(from.name)) delete BACK[v.planId];
    backing = false;
    return v;
  } });
  St.crumbs.plan = (v) => {
    const p = S.planCache[v.planId] || {}, b = BACK[v.planId];
    return `<button class="btn ghost sm" data-act="plan-back" data-id="${esc(v.planId)}">${I("arrow-left", "sm")} ${esc(b ? b.label : t("My study"))}</button> ${esc(kindName(p))}`;      // (its title is the page's heading)
  };
  const goBack = (id) => { const b = BACK[id]; backing = !!b && b.view.name === "plan"; go(b ? { ...b.view } : { name: "study" }); };
  St.onGo.plan = (v) => loadPlan(v.planId);
  const shape = (x) => (x ? [x.status, x.stage, x.progress, x.message, x.error, x.title].join("|") : "");
  St.onEvents.plan = (e) => {
    const was = S.planCache[e.id] || (S.plans || []).find((x) => x.id === e.id);
    const same = !!was && shape(was) === shape(e) && e.status === "running" && !!e.wait && !!was.wait;
    // (no list is asked for at the start any more: a plan resumed or still running is added here, for My study's spinner)
    S.plans = S.plans || [];
    const i = S.plans.findIndex((p) => p.id === e.id);
    const brief = { ...(i >= 0 ? S.plans[i] : {}), ...e, type: undefined };
    // (a plan known only from its events has its kind as a scope too: the cheatsheet's and the guide's pages read it)
    brief.scope = brief.scope || (e.kind ? { kind: e.kind } : undefined);
    if (i >= 0) S.plans[i] = brief; else S.plans.unshift(brief);
    const cached = S.planCache[e.id];
    if (cached) Object.assign(cached, { status: e.status, stage: e.stage, progress: e.progress, message: e.message, error: e.error, title: e.title || cached.title, wait: e.wait || null });
    if (same && S.view.name === "plan" && S.view.planId === e.id) {
      const boxes = document.querySelectorAll(`.pl-wait[data-wait="${CSS.escape(e.id)}"]`);
      if (boxes.length) { boxes.forEach((b) => { b.innerHTML = St.waitLine(e.wait); }); return; }
    }
    const kind = e.kind || (((S.plans || []).find((x) => x.id === e.id) || cached || {}).scope || {}).kind;
    if (e.status === "done") {
      const title = cap(e.title || "", "ui");
      toast(kind === "prep" || kind === "pack" ? t("Study guide ready: {title}", { title }) : kind === "sheet" ? t("Cheatsheet ready: {title}", { title })
        : t("Videos ready: {title}", { title }), "success");
      loadPlan(e.id, true);
    }
    else if (e.status === "error") {
      const error = e.error || t("failed");
      toast(kind === "prep" || kind === "pack" ? t("Study guide: {error}", { error }) : kind === "sheet" ? t("Cheatsheet: {error}", { error })
        : t("Videos: {error}", { error }), "error");
    }
    else if (cached && e.stage && !(cached.stages_done || []).includes(e.stage) && ["concepts", "search"].includes(e.stage)) loadPlan(e.id, true);
    if (S.view.name === "plan" && S.view.planId === e.id && !paintProgress(S.planCache[e.id])) renderView();
    renderSidebar();
  };

  Object.assign(A, {
    "plan-open": (el) => go({ name: "plan", planId: el.dataset.id }),
    // the lecturer's own explanation: the app's player, from its part's start to its end, and back here
    "plan-lecture": (el) => {
      const d = el.dataset, plan = d.id;
      if (St.player) St.player.open(d.day, +d.part, +d.from, { until: +d.until, back: { label: t("Back to the videos"), run: () => go({ name: "plan", planId: plan }) } });
    },
    "plan-tab": (el) => { S.planTab = el.dataset.tab; renderView(); },
    "plan-stop": async (el) => { const r = await call("plan_cancel", el.dataset.id); if (!r.ok) toast(r.error, "error"); },
    "plan-resume": async (el) => { const r = await call("plan_resume", el.dataset.id); if (!r.ok) toast(r.error, "error"); },
    "plan-file": async (el) => { const r = await call("plan_open_file", el.dataset.id); if (!r.ok) toast(r.error, "error"); },
    // the page's ⋯: the Markdown file (once made) and Delete
    "plan-back": (el) => goBack(el.dataset.id),
    // the page's ⋯ (videos, study guide, cheatsheet): the Markdown file (once made; a guide's and a sheet's have their
    // PDF buttons) and Delete
    // (a study guide's, a full one's and a cheatsheet's are the same: Open PDF on the page; here Save PDF…, Show in
    // folder, the Markdown file where there is one, Delete)
    "menu-plan": (el) => {
      const id = el.dataset.id, p = S.planCache[id] || (S.plans || []).find((x) => x.id === id) || {}, ds = { dataset: { id } };
      const kind = (p.scope || {}).kind, done = p.status === "done", md = done && !["pack", "sheet"].includes(kind);
      const pdf = done && ["prep", "pack", "sheet"].includes(kind) && A["pk-pdf"];
      const how = (h) => () => A["pk-pdf"]({ dataset: { id, how: h } });
      St.menu(el, [...(pdf ? [{ id: "save", icon: "download", label: t("Save PDF…"), run: how("save") }, { id: "folder", icon: "folder-open", label: t("Show in folder"), run: how("folder") }] : []),
        ...(md ? [{ id: "md", icon: "file-text", label: t("Open as Markdown"), run: () => A["plan-file"](ds) }] : []), ...(pdf || md ? ["-"] : []),
        { id: "del", icon: "x", label: t("Delete"), run: () => A["plan-delete"](ds) }]);
    },
    // deleted on its own page: back where it was opened from; from a card's ⋯ (My study, a course's Study tab): the page
    // stays, without it
    "plan-delete": async (el) => {
      const id = el.dataset.id;
      if (!(await St.ask({ title: t("Delete it?"), text: t("Its Markdown file in your IEUStudia folder stays."), ok: t("Delete"), danger: true }))) return;
      const r = await call("plan_delete", id);
      if (!r.ok) { toast(r.error, "error"); return; }            // still there: not taken off the list
      delete S.planCache[id];
      S.plans = (S.plans || []).filter((p) => p.id !== id);
      const my = S.mystudy && S.mystudy.data;
      if (my && my.items) my.items = my.items.filter((x) => x.id !== id);
      if (S.view.name === "plan" && S.view.planId === id) goBack(id);
      else renderView();
      delete BACK[id];
    },
    // 5.0: the Make window (create.js) with this plan's settings, making a new version of it
    // (a short guide and videos: a new version of it; a full guide and a cheatsheet: the Make window with its kind,
    // weeks and exam, as it was made)
    "plan-update": (el) => {
      const id = el.dataset.id, p = S.planCache[id] || (S.plans || []).find((x) => x.id === id), sc = (p && p.scope) || {};
      if (!p || !St.make) return;
      if (["pack", "sheet"].includes(sc.kind)) St.make.open({ cid: p.course_id, kind: sc.kind, key: sc.focus_key || "", focus: sc.focus || "", weeks: sc.weeks || [] });
      else St.make.open({ update: p });
    },
    "plan-mark": async (el) => {
      const p = S.planCache[el.dataset.id]; if (!p) return;
      const r = await call("plan_mark", el.dataset.id, el.dataset.key, el.checked);
      if (r.ok) { p.marks = r.marks; renderView(); }
    },
  });

  // ------------------------------------------------------------------ browser preview (mock)
  // the preview's made-up channels and pictures (drawn here: no real person's name, face or thumbnail in it, nor in
  // the README's screenshots of it); youtube.js and quickvideos.js use them too
  const svgUri = (w, h, body) => "data:image/svg+xml;utf8," + encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'>${body}</svg>`);
  const xml = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/'/g, "&apos;");
  St.mockThumb = (label, accent = "#7c3aed", sub = "") => svgUri(320, 180, `<rect width='320' height='180' fill='#111'/>` +
    `<rect y='164' width='320' height='16' fill='${accent}'/>` +
    `<text x='22' y='52' font-size='24' font-weight='700' font-family='Segoe UI, Arial, sans-serif' fill='#fff'>${xml(label)}</text>` +
    (sub ? `<text x='22' y='78' font-size='15' font-family='Segoe UI, Arial, sans-serif' fill='#bbb'>${xml(sub)}</text>` : "") +
    `<path d='M40 128 L110 104 L180 116 M40 128 L110 146 L180 138 M110 104 L180 92' stroke='${accent}' stroke-width='4' fill='none' stroke-linecap='round'/>` +
    `<circle cx='40' cy='128' r='7' fill='#fff'/><circle cx='110' cy='104' r='5' fill='#fff'/><circle cx='110' cy='146' r='5' fill='#fff'/>` +
    `<text x='212' y='136' font-size='22' font-family='Cambria Math, serif' fill='${accent}'>P(A|B)</text>`);
  St.mockAvatar = (name, bg = "#7c3aed") => svgUri(88, 88, `<circle cx='44' cy='44' r='44' fill='${bg}'/>` +
    `<text x='44' y='55' text-anchor='middle' font-size='32' font-weight='700' font-family='Segoe UI, Arial, sans-serif' fill='#fff'>${xml(String(name).split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase())}</text>`);
  const mockPlan = () => ({
    id: "pl1", course_id: "17933", title: "Bayes & conditional probability for Quiz 2", status: "done", stage: "done", progress: 1,
    message: "2 videos · 30 min", error: "", parent_id: "", created_at: new Date().toISOString(),
    scope: { weeks: [4, 5], focus: "Quiz 2", los: [3, 4], minutes: 120, deadline: isoDay(new Date(Date.now() + 5 * 864e5)), topics: "", difficulties: "when to use Bayes", allow_tr: false, model: "sonnet" },
    marks: { "v:1": true }, usage: {}, stages_done: ["gather", "concepts", "search", "inspect", "verify"], concepts: [],
    result: { title: "Bayes & conditional probability for Quiz 2", summary: "Conditional probability first, then total probability and Bayes' theorem with the tree diagrams your quiz uses.",
      total_minutes: 33, optional_minutes: 0, materials_missing: [], materials_used: 4, days_used: 3, days_missing: [{ day_key: "d9", date: "2026-10-14", week: 5 }],
      completeness: { goal: "Quiz 2 (LO3, LO4)", complete: true, skills: 8, video: 7, optional: 0, note: 1, missing: 0, missing_list: [], extras: [{ name: "Independence", items: [], state: "skipped" }] },
      likely: [{ type: "A medical test: P(disease | positive)", concepts: ["c3"], quote: "a question like this one will be on the quiz", where: "14 Oct, 23:10" }],
      items: [
        { n: 1, kind: "lecture", video: "", day_key: "d3", date: "2026-10-12", part: 2, title: "Your lecture of 2026-10-12, part 2", channel: "", url: "", start: 770, end: 1410, whole: false, segments: [{ start: 770, end: 1410, url: "" }], minutes: 11, role: "required", concepts: ["c1"], why: "Define P(A|B) the way your lecturer writes it.", teaches: [], state: "lecture",
          quotes: [{ t: 790, text: "so the probability of A given that B happened", url: "" }], errors: [] },
        { n: 2, video: "ibINrxJLvlM", title: "Intro to Conditional Probability", channel: "Probability Lab", thumb: St.mockThumb("Conditional probability", "#2563eb", "given that B happened"), url: "https://www.youtube.com/watch?v=ibINrxJLvlM", start: 0, end: 374, whole: true, segments: [{ start: 0, end: 374 }], minutes: 6, role: "required", concepts: ["c1"], why: "Turn \"given that\" into P(A|B) and use the multiplication rule.",
          teaches: [{ concept: "c1", state: "partial", skills: ["define P(A|B) = P(A∩B)/P(B)", "use the multiplication rule"], not_seen: ["read P(A|B) off a two-way table"] }], state: "verified",
          quotes: [{ t: 41, text: "the probability of A given that B has happened" }, { t: 196, text: "so P of A and B is P of B times P of A given B" }], errors: [] },
        { n: 3, video: "OByl4RJxnKA", title: "Bayes' Theorem of Probability With Tree Diagrams & Venn Diagrams", channel: "Chalk & Tree Tutoring", thumb: St.mockThumb("Bayes with trees", "#16a34a", "tree and Venn diagrams"), url: "https://www.youtube.com/watch?v=OByl4RJxnKA", start: 0, end: 1154, whole: false, segments: [{ start: 0, end: 420 }, { start: 780, end: 1154, url: "https://www.youtube.com/watch?v=OByl4RJxnKA&t=780s" }], minutes: 13, role: "required", concepts: ["c2", "c3"], why: "Draw the tree for a medical test and read P(disease | positive) off it.",
          teaches: [{ concept: "c2", state: "full", skills: ["split by a partition", "draw the tree"], not_seen: [] }, { concept: "c3", state: "full", skills: ["invert a conditional", "the medical-test question"], not_seen: [] }], state: "verified",
          quotes: [{ t: 95, text: "let's draw a tree diagram for this problem" }, { t: 842, text: "the probability that he has the disease given that he tested positive" }],
          errors: [{ t: 1012, text: "reads 0.0095 as 0.095; the result 0.088 is right." }] },
        { n: 4, video: "XQoLVl31ZfQ", title: "Bayes' Theorem - The Simplest Case", channel: "Probability Lab", thumb: St.mockThumb("Bayes' theorem", "#7c3aed", "the simplest case"), url: "https://www.youtube.com/watch?v=XQoLVl31ZfQ&t=80s", start: 80, end: 331, whole: false, segments: [{ start: 80, end: 331, url: "https://www.youtube.com/watch?v=XQoLVl31ZfQ&t=80s" }], minutes: 4, role: "alternative", alternative_to: 3, concepts: ["c3"], why: "Derive Bayes' theorem from the multiplication rule.",
          teaches: [{ concept: "c3", state: "partial", skills: ["invert a conditional"], not_seen: ["the medical-test question"] }], state: "verified",
          quotes: [{ t: 102, text: "Bayes' theorem lets us flip the conditional" }], errors: [] }],
      schedule: [{ day: "Thu 22 Oct", date: "2026-10-22", items: [1, 2], minutes: 17 }, { day: "Fri 23 Oct", date: "2026-10-23", items: [3], minutes: 13 }],
      concepts: [{ id: "c1", name: "Conditional probability", in_scope: true }, { id: "c2", name: "Total probability rule", in_scope: true }, { id: "c3", name: "Bayes' theorem", in_scope: true }, { id: "c4", name: "Independence", in_scope: false }],
      checklist: [{ concept: "c1", name: "Conditional probability", explain: "The probability of A once you know B happened: P(A|B) = P(A∩B)/P(B).", recognize: ["“given that…”", "a two-way table with one row/column fixed"] },
        { concept: "c3", name: "Bayes' theorem", explain: "Turns P(B|A) into P(A|B) using the prior P(A).", recognize: ["the question gives P(test+|disease) and asks P(disease|test+)"] }],
      coverage: [],
      supplements: [{ concept: "c1", name: "Conditional probability", text: "**From a two-way table:** P(A|B) is the count in the A-and-B cell divided by the total of the B column.\n\nExample: 12 of the 40 students who passed (B) studied with videos (A), so P(A|B) = 12/40 = 0.3." }],
      practice: [{ concept: "c3", question: "1% of people have a disease; a test is 95% sensitive and 90% specific. What is P(disease | positive)?", answer: "P = 0.95·0.01 / (0.95·0.01 + 0.10·0.99) ≈ **0.088**", source: "Week05_Student.pdf p.12" }],
      gaps: "", changes: { added: [], replaced: [], removed: [] } } });
  const mockRunning = () => ({ id: "pl2", course_id: "16988", title: "", status: "running", stage: "inspect", progress: 0.47, message: "Looking into: Inverse of a matrix (5/9)", error: "", parent_id: "", created_at: new Date().toISOString(), scope: { weeks: [5], focus: "Quiz 1", minutes: 120 } });
  St.mocks.plan_list = () => ({ ok: true, plans: [mockPlan(), mockRunning()] });
  // (the running one by its own maker: other files put their plans first in the list)
  St.mocks.plan_get = (id) => ({ ok: true, plan: id === "pl2" ? { ...mockRunning(), stages_done: ["gather", "concepts", "search"], concepts: [{ id: "c1", name: "Inverse of a matrix", summary: "Find A⁻¹ and decide whether it exists.", focus: true, skills: ["row-reduce [A | I]", "the 2×2 formula", "spot a singular matrix"] }, { id: "c2", name: "Elementary matrices", summary: "" }, { id: "c3", name: "Leontief models", summary: "", in_scope: false }] } : mockPlan() });
  St.mocks.plan_estimate = () => ({ ok: true, estimate: { main_model: "sonnet", verify_model: "haiku", main_input: 31200, main_output: 8000, verify_input: 14800, verify_output: 3600, concepts: 8, weeks: [], materials_used: [1, 2], materials_missing: [], days_used: [1, 2], minutes: t("about {a}–{b} minutes", { a: 2, b: 5 }) } });
  St.mocks.plan_create = () => ({ ok: true, plan: mockRunning() });
  St.mocks.plan_update = St.mocks.plan_create;
  St.mocks.plan_mark = (id, key, done) => ({ ok: true, marks: { "v:1": true, [key]: done } });
  ["plan_cancel", "plan_resume", "plan_delete", "plan_open_file"].forEach((k) => { St.mocks[k] = () => ({ ok: true }); });
})();
