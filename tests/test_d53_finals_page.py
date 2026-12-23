"""5.3's finals items on the page (in Edge with the preview's made-up data): What do I need on the final? asks for the
grades before it shows any letter, then says the best letter within reach and the parts still without a grade; in
the finals fortnight Today's plan is the top of Home's right column, each exam's day and time stay whole and its
countdown is readable; Home's cover transcribes its lectures with a click of its own, the first days' card
transcribes this week, and every Transcribe button says how long it takes on this PC."""

import json
import re

import pytest
from edge_page import browser, run

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
CID = "17933"
FINALS = """
  const cid = "%(cid)s";
  const counts = { lectures: { done: 5, of: 12 }, files: { done: 3, of: 4 }, practised: { answers: 30, reviews: 12 }, made: { done: 1, of: 2 }, missed: 4, todo: 7 };
  // (a lecture the cover's Quiz 3 doesn't offer: its 16 Nov is the cover's own Transcribe, left out of the plan)
  const planDays = [`${cid}|2026-11-23|lecture`];
  St.mocks.finals = () => ({ ok: true, on: true, plan: [
      { kind: "transcribe", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: planDays.length,
        days: planDays, audio: Object.fromEntries(planDays.map((k) => [k, 3000])) },
      { kind: "cards", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", n: 18 },
      { kind: "weak", course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", week: 9, why: "missed", n: 3, quiz: "" }],
    exams: [{ course_id: cid, code: "MATH 240", key: "syllabus:Final Exam:16", name: "Final Exam", kind: "final", needs_day: false,
              when: { date: "2026-12-28", time: "09:00", from: "announced", days: 8 }, counts },
            { course_id: "19226", code: "EEE 215", key: "syllabus:Final Exam:16", name: "Final Exam", kind: "final", needs_day: true,
              when: { date: "2026-12-28", from: "week", end: "2027-01-08", days: 8 }, counts }] });
""" % {"cid": CID}


@browser
def test_the_grade_dialog_asks_for_the_grades_first_then_says_the_best_letter_and_whats_missing(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "course", courseId: "%(cid)s", tab: "overview" }); await until(() => $("#view .ov-card .fn-grade-btn"));
    $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    const look = () => ({ wait: ($("#overlay .fn-wait") || {}).textContent || "", letters: $$("#overlay .fn-letter").length,
      best: ($("#overlay .fn-best") || {}).textContent || "", marked: $$("#overlay .fn-letter.best b").map((b) => b.textContent),
      notes: $$("#overlay .fn-note").map((n) => n.textContent.trim()) });
    out.first = look();
    t.load({ lang: "tr", table: %(tr)s }); St.closeModal(); $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    out.tr = look(); t.load({ lang: "en", table: {} }); St.closeModal(); $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    const grade = async (i, v) => { const was = $("#fn-result").innerHTML, el = $$("#overlay .fn-part")[i].querySelector("[data-f=grade]");
      el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); await until(() => $("#fn-result").innerHTML !== was); await tick(100); };
    await grade(0, "80"); out.one = look();
    t.load({ lang: "tr", table: %(tr)s }); St.closeModal(); $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    out.oneTr = look(); t.load({ lang: "en", table: {} }); St.closeModal(); $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc"));
    await grade(1, "60"); out.both = look();
    // a grade IEULearn filled in counts as a grade (it stays IEULearn's, dashed), but the midterm nobody typed is
    // still asked for: at 0 it put every letter out of reach
    St.closeModal();
    const was = St.mocks.final_grades, labs = (p) => ({ ...p, grade: 85, auto: { n: 2, names: ["Lab 1", "Lab 2"] } });
    St.mocks.final_grades = (c) => { const r = was(c); r.parts = r.parts.map((p, i) => (i === 0 ? labs(p) : { ...p, grade: null }));
      r.result = { ...r.result, ok: true, parts: 2, graded: 1, empty: 1, missing: ["Midterm"], best: null }; return r; };
    $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc")); await tick(100);
    out.auto = { ...look(), dashed: !!$("#overlay .fn-g.auto") };
    // every part with a grade, one of them IEULearn's: the letters
    St.closeModal();
    St.mocks.final_grades = (c) => { const r = was(c); r.parts = r.parts.map((p, i) => (i === 0 ? labs(p) : i === 1 ? { ...p, grade: 70 } : p));
      r.result = { ...r.result, ok: true, parts: 2, graded: 2, empty: 0, missing: [], best: { letter: "BB", from: 80, need: 84, state: "need" } }; return r; };
    $("#view .fn-grade-btn").click(); await until(() => $("#overlay .fn-calc")); await tick(100);
    out.autoAll = { ...look(), dashed: !!$("#overlay .fn-g.auto") };
