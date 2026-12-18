"""What goes with a chat question besides the lectures, said to the student: the files added since the last question
go on that question (shown on it, as ChatGPT does) and really are in its request; the line above the box says what
the next question sends, and the line under a sent question what it had, honestly for each AI (Claude keeps what
its process got with an earlier question; ChatGPT and Codex get it with every question; the offline model reads the
passages that match). Uses the fake Claude Code (fake_claude.py)."""

import base64
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from studia import ai, appconfig, chatfiles, chatinputs, store
from studia import chat as chat_mod
from studia.slides import Slide
from test_chat import DAY1, DAY2, FAKE, ask, env, final, wait_for  # noqa: F401 - the chat fixture (fake Claude Code)
from test_chatfiles import image_blocks, png, send  # noqa: F401 - pictures without drawing them


def questions(env, chat_id):
    return [m for m in env.lib.chat_messages(chat_id) if m["role"] == "user"]


def names(files):
    return [f["name"] for f in files or []]


def test_a_file_added_right_before_a_question_is_in_that_question_s_request(env, image_blocks):
    """The owner's report: a file added and Enter pressed stayed above the box as if it hadn't gone. It went: its
    text is in the instructions of the process that answers, its picture in the question's own message."""
    log = env.tmp / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    prompts = []

    def command(model, effort, sp, partial=False):
        prompts.append(Path(sp).read_text(encoding="utf-8"))       # the instructions as the process gets them
        return [sys.executable, FAKE, str(sp)]
    env.mp.setattr(ai, "_command", command)
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    assert ask(env, chat["id"], "What is on the quiz?")["text"].startswith("Answer 1 (images 0")
    assert env.svc.view(chat["id"])["pending"] == []
    send(env, spec, "my notes.txt", b"Marker 4471: the midterm is in room B12.")
    send(env, spec, "board.png", png())
    assert [m["name"] for m in chatfiles.listing(chat["id"])] == ["my notes.txt", "board.png"]
    assert len(chatinputs.inputs(env.svc, spec)["pending"]) == 2 == len(env.svc.view(chat["id"])["pending"])
    r = env.svc.send(chat["id"], "Where is the midterm?")
    assert names(r["files"]) == ["my notes.txt", "board.png"]          # the page puts them on the question
    # the request (w-chat, Dec 2026): the live process takes the files with the question, their text and the photo
    # with its label, then the question; before, a new process read the whole chat again for them (a whole-course
    # chat: ~620k tokens written to the cache again)
    assert ask_done(env, chat["id"], r["seq"])["text"].startswith("Answer 2 (images 1, replay False")
    assert len(prompts) == 1 and "Marker 4471" not in prompts[-1]
    blocks = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
    texts = [b.get("text") for b in blocks if b["type"] == "text"]
    assert any("Marker 4471: the midterm is in room B12." in x for x in texts) and "[board.png]" in texts
    assert sum(b["type"] == "image" for b in blocks) == 1 and texts[-1].endswith("Where is the midterm?")
    q = questions(env, chat["id"])[-1]
    assert names(q["usage"]["files"]) == ["my notes.txt", "board.png"]
    went = q["usage"]["sent"]
    assert went["how"] == "sent" and went["ai"] == "claude" and names(went["files"]) == ["my notes.txt", "board.png"]
    assert env.svc.view(chat["id"])["pending"] == []                    # the box's row is empty now
    # said at once with the answer's news, for the line under the question
    said = [e["asked"] for e in env.events if e.get("type") == "chat" and e.get("asked")]
    assert said and said[-1] == {"seq": q["seq"], "sent": went}
    # a follow-up in the same process: the files were not sent again, Claude still has them
    assert ask(env, chat["id"], "And the time?")["text"].startswith("Answer 3 (images 0")
    q = questions(env, chat["id"])[-1]
    assert "files" not in q["usage"] and q["usage"]["sent"]["how"] == "kept"
    assert names(q["usage"]["sent"]["files"]) == ["my notes.txt", "board.png"]
    assert chatinputs.inputs(env.svc, spec)["next"]["how"] == "kept"
    # a file removed: the questions keep their record (the page says it was removed), the next one sends the rest
    notes = next(m for m in chatfiles.listing(chat["id"]) if m["name"] == "my notes.txt")
    chatinputs.remove_upload(env.svc, spec, notes["id"])
    v = env.svc.view(chat["id"])
    assert names(v["messages"][2]["usage"]["files"]) == ["my notes.txt", "board.png"]
    assert [u["name"] for u in v["uploads"]] == ["board.png"]
    nxt = chatinputs.inputs(env.svc, spec)["next"]
    assert nxt["how"] == "sent" and names(nxt["files"]) == ["board.png"]
    ask(env, chat["id"], "Once more")
    q = questions(env, chat["id"])[-1]
    assert "files" not in q["usage"] and q["usage"]["sent"]["how"] == "sent"
    assert names(q["usage"]["sent"]["files"]) == ["board.png"]
    md = env.svc.export(chat["id"]).read_text(encoding="utf-8")
    assert "**You:** Where is the midterm?\n\n*Added: my notes.txt, board.png*" in md


