"""A slide captured from a lecture's video is named by the page of the course's file it shows (the lecture's taught
map, taught.py), else by the moment it came on screen, never by its number among the captures: the chat said
"slide 7" (the 7th picture taken of that video) and the student read it as page 7 of the week's file (slidepages.py,
outputs/ai_copy.py, chat.py, study notes). Every course, page and phrase here is made up."""

import datetime as dt
import re
import sys
import tempfile
import types

import pytest

from studia import ai, appconfig, chat as chat_mod, chatinputs, i18n, slidepages, store, taught
from studia.chat import ChatService
from studia.config import Settings
from studia.domain import Course, Recording, Segment, Transcript
from studia.library import Library
from studia.services import Services
from studia.slides import Slide

PAGES = {
    "w2": ["Kinematics: displacement, velocity and acceleration as derivatives of position",
           "Projectile motion splits horizontal uniform motion from vertical free fall",
           "Relative velocity between reference frames moving at constant speed"],
    "w3": ["Newton laws: inertia, force equals mass times acceleration, action reaction pairs",
           "Free body diagrams isolate one object and every external force acting on it",
           "Friction opposes sliding; static and kinetic coefficients bound the tangential force"],
}
TITLES = {"w2": "Week02_Notes", "w3": "Week03_Notes"}
STRAY = ("Exam rules", "Bring a calculator and your student card; phones stay in bags")


def _res(rid):
    return types.SimpleNamespace(id=rid, title=TITLES[rid], file_name=f"{TITLES[rid]}.pdf", kind="resource",
                                 ext="pdf", url=f"https://l/{rid}", download_url=f"https://l/{rid}?dl")


def _unit(uid, pos, start, resources):
    s = dt.date.fromisoformat(start)
    return types.SimpleNamespace(id=uid, position=pos, title=f"Topic {pos}", start=s, end=s + dt.timedelta(days=6),
                                 readings="", resources=resources)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    appconfig.update({"ai_provider": "claude"})
    monkeypatch.setattr(ai, "_require_claude", lambda: sys.executable)
    with ai._limits_lock:
        ai._limits.clear()
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="t", code="PHYS 101", name="Mechanics")])
    lib.merge_units("c", [_unit("u2", 2, "2026-09-28", [_res("w2")]), _unit("u3", 3, "2026-10-05", [_res("w3")])],
                    first_sync=True)
    for rid, pages in PAGES.items():
        f = tmp_path / f"{rid}.pdf"
        f.write_bytes(b"%PDF-1.4")
        lib.set_material_file(rid, str(f), 8, "u")
        lib.set_material_text(rid, pages)
    ns = types.SimpleNamespace(lib=lib, emit=lambda e: None, output_root=tmp_path / "out", settings=Settings())
    ns.day = types.MethodType(Services.day, ns)
    svc = ChatService(ns)
    yield types.SimpleNamespace(svc=svc, lib=lib, tmp=tmp_path, ns=ns, mp=monkeypatch)
    svc.shutdown()


def _lecture(env, did, start, screens):
    """A transcribed recording whose screens are [(title, text)] shown 5 minutes each (captures 1, 2, …, each with
    its picture), a passage said 10 s into each."""
    rec = Recording(delivery_id=did, course_id="c", folder_id="f", folder_path="", name=f"Lecture {did}",
                    start=start, duration_s=len(screens) * 300, viewer_url=f"https://v/{did}")
    env.lib.merge_recordings("c", [rec], first_sync=True)
    segs = [Segment(k * 300 + 10, k * 300 + 18, f"Passage {k + 1} of {did}.", "en", 0.9) for k in range(len(screens))]
    t = Transcript(delivery_id=did, segments=segs, duration_s=len(screens) * 300, speech_s=40,
                   language_seconds={"en": 40}, model="m", device="cpu", engine_version="t",
                   created_at=start.isoformat())
    env.lib.save_transcript(t, store.save_transcript(t))
    env.lib.set_status(did, "done")
    shots = []
    for i in range(1, len(screens) + 1):
        pic = env.tmp / f"{did}-{i}.jpg"
        pic.write_bytes(b"jpg")
        shots.append(Slide(i, (i - 1) * 300.0, i * 300.0, f"slides/{did}-{i}.jpg", str(pic)))
    store.save_slides(did, shots)
    store.save_screens(did, {"v": 1, "made": f"{start:%Y-%m-%dT%H:%M:%S}", "times": "exact", "powerpoint": True,
                             "screens": {str(i): {"title": title, "text": text, "from": "powerpoint"}
                                         for i, (title, text) in enumerate(screens, 1)}})
    return rec


