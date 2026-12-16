"""5.0, round 4 (study), on the page (app.js, plans.js, practice.js, mistakes.js, mystudy.js, examroom.js and home.js in
node with the exam page's harness; made-up data): an exam's parts count a guide or videos only for the exam weeks
they cover (a guide of weeks 5–6 is no "ready" for a final of weeks 1–16) and the next step still offers the guide;
a guess its outcomes moved says so; a study guide's references are chips that open the lecture or the file's page and
its solutions are folded; its page has the cheatsheet's buttons; a flashcard sitting counts cards finished of the
cards it began with; cards open on their Flashcards; an empty Flashcards card offers Make cards; a quiz's result row
says its maths as text (no piece of a drawn formula past the cut)."""

import re

from test_examroom_page import node, run


@node
def test_a_guide_counts_only_for_the_exam_weeks_it_covers(tmp_path):
    out = run(tmp_path, """
  require(web + "/home.js");
  const P = St.examParts, base = room(FINAL), done = { ...base.material, todo: [], missing: [] };
  const guide = (weeks, status = "done") => ({ id: "g" + weeks.join(""), kind: "prep", status, title: "", weeks, focus: "", created_at: "" });
  const meter = (r) => P.parts(r).find((x) => x[1] === "Study guide");
  const at = (condensed) => ({ ...base, material: done, condensed });
  out.part = meter(at([guide([5, 6])]));
  out.whole = meter(at([guide(FINAL.weeks)]));
  out.two = meter(at([guide([5, 6]), guide([1, 2, 3, 4])]));
  out.writing = meter(at([guide([5, 6], "running")]));
  out.none = meter(at([]));
  // the next step: the videos first, then the guide while it doesn't cover the exam's weeks
  const vids = { id: "v", kind: "videos", status: "done", title: "", weeks: FINAL.weeks, focus: "", created_at: "" };
  out.stepPart = P.stepOf(at([vids, guide([5, 6])]));
  out.stepWhole = P.stepOf(at([vids, guide(FINAL.weeks)]));
  out.videosPart = P.parts(at([{ ...vids, weeks: [1, 2, 3, 4] }]))[1];
  // on the exam's own page: the same meter
  St.mocks.exam_room = () => ({ ok: true, room: at([guide([5, 6])]) });
  A["ready-open"]({ dataset: { cid: "c", name: "Final Exam" } }); await tick();
  out.page = text(view()); out.pageHtml = view();
""")
    # (review: a long value squeezed the meter's name away: a short one, the weeks said in its title)
    assert out["part"][2] == "2 / 16" and out["part"][4:] == ["weeks 5–6 of 1–16", "weeks"]
    assert abs(out["part"][3] - 2 / 16) < 1e-9
    assert out["whole"][2:] == ["ready", 1]
    assert out["two"][2] == "6 / 16" and out["two"][4] == "weeks 1–6 of 1–16" and abs(out["two"][3] - 6 / 16) < 1e-9
    assert out["writing"][2:] == ["being made", None] and out["none"][2:] == ["not made", None]
    assert out["stepPart"] == {"k": "guide"} and out["stepWhole"] is None          # (its quiz taken: nothing left)
    assert out["videosPart"][2] == "4 / 16" and abs(out["videosPart"][3] - 4 / 16) < 1e-9
    assert "Study guide 2 / 16 weeks" in out["page"] and "Study guide ready" not in out["page"]
    assert '<div class="h5-meter" title="weeks 5–6 of 1–16">' in out["pageHtml"] and '<b>2 / 16<small class="u"> weeks</small></b>' in out["pageHtml"]


@node
def test_a_guess_its_outcomes_moved_says_so(tmp_path):
    out = run(tmp_path, """
  const q4 = { ...QUIZ3, key: "quiz:4", no: 4, name: "Quiz 4", week: 15, weeks: [12, 13, 14, 15], weeks_from: "guessed", guessed: [12, 13, 14, 15], covers: [], guess_los: true };
  const r = room(q4);
  r.assessment.origin = { from: "guessed", since: "", announcement: null, los: [7, 8] };
  St.mocks.exam_room = () => ({ ok: true, room: r });
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:4" } }); await tick();
  out.text = text(view());
""")
    assert "Covers weeks 12–15 · a guess from its outcomes (LO7–LO8)" in out["text"]