def ask_done(env, chat_id, seq):
    from test_chat import final, wait_for

    assert wait_for(lambda: final(env.events, chat_id, seq) is not None), "no answer"
    return final(env.events, chat_id, seq)


def test_pictures_added_to_a_live_claude_count_toward_what_its_conversation_may_hold(env, image_blocks):
    """The live process took added pictures without counting them: past the AI's pictures in a conversation
    (chatlimits.Limits.pictures) the API refuses the request. Now they are counted, and over the limit a new process
    starts (it sends what fits, as at a chat's start)."""
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    lim = live.reading["lim"]
    before = live.pictures_sent
    send(env, spec, "board.png", png())
    assert ask(env, chat["id"], "What is on the board?")["text"].startswith("Answer 2 (images 1, replay False")
    assert env.svc._live[chat["id"]] is live and live.pictures_sent == before + 1
    live.pictures_sent = lim.pictures                              # (its conversation is full of pictures)
    send(env, spec, "board2.png", png())
    assert ask(env, chat["id"], "And this one?")["text"].startswith("Answer 1 (")       # a new process
    assert env.svc._live[chat["id"]] is not live


def test_stop_before_the_question_went_keeps_the_live_process_and_the_files_added(env, image_blocks):
    """Stop pressed before the first send of a question that carried only files added: the live process was dropped
    (the next question read the whole chat again). Now the files wait for the next question in the same process."""
    log = env.tmp / "claude.log"
    env.mp.setenv("FAKE_CLAUDE_LOG", str(log))
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "First")
    live = env.svc._live[chat["id"]]
    send(env, spec, "my notes.txt", b"Marker 5512: the lab is on Friday.")
    real = env.svc._read

    def read_then_stop(session, cid, seq, *a, **k):               # Stop pressed while the question was put together
        got = real(session, cid, seq, *a, **k)
        env.svc.stop(cid)
        return got
    env.mp.setattr(env.svc, "_read", read_then_stop)
    assert ask(env, chat["id"], "When is the lab?")["state"] == "stopped"
    assert env.svc._live[chat["id"]] is live and live.added_blocks
    env.mp.setattr(env.svc, "_read", real)
    assert ask(env, chat["id"], "When is the lab, then?")["text"].startswith("Answer 2 (images 0, replay False")
    texts = " ".join(b.get("text", "") for b in json.loads(log.read_text(encoding="utf-8").splitlines()[-1]))
    assert "Marker 5512" in texts and env.svc._live[chat["id"]] is live


def test_a_new_chat_s_files_go_on_its_first_question(env, image_blocks):
    draft = {"course_id": "c", "days": [DAY1], "focus": "full", "slides": False, "uploads": "0123456789abcdef"}
    send(env, draft, "summary.md", b"# Summary\nBayes.")
    seen = chatinputs.inputs(env.svc, draft)
    assert len(seen["pending"]) == 1
    assert seen["next"] == {"video": [], "slides": [], "how": "sent",
                            "files": [{"id": seen["pending"][0], "name": "summary.md", "kind": "text"}]}
    chat = env.svc.create("c", [DAY1], uploads="0123456789abcdef")
    assert chat["pending"] == seen["pending"]                           # still above the box until the question goes
    r = env.svc.send(chat["id"], "Check my summary")
    assert names(r["files"]) == ["summary.md"]
    ask_done(env, chat["id"], r["seq"])
    q = questions(env, chat["id"])[0]
    assert names(q["usage"]["files"]) == ["summary.md"] and q["usage"]["sent"]["how"] == "sent"
    # Try again asks it anew: the files go on the question that replaces it
    env.lib.update_chat_message(chat["id"], r["seq"], "", "error", {"error": "x"})
    again = env.svc.retry(chat["id"], r["seq"])
    assert names(again["files"]) == ["summary.md"]
    ask_done(env, chat["id"], again["seq"])
    assert names(questions(env, chat["id"])[-1]["usage"]["files"]) == ["summary.md"]


