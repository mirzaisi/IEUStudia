"""5.1's practice on the page (practice.js and mistakes.js, run in node with a stand-in for app.js): "How sure are
you?" before a quiz answer is checked and before a card's answer shows (kept with the try and the review, and said
back at the end as counts), a timed exam from the same quiz (its time picked, no answers until it is handed in, the
written answers marked after, the clock running out), mixed practice (offered beside New quiz for a course of
problems, in the ⋯ menu for the others; its try sent as one of each quiz), the cards brought before an exam, and the
Anki dialog's line on FSRS."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"

SCRIPT = r"""
globalThis.window = globalThis;
const shown = { html: "" }, calls = [], toasts = [], menus = [], toastActs = [];
const modalEl = { classList: { add() {}, toggle() {} }, querySelector: (sel) => {
  const cls = (sel.match(/\.([\w-]+)(?![^\[]*\])/g) || []).pop();
  return cls && shown.html.includes(cls.slice(1)) ? { click() {} } : null; } };
globalThis.document = { documentElement: {}, addEventListener() {}, querySelectorAll: () => [],
  querySelector: (sel) => (sel === "#overlay .modal" || sel === ".modal" ? (shown.html ? modalEl : null) : sel.startsWith("#overlay .") ? (shown.html.includes(sel.slice(10)) ? modalEl : null) : null),
  getElementById: () => null };
require(%(i18n)s);
const QS = [
  { n: 1, type: "mc", q: "What is $P(A|B)$?", options: ["P(A and B)/P(B)", "P(A)P(B)", "P(B)/P(A)", "1"], answer: 0, why: "The definition.",
    wrong: ["", "Only when independent.", "Upside down.", "Never."], source: { kind: "file", id: "r1", name: "Week05.pdf", page: 12, week: 5 } },
  { n: 2, type: "short", q: "Why the total probability rule?", model: "It gives the denominator.", points: ["the denominator"], source: null },
  { n: 3, type: "problem", q: "Find P(D|+).", steps: ["P(+) = 0.059"], model: "0.16", source: null }];
const QUIZ = { id: "q1", course_id: "c1", title: "Bayes' theorem", status: "done", result: { title: "Bayes' theorem",
  coverage: { weeks: [{ no: 5, topic: "Bayes" }], kinds: { mc: 1, short: 1, problem: 1 } }, questions: QS } };
const MIXED = { id: "mix:c1", course_id: "c1", title: "Mixed practice", status: "done", mixed: true, result: { title: "Mixed practice",
  coverage: { weeks: [{ no: 5, topic: "Bayes" }, { no: 6, topic: "Random variables" }], kinds: { mc: 2 }, mixed: true },
  questions: [{ ...QS[0], n: 1, from: { plan_id: "q1", n: 1, title: "Bayes' theorem" } },
              { ...QS[0], q: "Week 6?", n: 2, from: { plan_id: "q2", n: 4, title: "Random variables" } }] } };
const course = (mix, quant) => ({ ok: true, deck: { total: 12, due: 2, new: 1, today: 3, learnt: 4, lecture: 10, files: 2, lecture_days: 3, weeks: [5, 6],
    pulled: 3, pulled_for: "Midterm 2" },
  quizzes: [{ id: "q1", course_id: "c1", title: "Bayes' theorem", status: "done", weeks: [5], days: [], focus: "", questions: 3, created_at: "2026-11-08T10:00:00", tries: 0 }],
  card_sets: [], stressed: { total: 0, counts: {}, weeks: [], not_needed: [] }, mistakes: [], weak: { los: [], topics: [] },
  calibration: { sure: { n: 6, right: 5 }, unsure: { n: 2, right: 1 }, guess: { n: 0, right: 0 }, n: 8 }, mix: { weeks: mix, questions: 9 }, quant });
