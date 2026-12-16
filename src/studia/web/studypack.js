/* IEUStudia — study packs: a complete teaching document the AI writes from the files and lectures the student picks
 * (studypack.py), with worked examples, formulas, diagrams and the course's slides, shown here and saved as a PDF.
 * A pack is a plan of kind "pack": its events, Stop and Resume are plans.js's, the Make window (create.js) starts it;
 * this file adds the pack's own page. Plugs in through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, renderView, skeleton, A } = St;
  const isPack = (p) => ((p && p.scope) || {}).kind === "pack";
  const STAGES = () => [["gather", t("Course material")], ["outline", t("Chapters")], ["sections", t("Writing")], ["figures", t("Figures")], ["assemble", t("Document")]];
  const weekSpan = (weeks) => {
    if (!weeks || !weeks.length) return t("all weeks so far");
    const runs = [];
    weeks.forEach((w) => { const r = runs[runs.length - 1]; if (r && w === r[1] + 1) r[1] = w; else runs.push([w, w]); });
    return runs.map(([a, b]) => (a === b ? t("week {n}", { n: a }) : t("weeks {a}–{b}", { a, b }))).join(", ");
  };
  // the files the plan of the chapters (a cheatsheet's topic list) saw only the first pages of: a whole term of a
  // heavy course is more than one request takes (studypack.gather)
  const cutNote = (cut) => t.html("Too long for one request, so the AI plans from the first pages of these files only: {files}. Pick fewer weeks so it sees every page.",
    { files: cut.map((f) => (f.seen ? t("{name} (pages 1–{seen} of {pages})", { name: f.name, seen: f.seen, pages: f.pages }) : f.name)).join(", ") });
  S.packDoc = {};            // the document's HTML by plan id (it is big: asked for once)
  S.packLang = {};           // and its language ("en", "tr"), for its lang: CSS capitals a Turkish label with İ
  const docLang = (id) => S.packLang[id] || "en";
  S.pkPdf = {};              // a PDF being made or opened, by plan id: which button was pressed
  // Save PDF…, Open PDF and Show in folder (a study pack's page, a cheatsheet's, a review sheet's Open PDF). An old
  // one's PDF is laid out again the first time (a few seconds): the button pressed says so while it works, the others
  // wait
  const PDF_BTN = () => ({ save: ["download", t("Save PDF…")], open: ["file-text", t("Open PDF")], folder: ["folder-open", t("Show in folder")] });
  const pdfLabel = (id, how) => (S.pkPdf[id] === how ? `${SPIN()} ${t("Making the PDF…")}` : `${I(PDF_BTN()[how][0], "sm")} ${PDF_BTN()[how][1]}`);
  const pdfBtn = (p, how, cls) => `<button class="btn ${cls} sm" data-act="pk-pdf" data-how="${how}" data-id="${esc(p.id)}" ${S.pkPdf[p.id] ? "disabled" : ""}>${pdfLabel(p.id, how)}</button>`;
  // (5.0: a study guide's, a full one's and a cheatsheet's page have the same buttons: Update and Open PDF here, Save
  // PDF… and Show in folder in their ⋯ with Delete: plans.js menu-plan and plan-update)
  const updateBtn = (p) => `<button class="btn sm" data-act="plan-update" data-id="${esc(p.id)}">${I("refresh", "sm")} ${t("Update")}</button>`;
  const pdfActs = (p) => updateBtn(p) + pdfBtn(p, "open", "");

  // ------------------------------------------------------------------ the pack's page
  function stateHTML(p, stages = STAGES(), note = "") {
    const done = new Set(p.stages_done || []);
    const cur = stages.findIndex(([k]) => k === p.stage);
    const busy = ["running", "queued"].includes(p.status);
    const steps = stages.map(([k, l], i) => {
      const st = done.has(k) || cur > i ? "done" : i === cur && busy ? "now" : i === cur ? "stopped" : "";
      return `<div class="pl-step ${st}"><span class="dot">${st === "done" ? I("check", "xs") : st === "now" ? SPIN() : i + 1}</span>${l}</div>`;
    }).join("");
    const chapters = (p.chapters || []).map((c, i) => `<li class="${c.done ? "done" : ""}">${c.done ? I("check", "xs") : `<span class="pk-n">${i + 1}</span>`}<span>${esc(c.title)}</span></li>`).join("");
    const notice = St.planStateNotice ? St.planStateNotice(p) : "";      // failed or stopped: what to do, with Resume (notices.js)
    return `${notice}<div class="card pl-progress"><div class="pl-steps">${steps}</div>
      <div class="pl-msg">${p.status === "error" ? (notice ? "" : `<span class="err-txt">${I("alert-circle", "sm")} ${esc(p.error)}</span>`) : esc(p.message || "")}</div>
      ${St.planWait ? St.planWait(p) : ""}${busy ? `<div class="bar wide"><i style="width:${Math.round(100 * (p.progress || 0))}%"></i></div>` : ""}
      ${chapters ? `<ol class="pk-chapters">${chapters}</ol>` : ""}
      <div class="note-sm">${I("info", "sm")}<span>${note || t("You can keep using the app. If it stops, Resume keeps the finished chapters.")}</span></div></div>`;
  }
  function notesHTML(r) {
    const notes = [];
    const miss = (r.materials_missing || []).length, todo = (r.days_missing || []).length;
    if (miss) notes.push(t.n(miss, "{n} picked file was not on this PC, so the guide doesn't use it.", "{n} picked files were not on this PC, so the guide doesn't use them."));
    if (todo) notes.push(t.n(todo, "{n} picked lecture was not transcribed, so the guide doesn't use it.", "{n} picked lectures were not transcribed, so the guide doesn't use them."));
    if ((r.uncovered || []).length) notes.push(t.html("The plan of the chapters left out: {topics}.", { topics: r.uncovered.join(", ") }));
    if ((r.files_cut || []).length) notes.push(cutNote(r.files_cut));
    if (!r.pdf) notes.push(t("The PDF wasn't made yet: Open PDF makes it."));      // (the page's one PDF button)
    if (St.packNotices) return St.packNotices(r, notes);       // coloured, with Download / Transcribe
    return notes.map((n) => `<div class="note-sm">${I("info", "sm")}<span>${n}</span></div>`).join("");
  }
  function packView(v) {
    const p = S.planCache[v.planId] || (S.plans || []).find((x) => x.id === v.planId);
    const c = St.findCourse(p.course_id) || {};
    const sc = p.scope || {}, r = p.result || {};
    const busy = ["running", "queued"].includes(p.status), ready = p.status === "done";
    const chips = [weekSpan(sc.weeks), (sc.files || []).length ? t.n(sc.files.length, "{n} file", "{n} files") : "", (sc.days || []).length ? t.n(sc.days.length, "{n} lecture", "{n} lectures") : "",
      ready && r.figures ? t.n(r.figures, "{n} figure", "{n} figures") : ""].filter(Boolean);
    let h = `<div class="view-inner plan-page pk-page">
      <div class="pl-top">${St.docPic ? St.docPic("pack", c) : ""}<div class="grow"><div class="dim">${esc(c.code || "")} · ${t("Study guide")}, ${t.c("guide", "full")}</div>
        <h1>${esc((p.title && St.cap ? St.cap(p.title, "ui") : p.title) || (busy ? t("Writing your study guide…") : t("Study guide")))}</h1>
        <div class="pl-chips">${chips.map((x) => `<span class="chip">${esc(x)}</span>`).join("")}</div></div>
        <div class="pl-acts">
          ${ready ? pdfActs(p) : ""}
          ${busy ? `<button class="btn sm" data-act="plan-stop" data-id="${esc(p.id)}">${I("stop", "sm")} ${t("Stop")}</button>` : ""}
          ${["error", "paused"].includes(p.status) ? `<button class="btn primary sm" data-act="plan-resume" data-id="${esc(p.id)}">${I("retry", "sm")} ${t("Resume")}</button>` : ""}
          <button class="btn ghost icon sm" data-act="menu-plan" data-id="${esc(p.id)}" aria-haspopup="menu" title="${t("More")}" aria-label="${t("More")}">${I("more", "sm")}</button></div></div>`;
    if (!ready) return h + stateHTML(p) + `</div>`;
    const doc = S.packDoc[p.id];
    const toc = (r.chapters || []).map((ch, i) => `<li><button type="button" data-act="pk-goto" data-to="${esc(ch.id)}"><span class="pk-n">${i + 1}</span><span>${esc(ch.title)}</span></button></li>`).join("");
    return h + notesHTML(r) + `<div class="pk-layout"><aside class="pk-toc card"><div class="pk-toc-h">${t("Contents")}</div><ol>${toc}</ol></aside>
      <div class="card pk-paper"><article class="sp-doc" id="pk-doc" lang="${docLang(p.id)}">${doc != null ? doc : skeleton()}</article></div></div></div>`;
  }
  const loading = new Set();
  async function loadDoc(id) {
    if (S.packDoc[id] != null || loading.has(id)) return;
    loading.add(id);
    const r = await call("pack_doc", id);
    loading.delete(id);
    if (!r.ok) { toast(r.error, "error"); return; }
    S.packDoc[id] = r.html || `<p class="dim">${t("The document is empty.")}</p>`;
    S.packLang[id] = r.lang === "tr" ? "tr" : "en";
    if (S.view.name === "plan" && S.view.planId === id) renderView();
  }

  // ------------------------------------------------------------------ wiring (after plans.js)
  const planView = St.views.plan;
  St.views.plan = (v) => {
    const p = S.planCache[v.planId] || (S.plans || []).find((x) => x.id === v.planId);
    return isPack(p) ? packView(v) : planView(v);
  };
  const after = St.after.plan;
  St.after.plan = (v) => {
    if (after) after(v);
    const p = S.planCache[v.planId];
    if (isPack(p) && p.status === "done") loadDoc(p.id);
  };
  const onPlan = St.onEvents.plan;
  let refresh = null;
  St.onEvents.plan = (e) => {
    onPlan(e);
    const cached = S.planCache[e.id];
    if (!isPack(cached) || e.status !== "running" || !["outline", "sections", "figures"].includes(e.stage)) return;
    clearTimeout(refresh);                       // the chapter list fills in as they are written
    refresh = setTimeout(async () => {
      const r = await call("plan_get", e.id);
      if (!r.ok) return;
      S.planCache[e.id] = r.plan;
      if (S.view.name === "plan" && S.view.planId === e.id) renderView();
    }, 400);
  };

  // the PDF buttons on the page (only them: the document itself isn't drawn again)
  function redrawActs(id) {
    document.querySelectorAll(`[data-act="pk-pdf"][data-id="${CSS.escape(id)}"]`).forEach((b) => {
      b.disabled = !!S.pkPdf[id];
      if (PDF_BTN()[b.dataset.how]) b.innerHTML = pdfLabel(id, b.dataset.how);
    });
  }
  St.pack = { stateHTML, weekSpan, loadDoc, docLang, cutNote, pdfActs, pdfBtn };       // for cheatsheet.js and plans.js

  Object.assign(A, {
    "pk-goto": (el) => { const to = document.getElementById(el.dataset.to); if (to) to.scrollIntoView({ behavior: "smooth", block: "start" }); },
    "pk-pdf": async (el) => {
      const id = el.dataset.id;
      if (S.pkPdf[id]) return;
      S.pkPdf[id] = el.dataset.how; redrawActs(id);
      let r;
      try { r = await call("pack_pdf", id, el.dataset.how); } finally { delete S.pkPdf[id]; redrawActs(id); }
      if (!r.ok) toast(r.error, "error");
      else if (r.saved) toast(t("Saved: {file}", { file: r.saved }), "success");
    },
  });

  // ------------------------------------------------------------------ browser preview (mock)
  const mockDoc = `<header class="sp-cover"><div class="sp-kicker">MATH 240 · Study pack</div><h1>Conditional probability and Bayes' theorem</h1>
    <div class="sp-sub">Weeks 4–5 · made with IEUStudia on 4 Nov 2026</div><p class="sp-intro">This pack teaches everything in weeks 4–5: conditional probability, the multiplication rule, the law of total probability and Bayes' theorem. Read the chapters in order; try each worked example before reading its solution.</p>
    <div class="sp-sources">Files: Week04.pdf, Week05_Student.pdf</div><div class="sp-sources">Lectures: 2026-10-14, 2026-10-21</div></header>
    <nav class="sp-toc"><h2>Contents</h2><ol><li><a href="#c1"><span class="n">1</span><span class="t">Conditional probability</span><span class="p">3</span></a></li><li><a href="#c2"><span class="n">2</span><span class="t">The law of total probability</span><span class="p">6</span></a></li><li><a href="#c3"><span class="n">3</span><span class="t">Bayes' theorem</span><span class="p">9</span></a></li></ol></nav>
    <section class="sp-ch" id="c1"><h2><span class="n">1</span> Conditional probability</h2><p>Often we learn something that changes the odds. If you know a student passed the quiz, the chance they studied with videos is different from the chance for any student. Conditional probability makes that precise.</p>
    <div class="sp-box sp-definition"><div class="sp-box-h"><b>Definition</b> · Conditional probability</div><p>For events $A$ and $B$ with $P(B) > 0$, the probability of $A$ given $B$ is</p><div class="sp-math">$$P(A\\mid B) = \\frac{P(A\\cap B)}{P(B)}.$$</div></div>
    <p>Knowing $B$ happened shrinks the sample space to $B$; we then ask how much of $B$ is also in $A$.</p>
    <figure class="sp-fig sp-diagram"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 240" class="sp-svg" role="img"><rect x="20" y="20" width="600" height="200" rx="10" fill="none" stroke="#1f2937" stroke-width="2"></rect><circle cx="260" cy="120" r="80" fill="#dbeafe" fill-opacity="0.8" stroke="#2563eb" stroke-width="2"></circle><circle cx="380" cy="120" r="80" fill="#fee2e2" fill-opacity="0.7" stroke="#dc2626" stroke-width="2"></circle><text x="210" y="125" font-family="Segoe UI, Arial, sans-serif" font-size="16" fill="#1f2937">A</text><text x="420" y="125" font-family="Segoe UI, Arial, sans-serif" font-size="16" fill="#1f2937">B</text><text x="298" y="125" font-family="Segoe UI, Arial, sans-serif" font-size="14" fill="#1f2937">A ∩ B</text><text x="36" y="44" font-family="Segoe UI, Arial, sans-serif" font-size="14" fill="#1f2937">S</text></svg><figcaption><b>Figure 1.1.</b> Given $B$, only the red circle is left; $A\\mid B$ is the overlap's share of it.</figcaption></figure>
    <h3>Worked example</h3><div class="sp-box sp-example"><div class="sp-box-h"><b>Example</b> · A two-way table</div><p>Of 40 students who passed, 12 studied with videos. What is $P(\\text{videos}\\mid\\text{passed})$?</p><p><strong>Solution.</strong> Passing is the condition, so the sample space is the 40 who passed: $P = 12/40 = 0.3$.</p></div>
    <div class="sp-box sp-mistake"><div class="sp-box-h"><b>Common mistake</b></div><p>$P(A\\mid B)$ is not $P(B\\mid A)$: the condition decides the sample space.</p></div>
    <div class="sp-box sp-check"><div class="sp-box-h"><b>Check yourself</b></div><ol><li>If $A\\subset B$, what is $P(A\\mid B)$? <em>Answer:</em> $P(A)/P(B)$.</li><li>Can $P(A\\mid B)$ be larger than $P(A)$? <em>Answer:</em> yes, when $B$ makes $A$ more likely.</li></ol></div></section>
    <section class="sp-ch" id="c2"><h2><span class="n">2</span> The law of total probability</h2><p>Split the sample space into cases $B_1, \\dots, B_n$ that don't overlap and cover everything. Then</p><div class="sp-math">$$P(A) = \\sum_{i=1}^{n} P(A\\mid B_i)\\,P(B_i).$$</div>
    <figure class="sp-fig sp-slide"><img src="../assets/icon.png" alt="Course slide"><figcaption><b>Figure 2.1.</b> The tree from the week 5 slides. <span class="sp-src">(Week05_Student.pdf, page 12)</span></figcaption></figure></section>
    <section class="sp-ch" id="c3"><h2><span class="n">3</span> Bayes' theorem</h2><div class="sp-box sp-key"><div class="sp-box-h"><b>Key idea</b></div><div class="sp-math">$$P(B_j\\mid A) = \\frac{P(A\\mid B_j)P(B_j)}{\\sum_i P(A\\mid B_i)P(B_i)}$$</div></div>
    <div class="sp-table"><table><thead><tr><th></th><th>Test +</th><th>Test −</th></tr></thead><tbody><tr><td>Disease</td><td>0.0095</td><td>0.0005</td></tr><tr><td>No disease</td><td>0.099</td><td>0.891</td></tr></tbody></table></div></section>`;
  const mockPack = (status) => ({ id: status === "done" ? "pk1" : "pk2", course_id: "17933", title: status === "done" ? "Conditional probability and Bayes' theorem" : "", status, stage: status === "done" ? "done" : "sections",
    progress: status === "done" ? 1 : 0.46, message: status === "done" ? "3 chapters · 2 figures" : "Writing chapter 3 of 5 (sonnet)…", error: "", parent_id: "", created_at: new Date().toISOString(),
    scope: { kind: "pack", weeks: [4, 5], files: ["a", "b"], days: ["d1", "d2"], model: "sonnet" }, stages_done: status === "done" ? [] : ["gather", "outline"],
    chapters: [{ id: "c1", title: "Conditional probability", done: true }, { id: "c2", title: "The multiplication rule", done: true }, { id: "c3", title: "The law of total probability", done: false }, { id: "c4", title: "Bayes' theorem", done: false }, { id: "c5", title: "Independence", done: false }],
    result: status === "done" ? { kind: "pack", title: "Conditional probability and Bayes' theorem", pdf: "C:/x.pdf", figures: 2, chapters: [{ id: "c1", title: "Conditional probability" }, { id: "c2", title: "The law of total probability" }, { id: "c3", title: "Bayes' theorem" }],
      uncovered: [], materials_missing: [{ id: "m", title: "Week05_Teacher" }], days_missing: [] } : {} });
  const basePlanList = St.mocks.plan_list, basePlanGet = St.mocks.plan_get, baseEstimate = St.mocks.plan_estimate;
  St.mocks.plan_list = () => { const r = basePlanList(); return { ...r, plans: [mockPack("done"), mockPack("running"), ...r.plans] }; };
  St.mocks.plan_get = (id) => (id === "pk1" || id === "pk2" ? { ok: true, plan: mockPack(id === "pk1" ? "done" : "running") } : basePlanGet(id));
  St.mocks.plan_estimate = (cid, sc) => (sc && sc.kind === "pack" ? { ok: true, estimate: { main_model: "sonnet", main_input: 118400, main_output: 49500, requests: 13, chapters: 6, files: 3, lectures: 2, materials_missing: [], days_missing: [], minutes: t("about {a}–{b} minutes", { a: 14, b: 28 }) } } : baseEstimate(cid, sc));
  St.mocks.pack_doc = () => ({ ok: true, html: mockDoc });
  St.mocks.pack_pdf = (id, how) => ({ ok: true, saved: how === "save" ? "C:\\Users\\you\\Downloads\\Conditional probability and Bayes.pdf" : "" });
  St.mocks.pack_options = (cid) => ({ ok: true, course: { id: cid, code: "MATH 240" }, model: "sonnet", ai: { available: true },
    weeks: [3, 4, 5, 6].map((n) => ({ no: n, start: `2026-10-${String(n * 7 - 16).padStart(2, "0")}`, current: n === 5, past: n < 5, topic: ["Counting", "Conditional probability", "Bayes' rule", "Random variables"][n - 3],
      files: [{ id: "f" + n, name: `Week0${n}.pdf`, pages: 30 + n, ext: "pdf", ready: n < 6, downloaded: n < 6 }, ...(n === 5 ? [{ id: "g5", name: "Week05_Teacher.pdf", pages: 0, ext: "pdf", ready: false, downloaded: false }] : [])],
      days: n < 6 ? [{ day_key: "d" + n, date: `2026-10-${String(n * 7 - 14).padStart(2, "0")}`, label: `Wed ${n * 7 - 14} Oct`, kind: "Lecture", ready: n !== 5, mine: true }] : [] })) });
})();
