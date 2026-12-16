"""The chat without a set-up (chatauto.py): what a new chat reads first, picked on this PC from the question and the
page it came from; the line that says it; "Add week 7"; the starters; and the chats made the old way still open."""

import datetime as dt
import types

import pytest

from studia import appconfig, chat, chatauto, chatfiles, store
from studia.chat import ChatService
from studia.config import Settings
from studia.domain import Course, Recording, Segment, Transcript
from studia.library import Library
from studia.services import Services

TODAY = dt.date(2026, 12, 13)                 # a Sunday: week 12 of a term that starts on Mon 21 Sep
START = dt.date(2026, 9, 21)


def _key(d):
    return f"c|{d.isoformat()}|lecture"


def made_up_course():
    """A course of 14 weeks, a lecture on Tuesday and Thursday up to week 12 (Thursday of week 12 not transcribed
    yet), slide files per week, three quizzes, a midterm and a final."""
    c = object.__new__(chatauto.Course)
    c.lib, c.course_id, c.today = None, "c", TODAY
    c.weeks, c.done, c.week_days, c.day_week, c.missing = [], [], {}, {}, {}
    for n in range(1, 15):
        s = START + dt.timedelta(days=7 * (n - 1))
        c.weeks.append({"no": n, "start": s.isoformat(), "end": (s + dt.timedelta(days=6)).isoformat(),
                        "topic_en": f"Topic {n}", "topic_tr": f"Konu {n}", "exam": False, "days": []})
        if n > 12:
            continue
        for k in (_key(s + dt.timedelta(days=1)), _key(s + dt.timedelta(days=3))):
            if n == 12 and k.endswith("12-10|lecture"):
                c.missing[12] = 1
                continue
            c.done.append(k)
            c.week_days.setdefault(n, []).append(k)
            c.day_week[k] = n

    def exam(kind, no, name, week, weeks, origin, ahead, date=""):
        return {"kind": kind, "no": no, "name": name, "week": week, "key": f"{kind}:{no}", "weeks": weeks,
                "weeks_from": origin, "ahead": ahead, "on": {"date": date}, "files": []}
    c.exams = [exam("quiz", 1, "Quiz 1", 4, [1, 2, 3, 4], "announced", False),
               exam("quiz", 2, "Quiz 2", 8, [5, 6, 7], "announced", False),
               exam("midterm", 1, "Midterm", 9, list(range(1, 9)), "guessed", False),
               exam("quiz", 3, "Quiz 3", 13, [3, 9, 10], "chat", True, "2026-12-18"),
               exam("final", 0, "Final", 16, list(range(1, 15)), "guessed", True)]
    c.d = {"id": "c", "weeks": c.weeks, "alerts": {"plan": []}, "assessments": c.exams}
    c._files = [{"id": f"s{n}", "label": f"Week {n}", "weeks": [n]} for n in range(1, 13)]
    return c


