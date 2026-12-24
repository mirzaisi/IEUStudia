"""An exam's weeks on the page (5.0; chatactions.js, plans.js and effort.js in node): pressing a chat's suggestion keeps
the weeks it names, with Undo, and nothing else does; the student's own are asked about; the buttons above the chat box
open with the newest suggestion; a typed "/plan" keeps its weeks; an exam the app doesn't know goes on as typed; a
plan's Update opens the Make window; the line about Claude's level shows once."""

import pytest
from test_quickvideos_page import node, run

SETUP = """
  const iso = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); };
  const Q3 = { key: "quiz:3", kind: "quiz", no: 3, name: "Quiz 3", week: 12, weeks: [9, 10, 11, 12], weeks_from: "guessed", ahead: true, los: [], files: [], on: { date: iso(5), from: "announced" }, listed: true, date: iso(5) };
  const FIN = { ...Q3, key: "final:0", kind: "final", no: 0, name: "Final Exam", week: 14, weeks: [1, 2, 3], on: { date: iso(20), end: iso(26), from: "week" } };
  D.assessments = [Q3, FIN];
  const weeksOf = (n) => Array.from({ length: n }, (_, i) => ({ no: i + 1, topic: "T" + (i + 1), start: "2026-11-02", end: iso(9), current: i === 10, past: false, files: 1, files_ready: 1, lectures: 1, lectures_done: 1, missing: [], todo_days: [], students: [] }));
  spy("plan_options", () => ({ ok: true, model: "sonnet", ai: { available: true }, assessments: [Q3, FIN], general: [], weeks: weeksOf(14) }));
  spy("plan_estimate", { ok: true, estimate: null });
  const known = (name) => (/quiz\\s*3|3\\. quiz/i.test(name) ? Q3 : /final/i.test(name) ? FIN : null);
  spy("exam_match", (cid, name) => ({ ok: true, exam: known(name) }));
  spy("exam_chat_weeks", (cid, name, weeks) => { const e = known(name); return e ? { ok: true, saved: true, exam: { ...e, weeks, weeks_from: "chat" }, undo: { weeks: [], from: "yours" } } : { ok: true, saved: false, exam: null }; });
  spy("exam_undo_weeks", { ok: true, exam: Q3 });
  const block = (a) => "Here.\\n```ieustudia\\n" + JSON.stringify(a) + "\\n```";
  const chat = (...answers) => { S.view = { name: "chat" }; S.chat = { ...S.chat, id: "x", draft: null,
    data: { id: "x", course_id: "c1", days: [], messages: answers.flatMap((a, i) => [{ seq: 2 * i + 1, role: "user", text: "q", status: "done" }, { seq: 2 * i + 2, role: "assistant", text: a, status: "done" }]) } }; };
  const press = async (a, seq = 2, usage = { all_weeks: true }) => { const c = St.actionCards(block(a), seq, false, { seq, status: "done", usage }); await A["chat-action"]({ dataset: { key: seq + ":0" } }); await tick(); return text(c.html); };
  // what the Make window (create.js, not loaded here) is opened with: the weeks and the exam
  const made = []; A["plan-new"] = (el) => { made.push({ ...el.dataset }); };
  const last = () => made[made.length - 1] || {};
  const on = () => String(last().weeks || "").split(",").filter(Boolean).map(Number);
  const picked = () => last().focus || "";
  out.days = { quiz: iso(5), final: iso(20), week: iso(7) };
"""


def page(tmp_path, body):
    return run(tmp_path, SETUP + body)


@node
def test_only_a_press_keeps_the_weeks_and_it_can_be_undone(tmp_path):
    out = page(tmp_path, """
  const a = { action: "exam_weeks", focus: "Quiz 3", weeks: [3, 9, 10] };
  chat(block(a));
  St.actionCards(block(a), 2, false, { seq: 2, status: "done" }); await tick();
  out.unpressed = called("exam_chat_weeks").length;
  out.card = await press(a);
  out.saved = called("exam_chat_weeks"); out.toasts = toasts.map(text); out.html = toasts.join("");
  await A["exam-weeks-undo"]({ dataset: { cid: "c1", key: "quiz:3", before: '{"weeks":[],"from":"yours"}' } });
  out.undone = called("exam_undo_weeks"); out.last = text(toasts[toasts.length - 1]);
  await press({ action: "prep_pack", focus: "Quiz 3", weeks: [3, 9, 10] });
  out.plan = { saved: called("exam_chat_weeks").length, weeks: on(overlay()), picked: picked(overlay()) };
  await press({ action: "exam_weeks", focus: "Quiz 9", weeks: [3] });
  out.unknown = text(toasts[toasts.length - 1]);
""")
    assert out["unpressed"] == 0 and "Quiz 3 covers weeks 3, 9, 10" in out["card"] and "Save" in out["card"]
    assert out["saved"] == [["c1", "Quiz 3", [3, 9, 10], False]]
    assert "Quiz 3 covers weeks 3, 9, 10 Undo" in out["toasts"][-1] and 'data-act="exam-weeks-undo"' in out["html"]
    assert out["undone"] == [["c1", "quiz:3", {"weeks": [], "from": "yours"}]] and out["last"] == "Quiz 3 covers weeks 9–12"
    assert out["plan"]["saved"] == 2 and out["plan"]["weeks"] == [3, 9, 10] and out["plan"]["picked"].startswith("Quiz 3")
    assert "Quiz 9 isn't in this course's plan" in out["unknown"]


