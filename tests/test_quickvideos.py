"""Quick videos (4.3.0): YouTube videos for a week with no AI. The topics come from the course's cheatsheets, the chat's
video button or the syllabus (split into its topics, without exams, reviews and meetings); each topic is searched once
(and in Turkish too when the student wants Turkish videos), about 8 videos are inspected, the ones in another language
or with captions that can't show what they teach are left out, a near-unwatched one goes down, a long lecture needs a
part about the topic, and each topic gets two cards that open where the captions start talking about it. A click is
kept for 7 days. No AI, and no YouTube in these tests (search and inspection are stand-ins)."""

import dataclasses as dc
import threading
import types

import pytest

from studia import chat, quickvideos as qv, videos, ytprefs
from studia.videos import Cue, VideoError, VideoHit, VideoInfo


# ------------------------------------------------------------------ topics from the syllabus
@pytest.mark.parametrize("subject, topics", [
    ("Independence, Reliability & Bayes", ["Independence", "Reliability", "Bayes"]),
    ("Eigenvalues and eigenvectors, The characteristic equation, Diagonalization",
     ["Eigenvalues and eigenvectors", "characteristic equation", "Diagonalization"]),
    ("Combinational logic circuits: Boolean function simplification via Karnaugh maps, Circuit optimization.",
     ["Boolean function simplification via Karnaugh maps", "Circuit optimization"]),
    ("Introduction, Basic Terminology", ["Basic Terminology"]),
    ("Introduction to determinants, properties of determinants", ["determinants", "properties of determinants"]),
    ("The Gram-Schmidt process, review", ["Gram-Schmidt process"]),
    ("Poisson & the Continuous Half", ["Poisson", "Continuous Half"]),
    ("How to conduct a literature review (Team Meeting with supervisor)", ["How to conduct a literature review"]),
    ("Midterm Exam", []),
    ("Semester Review", []),
    ("Final exam", []),
    ("Team meeting with supervisor", []),
    ("Project analysis Team meeting with supervisor", []),
])
def test_a_syllabus_subject_splits_into_the_topics_it_names(subject, topics):
    assert qv.split_subject(subject) == topics


def test_a_turkish_subject_splits_at_ve():
    assert qv.split_subject("Bağımsızlık, güvenilirlik ve Bayes teoremi", "ve") == ["Bağımsızlık", "güvenilirlik",
                                                                                     "Bayes teoremi"]
    assert qv.split_subject("Özdeğerler ve özvektörler", "ve") == ["Özdeğerler ve özvektörler"]   # one topic
    # "ve" ("and") is no word to find in captions ("we've" reads as "we ve")
    assert qv.content_words("Özdeğerler ve özvektörler") == ["Özdeğerler", "özvektörler"]


@pytest.mark.parametrize("subject, topics", [
    ("Ara Sınav", []), ("Final sınavı", []), ("Vize", []), ("BÜTÜNLEME SINAVI", []), ("Kısa sınav", []),
    ("Dönemin gözden geçirilmesi", []), ("Genel tekrar", []), ("Ara sınav haftası", []), ("Derse giriş", []),
    ("Ders tanıtımı", []), ("Proje sunumları", []),
    ("Kısa devre analizi", ["Kısa devre analizi"]),             # a word of the list with a topic stays one
    ("Determinantlara giriş", ["Determinantlara giriş"]),
])
def test_a_turkish_exam_review_or_intro_week_is_no_topic(subject, topics):
    assert qv.split_subject(subject, "ve") == topics


@pytest.mark.parametrize("name, context", [
    ("Probability for Engineers", "probability"),
    ("Linear Algebra for Engineers", "linear algebra"),
    ("Introduction to Electrical Circuits and Electronics for Computer Engineers", "electrical circuits"),
    ("Digital Design", "digital design"),
    ("Calculus II", "calculus"),
    ("Mühendisler İçin Doğrusal Cebir", "doğrusal cebir"),
    ("Blgsyr. Müh. için Elktrk. Devre & Elektroniğe Giriş", ""),          # abbreviated: says nothing usable
    ("", ""),
])
def test_a_course_name_gives_the_word_its_topics_are_searched_with(name, context):
    assert qv.context_of(name) == context


