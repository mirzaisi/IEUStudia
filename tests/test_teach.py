"""4.3.0, N2: Teach me this. The words a student picks in a chat answer, a cheatsheet or a review sheet start a small
chat that reads only what they point to: a cited page and its neighbours (text, and the cited page as a picture), two
minutes of a lecture either side of a cited moment, a cheatsheet topic's own sources, or the search's best few when
nothing is cited. Never a file that lists students; never the whole course again (fake Claude CLI, made-up course)."""

import datetime as dt
import json
import sys
import tempfile
import time
import types
from pathlib import Path

import pytest

from studia import ai, appconfig, store, teach
from studia.chat import ChatService
from studia.config import Settings
from studia.coursesite import Resource, Unit
from studia.domain import Course, Recording, Segment, Transcript
from studia.library import Library
from studia.services import Services

FAKE = str(Path(__file__).with_name("fake_claude.py"))
DAY1, DAY2 = "c|2026-10-13|lecture", "c|2026-10-20|lecture"
PAGES = ["Week 1: circuit variables", "Charge and current: i = dq/dt", "Ohm's law: v = iR, resistance in ohms",
         "Power: p = vi, absorbed when positive", "Summary of week 1"]


def wait_for(cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    appconfig.update({"ai_provider": "claude"})
    monkeypatch.setattr(ai, "_require_claude", lambda: sys.executable)
    monkeypatch.setattr(ai, "_command", lambda model, effort, sp, partial=False: [sys.executable, FAKE, str(sp)])
    log = tmp_path / "claude.log"
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="t", code="EEE 101", name="Circuits", instructor="Dr Y")])
    lib.merge_units("c", [Unit("u1", 0, "Week 1", dt.date(2026, 10, 12), dt.date(2026, 10, 18), "",
                               [Resource("r1", "Week01", "Week01.pdf", "pdf", "pdf", "u", "d"),
                                Resource("r2", "Week 2 examples", "Week 2 examples.pdf", "pdf", "pdf", "u2", "d2"),
                                Resource("r3", "Groups", "Groups.pdf", "pdf", "pdf", "u3", "d3")])], first_sync=True)
    for rid, name, pages in (("r1", "Week01.pdf", PAGES), ("r2", "Week 2 examples.pdf", ["Example: a voltage divider"] * 3),
                             ("r3", "Groups.pdf", ["Ohm's law groups: 20261234 20265678"])):
        (tmp_path / name).write_bytes(b"%PDF")
        lib.set_material_file(rid, str(tmp_path / name), len(pages), "u")
        lib.set_material_text(rid, pages)
    monkeypatch.setattr("studia.materials.left_out", lambda lib, rid, path="": rid == "r3")    # a class list
    picture = tmp_path / "page.jpg"
    picture.write_bytes(b"\xff\xd8\xff\xe0jpeg")
    monkeypatch.setattr(ai, "image_block", lambda p: {"type": "image", "source": {"type": "base64",
                                                                                   "media_type": "image/jpeg", "data": "x"}})
    drawn = []
    monkeypatch.setattr("studia.materials.page_image",
                        lambda path, n, width=0, folder=None: drawn.append((Path(path).name, n)) or picture)
    recs = [Recording(delivery_id=f"d{i}", course_id="c", folder_id="f", folder_path="", name="n",
                      start=dt.datetime(2026, 10, d, h, 30), duration_s=3000, viewer_url=f"https://v/{i}")
            for i, (d, h) in enumerate([(13, 8), (13, 9), (20, 8)])]
    lib.merge_recordings("c", recs, first_sync=True)
    for i, r in enumerate(recs):
        segs = [Segment(s, s + 5, f"Day part {i} at {s} seconds: " + ("resistance and Ohm's law" if s == 400 else "filler"),
                        "en", 0.9) for s in range(0, 1200, 200)]
        tr = Transcript(delivery_id=r.delivery_id, segments=segs, duration_s=3000, speech_s=30, language_seconds={"en": 30},
                        model="m", device="cpu", engine_version="t", created_at="2026-10-20T10:00:00")
        lib.save_transcript(tr, store.save_transcript(tr))
        lib.set_status(r.delivery_id, "done")
    events = []
    ns = types.SimpleNamespace(lib=lib, emit=events.append, output_root=tmp_path / "out", settings=Settings(ai_model="haiku"))
    ns.day = types.MethodType(Services.day, ns)
    svc = ChatService(ns)
    yield types.SimpleNamespace(svc=svc, lib=lib, events=events, tmp=tmp_path, log=log, drawn=drawn)
    svc.shutdown()


