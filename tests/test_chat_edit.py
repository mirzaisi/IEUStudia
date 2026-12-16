"""Edit a sent question (ChatGPT's pencil): the question and everything after it are removed, the chat's AI process
is closed so the next one gets the shortened conversation, and the new words go through the normal path with the
files that were on the question. Refused while the chat is answering. Uses the fake Claude Code (fake_claude.py)."""

import pytest

from studia import chatfiles
from test_chat import DAY1, ask, env, final, wait_for  # noqa: F401 - the chat fixture (fake Claude Code)
from test_chatfiles import image_blocks, send  # noqa: F401 - pictures without drawing them


def done(env, chat_id, seq):
    """The answer to the question just asked (its seq may be that of an answer the edit removed: only the events
    since the last question count)."""
    since = env.since[chat_id] if chat_id in getattr(env, "since", {}) else 0
    assert wait_for(lambda: final(env.events[since:], chat_id, seq) is not None), "no answer"
    return final(env.events[since:], chat_id, seq)


def edit(env, chat_id, seq, text):
    env.since = {**getattr(env, "since", {}), chat_id: len(env.events)}
    return env.svc.edit(chat_id, seq, text)


def texts(env, chat_id):
    return [(m["role"], m["text"]) for m in env.lib.chat_messages(chat_id)]


def indexed(env, chat_id):
    rows = env.lib.db.execute("SELECT text FROM search_doc WHERE kind='chat' AND ref=?", (chat_id,)).fetchall()
    return " ".join(r[0] for r in rows)


def test_editing_the_last_question_asks_it_again_in_a_fresh_process(env):
    chat = env.svc.create("c", [DAY1])
    ask(env, chat["id"], "First question")
    ask(env, chat["id"], "Second qestion")
    old = env.svc._live[chat["id"]]
    r = edit(env, chat["id"], 3, "Second question")
    assert r["removed_from"] == 3 and r["question"] == "Second question" and (r["user_seq"], r["seq"]) == (3, 4)
    e = done(env, chat["id"], r["seq"])
    # a new process (the old one knew the question with its typo): it got the conversation before it again
    assert e["text"] == "Answer 1 (images 0, replay True, lectures 1): Second question"
    assert env.svc._live[chat["id"]] is not old and wait_for(lambda: not old.alive())
    assert texts(env, chat["id"]) == [("user", "First question"),
                                      ("assistant", "Answer 1 (images 0, replay False, lectures 1): First question"),
                                      ("user", "Second question"), ("assistant", e["text"])]
    words = indexed(env, chat["id"])
    assert "qestion" not in words and "Second question" in words          # the search finds the new words only


def test_editing_an_earlier_question_removes_everything_after_it(env):
    chat = env.svc.create("c", [DAY1])
    for q in ("What is Bayes?", "Zebra question", "Third one"):
        ask(env, chat["id"], q)
    r = edit(env, chat["id"], 1, "What is the total probability rule?")
    e = done(env, chat["id"], r["seq"])
    assert (r["user_seq"], r["seq"]) == (1, 2)
    assert e["text"] == "Answer 1 (images 0, replay False, lectures 1): What is the total probability rule?"
    assert [t for _, t in texts(env, chat["id"])] == ["What is the total probability rule?", e["text"]]
    assert "Zebra" not in indexed(env, chat["id"])
    v = env.svc.view(chat["id"])
    assert v["n_messages"] == 2 and v["first_question"] == "What is the total probability rule?"
    # the chat goes on from there as usual, in the same new process
    assert ask(env, chat["id"], "And then?")["text"].startswith("Answer 2 (images 0, replay False")