def _page(rid, n):
    return ("", PAGES[rid][n - 1])


def _week2(env, did="r1", start=dt.datetime(2026, 9, 30, 9, 0)):
    """Captures 1-5: week 2's pages 1 and 2, a slide that is on no page, page 1 again (a capture of its own), page 3."""
    return _lecture(env, did, start, [_page("w2", 1), _page("w2", 2), STRAY, _page("w2", 1), _page("w2", 3)])


def test_the_chat_names_each_captured_slide_by_the_course_files_page_it_shows(env):
    rec = _week2(env)
    assert taught.load("r1") is None
    ctx = env.svc.context("c", [rec.day_key], slides=True)
    assert taught.load("r1") is not None                     # the lecture's map, made when the chat was built
    assert [label for label, _ in ctx["video"]] == [
        "[Week02_Notes.pdf p.1 (on screen at P1 00:00)]", "[Week02_Notes.pdf p.2 (on screen at P1 05:00)]",
        "[Screen at P1 10:00]",                              # no page: the moment it came on screen
        "[Week02_Notes.pdf p.1 (on screen at P1 15:00)]",    # page 1 again: the same page, its own moment
        "[Week02_Notes.pdf p.3 (on screen at P1 20:00)]"]
    lines = ctx["system"].split("=== LECTURES ===")[1].splitlines()
    assert "[Screen 00:00-05:00, Week02_Notes.pdf p.1] Kinematics: displacement, velocity and acceleration as " \
           "derivatives of position" in lines
    assert "[00:10] Passage 1 of r1." in lines                # (the screen line just said the page)
    assert "[10:10] (screen at P1 10:00) Passage 3 of r1." in lines
    assert any(x.startswith("[Screen 15:00-20:00, Week02_Notes.pdf p.1] ") for x in lines)
    body = "\n".join(lines)
    assert not re.search(r"\(slide \d|slide \d|\[Screen \d+,", body)       # never a capture's number


def test_two_captures_of_one_page_are_marked_alike_and_the_mark_shows_where_it_changes(env):
    from studia.outputs.ai_copy import compact_day

    rec = _week2(env)
    slidepages.refresh(env.lib, "c", ["r1"])
    names = slidepages.names(env.lib, "c", ["r1"])
    assert names == {"r1": {1: ("Week02_Notes.pdf", 1), 2: ("Week02_Notes.pdf", 2), 4: ("Week02_Notes.pdf", 1),
                            5: ("Week02_Notes.pdf", 3)}}
    course = env.lib.get_course("c")
    text = compact_day(course, [rec], store.load_transcripts(["r1"]), {"r1": store.load_slides("r1")},
                       screens="none", names=names)
    assert [x for x in text.splitlines() if x.startswith("[")] == [
        "[00:10] (Week02_Notes.pdf p.1) Passage 1 of r1.", "[05:10] (Week02_Notes.pdf p.2) Passage 2 of r1.",
        "[10:10] (screen at P1 10:00) Passage 3 of r1.", "[15:10] (Week02_Notes.pdf p.1) Passage 4 of r1.",
        "[20:10] (Week02_Notes.pdf p.3) Passage 5 of r1."]
    # without names (exports, quizzes: their pictures go by number) as before
    old = compact_day(course, [rec], store.load_transcripts(["r1"]), {"r1": store.load_slides("r1")}, screens="none")
    assert "[10:10] (slide 3) Passage 3 of r1." in old.splitlines()


