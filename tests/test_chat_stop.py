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
    # (in its language: Continue's words are in the app's, a Turkish PC's for an English chat)
    assert turn.endswith("continue from there in the language it is written in, without repeating it.)\n\n"
                         "Go on from where you stopped.")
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
    assert got[-1].count("Part two") == 1 and "It ended here" not in got[-1]                     # (said once)
    assert got[-1].endswith("=== NEW QUESTION ===\n(You were stopped before you finished your previous answer. If I ask "
                            "you to go on, continue from there in the language it is written in, without repeating "
                            "it.)\n\nGo on")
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


def test_chatgpt_s_conversation_keeps_a_stopped_answer_as_the_page_does(env):  # noqa: F811
    """(A4 review) Stopped while it wrote a suggestion block (the page hides it while it streams), the page kept the
    answer without it, but ChatGPT's own conversation kept it as written: its next prompt had ```ieustudia {"action":
    "make", "kind": "qu (answer was stopped early), the fence never closed, and Continue could go on with the JSON,
    shown as stray text that opens a code block. A note it asked to keep (never kept) stayed there too, and the chat
    opened again later read otherwise. Now the conversation keeps what the page keeps, marked."""
    session = ai.ChatGPTSession("SYSTEM")
    streamed, got = threading.Event(), []
    note = '```ieustudia\n{"action": "remember", "text": "Wants worked examples", "kind": "preference"}\n```'

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        got.append(blocks[-1]["text"])
        if len(got) > 1:
            on_text("Step two is the prior.")
            return {"text": "Step two is the prior.", "usage": {}}
        on_text(f'Sure.\n{note}\n```ieustudia\n{{"action": "make", "kind": "qu')
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain it step by step", streamed)
    assert f["text"] == "Sure." and memory.state(env.lib)["items"] == []
    assert session.history == [("Explain it step by step", "Sure. (answer was stopped early)")]
    seq = env.svc.send(chat["id"], "Go on from where you stopped.")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert "[You]\nSure. (answer was stopped early)\n\n=== NEW QUESTION ===" in got[-1] and "```" not in got[-1]
    again = ai.ChatGPTSession("SYSTEM")                                       # (opened again later: the same)
    again.seed(env.lib.chat_messages(chat["id"])[:2])
    assert again.history == session.history[:1]


def test_a_stopped_answer_s_stray_tool_call_markup_is_not_kept_in_chatgpt_s_conversation(env):  # noqa: F811
    """A stopped answer is kept in ChatGPT's conversation marked as stopped, so the cleaning of a whole answer's stray
    tool-call markup there (it compares the turn with the answer as it came) didn't match it: Continue sent the markup
    again, and the next answer could write it again. Now the conversation keeps it as the page does, without it."""
    session = ai.ChatGPTSession("SYSTEM")
    streamed, got = threading.Event(), []
    written = ('<invoke name="ieustudia"></invoke>\nSure, step one.\n\n<function_calls>\n<invoke name="find_video">\n'
               '<parameter name="topic">Bayes</parameter>\n</invoke>\n</function_calls>\nStep two\n'
               '<invoke name="find_video">')

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        got.append(blocks[-1]["text"])
        if len(got) > 1:
            on_text("Step three.")
            return {"text": "Step three.", "usage": {}}
        on_text(written)
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain it step by step", streamed)
    assert f["state"] == "stopped" and f["text"] == "Sure, step one.\n\nStep two"
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == f["text"]
    assert session.history == [("Explain it step by step", "Sure, step one.\n\nStep two (answer was stopped early)")]
    seq = env.svc.send(chat["id"], "Go on from where you stopped.")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert "[You]\nSure, step one.\n\nStep two (answer was stopped early)\n\n=== NEW QUESTION ===" in got[-1]
    assert "<invoke" not in got[-1] and "function_calls" not in got[-1] and "<parameter" not in got[-1]


STRAY_INPUT = 'Here is the idea.\n\n<function_calls>\n<invoke name="find_video">\n<parameter name="topic">Bayes th'
STRAY_HALF_TAG = 'Here is the idea.\n\n<function_calls>\n<invoke name="find_vi'


@pytest.mark.parametrize("written", [STRAY_INPUT, STRAY_HALF_TAG], ids=["input", "half-tag"])
def test_stopped_while_a_stray_tool_call_was_written_keeps_what_the_page_showed(env, written):  # noqa: F811
    """While a stray tool call streams in, the page hides it (the answer looks stuck, so that is when Stop is pressed),
    but the stopped answer was cleaned as a whole one: the call's input not closed yet ("Bayes th") or half a tag
    ('<invoke name="find_vi') stayed in it, on the page and in ChatGPT's conversation, and Continue sent it back.
    Now the stopped answer is kept as the page showed it."""
    session = ai.ChatGPTSession("SYSTEM")
    streamed, got = threading.Event(), []

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        got.append(blocks[-1]["text"])
        if len(got) > 1:
            on_text("Bayes turns it around.")
            return {"text": "Bayes turns it around.", "usage": {}}
        on_text(written)
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain Bayes", streamed)
    shown = [e["text"] for e in env.events
             if e.get("type") == "chat" and e.get("seq") == f["seq"] and e.get("state") == "streaming"]
    assert shown[-1] == "Here is the idea."                                      # (what the page showed)
    assert f["state"] == "stopped" and f["text"] == "Here is the idea."
    assert env.lib.chat_messages(chat["id"])[-1]["text"] == "Here is the idea."
    assert session.history == [("Explain Bayes", "Here is the idea. (answer was stopped early)")]
    seq = env.svc.send(chat["id"], "Go on from where you stopped.")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert "[You]\nHere is the idea. (answer was stopped early)\n\n=== NEW QUESTION ===" in got[-1]
    assert "Bayes th" not in got[-1] and "<invoke" not in got[-1] and "function_calls" not in got[-1]