GUIDE = r"""## What to expect
- RL natural response: "the quiz is on these topics" [28 October 2026]
- Power: example 2 [EEE 215 Week 5 v3.pdf, pp. 24–26]
- Not on this PC [Week 9 notes.pdf, p. 3]
- A note [sic] and a citation [L1 P2 14:05] and `code [28 October 2026]`
- Review: [Lecture, 28 October 2026] and [28 October 2026, 21 October 2026] and [EEE 215 Week 5 v3.pdf, slide 12]
- Unknown [L7 P1 10:00] and [Old notes.pptx] and [3, 5]

## Practice
**Question 1**

Find $i(t)$ [Week 5 v3, p. 12; 21 Oct].

> **Solution.** The time constant is $\tau = RC$.
>
> $$i(t) = 2e^{-t/5}\,\mathrm{A}$$

> A quote that is no solution.
"""


@node
def test_a_study_guides_references_open_what_they_name_and_its_solutions_fold(tmp_path):
    out = run(tmp_path, """
  const guide = { id: "pg", course_id: "c", title: "Weeks 5–6 study guide", status: "done", stage: "done", progress: 1, scope: { kind: "prep", weeks: [5, 6] },
    result: { kind: "prep", markdown: %s },
    refs: { files: [{ id: "w5", name: "EEE 215 Week 5 v3.pdf", title: "Week 5" }], days: [{ day_key: "c|2026-10-28|lecture", date: "2026-10-28", ref: "L1" }, { day_key: "c|2026-10-21|lecture", date: "2026-10-21", ref: "L2" }] } };
  require(web + "/cheatsheet.js");
  S.planCache.pg = guide; S.view = { name: "plan", planId: "pg" };
  out.html = St.views.plan(S.view);
  const menus = []; St.menu = (el, items) => menus.push(items.map((x) => (x === "-" ? "-" : x.label)));
  A["menu-plan"]({ dataset: { id: "pg" } });
  S.planCache.cs = { id: "cs", course_id: "c", title: "Sheet", status: "done", scope: { kind: "sheet", weeks: [5] }, result: { kind: "sheet", pdf: "x.pdf", topics: [] } };
  A["menu-plan"]({ dataset: { id: "cs" } });
  out.sheet = St.views.plan({ name: "plan", planId: "cs" });
  out.menus = menus;
  out.updates = []; St.make = { open: (o) => out.updates.push(o.update ? { update: o.update.id } : o) };
  A["plan-update"]({ dataset: { id: "pg" } }); A["plan-update"]({ dataset: { id: "cs" } });
  out.link = St.guideBody.refChips('<p><a href="https://example.org/x">see [28 October 2026]</a> and [28 October 2026]</p>', guide.refs, "c");
""" % ("JSON.parse(" + repr(__import__("json").dumps(GUIDE)) + ")"))
    h = out["html"]
    assert '<button class="ref-chip" data-act="open-day" data-day="c|2026-10-28|lecture" data-cite="28 October 2026"' in h
    assert 'data-act="pr-page" data-cid="c" data-id="w5" data-page="24" data-cite="EEE 215 Week 5 v3.pdf, pp. 24–26"' in h
    assert '<span class="ref-chip quiet">Week 9 notes.pdf, p. 3</span>' in h               # (not one it read: quiet)
    assert "[sic]" in h and "<code>code [28 October 2026]</code>" in h
    # (review) a lecture's mark opens its lecture; a comma between two, "Lecture," before one, a slide
    assert 'data-act="open-day" data-day="c|2026-10-28|lecture" data-cite="L1 P2 14:05"' in h and "[L1 P2 14:05]" not in h
    assert "[Lecture, 28 October 2026]" not in h and 'data-cite="21 October 2026"' in h and "[28 October 2026, 21 October 2026]" not in h
    assert 'data-id="w5" data-page="12" data-cite="EEE 215 Week 5 v3.pdf, slide 12"' in h
    # one the app can't open: a quiet chip, never raw brackets; no reference in "[3, 5]"; nothing inside a link
    assert '<span class="ref-chip quiet">L7 P1 10:00</span>' in h and '<span class="ref-chip quiet">Old notes.pptx</span>' in h
    assert "[3, 5]" in h and out["link"].startswith('<p><a href="https://example.org/x">see [28 October 2026]</a> and <button class="ref-chip"')
    # two in one bracket: the file by its words ("Week 5 v3"), and a day without its year
    assert 'data-id="w5" data-page="12" data-cite="Week 5 v3, p. 12"' in h and 'data-day="c|2026-10-21|lecture" data-cite="21 Oct"' in h
    sol = h.split('<details class="pl-sol">')
    assert len(sol) == 2 and "Show solution" in sol[1] and "Solution.</b> The time constant" in sol[1]
    assert "<blockquote><p>A quote that is no solution.</p></blockquote>" in h
    # the guide and the cheatsheet: the same buttons, Open PDF on the page, the rest in its ⋯
    assert h.count('data-act="pk-pdf"') == 1 and 'data-how="open"' in h and "Save PDF…" not in h
    assert out["sheet"].count('data-act="pk-pdf"') == 1 and 'data-how="open"' in out["sheet"]
    # (review) Update on both too, before Open PDF
    for page, pid in ((h, "pg"), (out["sheet"], "cs")):
        acts = page.split('class="pl-acts"')[1].split("</div>")[0]
        assert acts.index(f'data-act="plan-update" data-id="{pid}"') < acts.index('data-act="pk-pdf"'), acts
    assert out["updates"] == [{"update": "pg"}, {"cid": "c", "kind": "sheet", "key": "", "focus": "", "weeks": [5]}]
    assert out["menus"][0] == ["Save PDF…", "Show in folder", "Open as Markdown", "-", "Delete"]
    assert out["menus"][1] == ["Save PDF…", "Show in folder", "-", "Delete"]