# (question, the weeks read first) in both languages, as students ask them. Agreed pass mark: 27 of 30.
QUESTIONS = [
    ("Get me ready for Quiz 3", [3, 9, 10]),
    ("What will be on the final?", list(range(1, 15))),
    ("Explain week 7 again", [7]),
    ("Summarise weeks 3-5", [3, 4, 5]),
    ("What did we do in weeks 8 and 9?", [8, 9]),
    ("What was covered in the 6th week?", [6]),
    ("Explain the last lecture", [12]),
    ("What did he say on 13 October?", [4]),
    ("What did I miss this week?", [12]),
    ("Recap last week's lectures", [11]),
    ("Help me with the next quiz", [3, 9, 10]),
    ("What topics are in Quiz 2?", [5, 6, 7]),
    ("Make practice questions for the midterm", list(range(1, 9))),
    ("What did the lecturer say in the lecture on Nov 3?", [7]),
    ("Go over the last 2 weeks", [11, 12]),
    ("Explain conditional probability", []),
    ("Quiz 3'e beni hazırla", [3, 9, 10]),
    ("7. haftada ne anlattı?", [7]),
    ("3, 9 ve 10. haftaların özetini çıkar", [3, 9, 10]),
    ("hafta 5 konuları neler", [5]),
    ("Son derste ne işledik?", [12]),
    ("Bu hafta ne kaçırdım?", [12]),
    ("Geçen haftaki dersleri özetle", [11]),
    ("Ara sınavda hangi konular çıkar?", list(range(1, 9))),
    ("Finale nasıl çalışayım?", list(range(1, 15))),
    ("13 Ekim'deki derste ne dedi?", [4]),
    ("8-10. haftalar arasındaki konuları anlat", [8, 9, 10]),
    ("Sıradaki sınav için ne çalışmalıyım?", [3, 9, 10]),
    ("2. quiz hangi konuları kapsıyor?", [5, 6, 7]),
    ("Bayes teoremini basitçe anlat", []),
    ("17.11 tarihli derste ne anlattı?", [9]),
    ("2 hafta sonra sınav var, nereden başlayayım?", []),
    # textbook numbers are no dates, a count after "this week" is no week
    ("Solve problem 2.11", []),
    ("Örnek 4.10'u açıkla", []),
    ("How do I do exercise 3.12?", []),
    ("Soru 1.12 çok zor", []),
    ("Section 2.10 eq 3.11", []),
    ("Problems 2.11 and 3.12 please", []),
    ("2.11 numaralı soruyu çöz", []),
    ("Problem 2 may be wrong", []),
    ("What is 2.11 times 3?", []),
    ("Give me this week 3 key ideas", [12]),
    # a bare number next to a date word is one, with or without a lecture that day
    ("What was covered on 2.11?", [7]),
    ("17.11'de ne anlattı?", [9]),
]


def test_the_chooser_picks_the_weeks_a_question_means():
    c = made_up_course()
    wrong = []
    for q, want in QUESTIONS:
        got = chatauto.pick(c, q)["weeks"]
        if got != want:
            wrong.append(f"{q!r}: {got} (expected {want})")
    passed = len(QUESTIONS) - len(wrong)
    assert passed >= 27 * len(QUESTIONS) / 30, f"{passed} of {len(QUESTIONS)}:\n" + "\n".join(wrong)
    assert not wrong, "\n".join(wrong)          # (all of them pass today: a new miss is a regression)


def test_the_weeks_asked_about_go_first_with_their_slides_and_what_is_missing():
    c = made_up_course()
    p = chatauto.pick(c, "Get me ready for Quiz 3")
    assert p["how"] == "exam" and p["exam"]["name"] == "Quiz 3" and p["exam"]["weeks_from"] == "chat"
    assert [c.day_week[k] for k in p["days"]] == [3, 3, 9, 9, 10, 10] and p["files"] == ["s3", "s9", "s10"]
    p = chatauto.pick(c, "what did we do this week")
    assert p["weeks"] == [12] and p["missing"] == 1 and p["days"] == [_key(dt.date(2026, 12, 8))]
    assert chatauto.pick(c, "")["how"] == "course" and chatauto.pick(c, "")["days"] == []


def test_the_page_the_student_came_from_counts_when_the_question_names_nothing():
    c = made_up_course()
    assert chatauto.pick(c, "", {"kind": "week", "week": 5})["weeks"] == [5]
    assert chatauto.pick(c, "summarise", {"kind": "exam", "key": "quiz:2"})["weeks"] == [5, 6, 7]
    day = _key(dt.date(2026, 10, 15))
    p = chatauto.pick(c, "what was this about?", {"kind": "day", "day_key": day})
    assert p["how"] == "page" and p["days"] == [day]
    # an exam page whose exam it doesn't know (a syllabus week's): that page's own lectures
    p = chatauto.pick(c, "", {"kind": "exam", "key": "syllabus:Exam:14", "days": [day]})
    assert p["how"] == "page" and p["days"] == [day]
    # the question wins over the page
    assert chatauto.pick(c, "and week 9?", {"kind": "week", "week": 5})["weeks"] == [9]


def test_numbers_that_are_no_weeks_are_left_alone():
    assert chatauto.weeks_in("EEE 215 week 5") == [5]
    assert chatauto.weeks_in("in 2 weeks") == [] and chatauto.weeks_in("2 hafta sonra") == []
    assert chatauto.weeks_in("yedinci hafta") == [7] and chatauto.weeks_in("the seventh week") == [7]
    assert chatauto.weeks_in("weeks 3 to 5") == [3, 4, 5] and chatauto.weeks_in("7.hafta") == [7]
    assert chatauto.dates_in("P = 0.5 and 1.5 hours", TODAY) == []