def test_the_course_word_is_added_only_when_the_topic_lacks_it():
    assert qv.with_context("Bayes", "probability") == "Bayes probability"
    assert qv.with_context("Analysis RLC circuits", "electrical circuits") == "Analysis RLC circuits"
    assert qv.with_context("First Probability Rules", "probability") == "First Probability Rules"
    assert qv.with_context("Bayes", "") == "Bayes"


@pytest.mark.parametrize("item, terms", [
    ("Kirchhoff’s current law: \\(\\sum i=0\\)", ["Kirchhoff’s current law"]),
    ("Current division i1 = I·R2/(R1+R2); equivalently via conductances", ["Current division", "equivalently via conductances"]),
    ("Overdamped: discriminant > 0, two distinct real roots", ["Overdamped"]),
    ("\\(v_L = L\\,di_L/dt\\)", []),
    ("Inductor-current continuity: \\(i_L(0^+)=i_L(0^-)\\)", ["Inductor-current continuity"]),
])
def test_a_cheatsheet_item_gives_its_name_without_the_formula(item, terms):
    assert qv.item_terms(item) == terms


def test_strip_tex():
    assert qv.strip_tex("Inductor law: \\(v=L\\,di/dt\\) and $x^2$") == "Inductor law: and"


# ------------------------------------------------------------------ which topics a click searches
WEEKS = [
    {"no": 3, "topic_en": "Independence, Reliability & Bayes", "topic_tr": "Bağımsızlık, güvenilirlik ve Bayes teoremi",
     "current": False, "past": True},
    {"no": 6, "topic_en": "Analysis RLC circuits", "topic_tr": "Analysis RLC circuits", "current": False, "past": True},
    {"no": 7, "topic_en": "Analysis RLC circuits", "topic_tr": "Analysis RLC circuits", "current": True, "past": False},
    {"no": 8, "topic_en": "Midterm", "topic_tr": "Ara Sınav", "current": False, "past": False},
    {"no": 9, "topic_en": "Team meeting with supervisor", "topic_tr": "", "current": False, "past": False},
]
SHEET = {"id": "sheet1", "course_id": "c", "status": "done", "scope": {"kind": "sheet", "weeks": [6, 7]},
         "data": {"gather": {"files": [{"ref": "F1", "week": 6}], "lectures": [{"ref": "L1", "week": 7}],
                             "weeks": [{"no": 6}, {"no": 7}]},
                  "topics": {"language": "English", "topics": [
                      {"id": "t1", "title": "First-order RL and RC natural response",
                       "items": ["RL equation \\(L\\,di/dt + Ri = 0\\)", "Time constant: \\(\\tau = L/R\\)"],
                       "sources": {"files": [{"ref": "F1", "pages": [1, 4]}], "lectures": []}},
                      {"id": "t2", "title": "Switched RL circuits", "items": ["Inductor-current continuity", "Switch position"],
                       "sources": {"files": [], "lectures": [{"ref": "L1", "part": 1, "from": "1:00", "to": "9:00"}]}},
                      {"id": "t3", "title": "Second-order RLC circuits", "items": ["Overdamped", "Underdamped", "Critically damped"],
                       "sources": {"files": [{"ref": "F1", "pages": [5, 9]}], "lectures": [{"ref": "L1", "part": 1}]}}]}}}


class FakeLib:
    def __init__(self, plans=()):
        self._plans = {p["id"]: p for p in plans}

    def plans(self, course_id=None):
        return [{k: v for k, v in p.items() if k != "data"} for p in self._plans.values()]

    def plan(self, pid):
        return self._plans.get(pid)

    def get_course(self, cid):
        return types.SimpleNamespace(id=cid, name="Mühendisler için Olasılık", code="MATH 240")


@pytest.fixture
def course(monkeypatch):
    detail = {"code": "EEE 215", "display_name": "Circuits", "syllabus": {"name": "Probability for Engineers"},
              "weeks": WEEKS}
    monkeypatch.setattr(qv, "_detail", lambda lib, settings, cid: detail)
    return detail


