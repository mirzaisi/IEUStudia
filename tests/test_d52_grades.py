"""IEULearn's grades ("Notlarım") and statistics ("İstatistik") tabs (coursesite.parse_grades / parse_statistics,
coursegrades.py): read from pages of the real shape confirmed on 21 Dec 2026 (tests/data/ieulearn: IEULearn's markup,
a made-up course, items and numbers) at their real addresses (/student/courses/<id>/mygrades, …/overview/statistics),
and from made-up pages of other shapes (the fallback readers); read with the course content sync with GET only (never
a ping), a tab that changed said as the other panels are, and used by What do I need on the final? (the graded work
fills in the grades not typed, never saved as typed, never sent to the AI), the course page's Grading card and Finals
readiness. No network."""

import datetime as dt
import json
from pathlib import Path

import pytest

from studia import coursegrades, finals
from studia.coursesite import CourseSite, parse_grades, parse_statistics, statistics_problem, grades_problem
from studia.domain import Course
from studia.library import Library
from test_finals import NOW, api  # noqa: F401 - api is a fixture

TITLE = "2026-1 EEE 242 P 1"
DATA = Path(__file__).parent / "data" / "ieulearn"


def real(name: str) -> str:
    """A page of IEULearn's real shape (tests/data/ieulearn/<name>.html)."""
    return (DATA / f"{name}.html").read_text(encoding="utf-8")


# ------------------------------------------------------------------ the real shapes (21 Dec 2026)
def test_the_real_grades_tab_reads_each_row_by_ieulearns_own_marks():
    page = real("mygrades_filled")
    got = parse_grades(page, TITLE)
    assert [g.name for g in got] == ["Lab 4", "Lab 3", "Lab 2", "Lab 1"]
    by = {g.name: g for g in got}
    lab3, lab1 = by["Lab 3"], by["Lab 1"]
    assert (lab3.id, lab3.kind, lab3.status, lab3.date) == ("9003", "assignment", "Notlandı", "2026-11-24")
    assert (lab3.score, lab3.out_of, lab3.percent, lab3.graded) == (85.0, 100.0, 85.0, True)
    assert (lab1.id, lab1.date, lab1.score, lab1.out_of, lab1.percent, lab1.graded) == (
        "9001", "2026-10-27", 100.0, 100.0, 100.0, True)
    for name, day in (("Lab 2", "2026-11-10"), ("Lab 4", "2026-12-16")):         # sent, not graded yet
        g = by[name]
        assert (g.kind, g.status, g.date, g.score, g.out_of, g.percent, g.graded) == (
            "assignment", "Teslim edildi", day, None, None, None, False)
    assert grades_problem(page, got) == ""


def test_the_real_empty_grades_tab_is_none_yet_not_a_problem():
    page = real("mygrades_empty")
    assert parse_grades(page, TITLE) == [] and grades_problem(page, []) == ""
    # its count saying there are some, with no rows: not read (what was read before stays)
    assert grades_problem(page.replace('data-mg-init-total="0"', 'data-mg-init-total="3"'), [])
    # rows that don't read
    rows = real("mygrades_filled")
    assert grades_problem(rows, parse_grades(rows)[:2]) == "4 rows on the grades tab, 2 read"


def test_the_real_statistics_tab_reads_the_overall_progress_and_each_unit_with_its_items():
    page = real("statistics_filled")
    p = parse_statistics(page)
    assert (p.overall, p.done, p.of) == (60.0, 3, 5)
    assert [(u.title, u.no, u.id, u.done, u.of, u.pct) for u in p.units] == [
        ("Konu 1", 1, "70001", 1, 1, 100.0), ("Konu 2", 2, "70002", 1, 1, 100.0),
        ("Konu 3", 3, "70003", 1, 2, 50.0), ("Konu 4", 4, "70004", 0, 1, 0.0)]
    assert [(i.title, i.done) for i in p.units[2].items] == [("ABC_101_Week 3-4", True), ("Homework 1", False)]
    assert [(i.title, i.done) for i in p.units[3].items] == [("ABC_101_Week 5", False)]
    assert statistics_problem(page, p) == ""


def test_the_real_empty_statistics_tab_is_a_valid_empty_result():
    page = real("statistics_empty")
    p = parse_statistics(page)
    assert (p.overall, p.done, p.of, p.units) == (0.0, 0, 0, [])
    assert statistics_problem(page, p) == ""
    # units on the tab that don't read are a problem, an empty tab is not
    filled = real("statistics_filled")
    assert statistics_problem(filled, parse_statistics(filled.replace("st-stats-week-meta", "x").replace(
        "st-stats-content", "y"))) == "4 units on the statistics tab, 0 read"


def test_the_real_tabs_fill_in_the_final_grades_and_the_course_pages_counts(tmp_path):
    lib = Library(tmp_path / "lib.db")
    coursegrades.keep(lib, "7", parse_grades(real("mygrades_filled"), TITLE), parse_statistics(real("statistics_filled")))
    parts = [{"name": "Laboratory", "weight": 30, "grade": None, "final": False},
             {"name": "Midterm", "weight": 30, "grade": None, "final": False},
             {"name": "Final Exam", "weight": 40, "grade": None, "final": True}]
    got = coursegrades.prefill(parts, coursegrades.graded_items(lib, "7"))
    assert [p["grade"] for p in got] == [92.5, None, None]
    assert got[0]["auto"] == {"n": 2, "names": ["Lab 3", "Lab 1"]}
    labs = coursegrades.prefill([{"name": "Lab", "weight": 20, "grade": None, "final": False}],
                                coursegrades.graded_items(lib, "7"))
    assert labs[0]["grade"] == 92.5
    assert coursegrades.summary(lib, "7") == {"graded": 2, "items": 4, "overall": 60.0, "done": 3, "of": 5}
    coursegrades.keep(lib, "8", parse_grades(real("mygrades_empty")), parse_statistics(real("statistics_empty")))
    assert coursegrades.summary(lib, "8") == {"graded": 0, "items": 0, "overall": 0.0, "done": 0, "of": 0}