@node
def test_the_card_shows_its_weeks_saved_after_a_redraw_and_in_the_chat_opened_again_until_they_change(tmp_path):
    """5.3.2: its button says where the weeks go and is done (with the Exam room) once they are the exam's: at once
    after the press, after a redraw, in the chat opened again and from the start when the exam had them already. An
    Undo, the student's own weeks kept or a later announcement make it a button again; a second press saves again."""
    out = page(tmp_path, """
  let weeks = Q3.weeks, from = "guessed";                     // Quiz 3 as the app has it (exams.py), presses change it
  const now = () => ({ ...Q3, weeks, weeks_from: from });
  spy("exam_chat_weeks", (cid, name, w, replace) => {
    if (String(w) === String(weeks)) return { ok: true, saved: false, exam: now() };
    if (from === "yours" && !replace) return { ok: true, saved: false, ask: true, weeks: w, exam: now() };
    const undo = { weeks, from }; weeks = w; from = "chat"; return { ok: true, saved: true, exam: now(), undo };
  });
  let hold = false;                                           // (a check that doesn't answer: the press alone shows it)
  spy("exam_chat_weeks_saved", (cid, name, w) => (hold ? new Promise(() => {}) : { ok: true, exam: now(), saved: String(w) === String(weeks) }));
  spy("exam_undo_weeks", (cid, key, before) => { weeks = before.weeks; from = before.from; return { ok: true, exam: now() }; });
  let answer = false; St.ask = async () => answer;
  const a = { action: "exam_weeks", focus: "Quiz 3", weeks: [3, 9, 10] };
  const draw = () => St.actionCards(block(a), 2, false, { seq: 2, status: "done", usage: {} }).html;
  const card = (h = draw()) => ({ text: text(h.split('<div class="act-sugs">')[0]), done: /<button class="btn sm" disabled>/.test(h), room: /data-act="ready-open" data-cid="c1" data-key="quiz:3"/.test(h) });
  const shown = async () => { draw(); await tick(); return card(); };      // (asked, then drawn with the answer)
  const checks = () => called("exam_chat_weeks_saved").length;
  const save = async () => { A["chat-action"]({ dataset: { key: "2:0" } }); await tick(); return card(); };
  const reopen = () => chat(block(a));
  reopen();
  out.before = await shown(); out.asked = called("exam_chat_weeks_saved")[0];
  hold = true; out.pressed = await save(); hold = false; out.saves = called("exam_chat_weeks");
  const n = checks(); out.redrawn = card(); out.redrawnChecks = checks() - n;
  reopen(); out.reopened = await shown(); out.reopenedChecks = checks() - n;
  await A["exam-weeks-undo"]({ dataset: { cid: "c1", key: "quiz:3", before: JSON.stringify({ weeks: Q3.weeks, from: "guessed" }) } });
  out.undone = await shown(); out.undoneWeeks = weeks;
  out.again = await save(); out.savesAgain = called("exam_chat_weeks").length;
  weeks = [11]; from = "yours"; reopen();
  out.mine = await shown();
  await save(); out.keptCard = await shown(); out.keptWeeks = weeks;
  answer = true; out.replaced = await save(); out.replacedWith = called("exam_chat_weeks").pop();
  weeks = [9, 10]; from = "announced"; reopen();                          // an announcement said the coverage since
  out.announced = await shown();
  weeks = [3, 9, 10]; from = "announced"; reopen();                       // what the exam covers already
  const saves = called("exam_chat_weeks").length; out.equal = await shown(); out.equalSaves = called("exam_chat_weeks").length - saves;
  weeks = [5]; from = "yours"; St.examWeeksChanged(); out.roomSet = await shown();      // set in the Exam room meanwhile
""")
    assert out["before"] == {"text": "Quiz 3 covers weeks 3, 9, 10 Every tool then uses these weeks. Save to exam plan", "done": False, "room": False}
    assert out["asked"] == ["c1", "Quiz 3", [3, 9, 10]]
    assert out["pressed"] == {"text": "Quiz 3 covers weeks 3, 9, 10 Every tool uses these weeks now. · Exam room Saved to exam plan", "done": True, "room": True}
    assert out["saves"] == [["c1", "Quiz 3", [3, 9, 10], False]]
    assert out["redrawn"] == out["pressed"] and out["redrawnChecks"] == 0
    assert out["reopened"] == out["pressed"] and out["reopenedChecks"] == 1
    assert out["undone"] == out["before"] and out["undoneWeeks"] == [9, 10, 11, 12]
    assert out["again"] == out["pressed"] and out["savesAgain"] == 2
    assert out["mine"] == out["before"]
    assert out["keptCard"] == out["before"] and out["keptWeeks"] == [11]          # Keep mine: still a button
    assert out["replaced"] == out["pressed"] and out["replacedWith"] == ["c1", "Quiz 3", [3, 9, 10], True]
    assert out["announced"] == out["before"]
    assert out["equal"] == out["pressed"] and out["equalSaves"] == 0
    assert out["roomSet"] == out["before"]