""" % {"cid": CID, "tr": TR})
    first, tr = out["first"], out["tr"]
    # before any grade: one line of what to do, no letter "out of reach"
    assert first["wait"] == "Type your grades and I'll show what you need on the final for each letter."
    assert first["letters"] == 0 and first["best"] == "" and first["notes"] == []
    assert tr["wait"] == "Notlarını yaz, her harf için finalde kaç gerektiğini göstereyim." and tr["letters"] == 0
    # 20 % at 80 and the midterm empty: still no letter (at 0 the "best" would be DC with 98, where 75 on the midterm
    # gives BA with 93), the midterm asked for by name
    one = out["one"]
    assert one["wait"] == ("Type your Midterm grade too (or the one you expect), and I'll show what you need on the "
                           "final for each letter.")
    assert one["letters"] == 0 and one["best"] == "" and one["notes"] == []
    assert out["oneTr"]["wait"] == ("Midterm için de aldığın ya da beklediğin notu yaz, her harf için finalde kaç "
                                    "gerektiğini göstereyim.") and out["oneTr"]["letters"] == 0
    both = out["both"]                                      # + 30 % at 60: 34; BB needs 92, BA 102
    assert both["wait"] == "" and both["letters"] == 7
    assert both["best"] == "Best within reach: BB, with 92 on the final." and both["marked"] == ["BB"] and both["notes"] == []
    auto = out["auto"]
    assert auto["dashed"] and auto["letters"] == 0 and auto["best"] == "" and "Midterm grade too" in auto["wait"]
    auto_all = out["autoAll"]
    assert auto_all["dashed"] and auto_all["wait"] == "" and auto_all["letters"] == 7 and auto_all["marked"] == ["BB"]


@browser
def test_finals_mode_puts_todays_plan_at_the_top_of_the_right_column(tmp_path):
    out = run(tmp_path, FINALS + """
    St.go({ name: "home" }); await until(() => $("#view .fn-block") && $("#view .h5-hero") && $("#view .fn-today")); await tick(300);
    const col = $("#view .h5-top .h5-col"), kids = col ? [...col.children].map((x) => x.className) : [];
    out.col = kids; out.planInBlock = !!$("#view .fn-block .fn-plan"); out.carry = $$("#view .h5-carry").length;
    out.planTop = Math.round($("#view .fn-today").getBoundingClientRect().top - $("#view .h5-hero").getBoundingClientRect().top);
    out.items = $$("#view .fn-today .fn-item").map((r) => r.dataset.kind);
    // each exam's day and time on one line, whole; the countdown's words 12 px at least
    out.days = $$("#view .fn-exam .fn-day").map((d) => { const r = d.getBoundingClientRect(), box = d.closest(".fn-sub").getBoundingClientRect();
      return [d.textContent, d.scrollWidth <= d.clientWidth + 1 && r.right <= box.right + 1, Math.round(r.height)]; });
    out.sizes = $$("#view .fn-count small, #view .fn-num small, #view .fn-num b").map((s) => parseFloat(getComputedStyle(s).fontSize));
    // its lectures to transcribe: a Transcribe button with their time on this PC, as Home's cover has
    const tb = $("#view .fn-today [data-act=fn-tx]");
    out.planTx = tb ? [tb.textContent.trim(), tb.title, tb.getAttribute("aria-label")] : null;
    // with no exam on a cover there is no right column for it: the plan stays beside the exams
    const soon = St.soonExams; St.soonExams = () => []; St.renderView(); await tick(100);
    out.noHero = { inBlock: !!$("#view .fn-block .fn-plan"), top: !!$("#view .fn-today") };
    St.soonExams = soon; St.renderView(); await tick(100);
    const calls = [], was = St.mocks.transcribe_days;
    St.mocks.transcribe_days = (keys) => { calls.push(keys); return was(keys); };
    $("#view .fn-today [data-act=fn-tx]").focus(); $("#view .fn-today [data-act=fn-tx]").click(); await until(() => calls.length); await tick(300);
    out.txCalls = calls; out.afterTx = $$("#view .fn-today .fn-item").map((r) => r.dataset.kind);
    out.txFocus = (document.activeElement || {}).dataset ? document.activeElement.dataset.act : "";
    // nothing left for today: Carry on keeps the top (as many things as without finals), the plan beside the exams
    const fm = St.mocks.finals, carry = (plan) => { St.mocks.finals = () => ({ ...fm(), plan }); return St.finals.load().then(() => tick(100)); };
    await carry([]);
    out.empty = { top: !!$("#view .fn-today"), carry: $$("#view .h5-carry").length, inBlock: ($("#view .fn-block .fn-plan") || {}).textContent || "" };
    const fp = St.finalsPlan; St.finalsPlan = () => null; St.renderView(); await tick(50);
    out.noFinals = $$("#view .h5-carry").length; St.finalsPlan = fp;
    await carry(fm().plan.slice(1, 2));
    out.one = { top: !!$("#view .fn-today"), carry: $$("#view .h5-carry").length };