class _Lib:
    """Just what coursegrades keeps its reads in, and the weekly plan's units (dated or not)."""

    def __init__(self, units=()):
        self.meta, self._units = {}, list(units)

    def get_meta(self, k):
        return self.meta.get(k)

    def set_meta(self, k, v):
        self.meta[k] = v

    def units(self, course_id):
        return self._units


def test_an_exams_weeks_are_found_from_the_items_titles_then_the_units_place():
    from studia.coursesite import ItemProgress, Progress, UnitProgress

    def unit(title, uid, *items):
        return UnitProgress(title, sum(d for _, d in items), len(items), uid, None, None,
                            [ItemProgress(t, d) for t, d in items])

    lib = _Lib()
    coursegrades.keep(lib, "7", None, Progress(50.0, [
        unit("Konu 8", "s8", ("ABC_Week 8-9", True), ("Notes", False)),
        unit("Konu 10", "s10", ("ABC_Week 11", True), ("Quiz notes", False)),      # "Konu 10" holds week 11
        unit("Konu 5", "s5", ("Notes", True))]))
    # the weekly plan put "Konu 10" in week 11 (its file's week) and "Konu 8" in week 8; "Konu 5" isn't in it
    d = {"weeks": [{"no": 8, "units": [{"id": "p8", "title": "Konu 8"}]},
                   {"no": 11, "units": [{"id": "p10", "title": "Konu 10"}]}]}

    def opened(*weeks, lib=lib):
        return coursegrades.exam_progress(lib, "7", d, {"weeks": list(weeks)})

    assert opened(11) == {"done": 1, "of": 2}                 # by its title, and the other by its unit's place
    assert opened(9) == {"done": 1, "of": 1}                  # "Week 8-9": week 9 too
    assert opened(8) == {"done": 1, "of": 2}
    assert opened(10) is None                                 # "Konu 10" is not week 10
    assert opened(5) == {"done": 1, "of": 1}                  # an undated plan: the unit's number
    dated = _Lib([{"unit_id": "p8", "start_date": "2026-11-09"}])
    dated.meta = lib.meta
    assert opened(5, lib=dated) is None and opened(12) is None


def test_the_grades_tab_is_at_mygrades(monkeypatch):
    from studia import coursesite

    monkeypatch.setattr(coursesite, "_moved_panels", {})
    site = _Site({"/student/courses/7/mygrades": (200, real("mygrades_filled")),
                  "/student/courses/7/overview/statistics": (200, real("statistics_filled"))})
    cs = CourseSite(site)
    assert [g.name for g in cs.grades("7", TITLE)] == ["Lab 4", "Lab 3", "Lab 2", "Lab 1"]
    assert cs.statistics("7").overall == 60.0
    assert site.asked == [("GET", "/student/courses/7/mygrades"), ("GET", "/student/courses/7/overview/statistics")]
    assert CourseSite.GRADES_PANEL == "mygrades"


def test_a_404_on_mygrades_is_found_from_the_course_pages_data_mygrades_src(monkeypatch):
    from studia import coursesite

    monkeypatch.setattr(coursesite, "_moved_panels", {})
    page = ('<div class="ov-intro"></div>'
            '<section class="ov-panel" data-ov-panel-content="mygrades" '
            'data-mygrades-src="https://learn.ieu.edu.tr/student/courses/7/grades-v2" hidden></section>'
            '<section data-ov-panel-content="statistics" '
            'data-statistics-src="https://learn.ieu.edu.tr/student/courses/7/overview/statistics" hidden></section>'
            "<script>var statsPingUrl = 'https://learn.ieu.edu.tr/student/courses/7/overview/statistics/ping';</script>")
    site = _Site({"/student/courses/7": (200, page), "/student/courses/7/grades-v2": (200, real("mygrades_empty"))})
    assert CourseSite(site).grades("7") == []
    assert coursesite._moved_panels["mygrades"] == "/student/courses/{id}/grades-v2"
    assert coursesite.panel_link(page, "7", "statistics") == "/student/courses/7/overview/statistics"
    assert not any("ping" in p for _, p in site.asked)