def test_the_files_on_the_question_go_on_the_edited_one(env, image_blocks):
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    send(env, spec, "my notes.txt", b"Marker 5512: the quiz is on Friday.")
    r = env.svc.send(chat["id"], "When is the quiz?")
    assert [f["name"] for f in r["files"]] == ["my notes.txt"]
    done(env, chat["id"], r["seq"])
    ask(env, chat["id"], "And the room?")
    again = edit(env, chat["id"], r["user_seq"], "When is the quiz, and where?")
    assert [f["name"] for f in again["files"]] == ["my notes.txt"]
    done(env, chat["id"], again["seq"])
    q = [m for m in env.lib.chat_messages(chat["id"]) if m["role"] == "user"][-1]
    assert q["text"] == "When is the quiz, and where?" and [f["name"] for f in q["usage"]["files"]] == ["my notes.txt"]
    assert q["usage"]["sent"]["how"] == "sent"                # a new process: the file went with it again
    assert [m["name"] for m in chatfiles.listing(chat["id"])] == ["my notes.txt"]
    assert env.svc.view(chat["id"])["pending"] == []


def test_an_edit_is_refused_while_the_chat_answers_and_leaves_it_as_it_was(env):
    chat = env.svc.create("c", [DAY1])
    ask(env, chat["id"], "First")
    seq = env.svc.send(chat["id"], "SLOW please")["seq"]
    with pytest.raises(RuntimeError, match="still answering"):
        env.svc.edit(chat["id"], 1, "Another first")
    assert [t for r, t in texts(env, chat["id"]) if r == "user"] == ["First", "SLOW please"]
    env.svc.stop(chat["id"])
    done(env, chat["id"], seq)
    # not a question (an answer, a seq that isn't there), no words
    for bad in (2, 99):
        with pytest.raises(RuntimeError, match="can't be edited"):
            env.svc.edit(chat["id"], bad, "x")
    with pytest.raises(ValueError):
        env.svc.edit(chat["id"], 1, "   ")
    assert len(env.lib.chat_messages(chat["id"])) == 4             # nothing removed by a refused edit


def test_a_teach_me_this_chat_s_first_question_is_the_app_s_and_not_edited():
    teach = {"scope": {"focus": "teach"}}
    msgs = [{"seq": 1, "role": "user"}, {"seq": 2, "role": "assistant"}, {"seq": 3, "role": "user"}]
    from studia.chat import ChatService

    assert not ChatService.can_edit(teach, msgs, 1) and ChatService.can_edit(teach, msgs, 3)
    assert ChatService.can_edit({"scope": {}}, msgs, 1) and not ChatService.can_edit({"scope": {}}, msgs, 2)


def test_what_was_made_from_the_removed_answers_stays_listed_in_the_chat(env):
    chat = env.svc.create("c", [DAY1])
    for q in ("One", "Two", "Three"):
        ask(env, chat["id"], q)
    # the second answer started a video plan and saved a quiz; the Make window made a sheet after the third
    env.lib.merge_chat_message_usage(chat["id"], 4, {
        "started": {"0": {"state": "started", "id": "plan-v", "values": {"kind": "videos", "weeks": [3]}},
                    "1": {"state": "stopped", "values": {"kind": "guide"}}},
        "quiz": {"id": "quiz-q", "title": "Week 3 quiz", "n": 5}})
    env.svc.note_made(chat["id"], {"id": "plan-s", "state": "started", "values": {"kind": "sheet"}, "after": 6})
    env.svc.note_made(chat["id"], {"id": "plan-old", "state": "started", "values": {"kind": "sheet"}, "after": 2})
    r = edit(env, chat["id"], 3, "Two, again")
    done(env, chat["id"], r["seq"])
    made = {x["id"]: x for x in env.svc.view(chat["id"])["made"]}
    assert set(made) == {"plan-v", "quiz-q", "plan-s", "plan-old"}            # (the stopped line made nothing)
    assert all(x["after"] == 2 for x in made.values())                       # under the answer before the edit
    assert made["quiz-q"]["saved"] is True and made["quiz-q"]["values"]["title"] == "Week 3 quiz"
    assert made["plan-v"]["values"] == {"kind": "videos", "weeks": [3]}
    # editing the first question: they are listed under the chat's title only
    r = edit(env, chat["id"], 1, "One, again")
    done(env, chat["id"], r["seq"])
    assert {x["after"] for x in env.svc.view(chat["id"])["made"]} == {0}