@node
def test_the_same_card_in_two_answers_follows_the_exam_in_both(tmp_path):
    """The chat suggested it twice: one check, and its answer draws both again (from the start, after a press of the
    second and after its Undo)."""
    out = page(tmp_path, """
  let weeks = [3, 9, 10];                                     // (the exam covers them already)
  spy("exam_chat_weeks_saved", (cid, name, w) => ({ ok: true, exam: { ...Q3, weeks }, saved: String(w) === String(weeks) }));
  spy("exam_chat_weeks", (cid, name, w) => { const undo = { weeks, from: "guessed" }; weeks = w; return { ok: true, saved: true, exam: { ...Q3, weeks: w, weeks_from: "chat" }, undo }; });
  spy("exam_undo_weeks", (cid, key, before) => { weeks = before.weeks; return { ok: true, exam: { ...Q3, weeks } }; });
  const a = { action: "exam_weeks", focus: "Quiz 3", weeks: [3, 9, 10] };
  const html = {};                                            // each answer as the chat shows it (app.js draws it again)
  St.renderChatMsg = (m) => { html[m.seq] = St.actionCards(m.text, m.seq, false, m).html; };
  const done = () => [2, 4].map((s) => /<button class="btn sm" disabled>/.test(html[s] || ""));
  const drawAll = () => S.chat.data.messages.filter((m) => m.role === "assistant").forEach(St.renderChatMsg);
  chat(block(a), block(a)); drawAll(); await tick();
  out.fromStart = done(); out.checks = called("exam_chat_weeks_saved").length;
  weeks = Q3.weeks; chat(block(a), block(a)); drawAll(); await tick();
  out.reopened = done();
  A["chat-action"]({ dataset: { key: "4:0" } }); await tick(); out.pressed = done();
  await A["exam-weeks-undo"]({ dataset: { cid: "c1", key: "quiz:3", before: JSON.stringify({ weeks: Q3.weeks, from: "guessed" }) } });
  await tick(); out.undone = done();
""")
    assert out["fromStart"] == [True, True] and out["checks"] == 1
    assert out["reopened"] == [False, False]
    assert out["pressed"] == [True, True]
    assert out["undone"] == [False, False]


@node
def test_the_preview_keeps_a_pressed_card_saved_until_its_undo(tmp_path):
    out = run(tmp_path, """
  S.cd.c1 = { assessments: [{ key: "quiz:3", kind: "quiz", name: "Quiz 3", weeks: [9, 10, 11, 12], weeks_from: "guessed" }] };
  const was = await St.mocks.exam_chat_weeks_saved("c1", "Quiz 3", [3, 9, 10]);
  const saved = await St.mocks.exam_chat_weeks("c1", "Quiz 3", [3, 9, 10]);
  const after = await St.mocks.exam_chat_weeks_saved("c1", "Quiz 3", [3, 9, 10]);
  await St.mocks.exam_undo_weeks("c1", "quiz:3");
  out.states = [was.saved, saved.saved, after.saved, (await St.mocks.exam_chat_weeks_saved("c1", "Quiz 3", [3, 9, 10])).saved,
    (await St.mocks.exam_chat_weeks_saved("c1", "Quiz 3", [9, 10, 11, 12])).saved];
""")
    assert out["states"] == [False, True, True, False, True]