# ------------------------------------------------------------------ made-up pages of other shapes (the fallback)
GRADES_TR = """
<div class="sg-page">
  <div class="sg-stats">
    <div class="sg-stat"><span class="sg-stat-label">Toplam</span><b class="sg-stat-value">5</b></div>
    <div class="sg-stat"><span class="sg-stat-label">Notlanan</span><b class="sg-stat-value">3</b></div>
    <div class="sg-stat"><span class="sg-stat-label">Bekleyen</span><b class="sg-stat-value">2</b></div>
  </div>
  <div class="sg-filters" role="tablist">
    <button class="sg-filter is-active" data-filter="all">Tümü</button><button class="sg-filter" data-filter="assignment">Ödevler</button>
    <button class="sg-filter" data-filter="exam">Sınavlar</button><button class="sg-filter" data-filter="scorm">SCORM</button>
    <button class="sg-filter" data-filter="forum">Forum</button><button class="sg-filter" data-filter="manual">Manuel</button>
  </div>
  <table class="sg-table">
    <thead><tr><th>Etkinlik</th><th>Tür</th><th>Durum</th><th>Tarih</th><th>Puan</th><th>Yüzde</th></tr></thead>
    <tbody>
      <tr class="sg-row" data-type="assignment"><td><a href="/student/assignments/2838/detail">Lab 3</a></td><td>Ödev</td>
        <td><span class="sg-pill is-graded">Notlandı</span></td><td>04.11.2026</td><td>100 / 100</td><td>%100</td></tr>
      <tr class="sg-row" data-type="assignment"><td><a href="/student/assignments/2839/detail">Lab 4</a></td><td>Ödev</td>
        <td><span class="sg-pill is-graded">Notlandı</span></td><td>11.11.2026</td><td>80 / 100</td><td>%80</td></tr>
      <tr class="sg-row" data-type="assignment"><td><a href="/student/assignments/2840/detail">Lab 5</a></td><td>Ödev</td>
        <td><span class="sg-pill is-pending">Bekliyor</span></td><td>18.11.2026</td><td>-</td><td>-</td></tr>
      <tr class="sg-row" data-type="manual"><td>1. Ara Sınav</td><td>Manuel</td>
        <td><span class="sg-pill is-graded">Notlandı</span></td><td>12.11.2026</td><td>42,5 / 50</td><td>%85</td></tr>
      <tr class="sg-row" data-type="scorm"><td>Güvenlik eğitimi</td><td>SCORM</td><td>Tamamlanmadı</td><td></td><td>-</td><td>-</td></tr>
    </tbody>
  </table>
</div>"""

# English, other column order, no percentage and no date column
GRADES_EN = """
<section class="grades"><table><tr><th>Score</th><th>Name</th><th>Status</th><th>Type</th></tr>
<tr><td>9 / 10</td><td>Quiz 1</td><td>Graded</td><td>Exam</td></tr>
<tr><td>7/10</td><td>Quiz 2</td><td>Graded</td><td>Exam</td></tr>
<tr><td>&mdash;</td><td>Quiz 3</td><td>Pending</td><td>Exam</td></tr></table></section>"""

# no header row at all: by what each cell holds
GRADES_BARE = """<table><tbody>
<tr><td>Homework 1</td><td>Ödev</td><td>Notlandı</td><td>90 / 100</td></tr>
<tr><td>Homework 2</td><td>Ödev</td><td>Notlandı</td><td>%70</td></tr></tbody></table>"""

GRADES_EMPTY = '<div class="sg-page"><table class="sg-table"><thead><tr><th>Etkinlik</th><th>Puan</th></tr></thead>' \
               '<tbody></tbody></table><p class="sg-empty">Henüz not yok.</p></div>'

STATS_TR = """
<div class="ss-page">
  <div class="ss-overall"><span class="ss-label">Genel İlerleme</span><b class="ss-pct">%40</b>
    <div class="ss-bar"><i style="width:40%"></i></div></div>
  <div class="ss-cards"><div class="ss-card"><span>Ödevler</span><b>2/4</b></div></div>
  <ul class="ss-units">
    <li class="ss-unit" data-unit-id="u1"><span class="ss-unit-title">Hafta 1</span>
      <span class="ss-unit-meta">5/5 içerik tamamlandı</span></li>
    <li class="ss-unit" data-unit-id="u2"><span class="ss-unit-title">Hafta 2</span>
      <span class="ss-unit-meta">1/4 içerik tamamlandı</span></li>
    <li class="ss-unit"><span class="ss-unit-title">Hafta 3</span><span class="ss-unit-meta">0/6 içerik tamamlandı</span></li>
  </ul>
</div>"""

STATS_EN = """<div><h3>Overall progress</h3><p>72%</p>
<div class="unit"><h4>Week 1: Introduction</h4><small>3 of 5 items completed</small></div>
<div class="unit"><h4>Week 2: Sets</h4><small>Content: 2/2</small></div></div>"""


# ------------------------------------------------------------------ the grades tab
def test_the_grades_tab_reads_each_row_by_its_headers():
    got = {g.name: g for g in parse_grades(GRADES_TR, TITLE)}
    assert list(got) == ["Lab 3", "Lab 4", "Lab 5", "1. Ara Sınav", "Güvenlik eğitimi"]
    lab3 = got["Lab 3"]
    assert (lab3.id, lab3.kind, lab3.status, lab3.date) == ("2838", "assignment", "Notlandı", "2026-11-04")
    assert (lab3.score, lab3.out_of, lab3.percent, lab3.graded) == (100.0, 100.0, 100.0, True)
    assert got["Lab 4"].percent == 80.0 and got["Lab 4"].graded
    assert got["Lab 5"].percent is None and not got["Lab 5"].graded           # pending: no grade yet
    mid = got["1. Ara Sınav"]
    assert mid.kind == "manual" and mid.score == 42.5 and mid.out_of == 50.0 and mid.percent == 85.0 and mid.graded
    assert got["Güvenlik eğitimi"].kind == "scorm" and not got["Güvenlik eğitimi"].graded
    assert grades_problem(GRADES_TR, list(got.values())) == ""


def test_the_grades_tab_reads_in_english_in_any_order_with_columns_missing():
    got = parse_grades(GRADES_EN, TITLE)
    assert [(g.name, g.kind, g.percent, g.graded) for g in got] == [
        ("Quiz 1", "exam", 90.0, True), ("Quiz 2", "exam", 70.0, True), ("Quiz 3", "exam", None, False)]
    assert all(g.date == "" and g.id for g in got)
    bare = parse_grades(GRADES_BARE, TITLE)
    assert [(g.name, g.kind, g.percent, g.graded) for g in bare] == [
        ("Homework 1", "assignment", 90.0, True), ("Homework 2", "assignment", 70.0, True)]


