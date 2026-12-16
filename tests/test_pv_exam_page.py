"""An exam's page as preview d draws it (examroom.js with pv-exam.css, in node with the exam page's harness): the days
left in their own box on the course's cover, its weeks as cards (each week's lectures transcribed, or its videos
watched once the video plan is made, with the weeks the lecturer said will be in it), the plan's next videos with
YouTube's pictures and Continue, each kind with its picture, and the ask bar that starts the chat and sends the
question."""

import re

from test_examroom_page import WEB, node, run


@node
def test_the_cover_counts_the_days_and_the_week_cards_say_what_each_week_has(tmp_path):
    out = run(tmp_path, """
  require(web + "/covers.js");                                            // (the pictures: index.html loads it before app.js)
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  out.html = view(); out.text = text(view());
  A["xm-week"]({ dataset: { no: "10" } }); out.week = { name: S.view.name, tab: S.view.tab, jumpWeek: S.view.jumpWeek };
""")
    h, t = out["html"], out["text"]
    assert 'class="view-inner er-page xm-page tone" style="--h:' in h                         # the course's colours
    assert '<div class="cover xm-cover"><svg class="art"' in h                               # the course's cover
    assert "3 days left" in t and "in 3 days" not in t                                       # (its own box)
    assert "9 Topic 9 1 file" in t and "10 Topic 10 1/2" in t                                # a week's files, its lectures transcribed
    assert 'title="1 of 2 lectures transcribed"' in h
    assert out["week"]["name"] == "course" and out["week"]["tab"] == "weeks"
    assert out["week"]["jumpWeek"] in (10, None)                                            # (None: scrolled to it already)
    # each kind with its picture; nothing made yet for the videos: Make (not the main button: something is missing)
    assert h.count('class="kind-pic tone"') >= 5 and 'class="card xm-kind videos" data-made="0"' in h
    assert 'class="xm-tiles"' not in h


@node
def test_a_made_video_plan_shows_its_next_videos_and_what_each_week_has_watched(tmp_path):
    out = run(tmp_path, """
  require(web + "/covers.js");
  const plan ={ id: "v1", course_id: "c", status: "done", marks: { "v:1": true }, scope: { kind: "videos", weeks: [9, 10] },
    result: { likely: [{ type: "", concepts: ["k2"] }], items: [
      { n: 1, kind: "lecture", day_key: DAY, date: "2026-11-16", part: 1, start: 60, end: 600, minutes: 9, role: "required", weeks: [9], concepts: ["k1"], why: "The table as your lecturer uses it" },
      { n: 2, video: "abc", title: "Normal distribution", url: "https://www.youtube.com/watch?v=abc&t=30s", minutes: 8, role: "required", weeks: [10], concepts: ["k2"], why: "Read the z table" },
      { n: 3, video: "def", title: "A backup", url: "https://www.youtube.com/watch?v=def", minutes: 5, role: "alternative", alternative_to: 2, weeks: [10], concepts: ["k2"] },
      { n: 4, video: "ghi", title: "Solved problems", url: "https://www.youtube.com/watch?v=ghi", minutes: 57, role: "required", weeks: [10], concepts: ["k3"], why: "" }] } };
  spy("plan_get", { ok: true, plan });
  const base = room(QUIZ3);
  St.mocks.exam_room = () => ({ ok: true, room: { ...base, condensed: [{ id: "v1", kind: "videos", status: "done", title: "", weeks: [9, 10], focus: "Quiz 3", created_at: "" }, ...base.condensed] } });
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick(); await tick();
  out.html = view(); out.text = text(view()); out.got = called("plan_get");
  // the lecturer's recording not watched yet: it comes first, on the course's cover, and opens in the player
  St.mocks.plan_get = () => ({ ok: true, plan: { ...plan, marks: {} } });
  await St.examroom.load("c", "quiz:3", true); await tick();
  out.own = view();
""")
    h, t = out["html"], out["text"]
    assert out["got"] == [["v1"]]
    assert "Videos 1 of 3 watched · 1 h 5 min left" in t and "A backup" not in t               # (a backup hangs under its video)
    assert 'data-act="plan-open" data-id="v1"' in h and "All videos" in t
    # Continue opens the next one where its part begins; not the black button while something is missing
    assert '<button class="btn  sm" data-act="url" data-url="https://www.youtube.com/watch?v=abc&amp;t=30s">' in h
    assert '<img src="https://i.ytimg.com/vi/abc/mqdefault.jpg" alt="" loading="lazy">' in h and "Normal distribution" in t and "Solved problems" in t
    assert "8 min" in t and "Read the z table" in t
    assert "9 Topic 9 1/1" in t and "10 Topic 10 0/2 Likely" in t                            # watched per week; the one said to be in it
    assert re.findall(r'class="card xm-kind (\w+)"', h) == ["videos", "guide", "sheet", "quiz", "cards"]
    own = out["own"]
    assert 'class="xm-thumb own"' in own and "Your lecturer" in own and "Your lecture of" in own
    assert 'data-act="plan-lecture" data-id="v1" data-day="c|2026-11-16|lecture" data-part="1" data-from="60" data-until="600"' in own


