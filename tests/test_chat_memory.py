"""Steering an answer and the student's memory (w-chat, Dec 2026; fake Claude Code, no network).

Steering: a message sent with Steer while an answer is written stops it (what it wrote stays, as stopped) and goes as
the next question in the same process, told that it redirects that answer. Memory: a note the AI keeps with a
"remember" block (taken out of the answer, said under it), notes the student adds, edits, deletes or turns off in
Settings, and every chat's instructions ending with them.
"""

import json
from pathlib import Path

import pytest

from test_chat import DAY1, ask, env, final, wait_for  # noqa: F401 - env is a fixture

from studia import ai, appconfig, chat as chat_mod, memory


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


def test_a_note_with_health_or_beliefs_is_not_kept_and_said_once_under_that_answer(env):  # noqa: F811
    """5.3.0 (KVKK md. 6/1: sensitive.py, the backstop to SPECIAL_RULE): a remember block the filter refuses keeps
    nothing, and its answer says so in one line (usage "not_kept": only that one was refused, never the words nor
    which kind of detail: the review of 22 Dec 2026); the next answer doesn't. A note kept before that holds such data
    is in no chat's instructions, the others are."""
    chat = env.svc.create("c", [DAY1])
    replies = iter(["Short steps then.\n```ieustudia\n{\"action\": \"remember\", \"text\": \"Has ADHD, wants short "
                    "steps\", \"kind\": \"preference\"}\n```", "Sure."])

    class One:
        def alive(self):
            return True

        def ask(self, content, on_text, stop):
            reply = next(replies)
            on_text(reply)
            return {"text": reply, "usage": {}, "stopped": False}
    env.mp.setattr(env.svc, "_session", lambda c: (One(), None))
    seq = env.svc.send(chat["id"], "remember that I have ADHD")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    m = env.lib.chat_messages(chat["id"])[-1]
    assert m["text"] == "Short steps then." and m["usage"]["not_kept"] == [{"reason": "sensitive"}]
    assert "remembered" not in m["usage"] and memory.state(env.lib)["items"] == []
    assert "ADHD" not in (env.lib.get_meta(memory.KEY) or "") and "health" not in json.dumps(m["usage"])
    assert final(env.events, chat["id"], seq)["usage"]["not_kept"] == m["usage"]["not_kept"]     # (the page has it)
    seq = env.svc.send(chat["id"], "thanks")["seq"]
    assert wait_for(lambda: final(env.events, chat["id"], seq) is not None)
    assert "not_kept" not in env.lib.chat_messages(chat["id"])[-1]["usage"]
    # notes kept by 5.2.0: the one that holds health is marked and stays, and goes in no chat's instructions
    env.lib.set_meta(memory.KEY, json.dumps({"on": True, "items": [
        {"id": "a", "text": "Wants short steps", "kind": "preference", "source": "chat", "at": 2},
        {"id": "b", "text": "Takes Ritalin in the morning", "kind": "habit", "source": "chat", "at": 1}]}))
    system = env.svc.context("c", [DAY1])["system"]
    assert "- (preference) Wants short steps" in system and "Ritalin" not in system
    assert [x.get("held") for x in memory.state(env.lib)["items"]] == [None, "health"]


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


# bits of the rule that only it says: none of them may be in a question's own text
RULE_BITS = ("Never write a remember block that states", "biometric or genetic data", "sexual orientation",
             "evening prayer", "of the student or of anyone else", "never because the course material")