""", today="2026-12-20T10:00:00")
    assert out["col"][0].startswith("h-block fn-today") and "h5-carry-list" in out["col"][1]
    assert out["planTop"] < 40 and not out["planInBlock"] and out["carry"] <= 1     # at the top, beside the cover
    assert out["items"] == ["transcribe", "cards", "weak"]
    assert out["days"][0][0] == " · Mon 28 Dec, 09:00" and out["days"][1][0] == " · Week of Mon 28 Dec"
    assert all(whole and height <= 20 for _, whole, height in out["days"]), out["days"]
    assert out["sizes"] and min(out["sizes"]) >= 12
    assert out["noHero"] == {"inBlock": True, "top": False}
    # the plan's lectures: transcribed from it (no Open to the exam's page), with their time on this PC
    btn, title, label = out["planTx"]
    assert re.fullmatch(r"Transcribe \d+(–\d+)? min", btn) and title == f"About {btn[len('Transcribe '):]} on this PC", out["planTx"]
    assert label == f"{btn}: Transcribe 1 lecture, MATH 240", label          # (what it shows first, its time included)
    assert out["txCalls"] == [[f"{CID}|2026-11-23|lecture"]]
    assert out["afterTx"] == ["cards", "weak"] and out["txFocus"] == "fc-study"      # gone once queued; the keyboard goes on
    # nothing left for today: no plan at the top, Carry on as without finals, the plan's "nothing left" by the exams
    assert not out["empty"]["top"] and out["empty"]["carry"] == out["noFinals"] >= 2, (out["empty"], out["noFinals"])
    assert out["empty"]["inBlock"].endswith("Nothing left for today.")
    assert out["one"]["top"] and out["one"]["carry"] == min(2, out["noFinals"])     # a plan of one: two Carry on things


@browser
def test_after_a_start_in_finals_mode_the_plans_place_waits_for_its_first_answer(tmp_path):
    """Finals mode on the last time: Home's first drawing keeps Today's plan's place while it is asked, rather than
    three Carry on things that give way to it a moment later; off the last time, nothing waits."""
    out = run(tmp_path, FINALS + """
    const fm = St.mocks.finals; let answer = null;
    St.mocks.finals = () => new Promise((r) => { answer = () => r(fm()); });
    const look = () => ({ busy: !!$("#view .fn-today[aria-busy=true]"), items: $$("#view .fn-today .fn-item").length, carry: $$("#view .h5-carry").length });
    const start = async (was) => {
      localStorage.setItem("studia-finals-on", was ? "1" : "0"); S.finals.data = null; S.finals.answered = false;
      St.go({ name: "home" }); await until(() => $("#view .h5-hero") && answer); await tick(150);
      const before = look(); const a = answer; answer = null; a(); await until(() => $("#view .fn-today .fn-item")); await tick(100);
      return { before, after: look() };
    };
    St.go({ name: "calendar" }); await tick(100);
    out.on = await start(true);
    St.go({ name: "calendar" }); await tick(100);
    out.off = await start(false);
    out.kept = localStorage.getItem("studia-finals-on");