def test_the_citations_the_apps_ais_write_are_read():
    lect, pages = teach.parse_refs("KVL [L9 P2 31:23 ⭐] and [P1 11:48–15:37] and [L5 P1 06:52, 13:26]; see "
                                   "[Week 1 p.33] [p.35] [W1, pp.2–4] [Examples, pp.27, 32] [Revision MTv1.pdf p.7; "
                                   "L2 P1 05:10] but not [x] or [1] or a [link](https://e)")
    assert lect == [{"l": 9, "part": 2, "t": 1883.0, "t2": None}, {"l": 0, "part": 1, "t": 708.0, "t2": 937.0},
                    {"l": 5, "part": 1, "t": 412.0, "t2": None}, {"l": 5, "part": 1, "t": 806.0, "t2": None},
                    {"l": 2, "part": 1, "t": 310.0, "t2": None}]
    assert pages == [{"name": "Week 1", "pages": [33]}, {"name": "Week 1", "pages": [35]}, {"name": "W1", "pages": [2, 3, 4]},
                     {"name": "Examples", "pages": [27, 32]}, {"name": "Revision MTv1.pdf", "pages": [7]}]
    assert teach.parse_refs("[W1, pp.34–55]")[1][0]["pages"] == list(range(34, 34 + teach.RANGE_PAGES))


def test_a_label_finds_its_file():
    files = [{"file_name": n} for n in ("MATH_250_Week 1.pdf", "MATH_250_Week 10.pdf", "Week01_Student.pdf",
                                        "Week 6 examples CL1.pdf", "Week 6 v3 CL1.pdf", "Revision MTv1.pdf")]
    name = lambda label: (teach.find_file(files, label) or {}).get("file_name")    # noqa: E731
    assert name("Week 1") == "Week01_Student.pdf" and name("MATH_250_Week 1.pdf") == "MATH_250_Week 1.pdf"
    assert name("W10") == "MATH_250_Week 10.pdf" and name("Revision") == "Revision MTv1.pdf"
    assert name("Week 6 examples") == "Week 6 examples CL1.pdf" and name("Week 6") == "Week 6 v3 CL1.pdf"
    assert name("Lab manual") is None


def test_a_chat_answers_citations_bring_their_pages_and_minutes_only(env):
    quote = "Ohm's law $v=iR$ [Week01.pdf p.3] as said in class [L2 P1 06:40]"
    b = teach.build(env.lib, "c", quote, [DAY1, DAY2])
    assert b["how"] == "refs" and b["days"] == [DAY2]
    body = b["system"]
    assert "[Week01.pdf p.2] Charge" not in body and "[Week01.pdf p.2]\nCharge and current" in body   # its neighbours
    assert "[Week01.pdf p.3]\nOhm's law" in body and "[Week01.pdf p.4]\nPower" in body and "Summary" not in body
    assert "# EEE 101" in body and "# L1" not in body            # one lecture: cited as [P1 mm:ss]
    assert "[06:40] Day part 2 at 400 seconds" in body and "[03:20]" not in body and "[10:00]" not in body   # ±2 min
    assert "Day part 0" not in body and "Groups" not in body
    assert b["pictures"] == [["[Week01.pdf p.3]", str(env.tmp / "Week01.pdf"), 3]]    # the cited page only
    assert b["question"] == "Teach me this from zero, step by step: Ohm's law $v=iR$ [Week01.pdf p.3] as said in class [P1 06:40]"
    assert "assume" not in b["question"].lower() and "knows nothing" in body and "lecture's own example" in body
    assert [s["label"] for s in b["sources"]] == ["Week01.pdf, pages 2–4", "Lecture of Tue 20 Oct, part 1, 06:40"]
    assert 1000 < b["tokens"] < 4000                             # small: the pages, the minutes and one picture
    assert teach.build(env.lib, "c", quote, [DAY1, DAY2], can_pictures=False)["pictures"] == []
    two = teach.build(env.lib, "c", "Meters [W1, pp.2–3]")           # a review sheet's label; both pages are cited
    assert [p[2] for p in two["pictures"]] == [2, 3] and [s["label"] for s in two["sources"]] == ["Week01.pdf, pages 1–4"]