def test_an_empty_grades_tab_is_none_yet_and_a_page_of_something_else_is_not_read():
    assert parse_grades(GRADES_EMPTY, TITLE) == [] and grades_problem(GRADES_EMPTY, []) == ""
    other = "<div><h1>Duyurular</h1><p>Sınav tarihleri açıklandı.</p></div>"
    assert parse_grades(other) == [] and grades_problem(other, []) == "no grades table"
    odd = "<table><tr><td>x</td><td>y</td></tr></table>"           # rows, nothing a grade is made of
    assert grades_problem(odd, parse_grades(odd)) == "1 rows on the grades tab, none read"
    # a word such as "empty" in the page's styles or scripts, "boş" in any word, or a table of something else is
    # no empty grades tab: not read (the grades read before are kept), never [] over them
    for page in ("<style>.x:empty{display:none}</style><p>Duyurular</p>", "<script>if (isEmpty(a)) {}</script>",
                 "<p>Boşluk doldurma etkinliği</p>", "<table><tr><th>Hafta</th><th>Konu</th></tr></table>",
                 '<table class="sg-table"><tr><td colspan="6">Henüz not yok.</td></tr></table>'):
        assert parse_grades(page) == [] and grades_problem(page, []) == "no grades table", page
    marked = ('<table><tr><th>Etkinlik</th><th>Durum</th></tr>'
              '<tr><td colspan="2" class="sg-empty">Henüz not yok.</td></tr></table>')
    assert parse_grades(marked) == [] and grades_problem(marked, []) == ""


def test_a_status_type_or_date_header_is_not_taken_for_the_score_or_the_name():
    page = """<table><tr><th>Etkinlik</th><th>Etkinlik Türü</th><th>Not Durumu</th><th>Not Tarihi</th><th>Not</th></tr>
    <tr><td>Quiz 1</td><td>Sınav</td><td>Notlandı</td><td>04.11.2026</td><td>8 / 10</td></tr></table>"""
    (q,) = parse_grades(page, TITLE)
    assert (q.name, q.kind, q.status, q.date, q.percent, q.graded) == (
        "Quiz 1", "exam", "Notlandı", "2026-11-04", 80.0, True)


# ------------------------------------------------------------------ the statistics tab
def test_the_statistics_tab_reads_the_overall_progress_and_each_unit():
    p = parse_statistics(STATS_TR)
    assert p.overall == 40.0
    assert [(u.title, u.done, u.of, u.id) for u in p.units] == [("Hafta 1", 5, 5, "u1"), ("Hafta 2", 1, 4, "u2"),
                                                                 ("Hafta 3", 0, 6, "")]
    en = parse_statistics(STATS_EN)                  # (the assignments' "2/4" is no unit's)
    assert en.overall == 72.0 and [(u.title, u.done, u.of) for u in en.units] == [
        ("Week 1: Introduction", 3, 5), ("Week 2: Sets", 2, 2)]
    assert statistics_problem("<p>nothing</p>", parse_statistics("<p>nothing</p>"))


# ------------------------------------------------------------------ fetching: GET only, quiet, never a ping
class _Site:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get(self, url, **kw):
        import types

        import requests

        path = url.split("learn.ieu.edu.tr")[-1]
        self.asked.append(("GET", path))
        status, body, where = (self.pages.get(path, (404, "<h1>Not Found</h1>")) + ("",))[:3]

        def raise_for_status():
            if status >= 400:
                raise requests.HTTPError(str(status), response=types.SimpleNamespace(status_code=status))

        return types.SimpleNamespace(status_code=status, text=body, headers={"Location": where},
                                     raise_for_status=raise_for_status)

    def post(self, url, **kw):            # the statistics tab's pings: never
        raise AssertionError(f"POST {url}")


def test_the_tabs_are_read_with_get_only_and_a_page_that_does_not_read_is_ieulearn_changing(monkeypatch):
    from studia import coursesite
    from studia.health import ServiceChanged
    from studia.ieulearn import Busy, NeedLogin

    monkeypatch.setattr(coursesite, "_moved_panels", {})
    site = _Site({"/student/courses/7/mygrades": (200, GRADES_TR),
                  "/student/courses/7/overview/statistics": (200, STATS_TR)})
    cs = CourseSite(site)
    assert [g.name for g in cs.grades("7", TITLE)][:2] == ["Lab 3", "Lab 4"]      # (other shapes: the fallback)
    assert cs.statistics("7").overall == 40.0
    assert all(m == "GET" and "ping" not in p for m, p in site.asked)
    odd = CourseSite(_Site({"/student/courses/7/mygrades": (200, "<p>?</p>"),
                            "/student/courses/7/overview/statistics": (200, "<p>?</p>")}))
    for read in (lambda: odd.grades("7"), lambda: odd.statistics("7")):
        with pytest.raises(ServiceChanged):
            read()
    busy = CourseSite(_Site({"/student/courses/7/mygrades": (200, "<p>Bakım çalışması</p>")}))
    with pytest.raises(Busy):                          # IEULearn under maintenance: busy, not changed
        busy.grades("7")
    signin = CourseSite(_Site({"/student/courses/7/mygrades": (
        200, "<html><form id='loginForm'><input name='password'></form></html>")}))
    with pytest.raises(NeedLogin):
        signin.grades("7")