def test_a_captured_slide_and_the_attached_pdf_page_have_the_same_label(env):
    rec = _week2(env)
    ctx = env.svc.context("c", [rec.day_key], slides=True, send={"mode": "all"})
    files = ctx["system"].split("=== COURSE SLIDES ===")[1].split("=== LECTURES ===")[0]
    lectures = ctx["system"].split("=== LECTURES ===")[1]
    assert "[Week02_Notes.pdf p.1]\nKinematics: displacement" in files          # the file's own page 1
    assert "[Screen 00:00-05:00, Week02_Notes.pdf p.1]" in lectures           # the screen that showed it
    assert "[Week02_Notes.pdf p.1 (on screen at P1 00:00)]" in [label for label, _ in ctx["video"]]
    assert "Cite a slide by its page, [Week06_Student.pdf p.14]" in ctx["system"]


def test_a_slide_on_no_page_or_without_a_usable_map_is_named_by_its_moment(env, monkeypatch):
    rec = _week2(env)
    monkeypatch.setattr(slidepages, "FRESH_S", -1.0)          # no time to map it now: left to the background worker
    ctx = env.svc.context("c", [rec.day_key], slides=True)
    assert taught.load("r1") is None
    assert [label for label, _ in ctx["video"]] == ["[Screen at P1 00:00]", "[Screen at P1 05:00]",
                                                     "[Screen at P1 10:00]", "[Screen at P1 15:00]",
                                                     "[Screen at P1 20:00]"]
    assert "[00:10] (screen at P1 00:00) Passage 1 of r1." in ctx["system"]
    # a map made before the screens were read again: its numbers may be other captures now, so it isn't used
    taught.save("r1", taught.map_recording(env.lib, "r1", "c"))
    assert slidepages.names(env.lib, "c", ["r1"])["r1"][1] == ("Week02_Notes.pdf", 1)
    doc = store.load_screens("r1")
    store.save_screens("r1", {**doc, "made": "2026-10-01T08:00:00"})
    assert slidepages.names(env.lib, "c", ["r1"]) == {}
    monkeypatch.setattr(slidepages, "FRESH_S", 3.0)           # ... until it is made again
    again = env.svc.context("c", [rec.day_key], slides=True)
    assert again["video"][0][0] == "[Week02_Notes.pdf p.1 (on screen at P1 00:00)]"


def test_several_class_days_name_the_lecture_and_count_each_ones_slides(env):
    one = _week2(env)
    two = _lecture(env, "r2", dt.datetime(2026, 10, 7, 9, 0), [_page("w3", 1), _page("w3", 2)])
    ctx = env.svc.context("c", [one.day_key, two.day_key], slides=True)
    labels = [label for label, _ in ctx["video"]]
    assert labels[2] == "[Screen at L1 P1 10:00]" and labels[-1] == "[Week03_Notes.pdf p.2 (on screen at L2 P1 05:00)]"
    assert "[10:10] (screen at L1 P1 10:00) Passage 3 of r1." in ctx["system"]
    went = chat_mod.outgoing(ctx)                             # the line with the next question: by class day
    assert [(v["lecture"], v["count"]) for v in went["video"]] == [(1, 5), (2, 2)]
    assert chat_mod._lecture_of("[L2 Part 1, slide 3]") == 2                       # (a label from before)


def test_what_this_chat_sees_names_the_slides_by_page_in_the_apps_language(env):
    rec = _week2(env)
    spec = {"course_id": "c", "days": [rec.day_key], "slides": True}
    strip = chatinputs.file_view(env.svc, spec, "video")
    assert strip["items"] == ["Week02_Notes.pdf p.1 · Part 1, 00:00", "Week02_Notes.pdf p.2 · Part 1, 05:00",
                              "Screen · Part 1, 10:00", "Week02_Notes.pdf p.1 · Part 1, 15:00",
                              "Week02_Notes.pdf p.3 · Part 1, 20:00"]
    i18n.set_language("tr")
    try:
        tr = chatinputs.file_view(env.svc, spec, "video")["items"]
    finally:
        i18n.set_language("en")
    assert tr[0] == "Week02_Notes.pdf s.1 · Bölüm 1, 00:00" and tr[2] == "Ekran · Bölüm 1, 10:00"
    day = chatinputs.file_view(env.svc, spec, f"day:{rec.day_key}")
    assert "[10:10] (screen at P1 10:00) Passage 3 of r1." in day["text"] and "(slide " not in day["text"]