def test_a_cheatsheet_topic_brings_its_own_sources_and_nothing_cited_brings_the_search(env):
    facts = {"files": [{"ref": "F1", "id": "r1", "name": "Week01.pdf"}],
             "lectures": [{"ref": "L1", "day_key": DAY1, "date": "2026-10-13"}]}
    topic = {"id": "t1", "title": "Ohm", "sources": {"files": [{"ref": "F1", "pages": [3, 4]}],
                                                    "lectures": [{"ref": "L1", "part": 2, "from": 300, "to": 500}]}}
    b = teach.build(env.lib, "c", "Ohm's law v = iR", topic=topic, facts=facts)
    assert b["how"] == "topic" and b["days"] == [DAY1]
    assert "[Week01.pdf p.3]" in b["system"] and "[Week01.pdf p.2]" not in b["system"]
    assert "[06:40] Day part 1 at 400" in b["system"] and "Day part 0" not in b["system"]
    found = teach.build(env.lib, "c", "What is resistance in Ohm's law?")
    assert found["how"] == "search" and "Ohm's law: v = iR" in found["system"]
    assert "Groups.pdf" not in found["system"] and "2026123" not in found["system"]   # a class list never goes
    none = teach.build(env.lib, "c", "zzzz qqqq")
    assert none["how"] == "" and "No material was found for it" in none["system"]


def test_a_teach_chat_takes_no_files_and_its_panel_says_what_it_reads(env):
    """Review teach-4: a file added to a Teach me this chat would never be sent (its material is kept with it), so it
    is refused with why, before it is sent to the app and when it arrives; "What this chat sees" gets what it reads."""
    from studia import chatinputs

    built = teach.build(env.lib, "c", "Ohm's law $v=iR$ [Week01.pdf p.3] as said in class [L2 P1 06:40]", [DAY1, DAY2])
    env.lib.create_chat("tc", "c", {"days": built["days"], "focus": "teach",
                                    "teach": {k: built[k] for k in ("system", "pictures", "sources", "how", "tokens")}},
                        "haiku")
    with pytest.raises(RuntimeError, match="can't take files"):
        chatinputs.upload_check(env.svc, {"chat_id": "tc"}, "notes.pdf", 1000)
    with pytest.raises(RuntimeError, match="can't take files"):
        chatinputs.upload(env.svc, {"chat_id": "tc"}, "token", "notes.pdf")
    got = chatinputs.inputs(env.svc, {"chat_id": "tc"})
    assert got["focus"] == "teach" and got["uploads"] == [] and got["days"] == []
    assert got["teach"]["how"] == "refs" and got["teach"]["pictures"] == 1
    assert [s["label"] for s in got["teach"]["sources"]] == ["Week01.pdf, pages 2–4", "Lecture of Tue 20 Oct, part 1, 06:40"]
    other = env.svc.create("c", [DAY1], model="haiku")              # any other chat: as before
    assert chatinputs.upload_check(env.svc, {"chat_id": other["id"]}, "notes.pdf", 1000) == "pdf"
    assert chatinputs.inputs(env.svc, {"chat_id": other["id"]})["teach"] is None


def test_a_topic_selected_with_its_taught_in_line_keeps_its_lecture_minutes(env):
    """Review teach-5: a selection over a cheatsheet topic that takes in its Taught in line cites the topic's pages
    (its buttons' data-cite) and a lecture that doesn't resolve; the topic's own sources still go with them."""
    facts = {"files": [{"ref": "F1", "id": "r1", "name": "Week01.pdf"}],
             "lectures": [{"ref": "L1", "day_key": DAY1, "date": "2026-10-13"}]}
    topic = {"id": "t1", "title": "Ohm", "sources": {"files": [{"ref": "F1", "pages": [3, 4]}],
                                                    "lectures": [{"ref": "L1", "part": 2, "from": 300, "to": 500}]}}
    quote = "1 Ohm's law\nTaught in [Week01.pdf p.3–4] · [lecture 13 Oct 2026, part 2, 5:00–8:20]\nRule Ohm v = iR"
    b = teach.build(env.lib, "c", quote, topic=topic, facts=facts)
    assert b["how"] == "refs" and b["days"] == [DAY1]
    assert "[06:40] Day part 1 at 400" in b["system"]                    # the topic's lecture passage
    assert "[Week01.pdf p.3]" in b["system"] and "[Week01.pdf p.4]" in b["system"]
    assert [s["kind"] for s in b["sources"]] == ["page", "lecture"]
    alone = teach.build(env.lib, "c", "Ohm's law", topic=topic, facts=facts)   # the topic alone: as before
    assert alone["how"] == "topic" and "[06:40] Day part 1 at 400" in alone["system"]


