"""5.0, round 2 of the flows (practice.js, mystudy.js, examroom.js, app.js in node, the 5.0 pages' harness): a quiz's
end says right, partly and wrong apart and its retry says exactly which it asks; the Study tab doesn't say "Nothing
made yet" above the course's quizzes, and a quiz just started keeps its row until the course's list has it; My
study's Go over them leads back; the exam page's export and print are one labelled menu."""

from test_v5_pages_page import node, run


@node
def test_the_quiz_end_counts_right_partly_and_wrong_and_the_retry_says_which(tmp_path):
    out = run(tmp_path, """
  const q = (n) => ({ n, type: "short", q: "Question " + n, model: "A", points: [] });
  const R = (answers, removed = []) => ({ id: "q1", cid: "c", quiz: { title: "Bayes", result: { questions: [1, 2, 3, 4, 5].map(q), removed } },
    order: [0, 1, 2, 3, 4], pos: 5, answers, saved: true, saving: false, only: [], started: "" });
  const end = (r) => { St.practice.showRun(r); return els["#overlay"].innerHTML; };
  // a score of 3 of 5: two right, two partly right (a half each), one wrong; a removed question is in none of them,
  // nor in the total
  out.mixed = end(R({ 1: { got: 1 }, 2: { got: 0.5 }, 3: { got: 0.5 }, 4: { got: 0 }, 5: { got: 1 } }));
  out.wrong = end(R({ 1: { got: 1 }, 2: { got: 0 }, 3: { got: 0 }, 4: { got: 1 }, 5: { got: 1 } }, [3]));
  out.partly = end(R({ 1: { got: 0.5 }, 2: { got: 1 }, 3: { got: 1 }, 4: { got: 1 }, 5: { got: 1 } }));
""")
    m = out["mixed"]
    assert "Score: 3 of 5" in m and "2 right" in m and "2 partly right" in m and "1 wrong" in m and "You got" not in m
    assert "Try these 3 again" in m and 'data-only="2,3,4"' in m
    w = out["wrong"]
    assert "Score: 3 of 4" in w and "3 right" in w and "1 wrong" in w and "partly" not in w
    assert "Try the 1 wrong one again" in w and 'data-only="2"' in w
    assert "Try the 1 partly right one again" in out["partly"] and "wrong" not in out["partly"].split("qz-tally")[1].split("</div>")[0]


@node
def test_the_study_tab_says_what_is_missing_and_keeps_a_quiz_just_started(tmp_path):
    out = run(tmp_path, """
  await St.mystudy.load(); await tick();
  const c = S.courses[0];
  // only a quiz made for the course: not "Nothing made yet" above its quizzes
  spy("study_list", { ok: true, due: 0, courses: [], items: [{ id: "q1", course_id: "c", kind: "quiz", title: "Subspaces", status: "done", created_at: ago(1), weeks: [9] }] });
  await St.mystudy.load(); await tick();
  out.quizOnly = text(St.mystudy.courseHTML(c));
  spy("study_list", { ok: true, due: 0, courses: [], items: [] });
  await St.mystudy.load(); await tick();
  out.none = text(St.mystudy.courseHTML(c));
  // a quiz started from an exam's page: the course's list read just then doesn't have it yet, its row stays
  S.view = { name: "exam", courseId: "c", key: "quiz:3" };
  St.practice.quizStarted("c", { id: "z9", course_id: "c", status: "queued", scope: { weeks: [9, 10], focus: "Quiz 3", questions: 10 } }, false, true);
  out.view = { name: S.view.name, tab: S.view.tab, show: S.view.show };
  await St.practice.load("c"); await tick();
  out.rows = S.practice.course.c.quizzes.map((x) => x.id);
  out.tab = text(St.practice.tab(c));
""")
    assert "No videos, guides or cheatsheets yet" in out["quizOnly"] and "Nothing made yet" not in out["quizOnly"]
    assert "Nothing made yet" in out["none"]
    assert out["view"] == {"name": "course", "tab": "practice", "show": "z9"}
    assert out["rows"] == ["z9"] and "Writing your quiz" in out["tab"] and "for Quiz 3" in out["tab"]


@node
def test_go_over_them_leads_back_and_the_exam_page_s_menu_is_labelled(tmp_path):
    out = run(tmp_path, """
  St.go({ name: "study" }); await tick();
  A["er-practice"]({ dataset: { cid: "c" } }); await tick();
  out.view = { name: S.view.name, tab: S.view.tab, from: S.view.from && S.view.from.name };
  out.crumb = els["#top"].innerHTML.includes('data-act="back"') || (St.crumbs.course ? St.crumbs.course(S.view) : "").includes('data-act="back"');
  // another of the course's tabs meanwhile: its Back stays
  A["course-tab"]({ dataset: { tab: "weeks" } }); await tick();
  out.tabFrom = S.view.tab + ":" + (S.view.from && S.view.from.name);
  A.back(); await tick(); out.back = S.view.name;
  // My study's All transcripts: the page's top bar says the same words
  A["my-transcripts"](); await tick(); out.lib = [S.view.name, St.crumbs.library ? "" : els["#top"].innerHTML.includes("All transcripts")];
  // from the course's own page: no Back (it is where it was)
  St.go({ name: "course", courseId: "c" }); A["er-practice"]({ dataset: { cid: "c" } }); out.fromCourse = S.view.from || null;
  // the exam page: export and print in one ⋯ with words, not two bare icons
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  const h = view();
  out.icons = [h.includes('data-act="er-export"'), h.includes('data-act="er-print"'), /data-act="er-more-menu" aria-haspopup="menu" title="Export or print"/.test(h)];
  let items = null; St.menu = (el, list) => { items = list; };
  A["er-more-menu"]({}); out.menu = items.map((x) => x.label);
""")
    assert out["view"] == {"name": "course", "tab": "practice", "from": "study"}
    assert out["crumb"] and out["tabFrom"] == "weeks:study" and out["back"] == "study" and out["fromCourse"] is None
    assert out["lib"] == ["library", True]
    assert out["icons"] == [False, False, True] and out["menu"] == ["Export for AI chat", "Print or save as PDF"]
