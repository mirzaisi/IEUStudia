"""5.3's look over (d53-ui-c): a time of whole hours says no "0 min" ("about 3 h left", not "about 3 h 0 min left"),
on the page and in the files; Home's question for many class days says class days on its button too, as its title
does (a class day can have more than one part, and every part is queued); and in Turkish that question's title and
its line on the time no longer both open with "Bu bilgisayarda"."""

import json

import test_page_feedback as feedback
from edge_page import browser, run as page_run
from test_v4_pages import node, run

from studia import i18n
from studia.outputs.common import format_duration

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)


@feedback.node
def test_a_time_of_whole_hours_says_no_zero_minutes(tmp_path):
    out = feedback.run(tmp_path, """
  const all = () => [t.dur(3 * 3600), t.dur(3 * 3600 + 5 * 60), t.dur(5 * 60), t.dur(3570), t.dur(7170), t.left(3 * 3600)];
  out.en = all();
  t.load({ lang: "tr", table: %s });
  out.tr = all();
""" % TR)
    # (3570 s is 59.5 min: rounded to a whole hour; 7170 s: 2 h)
    assert out["en"] == ["3 h", "3 h 5 min", "5 min", "1 h", "2 h", "about 3 h left"]
    assert out["tr"] == ["3 sa", "3 sa 5 dk", "5 dk", "1 sa", "2 sa", "yaklaşık 3 sa kaldı"]


@feedback.node
def test_a_short_time_never_says_zero_minutes(tmp_path):
    # (review of d53: a recording of 20 s said "0 min"; nothing at all is still "0 min")
    out = feedback.run(tmp_path, """
  out.en = [t.dur(20), t.dur(0), t.dur(29), t.dur(31)];
  t.load({ lang: "tr", table: %s });
  out.tr = [t.dur(20), t.dur(0)];
""" % TR)
    assert out["en"] == ["1 min", "0 min", "1 min", "1 min"] and out["tr"] == ["1 dk", "0 dk"]


@node
def test_the_queue_bars_last_half_minute_says_less_than_a_minute(tmp_path):
    # (review of d53: a batch with 20 s left said "about 0 min left" beside its count)
    out = run(tmp_path, """
  const bar = { innerHTML: "", hidden: false, offsetHeight: 40, style: {}, dataset: {}, contains: () => false,
    classList: { add: (c) => { if (c === "hidden") bar.hidden = true; }, remove: (c) => { if (c === "hidden") bar.hidden = false; },
      toggle() {}, contains: (c) => c === "hidden" && bar.hidden }, querySelector: () => null, querySelectorAll: () => [] };
  els["#queue"] = bar;
  const shown = () => plain(bar.innerHTML.replace(/<[^>]*>/g, " ").replace(/\\s+/g, " ").trim());
  const job = (id) => ({ id, title: "EEE 215 · lecture " + id, stage: id === "r1" ? "transcribing" : "queued", progress: 0.2, detail: "Transcribing" });
  const two = [job("r1"), job("r2")], batch = { finished: 1, done: 1, failed: 0, total: 3 };
  ev({ type: "queue", jobs: two, batch: { ...batch, left_s: 20 }, paused: false });
  out.short = shown();
  ev({ type: "queue", jobs: two, batch: { ...batch, left_s: 3 * 3600 }, paused: false });
  out.long = shown();
  t.load({ lang: "tr", table: %s });
  ev({ type: "queue", jobs: two, batch: { ...batch, left_s: 20 }, paused: false });
  out.tr = shown();
""" % TR)
    assert "1 of 3 done · less than a minute left" in out["short"] and "0 min" not in out["short"], out["short"]
    assert "1 of 3 done · about 3 h left" in out["long"], out["long"]
    assert "1/3 bitti · " + i18n.table("tr")["less than a minute left"] in out["tr"] and "0 dk" not in out["tr"], out["tr"]


def test_the_files_say_no_zero_minutes_either():
    assert format_duration(2 * 3600) == "2 h" and format_duration(2 * 3600 + 5 * 60) == "2 h 5 min"
    assert format_duration(40 * 60) == "40 min" and format_duration(20) == "<1 min" and format_duration(0) == "0 min"


@feedback.node
def test_homes_question_for_many_class_days_counts_class_days_on_its_button_too(tmp_path):
    out = feedback.run(tmp_path, """
  const asked = []; St.ask = async (o) => { asked.push([o.title, o.ok]); return false; };
  const day = (i) => ({ day_key: `e|2026-10-${10 + i}|lecture`, mine: true, parts: 2, transcribed: false,
    recordings: [{ id: `r${i}a`, duration_s: 3000, status: "available" }, { id: `r${i}b`, duration_s: 3000, status: "available" }] });
  const c = { id: "e", code: "EEE 215", days: Array.from({ length: 8 }, (_, i) => day(i)), counts: {} };
  S.courses = [c];
  const keys = c.days.map((d) => d.day_key);
  await St.txExam(keys, c, el(), 8 * 6000);
  t.load({ lang: "tr", table: %s });
  await St.txExam(keys, c, el(), 8 * 6000);
  out.asked = asked;
""" % TR)
    en, tr = out["asked"]
    assert en == ["Transcribe 8 class days of EEE 215 on this PC?", "Transcribe 8 class days"]
    assert tr == ["EEE 215 için 8 ders günü bu bilgisayarda yazıya dökülsün mü?", "8 ders gününü yazıya dök"]


def test_the_turkish_question_and_its_time_dont_both_open_with_on_this_pc():
    tr = i18n.table("tr")
    title = tr["Transcribe {n} class day of {course} on this PC?"]
    for line in ("About {time} on this PC, one lecture after another.", "Transcribed one after another on this PC; this can take hours."):
        assert tr[line].startswith("Bu bilgisayarda") and not title.startswith("Bu bilgisayarda"), (title, tr[line])


@browser
def test_settings_what_is_counted_link_stays_whole(tmp_path):
    # (its row's text grew with the facts above: in Turkish "Neler sayılıyor" fell over two lines)
    out = page_run(tmp_path, """
    St.go({ name: "settings" }); await tick(200); St.settingsGo("sec-about", true); await until(() => $("#set-usage a.ext")); await tick(60);
    const a = $("#set-usage a.ext");
    out.link = [a.textContent, getComputedStyle(a).whiteSpace, a.getClientRects().length];
""")
    assert "error" not in out, out
    assert out["link"] == ["What is counted", "nowrap", 1], out
