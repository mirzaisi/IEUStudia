"""The page's part of keeping a long batch going (app.js, catchup.js and chatactions.js in node, the queue bar in Edge):
Get lectures ready says that Windows sleeps when the lid closes, only for a batch of 2 hours or more and only on
Windows, and so does the chat's question for many class days (the course page's and the exam page's: their own tests);
the queue bar and its pane say "Plug in to keep going" while a batch of lectures runs on battery, on a line of its own
under the bar's second line so the lecture's title and what it does keep their room, and nothing for one lecture, a
paused queue, a batch about to end or a PC plugged in."""

import json

import test_page_feedback as feedback
from edge_page import browser
from edge_page import run as edge
from test_v4_pages import node, run

from studia import i18n

LID = "Leaving it overnight? Keep the lid open and plug in: Windows sleeps when the lid closes."
HOURS = "Transcribed one after another on this PC; this can take hours."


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
  ev({ type: "queue", jobs: two, batch: { ...batch, finished: 1, left_s: 300 }, paused: false, battery: true });
  out.short = shown();                                        // two short lectures on a graphics card: ends in 5 minutes
  ev({ type: "queue", jobs: two, batch: { ...batch, finished: 1, left_s: 3 * 3600 }, paused: false, battery: true });
  out.long = shown();
  t.load({ lang: "tr", table: { "Plug in to keep going": "Devam etmesi için prize tak" } });
  ev({ type: "queue", jobs: two, batch, paused: false, battery: true });
  out.tr = shown();
""")
    plug = "Plug in to keep going"
    assert plug in out["battery"] and 'title="Your PC is on battery. It may run out before the lectures are done."' in out["tip"]
    # (a line of its own under what the lecture does: not beside its title, and not on that line, which it cut)
    assert '<div class="q-detail"><span class="q-dtext">Transcribing</span></div><span class="q-power"' in out["tip"]
    assert plug in out["last"] and plug in out["long"]
    assert all(plug not in out[k] for k in ("plugged", "one", "paused", "older", "short"))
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


@node
def test_the_chats_transcribing_of_many_class_days_says_the_lid_sleeps_windows_too(tmp_path):
    """As the course page's Transcribe missing lectures: over 6 class days its question says it can take hours, and
    on Windows the lid line; a few class days ask as before."""
    out = feedback.run(tmp_path, """
  S.courses = [{ id: "e", code: "EEE 215", days: [] }];
  const days = (w) => Array.from({ length: 4 }, (_, i) => ({ day_key: `e|w${w}d${i}|lecture`, mine: true }));
  S.cd.e = { weeks: [{ no: 1, days: days(1) }, { no: 2, days: days(2) }] };
  const asked = []; St.ask = async (o) => { asked.push([o.title, o.text || ""]); return false; };
  await St.runAction({ action: "transcribe", weeks: [1, 2] }, "e");
  await St.runAction({ action: "transcribe", weeks: [1] }, "e");
  window.LS_LINUX = true;                                     // a Mac or Linux (LS_LINUX is set on a Mac too)
  await St.runAction({ action: "transcribe", weeks: [1, 2] }, "e");
  out.asked = asked;
