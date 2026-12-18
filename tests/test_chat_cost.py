"""What a chat sends again, and when (w-chat, Dec 2026; fake Claude Code, fake ChatGPT, no network).

The owner's whole-course chat of 18 Dec started a new Claude Code process, which writes the whole chat (~620k tokens) to
the prompt cache again, for a reasoning level changed in its box (three times), a screenshot added, and after a plan made
in the app had changed COURSE (which came before the lectures). These pin the fixes, and print what they save
(``pytest -s``): a level and a small file are taken by the live process, COURSE goes last, and a long conversation sent
again is compacted (chatcompact).
"""

import json
import os

from test_chat import DAY1, DAY2, ask, env  # noqa: F401 - env is a fixture

from studia import ai, chat as chat_mod, chatfiles
from studia.chat import replay_text
from studia.chatcompact import compact, lean


def test_a_new_level_is_taken_by_the_live_process(env):  # noqa: F811
    chat = env.svc.create("c", [DAY1], level="high")
    ask(env, chat["id"], "First")
    first = env.svc._live[chat["id"]]
    env.svc.update(chat["id"], {"effort": "low"})
    e = ask(env, chat["id"], "Second")
    assert env.svc._live[chat["id"]] is first and first.effort == "low"
    assert e["text"].startswith("Answer 2 (images 0, replay False")      # (the same process: no replay)


def test_a_level_an_older_claude_code_refuses_starts_a_new_process(env):  # noqa: F811
    env.mp.setenv("FAKE_CLAUDE_NO_EFFORT", "1")
    chat = env.svc.create("c", [DAY1], level="high")
    ask(env, chat["id"], "First")
    env.svc.update(chat["id"], {"effort": "low"})
    assert ask(env, chat["id"], "Second")["text"].startswith("Answer 1 (images 0, replay True")


def test_haiku_starts_a_new_process_for_a_new_level(env):  # noqa: F811
    chat = env.svc.create("c", [DAY1], model="haiku", level="low")
    ask(env, chat["id"], "First")
    env.svc.update(chat["id"], {"effort": "high"})
    assert ask(env, chat["id"], "Second")["text"].startswith("Answer 1 (images 0, replay True")


def test_a_small_file_added_goes_with_the_next_question(env, tmp_path):  # noqa: F811
    log = tmp_path / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    chat = env.svc.create("c", [DAY1])
    ask(env, chat["id"], "First")
    first = env.svc._live[chat["id"]]
    note = tmp_path / "my notes.txt"
    note.write_text("Thevenin: open-circuit voltage, then the resistance seen.", encoding="utf-8")
    chatfiles.add(chat["id"], note, "my notes.txt")
    e = ask(env, chat["id"], "What do my notes say?")
    assert env.svc._live[chat["id"]] is first and e["text"].startswith("Answer 2 (images 0, replay False")
    sent = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    texts = " ".join(b.get("text", "") for b in sent)
    assert "just added these files" in texts and "open-circuit voltage" in texts
    q = env.lib.chat_messages(chat["id"])[-2]
    assert [f["name"] for f in q["usage"]["files"]] == ["my notes.txt"]
    assert [f["name"] for f in q["usage"]["sent"]["files"]] == ["my notes.txt"]     # (said under the question)
    # a file removed: a new process, which reads the chat as it is now
    chatfiles.remove(chat["id"], chatfiles.ids(chat["id"])[0])
    assert ask(env, chat["id"], "And now?")["text"].startswith("Answer 1 (images 0, replay True")


def test_course_goes_after_the_lectures_so_a_change_keeps_the_cached_beginning(env):  # noqa: F811
    briefs = iter(["COURSE v1: Quiz 3 on 12 Dec.", "COURSE v2: Quiz 3 on 12 Dec. Made: a video plan."])
    env.mp.setattr(chat_mod, "course_brief", lambda *a, **k: next(briefs))
    a = env.svc.context("c", [DAY1, DAY2])["system"]
    b = env.svc.context("c", [DAY1, DAY2])["system"]
    same = os.path.commonprefix([a, b])
    old = min(a.index(x) for x in ("=== COURSE SLIDES ===", "=== LECTURES ===") if x in a)   # (where COURSE was)
    print(f"\n[cost] a COURSE change: {len(same)} of {len(a)} chars stay the same "
          f"(before: {old}, COURSE came before the lectures)")
    # (everything up to COURSE's own words: only COURSE and the memory after it are written to the cache again)
    assert a.index("=== LECTURES ===") < a.index("=== COURSE ===") < len(same) and len(same) > old


SVG = "```svg\n<svg viewBox='0 0 10 10'>" + "<line x1='1' y1='2' x2='3' y2='4'/>" * 120 + "</svg>\n```"


def _long_chat(n=28):
    msgs = []
    for i in range(n):
        msgs.append({"role": "user", "text": f"Question {i} about h_ie and the Q point?", "status": "done"})
        msgs.append({"role": "assistant", "status": "done",
                     "text": f"Answer {i}. Look at the figure. " + SVG
                     + "Explained step by step with the lecture's letters. " * 120
                     + '\n```ieustudia\n{"action": "make", "kind": "quiz", "weeks": [11]}\n```'})
    return msgs


def test_a_long_conversation_sent_again_is_compacted():
    msgs = _long_chat()
    before = sum(len(m["text"]) + 12 for m in msgs)                       # (the whole conversation, as it was)
    after = len(replay_text(msgs))
    print(f"\n[cost] a new process's replay of 28 questions: {before // 1000}k chars before, {after // 1000}k after "
          f"(~{before // 3100}k -> ~{after // 3100}k tokens)")
    text = replay_text(msgs)
    assert after < before * 0.35
    assert "Question 0 about" in text and "Question 27 about" in text      # every question stays
    assert text.count("<svg") == 6 and "[a drawing]" in text               # (the latest six answers whole)
    assert "[app action: make]" in lean(msgs[1]["text"]) and "(shortened)" in text
    assert compact([("q", "a")]) == [("q", "a")] and lean("x\n" + SVG + "\ny") == "x\n[a drawing]\ny"


def test_chatgpt_keeps_a_digest_of_the_turns_it_drops_and_sends_drawings_once():
    s = ai.ChatGPTSession("SYSTEM", "gpt", "low")
    sent = []

    def fake(system, blocks, *a, **k):
        sent.append(blocks[-1]["text"])
        return {"text": f"Answer {len(sent)}. " + "Long explanation. " * 100 + SVG, "usage": {}}
    s.request = fake
    for i in range(20):
        s.ask([{"type": "text", "text": f"Question {i}: the student knows nothing, explain every symbol"}])
    last = sent[-1]
    old = sum(len(q) + len(a) + 20 for q, a in s.history)                  # (as it went before: the turns whole)
    print(f"\n[cost] ChatGPT's 20th question: {len(last) // 1000}k chars of conversation (before: ~{old // 1000}k, "
          f"and the first questions were forgotten)")
    assert "=== EARLIER IN THIS CHAT (shortened) ===" in last and "Question 0: the student knows nothing" in last
    assert last.count("<svg") == 2 and len(last) < old
    s.use_cache_key("chat-1")
    assert s._extra["cache_key"].startswith("ieustudia-chat-") and s._extra["cache_key"] != \
        ai.ChatGPTSession("SYSTEM")._extra["cache_key"]
