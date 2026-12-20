/* IEUStudia — reasoning levels: how long the AI thinks before it answers (effort.py). Each AI's own levels by their
 * real names ("Low" … "Max" for ChatGPT and Claude, "Thinking off / on" for the offline model): a default per use in
 * Settings → AI, a small chooser wherever AI runs (the chat's composer, a new chat, study notes, plans, review
 * sheets, study packs and cheatsheets), and a calm word before a level or a request that can use a lot of the student's plan — a question once per
 * level and use, a note in the dialogs. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, A, I, esc } = St;
  const ORDER = ["low", "medium", "high", "xhigh", "max"], LOCAL = ["off", "on"], HEAVY = ["high", "xhigh", "max"];
  const CLOUD = { chat: "medium", plan: "medium", verify: "low", digest: "low" };      // effort.defaults, repeated
  const DEFAULTS = { chatgpt: CLOUD, codex: CLOUD, claude: CLOUD,
    local: { chat: "off", plan: "off", verify: "off", digest: "off" } };
  const OK_KEY = "studia-effort-ok";                 // the levels the student already said yes to (per AI and use)
  const BIG_CHAT = 60000, BIG_NOTES = 40000, BIG_PLAN = 100000, BIG_READ = 60000;       // tokens: "this reads a lot"
  const HUGE_READ = 150000;          // a question waits for a yes only above this (about 230 pages read first)

  // (5.1.0, the owner: the model and the level stay two choices, by their real names, in words that can't be mixed up)
  // a cloud level in the context "level": in Turkish it says it is how long it thinks ("Orta düşünme", as the offline
  // model's "Düşünme kapalı"), so "Sonnet · Orta düşünme" can't read as a medium Sonnet, and High and Extra high don't
  // read alike; nor is it the speech model's "Medium" (effort.py level_name says them the same way)
  const name = (v) => ({ low: t.c("level", "Low"), medium: t.c("level", "Medium"), high: t.c("level", "High"),
    xhigh: t.c("level", "Extra high"), max: t.c("level", "Max"), off: t("Thinking off"), on: t("Thinking on") }[v] || v);
  const about = (v) => ({
    low: t("Quick answers. Uses the least of your plan."),
    medium: t("Thinks a little longer. A good balance for most questions."),
    high: t("Thinks longer about hard questions: slower, and uses more of your plan."),
    xhigh: t("Thinks much longer: an answer can take minutes and uses a lot of your plan."),
    max: t("Thinks as long as it needs: the slowest, and it can use a large part of your plan's limit."),
    off: t("Answers right away."),
    on: t("Thinks first, then answers: can help with hard questions, but every answer takes longer on this PC."),
  }[v] || "");
  const prov = () => (S.system.ai || {}).provider || "";
  const heavy = (v) => HEAVY.includes(v);
  const isLocal = () => prov() === "local";
  // the levels the chosen AI (and ChatGPT model) takes, as the app reports them
  function offered() {
    const ai = S.system.ai || {}, p = prov();
    if ((ai.efforts || []).length) return ai.efforts;
    return p === "local" ? LOCAL : p === "claude" ? ORDER : p === "chatgpt" || p === "codex" ? ["low", "medium", "high"] : [];
  }
  function nearest(v, ok = offered()) {  // as effort.nearest: the level, else the nearest lighter one it takes
    const vocab = isLocal() ? LOCAL : ORDER;
    if (!ok.length || ok.includes(v)) return v;
    const lighter = ok.filter((x) => vocab.indexOf(x) <= Math.max(0, vocab.indexOf(v)));
    return lighter.length ? lighter[lighter.length - 1] : ok[0];
  }
  const setting = (use) => { const p = prov(); return nearest(((S.settings || {}).ai_effort || {})[`${p}.${use}`] || (DEFAULTS[p] || {})[use] || "low"); };
  const usable = () => offered().length > 0;

  // ---- asking once before a heavy level
  function acked() { try { return JSON.parse(localStorage.getItem(OK_KEY) || "[]"); } catch (e) { return []; } }
  function ack(key) { try { localStorage.setItem(OK_KEY, JSON.stringify([...new Set([...acked(), key])])); } catch (e) { /* asked again next time */ } }
  const WHY = () => ({
    chat: t("It applies to your chats and study notes until you change it."),
    here: t("It applies to the next questions in this chat."),
    plan: t("Videos, study guides and cheatsheets make several long requests."),
    verify: t("Checking videos sends many requests, each one at this level."),
    digest: t("The weekly digest is a short summary: a light level is plenty."),
  });
  // resolves true when the student keeps the level (asked only the first time for this AI, use and level)
  function confirmHeavy(use, v, extra, prev) {
    const key = `${prov()}.${use}.${v}`;
    if (!heavy(v) || acked().includes(key)) return Promise.resolve(true);
    return new Promise((done) => {
      St.modal(`<h2>${I("alert")} ${t("Use {level} reasoning?", { level: name(v) })}</h2>
        <p class="lead">${esc(about(v))}</p>
        <div class="callout info">${I("info")}<div>${esc(WHY()[use] || "")}${extra ? `<br>${extra}` : ""}</div></div>
        <div class="actions"><button class="btn" data-act="eff-no">${t("Keep {level}", { level: name(prev || setting(use)) })}</button>
          <button class="btn primary" data-act="eff-yes" autofocus>${t("Use {level}", { level: name(v) })}</button></div>`);
      St.onModalClose = () => done(false);            // Escape or a click outside: the level stays as it was
      window.__eff = { yes: () => { ack(key); done(true); St.closeModal(); }, no: () => St.closeModal() };
    });
  }

  // ---- Settings → AI: the model (Claude) and the reasoning level of each use
  const USES = () => [["chat", t("Chat and study notes"), t("Ask, study notes, exam focus and flashcards."), "ai_model"],
    ["plan", t("Videos, study guides and cheatsheets"), t("What you make with Make."), "plan_model"],
    ["verify", t("Checking videos"), t("Many small checks: a light setting is plenty."), "verify_model"],
    ["digest", t("Weekly digest"), t("The short written summary of your week."), "ai_model_light"]];
  // (the same words as the chat's model menu, app.js MODELS: "heavy" was also what the warnings call a level)
  const MODELS = () => [["haiku", t("Haiku (lightest)")], ["sonnet", t("Sonnet (recommended)")], ["opus", t("Opus (best, uses the most)")]];
  const levelSel = (use, value, attrs) => `<select class="input eff-sel" ${attrs} title="${esc(t("Reasoning: how long the AI thinks before it answers"))}">${offered().map((v) =>
    `<option value="${v}" ${v === value ? "selected" : ""}>${esc(name(v))}</option>`).join("")}</select>`;
  // ``part``: "main" the chat's row (Settings → AI), "adv" the other uses (its Advanced), none all of them
  St.aiLevelsHTML = (sys, s, part) => {
    const ai = sys.ai || {}, p = ai.provider;
    if (!ai.available || !usable()) return "";
    const claude = p === "claude", local = p === "local";
    const row = (title, d, ctl) => `<div class="set-row"><div class="txt"><div class="t">${title}</div><div class="d">${d}</div></div>${ctl}</div>`;
    const model = (key, opts) => `<select class="input" style="width:218px" data-act="set-sel" data-key="${key}">${opts.map(([v, l]) => `<option value="${v}" ${s[key] === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
    const intro = `<div class="eff-intro dim sm">${I("info", "xs")}<span>${local ? t("Thinking on lets the offline model think before it answers: sometimes better on hard questions, but slower.")
      : t("Higher levels think longer: slower, and they use more of your plan.")}</span></div>`;
    const wanted = (use) => (part === "main" ? use === "chat" : part === "adv" ? use !== "chat" : true);
    return (part === "adv" ? "" : intro) + USES().filter(([use]) => (!local || use === "chat") && wanted(use)).map(([use, title, d, key]) => {
      const models = use === "plan" ? [["", t("Same as chat")], ...MODELS()] : use === "chat" ? MODELS() : MODELS().slice(0, 2);
      const lvl = claude && use === "digest" ? "" : levelSel(use, setting(use), `data-act="eff-set" data-use="${use}"`);
      return row(title, d, `<div class="eff-pair">${claude ? model(key, models) : ""}${lvl}</div>`);
    }).join("");
  };

  // Home, once: 5.0 moved Claude's saved Low to Medium for chats and plans (effort.raise_claude keeps the mark)
  St.effortRaised = () => (prov() === "claude" && (S.settings || {}).claude_raised === "new"
    ? `<div class="callout info eff-raised">${I("info")}<div class="grow">${esc(t("Claude now thinks a bit longer before answering. Change it in Settings."))}</div><button class="btn ghost sm" data-act="eff-raised-ok">${t("Got it")}</button></div>` : "");

  // ---- a chooser in a dialog (a new chat, study notes, a plan): starts at the setting, a note when it is heavy
  const picks = {}, info = {};
  function noteHTML(ctx) {
    const x = info[ctx] || {}, v = picks[ctx] || setting(x.use), out = [];
    // why it adds up: the dialog's own words (a quiz is one request: none), else the use's
    const why = x.why != null ? x.why : x.use === "plan" || x.use === "verify" ? WHY()[x.use] : "";
    if (heavy(v)) out.push(`<b>${esc(name(v))}:</b> ${esc(about(v))}${why ? ` ${esc(why)}` : ""}`);
    if (x.big) out.push(x.big);
    return out.length ? `<div class="callout warning eff-note">${I("alert")}<div>${out.join("<br>")}</div></div>` : "";
  }
  // ``initial``: the level to start at ("" = the setting); ``more``: {big: a note about a large request, attrs, why:
  // the sentence that says why a heavy level adds up here ("" for none; else the use's)}
  St.effortField = (ctx, use, initial, more) => {
    if (!usable()) return "";
    const fresh = !document.querySelector(`[data-eff-ctx="${ctx}"]`);        // a dialog just opened (not drawn again)
    if (fresh) picks[ctx] = initial && offered().includes(initial) ? initial : "";
    info[ctx] = { use, ...(more || {}) };
    const v = picks[ctx] || setting(use), def = setting(use);
    // (M6, 5.1.0: the video checks' own level stays, said as what it is for, beside the plan's)
    const label = use === "verify" ? t("Reasoning while it checks the videos it found") : isLocal() ? t("Thinking") : t("Reasoning");
    return `<div class="cp-opt eff-opt" data-eff-ctx="${ctx}"><div class="t">${label}</div>
      <select class="input eff-sel" data-act="eff-pick" data-ctx="${ctx}" ${(more || {}).attrs || ""} title="${esc(about(v))}">${offered().map((x) =>
        `<option value="${x}" ${x === v ? "selected" : ""}>${esc(x === def ? t("{level} (default)", { level: name(x) }) : name(x))}</option>`).join("")}</select>
      <div class="eff-note-slot" id="eff-note-${ctx}">${noteHTML(ctx)}</div></div>`;
  };
  // a small chooser beside a button (the weekly digest's summary): kept while the page is drawn again, asked once
  // before a heavy level as the chat's chip
  St.effortInline = (ctx, use) => {
    if (!usable()) return "";
    info[ctx] = { use };
    const v = picks[ctx] && offered().includes(picks[ctx]) ? picks[ctx] : setting(use);
    return `<label class="eff-chip ${heavy(v) ? "hot" : ""}" id="eff-inline-${ctx}" title="${esc(t("Reasoning: how long {ai} thinks before it answers", { ai: St.aiName() }))}\n${esc(name(v))}: ${esc(about(v))}">${I(isLocal() ? "cpu" : "ai", "xs")}
      <select data-act="eff-inline" data-ctx="${ctx}" aria-label="${esc(t("Reasoning"))}">${offered().map((x) =>
        `<option value="${x}" ${x === v ? "selected" : ""}>${esc(name(x))}</option>`).join("")}</select></label>`;
  };
  St.effortPick = (ctx) => picks[ctx] || "";             // what the student chose in that dialog ("" = the setting)
  // a dialog's note about its large request, said again when its estimate comes (the new chat: the app's own count)
  St.effortNote = (ctx, big) => {
    if (!info[ctx]) return;
    info[ctx].big = big;
    const slot = document.getElementById(`eff-note-${ctx}`); if (slot) slot.innerHTML = noteHTML(ctx);
  };
  St.effortName = name;
  // the AI saved with what it wrote (ai.model_label, in English for the exported files: "Claude Haiku, low effort",
  // "ChatGPT, medium reasoning", "Offline model"), said in the page's language
  const LEVEL_OF = { low: "low", medium: "medium", high: "high", "extra high": "xhigh", max: "max", "thinking off": "off", "thinking on": "on" };
  const lower = (s) => s.toLocaleLowerCase(t.lang() === "tr" ? "tr" : "en");
  St.modelLabel = (label) => {
    const s = String(label || "");
    let m = /^ChatGPT, (.+) reasoning$/.exec(s);
    if (m && LEVEL_OF[m[1]]) return t("ChatGPT, {level} reasoning", { level: lower(name(LEVEL_OF[m[1]])) });
    m = /^Claude (\w+), (.+) effort$/.exec(s);
    if (m && LEVEL_OF[m[2]]) return t("Claude {model}, {level} effort", { model: m[1], level: lower(name(LEVEL_OF[m[2]])) });
    return s === "Offline model" ? t("Offline model") : s;
  };
  // notes about a large request, for the dialogs to show with their estimate
  St.effortBig = {
    chat: (tokens, whole) => [tokens >= BIG_CHAT ? t("A lot to read: about {k}. Pick fewer lectures in Change.", { k: St.pagesOf(tokens) }) : "",
      whole ? t("Whole course: each question uses more of your plan.") : ""].filter(Boolean).join("<br>"),
    notes: (tokens) => (tokens >= BIG_NOTES ? t("A long lecture: about {k} to read. Without the slide images it uses less.", { k: St.pagesOf(tokens) }) : ""),
    // "Read everything" (chatfiles.js): what reading the pages that don't fit whole takes, before the first answer
    read: (rd) => (rd && rd.batches && (rd.tokens || 0) >= BIG_READ ? t.n(rd.batches, "Reading everything is a lot: about {k} before the answer. Later questions reuse the notes.", "Reading everything is a lot: about {k} before the answer. Later questions reuse the notes.", { k: St.pagesOf(rd.tokens), n: t.num(rd.batches) }) : ""),
  };
  // asked once (for this AI) before a large "Read everything": when the student turns it on, and before a question of
  // a chat where it is on by itself (``send``) only when the reading is huge: below that the chat decides quietly and
  // its line above the box says so (Change turns it off). Resolves true (read), false (don't) or, for ``send``, null
  // when the dialog was closed (nothing is sent)
  St.confirmRead = (rd, opts = {}) => {
    const key = `${prov()}.read`, send = !!opts.send;
    if (!rd || !rd.on && send || !rd.batches || (rd.tokens || 0) < (send ? HUGE_READ : BIG_READ) || acked().includes(key)) return Promise.resolve(true);
    return new Promise((done) => {
      let said = null;
      St.modal(`<h2>${I("alert")} ${t.n(rd.pages || 0, "Read {n} page first?", "Read {n} pages first?")}</h2>
        <p class="lead">${t("It uses a lot of your plan once. Later questions cost little.")}</p>
        <div class="actions"><button class="btn" data-act="eff-no">${send ? t("Answer without them") : t("Not now")}</button>
          <button class="btn primary" data-act="eff-yes" autofocus>${t("Read them first")}</button></div>`);
      St.onModalClose = () => done(said != null ? said : send ? null : false);
      window.__eff = { yes: () => { ack(key); said = true; St.closeModal(); }, no: () => { said = false; St.closeModal(); } };
    });
  };
  // the footer of the plan dialog and of the study pack / cheatsheet dialog (studypack.js): a large plan, the long
  // writing of a review sheet, and a pack or sheet whose many requests each think longer at a heavy level
  St.effortCostNote = (est, scope) => {
    if (!est || !usable()) return "";
    const read = (est.main_input || 0) + (est.verify_input || 0), out = [], kind = (scope || {}).kind;
    const level = nearest((scope || {}).effort || setting("plan"));
    if (kind === "quiz") {                     // one request
      if (heavy(level)) out.push(t("At {level} reasoning it also thinks longer, so it uses more than this estimate.", { level: name(level) }));
    } else if (kind === "pack" || kind === "sheet") {
      if (kind === "sheet" && read >= BIG_PLAN) out.push(t("This cheatsheet reads a lot: about {k} in all. Fewer weeks or files use less.", { k: St.pagesOf(read) }));
      if (heavy(level)) out.push(t("At {level} reasoning every one of its requests also thinks longer, so it uses more than this estimate.", { level: name(level) }));
    } else if (kind === "prep") out.push(t("A study guide is long: about {k} written, after about {r} read.", { k: St.pagesOf(est.main_output || 0), r: St.pagesOf(read) }));
    else if (read >= BIG_PLAN) out.push(t("This reads a lot: about {k} in all. Fewer weeks use less.", { k: St.pagesOf(read) }));
    return out.length ? `<div class="eff-cost dim sm">${I("alert", "xs")} ${out.join(" ")}</div>` : "";
  };

  // ---- the chat's composer: the level of the next questions, among those the chat's model takes (ChatGPT's models
  // differ: chatauto.js knows the chat's)
  const chatOffered = () => (St.chatModelLevels && St.chatModelLevels()) || offered();
  const chatLevel = () => { const d = S.chat.draft, c = S.chat.data; const v = d ? d.effort : c && c.effort; return nearest(v || setting("chat"), chatOffered()); };
  St.effortChip = () => {
    if (!usable() || (!S.chat.draft && !S.chat.data)) return "";
    const v = chatLevel(), ai = St.aiName();
    return `<label class="eff-chip ${heavy(v) ? "hot" : ""}" id="eff-chip" title="${esc(t("Reasoning: how long {ai} thinks before it answers", { ai }))}\n${esc(name(v))}: ${esc(about(v))}">${I(isLocal() ? "cpu" : "ai", "xs")}
      <select data-act="eff-chip" aria-label="${esc(t("Reasoning"))}">${chatOffered().map((x) => `<option value="${x}" ${x === v ? "selected" : ""}>${esc(name(x))}</option>`).join("")}</select></label>`;
  };
  const redrawChip = () => { const el = document.getElementById("eff-chip"); if (el) el.outerHTML = St.effortChip(); };
  // the composer's one "Sonnet · Medium" menu (chatauto.js): this chat's level and the levels this AI takes
  St.effortChat = () => (usable() && (S.chat.draft || S.chat.data) ? { level: chatLevel(), levels: chatOffered(), name, about } : null);

  Object.assign(A, {
    "eff-yes": () => window.__eff && window.__eff.yes(),
    "eff-no": () => window.__eff && window.__eff.no(),
    "eff-raised-ok": async () => {
      const r = await St.call("update_settings", { claude_raised: "done" });
      if (!r.ok) { St.toast(r.error, "error"); return; }
      S.settings = r.settings; St.renderView();
    },
    "eff-set": async (el) => {                         // Settings
      const use = el.dataset.use, v = el.value;
      if (!(await confirmHeavy(use, v))) { if (S.view.name === "settings") St.renderView(); return; }
      const all = { ...((S.settings || {}).ai_effort || {}), [`${prov()}.${use}`]: v };
      const r = await St.call("update_settings", { ai_effort: all });
      if (!r.ok) { St.toast(r.error, "error"); return; }
      S.settings = r.settings;
      if (S.view.name === "settings") St.renderView();
    },
    "eff-pick": (el) => {                              // a dialog: noted there, nothing asked
      const ctx = el.dataset.ctx;
      picks[ctx] = el.value;
      el.title = about(el.value);
      const slot = document.getElementById(`eff-note-${ctx}`); if (slot) slot.innerHTML = noteHTML(ctx);
    },
    "eff-inline": async (el) => {
      const ctx = el.dataset.ctx, use = (info[ctx] || {}).use, v = el.value;
      if (await confirmHeavy(use, v, "", picks[ctx] || setting(use))) picks[ctx] = v;
      const box = document.getElementById(`eff-inline-${ctx}`); if (box) box.outerHTML = St.effortInline(ctx, use);
    },
    "eff-chip": async (el) => {
      const v = el.value, d = S.chat.draft, c = S.chat.data;
      const extra = !d && c && c.context_tokens ? t("Each question here sends about {k} of lectures.", { k: St.pagesOf(c.context_tokens) }) : "";
      if (!(await confirmHeavy("here", v, extra, chatLevel()))) { redrawChip(); return; }
      if (d) { d.effort = v; redrawChip(); return; }
      if (!c) return;
      const r = await St.call("chat_update", c.id, { effort: v });
      if (!r.ok) { St.toast(r.error, "error"); redrawChip(); return; }
      c.effort = r.chat.effort; redrawChip();
      if (c.messages.length && prov() === "claude") St.toast(t("Next answers use {level} reasoning. {ai} reads the lectures again once.", { level: name(v), ai: St.aiName() }), "info");
    },
  });
})();