def test_claude_is_told_where_it_stopped_without_a_stray_tool_call_s_input(env):  # noqa: F811
    asked = []

    class Cut:
        def alive(self):
            return True

        def ask(self, content, on_text, stop):
            asked.append(content[-1]["text"])
            if len(asked) == 1:
                on_text(STRAY_INPUT)
                return {"text": STRAY_INPUT, "usage": {}, "stopped": True}
            on_text("ok")
            return {"text": "ok", "usage": {}, "stopped": False}
    env.mp.setattr(env.svc, "_session", lambda c: (Cut(), None))
    chat = env.svc.create("c", [DAY1])
    seq = env.svc.send(chat["id"], "Explain Bayes")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert final(env.events, chat["id"], seq)["text"] == "Here is the idea."
    seq2 = env.svc.send(chat["id"], "Go on from where you stopped.")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq2) is not None)
    assert asked[-1].startswith("(You were stopped before you finished your previous answer. It ended here:\n"
                                "\"…Here is the idea.\"\n")
    assert "Bayes th" not in asked[-1] and "<invoke" not in asked[-1]


def test_the_offline_model_stopped_in_a_stray_tool_call_keeps_what_the_page_showed(env):  # noqa: F811
    session = local_llm.LocalSession("Instructions\n\n=== LECTURES ===\n\n# MATH 240\n## Part 1\n[00:00] Bayes.", "k")
    env.mp.setattr(local_llm.LocalSession, "_system", lambda self, question, extra: "SYS")
    env.mp.setattr(local_llm, "think_budget", lambda key, on: 0)
    streamed = threading.Event()

    def generate(msgs, key, max_tokens, on_text, cancel, think=0):
        on_text(STRAY_INPUT)
        streamed.set()
        assert cancel.wait(10)
        raise Cancelled()
    env.mp.setattr(local_llm, "generate", generate)
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain Bayes", streamed)
    assert f["text"] == "Here is the idea."
    assert session.history[-1]["content"] == "(answer was stopped early)\nHere is the idea."


def test_an_answer_stopped_while_it_was_only_a_stray_tool_call_can_be_tried_again(env):  # noqa: F811
    """Stopped while it wrote only a stray tool call (the page showed nothing), the call's input was kept as what it
    wrote: Try again was refused and only Continue offered. Now nothing was written, and Try again asks again."""
    session = ai.ChatGPTSession("SYSTEM")
    streamed, got = threading.Event(), []

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        got.append(blocks[-1]["text"])
        if len(got) > 1:
            on_text("Bayes turns it around.")
            return {"text": "Bayes turns it around.", "usage": {}}
        on_text('<function_calls>\n<invoke name="find_video">\n<parameter name="topic">Bayes th')
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain Bayes", streamed)
    assert f["state"] == "stopped" and f["text"] == "" and session.history == []
    env.svc.retry(chat["id"], f["seq"])                       # (waited for in the library: the stopped answer's
                                                              # final event may be the one found for its seq)
    assert wait_for(lambda: env.lib.chat_messages(chat["id"])[-1]["status"] == "done"
                    and chat["id"] not in env.svc._running)
    msgs = env.lib.chat_messages(chat["id"])
    assert [(m["role"], m["status"], m["text"]) for m in msgs] == [
        ("user", "done", "Explain Bayes"), ("assistant", "done", "Bayes turns it around.")]


