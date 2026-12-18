"""The chat's lookups beside find_video (v501-more, the owner's list, item 16: "the tools should be generalized and
usable in every kind of thing"): the course's transcripts and files, a file's pages, a quiz or exam, the student's
practice mistakes and what a week taught, each read-only, short, and asked for mid-answer the way find_video is
(fake AI, no network)."""

import json

import pytest
from test_chat_tools import Turns, block, run
from test_quizme import DAY, env, wait_for  # noqa: F401 - env is a fixture
from test_v5_exam import api  # noqa: F401 - a fixture

from studia import chat as chat_mod, lookups, practice


def look(env, action, chat_id="", **args):
    return lookups.run(env.lib, env.ns.settings, {"id": chat_id, "course_id": "c"}, {"action": action, **args})


# ------------------------------------------------------------------ each lookup
def test_search_finds_the_course_s_pages_and_lecture_passages(env):  # noqa: F811
    note, rec = look(env, "search", query="Bayes theorem")
    assert note.startswith('search "Bayes theorem":') and "[Week01.pdf p.2] Bayes theorem" in note
    assert rec["action"] == "search" and rec["found"] >= 1 and rec["sources"][0]["kind"] == "file"
    assert len(note) <= lookups.RESULT_CHARS + 20
    note, rec = look(env, "search", query="eigenvalue decomposition")
    assert "nothing in the course" in note and rec["found"] == 0
    assert look(env, "search")[0] == "search: no query was given, so nothing was searched."


def test_files_lists_the_course_s_files_by_week(env):  # noqa: F811
    note, rec = look(env, "files")
    assert "- Week01.pdf (week 1, 2 pages)" in note and rec["found"] == 1 and "read_page" in note
    note, rec = look(env, "files", week=2)
    assert note == "files of week 2: the course has no files for that week." and rec == {"action": "files", "week": 2, "found": 0}


def test_read_page_reads_a_file_s_pages_by_its_name(env, monkeypatch):  # noqa: F811
    note, rec = look(env, "read_page", file="week01", page=2)
    assert '[Week01.pdf p.2] Bayes theorem: P(B|A)' in note and "p.1]" not in note
    assert rec == {"action": "read_page", "file": "Week01.pdf", "page": 2, "found": 1, "to": 2}
    note, rec = look(env, "read_page", file="Week01.pdf", page=1, to=9)        # (to: at most MORE_PAGES more, and the file's)
    assert "[Week01.pdf p.1]" in note and "[Week01.pdf p.2]" in note and rec["to"] == 2
    assert "it has 2 pages, so there is no page 7" in look(env, "read_page", file="Week01", page=7)[0]
    note, rec = look(env, "read_page", file="Syllabus.docx", page=1)
    assert "no file of that name" in note and "Week01.pdf" in note and rec["found"] == 0
    from studia import materials

    monkeypatch.setattr(materials, "left_out", lambda lib, rid, path="": True)   # a class list: never read to the AI
    note, rec = look(env, "read_page", file="Week01", page=1)
    assert "keeps this file away from the AI" in note and "Conditional" not in note and rec["found"] == 0


def test_mistakes_says_the_missed_questions_and_weak_topics(env, monkeypatch):  # noqa: F811
    note, rec = look(env, "mistakes")
    assert "has not done a practice quiz" in note and rec["found"] == 0
    spots = {"attempts": 3, "quizzes": 2, "open": 2, "avoid": [],
             "topics": [{"name": "Bayes' theorem", "right": 1.0, "tried": 4}],
             "los": [{"no": 2, "text": "apply Bayes' theorem", "right": 1.5, "tried": 4}],
             "missed": [{"q": "P(B|A) with P(A)=0.2?", "chose": "0.2", "right": "0.4", "skipped": False},
                        {"q": "Define independence.", "typed": "", "skipped": True, "right": "P(A∩B)=P(A)P(B)"}]}
    got = []
    monkeypatch.setattr(practice, "weak_spots", lambda lib, cid, focus="", **k: got.append(focus) or spots)
    note, rec = look(env, "mistakes", focus="Quiz 1")
    assert got == ["Quiz 1"] and rec == {"action": "mistakes", "focus": "Quiz 1", "found": 2}
    assert "2 questions still missed, from 3 tries of 2 practice quizzes" in note
    assert "Bayes' theorem (1 of 4 right)" in note and "LO2 apply Bayes' theorem (1.5 of 4)" in note
    assert "- P(B|A) with P(A)=0.2? | chose: 0.2 | right: 0.4" in note and "Define independence. | skipped" in note


