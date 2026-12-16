"""The chat makes what it is clearly asked for (rs-chat, 5.0): the prompt's "now" for a clear request and up to three
suggestions otherwise; a "now" block is claimed once in the saved answer (the page starts its job only then), never in
an older answer, a stopped one, one without "now" or a second time; the empty chat's examples (fake AI, no network)."""

import json

from test_quizme import DAY, FakeSession, ask, env  # noqa: F401 - env is a fixture

from studia import chat as chat_mod

NOW = {"action": "video_plan", "now": True, "focus": "Quiz 3", "weeks": [3, 9, 10], "topics": ["Diode clampers"],
       "hard": "clamper direction", "minutes": 60}


def block(a):
    return "\n```ieustudia\n" + json.dumps(a) + "\n```"


def test_the_prompt_starts_clear_requests_and_suggests_otherwise():
    text = chat_mod.system_prompt(1, "full", False)
    assert "you never start anything yourself" not in text                 # (lifted for clear requests only)
    assert 'write exactly ONE block for it with "now": true' in text and "the app starts it at once" in text
    assert "from the whole conversation and COURSE" in text and '"hard"' in text and '"minutes"' in text
    assert "up to 3 blocks" in text and 'without "now"' in text
    assert "never say that you started, made or saved anything unless you wrote \"now\": true" in text
    assert "the full plan for that quiz or exam and its weeks" in text and '"quick": true' in text
    # (unsure which exam or weeks: asked with a question card since r4-chat, its options from COURSE)
    assert 'ask with one "ask" block' in text and "no notes, warnings or lists" in text
    assert '"now" goes only with video_plan, prep_pack and make' in text