def test_a_later_question_offers_the_week_the_chat_does_not_have_whole():
    c = made_up_course()
    whole = c.days_of([3, 9, 10])
    assert chatauto.offer(c, "and what about week 7?", whole) == {"weeks": [7], "days": c.days_of([7])}
    assert chatauto.offer(c, "explain week 9 again", whole) is None
    assert chatauto.offer(c, "and week 13?", whole) is None           # nothing transcribed in it
    assert chatauto.offer(c, "Quiz 2 de var mı?", whole)["weeks"] == [5, 6, 7]


def test_starters_come_from_the_student_s_data():
    c = made_up_course()
    s = chatauto.starters(c)
    # (rs-chat: in the student's words, a video plan asked for in words among them, so the chat is seen to make things)
    assert [x["kind"] for x in s] == ["exam", "make", "topic", "stressed"]
    assert s[0]["text"] == "What's in Quiz 3?" and s[0]["weeks"] == [3, 9, 10] and s[0]["date"] == "2026-12-18"
    assert s[1]["text"] == "Make videos for Quiz 3" and s[1]["make"] == "videos"
    assert s[2]["text"] == "Explain topic 12 simply"
    c.exams = [dict(e, ahead=False) for e in c.exams]                    # no quiz or exam ahead: this week instead
    assert [x["kind"] for x in chatauto.starters(c)] == ["topic", "stressed", "week"]


def test_starters_asked_from_a_lecture_are_about_that_lecture():
    """Walkthrough 8: Ask from a lecture showed the course's starters. They name the lecture's day, so each one also
    puts that lecture first by itself, and the next exam is there only when it covers the lecture's week."""
    c = made_up_course()
    day = _key(dt.date(2026, 11, 19))                                    # Thursday of week 9: in Quiz 3
    s = chatauto.starters(c, {"kind": "day", "day_key": day})
    assert [x["kind"] for x in s] == ["last", "stressed", "topic", "exam"]
    assert s[0]["text"] == "Sum up the lecture of 19 November" and s[0]["date"] == "2026-11-19"
    assert s[1]["text"] == "What did my lecturer stress on 19 November?"
    assert s[2]["text"] == "Explain topic 9 simply" and s[2]["lecture"] is True
    assert s[3]["text"] == "What from 19 November matters for Quiz 3?" and s[3]["weeks"] == [3, 9, 10]
    here = {"kind": "day", "day_key": day}
    for x in s:                                                          # every one of them puts that lecture first
        p = chatauto.pick(c, x["text"], here)
        assert p["days"][0] == day and p["day"] == day, x["text"]
    for x in s[:2]:                                                      # (their words alone do too)
        assert chatauto.pick(c, x["text"])["days"] == [day]
    p = chatauto.pick(c, "", {"kind": "day", "day_key": day})
    assert p["day"] == day and chatauto.pick(c, "", {"kind": "week", "week": 9})["day"] == ""
    assert chatauto.starters(c, {"kind": "day", "day_key": "c|2026-01-01|lecture"})[0]["kind"] == "exam"   # unknown: the course's
    c.exams = [dict(e, ahead=False) for e in c.exams]                    # no exam ahead covers it: practice instead
    s = chatauto.starters(c, {"kind": "day", "day_key": day})
    assert s[-1] == {"kind": "practice", "text": "Give me 3 practice questions on 19 November",
                     "send": "/quiz 3 the lecture of 19 November"}
    for words in (s[-1]["text"], s[-1]["send"]):
        p = chatauto.pick(c, words, here)
        assert p["days"] == [day] and p["day"] == day and p["exam"] is None, words