""", today="2026-12-20T10:00:00")
    on, off = out["on"], out["off"]
    assert on["before"] == {"busy": True, "items": 0, "carry": on["after"]["carry"]} and on["after"]["items"] == 3, on
    assert not off["before"]["busy"] and off["before"]["carry"] > off["after"]["carry"], off       # (what waiting saves)
    assert out["kept"] == "1"


@browser
def test_the_cover_transcribes_its_lectures_with_a_click_and_says_how_long_on_this_pc(tmp_path):
    out = run(tmp_path, """
    const calls = []; const was = St.mocks.transcribe_days;
    St.mocks.transcribe_days = (keys) => { calls.push(keys); return was(keys); };
    St.go({ name: "home" }); await until(() => S.home.room && $("#view .h5-hero [data-act=h5-tx]")); await tick(200);
    const look = () => ({ btn: ($("#view .h5-hero [data-act=h5-tx]") || {}).textContent || "", line: ($("#view .h5-step small") || {}).textContent || "" });
    out.gpu = look(); out.before = calls.length;
    // the processor transcribes (Settings: Processor), with Small
    S.settings.device = "cpu"; St.renderView(); out.cpu = look();
    S.settings.model = "small"; St.renderView(); out.small = look();
    // a Mac: no time until real Macs are measured (as setup), the button stays
    S.settings.device = "auto"; S.settings.model = "large-v3-turbo"; S.system.gpu = { ...S.system.gpu, mac: true }; St.renderView(); out.mac = look();
    S.system.gpu = { ...S.system.gpu, mac: false }; St.renderView();
    t.load({ lang: "tr", table: %(tr)s }); St.renderView(); out.tr = look(); t.load({ lang: "en", table: {} }); St.renderView();
    // its exam's room read again slowly: the lectures just queued are not offered again meanwhile (a second click
    // said they were transcribed)
    const er = St.mocks.exam_room, slow = [];
    St.mocks.exam_room = (...a) => new Promise((r) => slow.push(() => r(er(...a))));
    const b = $("#view .h5-hero [data-act=h5-tx]"); b.focus(); b.click();
    await until(() => calls.length); await tick(200);
    out.gap = { btn: !!$("#view .h5-hero [data-act=h5-tx]"), asked: slow.length };
    St.mocks.exam_room = er; slow.forEach((f) => f());
    await until(() => !$("#view .h5-hero [data-act=h5-tx]")); await tick(200);
    out.calls = calls; out.focus = document.activeElement && document.activeElement.classList.contains("h5-go");
    out.toasts = $$(".toast").map((x) => x.textContent.trim());
    out.spans = [600, 3000, 9000, 30000].map((s) => St.txSpan(s));
