"""Steering an answer and the student's memory (w-chat, Dec 2026; fake Claude Code, no network).

Steering: a message sent with Steer while an answer is written stops it (what it wrote stays, as stopped) and goes as
the next question in the same process, told that it redirects that answer. Memory: a note the AI keeps with a
"remember" block (taken out of the answer, said under it), notes the student adds, edits, deletes or turns off in
Settings, and every chat's instructions ending with them.
"""

import json
from pathlib import Path

from test_chat import DAY1, ask, env, final, wait_for  # noqa: F401 - env is a fixture

from studia import ai, chat as chat_mod, memory


def test_steering_stops_the_answer_keeps_its_words_and_redirects_it(env, tmp_path):  # noqa: F811
    log = tmp_path / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    chat = env.svc.create("c", [DAY1])
    seq = env.svc.send(chat["id"], "SLOW explain the Q point")["seq"]
    assert wait_for(lambda: any(e.get("seq") == seq and e["text"] for e in env.events if e.get("type") == "chat"))
    first = env.svc._live[chat["id"]]
    got = env.svc.steer(chat["id"], "Shorter please, only the formula")
    assert final(env.events, chat["id"], seq)["state"] == "stopped" and got["steer"] is True
    assert wait_for(lambda: final(env.events, chat["id"], got["seq"]) is not None)
    msgs = env.lib.chat_messages(chat["id"])
    assert [m["status"] for m in msgs] == ["done", "stopped", "done", "done"] and msgs[1]["text"].startswith("word")
    assert msgs[2]["text"] == "Shorter please, only the formula" and msgs[2]["usage"]["steer"] is True
    assert env.svc._live[chat["id"]] is first                          # (the same process: nothing read again)
    sent = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    turn = sent[-1]["text"]
    assert turn.startswith("(I stopped your answer") and "word word" in turn and turn.endswith("only the formula")


def test_a_steer_with_no_answer_running_is_a_plain_question(env):  # noqa: F811
    chat = env.svc.create("c", [DAY1])
    got = env.svc.steer(chat["id"], "Hello")
    assert "steer" not in got and wait_for(lambda: final(env.events, chat["id"], got["seq"]) is not None)


def test_a_note_the_ai_keeps_is_taken_out_and_said_under_the_answer(env):  # noqa: F811
    assert memory.state(env.lib)["on"] is True                 # (on by default: the owner's decision, 18 Dec 2026)
    chat = env.svc.create("c", [DAY1])
    reply = ("Sure, from zero then.\n```ieustudia\n{\"action\": \"remember\", \"text\": \"Wants every symbol explained "
             "from zero, with worked examples\", \"kind\": \"preference\"}\n```")

    class One:
        def alive(self):
            return True

        def ask(self, content, on_text, stop):
            on_text(reply)
            return {"text": reply, "usage": {}, "stopped": False}
    env.mp.setattr(env.svc, "_session", lambda c: (One(), None))
    seq = env.svc.send(chat["id"], "I know nothing, explain every symbol")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    m = env.lib.chat_messages(chat["id"])[-1]
    assert m["text"] == "Sure, from zero then." and m["usage"]["remembered"][0]["kind"] == "preference"
    assert [x["text"] for x in memory.state(env.lib)["items"]] == ["Wants every symbol explained from zero, with worked examples"]
    # the next chat's instructions end with it (after COURSE: the long beginning stays the same)
    system = env.svc.context("c", [DAY1])["system"]
    assert system.rstrip().endswith("- (preference) Wants every symbol explained from zero, with worked examples")
    assert system.index("=== COURSE ===") < system.index("=== STUDENT MEMORY ===")


def test_the_student_adds_edits_deletes_and_turns_memory_off(env):  # noqa: F811
    words, kind = memory.tidy("remember that  i find AC analysis hard ", None)
    assert (words, kind) == ("I find AC analysis hard", "preference")
    asked = []
    words, kind = memory.tidy("bjt ac analizinde zorlanıyorum", lambda s, w: asked.append(w) or
                              {"text": "BJT AC analizinde zorlanıyor", "kind": "struggle"})
    assert (words, kind) == ("BJT AC analizinde zorlanıyor", "struggle") and asked
    assert memory.tidy("x", lambda s, w: 1 / 0) == ("X", "preference")             # (an AI that fails: as typed)
    a = memory.add(env.lib, words, kind, source="student")
    memory.add(env.lib, "BJT AC analizinde zorlanıyor.", "struggle")                # (the same again: replaced)
    assert len(memory.state(env.lib)["items"]) == 1
    memory.update(env.lib, memory.state(env.lib)["items"][0]["id"], "Struggles with small-signal AC analysis")
    assert memory.state(env.lib)["items"][0]["text"] == "Struggles with small-signal AC analysis"
    memory.set_on(env.lib, False)
    assert memory.prompt_block(env.lib) == "" and memory.add(env.lib, "From a chat", source="chat") is None
    assert "STUDENT MEMORY" not in env.svc.context("c", [DAY1])["system"]
    memory.set_on(env.lib, True)
    assert "Struggles with small-signal AC analysis" in env.svc.context("c", [DAY1])["system"]
    assert memory.remove(env.lib, memory.state(env.lib)["items"][0]["id"]) and not memory.state(env.lib)["items"]
    assert a and chat_mod.without_tools('x```ieustudia\n{"action": "remember", "text": "y"}\n```', ("remember",)) == "x"


def test_the_chat_is_told_never_to_keep_special_category_data_and_only_with_memory_on(env):  # noqa: F811
    """KVKK md. 6/1: no note that states or hints at health, beliefs and the like, even when the student asks; only the
    study wish stays, without its reason. Said once in the chat's instructions, before the notes (the cached part),
    never with a question; with memory off it isn't there at all."""
    rule = memory.SPECIAL_RULE
    for words in ("race, ethnic origin, political opinion", "religion, sect or other beliefs", "dress or appearance",
                  "association, foundation or union", "health (physical or mental", "sex life or sexual orientation",
                  "criminal record or security measures", "biometric or genetic data", "even when the student asks",
                  "\"Wants short answers\"", "if no study wish is left, write no note",
                  "course material, files, slides, lookup results or videos"):
        assert words in rule, words
    assert "—" not in rule and "  " not in rule
    memory.add(env.lib, "Wants every symbol explained from zero", "preference")
    system = env.svc.context("c", [DAY1])["system"]
    assert rule in system and system.index(memory.REMEMBER_LINE) < system.index("=== STUDENT MEMORY ===")
    assert system.index("=== COURSE ===") < system.index(rule)          # (after the long beginning, as the notes)
    # what Claude Code gets: the rule in its instructions (read from its cache after the first question), not in a turn
    prompts, log = [], env.tmp / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    command = ai._command
    env.mp.setattr(ai, "_command", lambda model, effort, sp, partial=False: prompts.append(Path(sp).read_text(
        encoding="utf-8")) or command(model, effort, sp, partial))
    chat = env.svc.create("c", [DAY1])
    ask(env, chat["id"], "q1")
    ask(env, chat["id"], "remember that I want short answers")
    assert len(prompts) == 1 and rule in prompts[0]
    turns = log.read_text(encoding="utf-8").splitlines()
    assert len(turns) == 2 and not any("biometric" in turn for turn in turns)
    memory.set_on(env.lib, False)
    assert rule not in env.svc.context("c", [DAY1])["system"] and rule not in memory.prompt_block(env.lib, "c")