@node
def test_a_flashcard_sitting_counts_cards_finished_and_never_goes_back(tmp_path):
    out = run(tmp_path, """
  const cards = ["k1", "k2", "k3", "k4"].map((id) => ({ id, q: "Q " + id, a: "A", source: null, state: { step: -1 }, next: {} }));
  St.mocks.cards_session = () => ({ ok: true, total: 4, cards: cards.map((c) => ({ ...c })) });
  St.mocks.cards_grade = (cid, id, g) => ({ ok: true, state: { step: g === "again" ? 0 : -1, due: new Date(Date.now() + (g === "again" ? 6e4 : 864e5)).toISOString().slice(0, 19), next: {} } });
  await St.practice.study("c");
  const seen = () => { const h = overlay(); if (!h.includes('class="fc-bar"')) return ["end", 100];
    return [text((h.match(/<span class="dim sm">([^<]*)<\\/span>/) || [])[1] || ""), +((h.match(/class="fc-bar"[^>]*><i style="width:(\\d+)%/) || [])[1])]; };
  out.steps = [seen()];
  const grades = ["again", "good", "again", "good"], X = () => St.S.practice.study;
  for (let i = 0; X() && X().queue[X().pos] && i < 20; i++) { await St.practice.gradeCard(grades[i] || "good"); out.steps.push(seen()); }
  out.answers = X() ? X().done : -1;
""")
    steps = out["steps"]
    assert steps[0] == ["0/4 done", 0]
    widths = [w for _, w in steps]
    assert widths == sorted(widths), steps                                     # never back, with Agains in it
    assert ["1/4 done", 25] in steps and steps[-1] == ["end", 100] and out["answers"] == 6     # (6 answers, 4 cards)
    assert steps[1] == ["0/4 done", 0]                                     # (an Again: the card isn't finished)
    assert all(s.split(" ")[0].endswith("/4") for s, _ in steps if s != "end")       # (the cards it began with)