def test_the_instructions_have_no_slide_numbers():
    from studia.outputs.ai_copy import SCREEN_LINES_NAMED
    from studia.outputs.prompts import slides_note

    for system in (chat_mod.system_prompt(1, "full", True), chat_mod.system_prompt(3, "course", True)):
        assert 'there is no "slide N"' in system and "(slide N) is" not in system
        assert "Cite a slide by its page, [Week06_Student.pdf p.14]" in system
    assert "[Screen at L2 P1 05:10]" in chat_mod.system_prompt(3, "course", True)
    assert "Screen n," not in SCREEN_LINES_NAMED and "never as \"slide N\"" in SCREEN_LINES_NAMED
    note = slides_note(3, 5)
    assert "slide m" not in note and "[Part n" not in note and 'there is no "slide N"' in note
    assert "![what it shows, in a few words](Week06_Student.pdf p.14)" in note


def test_study_notes_label_their_slides_by_page_and_place_the_ones_they_show(env):
    from studia.outputs.figures import caption_parts, note_slides_for, place_slides

    rec = _week2(env)
    env.ns.ai_inputs = types.MethodType(Services.ai_inputs, env.ns)
    text, images, _, _ = env.ns.ai_inputs(rec.day_key, True)
    assert [label for label, _ in images][:3] == ["[Week02_Notes.pdf p.1 (on screen at P1 00:00)]",
                                                  "[Week02_Notes.pdf p.2 (on screen at P1 05:00)]",
                                                  "[Screen at P1 10:00]"]
    assert "[10:10] (screen at P1 10:00) Passage 3 of r1." in text and "(slide " not in text
    slides = note_slides_for(images)
    md = ("A.\n\n![The velocity graph](Week02_Notes.pdf p.1)\n\n![Exam rules](P1 10:00)\n\n![Gone](P4 01:00)\n\n"
          "![A photo](pics/photo.png)\n\nEnd.")
    out = place_slides(md, slides, env.tmp)
    shown = re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", out)
    # page 1 shown twice: the later capture (the build-up finished, the writing on it)
    assert shown[0] == ("The velocity graph (Week02_Notes.pdf p.1)", "r1-4.jpg")
    assert shown[1] == ("Exam rules (Part 1, 10:00)", "r1-3.jpg")
    assert shown[2] == ("A photo", "pics/photo.png") and "Gone" not in out      # (another picture line stays)
    assert caption_parts(shown[0][0]) == ("The velocity graph", "Week02_Notes.pdf p.1")
    assert caption_parts("Exam rules (Part 1, 10:00)") == ("Exam rules", "Part 1, 10:00")
    assert caption_parts("RC circuit (Part 2, slide 7)") == ("RC circuit", "Part 2, slide 7")      # notes from before


def test_a_lecture_read_in_pieces_keeps_its_times_and_names(env):
    rec = _week2(env)
    slidepages.refresh(env.lib, "c", ["r1"])
    names = slidepages.names(env.lib, "c", ["r1"])
    course = env.lib.get_course("c")
    pieces = chat_mod.lecture_pieces(course, [rec], store.load_transcripts(["r1"]), {"r1": store.load_slides("r1")},
                                     2, rec.day_key, names)
    assert pieces[0].label.startswith("[L2 P1 00:00–") and "(screen at L2 P1 10:00)" in pieces[0].text
    assert chat_mod._first_time("[Screen 12:34-15:00, Week02_Notes.pdf p.3] Title") == "12:34"
    assert chat_mod._first_time("[Screen 3, 12:34-15:00] Title") == "12:34"