def test_an_older_chat_s_files_are_not_put_on_its_next_question(env):
    """A chat from before (its questions have no record of their files): a file added before its last question
    counts as shown; one added after it goes on the next question."""
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    old = send(env, spec, "old.txt", b"old notes")["item"]
    meta = chatfiles.folder(chat["id"]) / old["id"] / "meta.json"
    meta.write_text(json.dumps({**json.loads(meta.read_text(encoding="utf-8")), "added": time.time() - 3600}),
                    encoding="utf-8")
    env.lib.add_chat_message(chat["id"], "user", "An old question")
    env.lib.add_chat_message(chat["id"], "assistant", "An old answer")
    assert env.svc.view(chat["id"])["pending"] == []
    new = send(env, spec, "new.txt", b"new notes")["item"]
    assert env.svc.view(chat["id"])["pending"] == [new["id"]]
    assert names(env.svc.send(chat["id"], "And now?")["files"]) == ["new.txt"]


def test_what_goes_is_said_for_each_ai(env, image_blocks):
    """The slides from the video by class day, the course's slide files and the student's files: "sent" for a first
    question, "kept" for Claude's follow-ups, "sent" with every ChatGPT question, "search" for the offline model (a
    photo it can't see is not listed)."""
    img = env.tmp / "s1.jpg"
    img.write_bytes(b"jpg")
    store.save_slides("r0", [Slide(1, 0.0, 8.0, "slides/x/s1.jpg", str(img)), Slide(2, 8.0, 20.0, "x", str(img))])
    store.save_slides("r2", [Slide(1, 0.0, 8.0, "slides/y/s1.jpg", str(img))])
    chat = env.svc.create("c", [DAY1, DAY2], slides=True)
    spec = {"chat_id": chat["id"]}
    nxt = chatinputs.inputs(env.svc, spec)["next"]
    assert nxt["how"] == "sent" and nxt["slides"] == [] and nxt["files"] == []
    assert [(v["key"], v["label"], v["count"]) for v in nxt["video"]] == [(DAY1, "Tue 13 Oct", 2), (DAY2, "Tue 20 Oct", 1)]
    ask(env, chat["id"], "q1")
    assert [v["count"] for v in questions(env, chat["id"])[0]["usage"]["sent"]["video"]] == [2, 1]
    assert chatinputs.inputs(env.svc, spec)["next"]["how"] == "kept"
    ask(env, chat["id"], "q2")
    assert questions(env, chat["id"])[1]["usage"]["sent"]["how"] == "kept"
    # nothing besides the lectures: no line
    plain = env.svc.create("c", [DAY1])
    assert chatinputs.inputs(env.svc, {"chat_id": plain["id"]})["next"] is None
    ask(env, plain["id"], "q")
    assert "sent" not in questions(env, plain["id"])[0]["usage"]
    # ChatGPT: the pictures go with every question
    appconfig.update({"ai_provider": "chatgpt"})
    env.mp.setattr(ai, "_chatgpt_one_shot", lambda system, content, *a, **k: {"text": "ok", "usage": {}})
    gpt = env.svc.create("c", [DAY1], slides=True)
    ask(env, gpt["id"], "q1")
    ask(env, gpt["id"], "q2")
    assert [q["usage"]["sent"]["how"] for q in questions(env, gpt["id"])] == ["sent", "sent"]
    assert questions(env, gpt["id"])[1]["usage"]["sent"]["ai"] == "chatgpt"
    assert chatinputs.inputs(env.svc, {"chat_id": gpt["id"]})["next"]["how"] == "sent"
    # the offline model: the passages of the files that match; no pictures (the video's slides and the photo aren't)
    appconfig.update({"ai_provider": "local"})
    local = env.svc.create("c", [DAY1], slides=True)
    lspec = {"chat_id": local["id"]}
    send(env, lspec, "photo.png", png())
    send(env, lspec, "notes.txt", b"The exam is on Friday.")
    nxt = chatinputs.inputs(env.svc, lspec)["next"]
    assert nxt["how"] == "search" and nxt["video"] == [] and names(nxt["files"]) == ["notes.txt"]

    class Local:
        key, last_used = None, 0.0

        def alive(self):
            return True

        def seed(self, history):
            pass

        def ask(self, content, on_text=None, stop=None):
            return {"text": "ok", "usage": {}, "stopped": False}

        def close(self):
            pass

        terminate = close

    env.mp.setattr(ai, "new_session", lambda *a, **k: Local())
    ask(env, local["id"], "When is the exam?")
    q = questions(env, local["id"])[0]
    assert names(q["usage"]["files"]) == ["photo.png", "notes.txt"]         # both were added with it
    assert q["usage"]["sent"]["how"] == "search" and names(q["usage"]["sent"]["files"]) == ["notes.txt"]