def test_cheatsheet_topics_come_first_with_their_own_weeks_and_the_syllabus_fills_in(course):
    found = qv.candidates(FakeLib([SHEET]), None, "c")
    assert sorted(found) == [3, 6, 7]                    # the midterm and the meeting weeks have nothing to search
    assert [tp["title"] for tp in found[7]] == ["Switched RL circuits", "Second-order RLC circuits"]
    assert [tp["title"] for tp in found[6]] == ["First-order RL and RC natural response", "Second-order RLC circuits"]
    switched = found[7][0]
    assert switched["source"] == "sheet" and switched["query"] == "Switched RL circuits"
    assert "Inductor-current continuity" in switched["terms"]
    bayes = found[3][2]
    assert (bayes["title"], bayes["query"], bayes["source"]) == ("Bayes", "Bayes probability", "syllabus")
    assert bayes["query_tr"] == "Bayes teoremi olasılık"         # IEULearn's Turkish line names the same three
    # no cheatsheet: the syllabus line for these weeks
    found = qv.candidates(FakeLib(), None, "c")
    assert [tp["query"] for tp in found[7]] == ["Analysis RLC circuits probability"]


@pytest.mark.parametrize("lang", ["en", "tr", "both"])
def test_an_exam_week_has_no_topics_in_any_language(course, lang):
    # week 8 is "Midterm" / "Ara Sınav": the English line left out on purpose leaves out its Turkish one too
    course["weeks"] = [*WEEKS,
                       {"no": 10, "topic_en": "", "topic_tr": "Bağımsızlık, güvenilirlik ve Bayes teoremi"},
                       {"no": 11, "topic_en": "", "topic_tr": "Ara Sınav"},
                       {"no": 12, "topic_en": "Semester review", "topic_tr": "Dönemin gözden geçirilmesi"}]
    found = qv.candidates(FakeLib(), None, "c", lang)
    assert 8 not in found and 11 not in found and 12 not in found
    assert sorted(found) == ([3, 6, 7] if lang == "en" else [3, 6, 7, 10])
    if lang != "en":           # a syllabus in Turkish only still gives its topics, searched in Turkish
        assert [(tp["title"], tp["query"], tp["query_tr"]) for tp in found[10]] == [
            ("Bağımsızlık", "", "Bağımsızlık olasılık"), ("güvenilirlik", "", "güvenilirlik olasılık"),
            ("Bayes teoremi", "", "Bayes teoremi olasılık")]
    ytprefs.set_lang(lang)              # the week menu and the course top's week picker offer the same weeks
    assert set(qv.weeks_with_topics(FakeLib(), None, "c")["weeks"]) == {str(n) for n in found}


def test_an_english_line_whose_colon_is_only_in_the_turkish_field_splits_at_it():
    week = {"no": 5, "topic_en": "Combinational logic circuits Boolean algebra identities, Duals and complements.",
            "topic_tr": "Combinational logic circuits: Boolean algebra identities, Duals and complements"}
    assert [tp["title"] for tp in qv.syllabus_topics(week, "digital design", "")] == [
        "Boolean algebra identities", "Duals and complements"]
    # only when it is the same line: an exam week's longer one is not taken
    week = {"no": 8, "topic_en": "Midterm Exam", "topic_tr": "Midterm Exam: Chapters 1-5"}
    assert qv.syllabus_topics(week, "digital design", "") == []
    week = {"no": 9, "topic_en": "Sayı sistemleri", "topic_tr": "Sayı sistemleri: ikili sayılar"}    # Turkish: as is
    assert [tp["title"] for tp in qv.syllabus_topics(week, "", "")] == ["Sayı sistemleri"]


def test_a_click_takes_topics_from_each_week_in_turn_and_offers_the_rest(course):
    found = qv.candidates(FakeLib([SHEET]), None, "c")
    picked, more = qv.choose(found, [3, 7])
    assert [tp["title"] for tp in picked] == ["Independence", "Switched RL circuits", "Reliability"]
    assert [tp["title"] for tp in more] == ["Second-order RLC circuits", "Bayes"]
    # one of the rest picked ("Other topics of these weeks"): the others are still offered
    picked, more = qv.choose(found, [3, 7], only=["Bayes"])
    assert [tp["title"] for tp in picked] == ["Bayes"] and [tp["title"] for tp in more] == ["Second-order RLC circuits"]
    p = qv.plan(FakeLib([SHEET]), None, "c", [3, 7], only=["Second-order RLC circuits"])
    assert [x["title"] for x in p["topics"]] == ["Second-order RLC circuits"] and [x["title"] for x in p["more"]] == [
        "Bayes"]


