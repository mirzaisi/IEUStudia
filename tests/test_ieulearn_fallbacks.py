"""Second ways for what IEUStudia reads from IEULearn and Panopto, for when the first way changed on their side: the
course list from IEULearn's short "My courses" list, course cards read after a small change of their markup, the way
into Panopto through another course, a lecture's podcast without DeliveryInfo, a course panel at the address its
course page gives, a course file from its other link. Each is said where it matters (health notes what changed for
the developer), and when the second way fails too, the change is said as before. Offline: cut-down copies of the
real pages, edited to simulate the changes."""

import datetime as dt
import types

import pytest
import requests

from studia import coursesite, health, sync as sync_mod
from studia.config import Settings
from studia.coursesite import CourseSite, Resource, Unit, parse_announcements, parse_unit_plan, unit_plan_problem
from studia.domain import Course, Profile, Recording
from studia.health import ServiceChanged
from studia.ieulearn import BASE, IEULearn, PageChanged, extract_folder_id, parse_course_list, parse_dashboard
from studia.library import Library
from studia.materials import MaterialStore
from studia.panopto import Panopto

CARD = ('<article class="dash-course" data-course-id="{id}" data-course-status="ongoing" data-course-title="{title}">'
        '<span class="dash-course-school" title="Jane Doe">Jane Doe</span>'
        '<span class="dash-course-class">2026-2027 Fall</span></article>')
DASHBOARD = ('<strong class="ov-user-name">Test Student</strong><span class="ov-user-role">20230000000</span>'
             '<div class="dash-course-track" id="dashCourseGrid">{cards}</div>')
TWO = DASHBOARD.format(cards=CARD.format(id="111", title="2026-1 EEE 242 Sayısal Tasarım 1")
                       + CARD.format(id="222", title="2026-1 MATH 240 Olasılık 1"))
COURSE_LIST = """<div id="coursesRoot"><div class="courses-tabs">
  <button class="courses-tab active" data-tab="active">Dönem Dersleri <span class="tab-count">2</span></button>
  <button class="courses-tab" data-tab="past">Geçmiş Dersler <span class="tab-count">0</span></button></div>
<div class="courses-tab-content" id="tab-active">
<article class="dash-course" data-course-id="111" data-course-title="2026-1 EEE 242 Sayısal Tasarım 1">
  <span class="dash-course-school">Jane Doe</span></article>
<article class="dash-course" data-course-id="222" data-course-title="2026-1 MATH 240 Olasılık 1">
  <span class="dash-course-school">John Roe</span></article></div>
<div class="courses-tab-content" id="tab-past"></div></div>"""


class Site:
    """IEULearn (or Panopto) by path: (method, path) -> (status, body[, where it ended or a redirect's Location])."""

    def __init__(self, pages):
        self.pages, self.asked = pages, []
        self.cookies = requests.cookies.RequestsCookieJar()

    def _go(self, method, url, **kw):
        path = url.replace(BASE, "").split("?")[0]
        self.asked.append((method, path))
        if (method, path) not in self.pages:
            status, body, final = 404, "<h1>Not Found</h1>", path
        else:
            status, body, final = (self.pages[(method, path)] + (path,))[:3]

        def raise_for_status():
            if status >= 400:
                raise requests.HTTPError(f"{status}", response=types.SimpleNamespace(status_code=status))

        return types.SimpleNamespace(status_code=status, text=body, ok=status < 400,
                                     headers={"Location": final} if status in (301, 302, 303, 307, 308) else {},
                                     url=final if final.startswith("http") else BASE + final,
                                     raise_for_status=raise_for_status, history=[])

    def get(self, url, **kw):
        return self._go("GET", url, **kw)

    def post(self, url, **kw):
        return self._go("POST", url, **kw)


def parts(state="changed"):
    return {f"{s['id']}.{p['part']}" for s in health.snapshot()["services"] for p in s["parts"] if p["state"] == state}


