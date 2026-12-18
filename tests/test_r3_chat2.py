"""5.0.1's chat round after the audit (r3-chat2): Teach me this chats get the app's abilities and the student's memory,
short questions get short answers, the citation forms that stayed plain text become chips, the chat's own notices
and the toasts get a close, an unclear guess reads as a warning on the lecture page and in the player, and Home lays
out well with Ask open beside it. Fake Claude for the chats; the page (index.html with its made-up data) in Edge."""

import pytest
from edge_page import browser, run
from test_teach import DAY1, DAY2, env  # noqa: F401 - env is a fixture

from studia import ai, memory, teach
from studia import chat as chat_mod


# ------------------------------------------------------------------ 1. Teach me this has what a course chat has
def _teach_chat(env):  # noqa: F811
    big = env.svc.create("c", [DAY1, DAY2], model="sonnet")
    r = env.svc.teach_start({"text": "KVL [L2 P1 06:40] [Week01.pdf p.3]", "chat_id": big["id"]}, title="KVL")
    return env.lib.get_chat(r["chat"]["id"])


def test_a_teach_chat_is_told_what_the_app_does_its_lookups_and_its_memory(env):  # noqa: F811
    memory.add(env.lib, "Wants every symbol explained from zero", "preference")
    c = _teach_chat(env)
    kept = c["scope"]["teach"]["system"]
    system = env.svc._teach_ctx(c["scope"]["teach"], "sonnet", "c")["system"]
    for line in (chat_mod.TEACH_CAN_LINE, chat_mod.LOOKUP_LINE, chat_mod.ASK_LINE.format(course=""),
                 memory.REMEMBER_LINE):
        assert line in system
    assert "find_video" in system and "never say you can't" in system and '"action": "ask"' in system
    # the app's lines right after its rules, before its material (every Teach chat starts the same); the memory last
    rules = system.index(chat_mod.TEACH_RULES_END)
    assert rules < system.index(chat_mod.TEACH_CAN_LINE) < system.index("[Week01.pdf p.3]")
    assert system.rstrip().endswith("Wants every symbol explained from zero")
    assert system.replace("\n" + chat_mod.teach_lines(False), "").startswith(kept)      # what is kept stays as it was
    # its size, said before it starts, counts them too
    assert c["scope"]["teach"]["tokens"] >= ai.text_tokens(system, ai.chars_per_token())


def test_an_older_teach_chat_gets_them_too_and_the_offline_model_only_the_question_card():
    old = "You are a patient tutor.\n\nMATERIAL"
    s = chat_mod.teach_system(old, local=False, memo="=== STUDENT MEMORY ===")
    assert s.startswith(old) and chat_mod.TEACH_CAN_LINE in s and s.endswith("=== STUDENT MEMORY ===")
    local = chat_mod.teach_system(teach.SYSTEM.format(screens="", cite="[P1 00:10]") + "\n\nMATERIAL", local=True)
    assert "find_video" not in local and chat_mod.TEACH_CAN_LINE not in local
    assert chat_mod.ASK_LINE.format(course="") in local and local.endswith("MATERIAL")


def test_a_teach_chat_runs_the_lookups_it_asks_for(env, monkeypatch):  # noqa: F811
    """The lookups were already run for any chat's answer (ChatService._use_tools): a Teach chat's too."""
    c = _teach_chat(env)
    asked = []
    monkeypatch.setattr(env.svc, "_run_tool", lambda chat, b, stop: asked.append((chat["id"], b["action"]))
                        or ("find_video: none", {"action": b["action"], "videos": []}))

    class Session:
        def ask(self, content, on_text, stop):
            return {"text": "Here it is.", "usage": {}, "stopped": False}
    monkeypatch.setattr(env.svc, "_sent", lambda *a: None)
    res, used = env.svc._use_tools(c, Session(), {"text": 'One moment.\n```ieustudia\n{"action": "find_video", '
                                                  '"topic": "ohms law"}\n```', "usage": {}, "stopped": False},
                                   lambda s: None, __import__("threading").Event(), None)
    assert asked == [(c["id"], "find_video")] and res["text"].endswith("Here it is.") and used


# ------------------------------------------------------------------ 5. short questions, short answers
@pytest.mark.parametrize("material", ["lectures", "course", "plain"])
def test_a_one_line_question_is_answered_in_a_few_plain_sentences(material):
    text = chat_mod.system_prompt(3, "course", False, material=material)
    line = chat_mod.SIZE_LINE
    assert line in text
    assert "a one-line question" in line and "1 to 4 plain sentences" in line
    assert "no headings, no bold titles and no closing summary" in line
    assert "\"What does KVL say?\" gets two sentences" in line                 # an example of the short case
    assert "Use headings only in a long explanation the student asked for" in line
    assert "—" not in line and "  " not in line


def test_the_size_rule_stays_small():
    assert ai.text_tokens(chat_mod.SIZE_LINE, ai.chars_per_token()) < 260       # (~245: in the cached part)
