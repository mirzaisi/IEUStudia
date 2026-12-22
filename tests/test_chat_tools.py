"""The chat's AI knows what the app does and asks it to look things up (w-chat, Dec 2026; fake AI, no YouTube).

The owner's chat of 18 Dec: "is there a good YouTube video for this?" got "I can't look at YouTube myself". Now every
chat's instructions list what the app does and how to ask it for a video (find_video): the answer stops at that
block, the app searches YouTube and checks the videos through their captions (quickvideos), the results go back as
the next turn, and the answer goes on, with the videos under it.
"""

import json

from test_quizme import DAY, env, wait_for  # noqa: F401 - env is a fixture

from studia import chat as chat_mod, quickvideos, videos


class Turns:
    """A chat's AI that answers each turn with the next of ``replies`` and keeps what it got."""

    def __init__(self, replies):
        self.replies, self.got = list(replies), []

    def alive(self):
        return True

    def ask(self, content, on_text, stop):
        self.got.append(content)
        text = self.replies.pop(0)
        on_text(text)
        return {"text": text, "usage": {"input_tokens": 10, "output_tokens": 5}, "stopped": False}


def run(env, chat_id, question, fake):
    env.mp.setattr(env.svc, "_session", lambda chat: (fake, None))
    seq = env.svc.send(chat_id, question)["seq"]
    done = lambda: [e for e in env.events if e.get("type") == "chat" and e["seq"] == seq and e["state"] != "streaming"]  # noqa: E731
    assert wait_for(lambda: done()) and wait_for(lambda: chat_id not in env.svc._running)
    return done()[-1]


CARD = {"video": "abc123def45", "title": "Common emitter amplifier: solved example", "channel": "ALL ABOUT ELECTRONICS",
        "duration_s": 840, "view_count": 250000, "url": "https://www.youtube.com/watch?v=abc123def45&t=120s",
        "start": 123.0, "line": "now let's find the voltage gain with the bypass capacitor", "line_at": 130.0}


def block(a):
    return "\n```ieustudia\n" + json.dumps(a) + "\n```"


def test_every_chat_is_told_what_the_app_does_and_how_to_find_a_video():
    for material in ("lectures", "course", "plain"):
        p = chat_mod.system_prompt(1, "full", False, material=material)
        assert "find_video" in p and "never say you can't" in p
        assert "find_video" not in chat_mod.system_prompt(1, "full", False, material=material, tools=False)


def test_a_video_is_found_checked_and_answered_with_in_the_same_answer(env):  # noqa: F811
    looked = []

    def found(lib, settings, course_id, weeks, topics, lang, progress, cancel):
        looked.append((course_id, [tp["query"] for tp in topics]))
        return {"topics": [{"title": topics[0]["title"], "cards": [CARD], "search_url": "https://y/s"}], "inspected": 4}
    env.mp.setattr(quickvideos, "_found", found)
    chat = env.svc.create("c", [DAY])
    fake = Turns(["Let me find one." + block({"action": "find_video", "topic": "common emitter amplifier solved example"}),
                  "Watch [Common emitter amplifier: solved example](https://www.youtube.com/watch?v=abc123def45&t=120s)."])
    e = run(env, chat["id"], "Is there a good YouTube video for this question?", fake)
    assert looked == [("c", ["common emitter amplifier solved example"])]
    assert e["state"] == "done" and "find_video" not in e["text"]
    assert e["text"].startswith("Let me find one.\n\nWatch [Common emitter")
    results = fake.got[1][0]["text"]                           # the second turn: the app's results, for the AI
    assert "From the app, not the student" in results and "ALL ABOUT ELECTRONICS" in results and "checked 4 videos" in results
    saved = env.lib.chat_messages(chat["id"])[-1]
    assert saved["usage"]["tools"][0]["videos"][0]["url"] == CARD["url"]
    assert saved["usage"]["input_tokens"] == 20                 # (the two requests' usage, added)


def test_youtube_refusing_is_said_with_a_search_link(env):  # noqa: F811
    def refused(*a, **k):
        raise videos.VideoError("YouTube asked to confirm you're not a bot", "bot")
    env.mp.setattr(quickvideos, "_found", refused)
    chat = env.svc.create("c", [DAY])
    fake = Turns([block({"action": "find_video", "topic": "Bayes theorem"}), "YouTube didn't answer; search here."])
    e = run(env, chat["id"], "A video on Bayes?", fake)
    assert "youtube.com/results?search_query=Bayes+theorem" in fake.got[1][0]["text"]
    assert e["text"] == "YouTube didn't answer; search here."
    assert env.lib.chat_messages(chat["id"])[-1]["usage"]["tools"][0]["error"]


def test_a_lookup_is_asked_at_most_twice_and_other_blocks_stay(env):  # noqa: F811
    env.mp.setattr(quickvideos, "_found", lambda *a, **k: {"topics": [{"cards": [], "search_url": "u"}], "inspected": 3})
    chat = env.svc.create("c", [DAY])
    again = block({"action": "find_video", "topic": "Bayes"})
    fake = Turns([again, again, "Done." + again + block({"action": "make", "kind": "quiz", "weeks": [1]})])
    e = run(env, chat["id"], "Find a video", fake)
    assert len(fake.got) == 3 and "none fits" in fake.got[1][0]["text"]
    assert "find_video" not in e["text"] and '"action": "make"' in e["text"]