# ------------------------------------------------------------------ the course list: a second way
@pytest.mark.parametrize("page", [
    TWO.replace("<article", "<div").replace("</article>", "</div>"),                      # the cards' markup changed
    "<h1>Yeni öğrenci paneli</h1>",                                                       # another page altogether
])
def test_a_courses_page_that_changed_reads_the_courses_from_the_short_course_list(page):
    site = Site({("GET", "/student"): (200, page), ("GET", "/student/courses/overview-fragment"): (200, COURSE_LIST)})
    profile, courses = IEULearn(site).dashboard()
    assert [c.code for c in courses] == ["EEE 242", "MATH 240"] and profile.name == ""     # (the sync keeps the name)
    assert parts() == {"ieulearn.dashboard"} and "ieulearn.courses" in parts("ok")
    ieu = next(s for s in health.snapshot()["services"] if s["id"] == "ieulearn")
    assert ieu["whats"] == ["IEUStudia reads your courses from IEULearn's short course list for now, so their progress "
                            "and term may not be up to date."]
    site.pages[("GET", "/student")] = (200, TWO)            # the courses page reads again (an update, or IEULearn)
    IEULearn(site).dashboard()
    assert parts() == set()


def test_a_courses_page_that_moved_reads_the_courses_from_the_short_course_list():
    site = Site({("GET", "/student"): (404, "<h1>Not Found</h1>"),
                 ("GET", "/student/courses/overview-fragment"): (200, COURSE_LIST)})
    assert len(IEULearn(site).dashboard()[1]) == 2 and parts() == {"ieulearn.dashboard"}


@pytest.mark.parametrize("listing", [None, (200, "<div>Courses v2</div>"), (302, "", "/login"),
                                     (200, COURSE_LIST.replace('class="tab-count">2<', 'class="tab-count">5<'))])
def test_when_the_short_course_list_cant_be_read_either_the_change_is_said_as_before(listing):
    pages = {("GET", "/student"): (200, TWO.replace("data-course-id", "data-id"))}
    if listing:
        pages[("GET", "/student/courses/overview-fragment")] = listing
    with pytest.raises(PageChanged, match="IEULearn changed something on its side"):
        IEULearn(Site(pages)).dashboard()
    assert parts() == {"ieulearn.courses"} and "without their number" in health.details()


def test_the_app_keeps_the_name_and_number_when_the_courses_came_the_second_way(tmp_path, monkeypatch):
    lib = Library(tmp_path / "lib.db")
    s = sync_mod.SyncService(lib, Settings)
    s._set_profile(Profile(name="Test Student", student_number="20230000000", username="ts"))
    site = Site({("GET", "/student"): (200, "<h1>Yeni panel</h1>"),
                 ("GET", "/student/courses/overview-fragment"): (200, COURSE_LIST),
                 ("GET", "https://panopto.ieu.edu.tr/Panopto/Api/v1/auth/legacyLogin"): (401, "")})
    from studia.domain import Course

    lib.upsert_courses([Course(id="111", title="2026-1 EEE 242 Sayısal Tasarım 1", code="EEE 242", name="n",
                               term="2026-2027 Fall Undergrad", progress=40, instructor="Jane Doe")])
    monkeypatch.setattr(sync_mod, "clone_session", lambda s_: site)
    res = s.sync()
    assert {c.id for c in lib.courses()} == {"111", "222"} and res.changed == []
    assert s.profile.name == "Test Student" and s.profile.student_number == "20230000000"
    # the term and progress the last full read stored stay (upsert_courses blanked them)
    eee = lib.get_course("111")
    assert (eee.term, eee.progress) == ("2026-2027 Fall Undergrad", 40) and lib.get_course("222").progress is None
    assert type(s.profile) is Profile                                  # (saved as an ordinary profile)
    # signing in again while the courses page is still changed: the name, term and progress stay too
    monkeypatch.setattr(sync_mod, "make_session", lambda: site)
    monkeypatch.setattr(sync_mod.IEULearn, "login", lambda self, u, p: None)
    monkeypatch.setattr(sync_mod.secrets_store, "set_credentials", lambda u, p: None)
    monkeypatch.setattr(sync_mod.SyncService, "_save_cookies", lambda self: None)
    got = s.sign_in("TS", "pw")
    assert (got.name, got.student_number, got.username) == ("Test Student", "20230000000", "TS")
    assert s.profile.name == "Test Student" and lib.get_course("111").term == "2026-2027 Fall Undergrad"
    s._set_profile(Profile(name="Someone Else", username="other"))      # another account's stored name: not taken
    assert s.sign_in("ts", "pw").name == ""


