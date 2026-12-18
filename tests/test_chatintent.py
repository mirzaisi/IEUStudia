"""A plainly worded request to make something ("make a quiz on week 6", "vize için kopya kağıdı hazırla") is told
on this PC and started from the app's own answer, with no AI request and no course material sent (it cost ~150k
tokens for a one-line reply); a question about a quiz, a topic or anything more still goes to the AI. Answers are
asked to be sized to the question (chat.SIZE_LINE). Fake AI, no network."""

import time

import pytest
from test_chatauto import _res, _unit, env  # noqa: F401 - env is a fixture

from studia import ai, chat as chat_mod, chatauto, chatintent


@pytest.mark.parametrize("text, want", [
    ("Make a quiz on week 6", {"action": "make", "kind": "quiz", "weeks": [6]}),
    ("make a quiz for weeks 3-5", {"action": "make", "kind": "quiz", "weeks": [3, 4, 5]}),
    ("make a 10-question quiz on week 6", {"action": "make", "kind": "quiz", "weeks": [6], "questions": 10}),
    ("give me flashcards for week 2", {"action": "make", "kind": "cards", "weeks": [2]}),
    ("I want a short study guide for weeks 4 and 5", {"action": "make", "kind": "guide", "weeks": [4, 5],
                                                      "length": "short"}),
    ("Can you make a cheatsheet for the midterm?", {"action": "make", "kind": "sheet", "exam": "the midterm"}),
    ("Make videos for Quiz 3", {"action": "video_plan", "exam": "quiz 3"}),
    ("Make a review sheet for the final", {"action": "prep_pack", "exam": "the final"}),
    ("let's make a quiz for week 6", {"action": "make", "kind": "quiz", "weeks": [6]}),
    ("6. hafta için quiz hazırla", {"action": "make", "kind": "quiz", "weeks": [6]}),
    ("Vize için kopya kağıdı hazırlar mısın?", {"action": "make", "kind": "sheet", "exam": "vize"}),
    ("Quiz 3 için deneme quizi hazırla", {"action": "make", "kind": "quiz", "exam": "quiz 3"}),
    ("3. haftanın kartlarını oluştur", {"action": "make", "kind": "cards", "weeks": [3]}),
    ("make a quiz on weeks 1 to 5", {"action": "make", "kind": "quiz", "weeks": [1, 2, 3, 4, 5]}),
    ("give me a quiz on week 6", {"action": "make", "kind": "quiz", "weeks": [6]}),
    ("make a quiz for the final", {"action": "make", "kind": "quiz", "exam": "the final"}),
    ("finale kopya kağıdı hazırla", {"action": "make", "kind": "sheet", "exam": "finale"}),
    # (18 Dec) videos come from YouTube; "from my lectures" asks for parts of the student's own recordings too
    ("Make videos for Quiz 3 from my lectures", {"action": "video_plan", "exam": "quiz 3", "own": True}),
    ("Quiz 3 için derslerimden videolar hazırla", {"action": "video_plan", "exam": "quiz 3", "own": True}),
])
def test_a_clear_request_is_told_on_this_pc(text, want):
    got = chatintent.make_request(text)
    assert got is not None and got["now"] is True
    assert {k: v for k, v in got.items() if k not in ("now", "lang")} == want


@pytest.mark.parametrize("text", [
    "What's in Quiz 3?", "How do I make a cheatsheet for week 6?", "What should I put on a cheatsheet for week 6?",
    "make a quiz on Thevenin", "make a quiz on week 6 about RC circuits", "make a quiz for this week", "make a quiz",
    "Make me 3 practice questions on week 6", "explain the week 6 quiz", "Week 6 quiz please", "/quiz 5 week 6",
    "make a few videos on week 3", "find me a quiz for week 3", "quiz hazırlama hakkında bilgi ver",
    "Quiz 3 hangi haftaları kapsıyor?", "Make a quiz on week 6 and explain the RL circuit too", "",
    "make a quiz on week 6\nand also a cheatsheet",
    # (r5-chat review) a run of weeks weeks_in keeps only the ends of; one there is, to see; "finally" no final
    "make a test on weeks 1 to 14", "make a quiz for week 1 to week 5", "give me the week 6 quiz",
    "give me the quiz from week 6", "give me the test of week 6", "Start the week 6 quiz", "6. hafta quizi ver",
    "6. hafta quizini ver", "make a quiz finally for week 6",
])
def test_anything_else_goes_to_the_ai(text):
    assert chatintent.make_request(text) is None


