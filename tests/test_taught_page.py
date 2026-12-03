"""What was taught on the page (4.3, examroom.js and app.js in node): the Exam room says how far class got by the
last class before it (the page opens the file there), the files of its weeks not seen in the recorded part (never
"not examinable"), the class days recorded only in part and the scope said in class, with one click to use those
weeks; a lecture's page has "Taught from <file> pp.18–39" chips that open the file at that page. Made-up courses."""

import json

from test_examroom_page import node, run

TAUGHT = """
const REACHED = { id: "w6", name: "Week06_Notes", page: 15, pages: 19, week: 6, date: "2026-11-04", day_key: DAY };
const MID = { ...FINAL, key: "midterm:1", kind: "midterm", no: 1, name: "Midterm", week: 8, weeks: [1, 2, 3, 4, 5, 6, 7, 8], guessed: [1, 2, 3, 4, 5, 6, 7, 8], syllabus: false };
const SAID = { kind: "midterm", rel: "week", text: "…from week one up to and including week 6.", hl: [15, 41], date: "2026-11-04T14:32", day_key: DAY,
  part: 6, t: 1974, ts: "32:54", other_section: "", weeks: [1, 2, 3, 4, 5, 6], reached: REACHED, use: true };
const TAUGHT = { reached: REACHED, last: { date: "2026-11-04", day_key: DAY, mapped: true }, left: 0,
  not_shown: [{ id: "w7", name: "Week07_Notes", week: 7 }, { id: "w8", name: "Week08_Notes", week: 8 }], more: 0,
  short: [{ date: "2026-10-21", day_key: "c|2026-10-21|lecture", minutes: 45, usual: 110 }], unmapped: [{ date: "2026-10-28", day_key: "c|2026-10-28|lecture" }],
  suggest: [1, 2, 3, 4, 5, 6], spoken: [SAID] };
const roomWith = (taught, a = MID) => ({ ok: true, room: room(a, { taught }) });
"""


@node
def test_the_exam_room_says_how_far_class_got_and_uses_those_weeks_in_one_click(tmp_path):
    out = run(tmp_path, TAUGHT + """
  St.mocks.exam_room = () => roomWith(TAUGHT);
  spy("exam_set_weeks", (cid, key, weeks) => roomWith(null, { ...MID, weeks, weeks_from: "yours" }));
  A["ready-open"]({ dataset: { cid: "c", key: "midterm:1" } }); await tick();
  out.html = view(); out.text = text(view());
  await A["er-use-weeks"]({ dataset: { weeks: "1,2,3,4,5,6" } }); await tick();
  out.weeks = called("exam_set_weeks"); out.after = text(view());
""")
    t, html = out["text"], out["html"]
    assert "The last class before it (Wed 4 Nov) reached Week06_Notes p.15 ." in t                  # (p.15: a button)
    assert 'data-act="pr-page" data-cid="c" data-id="w6" data-page="15"' in html            # opens the file there
    assert "Week07_Notes and Week08_Notes: not seen in the recorded part" in t
    assert "not examinable" not in t.lower()
    assert "Recorded only in part: Wed 21 Oct (45 of the usual 110 min)" in t
    assert "No page of the course files recognised on Wed 28 Oct" in t
    assert "“…from week one up to and including week 6" in t and "<mark>up to and including week 6</mark>" in html
    assert "Said in class on Wed 4 Nov: that is weeks 1–6 (class had reached Week06_Notes p.15 by then)" in t
    assert html.count('data-act="er-use-weeks" data-weeks="1,2,3,4,5,6"') == 2
    assert 'data-act="alert-open" data-day="c|2026-11-16|lecture" data-part="6" data-t="1974"' in html
    assert "Use weeks 1–6" in t and "Use these weeks" in t
    assert out["weeks"] == [["c", "midterm:1", [1, 2, 3, 4, 5, 6]]]
    assert "Covers weeks 1–6 · the weeks you set" in out["after"]