@node
def test_saving_weeks_it_has_already_says_so(tmp_path):
    out = page(tmp_path, """
  const now = { ...Q3, weeks: [3, 9, 10], weeks_from: "chat" };
  spy("exam_chat_weeks", { ok: true, saved: false, exam: now });
  const a = { action: "exam_weeks", focus: "Quiz 3", weeks: [3, 9, 10] };
  chat(block(a)); await press(a); out.toasts = toasts.map(text);
""")
    assert len(out["toasts"]) == 1 and "Quiz 3 covers weeks 3, 9, 10" in out["toasts"][0] and "Undo" not in out["toasts"][0]


@node
def test_a_card_from_before_5_0_opens_with_its_weeks_and_saves_nothing(tmp_path):
    """Its weeks were the ones to make the plan for, not all the exam covers (no usage.all_weeks on the answer)."""
    out = page(tmp_path, """
  const a = { action: "prep_pack", focus: "Quiz 3", weeks: [9] };
  chat(block(a)); await press(a, 2, {}); out.old = { weeks: on(overlay()), picked: picked(overlay()) };
  out.none = called("exam_chat_weeks").length;
  await press({ ...a, action: "video_plan" }); out.before = called("exam_chat_weeks").length;
  A["ready-open"] = () => {};
  await press({ action: "get_ready", focus: "Quiz 3", weeks: [9] }, 2, {}); out.room = called("exam_chat_weeks").length;
""")
    assert out["old"]["weeks"] == [9] and out["old"]["picked"].startswith("Quiz 3")
    assert out["none"] == 0 and out["room"] == out["before"] == 1     # (only the marked one between them saved)


@node
def test_weeks_the_student_set_are_asked_about(tmp_path):
    out = page(tmp_path, """
  const mine = { ...Q3, weeks: [11], weeks_from: "yours" };
  spy("exam_chat_weeks", (cid, name, weeks, replace) => replace ? { ok: true, saved: true, exam: { ...mine, weeks, weeks_from: "chat" }, undo: { weeks: [11], from: "yours" } }
    : { ok: true, saved: false, ask: true, weeks, exam: mine });
  let said = null, answer = false; St.ask = async (o) => { said = o; return answer; };
  chat("x");
  await press({ action: "prep_pack", focus: "Quiz 3", weeks: [3, 9, 10] });
  out.asked = said; out.kept = { calls: called("exam_chat_weeks").length, weeks: on(overlay()) };
  answer = true;
  await press({ action: "prep_pack", focus: "Quiz 3", weeks: [3, 9, 10] });
  out.replaced = { last: called("exam_chat_weeks").pop(), weeks: on(overlay()) };
""")
    assert out["asked"]["title"] == "Change the weeks of Quiz 3?" and "week 11" in out["asked"]["text"]
    assert out["kept"] == {"calls": 1, "weeks": [11]}
    assert out["replaced"] == {"last": ["c1", "Quiz 3", [3, 9, 10], True], "weeks": [3, 9, 10]}


@node
def test_the_buttons_above_the_box_use_the_newest_suggestion_and_save_nothing(tmp_path):
    out = page(tmp_path, """
  chat(block({ action: "video_plan", focus: "Quiz 3", weeks: [3, 9, 10, 11], topics: ["Span"] }),
       block({ action: "video_plan", focus: "Quiz 3", weeks: [3, 9, 10], topics: ["Subspaces", "Basis"] }), "Good luck!");
  let opened = null; const real = A["plan-new"]; A["plan-new"] = (el) => { opened = { ...el.dataset }; return real(el); };     // (and made)
  A["chat-cmd"]({ dataset: { cmd: "plan" } }); await tick(60);
  out.plan = opened; out.weeks = on(overlay()); out.picked = picked(overlay());
  A["chat-cmd"]({ dataset: { cmd: "prep" } }); await tick(60); out.prep = opened;
  St.slashCommand("/plan quiz 3 weeks 8 9"); await tick(60); out.typed = opened; out.typedWeeks = on(overlay());
  chat("No suggestion here."); A["chat-cmd"]({ dataset: { cmd: "plan" } }); await tick(60); out.none = opened;
  out.saved = called("exam_chat_weeks");
""")
    assert out["plan"] == {"id": "c1", "kind": "videos", "focus": "Quiz 3", "key": "quiz:3", "day": "", "weeks": "3,9,10",
                           "topics": "Subspaces, Basis"}
    assert out["weeks"] == [3, 9, 10] and out["picked"].startswith("Quiz 3")
    assert out["prep"] == {**out["plan"], "kind": "prep"}
    assert (out["typed"]["focus"], out["typed"]["weeks"], out["typedWeeks"]) == ("Quiz 3", "8,9", [8, 9])
    assert (out["none"]["focus"], out["none"]["weeks"]) == ("", "") and out["saved"] == []


