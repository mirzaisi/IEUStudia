"""Stop keeps what the answer wrote (A4, 5.3; fake AIs, no network).

The owner's chats: 3 answers stopped, 2 of them empty, and the question typed again by hand. ChatGPT (also through the
Codex CLI) and the offline model gave back nothing when stopped (after a lookup, what they wrote since was lost) and
forgot the turn (a "go on" had nothing to go on from), the offline model kept its "Thinking…" line as the answer,
Claude wasn't told where it had stopped, and an answer stopped before it wrote anything could only be asked again by
typing it. Now what each AI wrote stays, as a stopped answer: the AI is told where it stopped when the chat goes on,
nothing in it is taken for a whole answer (a note to remember, a lookup, a block cut off), and one stopped before it
wrote anything can be asked again in its place (Try again).
"""

import json
import threading

import pytest
from test_chat import DAY1, env, final, wait_for  # noqa: F401 - env is a fixture

from studia import ai, chat as chat_mod, local_llm, memory
from studia.cancel import Cancelled
from studia.i18n import t


def stopped_answer(env, chat_id, question, streamed):
    """Ask ``question``, press Stop once the AI has written (``streamed`` is set), and return the final event."""
    seq = env.svc.send(chat_id, question)["seq"]
    assert streamed.wait(10)
    env.svc.stop(chat_id)
    assert wait_for(lambda: final(env.events, chat_id, seq) is not None and chat_id not in env.svc._running)
    return final(env.events, chat_id, seq)


def test_claude_keeps_its_words_and_is_told_where_it_stopped(env, tmp_path):  # noqa: F811
    log = tmp_path / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    chat = env.svc.create("c", [DAY1])
    seq = env.svc.send(chat["id"], "SLOW explain the Q point")["seq"]
    assert wait_for(lambda: any(e.get("seq") == seq and e["text"] for e in env.events if e.get("type") == "chat"))
    first = env.svc._live[chat["id"]]
    env.svc.stop(chat["id"])
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None and chat["id"] not in env.svc._running)
    f = final(env.events, chat["id"], seq)
    assert f["state"] == "stopped" and f["text"].startswith("word word")
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == f["text"]            # (saved as the page showed it)
    seq2 = env.svc.send(chat["id"], "Go on from where you stopped.")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq2) is not None)
    assert final(env.events, chat["id"], seq2)["state"] == "done" and env.svc._live[chat["id"]] is first
    turn = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])[-1]["text"]
    assert turn.startswith("(You were stopped before you finished your previous answer. It ended here:\n\"…word")
    assert turn.endswith("continue from there without repeating it.)\n\nGo on from where you stopped.")
    seq3 = env.svc.send(chat["id"], "Thanks")["seq"]                          # (once: the answer after it was whole)
    assert wait_for(lambda: final(env.events, chat["id"], seq3) is not None)
    assert json.loads(log.read_text(encoding="utf-8").splitlines()[-1])[-1]["text"] == "Thanks"


@pytest.mark.parametrize("cli", [False, True], ids=["chatgpt", "codex"])
def test_chatgpt_keeps_what_it_wrote_and_its_conversation_says_it_stopped(env, cli):  # noqa: F811
    env.mp.setattr(ai, "codex_cli_info", lambda *a, **k: {})
    session = ai.ChatGPTSession("SYSTEM", cli=cli)
    streamed, got = threading.Event(), []

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        got.append(blocks[-1]["text"])
        if len(got) > 1:
            on_text("Bayes turns it around.")
            return {"text": "Bayes turns it around.", "usage": {}}
        on_text("Part one.")
        on_text("Part one. Part two")
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain Bayes", streamed)
    assert f["state"] == "stopped" and f["text"] == "Part one. Part two"
    saved = env.lib.chat_messages(chat["id"])[-1]
    assert saved["status"] == "stopped" and saved["text"] == "Part one. Part two"
    # (was []: the next question went without it, so "go on" had nothing to go on from)
    assert session.history == [("Explain Bayes", "Part one. Part two (answer was stopped early)")]
    seq = env.svc.send(chat["id"], "Go on")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert "[Student]\nExplain Bayes\n\n[You]\nPart one. Part two (answer was stopped early)" in got[-1]
    assert got[-1].endswith("=== NEW QUESTION ===\nGo on") and "You were stopped" not in got[-1]    # (said once)
    again = ai.ChatGPTSession("SYSTEM")                                       # (the chat opened again later)
    again.seed(env.lib.chat_messages(chat["id"]))
    assert again.history[0] == ("Explain Bayes", "Part one. Part two (answer was stopped early)")