let COURSE = course(2, true);
const ANSWERS = {
  quiz_get: () => ({ ok: true, quiz: QUIZ, attempts: [] }),
  quiz_mixed: () => ({ ok: true, quiz: MIXED, attempts: [] }),
  quiz_attempt: (id, a) => ({ ok: true, attempt: { id: "t1", ...a }, attempts: [] }),
  mixed_attempt: (cid, a) => ({ ok: true, attempts: [], carded: ["x1"] }),
  practice_course: () => COURSE,
  practice_summary: () => ({ ok: true, due: 3, courses: [] }),
  cards_session: () => ({ ok: true, cards: [
    { id: "k1", q: "Bayes?", a: "P(B|A)P(A)/P(B)", source: { kind: "file", id: "r1", name: "Week05.pdf", page: 3 }, week: 5,
      state: { step: -1, due: "2026-12-24T04:00:00", pulled: "Midterm 2" }, exam: "Midterm 2", by: "2026-12-24T04:00:00",
      next: { again: 600, hard: 86400, good: 2 * 86400, easy: 3 * 86400 } },
    { id: "k2", q: "Prior?", a: "Before the evidence.", source: null, state: { step: -1 }, next: { again: 600, hard: 86400, good: 86400 * 8, easy: 86400 * 20 } }] }),
  cards_grade: (cid, id, g) => ({ ok: true, state: { step: g === "again" ? 0 : -1, due: new Date(Date.now() + (g === "again" ? 60e3 : 86400e3)).toISOString().slice(0, 19), next: {} } }),
};
const S = { view: { name: "home" }, courses: [{ id: "c1", code: "MATH 240", display_name: "Probability" }], system: { ai: { available: true, provider: "claude", label: "Claude" } }, settings: {} };
window.Studia = { S, views: {}, onEvents: { plan: () => {} }, onGo: {}, crumbs: {}, after: {}, mocks: {}, A: {},
  call: (name, ...args) => { calls.push([name, ...args]); return Promise.resolve(ANSWERS[name] ? ANSWERS[name](...args) : { ok: true }); },
  esc: (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])),
  I: (n) => `[${n}]`, SPIN: () => "~", toast: (m, level, act) => { toasts.push([m, level, act && act.label]); if (act) toastActs.push({ m, ...act }); }, modal: (h) => { shown.html = h; },
  modalOpen: () => () => true, closeModal: () => { shown.html = ""; }, go: () => {}, renderView: () => {}, renderSidebar: () => {}, skeleton: () => "<skel>",
  mdToHtml: (s) => String(s), renderMath: () => {}, findCourse: (id) => S.courses.find((c) => c.id === id), hue: () => 200,
  aiName: () => "Claude", aiHint: () => "Set up AI", aiBtn: (ok) => (ok ? "" : "disabled"), isChatGPT: () => false,
  openDay: () => Promise.resolve(), jumpTo: () => {}, menu: (el, items) => menus.push(items.map((x) => x.id || x)), ask: () => Promise.resolve(true),
  pack: { weekSpan: (w) => (w || []).map((n) => "week " + n).join(", ") } };