def test_the_chat_s_topics_are_cleaned():
    got = qv.chat_topics(["Thevenin equivalent", "thevenin equivalent!", "", "$x^2$", "Norton equivalent",
                          "maximum power transfer", "superposition", "source transformation"], [4, 5])
    # the same topic twice once, an empty one and a formula left out, at most four
    assert [tp["title"] for tp in got] == ["Thevenin equivalent", "Norton equivalent", "maximum power transfer",
                                           "superposition"]
    assert all(tp["source"] == "chat" and tp["weeks"] == [4, 5] and tp["query"] == tp["title"] for tp in got)
    # a name that looks Turkish is searched as written too, whatever the language setting
    tr = qv.chat_topics(["Thevenin teoremi ve örnek soru"], [])[0]
    assert tr["query"] == tr["query_tr"] == "Thevenin teoremi ve örnek soru"
    assert all(qv.usable(tr, lang) for lang in ("en", "tr", "both"))
    assert qv._queries(tr, "both") == ["Thevenin teoremi ve örnek soru"]                # (once)


@pytest.mark.parametrize("lang, queries", [
    ("en", ["Bayes probability"]),
    ("tr", ["Bayes teoremi olasılık"]),
    ("both", ["Bayes probability", "Bayes teoremi olasılık"]),
])
def test_the_searches_follow_the_language_setting(lang, queries):
    tp = qv._topic("Bayes", "Bayes probability", "syllabus", [3], query_tr="Bayes teoremi olasılık")
    assert qv._queries(tp, lang) == queries
    plain = qv._topic("Switched RL circuits", "Switched RL circuits", "sheet", [7])
    assert qv._queries(plain, "tr") == ["Switched RL circuits konu anlatımı"]


# ------------------------------------------------------------------ the videos
FILLER = ("today we look at another example then keep going with the next one on the board so write down what "
          "you see here because later this part comes back when we solve harder problems together in class and "
          "remember that every step needs a reason you can explain to a friend before moving forward").split()


