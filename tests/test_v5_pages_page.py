"""5.0 step 8 on the page (course.js, examroom.js, mystudy.js and practice.js with app.js in node): the course page
has two buttons, one next row and four tabs, its old tabs open inside the new ones (old links, notifications and
search results), From your lecturer is one list with the weak matches behind All, an exam's page has no tiles and a
past one says "Go over it", its folds and the course's open weeks survive a background update, Make opens the Make
window when there is one (else the old dialog, set to the exam), and My study lists everything made and takes the
place of Study plans and Practice."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

HARNESS = """
const web = %(web)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
const toasts = [];
const el = () => ({ innerHTML: "", style: {}, dataset: {}, classList: { toggle() {}, add() {}, remove() {}, contains: () => false }, scrollTo() {},
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, remove() {}, focus() {}, contains: () => false, scrollTop: 0 });
const els = { "#top": el(), "#view": el(), "#overlay": el(), "#toasts": { appendChild: (b) => toasts.push(b.innerHTML) } };
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat" : k === "activeElement" ? null : k === "hidden" ? false
  : k === "createElement" ? () => ({ ...el(), querySelector: () => el() })
  : k === "querySelector" ? (s) => (s in els ? els[s] : stub())
  : k === "getElementById" ? (id) => els["#" + id] || null : k === "querySelectorAll" ? () => []
  : k === "addEventListener" ? () => {} : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.location = { search: "", hash: "", href: "" };