@pytest.mark.parametrize("lang", ["en", "tr"])
def test_a_lecture_and_an_exam_together_read_that_lecture_first(lang):
    """Review: "What from 19 November matters for Quiz 3?" was read as Quiz 3 alone, 6 October first."""
    from studia import i18n
    c = made_up_course()
    c._files.insert(0, {"id": "s0", "label": "Week 3 too", "weeks": [3]})
    day, other = _key(dt.date(2026, 11, 19)), _key(dt.date(2026, 10, 22))
    here = {"kind": "day", "day_key": day}
    i18n.set_language(lang)
    try:
        s = chatauto.starters(c, here)
        assert s[-1]["kind"] == "exam"
        for came in (None, here):
            p = chatauto.pick(c, s[-1]["text"], came)
            assert p["how"] == "exam" and p["exam"]["name"] == "Quiz 3" and p["day"] == day and p["weeks"] == [3, 9, 10]
            assert p["days"][0] == day and sorted(p["days"]) == sorted(c.days_of([3, 9, 10])) and p["files"][0] == "s9"
        for x in s:
            assert chatauto.pick(c, x["text"], here)["day"] == day, x["text"]
        c.exams = [dict(e, ahead=False) for e in c.exams]
        last = chatauto.starters(c, here)[-1]
        assert last["send"].startswith("/quiz 3 ") and chatauto.pick(c, last["send"])["day"] == day
    finally:
        i18n.set_language("en")
    # the exam asked about on a lecture's page; another day named there; the exam's own date, which is no lecture
    assert chatauto.pick(c, "Get me ready for Quiz 3", here)["days"][0] == day
    assert chatauto.pick(c, "What from 22 October matters for Quiz 3?", here)["day"] == other
    for e in c.exams + c.d["assessments"]:                              # (the list the chooser matches names in)
        if e["name"] == "Quiz 3":
            e["on"] = {"date": "2026-11-19"}
    p = chatauto.pick(c, "Get me ready for Quiz 3 on 19 November")
    assert p["day"] == "" and p["days"] == c.days_of([3, 9, 10])


def test_a_quiz_command_s_number_is_no_quiz_of_the_course():
    """ "/quiz 3 …" asks for 3 questions: it doesn't read Quiz 3's weeks, nor offer to add them."""
    c = made_up_course()
    assert chatauto.pick(c, "/quiz 3")["how"] == "course" and chatauto.pick(c, "/quiz 3 week 7")["weeks"] == [7]
    assert chatauto.offer(c, "/quiz 3", []) is None and chatauto.offer(c, "/quiz 3 week 7", [])["weeks"] == [7]


def test_the_page_s_own_lecture_wins_over_a_lab_the_same_day():
    c = made_up_course()
    day = _key(dt.date(2026, 11, 19))
    lab = day.replace("|lecture", "|lab")
    c.done.append(lab)
    c.day_week[lab] = 9
    p = chatauto.pick(c, "Sum up the lecture of 19 November", {"kind": "day", "day_key": day})
    assert p["days"] == [day] and p["day"] == day
    assert chatauto.pick(c, "Sum up the lecture of 19 November")["day"] == ""


# ------------------------------------------------------------------ the service, with a real library
def _res(rid, title, ext="pdf"):
    return types.SimpleNamespace(id=rid, title=title, file_name=f"{title}.{ext}", kind="resource", ext=ext,
                                 url=f"https://l/{rid}", download_url=f"https://l/{rid}?dl")


def _unit(uid, pos, title, start, resources):
    s = dt.date.fromisoformat(start)
    return types.SimpleNamespace(id=uid, position=pos, title=title, start=s, end=s + dt.timedelta(days=6),
                                 readings="", resources=resources)