@node
def test_cards_open_on_their_flashcards_and_an_empty_one_offers_make_cards(tmp_path):
    out = run(tmp_path, """
  require(web + "/home.js");
  out.row = St.madeRow({ id: "fc1", kind: "cards", course_id: "c", title: "Weeks 5–6 cards", status: "done", weeks: [5, 6], created_at: "" });
  out.quizRow = St.madeRow({ id: "q9", kind: "quiz", course_id: "c", title: "Q", status: "running", weeks: [5], created_at: "" });
  A["pr-open"]({ dataset: { cid: "c", show: "cards" } }); out.view = { ...S.view }; await tick();
  St.mocks.practice_course = () => ({ ok: true, deck: { total: 0, today: 0 }, quizzes: [], card_sets: [], mistakes: [], stressed: { weeks: [], not_needed: [], counts: {}, total: 0 } });
  const c = S.courses[0];
  delete S.practice.course.c; await tick(); St.practice.tab(c, {}); await tick();
  out.empty = St.practice.tab(c, {}, { stressed: false });
  // (review) the toast of a finished set names its course: two courses' "Weeks 5–6 cards" told apart
  const before = toasts.length;
  St.onEvents.plan({ kind: "cards", id: "fc2", course_id: "c", status: "done", title: "Weeks 5–6 cards" });
  out.toast = toasts.slice(before).join(" ");
  out.code = S.courses[0].code;
""")
    assert 'data-act="pr-open" data-cid="c" data-show="cards"' in out["row"]
    assert 'data-act="pr-open" data-cid="c" data-show="q9"' in out["quizRow"]
    assert out["view"]["name"] == "course" and out["view"]["tab"] == "practice" and out["view"]["show"] == "cards"
    cards = out["empty"].split('pr-cards')[1]
    assert 'data-act="fc-make" data-cid="c"' in cards and "Make cards" in cards and "Nothing to study today" not in cards
    # (review) in its header at the right, as Quizzes has New quiz; no row of buttons under it
    assert f"Cards ready: {out['code']} · Weeks 5–6 cards" in out["toast"], out["toast"]
    head = cards.split('class="pr-h"')[1].split("</div>")[0]
    assert head.index('class="spacer"') < head.index('data-act="fc-make"') < head.index('data-act="menu-fc"') and "pr-acts" not in cards


@node
def test_a_result_rows_maths_is_text_cut_cleanly(tmp_path):
    out = run(tmp_path, """
  globalThis.katex = require(web + "/vendor/katex/katex.min.js"); require(web + "/math.js");
  const q = { n: 2, type: "short", q: "A $2\\\\,\\\\Omega$ source resistor is shared by a dummy loop carrying $i_d = 5\\\\,\\\\mathrm{A}$ and a mesh carrying $i_4$ with $\\\\frac{1}{2}$ of it\\nmore", model: "x" };
  const R = { id: "q1", cid: "c", quiz: { result: { questions: [q], removed: [], not_here: [] } }, answers: { 2: { got: 1 } } };
  out.row = St.mistakes.endRow(R, q);
  out.plain = [StudiaMath.plain("**Bold** and $x^2 + y_{12}$, $\\\\sqrt{a+b}$ and $\\\\alpha \\\\to \\\\infty$"), StudiaMath.plainTex("e^{-t/\\\\tau}")];
  // review: an invisible "\\left." left its dot, a root's index its brackets, a matrix its environment's name
  out.more = ["\\\\left.\\\\frac{dv}{dt}\\\\right|_{t=0}", "\\\\sqrt[3]{x}", "\\\\sqrt[k+1]{x+y}", "\\\\sqrt[ab]{x}", "\\\\begin{bmatrix}1&2\\\\\\\\3&4\\\\end{bmatrix}",
    "\\\\begin{array}{cc}a&b\\\\end{array}", "A \\\\& B", "\\\\left( x \\\\right)", "\\\\bigl. y \\\\bigr|"].map(StudiaMath.plainTex);
""")
    row = out["row"]
    assert 'class="qz-res-t" title="A 2 Ω source resistor is shared by a dummy loop carrying i_d = 5 A and a mesh carrying i₄ with 1/2 of it"' in row
    assert "katex" not in row and "$" not in row and "more" not in row
    assert out["plain"] == ["Bold and x² + y₁₂, √(a+b) and α → ∞", "e^(-t/τ)"]
    assert out["more"] == ["dv/dt|ₜ₌₀", "³√x", "ᵏ⁺¹√(x+y)", "ab√x", "1 2; 3 4", "a b", "A & B", "( x )", "y |"]
