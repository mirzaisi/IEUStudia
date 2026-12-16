"""From your lecturer as one list (course.js with practice.js, in node): announcements, what was said in class and the
moments stressed are rows of one list, newest first, each saying what it is and opening in place; a sentence both matched
and stressed shows once, with the match's subject; week chips narrow it; a moment can be picked for a quiz (no second black button); the ranked
list's states (none yet, being made, failed, made and folded, no AI) show; an empty course says so in one line; old
data (no subjects, no "top" marks, no practice read) still shows."""

from test_v5_pages_page import node, run

SETUP = """
  const item = (id, kind, text, day, t, top, more = {}) => ({ id, kind, text, hl: [0, 4], day, day_key: "c|d1|lecture", part: 2, t, ts: "01:00", n: 1, top, ...more });
  const STRESSED = () => ({ total: 3, counts: {}, untranscribed: 1, summary: null,
    weeks: [{ no: 10, topic: "T10", items: [item("s1", "stressed", "Be careful with the signs here.", inDays(-2), 95, true),
                                            item("s2", "stressed", "Said in passing, this one.", inDays(-2), 300, false)] },
            { no: 9, topic: "T9", items: [item("s3", "exam", "This is in the quiz for sure.", inDays(-3), 500, true)] }],
    not_needed: [{ ...item("s9", "not_needed", "You need not learn the proof.", inDays(-2), 700, false), week: 10 }] });
  let stressed = STRESSED();
  spy("practice_course", () => ({ ok: true, deck: { total: 0, today: 0, weeks: [], week_counts: {} }, quizzes: [], card_sets: [], mistakes: [],
    weak: { los: [], topics: [] }, stressed }));
  const open = async () => { St.go({ name: "course", courseId: "c", tab: "alerts" }); await tick(); await tick(); };
  const kinds = () => [...view().matchAll(/class="lt-row k-(\\w+)/g)].map((m) => m[1]);
"""


@node
def test_one_list_mixes_every_kind_by_date_and_says_what_each_is(tmp_path):
    out = run(tmp_path, SETUP + """
  await open();
  out.text = text(view()); out.kinds = kinds();
  out.icons = [...view().matchAll(/class="lt-ico k-(\\w+)[^"]*" title="([^"]+)"/g)].map((m) => m[2]);
  out.weeks = [...view().matchAll(/data-act="st-week" data-cid="c" data-week="(\\w+)"/g)].map((m) => m[1]);
  out.black = (view().split('<div class="tab-body">')[1].match(/class="btn primary/g) || []).length;
  A["alert-cat"]({ dataset: { cat: "all" } }); out.all = text(view());
  A["alert-cat"]({ dataset: { cat: "key" } });
  A["st-week"]({ dataset: { cid: "c", week: "8" } }); out.week8 = text(view());
  A["st-week"]({ dataset: { cid: "c", week: "all" } });
""")
    t = out["text"]
    # newest first: yesterday's announcement, two days ago, three days ago (a lecture's later sentence first), nine
    order = [t.index(x) for x in ("Quiz 3 covers weeks 3, 9 and 10.", "Be careful with the signs here.", "Homework 2 is due",
                                  "This is in the quiz for sure.", "quiz on subspaces", "Office hours are on Tuesday")]
    assert t.index("Quiz 3 New") < t.index("Quiz 3 covers")             # (the New mark before the line that is cut off)
    assert order == sorted(order), t
    assert set(out["kinds"]) == {"ann", "said", "moment"}
    assert {"Announcement", "Said in class"} <= set(out["icons"])
    assert "Stressed" in t and "Exam" in t and "Not needed" in t and "Quiz" in t
    assert out["weeks"][0] == "all" and sorted(out["weeks"][1:]) == ["10", "8", "9"]       # (the made-up weeks 9 and 10 overlap a day)
    assert out["black"] == 0                                              # nothing picked: no black button
    # the weak match and the moment said in passing hide behind one button, and the sentence both matched and stressed is once
    assert "homework for you" not in t and "Said in passing" not in t and "Show 2 more" in t
    assert out["all"].count("Be careful with the signs here.") == 1 and "Said in passing" in out["all"] and "Show fewer" in out["all"]
    w8 = out["week8"]
    assert "Office hours" in w8 and "Quiz 3 covers" not in w8 and "This is in the quiz for sure." not in w8 and "Show 2 more" not in w8
    assert "1 lecture of yours isn't transcribed yet" in t


@node
def test_a_row_opens_in_place_and_picked_moments_make_a_quiz(tmp_path):
    out = run(tmp_path, SETUP + """
  await open();
  A["lt-row"]({ dataset: { key: "a:a2" } }); out.ann = view();
  A["lt-row"]({ dataset: { key: "a:a2" } }); out.annShut = view().includes('aria-expanded="true"');
  A["lt-row"]({ dataset: { key: "s:s1" } }); out.moment = view();
  A["st-pick"]({ dataset: { cid: "c", id: "s1" } }); out.picked = view();
  let opened = null; St.practice.quizDialog = (cid, o) => { opened = o; };
  A["st-quiz"]({ dataset: { cid: "c" } }); out.quiz = opened && opened.ids;
  A["st-pick"]({ dataset: { cid: "c", id: "s1" } }); out.unpicked = view().includes("Quiz me on 1 moment");
  A["st-pick"]({ dataset: { cid: "c", id: "s1" } }); A["lt-unpick"]({ dataset: { cid: "c" } }); out.cleared = view().includes("Quiz me on 1 moment");
  // the ⋯: a quiz on what was stressed, a subject, seen
  let items = null; St.menu = (a, list) => { items = list; };
  A["lt-menu"]({ dataset: { cid: "c" } }); out.menu = items.map((x) => x.id);
""")
    a = out["ann"]
    assert 'data-ann-id="a2"' in a and 'class="lt-row k-ann open' in a and "Dr. A" in a and not out["annShut"]
    m = out["moment"]
    assert 'data-act="pr-moment" data-day="c|d1|lecture" data-part="2" data-t="95"' in m and 'data-act="st-pick" data-cid="c" data-id="s1" aria-pressed="false"' in m
    p = out["picked"]
    assert "Quiz me on 1 moment" in p and 'class="lt-picked"' in p
    assert "btn primary" not in p.split('<div class="tab-body">')[1]          # (the next row's Get ready stays the one black button)
    assert out["quiz"] == ["s1"]
    assert not out["unpicked"] and not out["cleared"]
    assert out["menu"] == ["quiz", "topic", "seen"]