def test_stop_or_steer_during_a_lookup_never_asks_the_ai_again(env):  # noqa: F811
    """Stop (or Steer) pressed while YouTube was searched: the results still went to the AI as the next turn, so the
    answer went on (and Steer's question waited behind it). Now the answer ends there, stopped, with what it said."""
    import threading

    chat = env.svc.create("c", [DAY])
    for how in ("stop", "steer"):
        inside, release = threading.Event(), threading.Event()

        def found(lib, settings, course_id, weeks, topics, lang, progress, cancel):
            inside.set()
            assert release.wait(10)
            return {"topics": [{"cards": [CARD], "search_url": "u"}], "inspected": 2}
        env.mp.setattr(quickvideos, "_found", found)
        fake = Turns(["Let me look." + block({"action": "find_video", "topic": "Bayes"}), "Never sent."])
        env.mp.setattr(env.svc, "_session", lambda chat: (fake, None))
        seq = env.svc.send(chat["id"], "A video on Bayes?")["seq"]
        assert inside.wait(10) and chat["id"] in env.svc._looking
        if how == "stop":
            env.svc.stop(chat["id"])
            release.set()
        else:
            after = Turns(["Here is the short version."])
            steered = {}
            t = threading.Thread(target=lambda: steered.update(env.svc.steer(chat["id"], "Just explain it")))
            t.start()
            assert wait_for(lambda: env.svc._running[chat["id"]].is_set())
            env.mp.setattr(env.svc, "_session", lambda chat: (after, None))
            release.set()
            t.join(10)
            assert steered.get("seq") and wait_for(lambda: chat["id"] not in env.svc._running)
            assert "It ended here:" in json.dumps(after.got) and "Just explain it" in json.dumps(after.got)
        assert wait_for(lambda: chat["id"] not in env.svc._running)
        assert len(fake.got) == 1                                   # the results never went as a next turn
        msg = next(m for m in env.lib.chat_messages(chat["id"]) if m["seq"] == seq)
        assert msg["status"] == "stopped" and msg["text"] == "Let me look." and "find_video" not in msg["text"]
        assert chat["id"] not in env.svc._looking


def test_stop_after_a_lookup_keeps_what_chatgpt_wrote_since(env):  # noqa: F811
    """ChatGPT stopped while it went on after a video was found: the answer kept only what came before the lookup
    (its session gave back nothing, and the words before stood in for the whole answer). Now all it wrote stays."""
    import threading

    from studia import ai
    from studia.cancel import Cancelled

    env.mp.setattr(quickvideos, "_found", lambda *a, **k: {"topics": [{"cards": [CARD], "search_url": "u"}], "inspected": 2})
    session, streamed = ai.ChatGPTSession("SYSTEM"), threading.Event()

    def request(system, blocks, model, effort, stop, on_text, timeout_s, **k):
        if not streamed.is_set() and "From the app, not the student" not in blocks[-1]["text"]:
            text = "Let me look." + block({"action": "find_video", "topic": "common emitter"})
            on_text(text)
            return {"text": text, "usage": {}}
        on_text("Watch the first one: it solves")
        streamed.set()
        assert stop.wait(10)
        raise Cancelled()
    session.request = request
    env.mp.setattr(env.svc, "_session", lambda chat: (session, None))
    chat = env.svc.create("c", [DAY])
    seq = env.svc.send(chat["id"], "A video on the common emitter?")["seq"]
    assert streamed.wait(10)
    env.svc.stop(chat["id"])
    assert wait_for(lambda: chat["id"] not in env.svc._running)
    msg = next(m for m in env.lib.chat_messages(chat["id"]) if m["seq"] == seq)
    assert msg["status"] == "stopped" and msg["text"] == "Let me look.\n\nWatch the first one: it solves"
    assert msg["usage"]["tools"][0]["videos"][0]["url"] == CARD["url"]           # (the video found stays under it)


def test_a_question_card_is_read_as_an_ai_writes_it_otherwise():
    ask = chat_mod.ask_questions
    want = [{"q": "Which quiz?", "options": ["Quiz 4 (recommended)", "Midterm"], "multi": False}]
    assert ask({"action": "ask", "questions": [{"q": "Which quiz?", "options": ["Quiz 4 (recommended)", "Midterm"]}]}) == want
    assert ask({"action": "ask", "question": "Which quiz?", "choices": [{"label": "Quiz 4 (recommended)"}, {"text": "Midterm"}]}) == want
    assert ask({"action": "ask", "questions": [{"text": "Which quiz?", "options": ["Only one"]}]}) == []   # (one option)
    p = chat_mod.system_prompt(1, "full", False)
    assert "recommend first" in p.replace("you recommend first", "recommend first") and "Ask BEFORE" in p


def test_picks_on_a_card_written_the_other_way_are_kept(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    card = block({"action": "ask", "question": "What do you mean by these?",
                  "choices": [{"label": "The currents I_B, I_C (recommended)"}, {"label": "The notes list"}]})
    e = run(env, chat["id"], "Bunlar tam olarak ne?", Turns(["Two readings:" + card]))
    fake = Turns(["The currents are..."])
    env.mp.setattr(env.svc, "_session", lambda chat: (fake, None))
    got = env.svc.send(chat["id"], "The currents I_B, I_C", {"seq": e["seq"], "i": 0, "picks": [["The currents I_B, I_C"]]})
    assert got["answered"]["answered"] == {"0": [["The currents I_B, I_C"]]}
    assert wait_for(lambda: chat["id"] not in env.svc._running)