def test_a_now_block_is_claimed_once_and_keeps_what_was_started(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e, _ = ask(env, chat["id"], "Make a video study plan for this", "Starting it." + block(NOW))
    assert e["usage"]["acts"] == 2 and e["usage"]["all_weeks"] is True
    seq = e["seq"]
    assert env.svc.act(chat["id"], seq, 1, {"state": "started", "id": "p1"}) == {"claimed": False}    # (no such block)
    first = env.svc.act(chat["id"], seq, 0)
    assert first["claimed"] and first["started"] == {"0": {"state": "starting"}}
    assert env.svc.act(chat["id"], seq, 0) == {"claimed": False}            # a redraw, a reload, a second window
    rec = {"state": "started", "id": "p1", "values": {"kind": "videos", "focus": "Quiz 3", "weeks": [3, 9, 10], "minutes": 60}}
    kept = env.svc.act(chat["id"], seq, 0, rec)
    assert kept["started"]["0"] == rec
    saved = env.lib.chat_messages(chat["id"])[-1]["usage"]
    assert saved["started"]["0"]["id"] == "p1" and saved["acts"] == 2           # (the answer's other marks stay)
    assert env.svc.act(chat["id"], seq, 0) == {"claimed": False}


def test_only_the_last_finished_answer_with_now_can_be_claimed(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e1, _ = ask(env, chat["id"], "Make a video plan for Quiz 3", "Starting it." + block(NOW))
    e2, _ = ask(env, chat["id"], "Thanks", "Good luck!")
    assert env.svc.act(chat["id"], e1["seq"], 0) == {"claimed": False}       # an older answer (an old chat reopened)
    e3, _ = ask(env, chat["id"], "Which weeks?", "Weeks 3, 9, 10." + block({**NOW, "now": False}))
    assert env.svc.act(chat["id"], e3["seq"], 0) == {"claimed": False}       # a suggestion: pressed, never started
    e4, _ = ask(env, chat["id"], "Make a cheatsheet", "Here." + block({"action": "get_ready", "now": True}))
    assert env.svc.act(chat["id"], e4["seq"], 0) == {"claimed": False}       # ("now" only with what makes something)
    assert env.svc.act(chat["id"], e4["seq"], 1) == {"claimed": False}       # (no such block)


def test_make_it_claims_an_older_or_half_started_answer_once(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e1, _ = ask(env, chat["id"], "Make a video plan for Quiz 3", "Starting it." + block(NOW))
    ask(env, chat["id"], "Thanks", "Good luck!")
    seq = e1["seq"]
    assert env.svc.act(chat["id"], seq, 0) == {"claimed": False}               # (by itself: no, not the last answer)
    assert env.svc.act(chat["id"], seq, 0, None, True)["claimed"]              # its line's "Make it": yes
    assert env.svc.act(chat["id"], seq, 0, None, True)["claimed"]              # (left half-started: again)
    env.svc.act(chat["id"], seq, 0, {"state": "started", "id": "p1"})
    assert env.svc.act(chat["id"], seq, 0, None, True) == {"claimed": False}   # started: never twice
    e3, _ = ask(env, chat["id"], "Which weeks?", "Weeks 3, 9, 10." + block({**NOW, "now": False}))
    assert env.svc.act(chat["id"], e3["seq"], 0, None, True) == {"claimed": False}    # (only a "now" block)


def test_change_on_a_line_never_started_keeps_its_job_and_make_it_cannot_start_another(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e1, _ = ask(env, chat["id"], "Make a video plan for Quiz 3", "Starting it." + block(NOW))
    ask(env, chat["id"], "Thanks", "Good luck!")                  # (it came while the app was closed: never claimed)
    seq = e1["seq"]
    rec = {"state": "started", "id": "p2", "values": {"kind": "videos", "focus": "Quiz 3"}}
    kept = env.svc.act(chat["id"], seq, 0, rec)                   # its line's Change made p2
    assert kept["claimed"] and kept["started"] == {"0": rec}
    saved = next(m for m in env.lib.chat_messages(chat["id"]) if m["seq"] == seq)
    assert saved["usage"]["started"]["0"]["id"] == "p2"
    assert env.svc.act(chat["id"], seq, 0, None, True) == {"claimed": False}   # after a reload: no second job
    e3, _ = ask(env, chat["id"], "Which weeks?", "Weeks 3, 9, 10." + block({**NOW, "now": False}))
    assert env.svc.act(chat["id"], e3["seq"], 0, rec) == {"claimed": False}    # (a suggestion has no line)


def test_a_long_record_is_shortened_and_kept(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e, _ = ask(env, chat["id"], "Make a video study plan for this", "Starting it." + block(NOW))
    assert env.svc.act(chat["id"], e["seq"], 0)["claimed"]
    rec = {"state": "started", "id": "p1", "values": {"kind": "videos", "topics": "Diodes, " * 2000, "hard": "x" * 5000,
                                                     "focus": "Quiz 3", "weeks": [3, 9, 10]}}
    kept = env.svc.act(chat["id"], e["seq"], 0, rec)["started"]["0"]
    assert len(json.dumps(kept)) <= 4000
    assert kept["id"] == "p1" and kept["state"] == "started" and kept["values"]["focus"] == "Quiz 3"
    assert kept["values"]["weeks"] == [3, 9, 10] and kept["values"]["topics"].startswith("Diodes, ")
    assert env.lib.chat_messages(chat["id"])[-1]["usage"]["started"]["0"]["id"] == "p1"
    assert env.svc.act(chat["id"], e["seq"], 0) == {"claimed": False}


def test_a_stopped_answer_starts_nothing(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])

    class Stopped(FakeSession):
        def ask(self, content, on_text, stop):
            on_text(self.answer)
            return {"text": self.answer, "usage": {}, "stopped": True}

    fake = Stopped("Starting it." + block(NOW))
    env.mp.setattr(env.svc, "_session", lambda c: (fake, None))
    seq = env.svc.send(chat["id"], "Make a video plan for this")["seq"]
    from test_quizme import wait_for
    assert wait_for(lambda: chat["id"] not in env.svc._running)
    assert env.lib.chat_messages(chat["id"])[-1]["status"] == "stopped"
    assert env.svc.act(chat["id"], seq, 0) == {"claimed": False}


def test_an_answer_without_blocks_has_no_acts_mark(env):  # noqa: F811
    chat = env.svc.create("c", [DAY])
    e, _ = ask(env, chat["id"], "What is Bayes?", "A rule.")
    assert "acts" not in e["usage"] and "started" not in e["usage"]
