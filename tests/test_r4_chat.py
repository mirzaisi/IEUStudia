"""The chat in 5.0's round 4 (r4-chat; fake AI, no network): a new chat needs no course (a general chat) and no
transcribed lecture (it reads the course's information and files); what was made from a chat is kept with it and
listed in it without touching what the AI reads; a question card's picks are kept once; the line's exact list and the
sent line name the lectures; the prompt asks with options when a real choice blocks a good answer."""

import datetime as dt
import time
import types

import pytest
from test_chatauto import _res, _unit, env  # noqa: F401 - env is a fixture
from test_v5_exam import api  # noqa: F401 - a fixture

from studia import ai, chat as chat_mod, exports, store
from studia.domain import Course, Recording, Segment, Transcript


class Capture:
    """A chat's AI as _session makes it: the instructions it got, and nothing asked."""

    def __init__(self, system):
        self.system, self.key, self.last_used = system, None, 0.0

    def alive(self):
        return True

    def close(self):
        pass

    terminate = close


@pytest.fixture
def made(monkeypatch):
    got = []
    monkeypatch.setattr(ai, "new_session", lambda system, **k: got.append(Capture(system)) or got[-1])
    return got


def _course_without_lectures(lib, tmp_path):
    """A course of this term with a slide file and its plan, none of its lectures recorded or transcribed."""
    lib.upsert_courses([Course(id="d", title="t", code="PHYS 101", name="Physics")])
    lib.merge_units("d", [_unit("du1", 1, "Kinematics", "2026-09-23", [_res("dw1", "Kinematics_Week1")])], first_sync=True)
    f = tmp_path / "dw1.pdf"
    f.write_bytes(b"%PDF-1.4")
    lib.set_material_file("dw1", str(f), 4, "u")
    lib.set_material_text("dw1", ["Velocity is the rate of change of position."])


def test_a_new_chat_needs_no_course(env, made):  # noqa: F811
    pre = env.svc.auto_preview("", "What is a Laplace transform?")
    assert pre["reading"]["plain"] is True and pre["reading"]["lectures"] == 0 and pre["scope"]["days"] == []
    chat = env.svc.create_auto("", "What is a Laplace transform?")
    assert chat["course_id"] == "" and chat["scope_label"] == "General chat" and chat["course_code"] == ""
    assert env.svc.starters("") == {"course": None, "starters": [], "lectures": 0}
    session, _ = env.svc._session(env.lib.get_chat(chat["id"]))
    text = session.system
    assert "not about one of their courses" in text and "=== LECTURES ===" not in text and "=== COURSE ===" not in text
    assert '"action": "ask"' in text and "video_plan" not in text        # (no course: nothing of a course to make)
    with pytest.raises(RuntimeError, match="saved to a course"):
        env.svc.send(chat["id"], "/quiz 5")
    with pytest.raises(RuntimeError, match="no course"):
        env.svc.sources({"chat_id": chat["id"]})
    assert env.svc._offer(env.lib.get_chat(chat["id"]), "Explain week 3") is None
    path = env.svc.export(chat["id"])
    assert path.parent.name == "AI chats" and "**Course:** none" in path.read_text(encoding="utf-8")


def test_a_course_with_no_lecture_transcribed_reads_what_it_has(env, made, tmp_path):  # noqa: F811
    _course_without_lectures(env.lib, tmp_path)
    listed = {c["id"]: c["days"] for c in env.svc.courses()}
    assert listed == {"c": 5, "d": 0}                  # (every course of the term, each with its transcribed days)
    pre = env.svc.auto_preview("d", "What does week 1 cover?")
    line = pre["reading"]
    assert line["lectures"] == 0 and line["all_lectures"] == 0 and line["files"] == 1 and line["plain"] is False
    assert [f["name"] for f in line["list"]["files"]] == ["Kinematics_Week1.pdf"] and line["list"]["brief"] is True
    chat = env.svc.create_auto("d", "What does week 1 cover?")
    session, _ = env.svc._session(env.lib.get_chat(chat["id"]))
    text = session.system
    assert "None of its lectures is transcribed yet" in text and "=== COURSE ===" in text
    assert "Velocity is the rate of change of position." in text and "=== LECTURES ===" not in text
    assert "video_plan" in text and '"action": "ask"' in text        # (the app's actions: transcribe, make, ask)
    # Change on it: no lecture to keep, its files still change
    src = env.svc.sources({"chat_id": chat["id"]})
    assert src["days"] == [] and [f["id"] for f in src["files"]] == ["dw1"]
    env.svc.set_sources(chat["id"], {"days": [], "files": []})