# ------------------------------------------------------------------ course cards after a small change of markup
def test_course_cards_with_another_class_or_attribute_order_still_read():
    page = TWO.replace('class="dash-course" data-course-id="111"', 'data-course-id="111" class="dash-course is-fav"')
    page = page.replace('class="ov-user-name"', 'class="ov-user-name truncate"')
    profile, courses = parse_dashboard(page)
    assert [c.id for c in courses] == ["111", "222"] and courses[0].instructor == "Jane Doe"
    assert profile.name == "Test Student"
    assert [c.id for c in IEULearn(Site({("GET", "/student"): (200, page)})).dashboard()[1]] == ["111", "222"]
    assert parts() == set()


def test_a_cards_number_comes_from_its_link_when_its_attribute_is_renamed():
    page = TWO.replace('data-course-id="222"', 'data-href="/student/courses/222"')
    assert [c.id for c in parse_dashboard(page)[1]] == ["111", "222"]
    two_links = TWO.replace('data-course-id="222"', 'data-a="/student/courses/222" data-b="/student/courses/9"')
    assert [c.id for c in parse_dashboard(two_links)[1]] == ["111"]       # links that disagree: no number guessed
    listed = COURSE_LIST.replace('data-course-id="222"', 'data-course-href="/student/courses/222"')
    assert [c.id for c in parse_course_list(listed)] == ["111", "222"]


def test_units_and_announcements_with_another_class_or_attribute_order_still_read():
    plan = ('<div class="ovup-syl"><article data-item-id="501" class="unit curriculum-item is-open">'
            '<div class="ovup-title-text" title="Week 1"></div><div class="item-subtitle">21 Eyl - 27 Eyl</div>'
            '<div class="ovup-syl-item" data-rv-payload="{&quot;id&quot;: 9001, &quot;title&quot;: &quot;S1&quot;}">'
            '</div></article><article class="curriculum-item-note">not a unit</article></div>')
    units = parse_unit_plan(plan, "2026-1 EEE 242 x 1")
    assert [(u.id, len(u.resources)) for u in units] == [("501", 1)] and unit_plan_problem(plan, units) == ""
    card = ('<article data-id="5" class="st-card ov-ann-card is-new"><h4 class="ov-ann-card-title">Quiz 1</h4>'
            '<div class="ov-ann-card-meta"><span>Dr X</span><span>19.10.2026 15:53</span></div>'
            '<div class="st-ov-ann-full"><p>Covers weeks 1-3.</p></div></article>')
    assert [a.title for a in parse_announcements(card)] == ["Quiz 1"]


# ------------------------------------------------------------------ the sign-in check
def test_the_sign_in_check_follows_the_courses_page_moved_within_ieulearn():
    """/student → /student/: the check took a working session for an expired one, and signed in again each time."""
    site = Site({("GET", "/student"): (301, "", "/student/"), ("GET", "/student/"): (200, TWO)})
    assert IEULearn(site).is_logged_in()
    site = Site({("GET", "/student"): (302, "", "/login"), ("GET", "/login"): (200, "<form id='loginForm'></form>")})
    assert not IEULearn(site).is_logged_in()


def test_the_folder_of_a_course_is_read_however_panopto_writes_its_name():
    fid = "d893262b-1027-4262-a147-b4cb007bffcc"
    assert extract_folder_id([f"https://p/List.aspx#folderID=%22{fid}%22"]) == fid
    assert extract_folder_id([f"https://p/List.aspx?folderId={fid.upper()}"]) == fid
    assert extract_folder_id([f"https://p/List.aspx?parentFolderID={fid}"]) is None       # another folder