def test_a_file_still_being_read_in_when_a_question_goes_is_shown_on_the_next_one(env):
    """A long PDF is read in (its text taken out) for a while after it is copied: a question asked meanwhile doesn't
    have it, and it goes on the next question. It was stamped "added" before it was read, so it counted as older than
    the question it missed: it left the box and was shown on no question at all."""
    chat = env.svc.create("c", [DAY1])
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "first")
    reading, done = threading.Event(), threading.Event()
    real = chatfiles._read_pages

    def slow(path, kind, name=""):
        reading.set()
        assert done.wait(15)
        return real(path, kind, name)
    env.mp.setattr(chatfiles, "_read_pages", slow)
    token = "ab12cd34ef56"
    chatfiles.receive(token, base64.b64encode(b"Late notes: chapter 4.").decode(), True)
    added: dict = {}
    th = threading.Thread(target=lambda: added.update(chatinputs.upload(env.svc, spec, token, "late.txt")))
    th.start()
    assert reading.wait(15)
    time.sleep(1.05 - time.time() % 1)            # (a question's time is to the second: one second on)
    r = env.svc.send(chat["id"], "Asked while it was read in")
    assert r["files"] == []                         # not in the chat yet: not on this question
    done.set()
    th.join(15)
    ask_done(env, chat["id"], r["seq"])
    uid = added["item"]["id"]
    assert env.svc.view(chat["id"])["pending"] == [uid] == chatinputs.inputs(env.svc, spec)["pending"]
    r = env.svc.send(chat["id"], "And now?")
    assert names(r["files"]) == ["late.txt"]
    ask_done(env, chat["id"], r["seq"])
    assert names(questions(env, chat["id"])[-1]["usage"]["files"]) == ["late.txt"]


def test_a_question_stopped_before_it_went_says_nothing_went_with_it(env):
    """Stop pressed while the matching passages are searched: the question never goes, so nothing is said to have
    gone with it (the offline model's search words were sent as the record, under the same name)."""
    chat = env.svc.create("c", [DAY1])
    real = chat_mod.retrieve

    def stopping(*a, **k):
        env.svc.stop(chat["id"])
        return real(*a, **k)
    env.mp.setattr(chat_mod, "retrieve", stopping)
    r = env.svc.send(chat["id"], "Where is the midterm?")
    done = ask_done(env, chat["id"], r["seq"])
    assert done["state"] == "stopped" and "asked" not in done
    assert not [e for e in env.events if e.get("type") == "chat" and e.get("asked")]
    assert "sent" not in questions(env, chat["id"])[-1]["usage"]