def test_a_piece_read_on_its_own_says_the_slide_on_screen_where_it_starts(env, monkeypatch):
    """Marks go only where the slide changes; a whole-course chat reads a lecture that doesn't fit in pieces, each
    into notes on its own, so a piece starting in the middle of a slide says which one is on screen."""
    rec = _lecture(env, "r1", dt.datetime(2026, 9, 30, 9, 0), [_page("w2", 1), _page("w2", 2), _page("w2", 3)])
    # four passages while each slide is on, one a minute
    segs = [Segment(k * 300 + 10 + j * 60, k * 300 + 18 + j * 60, f"Passage {k + 1}.{j + 1} of the talk.", "en", 0.9)
            for k in range(3) for j in range(4)]
    t = Transcript(delivery_id="r1", segments=segs, duration_s=900, speech_s=96, language_seconds={"en": 96},
                   model="m", device="cpu", engine_version="t", created_at=rec.start.isoformat())
    env.lib.save_transcript(t, store.save_transcript(t))
    slidepages.refresh(env.lib, "c", ["r1"])
    names = slidepages.names(env.lib, "c", ["r1"])
    assert names["r1"] == {1: ("Week02_Notes.pdf", 1), 2: ("Week02_Notes.pdf", 2), 3: ("Week02_Notes.pdf", 3)}
    monkeypatch.setattr(chat_mod, "PIECE_CHARS", 130)         # (a piece of two or three lines)
    course = env.lib.get_course("c")
    pieces = chat_mod.lecture_pieces(course, [rec], store.load_transcripts(["r1"]), {"r1": store.load_slides("r1")},
                                     0, rec.day_key, names)
    on = {1: "Week02_Notes.pdf p.1", 2: "Week02_Notes.pdf p.2", 3: "Week02_Notes.pdf p.3"}
    middle = 0
    for piece in pieces:
        lines = piece.text.splitlines()[1:]
        said = next((x for x in lines if not x.startswith("[Screen ")), "")  # the piece's first paragraph
        if not said:
            continue
        middle += bool(re.search(r"Passage \d\.[2-4] ", lines[0]))      # (it starts while a slide was on)
        slide = int(re.search(r"Passage (\d)\.", said).group(1))
        assert f"({on[slide]})" in said or any(x.startswith("[Screen ") and on[slide] in x for x in lines), piece.text
    assert middle >= 2
    # a paragraph is not marked twice, and the whole lecture still marks a slide only where it changes
    assert not any(x.count("(Week02_Notes.pdf") > 1 for p in pieces for x in p.text.splitlines())
    from studia.outputs.ai_copy import compact_day

    whole = compact_day(course, [rec], store.load_transcripts(["r1"]), {"r1": store.load_slides("r1")},
                        screens="none", names=names)
    assert whole.count("(Week02_Notes.pdf p.") == 3


def test_a_map_out_of_date_only_for_the_files_is_used_and_not_made_again_while_the_chat_waits(env, monkeypatch):
    rec = _week2(env)
    slidepages.refresh(env.lib, "c", ["r1"])
    made = taught.load("r1")
    assert made is not None
    # a file of the course read again (a week's slides downloaded later): the map is out of date for its files
    env.lib.set_material_text("w3", PAGES["w3"] + ["A fourth page about momentum and impulse in collisions"])
    assert taught.stale("r1", taught.files_sig(env.lib, "c"))
    calls = []
    monkeypatch.setattr(taught, "map_recording", lambda *a, **k: calls.append(a) or None)
    slidepages._known.clear()
    assert slidepages.refresh(env.lib, "c", ["r1"]) == 0 and calls == []       # left to the background worker
    ctx = env.svc.context("c", [rec.day_key], slides=True)
    assert calls == [] and ctx["video"][0][0] == "[Week02_Notes.pdf p.1 (on screen at P1 00:00)]"


def test_nothing_is_mapped_on_the_spot_while_a_lecture_is_being_transcribed(env):
    rec = _week2(env)
    env.ns.jobs = types.SimpleNamespace(busy=lambda: True)
    assert slidepages.busy(env.ns)
    ctx = env.svc.context("c", [rec.day_key], slides=True)
    assert taught.load("r1") is None and ctx["video"][0][0] == "[Screen at P1 00:00]"
    env.ns.jobs = types.SimpleNamespace(busy=lambda: False)
    again = env.svc.context("c", [rec.day_key], slides=True)                    # done: mapped, the chat built again
    assert taught.load("r1") is not None and again["video"][0][0] == "[Week02_Notes.pdf p.1 (on screen at P1 00:00)]"