# ------------------------------------------------------------------ the way into Panopto: through another course
COURSES = [Course(id="a", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability"),
           Course(id="b", title="2026-1 EEE 215 E 2", code="EEE 215", name="Electronics"),
           Course(id="c", title="2026-1 PHYS 101 F 1", code="PHYS 101", name="Physics")]


@pytest.fixture
def fakes(monkeypatch):
    st = types.SimpleNamespace(auth=True, launches=[], broken=set(), changed=set())

    class FakeLearn:
        def __init__(self, s):
            pass

        def dashboard(self):
            return Profile(name="Ali Veli"), [Course(**vars(c)) for c in COURSES]

        def is_logged_in(self):
            return True

        def launch_panopto(self, cid):
            st.launches.append(cid)
            if cid in st.changed:
                raise health.changed("panopto", "lti", "no course-launch frame", where=cid)
            if cid in st.broken:
                raise RuntimeError(f"Panopto did not open the folder of course {cid}.")
            st.auth = True
            return f"f{cid}"

    class FakePanopto:
        def __init__(self, s):
            pass

        def is_authenticated(self):
            return st.auth

        def list_recordings(self, cid, folder, heads=None):
            rec = Recording(delivery_id=f"{cid}0", course_id=cid, folder_id=folder, folder_path="", name="lecture",
                            start=dt.datetime(2026, 10, 13, 9, 0), duration_s=3000, viewer_url="v")
            if heads is not None:
                heads[folder] = [1, rec.delivery_id, 4]
            return [rec]

    monkeypatch.setattr(sync_mod, "IEULearn", FakeLearn)
    monkeypatch.setattr(sync_mod, "Panopto", FakePanopto)
    return st


def test_a_sync_opens_panopto_through_another_course_when_the_first_ones_way_in_fails(fakes, tmp_path):
    lib = Library(tmp_path / "lib.db")
    s = sync_mod.SyncService(lib, Settings)
    s.sync()                                                 # every course's folder found
    assert sorted(fakes.launches) == ["a", "b", "c"]
    first = next(c.id for c in lib.courses() if c.folder_id)
    fakes.auth, fakes.launches, fakes.broken = False, [], {first}
    res = s.sync()
    assert res.errors == [] and len(fakes.launches) == 2 and fakes.launches[0] == first
    assert len(lib.recordings()) == 3


def test_a_sync_says_panopto_didnt_open_only_when_no_course_opens_it(fakes, tmp_path):
    lib = Library(tmp_path / "lib.db")
    s = sync_mod.SyncService(lib, Settings)
    s.sync()
    fakes.auth, fakes.launches, fakes.broken = False, [], {"a", "b", "c"}
    res = s.sync()
    assert len(fakes.launches) == 1 + s.OTHER_LAUNCHES
    assert res.errors == ["Panopto didn't open through IEULearn: new recordings are checked again next time."]


def test_a_download_opens_panopto_through_another_course(fakes, tmp_path):
    lib = Library(tmp_path / "lib.db")
    s = sync_mod.SyncService(lib, Settings)
    s.sync()
    order = [c.id for c in lib.courses() if c.has_panopto]
    fakes.auth, fakes.launches, fakes.changed = False, [], {order[0]}       # its way in changed: the next one's works
    s.ensure_panopto()
    assert fakes.launches == order[:2] and fakes.auth
    fakes.auth, fakes.launches, fakes.changed, fakes.broken = False, [], set(), set(order)
    with pytest.raises(RuntimeError, match="Panopto didn't open .* through IEULearn"):
        s.ensure_panopto()
    assert fakes.launches == order[:1 + s.OTHER_LAUNCHES]
    fakes.launches = []
    with pytest.raises(RuntimeError):                        # one course's own folder: only that course is tried
        s.ensure_panopto(order[1])
    assert fakes.launches == [order[1]]


# ------------------------------------------------------------------ a lecture's podcast without DeliveryInfo
class Media:
    """A streamed answer to a podcast's first byte."""

    def __init__(self, url, status=206, ctype="audio/mp4", total=48_000_000):
        self.url, self.status_code = url, status
        self.headers = {"Content-Type": ctype, "Content-Range": f"bytes 0-0/{total}"} if status == 206 else \
            {"Content-Type": ctype, "Content-Length": str(total)}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class Answer:
    def __init__(self, body, status=200):
        self.status_code, self.body, self.text = status, body, ""
        self.url, self.headers = "https://panopto.ieu.edu.tr/x", {"content-type": "application/json"}

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


class PodSession:
    cookies = types.SimpleNamespace(get=lambda *a, **k: "")

    def __init__(self, info, media):
        self.info, self.media, self.asked = info, media, []

    def post(self, url, **kw):
        return Answer(self.info)

    def get(self, url, **kw):
        self.asked.append(url)
        kind = "audio" if "audioPodcast" in url else "video"
        got = self.media.get(kind)
        if got is None:
            raise requests.HTTPError("404")
        return got(url)


CHANGED_INFO = {"Session": {"Streams2": []}}                 # DeliveryInfo without its Delivery: Panopto changed it


def test_a_delivery_info_that_changed_downloads_the_lectures_podcast_instead():
    p = Panopto(PodSession(CHANGED_INFO, {"audio": Media, "video": Media}))
    info = p.delivery_info("abc")
    assert info["OtherWay"] and [s.kind for s in p.media_sources("abc", info)] == ["audio_podcast", "video_podcast"]
    assert p.media_sources("abc", info)[0].url.endswith("/Panopto/Podcast/Stream/abc.mp4?mediaTargetType=audioPodcast")
    assert p.screen_sources(info) == []                      # no slides this way
    assert parts() == {"panopto.details"} and "without Delivery" in health.details()
    pan = next(s for s in health.snapshot()["services"] if s["id"] == "panopto")
    assert pan["whats"] == ["IEUStudia can't read the details of lectures on Panopto right now. It downloads their "
                            "sound another way meanwhile, without the slides."]
    good = {"Delivery": {"IsAudioPodcastEncodeComplete": True, "PodcastStreams": [], "Streams": []}}
    Panopto(PodSession(good, {})).delivery_info("abc")      # read the first way again: the change is over
    assert parts() == set()


def test_only_the_podcasts_that_answer_with_a_media_file_are_used():
    page = lambda url: Media(url, status=200, ctype="text/html; charset=utf-8", total=9000)       # noqa: E731
    p = Panopto(PodSession(CHANGED_INFO, {"audio": page, "video": Media}))
    assert [s.kind for s in p.media_sources("abc", p.delivery_info("abc"))] == ["video_podcast"]


@pytest.mark.parametrize("media", [{}, {"audio": lambda url: Media(url, status=200, ctype="text/html", total=9000)},
                                   {"audio": lambda url: Media(url, total=300)}])
def test_without_a_podcast_either_the_change_is_said_as_before(media):
    with pytest.raises(ServiceChanged, match="can't download lectures from Panopto"):
        Panopto(PodSession(CHANGED_INFO, media)).delivery_info("abc")
    assert parts() == {"panopto.delivery"}


def test_panoptos_own_refusal_and_its_sign_in_are_not_sent_to_the_podcast():
    from studia.panopto import NeedPanoptoAuth, Refused

    for body, kind in (({"ErrorCode": 5, "ErrorMessage": "This session link is invalid."}, Refused),
                       ({"ErrorCode": 2, "LoginRedirect": True}, NeedPanoptoAuth)):
        session = PodSession(body, {"audio": Media})
        with pytest.raises(kind):
            Panopto(session).delivery_info("abc")
        assert session.asked == []


# ------------------------------------------------------------------ a course panel at the address its page gives
OVERVIEW = """<div class="ov-intro"><p class="ov-intro-paragraph">About the course.</p>
<ol class="ov-intro-lo-list"><li><span class="ov-intro-lo-no">1.</span> <span class="ov-intro-lo-text">Design</span></li></ol></div>
<div class="ov-ects"><span class="ov-ects-week-no">1</span> <span class="ov-ects-week-topic">Intro</span></div>"""
UNITS = """<div class="ovup-syl ovup-syl--student">
<article class="curriculum-item" data-item-id="501"><div class="ovup-title-text" title="Week 1 - Intro"></div>
  <div class="item-subtitle">21 Eyl - 27 Eyl</div>
  <div class="ovup-syl-item" data-rv-payload="{&quot;id&quot;: 9001, &quot;title&quot;: &quot;Slides 1&quot;}"></div>
</article></div>"""


@pytest.fixture
def no_moved(monkeypatch):
    monkeypatch.setattr(coursesite, "_moved_panels", {})


def test_a_panel_that_moved_is_read_at_the_address_its_course_page_gives(no_moved):
    page = OVERVIEW + '<section id="plan" hx-get="/student/courses/7/overview/weekly-plan?v=2" hx-trigger="load">'
    site = Site({("GET", "/student/courses/7"): (200, page),
                 ("GET", "/student/courses/7/overview/weekly-plan"): (200, UNITS),
                 ("GET", "/student/courses/8/overview/weekly-plan"): (200, UNITS)})
    assert [u.id for u in CourseSite(site).unit_plan("7")] == ["501"] and parts() == set()
    site.asked.clear()
    assert [u.id for u in CourseSite(site).unit_plan("8")] == ["501"]          # the other courses: there at once
    assert site.asked == [("GET", "/student/courses/8/overview/weekly-plan")]


def test_a_panel_whose_address_is_gone_while_its_course_opens_is_a_change(no_moved):
    site = Site({("GET", "/student/courses/7"): (200, OVERVIEW)})
    with pytest.raises(PageChanged):
        CourseSite(site).announcements("7")
    assert parts() == {"ieulearn.announcements"} and "answered HTTP 404" in health.details()


def test_a_panel_of_a_course_that_is_gone_says_so_as_before(no_moved):
    with pytest.raises(requests.HTTPError):                  # (the sync says: IEULearn didn't find the course's pages)
        CourseSite(Site({})).unit_plan("7")
    assert parts() == set()


# ------------------------------------------------------------------ a course file from its other link
class File:
    def __init__(self, url, status=200, ctype="application/pdf", body=b"%PDF-1.7 x"):
        self.url, self.status_code = url, status
        self.headers = {"content-type": ctype, "content-length": str(len(body))}
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)

    def iter_content(self, size):
        yield self._body