@pytest.fixture
def env(tmp_path):
    appconfig.update({"ai_provider": "claude"})
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="t", code="MATH 240", name="Probability")])
    first = dt.date(2026, 9, 23)
    units = [_unit(f"u{n}", n, f"Topic {n}", (first + dt.timedelta(days=7 * (n - 1))).isoformat(),
                   [_res(f"w{n}", f"Week0{n}_Student")]) for n in range(1, 6)]
    lib.merge_units("c", units, first_sync=True)
    for n in range(1, 6):
        f = tmp_path / f"w{n}.pdf"
        f.write_bytes(b"%PDF-1.4")
        lib.set_material_file(f"w{n}", str(f), 8, "u")
        lib.set_material_text(f"w{n}", [f"slides of week {n}"])
    recs = [Recording(delivery_id=f"r{n}", course_id="c", folder_id="f", folder_path="", name="n",
                      start=dt.datetime.combine(first + dt.timedelta(days=7 * (n - 1)), dt.time(8, 30)),
                      duration_s=2400, viewer_url=f"https://v/r{n}") for n in range(1, 6)]
    lib.merge_recordings("c", recs, first_sync=True)
    for r in recs:
        tr = Transcript(delivery_id=r.delivery_id, segments=[Segment(0, 5, f"Lecture {r.delivery_id} text.", "en", 0.9)],
                        duration_s=2400, speech_s=5, language_seconds={"en": 5}, model="m", device="cpu",
                        engine_version="t", created_at="2026-10-20T10:00:00")
        lib.save_transcript(tr, store.save_transcript(tr))
        lib.set_status(r.delivery_id, "done")
    ns = types.SimpleNamespace(lib=lib, emit=lambda e: None, output_root=tmp_path / "out", settings=Settings())
    ns.day = types.MethodType(Services.day, ns)
    svc = ChatService(ns)
    yield types.SimpleNamespace(svc=svc, lib=lib, days=[r.day_key for r in recs])
    svc.shutdown()


def test_a_new_chat_reads_the_whole_course_with_the_asked_week_first(env):
    pre = env.svc.auto_preview("c", "Explain week 3")
    assert pre["scope"]["days"] == env.days and pre["scope"]["focus"] == "course"
    assert pre["scope"]["send"]["first_days"] == [env.days[2]] and pre["scope"]["send"]["first_files"] == ["w3"]
    line = pre["reading"]
    assert line["how"] == "weeks" and line["weeks"] == [3] and line["course"] is True
    assert (line["lectures"], line["whole"], line["files"]) == (5, 5, 5)
    chat = env.svc.create_auto("c", "Explain week 3", model="sonnet")
    assert chat["reading"] == line                      # the line before it was made is the line after
    ctx = env.svc.context("c", env.days, "course", False, chat["send"], chat["id"], "sonnet", None)
    assert ctx["n_days"] == line["lectures"] and len(ctx["files"]["files"]) == line["files"]
    assert "slides of week 3" in ctx["system"] and "Lecture r3 text." in ctx["system"]
    assert chat["scope_label"] == "week 3"
    assert line["lecture"] == ""
    # "What this chat sees" counts the lectures the line counts, also when Change left some out
    from studia import chatinputs
    kept = env.svc.auto_preview("c", "", None, "sonnet", "", {"days": env.days[:3]})
    seen = chatinputs.inputs(env.svc, {"course_id": "c", "days": kept["scope"]["days"], "focus": kept["scope"]["focus"],
                                       "send": kept["scope"]["send"], "model": "sonnet"})
    assert len(seen["days"]) == kept["reading"]["lectures"] == 3
    # asked from a lecture: the line names that lecture
    lec = env.svc.auto_preview("c", "", {"kind": "day", "day_key": env.days[1]})["reading"]
    assert lec["how"] == "page" and lec["lecture"] == env.days[1].split("|")[1]


def test_the_asked_lectures_go_whole_before_the_latest_ones():
    loaded = [(n, f"d{n}", None, [], {}, {}, "x" * 4000) for n in range(1, 6)]
    small = {f"d{n}": 10 for n in range(1, 6)}
    ChatService_forms = ChatService._lecture_forms

    def forms(first):
        import studia.chat as cm
        real = cm.lecture_pieces, cm.chatread.notes_cost
        cm.lecture_pieces = lambda *a, **k: [a[5]]
        cm.chatread.notes_cost = lambda pieces, per: small.get(pieces[0], 0) if pieces else 0
        try:
            return ChatService_forms(loaded, "course", 2000, True, 4.0, first=first)
        finally:
            cm.lecture_pieces, cm.chatread.notes_cost = real
    assert [k for k, v in forms(()).items() if v == "full"] == ["d5"]
    assert [k for k, v in forms(["d2"]).items() if v == "full"] == ["d2"]