require(%(practice)s);
require(%(mistakes)s);
const St = window.Studia, A = St.A, P = () => St.S.practice, tick = () => new Promise((r) => setTimeout(r, 5));
const grades = () => calls.filter((c) => c[0] === "cards_grade").map((c) => c.slice(1));
const out = {};
(async () => {
  // ---- how sure, in a quiz
  A["qz-play"]({ dataset: { id: "q1" } }); await tick();
  out.intro = shown.html;
  A["qz-start"]();
  out.q1 = shown.html;
  A["qz-pick"]({ dataset: { i: "0" } });
  A["qz-sure"]({ dataset: { sure: "sure" } });
  out.q1sure = shown.html;
  A["qz-check"]();
  out.q1checked = shown.html;
  A["qz-next"]();
  A["qz-sure"]({ dataset: { sure: "guess" } }); A["qz-sure"]({ dataset: { sure: "sure" } });    // (changed its mind)
  A["qz-check"](); A["qz-self"]({ dataset: { got: "0" } });
  A["qz-skip"](); await tick();
  out.end = shown.html;
  out.saved = calls.filter((c) => c[0] === "quiz_attempt").map((c) => c[2].answers.map((a) => a.sure || ""));
  // ---- a timed exam
  calls.length = 0;
  A["qz-play"]({ dataset: { id: "q1" } }); await tick();
  A["qz-timed"]();
  out.timed = shown.html;
  A["qz-min"]({ dataset: { min: "30" } });
  out.timed30 = shown.html;
  A["qz-clock"]();
  out.m1 = shown.html;
  A["qz-pick"]({ dataset: { i: "1" } });
  A["qz-mnext"]();
  out.m2 = shown.html;
  P().run.text = "It gives the denominator";
  A["qz-sure"]({ dataset: { sure: "unsure" } });
  A["qz-mprev"]();
  out.back = shown.html;
  A["qz-mnext"](); A["qz-mnext"]();
  out.m3 = shown.html;
  await A["qz-handin"](); await tick();
  out.review = shown.html;
  A["qz-self"]({ dataset: { got: "1" } }); await tick();
  out.mockEnd = shown.html;
  out.mockSaved = calls.filter((c) => c[0] === "quiz_attempt").map((c) => c[2].answers.map((a) => [a.n, a.got, a.skipped, a.chose, a.sure || ""]));
  // the clock runs out (the window closed meanwhile): handed in as it stands
  A["qz-play"]({ dataset: { id: "q1" } }); await tick();
  A["qz-timed"](); A["qz-min"]({ dataset: { min: "10" } }); A["qz-clock"]();
  const R = P().run; R.mock.ends = Date.now() - 1000;
  St.practice.showRun(R); await tick();
  out.timeUp = shown.html;
  // ---- the course tab: mixed practice beside New quiz for a course of problems, in the ⋯ menu for the others
  S.view = { name: "course", courseId: "c1", tab: "practice" };
  St.onGo.course(S.view); await tick();
  out.tabQuant = St.practice.tab(S.courses[0]);
  COURSE = course(2, false); St.practice.load("c1"); await tick();
  out.tabOther = St.practice.tab(S.courses[0]);
  A["menu-qz-more"]({ dataset: { cid: "c1" } });
  COURSE = course(1, true); St.practice.load("c1"); await tick();
  out.tabOne = St.practice.tab(S.courses[0]);
  // ---- mixed practice: played as a quiz, its try sent as one of each quiz
  calls.length = 0;
  await A["qz-mix"]({ dataset: { cid: "c1" } }); await tick();
  out.mixIntro = shown.html;
  A["qz-start"](); A["qz-pick"]({ dataset: { i: "0" } }); A["qz-check"](); A["qz-next"]();
  // a question's lecture moment opened half-way, then the toast's "Back to the quiz": the same mixed practice, on its
  // second question (quiz_get doesn't know "mix:c1": asked, it would say the quiz no longer exists)
  const mixRun = P().run;
  await A["pr-moment"]({ dataset: { day: "d1", part: "1", t: "0" } }); await tick();
  const back = toastActs[toastActs.length - 1];
  out.backToast = [back.m, back.label, back.act, back.data];
  shown.html = ""; const asked = calls.length;
  A["qz-resume"]({ dataset: back.data }); await tick();
  out.backSame = P().run === mixRun && P().run.pos === 1 && shown.html.includes("Week 6?");
  out.backAsked = calls.slice(asked).map((c) => c[0]);
  A["qz-pick"]({ dataset: { i: "2" } }); A["qz-check"](); A["qz-next"](); await tick();
  out.mixEnd = shown.html;
  out.mixSaved = calls.filter((c) => c[0] === "mixed_attempt").map((c) => [c[1], c[2].answers.map((a) => [a.n, a.got, a.from.plan_id, a.from.n])]);
  out.mixRow = St.mistakes.endRow(P().run, P().run.quiz.result.questions[1]);
  out.retryOnly = (shown.html.match(/data-act="qz-retry"[^>]*data-only="([^"]*)"/) || [])[1];
  A["qz-retry"]({ dataset: { id: "mix:c1", only: out.retryOnly } }); await tick();
  out.mixRetry = shown.html;
  // ---- a timed exam whose time runs out while another quiz is open: its toast's "See my results" opens that exam
  A["qz-play"]({ dataset: { id: "q1" } }); await tick();
  A["qz-timed"](); A["qz-min"]({ dataset: { min: "10" } }); A["qz-clock"]();
  const timed = P().run;
  A["qz-resume"]({ dataset: { id: "mix:c1" } }); await tick();          // (back to the mixed one: the exam waits)
  out.otherOpen = P().run !== timed && P().run.mixed;
  timed.mock.ends = Date.now() - 1000;
  await new Promise((r) => setTimeout(r, 1200));                         // (the clock's next second hands it in)
  const up = toastActs[toastActs.length - 1];
  out.upToast = [up.m, up.label, up.data];
  A["qz-resume"]({ dataset: up.data }); await tick();
  out.upShown = P().run === timed && shown.html.includes("Time ran out after 10 minutes.");
  // ---- the cards: before the exam, how sure
  calls.length = 0; shown.html = "";
  A["fc-study"]({ dataset: { cid: "c1" } }); await tick();
  out.card1 = shown.html;
  A["fc-sure"]({ dataset: { sure: "sure" } });
  out.card1shown = shown.html;
  A["fc-grade"]({ dataset: { g: "again" } }); await tick();
  A["fc-flip"](); A["fc-grade"]({ dataset: { g: "good" } }); await tick();
  A["fc-sure"]({ dataset: { sure: "unsure" } }); A["fc-grade"]({ dataset: { g: "good" } }); await tick();
  out.cardEnd = shown.html;
  out.grades = grades();
  // ---- Anki
  A["fc-export"]({ dataset: { cid: "c1" } });
  out.anki = shown.html;
  out.menus = menus;
  out.toasts = toasts;
  process.stdout.write(JSON.stringify(out), () => process.exit(0));
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_how_sure_a_timed_exam_mixed_practice_and_cards_before_the_exam(tmp_path):
    script = tmp_path / "d51.js"
    script.write_text(SCRIPT % {"i18n": json.dumps(str(WEB / "i18n.js")), "practice": json.dumps(str(WEB / "practice.js")),
                                "mistakes": json.dumps(str(WEB / "mistakes.js"))}, encoding="utf-8")
    run = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout)
    # how sure: asked before the check, marked (once, changed), gone after; said back at the end, kept with the try
    assert "How sure are you?" in out["q1"] and 'data-act="qz-sure" data-sure="sure" aria-pressed="false"' in out["q1"]
    assert 'class="fchip on" data-act="qz-sure" data-sure="sure" aria-pressed="true"' in out["q1sure"]
    assert "How sure are you?" not in out["q1checked"] and "Right!" in out["q1checked"]
    assert out["saved"] == [["sure", "sure", ""]]
    assert "How sure you were" in out["end"] and "Sure: 1 of 2 right" in out["end"]
    assert "You were sure of 1 you missed. It comes back in your flashcards tomorrow." in out["end"]
    # a timed exam: its start (the suggested time, then one picked), the clock, no answers shown, moving back and on
    assert "Timed exam" in out["intro"] and 'data-act="qz-timed"' in out["intro"]
    assert "No answers or hints until you hand them in" in out["timed"] and 'class="fchip on" data-act="qz-min" data-min="20"' in out["timed"]
    assert 'class="fchip on" data-act="qz-min" data-min="30"' in out["timed30"] and "Start the clock" in out["timed30"]
    m1 = out["m1"]
    assert "data-clock" in m1 and ("30:00" in m1 or "29:59" in m1) and "Question 1 of 3" in m1
    assert "Check my answer" not in m1 and "Skip" not in m1 and 'data-act="qz-mnext"' in m1 and 'data-act="qz-handin"' in m1
    assert "How sure are you?" in m1 and "Why" not in m1
    assert "qz-input" in out["m2"] and 'data-act="qz-mprev"' in out["m2"]
    assert 'class="qz-opt picked" data-act="qz-pick" data-i="1"' in out["back"] and "Not quite" not in out["back"]
    assert "Question 3 of 3" in out["m3"] and 'data-act="qz-mnext"' not in out["m3"] and "Hand in" in out["m3"]
    # handed in: the written answer is marked by the student, then the score and the time
    assert "Mark your answer 1 of 1" in out["review"] and "It gives the denominator" in out["review"] and "I got it" in out["review"]
    assert "Score: 1 of 3" in out["mockEnd"] and "Handed in after 1 of 30 minutes." in out["mockEnd"]
    assert "Not sure: 1 of 1 right" in out["mockEnd"]
    assert out["mockSaved"] == [[[1, 0, False, 1, ""], [2, 1, False, None, "unsure"], [3, 0, True, None, ""]]]
    assert "Time ran out after 10 minutes." in out["timeUp"] and "Score: 0 of 3" in out["timeUp"]
    # the course tab: the cards brought before the exam, how often Sure was right, mixed practice where it fits
    tab = out["tabQuant"]
    assert "3 cards come now so you see them before Midterm 2." in tab
    assert "When you said Sure, you were right 5 of 6 times in the last 30 days." in tab
    assert 'data-act="qz-mix"' in tab and "Mixed practice" in tab
    assert 'data-act="qz-mix"' not in out["tabOther"] and 'data-act="menu-qz-more"' in out["tabOther"]
    assert ["mix"] in out["menus"]
    assert "Mixed practice" not in out["tabOne"]
    # mixed practice: its own intro, its try sent with the quiz each answer comes from, its missed one again
    assert "Mixed practice" in out["mixIntro"] and "The next question comes from another week wherever it can" in out["mixIntro"]
    assert out["mixSaved"] == [["c1", [[1, 1, "q1", 1], [2, 0, "q2", 4]]]]
    assert "Score: 1 of 2" in out["mixEnd"] and 'data-key="q2|4"' in out["mixRow"]
    assert out["retryOnly"] == "2" and "Question 1 of 1" in out["mixRetry"] and "Week 6?" in out["mixRetry"]
    # back to a mixed practice from a question's lecture moment: the same run, where it was, nothing asked of Python
    assert out["backToast"] == ["Your quiz waits where you left it.", "Back to the quiz", "qz-resume", {"id": "mix:c1"}]
    assert out["backSame"] and "quiz_get" not in out["backAsked"]
    # a timed exam handed in by its clock while the mixed practice was open: the toast opens that exam's results
    assert out["otherOpen"] and out["upToast"] == ["Time is up: your timed exam was handed in.", "See my results", {"id": "q1"}]
    assert out["upShown"]
    assert not [x for x in out["toasts"] if x[1] == "error"]
    # the cards: the one brought before the exam says so; how sure shows the answer; the grades carry it and "by"
    assert "Before Midterm 2" in out["card1"] and "How sure are you?" in out["card1"] and "P(B|A)P(A)/P(B)" not in out["card1"]
    assert "P(B|A)P(A)/P(B)" in out["card1shown"] and "How sure are you?" not in out["card1shown"]
    assert out["grades"] == [["c1", "k1", "again", False, "sure", "2026-12-24T04:00:00"], ["c1", "k2", "good"],
                             ["c1", "k1", "good", False, "unsure", "2026-12-24T04:00:00"]]
    assert "Sure: 0 of 1 right" in out["cardEnd"] and "Not sure: 1 of 1 right" in out["cardEnd"]
    assert "You were sure of 1 card you forgot. It comes back tomorrow." in out["cardEnd"]
    assert "FSRS" in out["anki"]