def test_what_was_made_is_kept_with_the_chat_and_is_not_its_material(env):  # noqa: F811
    chat = env.svc.create_auto("c", "What's in week 3?")
    before = env.svc._key(env.lib.get_chat(chat["id"]))
    rec = {"id": "p1", "state": "started", "values": {"kind": "sheet", "focus": "Quiz 3", "weeks": [3, 4]}, "after": 2,
           "junk": "x" * 9000}
    assert [m["id"] for m in env.svc.note_made(chat["id"], rec)] == ["p1"]
    env.svc.note_made(chat["id"], {"id": "p2", "state": "started", "values": {"kind": "videos"}, "after": 2})
    env.svc.note_made(chat["id"], {**rec, "state": "failed", "error": "No AI"})          # (the same job: replaced)
    view = env.svc.view(chat["id"])
    assert [(m["id"], m["state"]) for m in view["made"]] == [("p2", "started"), ("p1", "failed")]
    assert "junk" not in view["made"][1]
    assert env.svc._key(env.lib.get_chat(chat["id"])) == before          # (the AI's process is not started again)
    env.svc.set_sources(chat["id"], {"days": env.days[:3]})              # Change keeps the list
    assert [m["id"] for m in env.svc.view(chat["id"])["made"]] == ["p2", "p1"]
    for n in range(40):
        env.svc.note_made(chat["id"], {"id": f"x{n}", "state": "started", "values": {}})
    assert len(env.svc.view(chat["id"])["made"]) == chat_mod.MADE_KEEP


def test_the_line_lists_exactly_what_it_reads_and_the_sent_line_names_the_lectures(env):  # noqa: F811
    pre = env.svc.auto_preview("c", "Explain week 3")
    lst = pre["reading"]["list"]
    assert [d["key"] for d in lst["lectures"]] == env.days and [d["week"] for d in lst["lectures"]] == [1, 2, 3, 4, 5]
    assert [d["first"] for d in lst["lectures"]] == [False, False, True, False, False]
    assert [f["name"] for f in lst["files"]] == [f"Week0{n}_Student.pdf" for n in range(1, 6)] and lst["uploads"] == []
    assert [f["first"] for f in lst["files"]] == [False, False, True, False, False]   # (the week asked about goes first)
    ctx = env.svc.context("c", env.days, "course", False, {"mode": "all"}, "", "sonnet", None)
    session = Capture("")
    session.outgoing, session.lectures = chat_mod.outgoing(ctx), chat_mod.lectures_of(ctx)
    went = chat_mod.ChatService._went(session, True, "claude", None)
    assert [d["key"] for d in went["lectures"]] == env.days and {d["as"] for d in went["lectures"]} == {"full"}
    assert len(went["slides"]) == 5 and "lectures" not in session.outgoing      # (the box's line counts files only)
    session.outgoing = None                                # (the lectures alone make no line)
    assert chat_mod.ChatService._went(session, True, "claude", None) == {}


def test_the_prompt_asks_with_options_only_when_a_real_choice_blocks_an_answer():
    for text in (chat_mod.system_prompt(3, "course", False), chat_mod.system_prompt(0, "course", False, material="course"),
                 chat_mod.system_prompt(0, "course", False, material="plain")):
        # (w-chat, Dec 2026: the option it recommends first and marked, as Claude Code's own question tool does)
        assert ('{"action": "ask", "questions": [{"q": "Which quiz is it for?", "options": ["Quiz 3 (recommended)", '
                '"Midterm"]}]}') in text
        assert "1 to 3 questions, each with 2 to 4 short options" in text and "Other" in text
        assert "never in every reply" in text and 'never with "now"' in text
    lectures = chat_mod.system_prompt(3, "course", False)
    assert "after questions on Quiz 3 it is Quiz 3, never the final" in lectures
    assert 'ask with one "ask" block' in lectures and "reply with only one short question" not in lectures