def test_teach_me_this_gets_the_memory_without_a_note_that_holds_health_or_beliefs(env):
    """5.3.0 (KVKK md. 6/1): a note kept before that the special-category filter refuses (memory.py's held) is not in
    a Teach me this chat's instructions nor counted in its size; the student's other notes are, as in every chat."""
    from studia import memory

    env.lib.set_meta(memory.KEY, json.dumps({"on": True, "items": [
        {"id": "a", "text": "Wants every symbol explained from zero", "kind": "preference", "source": "chat", "at": 2},
        {"id": "b", "text": "Is Muslim and fasts during Ramadan", "kind": "habit", "source": "student", "at": 1}]}))
    system = env.svc._teach_ctx({"system": "Teach KVL from the pages below."}, "haiku", "c")["system"]
    assert "- (preference) Wants every symbol explained from zero" in system and "Ramadan" not in system
    big = env.svc.create("c", [DAY1, DAY2], model="sonnet")
    with_note = env.svc.teach_preview({"text": "KVL [Week01.pdf p.3]", "chat_id": big["id"]})["tokens"]
    memory.remove(env.lib, "b")                                    # (the student deletes it: nothing else changes)
    assert env.svc.teach_preview({"text": "KVL [Week01.pdf p.3]", "chat_id": big["id"]})["tokens"] == with_note


def test_teach_me_this_starts_its_own_small_chat_and_answers_at_once(env):
    big = env.svc.create("c", [DAY1, DAY2], model="sonnet")
    pre = env.svc.teach_preview({"text": "KVL [L2 P1 06:40] [Week01.pdf p.3]", "chat_id": big["id"]})
    assert pre["how"] == "refs" and pre["pictures"] == 1 and pre["tokens"] < big["context_tokens"]
    r = env.svc.teach_start({"text": "KVL [L2 P1 06:40] [Week01.pdf p.3]", "chat_id": big["id"]}, level="low",
                            title="Kirchhoff's voltage law")
    c = r["chat"]
    assert c["title"] == "Kirchhoff's voltage law" and c["focus"] == "teach" and c["scope_label"] == "Teach me this"
    assert [d["key"] for d in c["days"]] == [DAY2] and 0 < c["context_tokens"] <= pre["tokens"]
    assert wait_for(lambda: any(e.get("seq") == r["seq"] and e["state"] == "done" for e in env.events if e.get("type") == "chat"))
    msgs = env.lib.chat_messages(c["id"])
    assert msgs[0]["text"] == "Teach me this from zero, step by step: KVL [P1 06:40] [Week01.pdf p.3]"
    assert msgs[1]["text"].startswith("Answer 1 (images 1, replay False")
    first = json.loads(env.log.read_text(encoding="utf-8").splitlines()[0])
    texts = [b.get("text", "") for b in first if b["type"] == "text"]
    assert texts[0] == teach.PICTURES_HEADER and texts[1] == "[Week01.pdf p.3]" and env.drawn == [("Week01.pdf", 3)]
    assert not any("Passages from the course files" in x for x in texts)       # no search for it: its material only
    scope = env.lib.get_chat(c["id"])["scope"]
    assert scope["effort"] == "low" and scope["teach"]["how"] == "refs" and scope["teach"]["tokens"] == pre["tokens"]
    env.svc.send(c["id"], "And for two resistors?")                         # a follow-up: the same small chat
    assert wait_for(lambda: len([m for m in env.lib.chat_messages(c["id"]) if m["status"] == "done"]) == 4)
    assert env.lib.chat_messages(c["id"])[3]["text"].startswith("Answer 2 (images 0, replay False")
    with pytest.raises(ValueError):
        env.svc.teach_preview({"text": "  ", "chat_id": big["id"]})
