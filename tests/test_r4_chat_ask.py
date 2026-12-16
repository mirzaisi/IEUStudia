"""A question the chat's AI asks with options (r4-chat; fake AI, no network): the student's picks go as their next
question and are kept with that answer together with it (chat_send's answer): once, only on the chat's last finished
answer and only for its "ask" block, and never when the question doesn't go (a send that fails leaves the card to answer
again). Its blocks are counted as the page counts them, so a "now" block beside it keeps its number."""

import json

import pytest
from test_quizme import DAY, QUIZ, FakeSession, ask, env, wait_for  # noqa: F401 - env is a fixture

from studia.domain import Course

ASK = {"action": "ask", "questions": [{"q": "Which exam is it for?", "options": ["Quiz 3", "Midterm"]},
                                      {"q": "Which weeks?", "options": ["3", "4", "5"], "multi": True}]}
WORDS = "Which exam is it for? Quiz 3\nWhich weeks? 3, 4"


def block(a):
    return "\n```ieustudia\n" + json.dumps(a) + "\n```"


def answer(env, chat_id, text, picks, reply="Here is your plan."):
    """``text`` sent as the picks of the last answer's card (its block 0), the AI's ``reply`` waited for."""
    fake = FakeSession(reply)
    env.mp.setattr(env.svc, "_session", lambda chat: (fake, None))
    seq = env.lib.chat_messages(chat_id)[-1]["seq"]
    got = env.svc.send(chat_id, text, {"seq": seq, "i": 0, "picks": picks})
    assert wait_for(lambda: chat_id not in env.svc._running)
    return got


def test_the_picks_are_kept_with_the_question_that_says_them_once(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e, _ = ask(env, chat["id"], "Help me study", "Two things first:" + block(ASK))
    seq = e["seq"]
    for wrong in ({"seq": seq, "i": 1, "picks": [["Quiz 3"]]},           # (no such block)
                  {"seq": seq, "i": 0, "picks": []},                     # (nothing picked)
                  {"seq": seq - 1, "i": 0, "picks": [["Quiz 3"]]}):      # (the question, not the answer)
        with pytest.raises(RuntimeError, match="already answered"):
            env.svc.send(chat["id"], WORDS, wrong)
    assert len(env.lib.chat_messages(chat["id"])) == 2                   # (nothing was sent)
    got = answer(env, chat["id"], WORDS, [["Quiz 3"], ["3", "4"]])
    assert got["answered"] == {"seq": seq, "answered": {"0": [["Quiz 3"], ["3", "4"]]}}
    msgs = env.lib.chat_messages(chat["id"])
    card = next(m for m in msgs if m["seq"] == seq)
    assert card["usage"]["answered"] == {"0": [["Quiz 3"], ["3", "4"]]} and card["usage"]["acts"] == 2   # (its marks stay)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"] and msgs[2]["text"] == WORDS
    # sent once: the chat went on, and the card behind it takes no more
    with pytest.raises(RuntimeError, match="already answered"):
        env.svc.send(chat["id"], "Midterm", {"seq": seq, "i": 0, "picks": [["Midterm"]]})


def test_a_send_that_fails_keeps_no_picks(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e, _ = ask(env, chat["id"], "Help me study", "Which one?" + block(ASK))
    env.svc._running[chat["id"]] = object()                              # (another answer still coming)
    with pytest.raises(RuntimeError, match="still answering"):
        env.svc.send(chat["id"], WORDS, {"seq": e["seq"], "i": 0, "picks": [["Quiz 3"]]})
    env.svc._running.pop(chat["id"])
    real = env.lib.add_chat_message
    env.mp.setattr(env.lib, "add_chat_message", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        env.svc.send(chat["id"], WORDS, {"seq": e["seq"], "i": 0, "picks": [["Quiz 3"]]})
    env.mp.setattr(env.lib, "add_chat_message", real)
    assert "answered" not in env.lib.chat_messages(chat["id"])[-1]["usage"] and chat["id"] not in env.svc._running
    assert answer(env, chat["id"], WORDS, [["Quiz 3"]])["answered"]["answered"] == {"0": [["Quiz 3"]]}   # (then it goes)


def test_a_quiz_in_a_course_with_no_lecture_and_teach_me_this_in_a_general_chat(env):  # noqa: F811
    """A "/quiz" in a course none of whose lectures is transcribed yet goes and is saved to it; Teach me this on an
    answer of a general chat reads what it can find (nothing of a course) without an error."""
    env.lib.upsert_courses([Course(id="d", title="t", code="PHYS 101", name="Physics")])
    chat = env.svc.create_auto("d", "Quiz me on kinematics")
    e, fake = ask(env, chat["id"], "/quiz 3", "Here is your quiz.\n```ieustudia-quiz\n" + json.dumps(QUIZ) + "\n```")
    assert e["state"] == "done" and "quiz" in env.lib.chat_messages(chat["id"])[-1]["usage"]
    assert env.lib.plan(env.lib.chat_messages(chat["id"])[-1]["usage"]["quiz"]["id"])["course_id"] == "d"
    general = env.svc.create_auto("", "What is a Laplace transform?")
    pre = env.svc.teach_preview({"text": "the Laplace transform of a step", "chat_id": general["id"]})
    assert pre["days"] == 0 and pre["pictures"] == 0


def test_only_an_ask_block_takes_picks_and_a_now_block_keeps_its_number(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    now = {"action": "video_plan", "now": True, "focus": "Quiz 3", "weeks": [3]}
    e, _ = ask(env, chat["id"], "Make videos", "Which one?" + block(ASK) + block(now))
    with pytest.raises(RuntimeError, match="already answered"):
        env.svc.send(chat["id"], "x", {"seq": e["seq"], "i": 1, "picks": [["x"]]})          # (the now block)
    assert env.svc.act(chat["id"], e["seq"], 1)["claimed"] is True                        # (still its number)
    e2, _ = ask(env, chat["id"], "Thanks", "Bad card." + block({"action": "ask", "questions": "Quiz 3?"}))
    with pytest.raises(RuntimeError, match="already answered"):
        env.svc.send(chat["id"], "x", {"seq": e2["seq"], "i": 0, "picks": [["x"]]})