@node
def test_the_ask_bar_starts_the_chat_and_sends_the_question_at_once(tmp_path):
    out = run(tmp_path, """
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick();
  out.html = view();
  S.chat = S.chat || {};
  let asked = [], sent = []; St.chatPicker = (cid, o) => { asked.push([cid, o.days]); S.chat.draft = { course_id: cid }; return Promise.resolve(); };
  A["chat-suggest"] = (el) => { sent.push(el.dataset.text); };
  els["#xm-ask-in"] = { value: "  What is a z-score?  " };
  A["er-ask"]({ dataset: {} }); await tick();
  out.box = els["#xm-ask-in"].value;
  A["xm-idea"]({ dataset: { q: "What will be in it?" } }); await tick();
  out.sent = sent; out.asked = asked;
  // (no chat could be started: the question waits in the chat's box)
  S.chat.draft = null; St.chatPicker = () => Promise.resolve();
  A["xm-idea"]({ dataset: { q: "Give me one like the quiz" } }); await tick();
  out.typed = S.chat.input;
""")
    h = out["html"]
    assert 'placeholder="Ask anything about Quiz 3"' in h and 'class="xm-send" data-act="er-ask"' in h
    assert 'data-act="xm-idea" data-q="Give me one like the quiz"' in h
    assert out["box"] == "" and out["sent"] == ["What is a z-score?", "What will be in it?"]
    assert out["asked"] == [["c", ["c|2026-11-16|lecture"]]] * 2
    assert out["typed"] == "Give me one like the quiz"


@node
def test_the_parts_and_the_next_step_are_home_s_under_the_weeks_and_beside_the_page(tmp_path):
    out = run(tmp_path, """
  require(web + "/home.js");                                              // (St.examParts: Home's parts and next step)
  const plan = { id: "v1", course_id: "c", status: "done", marks: { "v:1": true }, scope: { kind: "videos", weeks: [9, 10] },
    result: { likely: [], items: [{ n: 1, video: "a", title: "A", url: "https://www.youtube.com/watch?v=a", minutes: 9, role: "required", weeks: [9] },
      { n: 2, video: "b", title: "B", url: "https://www.youtube.com/watch?v=b", minutes: 50, role: "required", weeks: [10] }] } };
  spy("plan_get", { ok: true, plan });
  const base = room(QUIZ3), done = { ...base.material, todo: [], missing: [] };
  St.mocks.exam_room = () => ({ ok: true, room: { ...base, material: done, condensed: [{ id: "v1", kind: "videos", status: "done", title: "", weeks: [9, 10], focus: "Quiz 3", created_at: "" }] } });
  A["ready-open"]({ dataset: { cid: "c", key: "quiz:3" } }); await tick(); await tick();
  out.html = view();
""")
    h = out["html"]
    row, side = h.split('class="xm-left-row"')[1].split('class="xm-side"')[0], h.split('class="card xm-left"')[1]
    meters = lambda s: [re.sub(r"<[^>]+>", " ", m).split() for m in re.findall(r'<div class="h5-meter">(.*?)</div>', s)]
    # separate parts, each with its own count (never one number for all): the videos as watched
    assert [m[0] for m in meters(row)] == ["Lectures", "Videos", "Study", "Quiz"] and meters(row)[1][1:] == ["1", "/", "2"]
    # the next step: the videos left, with their minutes, opening the next one; beside the page as the black button
    assert 'data-act="url" data-url="https://www.youtube.com/watch?v=b"' in row and "Finish the videos, 50 min" in row
    assert "What's left" in side and '<button class="btn primary xm-step noprint" data-act="url"' in side


def test_the_look_loads_after_the_pages_it_restyles():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert page.index('href="pages5.css"') < page.index('href="pv-exam.css"')
    css = (WEB / "pv-exam.css").read_text(encoding="utf-8")
    assert "@media print" in css and ".xm-dock" in css.split("@media print")[1]