@pytest.mark.parametrize("when", ["looking", "going-on"])
def test_a_lookup_a_stopped_chatgpt_answer_never_read_is_not_in_its_conversation(env, when):  # noqa: F811
    """Stopped while a video was looked up (or as it went on from the results with only a block it was still writing),
    ChatGPT's conversation kept the turn that asked for it as a whole one, so it took the lookup for one it had the
    results of. Now that turn is kept as the page keeps the answer, marked as stopped."""
    looked = []

    def run_tool(chat, b, stop):
        looked.append(b)
        if when == "looking":
            env.svc.stop(chat["id"])
        return "find_video \"Bayes\": none fits.", {"action": "find_video", "topic": "Bayes", "videos": []}
    env.mp.setattr(env.svc, "_run_tool", run_tool)
    session, streamed = ai.ChatGPTSession("SYSTEM"), threading.Event()
    asked = 'Let me look.\n```ieustudia\n{"action": "find_video", "topic": "Bayes"}\n```'

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        if "From the app, not the student" not in blocks[-1]["text"]:
            on_text(asked)
            return {"text": asked, "usage": {}}
        on_text('```ieustudia\n{"action": "make", "ki')
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    seq = env.svc.send(chat["id"], "A video on Bayes?")["seq"]
    if when == "going-on":
        assert streamed.wait(10)
        env.svc.stop(chat["id"])
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None and chat["id"] not in env.svc._running)
    assert final(env.events, chat["id"], seq)["text"] == "Let me look." and len(looked) == 1
    assert session.history == [("A video on Bayes?", "Let me look. (answer was stopped early)")]


def test_steer_after_chatgpt_was_stopped_sends_what_it_wrote_once(env):  # noqa: F811
    """Steer right after ChatGPT was stopped: what it wrote went twice, in its conversation (marked) and again as the
    steering message's "It ended here", up to 1,500 characters each. Now once."""
    session = ai.ChatGPTSession("SYSTEM")
    streamed, got = threading.Event(), []

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        got.append(blocks[-1]["text"])
        if len(got) > 1:
            on_text("In short: the prior, updated.")
            return {"text": "In short: the prior, updated.", "usage": {}}
        on_text("Bayes turns P(B|A) around: the prior")
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    env.svc.send(chat["id"], "Explain Bayes")
    assert streamed.wait(10)
    seq = env.svc.steer(chat["id"], "Shorter please")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert got[-1].count("the prior") == 1 and "It ended here" not in got[-1]
    assert "[You]\nBayes turns P(B|A) around: the prior (answer was stopped early)" in got[-1]
    assert got[-1].endswith("=== NEW QUESTION ===\n(I stopped your answer while you were writing it, to redirect it. "
                            "Don't start over and don't repeat what you wrote: take my message below into account and "
                            "go on from where it fits.)\n\nShorter please")


def test_the_offline_model_goes_on_from_the_end_of_a_long_stopped_answer(env):  # noqa: F811
    """An offline answer stopped after about 2,000 characters was kept as its last 1,500 and given again as the first 800
    of those, so "go on" never saw where it stopped (it repeated itself or started over). Now it gets the end, without
    the block it was still writing, the same when the chat is opened again later; and no note about the language (it
    always writes English)."""
    env.mp.setattr(ai, "provider", lambda: "local")
    session = local_llm.LocalSession("Instructions\n\n=== LECTURES ===\n\n# MATH 240\n## Part 1\n[00:00] Bayes.", "k")
    env.mp.setattr(local_llm.LocalSession, "_system", lambda self, question, extra: "SYS")
    env.mp.setattr(local_llm, "think_budget", lambda key, on: 0)
    long = " ".join(f"w{i}" for i in range(450)) + " THE END."
    streamed, seen = threading.Event(), []

    def generate(msgs, key, max_tokens, on_text, cancel, think=0):
        seen.append(msgs)
        if len(seen) > 1:
            on_text("It goes on.")
            return {"text": "It goes on.", "usage": {}}
        on_text(long + '\n```ieustudia\n{"action": "make", "kind": "qu')
        streamed.set()
        assert cancel.wait(10)
        raise Cancelled()
    env.mp.setattr(local_llm, "generate", generate)
    env.mp.setattr(env.svc, "_session", lambda c: (session, None))
    chat = env.svc.create("c", [DAY1])
    f = stopped_answer(env, chat["id"], "Explain Bayes", streamed)
    assert f["text"] == long and len(long) > 2000
    seq = env.svc.send(chat["id"], "Go on from where you stopped.")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    said, asked = seen[-1][-2:]
    assert said["role"] == "assistant" and said["content"].startswith("(answer was stopped early)\n…")
    assert said["content"].endswith("THE END.") and len(said["content"]) <= 800 and "```" not in said["content"]
    assert asked["content"] == "Go on from where you stopped."
    again = local_llm.LocalSession("Instructions", "k")
    again.seed(env.lib.chat_messages(chat["id"])[:2])
    assert again._recent()[-1]["content"] == said["content"]


def test_after_a_stopped_answer_go_on_keeps_its_language():
    """Continue sends its words in the app's language ("Kaldığın yerden devam et." on a Turkish PC), and the chat's
    answers follow the student's: an English chat could go on in Turkish halfway through an answer. Each AI is told
    to go on in the stopped answer's language (Claude's process also where it ended)."""
    told = chat_mod.after_stop_text("", "Kaldığın yerden devam et.")
    assert told == ("(You were stopped before you finished your previous answer. If I ask you to go on, continue from "
                    "there in the language it is written in, without repeating it.)\n\nKaldığın yerden devam et.")
    assert chat_mod.after_stop_text("the prior", "Go on").startswith(
        "(You were stopped before you finished your previous answer. It ended here:\n\"…the prior\"\nIf I ask")