@node
def test_before_the_last_class_it_says_so_far_and_offers_no_button(tmp_path):
    out = run(tmp_path, TAUGHT + """
  St.mocks.exam_room = () => roomWith({ ...TAUGHT, left: 2, suggest: null, spoken: [], short: [], unmapped: [], not_shown: [] });
  A["ready-open"]({ dataset: { cid: "c", key: "midterm:1" } }); await tick();
  out.html = view(); out.text = text(view());
  St.mocks.exam_room = () => roomWith({ ...TAUGHT, last: { date: "2026-11-11", mapped: false }, suggest: null, spoken: [] });
  await St.examroom.load("c", "midterm:1"); out.unmatched = text(view());
  St.mocks.exam_room = () => roomWith(null);
  await St.examroom.load("c", "midterm:1"); out.none = view();
""")
    assert "So far class has reached Week06_Notes p.15 (Wed 4 Nov), with 2 more classes before it." in out["text"]
    assert 'data-act="er-use-weeks"' not in out["html"]
    assert "By Wed 4 Nov class had reached Week06_Notes p.15 . No page of the course files was recognised in the classes after it." in out["unmatched"]
    assert "er-taught" not in out["none"]


@node
def test_a_last_class_that_went_back_over_earlier_pages_is_not_called_unrecognised(tmp_path):
    # the furthest page was on 4 Nov; the last class (11 Nov) reviewed week 2 before the exam: its pages were matched
    out = run(tmp_path, TAUGHT + """
  St.mocks.exam_room = () => roomWith({ ...TAUGHT, last: { date: "2026-11-11", mapped: true }, spoken: [] });
  A["ready-open"]({ dataset: { cid: "c", key: "midterm:1" } }); await tick();
  out.text = text(view());
""")
    t = out["text"]
    assert "Class got furthest on Wed 4 Nov: Week06_Notes p.15 . The last class (Wed 11 Nov) went over earlier pages or other files." in t
    assert "No page of the course files was recognised" not in t


@node
def test_the_use_weeks_button_names_the_link_that_undoes_it_in_english_and_turkish(tmp_path):
    from studia import i18n

    out = run(tmp_path, TAUGHT + """
  St.mocks.exam_room = () => roomWith({ ...TAUGHT, last: { date: "2026-11-11", mapped: true } });
  A["ready-open"]({ dataset: { cid: "c", key: "midterm:1" } }); await tick();
  out.html = view();
  t.load({ lang: "tr", table: %s });
  await St.examroom.load("c", "midterm:1"); out.tr = view(); out.trText = text(view());
  t.load({ lang: "en", table: {} });
""" % json.dumps(i18n.table("tr"), ensure_ascii=False))
    assert 'title="Midterm then covers weeks 1–6: every tool here uses them. “Change the weeks” undoes it."' in out["html"]
    assert "Buradaki her araç bunları kullanır. “Haftaları değiştir” ile geri alabilirsin." in out["tr"]
    assert "Son derste (" in out["trText"] and "önceki sayfalar ya da başka dosyalar işlendi." in out["trText"]


@node
def test_the_lecture_page_has_taught_from_chips_that_open_the_file(tmp_path):
    out = run(tmp_path, """
  S.dayFind = ""; S.view = { name: "day", dayKey: DAY };
  S.day = { day_key: DAY, title: "PHYS 101 · Lecture", date_label: "Monday, 16 November 2026", subtitle: "", course: { id: "c", code: "PHYS 101" },
    kind: "lecture", languages: { en: 1 }, highlights: [], marks: [], files: {}, parts: [{ index: 1, id: "d1", title: "Part 1", time_range: "09:00–10:40",
      viewer_url: "https://v/d1", status: "done", paragraphs: [{ t: 0, e: 4, ts: "00:00", text: "Good morning.", lang: "en", tags: [] }], anomalies: [], slides: 3, warnings: [] }],
    taught: [{ id: "w2", name: "Week02_Notes", pages: 5, first: 18, last: 39, part: 1, t: 120,
      spans: [{ part: 1, t0: 120, t1: 1320, from: "02:00", to: "22:00", first: 18, last: 39 }] },
      { id: "f1", name: "Formula Sheet", pages: 2, first: 1, last: 1, part: 1, t: 1400, spans: [{ part: 1, t0: 1400, t1: 1500, from: "23:20", to: "25:00", first: 1, last: 1 }] }] };
  St.renderView(); out.html = view(); out.text = text(view());
  S.day = { ...S.day, taught: [] }; St.renderView(); out.none = view();
""")
    assert "Taught from Week02_Notes pp.18–39" in out["text"] and "Taught from Formula Sheet p.1" in out["text"]
    assert 'data-act="pr-page" data-cid="c" data-id="w2" data-page="18"' in out["html"]
    assert "Part 1, 02:00–22:00: pp.18–39" in out["html"]
    assert "tx-taught" not in out["none"]