def test_pages_sent_in_full_with_a_follow_up_are_not_said_to_be_kept(env):
    """"Read everything" sends the pages that matter for each question in full with that question: a Claude follow-up
    keeps the slides and files from earlier ("kept"), but its pages went now (said apart on the page), and a follow-up
    with only pages says "sent"."""
    went = {"video": [{"key": DAY1, "label": "Tue 13 Oct", "lecture": 0, "count": 14}], "slides": [], "files": []}
    follow_up = chat_mod.ChatService._went(SimpleNamespace(outgoing=went), False, "claude", {"relevant": 2})
    assert follow_up["how"] == "kept" and follow_up["pages"] == 2
    only_pages = chat_mod.ChatService._went(SimpleNamespace(outgoing=None), False, "claude", {"relevant": 2})
    assert only_pages["how"] == "sent" and only_pages["pages"] == 2
    assert chat_mod.ChatService._went(SimpleNamespace(outgoing=None), False, "claude", {"relevant": 0}) == {}


def test_a_live_process_whose_first_message_carried_nothing_is_not_said_to_get_it_again(env, image_blocks):
    """Every picture of Claude's first message was too heavy (its record is empty): the next question sends none
    again, so the line above the box doesn't say "With your next question" for them."""
    img = env.tmp / "s1.jpg"
    img.write_bytes(b"jpg")
    store.save_slides("r0", [Slide(1, 0.0, 8.0, "slides/x/s1.jpg", str(img))])
    chat = env.svc.create("c", [DAY1], slides=True)
    spec = {"chat_id": chat["id"]}
    ask(env, chat["id"], "q1")
    assert chatinputs.inputs(env.svc, spec)["next"]["how"] == "kept"
    env.svc._live[chat["id"]].outgoing = None
    assert chatinputs.inputs(env.svc, spec)["next"] is None


def test_a_picture_the_first_message_could_not_carry_is_not_said_to_have_gone(env):
    from studia.chatread import Page

    went = {"video": [{"key": DAY1, "label": "Tue 13 Oct", "lecture": 0, "count": 2}], "slides": [],
            "files": [{"id": "p1", "name": "photo.png", "kind": "image"}, {"id": "n1", "name": "notes.txt", "kind": "text"}]}
    dropped = [Page(label="[Part 1, slide 2]", group="video", file="video", name="video", page=2),
               Page(label="[photo.png]", group="upload", file="p1", name="photo.png", page=0)]
    out = chat_mod._without(went, dropped, later=False)
    assert out["video"][0]["count"] == 1 and names(out["files"]) == ["notes.txt"]
    assert names(chat_mod._without(went, dropped, later=True)["files"]) == ["photo.png", "notes.txt"]   # read as notes


def test_an_exported_question_with_a_quote_draws_the_quote(env):
    """Review: "Ask about this" sends "> the quoted words" above the question. The Markdown export glued its first line
    to "**You:**" (so it was no quote), and the Word or PDF one printed the "> " and "**". The quote is drawn as a
    quote now; a plain question is exported as before."""
    import types

    from studia import exports
    from studia.outputs import doc as D

    chat = env.svc.create("c", [DAY1])
    ask(env, chat["id"], "Where is the midterm?")
    ask(env, chat["id"], "> **Bayes' theorem**: $P(A\\mid B)$\n>\n> - the prior\n\nWhy is it\n  true?")
    md = env.svc.export(chat["id"]).read_text(encoding="utf-8")
    assert "**You:** Where is the midterm?\n" in md                     # as before
    assert "**You:**\n\n> **Bayes' theorem**: $P(A\\mid B)$\n>\n> - the prior\n\nWhy is it\n  true?\n" in md
    s = types.SimpleNamespace(lib=env.lib, day=env.svc._s.day, chat=env.svc)
    blocks = exports.chat_doc(s, chat["id"]).blocks
    asked = [b for b in blocks if isinstance(b, D.Para) and b.style == "question"]
    assert [D.plain(b.runs) for b in asked] == ["Where is the midterm?", "Why is it\n  true?"]
    quote = next(b for b in blocks if isinstance(b, D.Markdown) and b.md.startswith(">"))
    first = quote.blocks()[0]
    assert isinstance(first, D.Box) and first.kind == "quote"
    words = first.blocks[0].runs
    assert D.plain(words).startswith("Bayes' theorem") and words[0].bold and "**" not in D.plain(words)
    assert exports._question_parts("```\na\n\nb\n```\n\nthen") == ["```\na\n\nb\n```", "then"]