def test_a_map_whose_captures_were_numbered_again_is_not_used(env):
    """Capturing the slides again saves their new numbers before their screens are read again; if reading them fails,
    the old screens and map stay. The map's numbers then point to other pictures: never used to name them."""
    _week2(env)
    slidepages.refresh(env.lib, "c", ["r1"])
    assert slidepages.names(env.lib, "c", ["r1"])["r1"][5] == ("Week02_Notes.pdf", 3)
    old = store.load_slides("r1")
    # the same video captured again: ten captures of 2.5 minutes, numbered 1-10 (the screens and map as they were)
    shots = []
    for i in range(1, 11):
        pic = env.tmp / f"r1-new-{i}.jpg"
        pic.write_bytes(b"jpg")
        shots.append(Slide(i, (i - 1) * 150.0, i * 150.0, f"slides/r1-new-{i}.jpg", str(pic)))
    store.save_slides("r1", shots)
    assert slidepages.names(env.lib, "c", ["r1"]) == {}
    store.save_slides("r1", old)                               # (the same numbers and times again: used)
    assert slidepages.names(env.lib, "c", ["r1"])["r1"][1] == ("Week02_Notes.pdf", 1)
    # pictures moved to another folder: their numbers and times stay, so does the map
    store.save_slides("r1", [Slide(s.index, s.t, s.end, s.image, str(env.tmp / "moved" / f"{s.index}.jpg"))
                             for s in old])
    assert slidepages.names(env.lib, "c", ["r1"])["r1"][1] == ("Week02_Notes.pdf", 1)


def test_a_file_named_like_a_lecture_does_not_move_its_slides_to_another_lecture():
    assert chat_mod._lecture_of("[L3 Pumps.pdf p.2 (on screen at P1 05:10)]") == 0
    assert chat_mod._lecture_of("[L3 Pumps.pdf p.2 (on screen at L5 P1 05:10)]") == 5
    assert chat_mod._lecture_of("[Screen at L2 P1 1:05:10]") == 2
    assert chat_mod._lecture_of("[Notes at L3 P2 review.pdf p.4 (on screen at L1 P2 00:30)]") == 1
    assert chat_mod._lecture_of("[Screen at P1 05:10]") == 0
    went = chat_mod.outgoing({"parts": {"days": [{"n": 0, "key": "d", "label": "Today"}]},
                              "video": [("[L3 Pumps.pdf p.2 (on screen at P1 05:10)]", "x.jpg"),
                                        ("[Screen at P1 06:00]", "y.jpg")]})
    assert went["video"] == [{"key": "d", "label": "Today", "lecture": 0, "count": 2}]


def test_the_one_lecture_quiz_labels_its_pictures_as_its_transcript_marks_them(env, monkeypatch):
    """A quiz's transcript and prompt still go by "(slide m)" / "[Part n, slide m]": its pictures are labelled so too,
    not by the pages study notes and chats name them by."""
    from studia import quizzes

    rec = _week2(env)
    slidepages.refresh(env.lib, "c", ["r1"])                   # (the lecture mapped: a chat or notes made before)
    monkeypatch.setattr(quizzes, "LECTURE_SLIDES", 40)
    monkeypatch.setattr(ai, "image_block", lambda path: {"type": "image", "path": str(path)})
    blocks = quizzes._slide_blocks(env.ns, rec.day_key, "c")
    assert [b["text"] for b in blocks if b["type"] == "text"] == [f"[Part 1, slide {i}]" for i in range(1, 6)]
    assert len(quizzes._slide_blocks(env.ns, rec.day_key)) == 10              # (its course from the day)
    from studia.studypack import lecture_text

    assert "(slide 3) Passage 3 of r1." in lecture_text(env.lib, "c", rec.day_key)


def test_a_study_packs_lecture_frame_is_captioned_by_its_moment_not_its_number(env):
    from studia import doclang
    from studia.studypack import _source

    _week2(env)
    facts = {"files": [], "lectures": [{"ref": "L1", "date": "2026-09-30", "week": 2,
                                        "parts": [{"part": 1, "delivery_id": "r1", "slides": 5}]}]}
    g = {"kind": "frame", "ref": "L1", "part": 1, "slide": 3}
    assert _source(facts, g) == "lecture of 30 Sep 2026, part 1, at 10:00"
    assert _source(facts, {**g, "slide": 9}) == "lecture of 30 Sep 2026, part 1"            # (no longer captured)
    with doclang.writing_in("tr"):
        day = doclang.date_text("2026-09-30")
    assert _source({**facts, "language": "Turkish"}, g) == f"{day} dersi, 1. bölüm, 10:00"