def test_change_keeps_what_goes_first_and_add_week_puts_it_first(env):
    chat = env.svc.create_auto("c", "Explain week 3")
    src = env.svc.sources({"chat_id": chat["id"]})
    assert [d["on"] for d in src["days"]] == [True] * 5 and [d["first"] for d in src["days"]] == [False, False, True, False, False]
    assert [f["id"] for f in src["files"] if f["on"]] == ["w1", "w2", "w3", "w4", "w5"]
    v = env.svc.set_sources(chat["id"], {"days": env.days[1:4], "files": ["w3"], "highlights": False})
    assert v["reading"]["lectures"] == 3 and v["reading"]["files"] == 1 and v["reading"]["course"] is False
    assert v["send"]["first_days"] == [env.days[2]] and v["reading"]["changed"] is True
    v = env.svc.add_weeks(chat["id"], [5])
    assert v["days"][-1]["key"] == env.days[4] and v["send"]["first_days"][0] == env.days[4]
    assert v["send"]["files"] == ["w3", "w5"] and v["reading"]["added"] == [5]
    with pytest.raises(RuntimeError):
        env.svc.add_weeks(chat["id"], [9])


def test_a_later_question_carries_its_offer(env, monkeypatch):
    chat = env.svc.create_auto("c", "Explain week 3")
    monkeypatch.setattr(env.svc, "_scope_ctx", lambda *a, **k: {"full_days": [env.days[2]]})
    monkeypatch.setattr(env.svc, "_answer", lambda *a, **k: None)
    assert "offer" not in env.svc.send(chat["id"], "And week 4?")          # the first question: it reads it all
    with env.svc._lock:
        env.svc._running.clear()
    r = env.svc.send(chat["id"], "And week 4?")
    assert r["offer"] == {"weeks": [4], "days": [env.days[3]]}
    asked = [m for m in env.lib.chat_messages(chat["id"]) if m["role"] == "user"]
    assert asked[-1]["usage"]["offer"]["weeks"] == [4]


def test_a_chat_made_the_old_way_opens_with_what_it_had(env):
    old = env.svc.create("c", [env.days[0], env.days[1]], focus="full")
    v = env.svc.view(old["id"])
    assert [d["key"] for d in v["days"]] == env.days[:2] and v["focus"] == "full"
    assert v["reading"]["auto"] is False and v["reading"]["lectures"] == 2 and v["reading"]["course"] is False
    assert v["scope_label"] != "Whole course"
    # Change and Add week keep it the chat it was: its lectures whole, its label
    v = env.svc.set_sources(old["id"], {"days": env.days[:3], "files": []})
    assert v["focus"] == "full" and v["reading"]["lectures"] == 3 and v["scope_label"] != "Whole course"
    v = env.svc.add_weeks(old["id"], [5])
    assert v["focus"] == "full" and v["reading"]["lectures"] == 4 and v["scope_label"] != "Whole course"
    hl = env.svc.create("c", [env.days[0]], focus="highlights")
    assert env.svc.set_sources(hl["id"], {"days": env.days[:2], "files": [], "highlights": False})["focus"] == "full"


def test_a_new_chat_that_is_too_much_is_not_made(env, monkeypatch):
    real = env.svc._scope_ctx

    def huge(*a, **k):
        return {**real(*a, **k), "tokens": 10 ** 7}
    monkeypatch.setattr(env.svc, "_scope_ctx", huge)
    before = len(env.lib.chats())
    with pytest.raises(RuntimeError, match="too much for one chat"):
        env.svc.create_auto("c", "Explain week 3", change={"highlights": True})
    assert len(env.lib.chats()) == before


def test_this_week_with_nothing_transcribed_reads_last_week_and_says_what_is_missing():
    c = made_up_course()
    for k in c.week_days.pop(12):
        c.done.remove(k)
        del c.day_week[k]
    c.missing[12] = 2
    p = chatauto.pick(c, "What did I miss this week?")
    assert p["weeks"] == [11] and p["missing"] == 2                  # (this week's 2 lectures, not transcribed yet)
    p = chatauto.pick(c, "Recap last week's lectures")
    assert p["weeks"] == [11] and p["missing"] == 0