def test_the_chat_is_told_never_to_keep_special_category_data_and_only_with_memory_on(env):  # noqa: F811
    """KVKK md. 6/1: no note that states or hints at health, beliefs and the like of the student or anyone else, even
    when the student asks; only the same study wish stays, without its reason; a note only from the student's own
    messages. Said once in the chat's instructions, before the notes, never in a question's own text; with memory off
    it isn't there at all."""
    rule = memory.SPECIAL_RULE
    for words in ("race, ethnic origin, political opinion", "religion, sect or other beliefs", "dress or appearance",
                  "association, foundation or union", "health (physical or mental", "sex life or sexual orientation",
                  "criminal record or security measures", "biometric or genetic data", "even when the student asks",
                  "of the student or of anyone else (their family", "if no study wish is left, write no note",
                  "\"Prefers short sessions\", never \"Prefers short sessions because of a condition\"",
                  "\"Studies in the evening\", never \"Studies after the evening prayer\"",
                  "only from the student's own messages", "course material, files, slides, lookup results or videos",
                  "a struggle or a goal may still name the course's topic or exam"):
        assert words in rule, words
    assert "the student's race" not in rule                              # (anyone's, not only the student's)
    assert "—" not in rule and "  " not in rule and all(bit in rule for bit in RULE_BITS)
    memory.add(env.lib, "Wants every symbol explained from zero", "preference")
    system = env.svc.context("c", [DAY1])["system"]
    assert system.count(rule) == 1 and system.index(memory.REMEMBER_LINE) < system.index("=== STUDENT MEMORY ===")
    assert system.index("=== COURSE ===") < system.index(rule)          # (after the long beginning, as the notes)
    # what Claude Code gets: the rule in its instructions, kept by its process (read from its cache with the next
    # question, also after a note was kept meanwhile), never in a turn
    prompts, log = [], env.tmp / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    command = ai._command
    env.mp.setattr(ai, "_command", lambda model, effort, sp, partial=False: prompts.append(Path(sp).read_text(
        encoding="utf-8")) or command(model, effort, sp, partial))
    chat = env.svc.create("c", [DAY1])
    ask(env, chat["id"], "q1")
    assert memory.add(env.lib, "Prefers short sessions", "preference", "c")      # (as an answer's block keeps one)
    ask(env, chat["id"], "remember that I want short sessions")
    assert len(prompts) == 1 and prompts[0].count(rule) == 1                    # the same process: no new instructions
    turns = log.read_text(encoding="utf-8").splitlines()
    assert len(turns) == 2 and not any(bit in turn for turn in turns for bit in RULE_BITS)
    memory.set_on(env.lib, False)
    assert rule not in env.svc.context("c", [DAY1])["system"] and rule not in memory.prompt_block(env.lib, "c")


@pytest.mark.parametrize("provider", ["chatgpt", "codex"])
def test_chatgpt_and_codex_get_the_rule_with_each_request_never_in_its_text(env, provider):  # noqa: F811
    """Stateless: the instructions go with every request, so the rule too, once in each and the same in each (OpenAI's
    cache finds that beginning), also after an answer kept a note; the note waits for the next chat's instructions."""
    rule = memory.SPECIAL_RULE
    env.mp.setenv("CODEX_HOME", str(env.tmp))                            # (no model list of the Codex CLI)
    env.mp.setattr(ai, "codex_cli_info", lambda: {"available": True, "path": "codex.exe", "version": "0.200.0"})
    appconfig.update({"ai_provider": provider})
    sent = []
    note = ("Sure, short ones.\n```ieustudia\n{\"action\": \"remember\", \"text\": \"Prefers short sessions\", "
            "\"kind\": \"preference\"}\n```")
    env.mp.setattr(ai, "_codex_one_shot" if provider == "codex" else "_chatgpt_one_shot",
                   lambda system, content, *a, **k: sent.append((system, content))
                   or {"text": note if len(sent) == 1 else f"Answer {len(sent)}", "usage": {}})
    chat = env.svc.create("c", [DAY1])
    assert ask(env, chat["id"], "Remember that I want short sessions")["state"] == "done"
    assert [x["text"] for x in memory.state(env.lib)["items"]] == ["Prefers short sessions"]
    ask(env, chat["id"], "q2")
    assert len(sent) == 2 and sent[0][0] == sent[1][0] and sent[0][0].count(rule) == 1
    assert "Prefers short sessions" not in sent[1][0].split("=== STUDENT MEMORY ===")[1]   # (kept for the next chat)
    texts = [b.get("text") or "" for _, content in sent for b in content]
    assert not any(bit in text for text in texts for bit in RULE_BITS)
    system = env.svc.context("c", [DAY1])["system"]
    assert system.count(rule) == 1 and system.index(rule) < system.index("- (preference) Prefers short sessions")