def test_a_grades_tab_elsewhere_is_found_from_the_course_page_and_not_found_is_said_as_a_change(monkeypatch):
    from studia import coursesite
    from studia.health import ServiceChanged

    monkeypatch.setattr(coursesite, "_moved_panels", {})
    page = ('<div class="ov-intro"></div><a data-url="/student/courses/7/overview/my-grades">Notlarım</a>'
            '<form data-ping="/student/courses/7/overview/statistics/ping"></form>')
    site = _Site({"/student/courses/7": (200, page), "/student/courses/7/overview/my-grades": (200, GRADES_EN)})
    assert [g.name for g in CourseSite(site).grades("7")] == ["Quiz 1", "Quiz 2", "Quiz 3"]
    with pytest.raises(ServiceChanged) as err:         # (the statistics tab's ping address is never taken for it)
        CourseSite(site).statistics("7")
    assert err.value.part == "statistics"
    assert ("GET", "/student/courses/7/overview/statistics/ping") not in site.asked
    # a course page that doesn't open: the course's own error, as for the other panels
    with pytest.raises(Exception) as gone:
        CourseSite(_Site({})).statistics("7")
    assert "404" in str(gone.value) and not isinstance(gone.value, ServiceChanged)


def test_a_grades_address_that_answers_another_page_is_looked_up_on_the_course_page(monkeypatch):
    from studia import coursesite
    from studia.health import ServiceChanged

    monkeypatch.setattr(coursesite, "_moved_panels", {})
    page = '<div class="ov-intro"></div><a data-url="/student/courses/7/overview/my-grades">Notlarım</a>'
    other = "<style>.x:empty{}</style><div><h1>Genel bakış</h1></div>"
    site = _Site({"/student/courses/7": (200, page), "/student/courses/7/mygrades": (200, other),
                  "/student/courses/7/overview/my-grades": (200, GRADES_EN)})
    assert [g.name for g in CourseSite(site).grades("7")] == ["Quiz 1", "Quiz 2", "Quiz 3"]
    assert coursesite._moved_panels["mygrades"] == "/student/courses/{id}/overview/my-grades"
    # the course page linking nothing, or not opening: IEULearn changed its grades tab (what was read stays)
    monkeypatch.setattr(coursesite, "_moved_panels", {})
    for course_page in ((200, '<div class="ov-intro"></div>'), (404, "nope")):
        lone = _Site({"/student/courses/7": course_page, "/student/courses/7/mygrades": (200, other)})
        with pytest.raises(ServiceChanged) as err:
            CourseSite(lone).grades("7")
        assert err.value.part == "grades" and coursesite._moved_panels == {}


def test_one_courses_link_to_another_page_never_sends_the_other_courses_grades_there(monkeypatch):
    from studia import coursesite
    from studia.health import ServiceChanged

    monkeypatch.setattr(coursesite, "_moved_panels", {})
    # course 123's /mygrades is gone and its page links its lecture notes and a grading scale, not a grades tab
    page = ('<div class="ov-intro"></div><a href="/student/courses/123/overview/ders-notlari">Ders notları</a>'
            '<a href="/student/courses/123/overview/grade-scale">Not ölçeği</a>')
    notes = "<table><tr><th>Ad</th><th>Tarih</th></tr><tr><td>Week 1 notes</td><td>01.10.2026</td></tr></table>"
    assert coursesite.panel_link(page, "123", "mygrades") == "/student/courses/123/overview/grade-scale"
    site = _Site({"/student/courses/123": (200, page),
                  "/student/courses/123/overview/ders-notlari": (200, notes),
                  "/student/courses/123/overview/grade-scale": (200, "<div><h1>Not ölçeği</h1><p>AA 90-100</p></div>"),
                  "/student/courses/456/mygrades": (200, real("mygrades_filled"))})
    with pytest.raises(ServiceChanged):
        CourseSite(site).grades("123", TITLE)
    assert coursesite._moved_panels == {}                   # (the page wasn't a grades tab: no other course goes there)
    site.asked.clear()
    assert [g.name for g in CourseSite(site).grades("456", TITLE)] == ["Lab 4", "Lab 3", "Lab 2", "Lab 1"]
    assert site.asked == [("GET", "/student/courses/456/mygrades")]
    # a moved address that does read as the grades tab is kept for the other courses, as before
    site.pages["/student/courses/123/overview/grade-scale"] = (200, real("mygrades_empty"))
    assert CourseSite(site).grades("123") == []
    assert coursesite._moved_panels == {"mygrades": "/student/courses/{id}/overview/grade-scale"}


def test_a_grade_not_released_yet_or_work_not_graded_has_no_score_or_percent():
    page = real("mygrades_filled")
    page = page.replace('data-mg-release="1" data-mg-pct-val="85"', 'data-mg-release="0" data-mg-pct-val="85"')
    page = page.replace('data-mg-graded="0" data-mg-release="1" data-mg-pct-val=""',
                        'data-mg-graded="0" data-mg-release="1" data-mg-pct-val="0"', 1)       # Lab 4: pending, "0"
    by = {g.name: g for g in parse_grades(page, TITLE)}
    assert (by["Lab 3"].graded, by["Lab 3"].score, by["Lab 3"].percent) == (False, None, None)
    assert (by["Lab 4"].graded, by["Lab 4"].score, by["Lab 4"].percent) == (False, None, None)
    assert (by["Lab 1"].graded, by["Lab 1"].percent) == (True, 100.0)
    got = coursegrades.prefill([{"name": "Lab", "weight": 20, "grade": None, "final": False}],
                               [dict(vars(g)) for g in by.values()])
    assert got[0]["grade"] == 100.0 and got[0]["auto"]["names"] == ["Lab 1"]