def test_previews_for_other_weeks_reuse_one_build(env, monkeypatch):
    built, warm = [], []
    real = env.svc._build
    monkeypatch.setattr(env.svc, "_build", lambda *a, **k: built.append(dict(a[4] or {})) or real(*a, **k))
    monkeypatch.setattr(env.svc, "_warm", lambda *a: warm.append(a))      # (the background builds, run here by hand)

    def background():
        while warm:
            env.svc._scope_ctx(*warm.pop(0), keep="preview")
    w3 = env.svc.auto_preview("c", "Explain week 3", None, "sonnet")
    assert len(built) == 1 and built[0]["first_days"] == [env.days[2]]  # the first: in its order, one build
    background()                                                      # (then the one without an order)
    assert len(built) == 2 and "first_days" not in built[1] and "first_files" not in built[1]
    w4 = env.svc.auto_preview("c", "Explain week 4", None, "sonnet")
    assert len(built) == 2                                           # another week: no build while it waits
    assert w4["scope"]["send"]["first_days"] == [env.days[3]] and w4["scope"]["send"]["first_files"] == ["w4"]
    assert (w4["reading"]["lectures"], w4["reading"]["whole"], w4["reading"]["files"]) == (5, 5, 5)
    assert w3["tokens"] == w4["tokens"]
    background()                                                      # week 4 in its order, for Send
    assert len(built) == 3 and built[2]["first_days"] == [env.days[3]]
    # previews never push the chats' material out; the chat made takes its preview's build over
    assert not env.svc._built and len(env.svc._previews) <= chat.PREVIEWS_KEEP
    made = env.svc.create_auto("c", "Explain week 4", model="sonnet")
    assert len(built) == 3 and len(env.svc._built) == 1             # Send: nothing built again
    assert made["reading"] == w4["reading"]                           # (the line is still what is sent)


def test_a_preview_of_a_course_that_does_not_fit_is_built_in_its_order(env, monkeypatch):
    seen, warm = [], []
    real = env.svc._scope_ctx
    monkeypatch.setattr(env.svc, "_warm", lambda *a: warm.append(a))

    def ctx(course_id, scope, *a, **k):
        out = real(course_id, scope, *a, **k)
        if out is not None:
            seen.append(dict(scope["send"]))
        return out if out is None else {**out, "full_days": out["full_days"][:2]}     # (2 of 5 go whole)
    monkeypatch.setattr(env.svc, "_scope_ctx", ctx)
    env.svc.auto_preview("c", "Explain week 3")
    assert [s.get("first_days") for s in seen] == [[env.days[2]]] and not warm       # one build, in its order
    env.svc._previews.clear()
    lean = env.svc.auto_scope("c", "Explain week 4")
    lean = {**lean, "days": env.svc.ordered_days("c", lean["days"]),
            "send": {k: v for k, v in lean["send"].items() if k not in ("first_days", "first_files")}}
    real("c", lean, chatfiles.draft_target(""), "", keep="preview")  # the material without an order is kept already
    seen.clear()
    env.svc.auto_preview("c", "Explain week 4")
    assert [s.get("first_days") for s in seen] == [None, [env.days[3]]] and not warm   # (it doesn't all go whole)


def test_textbook_numbers_and_maybe_dates():
    today = TODAY
    assert chatauto.dates_in("Solve problem 2.11", today) == [] and chatauto.dates_in("örnek 4.10", today) == []
    assert chatauto.dates_in("what is 2.11 times 3", today) == [dt.date(2026, 11, 2)]          # maybe a day
    assert chatauto.dates_in("what is 2.11 times 3", today, sure=True) == []
    assert chatauto.dates_in("on 2.11", today, sure=True) == [dt.date(2026, 11, 2)]
    assert chatauto.dates_in("17.11 tarihli ders", today, sure=True) == [dt.date(2026, 11, 17)]
    assert chatauto.dates_in("Problem 2 may be wrong", today) == []
    assert chatauto.dates_in("3 may help", today, sure=True) == []                            # (the English may)
    assert chatauto.dates_in("is it on 3 May?", today, sure=True) == [dt.date(2026, 5, 3)]
    assert chatauto.dates_in("13 Ekim'deki ders", today, sure=True) == [dt.date(2026, 10, 13)]
    assert chatauto.weeks_in("this week 3 topics") == [] and chatauto.weeks_in("week 3 topics") == [3]
    # a maybe-day counts only when a lecture is on it: 3.11 is a Tuesday, 2.11 a Monday
    c = made_up_course()
    assert chatauto.pick(c, "what is 3.11 about")["weeks"] == [7]
    assert chatauto.pick(c, "what is 2.11 about")["weeks"] == []