@node
def test_the_ranked_list_says_each_state(tmp_path):
    out = run(tmp_path, SETUP + """
  await open();
  out.none = view();
  S.system.ai = { available: false }; St.renderView ? St.renderView() : null; await open(); out.noAI = view();
  S.system.ai = { available: true, provider: "claude", can_plans: true };
  St.onEvents.stressed({ phase: "start", course_id: "c" }); out.busy = text(view());
  St.onEvents.stressed({ phase: "error", course_id: "c", message: "Claude is busy right now" }); out.failed = view();
  stressed = { ...STRESSED(), summary: { at: "2026-12-12T10:00:00", model: "sonnet", items: [{ point: "Mind the signs", cites: ["s1"] }, { point: "Learn the quiz part", cites: [] }] } };
  St.onEvents.stressed({ phase: "start", course_id: "c" });
  St.onEvents.stressed({ phase: "done", course_id: "c" }); await tick(); await tick(); out.made = text(view());
  A["st-sum-fold"]({ dataset: { cid: "c" } }); out.folded = text(view());
  St.onEvents.stressed({ phase: "start", course_id: "c" });
  St.onEvents.stressed({ phase: "error", course_id: "c", message: "Claude is busy right now" }); out.again = text(view());
""")
    assert 'data-act="st-sum" data-cid="c"' in out["none"] and "Sum up" in out["none"]
    assert 'data-act="st-sum" data-cid="c" aria-disabled="true" data-ai-off="plans"' in out["noAI"]
    assert "Claude is ranking what the lecturer stressed" in out["busy"] and "Sum up" not in out["busy"]
    f = out["failed"]
    assert "Claude is busy right now" in f and "Try again" in f and f.count('data-act="st-sum"') == 1       # (Try again, no Sum up)
    # done: opened once, then folded to its title and count
    assert "Know this for the exam" in out["made"] and "Mind the signs" in out["made"]
    assert "Know this for the exam 2 points" in out["folded"] and "Mind the signs" not in out["folded"]
    # summed up again and failed: the list there was stays, the error line above it
    assert "Claude is busy right now" in out["again"] and "Know this for the exam 2 points" in out["again"]


@node
def test_a_moment_also_matched_keeps_the_match_subject_and_old_moments_all_show(tmp_path):
    out = run(tmp_path, SETUP + """
  spy("course_detail", () => { const d = DETAIL();
    d.alerts.items.push({ source: "lecture", category: "quiz", categories: ["quiz"], text: "Said in passing, this one.", hl: [0, 4], day_key: "c|d1|lecture", part: 2, t: 302, ts: "05:02", date: ago(2) });
    return { ok: true, course: d }; });
  await open(); out.text = text(view());
  A["alert-cat"]({ dataset: { cat: "quiz" } }); out.quiz = text(view());
  A["alert-cat"]({ dataset: { cat: "key" } });
  // older moments, with no "top" marks: none hidden
  stressed = STRESSED(); stressed.weeks.forEach((w) => w.items.forEach((it) => { delete it.top; }));
  S.cd = {}; S.practice.course = {}; await open(); out.old = text(view());
  // an announcement opened from Home shows its text
  St.go({ name: "course", courseId: "c", tab: "announcements", annFocus: "a2" }); await tick(); out.focus = view();
""")
    t = out["text"]
    assert t.count("Said in passing, this one.") == 1 and "Show 1 more" in t      # (a strong match: not hidden; the weak one is)
    assert "Said in passing, this one." in out["quiz"] and "This is in the quiz for sure." not in out["quiz"]
    assert "Said in passing" in out["old"]
    f = out["focus"]
    assert 'class="lt-row k-ann open' in f and "Office hours are on Tuesday now." in f


@node
def test_an_empty_course_says_so_in_one_line_and_old_data_still_shows(tmp_path):
    out = run(tmp_path, SETUP + """
  stressed = { total: 0, weeks: [], not_needed: [], summary: null };
  spy("course_detail", () => { const d = DETAIL(); d.announcements = []; d.alerts.items = []; return { ok: true, course: d }; });
  await open(); out.empty = text(view().split('<div class="tab-body">')[1]);
  // old data: no subjects for the announcements, moments without "top", no practice read at all
  spy("practice_course", { ok: false, error: "x" });
  St.practice.load = () => {};
  S.practice.course = {};
  spy("course_detail", () => { const d = DETAIL(); d.alerts = { plan: [], items: [] }; return { ok: true, course: d }; });
  S.cd = {}; await open(); out.old = text(view());
""")
    assert out["empty"].startswith("Nothing from your lecturer yet") and len(out["empty"].split()) <= 6
    assert "Quiz 3" in out["old"] and "Office hours" in out["old"] and "Announcement" in out["old"]
