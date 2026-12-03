"""Quick videos on the page (4.3.0; quickvideos.js with app.js, course.js, plans.js, notices.js, chatactions.js and
youtube.js in node): a week's menu and the course's top offer it only where there are topics, the dialog says what it
looks for while it searches and then shows two cards per topic that open at the part (with the caption line), a
result kept from earlier shows at once, the full video plan is one click away with the chat's topics, the chat's
video button opens Quick videos when it names topics (and the plan dialog when it doesn't), and a failed or stopped
video plan offers it for its weeks."""

import json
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
  : k === "querySelector" ? (s) => (s in els ? els[s] : s === "#overlay .qv" ? (els["#overlay"].innerHTML.includes('class="qv') ? el() : null) : stub())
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
for (const f of ["i18n.js", "match.js", "icons.js", "app.js", "effort.js", "course.js", "plans.js", "studypack.js", "picks.js",
  "chatactions.js", "notices.js", "youtube.js", "quickvideos.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
St.aiName = () => "Claude"; St.sq = { card: () => "", line: () => "" };
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const text = (h) => String(h).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").replace(/\\s+/g, " ").trim();
const overlay = () => els["#overlay"].innerHTML;
const calls = [];
const spy = (name, answer) => { St.mocks[name] = (...a) => { calls.push([name, ...a]); return typeof answer === "function" ? answer(...a) : answer; }; };
const called = (name) => calls.filter((c) => c[0] === name).map((c) => c.slice(1));
const WEEK = (no, topic, extra = {}) => ({ no, start: "2026-11-0" + (no %% 9 + 1), end: "", current: false, past: true, exam: false, topic_en: topic, topic_tr: "",
  units: [{ id: "u" + no, title: "Hafta " + no, materials: [{ id: "m" + no, title: "m", file_name: "m.pdf", ext: "pdf", kind: "pdf", downloaded: true, gone: false, outdated: false, is_new: false, pages: 2, text: "done" }] }],
  days: [], classes: [], readings: "", ...extra });
const D = { id: "c1", code: "EEE 215", general: [], outcomes_en: [], outcomes_tr: [], grading: [], syllabus: {}, materials: { total: 3, downloaded: 3, new: 0 },
  announcements: [], counts: {}, content_at: "x", alerts: { items: [], counts: {}, plan: [{ kind: "midterm", no: 1, name: "Midterm", week: 8, los: [], sources: [] }] }, assessments: [],
  weeks: [WEEK(6, "Analysis RLC circuits"), WEEK(7, "Analysis RLC circuits", { current: true, past: false }), WEEK(8, "Midterm", { exam: true })] };
const CARD = (id, title, start, line) => ({ video: id, title, channel: "The Organic Chemistry Tutor", channel_id: "UC" + "a".repeat(22), duration_s: 1500, view_count: 761892, like_count: 9000,
  start, end: start + 200, url: "https://www.youtube.com/watch?v=" + id + (start ? "&t=" + (start - 3) + "s" : ""), line, line_at: start + 6,
  line_url: "https://www.youtube.com/watch?v=" + id + "&t=" + (start + 5) + "s", score: 9, long: false });
const PLAN = (o = {}) => ({ course: { id: "c1", code: "EEE 215", name: "Circuits" }, weeks: [7], lang: "en", key: "k7", chat: false,
  topics: [{ title: "Switched RL circuits", source: "sheet", weeks: [7] }, { title: "Second-order RLC circuits", source: "sheet", weeks: [6, 7] }],
  more: [{ title: "Capacitor switching and discharge", source: "sheet", weeks: [7] }], result: null, ...o });
const RESULT = { topics: [
    { title: "Switched RL circuits", source: "sheet", weeks: [7], query: "Switched RL circuits", search_url: "https://www.youtube.com/results?search_query=Switched+RL+circuits",
      cards: [CARD("RR0sQeDAxgk", "RL Circuits - Inductors & Resistors", 863, "using kirchhoff's voltage law as we travel"), { ...CARD("OJ_Cp84to7E", "RL circuit, opening the switch", 0, ""), duration_s: 400 }], error: "" },
    { title: "Second-order RLC circuits", source: "sheet", weeks: [6, 7], query: "Second-order RLC circuits", search_url: "https://www.youtube.com/results?search_query=x", cards: [], error: "" }],
  playlist: "https://www.youtube.com/watch_videos?video_ids=RR0sQeDAxgk,OJ_Cp84to7E", made_at: new Date().toISOString(), blocked: "" };
spy("quick_videos_weeks", { ok: true, weeks: { "6": 2, "7": 3 }, lang: "en" });
spy("course_detail", { ok: true, course: D });
spy("yt_prefs", { ok: true, prefs: { lang: "en", allow: [], block: [] } });
const out = {};
(async () => {
  S.mode = "app"; S.view = { name: "home" }; S.boot = {}; S.settings = {}; S.system.ai = { available: true, provider: "claude", can_plans: true };
  S.courses = [{ id: "c1", code: "EEE 215", name: "Circuits", display_name: "Circuits", days: [], counts: { done: 1, total: 2, new: 0 }, content: {}, available_sections: [] }];
  S.cd = { c1: D };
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
def test_the_week_menu_and_the_course_top_offer_it_only_where_there_are_topics(tmp_path):
    out = run(tmp_path, """
  S.view = { name: "course", courseId: "c1", tab: "weeks" };
  out.before = St.views.course(S.view).includes('data-act="qv-pick"');     // (asked for once the page is drawn)
  await tick();
  out.after = St.views.course(S.view).includes('data-act="qv-pick" data-id="c1"');
  out.asked = called("quick_videos_weeks");
  let items = null; St.menu = (anchor, list) => { items = list; };
  const labels = () => items.filter((x) => x !== "-").map((x) => x.label);
  A["menu-week"]({ dataset: { cid: "c1", no: "7" } }); out.w7 = labels();
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result: RESULT }) });
  items.find((x) => x.id === "qv").run(); await tick();
  out.opened = called("quick_videos_plan");
  A["menu-week"]({ dataset: { cid: "c1", no: "8" } }); out.w8 = labels();
""")
    assert out["before"] is False and out["after"] is True and out["asked"] == [["c1"]]
    assert "Quick videos for this week" in out["w7"] and "Quick videos for this week" not in out["w8"]
    assert out["opened"] == [["c1", [7], None, None]]


@node
def test_the_dialog_says_what_it_looks_for_then_shows_two_cards_per_topic_at_the_part(tmp_path):
    out = run(tmp_path, """
  let finish = null;
  spy("quick_videos_plan", { ok: true, quick: PLAN() });
  spy("quick_videos", () => new Promise((r) => { finish = r; }));
  const opened = St.qv.open("c1", { weeks: [7] }); await tick();
  out.busy = text(overlay());
  out.asked = called("quick_videos");
  St.onEvents["quick-videos"]({ token: out.asked[0][4], stage: "inspect", done: 3, total: 6 });
  finish({ ok: true, quick: { ...PLAN(), result: RESULT } }); await opened; await tick();
  out.html = overlay(); out.text = text(overlay());
""")
    busy = out["busy"]
    assert "Quick videos EEE 215 · Week 7" in busy and "Looking for videos on:" in busy
    assert "Switched RL circuits from your cheatsheet" in busy and "Searching YouTube… · about 20 seconds" in busy
    assert out["asked"][0][:4] == ["c1", [7], None, None] and out["asked"][0][4].startswith("qv")
    h, t = out["html"], out["text"]
    assert 'data-url="https://www.youtube.com/watch?v=RR0sQeDAxgk&amp;t=860s"' in h and "from 14:20" in t
    assert "“using kirchhoff's voltage law as we travel”" in t and 'data-url="https://www.youtube.com/watch?v=RR0sQeDAxgk&amp;t=868s"' in h
    assert "Its captions don't name the topic: it opens at the start." in t        # the second card
    assert "No good video found for this topic. Search on YouTube" in t
    assert 'data-act="qv-more" data-title="Capacitor switching and discharge"' in h
    assert "Play all on YouTube" in t and "Full video plan…" in t and "none of them is checked by AI" in t


@node
def test_a_result_from_earlier_shows_at_once_and_the_full_plan_takes_the_chat_s_topics(tmp_path):
    out = run(tmp_path, """
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result: RESULT, weeks: [6, 7], chat: true }) });
  spy("quick_videos", { ok: false });
  await St.qv.open("c1", { weeks: [6, 7], chat: ["Second-order RLC circuits", "RLC natural response"], focus: "Midterm" });
  out.searched = called("quick_videos").length;
  out.text = text(overlay());
  let asked = null; A["plan-new"] = (el) => { asked = el.dataset; };
  A["qv-plan"](); out.plan = asked; out.closed = overlay();
  // another topic of these weeks, one at a time
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result: RESULT }) });
  await St.qv.open("c1", { weeks: [7] }); A["qv-more"]({ dataset: { title: "Capacitor switching and discharge" } }); await tick();
  out.more = called("quick_videos_plan").slice(-1)[0];
""")
    assert out["searched"] == 0 and "RL Circuits - Inductors & Resistors" in out["text"]
    assert out["plan"] == {"id": "c1", "kind": "videos", "focus": "Midterm", "key": "", "weeks": "6,7",
                           "topics": "Second-order RLC circuits, RLC natural response"}
    assert out["closed"] == ""
    assert out["more"] == ["c1", [7], None, ["Capacitor switching and discharge"]]


@node
def test_the_chat_s_video_button_opens_quick_videos_when_it_names_topics(tmp_path):
    out = run(tmp_path, """
  S.chat.data = { id: "ch", course_id: "c1", messages: [] };
  const with_ = '{"action": "video_plan", "weeks": [6, 7], "focus": "Midterm: second-order RLC circuits", "topics": ["Second-order RLC circuits", "RLC natural response"]}';
  const card = St.actionCards("Here is the plan.\\n```ieustudia\\n" + with_ + "\\n```", 4, false, { seq: 4, status: "done" });
  out.card = text(card.html);
  spy("quick_videos_plan", { ok: true, quick: PLAN({ chat: true, weeks: [6, 7] }) });
  spy("quick_videos", { ok: true, quick: { ...PLAN({ chat: true, weeks: [6, 7] }), result: RESULT } });
  await St.runAction(JSON.parse(with_), "c1"); await tick();
  out.quick = called("quick_videos_plan");
  out.head = text(overlay()).slice(0, 60);
  // an answer from before 4.3 (no topics): the plan's dialog, as before
  let asked = null; A["plan-new"] = (el) => { asked = el.dataset; };
  const old = { action: "video_plan", weeks: [6, 7], focus: "Midterm" };
  out.oldCard = text(St.actionCards("x\\n```ieustudia\\n" + JSON.stringify(old) + "\\n```", 5, false, { seq: 5, status: "done" }).html);
  await St.runAction(old, "c1"); out.old = asked;
""")
    assert "YouTube videos EEE 215 · Second-order RLC circuits · RLC natural response Quick videos" in out["card"]
    assert out["quick"] == [["c1", [6, 7], ["Second-order RLC circuits", "RLC natural response"], None]]
    assert out["head"].startswith("Quick videos EEE 215 · topics from the chat")
    assert "Video study plan" in out["oldCard"] and "Set it up…" in out["oldCard"]
    assert out["old"] == {"id": "c1", "kind": "videos", "focus": "Midterm", "weeks": "6,7"}


@node
def test_a_failed_or_stopped_video_plan_offers_quick_videos_for_its_weeks(tmp_path):
    out = run(tmp_path, """
  const p = (status, kind) => ({ id: "p", course_id: "c1", status, error: "ChatGPT: HTTP 500", scope: { kind, weeks: [1, 6, 7], focus: "" } });
  out.error = St.planStateNotice(p("error", "videos"));
  out.paused = St.planStateNotice(p("paused", "videos"));
  out.sheet = St.planStateNotice(p("error", "sheet"));
  spy("quick_videos_plan", { ok: true, quick: PLAN({ weeks: [1, 6, 7], result: RESULT }) });
  A["qv-open"]({ dataset: { cid: "c1", weeks: "1,6,7", focus: "" } }); await tick();
  out.asked = called("quick_videos_plan");
""")
    btn = 'data-act="qv-open" data-cid="c1" data-weeks="1,6,7"'
    assert btn in out["error"] and "Quick videos for these weeks" in out["error"] and "servers had a problem" in out["error"]
    assert btn in out["paused"] and btn not in out["sheet"]
    assert out["asked"] == [["c1", [1, 6, 7], None, None]]


@node
def test_a_failed_plan_offers_quick_videos_only_when_its_weeks_have_topics(tmp_path):
    out = run(tmp_path, """
  await St.qv.weeks("c1"); await tick();                                 // weeks 6 and 7 have topics, 8 (the midterm) not
  const p = (weeks, extra = {}) => St.planStateNotice({ id: "p", course_id: "c1", status: "error", error: "ChatGPT: HTTP 500",
    scope: { kind: "videos", weeks, focus: "", ...extra } });
  out.exam = p([8]); out.some = p([7, 8]); out.none = p([]);
  out.keyed = p([6, 7], { focus: "Midterm", focus_key: "midterm:1" });
  let asked = null; A["plan-new"] = (el) => { asked = { ...el.dataset }; };
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result: RESULT, weeks: [6, 7] }) });
  A["qv-open"]({ dataset: { cid: "c1", weeks: "6,7", focus: "Midterm", key: "midterm:1" } }); await tick();
  A["qv-plan"](); out.plan = asked;
""")
    assert 'data-act="qv-open"' not in out["exam"] and "servers had a problem" in out["exam"]
    assert 'data-act="qv-open" data-cid="c1" data-weeks="7,8"' in out["some"]
    assert 'data-act="qv-open" data-cid="c1" data-weeks=""' in out["none"]          # (no weeks: this week's)
    assert 'data-weeks="6,7" data-focus="Midterm" data-key="midterm:1"' in out["keyed"]
    # the assessment's key goes on to the full plan (two of one name are two)
    assert out["plan"] == {"id": "c1", "kind": "videos", "focus": "Midterm", "key": "midterm:1", "weeks": "6,7",
                           "topics": ""}


@node
def test_a_failed_plan_s_page_drops_the_action_once_its_weeks_are_known(tmp_path):
    out = run(tmp_path, """
  S.planCache.p9 = { id: "p9", course_id: "c1", status: "error", stage: "search", progress: 0.4, created_at: "2026-11-08", title: "Week 8",
    error: "ChatGPT: HTTP 500", message: "", scope: { kind: "videos", weeks: [8], minutes: 180 }, stages_done: ["gather"], concepts: [] };
  S.view = { name: "plan", planId: "p9" };
  St.renderView();                                                   // the weeks with topics aren't known yet
  out.first = els["#view"].innerHTML.includes('data-act="qv-open"');
  await tick();                                                      // now they are: week 8 has none
  out.then = els["#view"].innerHTML.includes('data-act="qv-open"');
  out.error = els["#view"].innerHTML.includes("servers had a problem");
""")
    assert out["first"] is True and out["then"] is False and out["error"] is True


@node
def test_the_chat_s_topics_that_could_not_be_searched_leave_the_dialog_to_the_weeks(tmp_path):
    out = run(tmp_path, """
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result: RESULT, chat: false }) });     // (none of them usable)
  await St.qv.open("c1", { weeks: [7], chat: ["$x^2$"] });
  out.text = text(overlay());
  let asked = null; A["plan-new"] = (el) => { asked = { ...el.dataset }; };
  A["qv-plan"](); out.plan = asked;
""")
    assert out["text"].startswith("Quick videos EEE 215 · Week 7") and "topics from the chat" not in out["text"]
    assert out["plan"]["topics"] == ""


@node
def test_play_all_plays_only_the_cards_shown(tmp_path):
    out = run(tmp_path, """
  const BAD = { id: "UC" + "b".repeat(22), name: "Clickbait Tutors" };
  const other = { ...CARD("Other000001", "RLC natural response", 120, "the natural response"), channel: BAD.name, channel_id: BAD.id };
  const result = { ...RESULT, topics: [RESULT.topics[0], { ...RESULT.topics[1], cards: [other] }],
    playlist: "https://www.youtube.com/watch_videos?video_ids=RR0sQeDAxgk,OJ_Cp84to7E,Other000001" };
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result }) });
  await St.qv.open("c1", { weeks: [7] });
  const play = () => (overlay().match(/data-url="(https:\\/\\/www\\.youtube\\.com\\/watch_videos[^"]*)"/) || [])[1] || "";
  out.before = play();
  // "Never show this channel" from the card's menu: the dialog is drawn again without it
  spy("yt_channel_set", { ok: true, prefs: { lang: "en", allow: [], block: [BAD] } });
  await A["yt-ch"]({ dataset: { ch: JSON.stringify(BAD), which: "block" } }); await tick();
  out.after = play(); out.shown = overlay().includes("Other000001");
  // one card left: nothing to play one after another (the result's own playlist still had three)
  const one = { ...result, topics: [{ ...RESULT.topics[0], cards: [{ ...RESULT.topics[0].cards[0], channel_id: "UC" + "c".repeat(22) }] }, result.topics[1]] };
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result: one }) });
  await St.qv.open("c1", { weeks: [7] }); out.one = play();
""")
    assert out["before"] == "https://www.youtube.com/watch_videos?video_ids=RR0sQeDAxgk,OJ_Cp84to7E,Other000001"
    assert out["after"] == "https://www.youtube.com/watch_videos?video_ids=RR0sQeDAxgk,OJ_Cp84to7E"
    assert out["shown"] is False and out["one"] == ""


@node
def test_the_full_plan_for_a_week_is_for_that_week_not_the_next_exam(tmp_path):
    out = run(tmp_path, """
  const FINAL = { key: "final:0", kind: "final", name: "Final Exam", week: 16, weeks: [9, 10, 11], ahead: true, los: [3, 4], sources: [] };
  const W = (no) => ({ no, topic: "T" + no, current: no === 7, past: no < 7, exam: false, start: "x", missing: [], todo_days: [],
    files: 1, files_ready: 1, lectures: 1, lectures_done: 1, days: [] });
  spy("plan_options", { ok: true, model: "sonnet", ai: { available: true, can_plans: true }, assessments: [FINAL], general: [], weeks: [6, 7, 8].map(W) });
  spy("plan_estimate", { ok: true, estimate: null });
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result: RESULT }) });
  const picked = () => (overlay().match(/class="pd-pick on" data-act="pd-assess" data-i="(-?\\d+)"/) || [])[1];
  await St.qv.open("c1", { weeks: [7] });
  A["qv-plan"](); await tick();
  out.week = picked();
  // with no weeks (the course's "Video plan"): still the next exam
  St.closeModal(); await A["plan-new"]({ dataset: { id: "c1" } }); await tick();
  out.none = picked();
  // with the exam asked for: that exam, with the weeks asked for
  St.closeModal(); await A["plan-new"]({ dataset: { id: "c1", kind: "videos", focus: "Final Exam", key: "final:0", weeks: "7" } }); await tick();
  out.exam = picked();
""")
    assert out["week"] == "-1"                     # "Just these weeks", not "for Final Exam"
    assert out["none"] == "0" and out["exam"] == "0"


@node
def test_the_course_top_button_picks_weeks(tmp_path):
    out = run(tmp_path, """
  await St.qv.weeks("c1"); await tick();
  A["qv-pick"]({ dataset: { id: "c1" } }); await tick();
  out.pick = overlay();
  A["qv-wk"]({ dataset: { no: "6" } });
  spy("quick_videos_plan", { ok: true, quick: PLAN({ weeks: [6, 7], result: RESULT }) });
  A["qv-go"](); await tick();
  out.asked = called("quick_videos_plan");
""")
    pick = out["pick"]
    assert 'data-act="qv-wk" data-no="6"' in pick and 'data-act="qv-wk" data-no="7"' in pick
    assert 'data-no="8"' not in pick                                 # the midterm week: nothing to search
    assert 'class="pk-wk on now" data-act="qv-wk" data-no="7"' in pick      # this week, picked
    assert out["asked"] == [["c1", [6, 7], None, None]]


@node
def test_a_part_found_by_its_chapter_s_title_says_so(tmp_path):
    out = run(tmp_path, """
  const card = { ...CARD("Chap0000001", "3 x 3 eigenvalues and eigenvectors", 45.5, "Finding eigenvalues"), line_at: 41,
    line_url: "https://www.youtube.com/watch?v=Chap0000001&t=40s", chapter: "Finding eigenvalues" };
  const result = { ...RESULT, topics: [{ ...RESULT.topics[0], cards: [card] }] };
  spy("quick_videos_plan", { ok: true, quick: PLAN({ result }) });
  await St.qv.open("c1", { weeks: [7] });
  out.html = overlay(); out.text = text(overlay());
""")
    assert "Its chapter “Finding eigenvalues”" in out["text"] and "0:41" in out["text"]
    assert 'data-url="https://www.youtube.com/watch?v=Chap0000001&amp;t=40s"' in out["html"]
    assert "opens at the start" not in out["text"]