""" % {"tr": TR}, today="2026-12-16T10:00:00")
    assert out["before"] == 0                                    # nothing is transcribed without a click
    assert out["gpu"] == {"btn": " Transcribe 1 lecture", "line": "About 2–5 min on this PC"}
    assert out["cpu"]["line"] == "About 35 min–1.5 h on this PC"       # Fast & accurate on a processor: 1x real time
    assert out["small"]["line"] == "About 15–50 min on this PC"        # Small: hardware.py's 20 min to an hour per hour
    assert out["mac"] == {"btn": " Transcribe 1 lecture", "line": ""}
    assert out["tr"] == {"btn": " 1 dersi yazıya dök", "line": "Bu bilgisayarda yaklaşık 2–5 dk"}
    assert out["calls"] == [[f"{CID}|2026-11-16|lecture"]] and out["focus"]
    assert not out["gap"]["btn"] and out["gap"]["asked"] >= 1, out["gap"]          # (the room was still being read)
    assert not any("already transcribed" in x for x in out["toasts"]), out["toasts"]
    assert out["spans"] == ["1 min", "2–5 min", "5–15 min", "15–45 min"]


def test_the_page_gets_the_apps_own_speeds_and_the_preview_has_the_same(monkeypatch):
    """Each Transcribe button's time comes from catchup.SPEED (get_bootstrap's tx_speed, as setup says it per lecture
    hour); the browser preview's made-up get_bootstrap carries the same numbers."""
    from edge_page import WEB

    from studia.api import Api
    from studia.catchup import SPEED
    from studia.services import Services

    api = Api(Services())
    monkeypatch.setattr(api, "_system_info", lambda: None)
    assert api.get_bootstrap()["tx_speed"] == SPEED
    src = (WEB / "app.js").read_text(encoding="utf-8")
    block = src[src.index("tx_speed: {"):src.index("update: Mock.update_check()")]
    for kind, models in SPEED.items():
        row = re.search(rf"\b{kind}: \{{([^}}]*)\}}", block).group(1)
        got = {k.strip().strip('"'): float(v) for k, v in (x.split(":") for x in row.split(","))}
        assert got == models, kind


# A week's head, measured so that the fonts don't matter (Linux's are wider than Windows'): whether its title and quiz
# pill fit side by side in the room the head leaves the title (the title's words at its own font, the gap, the pill),
# whether the pill is on the title's line, and the words of its Transcribe week (5.3: its time only in its tooltip; a
# time beside the week's chips took the title's room and pushed the quiz under it)
WEEK_HEAD = """(wk) => {
      const tt = wk.querySelector(".week-title .t"), pill = tt.querySelector(".pill"), tx = wk.querySelector("[data-act=wk-tx]");
      if (!pill) return { pill: false };
      const cs = getComputedStyle(tt), ctx = document.createElement("canvas").getContext("2d");
      ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
      const words = [...tt.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(" ").trim();
      const need = ctx.measureText(words).width + (parseFloat(cs.columnGap) || 0) + pill.getBoundingClientRect().width;
      return { pill: true, need: Math.ceil(need), room: Math.floor(tt.clientWidth),
               oneLine: Math.abs(pill.getBoundingClientRect().top - tt.getBoundingClientRect().top) < 6,
               whole: pill.getClientRects().length === 1, tx: tx ? tx.textContent.replace(/\\s+/g, " ").trim() : null };
    }"""


def _one_line_when_it_fits(head, label):
    assert head["pill"] and head["whole"], head
    assert re.fullmatch(re.escape(label) + r"( ?\d+)?", head["tx"]), head        # (no time beside the chips)
    if head["need"] + 4 <= head["room"]:                                  # (4 px: canvas and layout round apart)
        assert head["oneLine"], head
    elif head["need"] > head["room"] + 4:
        assert not head["oneLine"], head                                          # (under the title, not cut)