@node
@pytest.mark.parametrize("typed,focus,weeks", [
    ("/plan quiz 3 weeks 8 9", "Quiz 3", "8,9"), ("/plan weeks 8 9 quiz 3", "Quiz 3", "8,9"),
    ("/plan quiz 5 weeks 4-6", "Quiz 5", "4,5,6"), ("/plan 5. quiz 8. ve 9. hafta", "5. quiz", "8,9"),
    ("/plan quiz 5 week 3 and 9", "Quiz 5", "3,9"), ("/plan quiz 5", "Quiz 5", ""),
    ("/plan quiz 3 hafta 8 9", "Quiz 3", "8,9"), ("/plan quiz 3 hafta 8", "Quiz 3", "8"),
    ("/plan vize 2 haftalar 5 6", "Midterm 2", "5,6"), ("/plan quiz 5 haftaları 5 6", "Quiz 5", "5,6"),
    ("/plan vize 8. hafta", "Midterm", "8"),
    ("/plan weeks 2, 4", "", "2,4"), ("/plan 2 4", "", "2,4"),
    # a course's number is no week
    ("/plan EEE 215", "", ""), ("/plan EEE 215 week 5", "", "5"), ("/plan MATH 250 5. hafta", "", "5"),
    ("/plan week 215", "", ""), ("/plan quiz 3 EEE 215 weeks 8 9", "Quiz 3", "8,9")])
def test_a_typed_command_keeps_its_weeks_and_its_exam(tmp_path, typed, focus, weeks):
    import json

    out = page(tmp_path, f"""
  chat("x"); let opened = null; A["plan-new"] = (el) => {{ opened = {{ ...el.dataset }}; }};
  St.slashCommand({json.dumps(typed)}); await tick(); out.got = [opened.focus, opened.weeks];
""")
    assert out["got"] == [focus, weeks]


@node
def test_an_exam_the_app_does_not_know_goes_on_as_typed_with_its_day(tmp_path):
    out = page(tmp_path, """
  chat("x");
  const day = iso(12); out.day = day;
  await press({ action: "prep_pack", focus: "Quiz 5: subspaces", weeks: [3, 9], date: day });
  out.got = last();
""")
    # (the Make window keeps it as typed, its day with it and no deadline field: test_create_page.py)
    got = out["got"]
    assert (got["focus"], got["weeks"], got["day"]) == ("Quiz 5: subspaces", "3,9", out["day"])


@node
def test_a_plans_update_opens_the_make_window_with_that_plan(tmp_path):
    """Pinned on purpose (owner, 14 Dec): Update no longer opens the old dialog (with its deadline) but the Make window
    (create.js, not loaded here: what it is given), which makes a new version of the plan (test_create_page.py)."""
    out = page(tmp_path, """
  const opened = []; St.make = { open: (o) => { opened.push(o); } };
  S.planCache.p1 = { id: "p1", course_id: "c1", status: "done", scope: { kind: "videos", weeks: [9], focus: "Quiz 3", focus_key: "quiz:3", deadline: iso(-3) } };
  A["plan-update"]({ dataset: { id: "p1" } }); await tick(60);
  out.opened = opened.map((o) => o.update && o.update.id); out.dialog = overlay().includes('data-act="pd-go"');
""")
    assert out["opened"] == ["p1"] and out["dialog"] is False


@node
def test_the_line_about_claudes_level_shows_until_it_is_dismissed(tmp_path):
    out = page(tmp_path, """
  S.settings = { claude_raised: "new" }; S.view = { name: "home" };
  out.shown = text(St.effortRaised()); out.home = St.views.home ? St.views.home(S.view).includes("eff-raised-ok") : null;
  S.system.ai.provider = "chatgpt"; out.other = St.effortRaised(); S.system.ai.provider = "claude";
  await A["eff-raised-ok"](); out.sent = S.settings.claude_raised; out.after = St.effortRaised();
""")
    assert out["shown"].startswith("Claude now thinks a bit longer before answering. Change it in Settings.")
    assert out["home"] is True and out["other"] == "" and out["after"] == ""
    assert out["sent"] == "done"