def _s(env):
    """What the export takes (exports.plan, write, copy_text): the app's services with the chat."""
    return types.SimpleNamespace(**vars(env.svc._s), chat=env.svc)


def test_a_general_chat_exports_and_copies(env, made, tmp_path):  # noqa: F811
    chat = env.svc.create_auto("", "What is a Laplace transform?")
    env.lib.add_chat_message(chat["id"], "user", "What is a Laplace transform?")
    env.lib.add_chat_message(chat["id"], "assistant", "An integral transform.", usage={"provider": "claude"})
    s = _s(env)
    job = exports.plan(s, f"chat:{chat['id']}", "chat", "md")
    assert job.course is None and job.folder == env.svc._s.output_root          # (no course's folder: the output root)
    md = exports.write(s, job, tmp_path / "c.md").read_text("utf-8")
    assert "An integral transform." in md and "Course" not in md
    assert "An integral transform." in exports.copy_text(s, f"chat:{chat['id']}", "chat")
    assert exports.write(s, exports.plan(s, f"chat:{chat['id']}", "chat", "docx"), tmp_path / "c.docx").stat().st_size
    # a course chat still says its course
    other = env.svc.create_auto("c", "Explain week 3")
    env.lib.add_chat_message(other["id"], "user", "Explain week 3")
    assert "MATH 240" in exports.copy_text(s, f"chat:{other['id']}", "chat")


def _transcribe(lib, course_id, rid, day):
    rec = Recording(delivery_id=rid, course_id=course_id, folder_id="f", folder_path="", name="n",
                    start=dt.datetime.combine(day, dt.time(8, 30)), duration_s=2400, viewer_url=f"https://v/{rid}")
    lib.merge_recordings(course_id, [rec], first_sync=False)
    tr = Transcript(delivery_id=rid, segments=[Segment(0, 5, f"Lecture {rid} text.", "en", 0.9)], duration_s=2400,
                    speech_s=5, language_seconds={"en": 5}, model="m", device="cpu", engine_version="t",
                    created_at="2026-10-20T10:00:00")
    lib.save_transcript(tr, store.save_transcript(tr))
    lib.set_status(rid, "done")
    return rec


def test_a_chat_made_before_any_lecture_reads_them_once_some_are_transcribed(env, made, tmp_path):  # noqa: F811
    _course_without_lectures(env.lib, tmp_path)
    chat = env.svc.create_auto("d", "What does week 1 cover?")
    env.svc.note_made(chat["id"], {"id": "p1", "state": "started", "values": {"kind": "sheet"}})
    env.svc.update(chat["id"], {"effort": "high"})
    assert env.lib.get_chat(chat["id"])["scope"]["days"] == []
    row = env.lib.get_chat(chat["id"])
    assert env.svc._catch_up(row, "Kinematics?") is row                          # (still nothing transcribed)
    rec = _transcribe(env.lib, "d", "d1", dt.date(2026, 9, 24))
    asked = []                              # (the answer itself is not waited for: what it is asked with is)
    env.svc._answer = lambda c, history, text, seq, stop, user_seq=None: (asked.append(c), env.svc._running.pop(c["id"], None))
    env.svc.send(chat["id"], "What did the lecturer say about velocity?")
    end = time.monotonic() + 10
    while not asked and time.monotonic() < end:
        time.sleep(0.02)
    scope = env.lib.get_chat(chat["id"])["scope"]
    assert scope["days"] == [rec.day_key] and scope["auto"]["made"] is True
    assert scope["made"][0]["id"] == "p1" and scope["effort"] == "high"         # (what was made and its level stay)
    assert asked and asked[0]["scope"]["days"] == [rec.day_key]
    session, _ = env.svc._session(asked[0])
    assert "Lecture d1 text." in session.system and "=== LECTURES ===" in session.system
    assert env.svc.view(chat["id"])["reading"]["lectures"] == 1
    # a chat that reads lectures is never picked again by it
    row = env.lib.get_chat(chat["id"])
    assert env.svc._catch_up(row, "Explain week 1") is row