def info(vid, title, *, words="", minutes=8, views=200_000, likes=4_000, lang="en", kind="auto", channel="Teacher",
         cid="", at=120, cut=None):
    """A video whose captions say ``words`` at ``at`` seconds, and filler before and after (up to ``cut`` seconds)."""
    dur = minutes * 60
    cues = [Cue(float(s), float(s + 5), " ".join(FILLER[(s // 5 * 7 + k) % len(FILLER)] for k in range(12)))
            for s in range(0, int(cut or dur), 5)]
    if words:
        i = int(at // 5)
        cues[i] = Cue(float(at), float(at + 5), words)
    return VideoInfo(vid, title, channel=channel, channel_id=cid, duration_s=float(dur), url=videos.watch_url(vid),
                     view_count=views, like_count=likes, language=lang, cues=cues, caption_lang=lang, caption_kind=kind)


def hit(v: VideoInfo, query: str) -> VideoHit:
    return VideoHit(v.id, v.title, v.channel, v.duration_s, v.url, v.view_count, "", "", query, v.channel_id)


@pytest.fixture
def youtube(monkeypatch, course):
    """search_many / inspect_many as stand-ins: {query: [VideoInfo]} found, and what was asked."""
    yt = types.SimpleNamespace(results={}, searched=[], inspected=[], broken={})

    def search_many(queries, limit=8, **kw):
        yt.searched += list(queries)
        return {q: yt.results[q] if isinstance(yt.results.get(q), VideoError)
                else [hit(v, q) for v in yt.results.get(q, [])] for q in queries}

    def inspect_many(ids, **kw):
        yt.inspected += list(ids)
        every = {v.id: v for vs in yt.results.values() if isinstance(vs, list) for v in vs}
        return {i: yt.broken.get(i, every[i]) for i in ids}

    monkeypatch.setattr(videos, "search_many", search_many)
    monkeypatch.setattr(videos, "inspect_many", inspect_many)
    return yt


def test_two_cards_per_topic_in_the_language_with_usable_captions_opening_at_the_part(youtube):
    youtube.results["Switched RL circuits"] = [
        info("german00001", "Switched RL circuits erklärt", words="switched RL circuit", lang="de"),   # another language
        info("cutshort001", "Switched RL circuits", words="switched RL circuit", at=30, cut=60),   # captions stop
        info("goodlong001", "RL circuits lecture", words="the switched RL circuit and inductor-current continuity",
             minutes=30, at=600),
        info("goodshort01", "Switched RL circuits in 8 minutes", words="a switched RL circuit"),
        info("longnotopic", "Circuits marathon", minutes=120),                     # 2 hours, never names it
    ]
    youtube.results["Second-order RLC circuits"] = [
        info("goodshort01", "Switched RL circuits in 8 minutes", words="a switched RL circuit"),     # shown already
        info("rlc00000001", "Second order RLC circuits", words="second-order RLC circuit overdamped"),
        info("rlcfewviews", "Second order RLC circuits", words="second-order RLC circuit overdamped", views=40),
    ]
    youtube.results["First-order RL and RC natural response"] = []
    r = qv.find(FakeLib([SHEET]), None, "c", [7])["result"]
    switched, rlc = r["topics"]
    assert switched["title"] == "Switched RL circuits"
    assert {c["video"] for c in switched["cards"]} == {"goodlong001", "goodshort01"}
    long = next(c for c in switched["cards"] if c["video"] == "goodlong001")
    # a 30-minute video: opens a little before the part (18 Dec: 3 s before it started mid-sentence, without context)
    assert long["url"].endswith("&t=555s") and long["line_at"] == 600.0
    assert "switched RL circuit" in long["line"]
    short = next(c for c in switched["cards"] if c["video"] == "goodshort01")
    assert "&t=" not in short["url"] and short["line_url"].endswith("&t=119s")   # 8 minutes: from its start
    # a video is shown once; the near-unwatched one goes below the watched one
    assert [c["video"] for c in rlc["cards"]] == ["rlc00000001", "rlcfewviews"]
    assert rlc["cards"][0]["score"] - rlc["cards"][1]["score"] >= qv.LOW_VIEWS_PENALTY
    assert len(set(youtube.inspected)) <= qv.MAX_INSPECT and "longnotopic" not in {
        c["video"] for x in r["topics"] for c in x["cards"]}
    assert r["playlist"].endswith("video_ids=" + ",".join(c["video"] for x in r["topics"] for c in x["cards"]))


def test_a_long_lecture_needs_a_part_about_the_topic(youtube):
    tp = qv._topic("Switched RL circuits", "Switched RL circuits", "sheet", [7])
    talks = info("long0000001", "Circuits", words="switched RL circuit", minutes=90, at=1800)
    silent = info("long0000002", "Circuits", minutes=90)
    assert qv.judge(talks, tp, "en", ("en",))["url"].endswith("&t=1755s")          # (planpicks.VIDEO_LEAD_S before)
    assert qv.judge(silent, tp, "en", ("en",)) is None
    assert qv.judge(info("short000001", "Circuits", minutes=8), tp, "en", ("en",))["line"] == ""


def test_a_part_found_by_its_chapter_s_title_shows_the_chapter(youtube):
    tp = qv._topic("Switched RL circuits", "Switched RL circuits", "sheet", [7])
    v = info("chapter0001", "Circuits", minutes=20)                       # the captions never say the words
    v.chapters = [videos.Chapter(0.0, 300.0, "Intro"), videos.Chapter(300.0, 900.0, "Switched RL circuits")]
    card = qv.judge(v, tp, "en", ("en",))
    assert card["start"] == 300.0 and card["url"].endswith("&t=300s")             # (at the chapter's own start)
    assert card["chapter"] == "Switched RL circuits" and card["line_at"] == 300.0


def test_a_part_whose_opening_is_the_video_s_start_keeps_its_end(youtube, monkeypatch):
    """opening() can give 0.0 (the part's chapter is the video's first): the card's end became 0.0 with it, and the
    part's range (a long video's few minutes about the topic) was lost."""
    tp = qv._topic("Switched RL circuits", "Switched RL circuits", "sheet", [7])
    long = info("long0000003", "Circuits", words="switched RL circuit", minutes=90, at=40)
    monkeypatch.setattr(qv, "opening", lambda *a, **k: 0.0)
    card = qv.judge(long, tp, "en", ("en",))
    assert card["start"] == 0.0 and card["end"] > 40
    assert qv.judge(info("short000002", "Circuits", words="switched RL circuit", minutes=3), tp, "en",
                    ("en",))["end"] == 0.0                     # (a short video: watched whole, no part)


def test_a_blocked_channel_never_gets_a_card(youtube):
    bad = "UC" + "b" * 22
    ytprefs.set_channel({"id": bad, "name": "Clickbait Tutors"}, "block")
    youtube.results["Switched RL circuits"] = [info("blocked0001", "Switched RL circuits", words="switched RL circuit",
                                                    channel="Clickbait Tutors", cid=bad),
                                               info("fine0000001", "Switched RL circuits", words="switched RL circuit")]
    r = qv.find(FakeLib([SHEET]), None, "c", [7], only=["Switched RL circuits"])["result"]
    assert [c["video"] for c in r["topics"][0]["cards"]] == ["fine0000001"]


def test_inspection_goes_further_only_for_a_topic_still_short_of_cards(youtube):
    youtube.results["Switched RL circuits"] = [info(f"german{i:05d}", "Switched RL circuits", words="switched RL circuit",
                                                    lang="de") for i in range(3)] + [
        info("english0001", "Switched RL circuits", words="switched RL circuit")]
    youtube.results["Second-order RLC circuits"] = [info(f"rlc{i:08d}", "Second-order RLC circuits",
                                                         words="second-order RLC circuit") for i in range(4)]
    qv.find(FakeLib([SHEET]), None, "c", [7])
    # 2 each at first, then only the first topic (no usable card yet) goes on, up to TOPIC_LOOK
    assert youtube.inspected[:4] == ["german00000", "german00001", "rlc00000000", "rlc00000001"]
    assert youtube.inspected[4:] == ["german00002", "english0001"]


def test_a_click_is_kept_for_7_days_and_a_new_topic_list_searches_again(youtube, monkeypatch):
    youtube.results["Switched RL circuits"] = [info("fine0000001", "Switched RL circuits", words="switched RL circuit")]
    first = qv.find(FakeLib([SHEET]), None, "c", [7], only=["Switched RL circuits"])
    asked = len(youtube.searched)
    again = qv.find(FakeLib([SHEET]), None, "c", [7], only=["Switched RL circuits"])
    assert len(youtube.searched) == asked and again["result"]["topics"] == first["result"]["topics"]
    assert qv.plan(FakeLib([SHEET]), None, "c", [7], only=["Switched RL circuits"])["result"] is not None
    ytprefs.set_lang("both")                         # another language: another search
    qv.find(FakeLib([SHEET]), None, "c", [7], only=["Switched RL circuits"])
    assert youtube.searched[asked:] == ["Switched RL circuits", "Switched RL circuits konu anlatımı"]


def test_youtube_refusing_every_search_is_said_and_nothing_is_kept(youtube):
    for q in ("Switched RL circuits", "Second-order RLC circuits"):
        youtube.results[q] = VideoError("YouTube asked to confirm you're not a bot. Try again later.", "bot")
    with pytest.raises(VideoError, match="not a bot"):
        qv.find(FakeLib([SHEET]), None, "c", [7])
    assert not (videos._cache_dir() / "quick").exists()


def test_a_search_that_didn_t_answer_is_said_and_the_click_is_not_kept(youtube):
    youtube.results["Switched RL circuits"] = VideoError("Couldn't reach YouTube.", "network")
    youtube.results["Second-order RLC circuits"] = [info("rlc00000001", "Second order RLC circuits",
                                                         words="second-order RLC circuit")]
    r = qv.find(FakeLib([SHEET]), None, "c", [7])["result"]
    assert r["topics"][0]["error"] == "Couldn't reach YouTube." and r["topics"][1]["cards"]
    assert not r["complete"] and qv.plan(FakeLib([SHEET]), None, "c", [7])["result"] is None
    # a video that is private stays so: the click is kept even so
    youtube.results["Switched RL circuits"] = [info("private0001", "Switched RL circuits", words="switched RL circuit"),
                                               info("fine0000001", "Switched RL circuits", words="switched RL circuit")]
    youtube.broken["private0001"] = VideoError("This video is private.", "private")
    r = qv.find(FakeLib([SHEET]), None, "c", [7])["result"]
    assert r["complete"] and [c["video"] for c in r["topics"][0]["cards"]] == ["fine0000001"]
    assert qv.plan(FakeLib([SHEET]), None, "c", [7])["result"] is not None


def test_a_topic_whose_search_came_back_empty_is_asked_again(youtube):
    # videos.py doesn't keep an empty results page (it may be a hiccup): the click isn't kept either
    youtube.results["Switched RL circuits"] = []
    youtube.results["Second-order RLC circuits"] = [info("rlc00000001", "Second order RLC circuits",
                                                         words="second-order RLC circuit")]
    r = qv.find(FakeLib([SHEET]), None, "c", [7])["result"]
    assert r["topics"][0]["cards"] == [] and r["topics"][1]["cards"]
    assert not r["complete"] and qv.plan(FakeLib([SHEET]), None, "c", [7])["result"] is None
    # every topic with its cards: kept, though one of its searches (the Turkish one here) found nothing
    ytprefs.set_lang("both")
    youtube.results["Switched RL circuits"] = [info("fine0000001", "Switched RL circuits", words="switched RL circuit")]
    r = qv.find(FakeLib([SHEET]), None, "c", [7])["result"]
    assert "Switched RL circuits konu anlatımı" in youtube.searched and all(x["cards"] for x in r["topics"])
    assert r["complete"] and qv.plan(FakeLib([SHEET]), None, "c", [7])["result"] is not None


BOT = "YouTube asked to confirm you're not a bot. Try again later."


def test_after_a_bot_check_youtube_is_not_asked_again_in_the_click(youtube, monkeypatch):
    youtube.results["Switched RL circuits"] = VideoError(BOT, "bot")
    youtube.results["Second-order RLC circuits"] = [info(f"rlc{i:08d}", "Second-order RLC circuits",
                                                         words="second-order RLC circuit") for i in range(4)]
    seen = youtube.results["Second-order RLC circuits"][2]            # inspected before: kept by videos.py
    monkeypatch.setattr(videos, "_cached_info", lambda vid, langs: seen if vid == seen.id else None)
    r = qv.find(FakeLib([SHEET]), None, "c", [7])["result"]
    assert youtube.inspected == [seen.id]
    assert [c["video"] for c in r["topics"][1]["cards"]] == [seen.id]
    assert r["blocked"] == BOT and not r["complete"]


def test_after_a_bot_check_in_an_inspection_there_is_no_second_look(youtube):
    youtube.results["Switched RL circuits"] = [info(f"german{i:05d}", "Switched RL circuits", words="switched RL circuit",
                                                    lang="de") for i in range(3)] + [
        info("english0001", "Switched RL circuits", words="switched RL circuit")]
    youtube.results["Second-order RLC circuits"] = [info(f"rlc{i:08d}", "Second-order RLC circuits",
                                                         words="second-order RLC circuit") for i in range(4)]
    youtube.broken["rlc00000001"] = VideoError(BOT, "bot")
    r = qv.find(FakeLib([SHEET]), None, "c", [7])["result"]
    # (without the bot check: german00002 and english0001 next, see the test above)
    assert youtube.inspected == ["german00000", "german00001", "rlc00000000", "rlc00000001"]
    assert r["blocked"] == BOT and not r["complete"]


def test_the_same_click_made_while_it_runs_gets_its_outcome(youtube, monkeypatch):
    stub, gate, entered, waiting = videos.search_many, threading.Event(), threading.Event(), threading.Event()

    def slow(queries, limit=8, **kw):
        entered.set()
        gate.wait(10)
        return stub(queries, limit, **kw)

    class Watched(threading.Event):
        def wait(self, timeout=None):
            waiting.set()
            return super().wait(timeout)

    class Click(qv._Click):
        def __init__(self):
            super().__init__()
            self.done = Watched()

    monkeypatch.setattr(videos, "search_many", slow)
    monkeypatch.setattr(qv, "_Click", Click)

    def two_clicks():
        out, asked = [], len(youtube.searched)
        gate.clear(), entered.clear(), waiting.clear()

        def click():
            try:
                out.append(qv.find(FakeLib([SHEET]), None, "c", [7]))
            except VideoError as exc:
                out.append(exc)

        first, second = threading.Thread(target=click), threading.Thread(target=click)
        first.start()
        assert entered.wait(10)
        second.start()
        assert waiting.wait(10)                        # the second is waiting for the first
        gate.set()
        first.join(10), second.join(10)
        return out, youtube.searched[asked:]

    # YouTube refused every search: the second click says so too, without asking again
    for q in ("Switched RL circuits", "Second-order RLC circuits"):
        youtube.results[q] = VideoError(BOT, "bot")
    out, searched = two_clicks()
    assert [str(x) for x in out] == [BOT, BOT] and all(isinstance(x, VideoError) for x in out)
    assert searched == ["Switched RL circuits", "Second-order RLC circuits"]               # one click's searches
    # a result that isn't kept (a search didn't answer): the second click gets it too
    youtube.results["Switched RL circuits"] = VideoError("Couldn't reach YouTube.", "network")
    youtube.results["Second-order RLC circuits"] = [info("rlc00000001", "Second order RLC circuits",
                                                         words="second-order RLC circuit")]
    out, searched = two_clicks()
    assert searched == ["Switched RL circuits", "Second-order RLC circuits"]
    assert [[c["video"] for c in x["result"]["topics"][1]["cards"]] for x in out] == [["rlc00000001"]] * 2
    assert not qv._running


def test_play_all_leaves_out_a_channel_blocked_since(youtube):
    bad = "UC" + "b" * 22
    youtube.results["Switched RL circuits"] = [info("fine0000001", "Switched RL circuits", words="switched RL circuit"),
                                               info("later000001", "Switched RL circuits", words="switched RL circuit",
                                                    channel="Clickbait Tutors", cid=bad)]
    r = qv.find(FakeLib([SHEET]), None, "c", [7], only=["Switched RL circuits"])["result"]
    assert sorted(r["playlist"].split("=")[1].split(",")) == ["fine0000001", "later000001"]
    ytprefs.set_channel({"id": bad, "name": "Clickbait Tutors"}, "block")
    kept = qv.plan(FakeLib([SHEET]), None, "c", [7], only=["Switched RL circuits"])["result"]
    assert [c["video"] for c in kept["topics"][0]["cards"]] == ["fine0000001"]
    assert kept["playlist"] == ""                    # one video left: nothing to play one after another


def test_a_week_with_nothing_to_search_has_no_topics(youtube):
    p = qv.find(FakeLib(), None, "c", [8])
    assert p["topics"] == [] and p["result"] is None and youtube.searched == []
    assert qv.weeks_with_topics(FakeLib([SHEET]), None, "c")["weeks"] == {"3": 3, "6": 2, "7": 2}


def test_chat_topics_are_searched_as_they_are(youtube):
    youtube.results["Thevenin equivalent circuit"] = [info("thev0000001", "Thevenin equivalent circuit",
                                                           words="the thevenin equivalent circuit")]
    p = qv.find(FakeLib([SHEET]), None, "c", [4], chat=["Thevenin equivalent circuit"])
    assert youtube.searched == ["Thevenin equivalent circuit"] and p["chat"]
    assert [x["source"] for x in p["result"]["topics"]] == ["chat"]


def test_chat_topics_that_look_turkish_are_searched_as_written(youtube):
    # English videos wanted: "Schrödinger equation" (an "ö") and a Turkish name are still the chat's topics
    p = qv.find(FakeLib([SHEET]), None, "c", [3], chat=["Schrödinger equation", "Bağımsızlık"])
    assert p["chat"] and [(x["title"], x["source"]) for x in p["topics"]] == [("Schrödinger equation", "chat"),
                                                                             ("Bağımsızlık", "chat")]
    assert youtube.searched == ["Schrödinger equation", "Bağımsızlık"]


def test_best_line_is_the_caption_line_that_names_the_terms_most():
    v = info("line0000001", "Bayes", words="by Bayes theorem the posterior is", at=60)
    line = videos.best_line(v, ["Bayes theorem", "posterior"])
    assert line["start"] == 60.0 and line["text"].startswith("by Bayes theorem the posterior is ")   # (and the next line)
    assert line["text"].endswith(v.cues[13].text)
    assert videos.best_line(v, ["eigenvalue"]) is None
    assert videos.best_line(v, ["Bayes"], 100, 200) is None
    # a phrase split over two lines is found as windows() finds it, and both lines are shown
    v.cues[30], v.cues[31] = Cue(150.0, 155.0, "and now the characteristic"), Cue(155.0, 160.0, "equation of the matrix")
    line = videos.best_line(v, ["characteristic equation"], 100, 200, limit=50)   # (a long line alone gets no next one)
    assert line == {"start": 150.0, "text": "and now the characteristic equation of the matrix"}
    assert videos.windows(v, ["characteristic equation"])[0]["start"] == 150.0


def test_the_chat_is_told_to_put_topics_in_its_video_button():
    text = chat.system_prompt(1, "full", False)
    assert '"topics": [' in text and "short name in English as one would search YouTube for it" in text