""")
    many, few, mac = out["asked"]
    assert many == ["Transcribe 8 class days of EEE 215 on this PC?", HOURS + " " + LID]
    assert few == ["Transcribe 4 class days of EEE 215 on this PC?", ""]
    assert mac == ["Transcribe 8 class days of EEE 215 on this PC?", HOURS]


@node
def test_a_question_for_many_class_days_says_how_long_on_this_pc_and_the_lid_line(tmp_path):
    """Where the time is known on this PC (the app's speeds and its processor or card), the questions for many class
    days (the course page's, the chat's, Home's for an exam and for this week) say it in place of "this can take
    hours", and on Windows the lid line after it; a few class days from the chat say only the time."""
    out = feedback.run(tmp_path, """
  S.boot = { tx_speed: { gpu: { "large-v3-turbo": 22 }, cpu: { "large-v3-turbo": 1 } } };
  S.system = { ...(S.system || {}), gpu: { available: false } };              // the processor transcribes
  S.settings = { ...(S.settings || {}), model: "large-v3-turbo", device: "auto" };
  const day = (w, i) => ({ day_key: `e|w${w}d${i}|lecture`, mine: true, parts: 1, transcribed: false,
    recordings: [{ id: `r${w}${i}`, duration_s: 3000, status: "available" }] });
  const days = (w) => Array.from({ length: 4 }, (_, i) => day(w, i));
  const c = { id: "e", code: "EEE 215", days: [...days(1), ...days(2)], counts: {} };
  S.courses = [c]; S.cd.e = { weeks: [{ no: 1, days: days(1) }, { no: 2, days: days(2) }] };
  const asked = []; St.ask = async (o) => { asked.push(o.text || ""); return false; };
  const keys = c.days.map((d) => d.day_key);
  await A["crs-tx"]({ dataset: { id: "e" } });
  await St.runAction({ action: "transcribe", weeks: [1, 2] }, "e");
  await St.runAction({ action: "transcribe", weeks: [1] }, "e");
  await St.txExam(keys, c, el(), St.daysAudio(keys));
  window.LS_LINUX = true;                                     // a Mac or Linux (LS_LINUX is set on a Mac too)
  await St.txExam(keys, c, el(), St.daysAudio(keys));
  out.asked = asked; out.eight = St.txAbout(St.daysAudio(keys)); out.four = St.txAbout(St.daysAudio(keys.slice(0, 4)));
""")
    course, chat, few, home, mac = out["asked"]
    assert out["eight"] == "About 4.5–13.5 h on this PC" and out["four"].startswith("About ")
    long = "About 4.5–13.5 h on this PC, one lecture after another."
    assert course == chat == home == long + " " + LID
    assert few == out["four"] and mac == long


@node
def test_a_batch_well_under_two_hours_of_work_says_nothing_about_the_night(tmp_path):
    """7 class days of 2 × 50 minutes on a graphics card: "About 20 min–1 h on this PC" was followed by "Leaving it
    overnight?". Now the lid line comes from 2 hours of work, as in Get lectures ready (and when the time isn't
    known), the same for the course page, the chat and Home."""
    out = feedback.run(tmp_path, """
  S.boot = { tx_speed: { gpu: { "large-v3-turbo": 22 }, cpu: { "large-v3-turbo": 1 } } };
  S.system = { ...(S.system || {}), gpu: { available: true, libraries: true, vram_mb: 8000 } };
  S.settings = { ...(S.settings || {}), model: "large-v3-turbo", device: "auto" };
  const day = (w, i) => ({ day_key: `e|w${w}d${i}|lecture`, mine: true, parts: 2, transcribed: false,
    recordings: [{ id: `r${w}${i}a`, duration_s: 3000, status: "available" }, { id: `r${w}${i}b`, duration_s: 3000, status: "available" }] });
  const days = (w, n) => Array.from({ length: n }, (_, i) => day(w, i));
  const c = { id: "e", code: "EEE 215", days: [...days(1, 4), ...days(2, 3)], counts: {} };
  S.courses = [c]; S.cd.e = { weeks: [{ no: 1, days: days(1, 4) }, { no: 2, days: days(2, 3) }] };
  const asked = []; St.ask = async (o) => { asked.push(o.text || ""); return false; };
  const keys = c.days.map((d) => d.day_key);
  await A["crs-tx"]({ dataset: { id: "e" } });
  await St.runAction({ action: "transcribe", weeks: [1, 2] }, "e");
  await St.txExam(keys, c, el(), St.daysAudio(keys));
  out.asked = asked;
  out.two = St.longBatchText(2 * 3600 * 22);                  // exactly 2 hours of work on the card
  out.under = St.longBatchText(2 * 3600 * 22 - 22 * 60);
""")
    course, chat, home = out["asked"]
    assert course == chat == home == "About 20 min–1 h on this PC, one lecture after another."
    assert out["two"].endswith(" " + LID) and LID not in out["under"]


@browser
def test_the_battery_line_leaves_the_lecture_title_and_what_it_does_their_room(tmp_path):
    """Beside the bar's text it took 130-160 px from the title column (51 px left for "EEE 215 · 13 Eki 11:00" in
    Turkish at 1280 px); at the start of the second line it cut what the lecture does to "Transcribing passage 12 o…"
    ("Transcribing p…" in Turkish). Now it is a third line: the title and that line are as wide with it as without,
    neither that line nor its own words are cut, at 1280 by 800 and 1024 by 640, and the bar grows by that one line.
    The lecture's progress keeps updating after it, and the batch's time of whole hours says no "0 min"."""
    body = """
    const said = { en: "Transcribing passage 12 of 90", tr: "Parça 12/90 yazıya dökülüyor" };
    const job = (id, stage, lang) => ({ id, title: "EEE 215 · 13 Oct 11:00", stage, progress: 0.2, detail: said[lang] });
    const jobs = (lang) => [job("r1", "transcribing", lang), job("r2", "queued", lang), job("r3", "queued", lang)];
    const batch = { finished: 0, done: 0, failed: 0, total: 3, left_s: 3 * 3600 };
    const w = (s) => Math.round($(s).getBoundingClientRect().width);
    const cut = (e) => !!e && e.scrollWidth > e.clientWidth + 1;
    const look = async (battery, lang) => { window.__lsEvent({ type: "queue", jobs: jobs(lang), batch, paused: false, battery }); await tick(80);
      const p = $(".q-main .q-power");
      return { title: w(".q-main .q-title"), detail: w(".q-main .q-detail"), cut: cut($(".q-main .q-detail")), powerCut: cut(p),
        power: !!(p && p.checkVisibility() && p.parentElement.matches(".q-text") && p.previousElementSibling.matches(".q-detail")),
        h: Math.round($("#queue").getBoundingClientRect().height), batch: ($(".q-main .q-batch") || {}).textContent || "" }; };
    out.en = [await look(false, "en"), await look(true, "en")];
    t.load({ lang: "tr", table: %s }); St.render();
    out.tr = [await look(false, "tr"), await look(true, "tr")];
    window.__lsEvent({ type: "job", ...jobs("tr")[0], progress: 0.3, detail: "Parça 13/90 yazıya dökülüyor" }); await tick(50);
    out.after = [$(".q-main .q-detail").textContent, $(".q-main .q-power").textContent];
    window.__lsEvent({ type: "queue", jobs: [], batch: {} });
""" % json.dumps(i18n.table("tr"), ensure_ascii=False)
    for size in ("1280,800", "1024,640"):
        out = edge(tmp_path, body, size=size)
        for lang in ("en", "tr"):
            plain, battery = out[lang]
            assert not plain["power"] and battery["power"], (size, lang, out[lang])
            assert abs(battery["title"] - plain["title"]) <= 1 and battery["title"] >= 200, (size, lang, out[lang])
            assert abs(battery["detail"] - plain["detail"]) <= 1 and not battery["cut"] and not battery["powerCut"], (size, lang, out[lang])
            assert 10 <= battery["h"] - plain["h"] <= 22, (size, lang, out[lang])          # (one line of 12 px text)
        assert out["en"][1]["batch"] == "0 of 3 done · about 3 h left", out["en"]
        assert out["tr"][1]["batch"] == "0/3 bitti · yaklaşık 3 sa kaldı", out["tr"]
        assert "13/90" in out["after"][0] and "Devam etmesi için prize tak" in out["after"][1], out["after"]