def test_the_offline_model_keeps_what_it_wrote_never_its_thinking_line(env):  # noqa: F811
    session = local_llm.LocalSession("Instructions\n\n=== LECTURES ===\n\n# MATH 240\n## Part 1\n[00:00] Bayes.", "k",
                                     think=True)
    env.mp.setattr(local_llm.LocalSession, "_system", lambda self, question, extra: "SYS")
    env.mp.setattr(local_llm, "think_budget", lambda key, on: 100)
    streamed, words = threading.Event(), [""]

    def generate(msgs, key, max_tokens, on_text, cancel, think=0):
        on_text(t("*Thinking…*"))
        if words[0]:
            on_text(words[0])
        streamed.set()
        assert cancel.wait(10)
        raise Cancelled()
    env.mp.setattr(local_llm, "generate", generate)
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain Bayes", streamed)
    assert f["state"] == "stopped" and f["text"] == ""            # (was "*Thinking…*", kept as the answer)
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == "" and session.history == []
    # stopped before it wrote anything: Try again asks the same question in its place
    streamed.clear()
    words[0] = "Bayes turns P(B|A) around"
    got = env.svc.retry(chat["id"], f["seq"])
    assert streamed.wait(10)
    env.svc.stop(chat["id"])
    assert wait_for(lambda: final(env.events, chat["id"], got["seq"]) and chat["id"] not in env.svc._running)
    msgs = env.lib.chat_messages(chat["id"])
    assert [(m["role"], m["status"], m["text"]) for m in msgs] == [
        ("user", "done", "Explain Bayes"), ("assistant", "stopped", "Bayes turns P(B|A) around")]
    assert session.history[-1]["content"] == "(answer was stopped early)\nBayes turns P(B|A) around"
    with pytest.raises(RuntimeError, match="Only a failed last answer"):     # (it wrote something: Continue instead)
        env.svc.retry(chat["id"], got["seq"])
    again = local_llm.LocalSession("Instructions", "k")
    again.seed(msgs)
    assert again.history[-1]["content"].startswith("(answer was stopped early)\nBayes")


def test_a_stopped_answer_is_never_taken_for_a_whole_one(env):  # noqa: F811
    looked = []
    env.mp.setattr(env.svc, "_run_tool", lambda *a: looked.append(a) or ("", {}))
    note = '```ieustudia\n{"action": "remember", "text": "Wants worked examples", "kind": "preference"}\n```'
    video = '```ieustudia\n{"action": "find_video", "topic": "Bayes"}\n```'
    text = f"Sure, step by step.\n{note}\n{video}\n```ieustudia\n{{\"action\": \"make\", \"kind\": \"qu"

    class Cut:
        def alive(self):
            return True

        def ask(self, content, on_text, stop):
            on_text(text)
            return {"text": text, "usage": {}, "stopped": True}
    env.mp.setattr(env.svc, "_session", lambda c: (Cut(), None))
    chat = env.svc.create("c", [DAY1])
    seq = env.svc.send(chat["id"], "Explain it step by step")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    f = final(env.events, chat["id"], seq)
    assert f["state"] == "stopped" and f["text"] == "Sure, step by step."
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == "Sure, step by step."
    assert memory.state(env.lib)["items"] == [] and looked == [] and "remembered" not in f["usage"]
    # what the next question is told: what it wrote (none of a "/quiz", whose questions were cut off)
    hist = env.lib.chat_messages(chat["id"])
    assert chat_mod.stopped_last(hist) == "Sure, step by step."
    assert chat_mod.stopped_last([{**hist[0], "text": "/quiz 5"}, hist[1]]) == ""
    assert chat_mod.stopped_last([hist[0], {**hist[1], "status": "done"}]) == ""