def test_what_was_noted_meanwhile_stays_when_change_saves(env):  # noqa: F811
    chat = env.svc.create_auto("c", "What's in week 3?")
    old = env.lib.get_chat(chat["id"])
    real = env.svc._fit_full

    def noted_meanwhile(c, scope):          # (the Make window's start, noted while Change works out its scope)
        env.svc.note_made(chat["id"], {"id": "p9", "state": "started", "values": {"kind": "videos"}})
        return real(c, scope)
    env.svc._fit_full = noted_meanwhile
    try:
        env.svc.set_sources(chat["id"], {"days": env.days[:2]})
        env.svc.add_weeks(chat["id"], [4])
    finally:
        env.svc._fit_full = real
    scope = env.lib.get_chat(chat["id"])["scope"]
    assert [m["id"] for m in scope["made"]] == ["p9"] and env.days[3] in scope["days"]
    assert old["scope"].get("made") is None
    env.svc.note_made(chat["id"], {"id": "p10", "state": "started", "values": {}})
    env.svc.update(chat["id"], {"read_all": False})                     # (the chat's other changes keep them too)
    assert [m["id"] for m in env.svc.view(chat["id"])["made"]] == ["p9", "p10"]


def test_the_exact_list_counts_the_lecture_videos_slides(env):  # noqa: F811
    lst = env.svc.auto_preview("c", "Explain week 3")["reading"]["list"]
    assert lst["video"] == 0                                    # (no slides from the videos asked for)


def test_a_question_names_its_exam_as_the_app_reads_names(api):  # noqa: F811
    """Make from a chat starts from the exam the newest question is about: "the midterm" is the syllabus's
    "Midterm Exam", "Vizede" the midterm, "3. quiz" Quiz 3 (r4-chat; chatactions.js asks once per question)."""
    api._s.lib.set_course_info("c", syllabus={"language": "English", "outcomes": [], "grading": [],
                                              "weeks": [{"no": 8, "subject": "Midterm Exam", "preparation": ""},
                                                        {"no": 16, "subject": "Final Exam", "preparation": ""}]})
    texts = ["What's in Quiz 3?", "What will be on the midterm?", "Vizede ne var?", "3. quiz neleri kapsıyor",
             "Quiz 3: subspaces", "Explain week 5", "Is eigenvalues on the final?", ""]
    r = api.exam_match_many("c", texts)
    assert r["ok"] and len(r["exams"]) == len(texts)
    names = [e and e["name"] for e in r["exams"]]
    assert names == ["Quiz 3", "Midterm Exam", "Midterm Exam", "Quiz 3", "Quiz 3", None, "Final Exam", None]
    assert api.exam_match_many("nope", ["Quiz 3"])["ok"] is False


def test_a_chat_made_before_r4_opens_and_asks_as_before(env, made):  # noqa: F811
    chat = env.svc.create("c", env.days[:2], "full")
    session, _ = env.svc._session(env.lib.get_chat(chat["id"]))
    assert "=== LECTURES ===" in session.system and "Lecture r1 text." in session.system
    assert env.svc.view(chat["id"])["made"] == []
    # its class days gone: still said, as before (a chat of no lecture reads what it has instead)
    env.svc._drop(chat["id"])
    real = env.svc.context
    env.svc.context = lambda *a, **k: {**real(*a, **k), "n_days": 0}
    try:
        with pytest.raises(RuntimeError, match="no longer available"):
            env.svc._session(env.lib.get_chat(chat["id"]))
    finally:
        env.svc.context = real