def test_an_earlier_question_edited_keeps_its_own_files_not_the_later_questions(env, image_blocks):
    """(merge review) Question 2 of 4 edited: its file, and one added since that no question had yet; not the
    files of questions 3 and 4, though they go too."""
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "One")
    seqs = {}
    for q, name in (("Two", "a.txt"), ("Three", "b.txt"), ("Four", "c.txt")):
        send(env, spec, name, f"Marker for {name}".encode())
        r = env.svc.send(chat["id"], q)
        assert [f["name"] for f in r["files"]] == [name]
        seqs[q] = r["user_seq"]
        done(env, chat["id"], r["seq"])
    send(env, spec, "d.txt", b"Marker for d.txt: not asked about yet")
    r = edit(env, chat["id"], seqs["Two"], "Two, in other words")
    assert [f["name"] for f in r["files"]] == ["a.txt", "d.txt"]
    done(env, chat["id"], r["seq"])
    q = [m for m in env.lib.chat_messages(chat["id"]) if m["role"] == "user"][-1]
    assert [f["name"] for f in q["usage"]["files"]] == ["a.txt", "d.txt"]


def test_an_edit_and_a_try_again_hold_the_chat_until_their_question_is_sent(env):
    """(merge review) From the check that nothing is answered to the new question's send, a question sent from the
    box is refused (it would be removed half-answered, and the edit's own send would then fail). The hold is let go
    of when the edit fails, and when the app answers the new words itself."""
    chat = env.svc.create("c", [DAY1])
    cid = chat["id"]
    ask(env, cid, "First")
    ask(env, cid, "Second")
    tried = []
    remove = env.lib.delete_chat_messages

    def meanwhile(chat_id, seq):
        try:
            env.svc.send(chat_id, "Sent from the box meanwhile")
            tried.append("sent")
        except RuntimeError as exc:
            tried.append(str(exc))
        return remove(chat_id, seq)
    env.mp.setattr(env.lib, "delete_chat_messages", meanwhile)
    r = edit(env, cid, 3, "Second, again")
    done(env, cid, r["seq"])
    assert len(tried) == 1 and "still answering" in tried[0]
    assert [t for k, t in texts(env, cid) if k == "user"] == ["First", "Second, again"]
    # a Try again: the same
    failed = env.svc.send(cid, "CRASH now")
    assert done(env, cid, failed["seq"])["state"] == "error"
    assert wait_for(lambda: cid not in env.svc._running)
    env.since = {cid: len(env.events)}
    again = env.svc.retry(cid, failed["seq"])
    done(env, cid, again["seq"])
    assert len(tried) == 2 and "still answering" in tried[1]
    env.mp.setattr(env.lib, "delete_chat_messages", remove)
    # a refused edit lets go of it; so does an edit the app answers itself ("make a quiz": no AI request)
    with pytest.raises(RuntimeError, match="can't be edited"):
        env.svc.edit(cid, 2, "x")
    assert cid not in env.svc._running
    r = edit(env, cid, 1, "Make a quiz on week 1")
    assert r["by_app"] is True and cid not in env.svc._running
    assert done(env, cid, r["seq"])["state"] == "done"


def test_an_edit_right_after_an_answer_ends_waits_for_it_to_let_go(env):
    """(merge review) The answer's last event (stopped, done) reaches the page just before the chat is let go of:
    the pencil pressed at once waits a moment instead of being refused."""
    import threading

    chat = env.svc.create("c", [DAY1])
    cid = chat["id"]
    ask(env, cid, "First")
    env.svc._running[cid] = ending = threading.Event()
    threading.Timer(0.3, lambda: env.svc._release(cid, ending)).start()
    r = edit(env, cid, 1, "First, again")
    assert done(env, cid, r["seq"])["state"] == "done"
