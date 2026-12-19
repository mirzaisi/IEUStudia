"""5.0.2's fixes from the 5.0.1 review of the chat (Dec 2026): files added to a chat whose Claude process is live go
with the next question only when they go whole (one cut short, or a second one left with no room, starts a new process
as before 5.0.1), files waiting after a Stop are not lost when another is added, and a note from a chat never replaces
the student's own note, while one it replaced comes back with Undo. Uses the fake Claude Code (fake_claude.py)."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from studia import ai, memory
from studia import chat as chat_mod
from studia.api import Api
from test_chat import DAY1, FAKE, ask, env, final, wait_for  # noqa: F401 - the chat fixture (fake Claude Code)
from test_chatfiles import image_blocks, png, send  # noqa: F401 - pictures without drawing them


def lines(marker, n):
    return ("\n".join(f"{marker} line {i}: the lab report is due on Friday." for i in range(n))).encode()


def watch_prompts(env):
    prompts = []

    def command(model, effort, sp, partial=False):
        prompts.append(Path(sp).read_text(encoding="utf-8"))
        return [sys.executable, FAKE, str(sp)]
    env.mp.setattr(ai, "_command", command)
    return prompts


def last_request(log):
    return " ".join(b.get("text", "") for b in json.loads(log.read_text(encoding="utf-8").splitlines()[-1]))


def test_an_added_file_cut_short_starts_a_new_process_that_reads_it_whole(env):
    """A long added file was cut to the live process's budget (its second half left out) and still went to it as if
    whole: Claude answered that the part asked about wasn't in the file. Now a new process reads it, as before 5.0.1."""
    env.mp.setattr(chat_mod, "ADDED_TEXT_TOKENS", 300)             # (about 930 characters of added text)
    prompts = watch_prompts(env)
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    send(env, spec, "long.txt", lines("Marker 6621", 40))           # ~2,000 characters: cut at a line's end
    assert ask(env, chat["id"], "What is on line 39?")["text"].startswith("Answer 1 (")       # a new process
    assert env.svc._live[chat["id"]] is not live
    assert "Marker 6621 line 39" in prompts[-1]                    # all of it, in the new process's instructions


def test_a_second_added_file_left_with_no_room_starts_a_new_process(env):
    """Two files added at once: the first filled the room and the second got an empty section (nothing of it went,
    and nothing said so). Now a new process reads both."""
    env.mp.setattr(chat_mod, "ADDED_TEXT_TOKENS", 300)
    prompts = watch_prompts(env)
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    send(env, spec, "a.txt", lines("Marker 7101", 12))             # ~720 characters: fits
    send(env, spec, "b.txt", lines("Marker 7102", 10))             # ~600: less than 500 characters of room left
    assert ask(env, chat["id"], "Compare them")["text"].startswith("Answer 1 (")
    assert env.svc._live[chat["id"]] is not live
    assert "Marker 7101" in prompts[-1] and "Marker 7102" in prompts[-1]


def test_a_small_added_file_still_goes_to_the_live_process(env):
    log = env.tmp / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    chat = env.svc.create("c", [DAY1])
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    send(env, {"chat_id": chat["id"]}, "short.txt", lines("Marker 7300", 3))
    assert ask(env, chat["id"], "And this?")["text"].startswith("Answer 2 (")
    assert env.svc._live[chat["id"]] is live and "Marker 7300 line 2" in last_request(log)


def stop_once(env, chat_id, question):
    """Asks, with Stop pressed while the question was put together (the files added wait for the next question)."""
    real = env.svc._read

    def read_then_stop(session, cid, seq, *a, **k):
        got = real(session, cid, seq, *a, **k)
        env.svc.stop(cid)
        return got
    env.mp.setattr(env.svc, "_read", read_then_stop)
    assert ask(env, chat_id, question)["state"] == "stopped"
    env.mp.setattr(env.svc, "_read", real)


def test_a_file_added_after_a_stop_goes_with_the_one_still_waiting(env):
    """Stop before the question went put file A back to wait; file B added then replaced A's blocks, so A never
    reached Claude while the line under the question said it had. Now both go with the next question."""
    log = env.tmp / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    send(env, spec, "a.txt", b"Marker 8101: the lab is on Friday.")
    stop_once(env, chat["id"], "When is the lab?")
    assert env.svc._live[chat["id"]] is live and live.added_blocks
    send(env, spec, "b.txt", b"Marker 8102: the quiz is on Monday.")
    assert ask(env, chat["id"], "When are they?")["text"].startswith("Answer 2 (images 0, replay False")
    sent = last_request(log)
    assert "Marker 8101" in sent and "Marker 8102" in sent and env.svc._live[chat["id"]] is live
    assert not live.added_blocks