@browser
def test_the_first_days_card_transcribes_this_week_and_every_transcribe_button_says_its_time(tmp_path):
    out = run(tmp_path, """
    const calls = []; const was = St.mocks.transcribe_days;
    St.mocks.transcribe_days = (keys) => { calls.push(keys); return was(keys); };
    try { localStorage.removeItem("studia-howto"); } catch (e) {}
    S.courses.forEach((c) => { c.counts.done_any = 0; });
    // this week's digest with two lectures not transcribed yet, of two courses (the preview's week has none)
    const todo = S.courses.map((c) => [c, (c.days || []).find((d) => d.parts && !d.any_done && d.mine !== false && d.recordings.some((r) => r.status === "available"))])
      .filter((x) => x[1]).slice(0, 2);
    const dg = St.mocks.digest;
    St.mocks.digest = (o) => { const r = dg(o); r.digest.courses = [...r.digest.courses, ...todo.map(([c, d]) => ({ id: c.id, code: c.code, name: c.name, week: null,
      lectures: [{ day_key: d.day_key, date: d.date, label: d.label, kind: "Lecture", transcribed: false, any_done: false, no_sound: false, stressed: [] }],
      new_files: [], announcements: [], coming: [], said: [] }))]; return r; };
    out.made = todo.map(([, d]) => d.day_key);
    St.go({ name: "home" }); await until(() => S.home.data && $("#view .howto")); await tick(200); St.renderView(); await tick(100);
    const btn = $("#view .howto [data-act=howto-tx]");
    out.card = btn ? [btn.textContent.trim(), (btn.nextElementSibling || {}).textContent || ""] : null;
    out.week = St.homeWeekToDo().keys;
    // New this week's Transcribe: its time inside, "on this PC" in its title
    out.rows = $$("#view .h-week [data-act=tx-day]").map((b) => [b.querySelector(".tx-est") ? b.querySelector(".tx-est").textContent : "", b.title]);
    btn.click(); await until(() => calls.length); await tick(300);
    out.calls = calls;
    // the course page: Transcribe missing lectures and Transcribe week
    St.go({ name: "course", courseId: "%(cid)s", tab: "weeks" }); await until(() => $("#view [data-act=crs-tx]")); await tick(300);
    const est = (sel) => { const b = $(sel); return b ? [(b.querySelector(".tx-est") || {}).textContent || "", b.title] : null; };
    out.course = est("#view [data-act=crs-tx]"); out.week5 = est("#view [data-act=wk-tx]");
    // (the week's head keeps its time in the title: its quiz stays on the title's line)
    out.weekLine = (%(head)s)($("#view [data-act=wk-tx]").closest(".week"));
""" % {"cid": CID, "head": WEEK_HEAD}, today="2026-12-16T10:00:00")
    n = len(out["week"])
    assert n == 2 and sorted(out["week"]) == sorted(out["made"]) and out["card"][0] == f"Transcribe this week ({n})"
    assert re.fullmatch(r"About \d+(–\d+)? min on this PC", out["card"][1]), out["card"]
    assert sorted(k for keys in out["calls"] for k in keys) == sorted(out["week"])     # each course's, when clicked
    assert out["rows"] and all(re.fullmatch(r"\d+(–\d+)? min", e) and t.endswith("on this PC") for e, t in out["rows"]), out["rows"]
    assert re.fullmatch(r"\d+(–\d+)? min", out["course"][0]) and out["course"][1].endswith("on this PC"), out["course"]
    assert out["course"][1].startswith("1 lecture not transcribed yet · About ")
    # a week's Transcribe week: its time in its title, not beside the week's chips
    assert out["week5"][0] == "" and re.fullmatch(r"1 lecture not transcribed yet · About \d+(–\d+)? min on this PC", out["week5"][1]), out["week5"]
    _one_line_when_it_fits(out["weekLine"], "Transcribe week")


@browser
@pytest.mark.parametrize("size", ["1280,800", "1024,640"])
@pytest.mark.parametrize("lang", ["en", "tr"])
def test_a_weeks_head_keeps_its_quiz_on_the_titles_line_when_it_fits(tmp_path, lang, size):
    """A week's head with Transcribe week and a quiz pill, in both languages, on a 1280 by 800 and a 1024 by 640
    window: nothing beside the week's chips but the button's words, and the pill on the title's line whenever the two
    fit in the room the head leaves (else it goes under the title, whole)."""
    out = run(tmp_path, """
    if ("%(lang)s" === "tr") t.load({ lang: "tr", table: %(tr)s });
    S.courses.forEach((c) => { c.counts.done_any = 0; });
    St.go({ name: "course", courseId: "%(cid)s", tab: "weeks" }); await until(() => $("#view [data-act=wk-tx]")); await tick(300);
    out.label = t("Transcribe week");
    out.head = (%(head)s)($("#view [data-act=wk-tx]").closest(".week"));
""" % {"cid": CID, "tr": TR, "lang": lang, "head": WEEK_HEAD}, size=size, today="2026-12-16T10:00:00")
    assert "error" not in out, out
    _one_line_when_it_fits(out["head"], out["label"])
