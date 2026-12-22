"""The page's part of keeping a long batch going (app.js and catchup.js in node): Get lectures ready says that Windows
sleeps when the lid closes, only for a batch of 2 hours or more and only on Windows; the queue bar and its pane say
"Plug in to keep going" while a batch of lectures runs on battery, and nothing for one lecture, a paused queue or a PC
plugged in."""

from test_v4_pages import node, run

LID = "Leaving it overnight? Keep the lid open and plug in: Windows sleeps when the lid closes."


@node
def test_get_lectures_ready_says_the_lid_sleeps_windows_only_for_a_long_batch(tmp_path):
    out = run(tmp_path, """
  require(web + "/catchup.js");
  els["#cu-body"] = el();
  S.courses = [{ id: "m", code: "MATH 250", display_name: "Linear Algebra", days: [], counts: {} }];
  const est = (audio, speed) => () => ({ ok: true, courses: [{ course_id: "m", code: "MATH 250", name: "Linear Algebra", lectures: 6, days: 2,
    audio_s: audio, materials: 0, other_sections: 0, needs_section: false, waiting: 0, waiting_days: 0, sections: [], my_section: null,
    unknown: 0, unknown_audio_s: 0, unknown_days: 0 }], lectures: 6, days: 2, audio_s: audio, materials: 0, work_s: audio / speed, speed,
    gpu: speed > 1, audio_mb: 217, needs_section: [], unknown: 0 });
  const body = async () => { await A["course-sync"]({ dataset: { id: "m" } }); await tick(); return plain(els["#cu-body"].innerHTML).replace(/<[^>]*>/g, " ").replace(/\\s+/g, " "); };
  St.mocks.catch_up_estimate = est(5 * 3000, 0.6);            // 5 lectures on the processor: about 7 hours
  out.long = await body();
  St.mocks.catch_up_estimate = est(4320, 0.6);                // exactly 2 hours of work
  out.two = await body();
  St.mocks.catch_up_estimate = est(4200, 0.6);                // a little under
  out.under = await body();
  St.mocks.catch_up_estimate = est(5 * 3000, 12);             // the same lectures on a graphics card: 21 minutes
  out.card = await body();
  window.LS_LINUX = true;                                     // a Mac or Linux (LS_LINUX is set on a Mac too)
  St.mocks.catch_up_estimate = est(5 * 3000, 0.6);
  out.mac = await body();
""")
    assert LID in out["long"] and "Your PC may get loud for a while." in out["long"]
    assert LID in out["two"] and LID not in out["under"] and LID not in out["card"]
    assert LID not in out["mac"] and "Your PC may get loud for a while." in out["mac"]


@node
def test_the_queue_bar_says_plug_in_while_a_batch_runs_on_battery(tmp_path):
    out = run(tmp_path, """
  const bar = { innerHTML: "", hidden: false, offsetHeight: 40, style: {}, dataset: {}, contains: () => false,
    classList: { add: (c) => { if (c === "hidden") bar.hidden = true; }, remove: (c) => { if (c === "hidden") bar.hidden = false; },
      toggle() {}, contains: (c) => c === "hidden" && bar.hidden }, querySelector: () => null, querySelectorAll: () => [] };
  els["#queue"] = bar;
  const shown = () => plain(bar.innerHTML.replace(/<[^>]*>/g, " ").replace(/\\s+/g, " ").trim());
  const job = (id) => ({ id, title: "EEE 215 · lecture " + id, stage: id === "r1" ? "transcribing" : "queued", progress: 0.2, detail: "Transcribing" });
  const two = [job("r1"), job("r2")], batch = { finished: 0, done: 0, failed: 0, total: 2 };
  ev({ type: "queue", jobs: two, batch, paused: false, battery: true });
  out.battery = shown(); out.tip = bar.innerHTML;
  ev({ type: "queue", jobs: two, batch, paused: false, battery: false });
  out.plugged = shown();
  ev({ type: "queue", jobs: [job("r1")], batch: { finished: 0, done: 0, failed: 0, total: 1 }, paused: false, battery: true });
  out.one = shown();
  ev({ type: "queue", jobs: [job("r2")], batch: { finished: 1, done: 1, failed: 0, total: 2 }, paused: false, battery: true });
  out.last = shown();                                         // the last of a batch of two: still a batch
  ev({ type: "queue", jobs: two, batch, paused: true, battery: true });
  out.paused = shown();
  ev({ type: "queue", jobs: two, batch, paused: false });     // an older Python says nothing about it
  out.older = shown();
  t.load({ lang: "tr", table: { "Plug in to keep going": "Devam etmesi için prize tak" } });
  ev({ type: "queue", jobs: two, batch, paused: false, battery: true });
  out.tr = shown();
""")
    plug = "Plug in to keep going"
    assert plug in out["battery"] and 'title="Your PC is on battery. It may run out before the lectures are done."' in out["tip"]
    assert plug in out["last"]
    assert all(plug not in out[k] for k in ("plugged", "one", "paused", "older"))
    assert "Devam etmesi için prize tak" in out["tr"]


@node
def test_the_jobs_pane_says_it_too(tmp_path):
    out = run(tmp_path, """
  const box = () => ({ innerHTML: "", querySelector: () => null, querySelectorAll: () => [] });
  const parts = { ".qp-ctl": box(), ".qp-sum": box(), ".qp-jobs": box(), ".qp-done": box() };
  const pane = { innerHTML: "", dataset: {}, style: {}, classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
    contains: () => false, querySelector: (s) => parts[s] || null, querySelectorAll: () => [] };
  els["#qpane"] = pane; els["#queue"] = el();
  S.qpOpen = true;
  const job = (id) => ({ id, title: "EEE 215 · lecture " + id, stage: "queued", progress: 0, detail: "Waiting" });
  ev({ type: "queue", jobs: [job("r1"), job("r2")], batch: { finished: 0, done: 0, failed: 0, total: 2 }, paused: false, battery: true });
  out.sum = parts[".qp-sum"].innerHTML;
""")
    assert "Plug in to keep going" in out["sum"]