def _store(tmp_path):
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="2026-1 MATH 240 P 1", code="MATH 240", name="P", term="T")])
    lib.merge_units("c", [Unit("u1", 1, "Hafta 1", dt.date(2026, 9, 21), dt.date(2026, 9, 27), "",
                               [Resource("r1", "Week 1", "Week1.pdf", "pdf", "pdf", "/student/resource/r1",
                                         "/student/resource/r1/download")])], first_sync=True)
    return lib, MaterialStore(types.SimpleNamespace(lib=lib, output_root=tmp_path / "out"))


def test_a_file_whose_download_link_fails_comes_from_its_other_link(tmp_path):
    lib, store = _store(tmp_path)
    asked = []

    def get(url, **kw):
        asked.append(url)
        return File(url, status=404, ctype="text/html") if url.endswith("/download") else File(url)

    assert store.download("r1", types.SimpleNamespace(get=get)).read_bytes() == b"%PDF-1.7 x"
    assert [u.rsplit("/", 1)[-1] for u in asked] == ["download", "r1"]


def test_a_file_that_neither_link_gives_says_the_first_ones_reason(tmp_path):
    lib, store = _store(tmp_path)

    def get(url, **kw):
        return File(f"{BASE}/x", status=404, ctype="text/html") if url.endswith("/download") else \
            File(f"{BASE}/student/resource/r1", ctype="text/html")

    with pytest.raises(RuntimeError, match="no longer on IEULearn"):
        store.download("r1", types.SimpleNamespace(get=get))
    assert not list((tmp_path / "out").rglob("*.part"))


def test_an_expired_session_on_a_files_link_is_said_at_once(tmp_path):
    from studia.ieulearn import NeedLogin

    lib, store = _store(tmp_path)
    asked = []

    def get(url, **kw):
        asked.append(url)
        return File(f"{BASE}/login", ctype="text/html")

    with pytest.raises(NeedLogin):
        store.download("r1", types.SimpleNamespace(get=get))
    assert len(asked) == 1