def test_a_tracking_address_under_a_panel_is_never_taken_for_the_panel(monkeypatch):
    from studia import coursesite
    from studia.health import ServiceChanged

    monkeypatch.setattr(coursesite, "_moved_panels", {})
    for sub in ("track", "heartbeat", "beacon", "pingback", "ping"):
        page = f'<div class="ov-intro"></div><script>var u = "/student/courses/123/overview/statistics/{sub}";</script>'
        assert coursesite.panel_link(page, "123", "statistics") is None
        site = _Site({"/student/courses/123": (200, page)})
        with pytest.raises(ServiceChanged):
            CourseSite(site).statistics("123")
        assert [p for _, p in site.asked] == ["/student/courses/123/overview/statistics", "/student/courses/123"]
    page = '<div class="ov-intro"></div><a hx-get="/student/courses/123/overview/statistics?tab=1">İstatistik</a>'
    assert coursesite.panel_link(page, "123", "statistics") == "/student/courses/123/overview/statistics?tab=1"


def test_a_unit_without_a_count_or_items_is_an_empty_unit_not_a_changed_tab():
    import re

    page = real("statistics_filled").replace('<span class="st-stats-week-meta"> 0/1 içerik tamamlandı </span>', "")
    page = re.sub(r'<li class="st-stats-content">[^\n]*ABC_101_Week 5[^\n]*\n', "", page)
    p = parse_statistics(page)
    assert [(u.title, u.no, u.done, u.of, u.items) for u in p.units][3] == ("Konu 4", 4, 0, 0, [])
    assert [u.of for u in p.units][:3] == [1, 1, 2] and statistics_problem(page, p) == ""


def test_the_courses_own_total_is_never_a_units_count():
    import re

    page = re.sub(r'(?s)<div class="st-stats-kpi" role="listitem">.*?</div>\s*</div>', "", real("statistics_filled"))
    page = page.replace("<span>3/5 içerik tamamlandı</span>", "<span></span>")
    p = parse_statistics(page)
    assert (p.overall, p.done, p.of, len(p.units)) == (60.0, None, None, 4)


def test_a_unit_is_placed_by_the_weekly_plans_id_only_when_it_is_the_same_unit():
    from studia.coursesite import ItemProgress, Progress, UnitProgress

    lib = _Lib([{"unit_id": "70003", "start_date": "2026-10-05"}])               # a dated plan
    coursegrades.keep(lib, "7", None, Progress(0.0, [
        UnitProgress("Konu 7", 0, 1, "70003", 7, 0.0, [ItemProgress("Homework 1", False)])]))
    d = {"weeks": [{"no": 3, "units": [{"id": "70003", "title": "Introduction"}]}]}
    assert coursegrades.exam_progress(lib, "7", d, {"weeks": [3]}) is None       # another unit with the same number
    d["weeks"][0]["units"][0]["title"] = "Konu 7"
    assert coursegrades.exam_progress(lib, "7", d, {"weeks": [3]}) == {"done": 0, "of": 1}
    # most of the tab's ids being the plan's: the same numbers, whatever the titles
    coursegrades.keep(lib, "7", None, Progress(0.0, [
        UnitProgress("Konu 1", 1, 1, "70001", 1, 100.0, [ItemProgress("Notes", True)]),
        UnitProgress("Konu 2", 0, 1, "70002", 2, 0.0, [ItemProgress("Homework 1", False)])]))
    d = {"weeks": [{"no": 1, "units": [{"id": "70001", "title": "Intro"}]},
                   {"no": 2, "units": [{"id": "70002", "title": "Sets"}]}]}
    assert coursegrades.exam_progress(lib, "7", d, {"weeks": [2]}) == {"done": 0, "of": 1}


# ------------------------------------------------------------------ the sync
def _sync(tmp_path, monkeypatch, grades, stats=(200, STATS_TR)):
    from studia import syllabus
    from studia import sync as sync_mod
    from studia.config import Settings
    from test_calendar import PANEL, _plan
    from test_service_changes import ANNOUNCEMENTS, OVERVIEW, Site

    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="7", title=TITLE, code="EEE 242", name="S")])
    s = sync_mod.SyncService(lib, Settings)
    monkeypatch.setattr(syllabus, "fetch_syllabus", lambda code, session=None: None)
    pages = {("GET", "/student/courses/7"): (200, OVERVIEW), ("GET", "/student/courses/7/overview/unit-plan"): (200, _plan()),
             ("GET", "/student/courses/7/overview/announcements"): (200, ANNOUNCEMENTS),
             ("GET", "/student/courses/7/overview/assignments"): (200, PANEL),
             ("GET", "/student/courses/7/overview/statistics"): stats}
    if grades is not None:
        pages[("GET", "/student/courses/7/mygrades")] = grades
    site = Site(pages)
    monkeypatch.setattr(sync_mod, "clone_session", lambda s_: site)
    return lib, s, site


def test_a_sync_keeps_the_grades_and_progress_and_reads_them_again_only_later(tmp_path, monkeypatch):
    lib, s, site = _sync(tmp_path, monkeypatch, (200, real("mygrades_filled")), (200, real("statistics_filled")))
    res = s.sync_content()
    assert res["errors"] == [] and res["changed"] == []
    kept = coursegrades.stored(lib, "7")
    assert [g["name"] for g in kept["grades"] if g["graded"]] == ["Lab 3", "Lab 1"]
    assert kept["progress"]["overall"] == 60.0 and len(kept["progress"]["units"]) == 4
    assert all(m == "GET" for m, _ in site.asked) and not any("ping" in p for _, p in site.asked)
    n = len(site.asked)
    s.sync_content()                                       # (within coursegrades.EVERY: not asked again)
    again = site.asked[n:]
    assert ("GET", "/student/courses/7/mygrades") not in again
    assert ("GET", "/student/courses/7/overview/announcements") in again
    later = dt.datetime.now() + coursegrades.EVERY + dt.timedelta(minutes=1)
    assert coursegrades.due(lib, "7", later) and not coursegrades.due(lib, "7")