globalThis.CSS = { escape: (s) => s };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.requestAnimationFrame = (f) => f();
const later = setTimeout;
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;
for (const f of ["i18n.js", "match.js", "icons.js", "app.js", "effort.js", "course.js", "plans.js", "studypack.js", "cheatsheet.js", "picks.js",
  "calendar.js", "digest.js", "chatactions.js", "quickvideos.js", "exportmenu.js", "practice.js", "mistakes.js", "examroom.js", "mystudy.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
St.aiName = () => "Claude"; St.sq = { card: () => "", line: () => "" };
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const text = (h) => String(h).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").replace(/\\s+/g, " ").trim();
const words = (h) => text(h).split(" ").filter((w) => /\\w/.test(w)).length;
const view = () => els["#view"].innerHTML;
const calls = [];
const spy = (name, answer) => { St.mocks[name] = (...a) => { calls.push([name, ...a]); return typeof answer === "function" ? answer(...a) : answer; }; };
const called = (name) => calls.filter((c) => c[0] === name).map((c) => c.slice(1));
const pad = (n) => String(n).padStart(2, "0");
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const ago = (n) => `${inDays(-n)}T10:00:00`;
const WEEK = (no, off, more = {}) => ({ no, start: inDays(off), end: inDays(off + 6), current: off <= 0 && off > -7, past: off + 6 < 0, exam: false,
  topic_en: "Topic " + no, topic_tr: "", units: [{ id: "u" + no, title: "Unit " + no, materials: [{ id: "m" + no, title: "Week" + no, file_name: "w.pdf", ext: "pdf",
    downloaded: true, outdated: false, is_new: false, pages: 10, size: 1000, text: "done", gone: false }] }], days: [], classes: [], readings: "", ...more });
const QUIZ3 = { key: "quiz:3", kind: "quiz", no: 3, name: "Quiz 3", week: 10, weeks: [3, 9, 10], weeks_from: "chat", guessed: [9, 10], covers: [], ahead: true,
  on: { date: inDays(4), time: "13:00", from: "announced", others: [] }, los: [], sources: [] };
const DETAIL = () => ({ id: "c", code: "MATH 250", display_name: "Linear Algebra", general: [], outcomes_en: ["solve systems"], outcomes_tr: [],
  grading: [{ activity: "Quizzes", number: 3, weight: 30 }], syllabus: { ects: "6" }, materials: { total: 12, downloaded: 9, new: 0 },
  weeks: [WEEK(8, -14), WEEK(9, -7), WEEK(10, -2), WEEK(11, 5)], assessments: [QUIZ3],
  announcements: [{ id: "a1", title: "Quiz 3", author: "Dr. A", posted_at: ago(1), body: "Quiz 3 covers weeks 3, 9 and 10.", is_new: true },
    { id: "a2", title: "Office hours", author: "Dr. A", posted_at: ago(9), body: "Office hours are on Tuesday now.", is_new: false }],
  alerts: { counts: {}, plan: [{ kind: "quiz", no: 3, name: "Quiz 3", week: 10, los: [1], sources: [{ id: "a1", title: "Quiz 3" }] }],
    items: [{ source: "announcement", announcement_id: "a1", category: "quiz", categories: ["quiz"], title: "Quiz 3", text: "Quiz 3 covers weeks 3, 9 and 10.", hl: [0, 6], date: ago(1) },
      { source: "lecture", category: "quiz", categories: ["quiz"], text: "Next week we have the quiz on subspaces.", hl: [26, 30], day_key: "c|d1|lecture", part: 1, t: 60, ts: "01:00", date: ago(3) },
      { source: "lecture", category: "homework", categories: ["homework"], text: "The other tools are homework for you.", hl: [20, 28], day_key: "c|d1|lecture", part: 1, t: 90, ts: "01:30", date: ago(3) },
      { source: "lecture", category: "homework", categories: ["homework"], text: "Homework 2 is due on Friday, upload it to IEULearn.", hl: [0, 8], day_key: "c|d1|lecture", part: 2, t: 30, ts: "00:30", date: ago(2) },
      { source: "lecture", category: "important", categories: ["important"], text: "Be careful with the signs here.", hl: [0, 10], day_key: "c|d1|lecture", part: 2, t: 99, ts: "01:39", date: ago(2) }] } });
const ROOM = (extra = {}) => ({ course: { id: "c", code: "MATH 250", name: "Linear Algebra" },
  assessment: { ...QUIZ3, los: [{ no: 1, en: "solve systems", tr: "" }], origin: { from: "chat", since: "", announcement: null } },
  when: { date: inDays(4), time: "13:00", from: "announced", others: [], days: 4 }, share: null,
  weeks: [9, 10].map((no) => ({ no, start: "", end: "", topic: "T" + no, current: no === 10, past: no < 10, exam: false })),
  material: { days: [], files: [], lectures: 0, silent: 0, transcribed: 0, busy: 0, readable: 0, read: 0, downloaded: 0, todo: [], missing: [] },
  said: [], stressed: [], condensed: [], others: [], taught: null,
  practice: { quizzes: [], answers: 0, tried: 0, cards: { total: 0 }, mastery: { los: [], topics: [] }, mistakes: [], missed: 0 },
  counts: { material: { have: 0, of: 0 }, practised: { answers: 0, quizzes: 0, reviews: 0 }, condensed: { done: 0, of: 0 } }, ...extra });
spy("course_detail", () => ({ ok: true, course: DETAIL() }));
spy("redo_offer", { ok: true, dismissed: true, lectures: [] });
spy("practice_course", { ok: true, deck: { total: 0, today: 0, weeks: [], week_counts: {} }, quizzes: [], card_sets: [], mistakes: [], weak: { los: [], topics: [] },
  stressed: { total: 0, weeks: [], not_needed: [], summary: null } });
spy("practice_summary", { ok: true, due: 0, courses: [] });
spy("quick_videos_weeks", { ok: true, weeks: {} });
spy("exam_room", () => ({ ok: true, room: ROOM() }));
spy("reads_import", { ok: true, added: 0 });
spy("study_list", { ok: true, due: 5, courses: [{ id: "c", code: "MATH 250", deck: { total: 20, today: 5 }, missed: 2 }],
  items: [{ id: "v1", course_id: "c", kind: "videos", title: "Videos for Quiz 3", status: "done", created_at: ago(0), weeks: [3, 9, 10], focus: "Quiz 3", watched: [2, 5] },
    { id: "g1", course_id: "c", kind: "prep", title: "Quiz 3 study guide", status: "running", message: "Writing", created_at: ago(0), weeks: [3, 9, 10], focus: "Quiz 3" },
    { id: "s1", course_id: "c", kind: "sheet", title: "Midterm cheatsheet", status: "done", created_at: ago(30), weeks: [1, 2], focus: "Midterm" },
    { id: "q1", course_id: "c", kind: "quiz", title: "Subspaces", status: "done", created_at: ago(30), weeks: [9], focus: "", questions: 8, tries: 1, best: { score: 6, total: 8 } }] });
const out = {};
(async () => {
  S.mode = "app"; S.view = { name: "home" }; S.boot = {}; S.settings = {}; S.system.ai = { available: true, provider: "claude", can_plans: true };
  S.courses = [{ id: "c", code: "MATH 250", name: "Linear Algebra", display_name: "Linear Algebra", instructor: "Dr. A", days: [], counts: { done: 4, total: 6, new: 0, done_any: 4 },
    content: {}, available_sections: ["1", "2"], my_section: "1", show_mode: "mine" }];
%(body)s
  process.stdout.write(JSON.stringify(out), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run(tmp_path, body):
    script = tmp_path / "page.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@node
def test_the_course_page_has_two_buttons_one_next_row_and_four_tabs(tmp_path):
    out = run(tmp_path, """
  St.go({ name: "course", courseId: "c" }); await tick();
  const h = view();
  out.text = text(h);
  out.acts = [...h.split('class="crs-acts"')[1].split("</div>")[0].matchAll(/data-act="([\\w-]+)"/g)].map((m) => m[1]);
  out.tabs = [...h.matchAll(/role="tab" aria-selected="(\\w+)" class="tab[^"]*" data-act="course-tab" data-tab="(\\w+)">([^<]+)/g)].map((m) => [m[2], m[3], m[1]]);
  out.next = text((h.match(/<div class="card crs-next">.*?<\\/div>/s) || [""])[0]);
  out.nextOpens = /class="crs-next-main" data-act="ready-open" data-cid="c" data-key="quiz:3" data-name="Quiz 3"/.test(h);
  out.firstScreen = words(h.split('<div class="tab-body">')[0]) + words((h.split('<div class="tab-body">')[1].match(/<div class="card week[^"]*current[^]*?<\\/div>\\s*<\\/div>/) || [""])[0]);
  out.heads = h.includes("heads-head") || h.includes("plan-strip");
  // the ⋯ menu: what is not one of the two buttons
  let items = null; St.menu = (a, list) => { items = list; };
  const more = { dataset: { act: "menu-course", place: "course", id: "c" } };
  A["menu-course"](more);
  out.menu = items.filter((x) => x !== "-").map((x) => x.label);
  let exported = null; A["menu-export"] = (el) => { exported = el.dataset; };
  items.find((x) => x.id === "export").run(); out.exported = exported;
  let synced = null; A["course-sync"] = (el) => { synced = el.dataset.id; }; items.find((x) => x.id === "ready").run(); out.synced = synced;
  items.find((x) => x.id === "section").run(); out.sections = items.filter((x) => x !== "-").map((x) => x.label);
""")
    t = out["text"]
    assert t.startswith("MATH 250 Linear Algebra Dr. A Section 1 Week 10")
    assert out["acts"] == ["ask-course", "pg-make", "menu-course"]
    assert out["tabs"] == [["weeks", "Weeks", "true"], ["alerts", "From your lecturer", "false"], ["practice", "Study", "false"], ["overview", "About", "false"]]
    # (5.0 look, on purpose: a card as preview d has it, its day on a tile, how soon, and Get ready)
    assert out["nextOpens"] and "Quiz 3" in out["next"] and "In 4 days" in out["next"] and "week 3, weeks 9–10" in out["next"]
    assert out["next"].endswith("Open Quiz 3")
    assert "a guess" not in out["next"]                                   # (the chat's weeks, saved: no guess)
    assert out["firstScreen"] <= 120, out["firstScreen"]
    assert not out["heads"]                                               # the heads-up panel above the tabs went
    assert out["menu"] == ["Get lectures ready", "Export", "Folder", "Section 1"]
    assert out["exported"] == {"act": "menu-course", "place": "course", "id": "c"} and out["synced"] == "c"
    assert out["sections"][:2] == ["Section 1", "Section 2"]


@node
def test_old_tabs_links_notifications_and_search_results_open_inside_the_new_tabs(tmp_path):
    out = run(tmp_path, """
  const on = () => (view().match(/aria-selected="true" class="tab on" data-act="course-tab" data-tab="(\\w+)"/) || [])[1];
  const sw = () => (view().match(/<button class="on" data-act="course-tab" data-tab="(\\w+)"/) || [])[1];
  St.go({ name: "course", courseId: "c", tab: "lectures" }); await tick(); out.lectures = [on(), sw()];
  St.go({ name: "course", courseId: "c", tab: "materials" }); await tick(); out.materials = [on(), sw(), /mat-list/.test(view())];
  St.openTarget("course:c:announcements"); await tick(); out.notification = [on(), view().includes('data-ann-id="a2"')];
  A["alert-open"]({ dataset: { cid: "c", ann: "a2" } }); await tick(); out.search = [S.view.tab, S.view.annFocus === null || S.view.annFocus === "a2", on()];
  St.go({ name: "course", courseId: "c", tab: "overview" }); await tick(); out.about = [on(), text(view()).includes("Assessment plan"), text(view()).includes("Grading")];
  St.go({ name: "course", courseId: "c", tab: "practice" }); await tick(); out.study = [on(), text(view()).includes("Made for this course")];
""")
    assert out["lectures"] == ["weeks", "lectures"]
    assert out["materials"] == ["weeks", "materials", True]
    assert out["notification"] == ["alerts", True]
    assert out["search"][0] == "announcements" and out["search"][2] == "alerts"
    assert out["about"] == ["overview", True, True]
    assert out["study"] == ["practice", True]


@node
def test_from_your_lecturer_is_one_list_with_weak_matches_behind_all(tmp_path):
    out = run(tmp_path, """
  St.go({ name: "course", courseId: "c", tab: "alerts" }); await tick();
  out.main = text(view());
  // (r2-lect, on purpose: the subjects are in the list's ⋯, By topic; a subject picked shows as a chip that clears it)
  let items = null; St.menu = (a, list) => { items = list; };
  const topics = () => { A["lt-menu"]({ dataset: { cid: "c" } }); items.find((x) => x.id === "topic").run(); return items.map((x) => x.id); };
  A["alert-cat"]({ dataset: { cat: "all" } }); out.all = text(view()); out.chips = topics().map((x) => x.replace("cat-", ""));
  A["alert-cat"]({ dataset: { cat: "homework" } }); out.homework = text(view());
  out.subject = /class="cat-chip cat-homework lt-subject" data-act="alert-cat" data-cat="key"/.test(view());
  A["alert-cat"]({ dataset: { cat: "key" } }); out.back = text(view());
  out.weak = ["The other tools are homework for you.", "Homework 2 is due on Friday, upload it to IEULearn.", "Be careful"].map((x) =>
    St.weakAlert({ source: "lecture", category: x.startsWith("Be") ? "important" : "homework", text: x }));
""")
    m = out["main"]
    # newest first: the announcement of yesterday, the due homework, the quiz said in class, the older announcement
    order = [m.index(x) for x in ("Quiz 3 covers weeks 3, 9 and 10.", "Homework 2 is due", "quiz on subspaces", "Office hours are on Tuesday")]
    assert order == sorted(order)
    assert "homework for you" not in m and "Be careful" not in m and "Show 2 more" in m
    assert "homework for you" in out["all"] and "Be careful" in out["all"] and "Show fewer" in out["all"]
    assert out["chips"][:3] == ["quiz", "homework", "important"]          # under All: what it is about, to narrow it
    h = out["homework"]
    assert "homework for you" in h and "Homework 2 is due" in h and "subspaces" not in h and "Office hours" not in h
    assert out["subject"]
    assert "homework for you" not in out["back"]
    assert out["weak"] == [True, False, True]


@node
def test_the_subjects_stay_reachable_and_a_filter_stays_in_its_course(tmp_path):
    out = run(tmp_path, """
  // nothing weak to hide: "By topic" is the way to the subjects
  spy("course_detail", () => { const d = DETAIL(); d.alerts.items = d.alerts.items.filter((a) => !St.weakAlert(a)); return { ok: true, course: d }; });
  St.go({ name: "course", courseId: "c", tab: "alerts" }); await tick();
  out.main = text(view());
  let items = null; St.menu = (a, list) => { items = list; };
  A["lt-menu"]({ dataset: { cid: "c" } }); out.topic = items.some((x) => x.id === "topic" && x.label === "By topic");
  items.find((x) => x.id === "topic").run(); out.chips = items.map((x) => x.id.replace("cat-", ""));
  // a subject picked, then an announcement opened from search: it shows among all of them
  A["alert-cat"]({ dataset: { cat: "homework" } }); out.picked = S.alertCat;
  A["alert-open"]({ dataset: { cid: "c", ann: "a2" } }); await tick();
  out.opened = [S.alertCat, view().includes('data-ann-id="a2"')];
  A["alert-cat"]({ dataset: { cat: "quiz" } });
  St.go({ name: "course", courseId: "c", tab: "weeks" }); await tick(); out.sameCourse = S.alertCat;
  St.go({ name: "course", courseId: "other", tab: "alerts" }); out.otherCourse = S.alertCat;
  // an exam's folds are its own
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  A["xm-fold"]({ dataset: { k: "los" }, getAttribute: () => "false" }); out.open3 = S.examroom.open.has("los");
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:4" } }); await tick(); out.open4 = S.examroom.open.has("los");
  // with the Make window there, Quick videos stay in the course's ⋯
  items = null;
  St.make = { open() {} }; St.qv.heroBtn = () => "<button></button>";
  A["menu-course"]({ dataset: { id: "c" } }); out.menu = items.filter((x) => x !== "-").map((x) => x.label);
  let quick = null; A["qv-pick"] = (el) => { quick = el.dataset.id; }; items.find((x) => x.id === "quick").run(); out.quick = quick;
""")
    assert "Show" not in out["main"] and out["topic"]
    assert out["chips"][:2] == ["quiz", "homework"]
    assert out["picked"] == "homework" and out["opened"] == ["key", True]
    assert out["sameCourse"] == "quiz" and out["otherCourse"] == "key"
    assert out["open3"] and not out["open4"]
    assert out["menu"][:2] == ["Get lectures ready", "Quick videos"] and out["quick"] == "c"


@node
def test_an_exam_page_has_no_tiles_and_a_past_one_says_go_over_it(tmp_path):
    out = run(tmp_path, """
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  out.now = view(); out.crumb = text(St.crumbs.exam(S.view));
  spy("exam_room", () => ({ ok: true, room: ROOM({ when: { date: inDays(-3), time: "", from: "announced", others: [], days: -3 },
    material: { ...ROOM().material, todo: ["c|x|lecture"], missing: ["m1"] } }) }));
  await St.examroom.load("c", "quiz:3", true); out.past = view();
""")
    now = out["now"]
    assert "er-counts" not in now and "Exam room" not in now
    assert out["crumb"] == "Back Quiz 3 · MATH 250"
    kinds = re.findall(r'class="card xm-kind (\w+)"', now)
    assert kinds == ["videos", "guide", "sheet", "quiz", "cards"] and 'data-act="er-ask"' in now
    assert "Go over it" not in now
    past = out["past"]
    assert "Go over it" in past and "Still missing" not in past and 'data-act="er-get"' not in past       # nothing to fetch for it


@node
def test_folds_and_open_weeks_survive_a_background_update(tmp_path):
    out = run(tmp_path, """
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  const fold = (k) => (view().match(new RegExp(`data-k="${k}" data-dflt="1?" aria-expanded="(\\\\w+)"`)) || [])[1];
  out.before = fold("los");
  A["xm-fold"]({ dataset: { k: "los" }, getAttribute: () => "false" }); out.opened = fold("los");
  St.onEvents.plan({ id: "x", status: "done", kind: "sheet" });          // a plan ended: the page is read again
  await St.examroom.load("c", "quiz:3", true); out.after = fold("los");
  // the course page: a past week opened stays open when its details come again
  St.go({ name: "course", courseId: "c" }); await tick();
  A["week-toggle"]({ dataset: { no: "8" } });
  out.week = /class="card week[^"]*past[^"]*" id="week-8">(?:(?!id="week-)[\\s\\S])*?class="week-fold"[^>]*aria-expanded="true"/.test(view());
  St.onEvents.courses({}); await St.reloadCourse("c"); await tick();
  out.weekAfter = /id="week-8">(?:(?!id="week-)[\\s\\S])*?class="week-fold"[^>]*aria-expanded="true"/.test(view());
""")
    assert out["before"] == "false" and out["opened"] == "true" and out["after"] == "true"
    assert out["week"] and out["weekAfter"]


@node
def test_make_opens_the_make_window_or_the_old_dialog_set_to_the_exam(tmp_path):
    out = run(tmp_path, """
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  const btn = (k) => { const m = view().match(new RegExp(`data-act="pg-make" data-kind="${k}"[^>]*`)); const ds = {}; for (const [, a, v] of m[0].matchAll(/data-([\\w-]+)="([^"]*)"/g)) ds[a] = v; return { dataset: ds }; };
  let packed = null, planned = null; A["pack-new"] = (el) => { packed = { ...el.dataset }; }; A["plan-new"] = (el) => { planned = { ...el.dataset }; };
  A["pg-make"](btn("sheet")); A["pg-make"](btn("videos"));
  out.packed = packed; out.planned = planned; out.day = inDays(4);
  const opened = []; St.create = { open: (o) => opened.push(o) };
  A["pg-make"](btn("guide")); A["pg-make"]({ dataset: { cid: "c" } });
  out.opened = opened;
""")
    assert out["packed"] == {"id": "c", "kind": "sheet", "weeks": "3,9,10"}
    assert out["planned"] == {"id": "c", "kind": "videos", "focus": "Quiz 3", "key": "quiz:3", "day": out["day"]}
    # (focus: the exam's name, which create.js finds the exam by when there is no key)
    assert out["opened"] == [{"cid": "c", "kind": "guide", "key": "quiz:3", "name": "Quiz 3", "weeks": [3, 9, 10], "day": out["day"],
                              "focus": "Quiz 3"},
                             {"cid": "c", "kind": "", "key": "", "name": "", "weeks": [], "day": "", "focus": ""}]


@node
def test_my_study_lists_everything_made_and_takes_the_place_of_plans_and_practice(tmp_path):
    out = run(tmp_path, """
  St.go({ name: "plans" }); out.plans = S.view.name;
  St.go({ name: "practice" }); out.practice = S.view.name; await tick();
  const h = view(); out.text = text(h); out.html = h;
  out.groups = [...h.matchAll(/<section class="my-group"><h2>([^<]+)<span class="dim">(\\d+)/g)].map((m) => [m[1].trim(), +m[2]]);
  A["my-kind"]({ dataset: { kind: "guide" } }); out.guides = [...view().matchAll(/data-mid="(\\w+)"/g)].map((m) => m[1]);
  A["my-kind"]({ dataset: { kind: "all" } });
  // a running one's step: only its row changes; once it ends, the list is read again
  let replaced = null; const row = { closest: () => null, set outerHTML(v) { replaced = v; } };
  const doc0 = globalThis.document;
  globalThis.document = new Proxy({}, { get: (t, k) => (k === "querySelectorAll" ? (s) => (s.includes('data-mid="g1"') ? [row] : []) : doc0[k]) });
  St.onEvents.plan({ id: "g1", status: "running", message: "Writing part 2", progress: 0.5 });
  out.row = text(replaced);
  globalThis.document = doc0;
  // 5.0 look: Start is the cards of the course with the most; each card's ⋯ has what its page had
  out.start = (h.match(/<button class="btn my-start" data-act="([\\w-]+)" data-cid="(\\w+)"/) || []).slice(1);
  out.tile = /class="my-make-tile" data-act="pg-make"/.test(h);
  const menu = (id) => { let items = null; St.menu = (a, list) => { items = list; }; A["my-menu"]({ dataset: { id } }); return items.map((x) => x.id); };
  out.menus = { g1: menu("g1"), q1: menu("q1"), v1: menu("v1") };
  St.go({ name: "plan", planId: "s1" }); out.planBack = text(St.crumbs.plan(S.view));
""")
    assert out["plans"] == "study" and out["practice"] == "study"
    t = out["text"]
    # (5.0 look, on purpose: one dark banner, then picture cards; each card's kind and weeks above its name, its course
    # after it, a quiz's best try and the videos ticked where they are known)
    # (its title is the top bar's only, as preview d has it: the page starts with All transcripts and Make; the owner's
    # pick 18, 14 Dec: every transcript one click from My study)
    assert t.startswith("All transcripts Make ? 5 cards for today 2 missed questions still open Go over them Start")
    assert 'data-act="my-transcripts"' in out["html"]
    assert out["start"] == ["fc-study", "c"] and out["tile"]
    assert out["groups"] == [["This week", 2], ["Earlier", 2]]
    assert "Videos · week 3, weeks 9–10" in t and "Videos for Quiz 3 2 of 5 watched MATH 250" in t
    assert "Quiz · week 9" in t and "Subspaces Best: 6 of 8 MATH 250" in t
    assert "Study guide, short · week 3, weeks 9–10" in t and "Quiz 3 study guide Writing MATH 250" in t
    assert out["guides"] == ["g1"]
    assert out["menus"] == {"g1": ["stop", "del"], "q1": ["del"], "v1": ["del"]}
    assert "Writing part 2" in out["row"] and out["planBack"].startswith("My study")
