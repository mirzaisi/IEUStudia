/* IEUStudia — the Calendar page: the term's quizzes, midterms and finals, IEULearn's assignment deadlines, class days
 * (with make-up and cancelled classes) and your own entries, in a month view and as a list (agenda.py builds them).
 * Each item says how sure its date is and opens where it comes from. Also the reminders' timing, the .ics file, and
 * what Home's Coming up and a course's Coming up strip add from it. Plugs into app.js through window.Studia. */
(function () {
  "use strict";
  const St = window.Studia;
  const { S, call, esc, I, SPIN, toast, go, renderView, A } = St;
  const $ = (s, el = document) => el.querySelector(s);
  const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { /* private mode */ } return null; };
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const day = (s) => new Date(`${s}T00:00:00`);
  const add = (s, n) => { const d = day(s); d.setDate(d.getDate() + n); return iso(d); };
  const monday = (s) => { const d = day(s); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return iso(d); };
  const loc = () => (t.lang() === "tr" ? "tr" : "en-GB");
  const monthName = (ym) => new Intl.DateTimeFormat(loc(), { month: "long", year: "numeric" }).format(day(`${ym}-01`));
  const dm = (s) => t.date(s, "dm"), dmw = (s) => t.date(s, "dmw");
  const span = (a, b) => (a === b ? dm(a) : `${dm(a)} – ${dm(b)}`);

  // view: "month" | "list"; month: "YYYY-MM" shown; sel: the day picked in the month; only: one course; off: the kinds hidden
  S.cal = { data: null, loading: null, view: store("studia-cal-view") === "list" ? "list" : "month", month: "", sel: "", only: "", off: new Set(), past: false };
  const GROUPS = { exams: ["quiz", "midterm", "final", "exam"], deadlines: ["assignment"], classes: ["class", "makeup", "cancelled"], mine: ["own"] };
  const groupOf = (k) => Object.keys(GROUPS).find((g) => GROUPS[g].includes(k)) || "";

  async function load(quiet) {
    if (S.cal.loading) return S.cal.loading;
    S.cal.loading = (async () => {
      const r = await call("calendar");
      S.cal.loading = null;
      if (!r.ok) { if (!quiet) toast(r.error, "error"); return; }
      take(r);
    })();
    return S.cal.loading;
  }
  function take(r) {
    const soonKey = () => JSON.stringify(St.calSoon().map((x) => [x.id, x.when]));
    const before = soonKey(), classes = (d) => JSON.stringify(((d || {}).items || []).filter((x) => x.kind === "class").map((x) => [x.id, x.date, x.time]));
    const had = classes(S.cal.data);
    S.cal.data = r;
    if (!S.cal.month) S.cal.month = r.today.slice(0, 7);
    if (!S.cal.sel) S.cal.sel = r.today;
    if (S.view.name === "calendar") { renderView(); focusItem(); }
    else if (S.view.name === "home" && (soonKey() !== before || classes(r) !== had)) renderView();     // its Next or its week's classes changed
  }

  // ------------------------------------------------------------------ what an item is, in words
  const courseOf = (it) => (it.course_id ? St.findCourse(it.course_id) : null);
  const hueOf = (it) => { const c = courseOf(it); return c && St.hue ? St.hue(c) : null; };
  const hueAttr = (it) => { const h = hueOf(it); return h == null ? "" : ` style="--h:${h}"`; };
  function kindLabel(it) {
    const lab = it.class_kind === "lab";
    return ({ quiz: t("Quiz"), midterm: t("Midterm"), final: t("Final"), exam: t("Exam"), assignment: t("Assignment"),
      class: lab ? t("Lab") : t("Lecture"), makeup: lab ? t("Make-up lab") : t("Make-up class"),
      cancelled: lab ? t("No lab") : t("No class"), own: t("Your entry"), holiday: t("Public holiday") })[it.kind] || "";
  }
  function title(it) {
    if (["class", "makeup", "cancelled", "holiday"].includes(it.kind)) return kindLabel(it);
    return it.title || kindLabel(it);
  }
  const ICON = { quiz: "target", midterm: "cap", final: "cap", exam: "cap", assignment: "file-text", class: "video", makeup: "plus", cancelled: "ban", own: "bookmark", holiday: "sun" };
  function sureLabel(it) {
    return ({ exact: t("Exact time from IEULearn"), ieulearn_day: t("Day from IEULearn: the time is on IEULearn"), day: t("Day from an announcement"),
      week: t("Week from an announcement"), syllabus: t("Week from the syllabus"), announced: t("From an announcement"), set: t("The day you set on its page"),
      recorded: t("Recorded on Panopto"), schedule: t("Usual class time"), yours: t("Your entry"), holiday: t("No classes") })[it.sure] || "";
  }
  const blocksText = (it) => ((it.blocks && it.blocks.length ? it.blocks : it.time ? [[it.time, it.end_time || ""]] : []).map(([a, b]) => (b ? `${a}–${b}` : a)).join(" · "));
  // when it is, for a week's item: the class days it may be on, or the week's days
  const weekWhen = (it) => (it.days && it.days.length && it.days.length <= 2 ? t.list(it.days.map(dmw), "disjunction") : span(it.week.start, it.week.end));
  function stateLabel(it) {
    if (it.kind !== "assignment") return "";
    if (it.done) return it.state === "graded" ? t("Graded") : t("Sent");
    return "";
  }
  const isPast = (it, today, now) => {
    const last = it.date || (it.week && it.week.end) || "";
    if (!last) return false;
    if (last !== today) return last < today;
    return it.kind === "assignment" || it.kind === "own" ? !!it.time && it.time <= now : it.kind === "class" && !!it.end_time && it.end_time <= now;
  };
  const shown = (it) => it.kind === "holiday" || ((!S.cal.only || it.course_id === S.cal.only) && !S.cal.off.has(groupOf(it.kind)));
  function srcTip(it) {
    const s = it.source || {};
    return s.type === "announcement" ? t("Open the announcement") : s.type === "url" ? t("Open it on IEULearn") : s.type === "syllabus" ? t("Open the syllabus")
      : s.type === "day" ? (it.transcribed ? t("Read the transcript") : t("Open the course's lectures")) : s.type === "week" ? t("Show this week of the course")
      : s.type === "entry" ? t("Change this entry") : "";
  }
  const srcIcon = (it) => ({ announcement: "megaphone", url: "external", syllabus: "book", day: "file-text", week: "calendar", entry: "pencil" })[(it.source || {}).type] || "";

  // ------------------------------------------------------------------ the list (also the picked day under the month)
  function rowHTML(it, today, now) {
    const past = isPast(it, today, now), state = stateLabel(it);
    const when = it.date ? `<b>${esc(dmw(it.date))}</b><span>${esc(it.kind === "class" ? "" : it.time || "")}</span>`
      : `<b>${it.week.no ? esc(t("Week {n}", { n: it.week.no })) : esc(dm(it.week.start))}</b><span>${esc(span(it.week.start, it.week.end))}</span>`;
    const meta = [sureLabel(it), it.date ? "" : it.kind === "quiz" && it.days && it.days.length ? t("in class on {days}", { days: weekWhen(it) }) : "",
      it.kind === "class" ? blocksText(it) : "", it.makeup ? t("make-up class") : "",
      it.kind === "own" && it.note ? it.note : "", ["makeup", "cancelled"].includes(it.kind) && it.note ? `“${it.note}”` : ""].filter(Boolean);
    const plan = ["quiz", "midterm", "final", "exam"].includes(it.kind) && !!it.course_id && !past;     // ("exam": a syllabus's week)
    const key = it.key || "";         // (its key, as the Exam room has it: agenda.py)
    const acts = [plan ? `<button class="btn sm" data-act="ready-open" data-cid="${esc(it.course_id)}"${key ? ` data-key="${esc(key)}"` : ""} data-name="${esc(it.title)}" title="${esc(t("Open its page"))}">${I("cap", "sm")} ${t("Open")}</button>` : "",
      it.kind === "own" ? `<button class="btn ghost icon sm" data-act="cal-del" data-id="${esc(it.entry_id)}" title="${t("Delete this entry")}">${I("x", "sm")}</button>` : "",
      srcIcon(it) ? `<button class="btn ghost icon sm" data-act="cal-open" data-id="${esc(it.id)}" title="${esc(srcTip(it))}">${I(srcIcon(it), "sm")}</button>` : ""].join("");
    return `<div class="cal-item k-${esc(it.kind)} s-${esc(it.sure)} ${past ? "past" : ""} ${it.done ? "done" : ""} ${it.date === today ? "today" : ""} ${it.course_id ? "" : "nocourse"}" data-item="${esc(it.id)}"${hueAttr(it)}>
      <div class="ci-when">${when}</div>
      <div class="ci-ico">${I(ICON[it.kind] || "calendar", "sm")}</div>
      <div class="ci-main"><div class="ci-title">${it.code ? `<span class="ci-code">${esc(it.code)}</span>` : ""}<span class="ci-name">${esc(title(it))}</span>
          ${it.kind === "assignment" ? `<span class="ci-kind">${t("due")}${it.time ? ` ${esc(it.time)}` : ""}</span>` : ""}
          ${state ? `<span class="pill done">${I("check")}${esc(state)}</span>` : ""}</div>
        ${meta.length ? `<div class="ci-meta">${meta.map(esc).join(" · ")}</div>` : ""}</div>
      <div class="ci-acts">${acts}</div></div>`;
  }
  // a day's classes: one line with each course's times (seven courses' classes would fill the list otherwise)
  function classesRowHTML(date, cls, today, now) {
    const past = date < today;
    return `<div class="cal-item k-class cal-classes ${past ? "past" : ""} ${date === today ? "today" : ""}">
      <div class="ci-when"><b>${esc(dmw(date))}</b><span></span></div><div class="ci-ico">${I("video", "sm")}</div>
      <div class="ci-main"><div class="ci-cls">${cls.map((it) => `<button class="cal-cls-chip ${isPast(it, today, now) ? "past" : ""} ${it.sure === "schedule" ? "usual" : ""}" data-act="cal-open" data-id="${esc(it.id)}" title="${esc(`${it.code} · ${kindLabel(it)} · ${blocksText(it)} · ${sureLabel(it)}${it.makeup ? " · " + t("make-up class") : ""}`)}"${hueAttr(it)}>
          <b>${esc(it.code)}</b>${it.class_kind === "lab" ? ` ${esc(t("Lab"))}` : ""} <span>${esc(blocksText(it))}</span></button>`).join("")}</div></div><div class="ci-acts"></div></div>`;
  }
  function itemsHTML(list, today, now) {      // one day's (or one week's) items, its classes on one line
    const cls = list.filter((it) => it.kind === "class");
    const rest = list.filter((it) => it.kind !== "class");
    const byDate = {};
    cls.forEach((it) => { (byDate[it.date] = byDate[it.date] || []).push(it); });
    const rows = rest.map((it) => ({ key: (it.date || it.week.start) + (it.date ? "1" : "0") + (it.time || ""), html: rowHTML(it, today, now) }))
      .concat(Object.entries(byDate).map(([d, xs]) => ({ key: `${d}1~`, html: classesRowHTML(d, xs, today, now) })));
    return rows.sort((a, b) => (a.key < b.key ? -1 : a.key > b.key ? 1 : 0)).map((r) => r.html).join("");
  }
  function listHTML(items, today, now) {
    const weeks = new Map();
    for (const it of items) {
      const m = monday(it.date || anchor(it));
      if (!weeks.has(m)) weeks.set(m, []);
      weeks.get(m).push(it);
    }
    const thisMon = monday(today), keys = [...weeks.keys()].sort();
    const earlier = keys.filter((k) => k < thisMon);
    let h = earlier.length ? `<div class="cal-earlier"><button class="btn ghost sm" data-act="cal-past">${I(S.cal.past ? "chevron-up" : "chevron-down", "sm")} ${S.cal.past ? t("Hide earlier weeks") : t.n(earlier.length, "Show {n} earlier week", "Show {n} earlier weeks")}</button></div>` : "";
    for (const k of keys) {
      if (k < thisMon && !S.cal.past) continue;
      const label = k === thisMon ? t("This week") : k === add(thisMon, 7) ? t("Next week") : "";
      h += `<div class="cal-week-group ${k === thisMon ? "now" : ""} ${k < thisMon ? "past" : ""}"><div class="cal-wg-head">${label ? `<b>${esc(label)}</b> · ` : ""}${esc(span(k, add(k, 6)))}</div>
        <div class="card cal-list">${itemsHTML(weeks.get(k), today, now)}</div></div>`;
    }
    return h || St.emptyHTML("calendar", t("Nothing here"), t("Nothing matches what is shown. Turn the kinds above back on."));
  }

  // ------------------------------------------------------------------ the month
  const anchor = (it) => add(it.week.start, 3);         // a week's item sits in the calendar week that has most of it
  const toneCls = (it) => (hueOf(it) == null ? "" : "tone");
  // an item inside its day: the title, then its course (and time); an exam is a block in its course's colour
  function chipHTML(it, today, now, d) {
    const past = isPast(it, today, now);
    // (a week's quiz on one of two class days: the other one on a line of its own, "or Wed 23")
    const dw = (x) => (t.lang() === "tr" ? `${+x.slice(8)} ${t.date(x, "weekday")}` : `${t.date(x, "weekday")} ${+x.slice(8)}`);
    const or = it.date ? [] : orDays(it), others = or.length ? t("or {days}", { days: t.list(or.map(dw), "disjunction") }) : "";
    const tip = `${it.code ? it.code + " · " : ""}${title(it)}${it.time ? " · " + it.time : ""}${others ? " · " + others : ""} · ${sureLabel(it)}`;
    const sub = [it.code, it.kind === "class" ? "" : it.time].filter(Boolean).join(" · ");
    return `<button class="cal-chip ${toneCls(it)} k-${esc(it.kind)} s-${esc(it.sure)} ${past ? "past" : ""} ${it.done ? "done" : ""} ${it.course_id ? "" : "nocourse"}" data-act="cal-pick" data-id="${esc(it.id)}"${d ? ` data-date="${esc(d)}"` : ""} title="${esc(tip)}"${hueAttr(it)}>
      <b class="ct">${esc(title(it))}${it.done ? I("check", "xs") : ""}</b>${sub ? `<small>${esc(sub)}</small>` : ""}${others ? `<small class="cal-or">${esc(others)}</small>` : ""}</button>`;
  }
  // a week's item (only its week is known) goes, dashed, on the first class day it may be on ("or Thu 17" on it: two
  // copies looked like two quizzes), or on its week's first day
  const mayDays = (it) => (it.days || []).filter((d) => d >= it.week.start && d <= it.week.end);
  const weekDays = (it) => { const ds = mayDays(it); return ds.length ? [ds[0]] : [it.week.start]; };
  const orDays = (it) => mayDays(it).slice(1);
  const clsTip = (it) => `${it.code} · ${kindLabel(it)} · ${blocksText(it)}${it.makeup ? " · " + t("make-up class") : ""}`;
  function monthHTML(items, today, now) {
    const ym = S.cal.month, start = monday(`${ym}-01`);
    const lastDay = iso(new Date(+ym.slice(0, 4), +ym.slice(5, 7), 0));
    const byDate = {}, byWeek = {};
    for (const it of items) {
      if (it.date) (byDate[it.date] = byDate[it.date] || []).push(it);
      else weekDays(it).forEach((d) => { (byWeek[d] = byWeek[d] || []).push(it); });
    }
    const heads = [0, 1, 2, 3, 4, 5, 6].map((i) => `<div class="cal-wd">${esc(t.date(add(start, i), "weekday"))}</div>`).join("");
    let rows = "";
    for (let m = start; m <= lastDay; m = add(m, 7)) {
      const now7 = today >= m && today <= add(m, 6);
      const cells = [0, 1, 2, 3, 4, 5, 6].map((i) => {
        const d = add(m, i), list = byDate[d] || [];
        const hol = list.find((x) => x.kind === "holiday");
        const ev = list.filter((x) => !["class", "holiday"].includes(x.kind)).concat(byWeek[d] || []);
        const cls = list.filter((x) => x.kind === "class");
        const more = Math.max(0, ev.length - 3), n = list.length + (byWeek[d] || []).length;
        const label = `${t.date(d, "long")}${n ? " · " + t.n(n, "{n} item", "{n} items") : ""}`;
        return `<div class="cal-cell ${d.slice(0, 7) !== ym ? "out" : ""} ${d === today ? "today" : ""} ${d < today ? "past" : ""} ${d === S.cal.sel ? "sel" : ""} ${hol ? "holiday" : ""} ${ev.length ? "has-ev" : ""}"
            data-act="cal-day" data-date="${d}">
          <div class="cal-dn"><button type="button" class="cal-dn-b" data-act="cal-day" aria-label="${esc(label)}" aria-pressed="${d === S.cal.sel}"${d === today ? ' aria-current="date"' : ""}><span>${+d.slice(8)}</span></button>${hol ? `<em>${esc(t("Holiday"))}</em>` : ""}</div>
          ${ev.length ? `<div class="cal-evs">${ev.slice(0, 3).map((it) => chipHTML(it, today, now, d)).join("")}${more ? `<span class="cal-more">${esc(t("+{n} more", { n: more }))}</span>` : ""}</div>` : ""}
          ${cls.length ? `<div class="cal-dots">${cls.map((it) => `<span class="cal-dot ${toneCls(it)} ${it.sure === "schedule" ? "usual" : ""}" title="${esc(clsTip(it))}"${hueAttr(it)}><i></i><small>${esc(it.time || "")}</small><b>${esc(it.code)}</b></span>`).join("")}</div>` : ""}
          ${cls.length && ev.length ? `<div class="cal-cls-more" title="${esc(cls.map(clsTip).join("\n"))}">${cls.map((it) => `<i class="${toneCls(it)}"${hueAttr(it)}></i>`).join("")}<span>${esc(t.n(cls.length, "+{n} class", "+{n} classes"))}</span></div>` : ""}
        </div>`;
      }).join("");
      rows += `<div class="cal-row ${now7 ? "now" : ""}"><div class="cal-days">${cells}</div></div>`;
    }
    const sel = S.cal.sel, picked = items.filter((it) => it.date === sel || (!it.date && it.week.start <= sel && sel <= it.week.end));
    // the picked day: under the month, or beside it on a wide window
    return `<div class="cal-split"><div class="card cal-month"><div class="cal-wds">${heads}</div>${rows}</div>
      <div class="cal-side"><div class="cal-day-head">${I("calendar", "sm")} <b>${esc(t.date(sel, "long"))}</b>${sel === today ? ` <span class="pill now">${t("today")}</span>` : ""}
        <span class="spacer"></span><button class="btn ghost sm" data-act="cal-new" data-date="${esc(sel)}">${I("plus", "sm")} ${t("Add on this day")}</button></div>
      <div class="card cal-list">${picked.length ? itemsHTML(picked, today, now) : `<div class="dim cal-none">${t("Nothing on this day.")}</div>`}</div>${soonHTML(items, today, now)}</div></div>`;
  }
  // beside the month on a wide window, under the picked day: the quizzes, exams and deadlines still ahead, nearest
  // first, each on a date tile in its course's colour (as Home's Coming up), a week's exam on its week's first day
  const SOON_MAX = 5;
  function soonHTML(items, today, now) {
    const rel = (d) => { const n = Math.round((new Date(d + "T00:00:00") - new Date(today + "T00:00:00")) / 864e5); return n === 0 ? t("today") : n === 1 ? t("tomorrow") : t.n(n, "in {n} day", "in {n} days"); };
    const cap = (s) => s.charAt(0).toLocaleUpperCase(t.lang() === "tr" ? "tr" : "en") + s.slice(1);
    const list = items.filter((it) => !["class", "holiday", "own", "makeup", "cancelled"].includes(it.kind) && !it.done && !isPast(it, today, now)
      && (it.date ? it.date >= today : it.week && it.week.end >= today)).map((it) => ({ it, d: it.date || (it.week.start > today ? it.week.start : today) }))
      .sort((a, b) => a.d.localeCompare(b.d)).slice(0, SOON_MAX);
    if (!list.length) return "";
    const row = ({ it, d }) => `<button class="cal-soon-row ${toneCls(it)}" data-act="cal-pick" data-id="${esc(it.id)}"${hueAttr(it)}>
        <span class="h5-date"><small>${esc(t.date(d, "weekday"))}</small><b>${+d.slice(8)}</b><small>${esc(t.date(d, "mon"))}</small></span>
        <span class="cal-soon-t"><b>${esc(title(it))}</b><small>${esc([it.code, it.date ? it.time : ""].filter(Boolean).join(" · "))}</small>
        <small class="${d <= add(today, 6) ? "hot" : ""}">${esc(it.date ? cap(rel(d)) : sureLabel(it))}</small></span></button>`;
    return `<div class="cal-soon"><h3>${t("Exams and deadlines")}</h3>${list.map(row).join("")}</div>`;
  }

  // ------------------------------------------------------------------ the page
  // the courses' colours, each one a button that shows that course alone
  function legendHTML(data) {
    const courses = (data.courses || []).map((c) => {
      const cv = St.findCourse(c.id), h = cv && St.hue ? St.hue(cv) : null;
      const on = S.cal.only === c.id;
      return `<button class="cal-course ${h == null ? "" : "tone"} ${on ? "on" : ""} ${S.cal.only && !on ? "dim" : ""}" data-act="cal-only" data-id="${esc(c.id)}" aria-pressed="${on}" title="${esc(on ? t("Show every course") : t("Show only {code}", { code: c.code }))}"${h == null ? "" : ` style="--h:${h}"`}>
        <i></i>${esc(c.code)}${c.twin && c.section ? ` · ${esc(c.section)}` : ""}</button>`;
    }).join("");
    return courses ? `<div class="cal-courses">${courses}</div>` : "";
  }
  // the kinds shown: soft toggles (the page keeps one black button, Add entry)
  function kindsHTML() {
    const chip = (g, label) => { const on = !S.cal.off.has(g); return `<button class="fchip cal-kind ${on ? "on" : ""}" data-act="cal-kind" data-g="${g}" aria-pressed="${on}">${on ? I("check", "xs") : ""}${esc(label)}</button>`; };
    return `<div class="cal-filters">${chip("exams", t("Quizzes and exams"))}${chip("deadlines", t("Assignments"))}${chip("classes", t("Classes"))}${chip("mine", t("Your entries"))}</div>`;
  }
  function calendarView() {
    const data = S.cal.data;
    if (!data) { if (!S.cal.loading) load(); return `<div class="view-inner">${St.skeleton()}</div>`; }
    const today = data.today, now = nowHM();
    const items = data.items.filter(shown);
    const any = data.items.some((it) => it.kind !== "holiday");
    const seg = any ? `<div class="seg cal-seg"><button class="${S.cal.view === "month" ? "on" : ""}" data-act="cal-view" data-v="month" aria-pressed="${S.cal.view === "month"}">${I("calendar-days", "sm")} ${t("Month")}</button>
        <button class="${S.cal.view === "list" ? "on" : ""}" data-act="cal-view" data-v="list" aria-pressed="${S.cal.view === "list"}">${I("list-checks", "sm")} ${t("List")}</button></div>` : "";
    const head = `<div class="pl-head cal-head"><div class="cal-acts">${seg}<button class="btn" data-act="cal-remind" title="${t("When IEUStudia reminds you")}">${I("clock", "sm")} ${t("Reminders")}</button>
        <button class="btn primary" data-act="cal-new">${I("plus", "sm")} ${t("Add entry")}</button></div></div>`;
    const ics = `<button class="btn ghost sm" data-act="export-calendar" title="${t("Save the calendar as a file (.ics) for Google Calendar, Outlook or your phone")}">${I("download", "sm")} ${t("Add to my calendar app")}</button>`;
    if (!any) {
      return `<div class="view-inner cal">${head}${St.emptyHTML("calendar-days", t("Nothing dated yet"), t("Quizzes, deadlines and classes appear here after a sync."))}</div>`;
    }
    const nav = S.cal.view === "month" ? `<div class="cal-nav"><h2 class="cal-mname">${esc(monthName(S.cal.month))}</h2>
        <button class="btn icon cal-step" data-act="cal-month" data-d="-1" title="${t("Previous month")}" aria-label="${t("Previous month")}">${I("chevron-left", "sm")}</button>
        <button class="btn cal-step" data-act="cal-today" ${S.cal.month === today.slice(0, 7) && S.cal.sel === today ? "disabled" : ""}>${t("Today")}</button>
        <button class="btn icon cal-step" data-act="cal-month" data-d="1" title="${t("Next month")}" aria-label="${t("Next month")}">${I("chevron-right", "sm")}</button></div>` : `<div class="cal-nav"></div>`;
    return `<div class="view-inner cal">${head}
      <div class="cal-bar">${nav}${legendHTML(data)}</div>
      <div class="cal-tools">${kindsHTML()}${ics}</div>
      ${S.cal.view === "month" ? monthHTML(items, today, now) : listHTML(items, today, now)}
      <div class="note-sm cal-note">${I("info", "sm")}<span>${t("Dashed: only the week is known.")}</span></div></div>`;
  }
  const nowHM = () => { const d = new Date(); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };
  function findItem(id) { return ((S.cal.data || {}).items || []).find((it) => it.id === id); }
  function focusItem() {                      // opened from a notification: that item, picked and in view
    const id = S.view.focus;
    if (!id || !S.cal.data) return;
    const it = findItem(id);
    S.view.focus = null;
    if (!it) return;
    const d = it.date || it.week.start;
    const shows = it.date ? S.cal.sel === d : S.cal.sel >= it.week.start && S.cal.sel <= it.week.end;     // (a week's item: any of its days)
    if (S.cal.view === "month" && (!shows || S.cal.month !== S.cal.sel.slice(0, 7))) { if (!shows) S.cal.sel = d; S.cal.month = S.cal.sel.slice(0, 7); renderView(); }
    const el = $(`.cal-list [data-item="${CSS.escape(id)}"]`);
    if (el) { el.scrollIntoView({ block: "center", behavior: "instant" }); el.classList.add("flash"); }
  }

  // ------------------------------------------------------------------ your own entries
  function entryDialog(it, date, error) {
    const courses = ((S.cal.data || {}).courses || []);
    const v = it || { title: "", course_id: S.cal.only || "", date: date || (S.cal.data || {}).today || iso(new Date()), time: "", note: "" };
    St.modal(`<form data-form="cal-entry" class="cal-form" data-id="${esc(it ? it.entry_id : "")}">
      <h2>${it ? t("Change this entry") : t("Add to your calendar")}</h2>
      <p class="lead">${t("Kept on this PC. You get a reminder before it.")}</p>
      ${error ? `<div class="callout error">${I("alert-circle")}<div>${esc(error)}</div></div>` : ""}
      <div class="field"><label for="ce-title">${t("Title")}</label><input class="input" id="ce-title" name="title" maxlength="120" autocomplete="off" value="${esc(v.title)}" placeholder="${t("e.g. Study group, Lab report, EEE 215 midterm")}" autofocus></div>
      <div class="field"><label for="ce-course">${t("Course")}</label><select class="input" id="ce-course" name="course_id"><option value="">${t("No course")}</option>
        ${courses.map((c) => `<option value="${esc(c.id)}" ${c.id === v.course_id ? "selected" : ""}>${esc(c.code)}${c.twin && c.section ? ` · ${esc(c.section)}` : ""} · ${esc(c.name)}</option>`).join("")}</select></div>
      <div class="cal-form-row"><div class="field"><label for="ce-date">${t("Day")}</label><input class="input" type="date" id="ce-date" name="date" value="${esc(v.date)}" required></div>
        <div class="field"><label for="ce-time">${t("Time (optional)")}</label><input class="input" type="time" id="ce-time" name="time" value="${esc(v.time || "")}"></div></div>
      <details class="rd-more" ${v.note ? "open" : ""}><summary>${t("Options")}</summary>
        <div class="field"><label for="ce-note">${t("Note (optional)")}</label><textarea class="input" id="ce-note" name="note" rows="2" maxlength="500">${esc(v.note || "")}</textarea></div></details>
      <div class="actions">${it ? `<button type="button" class="btn ghost danger" data-act="cal-del" data-id="${esc(it.entry_id)}">${I("x", "sm")} ${t("Delete")}</button><span class="spacer"></span>` : ""}
        <button type="button" class="btn" data-act="modal-close">${t("Cancel")}</button><button type="submit" class="btn primary">${it ? t("Save") : t("Add")}</button></div></form>`);
  }
  const field = (f, name) => ((f.elements && f.elements.namedItem(name)) || {});
  async function saveEntry(f) {
    const entry = { id: f.dataset.id || "" };
    ["title", "course_id", "date", "time", "note"].forEach((k) => { entry[k] = field(f, k).value || ""; });
    const btn = f.querySelector("button[type=submit]");
    if (btn) { btn.disabled = true; btn.innerHTML = `${SPIN()} ${t("Saving…")}`; }
    const r = await call("calendar_save", entry);
    if (!r.ok) { entryDialog(entry.id ? { ...entry, entry_id: entry.id } : null, entry.date, r.error); if (!entry.id) fill(entry); return; }
    St.closeModal();
    S.cal.sel = r.entry.date; S.cal.month = r.entry.date.slice(0, 7);
    take(r);
    toast(entry.id ? t("Entry changed") : t("Added to your calendar"), "success");
  }
  function fill(entry) {              // a refused new entry keeps what was typed
    const f = $("form[data-form='cal-entry']");
    if (f) ["title", "course_id", "date", "time", "note"].forEach((k) => { const el = field(f, k); if ("value" in el) el.value = entry[k] || ""; });
  }
  document.addEventListener("submit", (e) => {
    const f = e.target;
    if (!f || !f.dataset || f.dataset.form !== "cal-entry") return;
    e.preventDefault();
    saveEntry(f);
  });

  // ------------------------------------------------------------------ reminders
  function remindDialog() {
    const r = (S.cal.data || {}).reminders || { exams: 2, due_days: 1, due_hours: 3 };
    const on = ((S.boot || {}).app || {}).notify_reminders !== false;
    const sel = (key, opts) => `<select class="input sm" data-act="cal-rem" data-key="${key}">${opts.map(([v, l]) => `<option value="${v}" ${+r[key] === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    const row = (label, d, ctl) => `<div class="set-row"><div class="txt"><div class="t">${label}</div><div class="d">${d}</div></div><div class="cal-rem-ctl">${ctl}</div></div>`;
    St.modal(`<h2>${I("clock")} ${t("Reminders")}</h2>
      <p class="lead">${t("One notification before each.")}</p>
      ${on ? "" : `<div class="callout warning">${I("alert")}<div>${t("Reminders are turned off in Settings, so none come now.")} <button class="link" data-act="cal-rem-on">${t("Turn them on")}</button></div></div>`}
      ${row(t("Quizzes and exams"), "", sel("exams", [[0, t("Off")], [1, t("The evening before")], [2, t("2 days before")], [3, t("3 days before")], [7, t("A week before")]]))}
      ${row(t("Assignments and your entries"), t("Days before, then hours before."),
        sel("due_days", [[0, t("Off")], [1, t("1 day before")], [2, t("2 days before")], [3, t("3 days before")]]) + sel("due_hours", [[0, t("Off")], [1, t("1 hour before")], [3, t("3 hours before")], [6, t("6 hours before")]]))}
      <div class="actions"><button class="btn primary" data-act="modal-close">${t("Done")}</button></div>`);
  }

  // ------------------------------------------------------------------ Home and the course page take their part of it
  // Home's Next: what the courses' details don't hold (they give the exams): assignments still to send, your own
  // entries, make-up and cancelled classes, from today to the end of next week. Plain text (Home escapes it)
  St.calSoon = () => {
    const data = S.cal.data;
    if (!data) return [];
    const today = data.today, last = add(monday(today), 13), now = nowHM();
    const soon = data.items.filter((it) => ["assignment", "own", "makeup", "cancelled"].includes(it.kind) && it.date && it.date >= today && it.date <= last
      && !it.done && !isPast(it, today, now) && (!it.course_id || St.findCourse(it.course_id)));
    return soon.slice(0, 8).map((it) => {
      const rel = it.date === today ? t("today") : it.date === add(today, 1) ? t("tomorrow") : dmw(it.date);
      return { id: it.id, kind: it.kind, icon: ICON[it.kind] || "calendar-days", course: courseOf(it), code: it.code || "", title: title(it),
        when: [kindLabel(it), rel, it.time || ""].filter(Boolean).join(" · "), soon: it.date <= add(today, 1), tip: sureLabel(it) };
    });
  };
  // a course's Coming up strip and its week cards: its assignments (course_detail has them)
  const open = (d) => ((d && d.assignments) || []).filter((a) => !a.done && a.due);
  St.calPills = (c, d) => {
    const today = iso(new Date()), last = add(monday(today), 13);
    return open(d).filter((a) => a.due >= today && a.due <= last).map((a) => `<button class="plan-pill kind-assignment ${a.due <= add(today, 1) ? "now" : ""}" data-act="url" data-url="${esc(a.url)}" title="${t("Open it on IEULearn")}">
      <b>${esc(a.title)}</b><span>${esc(t("due {when}", { when: a.due === today ? t("today") : dmw(a.due) }))}${a.time ? ` · ${esc(a.time)}` : ""}</span></button>`).join("");
  };
  St.calWeekPills = (d, w) => ((d && d.assignments) || []).filter((a) => a.week === w.no && a.due)
    .map((a) => `<span class="pill due kind-assignment ${a.done ? "sent" : ""}" title="${esc(a.done ? t("Sent on IEULearn") : t("Due {when}", { when: dmw(a.due) + (a.time ? ` ${a.time}` : "") }))}">${I(a.done ? "check" : "file-text")}${esc(a.title)}</span>`).join("");

  // ------------------------------------------------------------------ wiring
  St.views.calendar = calendarView;
  St.crumbs.calendar = () => `${I("calendar-days")} <h1>${t("Calendar")}</h1>`;      // (the page's title, once)
  St.onGo.calendar = (v) => { if (v.focus && S.cal.data) focusItem(); load(!!S.cal.data); };
  const homeBefore = St.onGo.home;
  St.onGo.home = (v) => { if (homeBefore) homeBefore(v); load(true); };
  const contentBefore = St.onEvents.content;
  let again = 0;
  St.onEvents.content = (e) => {        // a sync's files and announcements are in: the deadlines and changes may be new
    if (contentBefore) contentBefore(e);
    if (e.phase !== "done") return;
    clearTimeout(again);
    again = setTimeout(() => { if (["calendar", "home"].includes(S.view.name)) load(true); }, 400);
  };
  Object.assign(A, {
    "cal-view": (el) => { S.cal.view = el.dataset.v; store("studia-cal-view", S.cal.view); renderView(); },
    "cal-month": (el) => {           // another month: its first day picked (today, in this month)
      const [y, m] = S.cal.month.split("-").map(Number), d = new Date(y, m - 1 + +el.dataset.d, 1);
      S.cal.month = iso(d).slice(0, 7);
      const today = S.cal.data.today;
      S.cal.sel = today.slice(0, 7) === S.cal.month ? today : iso(d);
      renderView();
    },
    "cal-today": () => { S.cal.month = S.cal.data.today.slice(0, 7); S.cal.sel = S.cal.data.today; renderView(); },
    "cal-day": (el) => {
      // (a day: a click anywhere on it, or its number, the button for the keyboard and a screen reader)
      const d = el.dataset.date || el.closest(".cal-cell").dataset.date, kb = document.activeElement === el;
      S.cal.sel = d;
      if (d.slice(0, 7) !== S.cal.month) S.cal.month = d.slice(0, 7);
      renderView();
      const again = kb && $(`.cal-cell[data-date="${d}"] .cal-dn-b`);
      if (again) again.focus({ preventScroll: true });
      const head = $(".cal-day-head");
      if (head && head.getBoundingClientRect().top > window.innerHeight - 120) head.scrollIntoView({ block: "start", behavior: "instant" });
    },
    "cal-pick": (el, e) => {          // a chip in the month: its day, and the item in the list under it
      const it = findItem(el.dataset.id);
      if (!it) return;
      if (e) e.stopPropagation();
      S.cal.sel = it.date || el.dataset.date || (S.cal.data.today >= it.week.start && S.cal.data.today <= it.week.end ? S.cal.data.today : it.week.start);
      S.view.focus = it.id; renderView(); focusItem();
    },
    "cal-kind": (el) => { const g = el.dataset.g; if (S.cal.off.has(g)) S.cal.off.delete(g); else S.cal.off.add(g); renderView(); },
    "cal-only": (el) => { S.cal.only = S.cal.only === el.dataset.id ? "" : el.dataset.id; renderView(); },
    "cal-past": () => { S.cal.past = !S.cal.past; renderView(); },
    "cal-new": (el) => entryDialog(null, el && el.dataset.date),
    "cal-open": (el) => {
      const it = findItem(el.dataset.id);
      if (!it) return;
      const s = it.source || {};
      if (s.type === "announcement") A["plan-ann"]({ dataset: { cid: it.course_id, ann: s.id } });
      else if (s.type === "url" && s.url) A.url({ dataset: { url: s.url } });
      else if (s.type === "syllabus") { if (s.url) A.url({ dataset: { url: s.url } }); else go({ name: "course", courseId: it.course_id, tab: "overview" }); }
      else if (s.type === "day") { if (it.transcribed) St.openDay(s.day_key); else go({ name: "course", courseId: it.course_id, tab: "lectures" }); }
      else if (s.type === "week") go({ name: "course", courseId: it.course_id, tab: "weeks", jumpWeek: s.week || "now" });
      else if (s.type === "entry") entryDialog(it);
    },
    "cal-goto": (el) => go({ name: "calendar", focus: el.dataset.id }),
    "cal-del": async (el) => {
      const it = ((S.cal.data || {}).items || []).find((x) => x.entry_id === el.dataset.id);
      if (!(await St.ask({ title: t("Delete this entry?"), text: it ? it.title : "", ok: t("Delete"), danger: true }))) return;
      const r = await call("calendar_delete", el.dataset.id);
      if (!r.ok) { toast(r.error, "error"); return; }
      St.closeModal(); take(r); toast(t("Entry deleted"), "success");
    },
    "cal-remind": () => remindDialog(),
    "cal-rem": async (el) => {
      const r = await call("calendar_reminders", { [el.dataset.key]: +el.value });
      if (!r.ok) { toast(r.error, "error"); return; }
      if (S.cal.data) S.cal.data.reminders = r.reminders;
      if (S.setDefaults) S.setDefaults.reminders = r.reminders;      // (Settings → Notifications shows them too)
      toast(t("Reminders changed"), "success");
    },
    "cal-rem-on": async () => {
      const r = await call("app_config", { notify_reminders: true });
      if (r.ok && S.boot) S.boot.app = r.app;
      remindDialog();
    },
  });

  // ------------------------------------------------------------------ browser preview (mock)
  St.mocks.calendar = () => {
    const today = iso(new Date()), m = monday(today);
    const ids = (S.courses || []).map((c) => [c.id, c.code]);
    // (app.js's one made-up plan: MATH 240's Quiz 3 on its day and time, its midterm next week, EEE 242's Lab 3)
    const P = St.mockPlan || { exam: { cid: "17933", code: "MATH 240", name: "Quiz 3", date: add(today, 4), time: "13:00" }, lab: { cid: "17653", code: "EEE 242", title: "Lab 3", date: add(today, 2), time: "15:40", url: "https://learn.ieu.edu.tr/student" } };
    const a = [P.exam.cid, P.exam.code], codeOf = (id, code) => (ids.find((x) => x[0] === id) || [id, code])[1];
    // this week's classes still to come (each course on its own days and times, as a timetable has them; the quiz takes
    // its class's place)
    const TT = [["19226", "EEE 215", 0, "10:00", "12:50"], ["17653", "EEE 242", 0, "14:00", "15:50"], ["16988", "MATH 250", 1, "09:00", "10:50"],
      ["17933", "MATH 240", 2, "09:00", "11:50"], ["17933", "MATH 240", 4, "13:00", "14:50"]].filter(([id]) => ids.some((x) => x[0] === id));
    const classes = TT.map(([id, code, d, from, to], i) => ({ id: `c${i}`, kind: "class", class_kind: "lecture", course_id: id, code: codeOf(id, code), date: add(m, d),
      time: from, end_time: to, blocks: [[from, to]], sure: "schedule", source: { type: "week", week: 7 } }))
      .filter((x) => x.date >= today && !(x.course_id === a[0] && x.date === P.exam.date && x.time === P.exam.time));
    const items = [
      { id: "q3", kind: "quiz", course_id: a[0], code: codeOf(...a), title: P.exam.name, date: P.exam.date, time: P.exam.time, week: { no: 7, start: m, end: add(m, 6) }, days: [], sure: "exact", los: [5, 6], source: { type: "announcement", id: "a2" } },
      { id: "l3", kind: "assignment", course_id: P.lab.cid, code: codeOf(P.lab.cid, P.lab.code), title: P.lab.title, date: P.lab.date, time: P.lab.time, sure: "exact", done: false, source: { type: "url", url: P.lab.url } },
      ...classes,
      { id: "mid", kind: "midterm", course_id: a[0], code: codeOf(...a), title: "Midterm", date: "", week: { no: 8, start: add(m, 7), end: add(m, 13) }, days: [], sure: "week", los: [], source: { type: "announcement", id: "a2" } },
      // (a quiz with only its week known: in class on Monday or Wednesday, shown once with "or Wed …")
      { id: "q2e", kind: "quiz", course_id: "19226", code: codeOf("19226", "EEE 215"), title: "Quiz 2", date: "", week: { no: 8, start: add(m, 7), end: add(m, 13) }, days: [add(m, 7), add(m, 9)], sure: "week", los: [], source: { type: "week", week: 8 } },
      { id: "own-1", entry_id: "1", kind: "own", course_id: "", code: "", title: "Study group", date: add(today, 3), time: "14:00", note: "Library, 2nd floor", sure: "yours", source: { type: "entry" } },
    ];
    return { ok: true, today, now: "12:00", items, term: { start: add(m, -42), end: add(m, 70) }, courses: ids.map(([id, code]) => ({ id, code, name: code, section: "", twin: false })), reminders: { exams: 2, due_days: 1, due_hours: 3 } };
  };
  St.mocks.calendar_save = (e) => ({ ...St.mocks.calendar(), entry: { ...e, id: e.id || "2" } });
  St.mocks.calendar_delete = () => St.mocks.calendar();
  St.mocks.calendar_reminders = (p) => ({ ok: true, reminders: { exams: 2, due_days: 1, due_hours: 3, ...(p || {}) } });
})();