def test_empty_tabs_are_kept_as_empty_and_said_as_reading_fine(tmp_path, monkeypatch):
    from test_service_changes import changed_parts

    lib, s, _ = _sync(tmp_path, monkeypatch, (200, real("mygrades_empty")), (200, real("statistics_empty")))
    res = s.sync_content()
    assert res["errors"] == [] and res["changed"] == []
    assert not {p for p in changed_parts() if p.startswith("ieulearn.")}
    kept = coursegrades.stored(lib, "7")
    assert kept["grades"] == [] and kept["progress"]["units"] == [] and kept["progress"]["of"] == 0


@pytest.mark.parametrize("grades", [None, (500, "<h1>Server Error</h1>"), (302, "", "/login"),
                                    (200, "<html><form id='loginForm'><input name='password'></form></html>")])
def test_tabs_that_fail_to_load_never_cost_the_course_or_say_ieulearn_changed(tmp_path, monkeypatch, grades):
    """No answer the test's IEULearn knows, an HTTP 500, a redirect to the sign-in page, a sign-in page: the course's
    files, news and deadlines are read all the same, nothing is said, nothing is kept."""
    from test_service_changes import changed_parts

    lib, s, _ = _sync(tmp_path, monkeypatch, grades, stats=(500, "<h1>Server Error</h1>"))
    res = s.sync_content()
    assert res["errors"] == [] and res["changed"] == []
    assert not {p for p in changed_parts() if p.startswith("ieulearn.grades") or p.startswith("ieulearn.statistics")}
    assert len(lib.materials("7")) == 1 and len(lib.announcements("7")) == 1 and lib.assignments("7")
    assert coursegrades.stored(lib, "7") == {} and not coursegrades.due(lib, "7")      # (tried: next in EVERY)


def test_tabs_ieulearn_changed_are_said_and_keep_what_was_read(tmp_path, monkeypatch):
    """A 404 the course page doesn't explain, or a page that isn't the tab: said as IEULearn changing, for that
    course, as the other panels are; the course's files and news are read all the same, and what was read stays."""
    from test_service_changes import changed_parts

    lib, s, _ = _sync(tmp_path, monkeypatch, (404, "nope"), stats=(200, "<div><p>?</p></div>"))
    coursegrades.keep(lib, "7", parse_grades(real("mygrades_filled")), parse_statistics(real("statistics_filled")),
                      now=dt.datetime.now() - coursegrades.EVERY - dt.timedelta(minutes=1))
    res = s.sync_content()
    assert res["errors"] == [] and res["changed"] == ["ieulearn"]
    assert {"ieulearn.grades", "ieulearn.statistics"} <= changed_parts()
    assert len(lib.materials("7")) == 1 and len(lib.announcements("7")) == 1
    kept = coursegrades.stored(lib, "7")
    assert len(kept["grades"]) == 4 and kept["progress"]["overall"] == 60.0


def test_a_tab_that_stops_reading_keeps_what_was_kept(tmp_path):
    lib = Library(tmp_path / "lib.db")
    coursegrades.keep(lib, "7", parse_grades(GRADES_TR), parse_statistics(STATS_TR))
    coursegrades.keep(lib, "7", None, None)
    kept = coursegrades.stored(lib, "7")
    assert len(kept["grades"]) == 5 and kept["progress"]["overall"] == 40.0
    coursegrades.keep(lib, "7", [], None)                  # IEULearn says there are none (now): none
    assert coursegrades.stored(lib, "7")["grades"] == [] and coursegrades.stored(lib, "7")["progress"]


# ------------------------------------------------------------------ What do I need on the final?
def _items(*rows):
    return [{"name": n, "kind": k, "percent": p, "graded": p is not None} for n, k, p in rows]


def test_graded_work_fills_in_the_parts_of_its_kind():
    parts = [{"name": "Laboratory", "weight": 20, "grade": None, "final": False},
             {"name": "Midterm 1", "weight": 20, "grade": None, "final": False},
             {"name": "Midterm 2", "weight": 20, "grade": None, "final": False},
             {"name": "Quizzes", "weight": 10, "grade": 55, "final": False},          # typed: the student's
             {"name": "Final Exam", "weight": 30, "grade": None, "final": True}]
    items = _items(("Lab 3", "assignment", 100.0), ("Lab 4", "assignment", 80.0), ("Lab 5", "assignment", None),
                   ("1. Ara Sınav", "manual", 85.0), ("Quiz 1", "exam", 10.0), ("Final", "manual", 99.0),
                   ("Ödev 7", "assignment", 50.0))                     # (no homework part: left out)
    got = coursegrades.prefill(parts, items)
    assert [p["grade"] for p in got] == [90.0, 85.0, None, 55, None]
    assert got[0]["auto"] == {"n": 2, "names": ["Lab 3", "Lab 4"]} and got[1]["auto"]["n"] == 1
    assert "auto" not in got[2] and "auto" not in got[3] and "auto" not in got[4]
    assert parts[0]["grade"] is None                                    # (a copy: what was typed is as it was)
    # "Midterm" twice and an item without a number: it can't tell which, so neither
    assert all("auto" not in p for p in coursegrades.prefill(parts[1:3], _items(("Ara Sınav", "manual", 70.0))))
    # a part naming two kinds takes either
    both = coursegrades.prefill([{"name": "Homework / Quizzes", "weight": 20, "grade": None, "final": False}],
                                _items(("HW 1", "assignment", 60.0), ("Quiz 2", "exam", 80.0)))
    assert both[0]["grade"] == 70.0