def test_taught_says_a_week_s_classes(env):  # noqa: F811
    note, rec = look(env, "taught", week=1)
    assert note.startswith("taught, week 1 (2026-09-21 to 2026-09-27)") and "- 2026-09-23 (lecture, transcribed)" in note
    assert "stressed, part 1" in note and "Bayes question on the quiz" in note and rec["found"] == 1
    note, rec = look(env, "taught", week=2)
    assert "No recorded class in this week." in note and rec["found"] == 0
    assert look(env, "taught", week=40)[0] == "taught: give a week of the course (1–2)."


def test_exam_says_when_what_and_what_was_said(api):  # noqa: F811
    lib, settings = api._s.lib, api._s.settings
    note, rec = lookups.run(lib, settings, {"id": "", "course_id": "c"}, {"action": "exam", "name": "quiz 3"})
    assert rec == {"action": "exam", "name": "Quiz 3", "found": 1}
    assert note.startswith('exam "Quiz 3":') and "Quiz 3: week 12" in note and "covers weeks 9–12" in note
    assert "only the app's guess" in note and "  Week 9:" in note and "Days left:" in note
    note, rec = lookups.run(lib, settings, {"id": "", "course_id": "c"}, {"action": "exam", "name": "Quiz 99"})
    assert 'no quiz or exam of that name' in note and "Quiz 1:" in note and rec["found"] == 0


def test_a_lookup_in_a_chat_of_no_course_or_one_that_fails_is_said_plainly(env, monkeypatch):  # noqa: F811
    note, rec = lookups.run(env.lib, env.ns.settings, {"id": "x", "course_id": ""}, {"action": "search", "query": "q"})
    assert "about no course" in note and rec["found"] == 0

    def boom(*a, **k):
        raise OSError("disk")
    monkeypatch.setattr("studia.knowledge.retrieve", boom)
    note, rec = look(env, "search", query="Bayes")
    assert "could not look this up now (OSError)" in note and rec["error"] == "disk"


# ------------------------------------------------------------------ in a chat
def test_two_lookups_go_back_in_one_turn_and_show_under_the_answer(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    asked = block({"action": "taught", "week": 1}) + block({"action": "read_page", "file": "Week01.pdf", "page": 2})
    fake = Turns(["Let me check week 1." + asked, "Week 1 was conditional probability [Week01.pdf p.2]."])
    e = run(env, chat["id"], "What did we cover in week 1?", fake)
    assert e["state"] == "done" and e["text"].startswith("Let me check week 1.\n\nWeek 1 was") and "taught" not in e["text"]
    results = fake.got[1][0]["text"]
    assert results.startswith("(From the app, not the student") and "taught, week 1" in results
    assert "[Week01.pdf p.2] Bayes theorem" in results
    tools = env.lib.chat_messages(chat["id"])[-1]["usage"]["tools"]
    assert [t["action"] for t in tools] == ["taught", "read_page"] and tools[1]["file"] == "Week01.pdf"
    waits = [e.get("wait") or {} for e in env.events if e.get("type") == "chat" and e.get("wait")]
    assert any("Looking it up in the course" in json.dumps(w) for w in waits)


def test_lookups_are_capped_per_message_and_per_answer(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    many = "".join(block({"action": "files", "week": w}) for w in (1, 2, 3, 4))
    more = "".join(block({"action": "files", "week": w}) for w in (4, 5, 6))
    fake = Turns([many, more, "Done."])
    run(env, chat["id"], "Which files?", fake)
    tools = env.lib.chat_messages(chat["id"])[-1]["usage"]["tools"]
    assert [t["week"] for t in tools] == [1, 2, 3, 4]              # 3 in the first message, 1 more: TOOL_MOST in all
    assert fake.got[1][0]["text"].count("files of week") == chat_mod.TOOL_PER_ROUND == 3
    assert fake.got[2][0]["text"].count("files of week") == 1


# ------------------------------------------------------------------ the instructions
@pytest.mark.parametrize("material", ["lectures", "course"])
def test_a_course_chat_is_told_every_lookup_in_a_few_lines(material):
    p = chat_mod.system_prompt(1, "full", False, material=material)
    assert chat_mod.LOOKUP_LINE in p and "never say you can't" in p
    for name in lookups.NAMES:
        assert f"  {name} (" in chat_mod.LOOKUP_LINE
    assert chat_mod.FIND_LINE not in p
    # (a ceiling: every lookup costs tokens in every chat's instructions; raise it with a comment when one is added)
    assert len(chat_mod.LOOKUP_LINE) < 1000 and len(chat_mod.CAN_LINE) < 560
    assert chat_mod.LOOKUP_LINE not in chat_mod.system_prompt(1, "full", False, material=material, tools=False)


def test_the_plain_chat_and_the_offline_model_get_no_course_lookups():
    plain = chat_mod.system_prompt(1, "full", False, material="plain")
    assert chat_mod.FIND_LINE in plain and chat_mod.LOOKUP_LINE not in plain and "read_page" not in plain
    assert "find_video" not in chat_mod.system_prompt(1, "full", False, material="plain", tools=False)