def test_the_added_files_limit_counts_the_ones_still_waiting(env):
    """The waiting files and the new one together over ADDED_TEXT_TOKENS: a new process (which reads them all)."""
    env.mp.setattr(chat_mod, "ADDED_TEXT_TOKENS", 400)             # (about 1,240 characters of added text)
    prompts = watch_prompts(env)
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    send(env, spec, "a.txt", lines("Marker 8201", 12))             # ~720 characters: fits alone
    stop_once(env, chat["id"], "When is the lab?")
    assert env.svc._live[chat["id"]] is live and live.added_blocks
    send(env, spec, "b.txt", lines("Marker 8202", 12))             # the same again: both together don't
    assert ask(env, chat["id"], "When are they?")["text"].startswith("Answer 1 (")
    assert env.svc._live[chat["id"]] is not live
    assert "Marker 8201" in prompts[-1] and "Marker 8202" in prompts[-1]


def test_the_added_pictures_limit_counts_the_ones_still_waiting(env, image_blocks):
    env.mp.setattr(chat_mod, "ADDED_PICTURES", 1)
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    send(env, spec, "one.png", png())
    stop_once(env, chat["id"], "What is this?")
    assert env.svc._live[chat["id"]] is live and live.added_blocks
    send(env, spec, "two.png", png())
    assert ask(env, chat["id"], "And these?")["text"].startswith("Answer 1 (")
    assert env.svc._live[chat["id"]] is not live


def test_a_chat_note_never_replaces_the_student_s_own(env):
    """The review's example: the student's note and a chat's that share 4 of 5 words. The chat's replaced the student's,
    and Undo under the answer then lost the student's note for good."""
    mine = memory.add(env.lib, "Wants worked examples for every circuit topic", "preference", source="student")
    assert memory.add(env.lib, "Wants worked examples in every answer", "preference") is None
    assert [x["id"] for x in memory.state(env.lib)["items"]] == [mine["id"]]
    # the student's own new note still replaces a similar one (theirs to say)
    again = memory.add(env.lib, "Wants worked examples in every answer", "preference", source="student")
    assert [x["id"] for x in memory.state(env.lib)["items"]] == [again["id"]]


def test_undo_under_an_answer_puts_back_the_chat_note_it_replaced(env):
    old = memory.add(env.lib, "Wants worked examples for every circuit topic", "preference", course_id="c")
    other = memory.add(env.lib, "Studies the night before quizzes", "habit")
    new = memory.add(env.lib, "Wants worked examples in every answer", "preference")
    assert [x["text"] for x in new["replaced"]] == [old["text"]]
    items = memory.state(env.lib)["items"]
    assert {x["id"] for x in items} == {other["id"], new["id"]} and not any("replaced" in x for x in items)
    # Undo (the answer's line): the new note goes, the one it replaced comes back as it was
    api = SimpleNamespace(_s=SimpleNamespace(lib=env.lib))
    r = Api.memory_delete(api, new["id"], True)
    assert r["ok"] and {x["id"] for x in r["items"]} == {old["id"], other["id"]}
    back = next(x for x in r["items"] if x["id"] == old["id"])
    assert back["text"] == old["text"] and back["course_id"] == "c" and back["source"] == "chat"
    # a delete in Settings (no Undo) takes only the note
    new = memory.add(env.lib, "Wants worked examples in every answer", "preference")
    r = Api.memory_delete(api, new["id"])
    assert r["ok"] and {x["id"] for x in r["items"]} == {other["id"]}


def test_undo_does_not_bring_back_a_note_the_student_now_says_themselves(env):
    """The chat's note replaced an older one of the chat's; the student then added their own saying nearly the same.
    Undo under the answer brought the old one back beside theirs (two notes saying one thing)."""
    old = memory.add(env.lib, "Wants worked examples for every circuit topic", "preference")
    new = memory.add(env.lib, "Wants worked examples in every answer", "preference")
    assert [x["id"] for x in new["replaced"]] == [old["id"]]
    mine = memory.add(env.lib, "Every circuit topic needs worked examples for me", "preference", source="student")
    assert {x["id"] for x in memory.state(env.lib)["items"]} == {new["id"], mine["id"]}     # (not like the chat's)
    assert memory.remove(env.lib, new["id"], restore=True)
    assert [x["id"] for x in memory.state(env.lib)["items"]] == [mine["id"]]


def test_undo_leaves_a_chat_note_the_student_has_changed_since(env):
    """Edited in Settings, the note is the student's (memory.update), but the answer's Undo still deleted it."""
    note = memory.add(env.lib, "Likes a drawing for each rule", "preference")
    memory.update(env.lib, note["id"], "Likes a drawing for each rule, in colour")
    api = SimpleNamespace(_s=SimpleNamespace(lib=env.lib))
    r = Api.memory_delete(api, note["id"], True)
    assert r["ok"] and r.get("kept") is True
    assert [(x["id"], x["source"]) for x in r["items"]] == [(note["id"], "student")]
    # deleted in Settings (no Undo): it goes
    r = Api.memory_delete(api, note["id"])
    assert r["ok"] and r["items"] == [] and "kept" not in r