def test_the_final_grades_page_fills_in_ieulearns_grades_and_never_saves_them_as_typed(api):  # noqa: F811
    lib = api._s.lib
    coursegrades.keep(lib, "c", _grades_of(("Quiz 1", "exam", 80.0), ("Quiz 2", "exam", 60.0),
                                           ("Midterm", "manual", 75.0)), None)
    r = api.final_grades("c")
    by = {p["name"]: p for p in r["parts"]}
    assert by["Quizzes"]["grade"] == 70.0 and by["Quizzes"]["auto"]["n"] == 2 and by["Midterm"]["grade"] == 75.0
    assert by["Final Exam"]["grade"] is None and "auto" not in by["Final Project"]
    assert r["ieulearn"] == {"graded": 3, "filled": 2} and r["saved"] is False
    assert r["result"]["points"] == round(20 * 0.70 + 30 * 0.75, 2)
    # the page sends a filled-in grade left as it was back empty (finals.js typed()), and one typed over as typed
    parts = [dict(p, grade=None) if p.get("auto") else dict(p) for p in r["parts"]]
    parts[1]["grade"] = 50
    s = api.final_grades_set("c", parts)
    assert {p["name"]: p["grade"] for p in s["parts"]}["Quizzes"] == 70.0         # still IEULearn's
    assert {p["name"]: p["grade"] for p in s["parts"]}["Midterm"] == 50.0          # the student's now
    kept = json.loads(lib.get_meta("final-grades:c"))["parts"]
    assert {p["name"]: p["grade"] for p in kept}["Quizzes"] is None and all("auto" not in p for p in kept)
    coursegrades.keep(lib, "c", _grades_of(("Quiz 1", "exam", 80.0), ("Quiz 2", "exam", 60.0),
                                           ("Quiz 3", "exam", 100.0)), None)
    assert {p["name"]: p["grade"] for p in api.final_grades("c")["parts"]}["Quizzes"] == 80.0   # follows IEULearn


def test_bad_kept_grades_leave_the_page_as_typed(api):  # noqa: F811
    api._s.lib.set_meta("ieulearn-grades:c", "{not json")
    r = api.final_grades("c")
    assert r["ok"] and all(p["grade"] is None for p in r["parts"]) and r["ieulearn"]["filled"] == 0
    api._s.lib.set_meta("ieulearn-grades:c", json.dumps({"grades": [{"name": "Quiz 1", "graded": True}, "x", 3]}))
    assert api.final_grades("c")["ok"]


def _grades_of(*rows):
    from studia.coursesite import GradeEntry

    return [GradeEntry(n, n, k, "Notlandı", "", p, 100.0, p, True) for n, k, p in rows]


# ------------------------------------------------------------------ Finals readiness and the course page
def test_finals_readiness_counts_the_exams_weeks_opened_on_ieulearn(api):  # noqa: F811
    from studia.coursesite import Progress, UnitProgress

    r = finals.finals(api._s, (), NOW)
    assert r["exams"][0]["counts"]["opened"] is None                    # nothing kept: nothing said
    weeks = [UnitProgress(f"Hafta {w}", w % 3, 3, f"u{w}") for w in range(1, 17)]
    coursegrades.keep(api._s.lib, "c", None, Progress(55.0, weeks + [UnitProgress("Genel", 1, 9)]))
    r = finals.finals(api._s, (), NOW)
    e = r["exams"][0]["counts"]
    final_weeks = finals.exam_rows(api._s.lib, api._s.settings, (), NOW)[0]["e"]["weeks"]
    assert e["opened"] == {"done": sum(w % 3 for w in final_weeks), "of": 3 * len(final_weeks)}
    # by title when the tab gives no ids
    coursegrades.keep(api._s.lib, "c", None, Progress(None, [UnitProgress("HAFTA 1", 2, 4)]))
    assert finals.finals(api._s, (), NOW)["exams"][0]["counts"]["opened"] == (
        {"done": 2, "of": 4} if 1 in final_weeks else None)


def test_the_course_page_has_ieulearns_counts_and_the_prompts_course_detail_has_none(api):  # noqa: F811
    from studia import views
    from studia.coursesite import Progress, UnitProgress

    assert api.course_detail("c")["course"]["ieulearn"] is None
    coursegrades.keep(api._s.lib, "c", _grades_of(("Quiz 1", "exam", 80.0)) + parse_grades(GRADES_EN)[2:],
                      Progress(40.0, [UnitProgress("Hafta 1", 2, 5), UnitProgress("Hafta 2", 1, 5)]))
    assert api.course_detail("c")["course"]["ieulearn"] == {"graded": 1, "items": 2, "overall": 40.0, "done": 3, "of": 10}
    assert "ieulearn" not in views.course_detail(api._s.lib, api._s.settings, "c")


def test_no_prompt_reads_ieulearns_grades():
    """Where IEULearn's grades are kept is read by coursegrades.py alone (finals.py and api.py go through it)."""
    src = Path(finals.__file__).parent
    assert [p.name for p in src.rglob("*.py") if "ieulearn-grades:" in p.read_text(encoding="utf-8")] == ["coursegrades.py"]
