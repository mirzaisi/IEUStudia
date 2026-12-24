/* IEUStudia — doing things from the chat: buttons for what the AI suggests (```ieustudia {json}``` blocks at the end of
 * an answer) and "/" commands typed in the composer. Only what the student clearly
 * asked the chat to make starts by itself; every other action opens the usual dialog or asks first. Plugs into app.js
 * through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, toast, go, A } = St;
  const $ = (s, el = document) => el.querySelector(s);
  const SPIN = () => (St.SPIN ? St.SPIN() : "");

  const ICON = { video_plan: "youtube", prep_pack: "cap", make: "plus", get_ready: "list-checks", exam_weeks: "layers", transcribe: "wave", download_files: "download",
    study_notes: "ai", open_lecture: "file-text", weekly_digest: "calendar", calendar: "calendar", sync_course: "zap", search: "search" };
  const found = {};                     // "seq:i" -> { a: action, saves: pressing it may save its exam's weeks }
  const chatCourse = () => (S.chat.draft || S.chat.data || {}).course_id || "";
  const course = (cid) => St.findCourse(cid) || {};
  const nums = (w) => [...new Set((Array.isArray(w) ? w : []).map(Number).filter((n) => n > 0 && n <= 30))].sort((a, b) => a - b);
  function weeksText(w) {               // [3, 9, 10] → "weeks 3, 9, 10", [1..7] → "weeks 1–7"
    const list = nums(w), runs = [];
    if (list.length < 2) return list.length ? t("week {n}", { n: list[0] }) : "";
    list.forEach((n) => { const r = runs[runs.length - 1]; if (r && n === r[r.length - 1] + 1) r.push(n); else runs.push([n]); });
    return t("weeks {weeks}", { weeks: runs.map((r) => (r.length > 2 ? `${r[0]}–${r[r.length - 1]}` : r.join(", "))).join(", ") });
  }
  // "the next quiz": no exam by its name, so the next one
  const focusOf = (a) => { const f = String(a.focus || "").trim(); return /^(the\s+)?(next|upcoming)?\s*(quiz|exam|test|assessment|s[ıi]nav)$/i.test(f) ? "" : f; };
  const dayGiven = (a) => (/^\d{4}-\d{2}-\d{2}$/.test(a.date || "") ? a.date : "");
  const dayOf = (cid, date) => ((course(cid).days || []).find((d) => d.date === date && d.mine !== false) || (course(cid).days || []).find((d) => d.date === date) || {}).day_key;
  // a video button's topics (2-4 short names the chat wrote to be searched on YouTube); older answers have none
  const chatTopics = (a) => (Array.isArray(a.topics) ? a.topics : []).map((x) => String(x || "").trim()).filter(Boolean).slice(0, 4);
  // a "make" card's kind, as the Make window names it (an older word for one is taken too)
  const MAKES = () => ({ videos: t("Videos"), guide: t("Study guide"), sheet: t("Cheatsheet"), quiz: t("Quiz"), cards: t("Cards") });
  const makeKind = (a) => ({ pack: "guide", prep: "guide", review: "guide", cheatsheet: "sheet", flashcards: "cards", video: "videos" })[a.kind] || a.kind;

  function describe(a, cid) {   // [title, what, button] of an action card
    const code = course(cid).code || t("this course");
    const w = weeksText(a.weeks);
    const focus = a.focus ? t("for {focus}", { focus: a.focus }) : "";
    const topics = chatTopics(a);       // the chat named them: Quick videos for them (quickvideos.js), the full plan a click on
    return ({
      video_plan: a.quick && topics.length && St.qv ? [t("YouTube videos"), [code, topics.join(" · ")].filter(Boolean).join(" · "), t("Quick videos")]
        : [t("Videos"), [code, w, focus].filter(Boolean).join(" · "), t("Set it up…")],
      prep_pack: [t("Study guide"), [code, w, focus].filter(Boolean).join(" · "), t("Set it up…")],
      // (the Make window, create.js, filled: "Cheatsheet · Quiz 3 · weeks 3, 9, 10 · Make")
      make: St.make ? [MAKES()[makeKind(a)] || t("Make"), [a.focus, w].filter(Boolean).join(" · ") || code, t("Make")] : null,
      exam_weeks: focusOf(a) && w ? [t("{name} covers {weeks}", { name: a.focus, weeks: w }), t("Every tool then uses these weeks."), t("Save to exam plan")] : null,
      get_ready: [a.focus || t("The next quiz or exam"), code, t("Open")],
      transcribe: [t("Transcribe lectures"), `${code} · ${a.date || w || t("missing lectures")}`, t("Transcribe…")],
      download_files: [t("Download files"), `${code} · ${w || t("all weeks")}`, t("Download…")],
      study_notes: [t("Study notes"), `${code} · ${a.date || ""}`, t("Open")],
      open_lecture: [t("Open the lecture"), `${code} · ${a.at ? t("{date} at {time}", { date: a.date || "", time: a.at }) : a.date || ""}`, t("Open")],
      weekly_digest: [t("Weekly digest"), t("What happened this week and what is coming"), t("Open")],
      calendar: [t("Add to calendar"), t("The announced quizzes and exams as a calendar file"), t("Save")],
      sync_course: [t("Sync this course"), t("{course}: check IEULearn, transcribe and download what is missing", { course: code }), t("Review…")],
      search: [t("Search"), a.query || "", t("Search")],
    })[a.action];
  }

  // ---------------------------------------------------------------- "/quiz": a quiz from the chat (chatquiz.py)
  // The answer to "/quiz" (or to "Quiz me on this") is a sentence and the quiz's JSON block: while it is written, the
  // sentence and a "Writing your quiz" card (never the half-written block); once it is done and saved, a card to play
  // it. A quiz that could not be read leaves the answer as it was written, with a line that says so.
  const canQuiz = () => { const ai = S.system.ai || {}; return !!ai.available && ai.can_plans !== false; };
  const messages = () => ((S.chat && S.chat.data) || {}).messages || [];
  function quizTurn(seq) {            // the answer to a "/quiz": what was asked ("/quiz 5 Thevenin"), else ""
    const all = messages(), i = all.findIndex((x) => x.seq === seq), q = i > 0 ? all[i - 1] : null;
    return q && q.role === "user" && /^\s*\/quiz\b/i.test(q.text || "") ? q.text.trim() : "";
  }
  // a quiz stopped or unread under the last answer: the same "/quiz" again in one click (else typed again)
  function quizAgain(asked, m, said, hint) {
    const all = messages(), last = all.length && all[all.length - 1].seq === (m || {}).seq;
    const btn = last && canQuiz() ? `<div style="margin-top:8px"><button class="btn sm" data-act="chat-suggest" data-text="${esc(asked)}">${I("retry", "sm")} ${t("Try again")}</button></div>` : "";
    return `<div class="note-sm">${I("info", "sm")}<span>${esc(btn ? said : hint)}${btn}</span></div>`;
  }
  function quizCard(text, m, streaming, asked) {
    const u = (m && m.usage) || {}, made = u.quiz, cut = text.indexOf("```");
    // the sentence before the quiz (its first paragraph: never a question or its answer, however the AI wrote it)
    const intro = (cut >= 0 ? text.slice(0, cut) : text.replace(/[{[][\s\S]*$/, "")).trim().split(/\n\s*\n/)[0].trim();
    if (streaming) {
      return { text: intro, html: `<div class="act-cards"><div class="act-card qz-chat">${St.SPIN ? St.SPIN() : ""}<div class="grow"><b>${esc(t("Writing your quiz…"))}</b><div class="d">${esc(t("You can play it here when it's done. It's saved to My study too."))}</div></div></div></div>` };
    }
    // (noCopy: its text is the quiz's JSON, whole or cut, nothing to copy; an unread one keeps its Copy)
    if (made) {
      return { noCopy: true, text: intro, html: `<div class="act-cards"><div class="act-card qz-chat"><span class="act-ico">${I("list-checks", "sm")}</span><div class="grow"><b>${esc(made.title || t("Practice quiz"))}</b>
        <div class="d">${esc(t.n(made.questions, "{n} question", "{n} questions"))} · ${esc(t("saved to My study"))}</div></div>
        <button class="btn primary sm" data-act="qz-play" data-id="${esc(made.id)}">${I("play", "sm")} ${t("Play quiz")}</button></div></div>` };
    }
    // (stopSaid: its line says it was stopped, so the answer's foot shows no "Stopped" under it: one signal, app.js)
    if (m && m.status === "stopped") return { noCopy: true, stopSaid: true, text: intro, html: quizAgain(asked, m, t("Stopped before the quiz was finished."), t("Stopped before the quiz was finished. Type /quiz to try again.")) };
    return { text, html: u.quiz_error ? quizAgain(asked, m, t("The quiz in this answer could not be read, so it wasn't saved."), t("The quiz in this answer could not be read, so it wasn't saved. Type /quiz to try again.")) : "" };
  }
  // "Quiz me on this" under the last answer: a quiz on what the chat just covered (a "/quiz" sent as a question)
  function quizBtn(seq, m, streaming) {
    const all = messages(), last = all[all.length - 1];
    // (a chat of no course: a quiz is saved to a course, r4-chat)
    if (streaming || !m || m.status !== "done" || !last || last.seq !== seq || !canQuiz() || !chatCourse()) return "";
    return `<button class="btn ghost sm" data-act="chat-quiz" title="${esc(t("A few practice questions on this answer, scored and saved to My study"))}">${I("list-checks", "sm")} ${t("Quiz me on this")}</button>`;
  }
  const quizChip = (seq, m, streaming) => { const b = quizBtn(seq, m, streaming); return b ? `<div class="qz-chip-row">${b}</div>` : ""; };

  // ---------------------------------------------------------------- what the app looked up for an answer (w-chat)
  // The AI asked the app to find a video (chat.py's find_video): the videos it found and checked, under the answer,
  // each with Watch (opens YouTube where it starts talking about the topic)
  // (v501-more) the course's lookups (chat.py's lookups.py): one quiet line each, what was looked up and how much was
  // found; a page it read, a chip that opens it there
  const LOOKED = { search: "search", files: "folder-open", read_page: "file-text", exam: "calendar", mistakes: "list-checks", taught: "presentation" };
  function lookedHTML(x) {
    const n = x.found || 0, q = x.query || "", wk = x.week;
    let said;
    if (x.error) said = t("Couldn't look it up just now.");
    else if (x.action === "search") said = n ? t.n(n, "Searched the course for “{q}”: {n} passage", "Searched the course for “{q}”: {n} passages", { q }) : t("Searched the course for “{q}”: nothing found", { q });
    else if (x.action === "files") said = wk ? t("Listed the files of week {week}", { week: wk }) : t("Listed the course's files");
    else if (x.action === "read_page") said = n ? t("Read from the course files:") : t("Looked for “{name}” in the course files", { name: x.file || "" });
    else if (x.action === "exam") said = n ? t("Looked up {name}: when it is, what it covers, what was said about it", { name: x.name || "" }) : t("Looked up the quizzes and exams");
    else if (x.action === "mistakes") said = n ? t.n(n, "Looked at your practice quizzes: {n} question still missed", "Looked at your practice quizzes: {n} questions still missed") : t("Looked at your practice quizzes");
    else if (x.action === "taught") said = t("Looked up what week {week} taught", { week: wk || "?" });
    else return "";
    const page = x.action === "read_page" && n && x.file ? ` <button class="cite file" data-act="cite-file" data-name="${esc(x.file)}" data-page="${+x.page || 1}" title="${esc(t("Open {name} at page {page}", { name: x.file, page: +x.page || 1 }))}">${I("file-text", "xs")}${esc(x.file)} · ${x.to && x.to > x.page ? `pp.${+x.page}–${+x.to}` : `p.${+x.page || 1}`}</button>` : "";
    return `<div class="act-tool dim sm">${I(LOOKED[x.action] || "search", "xs")} ${esc(said)}${page}</div>`;
  }
  function toolsHTML(m, streaming) {
    const all = (((m && m.usage) || {}).tools || []).filter((x) => x && x.action);
    const list = all.filter((x) => x.action === "find_video");
    const mem = St.memoryLineHTML ? St.memoryLineHTML(m, streaming) : "";     // a note it kept (memory.js)
    if (streaming || !all.length) return mem;
    return mem + all.filter((x) => x.action !== "find_video").map(lookedHTML).join("") + list.map((x) => {
      const vids = (x.videos || []).filter((v) => v && v.url).map((v) => `<div class="act-card"><span class="act-ico">${I("youtube", "sm")}</span><div class="grow"><b>${esc(v.title || "")}</b>
        <div class="d">${esc([v.channel, v.duration_s ? t("{n} min", { n: Math.max(1, Math.round(v.duration_s / 60)) }) : ""].filter(Boolean).join(" · "))}</div></div>
        <button class="btn sm" data-act="url" data-url="${esc(v.url)}">${I("play", "sm")} ${esc(t("Watch"))}</button></div>`).join("");
      const said = x.error ? t("YouTube couldn't be searched just now.") : t.n(x.inspected || 0, "Searched YouTube for “{topic}” and checked {n} video", "Searched YouTube for “{topic}” and checked {n} videos", { topic: x.topic || "" });
      return `<div class="act-tool dim sm">${I("search", "xs")} ${esc(said)}</div>` + (vids ? `<div class="act-cards">${vids}</div>` : "");
    }).join("");
  }

  // ---------------------------------------------------------------- AI-suggested actions in answers
  // An answer ends with blocks: a clear request's one block with "now": true, started at once and shown as one line
  // (what it used, its progress, Change, Stop, Open); else up to three suggestions, quiet buttons in one row with
  // "Quiz me on this" (what makes something) or small cards (the rest). Nothing runs until pressed but the "now" one.
  const MAKERS = ["video_plan", "prep_pack", "make"];
  const NOW = new Set(MAKERS);
  // a suggestion button's words: "Video plan for Quiz 3", "Cheatsheet"
  function sugLabel(a) {
    const what = a.action === "video_plan" ? (a.quick ? t("Quick videos") : t("Videos")) : a.action === "prep_pack" ? t("Study guide") : MAKES()[makeKind(a)] || t("Make");
    const f = focusOf(a), tr = t.lang && t.lang() === "tr";
    // ("Quiz 3 için video planı": the name in the middle of a Turkish sentence starts small)
    return f ? t("{what} for {focus}", { what: tr ? what.charAt(0).toLocaleLowerCase("tr") + what.slice(1) : what, focus: f }) : what;
  }
  // m: the message (its usage says whether its "/quiz" was saved, and what its "now" block started)
  St.actionCards = (text, seq, streaming, m) => {
    // (a quiz stopped before its first sentence keeps no text, its half-written questions left out: its own line
    // still says so, unless it stopped while the slides were read, which says that)
    const cut = m && m.status === "stopped" && !((m.usage || {}).read || {}).stopped;
    const asked = text || cut ? quizTurn(seq) : "";
    if (asked) return quizCard(text || "", m, streaming, asked);
    if (!text || !text.includes("```ieustudia")) return { text, html: text ? toolsHTML(m, streaming) + quizChip(seq, m, streaming) : "" };
    const blocks = [];
    const clean = text.replace(/```ieustudia\s*([\s\S]*?)(```|$)/g, (_, body) => {
      if (streaming) return "";
      try {
        const a = JSON.parse(body.trim());
        if (a && typeof a === "object" && !Array.isArray(a)) blocks.push(a);
      } catch (e) { /* not an action */ }
      return "";
    });
    const u = (m && m.usage) || {}, cid = chatCourse(), all = !!u.all_weeks;
    const cards = [], chips = [], quiz = quizBtn(seq, m, streaming), asks = [];
    const room = quiz ? 2 : 3;                // (2-3 next steps in all, "Quiz me on this" one of them)
    let line = "", n = 0;
    blocks.forEach((b, bi) => {
      // a question the AI asks with options (r4-chat): its card, first; never a next step of its own
      if (b.action === "ask") { const qs = askOf(b); if (qs.length) asks.push(askHTML(seq, bi, qs, m)); return; }
      // (an answer from before "now": a video button with topics was Quick videos)
      const a = !u.acts && b.action === "video_plan" && chatTopics(b).length ? { ...b, quick: true } : b;
      if (!describe(a, cid)) return;
      const key = `${seq}:${n++}`;
      // (an answer from before 5.0 named the weeks to make the plan for, not all the exam covers: it only opens)
      found[key] = { a, saves: all || a.action === "exam_weeks" };
      const rec = ((u.started || {})[bi]) || null;
      // (a finished answer's: its line, also when it never started, which says so)
      if (!line && isNow(a) && (live(rec) || starting[nowKey(seq, bi)] || (m && m.status === "done"))) { line = nowHTML(seq, bi, a, rec, cid); return; }
      if (chips.length + cards.length >= room) return;
      const [title, d, label] = describe(a, cid);
      const sv = a.action === "exam_weeks" ? savedWeeks(cid, a) : null;
      if (sv && sv.saved) { cards.push(weeksSavedHTML(title, sv.exam, cid)); return; }
      if (MAKERS.includes(a.action)) {
        chips.push(`<button class="btn sm act-sug" data-act="chat-action" data-key="${key}" title="${esc(d)}">${I(ICON[a.action] || "zap", "sm")} ${esc(sugLabel(a))}</button>`);
        return;
      }
      cards.push(`<div class="act-card"><span class="act-ico">${I(ICON[a.action] || "zap", "sm")}</span><div class="grow"><b>${esc(title)}</b><div class="d">${esc(d)}</div></div>
        <button class="btn sm" data-act="chat-action" data-key="${key}">${esc(label)}</button></div>`);
    });
    // (an answer that only started something, its line and a sentence or two at most: nothing to be quizzed on; one
    // that also explains keeps it)
    // (a question card asked: "Quiz me on this" waits for the answer)
    const ask = asks.length || (line && !chips.length && !cards.length && clean.trim().length < 200) ? "" : quiz;
    const row = chips.length || ask ? `<div class="act-sugs">${chips.join("")}${ask}</div>` : "";
    const html = toolsHTML(m, streaming) + asks.join("") + (line ? `<div class="act-cards">${line}</div>` : "") + (cards.length ? `<div class="act-cards">${cards.join("")}</div>` : "") + row;
    return { text: clean.trim(), html };
  };

  // ---------------------------------------------------------------- a question with options (r4-chat)
  // The AI asks with ```ieustudia {"action": "ask", "questions": [{"q", "options": [2-4], "multi"}]}``` (1 to 3
  // questions) when a real choice blocks a good answer (chat.py's ASK_LINE). The card shows one question at a time
  // with its options and Other (their own words), Back and Next; the last one's Send posts the picks as the student's
  // next message, in words. Picks are kept with the answer as that message goes (chat_send's answer, once): an
  // answered card shows them, and a card the chat went past without an answer shows its questions only.
  const ASKED = {};                     // "chat:seq:block" -> { i: the question shown, picks: [[...]], other: [""], sending }
  // (w-chat: also as an AI writes it otherwise, as chat.py's ask_questions takes it: one question at the top, "question"
  // or "text" for "q", "choices" for "options", options as {"label"} objects)
  const REC = /\s*\((?:recommended|önerilen|tavsiye edilen)\)\s*$/i;
  function askOf(b) {
    const raw = Array.isArray(b.questions) ? b.questions : ["q", "question", "options", "choices"].some((k) => k in b) ? [b] : [];
    return raw.slice(0, 3).map((q) => {
      const opts = q && Array.isArray(q.options) ? q.options : q && Array.isArray(q.choices) ? q.choices : [];
      const names = opts.map((o) => String((o && typeof o === "object" ? o.label || o.text || o.value : o) || "").trim().slice(0, 120)).filter(Boolean).slice(0, 4);
      // the option the AI recommends (it puts it first, marked): a badge on it, its words without the mark
      return { q: String((q && (q.q || q.question || q.text)) || "").trim().slice(0, 200), options: names.map((o) => o.replace(REC, "") || o),
        rec: names.findIndex((o) => REC.test(o)), multi: !!(q && q.multi) };
    }).filter((q) => q.q && q.options.length >= 2);
  }
  const askKey = (seq, bi) => `${(S.chat.data || {}).id || ""}:${seq}:${bi}`;
  const askAt = {};                     // "chat:seq:block" -> { chat, seq, bi, qs }
  function askState(key, qs) { return ASKED[key] || (ASKED[key] = { i: 0, picks: qs.map(() => []), other: qs.map(() => "") }); }
  const OTHER = "\u0000other";
  const answerOf = (st, i) => st.picks[i].map((p) => (p === OTHER ? st.other[i].trim() : p)).filter(Boolean);
  function askHTML(seq, bi, qs, m) {
    const key = askKey(seq, bi), u = (m && m.usage) || {}, done = (u.answered || {})[bi];
    askAt[key] = { chat: (S.chat.data || {}).id || "", seq, bi, qs };
    if (done) {                         // answered: what was picked, nothing to press
      return `<div class="qa-card done" data-qa="${esc(key)}"><div class="qa-done">${qs.map((q, i) => `<div class="qa-row">${I("check", "sm")}<span><small>${esc(q.q)}</small><b>${esc((done[i] || []).join(", ") || "–")}</b></span></div>`).join("")}</div></div>`;
    }
    const all = messages(), last = all.length && all[all.length - 1].seq === seq;
    if (!last || (m && m.status !== "done")) {          // the chat went on: its questions, quietly
      return `<div class="qa-card past" data-qa="${esc(key)}">${qs.map((q) => `<div class="qa-row">${I("info", "sm")}<span><small>${esc(q.q)}</small>${esc(q.options.join(" · "))}</span></div>`).join("")}</div>`;
    }
    const st = askState(key, qs), i = Math.min(st.i, qs.length - 1), q = qs[i], picked = st.picks[i], end = i === qs.length - 1;
    const ready = (k) => answerOf(st, k).length > 0, ok = qs.every((x, k) => ready(k));
    // (one choice: radios; several: checkboxes, for a screen reader)
    const opt = (v, label, o) => `<button type="button" class="qa-opt${picked.includes(v) ? " on" : ""}" data-act="qa-pick" data-key="${esc(key)}" data-o="${o}" role="${q.multi ? "checkbox" : "radio"}" aria-checked="${picked.includes(v)}">${q.multi ? `<span class="qa-box" aria-hidden="true">${picked.includes(v) ? I("check", "xs") : ""}</span>` : ""}<span>${esc(label)}</span>${o === q.rec ? `<span class="qa-rec" data-label="${esc(t("Recommended"))}"></span>` : ""}</button>`;   // (drawn by CSS: the option's words stay its own)
    const other = picked.includes(OTHER) ? `<input class="input sm qa-other" data-act="qa-other" data-key="${esc(key)}" value="${esc(st.other[i])}" placeholder="${esc(t("Your answer"))}" aria-label="${esc(t("Your answer"))}" maxlength="300">` : "";
    const steps = qs.length > 1 ? `<span class="qa-step">${esc(t("{n} of {total}", { n: i + 1, total: qs.length }))}</span>` : "";
    const back = i > 0 ? `<button type="button" class="btn ghost sm" data-act="qa-back" data-key="${esc(key)}">${I("chevron-left", "sm")} ${esc(t("Back"))}</button>` : "";
    const next = end ? `<button type="button" class="btn primary sm" data-act="qa-send" data-key="${esc(key)}" ${ok && !st.sending ? "" : "disabled"}>${st.sending ? SPIN() : I("arrow-right", "sm")} ${esc(t("Send"))}</button>`
      : `<button type="button" class="btn sm" data-act="qa-next" data-key="${esc(key)}" ${ready(i) ? "" : "disabled"}>${esc(t("Next question"))} ${I("chevron-right", "sm")}</button>`;
    return `<div class="qa-card" data-qa="${esc(key)}" role="group" aria-label="${esc(q.q)}"><div class="qa-top"><b class="qa-q">${esc(q.q)}</b>${steps}</div>
      ${q.multi ? `<small class="qa-sub">${esc(t("Pick one or more"))}</small>` : ""}<div class="qa-opts" role="${q.multi ? "group" : "radiogroup"}" aria-label="${esc(q.q)}">${q.options.map((o, k) => opt(o, o, k)).join("")}${opt(OTHER, t("Other"), "other")}${other}</div>
      <div class="qa-foot">${back}<span class="grow"></span>${next}</div></div>`;
  }
  // drawn again (its message is): the keyboard stays where it was, on ``focus`` ("same": the option of that number,
  // "first": the shown question's first option, "send": Send or Next), when it was in the card or lost by the redraw
  const cardOf = (key) => $(`[data-qa="${CSS.escape(key)}"]`);
  function redrawAsk(key, focus, o) {
    const a = askAt[key]; if (!a) return;
    const was = cardOf(key), act = document.activeElement;
    const had = !!(was && act && (was.contains(act) || act === document.body));
    redrawAt(a.chat, a.seq);
    const box = cardOf(key);
    if (!focus || !had || !box) return;
    const el = (focus === "same" && $(`.qa-opt[data-o="${o}"]`, box)) || (focus === "send" && $("[data-act='qa-send'], [data-act='qa-next']", box))
      || $(".qa-opt", box) || $("button", box);
    if (el) el.focus({ preventScroll: true });
  }
  // the picks in words: one question, its answer; several, each question with its answer on a line
  function askText(qs, st) {
    if (qs.length === 1) return answerOf(st, 0).join(", ");
    return qs.map((q, i) => `${q.q} ${answerOf(st, i).join(", ")}`).join("\n");
  }
  async function askSend(key) {
    const a = askAt[key], st = ASKED[key]; if (!a || !st || st.sending) return;
    const c = S.chat.data;
    if (!c || c.id !== a.chat) return;
    if (c.running) { toast(t("{ai} is still answering. Wait for it, or press Stop.", { ai: St.aiName() }), "info"); return; }
    st.sending = true; redrawAsk(key, "send");
    // sent as their next question (app.js sendChat), the picks with it: kept only when it goes (chat.py's send), so a
    // send that stops (files still coming, Read everything closed, no AI) leaves the card to send again
    const picks = a.qs.map((q, i) => answerOf(st, i));
    const r = St.sendChat ? await St.sendChat(askText(a.qs, st), { answer: { seq: a.seq, i: a.bi, picks } }) : null;
    st.sending = false;
    if (!r || !r.ok) redrawAsk(key, "send");
  }
  Object.assign(A, {
    "qa-pick": (el) => {
      const a = askAt[el.dataset.key]; if (!a) return;
      const st = askState(el.dataset.key, a.qs), i = Math.min(st.i, a.qs.length - 1), q = a.qs[i];
      const v = el.dataset.o === "other" ? OTHER : q.options[+el.dataset.o];
      if (q.multi) st.picks[i] = st.picks[i].includes(v) ? st.picks[i].filter((x) => x !== v) : [...st.picks[i], v];
      else st.picks[i] = [v];
      const k = el.dataset.key, o = el.dataset.o, other = v === OTHER && st.picks[i].includes(OTHER), last = i === a.qs.length - 1;
      // the keyboard: on Other's words, on Send after the last question's one pick, else on the option pressed
      redrawAsk(k, other ? "" : !q.multi && last ? "send" : "same", o);
      if (other) { const box = cardOf(k), inp = box && $(".qa-other", box); if (inp) inp.focus(); return; }
      // one pick that isn't the last question's: on to the next one (fewer clicks), the keyboard on its first option
      if (!q.multi && !last) setTimeout(() => { if (st.i === i) { st.i = i + 1; redrawAsk(k, "first"); } }, 160);
    },
    "qa-next": (el) => { const a = askAt[el.dataset.key], st = a && ASKED[el.dataset.key]; if (!st) return; st.i = Math.min(a.qs.length - 1, st.i + 1); redrawAsk(el.dataset.key, "first"); },
    "qa-back": (el) => { const st = ASKED[el.dataset.key]; if (!st) return; st.i = Math.max(0, st.i - 1); redrawAsk(el.dataset.key, "first"); },
    "qa-send": (el) => askSend(el.dataset.key),
  });
  // Other's words: kept as typed (the card isn't drawn again for each key: only its buttons follow)
  St.inputs["qa-other"] = (el) => {
    const a = askAt[el.dataset.key], st = a && ASKED[el.dataset.key]; if (!st) return;
    st.other[Math.min(st.i, a.qs.length - 1)] = el.value;
    const box = el.closest(".qa-card"), ok = a.qs.every((q, k) => answerOf(st, k).length > 0);
    const send = box && $("[data-act='qa-send']", box), next = box && $("[data-act='qa-next']", box);
    if (send) send.disabled = !ok;
    if (next) next.disabled = !answerOf(st, st.i).length;
  };
  document.addEventListener("keydown", (e) => {          // Enter in Other: Next, or Send on the last question
    if (!e.target || !e.target.classList || !e.target.classList.contains("qa-other") || e.key !== "Enter" || e.isComposing) return;
    const box = e.target.closest(".qa-card"), b = box && ($("[data-act='qa-send']:not([disabled])", box) || $("[data-act='qa-next']:not([disabled])", box));
    e.preventDefault(); e.stopPropagation();
    if (b) b.click();
  }, true);

  // ---------------------------------------------------------------- a clear request, started at once
  // "Make a video plan for this": the answer's one block with "now": true starts when that answer arrives finished
  // (app.js's chat event), never on a redraw, a reload, in an old chat, after a model switch or in a stopped or failed
  // answer. chat_act first claims it in the saved answer (the app says no a second time), then keeps there what was
  // started: { state: "started", id, values } (or "needs" AI, or "failed"), so its line shows it whenever it is drawn.
  const isNow = (a) => !!a && a.now === true && NOW.has(a.action) && !a.quick;
  const live = (rec) => !!rec && rec.state !== "starting";            // ("starting" left behind: never started)
  const nowKey = (seq, bi) => `${(S.chat.data || {}).id || ""}:${seq}:${bi}`;
  const starting = {};                  // "chat:seq:block" while it starts
  const halted = {};                    // "chat:seq:block" -> "stop" | "changed", pressed while it started
  const changedTo = {};                 // "chat:seq:block" -> the record Change made while it started
  const jobState = {};                  // job id -> { status, progress, message } as last heard
  const nowAt = {};                     // "chat:seq:block" -> { chat, seq, bi, a, cid }: for Change, Stop
  const NAMES = () => ({ videos: t("Videos"), quick: t("Quick videos"), guide: t("Study guide"), sheet: t("Cheatsheet"), quiz: t("Quiz"), cards: t("Cards") });
  const timeText = (m) => (m <= 90 ? t("{n} min", { n: m }) : t("{h} h", { h: t.num ? t.num(m / 60, Number.isInteger(m / 60) ? 0 : 1) : m / 60 }));
  // the Make window's values a block asks for: { kind, len, focus, weeks, topics, hard, minutes, count }
  function wanted(a, cid) {
    const kind = a.action === "video_plan" ? "videos" : a.action === "prep_pack" ? "guide" : makeKind(a);
    const len = a.action === "prep_pack" ? "short" : a.kind === "pack" || a.length === "full" ? "full" : a.kind === "prep" || a.length === "short" ? "short" : "";
    return { cid, kind, len, focus: focusOf(a), weeks: nums(a.weeks), day: dayGiven(a), topics: chatTopics(a).join(", "),
      hard: String(a.hard || "").trim().slice(0, 300), minutes: +a.minutes > 0 ? +a.minutes : 0, count: +a.questions > 0 ? +a.questions : 0,
      ...(kind === "videos" && a.own === true ? { own: true } : {}) };     // ("from my lectures": parts of them too, this plan only)
  }
  // "Video plan · Quiz 3 · weeks 3, 9, 10 · up to 60 min"
  function nowSummary(v) {
    const extra = v.kind === "videos" && v.minutes ? t("up to {time}", { time: timeText(v.minutes) })
      : v.kind === "quiz" && v.count ? t.n(v.count, "{n} question", "{n} questions") : v.kind === "guide" && v.len === "full" ? t("Full") : "";
    const w = weeksText(v.weeks);
    return [NAMES()[v.kind] || t("Make"), v.focus, w && v.guessed ? `${w} ${t("(our guess)")}` : w, extra].filter(Boolean).join(" · ");
  }
  const busy = (s) => ["new", "queued", "running"].includes(s);
  function nowHTML(seq, bi, a, rec, cid) {
    const key = nowKey(seq, bi), v = (rec && rec.values) || wanted(a, cid);
    nowAt[key] = { chat: (S.chat.data || {}).id || "", seq, bi, a, cid };
    const btn = (act, ic, label, extra = "") => `<button class="btn sm" data-act="${act}" data-key="${esc(key)}"${extra}>${I(ic, "sm")} ${esc(label)}</button>`;
    const change = btn("now-change", "pencil", t("Change")), makeIt = btn("now-make", "play", t("Make it"));
    const ai = S.system.ai || {}, canNow = !!ai.available && ai.can_plans !== false;
    let d = "", btns = "", ico = ICON[a.action] || "zap", state = "busy";
    if (halted[key] === "stop") { state = "stopped"; d = esc(t("Stopped")); }
    else if (starting[key] && !halted[key]) { d = `${SPIN()} ${esc(t("Starting…"))}`; btns = change + btn("now-stop", "stop", t("Stop")); }
    // (never started: the answer came while the app was closed, or after a reload; or left half-started)
    else if (!rec || rec.state === "starting") { state = "idle"; d = esc(t("Not started")); btns = makeIt + change; }
    else if (rec.state === "needs" && canNow) { state = "idle"; d = esc(t("Not started")); btns = makeIt + change; }   // (AI set up since)
    else if (rec.state === "needs") {
      state = "need";
      d = esc(rec.need === "big" ? t("This needs ChatGPT or Claude, not the offline model.") : t("Set up ChatGPT or Claude to make this."));
      btns = `<button class="btn sm" data-act="setup-ai">${I("ai", "sm")} ${esc(t("Set up AI"))}</button>` + change;
    } else if (rec.state === "stopped") { state = "stopped"; d = esc(t("Stopped")); btns = change; }
    else if (rec.state === "failed") { state = "failed"; d = esc(rec.error || t("It didn't start.")); btns = change; }
    else {
      const j = jobState[rec.id] || known(rec.id);
      if (!j) { d = `${SPIN()} ${esc(t("Being made…"))}`; fetchJob(rec.id); btns = change + btn("now-stop", "stop", t("Stop")); }
      else if (busy(j.status)) {
        d = `${SPIN()} ${esc(j.message || t("Being made…"))}${j.progress > 0 && j.progress < 1 ? ` · ${Math.round(j.progress * 100)}%` : ""}`;
        btns = change + btn("now-stop", "stop", t("Stop"));
      } else if (j.status === "done") {
        state = "done"; ico = "check";
        d = esc(t("Ready"));
        const real = v.real || (v.kind === "guide" ? (v.len === "full" ? "pack" : "prep") : v.kind);
        const open = real === "quiz" ? `data-act="qz-play" data-id="${esc(rec.id)}"` : real === "cards" ? `data-act="pr-open" data-cid="${esc(v.cid || cid)}"` : `data-act="plan-open" data-id="${esc(rec.id)}"`;
        btns = change + `<button class="btn sm" ${open}>${I("arrow-right", "sm")} ${esc(t("Open"))}</button>`;
      } else if (j.status === "gone") { state = "failed"; d = esc(t("It was deleted.")); btns = change; }
      else if (j.status === "paused") { state = "stopped"; d = esc(t("Stopped")); btns = change + btn("now-retry", "play", t("Resume")); }   // (paused on its own page)
      else { state = "failed"; d = esc(t("It didn't finish.")); btns = change + btn("now-retry", "retry", t("Try again")); }
    }
    return `<div class="act-card act-now now-${state}" data-now="${esc(key)}"><span class="act-ico">${I(ico, "sm")}</span><div class="grow"><b>${esc(nowSummary(v))}</b><div class="d">${d}</div></div>${btns ? `<div class="act-btns">${btns}</div>` : ""}</div>`;
  }
  function known(id) {                  // a job the page already has (My study, the plan pages)
    const p = (S.planCache || {})[id] || (S.plans || []).find((x) => x.id === id);
    return p && p.status ? (jobState[id] = { status: p.status, progress: p.progress, message: p.message }) : null;
  }
  const asking = new Set();
  async function fetchJob(id) {
    if (asking.has(id)) return;
    asking.add(id);
    const r = await call("plan_get", id);
    jobState[id] = r.ok && r.plan ? { status: r.plan.status, progress: r.plan.progress, message: r.plan.message } : { status: "gone" };
    redrawJob(id);
  }
  function redrawAt(chat, seq) {
    const c = S.chat.data, m = c && c.id === chat && c.messages.find((x) => x.seq === seq);
    if (m && St.chatOn() && St.renderChatMsg) St.renderChatMsg(m);
  }
  function redrawJob(id) {
    const c = S.chat.data; if (!c) return;
    c.messages.forEach((m) => { if (Object.values((m.usage || {}).started || {}).some((r) => r && r.id === id)) redrawAt(c.id, m.seq); });
    redrawMade(id);                     // (the strip of what was made here, and the Make window's cards)
  }
  // a job's event, for the lines that started it (practice.js passes quizzes and cards here: it keeps those to itself)
  St.nowJob = (e) => {
    if (!e || !e.id) return;
    const was = jobState[e.id];
    jobState[e.id] = { status: e.status, progress: e.progress, message: e.message };
    if (!was || was.status !== e.status || was.message !== e.message || was.progress !== e.progress) redrawJob(e.id);
  };
  const onPlanEvent = St.onEvents.plan;
  St.onEvents.plan = (e) => {
    if (onPlanEvent) onPlanEvent(e);
    St.nowJob(e);
  };
  // kept with the answer here, as the app keeps it
  function keep(chat, seq, started) {
    const c = S.chat.data, m = c && c.id === chat && c.messages.find((x) => x.seq === seq);
    if (m) m.usage = { ...(m.usage || {}), started };
    if (m) redrawMade();                // (the strip of what was made here lists it: r4-chat)
  }
  // what a block starts: the Make window's start, unseen, with the chat's weeks for this job only (they are kept for
  // the exam only when a suggestion is pressed: settle). halt(): Stop or Change was pressed meanwhile
  async function startFor(a, cid, halt, chat) {
    const ai = S.system.ai || {};
    // (a request that names nothing: the exam or weeks of the chat it came from, never Make's next exam: r4-chat)
    if (chat && namesNothing(a)) { await detail(cid); a = await withContext(a, chat); }
    else if (chat) { await detail(cid); a = topicWeeks(a, cid); }
    const v = wanted(a, cid);
    if (!ai.available) return { state: "needs", need: "ai", values: v };
    if (ai.can_plans === false) return { state: "needs", need: "big", values: v };
    if (!St.make || !St.make.startNow) return { state: "failed", error: t("IEUStudia cannot do that yet."), values: v };
    let exam = null;
    if (v.focus) { const r = await call("exam_match", cid, v.focus); exam = r.ok ? r.exam : null; }
    const weeks = exam && exam.weeks_from === "yours" ? exam.weeks : v.weeks;     // (theirs, when they set them)
    const r = await St.make.startNow({ ...v, focus: exam ? exam.name : v.focus, key: exam ? exam.key : "", weeks, halt,
      day: v.day || (exam && !exam.listed ? exam.date : ""), minutes: v.minutes || undefined, count: v.count || undefined });
    const values = { ...v, ...(r.values || {}) };
    if (r.ok && r.plan) { jobState[r.plan.id] = { status: r.plan.status || "queued" }; return { state: "started", id: r.plan.id, values }; }
    if (r.stopped) return { state: "stopped", values };
    if (r.need) return { state: "needs", need: r.need, values };
    return { state: "failed", error: r.error || t("It didn't start."), values };
  }
  // a claimed block: started, then kept with its answer. Stopped meanwhile: what started is deleted; changed meanwhile:
  // the Make window's one is on the line already
  async function startAt(chat, seq, bi, a, cid) {
    const key = `${chat}:${seq}:${bi}`;
    starting[key] = true; redrawAt(chat, seq);
    let rec;
    try { rec = await startFor(a, cid, () => !!halted[key], chat); } catch (x) { rec = { state: "failed", error: String((x && x.message) || x), values: wanted(a, cid) }; }
    const h = halted[key];
    if (h) {
      if (rec.state === "started" && rec.id) await call("plan_delete", rec.id);
      rec = { state: "stopped", values: rec.values };
    }
    if (h !== "changed") {
      const r = await call("chat_act", chat, seq, bi, rec);
      if (halted[key] === "changed") {      // (Change's one came meanwhile: this one goes, that one is the line's)
        if (rec.state === "started" && rec.id) await call("plan_delete", rec.id);
        const s = changedTo[key] && await call("chat_act", chat, seq, bi, changedTo[key]);
        if (s && s.ok && s.claimed) keep(chat, seq, s.started);
      } else keep(chat, seq, r.ok ? r.started : { [bi]: rec });
    }
    delete halted[key]; delete starting[key]; delete changedTo[key];
    redrawAt(chat, seq);
  }
  // a job's status as the app has it now (a press that may delete it asks first: a page's may be old or unknown)
  async function statusOf(id) {
    const r = await call("plan_get", id);
    jobState[id] = r.ok && r.plan ? { status: r.plan.status, progress: r.plan.progress, message: r.plan.message } : { status: "gone" };
    return jobState[id].status;
  }
  // app.js: an answer arrived finished (e: its event; c: the open chat when it is that one)
  St.chatAnswered = async (e, c) => {
    if (!e || !String(e.text || "").includes("```ieustudia") || ((e.usage || {}).started)) return;
    const blocks = [...String(e.text).matchAll(/```ieustudia\s*([\s\S]*?)```/g)].map(([, b]) => { try { const a = JSON.parse(b.trim()); return a && typeof a === "object" && !Array.isArray(a) ? a : null; } catch (x) { return null; } }).filter(Boolean);
    const bi = blocks.findIndex(isNow);
    if (bi < 0) return;
    const chat = e.chat_id, key = `${chat}:${e.seq}:${bi}`;
    if (starting[key]) return;
    let cid = c ? c.course_id : ((S.chat.list || []).find((x) => x.id === chat) || {}).course_id;
    if (!cid) { const g = await call("chat_get", chat); cid = g.ok && g.chat ? g.chat.course_id : ""; }
    if (!cid || starting[key]) return;
    starting[key] = true; redrawAt(chat, e.seq);
    const claim = await call("chat_act", chat, e.seq, bi, null);
    if (!claim.ok || !claim.claimed) { delete starting[key]; delete halted[key]; delete changedTo[key]; redrawAt(chat, e.seq); return; }
    await startAt(chat, e.seq, bi, blocks[bi], cid);
  };
  // the line's record now (the open chat's saved answer)
  function startedAt(n) {
    const c = S.chat.data, m = c && c.id === n.chat && c.messages.find((x) => x.seq === n.seq);
    return { ...((m && (m.usage || {}).started) || {}) };
  }
  const recAt = (n) => startedAt(n)[n.bi] || null;

  async function detail(cid) {
    if (!S.cd[cid]) { const r = await call("course_detail", cid); if (r.ok) S.cd[cid] = r.course; }
    return S.cd[cid];
  }
  // ---------------------------------------------------------------- the exam an action names
  const EXAMS = ["video_plan", "prep_pack", "make", "get_ready", "exam_weeks"];
  const covers = (e) => (nums(e.weeks).length ? t("{name} covers {weeks}", { name: e.name, weeks: weeksText(e.weeks) })
    : t("The weeks {name} covers are not known.", { name: e.name }));
  function weeksChanged(cid) {          // every page that shows them
    if (St.reloadCourse) St.reloadCourse(cid);
    if (S.view.name === "exam" && St.examroom) St.examroom.load(S.view.courseId, S.view.key || "", true);
    weeksAgain();
  }
  // (5.3.2) An exam's weeks card shows them saved (its button done, a link to the Exam room) while the exam covers just
  // the card's weeks, as the app says (exam_chat_weeks_saved): after its press, and from the start when they were its
  // weeks already. An Undo, other weeks set since or a later announcement make it a button again. Asked once for each
  // card of a chat as it is opened, and again after weeks change here; a card shows what it showed until the answer.
  let weeksFor = null, weeksGen = 0;
  const weeksNow = {};                  // "course|exam|weeks" -> { exam, saved, gen }
  const weeksKey = (cid, a) => `${cid}|${focusOf(a)}|${nums(a.weeks)}`;
  function savedWeeks(cid, a) {
    const c = S.chat.data;
    if (weeksFor !== c) { weeksFor = c; weeksGen++; for (const k in weeksNow) delete weeksNow[k]; }
    const k = weeksKey(cid, a), got = weeksNow[k];
    if (got && got.gen === weeksGen) return got;
    const gen = weeksGen, was = got ? got.saved : false;
    weeksNow[k] = { exam: got && got.exam, saved: was, gen };
    call("exam_chat_weeks_saved", cid, focusOf(a), nums(a.weeks)).then((r) => {
      if (gen !== weeksGen || !r || !r.ok) return;
      weeksNow[k] = { exam: r.exam, saved: !!r.saved, gen };
      if (!!r.saved !== was) weekCards(c);            // (every answer with the same card: the chat may repeat it)
    });
    return weeksNow[k];
  }
  function weekCards(c) {               // the open chat's answers with an exam's weeks card, drawn again
    if (c && c === S.chat.data) (c.messages || []).forEach((m) => { if (m.role === "assistant" && /exam_weeks/.test(m.text || "")) redrawAt(c.id, m.seq); });
  }
  function weeksAgain(e) {              // weeks changed here: every exam's weeks card of the open chat asks again
    weeksGen++;
    if (e) weeksNow[e.k] = { exam: e.exam, saved: true, gen: weeksGen };        // (the one just saved: done at once)
    weekCards(S.chat.data);
  }
  St.examWeeksChanged = () => weeksAgain();       // (set in the Exam room: examroom.js)
  function weeksSavedHTML(title, e, cid) {
    const room = e && e.key ? ` · <button class="link" data-act="ready-open" data-cid="${esc(cid)}" data-key="${esc(e.key)}" data-name="${esc(e.name || "")}">${esc(t("Exam room"))}</button>` : "";
    return `<div class="act-card done"><span class="act-ico">${I("check", "sm")}</span><div class="grow"><b>${esc(title)}</b><div class="d">${esc(t("Every tool uses these weeks now."))}${room}</div></div>
        <button class="btn sm" disabled>${I("check", "sm")} ${esc(t("Saved to exam plan"))}</button></div>`;
  }
  // A suggestion the student pressed names an exam and its weeks: kept for it when the app has others (exams.py), with
  // Undo. Weeks they set themself are asked about first. Returns the exam as it is then (null for one the app doesn't
  // know) and whether a toast said its weeks, undefined when it failed (said).
  async function settle(cid, focus, weeks) {
    let r = await call("exam_chat_weeks", cid, focus, weeks, false);
    if (r.ok && r.ask) {
      const now = r.exam, to = weeksText(r.weeks);
      if (await St.ask({ title: t("Change the weeks of {name}?", { name: now.name }), text: t("You set {mine}. This chat says {weeks}.", { mine: weeksText(now.weeks), weeks: to }),
        ok: t("Use {weeks}", { weeks: to }), cancel: t("Keep mine") })) r = await call("exam_chat_weeks", cid, focus, weeks, true);
    }
    if (!r.ok) { toast(r.error, "error"); return undefined; }
    if (r.saved) {
      weeksChanged(cid);
      toast(covers(r.exam), "success", { label: t("Undo"), act: "exam-weeks-undo", data: { cid, key: r.exam.key, before: JSON.stringify(r.undo || {}) } });
    }
    return { exam: r.exam, said: !!r.saved };
  }
  // ``pressed``: a suggestion's own button that may save its weeks (nothing else does)
  async function run(a, cid, pressed) {
    cid = cid || chatCourse();
    // (r4-chat) from an open chat: what it makes is listed in it; one that names no exam or weeks takes the chat's
    const c = S.chat.data && !S.chat.draft && S.chat.data.course_id === cid ? S.chat.data : null;
    const after = c && MAKERS.includes(a.action) ? madeHook(c) : undefined;
    if (c && MAKERS.includes(a.action) && namesNothing(a)) { await detail(cid); a = await withContext(a, c); }
    else if (c && MAKERS.includes(a.action)) { await detail(cid); a = topicWeeks(a, cid); }
    let exam = null, said = false, weeks = nums(a.weeks);
    const focus = EXAMS.includes(a.action) ? focusOf(a) : "";
    if (focus) {
      if (pressed && weeks.length) ({ exam, said } = (await settle(cid, focus, weeks)) || { exam: undefined, said });
      else { const r = await call("exam_match", cid, focus); if (!r.ok) toast(r.error, "error"); exam = r.ok ? r.exam : undefined; }
      if (exam === undefined) return;
      if (exam && exam.weeks_from === "yours" && (pressed || a.kept)) weeks = exam.weeks;      // (theirs, when they kept them)
    }
    const named = { focus: exam ? exam.name : focus, key: exam ? exam.key : "", day: dayGiven(a) || (exam && !exam.listed ? exam.date : "") };
    const d = ["transcribe", "download_files", "get_ready"].includes(a.action) ? await detail(cid) : null;
    switch (a.action) {
      case "exam_weeks":
        if (said) weeksAgain({ k: weeksKey(cid, a), exam });
        if (!exam) toast(t("{name} isn't in this course's plan, so nothing was saved.", { name: focus }), "info");
        else if (!said) toast(covers(exam), "info");       // (they were its weeks already, or the student kept theirs)
        return;
      case "video_plan":
        // "a few videos on X": Quick videos (and an older answer's button with topics); else the full plan
        // (from a chat: listed in it, opened again from there: r4-chat)
        if (a.quick && chatTopics(a).length && St.qv && !a.full) {
          const w = weeks.length || !exam ? weeks : exam.weeks, topics = chatTopics(a);
          const hook = c && madeHook(c);
          if (hook) hook({ ok: true }, { kind: "quick", cid, weeks: w, topics: topics.join(", "), focus: named.focus, key: named.key }, `qv:${w.join(",")}:${topics.join("|")}`.slice(0, 160));
          return St.qv.open(cid, { weeks: w, chat: topics, ...named });
        }
        // falls through: the plan's Make window, its topics as the extra ones
      case "prep_pack": {            // (with what the chat heard: the most video time, what is hard)
        const w = weeks.length || !exam || exam.listed ? weeks : exam.weeks, prep = a.action === "prep_pack";
        if (St.make) return St.make.open({ cid, kind: prep ? "guide" : "videos", len: prep ? "short" : "", ...named, weeks: w, topics: chatTopics(a).join(", "),
          hard: String(a.hard || "").trim().slice(0, 300), minutes: !prep && +a.minutes > 0 ? +a.minutes : undefined,
          own: !prep && a.own === true ? true : undefined, after });
        return A["plan-new"]({ dataset: { id: cid, kind: prep ? "prep" : "videos", ...named, weeks: w.join(","), topics: chatTopics(a).join(", ") } });
      }
      case "make": {                 // the Make window, filled: one click makes it
        const kind = makeKind(a), len = a.kind === "pack" || a.length === "full" ? "full" : a.kind === "prep" || a.length === "short" ? "short" : "";
        return St.make.open({ cid, kind, len, ...named, weeks: weeks.length || !exam || exam.listed ? weeks : exam.weeks, count: a.questions,
          topics: kind === "videos" ? chatTopics(a).join(", ") : "", hard: String(a.hard || "").slice(0, 300), minutes: +a.minutes > 0 ? +a.minutes : undefined, after });
      }
      case "get_ready": {            // its Exam room (examroom.js): the syllabus's exams have one too
        const all = (d || {}).assessments || [];
        if (focus && !exam) { toast(t("{name} isn't in this course's plan yet.", { name: focus }), "info"); return; }
        const e = exam || all.find((x) => x.ahead) || all[all.length - 1];
        if (!e) { toast(t("No quiz or exam has been announced for this course yet."), "info"); return; }
        return A["ready-open"]({ dataset: { cid, key: e.key, name: e.name } });
      }
      case "transcribe": {
        const weeks = new Set(a.weeks || []);
        const keys = a.date ? [dayOf(cid, a.date)].filter(Boolean)
          : (d ? d.weeks.filter((w) => weeks.has(w.no)).flatMap((w) => w.days.filter((x) => x.mine !== false && !x.transcribed && !x.no_sound).map((x) => x.day_key)) : []);
        if (!keys.length) { toast(t("Those lectures are already transcribed (or not recorded yet)."), "info"); return; }
        // (5.3: how long here; as many class days as make the course page ask, over 6: as it says it, and Windows' lid line;
        // 5.3.1: the time whole on its line)
        const audio = St.daysAudio(keys);
        if (!(await St.ask({ title: t.n(keys.length, "Transcribe {n} class day of {course} on this PC?", "Transcribe {n} class days of {course} on this PC?", { course: course(cid).code || t("this course") }),
          text: keys.length > 6 ? St.longBatchText(audio) : St.txAbout ? St.txAbout(audio) : "", keep: [St.txSpan && St.txSpan(audio)], ok: t("Transcribe") }))) return;
        let n = 0;
        const left = { unknown: 0, needs_section: false };     // only your section's lectures (catchup.js)
        for (const k of keys) { const r = await call("transcribe_day", k, !a.date); if (r.ok) { n += r.queued || 0; left.unknown += r.unknown || 0; left.needs_section = left.needs_section || !!r.needs_section; } }   // a day you named queues also when it matches no section
        if (n || !(left.unknown || left.needs_section)) {
          toast(n ? t.n(n, "{n} recording queued", "{n} recordings queued") : t("Those lectures are already transcribed (or not recorded yet)."), n ? "success" : "info");
        }
        if (St.sectionLeftOut) St.sectionLeftOut(course(cid).code || t("this course"), left);
        return;
      }
      case "download_files": {
        const weeks = new Set(a.weeks || []);
        const ids = d ? [...new Set(d.weeks.filter((w) => !weeks.size || weeks.has(w.no)).flatMap((w) => w.units.flatMap((u) => u.materials)).filter((m) => !m.downloaded && !m.gone).map((m) => m.id))] : [];
        if (!ids.length) { toast(t("Those files are already on this PC."), "info"); return; }
        const r = await call("materials_download", ids);
        if (r.ok) toast(t.n(ids.length, "Downloading {n} file", "Downloading {n} files"), "success");
        return;
      }
      case "study_notes": case "open_lecture": {
        const k = a.date && dayOf(cid, a.date);
        if (!k) { toast(t("That lecture was not found in this course."), "info"); return; }
        await St.openDay(k);
        if (a.action === "study_notes") setTimeout(() => A.claude(), 300);
        else if (a.at) {             // "mm:ss", or "h:mm:ss" past the first hour (as the transcript's labels read)
          const secs = String(a.at).split(":").reduce((s, x) => s * 60 + (+x || 0), 0);
          setTimeout(() => St.jumpTo(+a.part || 1, secs), 300);
        }
        return;
      }
      case "weekly_digest": return go({ name: "digest" });
      case "calendar": return A["export-calendar"]();
      case "sync_course": return A["course-sync"]({ dataset: { id: cid } });
      case "search": go({ name: "library" }); setTimeout(() => { const box = $("[data-act='search']"); if (box) { box.value = a.query || ""; St.runSearch(a.query || ""); } }, 200); return;
      default: toast(t("IEUStudia cannot do that yet."), "info");
    }
  }
  St.runAction = run;

  // ---------------------------------------------------------------- what the chat knows, for Make (r4-chat)
  // Make opened from a chat starts from the chat's own context, so a chat about Quiz 3 never makes something for the
  // final: the newest of its answers' blocks that names an exam or weeks, or the newest question that names one of
  // the course's quizzes and exams, whichever came last; else what its first question was about (its reading line).
  // A question's exam is read as the app reads a name (exams.match: "the midterm" for a syllabus's "Midterm Exam",
  // "Vizede ne var?", "3. quiz"), asked once for each question.
  const about = {};                     // "chat:seq" -> the exam that question is about (brief), or null
  const QUESTIONS = 12;                 // (the newest this many questions are read for it)
  async function examsAsked(c) {
    const qs = (c.messages || []).filter((m) => m.role === "user" && !/^\s*\//.test(m.text || "")).slice(-QUESTIONS);
    const todo = qs.filter((m) => !(`${c.id}:${m.seq}` in about));
    if (todo.length && c.course_id) {
      // ("Quiz me on this" names no quiz)
      const r = await call("exam_match_many", c.course_id, todo.map((m) => String(m.text || "").replace(/\bquiz me\b|\bquizle\w*/gi, " ")));
      if (r.ok) todo.forEach((m, i) => { about[`${c.id}:${m.seq}`] = (r.exams || [])[i] || null; });
    }
    const out = {};
    qs.forEach((m) => { out[m.seq] = about[`${c.id}:${m.seq}`] || null; });
    return out;
  }
  // the chat ``c`` (its id: read when it isn't the one open), what Make starts from
  async function contextOf(c) {
    if (typeof c === "string") {
      const open = S.chat.data && S.chat.data.id === c ? S.chat.data : null;
      if (open) c = open;
      else { const g = await call("chat_get", c); c = g.ok ? g.chat : null; }
    }
    c = c || S.chat.data;
    if (!c || !c.course_id) return {};
    const asked = await examsAsked(c);
    for (const m of [...(c.messages || [])].reverse()) {
      if (m.role === "assistant" && (m.text || "").includes("```ieustudia")) {
        for (const [, body] of [...m.text.matchAll(/```ieustudia\s*([\s\S]*?)```/g)].reverse()) {
          try {
            const a = JSON.parse(body.trim());
            if (a && EXAMS.includes(a.action) && (focusOf(a) || nums(a.weeks).length)) return { focus: focusOf(a), weeks: nums(a.weeks), topics: chatTopics(a).join(", "), day: dayGiven(a) };
          } catch (e) { /* not an action */ }
        }
      }
      const e = m.role === "user" && asked[m.seq];
      if (e) return { focus: e.name, key: e.key || "", weeks: nums(e.weeks) };
    }
    const r = c.reading || {};
    if (r.exam && r.exam.name) return { focus: r.exam.name, key: r.exam.key || "", weeks: nums(r.exam.weeks) };
    return nums(r.weeks).length ? { weeks: nums(r.weeks) } : {};
  }
  St.chatContext = contextOf;
  // a block that names nothing (no exam, weeks or topic: "make a cheatsheet" after questions on Quiz 3) takes the
  // chat's; one on a topic stays on it (the AI was told: no focus when they named only weeks or a topic)
  const namesNothing = (a) => !focusOf(a) && !nums(a.weeks).length && !chatTopics(a).length && !a.quick;
  // a request on a topic alone ("a cheatsheet on eigenvalues"): the weeks whose plan names it, else the course so far,
  // never the next exam's weeks (Make's own start when nothing is named)
  function topicWeeks(a, cid) {
    const topics = chatTopics(a);
    if (focusOf(a) || nums(a.weeks).length || !topics.length || a.quick) return a;
    const words = topics.flatMap((x) => fold(x).split(/[^a-z0-9]+/)).filter((w) => w.length > 3);
    const weeks = ((S.cd || {})[cid] || {}).weeks || [];
    const hit = weeks.filter((w) => !w.exam && words.some((x) => fold(`${w.topic_en || ""} ${w.topic_tr || ""}`).includes(x))).map((w) => w.no);
    const sofar = weeks.filter((w) => !w.exam && (w.past || w.current)).map((w) => w.no);
    const pick = nums(hit.length ? hit : sofar);
    return pick.length ? { ...a, weeks: pick } : a;
  }
  const fold = (s) => String(s || "").toLocaleLowerCase("tr").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ı/g, "i");
  async function withContext(a, c) {
    if (!namesNothing(a)) return a;
    const x = await contextOf(c);
    return x.focus || (x.weeks || []).length ? { ...a, focus: x.focus || "", weeks: x.weeks || [], ...(x.topics ? { topics: x.topics.split(", ") } : {}), ...(x.day && !a.date ? { date: x.day } : {}) } : a;
  }

  // ---------------------------------------------------------------- what was made in this chat (r4-chat)
  // Everything the chat made stays in it: its answers' started lines (usage.started), its saved quizzes (usage.quiz)
  // and what the Make window made from it (the chat's "made", chat_made), each with its state and Open. A strip under
  // the chat's title lists them all; the Make window's come as a card under the message they came after.
  const KICON = { videos: "youtube", quick: "youtube", guide: "book", sheet: "sigma", quiz: "list-checks", cards: "layers" };
  function madeOf(c) {
    const out = [], seen = new Set();
    (c && c.messages || []).forEach((m) => {
      const u = m.usage || {};
      Object.values(u.started || {}).forEach((r) => { if (r && r.state === "started" && r.id && !seen.has(r.id)) { seen.add(r.id); out.push({ ...r, after: m.seq, line: true }); } });
      if (u.quiz && u.quiz.id && !seen.has(u.quiz.id)) { seen.add(u.quiz.id); out.push({ id: u.quiz.id, state: "started", values: { kind: "quiz", real: "quiz", title: u.quiz.title || "" }, after: m.seq, line: true, saved: true }); }
    });
    ((c && c.made) || []).forEach((r) => { if (r && (!r.id || !seen.has(r.id))) { if (r.id) seen.add(r.id); out.push({ ...r, line: false }); } });
    return out;
  }
  // its state now: "busy" | "done" | "failed" | "sent" (asked for once when the page doesn't know it). Quick videos
  // are found while their window is open: done, opened again from their saved result
  function madeState(r) {
    if (r.saved || (r.values || {}).kind === "quick") return "done";
    if (r.state === "failed") return "failed";
    if (!r.id) return "sent";                                          // (no job to follow: started, never said done)
    const j = jobState[r.id] || known(r.id);
    if (!j) { fetchJob(r.id); return "busy"; }
    return busy(j.status) ? "busy" : j.status === "done" ? "done" : "failed";
  }
  const madeName = (r) => { const v = r.values || {}; return [v.title || NAMES()[v.kind] || t("Make"), v.title ? "" : v.focus].filter(Boolean).join(" · "); };
  function openAttrs(r, cid) {
    const v = r.values || {}, real = v.real || (v.kind === "guide" ? (v.len === "full" ? "pack" : "prep") : v.kind);
    if (real === "quick") return `data-act="cm-qv" data-cid="${esc(v.cid || cid)}" data-weeks="${esc(nums(v.weeks).join(","))}" data-topics="${esc(String(v.topics || ""))}" data-focus="${esc(v.focus || "")}" data-key="${esc(v.key || "")}"`;
    return real === "quiz" ? `data-act="qz-play" data-id="${esc(r.id)}"` : real === "cards" ? `data-act="pr-open" data-cid="${esc(v.cid || cid)}"` : `data-act="plan-open" data-id="${esc(r.id)}"`;
  }
  // (cards with no job to follow still open: the course's Practice tab has them as they come)
  const canOpen = (r, s) => s === "done" || (s === "sent" && (r.values || {}).kind === "cards");
  St.chatMadeStrip = (c) => {
    const all = madeOf(c);
    if (!all.length) return `<div id="cm-strip" hidden></div>`;
    const chip = (r) => {
      const s = madeState(r), ic = s === "busy" ? SPIN() : s === "sent" ? "" : I(s === "done" ? "check" : "alert-circle", "xs");
      const go = canOpen(r, s) ? openAttrs(r, c.course_id) : `data-act="cm-go" data-seq="${r.after}"`;
      return `<button type="button" class="cm-chip cm-${s}" ${go} title="${esc(s === "done" ? t("Open") : t("Show it in the chat"))}">${I(KICON[(r.values || {}).kind] || "plus", "xs")}<span>${esc(madeName(r))}</span>${ic}</button>`;
    };
    const shown = all.slice(-4).reverse(), more = all.length - shown.length;
    return `<div class="cm-strip" id="cm-strip"><small>${esc(t("Made here"))}</small>${shown.map(chip).join("")}${more > 0 ? `<button type="button" class="cm-chip cm-more" data-act="cm-go" data-seq="${all[0].after}">${esc(t("+{n} more", { n: more }))}</button>` : ""}</div>`;
  };
  // the Make window's, under the message it came after: one line as an answer's started line has it
  St.chatMadeAfter = (c, seq) => {
    const here = madeOf(c).filter((r) => !r.line && r.after === seq);
    return here.map((r) => {
      const s = madeState(r), v = r.values || {};
      const d = s === "busy" ? `${SPIN()} ${esc((jobState[r.id] || {}).message || t("Being made…"))}` : s === "done" ? esc(t("Ready"))
        : s === "sent" ? esc(t("Being made…")) : esc(r.error || t("It didn't finish."));
      const open = canOpen(r, s) ? `<button class="btn sm" ${openAttrs(r, c.course_id)}>${I("arrow-right", "sm")} ${esc(t("Open"))}</button>` : "";
      return `<div class="act-cards cm-after" data-made="${esc(r.id || "")}"><div class="act-card act-now now-${s === "busy" ? "busy" : s}"><span class="act-ico">${I(s === "done" ? "check" : KICON[v.kind] || "plus", "sm")}</span><div class="grow"><b>${esc(nowSummary(v))}</b><div class="d">${d}</div></div>${open ? `<div class="act-btns">${open}</div>` : ""}</div></div>`;
    }).join("");
  };
  function redrawMade(id) {
    const c = S.chat.data; if (!c || !St.chatOn() || S.chat.draft || c.id !== S.chat.id) return;
    const strip = $("#cm-strip"); if (strip) strip.outerHTML = St.chatMadeStrip(c);
    document.querySelectorAll(id ? `.cm-after[data-made="${CSS.escape(id)}"]` : ".cm-after").forEach((el) => {
      const r = madeOf(c).find((x) => !x.line && (x.id || "") === el.dataset.made);
      if (r) el.outerHTML = St.chatMadeAfter({ ...c, made: [r], messages: [] }, r.after);
    });
  }
  St.chatMadeRedraw = redrawMade;
  // what the Make window made from the chat: kept with it (chat_made), shown in it at once
  // (``id``: one without a job of its own, Quick videos: the same search replaces the one before)
  function madeHook(c) {
    if (!c || !c.id) return undefined;
    const chat = c.id, msgs = c.messages || [], after = msgs.length ? msgs[msgs.length - 1].seq : 0;
    return async (r, values, id) => {
      if (!r || r.ok === false) return;
      const rec = { id: (r.plan && r.plan.id) || id || "", state: "started", values: values || {}, after };
      if (r.plan && rec.id) jobState[rec.id] = { status: r.plan.status || "queued" };
      const s = await call("chat_made", chat, rec);
      const now = S.chat.data;
      if (!now || now.id !== chat) return;
      now.made = s.ok ? s.made : [...(now.made || []).filter((x) => !rec.id || x.id !== rec.id), rec];
      if (St.chatOn() && St.renderChatMsgs) St.renderChatMsgs();
      redrawMade();
    };
  }
  // the chat's own Make: the Make window filled from what the chat knows, what it makes listed in the chat
  St.chatMakeBtn = (c) => (c && c.course_id && St.make && c.focus !== "teach"
    ? `<button type="button" class="btn ghost sm cm-make" data-act="cm-make" title="${esc(t("Make something from this chat"))}" aria-label="${esc(t("Make"))}">${I("plus", "sm")}<span class="lbl">${esc(t("Make"))}</span></button>` : "");
  async function makeFromChat(kind) {
    const c = S.chat.data; if (!c || !St.make) return;
    const x = await contextOf(c);
    if (S.chat.data !== c) return;
    St.make.open({ cid: c.course_id, ...(kind ? { kind } : {}), focus: x.focus || "", key: x.key || "", weeks: x.weeks || [], day: x.day || "", topics: x.topics || "", after: madeHook(c) });
  }
  Object.assign(A, {
    "cm-make": () => makeFromChat(""),
    // Quick videos made from the chat, again (their saved result: no new search)
    "cm-qv": (el) => St.qv && St.qv.open(el.dataset.cid, { weeks: (el.dataset.weeks || "").split(",").map(Number).filter(Boolean),
      chat: (el.dataset.topics || "").split(", ").filter(Boolean), focus: el.dataset.focus || "", key: el.dataset.key || "" }),
    "cm-go": (el) => {
      const box = $("#chat-msgs"), n = box && box.querySelector(`.msg[data-seq="${el.dataset.seq}"]`);
      if (!n) return;
      const card = (n.nextElementSibling && n.nextElementSibling.classList.contains("cm-after") ? n.nextElementSibling : null) || n;
      if (St.chatGo) St.chatGo(card.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - 12);
    },
  });

  // ---------------------------------------------------------------- "/" commands and quick actions
  // the command words are typed, so they stay English; the descriptions are shown (made when drawn, after the table arrives)
  const CMDS = () => [
    ["quiz", "quiz", t("A practice quiz on this chat, scored and saved to My study (add how many questions)")],
    ["plan", "video_plan", t("Videos for this course (add a quiz name or weeks)")],
    ["prep", "prep_pack", t("Study guide for an exam (add a quiz or exam name)")],
    ...(St.make ? [["make", "make", t("Make videos, a study guide, a cheatsheet, a quiz or cards")]] : []),
    ["ready", "get_ready", t("The page of the next quiz or exam")],
    ["notes", "study_notes", t("Study notes for this lecture")],
    ["transcribe", "transcribe", t("Transcribe lectures (add week numbers)")],
    ["files", "download_files", t("Download the files (add week numbers)")],
    ["sync", "sync_course", t("Sync this course: transcribe and download what is missing")],
    ["digest", "weekly_digest", t("This week in all your courses")],
    ["calendar", "calendar", t("Put the announced quizzes and exams in your calendar")],
    ["search", "search", t("Search your lectures and files")],
  ].filter(([k]) => !plainChat() || ANY_COURSE.includes(k));
  // a chat in no course (r4-chat): only the commands that need none (the rest would act on some other course)
  const ANY_COURSE = ["digest", "calendar", "search"];
  const plainChat = () => !!(S.chat.draft || S.chat.data) && !chatCourse();
  // "/plan" typed in a chat in no course: said, not run on some course
  function needsCourse(text) {
    const m = /^\/(\w+)/.exec(String(text || "").trim());
    return !!m && plainChat() && ["quiz", "plan", "prep", "make", "ready", "notes", "transcribe", "files", "sync"].includes(m[1].toLowerCase());
  }
  // the weeks a command names: "weeks 8 9", "weeks 3-5 and 8", "8. ve 9. hafta"; with the text that said them
  // (whole numbers only: the 215 of "EEE 215 week 5" is no week)
  const WEEKS = /\b(?:weeks?|haftalar[ıi]?|hafta)\s*((?:\d{1,2}(?!\d)\s*\.?\s*(?:,|-|–|&|and|to|ve|ile)?\s*)+)|(?<!\d)((?:\d{1,2}(?!\d)\s*\.?\s*(?:,|-|–|&|and|ve|ile)?\s*)+)(?:hafta|weeks?)[\wıçğöşü]*/i;
  function weekList(s) {
    const out = [];
    (s.match(/(?<!\d)\d{1,2}\s*\.?\s*(?:-|–|\bto\b)\s*\d{1,2}(?!\d)|(?<!\d)\d{1,2}(?!\d)/gi) || []).forEach((x) => {
      const [a, b] = x.match(/\d{1,2}/g).map(Number);
      for (let n = a; n <= (b && b >= a ? b : a); n++) out.push(n);
    });
    return nums(out).filter((n) => n < 20);
  }
  function parse(text) {
    const m = /^\/(\w+)\s*(.*)$/s.exec(text.trim());
    if (!m) return null;
    const c = CMDS().find(([k]) => k === m[1].toLowerCase());
    if (!c) return null;
    let rest = m[2].trim(), kind = "";
    // "/make cheatsheet quiz 3": the kind first, so the rest is the exam and its weeks
    // ("quiz" alone is an exam's name, "Quiz 3": the kind only as "practice quiz", "questions", or before another exam,
    // "for" or nothing, as in "/make quiz quiz 3", "/make quiz for the midterm")
    const what = c[1] === "make" ? /\b(cheat ?sheets?|flash ?cards?|cards?|videos?|study guides?|guides?|study packs?|review sheets?|practice quiz(?:zes)?|questions|quiz(?:zes)?(?=\s*$|\s+(?:for|on|about|quiz|midterm|exam|final|project|weeks?)\b))\b/i.exec(rest) : null;
    if (what) {
      const w = what[1].toLowerCase();
      kind = w.startsWith("cheat") ? "sheet" : /card/.test(w) ? "cards" : w.startsWith("video") ? "videos" : w.includes("pack") ? "pack" : /quiz|question/.test(w) ? "quiz" : "guide";
      rest = rest.replace(what[0], " ").replace(/\s+/g, " ").trim();
    }
    // the assessment names are English (as on IEULearn): "/prep ara sınav" means the midterm
    const named = rest.replace(/ara\s*s[ıi]nav[ıi]?|vize/gi, "midterm").replace(/s[ıi]nav[ıi]?/gi, "exam")
      .replace(/[öo]dev[iı]?/gi, "homework").replace(/proje(si)?/gi, "project").replace(/\bfinali\b/gi, "final");
    const a = { action: c[1] }, exam = /quiz|exam|midterm|final|project/i.test(named);
    // the exam's own number first ("quiz 3", "3. quiz"), so "quiz 3 8. ve 9. hafta" isn't weeks 3, 8 and 9; "quiz 8.
    // hafta" is a week, "quiz 3 hafta 8" is Quiz 3
    const own = exam && /\b(?:quiz|midterm|exam)\s*#?\s*\d{1,2}\b(?!\s*\.?\s*hafta(?![\wıçğöşü]*\s*\d))|\b\d{1,2}\s*\.\s*(?:quiz|midterm|exam)/i.exec(named);
    const left = own ? `${named.slice(0, own.index)}\u0000${named.slice(own.index + own[0].length)}` : named;
    const said = WEEKS.exec(left), weeks = weekList(said ? said[1] || said[2] : exam ? "" : rest);
    if (weeks.length) a.weeks = weeks;
    if (exam) a.focus = (said ? left.replace(said[0], " ") : left).replace("\u0000", own ? own[0] : "").replace(/\b(for|the)\b/gi, "").replace(/\s+/g, " ").replace(/^[\s,:;-]+|[\s,:;-]+$/g, "").replace(/^\w/, (x) => x.toUpperCase());
    if (kind) a.kind = kind;
    if (c[1] === "search") a.query = rest;
    if (c[1] === "study_notes") {
      const days = (S.chat.data || S.chat.draft || {}).days || [];
      const day = typeof days[0] === "string" ? days[0] : (days[0] || {}).key;
      if (day) a.date = String(day).split("|")[1];
    }
    return a;
  }
  // the newest suggestion of this chat that names an exam or weeks: what "Video plan" and "Review sheet" above the box
  // (and a bare "/plan" or "/prep") open with. Opening saves nothing, and weeks the student set themself stay
  function newest() {
    for (const m of [...messages()].reverse()) {
      if (m.role !== "assistant" || !(m.text || "").includes("```ieustudia")) continue;
      for (const [, body] of [...m.text.matchAll(/```ieustudia\s*([\s\S]*?)```/g)].reverse()) {
        try { const a = JSON.parse(body.trim()); if (a && EXAMS.includes(a.action) && (focusOf(a) || nums(a.weeks).length)) return a; } catch (e) { /* not an action */ }
      }
    }
    return null;
  }
  function withChat(a) {
    if (!["video_plan", "prep_pack", "make"].includes(a.action) || a.focus || a.weeks) return a;
    const n = newest();
    return n ? { ...a, focus: n.focus, weeks: n.weeks, topics: n.topics, date: n.date, kept: true, full: true } : a;
  }
  St.slashCommand = (text) => {
    if (needsCourse(text)) { toast(t("This chat has no course. Pick one in a new chat for that."), "info"); return true; }
    const a = parse(text);
    if (!a) return false;
    if (a.action === "quiz") {            // "/quiz [n]": sent to the AI as it is (chat.py makes it the quiz's turn)
      if (canQuiz()) return false;
      toast((S.system.ai || {}).provider === "local" ? t("Quizzes need ChatGPT or Claude (the offline model is too small for them).") : St.aiHint(), "info");
      return true;
    }
    run(withChat(a));
    return true;
  };
  // the "/" menu while typing
  let menuIndex = 0;
  function menuItems(v) { const q = v.slice(1).toLowerCase(); return CMDS().filter(([k]) => k.startsWith(q.split(/\s/)[0])); }
  function drawMenu() {
    const ta = $("#chat-input"); const box = ta && ta.closest(".composer-inner"); if (!box) return;
    let m = $(".cmd-menu", box);
    const v = ta.value;
    const items = v.startsWith("/") && !/\s/.test(v) ? menuItems(v) : [];
    if (!items.length) { if (m) m.remove(); return; }
    if (!m) { m = document.createElement("div"); m.className = "cmd-menu"; box.appendChild(m); }
    menuIndex = Math.min(menuIndex, items.length - 1);
    m.innerHTML = items.map(([k, , d], i) => `<button type="button" class="${i === menuIndex ? "on" : ""}" data-act="chat-cmd-pick" data-cmd="${k}"><span class="k">/${k}</span><span class="d">${esc(d)}</span></button>`).join("");
  }
  document.addEventListener("input", (e) => { if (e.target && e.target.id === "chat-input") { menuIndex = 0; drawMenu(); } });
  document.addEventListener("keydown", (e) => {
    const m = $(".cmd-menu"); if (!m || !e.target || e.target.id !== "chat-input") return;
    const items = menuItems(e.target.value);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); menuIndex = (menuIndex + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length; drawMenu(); }
    else if (e.key === "Tab" || (e.key === "Enter" && items.length && !e.target.value.includes(" "))) {
      e.preventDefault(); e.stopImmediatePropagation();
      e.target.value = `/${items[menuIndex][0]} `; S.chat.input = e.target.value; drawMenu();
    } else if (e.key === "Escape") { m.remove(); }
  }, true);

  Object.assign(A, {
    "chat-action": (el) => { const f = found[el.dataset.key]; if (f) run(f.a, "", f.saves); },
    "chat-cmd": (el) => { if (needsCourse(`/${el.dataset.cmd}`)) return; const a = parse(`/${el.dataset.cmd}`); if (a) run(withChat(a)); },
    "exam-weeks-undo": async (el) => {
      const { cid, key, before } = el.dataset;
      const r = await call("exam_undo_weeks", cid, key, JSON.parse(before || "{}"));
      if (!r.ok) { toast(r.error, "error"); return; }
      weeksChanged(cid);
      if (r.exam) toast(covers(r.exam), "info");
    },
    "chat-cmd-pick": (el) => { const ta = $("#chat-input"); if (ta) { ta.value = `/${el.dataset.cmd} `; S.chat.input = ta.value; ta.focus(); drawMenu(); } },
    "chat-quiz": () => A["chat-suggest"]({ dataset: { text: "/quiz" } }),        // sent as a question (sendChat)
    // a started line's Change: the Make window with the same values. Making it there puts the new one on the line; the
    // first, if still being made, is stopped and deleted (one at a time); a finished one stays in My study
    "now-change": (el) => {
      const key = el.dataset.key, n = nowAt[key]; if (!n || !St.make) return;
      const rec = recAt(n), v = (rec && rec.values) || wanted(n.a, n.cid);
      St.make.open({ cid: v.cid || n.cid, kind: v.kind, len: v.len, key: v.key, focus: v.focus, day: v.day, weeks: v.weeks,
        topics: v.topics, hard: v.hard, minutes: v.minutes || undefined, count: v.count || undefined, own: v.own || undefined,
        after: async (r, values) => {
          if (!r || !r.plan) return;
          jobState[r.plan.id] = { status: r.plan.status || "queued" };
          const rec2 = { state: "started", id: r.plan.id, values: { ...v, ...values } };
          if (starting[key]) {                // (the one still starting: stopped, deleted if it got going)
            const was = changedTo[key];      // (an earlier Change's, made meanwhile too: this one replaces it)
            halted[key] = "changed"; changedTo[key] = rec2;
            if (was && was.id && was.id !== r.plan.id && busy(await statusOf(was.id))) await call("plan_delete", was.id);
          } else {
            const was = recAt(n);
            if (was && was.id && was.id !== r.plan.id && busy(await statusOf(was.id))) await call("plan_delete", was.id);
          }
          // (a line never started has no record yet: this one becomes it, so Make it can't start a second)
          const s = await call("chat_act", n.chat, n.seq, n.bi, rec2);
          keep(n.chat, n.seq, s.ok && s.claimed ? s.started : { ...startedAt(n), [n.bi]: rec2 });
          redrawAt(n.chat, n.seq);
        } });
    },
    // Stop: what the chat started is cancelled and deleted (a finished one is kept); while it starts, it won't
    "now-stop": async (el) => {
      const key = el.dataset.key, n = nowAt[key]; if (!n) return;
      if (starting[key]) { halted[key] = halted[key] || "stop"; redrawAt(n.chat, n.seq); return; }
      const rec = recAt(n); if (!rec || !rec.id) return;
      if (busy(await statusOf(rec.id))) {
        const r = await call("plan_delete", rec.id);
        if (!r.ok) { toast(r.error, "error"); return; }
        const s = await call("chat_act", n.chat, n.seq, n.bi, { state: "stopped", values: rec.values });
        keep(n.chat, n.seq, s.ok ? s.started : { ...startedAt(n), [n.bi]: { state: "stopped", values: rec.values } });
      }
      redrawAt(n.chat, n.seq);
    },
    // Make it: a request that never started (or needed AI set up first), started now
    "now-make": async (el) => {
      const key = el.dataset.key, n = nowAt[key]; if (!n || starting[key]) return;
      const rec = recAt(n);
      if (!rec || rec.state === "starting") {
        starting[key] = true;
        const c = await call("chat_act", n.chat, n.seq, n.bi, null, true);
        if (!c.ok || !c.claimed) { delete starting[key]; delete halted[key]; if (!c.ok) toast(c.error, "error"); redrawAt(n.chat, n.seq); return; }
      }
      await startAt(n.chat, n.seq, n.bi, n.a, n.cid);
    },
    "now-retry": async (el) => {          // a job that failed: on from where it stopped (as its page's Try again)
      const n = nowAt[el.dataset.key], rec = n && recAt(n); if (!rec || !rec.id) return;
      const r = await call("plan_resume", rec.id);
      if (!r.ok) { toast(r.error, "error"); return; }
      jobState[rec.id] = { status: "queued" };
      redrawAt(n.chat, n.seq);
    },
  });

  // ------------------------------------------------------------------ browser preview (mock)
  const mockKept = {};                  // "course|key" -> the weeks a press kept (exam_chat_weeks), till its Undo
  const mockExam = (cid, name) => {
    const e = ((S.cd[cid] || {}).assessments || []).find((x) => x.key === name || x.name.toLowerCase() === String(name || "").toLowerCase());
    const kept = e && mockKept[`${cid}|${e.key}`];
    return e ? { key: e.key, name: e.name, kind: e.kind, weeks: kept || e.weeks || [], weeks_from: kept ? "chat" : e.weeks_from || "guessed", ahead: e.ahead !== false, date: (e.on || {}).date || "", listed: true } : null;
  };
  St.mocks.exam_match = (cid, name) => ({ ok: true, exam: mockExam(cid, name) });
  // (made up as exams.match reads a question: "the midterm" / "vize" is the midterm, "3. quiz" Quiz 3, "final" the final)
  St.mocks.exam_match_many = (cid, texts) => ({ ok: true, exams: (texts || []).map((x) => {
    const low = String(x || "").toLocaleLowerCase("tr").replace(/ara\s*s[ıi]nav\w*|\bvize\w*/g, "midterm");
    const all = (S.cd[cid] || {}).assessments || [];
    const q = low.match(/\bquiz\s*(\d+)|(\d+)\s*\.?\s*quiz/), kind = q ? "quiz" : /\bmidterm/.test(low) ? "midterm" : /\bfinal\b/.test(low) ? "final" : "";
    const e = kind && all.find((a) => a.kind === kind && (!q || new RegExp(`\\b${q[1] || q[2]}\\b`).test(a.name)));
    return e ? mockExam(cid, e.key) : null;
  }) });
  St.mocks.exam_chat_weeks = (cid, name, weeks) => {
    const e = mockExam(cid, name), now = nums(weeks);
    if (!e || !now.length || String(now) === String(e.weeks)) return { ok: true, exam: e, saved: false };
    mockKept[`${cid}|${e.key}`] = now;
    return { ok: true, exam: { ...e, weeks: now, weeks_from: "chat" }, saved: true, undo: {} };
  };
  St.mocks.exam_chat_weeks_saved = (cid, name, weeks) => {
    const e = mockExam(cid, name), now = nums(weeks);
    return { ok: true, exam: e, saved: !!e && !!now.length && String(now) === String(e.weeks) };
  };
  St.mocks.exam_undo_weeks = (cid, key) => { delete mockKept[`${cid}|${key}`]; return { ok: true, exam: mockExam(cid, key) }; };
  // the saved answers' started jobs, claimed once (chat.py's ChatService.act; a record is kept also for a line never
  // claimed: Change's)
  const acted = {};
  St.mocks.chat_act = (chat, seq, i, rec, pressed) => {
    const s = acted[`${chat}:${seq}`] = acted[`${chat}:${seq}`] || {};
    if (rec == null && s[i] && !(pressed && s[i].state === "starting")) return { ok: true, claimed: false };
    s[i] = rec == null ? { state: "starting" } : rec;
    // (kept with the made-up answer too, so a chat opened again has it: r4-chat)
    const c = (St.mockChats || {})[chat], m = c && c.messages.find((x) => x.seq === seq);
    if (m) m.usage = { ...(m.usage || {}), started: JSON.parse(JSON.stringify(s)) };
    return { ok: true, claimed: true, started: { ...s } };
  };
  // a made-up conversation (app.js's chat_send): "What's in Quiz 3?" ends with next steps, "Make a video plan for it"
  // starts one
  const BLOCK = (a) => "\n```ieustudia\n" + JSON.stringify(a) + "\n```";
  St.mockActAnswer = (q) => {
    const tr = t.lang && t.lang() === "tr";
    // (r4-chat) a real choice first: a question card with options; a request that names nothing: the chat's exam
    if (/help me (study|prepare)|hazırlanmama yardım/i.test(q)) {
      return (tr ? "Olur. Önce iki şey:" : "Sure. Two quick things first:")
        + BLOCK({ action: "ask", questions: [{ q: tr ? "Hangi sınav için?" : "Which exam is it for?", options: [tr ? "Quiz 3 (önerilen)" : "Quiz 3 (recommended)", tr ? "Ara sınav" : "Midterm"] },
          { q: tr ? "Ne kadar vaktin var?" : "How much time do you have?", options: [tr ? "Bir akşam" : "One evening", tr ? "Birkaç gün" : "A few days", tr ? "Bir hafta" : "A week"] }] });
    }
    if (/^\s*(make (me )?a cheatsheet|kopya kağıdı hazırla)\s*$/i.test(q)) return (tr ? "Kopya kağıdını başlatıyorum." : "Starting your cheatsheet.") + BLOCK({ action: "make", now: true, kind: "sheet" });
    if (/video\s*(study\s*)?plan|video\s*plan[ıi]|make videos|video hazırla/i.test(q)) {
      return (tr ? "Quiz 3 için video planını başlatıyorum: 3. ve 4. hafta." : "Starting your video plan for Quiz 3: weeks 3 and 4.")
        + BLOCK({ action: "video_plan", now: true, focus: "Quiz 3", weeks: [3, 4], topics: ["Bayes' theorem", "Conditional probability"], hard: "Bayes denominators", minutes: 60 });
    }
    // (w-chat) a video asked for: the app looked it up (chat.py's find_video; its cards come with mockUsage)
    if (/youtube|video for this|video var m/i.test(q)) {
      return tr ? "YouTube'da bu soruyu adım adım çözen iki video buldum:\n\n1. [Common emitter amplifier: solved example](https://www.youtube.com/watch?v=abc) (ALL ABOUT ELECTRONICS): 2:03'ten itibaren kazancı kondansatörlü hesaplıyor.\n2. [BJT small signal analysis](https://www.youtube.com/watch?v=def) (Neso Academy): h_ie'yi baştan anlatıyor."
        : "I found two videos that solve this kind of question step by step:\n\n1. [Common emitter amplifier: solved example](https://www.youtube.com/watch?v=abc) (ALL ABOUT ELECTRONICS): from 2:03 it finds the gain with the bypass capacitor.\n2. [BJT small signal analysis](https://www.youtube.com/watch?v=def) (Neso Academy): explains h_ie from the start.";
    }
    // (v501-more) the course's lookups: what a week taught, a page, the exam, the student's mistakes (made-up results
    // with mockUsage)
    if (/what did we (do|cover)|week 3 cover|3\. haftada ne|neler işlendi/i.test(q)) {
      return tr ? "3. haftada **koşullu olasılık** ve **Bayes teoremi** işlendi [Week03_Student.pdf p.4]. Quiz 3 bu haftayı kapsıyor ve 12 gün sonra.\n\nPratik testlerinde en çok **Bayes paydası**nda hata yapmışsın: önce toplam olasılığı bir ağaçla bul, sonra böl."
        : "Week 3 covered **conditional probability** and **Bayes' theorem** [Week03_Student.pdf p.4]. Quiz 3 covers this week and is in 12 days.\n\nIn your practice quizzes you missed the **Bayes denominator** most: find the total probability with a tree first, then divide.";
    }
    if (/quiz\s*3/i.test(q)) {
      return (tr ? "Hocan Quiz 3 için iki konu söyledi [P1 18:41]:\n\n1. **Bayes teoremi**\n2. **Koşullu olasılık**\n\nTahminim: bir ağaç diyagramı sorusu."
        : "Your lecturer named two topics for Quiz 3 [P1 18:41]:\n\n1. **Bayes' theorem**\n2. **Conditional probability**\n\nMy prediction: one tree-diagram question.")
        + BLOCK({ action: "video_plan", focus: "Quiz 3", weeks: [3, 4], topics: ["Bayes' theorem", "Conditional probability"] })
        + BLOCK({ action: "make", kind: "sheet", focus: "Quiz 3", weeks: [3, 4] });
    }
    return "";
  };
  // (w-chat) what the made-up answer's usage adds: the videos the app found, a note kept in the student's memory
  St.mockUsage = (q) => {
    const out = {};
    if (/youtube|video for this|video var m/i.test(q)) {
      out.tools = [{ action: "find_video", topic: "common emitter amplifier solved example", inspected: 5, videos: [
        { video: "abc", title: "Common emitter amplifier: solved example", channel: "ALL ABOUT ELECTRONICS", duration_s: 840, url: "https://www.youtube.com/watch?v=abc&t=120s" },
        { video: "def", title: "BJT small signal analysis", channel: "Neso Academy", duration_s: 610, url: "https://www.youtube.com/watch?v=def" }] }];
    }
    if (/what did we (do|cover)|week 3 cover|3\. haftada ne|neler işlendi/i.test(q)) {
      out.tools = [{ action: "taught", week: 3, found: 2 }, { action: "read_page", file: "Week03_Student.pdf", page: 4, to: 5, found: 2 },
        { action: "exam", name: "Quiz 3", found: 1 }, { action: "mistakes", focus: "Quiz 3", found: 3 },
        { action: "search", query: "Bayes denominator", found: 4 }, { action: "files", week: 3, found: 2 }];
    }
    if (/know nothing|explain every|hiçbir şey bilmiyorum/i.test(q)) {
      out.remembered = [{ id: "a1", kind: "preference", text: t.lang && t.lang() === "tr" ? "Her sembolün sıfırdan, çözülmüş örneklerle anlatılmasını istiyor" : "Wants every symbol explained from zero, with worked examples" }];
    }
    return out;
  };
})();
