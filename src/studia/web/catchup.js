/* IEUStudia — full sync (every course) and course sync: sync, then transcribe the lectures of your sections that
 * aren't transcribed yet (newest first, so the lecturer's latest heads-ups appear first; in finals mode the exams'
 * weeks first, the nearest exam's first: catchup.queue_order) and download the materials.
 * No AI is used here: notes, plans and chats stay on demand. Plugs into app.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, modal, modalOpen, closeModal, renderTop, fmtDur, A } = St;

  // unknown: the courses whose lectures that match no section you include this time (not remembered)
  S.catchup = { running: null, est: null, picked: null, scope: null, mats: true, unknown: new Set() };

  const speed = (est) => est.speed || (est.gpu ? 12 : 0.6);        // from catchup.py
  // From this much work a batch is one you leave alone (to bed, to class), and Windows sleeps when the lid closes,
  // whatever an app asks: the dialog says so. Under 2 hours you are usually still around when it ends, and from 1 hour
  // the dialog already says the PC may get loud (one line is enough for those). On the processor that is about 70
  // minutes of lectures; on a graphics card a whole term (about 24 hours of lectures).
  const OVERNIGHT_S = 2 * 3600;
  const mb = (n) => (n >= 1024 ? `${t.num(n / 1024, 1)} GB` : `${Math.max(1, Math.round(n))} MB`);    // 1.5 GB · 1,5 GB
  const lectures = (n) => t.n(n, "{n} lecture", "{n} lectures");
  const files = (n) => t.n(n, "{n} file", "{n} files");
  const plus = (c) => (S.catchup.unknown.has(c.course_id) ? c.unknown || 0 : 0);
  const plusAudio = (c) => (plus(c) ? c.unknown_audio_s || 0 : 0);
  // what the dialog says are lectures: class days (a lecture's parts together, as the course page counts them); the
  // recordings (parts) are what is queued and what the work is
  const days = (c) => (c.days != null ? c.days : c.lectures) + (plus(c) ? (c.unknown_days != null ? c.unknown_days : c.unknown) : 0);
  const unknownDays = (c) => (c.unknown_days != null ? c.unknown_days : c.unknown);
  const waitingDays = (c) => (c.waiting_days != null ? c.waiting_days : c.waiting);

  function totals() {
    const { est, picked } = S.catchup;
    const rows = est.courses.filter((c) => picked.has(c.course_id));
    const audio = rows.reduce((a, c) => a + c.audio_s + plusAudio(c), 0);
    return { rows, lectures: rows.reduce((a, c) => a + c.lectures + plus(c), 0), days: rows.reduce((a, c) => a + days(c), 0), audio,
      materials: rows.reduce((a, c) => a + c.materials, 0), work: audio / speed(est), audioMb: (audio / 60) * 0.75 };
  }

  // several sections publish here and yours isn't known: ask right here, with the sections found
  function askHTML(c) {
    return `<div class="sync-note">${I("users")}<div>${t.html("<b>{course}</b>: which section are you in? {lectures} wait for it.",
      { course: c.code, lectures: lectures(waitingDays(c)) })}
      <div class="rd-secs">${(c.sections || []).map((x) => `<button class="btn sm" data-act="cu-section" data-id="${esc(c.course_id)}" data-sec="${esc(x)}">${t.html("Section {tag}", { tag: x })}</button>`).join("")}</div></div></div>`;
  }

  // your section is known, but some lectures match no section (no tag, no weekday to go by): left out unless you say
  function unknownHTML(c) {
    const p = { course: esc(c.code), tag: esc(c.my_section || "") };
    return `<div class="sync-note">${I("alert")}<div>${t.n(unknownDays(c), "<b>{course}</b>: {n} lecture may not be Section {tag}’s, so it’s left out.",
      "<b>{course}</b>: {n} lectures may not be Section {tag}’s, so they’re left out.", p)}
      <label class="mini-toggle" style="display:flex;margin:6px 0 0"><input type="checkbox" class="switch sm" data-act="cu-unknown" data-id="${esc(c.course_id)}" ${S.catchup.unknown.has(c.course_id) ? "checked" : ""}>${t.n(unknownDays(c), "Transcribe it too ({audio})", "Transcribe them too ({audio})", { audio: fmtDur(c.unknown_audio_s) })}</label></div></div>`;
  }

  function rowHTML(c) {
    const what = c.needs_section && c.waiting ? `<span class="r" style="color:var(--amber)">${t("choose your section first ({lectures})", { lectures: lectures(waitingDays(c)) })}</span>`
      : c.lectures + plus(c) || c.materials ? `<span class="r">${c.lectures + plus(c) ? `${lectures(days(c))} · ${fmtDur(c.audio_s + plusAudio(c))}` : t("lectures done")}${c.materials ? ` · ${files(c.materials)}` : ""}</span>`
        : `<span class="r" style="color:var(--green)">${I("check", "xs")} ${t("up to date")}</span>`;
    return `<label class="sync-row"><input type="checkbox" class="check" data-act="cu-pick" data-id="${esc(c.course_id)}" ${S.catchup.picked.has(c.course_id) ? "checked" : ""}>
      <span class="t"><span class="code">${esc(c.code)}</span>${esc(St.findCourse(c.course_id) ? St.courseSub(St.findCourse(c.course_id)) : c.name)}</span>${what}</label>`;
  }

  function bodyHTML() {
    const { est, scope } = S.catchup;
    const one = scope !== "all";
    const tot = totals();
    const c0 = one ? est.courses[0] : null;
    const mats = S.catchup.mats;
    const big = tot.work > 3600 || tot.lectures > 8;
    // (5.3: the time as a range, as every Transcribe button says it: app.js txWorkSpan; 5.3.1: whole on its line,
    // never "4.5–14" with "h" alone on the next: txvoice.css .tx-keep)
    const work = (St.txWorkSpan && St.txWorkSpan(tot.work)) || fmtDur(tot.work);
    const sizes = { lectures: lectures(tot.days), audio: fmtDur(tot.audio), work: `<span class="tx-keep">${esc(work)}</span>`, size: mb(tot.audioMb) };
    const none = !one && !est.courses.length;    // no course yet (the first sync still runs, or it failed): sync first
    // what it assumed, in one line: which courses (Change opens the list), then what that means
    const known = c0 && St.findCourse && St.courseSub ? St.findCourse(c0.course_id) : null;
    const scopeLine = one ? `<span class="code">${esc(c0 ? c0.code : "")}</span> ${esc(known ? St.courseSub(known) : (c0 || {}).name || "")}`
      : none ? "" : `${tot.rows.length === est.courses.length ? (est.courses.length === 1 ? t("Your course") : t("All {n} courses", { n: est.courses.length })) : t("{n} of {all} courses", { n: tot.rows.length, all: est.courses.length })}
        <button class="link" data-act="cu-list" aria-expanded="${S.catchup.list ? "true" : "false"}">${t("Change")}</button>`;
    const summary = none ? t("No courses yet. Check for new first.")
      : !tot.lectures ? t("Every lecture of your sections is transcribed already.")
      : est.gpu ? t("<b>{lectures}</b> to transcribe: about <b>{work}</b> with your graphics card.", sizes)
        : t("<b>{lectures}</b> to transcribe: about <b>{work}</b> on the processor (slow).", sizes);
    const section = (one ? [c0] : est.courses).filter((c) => c && c.needs_section && c.waiting).map(askHTML).join("")
      + (one ? [c0] : tot.rows).filter((c) => c && c.unknown).map(unknownHTML).join("");
    const others = (one ? [c0] : tot.rows).reduce((a, c) => a + (c ? c.other_sections : 0), 0);
    const quiet = tot.lectures ? (big ? t("Your PC may get loud for a while.") : t("No AI is used.")) : "";
    const lid = tot.lectures && tot.work >= OVERNIGHT_S ? St.lidLine() : "";      // (Windows only: app.js lidLine)
    return `${scopeLine ? `<div class="rd-scope">${scopeLine}</div>` : ""}
      ${one || none || !S.catchup.list ? "" : `<div class="sync-pick">${est.courses.map(rowHTML).join("")}</div>`}
      <div class="rd-sum">${summary}</div>
      ${quiet ? `<p class="rd-quiet">${quiet}</p>` : ""}
      ${lid ? `<p class="rd-quiet rd-lid">${lid}</p>` : ""}
      ${section}
      ${none ? "" : `<details class="rd-more"><summary>${t("Options")}</summary>
        <label class="mini-toggle"><input type="checkbox" class="switch sm" data-act="cu-mats" ${mats ? "checked" : ""}>${tot.materials ? t("Also download materials ({files})", { files: files(tot.materials) }) : t("Also download materials (none missing)")}</label>
        ${tot.lectures ? `<p>${t("About {size} of audio is downloaded, then deleted.", sizes)}</p>` : ""}
        ${others ? `<p>${t("Lectures of other sections are skipped ({n}).", { n: others })}</p>` : ""}</details>`}
      <div class="actions"><button class="btn" data-act="modal-close">${t("Cancel")}</button>
        <button class="btn primary" data-act="cu-go" ${!one && !tot.rows.length && !none ? "disabled" : ""}>${I("zap", "sm")} ${none ? t("Check for new") : tot.lectures || (mats && tot.materials) ? t("Start") : t("Sync now")}</button></div>`;
  }
  function draw() {
    const box = document.querySelector("#cu-body");
    if (!box) return;
    const open = !!box.querySelector(".rd-more[open]");          // Options stays open when a switch in it changes
    box.innerHTML = bodyHTML();
    const more = open && box.querySelector(".rd-more");
    if (more) more.open = true;
  }

  async function dialog(courseId) {
    if (S.catchup.running) { toast(t("Already getting lectures ready."), "info"); return; }
    const one = !!courseId;
    S.catchup.list = false;
    modal(`<h2>${t("Get lectures ready")}</h2><div id="cu-body">${St.skeleton ? St.skeleton() : SPIN()}</div>`);
    const m0 = document.querySelector("#overlay .modal");
    if (m0) m0.classList.add("rd-ready");
    const still = modalOpen();
    const r = await call("catch_up_estimate", courseId || null);
    if (!still()) return;                                      // closed meanwhile
    if (!r.ok) { closeModal(); toast(r.error, "error"); return; }
    S.catchup.est = r;
    S.catchup.scope = courseId || "all";
    S.catchup.unknown = new Set();
    S.catchup.picked = new Set(r.courses.filter((c) => one || c.lectures || c.materials || !c.needs_section).map((c) => c.course_id));
    draw();
  }

  // the answer to "which section are you in?": remembered as the course's section, then the dialog recomputes
  async function chooseSection(cid, sec) {
    const ok = St.setSection ? await St.setSection(cid, sec)
      : await call("set_course_prefs", cid, { my_section: sec, show_mode: "mine" }).then((r) => { if (r.ok) St.setCourses(r.courses); else toast(r.error, "error"); return r.ok; });
    if (!ok || !document.querySelector("#cu-body")) return;
    const { scope } = S.catchup;
    const r = await call("catch_up_estimate", scope === "all" ? null : scope);
    if (!document.querySelector("#cu-body") || S.catchup.scope !== scope) return;
    if (!r.ok) { toast(r.error, "error"); return; }
    S.catchup.est = r;
    S.catchup.picked.add(cid);
    draw();
  }

  async function start() {
    const { est, picked, scope } = S.catchup;
    if (scope === "all" && !est.courses.length) { closeModal(); A.sync(); return; }    // no course yet: the plain sync brings them in
    const all = scope === "all" && picked.size === est.courses.length;
    const ids = scope === "all" ? (all ? null : [...picked]) : [scope];
    const include = [...S.catchup.unknown].filter((id) => (scope === "all" ? picked.has(id) : id === scope));
    closeModal();
    S.catchup.running = scope;
    renderTop();
    const r = await call("catch_up", ids, S.catchup.mats, include);
    if (!r.ok) { S.catchup.running = null; toast(r.error, "error"); renderTop(); return; }
    toast(t("Started: checking for new, then transcribing."), "info");
  }

  St.onEvents.catchup = (e) => {
    if (e.phase === "sync") return;
    S.catchup.running = null;
    renderTop();
    if (e.phase === "error") { toast(e.message || t("Couldn't get the lectures ready"), "error"); return; }
    const parts = [];
    const queued = e.days != null ? e.days : e.lectures;              // class days (their parts are what is queued)
    if (e.lectures) parts.push(t.n(queued, "{n} lecture queued (≈ {audio} of audio)", "{n} lectures queued (≈ {audio} of audio)", { audio: fmtDur(e.audio_s) }));
    if (e.materials) parts.push(t.n(e.materials, "{n} material downloading", "{n} materials downloading"));
    if (e.unknown) parts.push(t.n(e.unknown, "{n} not matched to your section, left out", "{n} not matched to your section, left out"));
    toast(parts.length ? parts.join(" · ") : t("Everything is synced and transcribed."), e.lectures || e.materials ? "success" : "info");
    (e.waiting || []).forEach((code) => toast(t("{course}: choose your section to transcribe its lectures.", { course: code }), "warning"));
  };

  // a chat's or study plan's weeks (transcribe_day with batch): what was left out for your section's sake
  St.sectionLeftOut = (code, left) => {
    if (left.needs_section) toast(t("{course}: choose your section to transcribe its lectures.", { course: code }), "warning");
    else if (left.unknown) toast(t.n(left.unknown, "{course}: {n} lecture of another section was left out.",
      "{course}: {n} lectures of other sections were left out.", { course: code }), "info");
  };

  Object.assign(A, {
    "full-sync": () => dialog(null),
    "course-sync": (el) => dialog(el.dataset.id),
    "cu-go": () => start(),
    "cu-pick": (el) => { const p = S.catchup.picked; if (el.checked) p.add(el.dataset.id); else p.delete(el.dataset.id); draw(); },
    "cu-mats": (el) => { S.catchup.mats = el.checked; draw(); },
    "cu-list": () => { S.catchup.list = !S.catchup.list; draw(); },
    "cu-section": (el) => chooseSection(el.dataset.id, el.dataset.sec),
    "cu-unknown": (el) => { const u = S.catchup.unknown; if (el.checked) u.add(el.dataset.id); else u.delete(el.dataset.id); draw(); },
  });

  // ------------------------------------------------------------------ browser preview (mock)
  St.mocks.catch_up_estimate = (cid) => {
    const courses = S.courses.filter((c) => !cid || c.id === cid).map((c, i) => {
      const left = Math.max(0, (c.counts.total || 0) - (c.counts.done || 0));
      return { course_id: c.id, code: c.code, name: c.display_name, lectures: left, days: Math.ceil(left / 3), audio_s: left * 2900, materials: i % 2 ? 0 : 4,
        other_sections: i === 0 ? 3 : 0, needs_section: false, waiting: 0, sections: i === 0 ? ["1", "2", "3"] : [],
        my_section: i === 0 ? "3" : null, unknown: i === 0 ? 1 : 0, unknown_audio_s: i === 0 ? 6800 : 0 };
    });
    const audio = courses.reduce((a, c) => a + c.audio_s, 0);
    return { ok: true, courses, lectures: courses.reduce((a, c) => a + c.lectures, 0), audio_s: audio,
      materials: courses.reduce((a, c) => a + c.materials, 0), work_s: audio / 12, speed: 12, gpu: true, audio_mb: (audio / 60) * 0.75, needs_section: [],
      unknown: courses.reduce((a, c) => a + c.unknown, 0) };
  };
  St.mocks.catch_up = () => {
    setTimeout(() => window.__lsEvent({ type: "catchup", phase: "done", scope: "all", lectures: 3, materials: 4, audio_s: 8700, waiting: [], unknown: 0 }), 700);
    return { ok: true };
  };
})();