def test_its_answer_is_one_sentence_and_the_now_block():
    en = chatintent.reply(chatintent.make_request("Make a quiz on week 6"))
    assert en.startswith("Starting your practice quiz for week 6.\n\n```ieustudia\n")
    assert chat_mod._blocks(en) == [{"action": "make", "kind": "quiz", "weeks": [6], "now": True}]
    assert chat_mod._now_block(en, 0)
    tr = chatintent.reply(chatintent.make_request("Vize için kopya kağıdı hazırlar mısın?"), "Midterm")
    assert tr.startswith("Kopya kağıdı hazırlanıyor (Midterm).")
    assert chat_mod._blocks(tr) == [{"action": "make", "kind": "sheet", "now": True, "focus": "Midterm"}]
    two = chatintent.reply(chatintent.make_request("give me flashcards for weeks 2 and 3"))
    assert two.startswith("Starting your flashcards for weeks 2 and 3.")


@pytest.fixture
def no_ai(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the AI was asked")
    monkeypatch.setattr(ai, "new_session", refuse)


def _wait(events, n=1):
    for _ in range(100):
        if len(events) >= n:
            return
        time.sleep(0.02)


def test_the_chat_starts_it_without_the_ai(env, no_ai):  # noqa: F811
    chat = env.svc.create_auto("c", "Explain week 3")
    events = []
    env.svc._s.emit = events.append
    r = env.svc.send(chat["id"], "Make a quiz on week 3")
    assert r["by_app"] is True and r["files"] == []
    msgs = env.lib.chat_messages(chat["id"])
    q, a = msgs[-2], msgs[-1]
    assert (q["role"], q["text"], q["seq"]) == ("user", "Make a quiz on week 3", r["user_seq"])
    assert a["role"] == "assistant" and a["status"] == "done" and a["seq"] == r["seq"]
    assert a["text"].startswith("Starting your practice quiz for week 3.") and a["usage"]["by_app"] is True
    _wait(events)
    assert events and events[-1]["state"] == "done" and events[-1]["seq"] == r["seq"]
    # the page claims its block as one the AI wrote, once
    assert env.svc.act(chat["id"], r["seq"], 0)["claimed"] is True
    assert env.svc.act(chat["id"], r["seq"], 0)["claimed"] is False


def test_a_named_exam_must_be_one_the_course_lists(env, monkeypatch):  # noqa: F811
    chat = env.lib.get_chat(env.svc.create_auto("c", "Explain week 3")["id"])
    monkeypatch.setattr(chatauto.Course, "exam",
                        lambda self, text: {"name": "Quiz 3", "weeks": [3]} if "quiz 3" in text else None)
    got = env.svc._make_request(chat, "Make a cheatsheet for Quiz 3")
    assert got.startswith("Starting your cheatsheet for Quiz 3.") and '"focus": "Quiz 3"' in got
    assert env.svc._make_request(chat, "Make a cheatsheet for Quiz 7") is None        # not listed: the AI asks
    assert env.svc._make_request(chat, "What's in Quiz 3?") is None


def test_not_in_a_general_chat_or_a_teach_chat(env):  # noqa: F811
    chat = env.lib.get_chat(env.svc.create_auto("c", "Explain week 3")["id"])
    assert env.svc._make_request({**chat, "course_id": ""}, "Make a quiz on week 3") is None
    assert env.svc._make_request({**chat, "scope": {"focus": "teach"}}, "Make a quiz on week 3") is None


@pytest.mark.parametrize("material", ["lectures", "course", "plain"])
def test_answers_are_sized_to_the_question(material):
    text = chat_mod.system_prompt(3, "course", False, material=material)
    assert chat_mod.SIZE_LINE in text
    assert "A short or simple question gets a short, focused answer" in chat_mod.SIZE_LINE
    assert "offering it" in chat_mod.SIZE_LINE and "—" not in chat_mod.SIZE_LINE


def test_the_page_asks_before_its_read_first_question(env):  # noqa: F811
    """(r5-chat review) A new chat with Read everything on asked "read N pages first?" before a request that reads
    nothing: the page asks chat_is_make first (a new chat's by its course, with files added: no; a chat's by its id)."""
    import types

    from studia.api import Api

    me = types.SimpleNamespace(_s=types.SimpleNamespace(chat=env.svc, lib=env.lib))
    assert Api.chat_is_make(me, "c", "Make a quiz on week 3")["make"] is True
    assert Api.chat_is_make(me, "c", "What's in week 3?")["make"] is False
    assert Api.chat_is_make(me, "c", "Make a quiz on week 3", "", "", "abcdef12")["make"] is False     # files added
    assert Api.chat_is_make(me, "c", "Make a quiz on week 3", "teach")["make"] is False
    chat = env.svc.create_auto("c", "Explain week 3")
    assert Api.chat_is_make(me, "", "Make a quiz on week 3", "", chat["id"])["make"] is True